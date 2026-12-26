#!/usr/bin/env python3
"""
Nerf Control Node - High-Level Launcher Control
================================================
Bietet High-Level ROS2 Interface für Nerf Launcher

Services:
- nerf/fire (Trigger) - Meldet ausschließlich die lokale Befehlsübergabe

Topics (Subscribed):
- nerf/tilt (std_msgs/Float64) - Normalisierte Tilt-Position [0.0-1.0]
  * 0.0 = Unten (tilt_min rad, Joint-Space)
  * 0.5 = Horizontal (0.0 rad)
  * 1.0 = Oben (tilt_max rad)

Topics (Published):
- trigger_controller/commands - Tilt Servo Position (Radiant)
- pusher_controller/commands - Pusher Servo Geschwindigkeit

Alle Topic-/Service-Namen sind relativ — Namespacing/Remapping erfolgt im
Launch-File (siehe ros2_communication.md).

Schuss-Sequenz:
    Die komplette Sequenz wird an die Firmware-FSM delegiert.
    Der ROS2-Node sendet nur den SHOT-Befehl über den Pusher-Controller.
    Die FSM steuert autonom: SPINNING_UP → PUSHING → BRAKING → COOLDOWN → ARMED
"""

import math
import signal
import time

import rclpy
from rclpy.qos import qos_profile_sensor_data
from rclpy.signals import SignalHandlerOptions
from sensor_msgs.msg import JointState
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Float64, Float64MultiArray
from std_srvs.srv import Trigger


