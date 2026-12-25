"""Visual blaster controls for the Gubot Gazebo model only."""

import math
import time
from xml.etree import ElementTree

from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
from sensor_msgs.msg import JointState
from std_msgs.msg import Float64, Float64MultiArray, String

from .motion import TIMEOUT
from .xbox_sim import XboxBlasterInput

BASE = "gubot_sim/blaster/"
TILT_LIMIT = 0.52
JOINTS = ("trigger_joint", "flywheel_left_joint", "flywheel_right_joint", "dart_pusher_joint")
CONTROLLERS = ("tilt_controller", "sim_flywheels", "shooter_controller")


def model_status(xml):
    """Match the simulated model, including its simulation-only visual joints."""
    try:
        robot = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        return "Invalid model"
    plugins = [p.text for p in robot.findall("ros2_control/hardware/plugin")]
    if plugins != ["gz_ros2_control/GazeboSimSystem"]:
        return "Gazebo only"
    names = {j.get("name") for j in robot.findall("ros2_control/joint")}
    return "" if names.issuperset(JOINTS) else "Blaster not installed"


class Animation:
    """One bounded visual cycle, timed in simulation seconds."""

    def __init__(self):
        self.percent = 50
        self.lock()

    def lock(self):
        self.mode = "Locked"
        self.start = None

    def request(self, action, stamp):
        if action == "lock":
            self.lock()
        elif self.mode == "Locked" and action == "enable":
            self.mode = "Ready"
        elif self.mode == "Ready" and action in ("faster", "slower"):
            self.percent = min(100, max(5, self.percent + (5 if action == "faster" else -5)))
        elif self.mode == "Ready" and action in ("spin", "shot"):
            self.mode = action
            self.start = stamp

    def sample(self, stamp):
        if self.start is None:
            return self.mode, 0.0, 0.0
        elapsed = stamp - self.start
        visual_speed = 16.0 * self.percent / 100
        if elapsed < 0:
            self.lock()
        elif self.mode == "spin" and elapsed < 2.0:
            return "Wheel test", visual_speed, 0.0
        elif self.mode == "shot" and elapsed < 1.6:
            if elapsed < 0.4:
                return "Spin-up", visual_speed, 0.0
            if elapsed < 1.2:
                return "Pusher", visual_speed, math.tau / 0.8
            return "Stopping", 0.0, 0.0
        else:
            self.mode = "Ready"
            self.start = None
        return self.mode, 0.0, 0.0


class BlasterSim:
    """Run separately from Qt so stale input stops even if the UI freezes."""

    def __init__(self, node):
        self.node = node
        self.animation = Animation()
        self.xbox = XboxBlasterInput()
        self.target = None
        self.model = "Waiting for Gazebo"
        self.reason = self.model
        self.last_joint = float("-inf")
        self.last_report = float("-inf")
        self.reported = None
        self.outputs = None
        self.running = False
        self.angle = 0.0
        self.last_stamp = None
        self.status = node.create_publisher(String, BASE + "status", 1)
        node.create_subscription(
            String, "robot_description", self.description,
            QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        node.create_subscription(JointState, "joint_states", self.feedback, qos_profile_sensor_data)
        node.create_subscription(String, BASE + "action", self.action, 1)
        node.create_subscription(Float64, BASE + "tilt", self.tilt, 1)

    def description(self, msg):
        self.lock()
        self.last_joint = float("-inf")
        self.model = model_status(msg.data)
        self.reason = self.model or "Waiting for joints"

    def feedback(self, msg):
        if self.model or not set(JOINTS).issubset(msg.name):
            return
        i = msg.name.index("trigger_joint")
        if i < len(msg.position) and math.isfinite(msg.position[i]):
            self.angle = msg.position[i]
            self.last_joint = time.monotonic()

    def action(self, msg):
        if msg.data == "lock":
            self.lock()
        elif not self.reason and self.last_stamp is not None:
            self.animation.request(msg.data, self.last_stamp)

    def tilt(self, msg):
        self.set_tilt(msg.data)

    def set_tilt(self, angle):
        if self.reason or self.animation.mode != "Ready" or not math.isfinite(angle):
            return
        self.target = min(TILT_LIMIT, max(-TILT_LIMIT, angle))
        self.outputs[0].publish(Float64MultiArray(data=[self.target]))

    def xbox_input(self, pad, now):
        action = self.xbox.sample(pad, now, self.node.motion.require_lb)
        if action == "toggle":
            action = "enable" if self.animation.mode == "Locked" else "lock"
        if action == "lock":
            self.lock()
        elif action in ("up", "down"):
            angle = self.target if self.target is not None else self.angle
            self.set_tilt(angle + (0.05 if action == "up" else -0.05))
        elif action:
            self.animation.request(action, self.last_stamp)

    def velocities(self, speed, push):
        if self.outputs is not None and (speed or push or self.running):
            self.outputs[1].publish(Float64MultiArray(data=[speed, -speed]))
            self.outputs[2].publish(Float64MultiArray(data=[push]))
            self.running = bool(speed or push)

    def lock(self):
        self.xbox.reset()
        self.target = None
        if self.animation.mode != "Locked" and self.outputs is not None and not self.model:
            self.outputs[0].publish(Float64MultiArray(data=[self.angle]))
        self.animation.lock()
        self.velocities(0.0, 0.0)

    def unavailable(self, now, blocked):
        n = self.node
        if self.model:
            return self.model
        if not n.get_parameter("use_sim_time").value or n.count_publishers("robot_description") != 1:
            return "Gazebo only"
        if blocked or now - self.last_joint > 0.5 or n.sim_stamp is None:
            return "Waiting for simulation"
        if n.motion.source == "stop" or now - n.motion.last_source >= TIMEOUT:
            return "Motion locked"
        if self.outputs is None:
            self.outputs = [
                n.create_publisher(Float64MultiArray, name + "/commands", 1)
                for name in CONTROLLERS
            ]
        if any(pub.get_subscription_count() != 1 for pub in self.outputs):
            return "Waiting for controllers"
        return ""

    def tick(self, now, blocked, pad=None):
        self.reason = self.unavailable(now, blocked)
        xbox = self.node.motion.source == "xbox"
        if xbox and not self.reason:
            if pad is None:
                self.reason = "Xbox disconnected"
            elif pad.dpad:
                self.reason = "D-pad lock"
        if self.reason:
            self.lock()
            label = self.reason
        else:
            sec, ns = self.node.sim_stamp
            self.last_stamp = sec + ns * 1e-9
            if xbox:
                self.xbox_input(pad, now)
            label, speed, push = self.animation.sample(self.last_stamp)
            self.velocities(speed, push)
        target = str(math.degrees(self.target)) if xbox and self.target is not None else ""
        report = (label, self.animation.percent, target)
        if self.reported != report or now - self.last_report > 0.25:
            self.reported, self.last_report = report, now
            angle = str(math.degrees(self.angle)) if now - self.last_joint < 0.5 else ""
            self.status.publish(String(data=f"{label}|{angle}|{self.animation.percent}|{target}"))
