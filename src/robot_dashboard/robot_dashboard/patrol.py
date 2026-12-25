"""One dashboard drive owner, using the existing square patrol in simulation time."""

from gubot_patrol.patrol_logic import PatrolParams
from gubot_patrol.route import SquareRoute

from .motion import ZERO


class DashboardPatrol:
    def __init__(self):
        self.params = PatrolParams(forward_speed=0.15, angular_speed=0.6,
                                   leg_duration_secs=4.0, num_legs=4)
        self.reset()

    @property
    def phase(self):
        return self.route.phase

    def reset(self):
        self.route = SquareRoute(self.params)
        self.elapsed = 0.0
        self.last = None
        self.interrupted = False
        self.reason = ""

    def sample(self, request, stamp, blocked="", pose=None, points=None):
        if request == "patrol_pause":
            self.last = None
            self.interrupted = False
            return ZERO, "Patrol paused"
        if request != "patrol_run":
            self.reset()
            return ZERO, "Patrol stopped" if request == "patrol_idle" else "Observation only"
        if pose is None or points is None:
            blocked = blocked or "Sensordaten fehlen"
        if blocked or stamp is None or (self.last is not None and stamp < self.last):
            self.interrupted = True
            self.reason = blocked or "Simulation clock reset"
        if self.interrupted:
            self.last = None
            return ZERO, "Patrol interrupted · " + self.reason
        if self.last is not None:
            self.elapsed += stamp - self.last
        self.last = stamp
        before = self.phase
        values, fault = self.route.command(pose, points, allow_strafe=True)
        if fault or self.elapsed > 14.0:
            self.interrupted = True
            self.reason = fault or "Wegpunkt nicht erreicht"
            self.last = None
            return ZERO, "Patrol interrupted · " + self.reason
        if before != self.phase:
            self.elapsed = 0.0
        if values[1] and not values[0]:
            return values, "Seitlich ausweichen"
        step = "Turn" if self.phase.turning else "Leg"
        return values, f"{step} {self.phase.leg_index + 1}/{self.params.num_legs}"
