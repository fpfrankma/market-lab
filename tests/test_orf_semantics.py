"""Return-semantics tests: raw vs excess, and product vs sum.

Traced from source, not inferred from names:

  * `makeCRSPDailyData.m`   dret_x_dl(rowIndex,c) = crsp_dsf.ret(indInTable)
  * `makeCRSPDailyDerivedVariables.m`
        dret = dret_x_dl;  ...  dret(r+1,c) = crsp_dsedelist.dlret(i);
    -> `dret` is the CRSP RAW holding-period return with the delisting return
       written in. No risk-free rate is removed at any point.
  * `getFFDailyFactors.m` downloads F-F_Research_Data_Factors_daily_CSV.zip and
    stores dmkt, drf = MKT/100, RF/100
    -> `dmkt` is ALREADY an excess return (Mkt-RF).
  * `make_daily_betas.m`   thisY = dret(dRange,:) - drf(dRange)
    -> the risk-free rate IS subtracted on the left of the beta regression.
  * `make_weighting_function.m`   xret = dret - dcapmb .* dmkt
    -> the risk-free rate is NOT subtracted in the abnormal return.

Those two conventions sit three lines apart in the published code, and the
difference is small enough day to day to pass a smell test. These tests make it
fail loudly instead.
"""

from __future__ import annotations

import numpy as np
import pytest

from marketlab.studies.orf_core import (
    abnormal_returns, car3, rolling_dimson_beta,
)

# ---------------------------------------------------------------- the 3-day case
#
#   beta  b        = 1.5
#   market m       = [ +1.00%, -2.00%, +0.50% ]     (already excess)
#   riskfree rf    = [ +0.10%, +0.10%, +0.10% ]
#   raw return r   = [ +2.00%, -1.00%, +1.50% ]
#
# correct:  x_t = r_t - b m_t
#   x = [0.020 - 0.015, -0.010 + 0.030, 0.015 - 0.0075] = [0.0050, 0.0200, 0.0075]
#   CAR3 = 1.0050 * 1.0200 * 1.0075 - 1 = 0.03278825
#
# if the risk-free rate were wrongly removed from r as well, x would be
#   [0.0040, 0.0190, 0.0065] and CAR3 = 1.0040 * 1.0190 * 1.0065 - 1 = 0.029725994
#
# if CAR3 were summed rather than compounded, it would be 0.0325.

B = 1.5
MKT = np.array([0.010, -0.020, 0.005])
RF = np.array([0.001, 0.001, 0.001])
RAW = np.array([0.020, -0.010, 0.015])

CAR3_CORRECT = 0.03278825
CAR3_IF_EXCESS_MIXED_IN = 0.029725994
CAR3_IF_SUMMED = 0.0325


def _car3_of(returns):
    beta = np.full((1, 3), B, dtype=np.float32)
    x = abnormal_returns(returns.reshape(1, 3).astype(np.float32), beta,
                         MKT.astype(np.float32))
    padded = np.concatenate([x, x], axis=1)[:, :3]      # keep shape, use index 1
    return float(car3(padded)[0, 1]), x


def test_abnormal_return_uses_the_raw_return_not_the_excess_return():
    _, x = _car3_of(RAW)
    assert x[0].tolist() == pytest.approx([0.0050, 0.0200, 0.0075], abs=1e-9)


def test_hand_calculated_car3_matches_and_would_fail_if_returns_were_mixed():
    """The test the whole module exists for."""
    beta = np.full((1, 3), B, dtype=np.float32)
    x = abnormal_returns(RAW.reshape(1, 3).astype(np.float32), beta,
                         MKT.astype(np.float32)).astype(np.float64)
    got = float((1 + x[0, 0]) * (1 + x[0, 1]) * (1 + x[0, 2]) - 1)
    assert got == pytest.approx(CAR3_CORRECT, abs=1e-9)

    x_bad = abnormal_returns((RAW - RF).reshape(1, 3).astype(np.float32), beta,
                             MKT.astype(np.float32)).astype(np.float64)
    bad = float((1 + x_bad[0, 0]) * (1 + x_bad[0, 1]) * (1 + x_bad[0, 2]) - 1)
    assert bad == pytest.approx(CAR3_IF_EXCESS_MIXED_IN, abs=1e-9)
    assert abs(got - bad) > 3e-3, "the two conventions must be distinguishable"


