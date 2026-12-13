"""The contract tuning/ must keep, whatever the loop changes inside it."""

import inspect

import numpy as np
import pytest

from ralph_robot.llm import FakeLLM, LLMError
from ralph_robot.runner import POLICY_BOUNDS, effective_policy
from ralph_robot.settings import load_commands
from ralph_robot.tuning import completion, planner, policy
from ralph_robot.types import CheckResult, Command, Observation, PlanContext, Step


def ctx(llm=None):
    return PlanContext(llm=llm, policy=effective_policy(policy.POLICY), scene_hint="red block, bowl")


def test_signatures():
    assert list(inspect.signature(planner.plan).parameters) == ["command", "ctx"]
    assert list(inspect.signature(completion.check).parameters) == ["step", "obs", "ctx"]


def test_policy_keys_present_and_in_bounds():
    for key in POLICY_BOUNDS:
        assert key in policy.POLICY, f"POLICY lost {key}"
    assert effective_policy(policy.POLICY) == {**policy.POLICY, **effective_policy(policy.POLICY)}


def test_plan_without_llm_returns_steps():
    for cmd in load_commands():
        steps = planner.plan(cmd, ctx())
        assert isinstance(steps, list) and steps, cmd.id
        assert all(isinstance(s, Step) and isinstance(s.prompt, str) and s.prompt.strip() for s in steps)


def test_plan_with_a_broken_llm_fails_cleanly():
    broken = FakeLLM(lambda *a: "garbage")
    try:
        steps = planner.plan(Command("x", "컵 집어줘"), ctx(broken))
    except (LLMError, ValueError, KeyError, TypeError):
        return  # the runner records a plan error
    assert all(isinstance(s, Step) for s in steps)


def test_check_returns_a_result():
    obs = Observation(np.zeros((360, 640, 3), np.uint8))
    for llm in (None, FakeLLM(lambda *a: '{"done": true, "reason": "x"}')):
        r = completion.check(Step("pick up the cup"), obs, ctx(llm))
        assert isinstance(r, CheckResult) and isinstance(r.done, bool)
    assert completion.check(Step("x"), Observation(None), ctx()).done in (True, False)


@pytest.mark.parametrize("key", list(POLICY_BOUNDS))
def test_runner_clamps_policy(key):
    lo, hi = POLICY_BOUNDS[key]
    assert effective_policy({key: hi * 100})[key] == hi
    assert effective_policy({key: -1})[key] == lo
