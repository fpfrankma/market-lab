"""Phase 1B core: the structural properties the pre-registration requires.

The one that matters most is test_signal_varies_within_announcer: Phase 1A
failed structurally because every peer of an announcer received the same value.
If that test ever passes trivially, the specification is broken again.
"""

from __future__ import annotations

import numpy as np
import pytest

from marketlab.studies.peer_propagation import (
    CAP, CAUSAL_GAP, LOADING_CAP, MAX_PAST, MIN_PAIRS, dedup_events, loadings,
    market_two_session, past_events, reaction_matrix, signals_for_session,
)


def prices(n_sec, n_sess, seed=0, vol=0.01):
    rng = np.random.default_rng(seed)
    return 100.0 * np.cumprod(1 + rng.normal(0, vol, size=(n_sec, n_sess)), axis=1)


# ---------------------------------------------------------------------------
# reactions
# ---------------------------------------------------------------------------

def test_reaction_is_two_session_market_adjusted_and_capped():
    px = prices(6, 30, seed=1)
    react = reaction_matrix(px)
    j = 10
    m = market_two_session(px)
    expected = px[0, j + 1] / px[0, j - 1] - 1 - m[j]
    assert react[0, j] == pytest.approx(np.clip(expected, -CAP, CAP))
    assert np.isnan(react[0, 0]) and np.isnan(react[0, -1])


def test_reaction_cap_is_symmetric_constant():
    px = prices(3, 20, seed=2)
    px[0, 11] = px[0, 9] * 3.0          # +200% two-session move
    react = reaction_matrix(px)
    assert react[0, 10] == pytest.approx(CAP)


# ---------------------------------------------------------------------------
# event hygiene and causality
# ---------------------------------------------------------------------------

def test_dedup_drops_events_within_gap():
    assert dedup_events([0, 10, 50, 70, 120], gap=32) == [0, 50, 120]


def test_past_events_respects_causal_gap_and_lookback():
    events = list(range(0, 200, 5))
    j = 150
    past = past_events(events, j)
    assert max(past) <= j - CAUSAL_GAP
    assert len(past) == MAX_PAST
    assert past == sorted(past)


def test_past_events_excludes_reaction_windows_touching_today():
    # An event at j-2 has a reaction window [j-3, j-1], which is fine causally,
    # but the spec requires j' <= j-3 so that the window closes a full session
    # before D. Enforced.
    assert past_events([0, 40, 48], j=50) == [0, 40]


# ---------------------------------------------------------------------------
# loadings
# ---------------------------------------------------------------------------

def planted_reactions(beta_by_member, n_events=20, seed=3, noise=0.005):
    """react matrix where member b reacts as beta_b * shock_A + noise."""
    rng = np.random.default_rng(seed)
    n_sess = 400
    react = np.full((1 + len(beta_by_member), n_sess), np.nan)
    past = list(range(10, 10 + 10 * n_events, 10))
    shocks = rng.normal(0, 0.05, size=n_events)
    react[0, past] = shocks
    for i, beta in enumerate(beta_by_member, start=1):
        react[i, past] = beta * shocks + rng.normal(0, noise, size=n_events)
    return react, past


def test_loadings_recover_planted_slopes():
    react, past = planted_reactions([0.2, 0.8, -0.5])
    L = loadings(react, 0, np.array([1, 2, 3]), past)
    assert L[0] == pytest.approx(0.2, abs=0.05)
    assert L[1] == pytest.approx(0.8, abs=0.05)
    assert L[2] == pytest.approx(-0.5, abs=0.05), "negative loadings are allowed"


def test_loadings_require_min_pairs():
    react, past = planted_reactions([0.5], n_events=MIN_PAIRS - 1)
    assert np.isnan(loadings(react, 0, np.array([1]), past)[0])


def test_loadings_per_member_missing_data_only_drops_that_pair():
    react, past = planted_reactions([0.5, 0.5])
    react[2, past[:5]] = np.nan          # member 2 loses 5 of 20 pairs
    L = loadings(react, 0, np.array([1, 2]), past)
    assert np.isfinite(L[0]) and np.isfinite(L[1])
    assert L[1] == pytest.approx(0.5, abs=0.05)


def test_loadings_clipped_to_cap():
    react, past = planted_reactions([5.0], noise=0.0)
    assert loadings(react, 0, np.array([1]), past)[0] == LOADING_CAP


