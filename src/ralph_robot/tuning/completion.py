"""MUTABLE. Says whether a step is done, from the cameras. v0: ask the LLM once; without one, never done early."""

from __future__ import annotations

from ..types import CheckResult, Observation, PlanContext, Step

SYSTEM = (
    "You look at a robot's overhead camera and say whether its current instruction is done. "
    'Reply as JSON: {"done": true|false, "reason": "<short>"}.'
)


def check(step: Step, obs: Observation, ctx: PlanContext) -> CheckResult:
    if ctx.llm is None or obs.overhead is None:
        return CheckResult(False, "no llm")
    data = ctx.llm.complete_json(f"Instruction: {step.prompt}\nDone when: {step.done_when}", SYSTEM, [obs.overhead])
    return CheckResult(bool(data.get("done")), str(data.get("reason", "")))
