"""Patrol must advance only under a valid run request in simulation time."""

from robot_dashboard.motion import ZERO
from robot_dashboard.patrol import DashboardPatrol


def run(patrol, now, pose=(0., 0., 0.), points=()):
    return patrol.sample("patrol_run", now, pose=pose, points=points)


def test_square_wraps_after_four_measured_legs():
    from math import pi
    patrol = DashboardPatrol()
    corners = [(0., 0.), (.6, 0.), (.6, .6), (0., .6), (0., 0.)]
    for leg in range(4):
        heading = leg * pi / 2
        assert run(patrol, leg * 7, (*corners[leg], heading))[0][0] > 0
        assert run(patrol, leg * 7 + 4, (*corners[leg+1], heading))[0] == ZERO
        assert run(patrol, leg * 7 + 5, (*corners[leg+1], heading))[0][2] > 0
        assert run(patrol, leg * 7 + 6, (*corners[leg+1], heading + pi/2))[0] == ZERO
    assert run(patrol, 28.0)[1] == "Leg 1/4"


def test_pause_preserves_progress_and_stop_resets():
    patrol = DashboardPatrol()
    run(patrol, 0.)
    run(patrol, 2., (.3, 0., 0.))
    assert patrol.sample("patrol_pause", 2.1)[0] == ZERO
    assert run(patrol, 60., (.3, 0., 0.))[1] == "Leg 1/4"
    assert run(patrol, 64., (.3, 0., 0.))[1] == "Leg 1/4"
    assert run(patrol, 66., (.59, 0., 0.))[1] == "Turn 1/4"
    assert patrol.sample("patrol_idle", 66.1)[0] == ZERO
    assert run(patrol, 67.)[1] == "Leg 1/4"
    assert patrol.sample("observe", 68.)[0] == ZERO


def test_lost_heartbeat_or_clock_reset_requires_operator():
    for stamp, reason in ((None, ""), (19., ""), (21., "Dashboard timeout")):
        patrol = DashboardPatrol()
        run(patrol, 20.)
        assert patrol.sample("patrol_run", stamp, reason, (0., 0., 0.), ())[0] == ZERO
        assert run(patrol, 22.)[0] == ZERO
        patrol.sample("patrol_pause", 23.)
        assert run(patrol, 24.)[0][0] > 0


def test_obstacle_stops_or_uses_clear_side():
    for points in ([(.4, 0.)], [(.45, .2), (0., -.4)], [(.32, 0.)],
                   [(.4, .15), (.48, 0.)], [(.48, 0.), (.4, .15)],
                   [(.4, .15), (.49, -.15)]):
        patrol = DashboardPatrol()
        assert run(patrol, 0., points=points)[0] == ZERO
        assert run(patrol, 1.)[0] == ZERO
    assert run(DashboardPatrol(), 0., points=[(.45, .2)])[0] == (0., -.08, 0.)
    assert run(DashboardPatrol(), 0., points=[(.45, -.2)])[0] == (0., .08, 0.)


def test_missing_feedback_and_stalled_drive_latch_stop():
    patrol = DashboardPatrol()
    assert patrol.sample("patrol_run", 0.)[0] == ZERO
    assert patrol.interrupted
    patrol.reset()
    run(patrol, 0.)
    assert run(patrol, 15.)[0] == ZERO
    assert patrol.interrupted


def test_position_and_yaw_correction():
    patrol = DashboardPatrol()
    run(patrol, 0.)
    velocity, _ = run(patrol, 1., (.1, .05, .08))
    assert velocity[0] > 0 and velocity[1] < 0 and velocity[2] < 0
