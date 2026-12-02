"""Oil-hedge extraction, v2.

Replaces `scripts.stage2_extract._positions`, whose six compounding defects
read a $342,063-thousand derivative fair value as 342,063 barrels while
dropping every real position in the table.

The defects this module is built against, from the diagnosis:

* **H1** dollar columns read as volumes -> columns are typed by dimension and
  a CURRENCY or PRICE column can never yield a volume;
* **H2** daily rates never expanded -> a `PER_DAY` or `PER_MONTH` basis must be
  multiplied by covered days, and refuses to normalise without them;
* **H3** the contract year living in a section row -> section rows set a period
  context that carries down to the data rows beneath;
* **H4** commodity never verified -> a table must *positively* show oil, by an
  oil word or a barrel unit; absence of a gas word is not evidence;
* **H5** header hierarchy discarded -> instrument, dimension and time basis all
  come from the stacked column header path;
* **H6** prose positions missed -> sentence-form disclosures are parsed too.

Collar legs are counted once (`leg_of`), basis and differential positions are
excluded, and short/sold legs are recorded but never added to the qualifying
total: selling a put or a call adds no downside protection to the barrels a
floor already covers.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from .tables import Table, read_tables
from .units import (Commodity, Dimension, Period, TimeBasis, Unit, as_number,
                    VARIANCE_COLUMN, classify_commodity, parse_period,
                    parse_scale, parse_unit, qualify_basis, to_barrels)

__all__ = ["HedgeState", "HedgeResult", "HedgePositionV2", "extract_hedges",
           "MAX_POSITION_BBL", "MAX_DISCLOSED_BBL", "MAX_DAILY_BBL"]

#: Magnitude envelope for a disclosed oil-hedge book. These are
#: review triggers, not caps: a breach is reported at its extracted value and
#: flagged, never clipped into plausibility. The bounds sit far above any real
#: US filer -- a single position of half a billion barrels is four years of
#: ConocoPhillips' entire liquids output -- so a breach means a measurement
#: error rather than a large hedger.
MAX_POSITION_BBL = 5.0e8
MAX_DISCLOSED_BBL = 2.0e9
MAX_DAILY_BBL = 2.0e6


class HedgeState(str, Enum):
    QUANTIFIED = "QUANTIFIED"
    #: Hedging is discussed but no volume can be resolved.
    UNQUANTIFIABLE = "UNQUANTIFIABLE"
    #: The filer states it holds no commodity derivatives. Distinct from
    #: silence -- missing disclosure is never equated with zero hedging.
    EXPLICITLY_UNHEDGED = "EXPLICITLY_UNHEDGED"
    NO_DISCLOSURE = "NO_DISCLOSURE"
    #: Only basis or differential positions, which leave flat-price exposure
    #: untouched.
    BASIS_ONLY = "BASIS_ONLY"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


_INSTR = re.compile(
    r"\b(swaps?|collars?|puts?|calls?|floors?|ceilings?|caps?|three[-\s]way"
    r"|costless|options?)\b", re.I)
_HEDGE_WORD = re.compile(
    r"\bhedg\w+|\bderivative\b|\bcommodity\s+contracts?\b|\bnotional\b", re.I)
_BASIS = re.compile(r"\bbasis\b|\bdifferential", re.I)
_OIL_WORD = re.compile(r"\b(crude|oil|wti|brent|lls|bopd)\b", re.I)
_GAS_WORD = re.compile(r"\b(natural\s+gas|\bgas\b|henry\s+hub|mcf|mmbtu)\b", re.I)
_NO_HEDGE = re.compile(
    r"(did\s+not\s+have\s+any|had\s+no|does\s+not\s+(currently\s+)?(use|have|hold)"
    r"|no)\s+(open\s+)?(commodity\s+)?(price\s+)?(derivative|hedg\w+|swap)"
    r"[a-z\s]{0,30}(instruments|contracts|positions|arrangements|agreements)?",
    re.I)

_VOL_WORD = re.compile(r"\bvolumes?\b|\bquantit|\bnotional\b|\bbbls?\b|\bbarrels?\b"
                       r"|\bmbbls?\b|\bmmbbls?\b|\bbopd\b", re.I)
_SHORT_LEG = re.compile(r"\bshort\b|\bsold\b|\bwritten\b|\bsub[-\s]?floor\b", re.I)
_CEIL_WORD = re.compile(r"\bceilings?\b|\bcaps?\b|\bcalls?\b", re.I)
_FLOOR_WORD = re.compile(r"\bfloors?\b|\bputs?\b", re.I)
_SWAP_WORD = re.compile(r"\bswaps?\b|\bfixed[-\s]price\b", re.I)
_PER_MONTH = re.compile(r"per\s+month|\bmonthly\b|/\s*mo\b|per\s+calendar\s+month", re.I)
#: A subtotal line. Its components sit in the same block, so counting both
#: doubles the book -- Chesapeake's "Total oil 93,059" is the sum of the three
#: instrument rows printed above it.
_TOTAL_ROW = re.compile(r"^\s*(total|aggregate|subtotal|sum)\b", re.I)

#: Sentence-form disclosure: "a floor contract for 1,000 Bbls/D at $63.00".
_PROSE = re.compile(
    r"(?P<instr>swaps?|collars?|puts?|floors?|ceilings?|caps?|three[-\s]way)"
    r"[^.;]{0,80}?(?:for|of|covering|totalling|totaling|on)\s+"
    r"(?P<vol>[0-9][0-9,]*(?:\.[0-9]+)?)\s*"
    r"(?P<unit>MMBbls?|MBbls?|Bbls?\s*/\s*[Dd]|Bbls?\s*per\s+[Dd]ay|Bbls?|barrels?)",
    re.I)


@dataclass
class HedgePositionV2:
    """One disclosed hedge position with complete provenance.

    Every required field is retained: commodity, instrument,
    `raw_volume`, `raw_unit`, the daily/monthly/total basis, start and end
    dates, `covered_days`, the normalised barrel figure, the strike or
    floor/ceiling prices, and the source cell coordinates.
    """

    commodity: Commodity
    instrument: str                  # swap | floor | ceiling | collar | unknown
    raw_volume: float
    raw_unit: str | None
    time_basis: TimeBasis
    per_month: bool
    start: date | None
    end: date | None
    covered_days: int | None
    volume_bbl: float | None
    normalization_formula: str
    strike: float | None = None
    floor_price: float | None = None
    ceiling_price: float | None = None
    is_basis: bool = False
    is_short_leg: bool = False       # sold put / sold call: adds no protection
    leg_of: str | None = None        # collar legs collapse to one position
    table_scale: float | None = None
    source: str = ""
    row_label: str = ""
    column_header: str = ""

    @property
    def qualifying(self) -> bool:
        """Counts toward downside price protection on the firm's own oil."""
        return (self.volume_bbl is not None and not self.is_basis
                and not self.is_short_leg
                and self.instrument in ("swap", "floor", "collar")
                and self.commodity in (Commodity.CRUDE_OIL,
                                       Commodity.OIL_AND_CONDENSATE))

    def to_dict(self) -> dict:
        return {
            "commodity": self.commodity.value, "instrument": self.instrument,
            "raw_volume": self.raw_volume, "raw_unit": self.raw_unit,
            "time_basis": self.time_basis.value, "per_month": self.per_month,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "covered_days": self.covered_days, "volume_bbl": self.volume_bbl,
            "normalization_formula": self.normalization_formula,
            "strike": self.strike, "floor_price": self.floor_price,
            "ceiling_price": self.ceiling_price, "is_basis": self.is_basis,
            "is_short_leg": self.is_short_leg, "leg_of": self.leg_of,
            "table_scale": self.table_scale, "source": self.source,
            "row_label": self.row_label, "column_header": self.column_header,
            "qualifying": self.qualifying,
        }


