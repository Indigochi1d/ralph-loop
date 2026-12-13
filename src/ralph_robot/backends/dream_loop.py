"""The real robot: our own control loop around dream.DreamClient, following the docs' "Your own control loop". LOCKED.

One step = one episode: reset_episode(), then play Dream-1's chunks for the step's prompt until the completion check
says done or the step's time runs out. Every row goes through safety.SafetyFilter before the driver gets it.

Verify on site (needs the robot's computer, Python 3.12, `pip install "dreamlabs[rebot]"`):
  - the driver file (drivers/seeed_rebot.py, the Dream example) opens with our cfg object (it reads cfg.can_channel);
  - `ik: seeed_faas` with dream-1-beta takes the embodiment below (the client checks it at policy());
  - joint limits in config/site.toml match the arm.
Only ralph.sh's round step may build this (RALPH_ALLOW_ROBOT=1): the coding agent never moves the arm.
"""

from __future__ import annotations

import base64
import fcntl
import importlib.util
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np

from .. import budget
from ..safety import ArmLimits, SafetyFilter
from ..settings import ROOT, STATE_DIR, Settings, load_settings
from ..types import Command, Observation, StepRun
from . import reference_from_disk
from .cameras import CameraHub

ROLES = ("overhead", "wrist_l", "wrist_r")
SIDES = {"right": "q_r_chunk", "left": "q_l_chunk"}


def embodiment_config(joints: int = 6) -> dict[str, Any]:
    """The another-arm embodiment from the docs: per arm its joints, grip and the two hand-pose parts the client adds."""
    state: dict[str, list[int]] = {}
    for side in ("right", "left"):
        for part, width in (("arm", joints), ("grip", 1), ("eef_xyz", 3), ("eef_rot6", 6)):
            start = sum(e - b for b, e in state.values())
            state[f"{side}_{part}"] = [start, start + width]
    return {"state": state, "action": state, "video": {r: f"observation.images.{r}" for r in ROLES}}


def policy_config(s: Settings) -> dict[str, Any]:
    return {
        "checkpoint": s.get("dream.checkpoint"),
        "embodiment": embodiment_config(),
        "ik": {"arm": s.get("dream.ik_arm"), "head": "eef"},
        "action_hz": s.get("dream.action_hz", 20),
    }


def encode(frame: np.ndarray, size: tuple[int, int]) -> str:
    """A camera frame as the model takes it: 16:9 centre crop, resized, JPEG q85, base64 (docs: Each frame)."""
    h, w = frame.shape[:2]
    want_h = w * 9 // 16
    if h > want_h:
        top = (h - want_h) // 2
        frame = frame[top : top + want_h]
    small = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
    ok, jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return base64.b64encode(jpeg.tobytes()).decode("ascii")


def load_driver(spec: str):
    path, cls = spec.rsplit(":", 1)
    p = (ROOT / path) if not Path(path).is_absolute() else Path(path)
    mod_spec = importlib.util.spec_from_file_location(p.stem, p)
    if mod_spec is None or mod_spec.loader is None:
        raise RuntimeError(f"cannot load driver {spec}")
    mod = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(mod)
    return getattr(mod, cls)


