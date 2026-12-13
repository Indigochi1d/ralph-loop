"""Reads every camera on its own thread and keeps the newest frame with its capture time. LOCKED."""

from __future__ import annotations

import threading
import time
from typing import Any

import cv2
import numpy as np


class Camera:
    def __init__(self, name: str, cfg: dict[str, Any]):
        self.name = name
        dev = cfg["device"]
        self.cap = cv2.VideoCapture(dev, cv2.CAP_V4L2) if isinstance(dev, str) and dev.startswith("/dev/") else cv2.VideoCapture(dev)
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.get("width", 1280))
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.get("height", 720))
        self.cap.set(cv2.CAP_PROP_FPS, cfg.get("fps", 30))
        if not self.cap.isOpened():
            raise RuntimeError(f"camera {name}: cannot open {dev!r}")
        self.frame: np.ndarray | None = None
        self.t = 0.0
        self.lock = threading.Lock()
        self.running = True
        self.thread = threading.Thread(target=self._run, name=f"cam-{name}", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        while self.running:
            ok, frame = self.cap.read()
            if not ok:
                time.sleep(0.01)
                continue
            with self.lock:
                self.frame, self.t = frame, time.monotonic()

    def latest(self) -> tuple[np.ndarray | None, float]:
        with self.lock:
            return self.frame, self.t

    def release(self) -> None:
        self.running = False
        self.thread.join(timeout=1.0)
        self.cap.release()


class CameraHub:
    def __init__(self, cfg: dict[str, dict[str, Any]]):
        self.cams = {name: Camera(name, c) for name, c in cfg.items()}
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and any(c.latest()[0] is None for c in self.cams.values()):
            time.sleep(0.05)
        missing = [n for n, c in self.cams.items() if c.latest()[0] is None]
        if missing:
            self.release()
            raise RuntimeError(f"no frames from {missing} (check /dev/v4l/by-path, the USB hub, other apps)")

    def latest(self, name: str) -> tuple[np.ndarray | None, float]:
        return self.cams[name].latest() if name in self.cams else (None, 0.0)

    def release(self) -> None:
        for c in self.cams.values():
            c.release()
