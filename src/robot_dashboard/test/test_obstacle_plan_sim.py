"""Plan across the barrel in obstacles.world, without sending a drive goal."""

import math
import os

import pytest


@pytest.mark.skipif(os.environ.get("GUBOT_PLAN_E2E") != "1", reason="Needs obstacles.world and AMCL")
def test_barrel_detour():
    from action_msgs.msg import GoalStatus
    from nav2_msgs.action import ComputePathToPose
    import rclpy
    from rclpy.action import ActionClient

    assert os.environ["ROS_LOCALHOST_ONLY"] == "1"
    rclpy.init(args=["--ros-args", "-p", "use_sim_time:=true"])
    node = rclpy.create_node("test_barrel_detour")
    client = ActionClient(node, ComputePathToPose, "compute_path_to_pose")

    def wait(future):
        rclpy.spin_until_future_complete(node, future, timeout_sec=12)
        assert future.done()
        return future.result()

    try:
        assert client.wait_for_server(timeout_sec=15)
        request = ComputePathToPose.Goal(use_start=True, planner_id="GridBased")
        for pose, y in ((request.start, 1.25), (request.goal, -0.5)):
            pose.header.frame_id = "map"
            pose.pose.position.x = 1.8
            pose.pose.position.y = y
            pose.pose.orientation.w = 1.0
        handle = wait(client.send_goal_async(request))
        assert handle.accepted
        result = wait(handle.get_result_async())
        assert result.status == GoalStatus.STATUS_SUCCEEDED
        path = [p.pose.position for p in result.result.path.poses]
        distance = min(math.hypot(p.x-1.80022, p.y-0.377178) for p in path)
        print("Barrel plan:", len(path), "poses, closest distance to center", distance)
        assert abs(path[-1].y + 0.5) < 0.10
        assert distance > 0.38
    finally:
        client.destroy()
        node.destroy_node()
        rclpy.try_shutdown()
