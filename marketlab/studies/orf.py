"""Oil-response-forecast calibration: constants, boundary guards, oil data.

Implements the data layer of `docs/OIL_ORF_CALIBRATION_PREREGISTRATION.md`.
Everything here is frozen by that document. No signal, portfolio or return is
computed in this module.

The boundary guards are the point. `CALIBRATION / MOORE_VELIKOV_ORF / PRE2015`
may read nothing dated 2015-01-01 or later, because the published strategy's
sample runs to 2021 and reproducing it to that endpoint would spend the entire
validation period and two years of holdout on a calibration.
"""

from __future__ import annotations

import logging
import urllib.request
from datetime import date
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

# ---- frozen boundaries -------------------------------------------------------
CALIBRATION_END = date(2014, 12, 31)
VALIDATION_START = date(2015, 1, 1)
CALIBRATION_END_I = 20141231
CALIBRATION_END_YM = 201412

# ---- frozen algorithm constants, read from the authors' MATLAB ---------------
BETA_WINDOW_DAYS = 252          # make_daily_betas.m: hor = 252
CAR_DAYS = (-1, 0, 1)           # make_weighting_function.m: lag, self, lead
WEIGHT_EXPONENT = 2             # makeWghtFctn.m: 1 ./ daysSinceQtrStart .^ 2
HORIZON_MONTHS = 36             # make_oil_response_forecasts.m: horizon = 12 * 3
MIN_QUARTERS = 12               # make_oil_response_forecasts.m: min_quarters = 12
OIL_LAG_QUARTERS = 1            # makeCommodityBetas.m: x runs i-36:3:i-3
QUARTER_END_MONTHS = (3, 6, 9, 12)
OIL_START_YM = 197001           # make_oil_prices.m starts 1970-01-01

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
#: make_oil_prices.m: OILPRICE 1970-01..2013-07, then MCOILWTICO from 2013-08.
#: Both are monthly-native, so FRED's `frequency=m, aggregation=eop` request in
#: the authors' code is an identity on them and the plain CSV is the same data.
OIL_SPLICE = (("OILPRICE", OIL_START_YM, 201307), ("MCOILWTICO", 201308, None))


class BoundaryViolation(AssertionError):
    """Something reached for a date the calibration is not allowed to see."""


def refuse_if_not_pre2015(end: date) -> None:
    if end >= VALIDATION_START:
        raise BoundaryViolation(
            f"end={end} reaches validation/holdout; the ORF calibration is "
            f"bounded at {CALIBRATION_END}")


def assert_bounded(days, label: str, *, end_i: int = CALIBRATION_END_I) -> None:
    """Every element of `days` (yyyymmdd or yyyymm) must be at or before `end`.

    Accepts both granularities so the same guard covers daily sessions and the
    monthly oil series; a yyyymm is compared against the truncated boundary.
    """
    arr = np.asarray(days)
    if arr.size == 0:
        return
    hi = int(np.nanmax(arr.astype(np.int64)))
    bound = end_i if hi > 999999 else end_i // 100
    if hi > bound:
        raise BoundaryViolation(f"{label}: maximum date {hi} exceeds {bound}")
    log.info("%s bounded: max=%d <= %d", label, hi, bound)


# ---- oil ---------------------------------------------------------------------

def fetch_fred(series_id: str, cache_dir: Path, *, force: bool = False) -> Path:
    """Download one FRED series as CSV and cache it. Raw, untruncated, and never
    read by research code except through `load_oil_monthly`."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / f"{series_id}.csv"
    if dest.exists() and not force:
        return dest
    req = urllib.request.Request(
        FRED_CSV.format(sid=series_id),
        headers={"User-Agent": "market-lab research"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
    dest.write_bytes(body)
    log.info("fetched FRED %s (%d bytes)", series_id, len(body))
    return dest


def parse_fred_monthly(text: str) -> dict[int, float]:
    """FRED CSV -> {yyyymm: level}. A '.' is FRED's missing marker."""
    out: dict[int, float] = {}
    for i, line in enumerate(text.splitlines()):
        s = line.strip()
        if not s or i == 0:
            continue
        d, _, v = s.partition(",")
        if len(d) < 7 or not v or v == ".":
            continue
        out[int(d[0:4]) * 100 + int(d[5:7])] = float(v)
    return out


def load_oil_monthly(cache_dir: Path, *, end_ym: int = CALIBRATION_END_YM
                     ) -> tuple[np.ndarray, np.ndarray]:
    """Spliced monthly WTI level, truncated at `end_ym` inclusive.

    Splice exactly as `make_oil_prices.m` does: OILPRICE through 2013-07, then
    MCOILWTICO. Months are taken from the observation date itself
    (`yyyymm = 100*year + month`), so a 2013-07-01 observation is July 2013.
    """
    levels: dict[int, float] = {}
    for sid, lo, hi in OIL_SPLICE:
        path = fetch_fred(sid, cache_dir)
        series = parse_fred_monthly(path.read_text(encoding="utf-8"))
        for ym, v in series.items():
            if ym < lo or (hi is not None and ym > hi) or ym > end_ym:
                continue
            levels[ym] = v

    months = np.asarray(sorted(levels), dtype=np.int64)
    values = np.asarray([levels[m] for m in months], dtype=np.float64)
    assert_bounded(months, "oil monthly levels", end_i=end_ym * 100 + 31)
    gaps = _month_gaps(months)
    if gaps:
        log.warning("oil series has %d month gaps, first at %s", len(gaps), gaps[0])
    log.info("oil: %d months, %d..%d", len(months),
             months[0] if len(months) else -1, months[-1] if len(months) else -1)
    return months, values


def _month_gaps(months: np.ndarray) -> list[int]:
    gaps = []
    for a, b in zip(months[:-1], months[1:]):
        ya, ma = divmod(int(a), 100)
        expect = ya * 100 + ma + 1 if ma < 12 else (ya + 1) * 100 + 1
        if int(b) != expect:
            gaps.append(int(a))
    return gaps


def quarterly_transforms(months: np.ndarray, levels: np.ndarray
                         ) -> tuple[np.ndarray, np.ndarray]:
    """Three-month change and return, aligned to `months`.

        quarterlyChanges = level - lag(level, 3)
        quarterlyReturns = level / lag(level, 3) - 1

    Positional lag of three rows, matching MATLAB's `lag(x,3,nan)`. A gap in the
    month sequence would make that not a true three-month lag, which is why
    `load_oil_monthly` reports gaps.
    """
    lv = np.asarray(levels, dtype=np.float64)
    lag = np.full(lv.shape, np.nan)
    lag[3:] = lv[:-3]
    with np.errstate(invalid="ignore", divide="ignore"):
        changes = lv - lag
        returns = np.where(lag > 0, lv / lag - 1.0, np.nan)
    return changes, returns
