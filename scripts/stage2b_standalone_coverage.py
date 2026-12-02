"""FUNDAMENTAL_OIL / STANDALONE_EXPOSURE -- pre-return coverage study.

Construction and coverage only. **No return of any kind is computed or read.**

Reuses the immutable Stage 2 corpus and extraction primitives but writes a
SEPARATELY VERSIONED derived dataset. The Stage 2 dataset
(`stage2_coverage.json`) is read and never modified.

The question this answers is whether dropping the `commodityBeta` eligibility
requirement -- which was the binding constraint that killed Stage 2 -- leaves
enough measurable cross-section to support a standalone test, and whether the
hedge adjustment carries information beyond production intensity at all.
"""

from __future__ import annotations

import json
import logging
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.studies.orf import load_oil_monthly, quarterly_transforms  # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("stage2b")

ROOT = Path(__file__).resolve().parent.parent
DERIVED = ROOT / "data/derived"


def spearman(a, b) -> float:
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.size < 4:
        return float("nan")
    return float(np.corrcoef(np.argsort(np.argsort(a)).astype(float),
                             np.argsort(np.argsort(b)).astype(float))[0, 1])


def pearson(a, b) -> float:
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.size < 4 or a.std() == 0 or b.std() == 0:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def main() -> int:
    cov = json.loads((DERIVED / "stage2_coverage.json").read_text(encoding="utf-8"))
    rows = cov["rows"]
    log.info("stage 2 assembled firm-quarters (read-only): %d", len(rows))

    # Eligibility WITHOUT the commodityBeta requirement. Everything else --
    # disclosure state, ratio band, 450-day rule, knowable_at -- is unchanged.
    elig = [r for r in rows if r["band"] == "PRIMARY_ELIGIBLE"]
    log.info("eligible without a beta requirement: %d (with: %d)",
             len(elig), sum(1 for r in rows if r["primary_eligible"]))

    months, levels = load_oil_monthly(ROOT / "data/vendor/fred")
    ch, _ = quarterly_transforms(months, levels)
    oil = {int(m): float(c) for m, c in zip(months, ch)}

    by_q: dict[int, list] = defaultdict(list)
    for r in elig:
        by_q[r["quarter"]].append(r)

    per_q = {}
    for q, v in sorted(by_q.items()):
        u = np.array([r["u"] for r in v], float)
        me = np.array([r["market_cap"] for r in v], float)
        p_over_me = np.array([r["oil_prod_bbl"] / r["market_cap"] for r in v], float)
        h_over_me = np.array([r["hedged_bbl"] / r["market_cap"] for r in v], float)
        ratio = np.array([r["raw_hedge_ratio"] for r in v], float)
        d_oil = oil.get(q, float("nan"))
        fund = u * d_oil
        per_q[q] = {
            "n": len(v),
            "n_hedged": int((ratio > 0).sum()),
            "n_varying": int(((ratio > 0) & (ratio < 1)).sum()),
            "d_oil": round(d_oil, 2),
            "u_median": float(np.median(u)),
            "u_iqr": float(np.percentile(u, 75) - np.percentile(u, 25)),
            "u_cv": float(u.std() / abs(u.mean())) if u.mean() else None,
            "fund_sd": float(fund.std(ddof=1)) if len(v) > 2 else None,
            "spearman_u_logme": round(spearman(u, np.log(me)), 4),
            "pearson_u_vs_p_over_me": round(pearson(u, p_over_me), 5),
            "spearman_u_vs_p_over_me": round(spearman(u, p_over_me), 5),
            "median_hedge_ratio": float(np.median(ratio)),
            "h_over_me_share_nonzero": round(float((h_over_me > 0).mean()), 3),
        }

    ns = [v["n"] for v in per_q.values()]
    nv = [v["n_varying"] for v in per_q.values()]
    pu = [v["pearson_u_vs_p_over_me"] for v in per_q.values()
          if v["pearson_u_vs_p_over_me"] == v["pearson_u_vs_p_over_me"]]
    su = [v["spearman_u_vs_p_over_me"] for v in per_q.values()
          if v["spearman_u_vs_p_over_me"] == v["spearman_u_vs_p_over_me"]]
    sm = [v["spearman_u_logme"] for v in per_q.values()
          if v["spearman_u_logme"] == v["spearman_u_logme"]]

    allu = np.array([r["u"] for r in elig], float)
    allr = np.array([r["raw_hedge_ratio"] for r in elig], float)

    summary = {
        "label": "FUNDAMENTAL_OIL / STANDALONE_EXPOSURE",
        "returns_examined": False,
        "reuses": "stage2_coverage.json (read-only); separately versioned output",
        "firm_quarters": len(elig),
        "distinct_firms": len({r["permaticker"] for r in elig}),
        "quarters": len(per_q),
        "per_quarter_n": {"min": min(ns), "median": int(np.median(ns)),
                          "max": max(ns)},
        "per_quarter_n_varying": {"min": min(nv), "median": int(np.median(nv)),
                                  "max": max(nv)},
        "quarters_with_n_ge": {str(k): sum(1 for n in ns if n >= k)
                               for k in (20, 25, 30, 35, 40)},
        "quarters_with_varying_ge": {str(k): sum(1 for n in nv if n >= k)
                                     for k in (10, 12, 15, 20)},
        "u_distribution": {
            "median": float(np.median(allu)),
            "p10": float(np.percentile(allu, 10)),
            "p90": float(np.percentile(allu, 90)),
            "share_zero": round(float((allu == 0).mean()), 4),
        },
        "hedge_ratio_distribution": {
            "share_exactly_zero": round(float((allr == 0).mean()), 4),
            "median_among_hedgers": float(np.median(allr[allr > 0])) if (allr > 0).any() else None,
            "p10": float(np.percentile(allr, 10)),
            "p90": float(np.percentile(allr, 90)),
        },
        "u_vs_production_intensity": {
            "pearson_median": round(float(np.median(pu)), 5),
            "pearson_min": round(float(np.min(pu)), 5),
            "spearman_median": round(float(np.median(su)), 5),
            "note": ("U = (P - H)/ME and P/ME differ only through H. A "
                     "correlation near 1 means the hedge adjustment carries "
                     "almost no independent cross-sectional information, and the "
                     "successor hypothesis is not separable from production "
                     "intensity."),
        },
        "u_vs_size": {"spearman_median": round(float(np.median(sm)), 4)},
        "per_quarter": per_q,
    }
    (DERIVED / "stage2b_standalone_coverage.json").write_text(
        json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "per_quarter"},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
