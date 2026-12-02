"""Stage 2 exposure definitions, frozen before any corpus is extracted.

Everything that decides what a number *means* lives here, so that extraction
cannot quietly redefine it later. Nothing in this module reads a return.

The variable, named for what it actually is:

    hedged_oil_volume   = oil hedge volume covering the 12 months after the
                          disclosing filing's fiscal period end, basis positions
                          excluded, no instrument weighting          [Bbl]
    ttm_oil_production  = disclosed oil production over the TRAILING 12 months
                                                                     [Bbl]
    raw_hedge_ratio     = hedged_oil_volume / ttm_oil_production     [-]
    U                   = ttm_oil_production * (1 - raw_hedge_ratio) / market_cap
                                                                     [Bbl per $]

**`U` is a disclosed hedge-adjusted oil-production exposure proxy, not true
unhedged exposure.** It is a proxy because hedge instruments are simplified to
face volume, trailing production stands in for future production, some firms
give no quantitative disclosure at all, and hedges carry basis and maturity
complexities the measure ignores. That is fine for a research variable; it is
not ground truth and the document does not call it one.

Algebraically the ratio is presentational:

    U = P * (1 - H/P) / ME  =  (P - H) / ME

so `U` is **disclosed or estimated oil-production volume net of qualifying
disclosed hedge volume, scaled by market equity** -- unhedged barrels per dollar
of equity. Nothing depends on `H/P` as a quantity; only the difference `P - H`
matters. That also makes the main approximation explicit: with a
`TRAILING_PRODUCTION` denominator, `P - H` subtracts next year's hedged barrels
from last year's produced barrels. With `FORWARD_GUIDANCE` both terms are
forward and the subtraction is horizon-matched.

**The numerator and the denominator do not share a horizon.** The numerator looks
forward twelve months, the denominator looks back twelve months. So
`raw_hedge_ratio > 1` does **not** establish that a firm has hedged more than its
future production, and it does **not** establish a net short position. It is
consistent with expected production growth, an acquisition, a divestiture,
trailing production simply being below forward production, a hedge-volume horizon
mismatch, a unit or parsing error -- or genuine over-hedging. Those cannot be
separated without a forward-production denominator, so the primary variable does
not try: ratios above 1 are flagged and held out, never converted into negative
economic exposure.
"""

from __future__ import annotations

import calendar
import random
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

# ---------------------------------------------------------------- provenance

class DisclosureState(str, Enum):
    """Why a firm-period has, or does not have, a hedge number.

    **Missing hedge disclosure is never zero hedging.** Only
    `EXPLICITLY_UNHEDGED` -- a filing that states the firm holds no commodity
    derivatives -- licenses `hedge_fraction = 0`. Everything else that lacks a
    number stays missing and is dropped from the primary, then reported in the
    missingness tables.
    """
    QUANTIFIED_HEDGE = "QUANTIFIED_HEDGE"
    EXPLICITLY_UNHEDGED = "EXPLICITLY_UNHEDGED"
    HEDGE_MENTIONED_UNQUANTIFIABLE = "HEDGE_MENTIONED_UNQUANTIFIABLE"
    NO_HEDGE_DISCLOSURE = "NO_HEDGE_DISCLOSURE"
    NOT_OIL_PRODUCER = "NOT_OIL_PRODUCER"
    FOREIGN_FILER = "FOREIGN_FILER"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"
    #: The denominator exists but its production period ended too long before
    #: the formation cutoff to describe current output. Excluded from the
    #: primary; see MAX_PRODUCTION_AGE_DAYS.
    STALE_PRODUCTION_DENOMINATOR = "STALE_PRODUCTION_DENOMINATOR"
    #: Every disclosed hedge position had expired by the formation cutoff, so
    #: there is no current quantitative exposure to measure. Not zero hedging:
    #: the last book is NOT carried forward.
    HEDGE_EXPIRED_AT_FORMATION = "HEDGE_EXPIRED_AT_FORMATION"


#: States that may enter the primary regression.
USABLE_STATES = frozenset({DisclosureState.QUANTIFIED_HEDGE,
                           DisclosureState.EXPLICITLY_UNHEDGED})


def implies_zero_hedging(state: DisclosureState) -> bool:
    """Only an explicit statement of no hedging means zero."""
    return state is DisclosureState.EXPLICITLY_UNHEDGED


def is_usable(state: DisclosureState) -> bool:
    return state in USABLE_STATES


# --------------------------------------------------------------------- units

