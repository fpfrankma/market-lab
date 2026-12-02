"""Historical size measurements and the basis guard.

The failure under test: Norgate's fundamentals are last-reported only, so
`sharesoutstanding` is a current field. Asking it for a 1995 share count returns
today's, and a 1995 size sort built on today's share counts is partly a sort on
which firms grew afterwards -- look-ahead arriving through the size door.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from marketlab.prices.base import Bar, DataGrade
from marketlab.prices.sizing import (
    Measurement, SizeBasis, SizeProvider, SizeUnavailable,
)


class FakeProvider(SizeProvider):
    """Configurable stand-in exercising each basis."""

    def __init__(self, measurement=None, market_cap=None, close=Decimal("50")):
        self._m = measurement
        self._mc = market_cap
        self._close = close

    def _raw_shares_outstanding(self, security_id, day):
        return self._m

    def _raw_market_cap(self, security_id, day):
        return self._mc

    def bars(self, security_id, start, end):
        if self._close is None:
            return []
        return [Bar(security_id, end, None, None, None, self._close, 1000)]


def measurement(basis, value="1000000", as_of=date(1995, 6, 30), stale=None):
    return Measurement(value=Decimal(value), basis=basis, as_of=as_of,
                       grade=DataGrade.RESEARCH, source="fake",
                       staleness_days=stale)


# ---------------------------------------------------------------------------
# The core rule
# ---------------------------------------------------------------------------

def test_current_only_shares_never_answer_a_historical_question():
    """The Norgate case. No flag overrides this."""
    p = FakeProvider(measurement(SizeBasis.CURRENT_ONLY))
    assert p.shares_outstanding_at("X", date(1995, 6, 30)) is None


def test_historical_shares_are_returned():
    p = FakeProvider(measurement(SizeBasis.HISTORICAL))
    m = p.shares_outstanding_at("X", date(1995, 6, 30))
    assert m is not None and m.usable_historically
    assert m.value == Decimal("1000000")


def test_market_cap_is_not_derived_from_current_only_shares():
    """Price is historical, shares would not be, and the product is neither."""
    p = FakeProvider(measurement(SizeBasis.CURRENT_ONLY))
    assert p.market_cap_at("X", date(1995, 6, 30)) is None


def test_market_cap_derived_from_historical_shares_and_close():
    p = FakeProvider(measurement(SizeBasis.HISTORICAL), close=Decimal("50"))
    m = p.market_cap_at("X", date(1995, 6, 30))
    assert m is not None
    assert m.value == Decimal("50000000")
    assert m.basis is SizeBasis.HISTORICAL
    assert "price" in m.source


def test_direct_market_cap_is_used_when_supplied():
    """A provider that supplies market cap directly needs no derivation."""
    p = FakeProvider(market_cap=measurement(SizeBasis.HISTORICAL, "7500000"))
    m = p.market_cap_at("X", date(1999, 3, 31))
    assert m is not None and m.value == Decimal("7500000")


def test_current_only_direct_market_cap_is_also_refused():
    p = FakeProvider(market_cap=measurement(SizeBasis.CURRENT_ONLY, "7500000"))
    assert p.market_cap_at("X", date(1999, 3, 31)) is None


def test_proxy_basis_is_not_admissible_historically():
    """Dollar volume correlates with market equity. It is not market equity, and
    a Hou size split built on it is a different sort."""
    p = FakeProvider(measurement(SizeBasis.PROXY))
    assert p.shares_outstanding_at("X", date(1995, 6, 30)) is None
    assert SizeBasis.PROXY.admissible_historically is False


# ---------------------------------------------------------------------------
# Staleness
# ---------------------------------------------------------------------------

def test_reasonable_staleness_is_carried_forward():
    """A share count from last quarter's 10-Q is legitimate. Carrying forward is
    not the same as inventing."""
    p = FakeProvider(measurement(SizeBasis.HISTORICAL, stale=95))
    assert p.shares_outstanding_at("X", date(1995, 9, 30)) is not None


def test_excessive_staleness_is_refused():
    p = FakeProvider(measurement(SizeBasis.HISTORICAL, stale=400))
    assert p.shares_outstanding_at("X", date(1996, 6, 30)) is None


# ---------------------------------------------------------------------------
# Loud failure
# ---------------------------------------------------------------------------

def test_require_market_cap_raises_rather_than_degrading():
    """A silent None becomes a proxy sort further down, which is how a Hou size
    split quietly turns into a dollar-volume split."""
    p = FakeProvider(measurement(SizeBasis.CURRENT_ONLY))
    with pytest.raises(SizeUnavailable, match="point-in-time size sort"):
        p.require_market_cap_at("X", date(1995, 6, 30))


def test_require_market_cap_returns_when_available():
    p = FakeProvider(measurement(SizeBasis.HISTORICAL))
    assert p.require_market_cap_at("X", date(1995, 6, 30)).value == Decimal("50000000")


def test_missing_price_blocks_derivation():
    p = FakeProvider(measurement(SizeBasis.HISTORICAL), close=None)
    assert p.market_cap_at("X", date(1995, 6, 30)) is None


def test_provider_with_no_size_support_returns_none():
    """The default hooks say 'I cannot answer', not 'zero'."""
    class Bare(SizeProvider):
        def bars(self, security_id, start, end):
            return []
    assert Bare().shares_outstanding_at("X", date(2000, 1, 1)) is None
    assert Bare().market_cap_at("X", date(2000, 1, 1)) is None