class _Planner:
    """get_action() on its own thread, one call at a time (docs: Running it in a loop)."""

    def __init__(self, client):
        self.client, self.thread, self.result, self.lock = client, None, None, threading.Lock()

    def busy(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def request(self) -> None:
        t_obs = time.monotonic()

        def call():
            try:
                budget.spend("dream")
                action = self.client.get_action()
                rows = {side: np.asarray(action[key], float) for side, key in SIDES.items() if action.get(key) is not None}
                result: Any = (t_obs, rows)
            except Exception as e:  # dream errors and BudgetExceeded go back to the loop
                result = e
            with self.lock:
                self.result = result

        self.thread = threading.Thread(target=call, daemon=True)
        self.thread.start()

    def take(self):
        with self.lock:
            r, self.result = self.result, None
        return r

    def wait(self) -> None:
        if self.thread is not None:
            self.thread.join()


class DreamRobot:
    def __init__(self, settings: Settings | None = None, **_):
        if os.environ.get("RALPH_ALLOW_ROBOT") != "1":
            raise RuntimeError("the real robot runs only from ralph.sh's round step (RALPH_ALLOW_ROBOT=1)")
        import dream  # noqa: F401  (the library from the platform, on the robot's computer)

        self.dream = dream
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self._lockf = open(STATE_DIR / "robot.lock", "w")
        try:
            fcntl.flock(self._lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise RuntimeError("another process holds the robot") from e

        self.dry_run = os.environ.get("RALPH_DRY_RUN") == "1"
        s = self.s = settings or load_settings()
        self.row_hz = float(s.get("dream.action_hz", 20))
        self.size = tuple(s.get("dream.frame_size", [320, 176]))
        self.stale_s = float(s.get("robot.stale_frame_s", 0.2))
        self.cams = CameraHub(s.get("cameras"))
        spec = s.get("robot.driver")
        if self.dry_run:  # the example drivers ship a ReadOnlyArm: opens the arm, switches no motor on, refuses write()
            spec = spec.rsplit(":", 1)[0] + ":ReadOnlyArm"
        Driver = load_driver(spec)
        self.arms: dict[str, Any] = {}
        self.safety: dict[str, SafetyFilter] = {}
        self.homes: dict[str, np.ndarray] = {}
        try:
            for side in s.get("robot.arms", ["right", "left"]):
                arm_cfg = s.get(f"robot.{side}")
                home = arm_cfg.get("home") or []
                if len(home) != 6:
                    raise RuntimeError(f"robot.{side}.home: 6 joint angles (rad) are required; read them from the dry run")
                self.homes[side] = np.asarray(home, float)
                limits = ArmLimits.from_config(side, arm_cfg)
                self.safety[side] = SafetyFilter(
                    limits, self.row_hz, float(s.get("robot.max_joint_speed", 1.0)), float(s.get("robot.ramp_speed", 0.5)),
                    float(s.get("robot.ramp_s", 2.0)), float(s.get("robot.gripper_step_max", 0.05)),
                )
                self.arms[side] = Driver(SimpleNamespace(can_channel=arm_cfg["port"], home=list(home)), side)
            self.client = dream.DreamClient()
            self.client.policy(policy_config(s))
            self.client.wait_for_ik(60)
            # On-site checks before the loop (people only): RALPH_DRY_RUN=1 writes nothing to the arms;
            # RALPH_DEBUG_VIEW=1 serves the page of what the model sees (docs: Check what the model sees).
            self.dry_run = os.environ.get("RALPH_DRY_RUN") == "1"
            if os.environ.get("RALPH_DEBUG_VIEW") == "1":
                self.view = dream.DebugView(self.client)
                print(f"what the model sees: {self.view.url}", flush=True)
        except Exception:
            self.close()
            raise

    # ---------------------------------------------------------------- cameras
    def overhead(self) -> np.ndarray | None:
        return self.cams.latest("overhead")[0]

    def observe(self) -> Observation:
        frames = {r: self.cams.latest(r)[0] for r in ROLES}
        return Observation(frames["overhead"], frames["wrist_l"], frames["wrist_r"], time.monotonic())

    def reference(self, command: Command) -> np.ndarray | None:
        return reference_from_disk(command)

    def on_event(self, name: str, **kw) -> None:
        pass

    # ---------------------------------------------------------------- arms
    def _read(self) -> dict[str, tuple[np.ndarray, float]]:
        out = {}
        for side, arm in self.arms.items():
            r = arm.read()
            out[side] = (np.asarray(r.positions_rad if hasattr(r, "positions_rad") else r[0], float), float(r.gripper if hasattr(r, "gripper") else r[2]))
        return out

    def _observation(self, prompt: str, readings) -> tuple[dict[str, str], dict[str, Any], float] | None:
        frames, newest = {}, 0.0
        now = time.monotonic()
        for role in ROLES:
            frame, t = self.cams.latest(role)
            if frame is None or now - t > self.stale_s:
                return None  # a stale camera: hold (docs: Safety)
            frames[f"video.{role}"] = encode(frame, self.size)
            newest = max(newest, t)
        obs: dict[str, Any] = {"prompt": prompt}
        for side in ("right", "left"):
            if side in readings:
                q, g = readings[side]
                obs[f"state.{side}_arm"] = q.astype(np.float32)
                obs[f"state.{side}_grip"] = np.asarray([g], np.float32)
            else:  # a missing arm is parked: its home, gripper open
                obs[f"state.{side}_arm"] = np.zeros(6, np.float32)
                obs[f"state.{side}_grip"] = np.asarray([1.0], np.float32)
        return frames, obs, newest

    def run_step(self, prompt: str, timeout_s: float, should_stop, check_every_s: float) -> StepRun:
        d = self.dream
        row_s = 1.0 / self.row_hz
        self.client.reset_episode()
        readings = self._read()
        now = time.monotonic()
        for side, (q, g) in readings.items():
            self.safety[side].start(q, g, now)
        planner = _Planner(self.client)
        plan = None  # (t_obs, rows, start_row)
        chunks, errors_in_row, retry_at, last_frame_t = 0, 0, 0.0, -1.0
        stopped, error = "timeout", ""
        check: dict[str, Any] = {"thread": None, "done": False, "next": now + check_every_s}
        t0 = next_tick = time.monotonic()

        def run_check():
            try:
                check["done"] = bool(should_stop(self.observe()))
            except Exception:
                check["done"] = False

        try:
            while time.monotonic() - t0 < timeout_s:
                now = time.monotonic()
                readings = self._read()
                built = self._observation(prompt, readings)
                if built is not None and built[2] > last_frame_t:
                    frames, obs, last_frame_t = built
                    self.client.set_observation(frames, obs, timestamp=last_frame_t)

                result = planner.take()
                if isinstance(result, tuple):
                    t_obs, rows = result
                    plan, chunks, errors_in_row = (t_obs, rows, int((now - t_obs) / row_s)), chunks + 1, 0
                elif isinstance(result, budget.BudgetExceeded):
                    stopped, error = "budget", str(result)
                    break
                elif isinstance(result, d.DreamSessionExpired):
                    plan = None
                    for side, (q, g) in readings.items():
                        self.safety[side].start(q, g, now)
                elif isinstance(result, (d.DreamServerError, d.DreamTimeout, d.DreamProtocolError)) and getattr(result, "retryable", True):
                    errors_in_row = errors_in_row + 1 if getattr(result, "reason", None) == "error" else 0
                    if errors_in_row > 3:
                        stopped, error = "error", repr(result)
                        break
                    retry_at = now + (getattr(result, "retry_after_s", None) or 1.0)
                elif result is not None:
                    stopped, error = "error", repr(result)
                    break

                row_idx, executed, remaining = None, 0, 0
                if plan is not None:
                    t_obs, rows, start = plan
                    k = int((now - t_obs) / row_s)
                    n = min(len(r) for r in rows.values()) if rows else 0
                    if k < n:
                        row_idx, executed, remaining = k, k - start, n - k
                if last_frame_t > 0 and now >= retry_at and not planner.busy() and self.client.refill_due(executed, remaining):
                    planner.request()

                if row_idx is not None and built is not None:
                    for side, arm in self.arms.items():
                        if side in plan[1]:
                            row = plan[1][side][row_idx]
                            q, g = self.safety[side].filter(row[:6], float(row[6]), now)
                            if not self.dry_run:
                                arm.write(q, g)
                # no row due, or a stale camera: send nothing, the arms hold

                if check["thread"] is None and now >= check["next"]:
                    check["thread"] = threading.Thread(target=run_check, daemon=True)
                    check["thread"].start()
                elif check["thread"] is not None and not check["thread"].is_alive():
                    check["thread"] = None
                    check["next"] = now + check_every_s
                    if check["done"]:
                        stopped = "done"
                        break

                next_tick += row_s
                time.sleep(max(0.0, next_tick - time.monotonic()))
        finally:
            planner.wait()
        return StepRun(prompt, time.monotonic() - t0, stopped, chunks, error)

    def home(self) -> None:
        """Ramp every arm to its home pose, gripper open, through the safety filter."""
        if self.dry_run:
            return
        readings = self._read()
        now = time.monotonic()
        for side, (q, g) in readings.items():
            self.safety[side].start(q, g, now)
        row_s = 1.0 / self.row_hz
        t_end = now + 15.0
        while time.monotonic() < t_end:
            now = time.monotonic()
            far = False
            for side, arm in self.arms.items():
                q, g = self.safety[side].filter(self.homes[side], 1.0, now)
                if not self.dry_run:
                    arm.write(q, g)
                far |= bool(np.max(np.abs(q - self.homes[side])) > 0.01)
            if not far:
                break
            time.sleep(row_s)

    def close(self) -> None:
        for arm in getattr(self, "arms", {}).values():
            try:
                arm.close()  # never moves the arm (driver contract)
            except Exception:
                pass
        if getattr(self, "client", None) is not None:
            try:
                self.client.close()
            except Exception:
                pass
        if getattr(self, "cams", None) is not None:
            self.cams.release()
        if getattr(self, "_lockf", None) is not None:
            self._lockf.close()