#: Oil volume units accepted for the numerator, in barrels. Anything measuring
#: gas (MMBtu, Mcf, Bcf) or a blended barrel-of-oil-equivalent (BOE) is refused:
#: BOE folds gas into the oil number at an energy ratio that has nothing to do
#: with oil-price exposure.
_OIL_UNITS = {"bbl": 1.0, "bbls": 1.0, "barrel": 1.0, "barrels": 1.0,
              "mbbl": 1e3, "mbbls": 1e3, "mbo": 1e3,
              "mmbbl": 1e6, "mmbbls": 1e6, "mmbo": 1e6}
_RATE_UNITS = {"bbl/d": 1.0, "bbls/d": 1.0, "bopd": 1.0, "bbl/day": 1.0,
               "mbbl/d": 1e3, "mbbls/d": 1e3, "mbopd": 1e3}
_REFUSED = {"boe", "mboe", "mmboe", "boepd", "mmbtu", "mcf", "mmcf", "bcf",
            "dth", "gal", "gallons", "ngl", "mgal"}


class UnitError(ValueError):
    """A unit that cannot be converted to barrels of oil."""


def to_barrels(volume: float, unit: str, *, days: int | None = None) -> float:
    """Convert a disclosed volume to barrels.

    Rate units need the number of days they apply over, because `Bbls/d` for a
    calendar year is not the same quantity as `Bbls/d` for one quarter.
    """
    u = unit.strip().lower().replace(" ", "")
    if u in _REFUSED:
        raise UnitError(f"{unit!r} is not an oil volume (gas, NGL or blended BOE)")
    if u in _OIL_UNITS:
        return volume * _OIL_UNITS[u]
    if u in _RATE_UNITS:
        if days is None:
            raise UnitError(f"{unit!r} is a rate and needs a day count")
        return volume * _RATE_UNITS[u] * days
    raise UnitError(f"unrecognised unit {unit!r}")


# ----------------------------------------------------------------- positions

@dataclass(frozen=True)
class HedgePosition:
    """One disclosed hedge row, already converted to barrels.

    `is_basis` marks a basis or differential position. Those hedge the local
    versus benchmark spread and leave flat-price exposure untouched, so they are
    excluded from the numerator by definition rather than by weighting.

    `leg_of` lets a collar disclosed as two legs collapse to one position: the
    volume of a costless collar is counted once, not once for the purchased put
    and again for the sold call.
    """
    start: date
    end: date
    instrument: str
    volume_bbl: float
    is_basis: bool = False
    leg_of: str | None = None


def add_months(d: date, k: int) -> date:
    t = d.year * 12 + (d.month - 1) + k
    y, m = t // 12, t % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def horizon_window(report_date: date) -> tuple[date, date]:
    """The twelve months after the disclosing filing's fiscal period end.

    Anchored on the period end rather than the filing date so the numerator and
    the trailing-production denominator share the same origin.
    """
    return report_date, add_months(report_date, 12)


def overlap_fraction(pos: HedgePosition, window: tuple[date, date]) -> float:
    """Share of a position's delivery period that falls inside the window.

    A calendar-2015 strip disclosed at a 2014-09-30 period end overlaps the
    Oct-2014..Sep-2015 window for nine of its twelve months, so nine twelfths of
    its volume counts. Volume beyond twelve months is simply not counted; it is
    never carried forward into a later period.
    """
    lo = max(pos.start, window[0])
    hi = min(pos.end, window[1])
    if hi <= lo:
        return 0.0
    span = (pos.end - pos.start).days
    if span <= 0:
        return 0.0
    return (hi - lo).days / span


def next_year_hedged_volume(positions: list[HedgePosition],
                            report_date: date) -> tuple[float, dict]:
    """Barrels of oil hedged over the twelve months after `report_date`.

    Basis positions excluded. Legs of one collar counted once. Partial-period
    overlaps pro-rated. No instrument weighting -- that is a robustness variant,
    never the primary.
    """
    window = horizon_window(report_date)
    seen_legs: set[str] = set()
    total = 0.0
    st = {"rows": len(positions), "basis_excluded": 0, "legs_collapsed": 0,
          "outside_window": 0, "counted": 0}
    for p in positions:
        if p.is_basis:
            st["basis_excluded"] += 1
            continue
        if p.leg_of is not None:
            if p.leg_of in seen_legs:
                st["legs_collapsed"] += 1
                continue
            seen_legs.add(p.leg_of)
        f = overlap_fraction(p, window)
        if f <= 0:
            st["outside_window"] += 1
            continue
        total += p.volume_bbl * f
        st["counted"] += 1
    return total, st


