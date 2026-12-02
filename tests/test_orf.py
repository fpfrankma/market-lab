"""ORF calibration: boundary enforcement and the oil series.

The boundary tests are the ones that matter. Moore & Velikov's sample ends in
December 2021; running their specification to its published endpoint would read
all of validation and two years of holdout for a strategy family we intend to
extend. Those periods cannot be restored once read, so the refusal is tested
from three directions rather than asserted once.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from marketlab.studies.orf import (
    BETA_WINDOW_DAYS, BoundaryViolation, CALIBRATION_END, HORIZON_MONTHS,
    MIN_QUARTERS, OIL_LAG_QUARTERS, WEIGHT_EXPONENT, assert_bounded,
    load_oil_monthly, parse_fred_monthly, quarterly_transforms,
    refuse_if_not_pre2015,
)

ROOT = Path(__file__).resolve().parent.parent


def test_frozen_constants_match_the_authors_matlab():
    """Each of these was read from a specific line of the published code. If one
    changes, the document it came from must change with it."""
    assert BETA_WINDOW_DAYS == 252          # make_daily_betas.m: hor = 252
    assert WEIGHT_EXPONENT == 2             # makeWghtFctn.m: 1./daysSinceQtrStart.^2
    assert HORIZON_MONTHS == 36             # make_oil_response_forecasts.m
    assert MIN_QUARTERS == 12
    assert OIL_LAG_QUARTERS == 1            # makeCommodityBetas.m: i-36:3:i-3


# --------------------------------------------------------------- the boundary

@pytest.mark.parametrize("day", [
    date(2015, 1, 1), date(2015, 6, 30), date(2019, 12, 31),
    date(2021, 12, 31), date(2024, 12, 31),
])
def test_every_forbidden_end_is_refused(day):
    with pytest.raises(BoundaryViolation):
        refuse_if_not_pre2015(day)


@pytest.mark.parametrize("day", [date(2014, 12, 31), date(2010, 6, 30)])
def test_permitted_ends_pass(day):
    refuse_if_not_pre2015(day)


def test_the_published_sample_end_is_refused():
    """The specific mistake this guard exists to prevent."""
    with pytest.raises(BoundaryViolation):
        refuse_if_not_pre2015(date(2021, 12, 31))


def test_assert_bounded_catches_a_daily_session_past_the_line():
    assert_bounded(np.array([20141230, 20141231]), "sessions")
    with pytest.raises(BoundaryViolation):
        assert_bounded(np.array([20141231, 20150102]), "sessions")


def test_assert_bounded_handles_monthly_granularity():
    assert_bounded(np.array([201411, 201412]), "months")
    with pytest.raises(BoundaryViolation):
        assert_bounded(np.array([201412, 201501]), "months")


def test_runner_refuses_a_2015_end_with_exit_code_2():
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts/run_orf_calibration.py"),
         "--end", "2015-01-01"],
        capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 2, out.stderr
    assert "REFUSED" in out.stderr


def test_runner_rejects_a_forbidden_end_before_touching_any_data():
    """The refusal must come from argument parsing, not from a late assertion
    after gigabytes have already been read."""
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts/run_orf_calibration.py"),
         "--end", "2021-12-31"],
        capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 2, out.stderr
    assert "REFUSED" in out.stderr
    assert "Fama-French" not in out.stderr, "it started loading before refusing"


def test_runner_default_end_is_the_calibration_boundary():
    assert CALIBRATION_END == date(2014, 12, 31)


# ------------------------------------------------------------------------- oil

FRED_TEXT = """observation_date,OILPRICE
2013-01-01,94.76
2013-02-01,95.31
2013-03-01,92.94
2013-04-01,92.02
2013-05-01,94.51
2013-06-01,95.77
2013-07-01,104.61
"""


def test_fred_parse_maps_the_observation_month_to_itself():
    """`yyyymm = 100*year(date) + month(date)` in make_oil_prices.m. A July
    observation is July, not the month before it."""
    out = parse_fred_monthly(FRED_TEXT)
    assert out[201307] == pytest.approx(104.61)
    assert min(out) == 201301 and max(out) == 201307


def test_fred_parse_skips_the_missing_marker():
    assert parse_fred_monthly("observation_date,X\n2013-01-01,.\n2013-02-01,5\n") \
        == {201302: 5.0}


def test_quarterly_transforms_are_a_three_month_change_and_ratio():
    months = np.array([201301, 201302, 201303, 201304])
    levels = np.array([100.0, 101.0, 102.0, 110.0])
    changes, returns = quarterly_transforms(months, levels)
    assert np.isnan(changes[:3]).all(), "no three-month lag exists yet"
    assert changes[3] == pytest.approx(10.0)
    assert returns[3] == pytest.approx(0.10)


def test_quarterly_transforms_do_not_reach_forward():
    """The whole timing claim rests on x being lagged. If the change at i ever
    used level i+1 the signal would be contemporaneous with its own outcome."""
    months = np.arange(201301, 201301 + 6)
    levels = np.array([10.0, 20.0, 30.0, 40.0, 50.0, 60.0])
    changes, _ = quarterly_transforms(months, levels)
    truncated, _ = quarterly_transforms(months[:5], levels[:5])
    assert np.allclose(changes[:5], truncated, equal_nan=True)


@pytest.mark.skipif(not (ROOT / "data/vendor/fred/OILPRICE.csv").exists(),
                    reason="FRED cache not present")
def test_cached_oil_series_stops_at_the_boundary():
    """The on-disk cache is itself truncated (see data/vendor/fred/PROVENANCE.md):
    2002-01..2014-12, so the boundary holds even if a caller forgets `end_ym`."""
    months, levels = load_oil_monthly(ROOT / "data/vendor/fred")
    assert int(months.max()) <= 201412
    assert int(months.min()) == 200201
    assert len(months) == 156
    # the splice seam: 2013-07 from OILPRICE, 2013-08 from MCOILWTICO
    ix = {int(m): i for i, m in enumerate(months)}
    assert levels[ix[201307]] == pytest.approx(104.610)
    assert levels[ix[201308]] == pytest.approx(106.57)
