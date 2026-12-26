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
