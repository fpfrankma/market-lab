"""Oil-production extraction, v2.

Replaces `scripts.stage2_extract._production`, whose five compounding defects
(currency read as volume, a table-global unit, `max()` over every number,
period blindness, no dimensional check) produced 4.698 billion barrels of
annual Chesapeake oil from a $4,698 million sales total.

The rules here, in order:

* every observation resolves to *barrels of crude oil over a defined period*,
  or it is `UNQUANTIFIABLE` -- never guessed;
* overlapping periods are never summed;
* crude oil, liquids, NGL, BOE, gas and reserves are distinct concepts, and oil
  is never inferred from BOE with a guessed mix;
* an implausible magnitude raises `REVIEW_REQUIRED`; it is never clipped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from .tables import Table, read_tables
from .units import (COUNT_CONCEPT, Commodity, Dimension, OIL_COMPATIBLE,
                    Period, Quantity,
                    NOT_PRODUCTION, RESERVE_CONCEPT, TimeBasis, Unit,
                    VARIANCE_COLUMN, as_number,
                    classify_commodity, parse_period, parse_scale, parse_unit,
                    qualify_basis, scale_is_currency, to_barrels)

__all__ = ["ProductionState", "ProductionResult", "extract_production",
           "PLAUSIBLE_MIN_BBL", "PLAUSIBLE_MAX_BBL"]


class ProductionState(str, Enum):
    QUANTIFIED = "QUANTIFIED"
    #: Oil production is discussed but cannot be resolved to barrels -- BOE
    #: only, no unit, or no identifiable period.
    UNQUANTIFIABLE = "UNQUANTIFIABLE"
    NOT_DISCLOSED = "NOT_DISCLOSED"
    #: Quantified, but outside the magnitude envelope or internally
    #: contradictory. Held for a human; never silently clipped.
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


#: Magnitude envelope for an *annual* crude-oil volume from a US-listed filer.
#: The upper bound sits above any US independent's oil production and above the
#: US majors' liquids output, so breaching it means a measurement error rather
#: than a large company.
PLAUSIBLE_MIN_BBL = 1.0e2
PLAUSIBLE_MAX_BBL = 1.2e9

_PROD_WORD = re.compile(
    r"\bproduction\b|\bproduced\b|\bvolumes?\b|\bsales\s+volumes?\b"
    r"|\bnet\s+production\b|\bdaily\s+production\b|\boutput\b"
    # A schedule of daily rates need not use the word "production" at all.
    r"|\bper\s+day\b|\bbopd\b|\bboepd\b|\bbbls?\s*/\s*d\b"
    r"|\brefined\b|\bthroughput\b", re.I)
#: A volume the filer *sold*, which is not what it produced: the two
#: differ by inventory and shrinkage, and at a segment level by a great
#: deal more. "Net Synthetic Crude Sales" is a sales figure for one
#: oil-sands business, not Marathon Oil's production.
_SALES_VOLUME = re.compile(r"\bsales\b|\bsold\b|\bdeliveries\b", re.I)
#: A derivative schedule discloses hedged barrels, not produced ones.
#: Its rows say "volume" and carry barrel units, so without this guard
#: a hedge book presents itself as production -- and, being a multi-year
#: total, as a much larger one.
_HEDGE_LABEL = re.compile(
    r"\bhedg\w+|\bderivative|\bswaps?\b|\bcollars?\b|\bputs?\b|\bfloors?\b"
    r"|\bceilings?\b|\bcaps?\b|\bnotional\b|costless|three[-\s]way", re.I)
#: A section heading that puts every row beneath it on a per-day basis.
_DAILY_SECTION = re.compile(
    r"\bdaily\b|\bper\s+day\b|\baverage\s+daily\b|\(daily\)", re.I)
_PER_UNIT_STAT = re.compile(
    r"\bper\s+(boe|bbl|barrel|mcf|share|unit)\b|\bunit\s+costs?\b"
    r"|\bexpenses?\s+per\b|\baverage\s+(realized\s+)?price", re.I)


@dataclass
class ProductionObs:
    """One oil-volume observation with full provenance."""

    quantity: Quantity
    table_index: int
    row: int
    col: int
    row_label: str
    column_header: str
    concept: str            # "production" | "sales_volume"

    @property
    def period(self) -> Period | None:
        return self.quantity.period

    def to_dict(self) -> dict:
        q = self.quantity
        return {
            "raw_value": q.raw_value, "raw_unit": q.raw_unit,
            "table_scale": q.table_scale,
            "period_months": q.period.months if q.period else None,
            "period_end": q.period.end.isoformat()
            if q.period and q.period.end else None,
            "period_label": q.period.label if q.period else None,
            "commodity": q.commodity.value, "dimension": q.dimension.value,
            "time_basis": q.time_basis.value, "covered_days": q.covered_days,
            "normalized_value": q.normalized_value,
            "normalization_formula": q.normalization_formula,
            "source": f"table {self.table_index} r{self.row}c{self.col}",
            "row_label": self.row_label, "column_header": self.column_header,
            "concept": self.concept,
        }


@dataclass
class ProductionResult:
    state: ProductionState
    barrels: float | None = None
    period: Period | None = None
    chosen: ProductionObs | None = None
    candidates: list[ProductionObs] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    #: Concepts seen but refused, e.g. {"BOE", "LIQUIDS"}. Evidence that the
    #: filer discloses production without disclosing *oil* production.
    refused_concepts: set[str] = field(default_factory=set)

    def to_dict(self) -> dict:
        return {
            "state": self.state.value,
            "barrels": self.barrels,
            "period_months": self.period.months if self.period else None,
            "period_end": self.period.end.isoformat()
            if self.period and self.period.end else None,
            "chosen": self.chosen.to_dict() if self.chosen else None,
            "n_candidates": len(self.candidates),
            "candidates": [c.to_dict() for c in self.candidates[:40]],
            "notes": self.notes,
            "refused_concepts": sorted(self.refused_concepts),
        }


# --------------------------------------------------------------------------

def _commodity_from_unit(label: str, section: str) -> Commodity:
    """Concept for a row that carries a unit and no commodity word.

    Only valid inside a production section, and only for a barrel unit: in a
    table whose sibling rows are `Mcf/d` and `BOE/d`, `Bbls/d` is the oil row.
    Recorded as CRUDE_OIL but listed in the ambiguity census -- a filer that
    means oil-plus-NGL by "Bbls" would be indistinguishable here.
    """
    if not _PROD_WORD.search(section):
        return Commodity.UNKNOWN
    u = parse_unit(label)
    if u is None or u.dimension is not Dimension.VOLUME:
        return Commodity.UNKNOWN
    if u.commodity in (Commodity.GAS, Commodity.BOE):
        return u.commodity
    if re.search(r"\bbbls?\b|\bbopd\b|\bbarrels?\b", label, re.I):
        return Commodity.CRUDE_OIL
    return Commodity.UNKNOWN


def _deepest_header_unit(t: Table, c: int) -> tuple[Unit | None, str]:
    """Type a column from its most specific header cell, not its whole path.

    A header spanning several columns ("NYMEX Contract Prices Per Bbl") sits
    above both the volume and the price columns beneath it. Reading the joined
    path would make the volume column a price (defect H7), so the deepest
    header row that resolves a unit wins and the walk upward is the fallback.
    """
    hdr = t.column_header(c)
    for r in range(t.n_header_rows - 1, -1, -1):
        cell = t.cell(r, c)
        if cell is None or not cell.text:
            continue
        u = parse_unit(cell.text)
        if u is not None:
            return qualify_basis(u, hdr), cell.text
    return qualify_basis(parse_unit(hdr), hdr), hdr


def _row_unit(t: Table, r: int, c: int, section: str | None = None,
              concept_section: str | None = None
              ) -> tuple[Unit | None, str]:
    """Resolve the unit governing one cell.

    Precedence is row label, then the column's deepest header, then the
    section row above, then the caption. The v1 extractor used a single
    table-global token for every cell (defect P2), which is how `mmbbl` came
    to be applied to a dollar figure.
    """
    lbl = t.row_label(r)
    u = parse_unit(lbl)
    if u is not None:
        return u, lbl
    u, src = _deepest_header_unit(t, c)
    if u is not None:
        return u, src
    for src in (section, concept_section):
        if not src:
            continue
        u = parse_unit(src)
        if u is not None:
            return u, src
    cap = t.caption
    u = parse_unit(cap)
    if u is not None:
        return u, cap
    return None, ""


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
        if (unit is not None and unit.dimension is Dimension.VOLUME
                and scale_is_currency(header_path)):
            return None          # "$ in thousands" governs the money columns
        return s
    if (unit is not None and unit.dimension is Dimension.VOLUME
            and scale_is_currency(caption)):
        return None
    if unit_source and unit_source == caption:
        return caption_scale
    if not unit_source:
        return caption_scale
    return None


def _dollar_adjacent(t: Table, r: int, c: int) -> bool:
    """True when a currency sign sits in the cell immediately to the left.

    Filings put the `$` in its own narrow column. It is the clearest available
    marker that the neighbouring number is money, not barrels.
    """
    for back in (1, 2):
        cell = t.cell(r, c - back)
        if cell is not None and cell.text.strip() in {"$", "US$"}:
            return True
    return False


def _collect(t: Table, fiscal_end: date | None,
             refused: set[str]) -> list[ProductionObs]:
    obs: list[ProductionObs] = []
    tbl_text = t.text()
    if not _PROD_WORD.search(tbl_text) and not _PROD_WORD.search(t.caption):
        return obs
    # No table-level per-unit guard. A caption reading "In thousands, except
    # per share and unit data" says nothing about the production rows beneath
    # it, and rejecting the table on it discarded Denbury's company-wide
    # volumes while leaving a tertiary-segment subtotal as the only candidate.
    # The row-and-section guard below is where this belongs.

    caption_scale = t.scale()
    section: Period | None = None
    section_text: str | None = None
    concept_section: str | None = None
    section_is_reserves = bool(RESERVE_CONCEPT.search(t.caption[-160:]))
    # A commodity named once in the stub column's header governs the table.
    stub_commodity = classify_commodity(t.column_header(0))
    if RESERVE_CONCEPT.search(t.column_header(0)):
        stub_commodity = Commodity.UNKNOWN

    for r in range(t.n_header_rows, t.n_rows):
        sec = t.section_label(r)
        if sec is not None:
            section_text = sec
            section_is_reserves = bool(RESERVE_CONCEPT.search(sec))
            if classify_commodity(sec) is not Commodity.UNKNOWN:
                concept_section = sec
            section = parse_period(sec, fiscal_end) or section
            continue
        lbl = t.row_label(r)
        if not lbl and stub_commodity not in OIL_COMPATIBLE:
            continue

        # The section above governs. "Proved Reserves:" disqualifies every row
        # beneath it however the rows themselves are labelled, and
        # "Unit Sales Price" turns `Oil (per Bbl)` into a price, not a volume.
        scope = f"{concept_section or ''} {section_text or ''} {lbl}"
        # Only the table's own structural text may disqualify it. The
        # caption is up to 400 characters of whatever preceded the table, and
        # in an MD&A that reliably mentions both derivatives and reserves --
        # using it here rejected most real production tables.
        if _HEDGE_LABEL.search(scope):
            refused.add("HEDGE_SCHEDULE")
            continue
        if NOT_PRODUCTION.search(scope):
            refused.add("NOT_PRODUCTION")
            continue
        if COUNT_CONCEPT.search(scope):
            refused.add("NOT_A_VOLUME")
            continue
        if RESERVE_CONCEPT.search(scope):
            # One reserve row marks the section: the unlabelled "Total"
            # beneath "Developed" and "Undeveloped" is a reserve total.
            section_is_reserves = True
        elif _PROD_WORD.search(lbl):
            # A row that says "production" outright speaks for itself and
            # clears the mark -- a reserve line above it in the same block
            # does not make it a reserve.
            section_is_reserves = False
        if section_is_reserves:
            refused.add("RESERVES")
            continue
        if _PER_UNIT_STAT.search(scope):
            continue

        commodity = classify_commodity(lbl)
        if commodity is Commodity.UNKNOWN and stub_commodity in OIL_COMPATIBLE:
            # Rows named for basins and regions under a "Crude oil" stub.
            commodity = stub_commodity
        if commodity is Commodity.UNKNOWN and concept_section:
            # "Crude oil production volumes (Mbbl)" over rows named for
            # basins and regions. The section states the concept; the rows
            # only subdivide it.
            commodity = classify_commodity(concept_section)
        if commodity is Commodity.UNKNOWN and section_text:
            # A row labelled only with a unit -- `Bbls/d` under
            # "Average daily production:" -- takes its concept from the unit
            # itself, since barrels measure liquids and Mcf measures gas.
            commodity = _commodity_from_unit(lbl, section_text)
        if commodity is Commodity.UNKNOWN:
            continue
        if commodity not in OIL_COMPATIBLE:
            refused.add(commodity.value)
            continue

        # Judged on the row's own label and the section naming the concept --
        # never the caption, which in an MD&A says "sales" on every page.
        concept = ("sales_volume"
                   if _SALES_VOLUME.search(f"{lbl} {concept_section or ''}")
                   else "production")

        for c in range(t.n_cols):
            cell = t.cell(r, c)
            if cell is None or cell.spanned:
                continue
            v = cell.number
            if v is None or v <= 0:
                continue
            hdr = t.column_header(c)
            if RESERVE_CONCEPT.search(hdr) or _PER_UNIT_STAT.search(hdr):
                continue
            if VARIANCE_COLUMN.search(hdr):
                continue          # a period-on-period change, not a quantity
            unit, unit_src = _row_unit(
                t, r, c, section_text, concept_section)

            # Dimensional gate. This is the single check that would have
            # stopped the Chesapeake failure on its own.
            if unit is not None and unit.dimension is not Dimension.VOLUME:
                refused.add(f"{unit.dimension.value}:{unit_src[:40]}")
                continue
            if _dollar_adjacent(t, r, c):
                refused.add("CURRENCY:$ column")
                continue

            period = t.column_period(c, fiscal_end) or section
            if period is None:
                period = parse_period(t.caption, fiscal_end)

            daily = (unit is not None and unit.time_basis is TimeBasis.PER_DAY)
            if not daily and _DAILY_SECTION.search(
                    f"{concept_section or ''} {section_text or ''}"):
                daily = True            # "Production (Daily):" over `Oil (Bbls)`
            covered = None
            if daily:
                covered = period.days if period else None
                if unit is not None and unit.time_basis is not TimeBasis.PER_DAY:
                    unit = Unit(unit.token, unit.dimension, unit.commodity,
                                unit.multiplier, TimeBasis.PER_DAY)

            scale = _scale_for(unit_src, unit, hdr, t.caption,
                               caption_scale)
            if (caption_scale is not None and scale is None
                    and unit is not None):
                refused.add(f"UNAPPLIED_CAPTION_SCALE:"
                            f"{caption_scale:g}")
            bbl, formula = to_barrels(v, unit, scale, covered)
            if bbl is None and unit is not None and unit.dimension is Dimension.VOLUME:
                refused.add(f"{unit.commodity.value}")
            if period is None and bbl is not None:
                bbl, formula = None, formula + " | no period resolved"

            obs.append(ProductionObs(
                quantity=Quantity(
                    raw_value=v, raw_unit=unit.token if unit else None,
                    table_scale=scale, period=period,
                    dimension=unit.dimension if unit else Dimension.UNKNOWN,
                    commodity=commodity,
                    time_basis=unit.time_basis if unit else TimeBasis.UNKNOWN,
                    normalized_value=bbl, normalization_formula=formula,
                    covered_days=covered,
                    source=f"table {t.index} r{r}c{c}",
                    label=lbl or "(unlabelled total row)"),
                table_index=t.index, row=r, col=c,
                row_label=lbl or "(unlabelled total row)",
                column_header=hdr, concept=concept))
    return obs


def _dedup(cands: list[ProductionObs], report_end: date | None,
           notes: list[str]) -> ProductionObs | None:
    """Choose one observation. **Overlapping periods are never summed.**

    Given Q1 = 2, Q2 YTD = 4, Q3 YTD = 6 and an annual 8 for the same fiscal
    year, the answer is 8 -- the most inclusive period -- not 20.
    """
    live = [c for c in cands if c.quantity.quantifiable and c.period]
    if not live:
        return None

    if report_end is not None:
        aligned = [c for c in live if c.period.end is not None
                   and abs((c.period.end - report_end).days) <= 45]
        if aligned:
            live = aligned
        else:
            notes.append("no observation aligns with the report date; using "
                         "the latest disclosed period end")
            latest = max((c.period.end for c in live if c.period.end),
                         default=None)
            if latest is not None:
                live = [c for c in live if c.period.end == latest]

    # Most inclusive period wins; shorter periods inside it are dropped, not
    # added. Ties break toward a production concept over a sales volume.
    best_months = max((c.period.months or 0) for c in live)
    live = [c for c in live if (c.period.months or 0) == best_months]
    prod = [c for c in live if c.concept == "production"]
    if prod:
        live = prod

    # Most inclusive *scope*. Several tables report oil for the same period at
    # different scopes -- a company total, a region, a single field. Volumes
    # are additive across segments, so the company-wide figure is the largest;
    # a subtotal is by construction a subset of it. This is a choice among
    # candidates that have already passed the dimension, concept and period
    # checks -- not v1's max() over every number in sight.
    vals = sorted({round(c.quantity.normalized_value, 3) for c in live})
    if len(vals) > 1:
        biggest = max(live, key=lambda c: c.quantity.normalized_value)
        notes.append(
            f"{len(vals)} scopes disclosed for this period "
            f"({vals[0]:,.0f} .. {vals[-1]:,.0f} bbl); took the most inclusive")
        if vals[-1] > 3 * vals[0] and len(vals) > 2:
            notes.append("wide spread across disclosed scopes; check whether "
                         "gross and net are being compared")
        live = [biggest]
    dropped = [c for c in cands
               if c.quantity.quantifiable and c.period
               and (c.period.months or 0) < best_months]
    if dropped:
        notes.append(
            f"period de-duplication: kept the {best_months}-month observation, "
            f"dropped {len(dropped)} shorter overlapping period(s) rather than "
            f"summing them")
    return live[0]


def extract_production(body: str, report_end: date | None = None,
                       tables: list[Table] | None = None) -> ProductionResult:
    """Extract oil production from a filing."""
    ts = tables if tables is not None else read_tables(body)
    refused: set[str] = set()
    cands: list[ProductionObs] = []
    for t in ts:
        cands.extend(_collect(t, report_end, refused))

    notes: list[str] = []
    chosen = _dedup(cands, report_end, notes)
    if chosen is None:
        if any(c.quantity.commodity in OIL_COMPATIBLE for c in cands):
            return ProductionResult(ProductionState.UNQUANTIFIABLE,
                                    candidates=cands, notes=notes,
                                    refused_concepts=refused)
        if refused:
            notes.append("oil-compatible production not separately disclosed; "
                         "refused concepts: " + ", ".join(sorted(refused)[:6]))
            return ProductionResult(ProductionState.UNQUANTIFIABLE,
                                    candidates=cands, notes=notes,
                                    refused_concepts=refused)
        return ProductionResult(ProductionState.NOT_DISCLOSED,
                                candidates=cands, notes=notes,
                                refused_concepts=refused)

    bbl = chosen.quantity.normalized_value
    period = chosen.period
    annualized = bbl * (12 / period.months) if period.months else bbl
    state = ProductionState.QUANTIFIED
    if not (PLAUSIBLE_MIN_BBL <= annualized <= PLAUSIBLE_MAX_BBL):
        state = ProductionState.REVIEW_REQUIRED
        notes.append(
            f"annualized {annualized:,.0f} bbl is outside the plausibility "
            f"envelope [{PLAUSIBLE_MIN_BBL:,.0f}, {PLAUSIBLE_MAX_BBL:,.0f}]; "
            f"flagged for review and NOT clipped")
    if any("conflicting values" in n for n in notes):
        state = ProductionState.REVIEW_REQUIRED
    if (chosen.concept == "sales_volume"
            and refused & {Commodity.LIQUIDS.value, Commodity.BOE.value}):
        state = ProductionState.REVIEW_REQUIRED
        notes.append(
            "the only oil-compatible figure is a sales sub-total, while the "
            "company-level production concept was refused as "
            + ", ".join(sorted(refused & {Commodity.LIQUIDS.value,
                                          Commodity.BOE.value}))
            + "; the filer may not disclose crude oil production separately")

    return ProductionResult(state, barrels=bbl, period=period, chosen=chosen,
                            candidates=cands, notes=notes,
                            refused_concepts=refused)
