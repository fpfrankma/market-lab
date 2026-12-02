"""Construction checks for the ORF estimator: the weight, and the oil lag.

These are pre-registration criteria A.2 and A.3 in
`docs/OIL_ORF_CALIBRATION_PREREGISTRATION.md` §5, not general regression tests.
A.2 asks that `1/d^2` reproduce by hand on a constructed example with known
dates; A.3 asks for an assertion that no oil observation dated at or after the
CAR3 quarter can enter a beta.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from marketlab.studies.orf_core import commodity_betas, weighted_car3

QEND = date(2010, 9, 30).toordinal()


def test_weight_is_one_over_days_squared_hand_checked():
    r"""One industry, three announcement dates in 2010 Q4, one firm.

    quarter end 2010-09-30, so

        2010-10-01 -> d =  1  -> w = 1
        2010-10-11 -> d = 11  -> w = 1/121     = 0.008264462809917355
        2010-11-30 -> d = 61  -> w = 1/3721    = 0.00026874495  (1/61^2)

    firm 0's own CAR3 on those three sessions is 0.10, 0.20, 0.30, so

        numerator   = 1*0.10 + 0.20/121 + 0.30/3721
                    = 0.10 + 0.001652892561983471 + 0.0000806234883096
                    = 0.1017335160502931
        denominator = 1 + 1/121 + 1/3721
                    = 1.0085332077712
        wCAR3       = 0.100873...
    """
    w1, w2, w3 = 1.0, 1.0 / 121.0, 1.0 / 3721.0
    expected = (w1 * 0.10 + w2 * 0.20 + w3 * 0.30) / (w1 + w2 + w3)

    car = np.full((1, 5), np.nan, dtype=np.float32)
    car[0, 1], car[0, 2], car[0, 3] = 0.10, 0.20, 0.30
    ann = {201012: [(0, 1, date(2010, 10, 1).toordinal()),
                    (0, 2, date(2010, 10, 11).toordinal()),
                    (0, 3, date(2010, 11, 30).toordinal())]}
    out, stats = weighted_car3(car, ann, np.array([30]), [201012],
                              np.arange(5), {201012: QEND})
    assert out[0, 0] == pytest.approx(expected, rel=1e-6)
    assert out[0, 0] == pytest.approx(0.1008734, abs=1e-6)
    # an equal-weighted average would be 0.20; the weighting must dominate
    assert abs(float(out[0, 0]) - 0.20) > 0.09
    assert stats["announcements"] == 3


def test_earliest_announcer_dominates_the_weighted_mean():
    """Two dates 1 and 45 days after quarter end: the later one carries
    1/2025 of the weight, so it moves the mean by well under a basis point."""
    car = np.full((1, 4), np.nan, dtype=np.float32)
    car[0, 1], car[0, 2] = 0.01, 1.00
    ann = {201012: [(0, 1, QEND + 1), (0, 2, QEND + 45)]}
    out, _ = weighted_car3(car, ann, np.array([30]), [201012], np.arange(4),
                           {201012: QEND})
    assert out[0, 0] == pytest.approx((0.01 + 1.00 / 2025) / (1 + 1 / 2025), rel=1e-5)
    assert float(out[0, 0]) < 0.0106


def test_wcar3_is_the_firms_own_car3_on_its_industrys_announcement_days():
    """Firms 0 and 1 share an industry and announce on different days. Firm 0's
    value must combine FIRM 0's CAR3 on both days -- not firm 1's.

    This is the correction revision 2 made: makeWghtFctn.m overwrites the peer
    permnos with firm j's before joining the abnormal-return table.
    """
    car = np.full((2, 4), np.nan, dtype=np.float32)
    car[0, 1], car[0, 2] = 0.10, 0.50        # firm 0 on day 1 and day 2
    car[1, 1], car[1, 2] = -9.0, -9.0        # firm 1, deliberately extreme
    ann = {201012: [(0, 1, QEND + 1), (1, 2, QEND + 1)]}
    out, _ = weighted_car3(car, ann, np.array([30, 30]), [201012], np.arange(4),
                           {201012: QEND})
    # both announcement days carry weight 1 (both d = 1), so firm 0 gets the
    # mean of ITS OWN 0.10 and 0.50.
    assert out[0, 0] == pytest.approx(0.30, rel=1e-5)
    assert out[1, 0] == pytest.approx(-9.0, rel=1e-5)


def test_a_firm_in_another_industry_is_not_touched():
    car = np.full((2, 4), np.nan, dtype=np.float32)
    car[:, 1] = 0.10
    ann = {201012: [(0, 1, QEND + 1)]}
    out, _ = weighted_car3(car, ann, np.array([30, 31]), [201012], np.arange(4),
                           {201012: QEND})
    assert np.isfinite(out[0, 0]) and np.isnan(out[1, 0])


def test_an_announcement_on_or_before_the_quarter_end_is_rejected():
    """1/d^2 is undefined at d = 0 and wrong-signed for d < 0."""
    car = np.full((1, 4), 0.10, dtype=np.float32)
    ann = {201012: [(0, 1, QEND), (0, 2, QEND - 5)]}
    out, stats = weighted_car3(car, ann, np.array([30]), [201012], np.arange(4),
                               {201012: QEND})
    assert stats["nonpositive_gap"] == 2
    assert np.isnan(out[0, 0])


def test_a_firm_with_no_industry_is_excluded():
    car = np.full((1, 4), 0.10, dtype=np.float32)
    ann = {201012: [(0, 1, QEND + 1)]}
    out, _ = weighted_car3(car, ann, np.array([0]), [201012], np.arange(4),
                           {201012: QEND})
    assert np.isnan(out[0, 0])


# ------------------------------------------------------------------ the oil lag

def test_no_oil_observation_at_or_after_the_car3_quarter_enters_a_beta():
    """Criterion A.3. Perturbing the oil change AT the formation quarter must
    leave the beta untouched -- it may only enter `predictedCAR`."""
    rng = np.random.default_rng(3)
    n_q = 20
    wcar = rng.normal(0, 0.01, (4, n_q))
    oil = rng.normal(0, 5.0, n_q)
    beta_a, pred_a = commodity_betas(wcar, oil)

    oil_b = oil.copy()
    oil_b[15] += 1000.0                     # the formation quarter we examine
    beta_b, pred_b = commodity_betas(wcar, oil_b)

    assert np.allclose(beta_a[:, 15], beta_b[:, 15], equal_nan=True), \
        "the contemporaneous oil change leaked into the beta"
    assert not np.allclose(pred_a[:, 15], pred_b[:, 15], equal_nan=True), \
        "the contemporaneous oil change must enter predictedCAR"


def test_the_test_above_is_not_vacuous():
    """Perturbing a quarter the beta IS allowed to see must change it."""
    rng = np.random.default_rng(4)
    n_q = 20
    wcar = rng.normal(0, 0.01, (4, n_q))
    oil = rng.normal(0, 5.0, n_q)
    base = commodity_betas(wcar, oil)[0]
    for k in (3, 9, 14):                    # inside 15-12 .. 15-1
        bumped = oil.copy()
        bumped[k] += 50.0
        assert not np.allclose(base[:, 15], commodity_betas(wcar, bumped)[0][:, 15],
                               equal_nan=True), f"quarter {k} should be in the window"


def test_the_beta_window_is_exactly_twelve_lagged_quarters():
    rng = np.random.default_rng(5)
    n_q = 20
    wcar = rng.normal(0, 0.01, (3, n_q))
    oil = rng.normal(0, 5.0, n_q)
    base = commodity_betas(wcar, oil)[0]
    for k in (0, 1, 2):                     # strictly before 15-12 = 3
        bumped = oil.copy()
        bumped[k] += 50.0
        assert np.allclose(base[:, 15], commodity_betas(wcar, bumped)[0][:, 15],
                           equal_nan=True), f"quarter {k} is outside the window"


def test_beta_needs_all_twelve_wcar3_observations():
    """A single missing wCAR3 kills every formation whose 12-quarter y window
    contains it -- quarters 8..19 for a gap at 8 -- and no more."""
    rng = np.random.default_rng(6)
    n_q = 24
    wcar = rng.normal(0, 0.01, (2, n_q))
    wcar[1, 8] = np.nan
    oil = rng.normal(0, 5.0, n_q)
    beta, _ = commodity_betas(wcar, oil)
    assert np.isfinite(beta[0, 15]) and np.isnan(beta[1, 15])
    assert np.isnan(beta[1, 19]), "quarter 19 still spans y index 8"
    assert np.isfinite(beta[1, 20]), "recovers once the gap leaves the window"


def test_the_first_formation_needs_thirteen_quarters_of_history():
    """y spans quarter indices q-11..q and x spans q-12..q-1, so the earliest
    formation is q = 12 -- thirteen quarters after the first wCAR3."""
    wcar = np.ones((1, 14), dtype=np.float64)
    wcar[0] = np.arange(14, dtype=np.float64)
    oil = np.arange(14, dtype=np.float64) + 1.0
    beta, _ = commodity_betas(wcar, oil)
    assert np.isnan(beta[0, 11])
    assert np.isfinite(beta[0, 12])


def test_beta_recovers_a_known_slope():
    oil = np.array([1., 3., 2., 5., 4., 7., 6., 9., 8., 11., 10., 13., 12., 15.])
    # y_q = 0.004 * x_{q-1} + 0.01, so the fitted slope must be 0.004.
    y = np.full(14, np.nan)
    y[1:] = 0.004 * oil[:-1] + 0.01
    beta, pred = commodity_betas(y.reshape(1, -1), oil)
    assert beta[0, 13] == pytest.approx(0.004, rel=1e-9)
    assert pred[0, 13] == pytest.approx(0.004 * 15.0, rel=1e-9)
