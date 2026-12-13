"""Robot backends. LOCKED. `fake` rehearses the whole loop with no robot; `dream` drives the real arms."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from ..settings import REFS_DIR
from ..types import Command, Observation, StepRun

ShouldStop = Callable[[Observation], bool]


class Robot(Protocol):
    def observe(self) -> Observation: ...

    def overhead(self) -> np.ndarray | None: ...

    def run_step(self, prompt: str, timeout_s: float, should_stop: ShouldStop, check_every_s: float) -> StepRun: ...

    def home(self) -> None: ...

    def reference(self, command: Command) -> np.ndarray | None: ...

    def on_event(self, name: str, **kw) -> None: ...

    def close(self) -> None: ...


def reference_from_disk(command: Command, refs_dir: Path = REFS_DIR) -> np.ndarray | None:
    """The overhead picture of this command's start state, taken in calibration (`ralph_robot calibrate-ref`)."""
    p = refs_dir / f"{command.id}.png"
    return cv2.imread(str(p)) if p.exists() else None


def make_robot(name: str, **kw) -> Robot:
    if name == "fake":
        from .fake import FakeRobot

        return FakeRobot(**kw)
    if name == "dream":
        from .dream_loop import DreamRobot

        return DreamRobot(**kw)
    raise ValueError(f"unknown backend {name!r}")
