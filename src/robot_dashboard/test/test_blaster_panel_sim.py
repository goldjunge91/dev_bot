"""Opt-in UI test against a dedicated headless Gubot Gazebo instance."""

import math
import os
import threading
import time

import pytest


@pytest.mark.skipif(os.environ.get("GUBOT_PANEL_E2E") != "1", reason="Needs isolated Gazebo")
def test_panel_in_gazebo():
    import rclpy
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
    from sensor_msgs.msg import JointState

    from robot_dashboard.dashboard_node import DashboardNode, MainWindow, RosBridge
    from robot_dashboard.gamepad import Gamepad, GamepadSample
    from robot_dashboard.manual_drive import ManualDrive

    assert os.environ["ROS_LOCALHOST_ONLY"] == "1"
    assert os.environ["QT_QPA_PLATFORM"] == "offscreen"
    app = QApplication.instance() or QApplication([])
    rclpy.init(args=["--ros-args", "-p", "use_sim_time:=true"])
    bridge = RosBridge()
    dash = DashboardNode(bridge)
    worker = ManualDrive()
    window = MainWindow(dash, bridge)
    window.show()
    window.activateWindow()
    panel = window.blaster
    joints = {}
    states = []
    bridge.blasterUpdate.connect(lambda report: states.append(report.partition("|")[0]))
    dash.create_subscription(
        JointState, "joint_states", lambda m: joints.update(zip(m.name, m.position)), 1
    )
    executor = rclpy.executors.SingleThreadedExecutor()
    executor.add_node(worker)
    executor.add_node(dash)
    finished = threading.Event()

    def spin():
        while not finished.is_set():
            executor.spin_once(timeout_sec=0.1)

    thread = threading.Thread(target=spin, daemon=True)
    thread.start()

    def until(check, timeout=8):
        end = time.monotonic() + timeout
        while not check() and time.monotonic() < end:
            QTest.qWait(25)
        assert check(), (panel.state, states[-10:], joints)

    def click(button):
        assert button.isEnabled(), (button.text(), panel.state)
        QTest.mouseClick(button, Qt.LeftButton)

    def key(code):
        QTest.keyClick(window, code)
        QTest.qWait(80)

    try:
        until(lambda: worker.motion.ready and panel.enable.isEnabled()
              and window.isActiveWindow(), 18)
        assert worker.blaster.model == "" and not panel.shot.isEnabled()
        assert abs(joints["system_arming_joint"]) < 0.01
        key(Qt.Key_Space)
        # Discovery can briefly lock motion as well as the blaster. Neither
        # interlock may allow the animation before explicit enable.
        assert panel.state in ("Locked", "Motion locked")
        assert not worker.blaster.running
        until(lambda: worker.motion.ready and panel.enable.isEnabled())
        key(Qt.Key_2)
        until(panel.shot.isEnabled)
        # A previous test may have stopped with the simulated joint tilted.
        key(Qt.Key_C)
        until(lambda: abs(joints["trigger_joint"]) < 0.01)
        key(Qt.Key_T)
        until(lambda: joints["trigger_joint"] > 0.035)
        key(Qt.Key_G)
        until(lambda: abs(joints["trigger_joint"]) < 0.01)
        key(Qt.Key_R)
        until(lambda: "55%" in panel.speed.text())
        key(Qt.Key_F)
        until(lambda: "50%" in panel.speed.text())
        key(Qt.Key_V)
        until(lambda: panel.state == "Wheel test")
        key(Qt.Key_1)
        until(lambda: panel.state == "Locked" and not worker.blaster.running)
        key(Qt.Key_2)
        until(panel.shot.isEnabled)
        key(Qt.Key_T)
        key(Qt.Key_C)
        until(lambda: panel.slider.value() == 0)
        QTest.keyPress(window, Qt.Key_W)
        assert window.motion_safety.velocity()[0] > 0
        key(Qt.Key_Space)
        assert window.motion_safety.velocity()[0] == 0
        QTest.keyRelease(window, Qt.Key_W)
        until(lambda: panel.state == "Spin-up")
        key(Qt.Key_K)
        until(lambda: panel.state == "Motion locked" and not worker.blaster.running)
        key(Qt.Key_2)
        assert not panel.shot.isEnabled()
        # Wait for the worker to observe both sides of the stop transition.
        # A queued panel state alone can predate the change of drive source.
        until(lambda: worker.request == "stop" and not worker.motion.ready)
        click(window.re_enable_btn)
        until(lambda: worker.request == "keyboard" and worker.motion.ready
              and panel.enable.isEnabled())
        click(panel.enable)
        until(panel.shot.isEnabled)
        panel.slider.setValue(120)
        until(lambda: abs(math.degrees(joints["trigger_joint"]) - 12) < 0.5)
        print("tilt", panel.actual.text(), joints, flush=True)
        QTest.qWait(350)
        if os.environ.get("GUBOT_PANEL_CAPTURE"):
            window.grab().save(os.environ["GUBOT_PANEL_CAPTURE"])
        click(panel.center)
        until(lambda: abs(joints["trigger_joint"]) < 0.01)
        before = joints.copy()
        click(panel.shot)
        until(lambda: "Pusher" in states and panel.state == "Ready", 12)
        QTest.qWait(250)
        print("shot", states[-12:], joints, flush=True)
        assert joints["flywheel_left_joint"] > before["flywheel_left_joint"] + 1
        assert joints["flywheel_right_joint"] < before["flywheel_right_joint"] - 1
        assert joints["dart_pusher_joint"] > before["dart_pusher_joint"] + 1
        assert abs(joints["system_arming_joint"]) < 0.01
        click(panel.wheels)
        until(lambda: panel.state == "Wheel test")
        QTest.qWait(400)
        click(panel.cancel)
        until(lambda: panel.state == "Locked" and not worker.blaster.running)
        QTest.qWait(300)
        stopped = joints.copy()
        QTest.qWait(450)
        assert abs(joints["flywheel_left_joint"] - stopped["flywheel_left_joint"]) < 0.02
        click(panel.enable)
        until(panel.shot.isEnabled)
        click(panel.shot)
        until(lambda: panel.state == "Spin-up")
        click(window.estop_btn)
        until(lambda: panel.state == "Motion locked" and not worker.blaster.running)
        assert not panel.enable.isEnabled()
        click(window.re_enable_btn)
        until(panel.enable.isEnabled)
        assert not panel.shot.isEnabled()
        click(panel.enable)
        until(panel.shot.isEnabled)
        click(panel.wheels)
        until(lambda: panel.state == "Wheel test")
        window.teleop_timer.stop()
        until(lambda: panel.state == "Motion locked" and not worker.blaster.running)
        window.teleop_timer.start()
        until(panel.enable.isEnabled)
        assert not panel.shot.isEnabled()

        # Feed the actual worker from a synthetic controller, never a physical pad.
        from unittest.mock import Mock
        rest = GamepadSample(0, 0, 0, False)
        controller = Mock()
        controller.read.return_value = rest
        worker.pad = Gamepad(_backends=[controller])
        window.xbox_source_btn.setChecked(True)
        until(lambda: worker.motion.source == "xbox" and not worker.blaster.xbox.wait_release)
        assert "LB + RB" in panel.keys.text()
        controller.read.return_value = rest._replace(lb=True, rb=True)
        until(panel.shot.isEnabled)
        controller.read.return_value = rest
        QTest.qWait(200)
        controller.read.return_value = rest._replace(rb=True)
        QTest.qWait(150)
        controller.read.return_value = rest
        until(lambda: joints["trigger_joint"] > 0.035 and panel.slider.value() >= 20)
        controller.read.return_value = rest._replace(rt=1)
        until(lambda: panel.state == "Spin-up")
        controller.read.return_value = rest._replace(rt=1, dpad=True)
        until(lambda: panel.state == "D-pad lock" and not worker.blaster.running)
        controller.read.return_value = rest
        until(panel.enable.isEnabled)
        click(panel.enable)
        until(panel.shot.isEnabled)
        controller.read.return_value = rest._replace(rt=1)
        until(lambda: panel.state == "Spin-up")
        controller.read.return_value = None
        until(lambda: panel.state == "Xbox disconnected" and not worker.blaster.running)
        controller.read.return_value = rest._replace(rt=1)
        until(panel.enable.isEnabled)
        click(panel.enable)
        until(panel.shot.isEnabled)
        QTest.qWait(350)
        assert panel.state == "Ready"
        assert abs(joints["system_arming_joint"]) < 0.01
    finally:
        window.close()
        QTest.qWait(150)
        finished.set()
        thread.join(2)
        executor.shutdown()
        worker.close()
        worker.destroy_node()
        dash.destroy_node()
        rclpy.try_shutdown()
