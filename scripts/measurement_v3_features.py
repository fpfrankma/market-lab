"""MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V3 -- stratification features.

Computes the variables the DEV2/SCORE2 split is stratified on. **Nothing here
reads a filing for its content.** Every document feature is a byte-level count
over the stored file -- size, how many `<table` markers it contains, whether it
carries inline-XBRL markup, how dense its colspan/rowspan attributes are. The
boundary that matters is that no oil quantity is extracted, no table is
interpreted, and no human or model reads a disclosure, before the split is
frozen.

Issuer size is a stratification variable only. It never enters an economic
calculation, so a stable per-issuer median market capitalisation over the
corpus window is used rather than a point-in-time figure.

No returns, prices-as-signal, or market behaviour are used for anything.
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DERIVED = ROOT / "data/derived"
EDGAR = ROOT / "data/vendor/edgar"
SHARADAR = ROOT / "data/vendor/sharadar"
OUT = DERIVED / "measurement_v3_features.json"

#: Inline XBRL markers. Their presence is the cleanest available split between
#: the older hand-built HTML and the machine-generated filings that broke V2's
#: header detection with blank spacer rows.
IXBRL = (b"<ix:", b"xbrli:", b"contextRef")


def doc_features(path: Path) -> dict:
    try:
        b = path.read_bytes()
    except OSError:
        return {"bytes": 0, "n_tables": 0, "inline_xbrl": False,
                "colspan": 0, "rowspan": 0, "cp1252_dashes": 0,
                "readable": False}
    low = b.lower()
    return {
        "bytes": len(b),
        "n_tables": low.count(b"<table"),
        "inline_xbrl": any(m.lower() in low for m in IXBRL),
        "colspan": low.count(b"colspan"),
        "rowspan": low.count(b"rowspan"),
        # cp1252 en/em dashes -- the character class that hid month ranges
        # from V2 until it was taught to accept them.
        "cp1252_dashes": b.count(b"\x96") + b.count(b"\x97"),
        "readable": True,
    }


def issuer_size(tickers: set[str], lo: str, hi: str) -> dict[str, float]:
    """Median market cap per ticker over the corpus window.

    One streaming pass over a 2.5 GB file. A stratification variable, never an
    input to anything economic.
    """
    vals: dict[str, list[float]] = defaultdict(list)
    p = SHARADAR / "daily.csv"
    with p.open("r", encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh)
        head = next(rd)
        i_t, i_d = head.index("ticker"), head.index("date")
        i_m = head.index("marketcap")
        for row in rd:
            if row[i_t] not in tickers:
                continue
            if not (lo <= row[i_d] <= hi):
                continue
            try:
                v = float(row[i_m])
            except (ValueError, IndexError):
                continue
            if v > 0:
                vals[row[i_t]].append(v)
    return {t: statistics.median(v) for t, v in vals.items() if v}


def main() -> int:
    man = [json.loads(l) for l in
           (EDGAR / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
           if l.strip()]
    ext = {r["accession"]: r for r in
           json.loads((DERIVED / "stage2_extraction.json")
                      .read_text(encoding="utf-8"))["rows"]}

    # Everything the V2 gold sample touched is excluded. The 36 SCORE
    # documents are spent as a measurement instrument; the 36 DEV documents
    # were developed against and are equally unusable for scoring.
    gold = json.loads((DERIVED / "measurement_v2_gold_sample.json")
                      .read_text(encoding="utf-8"))
    burned = {d["accession"] for d in gold["documents"]}

    rows = []
    for m in man:
        acc = m["accession"]
        if acc in burned:
            continue
        f = doc_features(ROOT / m["path"])
        e = ext.get(acc, {})
        rows.append({
            "accession": acc, "ticker": m["ticker"],
            "permaticker": m["permaticker"], "cik": m["cik"],
            "form": m["form"], "filing_date": m["filing_date"],
            "report_date": m["report_date"], "sha256": m["sha256"],
            "path": m["path"],
            "year": int(m["filing_date"][:4]),
            **f,
            "v1_state": e.get("state"),
            "v1_oil_hedge_tables": e.get("oil_hedge_tables"),
            "v1_mentions_hedging": e.get("mentions_hedging"),
            "v1_explicit_no_hedge": e.get("explicit_no_hedge"),
        })

    lo = min(r["report_date"] for r in rows)
    hi = max(r["filing_date"] for r in rows)
    size = issuer_size({r["ticker"] for r in rows}, lo, hi)
    med = statistics.median(size.values()) if size else 0.0
    for r in rows:
        mc = size.get(r["ticker"])
        r["market_cap_median"] = mc
        r["size_class"] = ("unknown" if mc is None
                           else ("large" if mc >= med else "small"))

    # complexity: median split on tables, plus span density
    tabs = sorted(r["n_tables"] for r in rows)
    t_med = tabs[len(tabs) // 2]
    for r in rows:
        spans = r["colspan"] + r["rowspan"]
        r["html_complexity"] = (
            "complex" if (r["n_tables"] > t_med and spans > 500) else
            "simple" if (r["n_tables"] <= t_med and spans <= 500) else "medium")
        r["format"] = "inline_xbrl" if r["inline_xbrl"] else "legacy_html"
        st = r["v1_state"]
        r["coarse_hedge"] = (
            "quantified" if st == "QUANTIFIED_HEDGE" else
            "explicit_none" if st == "EXPLICITLY_UNHEDGED" else
            "mentioned_unquantified" if st == "HEDGE_MENTIONED_UNQUANTIFIABLE"
            else "none_or_other")

    out = {
        "project": "MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V3",
        "purpose": "stratification features for the DEV2/SCORE2 split",
        "filings_read_for_content": 0,
        "note": ("byte-level features only; no table interpreted, no quantity "
                 "extracted, no disclosure read"),
        "returns_used": False,
        "corpus_documents": len(man),
        "excluded_v2_gold_sample": len(burned),
        "eligible": len(rows),
        "distinct_issuers": len({r["permaticker"] for r in rows}),
        "market_cap_matched": sum(1 for r in rows if r["market_cap_median"]),
        "median_issuer_market_cap": med,
        "table_count_median": t_med,
        "tally": {
            "year": dict(sorted(Counter(r["year"] for r in rows).items())),
            "form": dict(Counter(r["form"] for r in rows)),
            "format": dict(Counter(r["format"] for r in rows)),
            "size_class": dict(Counter(r["size_class"] for r in rows)),
            "html_complexity": dict(Counter(r["html_complexity"] for r in rows)),
            "coarse_hedge": dict(Counter(r["coarse_hedge"] for r in rows)),
        },
        "rows": rows,
    }
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    print(f"\n-> {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
