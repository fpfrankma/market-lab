"""Month-by-month population funnel for the B' coverage failure.

Diagnostic only: reads the panel and counts, changes nothing. The question is
whether OUR monthly population is internally sane before any claim about
OpenSourceAP's filters.

Invariants asserted:
  I1  at most one row per (security_id, month)
  I2  a security participates in month M only if it has a price observation
      applicable to M -- a firm that delisted in 2004 must not appear in the
      2015 cross-section merely because it exists in the master
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import numpy as np

from marketlab.features.industry import load_definitions
from marketlab.studies.indretbig import BIG_THRESHOLD, relrank
from marketlab.studies.monthly import build_monthly_panel

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("funnel")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
PROBES = [200001, 200501, 201001, 201501, 202001, 202401]


def main() -> int:
    ff48 = load_definitions(ROOT / "data/ff/Siccodes48.txt", "ff48")
    panel = build_monthly_panel(VENDOR / "tickers.csv", VENDOR / "stocks.csv",
                                VENDOR / "daily.csv",
                                start_yyyymm=199901, end_yyyymm=202412)
    rets = panel.returns()
    n_sec = len(panel.permatickers)

    ff = np.full(n_sec, -1, dtype=np.int64)
    for i, code in enumerate(panel.sic):
        if code >= 0:
            ind = ff48.classify(int(code))
            if ind is not None:
                ff[i] = ind.code

    print(f"\nsecurities in master (table=SEP): {n_sec:,}")
    print(f"with a SIC                       : {int((panel.sic >= 0).sum()):,}")
    print(f"mapped to an FF48 industry       : {int((ff >= 0).sum()):,}")

    hdr = ("month", "price obs", "mcap obs", "has SIC", "in FF48",
           "-> relrank", "top30%", "masked", "recipients")
    print("\n" + " ".join(f"{h:>11}" for h in hdr))
    print("-" * (12 * len(hdr)))

    for m in PROBES:
        if m not in panel.months:
            continue
        j = panel.months.index(m)

        has_price = panel.close[:, j] > 0
        has_mcap = panel.marketcap[:, j] > 0
        has_sic = panel.sic >= 0
        in_ff = ff >= 0

        # What compute_indretbig ACTUALLY feeds to relrank today: every security
        # carrying an industry code, whether or not it traded this month.
        entering = in_ff
        rk_all = np.full(n_sec, np.nan)
        for code in np.unique(ff[in_ff]):
            members = np.where(ff == code)[0]
            rk_all[members] = relrank(panel.marketcap[members, j])

        big = np.isfinite(rk_all) & (rk_all > BIG_THRESHOLD)
        masked = np.isfinite(rk_all) & (rk_all >= BIG_THRESHOLD)
        recipients = int((entering & ~masked & np.isfinite(rk_all)).sum())

        row = (m, int(has_price.sum()), int(has_mcap.sum()), int(has_sic.sum()),
               int(in_ff.sum()), int(entering.sum()), int(big.sum()),
               int(masked.sum()), recipients)
        print(" ".join(f"{v:>11,}" for v in row))

    # ---- invariants -----------------------------------------------------
    print("\nINVARIANTS")
    # I1: the panel is a dense array indexed by (security, month), so duplicate
    # (security_id, month) rows are structurally impossible. Assert the shape
    # rather than pretend to check something the representation forbids.
    assert panel.close.shape == (n_sec, len(panel.months))
    assert len(set(panel.permatickers)) == n_sec
    print("  I1 one row per (security_id, month)            OK (dense array; ids unique)")

    # I2: does a security with no price in month M still reach the cross-section?
    j2015 = panel.months.index(201501)
    dead_by_2004 = np.array([
        i for i in range(n_sec)
        if panel.close[i, panel.months.index(200401)] > 0
        and not panel.close[i, j2015:].any()
    ])
    leaked = [i for i in dead_by_2004 if ff[i] >= 0]
    print(f"  securities trading 2004-01 but never after 2015-01: {len(dead_by_2004):,}")
    print(f"    of those, still carrying an FF48 code in 2015-01: {len(leaked):,}")
    if leaked:
        rk = np.nan
        code = ff[leaked[0]]
        members = np.where(ff == code)[0]
        r = relrank(panel.marketcap[members, j2015])
        pos = int(np.where(members == leaked[0])[0][0])
        rk = r[pos]
        print(f"    example {panel.permatickers[leaked[0]]}: marketcap[2015-01]="
              f"{panel.marketcap[leaked[0], j2015]:.0f}, relrank={rk:.4f}")
        print("  I2 monthly eligibility                         VIOLATED")
    else:
        print("  I2 monthly eligibility                         OK")

    # How many cells that reach relrank have no market cap at all?
    j = panel.months.index(201001)
    members_all = np.where(ff >= 0)[0]
    zero_mcap = int((panel.marketcap[members_all, j] <= 0).sum())
    print(f"\n  2010-01: securities entering relrank with mcap<=0: "
          f"{zero_mcap:,} of {len(members_all):,} "
          f"({zero_mcap/len(members_all):.1%})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
