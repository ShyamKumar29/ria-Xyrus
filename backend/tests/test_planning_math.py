"""Goal maths verified against hand calculations (values computed independently, see comments)."""
import pytest
from app.services.planning.goals import (
    future_cost,
    fv_lumpsum,
    fv_unit_sip,
    monthly_rate,
    retirement_corpus_needed,
    sip_required_constant,
)


def test_monthly_rate():
    # (1.12)^(1/12) - 1 = 0.0094887929...
    assert monthly_rate(0.12) == pytest.approx(0.0094887929, rel=1e-8)


def test_future_cost():
    # 5,00,000 x 1.06^10 = 8,95,423.85
    assert future_cost(500_000, 0.06, 10) == pytest.approx(895_423.85, abs=0.01)


def test_sip_annuity_due_formula():
    # SIP = FV r / (((1+r)^n - 1)(1+r)); FV=10L, 12% p.a., 120 months -> 4,463.57
    assert sip_required_constant(1_000_000, 0.12, 120) == pytest.approx(4463.57, abs=0.01)


def test_unit_sip_matches_formula():
    r = monthly_rate(0.12)
    assert 1_000_000 / fv_unit_sip([r] * 120) == pytest.approx(sip_required_constant(1_000_000, 0.12, 120), rel=1e-10)


def test_twelve_month_sip_by_hand():
    # Rs 1,000 at the start of each month for 12 months at 12% p.a. -> 12,766.50
    assert 1000 * fv_unit_sip([monthly_rate(0.12)] * 12) == pytest.approx(12766.50, abs=0.01)


def test_step_up_reduces_initial_sip():
    r = [monthly_rate(0.10)] * 180
    assert 1 / fv_unit_sip(r, 0.10) < 1 / fv_unit_sip(r)


def test_zero_gap_needs_no_sip():
    assert sip_required_constant(0, 0.1, 120) == 0.0


def test_lumpsum_growth():
    assert fv_lumpsum(100, [monthly_rate(0.1)] * 12) == pytest.approx(110.0, rel=1e-12)


def test_retirement_corpus_zero_real_rate():
    # when return == inflation and withdrawals step up yearly, PV ~ months x first withdrawal (within discounting)
    pv = retirement_corpus_needed(10_000, 1, 0.0, 0.0)
    assert pv == pytest.approx(120_000)
