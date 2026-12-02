"""Daily panel over the vendor bulk CSVs, for event studies.

Two passes. The first records, per security, whether it ever plausibly clears
the Phase 1 screens; the second materialises dense arrays for only those. A
dense panel over every security and 5k sessions would need several
gigabytes; the pre-screen cuts it to something a laptop holds.

THE HOLDOUT IS PROTECTED BY NOT BEING LOADED. `end` bounds the panel, so a
development run physically cannot read 2020-2024 prices. That is a stronger
guarantee than remembering not to look.
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np

from marketlab.studies.monthly import TickerSpans, load_ticker_spans

log = logging.getLogger(__name__)


@dataclass
class DailyPanel:
    permatickers: list[str]
    sessions: list[int]                 # yyyymmdd, ascending
    adjclose: np.ndarray                # (sec, sess) total-return basis
    #: open * adjclose / close -- puts open and close on one total-return
    #: basis.
    #: Phase 1B enters and exits at the open.
    adjopen: np.ndarray
    close: np.ndarray                   # as traded
    high: np.ndarray
    low: np.ndarray
    dollar_volume: np.ndarray
    sic: np.ndarray
    exchange: list[str]
    category: list[str]
    session_ix: dict[int, int] = field(default_factory=dict)
    sec_ix: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.session_ix = {d: i for i, d in enumerate(self.sessions)}
        self.sec_ix = {p: i for i, p in enumerate(self.permatickers)}

    def ret(self, i: int, a: int, b: int) -> float:
        """Total return close a -> close b. NaN if either end is missing."""
        return self.ret_from(self.adjclose, i, a, b)

    def ret_open(self, i: int, a: int, b: int) -> float:
        """Total return open a -> open b."""
        return self.ret_from(self.adjopen, i, a, b)

    @staticmethod
    def ret_from(prices: np.ndarray, i: int, a: int, b: int) -> float:
        p0, p1 = prices[i, a], prices[i, b]
        if not (np.isfinite(p0) and np.isfinite(p1)) or p0 <= 0:
            return np.nan
        return float(p1) / float(p0) - 1.0


def _prescreen(stocks_csv: Path, spans: TickerSpans, start: int, end: int,
               min_dv: float, min_px: float) -> set[str]:
    """Securities that clear the liquidity and price floors on at least one day.

    Deliberately generous: a security passing once is loaded, and the real
    trailing-window screen is applied later on the dense panel. The point here
    is only to avoid materialising names that never come close.
    """
    best_dv: dict[str, float] = {}
    best_px: dict[str, float] = {}
    with stocks_csv.open(encoding="utf-8-sig") as fh:
        fh.readline()
        for line in fh:
            p = line.split(",")
            if len(p) < 9:
                continue
            d = p[1]
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if not (start <= ymd <= end):
                continue
            perma = spans.resolve(p[0], ymd)
            if perma is None:
                continue
            try:
                close, vol = float(p[5]), float(p[6])
            except ValueError:
                continue
            dv = close * vol
            if dv > best_dv.get(perma, 0.0):
                best_dv[perma] = dv
            if close > best_px.get(perma, 0.0):
                best_px[perma] = close
    keep = {p for p in best_dv
            if best_dv[p] >= min_dv and best_px.get(p, 0.0) >= min_px}
    log.info("pre-screen: %d of %d securities ever clear "
             "dv>=%.0f and px>=%.2f", len(keep), len(best_dv), min_dv, min_px)
    return keep


def build_daily_panel(tickers_csv: Path, stocks_csv: Path, *,
                      start: date, end: date,
                      min_dollar_volume: float = 1e6,
                      min_price: float = 5.0,
                      categories: set[str] | None = None,
                      exchanges: set[str] | None = None) -> DailyPanel:
    spans, sic_map, exch_map, cat_map = load_ticker_spans(tickers_csv)

    s_i = start.year * 10000 + start.month * 100 + start.day
    e_i = end.year * 10000 + end.month * 100 + end.day

    allowed = {
        p for p in exch_map
        if (categories is None or cat_map.get(p, "") in categories)
        and (exchanges is None or exch_map.get(p, "") in exchanges)
    }
    log.info("universe after category/exchange screen: %d", len(allowed))

    keep = _prescreen(stocks_csv, spans, s_i, e_i,
                      min_dollar_volume, min_price) & allowed
    permatickers = sorted(keep)
    sec_ix = {p: i for i, p in enumerate(permatickers)}

    # Session calendar from the data itself, not from a holiday model.
    sessions: set[int] = set()
    rows: list[tuple[int, int, float, float, float, float, float]] = []
    with stocks_csv.open(encoding="utf-8-sig") as fh:
        fh.readline()
        for line in fh:
            p = line.split(",")
            if len(p) < 9:
                continue
            d = p[1]
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if not (s_i <= ymd <= e_i):
                continue
            perma = spans.resolve(p[0], ymd)
            si = sec_ix.get(perma) if perma else None
            if si is None:
                continue
            try:
                o, h, l, c, v, ca = (float(p[2] or "nan"), float(p[3] or "nan"),
                                     float(p[4] or "nan"), float(p[5] or "nan"),
                                     float(p[6] or 0), float(p[7] or "nan"))
            except ValueError:
                continue
            if not (c > 0):
                continue
            sessions.add(ymd)
            rows.append((si, ymd, ca, c, h, l, c * v, o))

    session_list = sorted(sessions)
    six = {d: i for i, d in enumerate(session_list)}
    shape = (len(permatickers), len(session_list))
    log.info("daily panel: %d securities x %d sessions (%d observations)",
             shape[0], shape[1], len(rows))

    adjclose = np.full(shape, np.nan, dtype=np.float32)
    adjopen = np.full(shape, np.nan, dtype=np.float32)
    close = np.full(shape, np.nan, dtype=np.float32)
    high = np.full(shape, np.nan, dtype=np.float32)
    low = np.full(shape, np.nan, dtype=np.float32)
    dvol = np.full(shape, np.nan, dtype=np.float32)

    for si, ymd, ca, c, h, l, dv, o in rows:
        j = six[ymd]
        adjclose[si, j] = ca
        close[si, j] = c
        if o > 0 and c > 0 and np.isfinite(ca):
            adjopen[si, j] = o * ca / c
        high[si, j] = h
        low[si, j] = l
        dvol[si, j] = dv

    sic = np.full(len(permatickers), -1, dtype=np.int64)
    for p, code in sic_map.items():
        if p in sec_ix:
            sic[sec_ix[p]] = code

    return DailyPanel(permatickers, session_list, adjclose, adjopen, close, high,
                      low, dvol, sic, [exch_map[p] for p in permatickers],
                      [cat_map.get(p, "") for p in permatickers])


def rets_vec(panel: "DailyPanel", members: np.ndarray, a: int, b: int,
             prices: np.ndarray | None = None) -> np.ndarray:
    """Total returns for many securities over one window, vectorised.

    Same arithmetic as DailyPanel.ret, evaluated for a whole member array in one
    numpy expression instead of a Python-level call per security. `prices`
    selects the basis: adjclose (default) or adjopen.
    """
    prices = panel.adjclose if prices is None else prices
    p0 = prices[members, a].astype(np.float64)
    p1 = prices[members, b].astype(np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where((p0 > 0) & np.isfinite(p0) & np.isfinite(p1), p1 / p0 - 1.0, np.nan)
    return out


def benchmarks_naive(panel: "DailyPanel", members: np.ndarray, announced: set[int],
                     entry_j: int, exit_by_peer: dict[int, int],
                     min_members: int = 3,
                     prices: np.ndarray | None = None) -> dict[int, float]:
    """Reference implementation: for each peer, mean of the finite returns of
    every OTHER non-announced industry member over that peer's own window.

    O(members^2). Kept as the equivalence oracle for the fast path below -- this
    is the arithmetic the pre-registration specifies, and the fast version must
    reproduce it exactly rather than approximate it.
    """
    out: dict[int, float] = {}
    for p, exit_j in exit_by_peer.items():
        bench_members = [q for q in members if q != p and q not in announced]
        if not bench_members:
            continue
        pr = panel.adjclose if prices is None else prices
        brs = [panel.ret_from(pr, int(q), entry_j, exit_j) for q in bench_members]
        brs = [x for x in brs if np.isfinite(x)]
        if len(brs) < min_members:
            continue
        out[p] = float(np.mean(brs))
    return out


def benchmarks_leave_one_out(panel: "DailyPanel", members: np.ndarray,
                             announced: set[int], entry_j: int,
                             exit_by_peer: dict[int, int],
                             min_members: int = 3,
                             prices: np.ndarray | None = None) -> dict[int, float]:
    """Identical result, computed once per distinct exit window.

    The benchmark for a given (industry, entry, exit) is the same for every peer
    except that the peer itself is excluded. The naive version recomputed the
    whole industry vector for each candidate -- O(members^2) per session-industry,
    which is why the first two runs could not finish. Here the industry sum is
    formed once per distinct exit session and each peer takes a leave-one-out
    mean from it.

    Peers are grouped by exit session because the exit is event-bounded and
    therefore varies between peers; grouping preserves that rather than forcing
    a common window.
    """
    pool = np.array([q for q in members if q not in announced], dtype=np.int64)
    if pool.size == 0:
        return {}
    pool_pos = {int(q): i for i, q in enumerate(pool)}

    by_exit: dict[int, list[int]] = {}
    for p, e in exit_by_peer.items():
        by_exit.setdefault(e, []).append(p)

    out: dict[int, float] = {}
    for exit_j, peers in by_exit.items():
        r = rets_vec(panel, pool, entry_j, exit_j, prices)
        finite = np.isfinite(r)
        total = float(r[finite].sum())
        count = int(finite.sum())
        for p in peers:
            t, c = total, count
            i = pool_pos.get(int(p))
            if i is not None and finite[i]:
                t -= float(r[i])
                c -= 1
            if c < min_members:
                continue
            out[p] = t / c
    return out


def baseline_eligible(panel: "DailyPanel", j: int, med_dv: np.ndarray,
                      med_px: np.ndarray, obs_cum: np.ndarray, allowed: np.ndarray,
                      *, lookback: int = 60, min_obs: int = 30,
                      min_dollar_volume: float = 1e6, min_price: float = 5.0
                      ) -> np.ndarray:
    """Baseline tradability as of session j, as one boolean mask.

    Phase 1B's peers AND its matched benchmark are screened by this function
    and nothing else, so a security cannot be tradable-but-not-benchmarkable or
    the reverse. Phase 1A screened peers here and benchmarked against an
    unscreened pool; that asymmetry produced its result.

    `allowed` is the static category/exchange mask. Nothing signal-related
    enters: no loading, no announcement status, no signal value.
    """
    lo = max(0, j - lookback)
    n_obs = obs_cum[:, j] - (obs_cum[:, lo - 1] if lo > 0 else 0)
    dv, px = med_dv[:, j], med_px[:, j]
    return (allowed & (n_obs >= min_obs)
            & np.isfinite(dv) & (dv >= min_dollar_volume)
            & np.isfinite(px) & (px >= min_price))


def trailing_spread_matrix(panel: "DailyPanel", window: int = 60,
                           fallback: float = 0.02
                           ) -> tuple[np.ndarray, np.ndarray]:
    """Vectorised Corwin-Schultz: trailing-median spread per security-session.

    Precomputed once rather than per candidate. The first implementation built
    ~60 `Bar` objects inside the peer loop, which across ~16M evaluations is on
    the order of a billion allocations -- the run did not finish.

    Same estimator as marketlab.costs.corwin_schultz_spread, expressed over
    whole arrays. Negative estimates clamp to zero; sessions without enough
    observations take `fallback`, which is the deliberately pessimistic 2%.
    """
    h, l = panel.high.astype(np.float64), panel.low.astype(np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        ok = (h > 0) & (l > 0) & (h >= l)
        lr = np.where(ok, np.log(np.where(ok, h / l, 1.0)), np.nan) ** 2

        # beta: this session's squared log range plus the previous session's
        beta = lr[:, 1:] + lr[:, :-1]
        # gamma: squared log range of the two-session high/low
        hi2 = np.fmax(h[:, 1:], h[:, :-1])
        lo2 = np.fmin(l[:, 1:], l[:, :-1])
        good = (hi2 > 0) & (lo2 > 0)
        gamma = np.where(good, np.log(np.where(good, hi2 / lo2, 1.0)), np.nan) ** 2

        k = 3.0 - 2.0 * np.sqrt(2.0)
        alpha = (np.sqrt(2.0 * beta) - np.sqrt(beta)) / k - np.sqrt(gamma / k)
        pair = 2.0 * (np.exp(alpha) - 1.0) / (1.0 + np.exp(alpha))
    pair = np.clip(pair, 0.0, None)
    pair = np.concatenate([np.full((pair.shape[0], 1), np.nan), pair], axis=1)

    out = np.full(panel.high.shape, fallback, dtype=np.float32)
    measured = np.zeros(panel.high.shape, dtype=bool)
    n = panel.high.shape[1]
    for j in range(n):
        lo_j = max(0, j - window + 1)
        w = pair[:, lo_j:j + 1]
        with np.errstate(invalid="ignore"):
            med = np.nanmedian(w, axis=1)
        ok = (np.isfinite(w).sum(axis=1) >= 10) & np.isfinite(med)
        out[:, j] = np.where(ok, med, fallback)
        measured[:, j] = ok
    # `measured` is diagnostic only: it records which cells got a Corwin-Schultz
    # estimate versus the preregistered 2% fallback. The spread values returned
    # are byte-identical to before.
    return out, measured


def trailing_median(arr: np.ndarray, window: int) -> np.ndarray:
    """Trailing median over `window` sessions, per security. Precomputed so the
    candidate loop does no per-peer nanmedian."""
    out = np.full(arr.shape, np.nan, dtype=np.float32)
    for j in range(arr.shape[1]):
        lo = max(0, j - window + 1)
        with np.errstate(invalid="ignore"):
            out[:, j] = np.nanmedian(arr[:, lo:j + 1].astype(np.float64), axis=1)
    return out


def load_events(events_csv: Path, spans: TickerSpans, code: str,
                start: int, end: int) -> dict[str, list[int]]:
    """permaticker -> sorted session dates carrying `code` (e.g. '22')."""
    out: dict[str, list[int]] = {}
    with events_csv.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if code not in (row.get("eventcodes") or "").split("|"):
                continue
            d = row["date"]
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if not (start <= ymd <= end):
                continue
            perma = spans.resolve((row.get("ticker") or "").strip(), ymd)
            if perma:
                out.setdefault(perma, []).append(ymd)
    for v in out.values():
        v.sort()
    return out
