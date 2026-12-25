"""Regression tests for the simulation-only blaster panel."""

from types import SimpleNamespace
from unittest.mock import Mock

from robot_dashboard.blaster_sim import Animation, BlasterSim, JOINTS, model_status


def model(plugin="gz_ros2_control/GazeboSimSystem", joints=JOINTS):
    tags = "".join(f'<joint name="{name}"/>' for name in joints)
    return (f"<robot><ros2_control><hardware><plugin>{plugin}</plugin></hardware>"
            f"{tags}</ros2_control></robot>")


def test_missing_or_hardware_models_never_create_command_publishers():
    for xml in ["broken", model(joints=[]), model("nerf_launch_system/NerfSystem")]:
        node = Mock()
        sim = BlasterSim(node)
        sim.description(SimpleNamespace(data=xml))
        sim.tick(1.0, "")
        sim.action(SimpleNamespace(data="enable"))
        assert sim.animation.mode == "Locked"
        assert sim.outputs is None
        assert node.create_publisher.call_count == 1  # status only
    assert model_status(model()) == ""


def test_empty_feedback_or_lost_clock_locks_running_animation():
    node = Mock()
    node.count_publishers.return_value = 1
    node.get_parameter.return_value.value = True
    node.motion.source = "keyboard"
    node.motion.last_source = 10.1
    node.sim_stamp = (1, 0)
    pubs = [Mock() for _ in range(4)]
    for pub in pubs:
        pub.get_subscription_count.return_value = 1
    node.create_publisher.side_effect = pubs
    sim = BlasterSim(node)
    sim.description(SimpleNamespace(data=model()))
    sim.tick(10.1, "")
    assert sim.outputs is None
    sim.last_joint = 10.1
    for reason in ["Waiting for simulation clock", "Waiting for a single dashboard"]:
        sim.tick(10.1, "")
        sim.action(SimpleNamespace(data="enable"))
        sim.action(SimpleNamespace(data="spin"))
        sim.tick(10.2, "")
        assert sim.running
        sim.tick(10.3, reason)
        assert not sim.running and sim.animation.mode == "Locked"
        assert list(sim.outputs[1].publish.call_args.args[0].data) == [0.0, 0.0]
        assert list(sim.outputs[2].publish.call_args.args[0].data) == [0.0]


def test_visual_cycles_are_bounded_and_not_queued():
    anim = Animation()
    anim.request("shot", 1.0)
    assert anim.sample(1.0) == ("Locked", 0.0, 0.0)
    anim.request("enable", 1.0)
    anim.request("shot", 1.0)
    anim.request("shot", 1.5)
    assert anim.sample(1.6)[0] == "Pusher"
    assert anim.sample(2.7) == ("Ready", 0.0, 0.0)
    anim.request("spin", 3.0)
    assert anim.sample(4.0)[2] == 0.0
    assert anim.sample(5.1) == ("Ready", 0.0, 0.0)
    anim.request("spin", 6.0)
    assert anim.sample(5.0) == ("Locked", 0.0, 0.0)
