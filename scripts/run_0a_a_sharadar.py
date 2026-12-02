"""Phase 0a-A: modern partial Hou-style test, 1999-2024, on licensed vendor data.

NOT a replication. Different period, universe and vendor from Hou (2007), whose
full text we do not have. Non-gating per the pre-registration: a null here is
ambiguous between "apparatus broken" and "effect decayed after 2001".

The difference from the earlier free-data run is that the size split is now real
market capitalisation rather than a dollar-volume proxy, the universe includes
delisted securities, and eligibility is monthly.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np

from marketlab.features.industry import load_definitions
from marketlab.studies.leadlag import Panel, hou_lead_lag
from marketlab.studies.monthly import build_weekly_panel_streaming

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("0a-A")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"

# Hou's own universe specification: US common shares on NYSE / AMEX / NASDAQ.
# Same expression as the oracle screen, reached independently -- this is the
# paper's spec, not a device for matching OpenSourceAP.
COMMON_CATEGORIES = {
    "Domestic Common Stock", "Domestic Common Stock Primary Class",
    "Domestic Common Stock Secondary Class", "Canadian Common Stock",
    "Canadian Common Stock Primary Class", "Canadian Common Stock Secondary Class",
}
MAJOR_EXCHANGES = {"NYSE", "NASDAQ", "NYSEMKT"}


def report(label: str, r) -> dict:
    fwd, rev = r.intra_big_leads_small, r.intra_small_leads_big
    print(f"\n--- {label} ---")
    print(f"  weeks={r.n_periods}  industries={r.n_industries}  obs={r.n_observations:,}")
    print(f"  big->small   b={fwd.coefficient('big_lag'):+.4f}  t={fwd.t_stat('big_lag'):+.2f}"
          f"   (own-lag b={fwd.coefficient('small_lag'):+.4f})")
    print(f"  small->big   b={rev.coefficient('small_lag'):+.4f}  t={rev.t_stat('small_lag'):+.2f}")
    if r.cross_big_leads_small:
        c = r.cross_big_leads_small
        print(f"  cross-ind    b={c.coefficient('cross_big_lag'):+.4f}  "
              f"t={c.t_stat('cross_big_lag'):+.2f}")
    if r.negative_asymmetry:
        n = r.negative_asymmetry
        print(f"  neg big-lag  b={n.coefficient('big_lag_negative'):+.4f}  "
              f"t={n.t_stat('big_lag_negative'):+.2f}")
        print(f"  pos big-lag  b={n.coefficient('big_lag_positive'):+.4f}  "
              f"t={n.t_stat('big_lag_positive'):+.2f}")
    for k, v in r.checks().items():
        print(f"    {k:32} {v}")
    print(f"  verdict: {r.verdict()}")
    return r.summary()


def main() -> int:
    ff12 = load_definitions(ROOT / "data/ff/Siccodes12.txt", "ff12")
    wp = build_weekly_panel_streaming(
        VENDOR / "tickers.csv", VENDOR / "stocks.csv", VENDOR / "daily.csv",
        start=date(1999, 1, 1), end=date(2024, 12, 31))

    keep = np.array([(c in COMMON_CATEGORIES) and (e in MAJOR_EXCHANGES)
                     for c, e in zip(wp.category, wp.exchange)])
    log.info("Hou universe: %d of %d securities", int(keep.sum()), len(keep))

    industry = np.full((len(wp.permatickers), len(wp.months)), -1, dtype=np.int64)
    for i, code in enumerate(wp.sic):
        if not keep[i] or code < 0:
            continue
        ind = ff12.classify(int(code))
        if ind is not None:
            industry[i, :] = ind.code

    rets = wp.returns()
    # The lead-lag engine wants (periods, securities). Size is real market cap.
    panel = Panel(wp.months, wp.permatickers, rets.T, wp.marketcap.T, industry.T)

    print("\n" + "=" * 78)
    print("PHASE 0a-A -- MODERN PARTIAL HOU-STYLE TEST, 1999-2024")
    print("licensed vendor prices | real market cap | delisted included |")
    print("weekly Wed->Wed | FF12 | top/bottom 30% | NOT a replication")
    print("=" * 78)

    ind_counts = {}
    t_mid = len(wp.months) // 2
    for code in sorted(set(industry[:, t_mid]) - {-1}):
        n = int(((industry[:, t_mid] == code) & np.isfinite(rets[:, t_mid])).sum())
        ind_counts[int(code)] = n
        print(f"  {int(code):2d} {ff12.industries[int(code)].abbr:7} {n:5,} live securities (mid-sample)")

    out = {"full_sample": report("FULL SAMPLE 1999-2024",
                                 hou_lead_lag(panel, quantile=0.30))}

    n = len(wp.months)
    for label, lo, hi in (("1999-2007", 0, n // 3),
                          ("2007-2016", n // 3, 2 * n // 3),
                          ("2016-2024", 2 * n // 3, n)):
        sub = Panel(panel.periods[lo:hi], panel.security_ids,
                    panel.returns[lo:hi], panel.size[lo:hi], panel.industry[lo:hi])
        try:
            out[label] = report(f"SUBPERIOD {label}", hou_lead_lag(sub, quantile=0.30))
        except ValueError as exc:
            print(f"\n--- SUBPERIOD {label} --- skipped: {exc}")

    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    DERIVED.mkdir(parents=True, exist_ok=True)
    (DERIVED / "0a_a_sharadar.json").write_text(json.dumps({
        "code_sha": sha, "universe_securities": int(keep.sum()),
        "industry_counts_mid_sample": ind_counts, "results": out,
    }, indent=1, default=str), encoding="utf-8")
    print(f"\nsaved -> {DERIVED/'0a_a_sharadar.json'}  (code_sha={sha})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
