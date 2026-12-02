"""Study A (insider) -- data inventory of the Form 4 corpus.

Answers the questions the study requires before any literature work:
row count, date range, distinct issuers, purchase transactions, coverage by
year, structured versus footnote-derived 10b5-1, and whether the table is
survivorship-skewed.

Reads only. Computes no return of any kind.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marketlab.config import Config  # noqa: E402
from marketlab import db  # noqa: E402

#: Open-market purchase. Code P is the only unambiguous one; A is an award and
#: M is an option exercise, neither of which is a decision to pay market price.
PURCHASE_CODE = "P"


def q(cur, sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchall()


def main() -> int:
    cfg = Config.load()
    out: dict = {"study": "A", "returns_computed": False}

    with db.connect(cfg) as conn, conn.cursor() as cur:
        exists = q(cur, """
            SELECT to_regclass('public.insider_transactions') IS NOT NULL
        """)[0][0]
        if not exists:
            print("insider_transactions does not exist -- backfill never run")
            return 1

        out["rows"] = q(cur, "SELECT count(*) FROM insider_transactions")[0][0]
        if out["rows"] == 0:
            print(json.dumps(out, indent=1))
            print("\nTABLE IS EMPTY -- the study becomes 'backfill first, research second'")
            return 0

        r = q(cur, """
            SELECT min(occurred_at)::date, max(occurred_at)::date,
                   min(knowable_at)::date, max(knowable_at)::date,
                   count(DISTINCT issuer_cik), count(DISTINCT owner_cik),
                   count(DISTINCT accession_no)
            FROM insider_transactions
        """)[0]
        out.update(occurred_min=str(r[0]), occurred_max=str(r[1]),
                   knowable_min=str(r[2]), knowable_max=str(r[3]),
                   distinct_issuers=r[4], distinct_insiders=r[5],
                   distinct_filings=r[6])

        out["by_code"] = [
            {"code": c, "n": n} for c, n in q(cur, """
                SELECT transaction_code, count(*) FROM insider_transactions
                GROUP BY 1 ORDER BY 2 DESC LIMIT 12
            """)]

        out["purchases"] = q(cur, """
            SELECT count(*) FROM insider_transactions
            WHERE transaction_code = %s AND acquired_disposed = 'A'
        """, (PURCHASE_CODE,))[0][0]

        out["purchases_with_price"] = q(cur, """
            SELECT count(*) FROM insider_transactions
            WHERE transaction_code = %s AND acquired_disposed = 'A'
              AND price_per_share IS NOT NULL AND price_per_share > 0
              AND shares IS NOT NULL AND shares > 0
        """, (PURCHASE_CODE,))[0][0]

        out["coverage_by_year"] = [
            {"year": int(y), "rows": n, "purchases": p, "issuers": i}
            for y, n, p, i in q(cur, """
                SELECT EXTRACT(YEAR FROM occurred_at)::int AS y,
                       count(*),
                       count(*) FILTER (WHERE transaction_code = 'P'
                                          AND acquired_disposed = 'A'),
                       count(DISTINCT issuer_cik)
                FROM insider_transactions
                GROUP BY 1 ORDER BY 1
            """)]

        # 10b5-1: structured evidence and footnote-derived evidence are
        # different things and are reported apart.
        r = q(cur, """
            SELECT count(*) FILTER (WHERE is_10b5_1 IS NOT NULL),
                   count(*) FILTER (WHERE is_10b5_1 IS TRUE),
                   count(*) FILTER (WHERE is_10b5_1_from_footnote IS TRUE),
                   count(*) FILTER (WHERE is_10b5_1 IS NULL)
            FROM insider_transactions
            WHERE transaction_code = 'P' AND acquired_disposed = 'A'
        """)[0]
        out["purchases_10b5_1"] = {
            "flag_present": r[0], "flag_true": r[1],
            "from_footnote": r[2], "flag_absent": r[3]}

        # Acceptance timestamps: how many rows lean on the end-of-day fallback,
        # which is the conservative substitute stored when EDGAR omitted one.
        out["knowable_at_is_end_of_day"] = q(cur, """
            SELECT count(*) FROM insider_transactions
            WHERE knowable_at::time = TIME '23:59:59'
        """)[0][0]

        out["role_mix_purchases"] = q(cur, """
            SELECT count(*) FILTER (WHERE is_officer),
                   count(*) FILTER (WHERE is_director),
                   count(*) FILTER (WHERE is_ten_percent_owner)
            FROM insider_transactions
            WHERE transaction_code = 'P' AND acquired_disposed = 'A'
        """)[0]

        # Survivorship: are issuers present that no longer trade? Compared
        # against whatever security master is loaded, not assumed.
        try:
            out["issuer_ticker_coverage"] = q(cur, """
                SELECT count(*) FILTER (WHERE trading_symbol IS NOT NULL),
                       count(*)
                FROM issuers
            """)[0]
        except Exception as exc:               # noqa: BLE001
            out["issuer_ticker_coverage"] = f"unavailable: {exc}"

    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
