"""Backfill and nightly collection jobs.

Both are resumable and idempotent: they can be killed at any point, and a desktop
machine that sleeps mid-run loses nothing but time. Progress is tracked per index
file in index_cursor, and individual filings are skipped when their body is
already stored.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from marketlab import db
from marketlab.config import Config
from marketlab.edgar import form4, index
from marketlab.edgar.client import EdgarClient

log = logging.getLogger(__name__)

# EDGAR's ownership XML (and therefore machine-readable Form 4) begins mid-2003;
# mandatory electronic filing landed 30 June 2003. Earlier filings are paper
# scans and are not parseable, so 2004 is the first fully usable year.
FIRST_USABLE_YEAR = 2004


def ingest_entries(conn, client: EdgarClient, entries: list[index.IndexEntry],
                   prov: str) -> tuple[int, int, int]:
    """Fetch, store and parse a batch of Form 4 filings.

    Returns (fetched, parsed, failed). Parse failures are recorded on the filing
    row rather than raised: one malformed filing in 2011 must not stop a backfill,
    and the raw body is kept so a parser fix is a reparse, not a re-download.
    """
    have = db.already_have(conn, [e.accession_no for e in entries])
    todo = [e for e in entries if e.accession_no not in have]
    if have:
        log.info("skipping %d filings already stored", len(have))

    fetched = parsed = failed = 0
    for i, entry in enumerate(todo, 1):
        try:
            body = index.fetch_submission(client, entry)
        except Exception as exc:
            log.warning("fetch failed for %s: %s", entry.accession_no, exc)
            failed += 1
            continue
        fetched += 1

        try:
            form = form4.parse_submission(body, entry.accession_no)
        except form4.ParseError as exc:
            db.record_filing(conn, entry, body, None, form4.sha256(body), prov)
            db.mark_parsed(conn, entry.accession_no, error=str(exc))
            failed += 1
        else:
            db.record_filing(conn, entry, body, form.accepted_at,
                             form4.sha256(body), prov)
            db.store_form4(conn, form, entry, prov)
            db.mark_parsed(conn, entry.accession_no)
            parsed += 1

        # Commit in batches: a killed backfill keeps everything up to the last
        # batch, and per-row commits would triple the wall clock on 200k filings.
        if i % 200 == 0:
            conn.commit()
            log.info("  ... %d/%d (%d parsed, %d failed)", i, len(todo), parsed, failed)
    conn.commit()
    return fetched, parsed, failed


def backfill(config: Config, start_year: int = FIRST_USABLE_YEAR,
             end_year: int | None = None) -> dict:
    """Walk EDGAR quarterly full indexes and ingest every Form 4.

    This is the long one. At ~6 requests/second and roughly 200k-300k Form 4
    filings per year, a full 2004-present backfill is measured in days, not
    hours. Run it a quarter at a time; index_cursor makes that safe.
    """
    end_year = end_year or date.today().year
    client = EdgarClient(config)
    totals = {"quarters": 0, "fetched": 0, "parsed": 0, "failed": 0}

    with db.connect(config) as conn:
        with db.run_record(conn, "backfill") as detail:
            for year in range(start_year, end_year + 1):
                for quarter in (1, 2, 3, 4):
                    if year == date.today().year and quarter > index.quarter_of(date.today()):
                        break
                    key = f"full:{year}:QTR{quarter}"
                    if db.cursor_done(conn, key):
                        log.info("%s already complete; skipping", key)
                        continue

                    entries = index.fetch_quarter(client, year, quarter)
                    fetched, parsed, failed = ingest_entries(conn, client, entries, "edgar_full")
                    db.cursor_complete(conn, key, len(entries), parsed)
                    conn.commit()

                    totals["quarters"] += 1
                    totals["fetched"] += fetched
                    totals["parsed"] += parsed
                    totals["failed"] += failed
                    log.info("%s done: %d parsed, %d failed", key, parsed, failed)
            detail.update(totals)
    return totals


def collect_day(config: Config, day: date | None = None) -> dict:
    """Nightly job: ingest one day's Form 4 filings from the daily index."""
    day = day or (datetime.now(timezone.utc) - timedelta(days=1)).date()
    client = EdgarClient(config)
    result = {"day": day.isoformat(), "fetched": 0, "parsed": 0, "failed": 0}

    with db.connect(config) as conn:
        with db.run_record(conn, "collect_day") as detail:
            key = f"daily:{day.isoformat()}"
            if db.cursor_done(conn, key):
                log.info("%s already complete", key)
                detail.update(result | {"skipped": True})
                return result

            entries = index.fetch_day(client, day)
            if entries is None:
                db.cursor_complete(conn, key, 0, 0)
                conn.commit()
                detail.update(result | {"no_index": True})
                return result

            fetched, parsed, failed = ingest_entries(conn, client, entries, "edgar_daily")
            db.cursor_complete(conn, key, len(entries), parsed)
            conn.commit()
            result.update(fetched=fetched, parsed=parsed, failed=failed)
            detail.update(result)
    return result


