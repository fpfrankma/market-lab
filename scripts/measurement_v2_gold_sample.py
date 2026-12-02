"""MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V2 -- select and freeze the gold sample.

Mechanical, stratified, written to disk before any hand labelling. Selection
uses only filing metadata and v1 extractor output. **No stock return or market
behaviour is used in selecting or adjudicating it.**

Strata required by the measurement charter (§3):
  large / small producers, 10-K / 10-Q, 2007-2014, quantified hedgers,
  explicitly unhedged firms, complex collar-and-swap tables, filings with table
  scale labels ("in thousands"), daily-rate production disclosures, annual-volume
  disclosures, known troublesome companies including Chesapeake, and several
  documents currently producing absurd output.
"""

from __future__ import annotations

import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DERIVED = ROOT / "data/derived"
EDGAR = ROOT / "data/vendor/edgar"

SEED = 20260911
TARGET = 72                    # within the 50-100 band the charter specifies
#: Annual oil output above this exceeds any US-listed independent E&P.
ABSURD_BBL = 1e8
TROUBLESOME = {"CHKAQ", "DNRCQ", "EAC1"}   # named in the diagnosis

SCALE_LABEL = re.compile(r"in\s+thousands|in\s+millions|\(000s?\)", re.I)
DAILY_RATE = re.compile(r"Bbls?\s*/\s*d|per\s+day|BOPD|Bbls?\s*per\s*[Dd]ay", re.I)


def main() -> int:
    ext = json.loads((DERIVED / "stage2_extraction.json").read_text(encoding="utf-8"))
    man = {j["accession"]: j for j in
           (json.loads(l) for l in (EDGAR / "manifest.jsonl").read_text(
               encoding="utf-8").splitlines() if l.strip())}
    rows = [r for r in ext["rows"] if r["accession"] in man]

    # cheap per-document features, read from the stored document itself
    feats = {}
    for r in rows:
        p = ROOT / man[r["accession"]]["path"]
        head = ""
        try:
            head = p.read_bytes()[:1_500_000].decode("utf-8", "replace")
        except OSError:
            pass
        feats[r["accession"]] = {
            "scale_label": bool(SCALE_LABEL.search(head)),
            "daily_rate": bool(DAILY_RATE.search(head)),
        }

    def tag(r):
        t = set()
        t.add(f"form:{r['form']}")
        t.add(f"era:{r['filing_date'][:4]}")
        if r["state"] == "QUANTIFIED_HEDGE":
            t.add("quantified_hedger")
        if r["state"] == "EXPLICITLY_UNHEDGED":
            t.add("explicitly_unhedged")
        if (r["oil_prod_bbl"] or 0) > ABSURD_BBL:
            t.add("absurd_production")
        if r["oil_hedge_tables"] >= 2:
            t.add("complex_hedge_tables")
        if r["ticker"] in TROUBLESOME:
            t.add("troublesome_named")
        f = feats.get(r["accession"], {})
        if f.get("scale_label"):
            t.add("table_scale_label")
        if f.get("daily_rate"):
            t.add("daily_rate_disclosure")
        else:
            t.add("annual_volume_disclosure")
        return t

    QUOTA = {
        "troublesome_named": 6, "absurd_production": 12,
        "quantified_hedger": 14, "explicitly_unhedged": 8,
        "complex_hedge_tables": 10, "table_scale_label": 8,
        "daily_rate_disclosure": 8, "annual_volume_disclosure": 6,
        "form:10-K": 10, "form:10-Q": 10,
    }
    rng = random.Random(SEED)
    pool = sorted(rows, key=lambda r: (r["permaticker"], r["accession"]))
    rng.shuffle(pool)

    chosen, by_acc, filled = [], {}, Counter()
    firm_count = Counter()
    for stratum, quota in QUOTA.items():
        for r in pool:
            if len(chosen) >= TARGET or filled[stratum] >= quota:
                break
            if r["accession"] in by_acc:
                continue
            if stratum not in tag(r):
                continue
            if firm_count[r["permaticker"]] >= 3:      # no firm dominates
                continue
            by_acc[r["accession"]] = r
            firm_count[r["permaticker"]] += 1
            filled[stratum] += 1
            chosen.append({
                "accession": r["accession"], "ticker": r["ticker"],
                "permaticker": r["permaticker"], "form": r["form"],
                "filing_date": r["filing_date"], "report_date": r["report_date"],
                "path": man[r["accession"]]["path"],
                "sha256": man[r["accession"]]["sha256"],
                "strata": sorted(tag(r)),
                "v1_oil_prod_bbl": r["oil_prod_bbl"],
                "v1_hedged_bbl": r["hedged_bbl"],
                "v1_state": r["state"],
                "truth_oil_production_bbl": None,
                "truth_oil_production_period": None,
                "truth_qualifying_hedge_bbl": None,
                "truth_notes": None,
                "adjudicated": False,
            })

    # Top-up pass: quotas guarantee stratum presence, this reaches the target
    # size. Same seeded order, same per-firm cap, no new criterion.
    for r in pool:
        if len(chosen) >= TARGET:
            break
        if r["accession"] in by_acc or firm_count[r["permaticker"]] >= 3:
            continue
        by_acc[r["accession"]] = r
        firm_count[r["permaticker"]] += 1
        chosen.append({
            "accession": r["accession"], "ticker": r["ticker"],
            "permaticker": r["permaticker"], "form": r["form"],
            "filing_date": r["filing_date"], "report_date": r["report_date"],
            "path": man[r["accession"]]["path"],
            "sha256": man[r["accession"]]["sha256"],
            "strata": sorted(tag(r)),
            "v1_oil_prod_bbl": r["oil_prod_bbl"],
            "v1_hedged_bbl": r["hedged_bbl"],
            "v1_state": r["state"],
            "truth_oil_production_bbl": None,
            "truth_oil_production_period": None,
            "truth_qualifying_hedge_bbl": None,
            "truth_notes": None,
            "adjudicated": False,
        })

    out = {
        "project": "MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V2",
        "seed": SEED, "target": TARGET, "selected": len(chosen),
        "selection_rule": ("seeded shuffle of the sorted (permaticker, accession) "
                           "pool, then quota fill per stratum, max 3 documents per "
                           "firm. Uses filing metadata and v1 extractor output "
                           "only. No return or market data of any kind."),
        "frozen_before_hand_labelling": True,
        "returns_used_in_selection": False,
        "stratum_counts": {k: sum(1 for c in chosen if k in c["strata"])
                           for k in QUOTA},
        "distinct_firms": len({c["permaticker"] for c in chosen}),
        "documents": chosen,
    }
    p = DERIVED / "measurement_v2_gold_sample.json"
    p.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "documents"}, indent=1))
    print(f"\nfrozen -> {p.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