class NerfControlNode(Node):
    def __init__(self):
        super().__init__("nerf_control_node")

        self.declare_parameter("auto_arm", False)
        self.auto_arm = self.get_parameter("auto_arm").value

        # Flywheel-Power (%) für den SHOT-Befehl an die Firmware-FSM.
        self.declare_parameter("shot_power", 10.0)
        self.shot_power = self.get_parameter("shot_power").value

        # Physikalische Tilt-Grenzen in Joint-Space (rad) = trigger_joint
        # URDF-Limits; gilt für Sim UND echte Hardware (NerfSystem clampt
        # zusätzlich auf dieselbe Range — einzige Quelle der Wahrheit ist
        # das URDF, dies hier ist nur der Software-Default).
        self.declare_parameter("tilt_min", -0.52)
        self.declare_parameter("tilt_max", 0.52)
        self.tilt_min = self.get_parameter("tilt_min").value
        self.tilt_max = self.get_parameter("tilt_max").value

        # Grundstellung beim Start: normalisiert [0.0-1.0], gleiche Skala wie
        # nerf/tilt (0.0=unten, 0.5=horizontal, 1.0=oben). Default horizontal
        # statt "voll oben" — ein Launcher, der beim Hochfahren immer erst
        # steil nach oben fährt, ist unpraktisch/unerwartet.
        self.declare_parameter("init_tilt_norm", 0.5)
        self.init_tilt_norm = self.get_parameter("init_tilt_norm").value

        # Publishers: Steuern Hardware-Controller
        # Queue Size 10 = Puffert max. 10 Befehle, alte werden verworfen
        self.trigger_pub = self.create_publisher(
            Float64MultiArray,
            "trigger_controller/commands",
            10,  # Tilt Servo
        )
        self.pusher_pub = self.create_publisher(
            Float64MultiArray,
            "pusher_controller/commands",
            10,  # Pusher Servo (löst SHOT in Hardware-Interface aus)
        )
        self.arming_pub = self.create_publisher(
            Float64MultiArray,
            "arming_controller/commands",
            10,  # System Arming (Hardware Freigabe)
        )

        # Subscribers: Empfängt Tilt-Befehle
        # Queue Size 10 = Puffert eingehende Nachrichten
        self.create_subscription(Float64, "nerf/tilt", self.tilt_callback, 10)

        self.last_enabled = -math.inf
        self.create_subscription(JointState, "joint_states", self.feedback, qos_profile_sensor_data)

        self.create_service(Trigger, "nerf/fire", self.fire_callback)

        self.get_logger().info("Nerf Control Node Started")

        # Initialisierungs-Timer (einmalig nach 1s)
        self.init_timer = self.create_timer(1.0, self.init_callback)

        # Reset-Timer für fire_callback: einmalig angelegt und deaktiviert,
        # bei jedem Schuss per reset() neu gestartet. Vermeidet einen neuen
        # Timer (+ Leak, da destroy_timer() nie aufgerufen wurde) pro Schuss.
        self._reset_timer = self.create_timer(0.5, self._reset_pusher)
        self._reset_timer.cancel()

    def feedback(self, msg):
        # The drive manager also publishes JointState, without the optional module.
        joint = "system_arming_joint"
        if joint not in msg.name:
            return
        i = msg.name.index(joint)
        valid = (msg.name.count(joint) == 1 and i < len(msg.position)
                 and math.isfinite(msg.position[i]) and 0.5 < msg.position[i] <= 1.0)
        self.last_enabled = time.monotonic() if valid else -math.inf

    def init_callback(self):
        """
        Fordert die Grundstellung nur in Gazebo an
        (init_tilt_norm, Default: horizontal). Läuft nur einmal.
        """
        target_phys = self._norm_to_phys(self.init_tilt_norm)
        if self.get_parameter("use_sim_time").value:
            self.trigger_pub.publish(Float64MultiArray(data=[target_phys]))
            self.get_logger().info("Simulated tilt requested, position unverified.")
        else:
            self.get_logger().info("Hardware tilt unknown. No startup movement requested.")

        if self.auto_arm:
            self.get_logger().warn("AUTO-ARMING the system (Hardware Enable)...")
            cmd_arm = Float64MultiArray()
            cmd_arm.data = [1.0]
            self.arming_pub.publish(cmd_arm)
        else:
            self.get_logger().info("No automatic enable requested.")

        # Timer zerstören damit er nur einmal läuft (cancel() allein hält
        # das Timer-Objekt am Leben, ohne dass es je wieder feuert)
        self.init_timer.cancel()
        self.destroy_timer(self.init_timer)


    def _norm_to_phys(self, norm):
        """Mappt einen normalisierten Tilt-Wert [0.0-1.0] auf Joint-Space rad.

        0.0 = Unten (tilt_min rad), 0.5 = Horizontal (0.0 rad),
        1.0 = Oben (tilt_max rad).
        """
        norm = max(0.0, min(1.0, norm))
        return self.tilt_min + (norm * (self.tilt_max - self.tilt_min))

    def tilt_callback(self, msg):
        """
        Akzeptiert einen normalisierten Tilt-Wert [0.0 - 1.0]

        Beispiel:
        - msg.data = 0.0 → Launcher zeigt nach unten
        - msg.data = 1.0 → Launcher zeigt nach oben
        """
        target_phys = self._norm_to_phys(msg.data)

        cmd = Float64MultiArray()
        cmd.data = [target_phys]
        self.trigger_pub.publish(cmd)
        self.get_logger().debug(f"Tilt Command: {msg.data} -> Physical: {target_phys:.2f}")

    def fire_callback(self, request, response):
        """
        Service Callback: Löst einen Schuss über die Firmware-FSM aus.

        Sendet pusher_vel = shot_power (Parameter, Default 10.0 %), was im
        Hardware-Interface (nerf_system.cpp) als SHOT-Befehl an die
        Firmware-FSM weitergeleitet wird.
        Die FSM steuert die komplette Sequenz autonom:
        SPINNING_UP → PUSHING → BRAKING → COOLDOWN → ARMED

        WICHTIG: Kein time.sleep()! Die Firmware übernimmt das Timing.
        """
        # Reject stale broadcaster data even if /clock stalls. The hardware
        # interface separately enforces serial STATUS freshness.
        response.success = False
        if self.pusher_pub.get_subscription_count() != 1:
            response.message = "Expected exactly one connected controller"
            return response
        if time.monotonic() - self.last_enabled >= 0.25:
            response.message = "Inhibited or no fresh enable feedback"
            return response
        if not self._reset_timer.is_canceled():
            response.message = "Previous command still pending"
            return response

        # Sende Schuss-Befehl über Pusher-Controller
        # pusher_vel > 0 löst "SHOT <shot_power>" im Hardware-Interface aus
        cmd_push = Float64MultiArray()
        cmd_push.data = [self.shot_power]
        self.pusher_pub.publish(cmd_push)

        # Reset Pusher-Command nach kurzer Zeit (wiederverwendeter Timer,
        # siehe __init__ — kein neuer Timer pro Schuss)
        self._reset_timer.reset()

        response.success = True
        response.message = "Published to ROS only. Device execution unconfirmed."
        return response

    def _reset_pusher(self):
        """Setzt den Pusher-Command zurück auf 0 und deaktiviert den Reset-Timer."""
        cmd = Float64MultiArray()
        cmd.data = [0.0]
        self.pusher_pub.publish(cmd)
        self._reset_timer.cancel()
        self.get_logger().info("FIRE: Pusher command reset")


def main(args=None):
    # On Humble a signal may shut down the context while spin constructs
    # its wait set. Leave shutdown to this thread after the callback returns.
    stopping = False

    def request_stop(*_):
        nonlocal stopping
        stopping = True

    rclpy.init(args=args, signal_handler_options=SignalHandlerOptions.NO)
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    node = NerfControlNode()
    try:
        while not stopping and rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.1)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
