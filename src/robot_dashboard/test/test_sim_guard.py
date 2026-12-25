"""A clock alone must never authorize the simulation dashboard."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from robot_dashboard.manual_drive import DRIVE_TOPIC, ManualDrive
from robot_dashboard.motion import Motion
from robot_dashboard.patrol import DashboardPatrol


@pytest.mark.parametrize("source", ["keyboard", "xbox", "patrol_run"])
@pytest.mark.parametrize("sim,model,count", [
    (False, "", 1), (True, "Gazebo only", 1), (True, "Invalid model", 1),
    (True, "", 2), (True, "", 0),
])
def test_untrusted_models_block_all_sources(source, sim, model, count):
    node = Mock()
    node.motion = Motion()
    node.patrol = DashboardPatrol()
    node.request = source
    node.last_clock = 1.0
    node.sim_stamp = (1, 0)
    node.blaster.model = model
    node.get_parameter.return_value.value = sim
    node.count_publishers.side_effect = lambda name: count if name == "robot_description" else 1
    node.simulation_only = lambda: ManualDrive.simulation_only(node)
    node.check = lambda now: ManualDrive.check(node, now)
    node.send = lambda values: ManualDrive.send(node, values)
    node.motion.select(source, 1.0)
    node.motion.ready = True
    node.motion.keyboard((0.5, 0.0, 0.0), 1.0)
    with patch("robot_dashboard.manual_drive.time.monotonic", return_value=1.05):
        ManualDrive.tick(node)
    node.publisher.publish.assert_not_called()
    assert node.blaster.tick.call_args.args[1]


def test_simulation_without_blaster_is_allowed_only_with_dedicated_mux():
    node = Mock()
    node.last_clock = 1.0
    node.blaster.model = "Blaster not installed"
    node.get_parameter.return_value.value = True
    node.count_publishers.return_value = 1
    node.simulation_only = lambda: ManualDrive.simulation_only(node)
    node.get_subscriptions_info_by_topic.side_effect = lambda name: [
        SimpleNamespace(node_name="twist_mux" if name == DRIVE_TOPIC else "mecanum_drive_controller")
    ]
    assert DRIVE_TOPIC != "cmd_vel_joy"
    assert ManualDrive.check(node, 1.1) == ""
    assert ManualDrive.check(node, 1.6)
