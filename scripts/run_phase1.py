"""Phase 1 — peer-earnings drift. Implements docs/PHASE1_PREREGISTRATION.md.

Development sample only. The holdout is protected structurally: `--end` bounds
the daily panel, so this run physically cannot read 2020-2024 prices.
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
from marketlab.studies.daily import (benchmarks_leave_one_out, build_daily_panel,
                                     load_events, trailing_median,
                                     trailing_spread_matrix)
from marketlab.studies.monthly import load_ticker_spans

# Unbuffered stderr: the previous runs produced no observable progress because
# the log sat in a block-buffered redirect for half an hour.
try:
    sys.stderr.reconfigure(line_buffering=True)
except AttributeError:
    pass
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                    datefmt="%H:%M:%S", stream=sys.stderr)
log = logging.getLogger("phase1")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"

# --- preregistered constants; none of these are tuned in this script ---------
COMMON_CATEGORIES = {
    "Domestic Common Stock", "Domestic Common Stock Primary Class",
    "Domestic Common Stock Secondary Class", "Canadian Common Stock",
    "Canadian Common Stock Primary Class", "Canadian Common Stock Secondary Class",
}
MAJOR_EXCHANGES = {"NYSE", "NASDAQ", "NYSEMKT"}
ITEM_202 = "22"
LOOKBACK = 60               # sessions, for liquidity/price/spread
NOT_YET_ANNOUNCED_DAYS = 45  # calendar days
MAX_HOLD = 60               # sessions
MIN_DOLLAR_VOLUME = 1e6
MIN_PRICE = 5.0
TOP_QUINTILE = 0.80
NOTIONAL = 100.0
SIGNIFICANCE_BAR = 3.0
DIAGNOSTIC_HORIZONS = (1, 5, 20, 60)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=date.fromisoformat, default=date(2004, 8, 23))
    ap.add_argument("--end", type=date.fromisoformat, default=date(2014, 12, 31))
    ap.add_argument("--label", default="development")
    args = ap.parse_args()

    if args.end >= date(2020, 1, 1):
        print("REFUSED: end date reaches the holdout (2020-01-01 onward).",
              file=sys.stderr)
        return 2

    ff48 = load_definitions(ROOT / "data/ff/Siccodes48.txt", "ff48")
    spans, _, _, _ = load_ticker_spans(VENDOR / "tickers.csv")

    panel = build_daily_panel(
        VENDOR / "tickers.csv", VENDOR / "stocks.csv",
        start=args.start, end=args.end,
        min_dollar_volume=MIN_DOLLAR_VOLUME, min_price=MIN_PRICE,
        categories=COMMON_CATEGORIES, exchanges=MAJOR_EXCHANGES)

    s_i = args.start.year * 10000 + args.start.month * 100 + args.start.day
    e_i = args.end.year * 10000 + args.end.month * 100 + args.end.day
    events = load_events(VENDOR / "events.csv", spans, ITEM_202, s_i, e_i)
    log.info("code-22 events for %d securities in window", len(events))

    n_sec, n_sess = panel.adjclose.shape
    industry = np.full(n_sec, -1, dtype=np.int64)
    for i, code in enumerate(panel.sic):
        if code >= 0:
            ind = ff48.classify(int(code))
            if ind is not None:
                industry[i] = ind.code

    # session index of every event, per security
    ev_ix: dict[int, list[int]] = {}
    for perma, days in events.items():
        i = panel.sec_ix.get(perma)
        if i is None:
            continue
        ev_ix[i] = sorted({panel.session_ix[d] for d in days if d in panel.session_ix})

    # date -> announcers announcing that session
    by_session: dict[int, list[int]] = defaultdict(list)
    for i, js in ev_ix.items():
        for j in js:
            by_session[j].append(i)

    # equal-weighted market return per session (all panel securities)
    with np.errstate(invalid="ignore", divide="ignore"):
        step = panel.adjclose[:, 1:] / panel.adjclose[:, :-1] - 1.0
    mkt = np.nanmean(np.where(np.isfinite(step), step, np.nan), axis=0)
    mkt = np.concatenate([[np.nan], mkt])

    # Precompute the trailing screens and spreads once. Doing these inside the
    # candidate loop meant ~16M nanmedian calls and ~1e9 object allocations; the
    # first attempt did not finish.
    log.info("precomputing trailing screens")
    med_dv = trailing_median(panel.dollar_volume, LOOKBACK)
    med_px = trailing_median(panel.close, LOOKBACK)
    obs_dv = np.isfinite(panel.dollar_volume).astype(np.int16)
    obs_cum = np.cumsum(obs_dv, axis=1)
    spread_m, spread_measured = trailing_spread_matrix(panel, LOOKBACK)

    assumptions = CostAssumptions()
    trades = []
    n_sessions_total = len(by_session)
    n_evaluated = 0          # candidate peer evaluations attempted
    n_qualified = 0          # peers passing every screen
    t0 = time.monotonic()
    log.info("scanning %d event sessions", n_sessions_total)

    for si, (j, announcers) in enumerate(sorted(by_session.items()), start=1):
        if si % 100 == 0:
            el = time.monotonic() - t0
            rate = si / el if el else 0.0
            eta = (n_sessions_total - si) / rate / 60 if rate else float("nan")
            log.info(f"  session {si}/{n_sessions_total} "
                     f"({100 * si / n_sessions_total:.1f}%)  "
                     f"evaluated={n_evaluated:,} qualified={n_qualified:,} "
                     f"trades={len(trades):,}  {rate:.1f} sess/s  eta {eta:.1f} min")

        if j + 2 >= n_sess or j < 1:
            continue

        cars: dict[int, list[float]] = defaultdict(list)
        for a in announcers:
            code = industry[a]
            if code < 0:
                continue
            r = panel.ret(a, j - 1, j + 1)
            if not np.isfinite(r):
                continue
            m = ((1 + mkt[j]) * (1 + mkt[j + 1]) - 1
                 if np.isfinite(mkt[j]) and np.isfinite(mkt[j + 1]) else np.nan)
            if not np.isfinite(m):
                continue
            cars[int(code)].append(r - m)

        for code, vals in cars.items():
            if not vals:
                continue
            signal = float(np.mean(vals))
            members = np.flatnonzero(industry == code)
            announced = set(announcers)

            # ---- screen the peers, recording each one's own exit session ----
            exit_by_peer: dict[int, int] = {}
            for p in members:
                n_evaluated += 1
                if p in announced:
                    continue
                if any(0 <= j - k <= 32 for k in ev_ix.get(int(p), ())):
                    continue
                lo = max(0, j - LOOKBACK)
                n_obs = obs_cum[p, j] - (obs_cum[p, lo - 1] if lo > 0 else 0)
                if n_obs < LOOKBACK // 2:
                    continue
                mdv, mpx = med_dv[p, j], med_px[p, j]
                if not (np.isfinite(mdv) and np.isfinite(mpx)):
                    continue
                if mdv < MIN_DOLLAR_VOLUME or mpx < MIN_PRICE:
                    continue
                if not (np.isfinite(panel.adjclose[p, j + 1])
                        and np.isfinite(panel.adjclose[p, j + 2])):
                    continue
                future = [k for k in ev_ix.get(int(p), ()) if k > j]
                exit_j = (min(future[0] + 2, j + 1 + MAX_HOLD) if future
                          else j + 1 + MAX_HOLD)
                exit_j = min(exit_j, n_sess - 1)
                if exit_j <= j + 2:
                    continue
                if not np.isfinite(panel.ret(int(p), j + 2, exit_j)):
                    continue
                exit_by_peer[int(p)] = exit_j

            if not exit_by_peer:
                continue
            n_qualified += len(exit_by_peer)

            # Benchmark: identical definition, computed once per distinct exit
            # window instead of once per peer. Equivalence to the naive O(n^2)
            # form is asserted in tests/test_benchmark_equivalence.py.
            benches = benchmarks_leave_one_out(panel, members, announced,
                                               j + 2, exit_by_peer)

            for p, exit_j in exit_by_peer.items():
                bench = benches.get(p)
                if bench is None:
                    continue
                r_peer = panel.ret(int(p), j + 2, exit_j)
                cost = round_trip_cost(spread=float(spread_m[p, j]),
                                       notional=NOTIONAL, adv=float(med_dv[p, j]),
                                       volatility=None, assumptions=assumptions)
                if not cost.executable:
                    continue
                diag = {}
                for h in DIAGNOSTIC_HORIZONS:
                    k = min(j + 2 + h, n_sess - 1)
                    diag[h] = panel.ret(int(p), j + 2, k)
                trades.append({
                    "entry_session": panel.sessions[j + 2],
                    "signal": signal, "peer": int(p), "industry": int(code),
                    "gross": r_peer, "bench": bench,
                    "excess_gross": r_peer - bench,
                    "cost": cost.total, "hold": exit_j - (j + 2),
                    "spread": float(spread_m[p, j]),
                    "spread_measured": bool(spread_measured[p, j]),
                    "adv": float(med_dv[p, j]),
                    "diag": diag,
                })

    log.info("loop done in %.1f min: evaluated=%d qualified=%d trades=%d",
             (time.monotonic() - t0) / 60, n_evaluated, n_qualified, len(trades))
    log.info("candidate peer-trades: %d", len(trades))
    if not trades:
        print("no trades produced; check the universe and event join")
        return 1

    # top quintile of that DATE's cross-section
    by_date: dict[int, list[dict]] = defaultdict(list)
    for t in trades:
        by_date[t["entry_session"]].append(t)
    selected = []
    for d, group in by_date.items():
        if len(group) < 5:
            continue
        cut = np.quantile([g["signal"] for g in group], TOP_QUINTILE)
        selected.extend(g for g in group if g["signal"] >= cut)

    # ---- INFERENCE -------------------------------------------------------
    # The unit of economic independence is the ENTRY DATE, not the trade. Many
    # peers share one announcer event and one entry date, and holding windows of
    # up to MAX_HOLD sessions overlap across dates.
    #
    # An earlier version computed mean_with_hac_t over the per-trade array. That
    # applied the HAC correction along the wrong axis -- "lag 1" paired two
    # trades on the SAME date -- and reported n as the trade count, inflating the
    # t-statistic by roughly sqrt(n_trades / n_dates). The fix makes the bar
    # harder, not easier.
    #
    # Corrected: collapse to one equal-weighted strategy return per entry date,
    # then Newey-West ACROSS dates with the lag set to the longest holding window
    # in the selected set, which bounds the overlap.
    ex_gross = np.array([t["excess_gross"] for t in selected])
    costs = np.array([t["cost"] for t in selected])
    ex_net = ex_gross - costs

    per_date: dict[int, list[float]] = defaultdict(list)
    per_date_gross: dict[int, list[float]] = defaultdict(list)
    for t, xn, xg in zip(selected, ex_net, ex_gross):
        per_date[t["entry_session"]].append(xn)
        per_date_gross[t["entry_session"]].append(xg)

    dates = sorted(per_date)
    date_net = np.array([float(np.mean(per_date[d])) for d in dates])
    date_gross = np.array([float(np.mean(per_date_gross[d])) for d in dates])
    trades_per_date = np.array([len(per_date[d]) for d in dates])

    max_hold = int(max(t["hold"] for t in selected))
    med_hold = int(np.median([t["hold"] for t in selected]))
    # Overlapping L-period returns need lag >= L-1; max bounds the overlap.
    hac_lags = max(1, max_hold)

    m_g, t_g, _ = mean_with_hac_t(date_gross, lags=hac_lags)
    m_n, t_n, n_dates = mean_with_hac_t(date_net, lags=hac_lags)

    n_event_dates = len({t["entry_session"] for t in trades})
    n_securities = len({t["peer"] for t in selected})

    print("\n" + "=" * 78)
    print(f"PHASE 1 -- PEER-EARNINGS DRIFT ({args.label}) {args.start}..{args.end}")
    print("=" * 78)
    print(f"candidate peer-trades            {len(trades):,}")
    print(f"top-quintile selected trades     {len(selected):,}")
    print(f"INDEPENDENT entry dates          {len(dates):,}   <- the inference unit")
    print(f"  distinct entry dates, all cands {n_event_dates:,}")
    print(f"  distinct peer securities        {n_securities:,}")
    print(f"  trades per date  median/max     {int(np.median(trades_per_date))}"
          f" / {int(trades_per_date.max())}")
    print(f"holding sessions median/max      {med_hold} / {max_hold}")
    print(f"HAC lags (= max holding window)  {hac_lags}")
    print(f"mean round-trip cost             {costs.mean()*1e4:.1f} bp")
    print("-" * 78)
    print("PRIMARY: date-level equal-weight strategy return, HAC across dates")
    print(f"         mean excess GROSS       {m_g*1e4:+8.1f} bp   t={t_g:+.2f}")
    print(f"         mean excess NET         {m_n*1e4:+8.1f} bp   t={t_n:+.2f}"
          f"   n_dates={n_dates:,}")
    print("-" * 78)
    print("NAIVE per-trade inference, shown only to quantify the overstatement")
    _, t_naive, n_naive = mean_with_hac_t(ex_net)
    print(f"         same mean, t={t_naive:+.2f} on n={n_naive:,} 'observations'"
          f"   ratio {abs(t_naive/t_n) if t_n else float('nan'):.1f}x")
    print("-" * 78)
    # Criterion text unchanged; only its inference implementation is corrected.
    fails = (m_n <= 0) or (t_n <= SIGNIFICANCE_BAR)
    print(f"FAILURE CRITERION (net<=0 or t<={SIGNIFICANCE_BAR}): "
          f"{'FAIL' if fails else 'PASS'}")
    print("-" * 78)
    print("DIAGNOSTICS (not promotable to primary)")
    for h in DIAGNOSTIC_HORIZONS:
        v = np.array([t["diag"][h] for t in selected])
        v = v[np.isfinite(v)]
        mm, tt, _ = mean_with_hac_t(v)
        print(f"  +{h:<3} sessions, raw peer return   {mm*1e4:+8.1f} bp   t={tt:+.2f}")
    qs = np.quantile([t["signal"] for t in trades], [0.2, 0.4, 0.6, 0.8])
    print("  signal-quintile mean excess NET (monotonicity check):")
    for qi, (a, b) in enumerate(zip([-9] + list(qs), list(qs) + [9])):
        sel = [t for t in trades if a <= t["signal"] < b]
        if sel:
            v = np.array([t["excess_gross"] - t["cost"] for t in sel])
            print(f"    Q{qi+1}  n={len(sel):6,}  {v.mean()*1e4:+8.1f} bp")
    print("-" * 78)
    print("ROBUSTNESS (diagnostic, not the criterion)")
    rng = np.random.default_rng(0)
    # Block bootstrap over dates, block length = max holding window, so a
    # resample preserves the overlap structure rather than breaking it.
    blocks = max(1, hac_lags)
    n_blocks = max(1, len(date_net) // blocks)
    boots = []
    for _ in range(2000):
        starts = rng.integers(0, max(1, len(date_net) - blocks), size=n_blocks)
        samp = np.concatenate([date_net[s0:s0 + blocks] for s0 in starts])
        boots.append(samp.mean())
    boots = np.array(boots)
    print(f"  block bootstrap by date  mean {boots.mean()*1e4:+.1f} bp   "
          f"2.5-97.5% [{np.percentile(boots,2.5)*1e4:+.1f}, "
          f"{np.percentile(boots,97.5)*1e4:+.1f}] bp")
    print(f"  share of bootstrap draws <= 0  {float((boots <= 0).mean()):.3f}")
    by_sec: dict[int, list[float]] = defaultdict(list)
    for t, xn in zip(selected, ex_net):
        by_sec[t["peer"]].append(xn)
    sec_means = np.array([np.mean(v) for v in by_sec.values()])
    m_s, t_s, n_s = mean_with_hac_t(sec_means)
    print(f"  clustered by SECURITY    mean {m_s*1e4:+.1f} bp  t={t_s:+.2f}  "
          f"n={n_s:,} securities")
    print(f"  max trades on one security     {max(len(v) for v in by_sec.values())}")
    print("=" * 78)

    # ---- spread-fallback incidence (data-quality diagnostic) -------------
    from marketlab.costs import LiquidityBucket
    meas = np.array([t["spread_measured"] for t in selected])
    tcost = np.array([t["cost"] for t in selected])
    print("-" * 78)
    print("SPREAD-FALLBACK INCIDENCE (data-quality diagnostic; cannot change the spec)")
    print(f"  selected trades using Corwin-Schultz   {meas.mean():6.2%}  "
          f"({int(meas.sum()):,})")
    print(f"  selected trades using the 2% fallback  {1-meas.mean():6.2%}  "
          f"({int((~meas).sum()):,})")
    if meas.any():
        print(f"  measured-spread cost  mean {tcost[meas].mean()*1e4:7.1f} bp   "
              f"median {np.median(tcost[meas])*1e4:7.1f} bp")
    if (~meas).any():
        print(f"  fallback cost         mean {tcost[~meas].mean()*1e4:7.1f} bp   "
              f"median {np.median(tcost[~meas])*1e4:7.1f} bp")
        share = tcost[~meas].sum() / tcost.sum() if tcost.sum() else float("nan")
        print(f"  share of TOTAL modeled cost from fallback trades  {share:6.2%}")
    print("  by year:")
    years = np.array([t["entry_session"] // 10000 for t in selected])
    for y in sorted(set(years.tolist())):
        k = years == y
        print(f"    {y}  n={int(k.sum()):7,}  measured={meas[k].mean():6.2%}  "
              f"mean cost={tcost[k].mean()*1e4:7.1f} bp")
    print("  by liquidity bucket (trailing median dollar volume):")
    buckets = [LiquidityBucket.of(t["adv"]).value for t in selected]
    for b in ("micro", "small", "mid", "large"):
        k = np.array([x == b for x in buckets])
        if k.any():
            print(f"    {b:6} n={int(k.sum()):7,}  measured={meas[k].mean():6.2%}  "
                  f"mean cost={tcost[k].mean()*1e4:7.1f} bp")
    print("=" * 78)

    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    DERIVED.mkdir(parents=True, exist_ok=True)
    (DERIVED / f"phase1_{args.label}.json").write_text(json.dumps({
        "code_sha": sha, "label": args.label,
        "window": [str(args.start), str(args.end)],
        "candidates": len(trades), "selected": len(selected),
        "mean_excess_gross_bp": m_g * 1e4, "t_gross": t_g,
        "mean_excess_net_bp": m_n * 1e4, "t_net": t_n,
        "n_entry_dates": len(dates), "n_securities": n_securities,
        "hac_lags": hac_lags, "median_hold": med_hold, "max_hold": max_hold,
        "t_naive_per_trade": float(t_naive),
        "spread_measured_fraction": float(meas.mean()),
        "fallback_cost_share": float(tcost[~meas].sum() / tcost.sum()) if tcost.sum() else None,
        "mean_cost_bp": float(costs.mean() * 1e4),
        "fails": bool(fails),
    }, indent=1), encoding="utf-8")
    print(f"saved -> {DERIVED/f'phase1_{args.label}.json'}  (code_sha={sha})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
