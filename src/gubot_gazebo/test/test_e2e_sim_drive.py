# Copyright 2026 goldjunge91
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
E2E-Test: Headless-Sim-Bringup + Seitwaertsfahrt (Mecanum-fdir1-Kanarienvogel).

Startet die komplette Simulation headless, wartet auf /odometry/filtered
(EKF laeuft => Controller + Bridge + Sensorik stehen) und faehrt dann
seitwaerts ueber /cmd_vel_joy. Die Gazebo-Weltposition belegt, dass
die fdir1-Reibungsvektoren der Mecanum-Raeder korrekt sind.

Nur aktiv mit GUBOT_E2E=1 (CMake-Option GUBOT_E2E registriert den Test;
der Modul-Guard schuetzt vor der Root-pytest-Collection).
"""

import os
import re
import subprocess
import time
import unittest
import uuid

import pytest

if os.environ.get("GUBOT_E2E") != "1":
    pytest.skip(
        "E2E-Test nur mit GUBOT_E2E=1 (colcon: -DGUBOT_E2E=ON)",
        allow_module_level=True,
    )

import launch  # noqa: E402
import launch_testing  # noqa: E402
import launch_testing.actions  # noqa: E402
import rclpy  # noqa: E402
from ament_index_python.packages import get_package_share_directory  # noqa: E402
from geometry_msgs.msg import Twist  # noqa: E402
from launch.actions import (  # noqa: E402
    IncludeLaunchDescription, OpaqueFunction, RegisterEventHandler, SetEnvironmentVariable,
    SetLaunchConfiguration,
)
from launch.event_handlers import OnShutdown  # noqa: E402
from launch.launch_description_sources import (  # noqa: E402
    PythonLaunchDescriptionSource,
)
from nav_msgs.msg import Odometry  # noqa: E402
from std_msgs.msg import Bool, Empty  # noqa: E402
from std_srvs.srv import Trigger  # noqa: E402

# WSL2: gz-Start ist langsam, EKF braucht erst Sensor-Daten
SIM_READY_TIMEOUT = 120.0
DRIVE_DURATION = 8.0
DRIVE_RATE_HZ = 20.0
LATERAL_SPEED = 0.3
MIN_LATERAL_DISPLACEMENT = 0.10  # m
MAX_FORWARD_RATIO = 0.5  # |dx| < 0.5 * |dy|
TEST_PARTITION = "gubot_e2e_" + uuid.uuid4().hex


def gazebo_environment():
    return dict(os.environ, IGN_PARTITION=TEST_PARTITION, GZ_PARTITION=TEST_PARTITION)


def world_position():
    """Read the simulated body itself, independent of encoder odometry."""
    raw = subprocess.check_output(
        ["ign", "topic", "-e", "-n", "1", "-t", "/world/default/dynamic_pose/info"],
        env=gazebo_environment(),
        text=True,
        timeout=10,
    )
    body = raw.split('name: "gubot_one"', 1)[1].split("orientation {", 1)[0]
    position = body.split("position {", 1)[1].split("}", 1)[0]
    fields = dict(re.findall(r"([xy]): (\S+)", position))
    return float(fields.get("x", 0)), float(fields.get("y", 0))


def generate_test_description():
    """Startet die Simulation headless ohne Kamera/Nerf-Hardware."""
    sim_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(
                get_package_share_directory("gubot_gazebo"),
                "launch",
                "simulation.launch.py",
            )
        ),
        launch_arguments={
            "headless": "true",
            "rviz": "false",
            "use_camera": "false",
            "use_nerf_hardware": "false",
        }.items(),
    )
    return launch.LaunchDescription([
        SetEnvironmentVariable("IGN_PARTITION", TEST_PARTITION),
        SetEnvironmentVariable("GZ_PARTITION", TEST_PARTITION),
        # Allow discovery and server cleanup on slow WSL hosts before escalation.
        SetLaunchConfiguration("sigterm_timeout", "20"),
        # Both the test runner and gz_sim can request shutdown.
        RegisterEventHandler(OnShutdown(
            on_shutdown=[OpaqueFunction(function=stop_server)], handle_once=True,
        )),
        sim_launch,
        launch_testing.actions.ReadyToTest(),
    ])


class TestSimLateralDrive(unittest.TestCase):
    """Bringup + Seitwaertsfahrt gegen /odometry/filtered."""

    @classmethod
    def setUpClass(cls):
        rclpy.init()
        cls.node = rclpy.create_node("e2e_drive_probe")
        cls.odom_msgs = []
        cls.node.create_subscription(Odometry, "/odometry/filtered", cls.odom_msgs.append, 10)
        cls.cmd_pub = cls.node.create_publisher(Twist, "/cmd_vel_joy", 10)
        cls.stop_pub = cls.node.create_publisher(Empty, "/mecanum_drive_controller/stop", 1)
        cls.dashboard_stop = cls.node.create_publisher(Bool, "/gubot_sim/stop", 10)
        cls.reset_stop = cls.node.create_client(Trigger, "/mecanum_drive_controller/reset_stop")

    @classmethod
    def tearDownClass(cls):
        cls.node.destroy_node()
        rclpy.shutdown()

    def _spin_for(self, duration):
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            rclpy.spin_once(self.node, timeout_sec=0.05)

    def _wait_for_odom(self):
        deadline = time.monotonic() + SIM_READY_TIMEOUT
        while time.monotonic() < deadline:
            rclpy.spin_once(self.node, timeout_sec=0.5)
            if self.odom_msgs:
                return
        self.fail(
            f"Kein /odometry/filtered innerhalb {SIM_READY_TIMEOUT:.0f}s — "
            "Sim-Bringup fehlgeschlagen"
        )

    def test_stop_overrides_active_source_until_explicit_reset_and_neutral(self):
        self._wait_for_odom()
        self.assertTrue(self.reset_stop.wait_for_service(timeout_sec=10))
        self._spin_for(1.0)
        self.assertEqual(self.stop_pub.get_subscription_count(), 1)
        self.assertEqual(self.dashboard_stop.get_subscription_count(), 1)

        def hold(x, duration):
            cmd = Twist()
            cmd.linear.x = x
            deadline = time.monotonic() + duration
            before = len(self.odom_msgs)
            while time.monotonic() < deadline:
                self.cmd_pub.publish(cmd)
                self._spin_for(0.05)
            self.assertGreater(len(self.odom_msgs), before)
            return self.odom_msgs[-1].twist.twist.linear.x

        try:
            self.assertGreater(hold(0.12, 1.5), 0.05)
            self.stop_pub.publish(Empty())
            self.assertLess(abs(hold(0.12, 1.0)), 0.01)
            self.dashboard_stop.publish(Bool(data=False))
            self.assertLess(abs(hold(0.12, 0.7)), 0.01)
            future = self.reset_stop.call_async(Trigger.Request())
            rclpy.spin_until_future_complete(self.node, future, timeout_sec=4.0)
            self.assertTrue(future.result().success)
            self.assertLess(abs(hold(0.12, 0.7)), 0.01)
            hold(0., 0.5)
            self.assertGreater(hold(0.12, 1.5), 0.05)
            self.dashboard_stop.publish(Bool(data=True))
            self.assertLess(abs(hold(0.12, 1.0)), 0.01)
        finally:
            self.cmd_pub.publish(Twist())

    def test_lateral_drive(self):
        """Seitwaertsfahrt erzeugt Y-Verschiebung ohne nennenswertes X."""
        self._wait_for_odom()
        # Kurze Beruhigungsphase, dann Startpose merken
        self._spin_for(2.0)
        world_x, world_y = world_position()
        start = self.odom_msgs[-1].pose.pose.position

        cmd = Twist()
        cmd.linear.y = LATERAL_SPEED
        period = 1.0 / DRIVE_RATE_HZ
        deadline = time.monotonic() + DRIVE_DURATION
        while time.monotonic() < deadline:
            self.cmd_pub.publish(cmd)
            rclpy.spin_once(self.node, timeout_sec=period)

        # Stoppen und letzte Odometrie einsammeln
        self.cmd_pub.publish(Twist())
        self._spin_for(1.0)
        end = self.odom_msgs[-1].pose.pose.position

        dx = end.x - start.x
        dy = end.y - start.y
        self.node.get_logger().info(f"E2E-Fahrt: dx={dx:.3f} m, dy={dy:.3f} m")

        end_x, end_y = world_position()
        self.node.get_logger().info(
            f"Gazebo dx={end_x - world_x:.3f} m, dy={end_y - world_y:.3f} m"
        )
        self.assertGreater(end_y - world_y, MIN_LATERAL_DISPLACEMENT)
        self.assertLess(abs(end_x - world_x), MAX_FORWARD_RATIO * (end_y - world_y))
        self.assertAlmostEqual(end_y - world_y, dy, delta=max(0.06, abs(dy) * 0.15))
        self.assertGreater(
            dy,
            MIN_LATERAL_DISPLACEMENT,
            f"Keine Seitwaertsbewegung (dy={dy:.3f} m) — fdir1 defekt?",
        )
        self.assertLess(
            abs(dx),
            MAX_FORWARD_RATIO * abs(dy),
            f"Zu viel Vorwaertsdrift (dx={dx:.3f} m vs dy={dy:.3f} m)",
        )


def stop_server(context):
    """Stop only the private server after launch_testing finishes the drive."""
    subprocess.run(
        ["ign", "service", "-s", "/server_control",
         "--reqtype", "ignition.msgs.ServerControl",
         "--reptype", "ignition.msgs.Boolean", "--timeout", "3000",
         "--req", "stop: true"],
        env=gazebo_environment(), timeout=6,
    )
    # Acknowledging the request and unregistering the server are asynchronous.
    # Give Gazebo time to finish before launch signals the Ruby wrapper.
    deadline = time.monotonic() + 15
    while server_running() and time.monotonic() < deadline:
        time.sleep(0.25)


def server_running():
    services = subprocess.check_output(
        ["ign", "service", "-l"], env=gazebo_environment(), text=True, timeout=8,
    )
    return "/server_control" in services.splitlines()


@launch_testing.post_shutdown_test()
class TestAfterShutdown(unittest.TestCase):
    """Verify cleanup in the isolated Gazebo partition."""

    def test_server_stopped(self):
        """Check that the server did not outlive the launcher."""
        self.assertFalse(server_running())
