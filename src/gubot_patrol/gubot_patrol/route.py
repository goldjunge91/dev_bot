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

    def __init__(self, node):
        from nav_msgs.msg import Odometry
        from rclpy.qos import qos_profile_sensor_data
        from sensor_msgs.msg import LaserScan

        self.node = node
        self.pose = self.points = None
        self.last_scan = self.last_pose = -math.inf
        self.scan_stamp = self.pose_stamp = None
        node.create_subscription(LaserScan, "scan", self.scan, qos_profile_sensor_data)
        node.create_subscription(Odometry, "odometry/wheels", self.odom, qos_profile_sensor_data)

    def fresh_stamp(self, msg):
        stamp = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        age = self.node.get_clock().now().nanoseconds * 1e-9 - stamp
        return stamp if -0.15 <= age <= 0.6 else None

    def scan(self, msg):
        stamp = self.fresh_stamp(msg)
        if stamp is None or (self.scan_stamp is not None and stamp <= self.scan_stamp):
            return
        self.scan_stamp = stamp
        self.points = None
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
            angle = msg.angle_min + i * msg.angle_increment
            points.append((math.cos(angle) * radius, math.sin(angle) * radius))
        self.points = points
        self.last_scan = time.monotonic()

    def odom(self, msg):
        stamp = self.fresh_stamp(msg)
        if stamp is None or (self.pose_stamp is not None and stamp <= self.pose_stamp):
            return
        self.pose_stamp = stamp
        pose = msg.pose.pose
        x, y = pose.position.x, pose.position.y
        q = pose.orientation
        self.pose = None
        if not (math.isfinite(x) and math.isfinite(y) and
                0.95 < math.hypot(q.x, q.y, q.z, q.w) < 1.05):
            return
        yaw = math.atan2(2 * (q.w*q.z + q.x*q.y), 1 - 2 * (q.y*q.y + q.z*q.z))
        self.pose = x, y, yaw
        self.last_pose = time.monotonic()

    def fault(self, now):
        if self.points is None or now - self.last_scan > 0.8:
            return "LiDAR fehlt oder veraltet"
        if self.pose is None or now - self.last_pose > 0.5:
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
            nearest = min(front)
            if not allow_strafe or abs(nearest[1]) < 0.08:
                return STOP, "Fahrweg blockiert"
            self.side = self.side or (-1 if nearest[1] > 0 else 1)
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
