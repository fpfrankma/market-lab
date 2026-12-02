"""MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V3 -- failure-class census on DEV2.

Counts how often each of V2's held-out failure classes appears in DEV2, and
runs the frozen V2 parser over DEV2 for a baseline. This is what the
architecture decision is made on: which classes are common enough to be worth
engineering for, and which of them a deterministic parser can plausibly reach.

**DEV2 only. SCORE2 is not opened by this script and must not be.**
The signatures below are structural probes -- does this filing contain a row
label shaped like a whole position? -- not adjudications. No truth value is
recorded here.

No returns, prices-as-signal or market behaviour are used.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DERIVED = ROOT / "data/derived"

from marketlab.measurement.hedges import extract_hedges  # noqa: E402
from marketlab.measurement.production import extract_production  # noqa: E402
from marketlab.measurement.tables import read_tables  # noqa: E402
from marketlab.measurement.units import parse_unit  # noqa: E402

_INSTR = re.compile(
    r"\b(swaps?|collars?|puts?|calls?|floors?|ceilings?|caps?|three[-\s]way"
    r"|costless)\b", re.I)
_VOL_IN_TEXT = re.compile(
    r"[0-9][0-9,]*(?:\.[0-9]+)?\s*(MMBbls?|MBbls?|Bbls?)\b", re.I)
_PER_DAY = re.compile(r"/\s*d\b|per\s+day|\bdaily\b|\bbopd\b", re.I)
_DUAL_UNIT = re.compile(r"(Bbls?|barrels?)\s*/\s*(MMBtu|Mcf)|"
                        r"(MMBtu|Mcf|BBtu)\s*[,/]\s*(Bbls?|MBbls?)", re.I)
_OTHER_ENTITY = re.compile(
    r"\b(third[-\s]part|trust\s+unit|non[-\s]?controlling|parent|affiliate)",
    re.I)
_SUBSEQUENT = re.compile(
    r"(after|subsequent\s+to|since)\s+[A-Z][a-z]+\s+\d{1,2},?\s*\d{4}"
    r"|entered\s+into\s+(the\s+)?following", re.I)
_AS_OF = re.compile(r"as\s+of\s+([A-Z][a-z]+\s+\d{1,2},?\s*\d{4})")
_PROSE_VOL = re.compile(
    r"(MBbls?|MMBbls?|Bbls?)\s+per\s+day|per\s+day[^.]{0,40}(MBbls?|Bbls?)",
    re.I)


def _d(s: str) -> date:
    return date(*(int(x) for x in s.split("-")))


def classify(body: str, tables) -> dict:
    """Structural signatures of V2's six held-out failure classes."""
    sig = Counter()
    as_of_dates = set()

    for t in tables:
        blob = t.caption[-220:] + " " + t.header_text()
        headers = [t.column_header(c) for c in range(t.n_cols)]
        labels = [t.row_label(r) for r in range(t.n_header_rows, t.n_rows)]
        deriv = bool(_INSTR.search(blob + " " + " ".join(labels)))

        # C1 -- an entire position written inside one cell
        for lab in labels:
            if _INSTR.search(lab) and _VOL_IN_TEXT.search(lab):
                sig["C1_position_in_row_label"] += 1
                break

        if not deriv:
            continue

        for m in _AS_OF.finditer(t.caption):
            as_of_dates.add(m.group(1))

        # C2 -- transposed: the volume is a row label, periods are columns
        if any(re.search(r"\bvolume", l, re.I) and _VOL_IN_TEXT.search(l + " Bbl")
               for l in labels) or any(
                   re.match(r"\s*volume", l, re.I) for l in labels):
            if any(re.search(r"quarter|20\d\d", h, re.I) for h in headers):
                sig["C2_transposed_schedule"] += 1

        # C3 -- one quantity column serving two commodities, or a bare
        # "Volume" column whose unit lives somewhere else
        if any(_DUAL_UNIT.search(h) for h in headers):
            sig["C3_dual_unit_column"] += 1
        elif any(re.fullmatch(r"\s*(total\s+)?volumes?\s*", h, re.I)
                 for h in headers):
            sig["C3_unit_not_in_column_header"] += 1

        # C4 -- scope and as-of confusion
        if _OTHER_ENTITY.search(blob):
            sig["C4_third_party_or_affiliate_scope"] += 1
        if _SUBSEQUENT.search(" ".join(labels)):
            sig["C4_subsequent_block_inside_table"] += 1

        # C5 -- structural hazards
        if t.n_header_rows >= 4:
            sig["C5_deep_header_stack"] += 1
        if any(t.section_label(r) for r in range(t.n_header_rows, t.n_rows)):
            sig["C5_section_rows"] += 1
        if any(re.match(r"\s*total\b", l, re.I) for l in labels):
            sig["C5_subtotal_rows"] += 1
        if any((c := t.cell(r, k)) is not None and not c.spanned
               and c.number is not None and c.number < 0
               for r in range(t.n_header_rows, t.n_rows)
               for k in range(t.n_cols)):
            sig["C5_negative_volumes"] += 1
        if any(_PER_DAY.search(h) for h in headers):
            sig["C5_daily_rate_columns"] += 1

    if len(as_of_dates) > 1:
        sig["C4_multiple_as_of_dates"] += 1

    flat = " ".join(re.sub(r"<[^>]+>", " ", body).split())
    if _PROSE_VOL.search(flat):
        sig["C6_prose_volume_sentence"] += 1
    return dict(sig)


