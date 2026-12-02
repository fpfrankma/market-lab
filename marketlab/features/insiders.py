"""Derived insider features: routine/opportunistic classification and cluster buys.

A note on why this module may read occurred_at when the backtester may not.

occurred_at is dangerous as a *decision trigger* -- entering a position on the
day an insider traded rather than the day the filing appeared. It is perfectly
legitimate as a *property of an event you already know about*: once a Form 4 is
public, its stated trade date is public too, and using it to reason about the
insider's historical trading rhythm is not look-ahead.

The line, precisely: every row this module reads is filtered by
`knowable_at < boundary` first, and only then is occurred_at consulted. The
outputs carry a knowable timestamp of their own and are read back through
marketlab.pit like everything else.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

log = logging.getLogger(__name__)

# Cohen, Malloy & Pomorski (2012): an insider is routine if they traded in the
# same calendar month in each of the three preceding years. Routine trades had
# no predictive power; opportunistic trades carried ~82bp/month.
LOOKBACK_YEARS = 3


def classify_year(conn, year: int) -> int:
    """Compute routine/opportunistic labels in force for `year`.

    The label depends only on filings knowable before 1 January of `year`, so a
    December trade filed in January counts toward the following year's label,
    not this one. That is stricter than the original paper -- which works with
    trade dates directly -- and stricter is the correct direction to err.
    """
    boundary = datetime(year, 1, 1, tzinfo=timezone.utc)
    with conn.cursor() as cur:
        cur.execute("""
            WITH prior AS (
                SELECT owner_cik, issuer_cik,
                       EXTRACT(YEAR  FROM occurred_at)::int AS ty,
                       EXTRACT(MONTH FROM occurred_at)::int AS tm
                FROM insider_transactions
                WHERE knowable_at < %(boundary)s
                  AND table_kind = 'non_derivative'
                  AND transaction_code IN ('P', 'S')
                  AND EXTRACT(YEAR FROM occurred_at)::int BETWEEN %(y_first)s AND %(y_last)s
            ),
            years AS (
                SELECT owner_cik, issuer_cik, COUNT(DISTINCT ty) AS yrs
                FROM prior GROUP BY owner_cik, issuer_cik
            ),
            routine AS (
                SELECT DISTINCT owner_cik, issuer_cik
                FROM (
                    SELECT owner_cik, issuer_cik, tm, COUNT(DISTINCT ty) AS n_years
                    FROM prior GROUP BY owner_cik, issuer_cik, tm
                ) m
                WHERE m.n_years = %(lookback)s
            )
            INSERT INTO insider_classifications
                (owner_cik, issuer_cik, effective_from, class, history_years)
            SELECT y.owner_cik, y.issuer_cik, %(boundary)s,
                   CASE WHEN y.yrs < %(lookback)s      THEN 'unclassified'
                        WHEN r.owner_cik IS NOT NULL   THEN 'routine'
                        ELSE 'opportunistic' END,
                   y.yrs
            FROM years y
            LEFT JOIN routine r
                   ON r.owner_cik = y.owner_cik AND r.issuer_cik = y.issuer_cik
            ON CONFLICT (owner_cik, issuer_cik, effective_from) DO UPDATE SET
                class = EXCLUDED.class,
                history_years = EXCLUDED.history_years,
                computed_at = now()
        """, {
            "boundary": boundary,
            "y_first": year - LOOKBACK_YEARS,
            "y_last": year - 1,
            "lookback": LOOKBACK_YEARS,
        })
        written = cur.rowcount
    log.info("classified %d insider/issuer pairs for %d", written, year)
    return written


def build_clusters(conn, window_days: int = 30) -> int:
    """Detect cluster buys and record when each became knowable.

    The temporal subtlety this function exists for: a cluster is NOT knowable on
    the day the second insider traded. It becomes knowable when the filing that
    reveals the second insider is accepted by EDGAR -- which may be days later,
    and may be *before* the filing of the insider who traded first. So the
    cluster's timestamp is the acceptance time of whichever filing completes the
    pair, which is what the correlated subquery below computes.

    Deduplication: several filings often land within days of one another for the
    same event. We keep the earliest completing filing per issuer per window and
    suppress the rest, so one real cluster produces one event rather than five.
    """
    with conn.cursor() as cur:
        cur.execute("""
            WITH buys AS (
                SELECT t.id, t.issuer_cik, t.owner_cik, t.occurred_at, t.knowable_at,
                       t.shares * t.price_per_share AS notional
                FROM insider_transactions t
                WHERE t.table_kind = 'non_derivative'
                  AND t.transaction_code = 'P'
                  AND t.acquired_disposed = 'A'
                  AND t.shares > 0
                  AND COALESCE(t.is_10b5_1, false) = false
                  AND t.is_10b5_1_from_footnote = false
            ),
            -- For each buy, the peer set knowable no later than it and trading
            -- within the window. abs() on two dates yields integer days.
            completed AS (
                SELECT b.id, b.issuer_cik, b.knowable_at, p.owners, p.notional, p.ids
                FROM buys b
                CROSS JOIN LATERAL (
                    SELECT COUNT(DISTINCT q.owner_cik) AS owners,
                           SUM(q.notional)             AS notional,
                           ARRAY_AGG(q.id ORDER BY q.id) AS ids
                    FROM buys q
                    WHERE q.issuer_cik = b.issuer_cik
                      AND q.knowable_at <= b.knowable_at
                      AND abs(q.occurred_at - b.occurred_at) <= %(window)s
                ) p
                WHERE p.owners >= 2
            ),
            -- Earliest completing filing wins; later ones inside the same window
            -- are suppressed as restatements of the same event.
            ranked AS (
                SELECT c.*,
                       LAG(c.knowable_at) OVER (
                           PARTITION BY c.issuer_cik ORDER BY c.knowable_at
                       ) AS prev_knowable
                FROM completed c
            ),
            firsts AS (
                SELECT * FROM ranked
                WHERE prev_knowable IS NULL
                   OR knowable_at > prev_knowable + make_interval(days => %(window)s)
            )
            INSERT INTO cluster_events
                (issuer_cik, cluster_knowable_at, window_days, distinct_insiders,
                 opportunistic_insiders, total_notional, transaction_ids)
            SELECT f.issuer_cik, f.knowable_at, %(window)s, f.owners,
                   COALESCE((
                       SELECT COUNT(DISTINCT t.owner_cik)
                       FROM insider_transactions t
                       JOIN LATERAL (
                           SELECT class FROM insider_classifications ic
                           WHERE ic.owner_cik = t.owner_cik
                             AND ic.issuer_cik = t.issuer_cik
                             AND ic.effective_from <= f.knowable_at
                           ORDER BY ic.effective_from DESC LIMIT 1
                       ) c ON true
                       WHERE t.id = ANY(f.ids) AND c.class = 'opportunistic'
                   ), 0),
                   f.notional, f.ids
            FROM firsts f
            ON CONFLICT (issuer_cik, cluster_knowable_at, window_days) DO UPDATE SET
                distinct_insiders = EXCLUDED.distinct_insiders,
                opportunistic_insiders = EXCLUDED.opportunistic_insiders,
                total_notional = EXCLUDED.total_notional,
                transaction_ids = EXCLUDED.transaction_ids,
                computed_at = now()
        """, {"window": window_days})
        written = cur.rowcount
    log.info("recorded %d cluster events (window %dd)", written, window_days)
    return written
