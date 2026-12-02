"""Phase 0a: the Hou (2007) intra-industry lead-lag replication.

PURPOSE: APPARATUS VALIDATION, NOT DISCOVERY
============================================

Nothing here is meant to find alpha. This study exists to answer one question:
does our pipeline reproduce a documented empirical regularity? If it cannot, no
result it produces on a novel hypothesis is worth reading.

Hou (2007, RFS 20(4):1113-1138) argues that slow diffusion of industry
information causes the lead-lag effect in stock returns, and finds:

  H1  the lead-lag effect is predominantly INTRA-industry: big firms' returns
      lead small firms' returns WITHIN the same industry
  H2  the intra-industry effect dominates the cross-industry effect
  H3  the effect is driven by sluggish adjustment to NEGATIVE information
  H4  small, less competitive and neglected industries show a stronger effect

IMPORTANT CAVEAT ON WHAT "REPLICATION" CAN MEAN HERE
====================================================

The full text of Hou (2007) was not obtainable -- SSRN, Oxford Academic and the
PDF route all refused. H1-H4 above come from secondary sources and are reliable
as QUALITATIVE claims, but the paper's exact sample period, return frequency,
portfolio construction and reported coefficient magnitudes are NOT known to us.

Consequently this module tests SIGN and RELATIVE MAGNITUDE predictions, which is
what secondary sources support, and deliberately does not claim to match any
published coefficient. A pipeline that gets H1 backwards, or that finds the
cross-industry effect dominating, is broken. A pipeline that gets them right has
demonstrated it can detect a known structure -- which is all Phase 0a needs.

Calling this a "successful replication" would require the paper. Until someone
reads it, the honest label is "consistent with the published qualitative
findings", and `HouResult.verdict()` uses that language.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from marketlab.stats import REPLICATION_BAR, Regression, ols_hac

log = logging.getLogger(__name__)


@dataclass
class Panel:
    """Aligned periodic returns. Rows are periods, columns are securities.

    NaN means "no return for that security in that period" -- not zero. Treating
    a missing return as zero is a quiet form of survivorship bias: it lets a
    security that stopped trading contribute a flat return instead of dropping
    out or realising a delisting return.
    """
    periods: list[date]
    security_ids: list[str]
    returns: np.ndarray            # (n_periods, n_securities)
    size: np.ndarray               # (n_periods, n_securities) size proxy
    industry: np.ndarray           # (n_periods, n_securities) int industry code

    def __post_init__(self) -> None:
        shape = (len(self.periods), len(self.security_ids))
        for name in ("returns", "size", "industry"):
            got = getattr(self, name).shape
            if got != shape:
                raise ValueError(f"{name} has shape {got}, expected {shape}")


@dataclass
class HouResult:
    """Outcome of the lead-lag study, in the terms Phase 0a can defend."""
    n_periods: int
    n_industries: int
    n_observations: int

    #: small_t on big_{t-1}, controlling for small_{t-1}. H1 predicts > 0.
    intra_big_leads_small: Regression
    #: big_t on small_{t-1}, controlling for big_{t-1}. H1 predicts ~ 0.
    intra_small_leads_big: Regression
    #: small_t on lagged big returns from OTHER industries. H2 predicts weaker.
    cross_big_leads_small: Regression | None = None
    #: Interaction with negative lagged big returns. H3 predicts a stronger
    #: response to bad news.
    negative_asymmetry: Regression | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def lead_coefficient(self) -> float:
        return self.intra_big_leads_small.coefficient("big_lag")

    @property
    def lead_t(self) -> float:
        return self.intra_big_leads_small.t_stat("big_lag")

    @property
    def reverse_coefficient(self) -> float:
        return self.intra_small_leads_big.coefficient("small_lag")

    def checks(self) -> dict[str, bool | None]:
        """Each qualitative prediction, evaluated. None = not tested."""
        h1 = self.lead_coefficient > 0 and self.lead_t > REPLICATION_BAR
        h1_asym = abs(self.lead_coefficient) > abs(self.reverse_coefficient)

        h2 = None
        if self.cross_big_leads_small is not None:
            h2 = abs(self.lead_coefficient) > abs(
                self.cross_big_leads_small.coefficient("cross_big_lag"))

        h3 = None
        if self.negative_asymmetry is not None:
            # H3 is "the effect is STRONGER following negative information", so
            # the test is b_neg > b_pos -- not merely b_neg > 0, which an earlier
            # version checked and which reports True whenever any lead-lag exists
            # in either direction. The pre-registration always specified the
            # stricter form; the code did not implement it.
            n = self.negative_asymmetry
            h3 = (n.coefficient("big_lag_negative")
                  > n.coefficient("big_lag_positive"))

        return {
            "H1_big_leads_small": h1,
            "H1_asymmetric_vs_reverse": h1_asym,
            "H2_intra_beats_cross": h2,
            "H3_stronger_on_negative": h3,
        }

    def verdict(self) -> str:
        """Deliberately not the word 'replication'. See the module docstring."""
        results = self.checks()
        tested = {k: v for k, v in results.items() if v is not None}
        passed = sum(1 for v in tested.values() if v)
        if passed == len(tested):
            return ("consistent with the published qualitative findings "
                    f"({passed}/{len(tested)} predictions)")
        if results["H1_big_leads_small"]:
            return (f"partially consistent ({passed}/{len(tested)}); "
                    "the core H1 prediction holds")
        return (f"INCONSISTENT ({passed}/{len(tested)}); the core prediction "
                "fails -- treat the apparatus as unvalidated")

    def summary(self) -> dict:
        return {
            "n_periods": self.n_periods,
            "n_industries": self.n_industries,
            "n_observations": self.n_observations,
            "big_leads_small": self.intra_big_leads_small.summary(),
            "small_leads_big": self.intra_small_leads_big.summary(),
            "cross_industry": (self.cross_big_leads_small.summary()
                               if self.cross_big_leads_small else None),
            "negative_asymmetry": (self.negative_asymmetry.summary()
                                   if self.negative_asymmetry else None),
            "checks": self.checks(),
            "verdict": self.verdict(),
            "notes": self.notes,
        }


def _portfolio_returns(returns: np.ndarray, size: np.ndarray,
                       industry: np.ndarray, industry_code: int,
                       *, quantile: float, min_members: int
                       ) -> tuple[np.ndarray, np.ndarray]:
    """Equal-weighted big and small portfolio returns for one industry.

    Equal weight rather than value weight: the small portfolio is the object of
    interest, and value-weighting it would let its largest member dominate,
    which is precisely the firm whose behaviour we are contrasting against.

    Size is ranked WITHIN the period, using only that period's data, so the
    split never depends on a security's later growth.
    """
    n_periods = returns.shape[0]
    big = np.full(n_periods, np.nan)
    small = np.full(n_periods, np.nan)

    for t in range(n_periods):
        mask = (industry[t] == industry_code) & np.isfinite(returns[t]) & np.isfinite(size[t])
        if mask.sum() < min_members:
            continue
        sizes = size[t][mask]
        rets = returns[t][mask]
        lo, hi = np.quantile(sizes, quantile), np.quantile(sizes, 1.0 - quantile)
        small_mask, big_mask = sizes <= lo, sizes >= hi
        if small_mask.sum() and big_mask.sum():
            small[t] = rets[small_mask].mean()
            big[t] = rets[big_mask].mean()
    return big, small


def hou_lead_lag(panel: Panel, *, quantile: float = 1 / 3,
                 min_members: int = 6, test_cross_industry: bool = True,
                 test_negative_asymmetry: bool = True) -> HouResult:
    """Run the intra-industry lead-lag study.

    Pools industry-period observations and regresses, with HAC standard errors:

        small_t = a + b*big_{t-1} + c*small_{t-1} + e      (H1: b > 0)
        big_t   = a + b*small_{t-1} + c*big_{t-1} + e      (H1: b ~ 0)

    Own-lag controls are not optional: small-cap portfolio returns are
    autocorrelated through nonsynchronous trading alone, and omitting the own lag
    would let that mechanical effect load onto the cross term and manufacture the
    result we are testing for.
    """
    industries = sorted({int(c) for c in np.unique(panel.industry) if c >= 0})

    small_t: list[float] = []
    big_lag: list[float] = []
    small_lag: list[float] = []
    big_t: list[float] = []
    cross_lag: list[float] = []

    # Market-wide big-portfolio return per period, for the cross-industry control.
    per_industry: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    for code in industries:
        per_industry[code] = _portfolio_returns(
            panel.returns, panel.size, panel.industry, code,
            quantile=quantile, min_members=min_members)

    all_big = np.vstack([b for b, _ in per_industry.values()]) if per_industry else None

    for code, (big, small) in per_industry.items():
        for t in range(1, len(panel.periods)):
            if not (np.isfinite(small[t]) and np.isfinite(big[t - 1])
                    and np.isfinite(small[t - 1]) and np.isfinite(big[t])):
                continue
            small_t.append(small[t])
            big_lag.append(big[t - 1])
            small_lag.append(small[t - 1])
            big_t.append(big[t])

            if test_cross_industry and all_big is not None:
                others = [per_industry[c][0][t - 1] for c in industries if c != code]
                others = [v for v in others if np.isfinite(v)]
                cross_lag.append(float(np.mean(others)) if others else np.nan)

    if len(small_t) < 30:
        raise ValueError(
            f"only {len(small_t)} industry-period observations; the panel is too "
            "sparse for this study. Check the universe and the industry map.")

    y = np.array(small_t)
    forward = ols_hac(y, np.column_stack([big_lag, small_lag]),
                      ("big_lag", "small_lag"))
    reverse = ols_hac(np.array(big_t), np.column_stack([small_lag, big_lag]),
                      ("small_lag", "big_lag"))

    cross = None
    if test_cross_industry and cross_lag:
        cross = ols_hac(y, np.column_stack([cross_lag, big_lag, small_lag]),
                        ("cross_big_lag", "big_lag", "small_lag"))

    negative = None
    if test_negative_asymmetry:
        bl = np.array(big_lag)
        # Separate slopes for negative and non-negative lagged big returns.
        neg = np.where(bl < 0, bl, 0.0)
        pos = np.where(bl >= 0, bl, 0.0)
        negative = ols_hac(y, np.column_stack([neg, pos, small_lag]),
                           ("big_lag_negative", "big_lag_positive", "small_lag"))

    return HouResult(
        n_periods=len(panel.periods),
        n_industries=len(industries),
        n_observations=len(small_t),
        intra_big_leads_small=forward,
        intra_small_leads_big=reverse,
        cross_big_leads_small=cross,
        negative_asymmetry=negative,
        notes=["Hou (2007) full text unavailable; sign and relative-magnitude "
               "predictions only, from secondary sources."],
    )
