"""Market and risk-free daily series for market-model betas.

Moore & Velikov's `make_daily_betas.m` opens with

    load dret
    load dff
    load ddates

and then uses `dmkt` and `drf` without loading anything else, so both come from
`dff` -- the daily Fama-French factor file of the AssayingAnomalies toolkit.
The Fama-French market factor *is* the CRSP value-weighted excess return on US
common stocks; Ken French's own daily file says so in its first line ("This file
was created by using the 202607 CRSP database").

So the closest available series is not something we rebuild from the licensed
price data -- it is French's published daily `Mkt-RF` and `RF`, which are free.
That is what `load_ff_daily` reads.

The value-weighted series below, built from our own panel, is therefore **not**
the market proxy.
It is a diagnostic: comparing it to French tells us how representative our
eligible universe is, which is a fact about our panel worth knowing before any
signal is built on it. `ew_market_return` exists only so the equal-weighted
alternative can be shown to be worse on the same axes.

Every loader here takes a mandatory `end` and refuses to return a single
observation after it.
"""

from __future__ import annotations

import io
import logging
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

FF_DAILY_URL = ("https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
                "F-F_Research_Data_Factors_daily_CSV.zip")

#: French quotes factors in percent.
_PCT = 0.01


@dataclass(frozen=True)
class FactorSeries:
    """Daily market and risk-free series, in decimal returns."""
    sessions: np.ndarray            # yyyymmdd int64, ascending, unique
    mkt_rf: np.ndarray              # float64, excess return of the market
    rf: np.ndarray                  # float64

    def __post_init__(self) -> None:
        n = len(self.sessions)
        if not (len(self.mkt_rf) == len(self.rf) == n):
            raise ValueError("factor arrays disagree in length")
        if n and not np.all(np.diff(self.sessions) > 0):
            raise ValueError("sessions must be strictly ascending")

    def aligned_to(self, sessions: list[int] | np.ndarray) -> "FactorSeries":
        """Reindex onto a panel's sessions, NaN where French has no row.

        NaN rather than zero, and rather than a forward fill: a missing market
        return must propagate into a missing beta, not quietly become a day on
        which the market did not move.
        """
        want = np.asarray(sessions, dtype=np.int64)
        ix = np.searchsorted(self.sessions, want)
        ix_clipped = np.clip(ix, 0, len(self.sessions) - 1)
        hit = (ix < len(self.sessions)) & (self.sessions[ix_clipped] == want)
        mkt = np.where(hit, self.mkt_rf[ix_clipped], np.nan)
        rf = np.where(hit, self.rf[ix_clipped], np.nan)
        missing = int((~hit).sum())
        if missing:
            log.warning("%d of %d panel sessions have no Fama-French row",
                        missing, len(want))
        return FactorSeries(want, mkt, rf)


