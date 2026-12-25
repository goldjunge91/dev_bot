import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from robot_dashboard.gamepad import (  # noqa: E402
    Gamepad,
    _decode_sdl,
    _decode_xinput,
    _fresh_sample,
    _normalize_axis,
)


class AxisMappingTest(unittest.TestCase):
    def test_full_scale_and_small_axis_values_are_preserved(self):
        self.assertEqual(_normalize_axis(0), 0.0)
        self.assertAlmostEqual(_normalize_axis(32767), 1.0)
        self.assertAlmostEqual(_normalize_axis(-32768), -1.0)
        self.assertGreater(_normalize_axis(100), 0.0)

    def test_xinput_axes_match_teleop_signs_and_lb(self):
        # XInput LY is positive forward; stick X is positive to the right.
        sample = _decode_xinput(buttons=0x0100, thumb_lx=-32768, thumb_ly=32767, thumb_rx=-32768)
        self.assertEqual(sample.drive, (1.0, 1.0, 1.0, True))

    def test_xinput_does_not_apply_a_second_deadzone(self):
        sample = _decode_xinput(0, -2000, 3000, -4000)
        self.assertGreater(sample[0], 0.0)
        self.assertGreater(sample[1], 0.0)
        self.assertGreater(sample[2], 0.0)

    def test_sdl_y_axis_is_inverted_independently_of_xinput(self):
        sample = _decode_sdl(left_x=-32768, left_y=-32768, right_x=-32768, left_bumper=True)
        self.assertEqual(sample.drive, (1.0, 1.0, 1.0, True))


class FreshnessTest(unittest.TestCase):
    def test_stale_or_missing_samples_are_discarded(self):
        sample = (0.5, 0.0, -0.5, True)
        self.assertEqual(_fresh_sample(sample, 10.0, now=10.2, stale_after=0.25), sample)
        self.assertIsNone(_fresh_sample(sample, 10.0, now=10.251, stale_after=0.25))
        self.assertIsNone(_fresh_sample(sample, 10.1, now=10.0, stale_after=0.25))
        self.assertIsNone(_fresh_sample(None, 10.0, now=10.0, stale_after=0.25))

    def test_close_makes_reads_return_none(self):
        class FakeBackend:
            closed = False

            def read(self):
                return (0.1, 0.2, 0.3, False)

            def close(self):
                self.closed = True

        backend = FakeBackend()
        gamepad = Gamepad(_backends=[backend])
        self.assertEqual(gamepad.read(), (0.1, 0.2, 0.3, False))
        gamepad.close()
        self.assertTrue(backend.closed)
        self.assertIsNone(gamepad.read())


if __name__ == "__main__":
    unittest.main()
