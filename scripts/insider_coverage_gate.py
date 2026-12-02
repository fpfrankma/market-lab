"""Study A (insider) -- the preregistered coverage gate for T-007.

Implements the qualifying cluster event exactly as `docs/INSIDER_PREREGISTRATION.md`
defines it and reports whether the gate passes. **No forward return is computed
here.** A price is touched only to answer "did this security trade on the entry
day", which is a coverage question, not a return.

If the gate fails the trial closes without a return test, as Stage 2 did.

Two corrections made in the public release, after the recorded run
(docs/results/insider_backfill_and_gate.md, addendum); the gate has not been
re-run with them:

  * the routine/opportunistic label is the one in force when the event became
    knowable (calendar year of the anchor's knowable_at). The recorded run keyed
    it on the anchor's *trade* year, and a trade misdated after its own filing
    (872 rows) could then pick a label computed from later filings;
  * events must be knowable by the end of the development period, so a December
    trade filed in January can no longer produce an event dated in the
    validation period.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marketlab import db  # noqa: E402
from marketlab.config import Config  # noqa: E402
from marketlab.edgar.dera import knowable_at_from_filing_date  # noqa: E402
from marketlab.features import insiders as feat  # noqa: E402

SEP = ROOT / "data/vendor/sharadar/stocks.csv"
OUT = ROOT / "data/derived/insider_coverage_gate.json"

# ---- frozen by the preregistration, before any of this was run -------------
WINDOW_DAYS = 14
MIN_INSIDERS = 3
MIN_VALUE_PER_INSIDER = 25_000.0
DEV_START, DEV_END = date(2009, 1, 1), date(2014, 12, 31)

GATE = {"min_events": 500, "min_quarters_with_10": 18, "n_quarters": 24,
        "min_firms": 200, "min_priced_fraction": 0.90}


def query_params() -> dict:
    """Parameters for EVENTS_SQL: the frozen definition plus the period bounds."""
    return {"lo": DEV_START, "hi": DEV_END,
            "knowable_hi": knowable_at_from_filing_date(DEV_END),
            "window": WINDOW_DAYS, "minval": MIN_VALUE_PER_INSIDER,
            "mininsiders": MIN_INSIDERS}

# The qualifying cluster, in one statement so the definition lives in one place.
#   - open-market purchases only, direct ownership, real share count and price
#   - ten-percent owners who are neither director nor officer are excluded
#   - purchases under a 10b5-1 plan (footnote-derived) excluded
#   - an insider counts only if their total in the window reaches the floor
#   - an insider classified routine for that year does not count at all
#   - the event is knowable at the LAST qualifying filing, never the first
EVENTS_SQL = """
WITH buys AS (
    SELECT t.id, t.issuer_cik, t.owner_cik, t.occurred_at, t.knowable_at,
           t.shares * t.price_per_share AS value
    FROM insider_transactions t
    WHERE t.table_kind = 'non_derivative'
      AND t.transaction_code = 'P'
      AND t.acquired_disposed = 'A'
      AND t.direct_or_indirect = 'D'
      AND t.shares > 0 AND t.price_per_share > 0
      AND t.is_10b5_1_from_footnote = false
      AND NOT (COALESCE(t.is_ten_percent_owner, false)
               AND NOT COALESCE(t.is_director, false)
               AND NOT COALESCE(t.is_officer, false))
      AND t.occurred_at BETWEEN %(lo)s AND %(hi)s
),
-- Every buy is a candidate window end. Peers must already be knowable.
windows AS (
    SELECT b.id AS anchor_id, b.issuer_cik, b.knowable_at,
           q.owner_cik, q.value, q.knowable_at AS peer_knowable,
           -- the label in force when the event became knowable, never the
           -- trade year: a trade date is the filer's claim, not our clock
           EXTRACT(YEAR FROM (b.knowable_at AT TIME ZONE 'UTC'))::int AS yr
    FROM buys b
    JOIN buys q
      ON q.issuer_cik = b.issuer_cik
     AND q.knowable_at <= b.knowable_at
     AND b.occurred_at - q.occurred_at BETWEEN 0 AND %(window)s
    WHERE b.knowable_at <= %(knowable_hi)s
),
-- An insider qualifies on their TOTAL in the window, not per transaction.
per_owner AS (
    SELECT anchor_id, issuer_cik, knowable_at, yr, owner_cik,
           SUM(value) AS owner_value, MAX(peer_knowable) AS last_filing
    FROM windows
    GROUP BY 1,2,3,4,5
    HAVING SUM(value) >= %(minval)s
),
-- Drop routine insiders entirely. Unclassified (under three years of history)
-- is not routine and does count, which is CMP's own treatment.
non_routine AS (
    SELECT p.*
    FROM per_owner p
    LEFT JOIN insider_classifications c
           ON c.owner_cik = p.owner_cik
          AND c.issuer_cik = p.issuer_cik
          AND c.effective_from = make_timestamptz(p.yr, 1, 1, 0, 0, 0, 'UTC')
    WHERE COALESCE(c.class, 'unclassified') <> 'routine'
),
clusters AS (
    SELECT anchor_id, issuer_cik, knowable_at,
           COUNT(DISTINCT owner_cik) AS n_insiders,
           SUM(owner_value) AS notional,
           MAX(last_filing) AS last_filing
    FROM non_routine
    GROUP BY 1,2,3
    HAVING COUNT(DISTINCT owner_cik) >= %(mininsiders)s
),
-- One real cluster produces many overlapping anchors. Keep the first moment
-- the cluster was knowable per issuer, then suppress anything inside the
-- window behind it.
ranked AS (
    SELECT c.*, i.trading_symbol,
           LAG(c.knowable_at) OVER (PARTITION BY c.issuer_cik
                                    ORDER BY c.knowable_at) AS prev_known
    FROM clusters c JOIN issuers i ON i.issuer_cik = c.issuer_cik
)
SELECT issuer_cik, trading_symbol, knowable_at, n_insiders, notional
FROM ranked
WHERE prev_known IS NULL
   OR knowable_at - prev_known > make_interval(days => %(window)s)
