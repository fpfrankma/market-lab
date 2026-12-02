"""Stage 2 feasibility: how standardised are oil & gas hedge disclosures?

Mechanically selected sample of upstream (SIC 1311) filings, stratified by size
and spread across years, both 10-K and 10-Q. **The sample is written to disk
before any filing is fetched**, so "firms with nice tables" cannot be selected.

This is a feasibility survey. It counts which disclosure elements are present in
each filing. It extracts no dataset, reads no returns, and touches nothing after
2014-12-31.
"""

from __future__ import annotations

import csv
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.config import Config                                # noqa: E402
from marketlab.features.industry import load_definitions          # noqa: E402
from marketlab.studies.monthly import load_ticker_spans           # noqa: E402
from marketlab.studies.pit_industry import load_sic_history       # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"
SEED = 20260911
AS_OF = 20100630            # the date the universe and size strata are taken at
YEARS = (2008, 2011, 2014)  # mechanically fixed, spread across the window
PER_STRATUM = 4
CIK_RE = re.compile(r"CIK=(\d{1,10})")
UPSTREAM_SIC = 1311         # Crude Petroleum and Natural Gas

# Disclosure elements, each a named regex over the filing text. Deliberately
# generous: the question is whether the CONCEPT appears at all, not whether it
# appears in a parseable table.
ELEMENTS = {
    "mentions_hedging": r"\b(hedg\w+|derivative instrument)",
    "swap": r"\bswap\b",
    "collar": r"\bcollar",
    "put_or_floor": r"\b(put option|floor price|purchased put)",
    "three_way": r"\bthree[- ]way",
    "basis_hedge": r"\bbasis (swap|differential|hedg)",
    "volume_bbl": r"\b(MBbls?|MMBbls?|Bbls?)\b",
    "volume_mmbtu": r"\b(MMBtu|Bcf|MMcf|Mcf)\b",
    "volume_per_day": r"\b(Bbls?|barrels)\s*(per day|/d\b|per Day)",
    "weighted_average_price": r"weighted[- ]average\s+(price|NYMEX|strike|floor|ceiling)",
    "strike_or_ceiling": r"\b(strike price|ceiling price|floor price)",
    "maturity_years": r"(20\d\d)\s*[\|\t]",
    "expected_production": r"(estimated|anticipated|forecast\w*|expected)\s+(future\s+)?"
                           r"(oil|gas|natural gas|equivalent)?\s*production",
    "percent_hedged": r"(percent|%)\s+of\s+(our\s+)?(estimated|anticipated|expected|"
                      r"forecast\w*)?\s*(oil|gas|natural gas)?\s*production",
    "item_7a": r"Item\s*7A",
    "asc_815": r"(ASC\s*815|SFAS\s*(No\.?\s*)?133|Topic\s*815)",
    "realized_price": r"(average (realized|sales) price|realized price)",
    "lifting_cost": r"(lease operating expense|lifting cost|production cost per)",
    "reserves_table": r"(proved (developed )?reserves)",
}
COMPILED = {k: re.compile(v, re.I) for k, v in ELEMENTS.items()}
TAG = re.compile(r"<[^>]+>")
WS = re.compile(r"[ \t\xa0]+")


class Sec:
    def __init__(self, rps: float = 5.0):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": Config.load(ROOT / ".env").sec_user_agent(),
                               "Accept-Encoding": "gzip, deflate"})
        self.gap, self.last = 1.0 / rps, 0.0

    def _wait(self):
        w = self.gap - (time.monotonic() - self.last)
        if w > 0:
            time.sleep(w)
        self.last = time.monotonic()

    def json(self, url):
        self._wait()
        r = self.s.get(url, timeout=60)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def text(self, url, limit=12_000_000):
        self._wait()
        r = self.s.get(url, timeout=120)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.content[:limit].decode("utf-8", "replace")


def upstream_universe() -> dict[str, int]:
    """permaticker -> SIC at AS_OF, restricted to upstream producers."""
    spans, sic_now, exch, cat = load_ticker_spans(VENDOR / "tickers.csv")
    hist = load_sic_history(VENDOR / "actions.csv", sic_now, spans=spans)
    keep = {}
    for p in exch:
        s = hist.sic_at(p, AS_OF)
        if s == UPSTREAM_SIC:
            keep[p] = s
    return keep, spans


def marketcaps(perms: set[str], spans) -> dict[str, float]:
    """Market cap on the last available day at or before AS_OF."""
    out: dict[str, tuple[int, float]] = {}
    lo = AS_OF - 200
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
            if not (lo <= ymd <= AS_OF):
                continue
            perma = spans.resolve(p[0], ymd)
            if perma not in perms:
                continue
            if perma not in out or ymd > out[perma][0]:
                out[perma] = (ymd, float(p[6]) * 1e6)
    return {k: v[1] for k, v in out.items()}


def cik_and_ticker(perms: set[str]) -> tuple[dict[str, str], dict[str, str]]:
    cik, tick = {}, {}
    with (VENDOR / "tickers.csv").open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            p = row["permaticker"]
            if p not in perms:
                continue
            m = CIK_RE.search(row.get("secfilings") or "")
            if m and p not in cik:
                cik[p] = m.group(1).zfill(10)
            tick.setdefault(p, row["ticker"])
    return cik, tick