def fetch_ff_daily(cache_dir: Path, *, force: bool = False) -> Path:
    """Download the raw zip once and keep it as provenance. Never parsed here."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / "F-F_Research_Data_Factors_daily_CSV.zip"
    if dest.exists() and not force:
        return dest
    with urllib.request.urlopen(FF_DAILY_URL, timeout=60) as r:
        body = r.read()
    dest.write_bytes(body)
    log.info("fetched %s (%d bytes)", dest.name, len(body))
    return dest


def parse_ff_daily(text: str, *, end: date) -> FactorSeries:
    """Parse French's daily factor CSV, truncated at `end` inclusive.

    The file is three prose lines, a blank, a header row, then `yyyymmdd,Mkt-RF,
    SMB,HML,RF` until a blank line and a copyright notice.
    """
    e_i = end.year * 10000 + end.month * 100 + end.day
    days: list[int] = []
    mkt: list[float] = []
    rf: list[float] = []
    seen_header = False
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if not seen_header:
            seen_header = s.lower().startswith(",mkt-rf")
            continue
        head, _, rest = s.partition(",")
        if len(head) != 8 or not head.isdigit():
            break                                   # copyright line ends the block
        d = int(head)
        if d > e_i:
            continue
        cols = rest.split(",")
        if len(cols) < 4:
            continue
        days.append(d)
        mkt.append(float(cols[0]) * _PCT)
        rf.append(float(cols[3]) * _PCT)

    out = FactorSeries(np.asarray(days, dtype=np.int64),
                       np.asarray(mkt, dtype=np.float64),
                       np.asarray(rf, dtype=np.float64))
    if len(out.sessions) and int(out.sessions[-1]) > e_i:
        raise AssertionError("parse_ff_daily returned a session after `end`")
    log.info("Fama-French daily: %d sessions, %s..%s",
             len(out.sessions),
             out.sessions[0] if len(out.sessions) else "-",
             out.sessions[-1] if len(out.sessions) else "-")
    return out


def load_ff_daily(path: Path, *, end: date) -> FactorSeries:
    """Read the cached zip (or a plain csv) and truncate at `end`."""
    p = Path(path)
    if p.suffix == ".zip":
        with zipfile.ZipFile(p) as z:
            text = z.read(z.namelist()[0]).decode("latin-1")
    else:
        text = p.read_text(encoding="latin-1")
    return parse_ff_daily(text, end=end)


# ----------------------------------------------------------------- diagnostics

def _simple_returns(prices: np.ndarray) -> np.ndarray:
    """(sec, sess) total-return prices -> (sec, sess) returns, NaN in column 0.

    A return needs a strictly positive previous price and a finite current one,
    so a security that stops trading contributes nothing after its last print
    rather than a spurious zero.
    """
    px = np.asarray(prices, dtype=np.float64)
    out = np.full(px.shape, np.nan, dtype=np.float64)
    p0, p1 = px[:, :-1], px[:, 1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        ok = (p0 > 0) & np.isfinite(p0) & np.isfinite(p1)
        out[:, 1:] = np.where(ok, p1 / p0 - 1.0, np.nan)
    return out


def vw_market_return(prices: np.ndarray, marketcap: np.ndarray,
                     eligible: np.ndarray | None = None, *,
                     min_names: int = 100) -> tuple[np.ndarray, np.ndarray]:
    """Lagged-cap value-weighted market return of our own panel.

        R_m,t = sum_i( MCap_i,t-1 * R_i,t ) / sum_i( MCap_i,t-1 )

    The weight is the market cap at t-1, which is known before the return over
    (t-1, t) happens. Using the cap at t would put the numerator's own price
    move into its weight -- the same interval appearing on both sides.

    A security counts at t only if its t-1 cap is finite and positive, its
    return over (t-1, t) is finite, and (when given) `eligible` marks it at t-1.
    Anything else -- a delisting, a missing cap, a first session with no prior
    price -- drops out of both numerator and denominator, so the weights still
    sum to one over the names that actually contributed.

    Returns (market return, contributing-name count) per session, NaN where
    fewer than `min_names` securities qualified.
    """
    rets = _simple_returns(prices)
    cap = np.asarray(marketcap, dtype=np.float64)
    if cap.shape != rets.shape:
        raise ValueError(f"marketcap {cap.shape} does not match prices {rets.shape}")

    w = np.full(rets.shape, np.nan, dtype=np.float64)
    w[:, 1:] = cap[:, :-1]                          # the lag, and the whole point
    if eligible is not None:
        el = np.asarray(eligible, dtype=bool)
        if el.shape != rets.shape:
            raise ValueError("eligible does not match prices")
        lagged_el = np.zeros(rets.shape, dtype=bool)
        lagged_el[:, 1:] = el[:, :-1]
        w = np.where(lagged_el, w, np.nan)

    use = np.isfinite(w) & (w > 0) & np.isfinite(rets)
    wt = np.where(use, w, 0.0)
    rt = np.where(use, rets, 0.0)

    denom = wt.sum(axis=0)
    numer = (wt * rt).sum(axis=0)
    n = use.sum(axis=0).astype(np.int64)
    with np.errstate(invalid="ignore", divide="ignore"):
        mkt = np.where((n >= min_names) & (denom > 0), numer / denom, np.nan)
    return mkt, n


def ew_market_return(prices: np.ndarray, eligible: np.ndarray | None = None, *,
                     min_names: int = 100) -> tuple[np.ndarray, np.ndarray]:
    """Equal-weighted panel mean return. Present only as the comparison case."""
    rets = _simple_returns(prices)
    use = np.isfinite(rets)
    if eligible is not None:
        lagged_el = np.zeros(rets.shape, dtype=bool)
        lagged_el[:, 1:] = np.asarray(eligible, dtype=bool)[:, :-1]
        use &= lagged_el
    n = use.sum(axis=0).astype(np.int64)
    tot = np.where(use, rets, 0.0).sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mkt = np.where(n >= min_names, tot / np.maximum(n, 1), np.nan)
    return mkt, n


def compare_series(a: np.ndarray, b: np.ndarray) -> dict[str, float]:
    """Construction-level comparison of two daily series. No returns of any
    strategy are involved, and nothing here may be used to choose between them
    on profitability."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    ok = np.isfinite(a) & np.isfinite(b)
    n = int(ok.sum())
    if n < 3:
        return {"n": float(n)}
    x, y = a[ok], b[ok]
    return {
        "n": float(n),
        "corr": float(np.corrcoef(x, y)[0, 1]),
        "mean_a_bp": float(x.mean() * 1e4),
        "mean_b_bp": float(y.mean() * 1e4),
        "vol_a_ann": float(x.std(ddof=1) * np.sqrt(252)),
        "vol_b_ann": float(y.std(ddof=1) * np.sqrt(252)),
        "rmse_bp": float(np.sqrt(((x - y) ** 2).mean()) * 1e4),
        "beta_a_on_b": float(np.cov(x, y, ddof=1)[0, 1] / np.var(y, ddof=1)),
    }


def load_daily_marketcap(daily_csv: Path, spans, sec_ix: dict[str, int],
                         sess_ix: dict[int, int], *, end: date) -> np.ndarray:
    """Stream the daily market-cap file into a (sec, sess) matrix, in dollars.

    NaN-initialised, not zero: a zero is a finite number and would make a
    non-trading security look like the smallest firm alive. That mistake has
    already cost this project one run.
    """
    e_i = end.year * 10000 + end.month * 100 + end.day
    mcap = np.full((len(sec_ix), len(sess_ix)), np.nan, dtype=np.float64)
    kept = seen = 0
    with Path(daily_csv).open(encoding="utf-8-sig") as fh:
        fh.readline()
        for line in fh:
            parts = line.rstrip("\n").split(",")
            if len(parts) <= 6 or not parts[6]:
                continue
            seen += 1
            d = parts[1]
            if len(d) < 10:
                continue
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if ymd > e_i:
                continue                            # the boundary, enforced on read
            j = sess_ix.get(ymd)
            if j is None:
                continue
            perma = spans.resolve(parts[0], ymd)
            if perma is None:
                continue
            i = sec_ix.get(perma)
            if i is None:
                continue
            mcap[i, j] = float(parts[6]) * 1e6      # market cap is in USD millions
            kept += 1
    log.info("marketcap: %d/%d rows kept, %d finite cells", kept, seen,
             int(np.isfinite(mcap).sum()))
    return mcap
