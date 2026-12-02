"""Gating checks: delisting-imputation sensitivity, then data-quality gates.

Both are GATING per docs/CALIBRATION_PREREGISTRATION.md. Nothing new is
designed here -- this runs the checks that document already specifies.
"""

from __future__ import annotations

import csv
import json
import logging
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from marketlab.features.industry import load_definitions
from marketlab.prices.base import DelistingReason
from marketlab.prices.sharadar import DELIST_ACTIONS
from marketlab.studies.indretbig import compute_indretbig
from marketlab.studies.monthly import build_monthly_panel

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_0a_b import (RETAINED_CATEGORIES, RETAINED_EXCHANGES, START, END,
                      load_oracle_stats, monthly_stats, verdict)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("gates")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"

# Preregistered scenarios. 'shumway' is exchange-specific; the rest are flat
# overrides applied to performance-related delistings only.
SCENARIOS = {"shumway": None, "total_loss": -1.00,
             "half_loss": -0.50, "no_adjustment": 0.00}


def load_delisting_actions(actions_csv: Path) -> dict[str, set[str]]:
    """ticker -> set of delisting-flavoured action verbs seen for it.

    Keyed by TICKER, which is how the actions file is keyed; the caller maps to
    permaticker. An earlier version looked a permaticker up in this dict, which
    can never match and made the sensitivity gate pass vacuously.
    """
    out: dict[str, set[str]] = defaultdict(set)
    with actions_csv.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            a = (row.get("action") or "").strip().lower()
            if a in DELIST_ACTIONS:
                t = (row.get("ticker") or "").strip()
                if t:
                    out[t].add(a)
    return out


