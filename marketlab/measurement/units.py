"""Dimensional analysis for petroleum disclosures.

Every quantity extracted from a filing must resolve to a *dimension*
(volume / currency / price / energy), a *commodity* (crude oil, gas, BOE ...)
and a *time basis* (a total over a period, or a daily rate). A quantity that
cannot be resolved is unquantifiable -- it is never guessed.

The controlling hazard is petroleum notation: **`M` means thousand and `MM`
means million.** `25 MBbl` is 25,000 barrels, not 25,000,000. The v1 extractor
defaulted unlabelled numbers to `mbbl` and so multiplied them by 1,000 in
silence; nothing here has a default unit.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from enum import Enum

__all__ = [
    "Dimension", "Commodity", "TimeBasis", "Unit", "Quantity", "Period",
    "parse_unit", "parse_scale", "classify_commodity", "parse_period",
    "as_number", "to_barrels", "qualify_basis", "scale_is_currency",
    "OIL_COMPATIBLE", "RESERVE_CONCEPT", "VARIANCE_COLUMN",
    "COUNT_CONCEPT",
    "NOT_PRODUCTION",
]


class Dimension(str, Enum):
    """What kind of thing a number is. Mixing these was defect P1/H1."""

    VOLUME = "VOLUME"          # barrels, cubic feet
    CURRENCY = "CURRENCY"      # dollars -- never a volume
    PRICE = "PRICE"            # dollars per unit
    ENERGY = "ENERGY"          # MMBtu
    COUNT = "COUNT"            # wells, contracts
    UNKNOWN = "UNKNOWN"


class Commodity(str, Enum):
    """Production concepts are not interchangeable."""

    CRUDE_OIL = "CRUDE_OIL"                  # oil / crude oil
    OIL_AND_CONDENSATE = "OIL_AND_CONDENSATE"
    LIQUIDS = "LIQUIDS"                      # oil + NGL, not oil
    NGL = "NGL"
    BOE = "BOE"                              # gas folded in at an energy ratio
    GAS = "GAS"
    UNKNOWN = "UNKNOWN"


#: Concepts that may stand in for crude oil production. Everything else --
#: LIQUIDS, NGL, BOE, GAS -- stays unavailable. Oil is never inferred from BOE
#: with a guessed mix.
OIL_COMPATIBLE = frozenset({Commodity.CRUDE_OIL, Commodity.OIL_AND_CONDENSATE})


class TimeBasis(str, Enum):
    TOTAL = "TOTAL"        # a volume over the stated period
    PER_DAY = "PER_DAY"    # a rate; needs covered days to become a volume
    UNKNOWN = "UNKNOWN"


# --------------------------------------------------------------------------
# unit tokens
# --------------------------------------------------------------------------

#: Petroleum SI-hostile prefixes. `M` is Roman thousand, `MM` a thousand
#: thousands. `B` is billion in `Bcf`, but bare `Bbl` is *barrel*, so the
#: barrel pattern claims the token before any prefix logic runs.
_BBL = re.compile(r"^(?P<pre>mm|m|b)?bbls?$", re.I)
_BOE = re.compile(r"^(?P<pre>mm|m|b)?boes?$", re.I)
_CF = re.compile(r"^(?P<pre>mm|m|b|t)?cf(?P<e>e)?$", re.I)
_BTU = re.compile(r"^(?P<pre>mm|m|b)?btus?$", re.I)

_PREFIX = {"": 1.0, "m": 1e3, "mm": 1e6, "b": 1e9, "t": 1e12}

#: Written-out scales used by table captions ("in thousands of barrels").
_WORD_SCALE = {
    "thousand": 1e3, "thousands": 1e3,
    "million": 1e6, "millions": 1e6,
    "billion": 1e9, "billions": 1e9,
}

_PER_DAY = re.compile(
    r"(/\s*d\b|/\s*day\b|per\s+day\b|\bdaily\b|\bbopd\b|\bboepd\b|\bmcfpd\b"
    r"|\bbbls?\s*/\s*d\b|\bb\s*/\s*d\b|\bmcf\s*/\s*d\b)", re.I)

_CURRENCY = re.compile(
    r"(\$|\bdollars?\b|\bfair\s+(market\s+)?value\b|\brevenues?\b|\bsales\b"
    r"|\bproceeds\b|\bincome\b|\bexpenses?\b|\bcosts?\b|\bcharges?\b"
    r"|\bgains?\b|\blosses\b|\bmargin\b|\bearnings\b|\bcash\s+flow\b"
    r"|\bderivative\s+(asset|liabilit)|\bnet\s+(asset|liabilit))", re.I)

_PRICE = re.compile(
    r"(per\s+(bbl|bbls|barrel|barrels|mcf|mmbtu|boe)\b"
    r"|\$\s*/\s*(bbl|barrel|mcf|mmbtu|boe)"
    r"|\baverage\s+(realized\s+)?(sales\s+)?price"
    r"|\bstrike\b|\bfloor\s+price|\bceiling\s+price|\bswap\s+price"
    r"|\bcap\s+price|\bprice\s+per\b|\bprices?\b)", re.I)


@dataclass(frozen=True)
class Unit:
    """A resolved unit token."""

    token: str
    dimension: Dimension
    commodity: Commodity
    multiplier: float          # to the commodity base unit (bbl / cf / btu)
    time_basis: TimeBasis


def qualify_basis(unit: Unit | None, context: str) -> Unit | None:
    """Apply a time basis declared above a unit token in a header stack.

    The unit cell says `(Bbls)`; the header rows above it say `Average Daily`.
    Neither alone is the whole unit.
    """
    if unit is None or not context:
        return unit
    if unit.time_basis is TimeBasis.PER_DAY:
        return unit
    if unit.dimension is not Dimension.VOLUME:
        return unit
    if _PER_DAY.search(context):
        return Unit(unit.token, unit.dimension, unit.commodity,
                    unit.multiplier, TimeBasis.PER_DAY)
    return unit


def parse_unit(text: str) -> Unit | None:
    """Resolve a unit token such as ``MBbls/d`` or ``$ per Bbl``.

    Returns ``None`` when *text* carries no unit at all. A price resolves to
    `Dimension.PRICE`, never to a volume -- reading "$110.00 per Bbl" as a
    barrel count is exactly defect H1.
    """
    if not text:
        return None
    s = " ".join(str(text).split())
    basis = TimeBasis.PER_DAY if _PER_DAY.search(s) else TimeBasis.UNKNOWN

    # Price before volume: "(per Bbl)" contains "Bbl".
    if _PRICE.search(s):
        return Unit(s, Dimension.PRICE, classify_commodity(s), 1.0, basis)

    core = re.sub(r"[()\[\],;:.]", " ", s)
    core = re.sub(r"(?i)(/\s*d\b|per\s+day|\bdaily\b|\bof\b|\bin\b)", " ", core)

    for tok in re.findall(r"[A-Za-z$]+", core):
        u = _unit_token(tok, basis)
        if u is not None:
            return u

    if _CURRENCY.search(s):
        return Unit(s, Dimension.CURRENCY, Commodity.UNKNOWN, 1.0, basis)
    return None


def _unit_token(tok: str, basis: TimeBasis) -> Unit | None:
    t = tok.lower()
    if t in ("bopd", "bpd", "bopdd"):
        return Unit(tok, Dimension.VOLUME, Commodity.CRUDE_OIL, 1.0,
                    TimeBasis.PER_DAY)
    if t in ("boepd", "boed"):
        return Unit(tok, Dimension.VOLUME, Commodity.BOE, 1.0, TimeBasis.PER_DAY)
    if t in ("barrel", "barrels"):
        return Unit(tok, Dimension.VOLUME, Commodity.UNKNOWN, 1.0, basis)

    m = _BBL.match(t)
    if m:
        return Unit(tok, Dimension.VOLUME, Commodity.UNKNOWN,
                    _PREFIX[(m.group("pre") or "").lower()], basis)
    m = _BOE.match(t)
    if m:
        return Unit(tok, Dimension.VOLUME, Commodity.BOE,
                    _PREFIX[(m.group("pre") or "").lower()], basis)
    m = _CF.match(t)
    if m:
        return Unit(tok, Dimension.VOLUME,
                    Commodity.BOE if m.group("e") else Commodity.GAS,
                    _PREFIX[(m.group("pre") or "").lower()], basis)
    m = _BTU.match(t)
    if m:
        return Unit(tok, Dimension.ENERGY, Commodity.GAS,
                    _PREFIX[(m.group("pre") or "").lower()], basis)
    if t in ("usd", "dollar", "dollars") or tok == "$":
        return Unit(tok, Dimension.CURRENCY, Commodity.UNKNOWN, 1.0, basis)
    return None


#: A scale phrase tied to money: "$ in thousands", "in thousands of dollars",
#: "(in millions, except per share)". It governs the money columns of a table
#: and must never multiply a barrel count.
_CURRENCY_SCALE = re.compile(
    r"(\$|\bdollars?\b|\bper\s+share\b)[^.]{0,24}?\b"
    r"(thousands|millions|billions)\b"
    r"|\b(thousands|millions|billions)\s+of\s+dollars\b"
    r"|\bin\s+(thousands|millions|billions)\b[^.]{0,30}?"
    r"(except\s+per\s+share|\bper\s+share\b)", re.I)


def scale_is_currency(text: str) -> bool:
    """Whether a declared scale applies to money rather than to volumes.

    Rex Energy heads a production table "Production and Revenue by Region ...
    ($ in thousands)". The scale is real, and it belongs to the revenue
    columns. Applying it to "Oil Production (Bbls)" in the same table is an
    exact 1,000x error.
    """
    return bool(_CURRENCY_SCALE.search(" ".join(str(text or "").split())))


def parse_scale(text: str) -> float | None:
    """Table-level scale, e.g. ``(in thousands)`` -> 1000.0.

    Returns ``None`` when the caption declares no scale. The scale multiplies
    the numbers in the table *in addition to* any unit prefix, which is why it
    travels separately as `table_scale` rather than being folded in silently.
    """
    if not text:
        return None
    s = " ".join(str(text).split())
    m = re.search(r"\b(thousands|millions|billions)\s+of\s+"
                  r"(barrels|bbls?|dollars|cubic)", s, re.I)
    if m:
        return _WORD_SCALE[m.group(1).lower()]
    m = re.search(r"\bin\s+(thousands|millions|billions)\b", s, re.I)
    if m:
        return _WORD_SCALE[m.group(1).lower()]
    if re.search(r"\(\s*0{3}[^0-9)]{0,2}\s*\)", s):
        return 1e3
    return None


# --------------------------------------------------------------------------
# commodity concepts
# --------------------------------------------------------------------------

_RE_NGL = re.compile(r"\bngls?\b|natural\s+gas\s+liquids", re.I)
#: `MBoe` is one word, so a bare \bboe\b never matches it. Missing the
#: prefix here would let a BOE row pass as an unknown concept.
_RE_BOE = re.compile(r"\b(?:mm|m|b)?boes?\b|\b(?:mm|m|b)?cfe\b|\bequivalents?\b", re.I)
_RE_LIQ = re.compile(r"\bliquids?\b|oil\s*(,|and|&|/)\s*ngl", re.I)
_RE_COND = re.compile(r"condensate", re.I)
_RE_OIL = re.compile(r"\b(crude(\s+oil)?|oil)\b", re.I)
_RE_GAS = re.compile(r"\bnatural\s+gas\b|\bgas\b|\bmcf\b|\bbcf\b|\bmmcf\b", re.I)

#: A column of differences, not of quantities. Filings print the period-on-
#: period change beside the figures themselves, in the same units.
VARIANCE_COLUMN = re.compile(
    r"%\s*(change|difference|variance)|\b(change|difference|variance)\s*%"
    r"|\bfavorable\b|\bunfavorable\b|\bincrease\s*/?\s*\(?decrease"
    r"|\b%\s*change\b|\bpercent(age)?\s+change\b|^\s*%\s*$"
    r"|\bvs\.?\s+(prior|last)\b", re.I)

#: Crude a refiner buys and processes is not crude it produced. Marathon Oil
#: reports both, and the refining figure is by far the larger.
NOT_PRODUCTION = re.compile(
    r"\brefin(e|ed|ery|eries|ing)\b|\bthroughput\b|\brefinery\s+runs?\b"
    r"|\bprocessed\b|\bpurchas(e|ed|es)\b|\binputs?\b|\bcharge\s+rate"
    r"|\bcrude\s+oil\s+(refined|purchased|processed)\b"
    r"|\bsold\s+to\s+third\s+part|\bmarketing\b|\btrading\b", re.I)

#: Things counted in units that are not volumes at all, in rows that
#: nonetheless say "crude oil": miles of pipeline, numbers of wells, acres.
COUNT_CONCEPT = re.compile(
    r"\btrunk\s+lines?\b|\bgathering\s+lines?\b|\bpipelines?\b|\bmiles?\b"
    r"|\bterminals?\b|\btanks?\b|\bbarges?\b|\btowboats?\b|\bvessels?\b"
    r"|\bemployees?\b|\brigs?\b|\bacres?\b|\bstations?\b|\bplants?\b"
    r"|\bstorage\s+capacity\b", re.I)

#: Reserve and capacity concepts are not period production.
RESERVE_CONCEPT = re.compile(
    r"\breserves?\b|\bproved\b|\bprobable\b|\bpossible\b|\bpv-?10\b"
    r"|standardized\s+measure|\bcapacity\b|\bdeliverability\b"
    r"|\bacreage\b|\bwells?\b"
    # Reserve *categories*. A table may never use the word "reserves" in a row
    # at all and still be a reserve table: "Developed / Undeveloped / Total".
    r"|\b(un)?developed\b|\brevisions?\s+of\s+(previous\s+)?estimates\b"
    r"|\bextensions?\s+and\s+discover|\bpurchases?\s+of\s+minerals\b", re.I)


def classify_commodity(label: str) -> Commodity:
    """Map a row or column label to a production concept.

    Order matters. ``Oil and NGLs`` is LIQUIDS, not CRUDE_OIL, and ``Natural
    gas equivalent (bcfe)`` is BOE, not GAS. A combined revenue caption such as
    ``Natural Gas and Oil Sales`` names no single commodity and stays UNKNOWN,
    which is what stops defect P1 at the concept layer as well as the
    dimensional one.
    """
    if not label:
        return Commodity.UNKNOWN
    s = " ".join(str(label).split())
    if _RE_BOE.search(s):
        return Commodity.BOE
    if _RE_LIQ.search(s):
        return Commodity.LIQUIDS
    if _RE_NGL.search(s) and not _RE_OIL.search(s):
        return Commodity.NGL
    if _RE_OIL.search(s):
        if _RE_GAS.search(s) and not _RE_COND.search(s):
            return Commodity.UNKNOWN     # a combined caption, not a concept
        return (Commodity.OIL_AND_CONDENSATE if _RE_COND.search(s)
                else Commodity.CRUDE_OIL)
    if _RE_COND.search(s):
        return Commodity.OIL_AND_CONDENSATE
    if _RE_GAS.search(s):
        return Commodity.GAS
    return Commodity.UNKNOWN


# --------------------------------------------------------------------------
# periods
# --------------------------------------------------------------------------

_MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july",
                "august", "september", "october", "november", "december"]
_MONTHS = {m[:3]: i + 1 for i, m in enumerate(_MONTH_NAMES)}
_MONTHS["sept"] = 9

_SPAN_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "1": 1, "2": 2, "3": 3, "6": 6, "9": 9, "12": 12,
}

_SPAN = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|1|2|3|6|9|12)[\s-]+months?\b", re.I)
_YEAR_ENDED = re.compile(r"\b(years?|twelve\s+months|fiscal\s+years?)\s+ended", re.I)
_QUARTER_ENDED = re.compile(r"\bquarters?\s+ended", re.I)
#: "First Quarter 2011" -- a quarter column with no "ended" anywhere.
_ORD_QUARTER = re.compile(
    r"\b(first|second|third|fourth|1st|2nd|3rd|4th)\s+quarter\b", re.I)
_ORD_NUM = {"first": 1, "1st": 1, "second": 2, "2nd": 2,
            "third": 3, "3rd": 3, "fourth": 4, "4th": 4}
_DATE = re.compile(
    r"\b(" + "|".join(_MONTH_NAMES) + r"|" +
    "|".join(m[:3] for m in _MONTH_NAMES) +
    r")\.?\s+(\d{1,2})\s*,?\s*((?:19|20)\d{2})\b", re.I)
_BARE_YEAR = re.compile(r"\b((?:19|20)\d{2})\b")


@dataclass(frozen=True)
class Period:
    """A disclosed reporting period.

    `months` is the span and `end` its last day. `is_ytd` marks a cumulative
    period, which is what makes de-duplication possible: a nine-month YTD
    figure and the quarters inside it must never be added together.
    """

    months: int | None
    end: date | None
    label: str = ""

    @property
    def is_ytd(self) -> bool:
        return self.months is not None and self.months > 3

    @property
    def start(self) -> date | None:
        """First day of the period, for a period ending on a month end."""
        if self.end is None or self.months is None:
            return None
        if self.end.day != calendar.monthrange(self.end.year,
                                               self.end.month)[1]:
            return None                 # a 52/53-week filer; no exact start
        t = self.end.year * 12 + (self.end.month - 1) - (self.months - 1)
        return date(t // 12, t % 12 + 1, 1)

    @property
    def days(self) -> int | None:
        """Calendar days covered.

        Exact when the period ends on a month end, which is the usual case:
        nine months ended 30 September is 273 days, not the 274 that
        months x 365.25 / 12 gives. A daily rate multiplied by the wrong day
        count is a small error, but it is an avoidable one.
        """
        if self.months is None:
            return None
        s = self.start
        if s is not None:
            return (self.end - s).days + 1
        return round(self.months * 365.25 / 12)

    def overlaps(self, other: "Period") -> bool:
        """True when the two periods cover any common calendar time."""
        if None in (self.end, other.end, self.months, other.months):
            return False
        a1 = self.end.toordinal()
        a0 = a1 - (self.days or 0) + 1
        b1 = other.end.toordinal()
        b0 = b1 - (other.days or 0) + 1
        return a0 < b1 and b0 < a1


def parse_period(text: str, fiscal_end: date | None = None) -> Period | None:
    """Read a period header such as ``Nine Months Ended September 30, 2011``.

    A bare four-digit year -- the usual row label in a hedge schedule -- is a
    contract *year* and comes back as a 12-month period ending 31 December.
    """
    if not text:
        return None
    s = " ".join(str(text).split())
    months: int | None = None
    m = _SPAN.search(s)
    if m:
        months = _SPAN_WORDS[m.group(1).lower()]
    elif _YEAR_ENDED.search(s):
        months = 12
    elif _QUARTER_ENDED.search(s):
        months = 3

    q = _ORD_QUARTER.search(s)
    if months is None and q:
        y = _BARE_YEAR.search(s)
        if y:
            n = _ORD_NUM[q.group(1).lower()]
            yy = int(y.group(1))
            last = [3, 6, 9, 12][n - 1]
            return Period(3, date(yy, last,
                                  calendar.monthrange(yy, last)[1]), s)

    end: date | None = None
    d = _DATE.search(s)
    if d:
        try:
            end = date(int(d.group(3)), _MONTHS[d.group(1).lower()[:3]],
                       int(d.group(2)))
        except (ValueError, KeyError):
            end = None
    elif months is not None and fiscal_end is not None:
        end = fiscal_end

    if months is None and end is None:
        y = _BARE_YEAR.search(s)
        if y and len(re.sub(r"[^0-9]", "", s)) <= 6:
            return Period(12, date(int(y.group(1)), 12, 31), s)
        return None
    return Period(months, end, s)


# --------------------------------------------------------------------------
# numbers
# --------------------------------------------------------------------------

_NUM = re.compile(r"^\(?\s*-?\s*\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*\)?%?$")


def as_number(cell) -> float | None:
    """Parse a table cell to a float, or ``None`` if it is not a bare number.

    Parentheses mean negative in filings. Anything carrying characters beyond a
    number, currency sign, separators and a percent sign is *not* a number --
    returning None is what keeps footnote markers, dates and labels out of the
    quantity stream.
    """
    if cell is None:
        return None
    s = " ".join(str(cell).split())
    if not s or s in {"-", "--", "---", "—", "–", "$", "%"}:
        return None
    neg = s.startswith("(") and s.endswith(")")
    m = _NUM.match(s)
    if not m:
        return None
    try:
        v = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return -v if neg else v


# --------------------------------------------------------------------------
# the resolved quantity
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Quantity:
    """A number from a filing, with everything needed to audit it.

    Provenance is mandatory: `raw_value`, `raw_unit`,
    `table_scale`, `period`, `normalized_value` and `normalization_formula`
    all travel with the value, plus the source cell coordinates.
    """

    raw_value: float
    raw_unit: str | None
    table_scale: float | None
    period: Period | None
    dimension: Dimension
    commodity: Commodity
    time_basis: TimeBasis
    normalized_value: float | None          # barrels, or None if unresolvable
    normalization_formula: str
    covered_days: int | None = None
    source: str = ""                        # "table 84 r12 c3"
    label: str = ""

    @property
    def quantifiable(self) -> bool:
        return self.normalized_value is not None


def to_barrels(raw: float, unit: Unit | None, scale: float | None = None,
               covered_days: int | None = None) -> tuple[float | None, str]:
    """Convert to barrels, or refuse with a reason.

    Refuses -- returning ``(None, reason)`` -- for currency, price, energy,
    gas and BOE, and for a daily rate with no covered-day count. **Nothing is
    guessed and nothing is clipped into plausibility.**
    """
    if unit is None:
        return None, "no unit resolved"
    if unit.dimension is Dimension.CURRENCY:
        return None, f"dimension is CURRENCY ({unit.token}); not a volume"
    if unit.dimension is Dimension.PRICE:
        return None, f"dimension is PRICE ({unit.token}); not a volume"
    if unit.dimension is Dimension.ENERGY:
        return None, f"dimension is ENERGY ({unit.token}); not barrels"
    if unit.commodity is Commodity.GAS:
        return None, f"commodity is GAS ({unit.token}); not barrels of oil"
    if unit.commodity is Commodity.BOE:
        return None, ("commodity is BOE; oil is never inferred from BOE with "
                      "a guessed mix")

    parts = [f"{raw:g}"]
    v = raw
    if scale is not None and scale != 1.0:
        v *= scale
        parts.append(f"x {scale:g} (table scale)")
    if unit.multiplier != 1.0:
        v *= unit.multiplier
        parts.append(f"x {unit.multiplier:g} ({unit.token})")
    if unit.time_basis is TimeBasis.PER_DAY:
        if covered_days is None:
            return None, (f"{unit.token} is a daily rate and no covered-day "
                          f"count is known")
        v *= covered_days
        parts.append(f"x {covered_days} days")
    return v, " ".join(parts) + f" = {v:,.0f} bbl"
