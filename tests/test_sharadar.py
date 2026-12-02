"""Vendor price adapter against mocked vendor files.

Every fixture here is a way the vendor's ticker-keyed rows can corrupt security
identity if resolved carelessly. The adapter's job is to make each one a
non-event.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from marketlab.prices.base import DataGrade, DelistingReason
from marketlab.prices.sharadar import PriceConvention, SharadarProvider
from marketlab.prices.sizing import SizeBasis, SizeUnavailable

TICKERS_HEADER = "permaticker,ticker,name,exchange,isdelisted,siccode,firstpricedate,lastpricedate\n"
SEP_HEADER = "ticker,date,open,high,low,close,volume,closeadj,closeunadj\n"
DAILY_HEADER = "ticker,date,marketcap,ev,pb\n"
ACTIONS_HEADER = "date,action,ticker,name,value,permaticker\n"


@pytest.fixture
def vendor(tmp_path):
    """A small but adversarial vendor export.

    100001 RENAMER  traded as OLDT until 2015-06-30, then NEWT   (ticker change)
    100002 DEADCO   traded as ZOMB until 2012-03-15, then gone   (delisted)
    100003 REUSER   took over the ticker ZOMB from 2016-01-04    (reused ticker)
    100004 NOCAP    trades, but has no market-cap rows           (missing size)
    """
    t = tmp_path / "tickers.csv"
    t.write_text(TICKERS_HEADER + "".join([
        "100001,OLDT,Renamer Inc,NASDAQ,N,3674,2010-01-04,2015-06-30\n",
        "100001,NEWT,Renamer Inc,NASDAQ,N,3674,2015-07-01,2024-12-31\n",
        "100002,ZOMB,Deadco Inc,NYSE,Y,2834,2009-01-05,2012-03-15\n",
        "100003,ZOMB,Reuser Corp,NASDAQ,N,7372,2016-01-04,2024-12-31\n",
        "100004,NOCAP,Nocap Ltd,NYSE,N,1311,2010-01-04,2024-12-31\n",
    ]), encoding="utf-8")

    s = tmp_path / "sep.csv"
    s.write_text(SEP_HEADER + "".join([
        # RENAMER under its old ticker, then its new one
        "OLDT,2015-06-24,10,10.5,9.5,10.0,1000,9.00,10.0\n",
        "OLDT,2015-06-30,11,11.5,10.5,11.0,1100,9.90,11.0\n",
        "NEWT,2015-07-01,11,11.5,10.5,11.2,1200,10.08,11.2\n",
        "NEWT,2015-07-08,12,12.5,11.5,12.0,1300,10.80,12.0\n",
        # DEADCO, before its delisting
        "ZOMB,2012-03-14,2.0,2.1,1.9,2.0,500,2.00,2.0\n",
        "ZOMB,2012-03-15,1.0,1.1,0.9,1.0,900,1.00,1.0\n",
        # REUSER, same string, four years later, unrelated company
        "ZOMB,2016-01-06,50,51,49,50.0,2000,50.00,50.0\n",
        "ZOMB,2016-01-13,52,53,51,52.0,2100,52.00,52.0\n",
        # NOCAP
        "NOCAP,2020-01-08,20,21,19,20.0,700,20.00,20.0\n",
        # a duplicated row
        "NOCAP,2020-01-08,20,21,19,20.0,700,20.00,20.0\n",
        # a row whose ticker matches nothing on that date
        "GHOST,2013-05-01,1,1,1,1.0,1,1.00,1.0\n",
    ]), encoding="utf-8")

    d = tmp_path / "daily.csv"
    d.write_text(DAILY_HEADER + "".join([
        "OLDT,2015-06-24,150.5,160,2.0\n",
        "NEWT,2015-07-08,175.25,180,2.1\n",
        "ZOMB,2012-03-14,12.0,20,0.5\n",
        "ZOMB,2016-01-06,900.0,950,4.0\n",
    ]), encoding="utf-8")

    a = tmp_path / "actions.csv"
    a.write_text(ACTIONS_HEADER + "".join([
        # An action name the adapter maps. An earlier fixture used a name the
        # adapter never maps -- so the test passed against an invented verb.
        "2012-03-15,bankruptcyliquidation,ZOMB,Deadco Inc,,100002\n",
    ]), encoding="utf-8")

    return t, s, d, a


@pytest.fixture
def provider(vendor):
    t, s, d, a = vendor
    return SharadarProvider(t, s, d, a)


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------

def test_permaticker_is_the_security_id(provider):
    assert set(provider._securities) == {"100001", "100002", "100003", "100004"}
    assert provider.security("100001").security_id == "100001"


def test_ticker_change_keeps_one_security(provider):
    """OLDT -> NEWT is one company. Keying on ticker would split it into two
    securities with truncated histories."""
    bars = provider.bars("100001", date(2015, 1, 1), date(2015, 12, 31))
    assert len(bars) == 4
    assert all(b.security_id == "100001" for b in bars)
    assert [b.day for b in bars] == [date(2015, 6, 24), date(2015, 6, 30),
                                     date(2015, 7, 1), date(2015, 7, 8)]


def test_reused_ticker_does_not_merge_two_companies(provider):
    """ZOMB is Deadco until 2012 and Reuser from 2016. Keying on ticker would
    splice another firm's returns into Deadco's history."""
    dead = provider.bars("100002", date(2000, 1, 1), date(2024, 12, 31))
    reuser = provider.bars("100003", date(2000, 1, 1), date(2024, 12, 31))
    assert [b.day for b in dead] == [date(2012, 3, 14), date(2012, 3, 15)]
    assert [b.day for b in reuser] == [date(2016, 1, 6), date(2016, 1, 13)]
    assert not (set(b.day for b in dead) & set(b.day for b in reuser))


def test_resolution_is_date_dependent(provider):
    assert provider.resolve("ZOMB", date(2012, 3, 14)) == "100002"
    assert provider.resolve("ZOMB", date(2016, 1, 6)) == "100003"
    # In the gap the string belongs to nobody.
    assert provider.resolve("ZOMB", date(2014, 1, 6)) is None


def test_unattributable_rows_are_dropped_not_guessed(provider):
    """A row we cannot attribute must not attach to whichever security holds the
    string today."""
    for sid in provider._securities:
        assert all(b.day != date(2013, 5, 1) for b in provider._bars[sid])


def test_duplicate_vendor_rows_are_collapsed(provider):
    bars = provider.bars("100004", date(2020, 1, 1), date(2020, 12, 31))
    assert len(bars) == 1


def test_overlapping_master_claims_are_refused(tmp_path):
    """Two securities claiming one ticker on the same date means an inconsistent
    master. Picking one would merge them, so we drop the row."""
    t = tmp_path / "t.csv"
    t.write_text(TICKERS_HEADER +
                 "1,DUPE,A Inc,NYSE,N,3674,2010-01-04,2020-01-01\n"
                 "2,DUPE,B Inc,NYSE,N,3674,2015-01-04,2024-01-01\n", encoding="utf-8")
    s = tmp_path / "s.csv"
    s.write_text(SEP_HEADER + "DUPE,2016-01-06,1,1,1,1.0,1,1.00,1.0\n", encoding="utf-8")
    d = tmp_path / "d.csv"
    d.write_text(DAILY_HEADER, encoding="utf-8")
    p = SharadarProvider(t, s, d)
    assert p.resolve("DUPE", date(2016, 1, 6)) is None
    assert not p.bars("1", date(2016, 1, 1), date(2016, 12, 31))
    assert not p.bars("2", date(2016, 1, 1), date(2016, 12, 31))


# ---------------------------------------------------------------------------
# Universe
# ---------------------------------------------------------------------------

def test_universe_includes_delisted_firms_before_they_delist(provider):
    ids = {s.security_id for s in provider.universe_asof(date(2012, 3, 14))}
    assert "100002" in ids


def test_universe_excludes_firms_after_delisting_and_before_listing(provider):
    later = {s.security_id for s in provider.universe_asof(date(2018, 1, 3))}
    assert "100002" not in later
    earlier = {s.security_id for s in provider.universe_asof(date(2011, 1, 5))}
    assert "100003" not in earlier


# ---------------------------------------------------------------------------
# Returns and conventions
# ---------------------------------------------------------------------------

def test_bar_close_is_always_the_traded_price(vendor):
    """Whatever the return convention, Bar.close is what you could have traded
    at. Execution and ADV must never see a synthetic price."""
    t, s, d, a = vendor
    for conv in PriceConvention:
        p = SharadarProvider(t, s, d, a, convention=conv)
        bar = p.bars("100001", date(2015, 6, 24), date(2015, 6, 24))[0]
        assert bar.close == Decimal("10.0"), conv


def test_total_return_series_uses_closeadj(vendor):
    t, s, d, a = vendor
    p = SharadarProvider(t, s, d, a, convention=PriceConvention.TOTAL)
    bar = p.bars("100001", date(2015, 6, 24), date(2015, 6, 24))[0]
    assert bar.adjusted_close == Decimal("9.00")


def test_price_return_series_uses_close(vendor):
    t, s, d, a = vendor
    p = SharadarProvider(t, s, d, a, convention=PriceConvention.PRICE)
    bar = p.bars("100001", date(2015, 6, 24), date(2015, 6, 24))[0]
    assert bar.adjusted_close == Decimal("10.0")
    assert bar.adj_factor == Decimal(1)


def test_dollar_volume_uses_the_traded_price_not_the_adjusted_one(vendor):
    """A dividend-adjusted close against a split-adjusted share count is not a
    dollar amount that ever changed hands."""
    t, s, d, a = vendor
    p = SharadarProvider(t, s, d, a, convention=PriceConvention.TOTAL)
    bar = p.bars("100001", date(2015, 6, 24), date(2015, 6, 24))[0]
    assert bar.dollar_volume == Decimal("10.0") * 1000
    assert bar.dollar_volume != bar.adjusted_close * 1000


def test_convention_is_recorded_in_the_provider_name(vendor):
    """The oracle comparison needs a total-return series, as CRSP `ret` is. Which series
    produced a number must travel with it."""
    t, s, d, a = vendor
    assert "total" in SharadarProvider(t, s, d, a).name
    assert "price" in SharadarProvider(t, s, d, a,
                                       convention=PriceConvention.PRICE).name


def test_adj_factor_maps_traded_onto_the_return_series(vendor):
    """One direction only. The providers once disagreed on this and the
    resulting dollar_volume mixed two scales."""
    t, s, d, a = vendor
    p = SharadarProvider(t, s, d, a, convention=PriceConvention.TOTAL)
    bar = p.bars("100001", date(2015, 6, 24), date(2015, 6, 24))[0]
    assert bar.close * bar.adj_factor == bar.adjusted_close == Decimal("9.00")


# ---------------------------------------------------------------------------
# Market cap
# ---------------------------------------------------------------------------

def test_market_cap_is_historical_basis_and_scaled_from_millions(provider):
    m = provider.market_cap_at("100001", date(2015, 6, 24))
    assert m is not None
    assert m.basis is SizeBasis.HISTORICAL
    assert m.grade is DataGrade.RESEARCH
    assert m.value == Decimal("150500000")     # 150.5 USD millions
    assert m.as_of == date(2015, 6, 24)
    assert m.staleness_days == 0


def test_market_cap_follows_the_security_across_a_ticker_change(provider):
    """The market-cap row is filed under NEWT; it belongs to permaticker 100001."""
    m = provider.market_cap_at("100001", date(2015, 7, 8))
    assert m is not None and m.value == Decimal("175250000")


def test_market_cap_carries_forward_with_staleness_recorded(provider):
    m = provider.market_cap_at("100001", date(2015, 7, 20))
    assert m is not None
    assert m.as_of == date(2015, 7, 8)
    assert m.staleness_days == 12


def test_market_cap_absent_before_first_observation(provider):
    assert provider.market_cap_at("100001", date(2010, 1, 4)) is None


def test_missing_market_cap_returns_none(provider):
    assert provider.market_cap_at("100004", date(2020, 1, 8)) is None


def test_require_market_cap_raises_for_missing(provider):
    with pytest.raises(SizeUnavailable):
        provider.require_market_cap_at("100004", date(2020, 1, 8))


def test_market_cap_does_not_leak_across_a_reused_ticker(provider):
    """ZOMB's 2016 market cap belongs to Reuser, not to bankrupt Deadco."""
    assert provider.market_cap_at("100002", date(2016, 1, 6)) is None
    reuser = provider.market_cap_at("100003", date(2016, 1, 6))
    assert reuser is not None and reuser.value == Decimal("900000000")


