"""Phase 0a-B, level B': distributional comparison against the OpenSourceAP oracle.

Thresholds come from docs/CALIBRATION_PREREGISTRATION.md and are not adjustable
here. The oracle is read for comparison only and never enters our computation.
"""

from __future__ import annotations

import csv
import json
import logging
import subprocess
import sys
from pathlib import Path

import numpy as np

from marketlab.features.industry import load_definitions
from marketlab.studies.indretbig import compute_indretbig
from marketlab.studies.monthly import build_monthly_panel

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("0a-B")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
ORACLE = ROOT / "data/vendor/oracle/IndRetBig.csv"
DERIVED = ROOT / "data/derived"

START, END = 199901, 202412          # the comparison window

# --- ORACLE-COMPARISON SCREEN ------------------------------------------------
# Our analogue of OpenSourceAP's SignalMasterTable.py:49
#     shrcd in {10,11,12} and exchcd in {1,2,3}
# Mapping and its five known inexactnesses are documented in
# docs/ORACLE_UNIVERSE_MAP.md, committed BEFORE this run.
#
# This screen exists ONLY to match someone else's paper. It lives here, in the
# oracle-comparison runner, and must never migrate into the provider or the
# shared panel builder.
#
# shrcd 12 is ordinary common of a NON-US-incorporated issuer, so Canadian
# ordinary common is RETAINED. ADRs and preferred are a different share-code
# family and are dropped.
RETAINED_CATEGORIES = {
    "Domestic Common Stock",
    "Domestic Common Stock Primary Class",
    "Domestic Common Stock Secondary Class",
    "Canadian Common Stock",
    "Canadian Common Stock Primary Class",
    "Canadian Common Stock Secondary Class",
}
RETAINED_EXCHANGES = {"NYSE", "NASDAQ", "NYSEMKT"}

# Preregistered engineering tolerances. PASS / INVESTIGATE boundaries.
THRESHOLDS = {
    "mean_corr":      (0.90, 0.70),
    "sd_corr":        (0.70, 0.50),
    "mean_gap_bp":    (50, 150),      # lower is better
    "quantile_gap_bp": (100, 300),    # lower is better
    "coverage_corr":  (0.70, 0.50),
    "coverage_logratio_sd": (0.50, 1.00),   # lower is better
}


def verdict(name: str, value: float, higher_is_better: bool = True) -> str:
    good, warn = THRESHOLDS[name]
    if higher_is_better:
        return "PASS" if value >= good else ("INVESTIGATE" if value >= warn else "FAIL")
    return "PASS" if value <= good else ("INVESTIGATE" if value <= warn else "FAIL")


def monthly_stats(values: np.ndarray, months: list[int]) -> dict[int, dict]:
    out = {}
    for j, m in enumerate(months):
        v = values[:, j]
        v = v[np.isfinite(v)]
        if len(v) == 0:
            continue
        out[m] = {"n": len(v), "mean": float(v.mean()),
                  "sd": float(v.std(ddof=1)) if len(v) > 1 else np.nan,
                  "p10": float(np.percentile(v, 10)),
                  "p50": float(np.percentile(v, 50)),
                  "p90": float(np.percentile(v, 90))}
    return out


def load_oracle_stats() -> dict[int, dict]:
    permno, yyyymm, val = [], [], []
    with ORACLE.open(newline="") as fh:
        r = csv.reader(fh); next(r)
        for row in r:
            m = int(row[1])
            if START <= m <= END:
                yyyymm.append(m); val.append(float(row[2]))
    yyyymm = np.array(yyyymm); val = np.array(val)
    out = {}
    for m in np.unique(yyyymm):
        v = val[yyyymm == m]
        out[int(m)] = {"n": len(v), "mean": float(v.mean()),
                       "sd": float(v.std(ddof=1)),
                       "p10": float(np.percentile(v, 10)),
                       "p50": float(np.percentile(v, 50)),
                       "p90": float(np.percentile(v, 90))}
    return out


