"""Adapter for the vendor's bulk exports: daily prices, daily market cap, the
ticker master and corporate actions. Licensed data; nothing is shipped.

IDENTITY
========

`permaticker` is the security identity. Ticker is an *observation* — a label
attached at a point in time — and it is neither stable nor unique across
history:

  * a company renames (FB -> META): one security, two tickers. Keying on ticker
    splits it into two pseudo-securities with truncated histories.
  * a ticker is recycled after a delisting: two unrelated companies, one string.
    Keying on ticker splices them into one impossible security whose history
    contains another firm's returns.

Price and market-cap rows arrive keyed by (ticker, date), so every row must be
resolved through the securities master *as of that date* before it becomes an
internal observation. That resolution is the adapter's main job.

RETURN CONVENTION
=================

Three price series are read:

  open/high/low/close   one shared scale, used as the traded price
  closeadj              the total-return series
  closeunadj            the unadjusted close

`PriceConvention` makes the choice explicit rather than implicit. It matters:
OpenSourceAP's `IndRetBig` uses CRSP `ret`, which is a **total** return, so 0a-B
must use TOTAL. A price-return comparison would disagree with the oracle by the
dividend yield and we would spend days looking for a bug in the wrong place.

MARKET CAP
==========

Market cap is read in **USD millions** and emitted as a HISTORICAL-basis
Measurement. Historical market cap is never reconstructed from a current share
count -- there is no code path here that could, because we never read a current
share count.

DELISTINGS
==========

Four separate concepts, deliberately not conflated:

  status  -- the master's delisted flag
  date    -- the master's last price date, or a delisting action row
  reason  -- mapped from corporate actions where available, else UNKNOWN
  return  -- what the final holder actually received

This adapter fills the first three. `observed_delisting_return` is always None,
and the Shumway imputation and sensitivity layer handles the return downstream.
A reason is not a return.
"""

from __future__ import annotations

import bisect
import csv
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from pathlib import Path

from marketlab.prices.base import (
    Bar, DataGrade, DelistingReason, PriceProvider, Security,
)
from marketlab.prices.sizing import Measurement, SizeBasis, SizeProvider

log = logging.getLogger(__name__)

#: Market cap is quoted in USD millions.
MARKETCAP_UNITS = Decimal("1000000")


class PriceConvention(str, Enum):
    """Which price column a return is computed from. No default anywhere."""

    #: closeadj -- the total-return series. Required for the OpenSourceAP
    #: comparison, because CRSP `ret` is a total return.
    TOTAL = "total"
    #: close -- the traded-scale close: a price return, not a total return.
    PRICE = "price"
    #: closeunadj -- as traded. For price filters and share-count arithmetic,
    #: never for returns.
    RAW = "raw"


#: Corporate-action values mapped to a delisting reason. An earlier version of
#: this map used names that never occur in the input, so nothing ever matched
#: and the delisting-sensitivity gate passed vacuously.
DELIST_ACTIONS = {
    "bankruptcyliquidation": DelistingReason.BANKRUPTCY,
    "acquisitionby": DelistingReason.ACQUISITION,
    "acquisitionof": DelistingReason.ACQUISITION,
    "acquisitioncash": DelistingReason.ACQUISITION,
    # A bare "delisted" carries no cause. It is NOT assumed performance-related
    # here; callers that want that assumption must make it explicitly, because
    # it drives the Shumway imputation.
    "delisted": DelistingReason.UNKNOWN,
}


@dataclass(frozen=True)
class TickerSpan:
    """One (ticker, date-range) claim by one security, from the master."""
    permaticker: str
    ticker: str
    first: date | None
    last: date | None

    def covers(self, day: date) -> bool:
        if self.first and day < self.first:
            return False
        if self.last and day > self.last:
            return False
        return True


