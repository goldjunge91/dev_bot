"""Exercise LiDAR and wheel feedback without a robot or a running ROS graph."""

import math
from unittest.mock import Mock, patch

from nav_msgs.msg import Odometry
import pytest
from sensor_msgs.msg import LaserScan

from gubot_patrol.route import PatrolSensors


def setup_sensors():
    node = Mock()
    node.get_clock().now().nanoseconds = 10_000_000_000
    sensors = PatrolSensors(node)
    scan = LaserScan(angle_increment=math.tau / 360, range_min=0.3,
                     range_max=8.0, ranges=[math.inf] * 360)
    pose = Odometry()
    pose.pose.pose.orientation.w = 1.0
    scan.header.stamp.sec = pose.header.stamp.sec = 10
    return sensors, scan, pose


def test_repeated_or_expired_feedback_cannot_keep_motion_alive():
    sensors, scan, pose = setup_sensors()
    assert sensors.fault(0)
    with patch("gubot_patrol.route.time.monotonic", return_value=0):
        sensors.scan(scan)
        sensors.odom(pose)
    assert not sensors.fault(0.1)
    sensors.odom(pose)
    assert "Odometrie" in sensors.fault(0.51)
    sensors.scan(scan)
    assert "LiDAR" in sensors.fault(0.81)
    for sec in (9, 11):
        scan.header.stamp.sec = pose.header.stamp.sec = sec
        sensors.scan(scan)
        sensors.odom(pose)
        assert sensors.last_scan == sensors.last_pose == 0


@pytest.mark.parametrize("value", [math.nan, -math.inf, 0.1, 10.0])
def test_bad_scan_invalidates_last_clear_scan(value):
    sensors, scan, _ = setup_sensors()
    sensors.scan(scan)
    assert sensors.points == []
    scan.header.stamp.nanosec += 1000
    scan.ranges[3] = value
    sensors.scan(scan)
    assert sensors.points is None


def test_incomplete_coverage_and_invalid_orientation():
    sensors, scan, pose = setup_sensors()
    scan.ranges[90] = 0.45
    sensors.scan(scan)
    assert sensors.points[0] == pytest.approx((0, 0.45), abs=1e-6)
    scan.header.stamp.nanosec += 1000
    scan.ranges = [math.inf] * 180
    sensors.scan(scan)
    assert sensors.points is None
    pose.pose.pose.orientation.w = 0.0
    sensors.odom(pose)
    assert sensors.pose is None
