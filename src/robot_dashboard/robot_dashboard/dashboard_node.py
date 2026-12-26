import json
import signal
import sys
import re
import threading
import time
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from PyQt5.QtCore import pyqtSignal, QObject, Qt, QTimer, QEvent
from PyQt5.QtGui import QFont

import rclpy
from rclpy.signals import SignalHandlerOptions
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from std_msgs.msg import Bool, Float64, String, UInt8
from sensor_msgs.msg import BatteryState, Imu
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry, OccupancyGrid
from geometry_msgs.msg import Pose2D
from rclpy.qos import DurabilityPolicy, QoSProfile
from robot_dashboard.map_panel import MapPanel
from rcl_interfaces.msg import Log
from robot_dashboard.motion_safety import ZERO_VELOCITY, MotionSafetyLatch
from robot_dashboard.blaster_sim import BASE
from robot_dashboard.blaster_panel import BlasterPanel
from robot_dashboard.mode_panel import CameraPanel, ModeBar
from robot_dashboard.vision import CameraPreview

# --- ROS 2 Node with Signal Bridge ---
class RosBridge(QObject):
    """
    Bridge class to emit PyQt signals from ROS callbacks.
    Must be a QObject to define signals.
    """
    velocityUpdate = pyqtSignal(float, float, float)
    receivedLog = pyqtSignal(str)
    batteryUpdate = pyqtSignal(float)
    latencyUpdate = pyqtSignal(float)
    connectionStatus = pyqtSignal(bool)
    imuUpdate = pyqtSignal(float, float, float, float, float, float) # ax, ay, az, gx, gy, gz
    teleopStatusUpdate = pyqtSignal(str)
    blasterUpdate = pyqtSignal(str)
    mapUpdate = pyqtSignal(object)
    mapStatus = pyqtSignal(str)
    mapServices = pyqtSignal(int)
    poseUpdate = pyqtSignal(object)
    cameraUpdate = pyqtSignal(int, float, object, str)

