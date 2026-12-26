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

"""Exercise LiDAR and wheel feedback without a robot or a running ROS graph."""

import math
from unittest.mock import Mock, patch

from nav_msgs.msg import Odometry
from geometry_msgs.msg import TransformStamped
import pytest
from sensor_msgs.msg import LaserScan

from gubot_patrol.route import PatrolSensors


def setup_sensors():
    node = Mock()
    node.get_clock().now().nanoseconds = 10_000_000_000
    tf = TransformStamped()
    tf.transform.rotation.w = 1.
    transforms = Mock()
    transforms.lookup_transform.return_value = tf
    sensors = PatrolSensors(node, transforms)
    scan = LaserScan(angle_increment=math.tau / 360, range_min=0.3,
                     range_max=8.0, ranges=[math.inf] * 360)
    pose = Odometry()
    scan.header.frame_id = "laser_frame"
    pose.header.frame_id = "odom"
    pose.child_frame_id = "base_link"
    pose.pose.pose.orientation.w = 1.0
    scan.header.stamp.sec = pose.header.stamp.sec = 10
    return sensors, scan, pose


@pytest.mark.parametrize("offset", [-0.065, 0.122])
def test_scanner_offsets_are_applied_in_base_link(offset):
    sensors, scan, _ = setup_sensors()
    tf = sensors.transforms.lookup_transform.return_value.transform
    tf.translation.x = offset
    scan.ranges[0] = 0.45
    sensors.scan(scan)
    assert sensors.points[0] == pytest.approx((0.45 + offset, 0.), abs=1e-6)
    scan.header.frame_id = "other_laser"
    scan.header.stamp.nanosec += 1000
    sensors.scan(scan)
    assert sensors.points is None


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


def test_reset_discards_old_epoch_and_requires_new_scan_and_pose():
    sensors, scan, pose = setup_sensors()
    sensors.scan(scan)
    sensors.odom(pose)
    sensors.node.get_clock().now().nanoseconds = 10_510_000_000
    assert "Odometrie" in sensors.fault(sensors.last_pose)
    sensors.node.get_clock().now().nanoseconds = 1_000_000_000
    assert "zurückgesetzt" in sensors.fault(0)
    assert sensors.points is None and sensors.pose is None
    scan.header.stamp.sec = pose.header.stamp.sec = 1
    sensors.scan(scan)
    assert "Odometrie" in sensors.fault(sensors.last_scan)
    sensors.odom(pose)
    assert not sensors.fault(sensors.last_pose)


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
