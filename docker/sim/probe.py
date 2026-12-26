"""Passive simulation readiness checks and an isolated Xvfb integration test."""
from contextlib import closing
import math
import re
import signal
import subprocess
import sys
import tempfile
import time

from controller_manager_msgs.srv import ListControllers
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
        # The final simulation spawner starts after the drive controllers.
        # Do not stop Gazebo while its load_controller call is still in flight.
        services = {
            "active Nav2 controller": (
                node.create_client(GetState, "/controller_server/get_state"),
                GetState.Request, lambda r: r.current_state.label == "active"),
            "active simulated flywheels": (
                node.create_client(ListControllers, "/controller_manager/list_controllers"),
                ListControllers.Request,
                lambda r: any(c.name == "sim_flywheels" and c.state == "active"
                              for c in r.controller)),
        }
        pending.update(services)
        retry = 0

    while time.monotonic() < deadline:
        if gui and process.poll() is not None:
            raise RuntimeError("GUI launch terminated early")
        rclpy.spin_once(node, timeout_sec=0.25)
        if gui and time.monotonic() >= retry:
            for name, (client, request, ready) in services.items():
                if name not in pending or not client.service_is_ready():
                    continue
                future = client.call_async(request())
                rclpy.spin_until_future_complete(node, future, timeout_sec=3)
                if not future.done():
                    client.remove_pending_request(future)
                    future.cancel()
                elif ready(future.result()):
                    pending.remove(name)
            retry = time.monotonic() + 1
        if not pending and expected.issubset(node.get_node_names()):
            print("Simulation ready", flush=True)
            return
    raise RuntimeError(f"Missing: {pending | (expected - set(node.get_node_names()))}")


def close_rviz():
    """Request a normal Qt close on the test's private Xvfb display."""
    from Xlib import X, XK, display, protocol
    from Xlib.ext import xtest

    with closing(display.Display()) as screen:
        for window in screen.screen().root.query_tree().children:
            if window.get_attributes().map_state != X.IsViewable:
                continue
            if not any("rviz" in name.lower() for name in window.get_wm_class() or ()):
                continue
            window.send_event(protocol.event.ClientMessage(
                window=window, client_type=screen.intern_atom("WM_PROTOCOLS"),
                data=(32, [screen.intern_atom("WM_DELETE_WINDOW"), X.CurrentTime, 0, 0, 0])))
            screen.sync()
            # Qt can mark the layout as changed when sizing it to Xvfb.
            # Discard this disposable layout in RViz's own save dialog.
            answered = False
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                children = screen.screen().root.query_tree().children
                if window not in children:
                    return
                if not answered:
                    for child in children:
                        if child.get_wm_transient_for() != window:
                            continue
                        child.set_input_focus(X.RevertToParent, X.CurrentTime)
                        for key in ("Tab", "Return"):
                            code = screen.keysym_to_keycode(XK.string_to_keysym(key))
                            xtest.fake_input(screen, X.KeyPress, code)
                            xtest.fake_input(screen, X.KeyRelease, code)
                        screen.sync()
                        answered = True
                        break
                time.sleep(0.25)
            raise RuntimeError("RViz window did not close")
    raise RuntimeError("No visible RViz window")


def stop_gui(launch):
    if launch.poll() is not None:
        return
    try:
        # Stop the private server before signaling the Ruby wrapper.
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


def gui_test():
    with tempfile.TemporaryFile(mode="w+t") as log:
        launch = subprocess.Popen(["/entrypoint", "gui"], stdout=log, stderr=subprocess.STDOUT)
        try:
            check(launch)
            close_rviz()
        finally:
            stop_gui(launch)
            log.seek(0)
            output = log.read()
            print(output, flush=True)
        for process in ("rviz2", "manual_drive", "robot_dashboard"):
            if not re.search(rf"\[{process}-\d+\]: process has finished cleanly", output):
                raise RuntimeError(f"Unclean shutdown: {process}")


if __name__ == "__main__":
    rclpy.init(args=[])
    try:
        if "--gui" in sys.argv:
            gui_test()
        else:
            check(None)
    finally:
        if rclpy.ok():
            rclpy.shutdown()
