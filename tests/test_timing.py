"""Market calendar and the knowable_at -> tradable_from rules.

Every test here encodes a specific way a backtest fabricates return. The
16:15-release case is the one that matters most: pretending an after-hours
announcement was bought at that afternoon's close is the single most common
source of fake edge in retail earnings backtests.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from marketlab import timing
from marketlab.timing import EASTERN, Session


def et(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=EASTERN)


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("d", [
    date(2024, 1, 1),    # New Year's Day
    date(2024, 1, 15),   # MLK
    date(2024, 2, 19),   # Washington's Birthday
    date(2024, 3, 29),   # Good Friday
    date(2024, 5, 27),   # Memorial Day
    date(2024, 6, 19),   # Juneteenth
    date(2024, 7, 4),    # Independence Day
    date(2024, 9, 2),    # Labor Day
    date(2024, 11, 28),  # Thanksgiving
    date(2024, 12, 25),  # Christmas
])
def test_2024_holidays_are_closed(d):
    assert not timing.is_trading_day(d)


def test_good_friday_tracks_easter():
    assert date(2025, 4, 18) in timing.holidays(2025)
    assert date(2026, 4, 3) in timing.holidays(2026)


def test_saturday_holiday_observed_on_friday():
    # 4 July 2026 is a Saturday; the NYSE closes Friday 3 July.
    assert date(2026, 7, 3) in timing.holidays(2026)


def test_sunday_holiday_observed_on_monday():
    # 4 July 2027 falls on a Sunday; observed Monday 5 July.
    assert date(2027, 7, 5) in timing.holidays(2027)


def test_new_years_on_saturday_does_not_close_the_prior_friday():
    """The Saturday->Friday rule has an exception for 1 January: the preceding
    Friday belongs to the prior year and the market stays open."""
    assert date(2022, 1, 1).weekday() == 5
    assert date(2021, 12, 31) not in timing.holidays(2022)
    assert timing.is_trading_day(date(2021, 12, 31))


def test_juneteenth_only_from_2022():
    assert date(2021, 6, 18) not in timing.holidays(2021)
    assert date(2022, 6, 20) in timing.holidays(2022)


def test_mlk_not_observed_before_1998():
    assert timing.is_trading_day(date(1997, 1, 20))
    assert not timing.is_trading_day(date(1998, 1, 19))


def test_ad_hoc_closures():
    assert not timing.is_trading_day(date(2001, 9, 11))
    assert not timing.is_trading_day(date(2012, 10, 30))  # Sandy
    assert not timing.is_trading_day(date(2018, 12, 5))   # Bush funeral


# ---------------------------------------------------------------------------
# Session classification
# ---------------------------------------------------------------------------

def test_session_boundaries():
    assert timing.classify_session(et(2024, 5, 1, 7, 0)) is Session.PREMARKET
    assert timing.classify_session(et(2024, 5, 1, 9, 29)) is Session.PREMARKET
    assert timing.classify_session(et(2024, 5, 1, 9, 30)) is Session.INTRADAY
    assert timing.classify_session(et(2024, 5, 1, 15, 59)) is Session.INTRADAY
    assert timing.classify_session(et(2024, 5, 1, 16, 0)) is Session.AFTERHOURS
    assert timing.classify_session(et(2024, 5, 1, 20, 0)) is Session.AFTERHOURS


def test_early_close_shifts_afterhours_boundary():
    friday_after_thanksgiving = date(2024, 11, 29)
    assert friday_after_thanksgiving in timing.early_closes(2024)
    assert timing.classify_session(et(2024, 11, 29, 13, 30)) is Session.AFTERHOURS
    assert timing.classify_session(et(2024, 11, 29, 12, 30)) is Session.INTRADAY


def test_weekend_is_afterhours():
    assert timing.classify_session(et(2024, 5, 4, 11, 0)) is Session.AFTERHOURS


def test_naive_instant_rejected():
    with pytest.raises(ValueError):
        timing.classify_session(datetime(2024, 5, 1, 10, 0))


# ---------------------------------------------------------------------------
# The entry rule
# ---------------------------------------------------------------------------

def test_afterhours_release_is_not_tradable_at_that_days_close():
    """The canonical fake-edge bug. A 16:15 announcement bought at the 16:00
    close is fifteen minutes of free money that never existed."""
    assert timing.next_open_after(et(2024, 5, 1, 16, 15)) == et(2024, 5, 2, 9, 30)


def test_premarket_release_is_tradable_at_the_same_days_open():
    assert timing.next_open_after(et(2024, 5, 1, 7, 0)) == et(2024, 5, 1, 9, 30)


def test_intraday_release_waits_for_the_next_open():
    """Deliberately conservative: a 10:00 release really is tradable at 10:01,
    but a daily-bar backtest cannot demonstrate that fill."""
    assert timing.next_open_after(et(2024, 5, 1, 10, 0)) == et(2024, 5, 2, 9, 30)


def test_friday_afterhours_skips_the_weekend():
    assert timing.next_open_after(et(2024, 5, 3, 17, 0)) == et(2024, 5, 6, 9, 30)


def test_release_before_a_holiday_skips_it():
    # Wednesday 3 July 2024 after hours; 4 July closed; next open is Friday.
    assert timing.next_open_after(et(2024, 7, 3, 16, 30)) == et(2024, 7, 5, 9, 30)


def test_exactly_at_open_waits_for_the_next_session():
    """09:30:00 is not before the open, so it is not fillable at that open."""
    assert timing.next_open_after(et(2024, 5, 1, 9, 30)) == et(2024, 5, 2, 9, 30)


def test_utc_input_is_converted_not_assumed():
    """A 20:15 UTC release in May is 16:15 ET -- after hours, next open. Reading
    it as 20:15 ET would give the same answer; reading it as ET in December
    would not. The conversion must be real."""
    from datetime import timezone
    utc = datetime(2024, 5, 1, 20, 15, tzinfo=timezone.utc)
    assert timing.next_open_after(utc) == et(2024, 5, 2, 9, 30)


def test_dst_boundary_release():
    """8 March 2026 is the spring-forward Sunday. A 13:30 UTC release on Monday
    9 March is 09:30 EDT -- exactly the open, so the next session."""
    from datetime import timezone
    utc = datetime(2026, 3, 9, 13, 30, tzinfo=timezone.utc)
    assert timing.next_open_after(utc) == et(2026, 3, 10, 9, 30)


# ---------------------------------------------------------------------------
# Horizons
# ---------------------------------------------------------------------------

def test_trading_days_are_not_calendar_days():
    """+20 trading days is about 28 calendar days. Conflating them overstates
    holding-period returns by roughly 40%."""
    assert timing.trading_days_between(date(2024, 5, 1), date(2024, 5, 8)) == 5
    assert timing.add_trading_days(date(2024, 5, 1), 5) == date(2024, 5, 8)


def test_add_trading_days_skips_holidays():
    assert timing.add_trading_days(date(2024, 7, 3), 1) == date(2024, 7, 5)


def test_negative_horizon_rejected():
    with pytest.raises(ValueError):
        timing.add_trading_days(date(2024, 5, 1), -1)
