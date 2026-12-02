"""C-ORF construction postmortem. No forward return is computed anywhere.

The frozen result in `docs/results/orf_calibration_pre2015.md` stands unchanged.
This script does not import, call or reimplement the portfolio stage. It
recomputes only the construction variables -- betas, CAR3, wCAR3, commodityBeta,
predictedCAR -- and then describes them.

Three questions:

  1. the authors' own online-appendix industry table (add_online_appendix_table.m)
     summarises the SIGNED mean and cross-sectional sd of the changes beta per
     FF49 industry. Compute our analogue in exactly that form, so that if the
     published numbers are ever obtained the comparison is one step.
  2. why |beta| falls with industry size: is it estimation noise from fewer peer
     announcements? Recover the standard error of each 12-observation beta and
     compare |beta| to what pure noise would give.
  3. fiscal-quarter / event alignment: the authors keep only firms whose fiscal
     quarter end equals the prior calendar quarter end; we cannot identify those,
     so measure the exposure.

Self-check: the per-quarter beta counts must reproduce those recorded in
`data/derived/orf_calibration.json`, or this script is describing a different
construction from the one that was frozen.
"""

from __future__ import annotations

import argparse
import calendar
import collections
import json
import logging
import sys
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from marketlab.features.industry import load_definitions          # noqa: E402
from marketlab.studies.market_return import fetch_ff_daily, load_ff_daily  # noqa: E402
from marketlab.studies.monthly import load_ticker_spans           # noqa: E402
from marketlab.studies.orf import (                               # noqa: E402
    CALIBRATION_END, MIN_QUARTERS, assert_bounded, load_oil_monthly,
    quarterly_transforms, refuse_if_not_pre2015,
)
from marketlab.studies.orf_core import (                          # noqa: E402
    abnormal_returns, car3, commodity_betas, load_return_panel,
    rolling_dimson_beta, weighted_car3,
)
from marketlab.studies.pit_industry import load_sic_history       # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("postmortem")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"

PANEL_START = date(2003, 6, 1)
FIRST_CLEAN_QUARTER = 200412
COMMON_CATEGORIES = {
    "Domestic Common Stock", "Domestic Common Stock Primary Class",
    "Domestic Common Stock Secondary Class", "Canadian Common Stock",
    "Canadian Common Stock Primary Class", "Canadian Common Stock Secondary Class",
}
MAJOR_EXCHANGES = {"NYSE", "NASDAQ", "NYSEMKT"}

#: median of |N(0,1)| -- what median |t| would be if every beta were pure noise.
HALF_NORMAL_MEDIAN = 0.6744897501960817


def _skew(v: np.ndarray) -> float:
    """MATLAB `skewness(x)`: biased population moments, m3 / m2**1.5."""
    c = v - v.mean()
    m2, m3 = (c ** 2).mean(), (c ** 3).mean()
    return float(m3 / m2 ** 1.5) if m2 > 0 else float("nan")


def _kurt(v: np.ndarray) -> float:
    """MATLAB `kurtosis(x)`: m4 / m2**2, NOT excess kurtosis."""
    c = v - v.mean()
    m2, m4 = (c ** 2).mean(), (c ** 4).mean()
    return float(m4 / m2 ** 2) if m2 > 0 else float("nan")


def month_end_ord(ym: int) -> int:
    y, m = ym // 100, ym % 100
    return date(y, m, calendar.monthrange(y, m)[1]).toordinal()


def prev_quarter(ym: int) -> int:
    y, m = ym // 100, ym % 100
    m -= 3
    return (y - 1) * 100 + m + 12 if m <= 0 else y * 100 + m


