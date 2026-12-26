"""Navigation validity and cancellation without a running ROS graph."""

from concurrent.futures import Future
import math
from unittest.mock import Mock

from nav_msgs.msg import OccupancyGrid
import pytest

from robot_dashboard.maps import free, transform
from robot_dashboard.navigation import Navigator, route
from robot_dashboard.nav_gate import NavGate


@pytest.mark.parametrize("request_text", [
    "goal|1|[]", "route|2|[[1,2]]", "goal|0|[[1,NaN]]", "goal|0|[[true,0]]",
    "route|a|[[1,2],[3,4]]", "other|1|[[0,0]]", "goal|0|[[1,2],[3,4]]",
])
def test_bad_request(request_text):
    with pytest.raises(ValueError):
        route(request_text)


def test_rotated_grid_and_unknown():
    grid = OccupancyGrid()
    grid.header.frame_id = "map"
    grid.info.width, grid.info.height = 2, 2
    grid.info.resolution = 0.05
    grid.info.origin.position.x = -1.0
    grid.info.origin.orientation.z = grid.info.origin.orientation.w = math.sqrt(0.5)
    grid.data = [0, -1, 100, 0]
    for i, j in [(0.5, 0.5), (1.5, 1.5), (1.5, 0.5), (0.5, 1.5), (-1, 1)]:
        point = transform(grid.info, i, j)
        assert transform(grid.info, *point, inverse=True) == pytest.approx((i, j))
        assert free(grid, point) == (i == j)


def test_stop_before_acceptance_and_resume():
    nav = Navigator.__new__(Navigator)
    nav.node = Mock()
    nav.node.gate = NavGate()
    nav.node.gate.active = True
    nav.handle = None
    pending = nav.pending = Future()
    nav.index = 1
    nav.points = [[0, 0], [1, 1]]
    nav.change("patrol_pause")
    assert not nav.node.gate.active
    handle = Mock(accepted=True)
    pending.set_result(handle)
    handle.cancel_goal_async.assert_called_once()
    nav.change("route|2|[[0,0],[1,1]]")
    assert nav.index == 1
    nav.change("patrol_idle")
    assert nav.index == 0
