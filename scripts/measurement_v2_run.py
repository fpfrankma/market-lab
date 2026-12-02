"""Run the V2 parser over gold-sample documents and report, or score.

`--group dev` is for development. `--group score` reads held-out documents and
must only be run once the parser is frozen.

No returns, prices or market data are loaded.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marketlab.measurement.hedges import extract_hedges  # noqa: E402
from marketlab.measurement.production import extract_production  # noqa: E402
from marketlab.measurement.tables import read_tables  # noqa: E402

DERIVED = ROOT / "data/derived"


def _d(s: str) -> date:
    return date(*(int(x) for x in s.split("-")))


def run_one(doc: dict) -> dict:
    body = (ROOT / doc["path"]).read_text(encoding="utf-8", errors="replace")
    ts = read_tables(body)
    rd = _d(doc["report_date"])
    p = extract_production(body, rd, ts)
    h = extract_hedges(body, rd, ts)
    return {
        "accession": doc["accession"], "ticker": doc["ticker"],
        "form": doc["form"], "report_date": doc["report_date"],
        "prod_state": p.state.value, "prod_bbl": p.barrels,
        "prod_months": p.period.months if p.period else None,
        "prod_end": p.period.end.isoformat() if p.period and p.period.end else None,
        "prod_source": p.chosen.quantity.source if p.chosen else None,
        "prod_row": p.chosen.row_label if p.chosen else None,
        "prod_formula": (p.chosen.quantity.normalization_formula
                         if p.chosen else None),
        "prod_notes": p.notes, "refused": sorted(p.refused_concepts)[:6],
        "hedge_state": h.state.value, "hedge_bbl": h.qualifying_bbl,
        "hedge_tables": h.tables_scanned,
        "hedge_positions": len(h.positions),
        "hedge_qualifying": sum(1 for x in h.positions if x.qualifying),
        "hedge_notes": h.notes[:4],
        "v1_prod": doc["v1_oil_prod_bbl"], "v1_hedge": doc["v1_hedged_bbl"],
        "v1_state": doc["v1_state"],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", choices=["dev", "score", "all"], default="dev")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--count", type=int, default=1000)
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    sample = json.loads(
        (DERIVED / "measurement_v2_gold_sample.json").read_text(encoding="utf-8"))
    docs = sample["documents"]
    if args.group != "all":
        split = json.loads(
            (DERIVED / "measurement_v2_split.json").read_text(encoding="utf-8"))
        keep = set(split[args.group])
        docs = [d for d in docs if d["accession"] in keep]
    docs = docs[args.start:args.start + args.count]

    rows = []
    for i, d in enumerate(docs):
        r = run_one(d)
        rows.append(r)
        if args.brief:
            pb = "-" if r["prod_bbl"] is None else f"{r['prod_bbl']:,.0f}"
            hb = "-" if r["hedge_bbl"] is None else f"{r['hedge_bbl']:,.0f}"
            v1 = "-" if r["v1_prod"] is None else f"{r['v1_prod']:,.0f}"
            print(f"[{i + args.start:2d}] {r['ticker']:<6s} {r['form']:<5s} "
                  f"{r['report_date']} P={r['prod_state'][:5]:<5s} "
                  f"{pb:>15s}/{str(r['prod_months']):>2s}mo  "
                  f"H={r['hedge_state'][:5]:<5s} {hb:>14s}   v1P={v1:>15s}")
    if args.out:
        Path(args.out).write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
