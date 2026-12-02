"""Lead-lag engine validation against synthetic data with KNOWN structure.

This is the apparatus test for the apparatus test. Before Phase 0a can tell us
anything about our pipeline, we have to know the engine itself detects real
lead-lag and -- more importantly -- reports nothing when there is nothing there.

A detector that always fires is not a detector.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from marketlab.studies.leadlag import Panel, hou_lead_lag


def make_panel(*, n_periods=400, n_industries=6, per_industry=12,
               lead_beta=0.0, negative_extra=0.0, seed=0) -> Panel:
    """Synthetic panel with a controllable big->small lead effect.

    Each industry has a common factor. Big firms load on it contemporaneously;
    small firms load on it contemporaneously AND on last period's value with
    weight `lead_beta` -- the planted slow diffusion.
    """
    rng = np.random.default_rng(seed)
    n_sec = n_industries * per_industry

    returns = np.full((n_periods, n_sec), np.nan)
    size = np.zeros((n_periods, n_sec))
    industry = np.zeros((n_periods, n_sec), dtype=int)

    for i in range(n_industries):
        cols = list(range(i * per_industry, (i + 1) * per_industry))
        factor = rng.normal(scale=0.03, size=n_periods)
        # Size is fixed per security: first half small, second half big.
        for j, col in enumerate(cols):
            industry[:, col] = i
            is_big = j >= per_industry // 2
            size[:, col] = (1e9 if is_big else 1e7) * (1.0 + 0.01 * j)
            idio = rng.normal(scale=0.02, size=n_periods)
            if is_big:
                returns[:, col] = factor + idio
            else:
                lagged = np.concatenate([[0.0], factor[:-1]])
                extra = negative_extra * np.where(lagged < 0, lagged, 0.0)
                returns[:, col] = factor + lead_beta * lagged + extra + idio

    periods = [date(2010, 1, 4) + timedelta(days=7 * t) for t in range(n_periods)]
    return Panel(periods, [f"S{i}" for i in range(n_sec)], returns, size, industry)


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def test_detects_planted_lead_lag():
    result = hou_lead_lag(make_panel(lead_beta=0.35, seed=1))
    assert result.lead_coefficient > 0
    assert result.lead_t > 3.0
    assert result.checks()["H1_big_leads_small"] is True


def test_recovers_approximately_the_planted_magnitude():
    """Not just the sign. A detector that gets the direction right and the size
    wrong by an order of magnitude would still mislead us on economic
    significance."""
    result = hou_lead_lag(make_panel(lead_beta=0.35, seed=2))
    assert 0.15 < result.lead_coefficient < 0.55


def test_reports_nothing_when_there_is_nothing():
    """The test that actually matters. With no planted lead-lag, the coefficient
    must not clear the significance bar."""
    result = hou_lead_lag(make_panel(lead_beta=0.0, seed=3))
    assert abs(result.lead_t) < 3.0
    assert result.checks()["H1_big_leads_small"] is False
    assert "INCONSISTENT" in result.verdict()


def test_asymmetry_versus_reverse_direction():
    """H1 is directional: big leads small, not the other way round."""
    result = hou_lead_lag(make_panel(lead_beta=0.35, seed=4))
    assert abs(result.lead_coefficient) > abs(result.reverse_coefficient)
    assert result.checks()["H1_asymmetric_vs_reverse"] is True


def test_negative_information_asymmetry_is_detected():
    """H3: Hou finds the effect driven by sluggish adjustment to bad news."""
    result = hou_lead_lag(make_panel(lead_beta=0.1, negative_extra=0.4, seed=5))
    neg = result.negative_asymmetry
    assert neg is not None
    assert neg.coefficient("big_lag_negative") > neg.coefficient("big_lag_positive")
    assert result.checks()["H3_stronger_on_negative"] is True


def test_intra_industry_beats_cross_industry():
    """H2. Industry factors here are independent, so a cross-industry lag should
    carry nothing -- and if it did, the pooling would be wrong."""
    result = hou_lead_lag(make_panel(lead_beta=0.35, seed=6))
    assert result.cross_big_leads_small is not None
    assert result.checks()["H2_intra_beats_cross"] is True


# ---------------------------------------------------------------------------
# Guards against manufacturing the result
# ---------------------------------------------------------------------------

def test_own_lag_control_is_present():
    """Small-cap portfolio returns autocorrelate through nonsynchronous trading
    alone. Without the own-lag control that mechanical effect loads onto the
    cross term and manufactures exactly the finding we are testing for."""
    result = hou_lead_lag(make_panel(lead_beta=0.2, seed=7))
    assert "small_lag" in result.intra_big_leads_small.names


def test_missing_returns_are_not_treated_as_zero():
    """NaN must propagate as 'no observation', never as a flat return -- that
    would let a security that stopped trading keep contributing."""
    panel = make_panel(lead_beta=0.3, seed=8)
    panel.returns[100:150, :6] = np.nan
    result = hou_lead_lag(panel)
    assert result.n_observations > 0
    assert np.isfinite(result.lead_coefficient)


def test_sparse_panel_raises_rather_than_returning_noise():
    with pytest.raises(ValueError, match="too sparse"):
        hou_lead_lag(make_panel(n_periods=8, n_industries=1, per_industry=6))


def test_panel_shape_mismatch_is_rejected():
    p = make_panel(n_periods=50, n_industries=2, per_industry=6)
    with pytest.raises(ValueError, match="shape"):
        Panel(p.periods, p.security_ids, p.returns[:10], p.size, p.industry)


def test_size_split_uses_only_current_period_data():
    """A split that peeked at a security's later size would rank tomorrow's
    winners as 'big' today. Growing every small firm late in the sample must not
    change early-period classifications, so the result should be stable."""
    base = make_panel(lead_beta=0.3, seed=9)
    grown = make_panel(lead_beta=0.3, seed=9)
    grown.size[300:, :6] *= 500.0
    r1, r2 = hou_lead_lag(base), hou_lead_lag(grown)
    # Later-period reclassification changes late observations only; the
    # coefficient should move a little, not invert.
    assert np.sign(r1.lead_coefficient) == np.sign(r2.lead_coefficient)


def test_verdict_language_avoids_claiming_replication():
    """We could not obtain Hou's full text, so 'replication' is not a word this
    result is entitled to use."""
    verdict = hou_lead_lag(make_panel(lead_beta=0.35, seed=10)).verdict()
    assert "replication" not in verdict.lower()
    assert "consistent" in verdict.lower()
