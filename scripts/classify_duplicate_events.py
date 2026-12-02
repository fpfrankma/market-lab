"""Classify multiple Item 2.02 events inside one fiscal period's window.

9.18% of matched fiscal quarters have more than one Item 2.02 event between
the period end and the periodic filing date. Before freezing a rule we need to
know what those extra events are.

Classification uses objective EDGAR metadata only -- the 8-K `items` list, the
filing's own `reportDate`, and the position of the event in the window. **No
market reaction is examined**, and no return of any kind is computed.

Sample selected mechanically and written to disk before any lookup.
"""

from __future__ import annotations

import collections
import csv
import json
import random
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.config import Config                                # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"
SEED = 20260910
N_CASES = 30
CIK_RE = re.compile(r"CIK=(\d{1,10})")


def maps() -> tuple[dict[str, str], dict[str, str]]:
    """permaticker -> cik, and permaticker -> a representative ticker."""
    cik, tick = {}, {}
    with (VENDOR / "tickers.csv").open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            p = row["permaticker"]
            m = CIK_RE.search(row.get("secfilings") or "")
            if m and p not in cik:
                cik[p] = m.group(1).zfill(10)
            tick.setdefault(p, row["ticker"])
    return cik, tick


class Sec:
    def __init__(self, rps: float = 5.0):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": Config.load(ROOT / ".env").sec_user_agent(),
                               "Accept-Encoding": "gzip, deflate"})
        self.gap, self.last = 1.0 / rps, 0.0

    def get(self, url):
        w = self.gap - (time.monotonic() - self.last)
        if w > 0:
            time.sleep(w)
        r = self.s.get(url, timeout=45)
        self.last = time.monotonic()
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()


def eightks(sec: Sec, cik: str, lo: str, hi: str) -> dict[str, dict]:
    """filingDate -> {items, reportDate} for 8-Ks in [lo, hi]."""
    base = sec.get(f"https://data.sec.gov/submissions/CIK{cik}.json")
    if base is None:
        return {}
    blocks = [base["filings"]["recent"]]
    for f in base["filings"].get("files", []):
        a, b = f.get("filingFrom"), f.get("filingTo")
        if a is None or b is None or not (b < lo or a > hi):
            extra = sec.get(f"https://data.sec.gov/submissions/{f['name']}")
            if extra:
                blocks.append(extra)
    out: dict[str, dict] = {}
    for b in blocks:
        n = len(b["filingDate"])
        items = b.get("items") or [""] * n
        rep = b.get("reportDate") or [""] * n
        for fd, form, it, rd in zip(b["filingDate"], b["form"], items, rep):
            if form.startswith("8-K") and lo <= fd <= hi:
                out[fd] = {"items": it or "", "reportDate": rd or "", "form": form}
    return out


def label(items: str, rank: int) -> str:
    """Objective label from the 8-K item set and position in the window."""
    s = set(i.strip() for i in items.split(",") if i.strip())
    if not s:
        return "no_items_metadata"
    if "4.02" in s:
        return "non_reliance_restatement"
    if "2.02" not in s:
        return "not_an_item_202"
    extras = s - {"2.02", "9.01"}
    if not extras:
        return "earnings_release_clean" if rank == 0 else "second_clean_202"
    if extras <= {"7.01"}:
        return "earnings_release_with_regfd"
    if extras & {"2.05", "2.06"}:
        return "results_with_charges"
    if extras & {"1.01", "1.02", "2.01", "2.03", "2.04", "3.02", "3.03"}:
        return "results_bundled_with_transaction"
    if extras & {"5.02", "5.03", "5.07"}:
        return "results_bundled_with_governance"
    if extras & {"8.01"}:
        return "results_with_other_events"
    return "results_with_other_items"


def fmt(v: int) -> str:
    return f"{v // 10000:04d}-{(v // 100) % 100:02d}-{v % 100:02d}"


def main() -> int:
    cases = json.loads((DERIVED / "orf_v2_multi_candidate.json").read_text(encoding="utf-8"))
    cik, tick = maps()
    rng = random.Random(SEED)
    pool = sorted(cases, key=lambda c: (c["permaticker"], c["reportperiod"]))
    rng.shuffle(pool)

    sample, seen = [], set()
    for c in pool:
        if c["permaticker"] in seen or c["permaticker"] not in cik:
            continue
        seen.add(c["permaticker"])
        sample.append(c)
        if len(sample) == N_CASES:
            break

    spath = DERIVED / "orf_v2_duplicate_sample.json"
    spath.write_text(json.dumps(
        {"seed": SEED, "pool_size": len(cases), "n_cases": len(sample),
         "selection": "seeded shuffle of the sorted multi-candidate pool, "
                      "first N with a distinct issuer and a known CIK",
         "recorded_before_any_external_lookup": True, "sample": sample},
        indent=2), encoding="utf-8")
    print(f"pool {len(cases)} multi-candidate periods; sample {len(sample)} "
          f"recorded -> {spath.name}\n")

    sec, results = Sec(), []
    tally = collections.Counter()
    by_rank = collections.Counter()
    for c in sample:
        p = c["permaticker"]
        lo, hi = fmt(c["reportperiod"]), fmt(c["filing_date"])
        try:
            found = eightks(sec, cik[p], lo, hi)
        except Exception as exc:                              # noqa: BLE001
            results.append(dict(c, error=f"{type(exc).__name__}"))
            continue
        rows = []
        for rank, e in enumerate(c["events"]):
            d = fmt(e)
            meta = found.get(d, {})
            lab = label(meta.get("items", ""), rank)
            rows.append({"date": d, "rank": rank, "items": meta.get("items", ""),
                         "reportDate": meta.get("reportDate", ""), "label": lab})
            tally[lab] += 1
            by_rank[(rank == 0, lab)] += 1
        results.append({"ticker": tick.get(p, p), "permaticker": p,
                        "fiscalperiod": c["fiscalperiod"],
                        "reportperiod": lo, "filing_date": hi, "events": rows})
        print(f"  {tick.get(p, p):<7} {c['fiscalperiod']:<8} period_end={lo} "
              f"filed={hi}")
        for r in rows:
            print(f"      #{r['rank']} {r['date']}  items=[{r['items']:<28}] "
                  f"rep={r['reportDate']}  {r['label']}")

    out = {"sample_file": spath.name, "tally": dict(tally),
           "first_vs_later": {f"{'first' if k[0] else 'later'}::{k[1]}": v
                              for k, v in sorted(by_rank.items())},
           "results": results}
    (DERIVED / "orf_v2_duplicate_classification.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8")
    print("\ntally:", json.dumps(out["tally"], indent=1))
    print("first vs later:", json.dumps(out["first_vs_later"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
