"""Dashboard-selected manual driving with an independent steady-clock watchdog."""

import signal
import time

from geometry_msgs.msg import Pose2D, Twist
from gubot_patrol.route import PatrolSensors
import rclpy
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.signals import SignalHandlerOptions
from std_msgs.msg import String

from rosgraph_msgs.msg import Clock as SimClock
from .blaster_sim import BlasterSim
from .gamepad import Gamepad
from .motion import Motion, TIMEOUT, ZERO
from .patrol import DashboardPatrol
from .nav_gate import NavGate
from .maps import Maps, robot_pose
from .navigation import Navigator

DRIVE_TOPIC = "gubot_sim/manual"


class ManualDrive(Node):
    """Single velocity publisher for manual input and simulated patrol."""

    def __init__(self):
        super().__init__("manual_drive")
        param = self.declare_parameter
        self.motion = Motion(
            param("linear_speed", 0.15).value, param("angular_speed", 0.4).value,
            param("deadzone", 0.15).value, param("require_lb", False).value)
        # Manual input passes through Gubot's mux, never directly to the controller.
        self.publisher = self.create_publisher(Twist, DRIVE_TOPIC, 1)
        self.last_clock = float("-inf")
        self.sim_stamp = None
        self.create_subscription(SimClock, "/clock", self.clock_update, qos_profile_sensor_data)
        self.pad = None
        self.request = "stop"
        self.patrol = DashboardPatrol()
        self.gate = NavGate()
        self.create_subscription(Twist, "cmd_vel_nav",
                                 lambda msg: self.gate.receive(msg, time.monotonic()), 1)
        self.sensors = PatrolSensors(self)
        self.navigation = param("navigation", "off").value
        if self.navigation in ("slam", "map"):
            self.maps = Maps(self)
            self.navigator = Navigator(self)
            self.map_pose = self.create_publisher(Pose2D, "gubot_sim/pose", 1)
            self.create_timer(0.2, self.publish_pose)
        self.status = self.create_publisher(String, "teleop/status", 1)
        self.blaster = BlasterSim(self)
        self.create_subscription(String, "teleop/source", self.select, 1)
        self.create_subscription(Twist, "teleop/keyboard", self.keyboard, 1)
        self.create_timer(0.05, self.tick, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def publish_pose(self):
        pose = robot_pose(self)
        if pose is not None:
            self.map_pose.publish(Pose2D(x=pose[0], y=pose[1], theta=pose[2]))

    def clock_update(self, msg):
        stamp = (msg.clock.sec, msg.clock.nanosec)
        if self.sim_stamp is not None and stamp < self.sim_stamp:
            self.patrol.reset()
            if self.navigation in ("slam", "map"):
                self.navigator.fail("Simulation clock reset")
            if self.request == "patrol_run":
                self.patrol.interrupted = True
                self.patrol.reason = "Simulation clock reset"
        if stamp != self.sim_stamp:
            self.last_clock = time.monotonic()
            self.sim_stamp = stamp

    def simulation_only(self):
        return (self.get_parameter("use_sim_time").value
                and self.blaster.model in ("", "Blaster not installed")
                and self.count_publishers("robot_description") == 1)

    def check(self, now):
        if not self.simulation_only():
            return "Waiting for a single Gazebo model"
        if self.count_publishers("odometry/wheels") != 1:
            return "Waiting for wheel feedback"
        if self.count_publishers("/clock") != 1 or now - self.last_clock > 0.5:
            return "Waiting for simulation clock"
        if self.count_publishers(DRIVE_TOPIC) != 1:
            return "Multiple dashboard publishers"
        inputs = self.get_subscriptions_info_by_topic(DRIVE_TOPIC)
        if [sub.node_name for sub in inputs] != ["twist_mux"]:
            return "Waiting for twist_mux"
        drives = self.get_subscriptions_info_by_topic("cmd_vel")
        if sum(sub.node_name == "mecanum_drive_controller" for sub in drives) != 1:
            return "Waiting for Mecanum controller"
        return ""

    def send(self, values=ZERO):
        if not self.simulation_only():
            return
        msg = Twist()
        msg.linear.x, msg.linear.y, msg.angular.z = values
        self.publisher.publish(msg)

    def select(self, msg):
        now = time.monotonic()
        stale = now - self.motion.last_source >= TIMEOUT
        if self.request == "patrol_run" and stale:
            self.patrol.interrupted = True
            self.patrol.reason = "Dashboard timeout"
        if msg.data != self.request or stale:
            self.gate.close()
            if self.navigation in ("slam", "map"):
                if self.request != msg.data:
                    self.navigator.change(msg.data)
                elif stale:
                    self.navigator.fail("Dashboard timeout")
            self.blaster.lock()
            self.send()
            if msg.data not in ("patrol_run", "patrol_pause"):
                self.patrol.reset()
            self.patrol.last = None
        self.request = msg.data
        # All non-manual sources keep manual axes and blaster locked.
        self.motion.select(msg.data, now)

    def keyboard(self, msg):
        self.motion.keyboard((msg.linear.x, msg.linear.y, msg.angular.z), time.monotonic())

    def tick(self):
        now = time.monotonic()
        blocked = self.check(now)
        if (self.count_publishers("teleop/source") != 1 or
                self.count_publishers("teleop/keyboard") != 1):
            blocked = "Waiting for a single dashboard"
        if self.motion.source == "xbox" and self.pad is None:
            self.pad = Gamepad()
        pad = self.pad.read_full() if self.motion.source == "xbox" and not blocked else None
        now = time.monotonic()
        if self.motion.source == "xbox" and now - self.motion.last_poll >= TIMEOUT:
            self.blaster.lock()
        self.blaster.tick(now, blocked, pad)
        if self.navigation in ("slam", "map") and self.request.startswith(("goal|", "route|")):
            values, status = self.navigator.sample(now, blocked)
        elif self.navigation in ("slam", "map") and self.request == "patrol_run":
            values, status = ZERO, "Nav stopped · Wegpunkte fehlen"
        elif self.request in ("observe", "patrol_idle", "patrol_pause", "patrol_run"):
            if not blocked and now - self.motion.last_source >= TIMEOUT:
                blocked = "Dashboard timeout"
            stamp = None
            if self.sim_stamp is not None:
                sec, ns = self.sim_stamp
                stamp = sec + ns * 1e-9
            if self.request == "patrol_run":
                blocked = blocked or self.sensors.fault(now)
                if blocked == "Simulationszeit zurückgesetzt":
                    self.patrol.reset()
            values, status = self.patrol.sample(
                self.request, stamp, blocked, self.sensors.pose, self.sensors.points)
        elif blocked:
            values, status = self.motion.stop(blocked)
        else:
            values, status = self.motion.sample(now, pad.drive if pad else None)
        self.send(values)
        if status != getattr(self, "_status", None) or now >= self._next_status:
            self._status, self._next_status = status, now + 0.5
            self.status.publish(String(data=status))

    def close(self):
        if rclpy.ok():
            self.blaster.lock()
            self.send()
            if self.navigation in ("slam", "map"):
                self.navigator.cancel()
        if self.pad:
            self.pad.close()


def main():
    """Stop cleanly on window close or launcher shutdown."""
    # Keep the publisher alive until close() has issued the final zero command.
    stopping = False

    def request_stop(*_):
        nonlocal stopping
        stopping = True

    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    node = ManualDrive()
    try:
        while rclpy.ok() and not stopping:
            rclpy.spin_once(node, timeout_sec=0.1)
    finally:
        try:
            node.close()
        finally:
            node.destroy_node()
            rclpy.try_shutdown()
