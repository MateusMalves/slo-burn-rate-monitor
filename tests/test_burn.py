import pytest

from app.burn import burn_rate, error_budget, evaluate_window
from app.models import Severity


def test_burn_rate_at_budget_is_one():
    # 1% errors against a 99% target consumes the budget exactly on pace.
    assert burn_rate(1000, 10, 0.99) == pytest.approx(1.0)


def test_burn_rate_fast_burn():
    assert burn_rate(1000, 144, 0.99) == pytest.approx(14.4)


def test_burn_rate_no_data():
    assert burn_rate(0, 0, 0.99) is None


def test_window_does_not_fire_on_insufficient_data():
    result = evaluate_window(1, 14.4, Severity.PAGE, 10, 10, 0.99, min_events=50)
    assert result.sufficient_data is False
    assert result.firing is False


def test_error_budget_consumed_and_remaining():
    budget = error_budget(10_000, 50, 0.99, 30)
    assert budget.allowed_bad == pytest.approx(100)
    assert budget.consumed_ratio == pytest.approx(0.5)
    assert budget.remaining_ratio == pytest.approx(0.5)


def test_error_budget_exhausted():
    budget = error_budget(10_000, 250, 0.99, 30)
    assert budget.remaining_ratio < 0
