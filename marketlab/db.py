"""Database access: connection, migrations, and the write path.

Research code must NOT import this module -- it can see occurred_at. Research
code imports marketlab.pit, which cannot. tests/test_temporal.py enforces this
for the research package (marketlab/studies): no module there may import this
one, import psycopg, or name occurred_at in code.
"""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import time
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

import psycopg

from marketlab.config import Config
from marketlab.edgar.dera import knowable_at_from_filing_date
from marketlab.edgar.form4 import Form4
from marketlab.edgar.index import IndexEntry

log = logging.getLogger(__name__)

MIGRATIONS = Path(__file__).resolve().parent.parent / "sql"


@contextmanager
def connect(config: Config):
    with psycopg.connect(config.require_database()) as conn:
        yield conn


def ensure_postgres(config: Config, wait_seconds: int = 30) -> None:
    """Start a local PostgreSQL via pg_ctl if it is not accepting connections.

    Optional: only used when MARKETLAB_PG_BIN and MARKETLAB_PG_DATA are set, for
    a server you run yourself. DEVNULL on all stdio because the postgres
    grandchild inherits pg_ctl's handles and an inherited pipe would block this
    call for the server's entire lifetime.
    """
    parsed = urlparse(config.require_database())
    host, port = parsed.hostname or "localhost", parsed.port or 5432
    if _port_open(host, port):
        return
    if not (config.pg_bin and config.pg_data):
        raise RuntimeError(
            f"PostgreSQL is not reachable at {host}:{port} and MARKETLAB_PG_BIN/"
            "MARKETLAB_PG_DATA are not set. Start your database and retry.")
    log.warning("PostgreSQL down at %s:%s; starting via pg_ctl", host, port)
    logfile = config.home / "logs" / "postgres.log"
    logfile.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [str(Path(config.pg_bin) / ("pg_ctl.exe" if os.name == "nt" else "pg_ctl")),
         "start", "-D", config.pg_data,
         "-l", str(logfile), "-w", "-t", str(wait_seconds)],
        check=True, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(wait_seconds):
        if _port_open(host, port):
            return
        time.sleep(1)
    raise RuntimeError("pg_ctl start returned but PostgreSQL never became reachable")


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=3):
            return True
    except OSError:
        return False


def migrate(conn) -> list[str]:
    """Apply sql/*.sql that have not been applied. Idempotent."""
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                filename    text PRIMARY KEY,
                applied_at  timestamptz NOT NULL DEFAULT now()
            )""")
        cur.execute("SELECT filename FROM schema_migrations")
        applied = {r[0] for r in cur.fetchall()}
    conn.commit()

    ran = []
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if path.name in applied:
            continue
        log.info("applying migration %s", path.name)
        with conn.cursor() as cur:
            cur.execute(path.read_text(encoding="utf-8"))
            cur.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (path.name,))
        conn.commit()
        ran.append(path.name)
    return ran


# ---------------------------------------------------------------------------
# Write path
# ---------------------------------------------------------------------------

def record_filing(conn, entry: IndexEntry, body: bytes, accepted_at: datetime | None,
                  sha: str, prov: str) -> None:
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO filings (accession_no, cik, form_type, filing_date,
                                 accepted_at, source_path, raw_body, raw_sha256, prov)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            -- The first stored body wins: the raw store is immutable, so a
            -- re-fetch can fill a missing body (a DERA-loaded row) but never
            -- replace one, and a missing acceptance stamp never erases a known one.
            ON CONFLICT (accession_no) DO UPDATE SET
                raw_body = COALESCE(filings.raw_body, EXCLUDED.raw_body),
                raw_sha256 = COALESCE(filings.raw_sha256, EXCLUDED.raw_sha256),
                accepted_at = COALESCE(EXCLUDED.accepted_at, filings.accepted_at),
                fetched_at = now()
        """, (entry.accession_no, entry.cik, entry.form_type, entry.filing_date,
              accepted_at, entry.source_path, body, sha, prov))


def mark_parsed(conn, accession_no: str, error: str | None = None) -> None:
    with conn.cursor() as cur:
        if error:
            cur.execute(
                "UPDATE filings SET parse_error = %s, parsed_at = NULL WHERE accession_no = %s",
                (error[:2000], accession_no))
        else:
            cur.execute(
                "UPDATE filings SET parsed_at = now(), parse_error = NULL WHERE accession_no = %s",
                (accession_no,))


