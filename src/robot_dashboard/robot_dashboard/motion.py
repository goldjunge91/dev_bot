"""Input selection, freshness and neutral interlocks. Times are monotonic seconds."""

from math import hypot, isfinite


ZERO = (0.0, 0.0, 0.0)
TIMEOUT = 0.25
MAX_LINEAR = 0.5
MAX_ANGULAR = 1.0


def bounded(values, linear=MAX_LINEAR, angular=MAX_ANGULAR):
    """Bound the combined horizontal speed as well as rotation."""
    x, y, yaw = values
    if not all(isfinite(v) for v in values):
        raise ValueError("Non-finite velocity")
    scale = max(1.0, hypot(x, y) / linear)
    return x / scale, y / scale, max(-angular, min(yaw, angular))


class Motion:
    """Only accept recent, intentional input from the selected source."""

    def __init__(self, linear=0.15, angular=0.4, deadzone=0.15, require_lb=False):
        if not (0 < linear <= MAX_LINEAR and 0 < angular <= MAX_ANGULAR and 0 <= deadzone < 1):
            raise ValueError("Invalid speed limit or deadzone")
        self.linear, self.angular = linear, angular
        self.deadzone, self.require_lb = deadzone, require_lb
        self.source = "stop"
        self.last_source = self.last_key = self.last_poll = float("-inf")
        self.keys = ZERO
        self.ready = False

    def select(self, source, now):
        """Require a fresh neutral sample after switching or losing the dashboard."""
        if source not in ("keyboard", "xbox"):
            source = "stop"
        if source != self.source or now - self.last_source >= TIMEOUT:
            self.ready = False
            self.last_key = float("-inf")
        self.source, self.last_source = source, now

    def keyboard(self, velocity, now):
        """The dashboard reports nominal keyboard speeds of 0.5 m/s and 1 rad/s."""
        if now - self.last_key >= TIMEOUT and self.source == "keyboard":
            self.ready = False
        self.keys, self.last_key = velocity, now

    def stop(self, reason):
        """Latch neutral before accepting any motion again."""
        self.ready = False
        return ZERO, reason

    def sample(self, now, pad=None):
        """Return a velocity triple and a short operator status."""
        if now - self.last_poll >= TIMEOUT:
            self.ready = False
        self.last_poll = now
        if now - self.last_source >= TIMEOUT:
            return self.stop("Dashboard timeout")
        if self.source == "keyboard":
            if now - self.last_key >= TIMEOUT:
                return self.stop("Waiting for keyboard")
            x, y, yaw = self.keys
            axes = x / 0.5, y / 0.5, yaw
        elif self.source == "xbox":
            if pad is None:
                return self.stop("Xbox disconnected")
            *sticks, lb = pad
            if len(sticks) != 3 or not all(isfinite(v) and abs(v) <= 1.001 for v in sticks):
                return self.stop("Invalid gamepad sample")
            dz = self.deadzone
            axes = tuple((v - dz if v > 0 else v + dz) / (1 - dz)
                         if abs(v) > dz else 0.0 for v in sticks)
            if self.require_lb and not lb:
                self.ready = axes == ZERO
                return ZERO, "Hold LB to drive"
        else:
            return self.stop("Stopped")
        if not all(isfinite(v) for v in axes):
            return self.stop("Invalid input")
        if not self.ready and axes != ZERO:
            return ZERO, "Center sticks / release keys"
        self.ready = True
        x, y, yaw = axes
        velocity = bounded((x * self.linear, y * self.linear, yaw * self.angular),
                           self.linear, self.angular)
        return velocity, self.source.capitalize() + " ready"