class DashboardNode(Node):
    def __init__(self, bridge):
        super().__init__('robot_dashboard_node')
        self.bridge = bridge
        self.navigation = self.declare_parameter("navigation", "off").value
        if self.navigation in ("slam", "map"):
            self.map_request = self.create_publisher(String, "gubot_sim/map_request", 1)
            self.create_subscription(OccupancyGrid, "map", bridge.mapUpdate.emit,
                                     QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
            self.create_subscription(UInt8, "gubot_sim/map_services",
                                     lambda msg: bridge.mapServices.emit(msg.data), 1)
            self.create_subscription(String, "gubot_sim/map_status",
                                     lambda msg: bridge.mapStatus.emit(msg.data), 1)
            self.create_subscription(Pose2D, "gubot_sim/pose",
                                     lambda msg: bridge.poseUpdate.emit((msg.x, msg.y, msg.theta)), 1)
        self.camera = CameraPreview(self, bridge.cameraUpdate)

        self.declare_parameter("initial_source", "keyboard")
        self.initial_source = str(self.get_parameter("initial_source").value).lower()
        if self.initial_source not in ("keyboard", "xbox"):
            self.get_logger().warning(
                "initial_source must be 'keyboard' or 'xbox'; using 'keyboard'"
            )
            self.initial_source = "keyboard"

        # Subscriptions
        self.create_subscription(BatteryState, 'battery', self.battery_callback, qos_profile_sensor_data)
        self.create_subscription(Log, '/rosout', self.log_callback, 100)

        # Gubot remaps the IMU broadcaster and publishes filtered odometry.
        self.create_subscription(Imu, 'imu/data', self.imu_callback, qos_profile_sensor_data)
        self.create_subscription(Odometry, 'odometry/filtered', self.odom_callback, qos_profile_sensor_data)

        # Publishers
        self.teleop_source_pub = self.create_publisher(String, "teleop/source", 10)
        self.sim_stop = self.create_publisher(Bool, "gubot_sim/stop", 10)
        self.teleop_keyboard_pub = self.create_publisher(Twist, "teleop/keyboard", 10)
        self.blaster_action = self.create_publisher(String, BASE + "action", 1)
        self.blaster_tilt = self.create_publisher(Float64, BASE + "tilt", 1)
        self.create_subscription(
            String, BASE + "status", lambda msg: bridge.blasterUpdate.emit(msg.data), 1
        )
        self.create_subscription(
            String, "teleop/status", self.teleop_status_callback, 10
        )
        self.last_heartbeat_time = time.time()
        self.get_logger().info("Dashboard Node Started")

    def destroy_node(self):
        self.camera.close()
        return super().destroy_node()

    def battery_callback(self, msg):
        self.bridge.batteryUpdate.emit(msg.percentage * 100)

    def log_callback(self, msg):
        # Format: [Level] Node: Message
        log_str = f"[{msg.level}] {msg.name}: {msg.msg}"
        self.bridge.receivedLog.emit(log_str)

    def imu_callback(self, msg):
        # Update heartbeat on valid data
        self.last_heartbeat_time = time.time()
        self.bridge.connectionStatus.emit(True)

        # Emit IMU data
        self.bridge.imuUpdate.emit(
            msg.linear_acceleration.x, msg.linear_acceleration.y, msg.linear_acceleration.z,
            msg.angular_velocity.x, msg.angular_velocity.y, msg.angular_velocity.z
        )

    def odom_callback(self, msg):
        # Also maintain heartbeat from odometry
        self.last_heartbeat_time = time.time()
        self.bridge.connectionStatus.emit(True)
        v = msg.twist.twist
        self.bridge.velocityUpdate.emit(v.linear.x, v.linear.y, v.angular.z)

    def teleop_status_callback(self, msg):
        self.bridge.teleopStatusUpdate.emit(msg.data)

    # REMOVED dummy heartbeat_callback

    def publish_cmd_vel(self, linear_x, linear_y, angular_z):
        msg = Twist()
        msg.linear.x = linear_x
        msg.linear.y = linear_y
        msg.angular.z = angular_z
        self.teleop_keyboard_pub.publish(msg)

    def publish_managed_teleop(self, source, velocity):
        self.teleop_source_pub.publish(String(data=source))
        self.publish_cmd_vel(*velocity)

    def stop_robot(self):
        self.publish_managed_teleop("stop", ZERO_VELOCITY)
        self.get_logger().warn("EMERGENCY STOP TRIGGERED")

# --- Background Thread for ROS Spinning ---
class RosThread(threading.Thread):
    def __init__(self, node):
        super().__init__()
        self.node = node
        self._stop_event = threading.Event()
        self.daemon = True # Daemon thread exits when main program exits

    def run(self):
        while not self._stop_event.is_set() and rclpy.ok():
            rclpy.spin_once(self.node, timeout_sec=0.1)

    def stop(self):
        self._stop_event.set()

# --- PyQt5 Main Window ---
class MainWindow(QMainWindow):
    def __init__(self, node, bridge):
        super().__init__()
        self.node = node
        self.bridge = bridge
        self.motion_safety = MotionSafetyLatch()
        self.mode = "manual"
        self.map_panel = None
        self.last_pose = -float("inf")
        self.nav_request = ""
        self.patrol_state = "idle"
        self.pause_reason = ""
        self.motion_safety.select_source(node.initial_source)
        target = node.declare_parameter("drive_target", "Simulation").value
        self.setWindowTitle(f"Gubot Dashboard — {target}")
        self.resize(980, 710)

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        self.setup_ui()
        self.connect_signals()

        # Timer for checking connection timeout
        self.connection_timer = QTimer()
        self.connection_timer.timeout.connect(self.check_connection_timeout)
        self.connection_timer.start(1000)

        # Publish managed teleop state from the Qt thread at 20 Hz.
        self.teleop_timer = QTimer(self)
        self.teleop_timer.setInterval(50)
        self.teleop_timer.timeout.connect(self.publish_current_command)
        self.teleop_timer.start()

    def setup_ui(self):
        # Main Layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # 1. Header
        header = QFrame()
        header.setStyleSheet("background-color: #2d2d2d; color: white;")
        header.setFixedHeight(60)
        header_layout = QHBoxLayout(header)

        self.status_indicator = QLabel("⬤")
        self.status_indicator.setStyleSheet("color: red; font-size: 20px;")

        title = QLabel("GUBOT ONE    /    " + self.node.get_parameter("drive_target").value.upper())
        title.setFont(QFont("Arial", 16, QFont.Bold))

        self.battery_bar = QProgressBar()
        self.battery_bar.setRange(0, 100)
        self.battery_bar.setValue(0)
        self.battery_bar.setFormat("N/A")
        self.battery_bar.setFixedWidth(150)
        self.battery_bar.setStyleSheet("QProgressBar::chunk { background-color: #4CAF50; }")

        header_layout.addWidget(self.status_indicator)
        header_layout.addWidget(title)
        header_layout.addStretch()
        header_layout.addWidget(QLabel("Battery:"))
        header_layout.addWidget(self.battery_bar)

        main_layout.addWidget(header)

        # 2. Content Area (Split: Side Panel + Main View)
        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)

        # Side Panel
        side_panel = QFrame()
        side_panel.setFixedWidth(265)
        side_panel.setStyleSheet("background-color: #333; color: white;")
        side_layout = QVBoxLayout(side_panel)

        side_layout.addWidget(QLabel("MOTION CONTROL"))
        side_layout.setSpacing(12)
        self.teleop_status_label = QLabel("Teleop status: waiting for update")
        self.teleop_status_label.setWordWrap(True)
        side_layout.addWidget(self.teleop_status_label)
        side_layout.addWidget(QLabel("Teleop source"))
        self.keyboard_source_btn = QRadioButton("Keyboard")
        self.xbox_source_btn = QRadioButton("Xbox controller")
        self.keyboard_source_btn.setChecked(
            self.motion_safety.source == "keyboard"
        )
        self.xbox_source_btn.setChecked(self.motion_safety.source == "xbox")
        self.keyboard_source_btn.toggled.connect(
            lambda checked: checked and self.select_teleop_source("keyboard")
        )
        self.xbox_source_btn.toggled.connect(
            lambda checked: checked and self.select_teleop_source("xbox")
        )
        side_layout.addWidget(self.keyboard_source_btn)
        side_layout.addWidget(self.xbox_source_btn)
        # Telemetry Display
        self.latency_label = QLabel("Telemetry: WAITING...")
        side_layout.addWidget(self.latency_label)

        # IMU Data Display
        imu_group = QFrame()
        imu_group.setStyleSheet("background-color: #222; border-radius: 5px; margin-top: 10px;")
        imu_layout = QVBoxLayout(imu_group)

        imu_layout.addWidget(QLabel("IMU DATA"))
        self.accel_label = QLabel("Acc: —")
        self.gyro_label = QLabel("Gyr: —")
        for label in (self.accel_label, self.gyro_label):
            label.setStyleSheet("font-family: monospace; font-size: 13px;")

        imu_layout.addWidget(self.accel_label)
        imu_layout.addWidget(self.gyro_label)
        side_layout.addWidget(imu_group)

        self.velocity_label = QLabel("ODOMETRY\nWaiting for EKF")
        self.velocity_label.setStyleSheet("font-family: monospace; font-size: 13px;")
        side_layout.addWidget(self.velocity_label)
        side_layout.addStretch()

        content_layout.addWidget(side_panel)

        # Main view with controls and ROS logs
        main_view = QWidget()
        main_view_layout = QVBoxLayout(main_view)
        self.modes = ModeBar(self.select_mode)
        main_view_layout.addWidget(self.modes)
        if self.node.navigation in ("slam", "map"):
            self.map_panel = MapPanel(self.node.navigation, lambda cmd:
                                      self.node.map_request.publish(String(data=cmd)))
            self.map_panel.hide()
            self.map_panel.go.clicked.connect(lambda: self.navigate(True))
            self.map_panel.stop.clicked.connect(lambda: self.navigate(False))
            self.bridge.mapUpdate.connect(self.map_panel.grid.receive)
            self.bridge.mapStatus.connect(self.map_panel.result)
            self.bridge.mapServices.connect(self.map_panel.services)
            self.bridge.poseUpdate.connect(self.map_pose)
            main_view_layout.addWidget(self.map_panel, 1)
        else:
            self.modes.buttons["map"].hide()
        self.camera = CameraPanel()
        self.camera.hide()
        self.camera.start.clicked.connect(self.toggle_patrol)
        self.camera.stop.clicked.connect(lambda: self.set_patrol("idle"))
        main_view_layout.addWidget(self.camera, 1)

        self.drive_card = QLabel()
        self.drive_card.setAlignment(Qt.AlignCenter)
        self.drive_card.setStyleSheet(
            "background: #10232c; color: #e2f5fa; padding: 10px; border-radius: 6px;"
        )
        self.drive_card.setMinimumHeight(96)
        self.drive_card.setWordWrap(True)
        main_view_layout.addWidget(self.drive_card)
        self.blaster = BlasterPanel(
            lambda action: self.node.blaster_action.publish(String(data=action)),
            lambda angle: self.node.blaster_tilt.publish(Float64(data=angle)),
        )
        self.bridge.blasterUpdate.connect(self.blaster.receive)
        main_view_layout.addWidget(self.blaster)

        # Log Console
        self.log_console = QTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.document().setMaximumBlockCount(400)
        self.log_console.setStyleSheet(
            "background: #192125; color: #cedfe5; font-family: monospace; "
            "font-size: 13px; padding: 8px; border: 0; border-radius: 6px;"
        )
        main_view_layout.addWidget(self.log_console, 1)

        content_layout.addWidget(main_view)
        main_layout.addWidget(content_widget)

        # 3. Footer (E-Stop)
        footer = QFrame()
        footer.setFixedHeight(80)
        footer.setStyleSheet("background-color: #2d2d2d;")
        footer_layout = QHBoxLayout(footer)

        self.estop_btn = QPushButton("EMERGENCY STOP")
        self.estop_btn.setStyleSheet("""
            background-color: red;
            color: white;
            font-weight: bold;
            font-size: 18px;
            border-radius: 10px;
        """)
        self.estop_btn.setFixedHeight(50)
        self.estop_btn.setMinimumWidth(178)
        self.estop_btn.clicked.connect(self.emergency_stop)

        self.motion_status_label = QLabel("Motion enabled")
        self.motion_status_label.setStyleSheet("color: #70d070; font-weight: bold;")
        self.re_enable_btn = QPushButton("RE-ENABLE MOTION")
        self.re_enable_btn.setStyleSheet("""
            QPushButton { background: #95d9cd; color: #10232c; padding: 12px; border-radius: 6px; }
            QPushButton:disabled { background: #393e40; color: #adb7bb; }
        """)
        self.re_enable_btn.setEnabled(False)
        self.re_enable_btn.clicked.connect(self.re_enable_motion)

        footer_layout.addWidget(self.estop_btn)
        footer_layout.addWidget(self.motion_status_label, 1)
        footer_layout.addWidget(self.re_enable_btn)
        main_layout.addWidget(footer)
        self.update_motion_safety_ui()

    def connect_signals(self):
        self.bridge.velocityUpdate.connect(self.update_velocity)
        self.bridge.receivedLog.connect(self.append_log)
        self.bridge.batteryUpdate.connect(self.update_battery)
        self.bridge.latencyUpdate.connect(self.update_latency)
        self.bridge.connectionStatus.connect(self.update_connection_status)
        self.bridge.imuUpdate.connect(self.update_imu)
        self.bridge.teleopStatusUpdate.connect(self.update_teleop_status)
        self.bridge.cameraUpdate.connect(self.camera_frame)

    def select_mode(self, mode):
        if self.mode == mode:
            return
        self.motion_safety.reset_keys()
        self.blaster.stop()
        self.node.publish_managed_teleop("stop", ZERO_VELOCITY)
        self.patrol_state = "idle"
        self.pause_reason = ""
        self.mode = mode
        manual = mode == "manual"
        for widget in (self.blaster, self.drive_card, self.log_console):
            widget.setVisible(manual)
        for widget in (self.keyboard_source_btn, self.xbox_source_btn):
            widget.setEnabled(manual)
        if self.map_panel:
            self.nav_request = ""
            self.map_panel.running = False
            self.map_panel.setVisible(mode == "map")
        camera = mode in ("observe", "patrol")
        self.camera.setVisible(camera)
        self.node.camera.enable(camera)
        if manual:
            self.camera.clear()
        self.update_motion_safety_ui()
        self.publish_current_command()

    def map_pose(self, pose):
        self.map_panel.grid.pose = pose
        self.last_pose = time.monotonic()
        self.map_panel.refresh()

    def navigate(self, run, message=""):
        panel = self.map_panel
        if run and (not panel.go.isEnabled() or self.mode != "map"):
            return
        self.nav_request = (f"goal|{time.monotonic_ns()}|" + json.dumps(panel.grid.points[-1:])) if run else ""
        panel.running = run
        panel.message.setText(message or ("Nav2 · Ziel angefordert" if run else "Gestoppt"))
        self.update_motion_safety_ui()
        self.publish_current_command()

    def camera_frame(self, generation, started, image, detail):
        if self.mode in ("observe", "patrol") and generation == self.node.camera.generation:
            self.camera.frame(started, image, detail)
            self.update_motion_safety_ui()

    def toggle_patrol(self):
        if self.mode != "patrol" or self.motion_safety.is_locked:
            return
        if self.patrol_state == "run":
            self.set_patrol("pause")
        elif self.camera.fresh():
            self.set_patrol("run")

    def set_patrol(self, state, reason=""):
        self.pause_reason = reason
        self.patrol_state = state
        if self.map_panel:
            self.nav_request = (f"route|{time.monotonic_ns()}|" + json.dumps(self.map_panel.grid.points)
                                if state == "run" else "")
        self.update_motion_safety_ui()
        self.publish_current_command()

    def update_velocity(self, x, y, yaw):
        self.velocity_label.setText(
            f"ODOMETRY\nForward  {x:+.2f} m/s\nLateral  {y:+.2f} m/s\nYaw      {yaw:+.2f} rad/s"
        )

    def append_log(self, text):
        self.log_console.append(re.sub(r"\x1b\[[0-9;]*m", "", text))

    def update_battery(self, percentage):
        if not 0 <= percentage <= 100:
            self.battery_bar.setFormat("N/A")
            return
        self.battery_bar.setFormat("%p%")
        self.battery_bar.setValue(max(0, min(100, int(percentage))))
        # Change color based on level
        if percentage < 25:
             self.battery_bar.setStyleSheet("QProgressBar::chunk { background-color: red; }")
        else:
             self.battery_bar.setStyleSheet("QProgressBar::chunk { background-color: #4CAF50; }")

    def update_imu(self, ax, ay, az, gx, gy, gz):
        self.accel_label.setText(f"Acc: {ax:5.2f}, {ay:5.2f}, {az:5.2f}")
        self.gyro_label.setText(f"Gyr: {gx:5.2f}, {gy:5.2f}, {gz:5.2f}")

    def update_latency(self, latency):
        # Latency calculation removed for now (using simple heartbeat)
        pass

    def update_connection_status(self, is_connected):
        if getattr(self, "_connected", None) == is_connected:
            return
        self._connected = is_connected
        if is_connected:
            self.status_indicator.setStyleSheet("color: #70d9ac; font-size: 20px;")
            self.latency_label.setText("Telemetry: OK")
            self.latency_label.setStyleSheet("color: #70d9ac;")
        else:
            self.status_indicator.setStyleSheet("color: red; font-size: 20px;")
            self.latency_label.setText("Telemetry: unavailable")
            self.latency_label.setStyleSheet("color: red;")

    def update_teleop_status(self, status):
        self.teleop_status_label.setText(f"Teleop status: {status}")
        if status.startswith(("Nav done", "Nav stopped")) and self.nav_request:
            if self.mode == "map":
                self.navigate(False, status.partition(" · ")[2])
            elif self.mode == "patrol":
                self.set_patrol("pause", status.partition(" · ")[2])
        if status.startswith("Patrol interrupted") and self.patrol_state == "run":
            self.set_patrol("pause", status.partition(" · ")[2])

    def check_connection_timeout(self):
        if (self.mode in ("observe", "patrol") and self.camera.image is None
                and time.monotonic() - self.node.camera.last > 3.0):
            self.camera.clear("Kein Kamerabild · Gazebo mit use_camera:=true starten")
        # Check if we haven't received a heartbeat in 2 seconds
        if time.time() - self.node.last_heartbeat_time > 2.0:
            self.update_connection_status(False)

    def emergency_stop(self):
        if self.node.get_parameter("use_sim_time").value:
            self.node.sim_stop.publish(Bool(data=True))
        self.patrol_state = "idle"
        self.nav_request = ""
        if self.map_panel:
            self.map_panel.running = False
        self.motion_safety.stop()
        self.blaster.stop()
        self.node.stop_robot()
        self.update_motion_safety_ui()
        self.append_log("Motion stopped. Dashboard teleop is locked until explicitly re-enabled.")

    def re_enable_motion(self):
        if self.node.get_parameter("use_sim_time").value:
            self.node.sim_stop.publish(Bool(data=False))
        self.motion_safety.enable()
        self.update_motion_safety_ui()
        self.publish_current_command()
        self.append_log(
            f"Motion re-enabled with {self.motion_safety.source} selected. "
            "Held keys must be released before keyboard movement."
        )

    def select_teleop_source(self, source):
        if source == self.motion_safety.source:
            return
        self.motion_safety.select_source(source)
        self.blaster.stop()
        self.publish_current_command()
        self.update_motion_safety_ui()
        self.append_log(f"Teleop source selected: {source}; held keys were cleared.")

    def update_motion_safety_ui(self):
        self.camera.controls(self.mode == "patrol", self.patrol_state, self.motion_safety.is_locked)
        if self.map_panel:
            if self.mode == "patrol":
                n = len(self.map_panel.grid.points)
                self.camera.hint.setText(
                    f"Nav2 · {n} Wegpunkte · Rundfahrt" if n >= 2 else
                    "Unter Karte & Ziele mindestens zwei Wegpunkte wählen")
                if self.patrol_state != "run" and (n < 2 or self.map_panel.busy
                                                   or self.map_panel.grid.pose is None):
                    self.camera.start.setEnabled(False)
            self.map_panel.locked = self.motion_safety.is_locked
            self.map_panel.refresh()
        source = self.motion_safety.source
        self.blaster.set_source(source)
        if self.motion_safety.is_locked:
            title = "Motion locked"
            help_text = "Release keys and center both sticks.<br>Click RE-ENABLE MOTION to continue."
        elif source == "xbox":
            title = "Xbox controller"
            help_text = "Left stick &nbsp; · &nbsp; drive and strafe<br>Right stick &nbsp; · &nbsp; turn"
        else:
            title = "Keyboard"
            help_text = "W / S &nbsp;·&nbsp; drive &nbsp;&nbsp; Q / E &nbsp;·&nbsp; strafe &nbsp;&nbsp; A / D &nbsp;·&nbsp; turn &nbsp;&nbsp; K &nbsp;·&nbsp; stop all"
        card = f"<b>{title}</b><p>{help_text}</p>"
        if self.drive_card.text() != card:
            self.drive_card.setText(card)
        if self.motion_safety.is_locked:
            self.motion_status_label.setText("DASHBOARD STOP ACTIVE — motion locked")
            self.motion_status_label.setStyleSheet("color: #ff6666; font-weight: bold;")
            self.re_enable_btn.setEnabled(True)
            self.estop_btn.setText("STOP ACTIVE")
            return

        self.re_enable_btn.setEnabled(False)
        self.estop_btn.setText("STOP MOTION")
        if self.mode == "map":
            self.motion_status_label.setText("Nav2 · Blaster gesperrt")
        elif self.mode == "observe":
            self.motion_status_label.setText("Gesichtserkennung · Roboter steht")
        elif self.mode == "patrol":
            label = {"idle": "gestoppt", "run": "aktiv", "pause": "pausiert"}[self.patrol_state]
            if self.patrol_state == "pause" and self.pause_reason:
                label += " · " + self.pause_reason
            self.motion_status_label.setText(f"Patrouille {label} · Blaster gesperrt")
        elif self.motion_safety.waiting_for_release:
            self.motion_status_label.setText("Enabled — release held keys before they can move")
        else:
            self.motion_status_label.setText("Input enabled")
        self.motion_status_label.setStyleSheet("color: #70d070; font-weight: bold;")

    # --- Manual Control (Keyboard) ---
    def eventFilter(self, obj, event):
        if event.type() == QEvent.ApplicationDeactivate:
            self.emergency_stop()
            return False

        if not self.isActiveWindow():
            return super().eventFilter(obj, event)

        if event.type() in (QEvent.KeyPress, QEvent.KeyRelease):
            code = event.key()
            if code in (Qt.Key_1, Qt.Key_2, Qt.Key_T, Qt.Key_G, Qt.Key_C, Qt.Key_V,
                        Qt.Key_R, Qt.Key_F, Qt.Key_Space, Qt.Key_K):
                # Consume the release too, so Space cannot also activate a focused button.
                if event.type() == QEvent.KeyRelease or event.isAutoRepeat():
                    return True
                if event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
                    return False
                if code == Qt.Key_K:
                    self.emergency_stop()
                elif self.mode == "manual" and not self.motion_safety.is_locked:
                    if code == Qt.Key_Space:
                        self.motion_safety.reset_keys()
                        self.publish_current_command()
                    self.blaster.handle_key(code)
                return True

        key_map = {
            Qt.Key_W: "W",
            Qt.Key_S: "S",
            Qt.Key_A: "A",
            Qt.Key_D: "D",
            Qt.Key_Q: "Q",
            Qt.Key_E: "E",
        }
        key = key_map.get(event.key()) if hasattr(event, "key") else None
        if key is not None and event.type() == QEvent.KeyPress:
            self.motion_safety.press_key(key)
            if self.mode != "manual":
                self.motion_safety.reset_keys()
            self.process_keys()
            self.update_motion_safety_ui()
            return True
        if key is not None and event.type() == QEvent.KeyRelease:
            # Qt may synthesize a release/press pair during auto-repeat.
            if event.isAutoRepeat():
                return True
            self.motion_safety.release_key(key)
            self.process_keys()
            self.update_motion_safety_ui()
            return True
        return super().eventFilter(obj, event)

    def process_keys(self):
        self.publish_current_command()

    def publish_current_command(self):
        if (self.map_panel and self.map_panel.grid.pose is not None
                and time.monotonic() - self.last_pose > 1):
            self.map_panel.grid.pose = None
            self.map_panel.refresh()
        if self.mode == "map":
            source = self.nav_request or "map_idle"
            self.node.publish_managed_teleop(
                "stop" if self.motion_safety.is_locked else source, ZERO_VELOCITY)
            return
        if self.mode != "manual":
            if not self.camera.fresh():
                if self.camera.image is not None:
                    self.camera.clear("Kamerabild veraltet · Warte auf neue Bilder …")
                if self.patrol_state == "run":
                    self.patrol_state = "pause"
                    self.pause_reason = "Kamerabild veraltet"
                self.update_motion_safety_ui()
            source = "observe" if self.mode == "observe" else "patrol_" + self.patrol_state
            if self.map_panel and self.patrol_state == "run":
                source = self.nav_request or "stop"
            self.node.publish_managed_teleop(
                "stop" if self.motion_safety.is_locked else source, ZERO_VELOCITY)
            return
        velocity = self.motion_safety.velocity()
        self.node.publish_managed_teleop(self.motion_safety.output_source, velocity)

    def closeEvent(self, event):
        self.motion_safety.stop()
        self.blaster.stop()
        self.teleop_timer.stop()
        self.node.stop_robot()
        self.connection_timer.stop()
        super().closeEvent(event)

def main(args=None):
    # Keep ROS alive until Qt has stopped the timer and published the final zero.
    rclpy.init(args=args, signal_handler_options=SignalHandlerOptions.NO)

    bridge = RosBridge()
    dashboard_node = DashboardNode(bridge)

    # Start ROS thread
    ros_thread = RosThread(dashboard_node)
    ros_thread.start()

    app = QApplication(sys.argv)
    window = MainWindow(dashboard_node, bridge)
    signal.signal(signal.SIGINT, lambda *_: window.close())
    signal.signal(signal.SIGTERM, lambda *_: window.close())
    window.show()

    try:
        sys.exit(app.exec_())
    finally:
        ros_thread.stop()
        ros_thread.join()
        dashboard_node.destroy_node()
        rclpy.try_shutdown()

if __name__ == '__main__':
    main()
