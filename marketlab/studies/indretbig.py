"""Phase 0a-B: independent reproduction of OpenSourceAP's IndRetBig signal.

This is a SEPARATE validation target from the Hou mechanism test in leadlag.py,
and the separation is deliberate. Chen & Zimmermann's standardised implementation
is not Hou's original weekly VAR:

    Hou (2007) Table 2   weekly VAR, two states (big/small industry returns)
    Hou (2007) Table 6   R_i,3(-1), the cross-sectional version
    OpenSourceAP         monthly, FF48 industries, EW, sample 1972-2001

Their SignalDoc says so explicitly: "Table 2 presents a VAR with two states...
Table 6 is easier to compare to others." So 0a-A tests the mechanism and 0a-B
tests whether we can hit a public, externally reproducible number.

THEIR ALGORITHM, read from source rather than from a summary
============================================================

From `Signals/pyCode/Predictors/IndRetBig.py` and the legacy `.do`:

    1. load permno, month, ret, mve_c, sicCRSP
    2. assign Fama-French **48** industries from sicCRSP   (NOT 49, NOT 12)
    3. drop rows with no industry
    4. relrank mve_c within (industry, month) -> tempRK in (0, 1]
    5. big firms are the top 30% by that rank
    6. IndRetBig = equal-weighted mean `ret` of those big firms, per industry-month
    7. merge back to all firms
    8. set IndRetBig to missing where the firm is itself big

A DISCREPANCY IN THEIR OWN TWO IMPLEMENTATIONS
==============================================

The Stata version selects big firms with `tempRK >= .7`; the Python version uses
`tempRK > 0.7`. Both mask with `>= 0.7`. So a firm sitting exactly on 0.7 is in
the big group under Stata and excluded from it under Python, while being masked
either way. With continuous market caps an exact tie at 0.7 is rare -- but it is
not impossible, because `relrank` assigns ties the average rank, so any group
where several firms share a market cap can land exactly there.

We implement BOTH and report which one we used. If our numbers disagree with
theirs, this is the first thing to check rather than the last.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

log = logging.getLogger(__name__)

BIG_THRESHOLD = 0.7


def relrank(values: np.ndarray) -> np.ndarray:
    """Stata `relrank v, ref(v)` / `cumul, equal`: empirical CDF within a group.

    Ties take the average rank; output lies in (0, 1]; a singleton group yields
    1.0; NaN in gives NaN out. Matches pandas `rank(method='average', pct=True)`,
    which is what Chen & Zimmermann's helper uses.
    """
    values = np.asarray(values, dtype=float)
    out = np.full(values.shape, np.nan)
    finite = np.isfinite(values)
    n = int(finite.sum())
    if n == 0:
        return out

    v = values[finite]
    order = np.argsort(v, kind="mergesort")
    sorted_v = v[order]
    ranks = np.empty(n, dtype=float)

    i = 0
    while i < n:
        j = i
        while j + 1 < n and sorted_v[j + 1] == sorted_v[i]:
            j += 1
        # Average of the 1-based ranks spanned by this tie block.
        ranks[i:j + 1] = (i + 1 + j + 1) / 2.0
        i = j + 1

    unsorted = np.empty(n, dtype=float)
    unsorted[order] = ranks
    out[finite] = unsorted / n
    return out


@dataclass
class SignalPanel:
    """Monthly signal values, security by month."""
    months: list[int]                 # yyyymm
    security_ids: list[str]
    values: np.ndarray                # (n_months, n_securities)
    industry: np.ndarray
    rank: np.ndarray
    notes: list[str] = field(default_factory=list)

    def coverage(self) -> float:
        total = self.values.size
        return float(np.isfinite(self.values).sum() / total) if total else 0.0


def compute_indretbig(returns: np.ndarray, market_cap: np.ndarray,
                      industry: np.ndarray, months: list[int],
                      security_ids: list[str], *,
                      eligible: np.ndarray | None = None,
                      strict_stata: bool = False) -> SignalPanel:
    """IndRetBig, following the OpenSourceAP algorithm step for step.

    `strict_stata=True` selects big firms with rank >= 0.7 (their .do file);
    the default uses rank > 0.7 (their .py file). Masking is >= 0.7 either way,
    matching both.

    `eligible` is a (months, securities) boolean of which security-months
    actually exist. Without it, membership comes from the industry code, which
    is a property of the SECURITY rather than of the security-month -- and every
    delisted firm then re-enters every later cross-section.
    """
    n_m, n_s = returns.shape
    values = np.full((n_m, n_s), np.nan)
    ranks = np.full((n_m, n_s), np.nan)

    for t in range(n_m):
        codes = industry[t]
        live = eligible[t] if eligible is not None else np.ones(n_s, bool)
        for code in np.unique(codes):
            if code < 0:                     # step 3: no industry -> dropped
                continue
            members = np.where((codes == code) & live)[0]
            if members.size == 0:
                continue

            rk = relrank(market_cap[t, members])   # step 4
            ranks[t, members] = rk

            big = (rk >= BIG_THRESHOLD) if strict_stata else (rk > BIG_THRESHOLD)
            big &= np.isfinite(rk)
            big_rets = returns[t, members][big & np.isfinite(returns[t, members])]
            if big_rets.size == 0:
                continue

            values[t, members] = big_rets.mean()   # steps 5-7, equal-weighted
            # step 8: a firm that is itself big gets no signal
            values[t, members[rk >= BIG_THRESHOLD]] = np.nan

    return SignalPanel(
        months=months, security_ids=security_ids, values=values,
        industry=industry, rank=ranks,
        notes=[f"big-firm rule: rank {'>=' if strict_stata else '>'} {BIG_THRESHOLD}",
               "industries: Fama-French 48, per OpenSourceAP",
               "signal masked for firms in the top 30% by market equity"],
    )


@dataclass
class OracleComparison:
    """Our independently-computed values against an external reference.

    The reference is an oracle, never an input: nothing from it enters our
    calculation. We compute, then compare.
    """
    n_compared: int
    correlation: float | None
    sign_agreement: float | None
    mean_ours: float | None
    mean_theirs: float | None
    #: Observations we have and they do not, and vice versa. A large asymmetry
    #: usually means an industry-assignment or universe difference rather than a
    #: computation error, and is the most informative diagnostic here.
    only_ours: int
    only_theirs: int
    notes: list[str] = field(default_factory=list)

    def materially_agrees(self, *, min_correlation: float = 0.95,
                          max_mean_gap: float = 0.002) -> bool:
        if self.correlation is None or self.mean_ours is None:
            return False
        return (self.correlation >= min_correlation
                and abs(self.mean_ours - self.mean_theirs) <= max_mean_gap)

    def summary(self) -> dict:
        return {
            "n_compared": self.n_compared,
            "correlation": self.correlation,
            "sign_agreement": self.sign_agreement,
            "mean_ours": self.mean_ours,
            "mean_theirs": self.mean_theirs,
            "only_ours": self.only_ours,
            "only_theirs": self.only_theirs,
            "materially_agrees": self.materially_agrees(),
            "notes": self.notes,
        }


def compare_to_oracle(ours: dict[tuple[str, int], float],
                      theirs: dict[tuple[str, int], float]) -> OracleComparison:
    """Compare (security_id, yyyymm) -> signal value against a reference.

    Reports the missing-observation asymmetry as prominently as the correlation.
    Two implementations can agree perfectly on every value they share and still
    be measuring different things if one covers half the universe.
    """
    shared = sorted(set(ours) & set(theirs))
    only_ours = len(set(ours) - set(theirs))
    only_theirs = len(set(theirs) - set(ours))

    if not shared:
        return OracleComparison(0, None, None, None, None, only_ours, only_theirs,
                                notes=["no overlapping observations at all -- check "
                                       "identifier and month conventions before "
                                       "anything else"])

    a = np.array([ours[k] for k in shared], dtype=float)
    b = np.array([theirs[k] for k in shared], dtype=float)
    keep = np.isfinite(a) & np.isfinite(b)
    a, b = a[keep], b[keep]

    if len(a) < 2:
        return OracleComparison(len(a), None, None, None, None,
                                only_ours, only_theirs)

    corr = float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else None
    sign_agree = float(np.mean(np.sign(a) == np.sign(b)))

    return OracleComparison(
        n_compared=len(a), correlation=corr, sign_agreement=sign_agree,
        mean_ours=float(a.mean()), mean_theirs=float(b.mean()),
        only_ours=only_ours, only_theirs=only_theirs,
    )