def knowable_at_for(accepted_at: datetime | None, filing_date: date) -> datetime:
    """knowable_at for a filing: its acceptance time, else the end of its filing day.

    The fallback is 23:59:59 US/Eastern on the filing date (EDGAR's dates are
    Eastern and it accepts filings until 22:00 Eastern), so a missing timestamp
    can only make us later than reality, never earlier. The previous fallback,
    23:59:59 *UTC*, is 18:59:59 Eastern -- before some filings are accepted, a
    look-ahead of up to three hours. Being late costs return; being early
    fabricates it.
    """
    if accepted_at is not None:
        return accepted_at
    return knowable_at_from_filing_date(filing_date)


def store_form4(conn, form: Form4, entry: IndexEntry, prov: str) -> int:
    """Upsert one parsed Form 4. Returns rows written.

    knowable_at comes from the filing's acceptance timestamp. When EDGAR omitted
    it we fall back to the end of the filing DATE in US/Eastern -- see
    `knowable_at_for`.
    """
    knowable_at = knowable_at_for(form.accepted_at, entry.filing_date)
    if form.accepted_at is None:
        log.warning("%s has no acceptance timestamp; using end of filing day",
                    entry.accession_no)

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO issuers (issuer_cik, name, trading_symbol)
            VALUES (%s, %s, %s)
            ON CONFLICT (issuer_cik) DO UPDATE SET
                name = EXCLUDED.name,
                trading_symbol = COALESCE(EXCLUDED.trading_symbol, issuers.trading_symbol),
                last_seen_at = now()
        """, (form.issuer_cik, form.issuer_name, form.trading_symbol))

        cur.execute("""
            INSERT INTO insiders (owner_cik, name) VALUES (%s, %s)
            ON CONFLICT (owner_cik) DO UPDATE SET
                name = EXCLUDED.name, last_seen_at = now()
        """, (form.owner_cik, form.owner_name))

        written = 0
        for tx in form.transactions:
            if tx.occurred_at is None:
                # No transaction date at all: unusable for any event study.
                continue
            cur.execute("""
                INSERT INTO insider_transactions (
                    accession_no, table_kind, seq, issuer_cik, owner_cik,
                    occurred_at, knowable_at, transaction_code, acquired_disposed,
                    security_title, shares, price_per_share, shares_owned_after,
                    direct_or_indirect, is_director, is_officer,
                    is_ten_percent_owner, is_other, officer_title,
                    is_10b5_1, is_10b5_1_from_footnote, prov)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (accession_no, table_kind, seq) DO UPDATE SET
                    occurred_at = EXCLUDED.occurred_at,
                    knowable_at = EXCLUDED.knowable_at,
                    transaction_code = EXCLUDED.transaction_code,
                    acquired_disposed = EXCLUDED.acquired_disposed,
                    shares = EXCLUDED.shares,
                    price_per_share = EXCLUDED.price_per_share,
                    is_10b5_1 = EXCLUDED.is_10b5_1,
                    is_10b5_1_from_footnote = EXCLUDED.is_10b5_1_from_footnote
            """, (entry.accession_no, tx.table_kind, tx.seq, form.issuer_cik,
                  form.owner_cik, tx.occurred_at, knowable_at, tx.transaction_code,
                  tx.acquired_disposed, tx.security_title, tx.shares,
                  tx.price_per_share, tx.shares_owned_after, tx.direct_or_indirect,
                  form.is_director, form.is_officer, form.is_ten_percent_owner,
                  form.is_other, form.officer_title, tx.is_10b5_1,
                  tx.is_10b5_1_from_footnote, prov))
            written += 1
    return written


def already_have(conn, accession_numbers: list[str]) -> set[str]:
    """Which of these accessions are already stored with a body? Backfill resume."""
    if not accession_numbers:
        return set()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT accession_no FROM filings WHERE accession_no = ANY(%s) AND raw_body IS NOT NULL",
            (accession_numbers,))
        return {r[0] for r in cur.fetchall()}


def cursor_done(conn, index_key: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT completed_at FROM index_cursor WHERE index_key = %s", (index_key,))
        row = cur.fetchone()
    return bool(row and row[0])


def cursor_complete(conn, index_key: str, seen: int, kept: int) -> None:
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO index_cursor (index_key, completed_at, filings_seen, filings_kept)
            VALUES (%s, now(), %s, %s)
            ON CONFLICT (index_key) DO UPDATE SET
                completed_at = now(),
                filings_seen = EXCLUDED.filings_seen,
                filings_kept = EXCLUDED.filings_kept
        """, (index_key, seen, kept))