ORDER BY knowable_at
"""


def trading_days_for(tickers: set[str], lo: date, hi: date) -> dict:
    """Which (ticker, date) pairs have a price row. Streams the price file once.

    Answers a coverage question only: did this security trade on the entry day.
    No price level is read into any statistic.
    """
    have: dict[str, set] = defaultdict(set)
    with SEP.open(newline="", encoding="utf-8") as fh:
        rd = csv.reader(fh)
        header = next(rd)
        ti, di = header.index("ticker"), header.index("date")
        for row in rd:
            t = row[ti]
            if t not in tickers:
                continue
            d = row[di]
            if lo.isoformat() <= d <= hi.isoformat():
                have[t].add(d)
    return have


def main() -> int:
    cfg = Config.load()
    report: dict = {"trial": "T-007", "returns_computed": False,
                    "window_days": WINDOW_DAYS, "min_insiders": MIN_INSIDERS,
                    "min_value_per_insider": MIN_VALUE_PER_INSIDER,
                    "gate": GATE}

    with db.connect(cfg) as conn:
        classified = {}
        for yr in range(DEV_START.year, DEV_END.year + 1):
            classified[yr] = feat.classify_year(conn, yr)
        conn.commit()
        report["classified_rows_by_year"] = classified

        with conn.cursor() as cur:
            cur.execute(EVENTS_SQL, query_params())
            events = cur.fetchall()

    report["n_events"] = len(events)
    report["n_firms"] = len({e[0] for e in events})
    quarters = defaultdict(int)
    for _, _, known, _, _ in events:
        quarters[f"{known.year}Q{(known.month - 1) // 3 + 1}"] += 1
    report["events_by_quarter"] = dict(sorted(quarters.items()))
    report["quarters_with_10"] = sum(1 for v in quarters.values() if v >= 10)

    tickers = {e[1] for e in events if e[1]}
    report["events_without_ticker"] = sum(1 for e in events if not e[1])

    priced = 0
    if tickers and SEP.exists():
        have = trading_days_for(tickers, DEV_START, DEV_END + timedelta(days=20))
        for _, tkr, known, _, _ in events:
            if not tkr:
                continue
            d = known.date()
            for step in range(1, 8):           # next trading day after filing
                if (d + timedelta(days=step)).isoformat() in have.get(tkr, ()):
                    priced += 1
                    break
    report["events_priced_on_entry_day"] = priced
    report["priced_fraction"] = round(priced / len(events), 4) if events else 0.0

    g = GATE
    checks = {
        "events": (report["n_events"] >= g["min_events"],
                   f"{report['n_events']} >= {g['min_events']}"),
        "quarters": (report["quarters_with_10"] >= g["min_quarters_with_10"],
                     f"{report['quarters_with_10']} of {g['n_quarters']} "
                     f">= {g['min_quarters_with_10']}"),
        "firms": (report["n_firms"] >= g["min_firms"],
                  f"{report['n_firms']} >= {g['min_firms']}"),
        "priced": (report["priced_fraction"] >= g["min_priced_fraction"],
                   f"{report['priced_fraction']:.1%} >= "
                   f"{g['min_priced_fraction']:.0%}"),
    }
    report["checks"] = {k: {"pass": v[0], "detail": v[1]}
                        for k, v in checks.items()}
    report["gate"] = "PASS" if all(v[0] for v in checks.values()) else "FAIL"

    OUT.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")

    print(f"\nqualifying cluster events, {DEV_START}..{DEV_END}")
    print(f"  events            {report['n_events']:,}")
    print(f"  distinct firms    {report['n_firms']:,}")
    print(f"  quarters with >=10 {report['quarters_with_10']} of {g['n_quarters']}")
    print(f"  priced on entry   {report['priced_fraction']:.1%}")
    print("\n  gate checks:")
    for k, (ok, detail) in checks.items():
        print(f"    {k:10s} {'PASS' if ok else 'FAIL'}  {detail}")
    print(f"\n  COVERAGE GATE: {report['gate']}")
    print(f"\n-> {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
