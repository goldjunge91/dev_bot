"""Translate Gubot controller gestures into Gazebo panel actions only."""


class XboxBlasterInput:
    def __init__(self):
        self.reset()

    def reset(self):
        self.wait_release = True
        self.bumper = None
        self.hold_start = None
        self.trigger_down = False

    def sample(self, pad, now, require_lb=False):
        if pad is None or pad.dpad:
            self.reset()
            return "lock"
        if self.wait_release:
            self.wait_release = pad.lb or pad.rb or pad.rt > 0.25
            return None

        # A chord consumes both buttons until release, even if cancelled early.
        if pad.lb and pad.rb:
            self.bumper = None
            if self.hold_start is None:
                self.hold_start = now
            elif now - self.hold_start >= 3.0:
                self.reset()
                return "toggle"
            return None
        if self.hold_start is not None:
            self.reset()
            self.wait_release = pad.lb or pad.rb or pad.rt > 0.25
            return None

        # Count a single bumper on release so a staggered chord never moves tilt.
        previous = self.bumper
        self.bumper = "up" if pad.rb else "down" if pad.lb and not require_lb else None
        if pad.rt <= 0.25:
            self.trigger_down = False
        elif pad.rt > 0.75 and not self.trigger_down:
            self.trigger_down = True
            return "shot"
        if self.bumper is None:
            return previous
        return None
