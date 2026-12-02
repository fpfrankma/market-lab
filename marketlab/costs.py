"""Transaction costs, capacity, and what actually disqualifies a strategy.

THE REJECTION CRITERION
======================

An earlier version of this module flagged "alpha concentrated in micro/small
caps" as a failure. That was backwards. A $1,000 account has exactly one
structural advantage over an institution -- it can trade names that are too
small to be worth an institution's time -- and throwing that away would discard
the only edge available to us before testing it.

The correct criterion has two parts:

    1. Does expected alpha survive plausible execution AT OUR CAPITAL SCALE?
    2. Is liquidity/exit risk acceptable at that size?

Both are questions about a specific order notional, not about a bucket label. So
`survives_at_capital(notional)` takes the number, and `estimated_capacity()`
reports the notional at which the edge goes to zero. Limited capacity is a fact
to report, not a defect.

SPREAD IS NOT IMPACT
====================

Two distinct costs, separated because they scale differently and one of them is
the entire capacity question:

  spread cost  -- what you pay to cross, independent of order size (to a point).
                  Estimated from daily bars via Corwin-Schultz.
  impact cost  -- what your own order does to the price. Grows with size as
                  roughly sqrt(participation), so it is what binds capacity.

A model that lumps them together reports a single cost number that is too high
for a small order and far too low for a large one, and can therefore never
answer "how much money does this hold".
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum

from marketlab.prices.base import Bar, DataGrade


class AlphaClaimError(RuntimeError):
    """Raised when validation-grade data is asked to support an alpha claim."""


_CS_K = 3.0 - 2.0 * math.sqrt(2.0)          # Corwin-Schultz constant, 3 - 2*sqrt(2)

SEC_FEE_RATE = Decimal("0.0000278")         # SEC Section 31, per dollar sold
FINRA_TAF_PER_SHARE = Decimal("0.000166")
FINRA_TAF_CAP = Decimal("8.30")


# ---------------------------------------------------------------------------
# Spread estimation
# ---------------------------------------------------------------------------

def corwin_schultz_spread(day1: Bar, day2: Bar) -> float | None:
    """Estimated proportional effective spread from two consecutive daily bars.

    The high-low ratio over one day reflects volatility plus spread; over two
    days it reflects twice the volatility and the same spread. The difference
    identifies the spread.

    Returns None when the inputs cannot support an estimate, and clamps negative
    estimates to zero -- the estimator is unbiased in expectation but goes
    negative on individual observations, and a negative cost would credit the
    strategy for trading.
    """
    for bar in (day1, day2):
        if bar.high is None or bar.low is None or bar.high <= 0 or bar.low <= 0:
            return None
        if bar.high < bar.low:
            return None

    h1, l1 = float(day1.high), float(day1.low)
    h2, l2 = float(day2.high), float(day2.low)

    beta = math.log(h1 / l1) ** 2 + math.log(h2 / l2) ** 2
    hi2, lo2 = max(h1, h2), min(l1, l2)
    if lo2 <= 0:
        return None
    gamma = math.log(hi2 / lo2) ** 2

    alpha = (math.sqrt(2.0 * beta) - math.sqrt(beta)) / _CS_K - math.sqrt(gamma / _CS_K)
    return max(2.0 * (math.exp(alpha) - 1.0) / (1.0 + math.exp(alpha)), 0.0)


def estimate_spread(bars: list[Bar], *, min_observations: int = 10) -> float | None:
    """Trailing median Corwin-Schultz spread.

    Median because the estimator's tail is heavy and one gap day would otherwise
    dominate. None below min_observations, so the caller has to state an
    assumption out loud rather than use a noisy point estimate.
    """
    estimates = [
        s for a, b in zip(bars, bars[1:])
        if (s := corwin_schultz_spread(a, b)) is not None
    ]
    if len(estimates) < min_observations:
        return None
    return statistics.median(estimates)


def daily_volatility(bars: list[Bar]) -> float | None:
    """Close-to-close daily return volatility. Input to the impact model."""
    closes = [float(b.close) for b in bars if b.close and b.close > 0]
    if len(closes) < 20:
        return None
    rets = [math.log(b / a) for a, b in zip(closes, closes[1:])]
    return statistics.stdev(rets) if len(rets) > 1 else None


# ---------------------------------------------------------------------------
# Liquidity description (reporting, not judgement)
# ---------------------------------------------------------------------------

class LiquidityBucket(str, Enum):
    """Buckets by median dollar volume.

    These describe where an effect lives. They do NOT decide whether it is
    tradable -- that is `survives_at_capital`, which needs an order size.
    """
    MICRO = "micro"        # < $1M/day
    SMALL = "small"        # $1M - $10M
    MID = "mid"            # $10M - $100M
    LARGE = "large"        # > $100M

    @staticmethod
    def of(median_dollar_volume: Decimal | float | None) -> LiquidityBucket:
        if median_dollar_volume is None:
            return LiquidityBucket.MICRO
        v = float(median_dollar_volume)
        if v < 1e6:
            return LiquidityBucket.MICRO
        if v < 1e7:
            return LiquidityBucket.SMALL
        if v < 1e8:
            return LiquidityBucket.MID
        return LiquidityBucket.LARGE


@dataclass(frozen=True)
class CostAssumptions:
    """Every assumption as a number, so a reader can disagree with it."""

    #: Fraction of the estimated spread paid per side. 1.0 = always take.
    spread_capture: float = 1.0
    #: Fixed per-side slippage in bps beyond the spread: adverse selection, and
    #: the gap between the estimator and reality.
    extra_slippage_bps: float = 5.0
    #: Fallback proportional spread when the estimator has too few observations.
    unknown_spread_fallback: float = 0.02
    #: Square-root impact coefficient: impact = c * sigma * sqrt(Q / ADV).
    #: c near 1 is the common practitioner calibration; 1.0 is mildly pessimistic.
    impact_coefficient: float = 1.0
    #: Fallback daily volatility when it cannot be estimated.
    unknown_volatility: float = 0.03
    #: Participation above which we do not believe our own impact model and
    #: treat the trade as unexecutable rather than costing it optimistically.
    max_participation: float = 0.05
    include_regulatory_fees: bool = True

    def describe(self) -> dict[str, float | bool]:
        return {
            "spread_capture": self.spread_capture,
            "extra_slippage_bps": self.extra_slippage_bps,
            "unknown_spread_fallback": self.unknown_spread_fallback,
            "impact_coefficient": self.impact_coefficient,
            "unknown_volatility": self.unknown_volatility,
            "max_participation": self.max_participation,
            "include_regulatory_fees": self.include_regulatory_fees,
        }


@dataclass(frozen=True)
class ExecutionCost:
    """One round trip, decomposed. Sums are round-trip (both sides)."""
    spread_cost: float
    impact_cost: float
    participation: float
    executable: bool
    reason: str = ""

    @property
    def total(self) -> float:
        return self.spread_cost + self.impact_cost


def round_trip_cost(*, spread: float | None, notional: float,
                    adv: float | None, volatility: float | None,
                    assumptions: CostAssumptions) -> ExecutionCost:
    """Round-trip cost for an order of `notional` dollars.

    Spread is size-independent; impact follows the square-root law, so doubling
    the order raises impact by ~41%, not 100%. That asymmetry is why capacity is
    finite but degrades gracefully rather than falling off a cliff.
    """
    eff_spread = assumptions.unknown_spread_fallback if spread is None else spread
    spread_cost = 2.0 * (eff_spread * assumptions.spread_capture
                         + assumptions.extra_slippage_bps / 1e4)

    if not adv or adv <= 0:
        return ExecutionCost(spread_cost, 0.0, 1.0, False,
                             "no ADV estimate; cannot bound impact")

    participation = notional / adv
    sigma = volatility if volatility is not None else assumptions.unknown_volatility
    impact = 2.0 * assumptions.impact_coefficient * sigma * math.sqrt(participation)

    if participation > assumptions.max_participation:
        return ExecutionCost(
            spread_cost, impact, participation, False,
            f"participation {participation:.1%} exceeds "
            f"{assumptions.max_participation:.1%}; impact model not credible here")

    return ExecutionCost(spread_cost, impact, participation, True)


def estimated_capacity(*, alpha: float, spread: float | None,
                       adv: float | None, volatility: float | None,
                       assumptions: CostAssumptions) -> float | None:
    """Order notional at which expected alpha is exactly consumed by costs.

    Solve alpha = spread_cost + 2*c*sigma*sqrt(Q/ADV) for Q:

        Q = ADV * ((alpha - spread_cost) / (2*c*sigma))^2

    Returns 0.0 when the spread alone exceeds alpha (no size works), and None
    when inputs are missing. Capped at max_participation, beyond which we do not
    believe the model.
    """
    if adv is None or adv <= 0 or alpha <= 0:
        return None
    eff_spread = assumptions.unknown_spread_fallback if spread is None else spread
    spread_cost = 2.0 * (eff_spread * assumptions.spread_capture
                         + assumptions.extra_slippage_bps / 1e4)
    headroom = alpha - spread_cost
    if headroom <= 0:
        return 0.0
    sigma = volatility if volatility is not None else assumptions.unknown_volatility
    q = adv * (headroom / (2.0 * assumptions.impact_coefficient * sigma)) ** 2
    return min(q, adv * assumptions.max_participation)


def regulatory_fees(sell_notional: Decimal, shares: int) -> Decimal:
    """SEC Section 31 plus FINRA TAF, both on sells only."""
    return (sell_notional * SEC_FEE_RATE
            + min(FINRA_TAF_PER_SHARE * shares, FINRA_TAF_CAP))


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------

@dataclass
class BucketResult:
    bucket: LiquidityBucket
    n_observations: int
    gross_return: float
    spread_cost: float
    impact_cost: float
    turnover: float
    #: Median ADV of names in this bucket, for capacity reporting.
    median_adv: float | None = None

    @property
    def cost(self) -> float:
        return self.spread_cost + self.impact_cost

    @property
    def net_return(self) -> float:
        return self.gross_return - self.cost


@dataclass
class SensitivityRun:
    """One alternative-assumption run. Amendment 2 requires these wherever an
    imputation is load-bearing."""
    label: str
    assumption: str
    net_return: float
    n_observations: int


@dataclass
class BacktestResult:
    label: str
    grade: DataGrade
    provider_name: str
    assumptions: CostAssumptions
    n_observations: int
    gross_return: float
    spread_cost: float
    impact_cost: float
    turnover: float
    t_stat: float | None = None
    buckets: dict[LiquidityBucket, BucketResult] = field(default_factory=dict)
    sensitivity: list[SensitivityRun] = field(default_factory=list)
    #: Share of observations whose return depended on an imputed delisting
    #: return rather than an observed one.
    imputed_delisting_share: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def cost(self) -> float:
        return self.spread_cost + self.impact_cost

    @property
    def net_return(self) -> float:
        return self.gross_return - self.cost

    @property
    def cost_share_of_gross(self) -> float | None:
        if self.gross_return == 0:
            return None
        return self.cost / abs(self.gross_return)

    def survives_at_capital(self, notional: float) -> bool:
        """Does the edge survive execution at THIS order size?

        The real question, replacing the old bucket-label test. A microcap-only
        effect passes when $100 orders can capture it -- which for a $1,000
        account is the case that matters.
        """
        if self.net_return <= 0:
            return False
        for bucket in self.buckets.values():
            if bucket.n_observations == 0 or bucket.median_adv is None:
                continue
            if bucket.net_return > 0 and notional / bucket.median_adv <= \
                    self.assumptions.max_participation:
                return True
        return False

    def capacity_estimate(self) -> dict[str, float | None]:
        """Per-bucket capacity, so 'this holds $40k' is reportable rather than
        collapsing to a pass/fail."""
        out: dict[str, float | None] = {}
        for bucket, r in self.buckets.items():
            if r.n_observations == 0 or r.median_adv is None:
                out[bucket.value] = None
                continue
            out[bucket.value] = estimated_capacity(
                alpha=r.gross_return, spread=r.spread_cost / 2.0,
                adv=r.median_adv, volatility=None, assumptions=self.assumptions)
        return out

    def fragile_to_imputation(self, threshold: float = 0.25) -> bool:
        """True when sensitivity runs move net return by more than `threshold`
        of the base case. Amendment 2's fragility flag."""
        if not self.sensitivity or self.net_return == 0:
            return False
        spread = max(abs(s.net_return - self.net_return) for s in self.sensitivity)
        return spread / abs(self.net_return) > threshold

    def pipeline_summary(self) -> dict:
        """Safe on any data grade. Says whether the machinery ran."""
        return {
            "label": self.label,
            "grade": self.grade.name,
            "provider": self.provider_name,
            "n_observations": self.n_observations,
            "turnover": self.turnover,
            "buckets_populated": sorted(b.value for b in self.buckets),
            "imputed_delisting_share": self.imputed_delisting_share,
            "notes": self.notes,
        }

    def alpha_summary(self, *, intended_notional: float | None = None) -> dict:
        """Refuses to exist on validation-grade data."""
        if self.grade < DataGrade.RESEARCH:
            raise AlphaClaimError(
                f"'{self.label}' ran on {self.grade.name}-grade data from "
                f"{self.provider_name}. Survivorship bias in a validation-grade "
                "source points the same way as the hypothesis, so any alpha "
                "number here is uninterpretable. Use pipeline_summary() to check "
                "the machinery, then re-run on a research-grade provider."
            )
        out = {
            "label": self.label,
            "provider": self.provider_name,
            "n_observations": self.n_observations,
            "gross_return": self.gross_return,
            "spread_cost": self.spread_cost,
            "impact_cost": self.impact_cost,
            "net_return": self.net_return,
            "cost_share_of_gross": self.cost_share_of_gross,
            "turnover": self.turnover,
            "t_stat": self.t_stat,
            "assumptions": self.assumptions.describe(),
            "capacity_by_bucket": self.capacity_estimate(),
            "imputed_delisting_share": self.imputed_delisting_share,
            "fragile_to_imputation": self.fragile_to_imputation(),
            "sensitivity": [
                {"label": s.label, "assumption": s.assumption,
                 "net_return": s.net_return, "n": s.n_observations}
                for s in self.sensitivity
            ],
            "by_bucket": {
                b.value: {
                    "n": r.n_observations,
                    "gross": r.gross_return,
                    "spread_cost": r.spread_cost,
                    "impact_cost": r.impact_cost,
                    "net": r.net_return,
                    "median_adv": r.median_adv,
                }
                for b, r in sorted(self.buckets.items(), key=lambda kv: kv[0].value)
            },
            "notes": self.notes,
        }
        if intended_notional is not None:
            out["survives_at_intended_capital"] = self.survives_at_capital(intended_notional)
            out["intended_notional"] = intended_notional
        return out
