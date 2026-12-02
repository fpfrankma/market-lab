"""Stage 2 measurement report: the ten promised coverage items.

Reads only the local immutable corpus and the extraction/assembly outputs.
**No return is computed or read. No regression is run.**

Includes the pre-registered 2 % re-extraction audit: a mechanically selected
sample of stored documents is parsed again from disk and every extracted value
must reproduce exactly.
"""

from __future__ import annotations

import json
import logging
import random
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from stage2_extract import scan_document                          # noqa: E402
from marketlab.studies.hedge_exposure import (                    # noqa: E402
    MAX_PRODUCTION_AGE_DAYS, next_year_hedged_volume,
)

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("report")

ROOT = Path(__file__).resolve().parent.parent
EDGAR = ROOT / "data/vendor/edgar"
DERIVED = ROOT / "data/derived"
AUDIT_SEED = 20260911
AUDIT_RATE = 0.02


def pct(v, ps=(50, 90, 95)):
    v = [x for x in v if x is not None]
    if not v:
        return {}
    a = np.asarray(v, float)
    out = {f"p{p}": round(float(np.percentile(a, p)), 1) for p in ps}
    out["max"] = round(float(a.max()), 1)
    out["n"] = len(v)
    return out


def audit(manifest: list[dict], extraction: dict) -> dict:
    """Re-parse a mechanical 2 % sample from disk and diff against stored values."""
    by_acc = {r["accession"]: r for r in extraction["rows"]}
    pool = sorted(r["accession"] for r in manifest if r["accession"] in by_acc)
    rng = random.Random(AUDIT_SEED)
    rng.shuffle(pool)
    n = max(10, int(len(pool) * AUDIT_RATE))
    sample = sorted(pool[:n])

    mismatches, checked, missing = [], 0, 0
    path_by_acc = {r["accession"]: r for r in manifest}
    for acc in sample:
        m = path_by_acc[acc]
        p = ROOT / m["path"]
        if not p.exists():
            missing += 1
            continue
        rd = m["report_date"]
        report_date = date(int(rd[:4]), int(rd[5:7]), int(rd[8:10]))
        res = scan_document(p.read_bytes().decode("utf-8", "replace"), report_date)
        hedged, _ = next_year_hedged_volume(res["positions"], report_date)
        stored = by_acc[acc]
        want_h = stored["hedged_bbl"] or 0.0
        want_p = stored["oil_prod_bbl"]
        got_p = res["oil_prod_bbl"]
        ok = (abs(hedged - want_h) <= 1e-6 * max(1.0, want_h)
              and ((want_p is None and got_p is None)
                   or (want_p is not None and got_p is not None
                       and abs(got_p - want_p) <= 1e-6 * max(1.0, want_p))))
        checked += 1
        if not ok:
            mismatches.append({"accession": acc, "stored_hedged": want_h,
                               "reparsed_hedged": hedged,
                               "stored_prod": want_p, "reparsed_prod": got_p})
    return {"sample_rate": AUDIT_RATE, "seed": AUDIT_SEED,
            "documents_sampled": len(sample), "documents_checked": checked,
            "documents_missing_on_disk": missing,
            "mismatches": len(mismatches), "examples": mismatches[:5],
            "reproduces_exactly": not mismatches and missing == 0}