def main() -> int:
    split = json.loads((DERIVED / "measurement_v3_split.json")
                       .read_text(encoding="utf-8"))
    docs = split["dev2"]

    rows, census = [], Counter()
    for i, d in enumerate(docs):
        body = (ROOT / d["path"]).read_text(encoding="utf-8", errors="replace")
        ts = read_tables(body)
        rd = _d(d["report_date"])
        p = extract_production(body, rd, ts)
        h = extract_hedges(body, rd, ts)
        sig = classify(body, ts)
        for k in sig:
            census[k] += 1
        rows.append({
            "accession": d["accession"], "ticker": d["ticker"],
            "form": d["form"], "report_date": d["report_date"],
            "era_band": d["era_band"], "html_complexity": d["html_complexity"],
            "coarse_hedge": d["coarse_hedge"],
            "v2_prod_state": p.state.value, "v2_prod_bbl": p.barrels,
            "v2_hedge_state": h.state.value, "v2_hedge_bbl": h.qualifying_bbl,
            "signatures": sig,
        })
        print(f"[{i:2d}] {d['ticker']:<7s} {d['form']:<5s} {d['report_date']} "
              f"P={p.state.value[:5]:<5s} H={h.state.value[:5]:<5s} "
              f"{','.join(sorted(sig))[:76]}")

    out = {
        "project": "MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V3",
        "scope": "DEV2 only",
        "score2_opened": False,
        "returns_used": False,
        "n_documents": len(rows),
        "parser": "V2 frozen, adf2bce9e5200be82c5cff2d5dc66a4b14f68dd2af321bba533c00e6e70b949a",
        "baseline_production_states": dict(
            Counter(r["v2_prod_state"] for r in rows)),
        "baseline_hedge_states": dict(
            Counter(r["v2_hedge_state"] for r in rows)),
        "failure_class_census_documents_affected": dict(census.most_common()),
        "rows": rows,
    }
    p = DERIVED / "measurement_v3_dev2_taxonomy.json"
    p.write_text(json.dumps(out, indent=1), encoding="utf-8")

    print("\n=== V2 frozen parser on DEV2, baseline ===")
    print(" production:", out["baseline_production_states"])
    print(" hedge     :", out["baseline_hedge_states"])
    print("\n=== failure-class census (documents affected, of 50) ===")
    for k, v in census.most_common():
        print(f"  {k:<42s} {v:>3d}  ({100*v/len(rows):.0f} %)")
    print(f"\n-> {p.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
