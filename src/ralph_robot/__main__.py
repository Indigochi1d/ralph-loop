"""Command line. LOCKED.

  python -m ralph_robot round --backend fake|dream --round N [--commit SHA]   one round, then the evidence summary
  python -m ralph_robot best                                                  the best complete round (JSON)
  python -m ralph_robot status                                                budget and rounds so far
  python -m ralph_robot wake                                                  one Dream call, waiting out pool_warming
  python -m ralph_robot calibrate-ref --command c01                           overhead picture of c01's start state
  python -m ralph_robot calibrate-cards [--seconds 20]                        live card-colour shares, to tune HSV
  python -m ralph_robot demo --backend dream (--voice | --text "...")         the visitor demo, auto verdict only
Exit codes of `round`: 0 done, 3 paused (yellow card), 4 budget used up, 1 error.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import budget, report
from .llm import llm_from_env
from .settings import EVIDENCE_DIR, REFS_DIR, load_commands, load_settings


def judge_cfg(s) -> dict:
    return dict(s.get("judge"))


def cmd_round(a) -> int:
    from .backends import make_robot
    from .runner import run_round

    s = load_settings()
    ev = Path(a.evidence or EVIDENCE_DIR)
    ev.mkdir(parents=True, exist_ok=True)
    robot = make_robot(a.backend)
    try:
        rr = run_round(robot, load_commands(), a.round, llm_from_env(), judge_cfg(s), ev / f"round-{a.round:03d}")
    finally:
        robot.close()
    row = report.append_round(ev, rr, a.commit)
    report.write_summary(ev, ev / f"round-{a.round:03d}")
    print(json.dumps(row))
    return {"done": 0, "paused": 3, "budget": 4}.get(rr.status, 1)


def cmd_best(a) -> int:
    print(json.dumps(report.best_round(Path(a.evidence or EVIDENCE_DIR))))
    return 0


def cmd_status(a) -> int:
    ev = Path(a.evidence or EVIDENCE_DIR)
    print(json.dumps({"budget": budget.counts(), "rounds": report.read_rounds(ev)[-5:], "best": report.best_round(ev)}, indent=1))
    return 0


def _cameras_only(s):
    from .backends.cameras import CameraHub

    return CameraHub({"overhead": s.get("cameras.overhead")})


def cmd_calibrate_ref(a) -> int:
    import cv2

    s = load_settings()
    ids = [c.id for c in load_commands()]
    if a.command not in ids:
        print(f"unknown command {a.command}; known: {ids}", file=sys.stderr)
        return 1
    hub = _cameras_only(s)
    try:
        time.sleep(1.0)
        frame, _ = hub.latest("overhead")
        REFS_DIR.mkdir(exist_ok=True)
        cv2.imwrite(str(REFS_DIR / f"{a.command}.png"), frame)
        print(f"saved {REFS_DIR / f'{a.command}.png'}")
    finally:
        hub.release()
    return 0


def cmd_calibrate_cards(a) -> int:
    from .judge import color_fractions

    s = load_settings()
    hub = _cameras_only(s)
    try:
        end = time.monotonic() + a.seconds
        while time.monotonic() < end:
            frame, _ = hub.latest("overhead")
            if frame is not None:
                fr = color_fractions(frame, judge_cfg(s))
                print("  ".join(f"{k}={v:.3f}" for k, v in fr.items()), f"(card needs {s.get('judge.card_min_frac')})")
            time.sleep(0.5)
    finally:
        hub.release()
    return 0


def cmd_wake(a) -> int:
    """One call to the model with black frames and the arms' home joints, repeated through pool_warming."""
    import base64

    import cv2
    import numpy as np
    import dream

    from .backends.dream_loop import ROLES, policy_config

    s = load_settings()
    black = base64.b64encode(cv2.imencode(".jpg", np.zeros((176, 320, 3), np.uint8))[1].tobytes()).decode()
    frames = {f"video.{r}": black for r in ROLES}
    obs = {"prompt": "stay still"}
    for side in ("right", "left"):
        home = s.get(f"robot.{side}.home") or [0.0] * 6
        obs[f"state.{side}_arm"] = np.asarray(home if len(home) == 6 else [0.0] * 6, np.float32)
        obs[f"state.{side}_grip"] = np.asarray([1.0], np.float32)
    with dream.DreamClient() as client:
        client.policy(policy_config(s))
        client.set_observation(frames, obs)
        start = time.monotonic()
        while True:
            try:
                budget.spend("dream")
                client.get_action()
                print(f"model is up after {time.monotonic() - start:.0f} s; last call: {client.last_timing}")
                return 0
            except dream.DreamServerError as e:
                if not e.retryable:
                    raise
                print(f"waiting ({e.reason}), again in {e.retry_after_s or 5:.0f} s", flush=True)
                time.sleep(e.retry_after_s or 5)


def cmd_demo(a) -> int:
    from .backends import make_robot
    from .judge import auto_judge
    from .llm import transcribe
    from .runner import effective_policy
    from .tuning import completion, planner, policy
    from .types import Command, PlanContext

    llm = llm_from_env()
    robot = make_robot(a.backend)
    try:
        while True:
            if a.voice:
                from .voice import listen_once

                print("listening...", flush=True)
                wav = listen_once()
                if wav is None:
                    continue
                text = transcribe(wav)
            else:
                text = a.text
            print(f"heard: {text}", flush=True)
            cmd = Command(id="demo", text_ko=text, setup="")
            ctx = PlanContext(llm=llm, policy=effective_policy(policy.POLICY))
            before = robot.overhead()
            for step in planner.plan(cmd, ctx)[: ctx.policy["max_steps"]]:
                print(f"  step: {step.prompt}", flush=True)
                for _ in range(ctx.policy["step_retries"] + 1):
                    run = robot.run_step(step.prompt, ctx.policy["step_timeout_s"], lambda o, st=step: completion.check(st, o, ctx).done, ctx.policy["check_every_s"])
                    if run.stopped == "done" or completion.check(step, robot.observe(), ctx).done:
                        break
            robot.home()
            ok, why = auto_judge(llm, cmd, before, robot.overhead())
            print(f"  result: {ok} ({why})", flush=True)
            if not a.voice:
                return 0
    finally:
        robot.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ralph_robot")
    p.add_argument("--evidence", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("round")
    r.add_argument("--backend", choices=["fake", "dream"], required=True)
    r.add_argument("--round", type=int, required=True)
    r.add_argument("--commit", default="")
    r.set_defaults(fn=cmd_round)
    sub.add_parser("best").set_defaults(fn=cmd_best)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("wake").set_defaults(fn=cmd_wake)
    c = sub.add_parser("calibrate-ref")
    c.add_argument("--command", required=True)
    c.set_defaults(fn=cmd_calibrate_ref)
    c = sub.add_parser("calibrate-cards")
    c.add_argument("--seconds", type=float, default=20)
    c.set_defaults(fn=cmd_calibrate_cards)
    d = sub.add_parser("demo")
    d.add_argument("--backend", choices=["fake", "dream"], default="dream")
    g = d.add_mutually_exclusive_group(required=True)
    g.add_argument("--voice", action="store_true")
    g.add_argument("--text")
    d.set_defaults(fn=cmd_demo)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
