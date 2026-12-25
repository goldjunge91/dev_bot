from robot_dashboard.motion_safety import MotionSafetyLatch, ZERO_VELOCITY


def test_stop_locks_all_three_velocity_axes():
    safety = MotionSafetyLatch()
    safety.press_key("W")
    safety.press_key("Q")
    safety.press_key("A")

    safety.stop()

    assert safety.is_locked
    assert safety.output_source == "stop"
    assert safety.velocity() == (0.0, 0.0, 0.0)
    assert safety.velocity() == ZERO_VELOCITY


def test_held_keys_stay_blocked_after_explicit_reenable_until_released():
    safety = MotionSafetyLatch()
    safety.press_key("W")
    safety.stop()
    safety.enable()

    safety.press_key("W")
    assert safety.velocity() == ZERO_VELOCITY

    safety.release_key("W")
    safety.press_key("W")
    assert safety.velocity() == (0.5, 0.0, 0.0)


def test_keys_pressed_while_stopped_are_blocked_after_reenable():
    safety = MotionSafetyLatch()
    safety.stop()
    safety.press_key("E")
    safety.enable()

    assert safety.velocity() == ZERO_VELOCITY
    assert safety.waiting_for_release == frozenset(("E",))

    safety.release_key("E")
    safety.press_key("E")
    assert safety.velocity() == (0.0, -0.5, 0.0)


def test_xbox_source_blocks_keyboard_and_source_changes_clear_keys():
    safety = MotionSafetyLatch()
    safety.press_key("W")
    assert safety.velocity() == (0.5, 0.0, 0.0)

    safety.select_source("xbox")
    assert safety.output_source == "xbox"
    assert safety.velocity() == ZERO_VELOCITY

    safety.press_key("A")
    safety.select_source("keyboard")
    assert safety.velocity() == ZERO_VELOCITY

    safety.release_key("W")
    safety.release_key("A")
    safety.press_key("W")
    assert safety.velocity() == (0.5, 0.0, 0.0)
