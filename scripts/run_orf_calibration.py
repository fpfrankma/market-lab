"""CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 -- runner.

Implements `docs/OIL_ORF_CALIBRATION_PREREGISTRATION.md`. Development only:
nothing dated 2015-01-01 or later may be read, and the runner refuses any end
that reaches validation or holdout.

    python scripts/run_orf_calibration.py --end 2014-12-31

Exit codes
    0  completed
    2  REFUSED -- the requested end reaches validation or holdout
"""

from __future__ import annotations

import argparse
import calendar
import json
import logging
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from marketlab.features.industry import load_definitions          # noqa: E402
from marketlab.studies.market_return import (                     # noqa: E402
    fetch_ff_daily, load_ff_daily,
)
from marketlab.studies.monthly import build_monthly_panel, load_ticker_spans  # noqa: E402
from marketlab.studies.orf import (                               # noqa: E402
    BoundaryViolation, CALIBRATION_END, MIN_QUARTERS, assert_bounded,
    load_oil_monthly, quarterly_transforms, refuse_if_not_pre2015,
)
from marketlab.studies.orf_core import (                          # noqa: E402
    abnormal_returns, car3, commodity_betas, load_return_panel,
    rolling_dimson_beta, weighted_car3,
)
from marketlab.studies.pit_industry import load_sic_history       # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("orf")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
FF_CACHE = ROOT / "data/vendor/ff"
FRED_CACHE = ROOT / "data/vendor/fred"
DERIVED = ROOT / "data/derived"

# ---- preregistered constants -------------------------------------------------
PANEL_START = date(2003, 6, 1)      # >= 252 sessions before the first event
FIRST_CLEAN_QUARTER = 200412        # first calendar quarter fully covered by events
COMMON_CATEGORIES = {
    "Domestic Common Stock", "Domestic Common Stock Primary Class",
    "Domestic Common Stock Secondary Class", "Canadian Common Stock",
    "Canadian Common Stock Primary Class", "Canadian Common Stock Secondary Class",
}
MAJOR_EXCHANGES = {"NYSE", "NASDAQ", "NYSEMKT"}
NYSE = {"NYSE"}
HOLD_MONTHS = 3
QUINTILES = [20.0, 40.0, 60.0, 80.0]
DECILES = [10.0 * k for k in range(1, 10)]

OIL_SENSITIVE = {"Oil", "Mines", "Coal"}
OIL_INSENSITIVE = {"Banks", "Softw"}


