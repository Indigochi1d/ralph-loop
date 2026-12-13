"""A fake table, arm and person, so the whole loop (plan, steps, completion, cards, reset) runs with no robot. LOCKED.

The fake arm is deliberately picky, the way Dream-1 is described in its docs, so the loop has something real to fix:
- it understands only English, one action per prompt ("pick up the red block", "put the red block in the bowl");
- a prompt with two actions ("... and ...") mostly fails; a prompt naming an object not on the table does nothing;
- picks and placements succeed with fixed odds (seeded, so a run is repeatable).
The fake person shows a green or red card on the overhead camera after each command (from fake_goal), then sets the
table up for the next command.
"""

from __future__ import annotations

import os
import random
import re
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from ..types import Command, Observation, StepRun

W, H = 640, 360
COLORS = {  # BGR, chosen away from the card colours' saturation so they never read as a card
    "red block": (40, 40, 150),
    "blue block": (150, 70, 40),
    "cup": (200, 200, 200),
    "bowl": (90, 120, 140),
    "plate": (225, 225, 210),
    "bottle": (120, 140, 60),
}
P_PICK, P_PLACE, P_BOTH_IN_ONE = 0.85, 0.75, 0.25
PICK = re.compile(r"^(?:pick up|grab|grasp|take)\s+(?:the\s+)?(?P<obj>[a-z ]+?)\.?$")
PLACE = re.compile(
    r"^(?:put|place|drop|set)\s+(?:the\s+)?(?P<obj>[a-z ]+?)\s+(?P<rel>in|into|inside|on|onto|on top of)\s+(?:the\s+)?(?P<tgt>[a-z ]+?)\.?$"
)


@dataclass
class World:
    objects: dict[str, tuple[int, int]] = field(default_factory=dict)  # name -> pixel position
    held: str | None = None
    relations: dict[str, tuple[str, str]] = field(default_factory=dict)  # obj -> (relation, target)


def _rel(r: str) -> str:
    return "in" if r in ("in", "into", "inside") else "on"


def world_for(command: Command) -> World:
    names = [n for n in COLORS if n in command.setup.lower()] or ["red block"]
    w = World()
    for i, n in enumerate(names):
        w.objects[n] = (110 + i * 130, 230 if i % 2 else 270)
    return w


def goal_met(world: World, goal: dict[str, str]) -> bool:
    def one(obj: str | None, rel: str | None, tgt: str | None) -> bool:
        if not obj:
            return True
        if rel == "held":
            return world.held == obj
        return world.relations.get(obj) == (rel, tgt)

    return one(goal.get("object"), goal.get("relation"), goal.get("target")) and one(
        goal.get("object2"), goal.get("relation2"), goal.get("target2")
    )


class FakeRobot:
    def __init__(self, seed: int | None = None, card_s: float = 1.6, reset_after_s: float = 2.2, **_):
        self.rng = random.Random(int(os.environ.get("RALPH_FAKE_SEED", "7")) if seed is None else seed)
        self.world = World()
        self.card: str | None = None
        self.card_until = 0.0
        self.reset_at: float | None = None
        self.next_world: World | None = None
        self.card_s, self.reset_after_s = card_s, reset_after_s
        self.prompts: list[str] = []

    # ------------------------------------------------------------ the person
    def on_event(self, name: str, **kw) -> None:
        now = time.monotonic()
        if name == "await_setup":
            cmd: Command = kw["command"]
            if self.reset_at is None:  # nobody is on the way: set it up now
                self.world = world_for(cmd)
            else:
                self.next_world = world_for(cmd)
        elif name == "command_done":
            cmd = kw["command"]
            self.card = "green" if goal_met(self.world, cmd.fake_goal) else "red"
            self.card_until = now + self.card_s
            nxt: Command | None = kw.get("next_command")
            self.next_world = world_for(nxt) if nxt else None
            self.reset_at = now + self.reset_after_s

    def _tick(self) -> None:
        now = time.monotonic()
        if self.reset_at is not None and now >= self.reset_at:
            if self.next_world is not None:
                self.world = self.next_world
            self.reset_at, self.next_world = None, None

    # ------------------------------------------------------------ the cameras
    def render(self, world: World | None = None, card: str | None = None) -> np.ndarray:
        world = world or self.world
        img = np.full((H, W, 3), (95, 100, 105), np.uint8)
        for name, (x, y) in world.objects.items():
            if name == world.held:
                x, y = W // 2, 70
            elif name in world.relations:
                tgt = world.relations[name][1]
                x, y = world.objects.get(tgt, (x, y))
                y -= 8
            color = COLORS.get(name, (60, 60, 60))
            if name in ("bowl", "plate"):
                cv2.circle(img, (x, y), 38, color, 6 if name == "bowl" else -1)
            else:
                cv2.rectangle(img, (x - 14, y - 14), (x + 14, y + 14), color, -1)
        if card:
            bgr = {"green": (40, 200, 40), "red": (30, 30, 220), "yellow": (30, 220, 230)}[card]
            cv2.rectangle(img, (220, 90), (420, 270), bgr, -1)
        return img

    def overhead(self) -> np.ndarray:
        self._tick()
        card = self.card if time.monotonic() < self.card_until else None
        return self.render(card=card)

    def observe(self) -> Observation:
        frame = self.overhead()
        return Observation(frame, frame.copy(), frame.copy(), time.monotonic())

    def reference(self, command: Command) -> np.ndarray:
        return self.render(world_for(command))

    # ------------------------------------------------------------ the arm
    def run_step(self, prompt: str, timeout_s: float, should_stop, check_every_s: float) -> StepRun:
        t0 = time.monotonic()
        self.prompts.append(prompt)
        p = prompt.strip().lower()
        w = self.world
        if re.search(r"[가-힣]", prompt):
            pass  # not understood
        elif " and " in p or " then " in p:
            parts = re.split(r"\s+(?:and|then)\s+", p)
            if self.rng.random() < P_BOTH_IN_ONE:
                for part in parts:
                    self._act(part, certain=True)
        else:
            self._act(p)
        stopped = "done" if should_stop(self.observe()) else "timeout"
        return StepRun(prompt, time.monotonic() - t0, stopped, chunks=1)

    def _act(self, p: str, certain: bool = False) -> None:
        w = self.world
        m = PICK.match(p)
        if m and m["obj"] in w.objects:
            if certain or self.rng.random() < P_PICK:
                w.held = m["obj"]
                w.relations.pop(m["obj"], None)
            return
        m = PLACE.match(p)
        if m and m["obj"] in w.objects and m["tgt"] in w.objects:
            odds = P_PLACE if w.held == m["obj"] else P_PLACE * 0.5  # placing without picking first is harder
            if certain or self.rng.random() < odds:
                w.relations[m["obj"]] = (_rel(m["rel"]), m["tgt"])
                if w.held == m["obj"]:
                    w.held = None

    def home(self) -> None:
        pass

    def close(self) -> None:
        pass