def main() -> int:
    ff48 = load_definitions(ROOT / "data/ff/Siccodes48.txt", "ff48")
    panel = build_monthly_panel(VENDOR / "tickers.csv", VENDOR / "stocks.csv",
                                VENDOR / "daily.csv",
                                start_yyyymm=START, end_yyyymm=END)

    in_universe = np.array([
        (c in RETAINED_CATEGORIES) and (e in RETAINED_EXCHANGES)
        for c, e in zip(panel.category, panel.exchange)])

    industry = np.full((len(panel.permatickers), len(panel.months)), -1, dtype=np.int64)
    for i, code in enumerate(panel.sic):
        if not in_universe[i] or code < 0:
            continue
        ind = ff48.classify(int(code))
        if ind is not None:
            industry[i, :] = ind.code
    industry_T = industry.T

    eligible = panel.eligible()
    base_returns = panel.returns()
    theirs = load_oracle_stats()

    # ---- which securities stop trading inside the window, and why -----------
    actions_by_ticker = load_delisting_actions(VENDOR / "actions.csv")
    # Map each security's OWN tickers (a security may have carried several) to
    # its action set. Built from the master, not assumed.
    tickers_of: dict[str, set[str]] = defaultdict(set)
    with (VENDOR / "tickers.csv").open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if (row.get("table") or "").upper() == "SEP":
                tickers_of[row["permaticker"]].add(row["ticker"])
    last_month = np.full(len(panel.permatickers), -1, dtype=int)
    for i in range(len(panel.permatickers)):
        w = np.flatnonzero(eligible[i])
        if w.size:
            last_month[i] = w[-1]
    # Stops before the final panel month => left the sample rather than survived.
    stops = np.flatnonzero((last_month >= 0) & (last_month < len(panel.months) - 1)
                           & in_universe)

    # Performance-related = an explicit bankruptcy/liquidation, OR a bare
    # "delisted" with no acquisition recorded. The second clause is an
    # ASSUMPTION, and deliberately the one that maximises imputation impact: if
    # the verdict survives it, it survives the worst case.
    acquired = {"acquisitionby", "acquisitionof", "acquisitioncash"}
    perf_related, matched, cause = [], 0, Counter()
    for i in stops:
        verbs = set()
        for t in tickers_of.get(panel.permatickers[i], ()):
            verbs |= actions_by_ticker.get(t, set())
        if verbs:
            matched += 1
        if "bankruptcyliquidation" in verbs:
            perf_related.append(i); cause["bankruptcyliquidation"] += 1
        elif "delisted" in verbs and not (verbs & acquired):
            perf_related.append(i); cause["delisted, no acquisition"] += 1
        elif verbs & acquired:
            cause["acquisition (not imputed)"] += 1
    perf_related = np.array(perf_related, dtype=int)
    log.info("stops matched to an ACTION: %d of %d", matched, len(stops))
    for k, v in cause.most_common():
        log.info("  %-28s %d", k, v)

    print("\n" + "=" * 74)
    print("DELISTING-IMPUTATION SENSITIVITY  (GATING)")
    print("=" * 74)
    print(f"securities in the oracle universe        {int(in_universe.sum()):,}")
    print(f"  stop trading inside the window         {len(stops):,}")
    print(f"  with a performance-related ACTION      {len(perf_related):,}")
    print(f"  affected security-months               {len(perf_related):,} "
          f"of {int(eligible[in_universe].sum()):,} "
          f"({len(perf_related)/max(int(eligible[in_universe].sum()),1):.4%})")
    print("-" * 74)
    print(f"{'scenario':16} {'mean_corr':>11} {'coverage_corr':>14} "
          f"{'mean %/mo':>11} {'verdict':>10}")
    print("-" * 74)

    sens = {}
    for name, override in SCENARIOS.items():
        rets = base_returns.copy()
        for i in perf_related:
            m = last_month[i]
            dr = override
            if dr is None:      # shumway: exchange-specific
                dr = -0.55 if "NASDAQ" in (panel.exchange[i] or "").upper() else -0.30
            prior = rets[i, m]
            rets[i, m] = ((1 + prior) * (1 + dr) - 1) if np.isfinite(prior) else dr

        sig = compute_indretbig(rets.T, panel.marketcap.T, industry_T,
                                panel.months, panel.permatickers,
                                eligible=eligible.T)
        ours = monthly_stats(sig.values.T, panel.months)
        common = sorted(set(ours) & set(theirs))
        a_mean = np.array([ours[m]["mean"] for m in common])
        b_mean = np.array([theirs[m]["mean"] for m in common])
        a_n = np.array([ours[m]["n"] for m in common], dtype=float)
        b_n = np.array([theirs[m]["n"] for m in common], dtype=float)

        mc = float(np.corrcoef(a_mean, b_mean)[0, 1])
        cc = float(np.corrcoef(a_n, b_n)[0, 1])
        v = "PASS" if (verdict("mean_corr", mc) == "PASS"
                       and verdict("coverage_corr", cc) == "PASS") else "CHANGED"
        sens[name] = {"mean_corr": mc, "coverage_corr": cc,
                      "monthly_mean": float(a_mean.mean()), "verdict": v}
        print(f"{name:16} {mc:11.4f} {cc:14.4f} {a_mean.mean()*100:11.3f} {v:>10}")

    verdicts = {k: v["verdict"] for k, v in sens.items()}
    sens_pass = all(v == "PASS" for v in verdicts.values())
    print("-" * 74)
    print(f"SENSITIVITY: {'PASS -- verdict unchanged across all four' if sens_pass else 'FAIL -- a scenario flips the verdict'}")

    # ---- data-quality gates ------------------------------------------------
    print("\n" + "=" * 74)
    print("DATA-QUALITY GATES  (GATING)")
    print("=" * 74)
    gates = {}

    r = base_returns[in_universe]
    extreme = int(np.sum(np.abs(r[np.isfinite(r)]) > 1.0))
    finite_n = int(np.isfinite(r).sum())
    gates["extreme_monthly_moves"] = {
        "count": extreme, "of": finite_n, "rate": extreme / max(finite_n, 1)}
    print(f"|monthly return| > 100%              {extreme:,} of {finite_n:,} "
          f"({extreme/max(finite_n,1):.4%})")

    # Split not reflected in adjustment: closeadj is split-adjusted, so a clean
    # 2:1 would show as ~-50%. Look for returns near exact split ratios.
    susp = 0
    for ratio in (0.5, 1/3, 0.25, 2.0, 3.0):
        target = ratio - 1.0
        susp += int(np.sum(np.isfinite(r) & (np.abs(r - target) < 0.001)))
    gates["near_exact_split_ratios"] = susp
    print(f"returns within 0.1% of a split ratio {susp:,}   "
          f"(closeadj is split-adjusted; a cluster here would mean it is not)")

    # Delisted securities must appear BEFORE they delist and not after.
    after = 0
    for i in stops:
        if eligible[i, last_month[i] + 1:].any():
            after += 1
    gates["eligible_after_last_month"] = after
    print(f"securities eligible after their last  {after:,}   (must be 0)")

    # permaticker / ticker integrity.
    spans = defaultdict(list)
    with (VENDOR / "tickers.csv").open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if (row.get("table") or "").upper() != "SEP":
                continue
            spans[row["ticker"]].append((row["permaticker"],
                                         row.get("firstpricedate") or "",
                                         row.get("lastpricedate") or ""))
    reused = sum(1 for t, v in spans.items() if len({p for p, _, _ in v}) > 1)
    overlapping = 0
    for t, v in spans.items():
        v = sorted(v, key=lambda x: x[1])
        for (p1, f1, l1), (p2, f2, l2) in zip(v, v[1:]):
            if p1 != p2 and l1 and f2 and f2 <= l1:
                overlapping += 1
    gates["tickers_reused_by_multiple_securities"] = reused
    gates["overlapping_ticker_claims"] = overlapping
    print(f"tickers held by >1 permaticker        {reused:,}   (expected >0: reuse is real)")
    print(f"  of those, with OVERLAPPING spans    {overlapping:,}   (must be 0)")

    sic_cov = float((panel.sic[in_universe] >= 0).mean())
    gates["sic_coverage"] = sic_cov
    print(f"SIC coverage in the oracle universe   {sic_cov:.2%}   "
          f"(current master SIC, NOT point-in-time)")

    gate_pass = (after == 0 and overlapping == 0)
    print("-" * 74)
    print(f"DATA-QUALITY: {'PASS' if gate_pass else 'FAIL'}")
    print("=" * 74)

    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    DERIVED.mkdir(parents=True, exist_ok=True)
    (DERIVED / "gates.json").write_text(json.dumps({
        "code_sha": sha, "sensitivity": sens, "sensitivity_pass": sens_pass,
        "affected_securities": len(perf_related), "stops_in_window": len(stops),
        "gates": gates, "gates_pass": gate_pass,
    }, indent=1), encoding="utf-8")
    print(f"saved -> {DERIVED/'gates.json'}  (code_sha={sha})")
    return 0 if (sens_pass and gate_pass) else 1


if __name__ == "__main__":
    sys.exit(main())
