"""Pure Python keyboard motion lock used by the dashboard."""

ZERO_VELOCITY = (0.0, 0.0, 0.0)
MOVEMENT_KEYS = frozenset(("W", "S", "A", "D", "Q", "E"))


class MotionSafetyLatch:
    """Keep keyboard motion stopped until explicitly enabled and keys released."""

    def __init__(self):
        self._is_locked = False
        self._source = "keyboard"
        self._pressed_keys = set()
        self._waiting_for_release = set()

    @property
    def is_locked(self):
        return self._is_locked

    @property
    def waiting_for_release(self):
        return frozenset(self._waiting_for_release)

    @property
    def source(self):
        return self._source

    @property
    def output_source(self):
        return "stop" if self._is_locked else self._source

    def stop(self):
        self._waiting_for_release.update(self._pressed_keys)
        self._pressed_keys.clear()
        self._is_locked = True

    def enable(self):
        self._is_locked = False

    def select_source(self, source):
        if source not in ("keyboard", "xbox"):
            raise ValueError("source must be 'keyboard' or 'xbox'")
        self.reset_keys()
        self._source = source

    def reset_keys(self):
        self._waiting_for_release.update(self._pressed_keys)
        self._pressed_keys.clear()

    def press_key(self, key):
        if key not in MOVEMENT_KEYS:
            return
        if self._is_locked or self._source != "keyboard":
            self._waiting_for_release.add(key)
            return
        if key not in self._waiting_for_release:
            self._pressed_keys.add(key)

    def release_key(self, key):
        self._pressed_keys.discard(key)
        self._waiting_for_release.discard(key)

    def velocity(self):
        if self._is_locked or self._source != "keyboard":
            return ZERO_VELOCITY

        linear_x = 0.0
        if "W" in self._pressed_keys:
            linear_x = 0.5
        elif "S" in self._pressed_keys:
            linear_x = -0.5

        linear_y = 0.0
        if "Q" in self._pressed_keys:
            linear_y = 0.5
        elif "E" in self._pressed_keys:
            linear_y = -0.5

        angular_z = 0.0
        if "A" in self._pressed_keys:
            angular_z = 1.0
        elif "D" in self._pressed_keys:
            angular_z = -1.0
        return linear_x, linear_y, angular_z
