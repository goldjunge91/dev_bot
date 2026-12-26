"""Opt-in Gazebo integration. Run with the headless dashboard mux, no second UI."""

import math
import os
from pathlib import Path
import threading
import time

import pytest


@pytest.mark.skipif(os.environ.get("GUBOT_NAV_E2E") not in ("slam", "map"),
                    reason="Needs a dedicated Gazebo/Nav2 instance")
def test_nav_in_gazebo():
    import cv2
    from cv_bridge import CvBridge
    from nav_msgs.msg import Odometry
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
    import rclpy
    from robot_dashboard.dashboard_node import DashboardNode, MainWindow, RosBridge
    from robot_dashboard.manual_drive import ManualDrive

    # Do file I/O and OpenCV conversion before enabling the Qt heartbeat.
    example = Path("/usr/share/matplotlib/mpl-data/sample_data/grace_hopper.jpg")
    fixture = (CvBridge().cv2_to_imgmsg(cv2.imread(str(example)), "bgr8")
               if example.exists() else None)
    mode = os.environ["GUBOT_NAV_E2E"]
    assert os.environ["ROS_LOCALHOST_ONLY"] == "1"
    assert os.environ["QT_QPA_PLATFORM"] == "offscreen"
    app = QApplication.instance() or QApplication([])
    rclpy.init(args=["--ros-args", "-p", "use_sim_time:=true", "-p", "navigation:=" + mode,
                     "-p", "encodings_path:=/dev/null/no_profiles"])
    bridge = RosBridge()
    dash = DashboardNode(bridge)
    worker = ManualDrive()
    window = MainWindow(dash, bridge)
    bridge.teleopStatusUpdate.connect(lambda s: print(s, flush=True)
                                      if s.startswith("Nav stopped") else None)
    window.show()
    window.activateWindow()
    panel = window.map_panel
    grid = panel.grid
    camera = window.camera
    speeds = []
    dash.create_subscription(Odometry, "odometry/wheels", lambda msg: speeds.append(
        math.hypot(msg.twist.twist.linear.x, msg.twist.twist.linear.y)), 1)
    executor = rclpy.executors.SingleThreadedExecutor()
    executor.add_node(worker)
    executor.add_node(dash)
    done = threading.Event()

    def spin():
        while not done.is_set():
            executor.spin_once(timeout_sec=0.05)

    thread = threading.Thread(target=spin, daemon=True)
    thread.start()

    def until(check, timeout=20):
        deadline = time.monotonic() + timeout
        while not check() and time.monotonic() < deadline:
            QTest.qWait(30)
        assert check(), (window.teleop_status_label.text(), worker.request, worker.navigator.terminal,
                         window.pause_reason, panel.message.text(), grid.pose, bool(grid.grid),
                         speeds[-3:], worker.check(time.monotonic()))

    def click(button):
        assert button.isEnabled(), button.text()
        QTest.mouseClick(button, Qt.LeftButton)

    def point(x, y):
        QTest.mouseClick(grid, Qt.LeftButton, pos=grid.pixel((x, y)).toPoint())

    def stopped():
        return len(speeds) > 5 and max(speeds[-5:]) < 0.02 and not worker.gate.active

    try:
        until(lambda: worker.motion.ready and window.isActiveWindow(), 35)
        click(window.modes.buttons["map"])
        until(lambda: grid.grid and grid.pose and worker.request == "map_idle" and
              worker.navigator.client.server_is_ready(), 50)
        print(mode, "map", grid.grid.info.width, grid.grid.info.height, grid.pose, flush=True)
        if mode == "slam":
            until(panel.save.isEnabled)
            click(panel.save)
            until(lambda: not panel.busy)
            assert panel.message.text().startswith("Gespeichert"), panel.message.text()
            print(panel.message.text(), flush=True)
        else:
            panel.files.setCurrentText("obstacles")
            until(panel.load.isEnabled)
            click(panel.load)
            until(lambda: not panel.busy)
            assert panel.message.text().startswith("Geladen"), panel.message.text()
            print(panel.message.text(), flush=True)
        until(lambda: grid.pose and stopped())
        # Aim along the beam towards the barrel in obstacles.world. Open
        # space beyond a return is unknown in a fresh SLAM map.
        point(0.0, 0.0)
        point(0.65, 0.15)
        assert len(grid.points) == 2, (panel.message.text(), grid.points)
        if os.environ.get("GUBOT_NAV_CAPTURE"):
            window.grab().save(os.environ["GUBOT_NAV_CAPTURE"])
        click(panel.go)
        until(lambda: speeds[-1] > 0.05 or not panel.running)
        assert panel.running, panel.message.text()
        until(lambda: stopped() and not panel.running, 50)
        assert "erreicht" in panel.message.text(), panel.message.text()
        assert grid.pose[0] > 0.35
        print("Single goal reached", grid.pose, flush=True)
        click(window.modes.buttons["patrol"])
        until(lambda: camera.fresh() and camera.start.isEnabled())
        click(camera.start)
        until(lambda: speeds[-1] > 0.05 and worker.gate.active)
        assert worker.blaster.animation.mode == "Locked"
        click(camera.start)
        until(lambda: worker.request == "patrol_pause" and stopped())
        click(camera.start)
        until(lambda: worker.gate.active and speeds[-1] > 0.05)
        if fixture is not None:
            sightings = []

            def record(*args):
                if camera.faces.text() == "Unbekannt":
                    sightings.append((window.patrol_state, worker.blaster.animation.mode))

            bridge.cameraUpdate.connect(record)
            # Replace one accepted frame locally. Never enqueue a second job
            # over a busy detector or bypass the camera freshness checks.
            submit = dash.camera.submit

            def substitute_once(msg, generation, started):
                dash.camera.submit = submit
                submit(fixture, generation, started)

            dash.camera.submit = substitute_once
            until(lambda: sightings)
            assert sightings[0] == ("run", "Locked"), window.pause_reason
            print("Local test face detected during Nav2 patrol", flush=True)
        until(lambda: worker.navigator.index == 1, 45)
        assert camera.fresh() and worker.blaster.animation.mode == "Locked"
        until(lambda: worker.navigator.index == 0 and worker.gate.active, 45)
        print("Patrol lap complete", grid.pose, flush=True)
        # Override the local protective scan only. No synthetic scan on DDS.
        original = worker.sensors

        class ProtectiveScan:
            points = [(0.35, 0.0)]

            def __getattr__(self, attr):
                return getattr(original, attr)

        worker.sensors = ProtectiveScan()
        try:
            until(lambda: stopped() and window.patrol_state == "pause")
            assert window.pause_reason == "Hindernis im Schutzbereich"
        finally:
            worker.sensors = original
        until(lambda: worker.request == "patrol_pause" and camera.start.isEnabled())
        click(camera.start)
        until(lambda: worker.gate.active and speeds[-1] > 0.05)
        print("Protective stop and explicit resume", flush=True)
        window.teleop_timer.stop()
        until(lambda: stopped() and window.patrol_state == "pause")
        assert window.pause_reason == "Dashboard timeout"
        window.teleop_timer.start()
        until(lambda: worker.request == "patrol_pause")
        click(camera.start)
        until(lambda: worker.gate.active and speeds[-1] > 0.05)
        QTest.keyClick(window, Qt.Key_K)
        until(lambda: worker.request == "stop" and stopped())
        assert not camera.start.isEnabled()
        click(window.re_enable_btn)
        until(lambda: worker.request == "patrol_idle" and stopped())
        print("Heartbeat loss and stop latched", flush=True)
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
        app.processEvents()