# ---------------------------------------------------------------------------
# Delistings
# ---------------------------------------------------------------------------

def test_delisting_status_date_and_reason_are_separate(provider):
    dead = provider.security("100002")
    assert dead.is_delisted
    assert dead.delisted_on == date(2012, 3, 15)
    assert dead.delisting_reason is DelistingReason.BANKRUPTCY


def test_observed_delisting_return_is_never_supplied(provider):
    """A reason is not a return. The adapter supplies no economic terminal value, so the
    Shumway layer must not be bypassed."""
    assert provider.security("100002").observed_delisting_return is None
    assert provider.has_delisting_returns is False


def test_shumway_imputation_engages_downstream(provider):
    dead = provider.security("100002")
    dr = provider.delisting_return_for(dead)
    assert dr.is_imputed
    assert dr.value == Decimal("-0.30")           # NYSE
    assert dr.reason is DelistingReason.BANKRUPTCY


def test_live_security_is_not_marked_delisted(provider):
    assert provider.security("100003").delisted_on is None


def test_without_actions_reason_is_unknown_not_invented(tmp_path, vendor):
    t, s, d, _ = vendor
    p = SharadarProvider(t, s, d)          # no actions file
    dead = p.security("100002")
    assert dead.is_delisted
    assert dead.delisting_reason is DelistingReason.UNKNOWN
    # UNKNOWN is not performance-related, so nothing is imputed.
    assert p.delisting_return_for(dead).value is None


def test_grade_is_research(provider):
    assert provider.grade is DataGrade.RESEARCH
