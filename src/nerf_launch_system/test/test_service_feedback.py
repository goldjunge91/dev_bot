"""Exercise the service without a controller, serial device or ROS graph."""

from types import SimpleNamespace
from unittest.mock import Mock

from nerf_launch_system.nerf_control_node import NerfControlNode as Control


def test_rejections_do_not_publish():
    node = Mock()
    node.pusher_pub.get_subscription_count.return_value = 1
    for positions in ([], [0.0], [float("nan")], [1.1]):
        Control.feedback(node, SimpleNamespace(name=["system_arming_joint"], position=positions))
        assert not Control.fire_callback(node, None, SimpleNamespace()).success
    node.last_enabled = 0.0
    assert not Control.fire_callback(node, None, SimpleNamespace()).success
    Control.feedback(node, SimpleNamespace(name=["system_arming_joint"], position=[1.0]))
    node.pusher_pub.get_subscription_count.return_value = 0
    assert not Control.fire_callback(node, None, SimpleNamespace()).success
    node.pusher_pub.publish.assert_not_called()
    node.pusher_pub.get_subscription_count.return_value = 1
    node.shot_power = 1.0
    response = Control.fire_callback(node, None, SimpleNamespace())
    assert response.success and "unconfirmed" in response.message
    node.pusher_pub.publish.assert_called_once()
