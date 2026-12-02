"""Cost model, capacity, and the structural guards.

The rejection criterion changed here and the tests carry the reason: an effect
concentrated in microcaps is NOT a failure for a $1,000 account -- it may be the
only edge available to us. What disqualifies a strategy is failing to survive
execution at our intended size, or unacceptable exit risk.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from marketlab.costs import (
    AlphaClaimError, BacktestResult, BucketResult, CostAssumptions,
    LiquidityBucket, SensitivityRun, corwin_schultz_spread, daily_volatility,
    estimate_spread, estimated_capacity, regulatory_fees, round_trip_cost,
)
from marketlab.prices.base import Bar, DataGrade


def bar(day, high, low, close=None, volume=1_000_000):
    return Bar(security_id="X", day=day, open=None, high=Decimal(str(high)),
               low=Decimal(str(low)), close=Decimal(str(close if close else high)),
               volume=volume)


# ---------------------------------------------------------------------------
# Corwin-Schultz
# ---------------------------------------------------------------------------

def test_wider_ranges_imply_wider_spreads():
    tight = corwin_schultz_spread(bar(date(2024, 5, 1), 100.10, 100.00),
                                  bar(date(2024, 5, 2), 100.12, 100.02))
    wide = corwin_schultz_spread(bar(date(2024, 5, 1), 102.00, 98.00),
                                 bar(date(2024, 5, 2), 102.50, 98.50))
    assert tight is not None and wide is not None
    assert wide > tight


def test_negative_estimates_are_clamped_to_zero():
    """A negative cost would credit the strategy for trading."""
    s = corwin_schultz_spread(bar(date(2024, 5, 1), 105.0, 95.0),
                              bar(date(2024, 5, 2), 105.0, 95.0))
    assert s is not None and s >= 0.0


def test_degenerate_bars_return_none_not_zero():
    assert corwin_schultz_spread(bar(date(2024, 5, 1), 0, 0),
                                 bar(date(2024, 5, 2), 100, 99)) is None
    inverted = Bar("X", date(2024, 5, 1), None, Decimal("98"), Decimal("102"),
                   Decimal("100"), 1000)
    assert corwin_schultz_spread(inverted, bar(date(2024, 5, 2), 100, 99)) is None


def test_estimate_spread_needs_enough_observations():
    bars = [bar(date(2024, 5, d), 100 + d * 0.1, 99 + d * 0.1) for d in range(1, 5)]
    assert estimate_spread(bars, min_observations=10) is None
    many = [bar(date(2024, 5, 1), 100 + i * 0.01, 99 + i * 0.01) for i in range(30)]
    assert estimate_spread(many, min_observations=10) is not None


def test_daily_volatility_needs_history():
    assert daily_volatility([bar(date(2024, 5, d), 100, 99) for d in range(1, 10)]) is None
    varied = [bar(date(2024, 5, 1), 100, 99, close=100 + (i % 7)) for i in range(40)]
    assert daily_volatility(varied) is not None


# ---------------------------------------------------------------------------
# Spread vs impact (amendment 3)
# ---------------------------------------------------------------------------

def test_spread_and_impact_are_reported_separately():
    c = round_trip_cost(spread=0.01, notional=10_000, adv=5_000_000,
                        volatility=0.03, assumptions=CostAssumptions())
    assert c.spread_cost > 0 and c.impact_cost > 0
    assert c.total == pytest.approx(c.spread_cost + c.impact_cost)


def test_spread_cost_is_size_independent_but_impact_is_not():
    """The distinction that makes capacity answerable at all."""
    a = CostAssumptions()
    small = round_trip_cost(spread=0.01, notional=1_000, adv=5e6,
                            volatility=0.03, assumptions=a)
    large = round_trip_cost(spread=0.01, notional=100_000, adv=5e6,
                            volatility=0.03, assumptions=a)
    assert small.spread_cost == pytest.approx(large.spread_cost)
    assert large.impact_cost > small.impact_cost


def test_impact_follows_square_root_not_linear():
    """100x the order should raise impact ~10x, not 100x."""
    a = CostAssumptions(max_participation=1.0)
    one = round_trip_cost(spread=0.0, notional=1_000, adv=1e6,
                          volatility=0.03, assumptions=a)
    hundred = round_trip_cost(spread=0.0, notional=100_000, adv=1e6,
                              volatility=0.03, assumptions=a)
    assert hundred.impact_cost / one.impact_cost == pytest.approx(10.0, rel=0.01)


def test_excessive_participation_is_unexecutable_not_cheap():
    c = round_trip_cost(spread=0.01, notional=900_000, adv=1_000_000,
                        volatility=0.03, assumptions=CostAssumptions())
    assert not c.executable
    assert "participation" in c.reason


def test_missing_adv_is_unexecutable():
    c = round_trip_cost(spread=0.01, notional=1_000, adv=None,
                        volatility=0.03, assumptions=CostAssumptions())
    assert not c.executable


def test_unknown_spread_falls_back_pessimistically():
    a = CostAssumptions(unknown_spread_fallback=0.02, extra_slippage_bps=0.0)
    unknown = round_trip_cost(spread=None, notional=1_000, adv=1e6,
                              volatility=0.03, assumptions=a)
    known = round_trip_cost(spread=0.001, notional=1_000, adv=1e6,
                            volatility=0.03, assumptions=a)
    assert unknown.spread_cost > known.spread_cost


def test_regulatory_fees_are_small_but_present():
    assert Decimal(0) < regulatory_fees(Decimal("100"), shares=3) < Decimal("0.01")


def test_finra_taf_is_capped():
    assert regulatory_fees(Decimal("1000000"), shares=10_000_000) < Decimal("40")


# ---------------------------------------------------------------------------
# Capacity
# ---------------------------------------------------------------------------

def test_capacity_scales_with_adv():
    a = CostAssumptions()
    thin = estimated_capacity(alpha=0.05, spread=0.005, adv=1e6,
                              volatility=0.03, assumptions=a)
    deep = estimated_capacity(alpha=0.05, spread=0.005, adv=1e8,
                              volatility=0.03, assumptions=a)
    assert thin is not None and deep is not None
    assert deep > thin


def test_capacity_is_zero_when_spread_alone_exceeds_alpha():
    """No order size works. Distinct from 'unknown', which is None."""
    assert estimated_capacity(alpha=0.001, spread=0.05, adv=1e6,
                              volatility=0.03, assumptions=CostAssumptions()) == 0.0


def test_capacity_is_none_without_adv():
    assert estimated_capacity(alpha=0.05, spread=0.005, adv=None,
                              volatility=0.03, assumptions=CostAssumptions()) is None


# ---------------------------------------------------------------------------
# Results and the alpha-claim guard
# ---------------------------------------------------------------------------

def result(grade, buckets=None, gross=0.02, spread=0.004, impact=0.001,
           sensitivity=None):
    return BacktestResult(
        label="peer_drift", grade=grade, provider_name="test",
        assumptions=CostAssumptions(), n_observations=500,
        gross_return=gross, spread_cost=spread, impact_cost=impact,
        turnover=4.0, buckets=buckets or {}, sensitivity=sensitivity or [],
    )


def buckets(**kwargs):
    out = {}
    for name, (gross, spread, impact, adv) in kwargs.items():
        b = LiquidityBucket(name)
        out[b] = BucketResult(bucket=b, n_observations=100, gross_return=gross,
                              spread_cost=spread, impact_cost=impact,
                              turnover=4.0, median_adv=adv)
    return out


def test_pipeline_summary_works_on_validation_data():
    summary = result(DataGrade.VALIDATION).pipeline_summary()
    assert summary["grade"] == "VALIDATION"
    assert summary["n_observations"] == 500


def test_alpha_summary_refuses_validation_data():
    with pytest.raises(AlphaClaimError, match="VALIDATION"):
        result(DataGrade.VALIDATION).alpha_summary()


def test_alpha_summary_works_on_research_data():
    summary = result(DataGrade.RESEARCH).alpha_summary()
    assert summary["net_return"] == pytest.approx(0.015)
    assert summary["spread_cost"] == pytest.approx(0.004)
    assert summary["impact_cost"] == pytest.approx(0.001)


# ---------------------------------------------------------------------------
# The corrected rejection criterion (amendment 3)
# ---------------------------------------------------------------------------

def test_microcap_only_alpha_is_tradable_for_a_tiny_account():
    """The correction. A $1,000 account's one structural advantage is that it
    can trade names too small to be worth an institution's time. A $100 order
    against $1M ADV is 0.01% participation -- entirely executable."""
    r = result(DataGrade.RESEARCH, buckets(
        micro=(0.05, 0.02, 0.005, 1e6),      # net +2.5%, $100 order = 0.01% ADV
        large=(0.005, 0.004, 0.002, 5e8),    # net -0.1%, eaten by costs
    ))
    assert r.survives_at_capital(100) is True


def test_same_edge_fails_at_institutional_size():
    """Same effect, same data, $5M order. Capacity is the binding constraint,
    and it is a property of the size, not of the signal."""
    r = result(DataGrade.RESEARCH, buckets(
        micro=(0.05, 0.02, 0.005, 1e6),      # profitable, but $5M is 500% of ADV
        large=(0.005, 0.004, 0.002, 5e8),    # reachable at $5M, but net negative
    ))
    assert r.survives_at_capital(5_000_000) is False


def test_no_positive_bucket_never_survives():
    r = result(DataGrade.RESEARCH, gross=0.001, spread=0.02, impact=0.005,
               buckets=buckets(micro=(0.001, 0.02, 0.005, 1e6)))
    assert r.survives_at_capital(100) is False


def test_capacity_is_reported_per_bucket():
    """Limited capacity is a fact to report, not a defect to reject on."""
    r = result(DataGrade.RESEARCH, buckets(
        micro=(0.05, 0.02, 0.005, 1e6), large=(0.01, 0.002, 0.0005, 5e8)))
    capacity = r.alpha_summary()["capacity_by_bucket"]
    assert capacity["micro"] is not None and capacity["large"] is not None
    assert capacity["large"] > capacity["micro"]


def test_intended_notional_is_echoed_with_the_verdict():
    summary = result(DataGrade.RESEARCH,
                     buckets(micro=(0.05, 0.02, 0.005, 1e6))
                     ).alpha_summary(intended_notional=100)
    assert summary["intended_notional"] == 100
    assert summary["survives_at_intended_capital"] is True


# ---------------------------------------------------------------------------
# Imputation fragility (amendment 2)
# ---------------------------------------------------------------------------

def test_result_stable_across_imputations_is_not_fragile():
    r = result(DataGrade.RESEARCH, sensitivity=[
        SensitivityRun("total_loss", "delisting return = -100%", 0.0148, 500),
        SensitivityRun("no_adjustment", "delisting return = 0%", 0.0152, 500),
    ])
    assert r.fragile_to_imputation() is False


def test_result_that_flips_on_imputation_is_flagged_fragile():
    """If the answer depends on what we guessed about delisted firms, it is a
    statement about the imputation, not about the market."""
    r = result(DataGrade.RESEARCH, sensitivity=[
        SensitivityRun("total_loss", "delisting return = -100%", -0.004, 500),
        SensitivityRun("no_adjustment", "delisting return = 0%", 0.030, 500),
    ])
    assert r.fragile_to_imputation() is True
    assert r.alpha_summary()["fragile_to_imputation"] is True


def test_no_sensitivity_runs_means_not_flagged():
    """Absence of evidence, not evidence of robustness -- but we do not invent
    a fragility verdict we have not tested for."""
    assert result(DataGrade.RESEARCH).fragile_to_imputation() is False


def test_assumptions_are_reported_with_the_result():
    assumptions = result(DataGrade.RESEARCH).alpha_summary()["assumptions"]
    for key in ("spread_capture", "extra_slippage_bps", "impact_coefficient",
                "max_participation"):
        assert key in assumptions
