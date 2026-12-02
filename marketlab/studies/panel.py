"""Building return panels from a price provider.

WEDNESDAY-TO-WEDNESDAY WEEKLY RETURNS
=====================================

The lead-lag literature measures weekly returns Wednesday close to Wednesday
close, and the reason is not arbitrary. Monday and Friday carry day-of-week
effects, and week boundaries at the weekend interact with the nonsynchronous
trading that generates spurious cross-autocorrelation between large and small
firms -- which is the exact artefact that could counterfeit the lead-lag result
we are testing for. Midweek endpoints reduce it.

When a Wednesday is a holiday we use the last trading day on or before it, never
after. Reaching forward for a price would place a return endpoint at an instant
later than the window it is supposed to close.

SIZE PROXIES
============

Market capitalisation needs shares outstanding, which VALIDATION-grade providers
do not have. The builder falls back to median dollar volume and RECORDS that it
did, in `Panel.size_basis`. A dollar-volume split is correlated with a market-cap
split but is not the same thing, and any Phase 0a write-up has to say which one
produced the numbers.
"""

from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

import numpy as np

from marketlab import timing
from marketlab.features.industry import FamaFrenchMap
from marketlab.prices.base import DataGrade, PriceProvider
from marketlab.studies.leadlag import Panel

log = logging.getLogger(__name__)

WEDNESDAY = 2  # Monday == 0


def wednesday_endpoints(start: date, end: date) -> list[date]:
    """Trading-day endpoints, one per week, at or before each Wednesday."""
    out: list[date] = []
    d = start + timedelta(days=(WEDNESDAY - start.weekday()) % 7)
    while d <= end:
        probe = d
        # Walk back at most a full week; a longer gap means a market closure we
        # do not model, and skipping the week is safer than inventing a price.
        for _ in range(7):
            if timing.is_trading_day(probe):
                out.append(probe)
                break
            probe -= timedelta(days=1)
        else:
            log.warning("no trading day within a week before %s; skipping", d)
        d += timedelta(days=7)
    return out


@dataclass
class PanelBuild:
    panel: Panel
    size_basis: str
    grade: DataGrade
    provider_name: str
    notes: list[str]


def _closes(provider: PriceProvider, security_id: str,
            start: date, end: date) -> dict[date, Decimal]:
    # adjusted_close, not close: a return computed from traded prices would
    # book a 2:1 split as a -50% week. Execution modelling uses bar.close;
    # returns use this.
    return {b.day: b.adjusted_close for b in provider.bars(security_id, start, end)
            if b.adjusted_close and b.adjusted_close > 0}


def _trailing_dollar_volume(provider: PriceProvider, security_id: str,
                            start: date, end: date, endpoints: list[date],
                            window_days: int) -> dict[date, float]:
    """Median dollar volume over the trailing window, AS OF each endpoint.

    A full-sample median would be a look-ahead through the size door: a firm's
    2024 turnover would decide its 2000 size rank, and the "big" portfolio would
    be partly a portfolio of firms that grew later. It also freezes the split for
    the whole sample, when the spec calls for ranking within each period.
    """
    series = sorted(
        (b.day, float(b.dollar_volume))
        for b in provider.bars(security_id, start, end)
        if b.dollar_volume is not None
    )
    if not series:
        return {}

    days = [d for d, _ in series]
    vols = [v for _, v in series]
    out: dict[date, float] = {}
    lo = 0
    for t in endpoints:
        window_start = t - timedelta(days=window_days)
        while lo < len(days) and days[lo] < window_start:
            lo += 1
        hi = lo
        while hi < len(days) and days[hi] <= t:
            hi += 1
        if hi > lo:
            out[t] = statistics.median(vols[lo:hi])
    return out


def build_weekly_panel(provider: PriceProvider, industry_map: FamaFrenchMap,
                       sic_for: dict[str, int], start: date, end: date,
                       *, min_periods: int = 20,
                       size_window_days: int = 365) -> PanelBuild:
    """Weekly Wednesday-to-Wednesday panel for the provider's point-in-time universe.

    `sic_for` maps security_id to the SIC used for industry assignment. For a
    genuine point-in-time run this must come from `issuer_sic_history` at each
    period; a single static map is acceptable only for VALIDATION-grade runs and
    is noted as such.
    """
    endpoints = wednesday_endpoints(start, end)
    if len(endpoints) < min_periods:
        raise ValueError(f"only {len(endpoints)} weekly endpoints between "
                         f"{start} and {end}; need at least {min_periods}")

    # Union of securities listed at any endpoint. Delisted names stay in and
    # simply carry NaN after they stop trading.
    security_ids: list[str] = []
    seen: set[str] = set()
    for day in endpoints:
        for sec in provider.universe_asof(day):
            if sec.security_id not in seen:
                seen.add(sec.security_id)
                security_ids.append(sec.security_id)

    if not security_ids:
        raise ValueError("empty universe; check the provider and the date range")

    n_p, n_s = len(endpoints), len(security_ids)
    returns = np.full((n_p, n_s), np.nan)
    size = np.full((n_p, n_s), np.nan)
    industry = np.full((n_p, n_s), -1, dtype=int)

    notes: list[str] = []
    unclassified = 0

    for j, sid in enumerate(security_ids):
        closes = _closes(provider, sid, start, end)
        adv_by_period = _trailing_dollar_volume(
            provider, sid, start, end, endpoints, size_window_days)

        ind = industry_map.classify(sic_for.get(sid))
        if sic_for.get(sid) is None:
            unclassified += 1
        code = ind.code if ind else -1

        for t, day in enumerate(endpoints):
            industry[t, j] = code
            adv = adv_by_period.get(day)
            if adv is not None:
                size[t, j] = adv
            if t == 0:
                continue
            prev, curr = closes.get(endpoints[t - 1]), closes.get(day)
            if prev and curr:
                returns[t, j] = float(curr / prev) - 1.0

    if unclassified:
        notes.append(f"{unclassified}/{n_s} securities had no SIC and fell to the "
                     "catch-all industry")
    if provider.grade < DataGrade.RESEARCH:
        notes.append("VALIDATION-grade provider: universe is not survivorship-free "
                     "and size is a dollar-volume proxy, not market capitalisation")
    notes.append(f"size ranked per period from a trailing {size_window_days}-day "
                 "median dollar volume")

    return PanelBuild(
        panel=Panel(endpoints, security_ids, returns, size, industry),
        size_basis=f"trailing_{size_window_days}d_median_dollar_volume",
        grade=provider.grade,
        provider_name=provider.name,
        notes=notes,
    )