def main() -> int:
    ff48 = load_definitions(ROOT / "data/ff/Siccodes48.txt", "ff48")

    log.info("building monthly panel %d..%d", START, END)
    panel = build_monthly_panel(VENDOR / "tickers.csv", VENDOR / "stocks.csv",
                                VENDOR / "daily.csv",
                                start_yyyymm=START, end_yyyymm=END)

    # Apply the oracle screen by withholding an FF48 code from screened-out
    # securities: they then fail step 3 exactly as a firm with no SIC does, and
    # never enter relrank. The panel itself is left unscreened.
    in_universe = np.array([
        (c in RETAINED_CATEGORIES) and (e in RETAINED_EXCHANGES)
        for c, e in zip(panel.category, panel.exchange)])
    from collections import Counter
    dropped = Counter(c for c, keep in zip(panel.category, in_universe) if not keep)
    log.info("oracle screen: retained %d of %d securities (%.1f%%)",
             int(in_universe.sum()), len(in_universe),
             100 * in_universe.mean())
    for cat, n in dropped.most_common():
        log.info("  dropped %5d  %s", n, cat or "(blank)")

    rets = panel.returns()
    industry = np.full(rets.shape, -1, dtype=np.int64)
    for i, code in enumerate(panel.sic):
        if not in_universe[i] or code < 0:
            continue
        ind = ff48.classify(int(code))
        if ind is not None:
            industry[i, :] = ind.code
    # A security with no SIC is dropped, matching their step 3.
    industry = industry.T                       # (months, securities)

    log.info("computing IndRetBig")
    signal = compute_indretbig(rets.T, panel.marketcap.T, industry,
                               panel.months, panel.permatickers,
                               eligible=panel.eligible().T)
    ours = monthly_stats(signal.values.T, panel.months)
    theirs = load_oracle_stats()

    common = sorted(set(ours) & set(theirs))
    log.info("overlap: %d months", len(common))

    a = {k: np.array([ours[m][k] for m in common]) for k in ("mean", "sd", "n", "p10", "p50", "p90")}
    b = {k: np.array([theirs[m][k] for m in common]) for k in ("mean", "sd", "n", "p10", "p50", "p90")}

    def corr(x, y):
        ok = np.isfinite(x) & np.isfinite(y)
        return float(np.corrcoef(x[ok], y[ok])[0, 1]) if ok.sum() > 2 else float("nan")

    results = {
        "mean_corr": corr(a["mean"], b["mean"]),
        "sd_corr": corr(a["sd"], b["sd"]),
        "mean_gap_bp": float(np.median(np.abs(a["mean"] - b["mean"])) * 1e4),
        "quantile_gap_bp": float(max(np.median(np.abs(a[q] - b[q])) * 1e4
                                     for q in ("p10", "p50", "p90"))),
        "coverage_corr": corr(a["n"].astype(float), b["n"].astype(float)),
        "coverage_logratio_sd": float(np.std(np.log(a["n"] / b["n"]))),
    }
    higher = {"mean_corr": True, "sd_corr": True, "mean_gap_bp": False,
              "quantile_gap_bp": False, "coverage_corr": True,
              "coverage_logratio_sd": False}

    print("\n" + "=" * 74)
    print("PHASE 0a-B, LEVEL B' -- distributional oracle comparison")
    print(f"window {START}..{END}   overlap {len(common)} months")
    print("=" * 74)
    print(f"{'statistic':26} {'ours':>12} {'oracle':>12} {'result':>13}")
    print("-" * 74)
    print(f"{'monthly mean (%/mo)':26} {a['mean'].mean()*100:12.3f} {b['mean'].mean()*100:12.3f}")
    print(f"{'monthly sd':26} {a['sd'].mean():12.4f} {b['sd'].mean():12.4f}")
    print(f"{'median coverage':26} {int(np.median(a['n'])):12,} {int(np.median(b['n'])):12,}")
    print("-" * 74)
    verdicts = {}
    for k, v in results.items():
        verdicts[k] = verdict(k, v, higher[k])
        print(f"{k:26} {v:12.4f} {'':12} {verdicts[k]:>13}")
    print("-" * 74)

    worst = "FAIL" if "FAIL" in verdicts.values() else (
        "INVESTIGATE" if "INVESTIGATE" in verdicts.values() else "PASS")
    print(f"B' VERDICT: {worst}")
    print("=" * 74)

    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    DERIVED.mkdir(parents=True, exist_ok=True)
    (DERIVED / "0a_b_bprime.json").write_text(json.dumps({
        "code_sha": sha, "window": [START, END], "overlap_months": len(common),
        "oracle_screen": {
            "retained_categories": sorted(RETAINED_CATEGORIES),
            "retained_exchanges": sorted(RETAINED_EXCHANGES),
            "securities_retained": int(in_universe.sum()),
            "securities_total": int(len(in_universe)),
            "dropped_by_category": dict(dropped),
        },
        "results": results, "verdicts": verdicts, "verdict": worst,
        "ours_monthly": {str(m): ours[m] for m in common},
    }, indent=1), encoding="utf-8")
    print(f"saved -> {DERIVED/'0a_b_bprime.json'}  (code_sha={sha})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
