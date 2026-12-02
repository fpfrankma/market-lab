"""Stage 2 coverage pilot: mechanically select the firm-periods to inspect.

Stratified over size x era x survival, so the pilot cannot be biased toward
firms with tidy tables or toward survivors. The sample is written to disk before
any filing is fetched.

Selection is for a FEASIBILITY measurement only: it asks whether the ingredients
of the exposure variable can be extracted, never what returns followed.
"""

from __future__ import annotations

import csv
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.studies.monthly import load_ticker_spans           # noqa: E402
from marketlab.studies.pit_industry import load_sic_history       # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"

SEED = 20260911
UPSTREAM_SIC = 1311
ERAS = {"early": 20080630, "middle": 20110630, "late": 20140630}
SURVIVAL_CUTOFF = 20150101      # last price date before this => gone by 2015
PER_CELL = 2                    # firms per (size x era x survival) cell
CIK_RE = re.compile(r"CIK=(\d{1,10})")


def main() -> int:
    spans, sic_now, exch, cat = load_ticker_spans(VENDOR / "tickers.csv")
    hist = load_sic_history(VENDOR / "actions.csv", sic_now, spans=spans)

    meta: dict[str, dict] = {}
    with (VENDOR / "tickers.csv").open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            p = row["permaticker"]
            if p in meta:
                continue
            m = CIK_RE.search(row.get("secfilings") or "")
            lpd = (row.get("lastpricedate") or "").replace("-", "")
            meta[p] = {"ticker": row["ticker"],
                       "cik": m.group(1).zfill(10) if m else None,
                       "last_price_date": int(lpd) if lpd.isdigit() else 0}

    # SIC 1311 at each era date, point in time
    era_universe = {e: {p for p in exch if hist.sic_at(p, d) == UPSTREAM_SIC}
                    for e, d in ERAS.items()}
    wanted = set().union(*era_universe.values())

    # market cap on the last day at or before each era date
    caps: dict[str, dict[str, float]] = {e: {} for e in ERAS}
    best: dict[tuple[str, str], int] = {}
    with (VENDOR / "daily.csv").open(encoding="utf-8-sig") as fh:
        fh.readline()
        for line in fh:
            p = line.split(",")
            if len(p) < 7 or not p[6]:
                continue
            d = p[1]
            if len(d) < 10:
                continue
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            for e, target in ERAS.items():
                if not (target - 200 <= ymd <= target):
                    continue
                perma = spans.resolve(p[0], ymd)
                if perma is None or perma not in wanted:
                    continue
                k = (e, perma)
                if k not in best or ymd > best[k]:
                    best[k] = ymd
                    caps[e][perma] = float(p[6]) * 1e6

    rng = random.Random(SEED)
    sample, chosen = [], set()
    cells = {}
    for era in ERAS:
        pool = [p for p in era_universe[era]
                if p in caps[era] and meta.get(p, {}).get("cik")]
        pool.sort(key=lambda p: -caps[era][p])
        n = len(pool)
        groups = {"large": pool[:max(n // 3, 1)], "small": pool[-max(n // 3, 1):]}
        for size, grp in groups.items():
            for surv in ("survivor", "disappeared"):
                cand = [p for p in grp
                        if (meta[p]["last_price_date"] < SURVIVAL_CUTOFF)
                        == (surv == "disappeared")]
                rng.shuffle(cand)
                picked = []
                for p in cand:
                    if p in chosen:
                        continue
                    chosen.add(p)
                    picked.append(p)
                    sample.append({"era": era, "size": size, "survival": surv,
                                   "permaticker": p, "ticker": meta[p]["ticker"],
                                   "cik": meta[p]["cik"],
                                   "marketcap_usd": round(caps[era][p]),
                                   "last_price_date": meta[p]["last_price_date"]})
                    if len(picked) == PER_CELL:
                        break
                cells[f"{era}/{size}/{surv}"] = {"pool": len(cand),
                                                 "picked": len(picked)}

    out = {"seed": SEED, "universe_sic": UPSTREAM_SIC,
           "era_dates": ERAS, "per_cell": PER_CELL,
           "survival_cutoff": SURVIVAL_CUTOFF,
           "universe_size_by_era": {e: len(v) for e, v in era_universe.items()},
           "cells": cells,
           "recorded_before_any_filing_was_fetched": True,
           "firms": sample}
    p = DERIVED / "stage2_pilot_sample.json"
    p.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("universe by era:", out["universe_size_by_era"])
    print("cells:", json.dumps(cells, indent=1))
    print(f"firms selected: {len(sample)} -> {p.name}")
    for s in sample:
        print(f"  {s['era']:<6} {s['size']:<5} {s['survival']:<12} {s['ticker']:<8} "
              f"cap={s['marketcap_usd']/1e6:8.1f}M last={s['last_price_date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
