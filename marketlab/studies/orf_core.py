"""Oil-response-forecast estimator, implementing the published MATLAB exactly.

Every formula below is traced to a line of
github.com/velikov-mihail/Moore-Velikov and, for the inputs, to the
AssayingAnomalies library-update functions that build them. The traces are
recorded in `docs/OIL_ORF_CALIBRATION_PREREGISTRATION.md` §1 and §2a.

The one semantic detail that governs everything here:

    `dret` is the CRSP *raw* daily holding-period return, delisting-adjusted,
    with NO risk-free rate removed  (makeCRSPDailyData.m -> dret_x_dl from
    crsp_dsf.ret; makeCRSPDailyDerivedVariables.m -> dret = dret_x_dl with
    crsp_dsedelist.dlret written in).

    `dmkt` and `drf` are Ken French's daily Mkt-RF and RF, divided by 100
    (getFFDailyFactors.m). `dmkt` is therefore ALREADY an excess return.

So the risk-free rate is subtracted in the beta regression and *not* in the
abnormal return. Mixing those two conventions is the failure this module's
tests are built to catch.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

BETA_WINDOW = 252
MIN_BETA_OBS = 252          # make_daily_betas.m regresses only all-finite windows


# --------------------------------------------------------------- daily returns

@dataclass
class ReturnPanel:
    permatickers: list[str]
    sessions: np.ndarray            # yyyymmdd, ascending
    rets: np.ndarray                # (sec, sess) float32, total return
    exchange: list[str]


def load_return_panel(stocks_csv: Path, spans, keep: list[str],
                      sessions: np.ndarray, exchange: dict[str, str]) -> ReturnPanel:
    """Total-return panel on a given session calendar, in one streaming pass.

    The calendar is supplied rather than discovered because Ken French's daily
    factor file is on the CRSP trading calendar, which is the calendar the
    authors' `ddates` comes from. Rows on a date outside it are counted and
    dropped.
    """
    sec_ix = {p: i for i, p in enumerate(keep)}
    six = {int(d): i for i, d in enumerate(sessions)}
    lo, hi = int(sessions[0]), int(sessions[-1])

    px = np.full((len(keep), len(sessions)), np.nan, dtype=np.float32)
    kept = off_calendar = 0
    with Path(stocks_csv).open(encoding="utf-8-sig") as fh:
        fh.readline()
        for line in fh:
            p = line.split(",")
            if len(p) < 8:
                continue
            d = p[1]
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if ymd < lo or ymd > hi:
                continue
            j = six.get(ymd)
            if j is None:
                off_calendar += 1
                continue
            perma = spans.resolve(p[0], ymd)
            if perma is None:
                continue
            i = sec_ix.get(perma)
            if i is None:
                continue
            try:
                ca = float(p[7])
            except ValueError:
                continue
            if ca > 0:
                px[i, j] = ca
                kept += 1
    log.info("price panel: %d cells kept, %d rows on dates outside the "
             "Fama-French calendar", kept, off_calendar)

    rets = np.full(px.shape, np.nan, dtype=np.float32)
    p0, p1 = px[:, :-1], px[:, 1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        rets[:, 1:] = np.where((p0 > 0) & np.isfinite(p1), p1 / p0 - 1.0, np.nan)
    log.info("returns: %d finite cells", int(np.isfinite(rets).sum()))
    return ReturnPanel(keep, sessions, rets, [exchange.get(p, "") for p in keep])


# ------------------------------------------------------------------ step 1: beta

def rolling_dimson_beta(rets: np.ndarray, mkt: np.ndarray, rf: np.ndarray, *,
                        window: int = BETA_WINDOW, min_obs: int = MIN_BETA_OBS,
                        chunk: int = 2000) -> np.ndarray:
    r"""`make_daily_betas.m`, vectorised.

    For each security j and session t,

        y_s      = r_{j,s} - rf_s                      for s in (t-window, t]
        X_s      = [1, m_s, m_{s-1}]
        b        = argmin || y - X b ||^2
        beta_jt  = b_1 + b_2                           (res.beta(2)+res.beta(3))

    `m` is already an excess return, so subtracting `rf` from the left side is
    what the published code does and is not a redundancy to be tidied away.

    X is identical across securities, so (X'X) is formed once per session and
    only X'y varies -- three rolling sums per security, taken with cumulative
    sums. The all-finite-window rule of the original (`isfinite(sum(thisY,1))`)
    is kept as `min_obs`, defaulting to the full window.
    """
    n_sec, n_sess = rets.shape
    x1 = np.asarray(mkt, dtype=np.float64)
    x2 = np.concatenate(([np.nan], x1[:-1]))            # lag(dmkt,1,nan)
    rf = np.asarray(rf, dtype=np.float64)

    xok = np.isfinite(x1) & np.isfinite(x2) & np.isfinite(rf)
    x1z, x2z = np.where(xok, x1, 0.0), np.where(xok, x2, 0.0)

    def win(c):
        """Rolling sum over the `window` sessions ending at each index."""
        cc = np.concatenate(([0.0], np.cumsum(c)))       # length n_sess + 1
        out = np.full(n_sess, np.nan)
        out[window - 1:] = cc[window:] - cc[:n_sess - window + 1]
        return out

    n_w = win(xok.astype(np.float64))
    s1, s2 = win(x1z), win(x2z)
    s11, s22, s12 = win(x1z * x1z), win(x2z * x2z), win(x1z * x2z)

    # Per-session inverse of the 3x3 normal matrix, and the row combination
    # that yields b_1 + b_2 directly.
    w0 = np.full(n_sess, np.nan)
    w1 = np.full(n_sess, np.nan)
    w2 = np.full(n_sess, np.nan)
    for t in range(window - 1, n_sess):
        if not np.isfinite(n_w[t]) or n_w[t] < window:
            continue
        A = np.array([[n_w[t], s1[t], s2[t]],
                      [s1[t], s11[t], s12[t]],
                      [s2[t], s12[t], s22[t]]])
        try:
            inv = np.linalg.inv(A)
        except np.linalg.LinAlgError:
            continue
        row = inv[1] + inv[2]
        w0[t], w1[t], w2[t] = row

    beta = np.full((n_sec, n_sess), np.nan, dtype=np.float32)
    for a in range(0, n_sec, chunk):
        b = min(a + chunk, n_sec)
        y = rets[a:b].astype(np.float64) - rf[None, :]
        ok = np.isfinite(y) & xok[None, :]
        yz = np.where(ok, y, 0.0)

        def cw(m):
            cc = np.concatenate((np.zeros((m.shape[0], 1)), np.cumsum(m, axis=1)), axis=1)
            return cc[:, window:] - cc[:, :-window]

        sy = cw(yz)
        sx1y = cw(x1z[None, :] * yz)
        sx2y = cw(x2z[None, :] * yz)
        nobs = cw(ok.astype(np.float64))

        est = (w0[None, window - 1:] * sy + w1[None, window - 1:] * sx1y
               + w2[None, window - 1:] * sx2y)
        est = np.where(nobs >= min_obs, est, np.nan)
        beta[a:b, window - 1:] = est.astype(np.float32)

    log.info("dimson betas: %d finite of %d cells",
             int(np.isfinite(beta).sum()), beta.size)
    return beta


# ------------------------------------------------------------------ step 2: CAR3

def abnormal_returns(rets: np.ndarray, beta: np.ndarray, mkt: np.ndarray) -> np.ndarray:
    r"""`xret = dret - dcapmb .* dmkt`  (make_weighting_function.m).

    The raw return, not the excess return. `x_{j,t} = r_{j,t} - b_{j,t} m_t`.
    """
    m = np.asarray(mkt, dtype=np.float32)
    return rets - beta * m[None, :]


def car3(xret: np.ndarray) -> np.ndarray:
    r"""`(1+lag(xret,1)).*(1+xret).*(1+lead(xret,1))-1`.

        CAR3_{j,t} = (1+x_{j,t-1})(1+x_{j,t})(1+x_{j,t+1}) - 1

    A product of gross returns, not a sum. Any of the three missing makes the
    window missing.
    """
    out = np.full(xret.shape, np.nan, dtype=np.float32)
    out[:, 1:-1] = (1.0 + xret[:, :-2]) * (1.0 + xret[:, 1:-1]) * (1.0 + xret[:, 2:]) - 1.0
    return out


# ------------------------------------------------------------------ step 3: wCAR3

def weighted_car3(car: np.ndarray, announcements: dict, industry: np.ndarray,
                  quarter_months: list[int], sess_ym: np.ndarray,
                  quarter_end_ord: dict[int, int]) -> tuple[np.ndarray, dict]:
    r"""`makeWghtFctn.m`.

        wCAR3_{i,j} = sum_d w_d CAR3_{j,d} / sum_d w_d
        w_d         = 1 / (days since the prior quarter end)^2

    `d` runs over the announcement dates of firm j's *industry* during calendar
    quarter i, and `CAR3_{j,d}` is firm **j's own** abnormal return on those
    days. The published code overwrites the peer permnos with j's before the
    join, so this is a firm's sensitivity to its industry's reporting season,
    not an average of its peers' reactions.

    A firm gets a value only if it announced in that quarter itself, matching
    the original's loop over announcing rows.
    """
    n_sec = car.shape[0]
    w = np.full((n_sec, len(quarter_months)), np.nan, dtype=np.float32)
    stats = {"quarters": 0, "industry_quarters": 0, "announcements": 0,
             "nonpositive_gap": 0}

    for qi, ym in enumerate(quarter_months):
        rows = announcements.get(ym)
        if not rows:
            continue
        qend_ord = quarter_end_ord[ym]
        stats["quarters"] += 1

        by_ind: dict[int, list[tuple[int, int, int]]] = {}
        for sec, sess_j, day_ord in rows:
            ind = industry[sec]
            if ind <= 0:
                continue
            gap = day_ord - qend_ord
            if gap <= 0:
                stats["nonpositive_gap"] += 1
                continue
            by_ind.setdefault(ind, []).append((sec, sess_j, gap))

        for ind, group in by_ind.items():
            stats["industry_quarters"] += 1
            stats["announcements"] += len(group)
            members = np.array([g[0] for g in group], dtype=np.int64)
            cols = np.array([g[1] for g in group], dtype=np.int64)
            wts = np.array([1.0 / (g[2] ** 2) for g in group], dtype=np.float64)

            block = car[np.ix_(members, cols)].astype(np.float64)   # (n_ann, n_dates)
            ok = np.isfinite(block)
            num = np.where(ok, block * wts[None, :], 0.0).sum(axis=1)
            den = np.where(ok, wts[None, :], 0.0).sum(axis=1)
            with np.errstate(invalid="ignore", divide="ignore"):
                vals = np.where(den > 0, num / den, np.nan)
            w[members, qi] = vals.astype(np.float32)

    log.info("wCAR3: %d quarters, %d industry-quarters, %d announcements, "
             "%d finite cells", stats["quarters"], stats["industry_quarters"],
             stats["announcements"], int(np.isfinite(w).sum()))
    return w, stats


# ------------------------------------------------------------- steps 5 and 6

def commodity_betas(wcar: np.ndarray, oil_x: np.ndarray, *,
                    n_quarters: int = 12, min_quarters: int = 12
                    ) -> tuple[np.ndarray, np.ndarray]:
    r"""`makeCommodityBetas.m` then `makePredictedCAR.m`.

        y_q = wCAR3_{i-3(n-q), j}          q = 1..12   (ending at the formation quarter)
        x_q = oil_{i-3(n-q)-3}             q = 1..12   (lagged one quarter)
        beta_{i,j} = sum (x-xbar)(y-ybar) / sum (x-xbar)^2
        predicted_{i,j} = beta_{i,j} * oil_i

    `wcar` and `oil_x` are both indexed by quarter, aligned, so the one-quarter
    lag is a shift of one column. Returns (beta, predicted).
    """
    n_sec, n_q = wcar.shape
    beta = np.full((n_sec, n_q), np.nan, dtype=np.float64)
    for i in range(n_q):
        ys = i - n_quarters + 1
        xs = ys - 1
        if xs < 0:
            continue
        Y = wcar[:, ys:i + 1].astype(np.float64)            # (sec, 12)
        x = oil_x[xs:xs + n_quarters].astype(np.float64)    # (12,)
        if not np.isfinite(x).all():
            continue
        ok = np.isfinite(Y)
        n_ok = ok.sum(axis=1)
        xc = x - x.mean()
        denom = float((xc * xc).sum())
        if denom <= 0:
            continue
        # sum(xc) == 0 over the window, so sum(xc*(y-ybar)) == sum(xc*y). That
        # identity holds only when every y in the window is present, which is
        # exactly what min_quarters == n_quarters enforces.
        num = (np.where(ok, Y, 0.0) * xc[None, :]).sum(axis=1)
        beta[:, i] = np.where(n_ok >= min_quarters, num / denom, np.nan)

    predicted = beta * np.asarray(oil_x, dtype=np.float64)[None, :]
    log.info("commodity betas: %d finite; predictedCAR: %d finite",
             int(np.isfinite(beta).sum()), int(np.isfinite(predicted).sum()))
    return beta, predicted
