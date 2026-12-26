"""Passive simulation readiness checks and an isolated Xvfb integration test."""
import math
import signal
import subprocess
import sys
import time

import rclpy
from lifecycle_msgs.srv import GetState
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.qos import qos_profile_sensor_data
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import Image, JointState, LaserScan


def check(process):
    gui = process is not None
    deadline = time.monotonic() + (180 if gui else 8)
    node = rclpy.create_node("simulation_probe")
    pending = set()
    wheels = {prefix + "_wheel_joint" for prefix in ("fl", "fr", "rl", "rr")}
    ticks = set()

    def subscribe(kind, topic, valid):
        pending.add(topic)

        def receive(msg):
            if topic in pending and valid(msg):
                pending.remove(topic)

        node.create_subscription(kind, topic, receive, qos_profile_sensor_data)

    def advancing(msg):
        ticks.add((msg.clock.sec, msg.clock.nanosec))
        return len(ticks) > 1

    subscribe(Clock, "/clock", advancing)
    subscribe(Odometry, "/odometry/filtered", lambda m: math.isfinite(m.pose.pose.position.x))
    subscribe(JointState, "/joint_states", lambda m: wheels.issubset(m.name))
    expected = set()
    if gui:
        subscribe(Image, "/camera/image_raw", lambda m: len(m.data) > 0)
        subscribe(LaserScan, "/scan", lambda m: len(m.ranges) > 0)
        subscribe(OccupancyGrid, "/map", lambda m: len(m.data) > 0)
        # Under Humble the rviz2 executable registers its ROS node as /rviz.
        expected = {"robot_dashboard_node", "rviz", "manual_drive"}
        pending.add("active Nav2 controller")
        client = node.create_client(GetState, "/controller_server/get_state")
        future = None
        retry = 0

    while time.monotonic() < deadline:
        if gui and process.poll() is not None:
            raise RuntimeError("GUI launch terminated early")
        rclpy.spin_once(node, timeout_sec=0.25)
        if "active Nav2 controller" in pending:
            now = time.monotonic()
            if future is not None and future.done():
                if future.result().current_state.label == "active":
                    pending.remove("active Nav2 controller")
                future = None
                retry = now + 1
            elif future is not None and now >= retry:
                # Discovery can precede a reliable reply path during bringup.
                client.remove_pending_request(future)
                future.cancel()
                future = None
            elif future is None and now >= retry and client.service_is_ready():
                future = client.call_async(GetState.Request())
                retry = now + 3
        if not pending and expected.issubset(node.get_node_names()):
            print("Simulation ready", flush=True)
            return
    raise RuntimeError(f"Missing: {pending | (expected - set(node.get_node_names()))}")


if __name__ == "__main__":
    launch = subprocess.Popen(["/entrypoint", "gui"]) if "--gui" in sys.argv else None
    try:
        rclpy.init(args=[])
        check(launch)
    finally:
        if rclpy.ok():
            rclpy.shutdown()
        if launch is not None and launch.poll() is None:
            # Let the private simulator stop its server before signaling the wrapper.
            try:
                subprocess.run(
                    ["ign", "service", "-s", "/server_control",
                     "--reqtype", "ignition.msgs.ServerControl",
                     "--reptype", "ignition.msgs.Boolean", "--timeout", "3000",
                     "--req", "stop: true"], timeout=6, check=True)
                launch.wait(timeout=12)
            except subprocess.TimeoutExpired:
                print("Stopping the remaining GUI processes", flush=True)
            finally:
                if launch.poll() is None:
                    launch.send_signal(signal.SIGINT)
                    launch.wait(timeout=35)
