"""MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V3 -- draw and freeze DEV2 / SCORE2.

Two design changes over V2, both aimed at making the held-out number mean what
it claims to mean.

**Issuers are disjoint.** V2 split documents, and two issuers (Stone Energy and
Abraxas) landed on both sides across five filings. Filings from one issuer share
a template, so repairing the parser against a DEV filing partly repairs its
SCORE twin, and the held-out estimate is optimistic by however much that
matters. Here an issuer belongs wholly to DEV2 or wholly to SCORE2.

**The halves are matched.** V2 drew 72 documents and split them at random, so
the two halves were not balanced on anything. If the halves differ in
composition, a held-out drop cannot be told apart from overfitting. Here
issuers are allocated alternately within strata and documents are then drawn to
the same marginal targets on each side, and the resulting balance is reported.

Run once. The output file is the freeze: if it exists, this script refuses to
overwrite it.

**No filing is opened for its content here.** Selection uses byte-level document
features, filing metadata, and the v1 extractor's coarse state -- never a read
disclosure. No returns, prices-as-signal or market behaviour are used.
"""

from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DERIVED = ROOT / "data/derived"
FEATURES = DERIVED / "measurement_v3_features.json"
OUT = DERIVED / "measurement_v3_split.json"

SEED = 20260912
PER_SIDE = 50
MAX_PER_ISSUER = 3

#: Dimensions the two halves are balanced on. Year is collapsed to two bands:
#: the filing-generation toolchain changed steadily over the window (median
#: `style=` attributes per filing rose from ~5,000 in 2007 to ~18,000 in 2014,
#: measured over a 200-document sample), and 2011 is the midpoint of that
#: drift. Eight single-year strata would leave ~6 documents each per side,
#: which balances nothing.
DIMENSIONS = ("form", "era_band", "coarse_hedge", "html_complexity",
              "size_class")


def era_band(year: int) -> str:
    return "2007-2010" if year <= 2010 else "2011-2014"


def targets(rows: list[dict], n: int) -> dict[str, dict[str, int]]:
    """Corpus proportions, scaled to a sample of `n` and rounded up.

    Deliberately loose: these are ceilings that keep any one level from
    dominating, not exact quotas. Exact quotas on five dimensions at once are
    infeasible for 50 documents and would force arbitrary tie-breaks.
    """
    out: dict[str, dict[str, int]] = {}
    for d in DIMENSIONS:
        c = Counter(r[d] for r in rows)
        tot = sum(c.values())
        out[d] = {k: max(1, round(n * v / tot) + 2) for k, v in c.items()}
    return out


def draw(pool: list[dict], n: int, tgt: dict, rng: random.Random) -> list[dict]:
    """Fill to `n` documents without exceeding a dimension ceiling."""
    got: list[dict] = []
    used: dict[str, Counter] = {d: Counter() for d in DIMENSIONS}
    per_issuer: Counter = Counter()
    order = list(pool)
    rng.shuffle(order)

    for r in order:
        if len(got) >= n:
            break
        if per_issuer[r["permaticker"]] >= MAX_PER_ISSUER:
            continue
        if any(used[d][r[d]] + 1 > tgt[d].get(r[d], 0) for d in DIMENSIONS):
            continue
        got.append(r)
        per_issuer[r["permaticker"]] += 1
        for d in DIMENSIONS:
            used[d][r[d]] += 1

    # Top-up: same order, same per-issuer cap, ceilings relaxed. Reaching the
    # target size matters more than a ceiling that was advisory to begin with.
    if len(got) < n:
        have = {r["accession"] for r in got}
        for r in order:
            if len(got) >= n:
                break
            if r["accession"] in have:
                continue
            if per_issuer[r["permaticker"]] >= MAX_PER_ISSUER:
                continue
            got.append(r)
            per_issuer[r["permaticker"]] += 1
    return got


def marginals(rows: list[dict]) -> dict:
    return {d: dict(sorted(Counter(r[d] for r in rows).items()))
            for d in DIMENSIONS}


