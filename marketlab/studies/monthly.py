"""Streaming month-end extraction from the vendor bulk CSVs.

WHY THIS EXISTS

The daily price and market-cap files run to tens of millions of rows each.
Materialising those as `Bar` objects would need on the order of a hundred
gigabytes, so the in-memory adapter cannot be used for a full-history
calibration. It stays the right tool for targeted work; this is the bulk path.

0a-B needs very little: per security-month, the month-end total-return price and
the month-end market cap. Everything else in those rows is discarded on the
way past. The result is three dense float arrays of shape (securities, months) --
a couple of hundred megabytes.

A NOTE ON MATCHING THEIR CONSTRUCTION, NOT IMPROVING IT

OpenSourceAP rank firms by `mve_c` in month t and average `ret` in the same
month t. Month-end market equity partly reflects that month's return, so a firm
that rose is mechanically likelier to rank "big". That is a mild look-ahead in
the published construction.

We reproduce it rather than correct it. The purpose of 0a-B is to establish that
our machinery computes what theirs computes; "fixing" the definition would
guarantee disagreement and tell us nothing about our code. The observation is
recorded here so it is not rediscovered later as a bug in our implementation.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)


@dataclass
class TickerSpans:
    """ticker -> [(permaticker, first, last)], for as-of resolution.

    Dates are held as integers (yyyymmdd) because this is consulted 85 million
    times and `date` comparison is far too slow at that volume.
    """
    spans: dict[str, list[tuple[str, int, int]]] = field(default_factory=dict)

    def resolve(self, ticker: str, yyyymmdd: int) -> str | None:
        hits = None
        for perma, first, last in self.spans.get(ticker, ()):
            if first <= yyyymmdd <= last:
                if hits is not None:
                    return None          # ambiguous: refuse rather than merge
                hits = perma
        return hits


@dataclass
class MonthlyPanel:
    permatickers: list[str]
    months: list[int]                    # yyyymm
    close: np.ndarray                    # month-end total-return price
    marketcap: np.ndarray                # month-end market cap, USD
    sic: np.ndarray                      # int, -1 when unknown
    #: Vendor metadata, carried so a CALLER can screen on it. This module
    #: applies no universe screen of its own: an oracle-matching filter must not
    #: leak into market-lab's general universe.
    exchange: list[str]
    category: list[str]

    def eligible(self) -> np.ndarray:
        """Security-months with an actual price observation.

        This is our analogue of "has a row in SignalMasterTable for month t".
        Master-table membership is NOT monthly eligibility: a firm that delisted
        in 2004 exists in the master forever and must never appear in the 2015
        cross-section.
        """
        return np.isfinite(self.close) & (self.close > 0)

    def returns(self) -> np.ndarray:
        """Monthly total returns. NaN wherever either month-end is missing.

        No forward fill: a gap means the security did not trade, and inventing a
        flat return there would keep a dead name contributing zeros.
        """
        prev, curr = self.close[:, :-1], self.close[:, 1:]
        with np.errstate(invalid="ignore", divide="ignore"):
            ok = np.isfinite(prev) & np.isfinite(curr) & (prev > 0) & (curr > 0)
            r = np.where(ok, curr / prev - 1.0, np.nan)
        return np.concatenate([np.full((len(self.permatickers), 1), np.nan), r], axis=1)


def load_ticker_spans(tickers_csv: Path, *, equity_tables=("SEP",)
                      ) -> tuple[TickerSpans, dict[str, int], dict[str, str], dict[str, str]]:
    """Build as-of ticker resolution plus per-security SIC and exchange.

    Filtered to the equity price table (`equity_tables`): the master also
    carries fund and other non-equity rows, and loading those would put ETFs
    into an equity universe and into industry size sorts.
    """
    import csv

    spans = TickerSpans()
    sic: dict[str, int] = {}
    exchange: dict[str, str] = {}
    category: dict[str, str] = {}
    skipped = 0

    with Path(tickers_csv).open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if (row.get("table") or "").strip().upper() not in equity_tables:
                skipped += 1
                continue
            perma = (row.get("permaticker") or "").strip()
            ticker = (row.get("ticker") or "").strip()
            if not perma or not ticker:
                continue
            first = _ymd(row.get("firstpricedate")) or 10000101
            last = _ymd(row.get("lastpricedate")) or 99991231
            spans.spans.setdefault(ticker, []).append((perma, first, last))
            code = (row.get("siccode") or "").strip()
            if code:
                try:
                    sic[perma] = int(float(code))
                except ValueError:
                    pass
            exchange[perma] = (row.get("exchange") or "").strip()
            category[perma] = (row.get("category") or "").strip()

    log.info("master: %d tickers over %d securities (skipped %d non-equity rows)",
             len(spans.spans), len(exchange), skipped)
    return spans, sic, exchange, category


def build_monthly_panel(tickers_csv: Path, stocks_csv: Path, daily_csv: Path,
                        *, start_yyyymm: int, end_yyyymm: int) -> MonthlyPanel:
    spans, sic_map, exch_map, cat_map = load_ticker_spans(tickers_csv)

    months = [y * 100 + m for y in range(start_yyyymm // 100, end_yyyymm // 100 + 1)
              for m in range(1, 13)]
    months = [m for m in months if start_yyyymm <= m <= end_yyyymm]
    month_ix = {m: i for i, m in enumerate(months)}

    permatickers = sorted(exch_map)
    sec_ix = {p: i for i, p in enumerate(permatickers)}
    shape = (len(permatickers), len(months))

    # NaN, not zero. A zero is finite, and relrank ranks finite values -- so a
    # zero-filled cell made every non-trading security look like the smallest
    # firm in its industry, in every month of the sample.
    close = np.full(shape, np.nan, dtype=np.float64)
    close_day = np.zeros(shape, dtype=np.int32)
    mcap = np.full(shape, np.nan, dtype=np.float64)
    mcap_day = np.zeros(shape, dtype=np.int32)

    _stream(stocks_csv, spans, sec_ix, month_ix, close, close_day,
            value_col=7, label="stocks(closeadj)")          # closeadj
    _stream(daily_csv, spans, sec_ix, month_ix, mcap, mcap_day,
            value_col=6, label="daily(marketcap)")          # marketcap

    # Market cap is quoted in USD millions.
    mcap *= 1e6

    sic = np.full(len(permatickers), -1, dtype=np.int64)
    for p, code in sic_map.items():
        if p in sec_ix:
            sic[sec_ix[p]] = code

    log.info("panel: %d securities x %d months; close cells=%d, mcap cells=%d",
             shape[0], shape[1], int(np.isfinite(close).sum()),
             int(np.isfinite(mcap).sum()))
    return MonthlyPanel(permatickers, months, close, mcap, sic,
                        [exch_map[p] for p in permatickers],
                        [cat_map.get(p, "") for p in permatickers])


def wednesday_week_index(yyyymmdd: int, epoch_ord: int) -> int:
    """Index of the Wednesday-ending week containing this date.

    Hou measures Wednesday close to Wednesday close, so a week's endpoint is the
    first Wednesday at or after the date. `epoch_ord` is the ordinal of a
    Wednesday strictly before the sample. Keeping the latest row per bucket then
    lands on the Wednesday itself, or on the last trading day before it when that
    Wednesday is a holiday -- never after, which would close a week with a price
    from outside it.
    """
    from datetime import date as _d
    o = _d(yyyymmdd // 10000, (yyyymmdd // 100) % 100, yyyymmdd % 100).toordinal()
    return (o - epoch_ord + 6) // 7


def _stream(path: Path, spans: TickerSpans, sec_ix: dict[str, int],
            month_ix: dict[int, int], values: np.ndarray, days: np.ndarray,
            *, value_col: int, label: str, weekly_epoch: int | None = None) -> None:
    """One pass, keeping the latest row per security-month.

    Hand-rolled splitting rather than csv.DictReader: at tens of millions of rows the reader's
    per-row dict construction dominates the runtime.
    """
    kept = seen = unresolved = 0
    with Path(path).open(encoding="utf-8-sig") as fh:
        fh.readline()                                   # header
        for line in fh:
            parts = line.rstrip("\n").split(",")
            if len(parts) <= value_col:
                continue
            seen += 1
            raw = parts[value_col]
            if not raw:
                continue

            d = parts[1]
            ymd = (int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])) \
                if len(d) >= 10 else 0
            if weekly_epoch is None:
                mi = month_ix.get(ymd // 100)
            else:
                wi = wednesday_week_index(ymd, weekly_epoch)
                mi = wi if 0 <= wi < values.shape[1] else None
            if mi is None:
                continue

            perma = spans.resolve(parts[0], ymd)
            if perma is None:
                unresolved += 1
                continue
            si = sec_ix.get(perma)
            if si is None:
                continue

            if ymd > days[si, mi]:                      # keep the month-end row
                try:
                    values[si, mi] = float(raw)
                except ValueError:
                    continue
                days[si, mi] = ymd
                kept += 1

            if seen % 10_000_000 == 0:
                log.info("  %s: %dM rows scanned", label, seen // 1_000_000)

    log.info("%s: %d rows scanned, %d month-end cells set, %d unresolved",
             label, seen, kept, unresolved)


def _ymd(raw: str | None) -> int | None:
    if not raw or len(raw.strip()) < 10:
        return None
    s = raw.strip()
    try:
        return int(s[0:4]) * 10000 + int(s[5:7]) * 100 + int(s[8:10])
    except ValueError:
        return None


def build_weekly_panel_streaming(tickers_csv: Path, stocks_csv: Path,
                                 daily_csv: Path, *, start: "date", end: "date"
                                 ) -> MonthlyPanel:
    """Wednesday-to-Wednesday weekly panel over the bulk CSVs.

    Same streaming approach as the monthly builder; only the period key differs.
    float32 for the value arrays because tens of thousands of securities x 1.4k
    weeks x several arrays is otherwise over a gigabyte, and price precision is
    not the binding constraint on a weekly return.
    """
    from datetime import timedelta

    spans, sic_map, exch_map, cat_map = load_ticker_spans(tickers_csv)

    # Epoch: a Wednesday strictly before `start`.
    epoch = start - timedelta(days=(start.weekday() - 2) % 7 + 7)
    n_weeks = ((end.toordinal() - epoch.toordinal()) + 6) // 7 + 1
    endpoints = [epoch + timedelta(days=7 * (i + 1)) for i in range(n_weeks)]

    permatickers = sorted(exch_map)
    sec_ix = {p: i for i, p in enumerate(permatickers)}
    shape = (len(permatickers), n_weeks)

    close = np.full(shape, np.nan, dtype=np.float32)
    close_day = np.zeros(shape, dtype=np.int32)
    mcap = np.full(shape, np.nan, dtype=np.float32)
    mcap_day = np.zeros(shape, dtype=np.int32)

    eo = epoch.toordinal()
    _stream(stocks_csv, spans, sec_ix, {}, close, close_day,
            value_col=7, label="stocks(weekly)", weekly_epoch=eo)
    _stream(daily_csv, spans, sec_ix, {}, mcap, mcap_day,
            value_col=6, label="daily(weekly)", weekly_epoch=eo)
    mcap *= np.float32(1e6)

    sic = np.full(len(permatickers), -1, dtype=np.int64)
    for p, code in sic_map.items():
        if p in sec_ix:
            sic[sec_ix[p]] = code

    log.info("weekly panel: %d securities x %d weeks; close cells=%d",
             shape[0], n_weeks, int(np.isfinite(close).sum()))
    return MonthlyPanel(
        permatickers, [int(d.strftime("%Y%m%d")) for d in endpoints],
        close.astype(np.float64), mcap.astype(np.float64), sic,
        [exch_map[p] for p in permatickers],
        [cat_map.get(p, "") for p in permatickers])