@contextmanager
def run_record(conn, job_name: str):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO pipeline_runs (job_name) VALUES (%s) RETURNING id", (job_name,))
        run_id = cur.fetchone()[0]
    conn.commit()
    detail: dict = {}
    try:
        yield detail
    except Exception as exc:
        detail["error"] = str(exc)[:2000]
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE pipeline_runs SET finished_at = now(), ok = false, detail = %s WHERE id = %s",
                (psycopg.types.json.Jsonb(detail), run_id))
        conn.commit()
        raise
    else:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE pipeline_runs SET finished_at = now(), ok = true, detail = %s WHERE id = %s",
                (psycopg.types.json.Jsonb(detail), run_id))
        conn.commit()


# ---------------------------------------------------------------------------
# 8-K / earnings write path
# ---------------------------------------------------------------------------

def store_eightk(conn, filing, entry, prov: str) -> bool:
    """Upsert one parsed 8-K. Returns True when an earnings event was recorded.

    Two products come out of every 8-K, not one: the SIC observation is recorded
    for EVERY filing (it is how the point-in-time industry map gets built), while
    the earnings event is recorded only for Item 2.02.
    """
    from marketlab import timing

    knowable_at = knowable_at_for(filing.accepted_at, entry.filing_date)
    if filing.accepted_at is None:
        log.warning("%s has no acceptance timestamp; using end of filing day",
                    entry.accession_no)

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO issuers (issuer_cik, name) VALUES (%s, %s)
            ON CONFLICT (issuer_cik) DO UPDATE SET last_seen_at = now()
        """, (entry.cik, entry.company))

        # SIC as the SEC held it at this filing's acceptance. Recorded for all
        # 8-Ks: reclassifications are common, and today's map applied to an old
        # filing is look-ahead.
        if filing.sic is not None:
            cur.execute("""
                INSERT INTO issuer_sic_history (issuer_cik, sic, knowable_at, source_accession)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (issuer_cik, sic, knowable_at) DO NOTHING
            """, (entry.cik, filing.sic, knowable_at, entry.accession_no))

        if not filing.has_item_202:
            return False

        session = timing.classify_session(knowable_at)
        tradable_from = timing.next_open_after(knowable_at)

        cur.execute("""
            INSERT INTO earnings_events (
                accession_no, issuer_cik, occurred_at, knowable_at,
                press_release_at, session, tradable_from, has_item_202, prov)
            VALUES (%s,%s,%s,%s,%s,%s,%s,true,%s)
            ON CONFLICT (accession_no, issuer_cik) DO UPDATE SET
                knowable_at = EXCLUDED.knowable_at,
                press_release_at = EXCLUDED.press_release_at,
                session = EXCLUDED.session,
                tradable_from = EXCLUDED.tradable_from
        """, (entry.accession_no, entry.cik, filing.period_of_report, knowable_at,
              filing.press_release_at, session.value, tradable_from, prov))
    return True


def acceptance_lag_stats(conn) -> dict:
    """Measured distribution of EDGAR acceptance minus wire release.

    This is the measurement docs/KNOWABLE_AT.md defers to before any
    press_release_at-based rule is considered. Reports coverage as well as the
    lag, because low coverage is itself the finding.
    """
    with conn.cursor() as cur:
        cur.execute("""
            SELECT count(*),
                   count(press_release_at),
                   percentile_cont(0.5) WITHIN GROUP (
                       ORDER BY EXTRACT(EPOCH FROM (knowable_at - press_release_at))),
                   percentile_cont(0.9) WITHIN GROUP (
                       ORDER BY EXTRACT(EPOCH FROM (knowable_at - press_release_at))),
                   count(*) FILTER (WHERE press_release_at IS NOT NULL
                                      AND knowable_at < press_release_at)
            FROM earnings_events
        """)
        total, with_time, median_s, p90_s, inverted = cur.fetchone()
    return {
        "events": total,
        "with_press_release_time": with_time,
        "coverage": (with_time / total) if total else 0.0,
        "median_lag_minutes": (median_s / 60) if median_s is not None else None,
        "p90_lag_minutes": (p90_s / 60) if p90_s is not None else None,
        # Acceptance before the wire release should be impossible. A non-zero
        # count means one of the two parsers is wrong.
        "inverted": inverted,
    }
