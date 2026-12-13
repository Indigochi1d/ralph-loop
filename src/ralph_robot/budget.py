"""Day-long call counters with hard caps, kept on disk so they survive restarts. LOCKED.

Every Dream get_action and every LLM/STT call goes through spend(). Past the cap it raises BudgetExceeded and the
runner stops real rounds. Caps come from config/site.toml [budget]; RALPH_STATE_DIR moves the file (tests).
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

_lock = threading.Lock()
_caps: dict[str, int] | None = None


class BudgetExceeded(RuntimeError):
    pass


def _path() -> Path:
    from .settings import STATE_DIR

    base = Path(os.environ.get("RALPH_STATE_DIR", STATE_DIR))
    base.mkdir(parents=True, exist_ok=True)
    return base / "budget.json"


def _load_caps() -> dict[str, int]:
    global _caps
    if _caps is None:
        try:
            from .settings import load_settings

            s = load_settings()
            _caps = {"dream": int(s.get("budget.max_dream_calls", 4000)), "llm": int(s.get("budget.max_llm_calls", 3000))}
        except Exception:
            _caps = {"dream": 4000, "llm": 3000}
    return _caps


def set_caps(caps: dict[str, int] | None) -> None:
    """Tests: override (or reset with None) the caps."""
    global _caps
    _caps = caps


def counts() -> dict[str, int]:
    p = _path()
    if not p.exists():
        return {"dream": 0, "llm": 0}
    return {"dream": 0, "llm": 0, **json.loads(p.read_text())}


def spend(kind: str, n: int = 1) -> None:
    with _lock:
        c = counts()
        cap = _load_caps().get(kind)
        if cap is not None and c.get(kind, 0) + n > cap:
            raise BudgetExceeded(f"{kind} budget used up: {c.get(kind, 0)}/{cap}")
        c[kind] = c.get(kind, 0) + n
        tmp = _path().with_suffix(".tmp")
        tmp.write_text(json.dumps(c))
        tmp.replace(_path())


def remaining(kind: str) -> int:
    cap = _load_caps().get(kind, 0)
    return cap - counts().get(kind, 0)
