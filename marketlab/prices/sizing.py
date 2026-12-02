"""Historical size measurements, with provenance that cannot be bypassed.

THE FAILURE THIS PREVENTS
=========================

Norgate's own documentation states its fundamentals are last-reported values
only -- `sharesoutstanding` is a CURRENT field, not a time series. Ask it for a
1995 share count and, absent a guard, you get today's, which after thirty years
of buybacks, splits and issuance is not approximately right; it is a different
number about a different company.

Hou's size sorts and OpenSourceAP's `relrank(mve_c)` both rank firms by market
equity AT THE TIME. A current share count silently substituted into a 1995 sort
reshuffles the entire cross-section, and the resulting "large firm" portfolio is
partly a portfolio of firms that grew later -- which is exactly the look-ahead
the whole project is built to prevent, arriving through the size door instead of
the date door.

So `Measurement` carries a `basis`, and `market_cap_at()` REFUSES to answer a
historical question from a CURRENT_ONLY source. There is no flag to override it.
A provider that only has current data returns None for historical dates, loudly.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum

from marketlab.prices.base import DataGrade

log = logging.getLogger(__name__)


class SizeBasis(str, Enum):
    """Where a size number came from, and therefore what it may be used for."""

    #: A genuine point-in-time series: the value as it stood on the date asked
    #: for. The only basis admissible in a historical cross-sectional sort.
    HISTORICAL = "historical"

    #: The vendor's latest value, with no history. Usable for describing a
    #: security today. NEVER usable for a past date.
    CURRENT_ONLY = "current_only"

    #: Derived from something else -- e.g. dollar volume as a size rank proxy.
    #: Correlated with market equity, not equal to it, and results computed on
    #: it must say so.
    PROXY = "proxy"

    @property
    def admissible_historically(self) -> bool:
        return self is SizeBasis.HISTORICAL


@dataclass(frozen=True)
class Measurement:
    """A size number with everything needed to judge whether it may be used."""
    value: Decimal | None
    basis: SizeBasis
    #: The date the value actually describes. For HISTORICAL this equals (or is
    #: the most recent observation at or before) the requested date; for
    #: CURRENT_ONLY it is the vendor's snapshot date, which is why it cannot
    #: answer a question about 1995.
    as_of: date | None
    grade: DataGrade
    source: str
    #: Set when a stale-but-historical value was carried forward, e.g. a share
    #: count from the last 10-Q. Carrying forward is legitimate; inventing is not.
    staleness_days: int | None = None

    @property
    def usable_historically(self) -> bool:
        return self.value is not None and self.basis.admissible_historically


class SizeUnavailable(RuntimeError):
    """Raised when a historical size is requested from a source that has none."""


class SizeProvider:
    """Mixin for providers that can answer size questions.

    Providers implement the `_raw_*` hooks. The public methods enforce the
    basis rule, so no individual provider can accidentally relax it.
    """

    #: Longest a point-in-time value may be carried forward before we treat it
    #: as unusable. Share counts change at reporting dates, so a quarter plus
    #: filing slack is generous; a year is not.
    MAX_STALENESS = timedelta(days=200)

    def _raw_shares_outstanding(self, security_id: str, day: date) -> Measurement | None:
        return None

    def _raw_market_cap(self, security_id: str, day: date) -> Measurement | None:
        return None

    def shares_outstanding_at(self, security_id: str, day: date) -> Measurement | None:
        """Shares outstanding on `day`, or None if this source cannot say.

        A CURRENT_ONLY value is rejected rather than returned, because the
        caller's next line is almost always a cross-sectional rank and a wrong
        share count there is invisible.
        """
        m = self._raw_shares_outstanding(security_id, day)
        return self._vet(m, security_id, day, "shares outstanding")

    def market_cap_at(self, security_id: str, day: date) -> Measurement | None:
        """Market capitalisation on `day`.

        A provider may supply this directly, or we
        derive it from a historical share count times that day's close. We never
        derive it from a CURRENT_ONLY share count: price is historical, shares
        would not be, and the product is neither.
        """
        m = self._raw_market_cap(security_id, day)
        if m is not None:
            return self._vet(m, security_id, day, "market cap")

        shares = self.shares_outstanding_at(security_id, day)
        if shares is None or not shares.usable_historically:
            return None

        close = self._close_on(security_id, day)
        if close is None:
            return None
        return Measurement(
            value=shares.value * close, basis=SizeBasis.HISTORICAL,
            as_of=shares.as_of, grade=shares.grade,
            source=f"{shares.source}+price", staleness_days=shares.staleness_days,
        )

    def _close_on(self, security_id: str, day: date) -> Decimal | None:
        bars = self.bars(security_id, day - timedelta(days=7), day)  # type: ignore[attr-defined]
        usable = [b for b in bars if b.close and b.close > 0 and b.day <= day]
        return usable[-1].close if usable else None

    def _vet(self, m: Measurement | None, security_id: str, day: date,
             what: str) -> Measurement | None:
        if m is None:
            return None
        # Gate on the property, not on a list of bad bases. A basis added later
        # is refused by default until someone marks it admissible, which is the
        # safe direction for this particular mistake.
        if not m.basis.admissible_historically:
            log.debug("refusing %s-basis %s for %s on %s (source %s)",
                      m.basis.value, what, security_id, day, m.source)
            return None
        if m.staleness_days is not None and \
                m.staleness_days > self.MAX_STALENESS.days:
            log.debug("refusing %s for %s on %s: %d days stale",
                      what, security_id, day, m.staleness_days)
            return None
        return m

    def require_market_cap_at(self, security_id: str, day: date) -> Measurement:
        """Like market_cap_at, but raises instead of returning None.

        For code paths where a silent None would degrade into a proxy sort
        without anyone noticing -- which is how a Hou size split quietly becomes
        a dollar-volume split.
        """
        m = self.market_cap_at(security_id, day)
        if m is None:
            raise SizeUnavailable(
                f"no historical market cap for {security_id} on {day}. This "
                "source cannot support a point-in-time size sort; substituting a "
                "current or proxy value would corrupt the cross-section."
            )
        return m
