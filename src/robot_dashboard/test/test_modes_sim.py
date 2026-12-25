"""Opt-in dashboard test on a dedicated Gazebo instance with the camera enabled."""

import os
import threading
import time
from pathlib import Path

import pytest


@pytest.mark.skipif(os.environ.get("GUBOT_MODES_E2E") != "1", reason="Needs isolated Gazebo")
def test_modes_in_gazebo():
    import cv2
    import rclpy
    from cv_bridge import CvBridge
    from nav_msgs.msg import Odometry
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
    from robot_dashboard.dashboard_node import DashboardNode, MainWindow, RosBridge
    from robot_dashboard.manual_drive import ManualDrive

    assert os.environ["ROS_LOCALHOST_ONLY"] == "1"
    assert os.environ["QT_QPA_PLATFORM"] == "offscreen"
    app = QApplication.instance() or QApplication([])
    rclpy.init(args=["--ros-args", "-p", "use_sim_time:=true",
                     "-p", "encodings_path:=/dev/null/no_profiles"])
    bridge = RosBridge()
    dash = DashboardNode(bridge)
    worker = ManualDrive()
    window = MainWindow(dash, bridge)
    window.show()
    window.activateWindow()
    camera = window.camera
    odom = []
    dash.create_subscription(Odometry, "odometry/wheels", lambda m: odom.append(
        (m.twist.twist.linear.x, m.twist.twist.angular.z)), 1)
    executor = rclpy.executors.SingleThreadedExecutor()
    executor.add_node(worker)
    executor.add_node(dash)
    done = threading.Event()

    def spin():
        while not done.is_set():
            executor.spin_once(timeout_sec=0.05)

    thread = threading.Thread(target=spin, daemon=True)
    thread.start()

    def until(check, timeout=10):
        deadline = time.monotonic() + timeout
        while not check() and time.monotonic() < deadline:
            QTest.qWait(25)
        if not check():
            print("pause reason", window.pause_reason, flush=True)
        assert check(), (window.mode, window.patrol_state, worker.request,
                         window.teleop_status_label.text(), camera.view.text(),
                         worker.patrol.elapsed, odom[-3:])

    def click(button):
        assert button.isEnabled(), button.text()
        QTest.mouseClick(button, Qt.LeftButton)

    def mode(name):
        click(window.modes.buttons[name])
        assert window.mode == name

    def stationary():
        return odom and max(map(abs, odom[-1])) < 0.02

    def drive_until(check):
        # An overloaded WSL host can stall the entire simulator. Validate the
        # resulting stop and explicitly click Resume after fresh feedback.
        for attempt in range(3):
            until(lambda: check() or window.patrol_state == "pause", 30)
            if window.patrol_state != "pause":
                return
            print("Interrupted", window.pause_reason, flush=True)
            assert window.pause_reason in ("Waiting for simulation clock", "Kamerabild veraltet")
            until(lambda: stationary() and camera.start.isEnabled() and
                  time.monotonic() - worker.last_clock < 0.15)
            assert worker.request == "patrol_pause"
            click(camera.start)
        pytest.fail("Repeated simulation stalls")

    try:
        until(lambda: window.isActiveWindow() and worker.motion.ready and odom, 25)
        assert not dash.camera.enabled
        QTest.keyPress(window, Qt.Key_W)
        until(lambda: odom[-1][0] > 0.08)
        mode("observe")
        QTest.keyRelease(window, Qt.Key_W)
        until(stationary)
        until(lambda: camera.fresh() and camera.image is not None, 25)
        assert not window.blaster.isVisible()
        assert worker.blaster.animation.mode == "Locked"
        assert not camera.start.isVisible()
        QTest.keyClick(window, Qt.Key_2)
        assert worker.blaster.animation.mode == "Locked"
        assert not ({"follow_face", "fire_at_face", "patrol_node"} & set(dash.get_node_names()))
        print("Camera", camera.image.size(), camera.faces.text(), flush=True)
        mode("patrol")
        until(lambda: worker.request == "patrol_idle" and camera.start.isEnabled())
        assert stationary()
        click(camera.start)
        until(lambda: worker.patrol.elapsed > 0.6 and odom[-1][0] > 0.08)
        previous = camera.last
        until(lambda: camera.last > previous and odom[-1][0] > 0.08)
        if os.environ.get("GUBOT_MODE_CAPTURE"):
            window.grab().save(os.environ["GUBOT_MODE_CAPTURE"])
        click(camera.start)
        until(lambda: worker.request == "patrol_pause" and stationary())
        elapsed = worker.patrol.elapsed
        stamp = worker.sim_stamp[0]
        until(lambda: worker.sim_stamp[0] > stamp + 5, 35)
        assert worker.patrol.elapsed == elapsed and stationary() and camera.fresh()
        click(camera.start)
        until(lambda: odom[-1][0] > 0.08)
        assert not worker.patrol.phase.turning
        drive_until(lambda: worker.patrol.phase.turning and odom[-1][1] > 0.2)
        assert camera.fresh()
        drive_until(lambda: worker.patrol.phase.leg_index == 1 and odom[-1][0] > 0.08)
        print("Pause, resume and turn OK", odom[-1], flush=True)
        # A single local fixture goes through the same preview worker as the camera.
        # No fixture data, names or detections are sent onto the ROS graph.
        example = Path("/usr/share/matplotlib/mpl-data/sample_data/grace_hopper.jpg")
        if example.exists():
            fixture = CvBridge().cv2_to_imgmsg(cv2.imread(str(example)), "bgr8")
            sightings = []

            def record_face(*args):
                if camera.faces.text() == "Unbekannt":
                    sightings.append((window.patrol_state, worker.blaster.animation.mode))

            bridge.cameraUpdate.connect(record_face)
            dash.camera.submit(fixture, dash.camera.generation, time.monotonic())
            until(lambda: sightings)
            assert sightings[0] == ("run", "Locked")
            assert not stationary()
            print("Example face visible during patrol with blaster locked", flush=True)
        if os.environ.get("GUBOT_FULL_SQUARE") == "1":
            for leg in (1, 2, 3):
                drive_until(lambda: worker.patrol.phase.leg_index == leg and
                            worker.patrol.phase.turning and odom[-1][1] > 0.2)
                assert camera.fresh() and worker.blaster.animation.mode == "Locked"
                drive_until(lambda: worker.patrol.phase.leg_index == (leg + 1) % 4 and
                            odom[-1][0] > 0.08)
            print("Four sides and turns complete, next lap started", flush=True)
        click(camera.stop)
        until(lambda: worker.request == "patrol_idle" and stationary())
        assert worker.patrol.elapsed == 0
        click(camera.start)
        until(lambda: odom[-1][0] > 0.08)
        # Inject a central obstacle only in the test worker. The real scan
        # subscriber continues updating, with no synthetic ROS publications.
        original = worker.sensors

        class BlockedPath:
            points = [(0.45, 0.0)]
            fault = original.fault

            @property
            def pose(self):
                return original.pose

        worker.sensors = BlockedPath()
        try:
            until(lambda: window.patrol_state == "pause" and stationary())
            assert window.pause_reason == "Fahrweg blockiert"
        finally:
            worker.sensors = original
        until(lambda: worker.request == "patrol_pause" and camera.start.isEnabled())
        assert stationary()
        print("Injected obstacle stopped Gazebo; explicit resume required", flush=True)
        click(camera.start)
        until(lambda: odom[-1][0] > 0.08)
        dash.camera.enable(False)
        until(lambda: window.patrol_state == "pause" and stationary())
        assert not camera.start.isEnabled()
        dash.camera.enable(True)
        until(camera.start.isEnabled)
        assert stationary()
        click(camera.start)
        until(lambda: odom[-1][0] > 0.08)
        window.teleop_timer.stop()
        until(lambda: window.patrol_state == "pause" and stationary())
        assert window.pause_reason == "Dashboard timeout"
        window.teleop_timer.start()
        until(lambda: window.patrol_state == "pause" and stationary())
        click(camera.start)
        until(lambda: odom[-1][0] > 0.08)
        QTest.keyClick(window, Qt.Key_K)
        until(lambda: worker.request == "stop" and stationary())
        assert not camera.start.isEnabled()
        click(window.re_enable_btn)
        until(lambda: worker.request == "patrol_idle" and camera.start.isEnabled())
        assert stationary()
        click(camera.start)
        until(lambda: odom[-1][0] > 0.08)
        mode("manual")
        until(lambda: worker.motion.ready and stationary() and not dash.camera.enabled)
        assert window.blaster.isVisible()
    finally:
        window.close()
        QTest.qWait(100)
        done.set()
        thread.join(2)
        executor.shutdown()
        worker.close()
        worker.destroy_node()
        dash.destroy_node()
        rclpy.try_shutdown()
