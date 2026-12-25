"""Gubot Xbox gestures, including reconnect and simultaneous button presses."""

from robot_dashboard.gamepad import GamepadSample, _WslXInputBackend, _decode_sdl, _decode_xinput
from robot_dashboard.xbox_sim import XboxBlasterInput


REST = GamepadSample(0, 0, 0, False)
LB = REST._replace(lb=True)
RB = REST._replace(rb=True)
BOTH = LB._replace(rb=True)
RT = REST._replace(rt=1)


def test_windows_wsl_and_sdl_agree():
    for direction in (1, 2, 4, 8):
        buttons = 0x300 | direction
        sample = _decode_xinput(buttons, 0, 0, 0, 255)
        assert sample == BOTH._replace(rt=1, dpad=True)
        assert sample == _WslXInputBackend._parse_line(f"{buttons},0,0,0,255\r\n")
        assert sample == _decode_sdl(0, 0, 0, True, True, 32767, True)
    for line in ("none", "768,0,0,0", "0,0,0,0,256", "0,0,0,0,no"):
        assert _WslXInputBackend._parse_line(line) is None
    assert _decode_xinput(0x1000, 0, 0, 0, 0) == REST  # A remains unused


def test_chord_needs_three_seconds_and_full_release():
    sample = XboxBlasterInput().sample
    assert sample(REST, 0) is None
    assert sample(LB, 0.1) is None
    assert sample(BOTH, 1) is None
    assert sample(BOTH, 3.99) is None
    assert sample(BOTH, 4) == "toggle"
    assert sample(BOTH, 8) is None
    assert sample(RB, 9) is None
    assert sample(REST, 10) is None
    assert sample(BOTH, 11) is None
    assert sample(REST, 12) is None
    assert sample(BOTH, 13) is None
    assert sample(BOTH, 16) == "toggle"


def test_bumpers_step_once_and_respect_drive_modifier():
    sample = XboxBlasterInput().sample
    sample(REST, 0)
    for button, expected in ((LB, "down"), (RB, "up")):
        assert sample(button, 1) is None
        assert sample(button, 2) is None
        assert sample(REST, 3) == expected
        assert sample(REST, 4) is None
    assert sample(LB, 5, require_lb=True) is None
    assert sample(REST, 6, require_lb=True) is None


def test_trigger_edges_and_hysteresis():
    sample = XboxBlasterInput().sample
    assert sample(RT, 0) is None
    assert sample(REST, 1) is None
    assert sample(RT._replace(rt=0.75), 2) is None
    assert sample(RT, 3) == "shot"
    assert sample(RT, 5) is None
    assert sample(RT._replace(rt=0.65), 6) is None
    assert sample(RT, 7) is None
    assert sample(RT._replace(rt=0.25), 8) is None
    assert sample(RT, 9) == "shot"


def test_dpad_or_disconnect_cancels_chord_and_held_trigger():
    for interrupted in (None, BOTH._replace(dpad=True, rt=1)):
        sample = XboxBlasterInput().sample
        sample(REST, 0)
        sample(BOTH, 1)
        assert sample(interrupted, 4) == "lock"
        assert sample(BOTH, 5) is None
        assert sample(BOTH, 9) is None
        assert sample(RT, 10) is None
        assert sample(REST, 11) is None
        assert sample(RT, 12) == "shot"
