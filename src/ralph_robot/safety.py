"""Every target the model sends passes through here before an arm gets it. LOCKED.

From the Dream docs' Safety section: the model and the client limit nothing, so the loop must ramp into every new
chunk from the measured pose (>= 2 s, <= 0.5 rad/s), cap speed, keep joint limits, and move each gripper by at most
0.05 a row. We cap joint speed (not end-effector speed: that needs the arm's kinematics) and refuse to start
without joint limits.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


class SafetyConfigError(ValueError):
    pass


@dataclass
class ArmLimits:
    joint_min: np.ndarray
    joint_max: np.ndarray

    @classmethod
    def from_config(cls, side: str, cfg: dict) -> "ArmLimits":
        lo, hi = cfg.get("joint_min") or [], cfg.get("joint_max") or []
        if not lo or not hi or len(lo) != len(hi):
            raise SafetyConfigError(f"robot.{side}: joint_min/joint_max are required, one per joint")
        lo_a, hi_a = np.asarray(lo, float), np.asarray(hi, float)
        if np.any(lo_a >= hi_a):
            raise SafetyConfigError(f"robot.{side}: every joint_min must be below its joint_max")
        return cls(lo_a, hi_a)


class SafetyFilter:
    """One per arm. filter(target, gripper, now) -> the command to send, given the last command sent."""

    def __init__(
        self, limits: ArmLimits, row_hz: float, max_speed: float, ramp_speed: float, ramp_s: float, grip_step: float
    ):
        if not (0 < ramp_speed <= 0.5):
            raise SafetyConfigError("ramp_speed must be in (0, 0.5] rad/s")
        if not (0 < max_speed <= 3.0):
            raise SafetyConfigError("max_joint_speed must be in (0, 3] rad/s")
        self.limits, self.dt = limits, 1.0 / row_hz
        self.max_speed, self.ramp_speed, self.ramp_s, self.grip_step = max_speed, ramp_speed, ramp_s, grip_step
        self.last_q: np.ndarray | None = None
        self.last_grip: float | None = None
        self.ramp_until = 0.0

    def start(self, measured_q: np.ndarray, measured_grip: float, now: float) -> None:
        """A new chunk sequence (episode, session, or after a hold): ramp in from where the arm is."""
        self.last_q = np.clip(np.asarray(measured_q, float), self.limits.joint_min, self.limits.joint_max)
        self.last_grip = float(np.clip(measured_grip, 0.0, 1.0))
        self.ramp_until = now + self.ramp_s

    def filter(self, target_q, target_grip: float, now: float) -> tuple[np.ndarray, float]:
        if self.last_q is None or self.last_grip is None:
            raise RuntimeError("SafetyFilter.start() first")
        q = np.asarray(target_q, float)
        if q.shape != self.last_q.shape or not np.all(np.isfinite(q)) or not np.isfinite(target_grip):
            return self.last_q.copy(), self.last_grip  # a bad row: hold
        q = np.clip(q, self.limits.joint_min, self.limits.joint_max)
        speed = self.ramp_speed if now < self.ramp_until else self.max_speed
        step = speed * self.dt
        q = self.last_q + np.clip(q - self.last_q, -step, step)
        g = float(np.clip(target_grip, 0.0, 1.0))
        g = self.last_grip + float(np.clip(g - self.last_grip, -self.grip_step, self.grip_step))
        self.last_q, self.last_grip = q, g
        return q.copy(), g
