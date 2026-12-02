"""Phase 0a-B: our independent IndRetBig implementation.

The algorithm was read from OpenSourceAP's source (pyCode/Predictors/IndRetBig.py
and the legacy .do), not from a summary. These tests pin each step of it, plus
the relrank semantics their helper relies on.
"""

from __future__ import annotations

import numpy as np
import pytest

from marketlab.studies.indretbig import (
    BIG_THRESHOLD, compare_to_oracle, compute_indretbig, relrank,
)


# ---------------------------------------------------------------------------
# relrank -- Stata `cumul, equal`
# ---------------------------------------------------------------------------

def test_relrank_is_empirical_cdf_in_zero_to_one():
    r = relrank(np.array([10.0, 20.0, 30.0, 40.0]))
    assert np.allclose(r, [0.25, 0.5, 0.75, 1.0])


def test_relrank_singleton_group_is_one():
    """Stata's convention, and it matters: a one-firm industry makes that firm
    'big' by definition, so it gets masked and contributes no signal."""
    assert relrank(np.array([42.0]))[0] == 1.0


def test_relrank_ties_take_the_average_rank():
    """The tie rule is why an exact 0.7 is reachable at all, which is what makes
    the >= versus > discrepancy between their two implementations live."""
    r = relrank(np.array([10.0, 10.0, 30.0, 40.0]))
    assert np.allclose(r[:2], [0.375, 0.375])   # ranks 1,2 -> avg 1.5 -> 1.5/4
    assert np.allclose(r[2:], [0.75, 1.0])


def test_relrank_propagates_missing():
    r = relrank(np.array([10.0, np.nan, 30.0]))
    assert np.isnan(r[1])
    assert np.isfinite(r[0]) and np.isfinite(r[2])


def test_relrank_all_missing_returns_all_nan():
    assert np.all(np.isnan(relrank(np.array([np.nan, np.nan]))))


def test_relrank_is_order_independent():
    a = relrank(np.array([30.0, 10.0, 20.0]))
    b = relrank(np.array([10.0, 20.0, 30.0]))
    assert np.allclose(sorted(a), sorted(b))


# ---------------------------------------------------------------------------
# The signal
# ---------------------------------------------------------------------------

def simple_panel(n_months=3, n_firms=10, industry_code=5, seed=0):
    rng = np.random.default_rng(seed)
    returns = rng.normal(scale=0.05, size=(n_months, n_firms))
    # Strictly increasing market caps: firm j is the j-th smallest, every month.
    market_cap = np.tile(np.arange(1, n_firms + 1, dtype=float) * 1e6, (n_months, 1))
    industry = np.full((n_months, n_firms), industry_code, dtype=int)
    return returns, market_cap, industry


def test_signal_is_equal_weighted_mean_of_big_firm_returns():
    returns, mcap, ind = simple_panel(n_months=1, n_firms=10)
    panel = compute_indretbig(returns, mcap, ind, [200001], [f"S{i}" for i in range(10)])
    # 10 firms, ranks 0.1..1.0; rank > 0.7 selects the top three (0.8, 0.9, 1.0).
    expected = returns[0, [7, 8, 9]].mean()
    assert panel.values[0, 0] == pytest.approx(expected)


def test_big_firms_are_masked():
    """Step 8: a firm in the top 30% gets no signal of its own."""
    returns, mcap, ind = simple_panel(n_months=1, n_firms=10)
    panel = compute_indretbig(returns, mcap, ind, [200001], [f"S{i}" for i in range(10)])
    # Masking is `rank >= 0.7` in BOTH implementations, so index 6 -- sitting
    # exactly on the threshold -- is masked too, even though the .py rule does
    # not count it as big. That boundary is the subject of the next test.
    assert np.all(np.isnan(panel.values[0, 6:]))     # ranks 0.7 .. 1.0
    assert np.all(np.isfinite(panel.values[0, :6]))  # ranks 0.1 .. 0.6


