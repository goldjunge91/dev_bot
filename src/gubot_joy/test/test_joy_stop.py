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

"""Exercise the actual joystick callbacks without starting ROS or any actuators."""

import importlib.util
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from sensor_msgs.msg import Joy

spec = importlib.util.spec_from_file_location(
    "joy_under_test", Path(__file__).parents[1] / "scripts/teleop__nerf_joystick.py")
joy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(joy)


def fixture():
    node = Mock(spec=joy.NerfJoy)
    node.stop_drive = Mock()
    node.stop_all.side_effect = lambda: joy.NerfJoy.stop_all(node)
    node.on_stop.side_effect = lambda: joy.NerfJoy.on_stop(node)
    node.last_joy = None
    node.require_neutral = True
    node.armed_state = False
    node.last_buttons = []
    node.arm_button_start_time = 0.0
    return node


@pytest.mark.parametrize("armed", [False, True])
@pytest.mark.parametrize("button", [True, False])
def test_stop_even_on_first_packet_and_during_held_controls(armed, button):
    node = fixture()
    node.armed_state = armed
    msg = Joy(axes=[0.] * 8, buttons=[1] * 8 + [0] * 8)
    if button:
        msg.buttons[12] = 1
    else:
        msg.axes[6] = 1.
    joy.NerfJoy.joy_callback(node, msg)
    node.publish_arming.assert_called_once_with(0.)
    node.publish_shooter.assert_called_once_with(0.)
    node.stop_drive.publish.assert_called_once()
    assert node.require_neutral and not node.armed_state


def test_timeout_revokes_pending_input_and_requires_neutral():
    node = fixture()
    node.last_joy = 1.
    node.arm_button_start_time = 0.9
    with patch.object(joy.time, "monotonic", return_value=1.25):
        joy.NerfJoy.loop(node)
        node.stop_drive.publish.assert_called_once()
        msg = Joy(axes=[0.] * 8, buttons=[1] * 8)
        joy.NerfJoy.joy_callback(node, msg)
        assert node.require_neutral and node.arm_button_start_time == 0.
        msg.buttons = [0] * 8
        joy.NerfJoy.joy_callback(node, msg)
        assert not node.require_neutral
    node.publish_arming.assert_called_once_with(0.)
    node.publish_shooter.assert_called_once_with(0.)
