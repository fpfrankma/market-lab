"""Phase 1B -- peer-specific earnings propagation. Implements
docs/PHASE1B_PREREGISTRATION.md exactly. Development only.

The holdout AND validation are protected structurally: the daily panel is
bounded by --end and this runner refuses any end on or after 2015-01-01.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

from marketlab.costs import CostAssumptions, round_trip_cost
from marketlab.features.industry import load_definitions
from marketlab.stats import mean_with_hac_t
from marketlab.studies.daily import (
    baseline_eligible, benchmarks_leave_one_out, build_daily_panel, load_events,
    trailing_median, trailing_spread_matrix,
)
from marketlab.studies.monthly import load_ticker_spans
from marketlab.studies.peer_propagation import (
    CAUSAL_GAP, MIN_PAIRS, dedup_events, reaction_matrix, signals_for_session,
)

try:
    sys.stderr.reconfigure(line_buffering=True)
except AttributeError:
    pass
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                    datefmt="%H:%M:%S", stream=sys.stderr)
log = logging.getLogger("phase1b")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"

# ---- preregistered constants -------------------------------------------------
COMMON_CATEGORIES = {
    "Domestic Common Stock", "Domestic Common Stock Primary Class",
    "Domestic Common Stock Secondary Class", "Canadian Common Stock",
    "Canadian Common Stock Primary Class", "Canadian Common Stock Secondary Class",
}
MAJOR_EXCHANGES = {"NYSE", "NASDAQ", "NYSEMKT"}
ITEM_202 = "22"
LOOKBACK = 60
MIN_OBS = 30
NOT_YET_SESSIONS = 32
MAX_HOLD = 60
MIN_DOLLAR_VOLUME = 1e6
MIN_PRICE = 5.0
TOP_QUINTILE = 0.80
MIN_CANDIDATES_PER_DATE = 5
NOTIONAL = 100.0
SIGNIFICANCE_BAR = 3.0
PLACEBO_BAR = 2.0
DIAG_HORIZONS = (1, 5, 20, 60)
SEED = 0
VALIDATION_START = date(2015, 1, 1)


def spearman(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3:
        return float("nan")
    rx = np.argsort(np.argsort(x[ok])); ry = np.argsort(np.argsort(y[ok]))
    return float(np.corrcoef(rx, ry)[0, 1])


def date_level_stats(trades, key="excess_net"):
    per = defaultdict(list)
    for t in trades:
        per[t["entry"]].append(t[key])
    dates = sorted(per)
    series = np.array([np.mean(per[d]) for d in dates])
    if len(series) < 3:
        return float("nan"), float("nan"), len(series), series
    lag = max(1, max(t["hold"] for t in trades))
    m, tstat, n = mean_with_hac_t(series, lags=lag)
    return m, tstat, n, series


def select_top_quintile(cands, key="signal"):
    by_date = defaultdict(list)
    for c in cands:
        by_date[c["entry"]].append(c)
    held_until: dict[int, int] = {}
    out = []
    for d in sorted(by_date):
        group = by_date[d]
        if len(group) < MIN_CANDIDATES_PER_DATE:
            continue
        cut = np.quantile([g[key] for g in group], TOP_QUINTILE)
        for g in sorted(group, key=lambda g: -g[key]):
            if g[key] < cut:
                continue
            if held_until.get(g["peer"], -1) >= d:
                continue                      # one open position per security
            held_until[g["peer"]] = g["exit_session"]
            out.append(g)
    return out


def run_pipeline(panel, react, industry, events_by_sec, by_session, allowed,
                 med_dv, med_px, obs_cum, spread_m, *, shock_shuffle=False,
                 unrelated_industry=False, sign=1.0, label="primary"):
    """One full pass: signals -> eligibility -> benchmark -> costs -> trades.

    The placebo switches change ONLY the signal construction (P2: shuffled
    shocks within a session; P3: peers from an unrelated industry). Eligibility,
    benchmark, costs and inference are byte-identical across all four runs.
    """
    rng = np.random.default_rng(SEED)
    n_sec, n_sess = react.shape
    assumptions = CostAssumptions()
    cands = []
    distinct_stats = []          # per announcer-event with >= 2 eligible peers
    t0 = time.monotonic()
    industries = sorted(set(int(c) for c in industry if c >= 0))

    for si, j in enumerate(sorted(by_session), start=1):
        if si % 200 == 0:
            el = time.monotonic() - t0
            log.info(f"  [{label}] session {si}/{len(by_session)} "
                     f"cands={len(cands):,}  {si/el:.1f} sess/s  "
                     f"eta {(len(by_session)-si)/(si/el)/60:.1f} min")
        if j < 2 or j + 2 >= n_sess:
            continue
        announcers = by_session[j]
        ann_j1 = set(by_session.get(j + 1, []))
        announced = set(announcers) | ann_j1

        shock_override = None
        if shock_shuffle:
            shocks = [float(react[a, j]) for a in announcers]
            perm = rng.permutation(len(shocks))
            shock_override = {a: shocks[k] for a, k in zip(announcers, perm)}
        ann_ind = None
        if unrelated_industry:
            ann_ind = {}
            for a in announcers:
                own = int(industry[a])
                others = [c for c in industries if c != own]
                ann_ind[a] = int(rng.choice(others)) if others else own

        signals, contributors = signals_for_session(
            react, j, announcers, industry, events_by_sec,
            shock_override=shock_override, announcer_industry=ann_ind)
        if not signals:
            continue

        elig = baseline_eligible(panel, j, med_dv, med_px, obs_cum, allowed,
                                 lookback=LOOKBACK, min_obs=MIN_OBS,
                                 min_dollar_volume=MIN_DOLLAR_VOLUME,
                                 min_price=MIN_PRICE)
        elig_at_entry = np.isfinite(panel.adjopen[:, j + 2])

        # ---- peer eligibility (spec section 4) ---------------------------
        peers: dict[int, dict] = {}
        for b, (sig, n_ann) in signals.items():
            if b in announced or not elig[b] or not elig_at_entry[b]:
                continue
            evs = events_by_sec.get(b, [])
            if any(0 <= j - e <= NOT_YET_SESSIONS for e in evs):
                continue
            future = [e for e in evs if e > j]
            x = min(future[0] + 2, j + 2 + MAX_HOLD) if future else j + 2 + MAX_HOLD
            x = min(x, n_sess - 1)
            if x <= j + 2:
                continue
            truncated = False
            if not np.isfinite(panel.adjopen[b, x]):
                # exit at the last finite adjusted CLOSE before x (spec section 6)
                fin = np.flatnonzero(np.isfinite(panel.adjclose[b, j + 2:x + 1]))
                if fin.size == 0:
                    continue
                x = j + 2 + int(fin[-1])
                truncated = True
                if x <= j + 2:
                    continue
            peers[b] = {"signal": sign * sig, "n_ann": n_ann, "exit_session": x,
                        "truncated": truncated}

        # distinct-signal structural stat, per announcer-event
        for a, got in contributors.items():
            vals = [round(peers[b]["signal"], 12) for b in got if b in peers]
            if len(vals) >= 2:
                distinct_stats.append(len(set(vals)) > 1)

        if not peers:
            continue

        # ---- matched benchmark (spec section 5): SAME mask, open basis ------
        by_ind: dict[int, dict[int, int]] = defaultdict(dict)
        for b, pr in peers.items():
            by_ind[int(industry[b])][b] = pr["exit_session"]
        for code, exit_by_peer in by_ind.items():
            members = np.flatnonzero((industry == code) & elig & elig_at_entry)
            benches = benchmarks_leave_one_out(
                panel, members, announced, j + 2, exit_by_peer,
                prices=panel.adjopen)
            for b, x in exit_by_peer.items():
                bench = benches.get(b)
                if bench is None:
                    continue
                pr = peers[b]
                entry_px = panel.adjopen[b, j + 2]
                exit_px = (panel.adjclose[b, x] if pr["truncated"]
                           else panel.adjopen[b, x])
                r = float(exit_px) / float(entry_px) - 1.0
                cost = round_trip_cost(spread=float(spread_m[b, j]),
                                       notional=NOTIONAL, adv=float(med_dv[b, j]),
                                       volatility=None, assumptions=assumptions)
                if not cost.executable:
                    continue
                diag = {}
                for h in DIAG_HORIZONS:
                    k = min(j + 2 + h, n_sess - 1)
                    diag[h] = panel.ret_open(b, j + 2, k)
                cands.append({
                    "entry": panel.sessions[j + 2], "j": j, "peer": b,
                    "industry": code, "signal": pr["signal"], "n_ann": pr["n_ann"],
                    "exit_session": x, "hold": x - (j + 2), "gross": r,
                    "bench": bench, "excess_gross": r - bench,
                    "cost": cost.total, "excess_net": r - bench - cost.total,
                    "truncated": pr["truncated"], "diag": diag,
                })

    log.info(f"[{label}] {len(cands):,} candidates in {(time.monotonic()-t0)/60:.1f} min")
    selected = select_top_quintile(cands)
    return cands, selected, distinct_stats


def summarise(cands, selected, distinct_stats, label):
    out = {"label": label, "candidates": len(cands), "selected": len(selected)}
    if not selected:
        out.update({"mean_net_bp": float("nan"), "t_net": float("nan")})
        return out
    m_g, t_g, n_d, _ = date_level_stats(selected, "excess_gross")
    m_n, t_n, _, series = date_level_stats(selected, "excess_net")
    cost = np.mean([t["cost"] for t in selected])
    _, t_naive, n_naive = mean_with_hac_t(np.array([t["excess_net"] for t in selected]))
    sig = np.array([c["signal"] for c in cands])
    fwd = np.array([c["excess_gross"] for c in cands])
    qs = np.quantile(sig, [0.2, 0.4, 0.6, 0.8])
    quint = []
    for lo, hi in zip([-np.inf] + list(qs), list(qs) + [np.inf]):
        k = (sig >= lo) & (sig < hi)
        quint.append({
            "n": int(k.sum()),
            "gross": float(np.mean([c["gross"] for c, kk in zip(cands, k) if kk])) if k.any() else np.nan,
            "excess_gross": float(fwd[k].mean()) if k.any() else np.nan,
            "excess_net": float(np.mean([c["excess_net"] for c, kk in zip(cands, k) if kk])) if k.any() else np.nan,
        })
    out.update({
        "entry_dates": n_d,
        "securities": len({t["peer"] for t in selected}),
        "hold_median": int(np.median([t["hold"] for t in selected])),
        "hold_max": int(max(t["hold"] for t in selected)),
        "mean_gross_bp": m_g * 1e4, "t_gross": t_g,
        "mean_cost_bp": cost * 1e4,
        "mean_net_bp": m_n * 1e4, "t_net": t_n,
        "t_naive": float(t_naive), "n_naive": int(n_naive),
        "truncated_share": float(np.mean([t["truncated"] for t in selected])),
        "spearman_pooled": spearman(sig, fwd),
        "quintiles": quint,
        "q5_minus_q1_gross_bp": (quint[4]["excess_gross"] - quint[0]["excess_gross"]) * 1e4,
        "distinct_signal_share": float(np.mean(distinct_stats)) if distinct_stats else float("nan"),
        "n_announcer_events_multi_peer": len(distinct_stats),
        "signal_mean": float(sig.mean()), "signal_sd": float(sig.std()),
        "signal_q": [float(v) for v in np.quantile(sig, [0.01, 0.1, 0.5, 0.9, 0.99])],
        "diag_horizons": {
            h: float(np.nanmean([t["diag"][h] for t in selected])) * 1e4 for h in DIAG_HORIZONS},
    })
    # block bootstrap by date, block = HAC lag
    rng = np.random.default_rng(SEED)
    blk = max(1, out["hold_max"])
    nb = max(1, len(series) // blk)
    boots = []
    for _ in range(2000):
        starts = rng.integers(0, max(1, len(series) - blk), size=nb)
        boots.append(np.concatenate([series[s:s + blk] for s in starts]).mean())
    out["boot_p2_5_bp"] = float(np.percentile(boots, 2.5)) * 1e4
    out["boot_p97_5_bp"] = float(np.percentile(boots, 97.5)) * 1e4
    by_sec = defaultdict(list)
    for t in selected:
        by_sec[t["peer"]].append(t["excess_net"])
    m_s, t_s, n_s = mean_with_hac_t(np.array([np.mean(v) for v in by_sec.values()]))
    out["by_security_t"] = float(t_s)
    out["max_trades_one_security"] = max(len(v) for v in by_sec.values())
    return out


def verdict(prim, placebos):
    """Spec section 12, evaluated in order."""
    same_dir = lambda p: np.sign(p["t_net"]) == np.sign(prim["t_net"])
    if prim["distinct_signal_share"] < 0.95:
        return "STRUCTURAL FAIL -> INVALID", "distinct-signal share < 95%"
    p1 = placebos["P1_sign_inversion"]
    if np.isfinite(p1["t_net"]) and p1["t_net"] > PLACEBO_BAR:
        return "STRUCTURAL FAIL -> INVALID", "sign-inversion placebo is positive and significant"
    if not (prim["spearman_pooled"] > 0) or not (prim["q5_minus_q1_gross_bp"] > 0):
        return "PREDICTIVE FAIL", "no positive ordering between signal and forward excess return"
    q5_gross_ok = prim["mean_gross_bp"] > 0 and prim["t_gross"] > SIGNIFICANCE_BAR
    if q5_gross_ok and prim["mean_net_bp"] <= 0:
        return "ECONOMIC FAIL", "gross predictability exists; modelled execution removes it"
    if prim["mean_net_bp"] <= 0:
        return "STATISTICAL FAIL", "net excess <= 0"
    if prim["t_net"] <= SIGNIFICANCE_BAR:
        return "STATISTICAL FAIL", f"net t={prim['t_net']:.2f} <= {SIGNIFICANCE_BAR}"
    reasons = []
    for name, p in placebos.items():
        if np.isfinite(p["t_net"]) and p["t_net"] > PLACEBO_BAR and same_dir(p):
            reasons.append(f"{name} clears t>{PLACEBO_BAR} in the same direction")
    if prim["boot_p2_5_bp"] <= 0:
        reasons.append("bootstrap 2.5th percentile <= 0")
    if prim["truncated_share"] > 0.10:
        reasons.append("more than 10% of selected trades truncated")
    if prim["securities"] < 500 or prim["entry_dates"] < 500:
        reasons.append("fewer than 500 securities or entry dates")
    if reasons:
        return "INVESTIGATE", "; ".join(reasons)
    return "PASS", "all preregistered conditions met"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=date.fromisoformat, default=date(2004, 8, 23))
    ap.add_argument("--end", type=date.fromisoformat, default=date(2014, 12, 31))
    ap.add_argument("--label", default="development")
    ap.add_argument("--skip-placebos", action="store_true")
    args = ap.parse_args()
    if args.end >= VALIDATION_START:
        print("REFUSED: end reaches validation/holdout (2015-01-01 onward).", file=sys.stderr)
        return 2

    ff48 = load_definitions(ROOT / "data/ff/Siccodes48.txt", "ff48")
    spans, _, _, _ = load_ticker_spans(VENDOR / "tickers.csv")
    panel = build_daily_panel(
        VENDOR / "tickers.csv", VENDOR / "stocks.csv", start=args.start, end=args.end,
        min_dollar_volume=MIN_DOLLAR_VOLUME, min_price=MIN_PRICE,
        categories=COMMON_CATEGORIES, exchanges=MAJOR_EXCHANGES)
    s_i = int(args.start.strftime("%Y%m%d")); e_i = int(args.end.strftime("%Y%m%d"))
    raw_events = load_events(VENDOR / "events.csv", spans, ITEM_202, s_i, e_i)

    n_sec, n_sess = panel.adjclose.shape
    industry = np.full(n_sec, -1, dtype=np.int64)
    for i, code in enumerate(panel.sic):
        if code >= 0:
            ind = ff48.classify(int(code))
            if ind is not None:
                industry[i] = ind.code
    allowed = np.array([(c in COMMON_CATEGORIES) and (e in MAJOR_EXCHANGES)
                        for c, e in zip(panel.category, panel.exchange)])

    events_by_sec: dict[int, list[int]] = {}
    dropped_dups = 0
    for perma, days in raw_events.items():
        i = panel.sec_ix.get(perma)
        if i is None:
            continue
        js = sorted({panel.session_ix[d] for d in days if d in panel.session_ix})
        dd = dedup_events(js)
        dropped_dups += len(js) - len(dd)
        events_by_sec[i] = dd
    by_session: dict[int, list[int]] = defaultdict(list)
    for i, js in events_by_sec.items():
        for j in js:
            by_session[j].append(i)
    log.info("events: %d securities, %d sessions, %d near-duplicates dropped",
             len(events_by_sec), len(by_session), dropped_dups)

    log.info("reaction matrix + trailing screens")
    react = reaction_matrix(panel.adjclose.astype(np.float64))
    med_dv = trailing_median(panel.dollar_volume, LOOKBACK)
    med_px = trailing_median(panel.close, LOOKBACK)
    obs_cum = np.cumsum(np.isfinite(panel.dollar_volume).astype(np.int16), axis=1)
    spread_m, _ = trailing_spread_matrix(panel, LOOKBACK)

    common = dict(panel=panel, react=react, industry=industry,
                  events_by_sec=events_by_sec, by_session=by_session,
                  allowed=allowed, med_dv=med_dv, med_px=med_px,
                  obs_cum=obs_cum, spread_m=spread_m)

    cands, selected, dstats = run_pipeline(**common, label="primary")
    prim = summarise(cands, selected, dstats, "primary")

    placebos = {}
    if not args.skip_placebos:
        c1 = [dict(c, signal=-c["signal"]) for c in cands]
        placebos["P1_sign_inversion"] = summarise(c1, select_top_quintile(c1), dstats, "P1")
        c2, s2, d2 = run_pipeline(**common, shock_shuffle=True, label="P2")
        placebos["P2_shuffled_announcers"] = summarise(c2, s2, d2, "P2")
        c3, s3, d3 = run_pipeline(**common, unrelated_industry=True, label="P3")
        placebos["P3_unrelated_industry"] = summarise(c3, s3, d3, "P3")
    else:
        placebos["P1_sign_inversion"] = {"t_net": float("nan"), "mean_net_bp": float("nan")}

    # ---- report --------------------------------------------------------------
    p = prim
    print("\n" + "=" * 78)
    print(f"PHASE 1B -- PEER-SPECIFIC PROPAGATION ({args.label}) {args.start}..{args.end}")
    print("=" * 78)
    print(f"candidates                 {p['candidates']:,}")
    print(f"selected (top quintile)    {p['selected']:,}")
    print(f"independent entry dates    {p.get('entry_dates', 0):,}")
    print(f"distinct securities        {p.get('securities', 0):,}")
    print(f"holding median/max         {p.get('hold_median')}/{p.get('hold_max')}")
    print(f"truncated share            {p.get('truncated_share', float('nan')):.2%}")
    print("-" * 78)
    print("STRUCTURAL")
    print(f"  announcer-events with >=2 eligible peers   {p['n_announcer_events_multi_peer']:,}")
    print(f"  ... with >1 distinct signal                {p['distinct_signal_share']:.2%}  (bar 95%)")
    print(f"  signal mean/sd            {p['signal_mean']*1e4:+.1f} / {p['signal_sd']*1e4:.1f} bp")
    print(f"  signal p1/p10/p50/p90/p99 {' / '.join(f'{v*1e4:+.0f}' for v in p['signal_q'])} bp")
    print("-" * 78)
    print("PRIMARY (date-level EW strategy return, HAC across dates)")
    print(f"  gross excess   {p['mean_gross_bp']:+8.1f} bp   t={p['t_gross']:+.2f}")
    print(f"  modelled cost  {p['mean_cost_bp']:8.1f} bp")
    print(f"  NET excess     {p['mean_net_bp']:+8.1f} bp   t={p['t_net']:+.2f}   n_dates={p['entry_dates']:,}")
    print(f"  naive per-trade t (DIAGNOSTIC ONLY) {p['t_naive']:+.2f} on n={p['n_naive']:,}"
          f"   ratio {abs(p['t_naive']/p['t_net']) if p['t_net'] else float('nan'):.1f}x")
    print("-" * 78)
    print("RANKING")
    for i, q in enumerate(p["quintiles"], 1):
        print(f"  Q{i}  n={q['n']:8,}  raw {q['gross']*1e4:+7.1f}  "
              f"excess gross {q['excess_gross']*1e4:+7.1f}  net {q['excess_net']*1e4:+7.1f} bp")
    print(f"  Q5-Q1 gross excess   {p['q5_minus_q1_gross_bp']:+.1f} bp")
    print(f"  Spearman(signal, fwd excess) pooled   {p['spearman_pooled']:+.4f}")
    print("-" * 78)
    print("DIAGNOSTICS")
    print("  fixed horizons (raw peer, bp): " +
          "  ".join(f"+{h}:{v:+.1f}" for h, v in p["diag_horizons"].items()))
    print(f"  bootstrap by date 2.5-97.5%   [{p['boot_p2_5_bp']:+.1f}, {p['boot_p97_5_bp']:+.1f}] bp")
    print(f"  by security t={p['by_security_t']:+.2f}   max trades one security {p['max_trades_one_security']}")
    print("-" * 78)
    print("PLACEBOS")
    for name, q in placebos.items():
        print(f"  {name:26} net {q.get('mean_net_bp', float('nan')):+8.1f} bp  "
              f"t={q.get('t_net', float('nan')):+.2f}  "
              f"n={q.get('selected', 0):,}")
    v, why = verdict(prim, placebos)
    print("-" * 78)
    print(f"VERDICT: {v}")
    print(f"  {why}")
    print("=" * 78)

    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    DERIVED.mkdir(parents=True, exist_ok=True)
    (DERIVED / f"phase1b_{args.label}.json").write_text(json.dumps({
        "code_sha": sha, "window": [str(args.start), str(args.end)],
        "primary": prim, "placebos": placebos, "verdict": v, "reason": why,
    }, indent=1, default=float), encoding="utf-8")
    print(f"saved -> {DERIVED/f'phase1b_{args.label}.json'}  (code_sha={sha})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
