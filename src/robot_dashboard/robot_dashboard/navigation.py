"""Dashboard-owned NavigateToPose goals. Never resume after a fault on heartbeat alone."""

import json
import math
from pathlib import Path

from action_msgs.msg import GoalStatus
from ament_index_python.packages import get_package_share_directory
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import OccupancyGrid
from rclpy.action import ActionClient
from rclpy.qos import DurabilityPolicy, QoSProfile

from .maps import free, robot_pose
from .motion import TIMEOUT, ZERO, bounded


def route(request):
    mode, token, data = request.split("|", 2)
    if mode not in ("goal", "route") or not token.isdigit() or len(data) > 4096:
        raise ValueError
    points = json.loads(data)
    if not isinstance(points, list) or not (1 <= len(points) <= 32):
        raise ValueError
    if (mode == "goal") != (len(points) == 1):
        raise ValueError
    for point in points:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError
        if not all(type(v) in (float, int) and math.isfinite(v) for v in point):
            raise ValueError
    return points


class Navigator:
    def __init__(self, node):
        self.node = node
        self.client = ActionClient(node, NavigateToPose, "navigate_to_pose")
        self.tree = str(Path(get_package_share_directory("nav2_bt_navigator"))
                        / "behavior_trees/navigate_w_replanning_time.xml")
        self.grid = None
        self.handle = None
        self.pending = None
        self.result = None
        self.points = []
        self.index = 0
        self.terminal = ""
        self.started = None
        self.resume = False
        node.create_subscription(OccupancyGrid, "map", self.map_update,
                                 QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))

    def map_update(self, grid):
        self.grid = grid

    def cancel(self):
        self.node.gate.close()
        if self.handle is not None:
            self.handle.cancel_goal_async()
        # A late acceptance must be cancelled too, even if the UI already stopped.
        if self.pending is not None:
            self.pending.add_done_callback(self.cancel_late)
        self.handle = self.pending = self.result = None
        self.started = None

    @staticmethod
    def cancel_late(future):
        if not future.cancelled() and not future.exception():
            handle = future.result()
            if handle.accepted:
                handle.cancel_goal_async()

    def change(self, request):
        self.cancel()
        self.terminal = ""
        if request == "patrol_pause":
            self.resume = True
            return
        if request.startswith(("goal|", "route|")):
            try:
                points = route(request)
            except (ValueError, OverflowError, RecursionError):
                self.fail("Ungültige Wegpunkte")
                return
            if not self.resume or points != self.points:
                self.index = 0
            self.points = points
        else:
            self.points = []
            self.index = 0
        self.resume = False

    def fail(self, reason):
        self.cancel()
        self.terminal = "Nav stopped · " + reason
        return ZERO, self.terminal

    def submit(self, now):
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.header.stamp = self.node.get_clock().now().to_msg()
        goal.pose.pose.position.x, goal.pose.pose.position.y = map(float, self.points[self.index])
        goal.pose.pose.orientation.w = 1.0
        # Periodic replanning without automatic spin or reverse recovery.
        goal.behavior_tree = self.tree
        self.pending = self.client.send_goal_async(goal)
        self.started = now

    def sample(self, now, blocked):
        if self.terminal:
            return ZERO, self.terminal
        if now - self.node.motion.last_source >= TIMEOUT:
            blocked = "Dashboard timeout"
        blocked = blocked or self.node.sensors.fault(now)
        if blocked:
            return self.fail(blocked)
        if self.node.maps.pending:
            return self.fail("Kartenwechsel läuft")
        if not self.points or not free(self.grid, self.points[self.index]):
            return self.fail("Ziel liegt außerhalb der freien Karte")
        if any(math.hypot(x, y) <= 0.38 for x, y in self.node.sensors.points):
            return self.fail("Hindernis im Schutzbereich")
        if robot_pose(self.node) is None:
            return self.fail("Lokalisierung fehlt")
        if not self.client.server_is_ready():
            return self.fail("Nav2 ist nicht bereit")
        if self.started is not None and now - self.started > 120:
            return self.fail("Zeitlimit für Wegpunkt erreicht")
        try:
            return self.advance(now)
        except (RuntimeError, ValueError) as exc:
            return self.fail(str(exc))

    def advance(self, now):
        label = f"Nav2 · Wegpunkt {self.index+1}/{len(self.points)}"
        if self.handle is None:
            if self.pending is None:
                self.submit(now)
                return ZERO, label
            if not self.pending.done():
                return self.fail("Keine Zielbestätigung") if now-self.started > 5 else (ZERO, label)
            handle = self.pending.result()
            self.pending = None
            if not handle.accepted:
                return self.fail("Nav2 hat das Ziel abgelehnt")
            self.handle = handle
            self.result = handle.get_result_async()
            self.node.gate.active = True
        if self.result.done():
            status = self.result.result().status
            self.handle = self.result = None
            self.node.gate.close()
            if status != GoalStatus.STATUS_SUCCEEDED:
                return self.fail(f"Ziel nicht erreicht (Nav2-Status {status})")
            if len(self.points) == 1:
                self.terminal = "Nav done · Ziel erreicht"
                return ZERO, self.terminal
            self.index = (self.index + 1) % len(self.points)
            self.started = None
            return ZERO, label
        return bounded(self.node.gate.sample(now)), label