@dataclass
class HedgeResult:
    state: HedgeState
    qualifying_bbl: float | None = None
    positions: list[HedgePositionV2] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    tables_scanned: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "state": self.state.value,
            "qualifying_bbl": self.qualifying_bbl,
            "n_positions": len(self.positions),
            "n_qualifying": sum(1 for p in self.positions if p.qualifying),
            "positions": [p.to_dict() for p in self.positions[:80]],
            "notes": self.notes,
            "tables_scanned": self.tables_scanned,
        }


# --------------------------------------------------------------------------
# periods for contract rows
# --------------------------------------------------------------------------

_QTR = re.compile(r"\b(?:(1st|2nd|3rd|4th|first|second|third|fourth)\s+quarter"
                  r"|q([1-4]))\b", re.I)
_QNUM = {"1st": 1, "first": 1, "2nd": 2, "second": 2, "3rd": 3, "third": 3,
         "4th": 4, "fourth": 4}
_MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july",
                "august", "september", "october", "november", "december"]
_MON = {m[:3]: i + 1 for i, m in enumerate(_MONTH_NAMES)}
_YEAR = re.compile(r"\b((?:19|20)\d{2})\b")
_RANGE = re.compile(
    r"\b(" + "|".join(m[:3] for m in _MONTH_NAMES) + r")[a-z]*\.?\s*"
    r"(?:\d{1,2},?\s*)?((?:19|20)\d{2})?\s*"
    # Filings carry cp1252 dashes (\x96, \x97) as often as real ones, and
    # some lose the dash entirely in conversion, leaving only whitespace.
    r"(?:[-–—\x96\x97]|through|to|thru)?\s*"
    r"(" + "|".join(m[:3] for m in _MONTH_NAMES) + r")[a-z]*\.?\s*"
    r"(?:\d{1,2},?\s*)?((?:19|20)\d{2})", re.I)
