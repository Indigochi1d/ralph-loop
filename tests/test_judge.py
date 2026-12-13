import cv2
import numpy as np

from ralph_robot import judge
from ralph_robot.llm import FakeLLM
from ralph_robot.types import Command


def table(card=None):
    img = np.full((360, 640, 3), (95, 100, 105), np.uint8)
    cv2.rectangle(img, (100, 250), (128, 278), (40, 40, 150), -1)  # a small red object is not a card
    if card:
        bgr = {"green": (40, 200, 40), "red": (30, 30, 220), "yellow": (30, 220, 230)}[card]
        cv2.rectangle(img, (220, 90), (420, 270), bgr, -1)
    return img


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_card_colours(jcfg):
    assert judge.card_in(table(), jcfg) is None
    for c in ("green", "red", "yellow"):
        assert judge.card_in(table(c), jcfg) == c


def test_wait_for_card_needs_a_steady_card(jcfg):
    clock = Clock()
    frames = iter([table("green")] * 1 + [table()] * 5 + [table("red")] * 50)
    got = judge.wait_for_card(lambda: next(frames), jcfg, 3.0, clock=clock, sleep=clock.sleep)
    assert got == "red"
    clock2 = Clock()
    assert judge.wait_for_card(lambda: table(), jcfg, 1.0, clock=clock2, sleep=clock2.sleep) is None


def test_scene_ready_paused_and_timeout(jcfg):
    c = Clock()
    assert judge.wait_scene_ready(lambda: table(), jcfg, table(), 5.0, clock=c, sleep=c.sleep) == "ready"
    c = Clock()
    assert judge.wait_scene_ready(lambda: table("yellow"), jcfg, None, 5.0, clock=c, sleep=c.sleep) == "paused"
    c = Clock()
    other = np.full((360, 640, 3), 230, np.uint8)
    assert judge.wait_scene_ready(lambda: other, jcfg, table(), 2.0, clock=c, sleep=c.sleep) == "timeout"


def test_verdict_card_wins_and_auto_is_marked():
    assert judge.verdict("red", (True, "x")).success is False
    v = judge.verdict(None, (True, "looks done"))
    assert v.success is True and v.source == "auto"
    assert judge.verdict(None, (None, "")).source == "none"


def test_auto_judge_never_raises():
    cmd = Command("c", "빨간 블록 집어줘")
    assert judge.auto_judge(None, cmd, table(), table())[0] is None
    bad = FakeLLM(lambda *a: "not json")
    assert judge.auto_judge(bad, cmd, table(), table())[0] is None
    good = FakeLLM(lambda *a: '{"success": true, "reason": "ok"}')
    assert judge.auto_judge(good, cmd, table(), table()) == (True, "ok")
