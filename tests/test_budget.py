import pytest

from ralph_robot import budget


def test_caps_and_persistence():
    budget.set_caps({"dream": 2, "llm": 1})
    budget.spend("dream")
    budget.spend("dream")
    with pytest.raises(budget.BudgetExceeded):
        budget.spend("dream")
    assert budget.counts()["dream"] == 2
    assert budget.remaining("dream") == 0
