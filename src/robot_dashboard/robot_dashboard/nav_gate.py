"""Only forward new Nav2 samples during a dashboard-owned goal."""

import math

from .motion import ZERO


class NavGate:
    def __init__(self):
        self.close()

    def close(self):
        self.active = False
        self.last = -math.inf
        self.values = ZERO

    def receive(self, msg, now):
        values = msg.linear.x, msg.linear.y, msg.angular.z
        if not self.active or not all(map(math.isfinite, values)):
            self.values = ZERO
            return
        self.values = values
        self.last = now

    def sample(self, now):
        return self.values if self.active and 0 <= now - self.last < 0.2 else ZERO