def test_car3_is_a_product_of_gross_returns_not_a_sum():
    x = np.array([[np.nan, 0.0050, 0.0200, 0.0075, np.nan]], dtype=np.float32)
    # CAR3 centred on index 2 spans indices 1..3.
    got = float(car3(x)[0, 2])
    assert got == pytest.approx(CAR3_CORRECT, abs=1e-6)
    assert got != pytest.approx(CAR3_IF_SUMMED, abs=1e-6)


def test_car3_needs_all_three_days():
    x = np.array([[0.01, np.nan, 0.02, 0.03, 0.01]], dtype=np.float32)
    out = car3(x)
    assert np.isnan(out[0, 1]) and np.isnan(out[0, 2])
    assert np.isfinite(out[0, 3])


def test_car3_edges_are_missing():
    x = np.full((1, 5), 0.01, dtype=np.float32)
    out = car3(x)
    assert np.isnan(out[0, 0]) and np.isnan(out[0, -1])


# ------------------------------------------------------------- the beta regression

def _synthetic(n=400, seed=0):
    """r_t = rf_t + alpha + 2.0 m_t + 0.5 m_{t-1}, with rf correlated to m.

    The correlation is what makes the test bite: with a constant risk-free rate
    the intercept absorbs the mistake and the slopes are unchanged.
    """
    rng = np.random.default_rng(seed)
    m = rng.normal(0, 0.01, n)
    rf = 0.0001 + 0.05 * m
    mlag = np.concatenate(([np.nan], m[:-1]))
    r = rf + 0.001 + 2.0 * m + 0.5 * mlag
    return m, rf, r


def test_beta_is_the_sum_of_contemporaneous_and_lagged_coefficients():
    m, rf, r = _synthetic()
    beta = rolling_dimson_beta(r.reshape(1, -1).astype(np.float32), m, rf,
                               window=252, min_obs=252)
    assert beta[0, -1] == pytest.approx(2.5, abs=1e-6), \
        "must be res.beta(2) + res.beta(3), not res.beta(2)"


def test_forgetting_to_subtract_the_risk_free_rate_changes_the_beta():
    """Feed the same data with rf set to zero: the regression then sees
    r itself on the left, and the rf-in-market component biases the slope."""
    m, rf, r = _synthetic()
    right = rolling_dimson_beta(r.reshape(1, -1).astype(np.float32), m, rf,
                                window=252, min_obs=252)[0, -1]
    wrong = rolling_dimson_beta(r.reshape(1, -1).astype(np.float32), m,
                                np.zeros_like(rf), window=252, min_obs=252)[0, -1]
    assert right == pytest.approx(2.5, abs=1e-6)
    assert wrong == pytest.approx(2.55, abs=1e-6)


def test_beta_window_is_252_sessions_ending_at_the_observation():
    m, rf, r = _synthetic(n=300)
    beta = rolling_dimson_beta(r.reshape(1, -1).astype(np.float32), m, rf,
                               window=252, min_obs=252)
    # index 0 is NaN in the lagged market, so the first full window ends at 252.
    assert np.isnan(beta[0, 251])
    assert np.isfinite(beta[0, 252])
    assert np.isnan(beta[0, 250])


def test_a_single_missing_return_removes_the_windows_that_contain_it():
    m, rf, r = _synthetic(n=600)
    r2 = r.copy()
    r2[300] = np.nan
    beta = rolling_dimson_beta(r2.reshape(1, -1).astype(np.float32), m, rf,
                               window=252, min_obs=252)
    assert np.isnan(beta[0, 300]) and np.isnan(beta[0, 551])
    assert np.isfinite(beta[0, 552]), "the window must recover once it clears"


def test_many_securities_give_the_same_answer_as_one():
    m, rf, r = _synthetic(n=400)
    stacked = np.vstack([r, r * 2.0 - rf]).astype(np.float32)
    beta = rolling_dimson_beta(stacked, m, rf, window=252, min_obs=252, chunk=1)
    assert beta[0, -1] == pytest.approx(2.5, abs=1e-6)
    single = rolling_dimson_beta(stacked[1:2], m, rf, window=252, min_obs=252)
    assert beta[1, -1] == pytest.approx(float(single[0, -1]), abs=1e-6)