# ---------------------------------------------------------------------------
# 8-K / earnings ingestion
# ---------------------------------------------------------------------------

EIGHTK_TYPES = {"8-K", "8-K/A"}


def ingest_8k_entries(conn, client: EdgarClient, entries: list,
                      prov: str) -> tuple[int, int, int, int]:
    """Fetch, store and parse a batch of 8-K filings.

    Returns (fetched, parsed, earnings_events, failed). Most 8-Ks are not
    earnings releases, so `parsed` and `earnings_events` diverge sharply -- but
    every 8-K still contributes a point-in-time SIC observation, which is why we
    ingest all of them rather than trying to pre-filter on the index.
    """
    from marketlab.edgar import eightk

    have = db.already_have(conn, [e.accession_no for e in entries])
    todo = [e for e in entries if e.accession_no not in have]
    if have:
        log.info("skipping %d filings already stored", len(have))

    fetched = parsed = events = failed = 0
    for i, entry in enumerate(todo, 1):
        try:
            body = index.fetch_submission(client, entry)
        except Exception as exc:
            log.warning("fetch failed for %s: %s", entry.accession_no, exc)
            failed += 1
            continue
        fetched += 1

        try:
            filing = eightk.parse_submission(body, entry.accession_no)
        except form4.ParseError as exc:
            db.record_filing(conn, entry, body, None, form4.sha256(body), prov)
            db.mark_parsed(conn, entry.accession_no, error=str(exc))
            failed += 1
        else:
            db.record_filing(conn, entry, body, filing.accepted_at,
                             form4.sha256(body), prov)
            if db.store_eightk(conn, filing, entry, prov):
                events += 1
            db.mark_parsed(conn, entry.accession_no)
            parsed += 1

        if i % 200 == 0:
            conn.commit()
            log.info("  ... %d/%d (%d parsed, %d earnings, %d failed)",
                     i, len(todo), parsed, events, failed)
    conn.commit()
    return fetched, parsed, events, failed


def backfill_8k(config: Config, start_year: int = FIRST_USABLE_YEAR,
                end_year: int | None = None) -> dict:
    """Walk EDGAR quarterly full indexes and ingest every 8-K.

    Item 2.02 has been in force since 2004, so FIRST_USABLE_YEAR happens to be
    right for earnings too -- but for a different reason than Form 4's, and the
    coincidence should not be relied on if either date moves.
    """
    end_year = end_year or date.today().year
    client = EdgarClient(config)
    totals = {"quarters": 0, "fetched": 0, "parsed": 0, "earnings_events": 0, "failed": 0}

    with db.connect(config) as conn:
        with db.run_record(conn, "backfill_8k") as detail:
            for year in range(start_year, end_year + 1):
                for quarter in (1, 2, 3, 4):
                    if year == date.today().year and quarter > index.quarter_of(date.today()):
                        break
                    key = f"full8k:{year}:QTR{quarter}"
                    if db.cursor_done(conn, key):
                        log.info("%s already complete; skipping", key)
                        continue

                    entries = index.fetch_quarter(client, year, quarter, EIGHTK_TYPES)
                    fetched, parsed, events, failed = ingest_8k_entries(
                        conn, client, entries, "edgar_full")
                    db.cursor_complete(conn, key, len(entries), events)
                    conn.commit()

                    totals["quarters"] += 1
                    totals["fetched"] += fetched
                    totals["parsed"] += parsed
                    totals["earnings_events"] += events
                    totals["failed"] += failed
                    log.info("%s done: %d parsed, %d earnings events, %d failed",
                             key, parsed, events, failed)
            detail.update(totals)
    return totals


def collect_8k_day(config: Config, day: date | None = None) -> dict:
    """Nightly job: ingest one day's 8-K filings."""
    day = day or (datetime.now(timezone.utc) - timedelta(days=1)).date()
    client = EdgarClient(config)
    result = {"day": day.isoformat(), "fetched": 0, "parsed": 0,
              "earnings_events": 0, "failed": 0}

    with db.connect(config) as conn:
        with db.run_record(conn, "collect_8k_day") as detail:
            key = f"daily8k:{day.isoformat()}"
            if db.cursor_done(conn, key):
                detail.update(result | {"skipped": True})
                return result

            entries = index.fetch_day(client, day, EIGHTK_TYPES)
            if entries is None:
                db.cursor_complete(conn, key, 0, 0)
                conn.commit()
                detail.update(result | {"no_index": True})
                return result

            fetched, parsed, events, failed = ingest_8k_entries(
                conn, client, entries, "edgar_daily")
            db.cursor_complete(conn, key, len(entries), events)
            conn.commit()
            result.update(fetched=fetched, parsed=parsed,
                          earnings_events=events, failed=failed)
            detail.update(result)
    return result
