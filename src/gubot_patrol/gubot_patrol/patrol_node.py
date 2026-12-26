#!/usr/bin/env python3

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

import time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from std_msgs.msg import Bool
from std_srvs.srv import SetBool

from gubot_patrol.patrol_logic import (
    PatrolParams,
    turn_duration_secs,
)
from gubot_patrol.route import PatrolSensors, SquareRoute


class PatrolNode(Node):
    """
    Odometry-based square patrol with a latched obstacle stop.

    Publishes at twist_mux's lowest priority so follow_face's
    cmd_vel_tracker automatically preempts it the moment a face
    locks on, and patrol resumes on its own once the tracker topic
    times out. This node has no awareness of face_detections by
    design — twist_mux already does that arbitration.
    """

    def __init__(self):
        super().__init__("patrol_node")

        self.declare_parameter("cmd_vel_topic", "cmd_vel_nav")
        self.declare_parameter("forward_speed", 0.15)
        self.declare_parameter("angular_speed", 0.6)
        self.declare_parameter("leg_duration_secs", 4.0)
        self.declare_parameter("num_legs", 4)
        self.declare_parameter("enabled", False)
        self.declare_parameter("control_rate_hz", 20.0)

        cmd_vel_topic = self.get_parameter("cmd_vel_topic").get_parameter_value().string_value
        self.forward_speed = self.get_parameter("forward_speed").get_parameter_value().double_value
        self.angular_speed = self.get_parameter("angular_speed").get_parameter_value().double_value
        self.leg_duration_secs = (
            self.get_parameter("leg_duration_secs").get_parameter_value().double_value
        )
        self.num_legs = self.get_parameter("num_legs").get_parameter_value().integer_value
        self.enabled = self.get_parameter("enabled").get_parameter_value().bool_value
        control_rate_hz = self.get_parameter("control_rate_hz").get_parameter_value().double_value

        # 90 degree turn at angular_speed, one turn per completed leg.
        self.turn_duration_secs = turn_duration_secs(self.angular_speed)

        self.cmd_pub = self.create_publisher(Twist, cmd_vel_topic, 10)
        self.active_pub = self.create_publisher(Bool, "~/active", 10)
        self.set_enabled_srv = self.create_service(SetBool, "~/set_enabled", self._on_set_enabled)

        self.sensors = PatrolSensors(self)
        self.route = SquareRoute(PatrolParams(
            self.forward_speed, self.angular_speed, self.leg_duration_secs, self.num_legs))
        self._phase_start = self.get_clock().now()
        self._paused_at = None if self.enabled else self._phase_start

        period = 1.0 / control_rate_hz
        self.timer = self.create_timer(period, self._on_timer)

        self.get_logger().info(
            f"PatrolNode gestartet. topic={cmd_vel_topic}, "
            f"legs={self.num_legs}, forward={self.forward_speed} m/s, "
            f"enabled={self.enabled}"
        )

    def _on_set_enabled(self, request, response):
        if request.data != self.enabled:
            now = self.get_clock().now()
            if request.data:
                # Preserve progress without charging disabled time to the phase.
                self._phase_start += now - self._paused_at
                self._paused_at = None
            else:
                self._paused_at = now
        self.enabled = request.data
        if not self.enabled:
            self.cmd_pub.publish(Twist())
        response.success = True
        response.message = "patrol enabled" if self.enabled else "patrol disabled"
        return response

    def _on_timer(self):
        self.active_pub.publish(Bool(data=self.enabled))
        if not self.enabled:
            return

        elapsed = (self.get_clock().now() - self._phase_start).nanoseconds / 1e9
        fault = self.sensors.fault(time.monotonic())
        if fault == "Simulationszeit zurückgesetzt" or elapsed < 0:
            self.route = SquareRoute(self.route.params)
        before = self.route.phase
        if not fault and (elapsed < 0 or elapsed > 3 * max(
                self.leg_duration_secs, self.turn_duration_secs) + 2):
            fault = "Patrol phase timed out"
        if not fault:
            values, fault = self.route.command(self.sensors.pose, self.sensors.points)
        if fault:
            self.enabled = False
            self._paused_at = self._phase_start = self.get_clock().now()
            self.cmd_pub.publish(Twist())
            self.active_pub.publish(Bool(data=False))
            self.get_logger().warn(f"Patrouille gestoppt · {fault}")
            return
        if self.route.phase != before:
            self._phase_start = self.get_clock().now()

        msg = Twist()
        msg.linear.x, msg.linear.y, msg.angular.z = values
        self.cmd_pub.publish(msg)


def main(args=None):
    rclpy.init(args=args)
    node = PatrolNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.cmd_pub.publish(Twist())
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
