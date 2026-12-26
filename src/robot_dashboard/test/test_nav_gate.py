from geometry_msgs.msg import Twist

from robot_dashboard.nav_gate import NavGate, ZERO


def test_no_replay_after_stop_or_timeout():
    gate = NavGate()
    msg = Twist()
    msg.linear.y = 0.1
    gate.receive(msg, 1)
    gate.active = True
    assert gate.sample(1.05) == ZERO
    gate.receive(msg, 2)
    assert gate.sample(2.05) == (0, 0.1, 0)
    assert gate.sample(2.25) == ZERO
    gate.close()
    gate.active = True
    assert gate.sample(2.08) == ZERO
    msg.linear.x = float("nan")
    gate.receive(msg, 3)
    assert gate.sample(3) == ZERO
