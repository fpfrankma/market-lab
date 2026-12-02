"""Study A (insider) -- backfill the Form 4 event store from SEC DERA bundles.

One HTTP request per quarter, cached under `data/vendor/dera/` so a re-run
costs nothing. Loads Form 4 and 4/A transaction rows into the same tables the
XML path writes.

Computes no return of any kind.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marketlab import db  # noqa: E402
from marketlab.config import Config  # noqa: E402
from marketlab.edgar import dera  # noqa: E402

VENDOR = ROOT / "data/vendor/dera"


def fetch_quarter(cfg: Config, year: int, q: int) -> bytes:
    VENDOR.mkdir(parents=True, exist_ok=True)
    path = VENDOR / f"{year}q{q}_form345.zip"
    if path.exists() and path.stat().st_size > 0:
        return path.read_bytes()
    url = dera.quarter_url(year, q)
    ua = cfg.sec_user_agent()
    r = requests.get(url, headers={"User-Agent": ua}, timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"{url} -> {r.status_code}")
    path.write_bytes(r.content)
    # SEC asks automated clients to stay well under 10 requests a second. One
    # request per quarter is already gentle; the pause keeps it obviously so.
    time.sleep(0.5)
    return r.content


def load(conn, load_: dera.QuarterLoad) -> dict:
    with conn.cursor() as cur:
        cur.executemany("""
            INSERT INTO issuers (issuer_cik, name, trading_symbol)
            VALUES (%s, %s, %s)
            ON CONFLICT (issuer_cik) DO UPDATE SET
                name = EXCLUDED.name,
                trading_symbol = COALESCE(EXCLUDED.trading_symbol,
                                          issuers.trading_symbol),
                last_seen_at = now()
        """, [(k, v[0], v[1]) for k, v in load_.issuers.items()])

        cur.executemany("""
            INSERT INTO insiders (owner_cik, name) VALUES (%s, %s)
            ON CONFLICT (owner_cik) DO UPDATE SET
                name = EXCLUDED.name, last_seen_at = now()
        """, list(load_.insiders.items()))

        cur.executemany("""
            INSERT INTO filings (accession_no, cik, form_type, filing_date,
                                 accepted_at, source_path, prov)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (accession_no) DO NOTHING
        """, load_.filings)

        cur.executemany("""
            INSERT INTO insider_transactions (
                accession_no, table_kind, seq, issuer_cik, owner_cik,
                occurred_at, knowable_at, transaction_code, acquired_disposed,
                security_title, shares, price_per_share, shares_owned_after,
                direct_or_indirect, is_director, is_officer,
                is_ten_percent_owner, is_other, officer_title,
                is_10b5_1, is_10b5_1_from_footnote, prov)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                    %s,%s,%s)
            ON CONFLICT (accession_no, table_kind, seq) DO NOTHING
        """, load_.transactions)
    return load_.stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-year", type=int, default=2006)
    ap.add_argument("--end-year", type=int, default=2014)
    args = ap.parse_args()

    cfg = Config.load()
    totals: dict[str, int] = {}
    per_quarter = []

    with db.connect(cfg) as conn:
        for year in range(args.start_year, args.end_year + 1):
            for q in (1, 2, 3, 4):
                label = f"{year}q{q}"
                try:
                    blob = fetch_quarter(cfg, year, q)
                except RuntimeError as exc:
                    print(f"  {label}: {exc}")
                    continue
                parsed = dera.read_quarter(blob, label)
                st = load(conn, parsed)
                conn.commit()
                for k, v in st.items():
                    totals[k] = totals.get(k, 0) + v
                per_quarter.append({"quarter": label, **st})
                print(f"  {label}: form4={st['form4']:>6,} "
                      f"tx={st['transactions']:>7,} "
                      f"multi_owner_dropped={st['dropped_multi_owner']:>5,}")

    print("\nTOTALS")
    for k, v in sorted(totals.items()):
        print(f"  {k:26s} {v:>12,}")
    if totals.get("form4"):
        # "form4" counts every Form 4/4-A read, joint filings included, so it
        # is already the denominator.
        pct = 100 * totals["dropped_multi_owner"] / totals["form4"]
        print(f"  multi-owner filings dropped: {pct:.2f}% of Form 4s seen")

    out = ROOT / "data/derived/insider_backfill.json"
    out.write_text(json.dumps(
        {"totals": totals, "per_quarter": per_quarter,
         "returns_computed": False}, indent=1), encoding="utf-8")
    print(f"\n-> {out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
