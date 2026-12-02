"""Command line entry point.  python -m marketlab <command>"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date

from marketlab import db, jobs
from marketlab.config import Config, ConfigError
from marketlab.features import insiders


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="marketlab")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("migrate", help="create or update the schema")

    p_backfill = sub.add_parser("backfill", help="ingest Form 4 filings from EDGAR full indexes")
    p_backfill.add_argument("--start-year", type=int, default=jobs.FIRST_USABLE_YEAR)
    p_backfill.add_argument("--end-year", type=int, default=None)

    p_day = sub.add_parser("collect", help="ingest one day from the EDGAR daily index")
    p_day.add_argument("--day", type=date.fromisoformat, default=None,
                       help="YYYY-MM-DD (default: yesterday UTC)")

    p_b8k = sub.add_parser("backfill-8k", help="ingest 8-K filings (earnings + point-in-time SIC)")
    p_b8k.add_argument("--start-year", type=int, default=jobs.FIRST_USABLE_YEAR)
    p_b8k.add_argument("--end-year", type=int, default=None)

    p_c8k = sub.add_parser("collect-8k", help="ingest one day of 8-K filings")
    p_c8k.add_argument("--day", type=date.fromisoformat, default=None)

    sub.add_parser("acceptance-lag",
                   help="measured EDGAR acceptance minus wire-release distribution")

    p_cls = sub.add_parser("classify", help="compute routine/opportunistic labels")
    p_cls.add_argument("--start-year", type=int, default=jobs.FIRST_USABLE_YEAR + 3)
    p_cls.add_argument("--end-year", type=int, default=date.today().year)

    p_cl = sub.add_parser("clusters", help="detect cluster buys")
    p_cl.add_argument("--window-days", type=int, default=30)

    sub.add_parser("status", help="show what is in the database")

    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    try:
        config = Config.load()
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    if args.command == "migrate":
        db.ensure_postgres(config)
        with db.connect(config) as conn:
            ran = db.migrate(conn)
        print(f"applied {len(ran)} migration(s): {', '.join(ran) or 'none pending'}")
        return 0

    if args.command == "backfill":
        db.ensure_postgres(config)
        totals = jobs.backfill(config, args.start_year, args.end_year)
        print(f"backfill: {totals}")
        return 0

    if args.command == "collect":
        db.ensure_postgres(config)
        result = jobs.collect_day(config, args.day)
        print(f"collect: {result}")
        return 0

    if args.command == "backfill-8k":
        db.ensure_postgres(config)
        print(f"backfill-8k: {jobs.backfill_8k(config, args.start_year, args.end_year)}")
        return 0

    if args.command == "collect-8k":
        db.ensure_postgres(config)
        print(f"collect-8k: {jobs.collect_8k_day(config, args.day)}")
        return 0

    if args.command == "acceptance-lag":
        db.ensure_postgres(config)
        with db.connect(config) as conn:
            stats = db.acceptance_lag_stats(conn)
        print(f"{'earnings events':28} {stats['events']:>10,}")
        print(f"{'  with a parsed release time':28} {stats['with_press_release_time']:>10,}"
              f"  ({stats['coverage']:.1%})")
        for label, key in (("median lag (min)", "median_lag_minutes"),
                           ("p90 lag (min)", "p90_lag_minutes")):
            value = stats[key]
            print(f"{label:28} {value:>10.1f}" if value is not None
                  else f"{label:28} {'n/a':>10}")
        print(f"{'  acceptance BEFORE release':28} {stats['inverted']:>10,}"
              "   <- must be 0; non-zero means a parser is wrong")
        return 0

    if args.command == "classify":
        db.ensure_postgres(config)
        with db.connect(config) as conn:
            total = 0
            for year in range(args.start_year, args.end_year + 1):
                total += insiders.classify_year(conn, year)
                conn.commit()
        print(f"classified {total} insider/issuer-year rows")
        return 0

    if args.command == "clusters":
        db.ensure_postgres(config)
        with db.connect(config) as conn:
            written = insiders.build_clusters(conn, args.window_days)
            conn.commit()
        print(f"recorded {written} cluster events")
        return 0

    if args.command == "status":
        db.ensure_postgres(config)
        with db.connect(config) as conn, conn.cursor() as cur:
            for label, sql in (
                ("filings stored",       "SELECT count(*) FROM filings"),
                ("  parse failures",     "SELECT count(*) FROM filings WHERE parse_error IS NOT NULL"),
                ("  missing acceptance", "SELECT count(*) FROM filings WHERE accepted_at IS NULL"),
                ("transactions",         "SELECT count(*) FROM insider_transactions"),
                ("  open-market buys",   "SELECT count(*) FROM pit_open_market_buys"),
                ("issuers",              "SELECT count(*) FROM issuers"),
                ("insiders",             "SELECT count(*) FROM insiders"),
                ("classifications",      "SELECT count(*) FROM insider_classifications"),
                ("cluster events",       "SELECT count(*) FROM cluster_events"),
            ):
                cur.execute(sql)
                print(f"{label:24} {cur.fetchone()[0]:>10,}")
            cur.execute("SELECT min(filing_date), max(filing_date) FROM filings")
            lo, hi = cur.fetchone()
            print(f"{'coverage':24} {lo} .. {hi}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