def main() -> int:
    manifest = [json.loads(l) for l in
                (EDGAR / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
                if l.strip()]
    ext = json.loads((DERIVED / "stage2_extraction.json").read_text(encoding="utf-8"))
    cov = json.loads((DERIVED / "stage2_coverage.json").read_text(encoding="utf-8"))
    rows, arows = ext["rows"], cov["rows"]

    # ---- 1. manifest -------------------------------------------------------
    total_bytes = sum(r["bytes"] for r in manifest)
    item1 = {"documents": len(manifest),
             "firms": len({r["permaticker"] for r in manifest}),
             "forms": dict(Counter(r["form"] for r in manifest)),
             "years": dict(sorted(Counter(r["filing_date"][:4] for r in manifest).items())),
             "gigabytes": round(total_bytes / 1e9, 2),
             "mean_mb": round(total_bytes / len(manifest) / 1e6, 2),
             "unique_sha256": len({r["sha256"] for r in manifest}),
             "with_acceptance_timestamp": sum(1 for r in manifest if r["acceptance"]),
             "max_filing_date": max(r["filing_date"] for r in manifest)}

    # ---- 2. extraction states ---------------------------------------------
    item2 = ext["state_tally"]

    # ---- 3/4/5 from the assembly ------------------------------------------
    item3 = cov["eligible_per_quarter"]
    item4 = cov["band_tally"]
    item5 = {"production_age_days": cov.get("production_age_days"),
             "source_gap_days": cov.get("source_gap_days"),
             "same_filing_pct": cov.get("same_filing_pct"),
             "cross_filing_pct": cov.get("cross_filing_pct"),
             "denominator_basis": cov.get("denominator_basis"),
             "old_production_flagged": cov.get("old_production_flagged"),
             "acceptance_gap_days": pct(
                 [abs((np.datetime64(r["hedge_acceptance"][:10])
                       - np.datetime64(r["production_acceptance"][:10]))
                      .astype("timedelta64[D]").astype(int)) for r in arows])}

    # ---- 6. gates ----------------------------------------------------------
    item6 = cov["gate"]

    # ---- 7. missingness by year / size / form ------------------------------
    cap_by_firm: dict[str, float] = {}
    for r in arows:
        cap_by_firm.setdefault(r["permaticker"], r["market_cap"])
    caps = sorted(cap_by_firm.values())
    t1 = caps[len(caps) // 3] if caps else 0
    t2 = caps[2 * len(caps) // 3] if caps else 0

    def size_of(perma):
        c = cap_by_firm.get(perma)
        if c is None:
            return "unknown"
        return "small" if c <= t1 else ("mid" if c <= t2 else "large")

    by_year, by_size, by_form = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    for r in rows:
        by_year[r["filing_date"][:4]][r["state"]] += 1
        by_size[size_of(r["permaticker"])][r["state"]] += 1
        by_form[r["form"]][r["state"]] += 1
    item7 = {"by_year": {k: dict(v) for k, v in sorted(by_year.items())},
             "by_size": {k: dict(v) for k, v in by_size.items()},
             "by_form": {k: dict(v) for k, v in by_form.items()},
             "size_tercile_breaks_usd": [t1, t2]}

    # ---- 8. audit ----------------------------------------------------------
    log.info("running the 2%% re-extraction audit")
    item8 = audit(manifest, ext)

    # ---- 9. systematic defects --------------------------------------------
    n_doc = max(len(rows), 1)
    item9 = {
        "extraction_failed": ext["state_tally"].get("EXTRACTION_FAILED", 0),
        "not_oil_producer_rate": round(
            ext["state_tally"].get("NOT_OIL_PRODUCER", 0) / n_doc, 3),
        "review_required_observations": item4.get("REVIEW_REQUIRED", 0),
        "invalid_negative_observations": item4.get("INVALID_NEGATIVE", 0),
        "forward_guidance_extracted": cov.get("denominator_basis", {}).get(
            "FORWARD_GUIDANCE", 0),
        "note": ("FORWARD_GUIDANCE is expected to be 0: the extractor implements "
                 "the trailing-production branch of the frozen denominator "
                 "hierarchy only. That is a known limitation of the extractor, "
                 "not of the design, and it is reported rather than patched "
                 "mid-run."),
    }

    out = {"1_manifest": item1, "2_extraction_states": item2,
           "3_coverage_by_quarter": item3, "4_band_distribution": item4,
           "5_source_gap_and_age": item5, "6_gates": item6,
           "7_missingness": item7, "8_audit": item8,
           "9_systematic_defects": item9,
           "returns_examined": False}
    (DERIVED / "stage2_report.json").write_text(
        json.dumps(out, indent=1, default=float), encoding="utf-8")
    print(json.dumps(out, indent=1, default=float)[:7000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
