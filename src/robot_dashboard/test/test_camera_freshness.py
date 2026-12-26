"""Camera gating uses exposure time as well as receiver time."""

from unittest.mock import Mock, patch

import pytest
from sensor_msgs.msg import Image

from robot_dashboard.vision import CameraPreview


def preview():
    obj = CameraPreview.__new__(CameraPreview)
    obj.clock, obj.submit, obj.signal = Mock(), Mock(), Mock()
    obj.enabled, obj.generation, obj.job = True, 1, None
    obj.last_ros = obj.last_stamp = None
    obj.last = float("-inf")
    return obj


def submit(obj, ros_time, stamp, arrival):
    msg = Image()
    msg.header.stamp.sec = stamp
    obj.clock.now().nanoseconds = ros_time * 10**9
    with patch("robot_dashboard.vision.time.monotonic", return_value=arrival):
        obj.receive(msg)


@pytest.mark.parametrize("stamp", [0, 9, 11])
def test_old_future_and_unstamped_images_do_not_refresh_camera(stamp):
    obj = preview()
    submit(obj, 10, stamp, 1.)
    obj.submit.assert_not_called()
    submit(obj, 10, 10, 2.)
    obj.submit.assert_called_once()
    submit(obj, 10, 10, 3.)
    obj.submit.assert_called_once()
    assert obj.last == 2.


def test_clock_reset_discards_old_processing_generation():
    obj = preview()
    submit(obj, 100, 100, 1.)
    submit(obj, 1, 1, 2.)
    obj.signal.emit.assert_called_once()
    assert obj.submit.call_count == 2
    assert obj.generation == 2 and obj.submit.call_args.args[1] == 2
    obj.completed(Mock(), 1, 1., 1, 1)
    obj.signal.emit.assert_called_once()
