"""Market-return construction, tested on the six ways it can silently go wrong.

The published `dmkt` is the Fama-French daily market factor -- the CRSP
value-weighted excess return. `load_ff_daily` reads exactly that. The
value-weighted series built from our own panel is a diagnostic on our universe,
but it is diagnostic only if its timing is right, so the timing is what these
tests pin.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from marketlab.studies.market_return import (
    compare_series, ew_market_return, parse_ff_daily, vw_market_return,
)

FF_TEXT = """This file was created by using the 202607 CRSP database.
The Tbill return is the simple daily rate.

,Mkt-RF,SMB,HML,RF
20141230,    0.50,   -0.23,   -0.28,    0.01
20141231,   -1.00,   -0.34,   -0.03,    0.01
20150102,    0.25,    0.29,   -0.38,    0.01
20150105,   -1.80,    0.10,    0.20,    0.01

Copyright 2026 Eugene F. Fama and Kenneth R. French
"""


def test_ff_parse_truncates_at_end_and_converts_percent():
    ff = parse_ff_daily(FF_TEXT, end=date(2014, 12, 31))
    assert list(ff.sessions) == [20141230, 20141231]
    assert ff.mkt_rf[0] == pytest.approx(0.005)
    assert ff.mkt_rf[1] == pytest.approx(-0.010)
    assert ff.rf[0] == pytest.approx(0.0001)


def test_ff_parse_admits_no_2015_observation_under_any_reading():
    """The boundary is the reason this whole calibration exists. If a 2015 row
    can reach the caller, nothing downstream can be trusted."""
    ff = parse_ff_daily(FF_TEXT, end=date(2014, 12, 31))
    assert int(ff.sessions.max()) < 20150101
    assert len(ff.sessions) == len(ff.mkt_rf) == len(ff.rf)


def test_ff_aligned_to_marks_absent_sessions_nan_not_zero():
    ff = parse_ff_daily(FF_TEXT, end=date(2014, 12, 31))
    out = ff.aligned_to([20141229, 20141230, 20141231])
    assert np.isnan(out.mkt_rf[0]), "a missing market day must not become a flat day"
    assert out.mkt_rf[1] == pytest.approx(0.005)


# --------------------------------------------------------------- value weights

def test_weight_is_the_lagged_cap_not_the_contemporaneous_one():
    """Two names, equal prior caps, opposite returns, and a cap that explodes on
    the return day. With lagged weights the market return is ~0; with
    contemporaneous weights the winner dominates."""
    prices = np.array([[100.0, 200.0],        # +100%
                       [100.0,  50.0]])       # -50%
    cap = np.array([[1e9, 2e9],               # doubles on the return day
                    [1e9, 0.5e9]])
    mkt, n = vw_market_return(prices, cap, min_names=2)
    assert n[1] == 2
    assert mkt[1] == pytest.approx(0.25)      # (1.0 - 0.5) / 2, equal prior caps
    contemporaneous = (2e9 * 1.0 + 0.5e9 * -0.5) / 2.5e9
    assert mkt[1] != pytest.approx(contemporaneous)


def test_first_session_has_no_return_and_no_weight():
    prices = np.array([[100.0, 110.0], [100.0, 90.0]])
    cap = np.full((2, 2), 1e9)
    mkt, n = vw_market_return(prices, cap, min_names=1)
    assert np.isnan(mkt[0]) and n[0] == 0


def test_delisted_security_leaves_the_index_when_it_stops_printing():
    """B trades for two sessions then delists. Its last real return counts; the
    sessions after it do not, and its weight must leave the denominator."""
    prices = np.array([[100.0, 110.0, 121.0],
                       [100.0,  90.0, np.nan]])
    cap = np.array([[1e9, 1e9, 1e9],
                    [1e9, 1e9, np.nan]])
    mkt, n = vw_market_return(prices, cap, min_names=1)
    assert n[1] == 2 and mkt[1] == pytest.approx(0.0)     # +10% and -10%
    assert n[2] == 1 and mkt[2] == pytest.approx(0.10)    # A alone


def test_missing_market_cap_excludes_the_name_from_both_sides():
    prices = np.array([[100.0, 110.0], [100.0, 200.0]])
    cap = np.array([[1e9, 1e9], [np.nan, 1e9]])
    mkt, n = vw_market_return(prices, cap, min_names=1)
    assert n[1] == 1
    assert mkt[1] == pytest.approx(0.10), "the capless doubling must not enter"


def test_newly_listed_security_enters_only_after_its_first_full_interval():
    """B's first print is session 1, so its first measurable return spans 1->2.
    At session 1 it has no prior price and no prior cap and must not count."""
    prices = np.array([[100.0, 110.0, 121.0],
                       [np.nan, 50.0,  60.0]])
    cap = np.array([[1e9, 1e9, 1e9],
                    [np.nan, 1e9, 1e9]])
    mkt, n = vw_market_return(prices, cap, min_names=1)
    assert n[1] == 1 and mkt[1] == pytest.approx(0.10)
    assert n[2] == 2
    assert mkt[2] == pytest.approx((0.10 + 0.20) / 2)


def test_split_adjusted_prices_give_the_economic_return():
    """A 2-for-1 split on the middle session. On a total-return basis the price
    series is continuous, so the return is the real +10% and not -45%."""
    adjusted = np.array([[100.0, 110.0, 121.0]])
    cap = np.full((1, 3), 1e9)
    mkt, _ = vw_market_return(adjusted, cap, min_names=1)
    assert mkt[1] == pytest.approx(0.10)
    as_traded = np.array([[100.0, 55.0, 60.5]])          # unadjusted, post-split
    bad, _ = vw_market_return(as_traded, cap, min_names=1)
    assert bad[1] == pytest.approx(-0.45)


def test_eligibility_mask_is_read_at_t_minus_1():
    """Eligibility gates the weight, and the weight is a t-1 quantity, so a name
    that becomes ineligible at t still contributes its t-1 weight to the return
    it actually earned."""
    prices = np.array([[100.0, 110.0], [100.0, 200.0]])
    cap = np.full((2, 2), 1e9)
    eligible = np.array([[True, True], [True, False]])
    mkt, n = vw_market_return(prices, cap, eligible, min_names=1)
    assert n[1] == 2, "screening on the t-1 mask must keep B's t-1 weight"
    ineligible_before = np.array([[True, True], [False, True]])
    mkt2, n2 = vw_market_return(prices, cap, ineligible_before, min_names=1)
    assert n2[1] == 1 and mkt2[1] == pytest.approx(0.10)


def test_min_names_floor_blanks_a_thin_session():
    prices = np.array([[100.0, 110.0]])
    cap = np.full((1, 2), 1e9)
    mkt, _ = vw_market_return(prices, cap, min_names=5)
    assert np.isnan(mkt[1])


def test_equal_weighting_differs_from_value_weighting_as_expected():
    prices = np.array([[100.0, 110.0], [100.0, 90.0]])
    cap = np.array([[9e9, 9e9], [1e9, 1e9]])
    vw, _ = vw_market_return(prices, cap, min_names=1)
    ew, _ = ew_market_return(prices, min_names=1)
    assert vw[1] == pytest.approx((9 * 0.10 + 1 * -0.10) / 10)
    assert ew[1] == pytest.approx(0.0)


def test_compare_series_reports_construction_statistics_only():
    rng = np.random.default_rng(0)
    a = rng.normal(0, 0.01, 500)
    b = a + rng.normal(0, 0.002, 500)
    out = compare_series(a, b)
    assert set(out) >= {"n", "corr", "mean_a_bp", "vol_a_ann", "rmse_bp"}
    assert out["corr"] > 0.9
    assert "sharpe" not in out and "alpha" not in out