# ------------------------------------------------------------------ exposure

class DenominatorBasis(str, Enum):
    """Which production figure the denominator was built on.

    Preference order is fixed: numeric forward guidance covering approximately
    the hedge horizon if it exists, otherwise the latest disclosed trailing or
    annual oil production. **Never inferred from revenue, reserves, a BOE total
    containing unsplit gas or NGL, an analyst estimate, or a later filing.**

    The two bases are reported separately and a basis indicator is available as
    a *construction* diagnostic. It may **not** be introduced later as an
    outcome-selected regression control.
    """
    FORWARD_GUIDANCE = "FORWARD_GUIDANCE"        # preferred where numeric
    TRAILING_PRODUCTION = "TRAILING_PRODUCTION"  # the usual case


#: Maximum age of the production denominator, measured from the PRODUCTION
#: PERIOD END to the formation cutoff -- not from the filing's acceptance date,
#: because a late filing does not make an old production year current.
#:
#: 450 days: annual production is naturally reused between annual reports, so
#: one annual cycle plus a filing and reporting lag has to be allowed; beyond
#: that a distressed or irregular filer would carry a years-old production level
#: into a current hedge calculation. Frozen before coverage was seen and not to
#: be altered after.
MAX_PRODUCTION_AGE_DAYS = 450

#: Diagnostic only, never exclusionary. Flags an observation that is inside the
#: 450-day limit but whose two components describe materially different periods
#: -- here, a production period ending more than one quarter before the hedge
#: period. One quarter because the estimator itself is quarterly.
OLD_PRODUCTION_GAP_DAYS = 92


#: Diagnostic threshold, frozen before extraction. Above it, a ratio is far more
#: likely to be a horizon or unit problem than any economic position, so the
#: observation goes to review. **This threshold diagnoses data quality. It does
#: NOT establish economic net-short status**, which the trailing denominator
#: cannot establish at any value.
SUSPECT_RATIO = 1.25

#: Retained under the old name so nothing silently changes meaning elsewhere.
SUSPECT_FRACTION = SUSPECT_RATIO


def classify_ratio(r: float) -> str:
    r"""Classify a raw hedge ratio for treatment. No capping, and no claim of
    economic net-short status at any value.

    | band            | label                    | primary? |
    |-----------------|--------------------------|----------|
    | r < 0           | INVALID_NEGATIVE         | no       |
    | 0 <= r <= 1     | PRIMARY_ELIGIBLE         | yes      |
    | 1 < r <= 1.25   | FLAGGED_HORIZON_MISMATCH | no*      |
    | r > 1.25        | REVIEW_REQUIRED          | no       |

    \* admissible only if a numeric forward-production denominator independently
    supports the ratio, in which case the observation is rebuilt on that
    denominator and carries `DenominatorBasis.FORWARD_GUIDANCE`.

    A negative ratio is an extraction error unless an explicit short or
    speculative position is demonstrable in the filing.
    """
    if r < 0:
        return "INVALID_NEGATIVE"
    if r <= 1.0:
        return "PRIMARY_ELIGIBLE"
    if r <= SUSPECT_RATIO:
        return "FLAGGED_HORIZON_MISMATCH"
    return "REVIEW_REQUIRED"


#: The only band that enters the primary on a trailing denominator.
PRIMARY_BAND = "PRIMARY_ELIGIBLE"


def is_primary_eligible(r: float, *, forward_supported: bool = False) -> bool:
    """Whether an observation may enter the primary regression.

    `forward_supported` means a numeric forward-production denominator exists
    for this firm-period, so a ratio in the flagged band is horizon-matched
    rather than mismatched. It is never inferred from the ratio itself.
    """
    band = classify_ratio(r)
    if band == PRIMARY_BAND:
        return True
    return band == "FLAGGED_HORIZON_MISMATCH" and forward_supported


# Backwards-compatible alias; `classify_ratio` is the name to use.
classify_fraction = classify_ratio


def raw_hedge_ratio(hedged_bbl: float, ttm_prod_bbl: float) -> float:
    """Kept for every observation as a diagnostic, whatever its band."""
    if ttm_prod_bbl <= 0:
        raise ValueError("trailing production must be positive")
    return hedged_bbl / ttm_prod_bbl


hedge_fraction = raw_hedge_ratio


