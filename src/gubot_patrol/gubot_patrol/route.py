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

"""Odometry-based square route and conservative local collision checks."""

import math
import time

from .patrol_logic import PatrolPhase

STOP = (0.0, 0.0, 0.0)


def wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def limit(value, maximum):
    return max(-maximum, min(maximum, value))


class PatrolSensors:
    """Only trust fresh complete scans and fresh finite wheel poses."""

    def __init__(self, node, transforms=None):
        from nav_msgs.msg import Odometry
        from rclpy.qos import qos_profile_sensor_data
        from sensor_msgs.msg import LaserScan

        self.node = node
        if transforms is None:
            from tf2_ros import Buffer, TransformListener
            transforms = Buffer()
            self.listener = TransformListener(transforms, node)
        self.transforms = transforms
        self.last_clock = None
        self.clock_reset = False
        self.pose = self.points = None
        self.last_scan = self.last_pose = -math.inf
        self.scan_stamp = self.pose_stamp = None
        node.create_subscription(LaserScan, "scan", self.scan, qos_profile_sensor_data)
        node.create_subscription(Odometry, "odometry/wheels", self.odom, qos_profile_sensor_data)

    def clock(self):
        now = self.node.get_clock().now().nanoseconds
        if self.last_clock is not None and now < self.last_clock:
            self.scan_stamp = self.pose_stamp = self.points = self.pose = None
            self.last_scan = self.last_pose = -math.inf
            self.clock_reset = True
        self.last_clock = now
        return now

    def fresh_stamp(self, msg):
        stamp = msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec
        age = self.clock() - stamp
        return stamp if stamp > 0 and -150_000_000 <= age <= 600_000_000 else None

    def laser_mount(self, frame):
        """Only the fixed, horizontal Gubot scanner is supported."""
        from rclpy.time import Time
        from tf2_ros import TransformException

        if frame != "laser_frame":
            return None
        try:
            tf = self.transforms.lookup_transform("base_link", frame, Time()).transform
        except TransformException:
            return None
        t, q = tf.translation, tf.rotation
        if (not all(math.isfinite(v) for v in (t.x, t.y, q.x, q.y, q.z, q.w))
                or abs(q.x) > 1e-5 or abs(q.y) > 1e-5
                or abs(math.hypot(q.z, q.w) - 1) > 1e-5):
            return None
        return t.x, t.y, 2 * math.atan2(q.z, q.w)

    def scan(self, msg):
        stamp = self.fresh_stamp(msg)
        if stamp is None or (self.scan_stamp is not None and stamp <= self.scan_stamp):
            return
        self.scan_stamp = stamp
        self.points = None
        mount = self.laser_mount(msg.header.frame_id)
        if mount is None:
            return
        dx, dy, yaw = mount
        count = len(msg.ranges)
        if (count < 90 or not 6.1 <= abs(msg.angle_increment) * count <= 6.5
                or not math.isfinite(msg.angle_min) or not 0 <= msg.range_min <= 0.3 + 1e-5
                or not math.isfinite(msg.range_max) or not msg.range_max > 1):
            return
        points = []
        for i, radius in enumerate(msg.ranges):
            if radius == math.inf:
                continue
            if not math.isfinite(radius) or not msg.range_min <= radius <= msg.range_max:
                return
            if radius > 1.5:
                continue
            angle = yaw + msg.angle_min + i * msg.angle_increment
            points.append((dx + math.cos(angle) * radius, dy + math.sin(angle) * radius))
        self.points = points
        self.last_scan = time.monotonic()

    def odom(self, msg):
        stamp = self.fresh_stamp(msg)
        if stamp is None or (self.pose_stamp is not None and stamp <= self.pose_stamp):
            return
        self.pose_stamp = stamp
        self.pose = None
        if msg.header.frame_id != "odom" or msg.child_frame_id != "base_link":
            return
        pose = msg.pose.pose
        x, y = pose.position.x, pose.position.y
        q = pose.orientation
        if not (math.isfinite(x) and math.isfinite(y) and
                0.95 < math.hypot(q.x, q.y, q.z, q.w) < 1.05):
            return
        yaw = math.atan2(2 * (q.w*q.z + q.x*q.y), 1 - 2 * (q.y*q.y + q.z*q.z))
        self.pose = x, y, yaw
        self.last_pose = time.monotonic()

    def fault(self, now):
        ros_now = self.clock()
        if self.clock_reset:
            self.clock_reset = False
            return "Simulationszeit zurückgesetzt"
        if (self.points is None or now - self.last_scan > 0.8 or
                (self.scan_stamp is not None and ros_now - self.scan_stamp > 800_000_000)):
            return "LiDAR fehlt oder veraltet"
        if (self.pose is None or now - self.last_pose > 0.5 or
                (self.pose_stamp is not None and ros_now - self.pose_stamp > 500_000_000)):
            return "Odometrie fehlt oder veraltet"
        return ""


