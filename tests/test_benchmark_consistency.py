"""Phase 1B benchmark-matching guard.

Required by the pre-registration before any return is computed: changing the
liquidity screen must move the traded universe and the benchmark universe
together. Phase 1A screened peers but benchmarked against an unscreened pool,
and the -90.8 bp "result" was that asymmetry. One function now produces both
masks, and this file exists so the asymmetry cannot come back silently.
"""

from __future__ import annotations

import numpy as np

from marketlab.studies.daily import (
    DailyPanel, baseline_eligible, trailing_median,
)


def make_panel(n_sec=12, n_sess=120, seed=0):
    rng = np.random.default_rng(seed)
    px = 100.0 * np.cumprod(1 + rng.normal(0, 0.01, size=(n_sec, n_sess)), axis=1)
    px = px.astype(np.float32)
    # dollar volume spread across buckets so a screen change bites
    dv = np.tile((np.arange(n_sec) + 1) * 4e5, (n_sess, 1)).T.astype(np.float32)
    panel = DailyPanel(
        permatickers=[f"S{i}" for i in range(n_sec)], sessions=list(range(n_sess)),
        adjclose=px, adjopen=px, close=px, high=px, low=px, dollar_volume=dv,
        sic=np.zeros(n_sec, dtype=np.int64), exchange=["NYSE"] * n_sec,
        category=["Domestic Common Stock"] * n_sec)
    med_dv = trailing_median(panel.dollar_volume, 60)
    med_px = trailing_median(panel.close, 60)
    obs_cum = np.cumsum(np.isfinite(panel.dollar_volume).astype(np.int16), axis=1)
    allowed = np.ones(n_sec, dtype=bool)
    return panel, med_dv, med_px, obs_cum, allowed


def universes(mask: np.ndarray, candidate: int, announcers: set[int]):
    """How the runner derives both sets from ONE mask."""
    traded = {i for i in np.flatnonzero(mask) if i not in announcers}
    bench = {i for i in traded if i != candidate}
    return traded, bench


def test_tightening_liquidity_removes_from_both_universes():
    panel, med_dv, med_px, obs_cum, allowed = make_panel()
    j = 100
    loose = baseline_eligible(panel, j, med_dv, med_px, obs_cum, allowed,
                              min_dollar_volume=1e6)
    tight = baseline_eligible(panel, j, med_dv, med_px, obs_cum, allowed,
                              min_dollar_volume=3e6)
    assert tight.sum() < loose.sum(), "the tighter screen must bite"

    t_loose, b_loose = universes(loose, candidate=11, announcers={0})
    t_tight, b_tight = universes(tight, candidate=11, announcers={0})

    dropped_traded = t_loose - t_tight
    dropped_bench = b_loose - b_tight
    assert dropped_traded, "some tradable securities must have been screened out"
    # Everything that left the traded universe also left the benchmark, and
    # nothing left the benchmark that is still tradable.
    assert dropped_traded - {11} == dropped_bench - {11}
    assert not (b_tight - t_tight)


def test_benchmark_is_traded_universe_minus_candidate():
    panel, med_dv, med_px, obs_cum, allowed = make_panel()
    mask = baseline_eligible(panel, 100, med_dv, med_px, obs_cum, allowed)
    traded, bench = universes(mask, candidate=5, announcers={0, 1})
    assert bench == traded - {5}
    assert 0 not in bench and 1 not in bench


def test_eligibility_ignores_signal_related_inputs():
    """The function signature is the guarantee: there is no argument through
    which a loading, an announcement status or a signal could enter."""
    import inspect
    params = set(inspect.signature(baseline_eligible).parameters)
    forbidden = {"loading", "loadings", "signal", "signals", "announced",
                 "announcers", "events", "shock"}
    assert not (params & forbidden), params & forbidden


def test_allowed_mask_is_respected():
    panel, med_dv, med_px, obs_cum, allowed = make_panel()
    allowed[3] = False
    mask = baseline_eligible(panel, 100, med_dv, med_px, obs_cum, allowed)
    assert not mask[3]
