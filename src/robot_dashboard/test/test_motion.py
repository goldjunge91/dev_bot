"""Check source changes, stale input and speed limits without ROS or hardware."""

from math import hypot

import pytest

from robot_dashboard.motion import Motion, ZERO


CENTER = (0., 0., 0., False)
FORWARD = (1., 0., 0., False)


def test_enable_default_and_optional_lb():
    for require in (False, True):
        m = Motion(require_lb=require)
        m.select("xbox", 0)
        assert m.sample(0, FORWARD)[0] == ZERO
        m.sample(.01, CENTER)
        assert m.sample(.02, FORWARD)[0][0] == (0 if require else .15)
        m.sample(.03, CENTER)
        assert m.sample(.04, (1., 0., 0., True))[0][0] == .15
        assert m.sample(.05, FORWARD)[0][0] == (0 if require else .15)


def test_disconnect_and_neutral_after_reconnect():
    m = Motion()
    m.select("xbox", 0)
    m.sample(0, CENTER)
    assert m.sample(.01, FORWARD)[0][0] == .15
    assert m.sample(.02, None)[0] == ZERO
    assert m.sample(.03, FORWARD)[0] == ZERO
    assert m.sample(.04, (.1, 0., 0., False))[0] == ZERO
    assert m.sample(.05, FORWARD)[0][0] == .15
    assert m.sample(.25, FORWARD)[0] == ZERO
    m.select("xbox", .26)
    assert m.sample(.26, FORWARD)[0] == ZERO


def test_switch_with_held_key_and_stop():
    m = Motion()
    m.select("xbox", 0)
    m.sample(0, CENTER)
    m.keyboard((.5, 0., 0.), .01)
    assert m.sample(.01, CENTER)[0] == ZERO
    m.select("keyboard", .02)
    assert m.sample(.02, FORWARD)[0] == ZERO
    m.keyboard((.5, 0., 0.), .03)
    assert m.sample(.03)[0] == ZERO
    m.keyboard(ZERO, .04)
    m.sample(.04)
    m.keyboard((.5, .5, -1.), .05)
    x, y, yaw = m.sample(.05)[0]
    assert hypot(x, y) == pytest.approx(.15)
    assert yaw == -.4
    m.select("stop", .06)
    assert m.sample(.06, FORWARD)[0] == ZERO


def test_keyboard_timeout_despite_fresh_heartbeat():
    m = Motion()
    m.select("keyboard", 0)
    m.keyboard(ZERO, 0)
    m.sample(0)
    m.keyboard((0., -.5, 0.), .01)
    m.select("keyboard", .2)
    assert m.sample(.2)[0] == (0., -.15, 0.)
    assert m.sample(.27)[0] == ZERO


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), 1.1])
def test_bad_axes_fail_closed(bad):
    m = Motion()
    m.select("xbox", 0)
    m.sample(0, CENTER)
    assert m.sample(.01, (bad, 0., 0., True))[0] == ZERO
    assert m.sample(.02, FORWARD)[0] == ZERO