def add_months(ym: int, k: int) -> int:
    t = (ym // 100) * 12 + (ym % 100) - 1 + k
    return (t // 12) * 100 + (t % 12) + 1


def quarter_months(first: int, last: int) -> list[int]:
    out, ym = [], first
    while ym <= last:
        out.append(ym)
        ym = add_months(ym, 3)
    return out


def beta_with_standard_error(wcar: np.ndarray, oil_x: np.ndarray, *,
                             n_q: int = MIN_QUARTERS):
    """The frozen 12-observation OLS, carrying its own standard error.

    Identical slope arithmetic to `commodity_betas`; this adds the residual sum
    of squares so the estimate's precision can be reported.

        b   = sum(xc * y) / sum(xc^2)
        a   = ybar - b * xbar
        RSS = sum((y - a - b x)^2)
        se  = sqrt( RSS / (n - 2) / sum(xc^2) )
    """
    n_sec, n_cols = wcar.shape
    beta = np.full((n_sec, n_cols), np.nan)
    se = np.full((n_sec, n_cols), np.nan)
    for i in range(n_cols):
        ys, xs = i - n_q + 1, i - n_q
        if xs < 0:
            continue
        Y = wcar[:, ys:i + 1].astype(np.float64)
        x = oil_x[xs:xs + n_q].astype(np.float64)
        if not np.isfinite(x).all():
            continue
        ok = np.isfinite(Y)
        full = ok.sum(axis=1) >= n_q
        if not full.any():
            continue
        xc = x - x.mean()
        sxx = float((xc * xc).sum())
        if sxx <= 0:
            continue
        b = (Y * xc[None, :]).sum(axis=1) / sxx
        a = Y.mean(axis=1) - b * x.mean()
        resid = Y - a[:, None] - b[:, None] * x[None, :]
        rss = (resid ** 2).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            s = np.sqrt(rss / (n_q - 2) / sxx)
        beta[full, i] = b[full]
        se[full, i] = s[full]
    return beta, se


def build(end: date):
    refuse_if_not_pre2015(end)
    end_i = end.year * 10000 + end.month * 100 + end.day
    end_ym = end.year * 100 + end.month

    ff = load_ff_daily(fetch_ff_daily(ROOT / "data/vendor/ff"), end=end)
    sessions = ff.sessions[ff.sessions >= 20030601]
    ffa = ff.aligned_to(sessions)
    assert_bounded(sessions, "sessions", end_i=end_i)

    spans, sic_now, exch, cat = load_ticker_spans(VENDOR / "tickers.csv")
    keep = sorted(p for p in exch
                  if cat.get(p, "") in COMMON_CATEGORIES
                  and exch.get(p, "") in MAJOR_EXCHANGES)
    sec_ix = {p: i for i, p in enumerate(keep)}

    hist = load_sic_history(VENDOR / "actions.csv", sic_now, spans=spans)
    ff49 = load_definitions(ROOT / "data/ff/Siccodes49.txt", "ff49")
    abbr = {c: ind.abbr for c, ind in ff49.industries.items()}
    memo: dict = {}

    def code(sic):
        if sic not in memo:
            ind = ff49.classify(sic) if sic is not None else None
            memo[sic] = ind.code if ind else 0
        return memo[sic]

    panel = load_return_panel(VENDOR / "stocks.csv", spans, keep, sessions, exch)
    beta_d = rolling_dimson_beta(panel.rets, ffa.mkt_rf, ffa.rf)
    car = car3(abnormal_returns(panel.rets, beta_d, ffa.mkt_rf))
    del beta_d

    six = {int(d): i for i, d in enumerate(sessions)}
    qms = quarter_months(FIRST_CLEAN_QUARTER, end_ym)
    qms = [q for q in qms if q % 100 in (3, 6, 9, 12)]
    q_ix = {q: i for i, q in enumerate(qms)}

    # announcements, keeping EVERY event so the duplicate rule can be measured
    raw: dict[int, list[tuple[int, int, int]]] = {}
    stats = collections.Counter()
    with (DERIVED / "events_item202_pre2015.csv").open(encoding="utf-8") as fh:
        for line in fh:
            ticker, _, d = line.strip().partition(",")
            if not d:
                continue
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if ymd > end_i:
                continue
            stats["rows"] += 1
            j = six.get(ymd)
            if j is None:
                stats["off_calendar"] += 1
                continue
            ym = ymd // 100
            qm = (ym // 100) * 100 + ((ym % 100 - 1) // 3) * 3 + 3
            if qm not in q_ix:
                continue
            perma = spans.resolve(ticker, ymd)
            i = sec_ix.get(perma) if perma else None
            if i is None:
                stats["unresolved"] += 1
                continue
            raw.setdefault(qm, []).append((i, j, date(ymd // 10000, (ymd // 100) % 100,
                                                      ymd % 100).toordinal()))
    for v in raw.values():
        v.sort(key=lambda r: r[2])

    # THE RULE THE FROZEN RUN ACTUALLY APPLIED.
    #
    # `run_orf_calibration.py` dedupes while streaming and keeps the first row it
    # encounters for a (firm, quarter). `events_item202_pre2015.csv` is in
    # DESCENDING date order -- it starts 2014-12-31 and ends 2004-08-23 -- so the
    # row it keeps is the LATEST event in the quarter, not the earliest. The
    # result write-up says "first per firm-quarter kept", which describes the
    # post-sort order rather than the code. The write-up is wrong about the run.
    #
    # This postmortem must describe what was frozen, so `ann` reproduces the
    # latest-event rule exactly, and `ann_earliest` is carried alongside purely
    # to measure how much the choice moves the construction variables.
    ann: dict[int, list[tuple[int, int, int]]] = {}
    ann_earliest: dict[int, list[tuple[int, int, int]]] = {}
    dupes: list[tuple[int, int, int]] = []     # (qm, sec, gap between the two)
    for qm, rows in raw.items():
        latest: dict[int, tuple[int, int]] = {}
        earliest: dict[int, tuple[int, int]] = {}
        for sec, j, o in rows:                  # rows are ascending by ordinal
            if sec not in earliest:
                earliest[sec] = (j, o)
            else:
                dupes.append((qm, sec, o - earliest[sec][1]))
            latest[sec] = (j, o)
        ann[qm] = sorted(((s, j, o) for s, (j, o) in latest.items()),
                         key=lambda r: r[2])
        ann_earliest[qm] = sorted(((s, j, o) for s, (j, o) in earliest.items()),
                                  key=lambda r: r[2])

    industry = np.zeros((len(keep), len(qms)), dtype=np.int32)
    for qi, qm in enumerate(qms):
        day = int(f"{qm}{calendar.monthrange(qm // 100, qm % 100)[1]:02d}")
        for p, i in sec_ix.items():
            industry[i, qi] = code(hist.sic_at(p, day))

    qend = {qm: month_end_ord(prev_quarter(qm)) for qm in qms}
    wcar = np.full((len(keep), len(qms)), np.nan, dtype=np.float32)
    peers = np.zeros((len(keep), len(qms)), dtype=np.int32)
    for qi, qm in enumerate(qms):
        block, _ = weighted_car3(car, {qm: ann.get(qm, [])}, industry[:, qi],
                                 [qm], sessions, qend)
        wcar[:, qi] = block[:, 0]
        counts = collections.Counter(industry[s, qi] for s, _, _ in ann.get(qm, []))
        for s, _, _ in ann.get(qm, []):
            peers[s, qi] = counts[industry[s, qi]]
    car_keep = car

    months, levels = load_oil_monthly(ROOT / "data/vendor/fred", end_ym=end_ym)
    ch, _ = quarterly_transforms(months, levels)
    mix = {int(m): i for i, m in enumerate(months)}
    oil_ch = np.array([ch[mix[q]] if q in mix else np.nan for q in qms])

    cbeta, pred = commodity_betas(wcar, oil_ch, n_quarters=MIN_QUARTERS,
                                  min_quarters=MIN_QUARTERS)
    beta2, se = beta_with_standard_error(wcar, oil_ch)

    # the alternative duplicate rule, construction variables only
    wcar_e = np.full_like(wcar, np.nan)
    for qi, qm in enumerate(qms):
        blk, _ = weighted_car3(car_keep, {qm: ann_earliest.get(qm, [])},
                               industry[:, qi], [qm], sessions, qend)
        wcar_e[:, qi] = blk[:, 0]
    cbeta_e, pred_e = commodity_betas(wcar_e, oil_ch, n_quarters=MIN_QUARTERS,
                                      min_quarters=MIN_QUARTERS)
    agree = np.isfinite(cbeta) & np.isfinite(beta2)
    assert np.allclose(cbeta[agree], beta2[agree], rtol=1e-9), \
        "the standard-error path does not reproduce the frozen beta"
    log.info("se path reproduces the frozen beta on %d cells", int(agree.sum()))

    del car, car_keep
    return dict(keep=keep, qms=qms, industry=industry, abbr=abbr, wcar=wcar,
                peers=peers, cbeta=cbeta, se=se, pred=pred, oil_ch=oil_ch,
                raw=raw, ann=ann, dupes=dupes, stats=dict(stats), spans=spans,
                sec_ix=sec_ix, cbeta_e=cbeta_e, wcar_e=wcar_e)


def self_check(d) -> dict:
    """The per-quarter beta counts must match the frozen run."""
    frozen = json.loads((DERIVED / "orf_calibration.json").read_text(encoding="utf-8"))
    want = {r["quarter"]: r["n_beta"] for r in frozen["diagnostics"]["per_quarter"]}
    got = {d["qms"][i]: int(np.isfinite(d["cbeta"][:, i]).sum())
           for i in range(len(d["qms"]))}
    mismatch = {q: (want[q], got.get(q)) for q in want if got.get(q) != want[q]}
    return {"quarters_compared": len(want), "mismatches": mismatch,
            "reproduces_frozen_construction": not mismatch}


def industry_table(d) -> list[dict]:
    """Per-FF49 diagnostics, including the authors' own appendix statistics.

    `add_online_appendix_table.m` computes, for industry i:
        indMean = mean over months of ( cross-sectional mean of beta in i )
        indStd  = mean over months of ( cross-sectional sd   of beta in i )
        indSkew / indKurt likewise, and the paper reports 100*mean and 100*sd.
    """
    cb, se, pred, ind, peers = (d["cbeta"], d["se"], d["pred"], d["industry"],
                                d["peers"])
    nq = len(d["qms"])
    fin = np.isfinite(pred)
    lo, hi = (np.nanpercentile(pred[fin], 5), np.nanpercentile(pred[fin], 95))

    rows = []
    for c, name in sorted(d["abbr"].items()):
        sel = ind == c
        b = np.where(sel, cb, np.nan)
        s = np.where(sel, se, np.nan)
        p = np.where(sel, pred, np.nan)
        pr = np.where(sel & (peers > 0), peers, np.nan)
        n_cells = int(np.isfinite(b).sum())
        if n_cells < 30:
            continue
        per_month_mean, per_month_sd, per_month_sk, per_month_ku = [], [], [], []
        for i in range(nq):
            v = b[:, i][np.isfinite(b[:, i])]
            if v.size >= 3:
                per_month_mean.append(v.mean())
                per_month_sd.append(v.std(ddof=1))
                per_month_sk.append(_skew(v))
                per_month_ku.append(_kurt(v))
        bf, sf = b[np.isfinite(b)], s[np.isfinite(s)]
        t = bf / sf
        pf = p[np.isfinite(p)]
        rows.append({
            "industry": name,
            "securities": int((sel.any(axis=1) & np.isfinite(cb).any(axis=1)).sum()),
            "beta_cells": n_cells,
            "peer_events_median": (float(np.nanmedian(pr)) if np.isfinite(pr).any()
                                   else None),
            "peer_events_total": int(np.nansum(pr)) if np.isfinite(pr).any() else 0,
            # authors' appendix form
            "appendix_100x_mean": round(100 * float(np.mean(per_month_mean)), 4),
            "appendix_100x_sd": round(100 * float(np.mean(per_month_sd)), 4),
            "appendix_skew": round(float(np.mean(per_month_sk)), 3),
            "appendix_kurt": round(float(np.mean(per_month_ku)), 3),
            # our own
            "median_beta": round(float(np.median(bf)), 7),
            "median_abs_beta": round(float(np.median(np.abs(bf))), 7),
            "beta_dispersion_sd": round(float(np.mean(per_month_sd)), 7),
            "median_se": round(float(np.median(sf)), 7),
            "median_abs_t": round(float(np.median(np.abs(t))), 4),
            "share_abs_t_gt_2": round(float((np.abs(t) > 2).mean()), 4),
            "extreme_pred_share": round(float(((pf < lo) | (pf > hi)).mean()), 4),
        })
    return rows


def noise_tests(rows, d) -> dict:
    """Is |beta| a measure of exposure, or of estimation noise?"""
    def rank(a):
        a = np.asarray(a, float)
        return np.argsort(np.argsort(a))

    n = np.array([r["peer_events_median"] or np.nan for r in rows], float)
    ab = np.array([r["median_abs_beta"] for r in rows], float)
    se = np.array([r["median_se"] for r in rows], float)
    cells = np.array([r["beta_cells"] for r in rows], float)
    at = np.array([r["median_abs_t"] for r in rows], float)
    ok = np.isfinite(n) & np.isfinite(ab) & np.isfinite(se)

    def sp(a, b):
        m = ok & np.isfinite(a) & np.isfinite(b)
        return round(float(np.corrcoef(rank(a[m]), rank(b[m]))[0, 1]), 3)

    cb, sef = d["cbeta"], d["se"]
    f = np.isfinite(cb) & np.isfinite(sef) & (sef > 0)
    t_all = (cb[f] / sef[f])
    return {
        "industries": int(ok.sum()),
        "spearman_median_abs_beta_vs_peer_events": sp(ab, n),
        "spearman_median_abs_beta_vs_beta_cells": sp(ab, cells),
        "spearman_median_abs_beta_vs_median_se": sp(ab, se),
        "spearman_median_se_vs_peer_events": sp(se, n),
        "spearman_median_abs_t_vs_peer_events": sp(at, n),
        "ratio_median_abs_beta_to_median_se": [
            round(float(np.median(np.abs(cb[f]) / sef[f])), 4), HALF_NORMAL_MEDIAN],
        "pooled_median_abs_t": round(float(np.median(np.abs(t_all))), 4),
        "pooled_share_abs_t_gt_2": round(float((np.abs(t_all) > 2).mean()), 4),
        "pooled_share_abs_t_gt_3": round(float((np.abs(t_all) > 3).mean()), 4),
        "n_betas": int(f.sum()),
    }


def fiscal_audit(d) -> dict:
    """Alignment between Item 2.02 dates and the fiscal quarter they report.

    The authors keep only firms whose fiscal quarter end equals the PRIOR
    calendar quarter end (`floor(tempDataDateQ/100) == dates(i-3)`). We have no
    FQTR, so our rule attributes every announcement in calendar quarter Q to the
    quarter ending at Q-1. That is correct for any firm whose fiscal quarters end
    in Mar/Jun/Sep/Dec -- including off-calendar FISCAL YEAR ends like June --
    and wrong only for firms whose quarters end in other months (Jan/Apr/Jul/Oct
    and Feb/May/Aug/Nov, typical of retailers).

    A firm's announcement lag from the prior calendar quarter end separates the
    two groups: calendar-aligned firms report within roughly 20-60 days, while a
    firm whose quarter ended a month later reports 50-100 days after.
    """
    gaps_all, per_sec = [], collections.defaultdict(list)
    for qm, rows in d["raw"].items():
        q_end = month_end_ord(prev_quarter(qm))
        for sec, _, o in rows:
            g = o - q_end
            gaps_all.append(g)
            per_sec[sec].append(g)

    gaps = np.array(gaps_all, float)
    med = {s: float(np.median(v)) for s, v in per_sec.items() if len(v) >= 8}
    medians = np.array(list(med.values()))

    # month-of-quarter histogram: which month of the calendar quarter holds the
    # announcement. A calendar-aligned filer lands in month 1 or 2.
    month_in_q = collections.Counter()
    for qm, rows in d["raw"].items():
        q_end = month_end_ord(prev_quarter(qm))
        for _, _, o in rows:
            month_in_q[min(3, max(1, int((o - q_end - 1) // 30.5) + 1))] += 1

    dupe_gaps = np.array([g for _, _, g in d["dupes"]], float)
    dupe_secs = {s for _, s, _ in d["dupes"]}
    total_kept = sum(len(v) for v in d["ann"].values())
    total_raw = sum(len(v) for v in d["raw"].values())

    return {
        "announcements_raw": total_raw,
        "announcements_after_first_per_firm_quarter": total_kept,
        "duplicates_dropped": len(d["dupes"]),
        "duplicate_rate": round(len(d["dupes"]) / max(total_raw, 1), 4),
        "securities_ever_duplicated": len(dupe_secs),
        "duplicate_gap_days": {
            "p10": round(float(np.percentile(dupe_gaps, 10)), 1),
            "median": round(float(np.median(dupe_gaps)), 1),
            "p90": round(float(np.percentile(dupe_gaps, 90)), 1),
            "share_within_7_days": round(float((dupe_gaps <= 7).mean()), 4),
            "share_beyond_45_days": round(float((dupe_gaps > 45).mean()), 4),
        } if dupe_gaps.size else None,
        "gap_from_prior_quarter_end_days": {
            "p05": round(float(np.percentile(gaps, 5)), 1),
            "p25": round(float(np.percentile(gaps, 25)), 1),
            "median": round(float(np.median(gaps)), 1),
            "p75": round(float(np.percentile(gaps, 75)), 1),
            "p95": round(float(np.percentile(gaps, 95)), 1),
        },
        "announcement_month_within_quarter_pct": {
            str(k): round(100 * v / sum(month_in_q.values()), 1)
            for k, v in sorted(month_in_q.items())},
        "securities_with_8plus_events": len(med),
        "median_gap_distribution_across_securities": {
            "p05": round(float(np.percentile(medians, 5)), 1),
            "p25": round(float(np.percentile(medians, 25)), 1),
            "median": round(float(np.median(medians)), 1),
            "p75": round(float(np.percentile(medians, 75)), 1),
            "p95": round(float(np.percentile(medians, 95)), 1),
        },
        "likely_off_calendar_share": round(
            float((medians > 60).mean()), 4),
        "likely_off_calendar_count": int((medians > 60).sum()),
        "note": ("a median lag above ~60 days is the signature of a fiscal "
                 "quarter that ended after the calendar quarter we attribute "
                 "it to; the authors exclude such firms, we cannot"),
    }


def duplicate_rule_divergence(d) -> dict:
    """How far apart are the two duplicate rules, at construction level only?

    No return is computed for either. This measures the size of a specification
    choice that the pre-registration did not pin and the write-up described
    incorrectly -- it does not choose between them.
    """
    a, b = d["cbeta"], d["cbeta_e"]
    wa, wb = d["wcar"], d["wcar_e"]
    both_w = np.isfinite(wa) & np.isfinite(wb)
    both = np.isfinite(a) & np.isfinite(b)
    da = a[both] - b[both]
    scale = np.median(np.abs(a[both])) or float("nan")
    return {
        "wcar3_cells_in_both": int(both_w.sum()),
        "wcar3_cells_differing": int((wa[both_w] != wb[both_w]).sum()),
        "wcar3_share_differing": round(float((wa[both_w] != wb[both_w]).mean()), 4),
        "wcar3_correlation": round(float(np.corrcoef(wa[both_w], wb[both_w])[0, 1]), 5),
        "beta_cells_latest_rule": int(np.isfinite(a).sum()),
        "beta_cells_earliest_rule": int(np.isfinite(b).sum()),
        "beta_cells_in_both": int(both.sum()),
        "beta_correlation": round(float(np.corrcoef(a[both], b[both])[0, 1]), 5),
        "beta_rank_correlation": round(float(np.corrcoef(
            np.argsort(np.argsort(a[both])), np.argsort(np.argsort(b[both])))[0, 1]), 5),
        "beta_median_abs_difference": round(float(np.median(np.abs(da))), 8),
        "beta_median_abs_difference_over_median_abs_beta":
            round(float(np.median(np.abs(da)) / scale), 4),
        "beta_share_changing_sign": round(float(
            (np.sign(a[both]) != np.sign(b[both])).mean()), 4),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", type=lambda s: date(*(int(x) for x in s.split("-"))),
                    default=CALIBRATION_END)
    args = ap.parse_args()

    d = build(args.end)
    rows = industry_table(d)
    out = {
        "label": "C-ORF CONSTRUCTION POSTMORTEM -- no forward return computed",
        "self_check": self_check(d),
        "industry_table": rows,
        "noise_tests": noise_tests(rows, d),
        "fiscal_audit": fiscal_audit(d),
        "duplicate_rule_divergence": duplicate_rule_divergence(d),
        "event_stats": d["stats"],
    }
    (DERIVED / "orf_postmortem.json").write_text(
        json.dumps(out, indent=2, default=float), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "industry_table"},
                     indent=2, default=float))
    print(f"\nindustry rows: {len(rows)} -> {DERIVED / 'orf_postmortem.json'}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