def exposure_u(ttm_prod_bbl: float, hedged_bbl: float,
               market_cap_usd: float) -> float:
    """The disclosed hedge-adjusted oil-production exposure proxy, Bbl per $.

    Computed arithmetically for any ratio, including above 1, because the raw
    value is kept as a diagnostic. **Whether an observation may enter the primary
    is decided by `is_primary_eligible`, not here**, and a value produced from a
    ratio above 1 is not evidence of a net short position -- the trailing
    denominator cannot establish that.
    """
    if market_cap_usd <= 0:
        raise ValueError("market cap must be positive")
    r = raw_hedge_ratio(hedged_bbl, ttm_prod_bbl)
    return ttm_prod_bbl * (1.0 - r) / market_cap_usd


def fund(u: float, d_oil: float) -> float:
    """`FUND = U * dOil`, dimensionless: (Bbl/$) x ($/Bbl)."""
    return u * d_oil


# ------------------------------------------------------------- falsifications

@dataclass(frozen=True)
class ExposureObservation:
    """One assembled firm-quarter, carrying both components' provenance.

    **The numerator and the denominator need not come from the same filing, and
    that is deliberate.** A 10-Q carries the fresher hedge book and frequently
    omits production; the latest production figure then comes from the most
    recent filing that disclosed one. Both components must be knowable before
    the formation cutoff, and `knowable_at` is the LATER of the two acceptance
    timestamps.
    """
    security: str
    quarter: int
    # numerator provenance
    hedge_accession: str
    hedge_acceptance: datetime
    hedge_period_end: date
    hedged_bbl: float
    # denominator provenance
    production_accession: str
    production_acceptance: datetime
    production_period_end: date
    production_bbl: float
    denominator_basis: DenominatorBasis
    # market cap, under the already frozen convention
    market_cap_usd: float
    # outcome of assembly
    state: DisclosureState
    production_age_days: int
    source_gap_days: int
    old_production_flag: bool

    @property
    def knowable_at(self) -> datetime:
        """The later of the two component availability timestamps."""
        return max(self.hedge_acceptance, self.production_acceptance)

    @property
    def raw_hedge_ratio(self) -> float:
        return raw_hedge_ratio(self.hedged_bbl, self.production_bbl)

    @property
    def u(self) -> float:
        return exposure_u(self.production_bbl, self.hedged_bbl, self.market_cap_usd)

    @property
    def band(self) -> str:
        return classify_ratio(self.raw_hedge_ratio)

    @property
    def primary_eligible(self) -> bool:
        return (is_usable(self.state)
                and is_primary_eligible(self.raw_hedge_ratio))


def assemble(*, security: str, quarter: int, formation_cutoff: datetime,
             hedge_doc: dict | None, production_doc: dict | None,
             market_cap_usd: float,
             explicitly_unhedged: bool = False
             ) -> tuple[ExposureObservation | None, DisclosureState]:
    r"""The frozen cross-filing assembly rule.

        raw_hedge_ratio = H / P
        U               = P * (1 - raw_hedge_ratio) / ME

    H is the latest quantitatively usable forward oil-hedge volume disclosed
    before the formation cutoff, **re-windowed onto the formation's own next-12-
    month window** -- a hedge book whose positions have all expired by the
    cutoff is not current exposure and is NOT carried forward.

    P is the latest quantitatively usable oil-production measurement disclosed
    before the same cutoff, subject to `MAX_PRODUCTION_AGE_DAYS` measured from
    its PRODUCTION PERIOD END.

    Both components must be accepted strictly before the cutoff. No later filing
    may update either retroactively.

    `hedge_doc` and `production_doc` carry the already-extracted per-document
    facts. `hedge_doc["hedged_bbl_at_formation"]` is the re-windowed volume;
    passing a zero or absent value with `explicitly_unhedged=False` yields
    `HEDGE_EXPIRED_AT_FORMATION` rather than a fabricated zero.
    """
    if production_doc is None:
        return None, DisclosureState.NOT_OIL_PRODUCER

    p_end = production_doc["period_end"]
    age = (formation_cutoff.date() - p_end).days
    if age > MAX_PRODUCTION_AGE_DAYS:
        return None, DisclosureState.STALE_PRODUCTION_DENOMINATOR

    if hedge_doc is None:
        return None, (DisclosureState.EXPLICITLY_UNHEDGED if explicitly_unhedged
                      else DisclosureState.NO_HEDGE_DISCLOSURE)

    h_bbl = float(hedge_doc.get("hedged_bbl_at_formation") or 0.0)
    if h_bbl <= 0 and not explicitly_unhedged:
        return None, DisclosureState.HEDGE_EXPIRED_AT_FORMATION

    state = (DisclosureState.EXPLICITLY_UNHEDGED if h_bbl <= 0
             else DisclosureState.QUANTIFIED_HEDGE)
    h_end = hedge_doc["period_end"]
    gap = (h_end - p_end).days
    obs = ExposureObservation(
        security=security, quarter=quarter,
        hedge_accession=hedge_doc["accession"],
        hedge_acceptance=hedge_doc["acceptance"],
        hedge_period_end=h_end, hedged_bbl=h_bbl,
        production_accession=production_doc["accession"],
        production_acceptance=production_doc["acceptance"],
        production_period_end=p_end,
        production_bbl=float(production_doc["production_bbl"]),
        denominator_basis=production_doc.get(
            "basis", DenominatorBasis.TRAILING_PRODUCTION),
        market_cap_usd=market_cap_usd, state=state,
        production_age_days=age, source_gap_days=gap,
        old_production_flag=gap > OLD_PRODUCTION_GAP_DAYS,
    )
    if obs.knowable_at >= formation_cutoff:
        raise ValueError("a component was not knowable before the cutoff")
    return obs, state