def test_firm_at_exactly_the_threshold_is_masked_but_not_counted_as_big():
    """The Python/Stata discrepancy, made concrete. Firm index 6 has rank 0.7:
    excluded from the big group under the .py rule, included under the .do rule,
    and masked under both."""
    returns, mcap, ind = simple_panel(n_months=1, n_firms=10)
    ids = [f"S{i}" for i in range(10)]

    py = compute_indretbig(returns, mcap, ind, [200001], ids, strict_stata=False)
    do = compute_indretbig(returns, mcap, ind, [200001], ids, strict_stata=True)

    assert np.isnan(py.values[0, 6]) and np.isnan(do.values[0, 6])
    assert py.values[0, 0] == pytest.approx(returns[0, [7, 8, 9]].mean())
    assert do.values[0, 0] == pytest.approx(returns[0, [6, 7, 8, 9]].mean())
    assert py.values[0, 0] != pytest.approx(do.values[0, 0])


def test_industries_are_computed_separately():
    returns = np.array([[0.10, 0.10, 0.20, 0.20, -0.30, -0.30, -0.40, -0.40]])
    mcap = np.array([[1.0, 2.0, 3.0, 4.0, 1.0, 2.0, 3.0, 4.0]]) * 1e6
    ind = np.array([[1, 1, 1, 1, 2, 2, 2, 2]])
    panel = compute_indretbig(returns, mcap, ind, [200001], [f"S{i}" for i in range(8)])
    # Industry 1's smallest firm sees only industry 1's big firm (rank 1.0 -> 0.20).
    assert panel.values[0, 0] == pytest.approx(0.20)
    # Industry 2's smallest sees only industry 2's (-0.40).
    assert panel.values[0, 4] == pytest.approx(-0.40)


def test_unclassified_industry_is_dropped():
    """Step 3. Code -1 stands for 'no FF industry'; those rows produce nothing."""
    returns, mcap, ind = simple_panel(n_months=1, n_firms=10)
    ind[0, :4] = -1
    panel = compute_indretbig(returns, mcap, ind, [200001], [f"S{i}" for i in range(10)])
    assert np.all(np.isnan(panel.values[0, :4]))


def test_missing_returns_excluded_from_the_big_firm_average():
    returns, mcap, ind = simple_panel(n_months=1, n_firms=10)
    returns[0, 9] = np.nan
    panel = compute_indretbig(returns, mcap, ind, [200001], [f"S{i}" for i in range(10)])
    assert panel.values[0, 0] == pytest.approx(returns[0, [7, 8]].mean())


def test_notes_record_the_rule_actually_used():
    """Which threshold produced the numbers has to travel with them."""
    returns, mcap, ind = simple_panel(n_months=1)
    ids = [f"S{i}" for i in range(10)]
    assert any(">= 0.7" in n for n in
               compute_indretbig(returns, mcap, ind, [200001], ids,
                                 strict_stata=True).notes)
    assert any("> 0.7" in n for n in
               compute_indretbig(returns, mcap, ind, [200001], ids,
                                 strict_stata=False).notes)


# ---------------------------------------------------------------------------
# Oracle comparison
# ---------------------------------------------------------------------------

def test_identical_series_agree():
    ours = {("A", 200001): 0.01, ("B", 200001): -0.02, ("C", 200002): 0.03}
    cmp = compare_to_oracle(ours, dict(ours))
    assert cmp.correlation == pytest.approx(1.0)
    assert cmp.sign_agreement == pytest.approx(1.0)
    assert cmp.materially_agrees()


def test_sign_flip_is_caught():
    ours = {("A", 200001): 0.01, ("B", 200001): -0.02, ("C", 200002): 0.03}
    theirs = {k: -v for k, v in ours.items()}
    cmp = compare_to_oracle(ours, theirs)
    assert cmp.correlation == pytest.approx(-1.0)
    assert not cmp.materially_agrees()


