"""A whole round on the fake table: the harness end to end (scene ready, steps, cards, evidence, report)."""

import json

import pytest

from ralph_robot import report
from ralph_robot.backends import make_robot
from ralph_robot.backends.fake import FakeRobot, goal_met, world_for
from ralph_robot.runner import run_round
from ralph_robot.settings import load_commands


def test_fake_arm_is_picky():
    cmd = next(c for c in load_commands() if c.fake_goal.get("relation") == "held")
    r = FakeRobot(seed=1)
    r.on_event("await_setup", command=cmd)
    r.run_step("빨간 블록 집어줘", 30, lambda o: False, 5)
    assert not goal_met(r.world, cmd.fake_goal)  # Korean is not understood
    hits = 0
    for seed in range(20):
        r = FakeRobot(seed=seed)
        r.world = world_for(cmd)
        r.run_step("pick up the red block", 30, lambda o: False, 5)
        hits += goal_met(r.world, cmd.fake_goal)
    assert 10 <= hits <= 20


def test_round_on_fake(tmp_path, jcfg):
    robot = FakeRobot(seed=3, card_s=0.6, reset_after_s=0.8)
    cmds = load_commands()
    rr = run_round(robot, cmds, 1, None, jcfg, tmp_path / "round-001")
    assert rr.status == "done", rr.error
    assert len(rr.results) == len(cmds)
    assert all(r.verdict_source == "human" for r in rr.results)  # every card was read
    assert all((tmp_path / "round-001" / c.id / "verdict.json").exists() for c in cmds)
    report.append_round(tmp_path, rr, "abc123")
    report.write_summary(tmp_path, tmp_path / "round-001")
    assert "Latest round 1" in (tmp_path / "summary.md").read_text()
    assert (tmp_path / "chart.svg").exists()
    data = json.loads((tmp_path / "round-001" / "round.json").read_text())
    assert data["status"] == "done"


def test_best_round_prefers_rate_then_latest(tmp_path):
    (tmp_path / "rounds.csv").write_text(
        "round,time,commit,status,ran,success,rate,human,auto,unjudged,mismatch\n"
        "1,t,a,done,4,1,0.250,4,0,0,0\n2,t,b,done,4,3,0.750,4,0,0,0\n3,t,c,paused,2,2,1.000,2,0,0,0\n4,t,d,done,4,3,0.750,4,0,0,0\n"
    )
    assert report.best_round(tmp_path)["commit"] == "d"


def test_real_robot_refuses_without_permission():
    with pytest.raises(RuntimeError, match="RALPH_ALLOW_ROBOT"):
        make_robot("dream")
