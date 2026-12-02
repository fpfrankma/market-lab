"""Assemble Stage 2 firm-quarters and evaluate the pre-registered coverage gate.

Coverage only. **No return is computed or read, and no regression is run.**

Implements the cross-filing assembly rule frozen in design revision 5 and in
`marketlab.studies.hedge_exposure.assemble`, before any coverage number was
seen. Hedge and production may come from different filings -- 10-Qs carry the
fresher hedge book and frequently omit production -- and that is deliberate.
Both components must be accepted strictly before the formation cutoff; the
hedge book is re-windowed onto the formation's own next-12-month window and is
never carried forward once expired; the production denominator may be at most
450 days old measured from its production period end.
"""

from __future__ import annotations

import csv
import json
import logging
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.studies.hedge_exposure import (                    # noqa: E402
    DenominatorBasis, DisclosureState, HedgePosition, MAX_PRODUCTION_AGE_DAYS,
    OLD_PRODUCTION_GAP_DAYS, assemble, classify_ratio, is_primary_eligible,
    next_year_hedged_volume,
)
from marketlab.studies.monthly import load_ticker_spans           # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("assemble")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"

FORMATIONS = [y * 100 + m for y in range(2007, 2015) for m in (3, 6, 9, 12)
              if (y, m) >= (2007, 12)]

# gate thresholds, frozen in docs/STAGE2_DESIGN.md SS7 before extraction
GATE_A_FIRMS, GATE_A_QUARTERS = 25, 22
GATE_B_VARYING = 12
GATE_C_SPEARMAN = 0.8
GATE_D_DEFECT_RATE = 0.10


def quarter_end(ym: int) -> date:
    import calendar
    y, m = ym // 100, ym % 100
    return date(y, m, calendar.monthrange(y, m)[1])


def accept_dt(s: str) -> datetime | None:
    if not s or len(s) < 10:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def marketcaps(perms: set[str], spans) -> dict[tuple[str, int], float]:
    """Market cap on the last day at or before each formation quarter end."""
    targets = {ym: int(quarter_end(ym).strftime("%Y%m%d")) for ym in FORMATIONS}
    best: dict[tuple[str, int], tuple[int, float]] = {}
    with (VENDOR / "daily.csv").open(encoding="utf-8-sig") as fh:
        fh.readline()
        for line in fh:
            p = line.split(",")
            if len(p) < 7 or not p[6]:
                continue
            d = p[1]
            if len(d) < 10:
                continue
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            for ym, t in targets.items():
                if not (t - 200 <= ymd <= t):
                    continue
                perma = spans.resolve(p[0], ymd)
                if perma is None or perma not in perms:
                    continue
                k = (perma, ym)
                if k not in best or ymd > best[k][0]:
                    best[k] = (ymd, float(p[6]) * 1e6)
    return {k: v[1] for k, v in best.items()}


def _pct(v):
    v = [x for x in v if x is not None]
    if not v:
        return {}
    arr = np.asarray(v, float)
    return {"median": float(np.median(arr)),
            "p90": float(np.percentile(arr, 90)),
            "p95": float(np.percentile(arr, 95)),
            "max": float(arr.max()), "n": len(v)}


def spearman(a, b) -> float:
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.size < 4:
        return float("nan")
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    return float(np.corrcoef(ra, rb)[0, 1])