def test_missing_asymmetry_is_reported_even_when_shared_values_match():
    """Two implementations can agree perfectly on everything they share and
    still be measuring different things if one covers half the universe."""
    ours = {("A", 200001): 0.01, ("B", 200001): 0.02, ("C", 200001): 0.03}
    theirs = {("A", 200001): 0.01}
    cmp = compare_to_oracle(ours, theirs)
    assert cmp.only_ours == 2
    assert cmp.only_theirs == 0


def test_no_overlap_gives_an_actionable_message():
    cmp = compare_to_oracle({("A", 200001): 0.01}, {("B", 200002): 0.01})
    assert cmp.n_compared == 0
    assert any("identifier" in n for n in cmp.notes)


def test_threshold_constant_matches_the_published_definition():
    """30% largest by market equity."""
    assert BIG_THRESHOLD == 0.7


# ---------------------------------------------------------------------------
# Monthly eligibility -- regression for the B' coverage failure
# ---------------------------------------------------------------------------

def test_delisted_security_does_not_re_enter_later_cross_sections():
    """The bug B' caught.

    Membership was derived from the industry code, which is a property of the
    SECURITY, not of the security-month. Combined with a zero-filled market-cap
    array (0.0 is finite, so relrank accepted it), every delisted firm re-entered
    every later month as the smallest firm in its industry. Median coverage came
    out at 15,613 recipients per month against an oracle's 2,767.
    """
    n_m, n_s = 3, 4
    returns = np.array([[0.01, 0.02, 0.03, 0.04]] * n_m)
    mcap = np.array([[1e6, 2e6, 3e6, 4e6]] * n_m)
    ind = np.full((n_m, n_s), 5, dtype=int)
    ids = ["LIVE1", "LIVE2", "LIVE3", "DEAD"]

    # DEAD trades in month 0 only; its later cells are missing, as the panel
    # now represents them.
    eligible = np.array([[True, True, True, True],
                         [True, True, True, False],
                         [True, True, True, False]])
    returns[1:, 3] = np.nan
    mcap[1:, 3] = np.nan

    panel = compute_indretbig(returns, mcap, ind, [200001, 200002, 200003], ids,
                              eligible=eligible)

    assert np.isfinite(panel.values[0]).any(), "month 0 should produce a signal"
    assert np.isnan(panel.values[1, 3]), "DEAD must not receive a signal after it stops trading"
    assert np.isnan(panel.values[2, 3])
    assert np.isnan(panel.rank[1, 3]), "DEAD must not be ranked after it stops trading"


def test_ineligible_securities_do_not_distort_the_size_ranks():
    """The second half of the same bug: dead firms were not merely receiving a
    signal, they were being RANKED, which pushed live firms up the distribution
    and changed which of them counted as big."""
    n_s = 10
    returns = np.full((1, n_s), 0.05)
    mcap = np.arange(1, n_s + 1, dtype=float).reshape(1, n_s) * 1e6
    ind = np.full((1, n_s), 5, dtype=int)
    ids = [f"S{i}" for i in range(n_s)]

    # Only the five largest are live this month.
    eligible = np.array([[False] * 5 + [True] * 5])
    with_gate = compute_indretbig(returns, mcap, ind, [200001], ids, eligible=eligible)
    without = compute_indretbig(returns, mcap, ind, [200001], ids)

    # Gated: 5 live firms, ranks 0.2..1.0, so rank > 0.7 selects the top 2.
    live_ranks = with_gate.rank[0, 5:]
    assert np.all(np.isnan(with_gate.rank[0, :5]))
    assert int((live_ranks > 0.7).sum()) == 2

    # Ungated: all 10 ranked, so the same live firms get different ranks and a
    # different subset counts as big.
    assert int((without.rank[0] > 0.7).sum()) == 3
    assert not np.allclose(with_gate.rank[0, 5:], without.rank[0, 5:])
