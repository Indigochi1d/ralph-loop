"""How people talk to the loop without touching the laptop, and the trial verdict. LOCKED.

- A card held up to the overhead camera: green = success, red = failure, yellow = pause real trials (green resumes).
- Scene ready: after a person sets the table up, the picture stays still (and matches the command's reference
  picture, when one was taken in calibration) for a while, with no card and nothing moving: the next command starts.
- The automatic verdict (an LLM looking at before/after) is advisory. A card always wins; it counts only when no card
  came in time, and is marked so.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import cv2
import numpy as np

from .types import Command, Verdict

GetFrame = Callable[[], "np.ndarray | None"]


def _small_gray(frame: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(g, (5, 5), 0).astype(np.float32)


def frame_diff(a: np.ndarray, b: np.ndarray) -> float:
    """Mean absolute difference (0-255) of two frames, downscaled and blurred."""
    return float(np.mean(np.abs(_small_gray(a) - _small_gray(b))))


def color_fractions(frame: np.ndarray, cfg: dict[str, Any]) -> dict[str, float]:
    """Share of the frame in each card colour."""
    hsv = cv2.cvtColor(cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0].astype(np.int16), hsv[..., 1], hsv[..., 2]
    out = {}
    for name in ("green", "red", "yellow"):
        c = cfg[name]
        lo, hi = c["h"]
        hue = (h >= lo) & (h <= hi) if lo <= hi else (h >= lo) | (h <= hi)
        mask = hue & (s >= c["s_min"]) & (v >= c["v_min"])
        out[name] = float(mask.mean())
    return out


def card_in(frame: np.ndarray, cfg: dict[str, Any]) -> str | None:
    fr = color_fractions(frame, cfg)
    name, frac = max(fr.items(), key=lambda kv: kv[1])
    return name if frac >= cfg["card_min_frac"] else None


def wait_for_card(
    get_frame: GetFrame, cfg: dict[str, Any], timeout_s: float, colors=("green", "red", "yellow"), poll_s: float = 0.1,
    clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
) -> str | None:
    """The first card shown steadily for card_stable_s, or None after timeout_s."""
    end = clock() + timeout_s
    seen, since = None, 0.0
    while clock() < end:
        frame = get_frame()
        card = card_in(frame, cfg) if frame is not None else None
        card = card if card in colors else None
        now = clock()
        if card != seen:
            seen, since = card, now
        elif card is not None and now - since >= cfg["card_stable_s"]:
            return card
        sleep(poll_s)
    return None


def wait_scene_ready(
    get_frame: GetFrame, cfg: dict[str, Any], reference: np.ndarray | None, timeout_s: float, poll_s: float = 0.2,
    clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
) -> str:
    """'ready', 'paused' (a yellow card), or 'timeout'."""
    end = clock() + timeout_s
    prev, still_since = None, None
    while clock() < end:
        frame = get_frame()
        if frame is None:
            sleep(poll_s)
            continue
        card = card_in(frame, cfg)
        if card == "yellow":
            return "paused"
        now = clock()
        still = prev is not None and frame_diff(prev, frame) <= cfg["ready_still_max"]
        matches = reference is None or frame_diff(reference, frame) <= cfg["ready_ref_max"]
        if still and matches and card is None:
            still_since = still_since if still_since is not None else now
            if now - still_since >= cfg["ready_stable_s"]:
                return "ready"
        else:
            still_since = None
        prev = frame
        sleep(poll_s)
    return "timeout"


AUTO_SYSTEM = (
    "You judge whether a robot arm completed a task, from an overhead camera. Be strict: if you cannot see that the "
    "task is done, it is not done. Reply as JSON: {\"success\": true|false, \"reason\": \"<one short sentence>\"}."
)


def auto_judge(llm: Any, command: Command, before: np.ndarray | None, after: np.ndarray | None) -> tuple[bool | None, str]:
    if llm is None or after is None:
        return None, "no llm" if llm is None else "no picture"
    images = [img for img in (before, after) if img is not None]
    prompt = (
        f"Task (Korean, as a visitor said it): {command.text_ko}\n"
        f"Table setup before: {command.setup}\n"
        f"Image 1 is before, image 2 is after." if len(images) == 2 else f"Task: {command.text_ko}. The image is after."
    )
    try:
        data = llm.complete_json(prompt, AUTO_SYSTEM, images)
        return bool(data.get("success")), str(data.get("reason", ""))[:200]
    except Exception as e:  # the verdict is advisory: never let it stop a round
        return None, f"auto judge failed: {e}"[:200]


def verdict(card: str | None, auto: tuple[bool | None, str]) -> Verdict:
    auto_ok, auto_reason = auto
    if card in ("green", "red"):
        return Verdict(card == "green", "human", auto_ok, auto_reason)
    if auto_ok is not None:
        return Verdict(auto_ok, "auto", auto_ok, auto_reason)
    return Verdict(None, "none", None, auto_reason)