def ymd_to_ord(ymd: int) -> int:
    return date(ymd // 10000, (ymd // 100) % 100, ymd % 100).toordinal()


def month_end_ord(ym: int) -> int:
    y, m = ym // 100, ym % 100
    return date(y, m, calendar.monthrange(y, m)[1]).toordinal()


def prev_quarter(ym: int) -> int:
    y, m = ym // 100, ym % 100
    m -= 3
    if m <= 0:
        y, m = y - 1, m + 12
    return y * 100 + m


def add_months(ym: int, k: int) -> int:
    y, m = ym // 100, ym % 100
    t = (y * 12 + m - 1) + k
    return (t // 12) * 100 + (t % 12) + 1


def quarter_months(first: int, last: int) -> list[int]:
    out, ym = [], first
    while ym <= last:
        out.append(ym)
        ym = add_months(ym, 3)
    return out


def pct(a, q):
    a = a[np.isfinite(a)]
    return np.percentile(a, q) if a.size else np.nan


# ------------------------------------------------------------------ the pipeline

def run(end: date, max_securities: int = 0) -> dict:
    t0 = time.time()
    end_i = end.year * 10000 + end.month * 100 + end.day
    end_ym = end.year * 100 + end.month
    out: dict = {"label": "CALIBRATION / MOORE_VELIKOV_ORF / PRE2015",
                 "end": end.isoformat(), "stages": {}}

    # --- market and risk-free -------------------------------------------------
    ff = load_ff_daily(fetch_ff_daily(FF_CACHE), end=end)
    sessions = ff.sessions[ff.sessions >= PANEL_START.year * 10000
                           + PANEL_START.month * 100 + PANEL_START.day]
    ffa = ff.aligned_to(sessions)
    assert_bounded(sessions, "sessions", end_i=end_i)
    log.info("calendar: %d sessions %d..%d", len(sessions), sessions[0], sessions[-1])

    # --- universe -------------------------------------------------------------
    spans, sic_now, exch, cat = load_ticker_spans(VENDOR / "tickers.csv")
    keep = sorted(p for p in exch
                  if cat.get(p, "") in COMMON_CATEGORIES
                  and exch.get(p, "") in MAJOR_EXCHANGES)
    if max_securities:
        keep = keep[:max_securities]        # benchmark only; never a result run
    sec_ix = {p: i for i, p in enumerate(keep)}
    log.info("universe: %d securities", len(keep))

    # --- point-in-time industry ----------------------------------------------
    hist = load_sic_history(VENDOR / "actions.csv", sic_now, spans=spans)
    sic_stats = hist.validate()
    ff49 = load_definitions(ROOT / "data/ff/Siccodes49.txt", "ff49")
    abbr = {c: ind.abbr for c, ind in ff49.industries.items()}
    _memo: dict[int | None, int] = {}

    def ff49_code(sic: int | None) -> int:
        """Memoised SIC -> FF49 code. The mapping is a pure function of SIC, so
        caching it is a speed change and not a specification change."""
        if sic not in _memo:
            ind = ff49.classify(sic) if sic is not None else None
            _memo[sic] = ind.code if ind else 0
        return _memo[sic]

    # --- prices ---------------------------------------------------------------
    panel = load_return_panel(VENDOR / "stocks.csv", spans, keep, sessions, exch)
    log.info("panel built at t+%.0fs", time.time() - t0)

    # --- steps 1 and 2 --------------------------------------------------------
    beta = rolling_dimson_beta(panel.rets, ffa.mkt_rf, ffa.rf)
    xret = abnormal_returns(panel.rets, beta, ffa.mkt_rf)
    car = car3(xret)
    del xret
    out["stages"]["beta_car3"] = {
        "finite_betas": int(np.isfinite(beta).sum()),
        "securities_with_any_beta": int((np.isfinite(beta).sum(axis=1) > 0).sum()),
        "finite_car3": int(np.isfinite(car).sum()),
        "seconds": round(time.time() - t0, 1),
    }
    del beta
    log.info("CAR3 built at t+%.0fs", time.time() - t0)

    # --- announcements --------------------------------------------------------
    six = {int(d): i for i, d in enumerate(sessions)}
    qms = quarter_months(FIRST_CLEAN_QUARTER, (end_ym // 100) * 100
                         + ((end_ym % 100) // 3) * 3)
    qms = [q for q in qms if q <= end_ym]
    q_ix = {q: i for i, q in enumerate(qms)}

    ann: dict[int, list[tuple[int, int, int]]] = {}
    seen: set[tuple[int, int]] = set()
    n_rows = n_offcal = n_unres = n_dupe = 0
    with (DERIVED / "events_item202_pre2015.csv").open(encoding="utf-8") as fh:
        for line in fh:
            ticker, _, d = line.strip().partition(",")
            if not d:
                continue
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if ymd > end_i:
                continue
            n_rows += 1
            j = six.get(ymd)
            if j is None:
                n_offcal += 1
                continue
            ym = ymd // 100
            qm = (ym // 100) * 100 + ((ym % 100 - 1) // 3) * 3 + 3
            if qm not in q_ix:
                continue
            perma = spans.resolve(ticker, ymd)
            i = sec_ix.get(perma) if perma else None
            if i is None:
                n_unres += 1
                continue
            if (i, qm) in seen:
                n_dupe += 1
                continue
            seen.add((i, qm))
            ann.setdefault(qm, []).append((i, j, ymd_to_ord(ymd)))
    for v in ann.values():
        v.sort(key=lambda r: r[2])
    log.info("announcements: %d rows, %d used, %d off-calendar, %d unresolved, "
             "%d later-in-quarter duplicates",
             n_rows, sum(len(v) for v in ann.values()), n_offcal, n_unres, n_dupe)

    # --- industry per quarter, point in time ---------------------------------
    industry = np.zeros((len(keep), len(qms)), dtype=np.int32)
    for qi, qm in enumerate(qms):
        day = int(f"{qm}{calendar.monthrange(qm // 100, qm % 100)[1]:02d}")
        for p, i in sec_ix.items():
            industry[i, qi] = ff49_code(hist.sic_at(p, day))
    changed = int((industry[:, 0] != industry[:, -1]).sum())
    log.info("FF49 assigned; %d securities change industry within the window",
             changed)

    # --- step 3 ---------------------------------------------------------------
    qend_ord = {qm: month_end_ord(prev_quarter(qm)) for qm in qms}
    wcar = np.full((len(keep), len(qms)), np.nan, dtype=np.float32)
    wstats = {"quarters": 0, "industry_quarters": 0, "announcements": 0,
              "nonpositive_gap": 0}
    for qi, qm in enumerate(qms):
        block, st = weighted_car3(car, {qm: ann.get(qm, [])}, industry[:, qi],
                                  [qm], sessions, qend_ord)
        wcar[:, qi] = block[:, 0]
        for k in wstats:
            wstats[k] += st[k]
    del car
    out["stages"]["wcar3"] = {**wstats, "finite": int(np.isfinite(wcar).sum()),
                              "quarter_months": [qms[0], qms[-1]],
                              "per_quarter": [int(np.isfinite(wcar[:, i]).sum())
                                              for i in range(len(qms))]}
    log.info("wCAR3 built at t+%.0fs", time.time() - t0)

    # --- step 4: oil ----------------------------------------------------------
    months, levels = load_oil_monthly(FRED_CACHE, end_ym=end_ym)
    ch, rt = quarterly_transforms(months, levels)
    mix = {int(m): i for i, m in enumerate(months)}
    oil_ch = np.array([ch[mix[q]] if q in mix else np.nan for q in qms])
    oil_rt = np.array([rt[mix[q]] if q in mix else np.nan for q in qms])
    assert_bounded(np.array(qms), "quarter months", end_i=end_i)

    # --- steps 5 and 6 --------------------------------------------------------
    cbeta, pred = commodity_betas(wcar, oil_ch, n_quarters=MIN_QUARTERS,
                                  min_quarters=MIN_QUARTERS)
    cbeta_r, pred_r = commodity_betas(wcar, oil_rt, n_quarters=MIN_QUARTERS,
                                      min_quarters=MIN_QUARTERS)

    # --- monthly returns and market cap --------------------------------------
    first_form = next(i for i in range(len(qms)) if np.isfinite(cbeta[:, i]).any())
    mpanel = build_monthly_panel(VENDOR / "tickers.csv", VENDOR / "stocks.csv",
                                 VENDOR / "daily.csv",
                                 start_yyyymm=qms[first_form], end_yyyymm=end_ym)
    assert_bounded(np.array(mpanel.months), "monthly panel", end_i=end_i)
    m_ix = {m: i for i, m in enumerate(mpanel.months)}
    m_sec = {p: i for i, p in enumerate(mpanel.permatickers)}
    xwalk = np.array([m_sec.get(p, -1) for p in keep])
    log.info("monthly panel at t+%.0fs", time.time() - t0)

    # --- step 7: portfolios ---------------------------------------------------
    results = {}
    for tag, signal in (("changes", pred), ("returns", pred_r)):
        results[tag] = sort_and_hold(signal, qms, first_form, end_ym, mpanel,
                                     m_ix, xwalk, panel.exchange)

    out["diagnostics"] = diagnostics(cbeta, pred, wcar, industry, qms, first_form,
                                     abbr, oil_ch, sic_stats, changed,
                                     {"rows": n_rows, "off_calendar": n_offcal,
                                      "unresolved": n_unres, "duplicates": n_dupe})
    out["portfolios"] = results
    out["seconds"] = round(time.time() - t0, 1)
    return out


def sort_and_hold(signal, qms, first_form, end_ym, mpanel, m_ix, xwalk, exchange):
    """Quarterly formation, NYSE and all-stock breakpoints, value weighted."""
    exch = np.array(exchange)
    res: dict = {}
    for scheme, cuts in (("quintile", QUINTILES), ("decile", DECILES)):
        for bp in ("nyse", "all"):
            rows, dates = [], []
            for i in range(first_form, len(qms)):
                form = qms[i]
                exit_m = add_months(form, HOLD_MONTHS)
                if exit_m > end_ym or form not in m_ix or exit_m not in m_ix:
                    continue
                a, b = m_ix[form], m_ix[exit_m]
                sig = signal[:, i]
                ok = np.isfinite(sig) & (xwalk >= 0)
                idx = np.where(ok)[0]
                if idx.size == 0:
                    continue
                mi = xwalk[idx]
                cap = mpanel.marketcap[mi, a]
                p0, p1 = mpanel.close[mi, a], mpanel.close[mi, b]
                with np.errstate(invalid="ignore", divide="ignore"):
                    ret = np.where((p0 > 0) & np.isfinite(p1), p1 / p0 - 1.0, np.nan)
                good = np.isfinite(cap) & (cap > 0) & np.isfinite(ret)
                if good.sum() < 50:
                    continue
                s, c, r, e = sig[idx][good], cap[good], ret[good], exch[idx][good]

                ref = s[np.isin(e, list(NYSE))] if bp == "nyse" else s
                if ref.size < 20:
                    continue
                edges = np.percentile(ref, cuts)
                bins = np.searchsorted(edges, s, side="right")
                port = []
                for k in range(len(cuts) + 1):
                    sel = bins == k
                    port.append(float((c[sel] * r[sel]).sum() / c[sel].sum())
                                if c[sel].sum() > 0 else np.nan)
                rows.append(port)
                dates.append(form)
            if not rows:
                continue
            arr = np.array(rows)
            ls = arr[:, -1] - arr[:, 0]
            res[f"{scheme}_{bp}"] = {
                "formations": len(dates),
                "first": dates[0], "last": dates[-1],
                "portfolio_mean_pct": [round(100 * float(np.nanmean(arr[:, k])), 3)
                                       for k in range(arr.shape[1])],
                "long_short_mean_pct": round(100 * float(np.nanmean(ls)), 3),
                "long_short_sd_pct": round(100 * float(np.nanstd(ls, ddof=1)), 3),
                "long_short_t": round(float(np.nanmean(ls) / (np.nanstd(ls, ddof=1)
                                      / np.sqrt(len(ls)))), 3),
                "annualised_sharpe": round(float(np.nanmean(ls) /
                                           np.nanstd(ls, ddof=1) * np.sqrt(4)), 3),
                "positive_quarters": int((ls > 0).sum()),
            }
    return res


def diagnostics(cbeta, pred, wcar, industry, qms, first_form, abbr, oil_ch,
                sic_stats, industry_changes, ann_stats):
    d: dict = {"sic_history": sic_stats, "industry_changes_in_window":
               industry_changes, "announcements": ann_stats}
    rows = []
    for i in range(first_form, len(qms)):
        b, p = cbeta[:, i], pred[:, i]
        fb = b[np.isfinite(b)]
        if fb.size == 0:
            continue
        prev = cbeta[:, i - 1]
        both = np.isfinite(b) & np.isfinite(prev)
        rho = (float(np.corrcoef(np.argsort(np.argsort(b[both])),
                                 np.argsort(np.argsort(prev[both])))[0, 1])
               if both.sum() > 10 else float("nan"))
        rows.append({
            "quarter": qms[i], "oil_change": round(float(oil_ch[i]), 3),
            "n_beta": int(fb.size),
            "beta_mean": round(float(fb.mean()), 5),
            "beta_sd": round(float(fb.std(ddof=1)), 5),
            "beta_p10": round(float(pct(fb, 10)), 5),
            "beta_p50": round(float(pct(fb, 50)), 5),
            "beta_p90": round(float(pct(fb, 90)), 5),
            "beta_pos_pct": round(100 * float((fb > 0).mean()), 1),
            "beta_rank_corr_lag": round(rho, 3) if rho == rho else None,
            "beta_sign_flip_pct": round(100 * float((np.sign(b[both]) !=
                                        np.sign(prev[both])).mean()), 1)
                                  if both.sum() > 10 else None,
            "pred_sd": round(float(np.nanstd(p, ddof=1)), 6),
            "pred_pos_pct": round(100 * float(np.nanmean(p[np.isfinite(p)] > 0)), 1),
        })
    d["per_quarter"] = rows

    # exposure sanity, pooled over formations
    ind_last = industry[:, -1]
    pooled = {}
    for code, name in abbr.items():
        sel = ind_last == code
        vals = np.abs(cbeta[sel, first_form:])
        vals = vals[np.isfinite(vals)]
        if vals.size >= 50:
            pooled[name] = {"n": int(vals.size),
                            "median_abs_beta": round(float(np.median(vals)), 5)}
    d["abs_beta_by_industry"] = dict(sorted(
        pooled.items(), key=lambda kv: -kv[1]["median_abs_beta"]))
    d["sanity_oil_sensitive"] = {k: v for k, v in pooled.items() if k in OIL_SENSITIVE}
    d["sanity_insensitive"] = {k: v for k, v in pooled.items() if k in OIL_INSENSITIVE}

    # concentration of extreme predictions
    conc = {}
    for i in range(first_form, len(qms)):
        p = pred[:, i]
        fin = np.where(np.isfinite(p))[0]
        if fin.size < 100:
            continue
        k = max(1, fin.size // 5)
        order = fin[np.argsort(p[fin])]
        for grp, sel in (("bottom", order[:k]), ("top", order[-k:])):
            for s in sel:
                nm = abbr.get(int(industry[s, i]), "n/a")
                conc.setdefault(grp, {}).setdefault(nm, 0)
                conc[grp][nm] += 1
    d["extreme_quintile_industry_share_pct"] = {
        grp: dict(sorted(((k, round(100 * v / sum(c.values()), 1))
                          for k, v in c.items()), key=lambda kv: -kv[1])[:8])
        for grp, c in conc.items()}

    d["usable_signal_coverage"] = [
        {"quarter": qms[i],
         "with_wcar3": int(np.isfinite(wcar[:, i]).sum()),
         "with_beta": int(np.isfinite(cbeta[:, i]).sum())}
        for i in range(first_form, len(qms))]
    return d


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--end", type=lambda s: date(*(int(x) for x in s.split("-"))),
                    default=CALIBRATION_END)
    ap.add_argument("--max-securities", type=int, default=0,
                    help="benchmark only: truncate the universe. Never a result run.")
    args = ap.parse_args()
    try:
        refuse_if_not_pre2015(args.end)
    except BoundaryViolation as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    result = run(args.end, args.max_securities)
    DERIVED.mkdir(parents=True, exist_ok=True)
    name = ("orf_calibration_benchmark.json" if args.max_securities
            else "orf_calibration.json")
    (DERIVED / name).write_text(
        json.dumps(result, indent=2, default=float), encoding="utf-8")
    print(json.dumps(result["portfolios"], indent=2, default=float))
    print(f"\nwritten -> {DERIVED / 'orf_calibration.json'}  "
          f"({result['seconds']}s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
