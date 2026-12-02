"""Market calendar and the knowable_at -> tradable_from rules.

The doctrine, stated once so it is not re-litigated at every call site:

    Being late costs return. Being early fabricates it.

Every rule here errs late. An intraday release at 10:00 is treated as tradable
at the NEXT session's open, not at 10:01, because the backtester works on daily
bars and there is no honest intraday fill to claim. That deliberately throws away
real return. It is the right trade: a strategy that only works when you assume a
fill you cannot demonstrate is not a strategy.

When an intraday price source lands, relax this in ONE place -- here -- and
re-run the calibration suite to see how much of the measured edge was actually
the assumption.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from enum import Enum
from functools import lru_cache

from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")

MARKET_OPEN = time(9, 30)
MARKET_CLOSE = time(16, 0)
EARLY_CLOSE = time(13, 0)


class Session(str, Enum):
    PREMARKET = "premarket"
    INTRADAY = "intraday"
    AFTERHOURS = "afterhours"
    UNKNOWN = "unknown"


# NYSE closures that no rule generates: national days of mourning, disasters.
AD_HOC_CLOSURES: frozenset[date] = frozenset({
    date(2001, 9, 11), date(2001, 9, 12), date(2001, 9, 13), date(2001, 9, 14),
    date(2004, 6, 11),                       # Reagan funeral
    date(2007, 1, 2),                        # Ford funeral
    date(2012, 10, 29), date(2012, 10, 30),  # Hurricane Sandy
    date(2018, 12, 5),                       # G.H.W. Bush funeral
    date(2025, 1, 9),                        # Carter funeral
})


def _easter(year: int) -> date:
    """Anonymous Gregorian algorithm. Needed only for Good Friday, which is the
    one NYSE holiday with no fixed or nth-weekday rule."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l) // 433
    month, day = divmod(h + l - 7 * m + 90, 25)
    day = (h + l - 7 * m + 33 * month + 19) % 32
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-th `weekday` (Mon=0) of a month. n = -1 means the last one."""
    if n > 0:
        first = date(year, month, 1)
        offset = (weekday - first.weekday()) % 7
        return first + timedelta(days=offset + 7 * (n - 1))
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    last = nxt - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _observed(d: date) -> date | None:
    """NYSE shifts a Saturday holiday to Friday and a Sunday holiday to Monday.

    The Saturday rule has an exception the naive version gets wrong: when 1
    January falls on a Saturday the market does NOT close the preceding Friday,
    because that Friday is in the prior year.
    """
    if d.weekday() == 5:
        if d.month == 1 and d.day == 1:
            return None
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


@lru_cache(maxsize=256)
def holidays(year: int) -> frozenset[date]:
    """NYSE full-day closures for a calendar year."""
    out: set[date] = set()
    for d in (
        date(year, 1, 1),                              # New Year's Day
        _nth_weekday(year, 1, 0, 3),                   # MLK Day (from 1998)
        _nth_weekday(year, 2, 0, 3),                   # Washington's Birthday
        _easter(year) - timedelta(days=2),             # Good Friday
        _nth_weekday(year, 5, 0, -1),                  # Memorial Day
        date(year, 6, 19) if year >= 2022 else None,   # Juneteenth
        date(year, 7, 4),                              # Independence Day
        _nth_weekday(year, 9, 0, 1),                   # Labor Day
        _nth_weekday(year, 11, 3, 4),                  # Thanksgiving
        date(year, 12, 25),                            # Christmas
    ):
        if d is None:
            continue
        obs = _observed(d)
        if obs is not None:
            out.add(obs)
    # MLK Day was not observed by the NYSE before 1998.
    if year < 1998:
        out.discard(_nth_weekday(year, 1, 0, 3))
    return frozenset(out | {c for c in AD_HOC_CLOSURES if c.year == year})


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year)


def next_trading_day(d: date) -> date:
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d


@lru_cache(maxsize=256)
def early_closes(year: int) -> frozenset[date]:
    """1pm ET closes: the day after Thanksgiving, and Christmas Eve when it falls
    on a weekday. Matters only for classifying a release as intraday vs after
    hours, which is a diagnostic -- the entry rule does not depend on it."""
    out = {_nth_weekday(year, 11, 3, 4) + timedelta(days=1)}
    eve = date(year, 12, 24)
    if eve.weekday() < 5:
        out.add(eve)
    return frozenset(d for d in out if is_trading_day(d))


def close_time(d: date) -> time:
    return EARLY_CLOSE if d in early_closes(d.year) else MARKET_CLOSE


def classify_session(instant: datetime) -> Session:
    """Which session a public-disclosure instant falls in, in Eastern time."""
    if instant.tzinfo is None:
        raise ValueError("instant must be timezone-aware")
    et = instant.astimezone(EASTERN)
    if not is_trading_day(et.date()):
        return Session.AFTERHOURS
    if et.time() < MARKET_OPEN:
        return Session.PREMARKET
    if et.time() < close_time(et.date()):
        return Session.INTRADAY
    return Session.AFTERHOURS


def next_open_after(instant: datetime) -> datetime:
    """Earliest session open at which a decision made at `instant` is fillable.

    A premarket release is tradable at that same day's open. Everything else --
    intraday, after hours, weekend, holiday -- waits for the next session open.

    The intraday case is the deliberate conservatism: a 10:00 release is
    genuinely tradable at 10:01, and we give that up rather than claim a fill
    from a daily bar we cannot verify.
    """
    if instant.tzinfo is None:
        raise ValueError("instant must be timezone-aware")
    et = instant.astimezone(EASTERN)
    day = et.date()
    if is_trading_day(day) and et.time() < MARKET_OPEN:
        target = day
    else:
        target = next_trading_day(day)
    return datetime.combine(target, MARKET_OPEN, tzinfo=EASTERN)


def trading_days_between(start: date, end: date) -> int:
    """Session count in [start, end). Used for +1/+5/+20/+60 horizons, which are
    trading days, not calendar days -- a distinction worth roughly 40%."""
    if end < start:
        raise ValueError("end must not precede start")
    n, d = 0, start
    while d < end:
        if is_trading_day(d):
            n += 1
        d += timedelta(days=1)
    return n


def add_trading_days(d: date, n: int) -> date:
    if n < 0:
        raise ValueError("n must be non-negative")
    for _ in range(n):
        d = next_trading_day(d)
    return d
