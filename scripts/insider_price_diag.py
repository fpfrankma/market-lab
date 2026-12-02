"""Study A (insider) -- why did 38.9% of qualifying events find no entry-day price?

The coverage gate failed on one check. Before that is reported as a genuine
coverage limit it has to be separated from a measurement defect, which is the
Stage 2 lesson: that gate fired correctly and the *interpretation* attached to
it was wrong because the underlying measurement was broken.

The gate threshold is not touched here. This only asks what the 38.9% are.

No forward return is computed.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marketlab import db  # noqa: E402
from marketlab.config import Config  # noqa: E402
from scripts.insider_coverage_gate import (DEV_END, DEV_START, EVENTS_SQL,  # noqa: E402
                                           query_params)

SHAR = ROOT / "data/vendor/sharadar"


def main() -> int:
    cfg = Config.load()
    with db.connect(cfg) as conn, conn.cursor() as cur:
        cur.execute(EVENTS_SQL, query_params())
        events = cur.fetchall()

    ev_tickers = {e[1] for e in events if e[1]}
    print(f"events {len(events):,} | distinct tickers {len(ev_tickers):,}")

    # 1. Is the ticker in the security master at all, and is it delisted?
    master: dict[str, dict] = {}
    with (SHAR / "tickers.csv").open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("table") != "SEP":
                continue
            master[row["ticker"]] = row
    in_master = ev_tickers & set(master)
    print(f"  in the SEP master        {len(in_master):,} "
          f"({len(in_master)/len(ev_tickers):.1%})")
    print(f"  NOT in the SEP master    {len(ev_tickers - set(master)):,}")

    delisted = sum(1 for t in in_master
                   if (master[t].get("isdelisted") or "").upper() == "Y")
    print(f"  of those, delisted       {delisted:,} "
          f"-- present, which is what avoids survivorship bias")

    # 2. Of the tickers in the master, do they have price rows in our window?
    need = in_master
    lo, hi = DEV_START.isoformat(), (DEV_END + timedelta(days=20)).isoformat()
    have: dict[str, int] = Counter()
    with (SHAR / "stocks.csv").open(newline="", encoding="utf-8") as fh:
        rd = csv.reader(fh)
        hdr = next(rd)
        ti, di = hdr.index("ticker"), hdr.index("date")
        for row in rd:
            t = row[ti]
            if t in need and lo <= row[di] <= hi:
                have[t] += 1
    print(f"  with >=1 SEP row in window {len(have):,} of {len(need):,}")

    missing = sorted(ev_tickers - set(have))
    print(f"\n  tickers with no usable price: {len(missing):,}")
    print("  a sample:", missing[:25])

    # 3. Category of the ones that are in the master but have no price rows.
    cats = Counter(master[t].get("category", "?") for t in missing
                   if t in master)
    print("\n  category of missing-but-in-master:")
    for k, v in cats.most_common(8):
        print(f"    {v:>5,}  {k}")
    exch = Counter(master[t].get("exchange", "?") for t in missing
                   if t in master)
    print("  exchange of missing-but-in-master:")
    for k, v in exch.most_common(8):
        print(f"    {v:>5,}  {k}")

    # 4. How much of the event count, not the ticker count, is affected?
    lost = sum(1 for e in events if e[1] not in have)
    print(f"\n  events on an unpriceable ticker: {lost:,} of {len(events):,} "
          f"({lost/len(events):.1%})")

    out = ROOT / "data/derived/insider_price_diag.json"
    out.write_text(json.dumps({
        "events": len(events), "distinct_tickers": len(ev_tickers),
        "in_sep_master": len(in_master),
        "not_in_sep_master": len(ev_tickers - set(master)),
        "delisted_in_master": delisted,
        "with_sep_rows_in_window": len(have),
        "events_on_unpriceable_ticker": lost,
        "missing_sample": missing[:60],
        "missing_by_category": dict(cats.most_common()),
        "missing_by_exchange": dict(exch.most_common()),
        "returns_computed": False,
    }, indent=1), encoding="utf-8")
    print(f"\n-> {out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
