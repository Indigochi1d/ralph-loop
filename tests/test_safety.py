import numpy as np
import pytest

from ralph_robot.safety import ArmLimits, SafetyConfigError, SafetyFilter


def make(max_speed=1.0):
    lim = ArmLimits(np.full(6, -1.0), np.full(6, 1.0))
    return SafetyFilter(lim, row_hz=20, max_speed=max_speed, ramp_speed=0.5, ramp_s=2.0, grip_step=0.05)


def test_limits_required():
    with pytest.raises(SafetyConfigError):
        ArmLimits.from_config("right", {"joint_min": [], "joint_max": []})
    with pytest.raises(SafetyConfigError):
        ArmLimits.from_config("right", {"joint_min": [0, 0], "joint_max": [1]})


def test_ramp_then_full_speed():
    f = make()
    f.start(np.zeros(6), 1.0, now=0.0)
    q, _ = f.filter(np.full(6, 0.9), 1.0, now=0.1)
    assert np.allclose(q, 0.5 / 20)  # ramp: 0.5 rad/s
    q2, _ = f.filter(np.full(6, 0.9), 1.0, now=3.0)
    assert np.allclose(q2 - q, 1.0 / 20)  # after the ramp: max_speed


def test_clamps_limits_gripper_and_bad_rows():
    f = make(max_speed=3.0)
    f.start(np.full(6, 0.99), 1.0, now=0.0)
    q, g = f.filter(np.full(6, 5.0), 0.0, now=5.0)
    assert np.all(q <= 1.0)
    assert g == pytest.approx(0.95)  # at most 0.05 a row
    q_bad, g_bad = f.filter(np.array([np.nan] * 6), 0.5, now=5.1)
    assert np.allclose(q_bad, q) and g_bad == g  # a bad row holds
    q_short, _ = f.filter(np.zeros(5), 0.5, now=5.2)
    assert np.allclose(q_short, q)


def test_start_required():
    with pytest.raises(RuntimeError):
        make().filter(np.zeros(6), 1.0, now=0.0)
