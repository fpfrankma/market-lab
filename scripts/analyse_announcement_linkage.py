"""Measure the join that approximates Compustat's (RDQ, FQTR) pair.

The published estimator's unit of record is a Compustat quarterly row carrying
BOTH the announcement date and the fiscal period end:

    RDQ  = comp.fundq.rdq       -- Report Date of Quarterly Earnings
    FQTR = comp.fundq.datadate  -- fiscal period end of that same row

We have those two facts in different tables, so they must be joined:

    FQTR  <- the fundamentals `reportperiod` (the actual fiscal period end,
             not a calendar-normalised date)
    RDQ   <- an Item 2.02 event, matched to the fundamentals record whose
             period it reports

This script measures the join before any rule is frozen. It reports how often a
candidate event exists in the window between the fiscal period end and the
periodic filing date, how many candidates there are, and what the timing looks
like. It computes no return of any kind.
"""

from __future__ import annotations

import bisect
import collections
import csv
import json
import logging
import sys
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.studies.monthly import load_ticker_spans        # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("linkage")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"
END_I = 20141231


def ymd(s: str) -> int:
    return int(s[0:4]) * 10000 + int(s[5:7]) * 100 + int(s[8:10]) if len(s) >= 10 else 0


def ordinal(v: int) -> int:
    return date(v // 10000, (v // 100) % 100, v % 100).toordinal()


def load_events(spans, end_i: int = END_I) -> dict[str, list[int]]:
    """permaticker -> sorted Item 2.02 dates (yyyymmdd)."""
    out: dict[str, list[int]] = collections.defaultdict(list)
    with (DERIVED / "events_item202_pre2015.csv").open(encoding="utf-8") as fh:
        for line in fh:
            t, _, d = line.strip().partition(",")
            if not d:
                continue
            v = ymd(d)
            if v > end_i:
                continue
            p = spans.resolve(t, v)
            if p:
                out[p].append(v)
    for v in out.values():
        v.sort()
    return out


def load_sf1(spans, end_i: int = END_I) -> list[tuple[str, int, int, str]]:
    """(permaticker, reportperiod, filing date, fiscalperiod) per fundamentals row."""
    rows = []
    with (DERIVED / "sf1_arq.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            rp, fd = ymd(r["reportperiod"]), ymd(r["date"])
            if not rp or not fd or rp > end_i:
                continue
            p = spans.resolve(r["ticker"], rp)
            if p:
                rows.append((p, rp, fd, r["fiscalperiod"]))
    rows.sort()
    return rows


def main() -> int:
    spans, _, _, _ = load_ticker_spans(VENDOR / "tickers.csv")
    events = load_events(spans)
    sf1 = load_sf1(spans)
    log.info("events: %d securities, %d dates; sf1 ARQ rows resolved: %d",
             len(events), sum(len(v) for v in events.values()), len(sf1))

    stats = collections.Counter()
    ncand = collections.Counter()
    filing_lag, ann_lag, ann_to_filing = [], [], []
    multi: list[dict] = []
    per_period_month = collections.Counter()

    # Events begin 2004-08-23, so a fiscal period ending before ~2004-07 can
    # never be matched. Restrict to periods the event history could cover.
    COVER_LO, COVER_HI = 20040701, 20140930
    for perma, rp, fd, fp in sf1:
        stats["sf1_rows_all"] += 1
        if not (COVER_LO <= rp <= COVER_HI):
            stats["outside_event_coverage"] += 1
            continue
        ev = events.get(perma)
        stats["sf1_rows"] += 1
        per_period_month[(rp // 100) % 100] += 1
        filing_lag.append(ordinal(fd) - ordinal(rp))
        if not ev:
            stats["no_events_for_security"] += 1
            continue
        lo = bisect.bisect_right(ev, rp)          # strictly after the period end
        hi = bisect.bisect_right(ev, fd)          # at or before the filing date
        cands = ev[lo:hi]
        ncand[min(len(cands), 4)] += 1
        if not cands:
            stats["no_candidate_in_window"] += 1
            if lo < len(ev):
                gap = ordinal(ev[lo]) - ordinal(fd)
                if gap <= 7:
                    stats["event_within_7d_after_filing"] += 1
                elif gap <= 30:
                    stats["event_8_to_30d_after_filing"] += 1
                else:
                    stats["next_event_more_than_30d_after_filing"] += 1
            else:
                stats["no_event_after_period_at_all"] += 1
            continue
        stats["matched"] += 1
        ann_lag.append(ordinal(cands[0]) - ordinal(rp))
        ann_to_filing.append(ordinal(fd) - ordinal(cands[0]))
        if len(cands) > 1:
            stats["multi_candidate"] += 1
            multi.append({"permaticker": perma, "reportperiod": rp,
                          "filing_date": fd, "fiscalperiod": fp,
                          "events": cands})

    def pctiles(a, name):
        a = np.asarray(a, float)
        return {name: {p: round(float(np.percentile(a, p)), 1)
                       for p in (5, 25, 50, 75, 95)}, f"{name}_n": int(a.size)}

    out = {
        "counts": dict(stats),
        "match_rate": round(stats["matched"] / max(stats["sf1_rows"], 1), 4),
        "candidates_per_sf1_row": {str(k): v for k, v in sorted(ncand.items())},
        "multi_candidate_rate_of_matched":
            round(stats["multi_candidate"] / max(stats["matched"], 1), 4),
        **pctiles(filing_lag, "days_period_end_to_filing"),
        **pctiles(ann_lag, "days_period_end_to_first_event"),
        **pctiles(ann_to_filing, "days_first_event_to_filing"),
        "reportperiod_end_month_counts":
            {str(k): v for k, v in sorted(per_period_month.items())},
        "reportperiod_on_calendar_quarter_month":
            round(sum(v for k, v in per_period_month.items() if k in (3, 6, 9, 12))
                  / max(sum(per_period_month.values()), 1), 4),
    }
    (DERIVED / "orf_v2_linkage.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8")
    (DERIVED / "orf_v2_multi_candidate.json").write_text(
        json.dumps(multi, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    print(f"\nmulti-candidate cases: {len(multi)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
