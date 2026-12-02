"""Equivalence test: the fast benchmark must reproduce the naive one exactly.

The naive version is the arithmetic the Phase 1 pre-registration specifies — for
each peer, the mean of the finite returns of every *other* non-announced industry
member over that peer's own event-bounded window. It is O(members^2) per
session-industry, which is why the first two development runs could not finish.

The fast version forms the industry sum once per distinct exit session and takes
a leave-one-out mean. This file exists to prove that is a performance change and
not a specification change. If these ever disagree, the fast path is wrong and
the naive path is right.
"""

from __future__ import annotations

import numpy as np
import pytest

from marketlab.studies.daily import (
    DailyPanel, benchmarks_leave_one_out, benchmarks_naive,
)


def panel(n_sec: int, n_sess: int, seed: int = 0, missing: float = 0.0) -> DailyPanel:
    rng = np.random.default_rng(seed)
    px = 100.0 * np.cumprod(1 + rng.normal(0, 0.02, size=(n_sec, n_sess)), axis=1)
    px = px.astype(np.float32)
    if missing:
        px[rng.random(px.shape) < missing] = np.nan
    z = np.full_like(px, np.nan)
    return DailyPanel(
        permatickers=[f"S{i}" for i in range(n_sec)],
        sessions=list(range(n_sess)), adjclose=px, adjopen=px, close=px,
        high=px, low=px, dollar_volume=z,
        sic=np.zeros(n_sec, dtype=np.int64),
        exchange=[""] * n_sec, category=[""] * n_sec)


def assert_equivalent(p, members, announced, entry_j, exits):
    slow = benchmarks_naive(p, members, announced, entry_j, exits)
    fast = benchmarks_leave_one_out(p, members, announced, entry_j, exits)
    assert set(slow) == set(fast), (
        f"different peers produced a benchmark: "
        f"only-slow={set(slow) - set(fast)}, only-fast={set(fast) - set(slow)}")
    for k in slow:
        # Tolerance, not exact equality: the two sum in different orders, so the
        # results agree to floating-point rounding rather than bit-for-bit.
        assert slow[k] == pytest.approx(fast[k], rel=1e-9, abs=1e-12), (
            f"peer {k}: naive={slow[k]!r} fast={fast[k]!r}")
    return slow


def test_equivalent_common_exit():
    p = panel(40, 80)
    members = np.arange(40)
    exits = {int(q): 60 for q in range(5, 40)}
    out = assert_equivalent(p, members, {0, 1, 2}, 10, exits)
    assert len(out) == 35


def test_equivalent_with_varying_exits():
    """The realistic case: the exit is event-bounded, so peers differ."""
    rng = np.random.default_rng(1)
    p = panel(60, 120, seed=2)
    members = np.arange(60)
    exits = {int(q): int(rng.integers(30, 119)) for q in range(3, 60)}
    assert len(assert_equivalent(p, members, {0, 1, 2}, 20, exits)) > 50


def test_equivalent_with_missing_prices():
    """NaN returns must be excluded identically by both, which is where a
    leave-one-out count is easiest to get wrong."""
    p = panel(50, 100, seed=3, missing=0.25)
    members = np.arange(50)
    exits = {int(q): 90 for q in range(4, 50)}
    assert_equivalent(p, members, {0, 1, 2, 3}, 15, exits)


def test_peer_with_nan_return_still_benchmarks_its_peers():
    """A peer whose own return is NaN contributes nothing to the sum, so the
    leave-one-out adjustment must not subtract it."""
    p = panel(20, 60, seed=4)
    p.adjclose[7, 50] = np.nan
    members = np.arange(20)
    exits = {int(q): 50 for q in range(2, 20)}
    out = assert_equivalent(p, members, {0, 1}, 10, exits)
    assert 7 in out


def test_min_members_cut_is_applied_identically():
    """Below the floor, neither version emits a benchmark."""
    p = panel(5, 40, seed=5)
    members = np.arange(5)
    # 3 announced leaves 2 in the pool; each peer sees 1 other -> below min 3.
    exits = {3: 30, 4: 30}
    slow = benchmarks_naive(p, members, {0, 1, 2}, 10, exits)
    fast = benchmarks_leave_one_out(p, members, {0, 1, 2}, 10, exits)
    assert slow == {} and fast == {}


def test_all_announced_yields_nothing():
    p = panel(10, 40, seed=6)
    members = np.arange(10)
    exits = {int(q): 30 for q in range(10)}
    assert benchmarks_leave_one_out(p, members, set(range(10)), 10, exits) == {}


def test_announced_members_are_excluded_from_the_benchmark():
    """Announcers must not appear in their own peers' benchmark. Give them a
    return far from everyone else's and check the benchmark ignores it."""
    p = panel(30, 60, seed=7)
    p.adjclose[0, 50] = p.adjclose[0, 10] * 100      # announcer +9900%
    members = np.arange(30)
    exits = {int(q): 50 for q in range(1, 30)}
    out = assert_equivalent(p, members, {0}, 10, exits)
    assert all(abs(v) < 5 for v in out.values()), \
        "an announcer's return leaked into the peer benchmark"
