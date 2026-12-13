"""Runs one round: every command of the fixed set once, on a backend, and records the evidence. LOCKED.

Per command: wait until a person has set the table up (scene ready) -> plan (tuning.planner) -> run each step on the
robot with completion checks (tuning.completion) and retries (tuning.policy) -> home -> wait for the person's card ->
verdict -> evidence. The score is the share of commands with a success verdict; it is computed here, never by the
agent.
"""

from __future__ import annotations

import dataclasses
import json
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2

from . import budget, judge
from .backends import Robot
from .tuning import completion, planner, policy
from .types import Command, PlanContext, Step

POLICY_BOUNDS = {"step_timeout_s": (5.0, 60.0), "step_retries": (0, 2), "check_every_s": (2.0, 30.0), "max_steps": (1, 6)}


def effective_policy(raw: dict[str, Any]) -> dict[str, Any]:
    out = dict(raw)
    for key, (lo, hi) in POLICY_BOUNDS.items():
        value = raw.get(key, lo)
        out[key] = type(lo)(min(max(value, lo), hi))
    return out


@dataclass
class CommandResult:
    command_id: str
    status: str  # "judged" | "not_set_up" | "plan_error"
    success: bool | None = None
    verdict_source: str = "none"
    auto_success: bool | None = None
    steps: list[dict] = field(default_factory=list)


@dataclass
class RoundResult:
    round_no: int
    status: str  # "done" | "paused" | "budget" | "error"
    results: list[CommandResult] = field(default_factory=list)
    error: str = ""

    @property
    def judged(self) -> list[CommandResult]:
        return [r for r in self.results if r.success is not None]

    @property
    def rate(self) -> float | None:
        # every command that ran counts; one nobody could judge counts as a failure
        ran = [r for r in self.results if r.status != "not_set_up"]
        return None if not ran else sum(1 for r in ran if r.success) / len(ran)


def _save(path: Path, frame) -> None:
    if frame is not None:
        cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 80])


def run_command(
    robot: Robot, cmd: Command, next_cmd: Command | None, ctx: PlanContext, jcfg: dict[str, Any], out: Path
) -> CommandResult | str:
    """A CommandResult, or 'paused' when a person showed the yellow card and did not resume."""
    out.mkdir(parents=True, exist_ok=True)
    pol = ctx.policy
    robot.on_event("await_setup", command=cmd)
    state = judge.wait_scene_ready(robot.overhead, jcfg, robot.reference(cmd), jcfg["ready_timeout_s"])
    if state == "paused":
        resumed = judge.wait_for_card(robot.overhead, jcfg, jcfg.get("pause_max_s", 600.0), colors=("green",))
        if resumed is None:
            return "paused"
        state = judge.wait_scene_ready(robot.overhead, jcfg, robot.reference(cmd), jcfg["ready_timeout_s"])
    if state != "ready":
        return CommandResult(cmd.id, "not_set_up")

    before = robot.overhead()
    _save(out / "before.jpg", before)
    result = CommandResult(cmd.id, "judged")
    try:
        steps = planner.plan(cmd, ctx)[: pol["max_steps"]]
        steps = [s if isinstance(s, Step) else Step(str(s)) for s in steps]
    except budget.BudgetExceeded:
        raise
    except Exception:
        (out / "error.txt").write_text(traceback.format_exc())
        steps = []
        result.status = "plan_error"
    (out / "plan.json").write_text(json.dumps([dataclasses.asdict(s) for s in steps], ensure_ascii=False, indent=1))

    def is_done(step: Step):
        def f(obs) -> bool:
            try:
                return completion.check(step, obs, ctx).done
            except budget.BudgetExceeded:
                raise
            except Exception:
                return False

        return f

    for i, step in enumerate(steps):
        done = False
        for attempt in range(pol["step_retries"] + 1):
            run = robot.run_step(step.prompt, pol["step_timeout_s"], is_done(step), pol["check_every_s"])
            if run.stopped == "budget":
                raise budget.BudgetExceeded(run.error)
            if run.stopped == "done":
                done, reason = True, "done during the step"
            else:
                try:
                    cr = completion.check(step, robot.observe(), ctx)
                    done, reason = cr.done, cr.reason
                except budget.BudgetExceeded:
                    raise
                except Exception as e:
                    done, reason = False, f"check failed: {e}"
            _save(out / f"step{i + 1}-try{attempt + 1}.jpg", robot.overhead())
            result.steps.append(
                {"step": i + 1, "try": attempt + 1, "prompt": step.prompt, "stopped": run.stopped,
                 "duration_s": round(run.duration_s, 2), "chunks": run.chunks, "error": run.error,
                 "done": done, "reason": reason[:200]}
            )
            if done:
                break
        if not done:
            break

    robot.home()
    after = robot.overhead()
    _save(out / "after.jpg", after)
    auto = judge.auto_judge(ctx.llm, cmd, before, after)
    robot.on_event("command_done", command=cmd, next_command=next_cmd)
    card = judge.wait_for_card(robot.overhead, jcfg, jcfg["card_timeout_s"], colors=("green", "red"))
    v = judge.verdict(card, auto)
    result.success, result.verdict_source, result.auto_success = v.success, v.source, v.auto_success
    (out / "steps.json").write_text(json.dumps(result.steps, ensure_ascii=False, indent=1))
    (out / "verdict.json").write_text(json.dumps(dataclasses.asdict(v), ensure_ascii=False, indent=1))
    return result


def run_round(
    robot: Robot, commands: list[Command], round_no: int, llm: Any, jcfg: dict[str, Any], out: Path
) -> RoundResult:
    pol = effective_policy(policy.POLICY)
    rr = RoundResult(round_no, "done")
    out.mkdir(parents=True, exist_ok=True)
    (out / "policy.json").write_text(json.dumps(pol, indent=1))
    for i, cmd in enumerate(commands):
        ctx = PlanContext(llm=llm, policy=pol, scene_hint=cmd.setup)
        nxt = commands[i + 1] if i + 1 < len(commands) else None
        try:
            r = run_command(robot, cmd, nxt, ctx, jcfg, out / cmd.id)
        except budget.BudgetExceeded as e:
            rr.status, rr.error = "budget", str(e)
            break
        except Exception:
            rr.status, rr.error = "error", traceback.format_exc()[-2000:]
            (out / "round_error.txt").write_text(rr.error)
            break
        if r == "paused":
            rr.status = "paused"
            break
        rr.results.append(r)
    (out / "round.json").write_text(
        json.dumps({"round": round_no, "status": rr.status, "rate": rr.rate, "error": rr.error[-500:], "finished": time.time(),
                    "results": [dataclasses.asdict(r) for r in rr.results]}, ensure_ascii=False, indent=1)
    )
    return rr
