"""Verify that the idle tracker releases the mux without moving the robot."""

from types import SimpleNamespace
from unittest.mock import Mock

from face_tracker.follow_face import FollowFace


def test_tracker_releases_mux_after_one_stop():
    tracker = SimpleNamespace(
        lastrcvtime=float("-inf"), rcv_timeout_secs=1.0, allow_search=False,
        _publishing_motion=True, publisher_=Mock(), tilt_publisher_=Mock(),
        get_logger=Mock(),
    )
    for _ in range(10):
        FollowFace.timer_callback(tracker)
    tracker.publisher_.publish.assert_called_once()
    stop = tracker.publisher_.publish.call_args.args[0]
    assert (stop.linear.x, stop.linear.y, stop.angular.z) == (0.0, 0.0, 0.0)
    tracker.tilt_publisher_.publish.assert_not_called()
