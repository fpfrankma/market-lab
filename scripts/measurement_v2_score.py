"""Score the V2 parser against the hand-adjudicated gold standard.

The gates were frozen in `docs/MEASUREMENT_V2_CHARTER.md` before any scoring,
and the parser was frozen (hash in `measurement_v2_parser_freeze.json`) before
the held-out documents were read. Production and hedge are scored
independently and **no hedge ratio is computed**: a huge P with a tiny H gives
a perfectly in-range ratio, which is how v1's gates passed a broken dataset.

No returns, prices or market data are loaded.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marketlab.measurement.hedges import extract_hedges  # noqa: E402
from marketlab.measurement.production import extract_production  # noqa: E402
from marketlab.measurement.tables import read_tables  # noqa: E402

DERIVED = ROOT / "data/derived"

# ---- frozen gates -------------------------------------------------------
GATES = {
    "production": dict(state=0.95, median_ape=0.05, p90_ape=0.20,
                       catastrophic=0.01),
    "hedge": dict(state=0.95, median_ape=0.10, p90_ape=0.25,
                  catastrophic=0.01),
}
#: Multipliers a measurement error tends to land on.
POWERS = [10, 100, 365, 366, 1_000, 10_000, 1_000_000, 365_000, 6]


def _d(s: str) -> date:
    return date(*(int(x) for x in s.split("-")))


def _ape(got: float, truth: float) -> float:
    return abs(got - truth) / abs(truth) if truth else float("inf")


def _power_signature(ratio: float) -> str | None:
    for p in POWERS:
        for cand, label in ((p, f"x{p}"), (1 / p, f"/{p}")):
            if abs(ratio - cand) / cand < 0.02:
                return label
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", choices=["dev", "score", "all"], default="score")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    sample = json.loads(
        (DERIVED / "measurement_v2_gold_sample.json").read_text(encoding="utf-8"))
    truth = json.loads(
        (DERIVED / "measurement_v2_gold_truth.json").read_text(encoding="utf-8"))["records"]
    split = json.loads(
        (DERIVED / "measurement_v2_split.json").read_text(encoding="utf-8"))

    keep = (set(split["dev"]) | set(split["score"]) if args.group == "all"
            else set(split[args.group]))
    docs = [d for d in sample["documents"]
            if d["accession"] in keep and d["accession"] in truth]

    rows = []
    for d in docs:
        acc = d["accession"]
        t = truth[acc]
        body = (ROOT / d["path"]).read_text(encoding="utf-8", errors="replace")
        ts = read_tables(body)
        rd = _d(d["report_date"])
        p = extract_production(body, rd, ts)
        h = extract_hedges(body, rd, ts)

        rows.append({
            "accession": acc, "ticker": d["ticker"], "form": d["form"],
            "report_date": d["report_date"],
            "p_truth_state": t.get("production_state"),
            "p_truth": t.get("production_bbl"),
            "p_truth_months": t.get("production_period_months"),
            "p_got_state": p.state.value, "p_got": p.barrels,
            "p_got_months": p.period.months if p.period else None,
            "h_truth_state": t.get("hedge_state"),
            "h_truth": t.get("hedge_bbl"),
            "h_got_state": h.state.value, "h_got": h.qualifying_bbl,
            "v1_p": d["v1_oil_prod_bbl"], "v1_h": d["v1_hedged_bbl"],
            "ambiguity": t.get("ambiguity"),
        })

    report = {"group": args.group, "n_documents": len(rows), "gates": GATES,
              "returns_used": False}

    for kind, tp, gp, ts_, gs, v1k in (
            ("production", "p_truth", "p_got", "p_truth_state", "p_got_state", "v1_p"),
            ("hedge", "h_truth", "h_got", "h_truth_state", "h_got_state", "v1_h")):
        scored = [r for r in rows if r[ts_] is not None]

        # -- state classification. QUANTIFIED vs everything else, since that
        # is the distinction that decides whether an observation enters a
        # study at all. REVIEW_REQUIRED is not QUANTIFIED: it is the parser
        # declining to answer, which is a different outcome from answering.
        def q(x):
            return x == "QUANTIFIED"
        state_ok = sum(1 for r in scored if q(r[ts_]) == q(r[gs]))
        # A failure that refuses to produce a number is safe; one that
        # produces a number where the truth is unquantifiable is not.
        unsafe = [r for r in scored if not q(r[ts_]) and q(r[gs])]
        missed = [r for r in scored if q(r[ts_]) and not q(r[gs])]

        both = [r for r in scored if q(r[ts_]) and q(r[gs])
                and r[tp] and r[gp]]
        apes = sorted(_ape(r[gp], r[tp]) for r in both)
        cats = [r for r in both
                if not (0.5 <= r[gp] / r[tp] <= 2.0)]
        tens = []
        for r in both:
            ratio = r[gp] / r[tp]
            if ratio >= 10 or ratio <= 0.1:
                tens.append({"accession": r["accession"], "ticker": r["ticker"],
                             "ratio": round(ratio, 4),
                             "signature": _power_signature(ratio),
                             "truth": r[tp], "got": r[gp],
                             "ambiguity": r["ambiguity"]})

        # v1 on the same documents, for comparison only.
        v1 = [r for r in both if r[v1k]]
        v1_apes = sorted(_ape(r[v1k], r[tp]) for r in v1)
        v1_cats = sum(1 for r in v1 if not (0.5 <= r[v1k] / r[tp] <= 2.0))

        g = GATES[kind]
        res = {
            "n_with_truth": len(scored),
            "state_accuracy": round(state_ok / len(scored), 4) if scored else None,
            "state_gate": g["state"],
            "state_pass": bool(scored) and state_ok / len(scored) >= g["state"],
            "refused_but_true": len(missed),
            "answered_but_unquantifiable": len(unsafe),
            "n_quantitative": len(both),
            "median_ape": round(statistics.median(apes), 4) if apes else None,
            "median_gate": g["median_ape"],
            "median_pass": bool(apes) and statistics.median(apes) <= g["median_ape"],
            "p90_ape": round(apes[max(0, int(0.9 * len(apes)) - 1)], 4) if apes else None,
            "p90_gate": g["p90_ape"],
            "p90_pass": bool(apes) and apes[max(0, int(0.9 * len(apes)) - 1)] <= g["p90_ape"],
            "catastrophic": len(cats),
            "catastrophic_rate": round(len(cats) / len(both), 4) if both else None,
            "catastrophic_gate": g["catastrophic"],
            "catastrophic_pass": bool(both) and len(cats) / len(both) < g["catastrophic"],
            "order_of_magnitude_errors": tens,
            "exact_or_near": sum(1 for a in apes if a <= 0.005),
            "v1_n": len(v1),
            "v1_median_ape": round(statistics.median(v1_apes), 4) if v1_apes else None,
            "v1_catastrophic": v1_cats,
            "worst": sorted(
                ({"ticker": r["ticker"], "accession": r["accession"],
                  "truth": r[tp], "got": r[gp],
                  "ape": round(_ape(r[gp], r[tp]), 4),
                  "ambiguity": r["ambiguity"]} for r in both),
                key=lambda x: -x["ape"])[:8],
            "refused_detail": [
                {"ticker": r["ticker"], "accession": r["accession"],
                 "truth_state": r[ts_], "got_state": r[gs], "truth": r[tp],
                 "ambiguity": r["ambiguity"]}
                for r in missed + unsafe][:20],
        }
        res["all_gates_pass"] = all(
            res[k] for k in ("state_pass", "median_pass", "p90_pass",
                             "catastrophic_pass"))
        report[kind] = res

    report["rows"] = rows
    out = DERIVED / f"measurement_v2_score_{args.group}.json"
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")

    for kind in ("production", "hedge"):
        r = report[kind]
        print(f"\n=== {kind.upper()}  ({args.group}, {r['n_with_truth']} adjudicated) ===")
        print(f"  state accuracy       {r['state_accuracy']!s:>8}  "
              f"gate >= {r['state_gate']}   {'PASS' if r['state_pass'] else 'FAIL'}")
        print(f"    refused but true   {r['refused_but_true']:>8}   "
              f"(declined to answer where a figure exists)")
        print(f"    answered but not   {r['answered_but_unquantifiable']:>8}   "
              f"(produced a figure where none is disclosable)")
        print(f"  quantitative pairs   {r['n_quantitative']:>8}  "
              f"of which exact {r['exact_or_near']}")
        print(f"  median APE           {r['median_ape']!s:>8}  "
              f"gate <= {r['median_gate']}   {'PASS' if r['median_pass'] else 'FAIL'}")
        print(f"  p90 APE              {r['p90_ape']!s:>8}  "
              f"gate <= {r['p90_gate']}   {'PASS' if r['p90_pass'] else 'FAIL'}")
        print(f"  catastrophic (>2x)   {r['catastrophic']:>8}  "
              f"rate {r['catastrophic_rate']}  gate < {r['catastrophic_gate']}   "
              f"{'PASS' if r['catastrophic_pass'] else 'FAIL'}")
        print(f"  order-of-magnitude   {len(r['order_of_magnitude_errors']):>8}")
        for t in r["order_of_magnitude_errors"]:
            print(f"      {t['ticker']:<7s} ratio {t['ratio']:>12,.4f}  "
                  f"signature {t['signature']}")
        print(f"  v1 on the same docs: median APE {r['v1_median_ape']}, "
              f"{r['v1_catastrophic']} catastrophic of {r['v1_n']}")
        print(f"  ALL GATES: {'PASS' if r['all_gates_pass'] else 'FAIL'}")
    print(f"\n-> {out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