def main() -> int:
    if OUT.exists():
        print(f"{OUT.name} exists. The split is frozen; refusing to rewrite "
              f"it. Delete it deliberately if you truly mean to re-draw, and "
              f"record why.")
        return 1

    feat = json.loads(FEATURES.read_text(encoding="utf-8"))
    rows = feat["rows"]
    for r in rows:
        r["era_band"] = era_band(r["year"])

    # ---- issuer-level allocation, disjoint by construction ----------------
    by_issuer: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_issuer[r["permaticker"]].append(r)

    issuers = []
    for pt, docs in by_issuer.items():
        if len(docs) < 2:
            continue                      # cannot contribute a matched pair
        hedge = Counter(d["coarse_hedge"] for d in docs).most_common(1)[0][0]
        issuers.append({
            "permaticker": pt, "ticker": docs[0]["ticker"],
            "n_docs": len(docs), "size_class": docs[0]["size_class"],
            "dominant_hedge": hedge,
        })

    rng = random.Random(SEED)
    issuers.sort(key=lambda x: x["permaticker"])
    strata: dict[tuple, list] = defaultdict(list)
    for i in issuers:
        strata[(i["size_class"], i["dominant_hedge"])].append(i)

    dev_issuers, score_issuers = set(), set()
    for key in sorted(strata):
        grp = strata[key]
        rng.shuffle(grp)
        for k, i in enumerate(grp):
            (dev_issuers if k % 2 == 0 else score_issuers).add(i["permaticker"])

    dev_pool = [r for r in rows if r["permaticker"] in dev_issuers]
    score_pool = [r for r in rows if r["permaticker"] in score_issuers]

    tgt = targets(rows, PER_SIDE)
    dev = draw(dev_pool, PER_SIDE, tgt, random.Random(SEED + 1))
    score = draw(score_pool, PER_SIDE, tgt, random.Random(SEED + 2))

    assert not ({r["permaticker"] for r in dev}
                & {r["permaticker"] for r in score}), "issuer leak"
    assert not ({r["accession"] for r in dev}
                & {r["accession"] for r in score}), "document leak"

    def slim(r: dict) -> dict:
        return {k: r[k] for k in
                ("accession", "ticker", "permaticker", "cik", "form",
                 "filing_date", "report_date", "sha256", "path", "year",
                 "era_band", "size_class", "market_cap_median",
                 "html_complexity", "coarse_hedge", "n_tables", "bytes",
                 "v1_state")}

    out = {
        "project": "MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V3",
        "seed": SEED,
        "frozen": True,
        "frozen_before_any_filing_was_opened": True,
        "filings_opened_for_content": 0,
        "returns_used": False,
        "rule": (
            "Issuers are disjoint between DEV2 and SCORE2: filings from one "
            "issuer share a template, so a repair driven by a DEV filing would "
            "partly repair its SCORE twin. Issuers are allocated alternately "
            "within (size_class, dominant_hedge) strata after a seeded "
            "shuffle; documents are then drawn on each side to the same "
            "marginal ceilings, at most 3 per issuer."),
        "excluded": {
            "v2_gold_sample": feat["excluded_v2_gold_sample"],
            "why": ("the 36 V2 SCORE documents are spent as a measurement "
                    "instrument and the 36 V2 DEV documents were developed "
                    "against; neither can estimate accuracy again"),
            "single_document_issuers": sum(
                1 for d in by_issuer.values() if len(d) < 2),
        },
        "eligible_documents": len(rows),
        "eligible_issuers_with_2plus_docs": len(issuers),
        "dev2_issuers": len(dev_issuers),
        "score2_issuers": len(score_issuers),
        "n_dev2": len(dev), "n_score2": len(score),
        "dev2_distinct_issuers": len({r["permaticker"] for r in dev}),
        "score2_distinct_issuers": len({r["permaticker"] for r in score}),
        "balance": {"dev2": marginals(dev), "score2": marginals(score),
                    "corpus_proportions": {
                        d: dict(sorted(Counter(r[d] for r in rows).items()))
                        for d in DIMENSIONS}},
        "dev2": [slim(r) for r in dev],
        "score2": [slim(r) for r in score],
    }
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")

    print(json.dumps({k: v for k, v in out.items()
                      if k not in ("dev2", "score2", "balance")}, indent=1))
    print("\nbalance (dev2 / score2):")
    for d in DIMENSIONS:
        a, b = out["balance"]["dev2"][d], out["balance"]["score2"][d]
        keys = sorted(set(a) | set(b))
        print(f"  {d}")
        for k in keys:
            print(f"    {k:<24s} {a.get(k,0):>3d} / {b.get(k,0):<3d}")
    print(f"\nfrozen -> {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