class SharadarProvider(PriceProvider, SizeProvider):
    """RESEARCH-grade provider over the vendor's bulk CSV exports.

    Reads local CSV exports rather than calling the API, because the calibration
    programme bulk-downloads once and then runs offline. Licence-encumbered raw
    files live under data/vendor/ and are never committed.
    """

    def __init__(self, tickers_csv: Path, sep_csv: Path, daily_csv: Path,
                 actions_csv: Path | None = None, *,
                 convention: PriceConvention = PriceConvention.TOTAL):
        self.convention = convention
        self._securities: dict[str, Security] = {}
        self._spans: dict[str, list[TickerSpan]] = defaultdict(list)
        self._bars: dict[str, list[Bar]] = defaultdict(list)
        self._marketcap: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
        self._sic: dict[str, int | None] = {}
        self._exchange: dict[str, str | None] = {}

        self._load_tickers(tickers_csv)
        if actions_csv:
            self._load_actions(actions_csv)
        self._load_sep(sep_csv)
        self._load_daily(daily_csv)

    # -- identity ---------------------------------------------------------

    @property
    def name(self) -> str:
        return f"sharadar[{self.convention.value}]"

    @property
    def grade(self) -> DataGrade:
        return DataGrade.RESEARCH

    @property
    def has_delisting_returns(self) -> bool:
        """This adapter provides delisting status, date and reason only -- never
        the economic return to the final holder. Saying True here would let the
        Shumway layer be skipped, so it stays False."""
        return False

    def resolve(self, ticker: str, day: date) -> str | None:
        """Vendor ticker + date -> permaticker.

        The whole point. A ticker with no span covering `day` resolves to None
        rather than to a guess: a row we cannot attribute is dropped, never
        attached to whichever security happens to hold the string today.
        """
        candidates = [s for s in self._spans.get(ticker, ()) if s.covers(day)]
        if not candidates:
            return None
        if len(candidates) > 1:
            # Overlapping claims mean the master is inconsistent. Refusing is
            # safer than picking, because picking merges two securities.
            log.warning("ticker %s claimed by %d securities on %s; dropping row",
                        ticker, len(candidates), day)
            return None
        return candidates[0].permaticker

    # -- loading ----------------------------------------------------------

    #: The ticker master carries both equities and funds, distinguished by the
    #: `table` column. Loading funds would put ETFs into an equity universe and
    #: into industry size sorts, so they are filtered out.
    EQUITY_TABLES = {"SEP", "SF1"}

    def _load_tickers(self, path: Path) -> None:
        skipped_non_equity = 0
        for row in _rows(path):
            source_table = (row.get("table") or "").strip().upper()
            if source_table and source_table not in self.EQUITY_TABLES:
                skipped_non_equity += 1
                continue
            perma = (row.get("permaticker") or "").strip()
            ticker = (row.get("ticker") or "").strip()
            if not perma or not ticker:
                continue

            first = _date(row.get("firstpricedate"))
            last = _date(row.get("lastpricedate"))
            self._spans[ticker].append(TickerSpan(perma, ticker, first, last))

            delisted = (row.get("isdelisted") or "").strip().upper() == "Y"
            self._sic[perma] = _int(row.get("siccode"))
            self._exchange[perma] = (row.get("exchange") or "").strip() or None

            existing = self._securities.get(perma)
            # A security can appear on several master rows (one per ticker it has
            # carried). Keep the widest date range and the latest ticker.
            if existing:
                first = min(filter(None, [existing.first_date, first]), default=None)
                last = max(filter(None, [existing.last_date, last]), default=None)
                if existing.last_date and last and existing.last_date >= last:
                    ticker = existing.ticker

            self._securities[perma] = Security(
                security_id=perma, ticker=ticker,
                name=(row.get("name") or "").strip() or perma,
                exchange=self._exchange[perma],
                first_date=first, last_date=last,
                delisted_on=last if delisted else None,
                delisting_reason=(existing.delisting_reason if existing
                                  else DelistingReason.UNKNOWN),
                observed_delisting_return=None,   # not provided by this adapter
            )

        if skipped_non_equity:
            log.info("skipped %d non-equity master rows (funds)", skipped_non_equity)

    def _load_actions(self, path: Path) -> None:
        """Refine delisting reasons. Runs before the price load so reasons are
        in place."""
        for row in _rows(path):
            action = (row.get("action") or "").strip().lower()
            reason = DELIST_ACTIONS.get(action)
            if reason is None:
                continue
            perma = (row.get("permaticker") or "").strip()
            when = _date(row.get("date"))
            if not perma:
                perma = self.resolve((row.get("ticker") or "").strip(), when) if when else None
            sec = self._securities.get(perma) if perma else None
            if sec is None:
                continue
            self._securities[perma] = Security(
                **{**sec.__dict__,
                   "delisting_reason": reason,
                   "delisted_on": sec.delisted_on or when}
            )

    def _load_sep(self, path: Path) -> None:
        column = {PriceConvention.TOTAL: "closeadj",
                  PriceConvention.PRICE: "close",
                  PriceConvention.RAW: "closeunadj"}[self.convention]
        seen: set[tuple[str, date]] = set()

        for row in _rows(path):
            day = _date(row.get("date"))
            if day is None:
                continue
            perma = self.resolve((row.get("ticker") or "").strip(), day)
            if perma is None:
                continue

            key = (perma, day)
            if key in seen:
                # A repeated (security, day) row is skipped. Last write wins
                # would be fine too; skipping keeps it explicit.
                continue
            seen.add(key)

            # `close` shares a scale with open/high/low/volume. That is the
            # tradable scale, so it is what goes in Bar.close and what
            # execution and ADV see.
            traded = _dec(row.get("close"))
            series = _dec(row.get(column))
            if traded is None or traded <= 0 or series is None or series <= 0:
                continue
            self._bars[perma].append(Bar(
                security_id=perma, day=day,
                open=_dec(row.get("open")), high=_dec(row.get("high")),
                low=_dec(row.get("low")), close=traded,
                volume=_int(row.get("volume")),
                # Multiplier onto the requested return series. Under TOTAL this
                # carries the adjustment from `close` to the total-return series.
                adj_factor=(series / traded),
            ))

        for bars in self._bars.values():
            bars.sort(key=lambda b: b.day)

    def _load_daily(self, path: Path) -> None:
        for row in _rows(path):
            day = _date(row.get("date"))
            if day is None:
                continue
            perma = self.resolve((row.get("ticker") or "").strip(), day)
            if perma is None:
                continue
            mc = _dec(row.get("marketcap"))
            if mc is None or mc <= 0:
                continue
            self._marketcap[perma].append((day, mc * MARKETCAP_UNITS))

        for series in self._marketcap.values():
            series.sort(key=lambda p: p[0])

    # -- PriceProvider ----------------------------------------------------

    def universe_asof(self, day: date) -> list[Security]:
        """Securities trading on `day`, including ones that later delisted and
        excluding ones that had not yet listed."""
        return [
            s for s in self._securities.values()
            if s.first_date and s.first_date <= day
            and (s.last_date is None or day <= s.last_date)
        ]

    def bars(self, security_id: str, start: date, end: date) -> list[Bar]:
        return [b for b in self._bars.get(security_id, ()) if start <= b.day <= end]

    def security(self, security_id: str) -> Security | None:
        return self._securities.get(security_id)

    def sic_for(self, security_id: str) -> int | None:
        """One current SIC per security, not point-in-time -- callers needing
        point-in-time industry must use issuer_sic_history from EDGAR."""
        return self._sic.get(security_id)

    # -- SizeProvider -----------------------------------------------------

    def _raw_market_cap(self, security_id: str, day: date) -> Measurement | None:
        series = self._marketcap.get(security_id)
        if not series:
            return None
        days = [d for d, _ in series]
        i = bisect.bisect_right(days, day) - 1
        if i < 0:
            return None
        observed_on, value = series[i]
        return Measurement(
            value=value, basis=SizeBasis.HISTORICAL, as_of=observed_on,
            grade=DataGrade.RESEARCH, source="sharadar.DAILY.marketcap",
            staleness_days=(day - observed_on).days,
        )


def _rows(path: Path):
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        yield from csv.DictReader(fh)


def _date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return datetime.strptime(raw.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _dec(raw: str | None) -> Decimal | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        return Decimal(str(raw).strip())
    except InvalidOperation:
        return None


def _int(raw: str | None) -> int | None:
    d = _dec(raw)
    return int(d) if d is not None else None