def select() -> dict:
    perms, spans = upstream_universe()
    caps = marketcaps(set(perms), spans)
    cik, tick = cik_and_ticker(set(perms))
    pool = sorted((p for p in perms if p in caps and p in cik),
                  key=lambda p: -caps[p])
    n = len(pool)
    large, small = pool[:n // 3], pool[-(n // 3):]

    rng = random.Random(SEED)
    rng.shuffle(large)
    rng.shuffle(small)
    sample = []
    for label, group in (("large", large), ("small", small)):
        for p in group[:PER_STRATUM]:
            sample.append({"stratum": label, "permaticker": p,
                           "ticker": tick[p], "cik": cik[p],
                           "marketcap_usd": round(caps[p])})
    return {"seed": SEED, "as_of": AS_OF, "universe_sic": UPSTREAM_SIC,
            "universe_size": n, "years": list(YEARS),
            "forms": ["10-K", "10-Q"], "per_stratum": PER_STRATUM,
            "recorded_before_any_filing_was_fetched": True,
            "sample": sample}


def filings_for(sec: Sec, cik: str) -> list[dict]:
    base = sec.json(f"https://data.sec.gov/submissions/CIK{cik}.json")
    if base is None:
        return []
    blocks = [base["filings"]["recent"]]
    for f in base["filings"].get("files", []):
        a, b = f.get("filingFrom"), f.get("filingTo")
        if a is None or b is None or not (b < "2008-01-01" or a > "2014-12-31"):
            extra = sec.json(f"https://data.sec.gov/submissions/{f['name']}")
            if extra:
                blocks.append(extra)
    rows = []
    for bl in blocks:
        n = len(bl["filingDate"])
        acc = bl.get("accessionNumber") or [""] * n
        doc = bl.get("primaryDocument") or [""] * n
        rep = bl.get("reportDate") or [""] * n
        adt = bl.get("acceptanceDateTime") or [""] * n
        for i in range(n):
            if bl["form"][i] in ("10-K", "10-Q") and \
                    "2008-01-01" <= bl["filingDate"][i] <= "2014-12-31":
                rows.append({"form": bl["form"][i], "filingDate": bl["filingDate"][i],
                             "reportDate": rep[i], "accession": acc[i],
                             "primaryDocument": doc[i],
                             "acceptanceDateTime": adt[i]})
    return rows


def scan(text: str) -> dict:
    body = WS.sub(" ", TAG.sub(" ", text))
    return {k: bool(rx.search(body)) for k, rx in COMPILED.items()}


def main() -> int:
    spec = select()
    spath = DERIVED / "stage2_survey_sample.json"
    spath.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    print(f"upstream universe at {AS_OF}: {spec['universe_size']} securities; "
          f"sample {len(spec['sample'])} firms recorded -> {spath.name}\n")

    sec = Sec()
    results, tally = [], Counter()
    per_form = defaultdict(Counter)
    n_docs = Counter()
    for row in spec["sample"]:
        try:
            fl = filings_for(sec, row["cik"])
        except Exception as exc:                                # noqa: BLE001
            results.append(dict(row, error=str(type(exc).__name__)))
            continue
        chosen = []
        for form in ("10-K", "10-Q"):
            for yr in YEARS:
                c = [f for f in fl if f["form"] == form
                     and f["filingDate"][:4] == str(yr)]
                if c:
                    chosen.append(sorted(c, key=lambda f: f["filingDate"])[0])
        for f in chosen:
            acc = f["accession"].replace("-", "")
            url = (f"https://www.sec.gov/Archives/edgar/data/{int(row['cik'])}/"
                   f"{acc}/{f['primaryDocument']}")
            try:
                body = sec.text(url)
            except Exception as exc:                            # noqa: BLE001
                results.append(dict(row, **f, error=str(type(exc).__name__)))
                continue
            if not body:
                results.append(dict(row, **f, error="404"))
                continue
            hits = scan(body)
            n_docs[f["form"]] += 1
            n_docs["all"] += 1
            for k, v in hits.items():
                if v:
                    tally[k] += 1
                    per_form[f["form"]][k] += 1
            results.append(dict(row, **f, bytes=len(body), hits=hits))
            print(f"  {row['ticker']:<7} {row['stratum']:<5} {f['form']:<5} "
                  f"{f['filingDate']}  acc={f['acceptanceDateTime'][:19]}  "
                  f"vol_bbl={hits['volume_bbl']} wavg={hits['weighted_average_price']} "
                  f"collar={hits['collar']} pct_hedged={hits['percent_hedged']}")

    out = {"sample_file": spath.name, "documents_scanned": dict(n_docs),
           "presence_rate_all": {k: round(v / max(n_docs["all"], 1), 3)
                                 for k, v in sorted(tally.items())},
           "presence_rate_10K": {k: round(v / max(n_docs["10-K"], 1), 3)
                                 for k, v in sorted(per_form["10-K"].items())},
           "presence_rate_10Q": {k: round(v / max(n_docs["10-Q"], 1), 3)
                                 for k, v in sorted(per_form["10-Q"].items())},
           "results": results}
    (DERIVED / "stage2_hedge_survey.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8")
    print("\ndocuments:", dict(n_docs))
    print("presence rates (all):", json.dumps(out["presence_rate_all"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