class SquareRoute:
    """Keep the original corners across pauses and laps, using wheel odometry."""

    def __init__(self, params):
        self.params = params
        self.origin = None
        self.phase = PatrolPhase(0, False)
        self.side = 0

    def command(self, pose, points, allow_strafe=False):
        if self.origin is None:
            self.origin = pose
        x0, y0, a0 = self.origin
        x, y, yaw = pose
        p = self.params
        length = p.forward_speed * p.leg_duration_secs
        leg = self.phase.leg_index
        heading = a0 + leg * math.pi / 2
        if any(math.hypot(px, py) <= 0.38 for px, py in points):
            return STOP, "Hindernis im Schutzbereich"
        if self.phase.turning:
            error = wrap(heading + math.pi / 2 - yaw)
            if abs(error) > 0.035:
                return (0.0, 0.0, limit(2.5 * error, p.angular_speed)), ""
            self.phase = PatrolPhase((leg + 1) % p.num_legs, False)
            if self.phase.leg_index == 0 and p.num_legs % 4:
                self.origin = pose
            return STOP, ""

        # Coordinates of the next corner in the initial body frame.
        u, v = ((1, 0), (1, 1), (0, 1), (0, 0))[leg % 4]
        dx = x0 + length * (u * math.cos(a0) - v * math.sin(a0)) - x
        dy = y0 + length * (u * math.sin(a0) + v * math.cos(a0)) - y
        forward = dx * math.cos(yaw) + dy * math.sin(yaw)
        lateral = -dx * math.sin(yaw) + dy * math.cos(yaw)
        if math.hypot(dx, dy) < 0.025:
            self.phase = PatrolPhase(leg, True)
            self.side = 0
            return STOP, ""
        if math.hypot(dx, dy) > length + 0.22 or abs(lateral) > 0.36:
            return STOP, "Route verlassen"
        front = [(px, py) for px, py in points if 0 < px < 0.55 and abs(py) < 0.26]
        if front:
            # Only side-step an offset obstacle into a clear corridor in Gazebo.
            left = any(py > 0 for _, py in front)
            right = any(py < 0 for _, py in front)
            if (not allow_strafe or any(abs(py) <= 0.08 for _, py in front)
                    or (left and right)):
                return STOP, "Fahrweg blockiert"
            direction = -1 if left else 1
            if self.side and self.side != direction:
                return STOP, "Ausweichweg blockiert"
            self.side = direction
            if abs(lateral) >= 0.25 or any(
                    abs(px) < 0.38 and 0 < self.side * py < 0.6 for px, py in points):
                return STOP, "Ausweichweg blockiert"
            return (0.0, 0.08 * self.side, 0.0), ""
        self.side = 0
        # Do not steer back towards a passing obstacle.
        if any(abs(px) < 0.55 and 0 < py * math.copysign(1, lateral) < 0.43
               for px, py in points):
            if abs(forward) < 0.04 and abs(lateral) >= 0.025:
                return STOP, "Seitlicher Fahrweg blockiert"
            lateral = 0.0
        if forward < -0.03:
            return STOP, "Wegpunkt überschritten"
        return (max(0.0, min(p.forward_speed, 2 * forward)), limit(1.5 * lateral, 0.08),
                limit(2 * wrap(heading - yaw), 0.35)), ""