def test_loadings_ignore_future_prices():
    """Perturbing every price at or after j-1 must not move a loading estimated
    for session j. This is the lookahead guard on the estimator itself."""
    react, past = planted_reactions([0.6])
    j = max(past) + CAUSAL_GAP
    before = loadings(react, 0, np.array([1]), past_events(past, j))
    react2 = react.copy()
    react2[:, j - 1:] = 9.0
    after = loadings(react2, 0, np.array([1]), past_events(past, j))
    assert before[0] == after[0]


# ---------------------------------------------------------------------------
# THE structural test
# ---------------------------------------------------------------------------

def test_signal_varies_within_announcer():
    """Two peers of one announcer with different historical loadings must
    receive different signals from the same shock. Phase 1A could not do this."""
    react, past = planted_reactions([0.2, 0.8], noise=0.0)
    j = max(past) + CAUSAL_GAP + 1
    react[0, j] = 0.10              # today's shock
    react[1, j] = 0.03              # peer 1 moved 3%
    react[2, j] = 0.03              # peer 2 moved 3%
    industry = np.zeros(3, dtype=int)
    sig, contrib = signals_for_session(react, j, [0], industry, {0: past})
    assert set(sig) == {1, 2}
    assert sig[1][0] == pytest.approx(0.2 * 0.10 - 0.03, abs=1e-6)
    assert sig[2][0] == pytest.approx(0.8 * 0.10 - 0.03, abs=1e-6)
    assert sig[1][0] != sig[2][0]
    assert contrib[0] == [1, 2]


def test_signal_constant_only_when_loadings_equal():
    react, past = planted_reactions([0.5, 0.5], noise=0.0)
    j = max(past) + CAUSAL_GAP + 1
    react[0, j] = 0.10; react[1, j] = 0.02; react[2, j] = 0.02
    sig, _ = signals_for_session(react, j, [0], np.zeros(3, int), {0: past})
    assert sig[1][0] == pytest.approx(sig[2][0])


def test_multiple_announcers_average_expected_then_subtract_observed_once():
    react, past = planted_reactions([0.5], noise=0.0)       # A0 -> B1 loading 0.5
    # add a second announcer (row 2) with loading 1.0 on B1 over the same past
    react = np.vstack([react, np.full((1, react.shape[1]), np.nan)])
    react[2, past] = react[0, past]                          # same shocks
    react[1, past] = 0.5 * react[0, past]                    # B1 = 0.5*A0 = 0.5*A2
    j = max(past) + CAUSAL_GAP + 1
    react[0, j], react[2, j], react[1, j] = 0.10, 0.20, 0.01
    industry = np.zeros(3, int)
    sig, _ = signals_for_session(react, j, [0, 2], industry, {0: past, 2: past})
    # expected from A0 = 0.5*0.10 = 0.05 ; from A2 = 0.5*0.20 = 0.10 ; mean 0.075
    assert sig[1] == (pytest.approx(0.075 - 0.01), 2)


def test_signal_sign_convention():
    """Positive = B moved less than expected (lagged good news OR overshot bad
    news); the prediction in both cases is that B rises."""
    react, past = planted_reactions([1.0], noise=0.0)
    j = max(past) + CAUSAL_GAP + 1
    industry = np.zeros(2, int)
    react[0, j], react[1, j] = 0.10, 0.02                  # lagged good news
    assert signals_for_session(react, j, [0], industry, {0: past})[0][1][0] > 0
    react[0, j], react[1, j] = -0.10, -0.15                # overshot bad news
    assert signals_for_session(react, j, [0], industry, {0: past})[0][1][0] > 0
    react[0, j], react[1, j] = 0.10, 0.15                  # overshot good news
    assert signals_for_session(react, j, [0], industry, {0: past})[0][1][0] < 0


def test_placebo_hooks_change_the_signal():
    react, past = planted_reactions([0.5], noise=0.0)
    j = max(past) + CAUSAL_GAP + 1
    react[0, j], react[1, j] = 0.10, 0.0
    industry = np.zeros(2, int)
    base, _ = signals_for_session(react, j, [0], industry, {0: past})
    shuffled, _ = signals_for_session(react, j, [0], industry, {0: past},
                                      shock_override={0: -0.10})
    assert shuffled[1][0] == pytest.approx(-base[1][0])
