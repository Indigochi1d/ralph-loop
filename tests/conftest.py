"""L0 tests: LOCKED. They check the harness and the contract tuning/ must keep, never how well tuning/ does."""

import pytest

from ralph_robot import budget


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path, monkeypatch):
    monkeypatch.setenv("RALPH_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("RALPH_ALLOW_ROBOT", raising=False)
    budget.set_caps({"dream": 100, "llm": 100})
    yield
    budget.set_caps(None)


@pytest.fixture
def jcfg():
    return {
        "card_timeout_s": 3.0, "card_stable_s": 0.2, "card_min_frac": 0.04,
        "green": {"h": [40, 85], "s_min": 120, "v_min": 70},
        "red": {"h": [170, 8], "s_min": 140, "v_min": 70},
        "yellow": {"h": [20, 35], "s_min": 140, "v_min": 110},
        "ready_stable_s": 0.2, "ready_still_max": 4.0, "ready_ref_max": 14.0, "ready_timeout_s": 5.0,
        "pause_max_s": 1.0,
    }
