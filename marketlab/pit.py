"""The point-in-time read layer. The ONLY sanctioned data access for research code.

Everything here takes an `as_of` and returns rows that were knowable strictly
before it. There is no parameter, no view, and no dataclass field that can hand
back occurred_at, so the classic look-ahead mistake is not something you have to
remember to avoid -- there is no expression that commits it.

Rules this module enforces:

  1. as_of is mandatory and timezone-aware. A naive datetime is rejected rather
     than assumed to be UTC, because "assumed UTC" is a five-hour look-ahead for
     anyone thinking in US market time.

  2. Reads use `knowable_at < as_of`, strictly. A filing accepted at exactly the
     decision instant is not usable at that instant.

  3. No raw SQL passthrough. If research code needs a new query it gets a new
     function here, reviewed once, rather than an escape hatch used everywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal


class LookaheadError(RuntimeError):
    """Raised when a caller asks for something that would leak the future."""


def _check_asof(as_of: datetime) -> datetime:
    if not isinstance(as_of, datetime):
        raise LookaheadError(f"as_of must be a datetime, got {type(as_of).__name__}")
    if as_of.tzinfo is None or as_of.tzinfo.utcoffset(as_of) is None:
        raise LookaheadError(
            "as_of must be timezone-aware. A naive timestamp silently becomes a "
            "look-ahead of up to a day depending on who interprets it.")
    return as_of


@dataclass(frozen=True)
class InsiderBuy:
    """One open-market insider purchase, as knowable at some as_of.

    Note what is not here: no transaction date, no filing date. If you find
    yourself wanting one, you are about to write a look-ahead bug.
    """
    id: int
    issuer_cik: int
    trading_symbol: str | None
    owner_cik: int
    knowable_at: datetime
    shares: Decimal | None
    price_per_share: Decimal | None
    notional: Decimal | None
    is_director: bool | None
    is_officer: bool | None
    is_ten_percent_owner: bool | None
    officer_title: str | None
    is_10b5_1: bool | None
    is_10b5_1_from_footnote: bool


@dataclass(frozen=True)
class ClusterEvent:
    id: int
    issuer_cik: int
    trading_symbol: str | None
    cluster_knowable_at: datetime
    window_days: int
    distinct_insiders: int
    opportunistic_insiders: int
    total_notional: Decimal | None


_BUY_COLUMNS = """
    id, issuer_cik, trading_symbol, owner_cik, knowable_at, shares,
    price_per_share, notional, is_director, is_officer, is_ten_percent_owner,
    officer_title, is_10b5_1, is_10b5_1_from_footnote
"""


def insider_buys(conn, *, as_of: datetime, since: datetime | None = None,
                 issuer_cik: int | None = None,
                 exclude_10b5_1: bool = True,
                 min_notional: Decimal | float | None = None) -> list[InsiderBuy]:
    """Open-market insider purchases knowable strictly before `as_of`.

    exclude_10b5_1 drops rows the filer flagged as plan trades. It deliberately
    does NOT drop rows where the flag is NULL: before ~Aug 2022 the checkbox did
    not exist, and treating unknown as plan-driven would delete two decades of
    usable history. Rows whose flag came from footnote prose are dropped too --
    that inference is too weak to condition on in either direction.
    """
    _check_asof(as_of)
    clauses = ["knowable_at < %(as_of)s"]
    params: dict = {"as_of": as_of}

    if since is not None:
        _check_asof(since)
        if since >= as_of:
            raise LookaheadError(f"since ({since}) must be before as_of ({as_of})")
        clauses.append("knowable_at >= %(since)s")
        params["since"] = since
    if issuer_cik is not None:
        clauses.append("issuer_cik = %(issuer_cik)s")
        params["issuer_cik"] = issuer_cik
    if exclude_10b5_1:
        clauses.append("COALESCE(is_10b5_1, false) = false")
        clauses.append("is_10b5_1_from_footnote = false")
    if min_notional is not None:
        clauses.append("shares * price_per_share >= %(min_notional)s")
        params["min_notional"] = Decimal(str(min_notional))

    sql = (f"SELECT {_BUY_COLUMNS} FROM pit_open_market_buys "
           f"WHERE {' AND '.join(clauses)} ORDER BY knowable_at")
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [InsiderBuy(*row) for row in cur.fetchall()]


def cluster_events(conn, *, as_of: datetime, since: datetime | None = None,
                   min_insiders: int = 2,
                   min_opportunistic: int = 0) -> list[ClusterEvent]:
    """Cluster-buy events knowable strictly before `as_of`."""
    _check_asof(as_of)
    clauses = ["cluster_knowable_at < %(as_of)s", "distinct_insiders >= %(min_insiders)s",
               "opportunistic_insiders >= %(min_opp)s"]
    params: dict = {"as_of": as_of, "min_insiders": min_insiders,
                    "min_opp": min_opportunistic}
    if since is not None:
        _check_asof(since)
        clauses.append("cluster_knowable_at >= %(since)s")
        params["since"] = since

    sql = ("SELECT id, issuer_cik, trading_symbol, cluster_knowable_at, window_days, "
           "distinct_insiders, opportunistic_insiders, total_notional "
           "FROM pit_cluster_events "
           f"WHERE {' AND '.join(clauses)} ORDER BY cluster_knowable_at")
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [ClusterEvent(*row) for row in cur.fetchall()]


def insider_class(conn, owner_cik: int, issuer_cik: int, *, as_of: datetime) -> str:
    """Cohen-Malloy-Pomorski class in force at `as_of`: routine / opportunistic /
    unclassified. Returns 'unclassified' when nothing has been computed yet."""
    _check_asof(as_of)
    with conn.cursor() as cur:
        cur.execute("""
            SELECT class FROM insider_classifications
            WHERE owner_cik = %s AND issuer_cik = %s AND effective_from <= %s
            ORDER BY effective_from DESC LIMIT 1
        """, (owner_cik, issuer_cik, as_of))
        row = cur.fetchone()
    return row[0] if row else "unclassified"


def trading_day_after(as_of: datetime, *, lag: timedelta = timedelta(0)) -> datetime:
    """Earliest instant a decision made at `as_of` could actually be executed.

    Not a calendar helper -- an honesty helper. Even a filing accepted at 09:31
    cannot be traded at 09:31 by a nightly pipeline that scans at 21:00. Research
    code should push signals through this before joining to prices, and the real
    market-calendar version lands with the price loader.
    """
    _check_asof(as_of)
    return as_of + lag
