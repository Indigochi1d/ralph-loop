"""Shared data types. LOCKED: the loop's agent may not edit this file (it is the contract tuning/ codes against)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True)
class Command:
    """One entry of the fixed command set (config/commands.toml)."""

    id: str
    text_ko: str  # what a visitor would say, in Korean
    setup: str = ""  # how the human arranges the table before this command (for people, and for the planner)
    fake_goal: dict[str, str] = field(default_factory=dict)  # fake backend only: which goal the fake world checks


@dataclass(frozen=True)
class Step:
    """One instruction for Dream-1: one action, in English, as you would say it to a person."""

    prompt: str
    done_when: str = ""  # what the overhead camera should show once this step is done (for completion checks)


@dataclass
class Observation:
    """What the cameras show now. Frames are BGR uint8 arrays; any may be None when a camera is missing."""

    overhead: np.ndarray | None
    wrist_l: np.ndarray | None = None
    wrist_r: np.ndarray | None = None
    t: float = 0.0


@dataclass
class CheckResult:
    done: bool
    reason: str = ""


@dataclass
class StepRun:
    """What one run of one step did on the robot."""

    prompt: str
    duration_s: float
    stopped: str  # "done" (completion said done early) | "timeout" | "error" | "budget"
    chunks: int = 0
    error: str = ""


@dataclass
class Verdict:
    success: bool | None  # None = nobody could judge
    source: str  # "human" (card) | "auto" | "none"
    auto_success: bool | None = None
    auto_reason: str = ""


@dataclass
class PlanContext:
    """Everything tuning/ may use to plan or check. `llm` may be None (no key yet): code must still work."""

    llm: Any  # ralph_robot.llm.LLM | None
    policy: dict[str, Any]
    scene_hint: str = ""  # free text about what is on the table (from the command's setup)