#: "2011 Oct - Dec": the year leads and neither month carries one.
_RANGE_YEAR_FIRST = re.compile(
    r"((?:19|20)\d{2})\s*[^A-Za-z0-9]{0,3}\s*("
    + "|".join(m[:3] for m in _MONTH_NAMES) +
    r")[a-z]*\.?\s*(?:[-–—\x96\x97]|through|to|thru)\s*("
    + "|".join(m[:3] for m in _MONTH_NAMES) + r")[a-z]*\.?", re.I)
#: "Apr-June", "July - Sept": a range carrying no year at all.
_RANGE_NO_YEAR = re.compile(
    r"\b(" + "|".join(m[:3] for m in _MONTH_NAMES) +
    r")[a-z]*\.?\s*(?:[-–—\x96\x97]|through|to|thru)\s*("
    + "|".join(m[:3] for m in _MONTH_NAMES) + r")[a-z]*\.?\b", re.I)
_REMAINDER = re.compile(r"remainder\s+of|balance\s+of|rest\s+of", re.I)


def _eom(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def parse_contract_period(label: str,
                          report_end: date | None = None,
                          default_year: int | None = None
                          ) -> tuple[date | None, date | None]:
    """Start and end of a hedge contract row.

    Handles ``2010``, ``2010(a)``, ``First Quarter 2011``, ``Q3 2012``,
    ``Jan 2011 - Dec 2011``, ``Remainder of 2011`` and ``July - December 2011``.
    Returns ``(None, None)`` when no period can be read -- which makes the row
    unquantifiable rather than assigned a guessed year.
    """
    if not label:
        return None, None
    s = " ".join(str(label).split())

    m = _RANGE_YEAR_FIRST.search(s)
    if m:
        y = int(m.group(1))
        m1, m2 = _MON[m.group(2).lower()[:3]], _MON[m.group(3).lower()[:3]]
        y2 = y if m2 >= m1 else y + 1
        return date(y, m1, 1), _eom(y2, m2)

    m = _RANGE.search(s)
    if m:
        y2 = int(m.group(4))
        y1 = int(m.group(2)) if m.group(2) else y2
        m1, m2 = _MON[m.group(1).lower()[:3]], _MON[m.group(3).lower()[:3]]
        return date(y1, m1, 1), _eom(y2, m2)

    ys = _YEAR.findall(s)
    if not ys:
        # A bare month range under a year stated further up the schedule.
        m = _RANGE_NO_YEAR.search(s)
        if m and default_year is not None:
            m1 = _MON[m.group(1).lower()[:3]]
            m2 = _MON[m.group(2).lower()[:3]]
            y2 = default_year if m2 >= m1 else default_year + 1
            return date(default_year, m1, 1), _eom(y2, m2)
        return None, None
    y = int(ys[0])

    q = _QTR.search(s)
    if q:
        n = int(q.group(2)) if q.group(2) else _QNUM[q.group(1).lower()]
        return date(y, 3 * n - 2, 1), _eom(y, 3 * n)

    mon = None
    for name, num in _MON.items():
        if re.search(r"\b" + name + r"[a-z]*\b", s, re.I):
            mon = num
            break
    if mon is not None and not _RANGE.search(s):
        return date(y, mon, 1), _eom(y, mon)

    if _REMAINDER.search(s):
        start = report_end if (report_end and report_end.year == y) \
            else date(y, 1, 1)
        return start, date(y, 12, 31)

    return date(y, 1, 1), date(y, 12, 31)


# --------------------------------------------------------------------------
# column typing
# --------------------------------------------------------------------------

def _column_as_of(t: Table, c: int) -> date | None:
    """A balance-sheet date carried in a column header.

    Derivative schedules print the current book beside the prior year's for
    comparison. Both columns are headed `Volume`; only the date above them
    says which is which, and summing them doubles the hedge with a figure that
    was never outstanding at the reporting date.
    """
    p = parse_period(t.column_header(c))
    return p.end if p is not None else None


@dataclass(frozen=True)
class ColSpec:
    col: int
    header: str
    unit: Unit | None
    kind: str            # volume | price | currency | other
    instrument: str      # swap | floor | ceiling | collar | unknown
    short_leg: bool
    per_month: bool


def _kind_of(u: Unit | None, own: str) -> tuple[Unit | None, str]:
    """Decide what a column holds, judging by its *own* header text.

    `own` is the deepest header cell that resolved a unit -- not the joined
    path. Denbury titles a block "NYMEX Contract Prices Per Bbl" across both
    the `Bbls/d` column and the `Swap Price` column beneath it; judging the
    volume column by the joined path turns 2,000 Bbls/d into a price and loses
    the position entirely (defect H7).
    """
    if u is None:
        return None, "other"
    if u.dimension is Dimension.PRICE:
        return u, "price"
    if u.dimension is Dimension.CURRENCY:
        return u, "currency"
    if u.dimension is not Dimension.VOLUME:
        return u, "other"
    kind = "volume" if _VOL_WORD.search(own) or u.multiplier >= 1 else "other"
    if kind == "volume" and re.search(r"\bprices?\b|\bstrike\b", own, re.I):
        kind = "price"
    if kind == "volume" and re.search(
            r"fair\s+(market\s+)?value|\bvalue\b|\$", own, re.I):
        kind = "currency"
    return u, kind


def _reheader(t: Table, r: int, specs: list[ColSpec]) -> list[ColSpec] | None:
    """Re-type columns when a second block starts inside the same table.

    Denbury prints Crude Oil Contracts and Natural Gas Contracts in one
    table, each with its own `Bbls/d` or `MMBtu/d` header row in the middle of
    the body. Without re-typing, 20,000 MMBtu/d of gas is read under the oil
    column header as 20,000 barrels a day.
    """
    cells = [c for c in t.grid[r] if c.text and not c.spanned]
    if not cells or any(c.number is not None for c in cells):
        return None
    changed = False
    out = list(specs)
    for cell in cells:
        u = parse_unit(cell.text)
        if u is None or u.dimension is Dimension.UNKNOWN:
            continue
        c = cell.col
        if c >= len(out):
            continue
        u = qualify_basis(u, t.column_header(c) + " " + cell.text)
        u2, kind = _kind_of(u, cell.text)
        if kind == "other" and out[c].kind == "other":
            continue
        out[c] = ColSpec(c, cell.text, u2, kind, out[c].instrument,
                         out[c].short_leg, bool(_PER_MONTH.search(cell.text)))
        changed = True
    return out if changed else None


def _classify_columns(t: Table) -> list[ColSpec]:
    specs: list[ColSpec] = []
    for c in range(t.n_cols):
        h = t.column_header(c)
        # Deepest header row first: a spanning title such as "NYMEX Contract
        # Prices Per Bbl" sits above both the Bbls/d column and the price
        # column, and reading the joined path turns the volume into a price.
        u, own = None, ""
        for hr in range(t.n_header_rows - 1, -1, -1):
            cell = t.cell(hr, c)
            if cell is None or not cell.text:
                continue
            u = parse_unit(cell.text)
            if u is not None:
                own = cell.text
                break
        if u is None:
            u, own = parse_unit(h), h
        # The rows above the unit cell qualify it: "Average Daily" over
        # "(Bbls)" makes the column a rate, and losing that silently under-
        # states a hedge by a factor of 365. Only the header stack qualifies
        # it -- a caption mentioning daily production elsewhere on the page
        # says nothing about this column.
        u = qualify_basis(u, h)
        u, kind = _kind_of(u, own or h)
        if kind == "volume" and VARIANCE_COLUMN.search(h):
            kind = "other"          # a change column, not a position

        instr = "unknown"
        if _SWAP_WORD.search(h):
            instr = "swap"
        elif _FLOOR_WORD.search(h):
            instr = "floor"
        elif _CEIL_WORD.search(h):
            instr = "ceiling"
        elif re.search(r"\bcollars?\b", h, re.I):
            instr = "collar"
        specs.append(ColSpec(c, h, u, kind, instr, bool(_SHORT_LEG.search(h)),
                             bool(_PER_MONTH.search(h))))
    return specs


def _table_is_oil(t: Table, specs: list[ColSpec]) -> bool | None:
    """Positive commodity verification (defect H4).

    Returns True for oil, False for gas, ``None`` when the table names no
    commodity at all. **Absence of a gas word is not evidence of oil** -- that
    inversion is what admitted Encore's fair-value table.
    """
    blob = t.header_text() + " " + t.caption
    body_labels = " ".join(t.row_label(r) for r in range(t.n_header_rows, t.n_rows))
    blob_all = blob + " " + body_labels
    oil = bool(_OIL_WORD.search(blob_all))
    gas = bool(_GAS_WORD.search(blob_all))
    barrels = any(s.unit is not None and s.unit.dimension is Dimension.VOLUME
                  and s.unit.commodity in (Commodity.UNKNOWN, Commodity.CRUDE_OIL)
                  and re.search(r"bbl|barrel", s.header, re.I)
                  for s in specs)
    if oil or barrels:
        return True
    if gas:
        return False
    return None


def _scale_for(unit_source: str, unit: Unit | None, header_path: str,
               caption: str, caption_scale: float | None) -> float | None:
    """Resolve the scale governing a value.

    In order: a scale in the same text that gave the unit; then, unless the
    unit already carries its own magnitude prefix, a scale anywhere in the
    column's own header stack; then the caption, but only when the caption is
    what gave the unit.

    The column's header stack counts because it is the column's own text --
    "TotalVolumes (in millions)" over "(Bbls)" is one header spread over two
    rows. The caption does not, unless it supplied the unit: "(In thousands,
    unaudited)" over a row reading "Oil (Bbls)" is talking about the dollar
    rows, and applying it there is exactly 1,000x. A unit that already says
    `MBbl` is never scaled again either way.
    """
    s = parse_scale(unit_source)
    if s is not None:
        return s
    if unit is not None and unit.multiplier != 1.0:
        return None
    s = parse_scale(header_path)
    if s is not None:
        return s
    if unit_source and unit_source == caption:
        return caption_scale
    if not unit_source:
        return caption_scale
    return None


def _covered_days(start: date | None, end: date | None) -> int | None:
    if start is None or end is None:
        return None
    d = (end - start).days + 1
    return d if d > 0 else None


def _months_between(start: date | None, end: date | None) -> int | None:
    if start is None or end is None:
        return None
    return max(1, round(((end - start).days + 1) / 30.44))


# --------------------------------------------------------------------------

def _positions_from_table(t: Table, report_end: date | None,
                          notes: list[str]) -> list[HedgePositionV2]:
    specs = _classify_columns(t)
    oilness = _table_is_oil(t, specs)
    if oilness is not True:
        return []

    caption_scale = t.scale()
    table_basis = _BASIS.search(t.caption + " " + t.header_text()) is not None
    # A table captioned "our oil swaps" types every position in it, for rows
    # and columns that name no instrument of their own.
    table_instr = _instr_of(t.caption + " " + t.header_text())
    out: list[HedgePositionV2] = []
    section_start: date | None = None
    section_end: date | None = None
    section_instr = "unknown"

    section_commodity = Commodity.UNKNOWN
    section_unit: Unit | None = None
    context_year: int | None = None
    # The opening block's period is often printed in the stub-column header
    # -- Encore heads column 0 "Period July - Dec. 2008" and leaves the rows
    # beneath it unlabelled (defect H14).
    header_start, header_end = parse_contract_period(
        t.column_header(0), report_end)
    if header_start is not None:
        section_start, section_end = header_start, header_end
        context_year = header_start.year
    totals: list[HedgePositionV2] = []
    for r in range(t.n_header_rows, t.n_rows):
        lbl = t.row_label(r)
        redone = _reheader(t, r, specs)
        if redone is not None:
            specs = redone
        sec_label = t.section_label(r)
        if sec_label:
            c = classify_commodity(sec_label)
            if c is not Commodity.UNKNOWN:
                section_commodity = c
            # "Swap Contracts" over a block of dated rows types every
            # position in it. Filings name the instrument once, in a stub-only
            # row, far more often than on each row.
            if _INSTR.search(sec_label):
                section_instr = _instr_of(sec_label)
            # The unit may be declared only by the section: Chesapeake heads a
            # block "Oil (mbbl):" and leaves the column header saying nothing
            # but "Volume".
            su = parse_unit(sec_label)
            section_unit = (su if su is not None
                            and su.dimension is Dimension.VOLUME else None)
        if section_commodity in (Commodity.GAS, Commodity.BOE,
                                 Commodity.NGL):
            continue            # a gas block inside an oil table
        if t.row_is_section(r):
            s, e = parse_contract_period(lbl, report_end, context_year)
            if s is not None:
                section_start, section_end = s, e
                context_year = s.year
            if _INSTR.search(lbl):
                section_instr = _instr_of(lbl)
            continue
        if not lbl and not any(t.cell(r, c) and t.cell(r, c).number is not None
                               for c in range(t.n_cols)):
            continue

        start, end = parse_contract_period(lbl, report_end, context_year)
        if start is None:
            start, end = section_start, section_end
        else:
            section_start, section_end = start, end
            context_year = start.year
        row_instr = _instr_of(lbl) if _INSTR.search(lbl) else section_instr
        if row_instr == "unknown":
            row_instr = table_instr
        row_basis = table_basis or bool(_BASIS.search(lbl))
        row_commodity = classify_commodity(lbl)

        # Prices in this row, keyed by instrument, for strike attribution.
        prices: dict[str, float] = {}
        for s in specs:
            if s.kind != "price":
                continue
            cell = t.cell(r, s.col)
            if cell is None or cell.spanned:
                continue
            v = cell.number
            if v is not None:
                prices.setdefault(s.instrument, v)

        vols: list[tuple[ColSpec, float, bool]] = []
        for s in specs:
            asof = _column_as_of(t, s.col)
            if (asof is not None and report_end is not None
                    and abs((asof - report_end).days) > 45):
                continue                 # a prior-period comparative column
            # The column must name itself a volume. A section row declaring
            # "Oil (mbbl):" tells you the unit of the volume column, not that
            # every unheaded column in the table is one -- Penn Virginia's
            # regional operations table has a dozen such columns and adopting
            # them produced 7.7 billion barrels of hedges.
            if (s.kind == "other" and section_unit is not None
                    and s.header and _VOL_WORD.search(s.header)):
                s = ColSpec(s.col, s.header, section_unit, "volume",
                            s.instrument, s.short_leg, s.per_month)
                specs[s.col] = s
            if s.kind != "volume":
                continue
            cell = t.cell(r, s.col)
            if cell is None or cell.spanned:
                continue
            v = cell.number
            if v is None or v == 0:
                continue
            # A sold leg is shown in parentheses. It is a real volume with a
            # sign convention, not a negative quantity of oil -- and the sign
            # itself is the disclosure that the position was written.
            written = v < 0
            vols.append((s, abs(v), written))

        for s, v, written in vols:
            instr = s.instrument if s.instrument != "unknown" else row_instr
            unit = s.unit
            per_month = s.per_month or _PER_MONTH.search(lbl) is not None
            covered = None
            if unit is not None and unit.time_basis is TimeBasis.PER_DAY:
                covered = _covered_days(start, end)
            scale = _scale_for(s.header, unit, t.column_header(s.col),
                               t.caption, caption_scale)
            bbl, formula = to_barrels(v, unit, scale, covered)
            if bbl is not None and per_month:
                mo = _months_between(start, end)
                if mo is None:
                    bbl, formula = None, formula + " | monthly volume with no " \
                                                    "contract interval"
                else:
                    bbl *= mo
                    formula += f" x {mo} months"
            if bbl is None and unit is None:
                formula = "no unit resolved for this column"

            short = s.short_leg or bool(_SHORT_LEG.search(lbl)) or written
            out.append(HedgePositionV2(
                commodity=(row_commodity if row_commodity in
                           (Commodity.CRUDE_OIL, Commodity.OIL_AND_CONDENSATE)
                           else Commodity.CRUDE_OIL),
                instrument=instr, raw_volume=v,
                raw_unit=unit.token if unit else None,
                time_basis=unit.time_basis if unit else TimeBasis.UNKNOWN,
                per_month=per_month, start=start, end=end,
                covered_days=covered, volume_bbl=bbl,
                normalization_formula=formula,
                strike=prices.get("swap"), floor_price=prices.get("floor"),
                ceiling_price=prices.get("ceiling"),
                is_basis=row_basis, is_short_leg=short,
                table_scale=_scale_for(s.header, s.unit,
                                       t.column_header(s.col), t.caption,
                                       caption_scale),
                source=f"table {t.index} r{r}c{s.col}",
                row_label=lbl, column_header=s.header))

        if _TOTAL_ROW.match(lbl):
            totals.extend(out[-len(vols):] if vols else [])
            del out[len(out) - len(vols):]
            continue
        _collapse_collar_legs(out, len(vols), t.index, r, notes)

    # A schedule that prints only totals still has to be read. One that prints
    # components *and* a total keeps the components; adding both is defect H9.
    if not out and totals:
        notes.append(f"table {t.index}: only subtotal rows found; using them")
        return totals
    if totals:
        notes.append(f"table {t.index}: dropped {len(totals)} subtotal row(s) "
                     f"in favour of their components")
    return out


def _instr_of(text: str) -> str:
    if re.search(r"\bcollars?\b|costless|three[-\s]way", text, re.I):
        return "collar"
    if _SWAP_WORD.search(text):
        return "swap"
    if _FLOOR_WORD.search(text):
        return "floor"
    if _CEIL_WORD.search(text):
        return "ceiling"
    return "unknown"


def _collapse_collar_legs(out: list[HedgePositionV2], n_new: int,
                          table: int, row: int, notes: list[str]) -> None:
    """Tie a floor and a ceiling of equal size in one row into one position.

    A collar's put and call sit on the same barrels. Counting both doubles the
    hedge; counting neither loses it. `leg_of` makes the downstream assembler
    count the pair once, exactly as the frozen `HedgePosition` model expects.
    """
    if n_new < 2:
        return
    fresh = out[-n_new:]
    floors = [p for p in fresh if p.instrument == "floor" and not p.is_short_leg]
    ceils = [p for p in fresh if p.instrument == "ceiling" and not p.is_short_leg]
    for f in floors:
        for c in ceils:
            if c.leg_of is not None or f.leg_of is not None:
                continue
            if f.volume_bbl is None or c.volume_bbl is None:
                continue
            if abs(f.volume_bbl - c.volume_bbl) <= 1e-6 * max(f.volume_bbl, 1):
                tag = f"collar:{table}:{row}"
                f.leg_of = tag
                c.leg_of = tag
                c.is_short_leg = True      # the sold call adds no protection
                notes.append(f"collar legs collapsed at table {table} row {row}")


def _prose_positions(body_text: str, report_end: date | None
                     ) -> list[HedgePositionV2]:
    """Sentence-form disclosures (defect H6)."""
    out: list[HedgePositionV2] = []
    for m in _PROSE.finditer(body_text):
        window = body_text[max(0, m.start() - 160):m.end() + 160]
        if not _OIL_WORD.search(window):
            continue
        if _BASIS.search(window):
            continue
        unit = parse_unit(m.group("unit"))
        v = as_number(m.group("vol"))
        if v is None or unit is None:
            continue
        start, end = parse_contract_period(window, report_end)
        covered = (_covered_days(start, end)
                   if unit.time_basis is TimeBasis.PER_DAY else None)
        bbl, formula = to_barrels(v, unit, None, covered)
        out.append(HedgePositionV2(
            commodity=Commodity.CRUDE_OIL, instrument=_instr_of(m.group("instr")),
            raw_volume=v, raw_unit=unit.token, time_basis=unit.time_basis,
            per_month=False, start=start, end=end, covered_days=covered,
            volume_bbl=bbl, normalization_formula=formula,
            is_short_leg=bool(_SHORT_LEG.search(window[:m.start() - max(0, m.start() - 160)])),
            source="prose", row_label=" ".join(m.group(0).split())[:90]))
    return out


def extract_hedges(body: str, report_end: date | None = None,
                   tables: list[Table] | None = None,
                   body_text: str | None = None) -> HedgeResult:
    """Extract oil-hedge positions from a filing.

    Returns the **total qualifying oil-hedge volume disclosed**, summed over
    every contract period in the document. Re-windowing that to the twelve
    months after the period end is a separate, downstream step -- keeping them
    apart is what lets parser accuracy be measured on its own.
    """
    ts = tables if tables is not None else read_tables(body)
    notes: list[str] = []
    positions: list[HedgePositionV2] = []
    scanned: list[int] = []

    by_table: dict[int, list[HedgePositionV2]] = {}
    captions: dict[int, str] = {}
    for t in ts:
        blob = t.text() + " " + t.caption
        if not (_INSTR.search(blob) or _HEDGE_WORD.search(blob)):
            continue
        got = _positions_from_table(t, report_end, notes)
        if got:
            scanned.append(t.index)
            by_table[t.index] = got
            captions[t.index] = t.caption
    positions = _dedupe_tables(by_table, captions, report_end, notes)

    text = body_text if body_text is not None else _flat_text(ts, body)
    if not positions:
        positions.extend(_prose_positions(text, report_end))

    qualifying = [p for p in positions if p.qualifying]
    seen: set[str] = set()
    total = 0.0
    for p in qualifying:
        if p.leg_of is not None:
            if p.leg_of in seen:
                continue
            seen.add(p.leg_of)
        total += p.volume_bbl

    if positions and not qualifying:
        if all(p.is_basis for p in positions):
            return HedgeResult(HedgeState.BASIS_ONLY, 0.0, positions,
                               notes + ["only basis/differential positions; "
                                        "flat-price exposure is untouched"],
                               scanned)
        return HedgeResult(HedgeState.UNQUANTIFIABLE, None, positions,
                           notes + ["positions found but none resolved to "
                                    "barrels of oil"], scanned)
    if not positions:
        if _NO_HEDGE.search(text):
            return HedgeResult(HedgeState.EXPLICITLY_UNHEDGED, 0.0, [],
                               notes + ["filer states it holds no commodity "
                                        "derivatives"], scanned)
        if _HEDGE_WORD.search(text):
            return HedgeResult(HedgeState.UNQUANTIFIABLE, None, [],
                               notes + ["hedging mentioned but no quantified "
                                        "oil position found"], scanned)
        return HedgeResult(HedgeState.NO_DISCLOSURE, None, [], notes, scanned)

    oversize = [p for p in qualifying
                if p.volume_bbl is not None
                and (p.volume_bbl > MAX_POSITION_BBL
                     or (p.covered_days
                         and p.volume_bbl / p.covered_days > MAX_DAILY_BBL))]
    if oversize or total > MAX_DISCLOSED_BBL:
        notes.append(
            f"{len(oversize)} position(s) and/or a disclosed total of "
            f"{total:,.0f} bbl breach the magnitude envelope; reported as "
            f"extracted and flagged for review, NOT clipped")
        return HedgeResult(HedgeState.REVIEW_REQUIRED, total, positions,
                           notes, scanned)

    unresolved = [p for p in positions
                  if p.volume_bbl is None and not p.is_basis]
    if unresolved:
        notes.append(f"{len(unresolved)} position(s) could not be normalised "
                     f"and are excluded from the total, not guessed")
    return HedgeResult(HedgeState.QUANTIFIED, total, positions, notes, scanned)


# --------------------------------------------------------------------------
# one filing can restate the same book several times
# --------------------------------------------------------------------------

_AS_OF = re.compile(
    r"as\s+of\s+(" + "|".join(m[:3] for m in _MONTH_NAMES) +
    r")[a-z]*\.?\s+(\d{1,2})\s*,?\s*((?:19|20)\d{2})", re.I)
_FIRST_PERSON = re.compile(
    r"\b(our|we|us)\b|\bthe\s+(partnership|company|trust)['’]?s?\b",
    re.I)
#: A possessive naming someone other than the registrant, e.g. "EAC's
#: open commodity derivative contracts". Case-sensitive on purpose: an
#: entity name is capitalised, and "the company's" is not a third party.
_OTHER_ENTITY = re.compile(
    r"\b([A-Z][A-Za-z&.\-]{1,24}(?:\s+[A-Z][A-Za-z&.\-]{1,24}){0,3})"
    r"['’]s\s+(?:[a-z]+\s+){0,4}(?:derivative|hedg|swap|collar|"
    r"commodity\s+contract)")


#: Phrases that introduce a table. The text after the *last* one is the
#: attribution for the table that follows it.
_INTRO = re.compile(
    r"(the\s+)?(following|below|next)\s+tables?|tables?\s+below"
    r"|summariz\w+|set\s+forth\s+below", re.I)


def _attribution(caption: str) -> str:
    """The part of a caption that actually describes the table beneath it.

    A caption is assembled by walking backwards through preceding nodes, so it
    can reach past an earlier table and pick up that table's attribution. Only
    the text after the last table-introducing phrase belongs to this table --
    otherwise "our" from the paragraph above the *previous* table would claim
    the parent's hedge book as the registrant's own.
    """
    c = caption or ""
    hits = list(_INTRO.finditer(c))
    if hits:
        return c[hits[-1].start():]
    return c[-160:]


def _as_of(caption: str) -> date | None:
    m = _AS_OF.search(_attribution(caption))
    if not m:
        return None
    try:
        return date(int(m.group(3)), _MON[m.group(1).lower()[:3]],
                    int(m.group(2)))
    except (ValueError, KeyError):
        return None


def _is_own_book(caption: str) -> bool | None:
    """Whether a hedge table describes the registrant's own positions.

    A filing may print a separately named book beside its own: a parent's,
    an affiliate's, or a sub-consolidation of itself. Encore Acquisition
    Company's 10-K prints both "our" contracts and "EAC's" contracts, and EAC
    *is* the registrant -- the second table is a breakout, not a third party.
    Either way the first-person table is the registrant's whole book and the
    separately named one must not be added to it. `None` means the caption
    does not say, and a filing whose only tables are separately named keeps
    them, since there is nothing to prefer over them.
    """
    c = _attribution(caption)
    other = _OTHER_ENTITY.search(c)
    if other and not _FIRST_PERSON.search(c[max(0, other.start() - 60):other.end()]):
        return False
    if _FIRST_PERSON.search(c):
        return True
    return None


def _signature(ps: list[HedgePositionV2]) -> frozenset:
    return frozenset((p.instrument, p.raw_volume,
                      p.start.isoformat() if p.start else None) for p in ps)


def _dedupe_tables(by_table: dict[int, list[HedgePositionV2]],
                   captions: dict[int, str], report_end: date | None,
                   notes: list[str]) -> list[HedgePositionV2]:
    """Keep one table per distinct book; never sum restatements of one book.

    Tables whose position sets overlap heavily are treated as restatements of
    the same disclosure. The survivor is chosen by: the registrant's own book
    over another entity's, an as-of date matching the reporting period end over
    a later update, then document order.
    """
    # Hard scope filter first. When the filing prints the registrant's own
    # book as of the reporting period end, no other entity's book and no later
    # as-of update contributes a single barrel.
    scoped = {i: p for i, p in by_table.items()
              if _is_own_book(captions.get(i, "")) is not False
              and (_as_of(captions.get(i, "")) is None or report_end is None
                   or _as_of(captions.get(i, "")) == report_end)}
    if scoped and len(scoped) < len(by_table):
        excluded = sorted(set(by_table) - set(scoped))
        notes.append(
            f"tables {excluded} carry a separately named book or a different "
            f"as-of date; excluded in favour of the registrant's own")
        by_table = scoped

    groups: list[list[int]] = []
    sigs: dict[int, frozenset] = {i: _signature(p) for i, p in by_table.items()}
    for i in sorted(by_table):
        placed = False
        for g in groups:
            a, b = sigs[i], sigs[g[0]]
            if not a or not b:
                continue
            inter = len(a & b)
            if inter and inter / min(len(a), len(b)) >= 0.5:
                g.append(i)
                placed = True
                break
        if not placed:
            groups.append([i])

    kept: list[HedgePositionV2] = []
    for g in groups:
        if len(g) == 1:
            kept.extend(by_table[g[0]])
            continue

        def rank(i: int):
            own = _is_own_book(captions.get(i, ""))
            asof = _as_of(captions.get(i, ""))
            return (
                0 if own is True else (1 if own is None else 2),
                0 if (report_end and asof == report_end) else
                (1 if asof is None else 2),
                i,
            )

        best = min(g, key=rank)
        dropped = [i for i in g if i != best]
        notes.append(
            f"tables {dropped} restate the same hedge book as table {best} "
            f"(different entity or as-of date); kept table {best} and did not "
            f"sum the restatements")
        kept.extend(by_table[best])
    return kept


def _flat_text(ts: list[Table], body: str) -> str:
    try:
        from lxml import html as lxml_html
        return " ".join(lxml_html.fromstring(body).text_content().split())
    except Exception:
        return re.sub(r"<[^>]+>", " ", body)