def main() -> int:
    ext = json.loads((DERIVED / "stage2_extraction.json").read_text(encoding="utf-8"))
    rows = ext["rows"]
    log.info("extraction rows: %d", len(rows))

    betas = np.load(DERIVED / "orf_v3_betas.npz", allow_pickle=True)
    b_perm = list(betas["permatickers"])
    b_qms = list(int(x) for x in betas["qms"])
    cb = betas["cbeta"]
    b_ix = {p: i for i, p in enumerate(b_perm)}
    q_ix = {q: i for i, q in enumerate(b_qms)}
    log.info("v3 betas: %d securities x %d quarters", len(b_perm), len(b_qms))

    spans, _, _, _ = load_ticker_spans(VENDOR / "tickers.csv")
    perms = {r["permaticker"] for r in rows}
    mcap = marketcaps(perms, spans)
    log.info("market caps resolved: %d (security, quarter) pairs", len(mcap))

    # documents per security, sorted by acceptance
    by_sec: dict[str, list] = defaultdict(list)
    for r in rows:
        dt = accept_dt(r["acceptance"])
        if dt is None:
            continue
        by_sec[r["permaticker"]].append((dt, r))
    for v in by_sec.values():
        v.sort(key=lambda x: x[0])

    out_rows, per_q = [], defaultdict(list)
    tally = Counter()
    for ym in FORMATIONS:
        cutoff = datetime.combine(quarter_end(ym), datetime.min.time())
        for perma, docs in by_sec.items():
            avail = [r for dt, r in docs if dt < cutoff]
            if not avail:
                continue

            # Numerator: the latest filing with quantitative hedge positions,
            # RE-WINDOWED onto the formation's own next-12-month window.
            hedge_doc = None
            for r in reversed(avail):
                if not r.get("positions"):
                    continue
                pos = [HedgePosition(date.fromisoformat(p["start"]),
                                     date.fromisoformat(p["end"]),
                                     "disclosed", p["volume_bbl"],
                                     is_basis=p["is_basis"])
                       for p in r["positions"]]
                vol, _ = next_year_hedged_volume(pos, cutoff.date())
                hedge_doc = {"accession": r["accession"],
                             "acceptance": accept_dt(r["acceptance"]),
                             "period_end": date.fromisoformat(r["report_date"]),
                             "hedged_bbl_at_formation": vol,
                             "form": r["form"]}
                break

            explicit = any(r.get("explicit_no_hedge") for r in avail[-2:])

            # Denominator: the latest filing that disclosed oil production.
            production_doc = None
            for r in reversed(avail):
                if r.get("oil_prod_bbl"):
                    production_doc = {
                        "accession": r["accession"],
                        "acceptance": accept_dt(r["acceptance"]),
                        "period_end": date.fromisoformat(r["report_date"]),
                        "production_bbl": r["oil_prod_bbl"],
                        "basis": DenominatorBasis(
                            r.get("denominator_basis",
                                  DenominatorBasis.TRAILING_PRODUCTION.value)),
                        "form": r["form"]}
                    break

            cap = mcap.get((perma, ym))
            if not cap or cap <= 0:
                tally["NO_MARKET_CAP"] += 1
                continue

            try:
                obs, state = assemble(
                    security=perma, quarter=ym, formation_cutoff=cutoff,
                    hedge_doc=hedge_doc, production_doc=production_doc,
                    market_cap_usd=cap, explicitly_unhedged=explicit)
            except ValueError:
                tally["NOT_KNOWABLE_BEFORE_CUTOFF"] += 1
                continue
            tally[state.value] += 1
            if obs is None:
                continue

            bi, qi = b_ix.get(perma), q_ix.get(ym)
            beta = float(cb[bi, qi]) if (bi is not None and qi is not None) else float("nan")
            rec = {"permaticker": perma, "ticker": avail[-1]["ticker"],
                   "quarter": ym, "state": state.value, "band": obs.band,
                   "raw_hedge_ratio": round(obs.raw_hedge_ratio, 5),
                   "u": obs.u, "market_cap": cap,
                   "oil_prod_bbl": obs.production_bbl,
                   "hedged_bbl": obs.hedged_bbl,
                   "has_beta": bool(beta == beta),
                   "hedge_accession": obs.hedge_accession,
                   "hedge_acceptance": obs.hedge_acceptance.isoformat(),
                   "hedge_period_end": obs.hedge_period_end.isoformat(),
                   "production_accession": obs.production_accession,
                   "production_acceptance": obs.production_acceptance.isoformat(),
                   "production_period_end": obs.production_period_end.isoformat(),
                   "production_age_days": obs.production_age_days,
                   "source_gap_days": obs.source_gap_days,
                   "denominator_basis": obs.denominator_basis.value,
                   "old_production_flag": obs.old_production_flag,
                   "same_filing": obs.hedge_accession == obs.production_accession,
                   "knowable_at": obs.knowable_at.isoformat(),
                   "primary_eligible": obs.primary_eligible and beta == beta}
            out_rows.append(rec)
            per_q[ym].append(rec)

    # ---------------------------------------------------------------- gate
    gate = {}
    elig = {ym: [r for r in v if r["primary_eligible"]] for ym, v in per_q.items()}
    counts = {ym: len(v) for ym, v in elig.items()}
    ok_q = [ym for ym, n in counts.items() if n >= GATE_A_FIRMS]
    gate["A"] = {"threshold": f">={GATE_A_FIRMS} firms in >={GATE_A_QUARTERS} of 28",
                 "quarters_meeting": len(ok_q), "counts": counts,
                 "pass": len(ok_q) >= GATE_A_QUARTERS}

    varying = {ym: sum(1 for r in v if 0 < r["raw_hedge_ratio"] < 1)
               for ym, v in elig.items()}
    ok_b = [ym for ym in ok_q if varying.get(ym, 0) >= GATE_B_VARYING]
    gate["B"] = {"threshold": f">={GATE_B_VARYING} firms with 0<r<1",
                 "quarters_meeting": len(ok_b), "counts": varying,
                 "pass": len(ok_b) >= GATE_A_QUARTERS}

    rhos = [spearman([r["u"] for r in v], [np.log(r["market_cap"]) for r in v])
            for ym, v in elig.items() if len(v) >= 8]
    med_rho = float(np.nanmedian(rhos)) if rhos else float("nan")
    gate["C"] = {"threshold": f"|median-quarter Spearman(U, logME)| < {GATE_C_SPEARMAN}",
                 "median_spearman": round(med_rho, 4) if med_rho == med_rho else None,
                 "quarters_measured": len(rhos),
                 "pass": bool(abs(med_rho) < GATE_C_SPEARMAN) if med_rho == med_rho else False}

    defects = sum(v for k, v in ext["state_tally"].items()
                  if k in ("EXTRACTION_FAILED",))
    review = sum(1 for r in out_rows if r["band"] == "REVIEW_REQUIRED")
    rate = (defects + review) / max(len(rows), 1)
    gate["D"] = {"threshold": f"defect+review rate < {GATE_D_DEFECT_RATE}",
                 "extraction_failed": defects, "review_required": review,
                 "rate": round(rate, 4), "pass": rate < GATE_D_DEFECT_RATE}

    gate["OVERALL"] = ("PASS" if all(gate[k]["pass"] for k in "ABCD") else "FAIL")

    summary = {
        "formation_quarters": len(FORMATIONS),
        "firm_quarters_assembled": len(out_rows),
        "state_tally_at_formation": dict(tally),
        "band_tally": dict(Counter(r["band"] for r in out_rows)),
        "eligible_per_quarter": counts,
        "varying_per_quarter": varying,
        "same_filing_pct": round(100 * sum(1 for r in out_rows if r["same_filing"])
                                 / max(len(out_rows), 1), 1),
        "cross_filing_pct": round(100 * sum(1 for r in out_rows if not r["same_filing"])
                                  / max(len(out_rows), 1), 1),
        "denominator_basis": dict(Counter(r["denominator_basis"] for r in out_rows)),
        "old_production_flagged": sum(1 for r in out_rows if r["old_production_flag"]),
        "production_age_days": _pct([r["production_age_days"] for r in out_rows]),
        "source_gap_days": _pct([abs(r["source_gap_days"]) for r in out_rows]),
        "gate": gate,
    }
    (DERIVED / "stage2_coverage.json").write_text(
        json.dumps({**summary, "rows": out_rows}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1, default=float)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