@dataclass
class FirmQuarter:
    """One candidate observation. Eligibility is a separate question."""
    security: str
    quarter: int                    # yyyymm of the formation quarter
    trailing_prod_bbl: float
    hedged_bbl: float
    market_cap_usd: float
    orf: float
    state: DisclosureState = DisclosureState.QUANTIFIED_HEDGE
    basis: DenominatorBasis = DenominatorBasis.TRAILING_PRODUCTION
    forward_supported: bool = False

    @property
    def raw_hedge_ratio(self) -> float:
        return raw_hedge_ratio(self.hedged_bbl, self.trailing_prod_bbl)

    @property
    def hedge_fraction(self) -> float:        # legacy alias
        return self.raw_hedge_ratio

    @property
    def band(self) -> str:
        return classify_ratio(self.raw_hedge_ratio)

    @property
    def primary_eligible(self) -> bool:
        return (is_usable(self.state)
                and is_primary_eligible(self.raw_hedge_ratio,
                                        forward_supported=self.forward_supported))

    @property
    def u(self) -> float:
        return exposure_u(self.trailing_prod_bbl, self.hedged_bbl,
                          self.market_cap_usd)


def shuffle_hedge_only(rows: list[FirmQuarter], rng: random.Random
                       ) -> list[float]:
    """Falsification: permute the HEDGE COMPONENT only, within one quarter.

    Each firm keeps its own production, its own market cap, its own ORF and its
    own industry-date. Only `hedge_fraction` is reassigned across the eligible
    firms of that quarter, and `U` is rebuilt as

        U_shuffle = own_production * (1 - shuffled_hedge_fraction) / own_market_cap

    An earlier design shuffled the whole of `U`, which destroyed the
    production-and-size structure at the same time and so could not distinguish
    "the hedge assignment matters" from anything else at all.

    **Interpretation if the effect survives the shuffle:** the predictive
    information is **not specific to the firm's hedge assignment**. It may come
    from production intensity, market-cap scaling, a residual size effect,
    industry composition, or any other characteristic the shuffle preserves.
    `logME` controls for one of those; survival does **not** prove that size
    specifically is the channel.

    **This is Stage 2's key mechanism falsification.** If the actual hedge
    assignment predicts incrementally and the shuffled one does not, that
    supports firm-specific hedge information. If both perform similarly, the
    result is likely attributable to characteristics the shuffle preserves --
    production intensity, market-cap scaling, industry composition -- rather
    than the firm's actual hedge book.
    """
    if len({r.quarter for r in rows}) > 1:
        raise ValueError("shuffle is within a single quarter")
    fracs = [r.hedge_fraction for r in rows]
    rng.shuffle(fracs)
    return [r.trailing_prod_bbl * (1.0 - f) / r.market_cap_usd
            for r, f in zip(rows, fracs)]


def stale_hedge_u(row: FirmQuarter, stale_hedge_fraction: float) -> float:
    """Falsification: stale HEDGE information, everything else current.

    Production, market cap and ORF stay at their current values; only the hedge
    fraction is replaced by the one disclosed roughly a year earlier. Replacing
    the whole exposure vector with an older observation would also stale the
    production and the market cap, and would then test nothing more specific
    than "old data is worse".
    """
    return (row.trailing_prod_bbl * (1.0 - stale_hedge_fraction)
            / row.market_cap_usd)
