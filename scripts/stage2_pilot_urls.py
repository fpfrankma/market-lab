"""Resolve the pilot sample to filing URLs via data.sec.gov (which serves us).

Only the submissions API is used here; the document archive is fetched
separately. Records accession, acceptance timestamp and primary document for
every selected filing, which is also the manifest schema the bulk extractor will
use.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from marketlab.config import Config                                # noqa: E402

DERIVED = ROOT / "data/derived"
ERA_YEAR = {"early": "2008", "middle": "2011", "late": "2014"}


class Sec:
    def __init__(self, rps: float = 4.0):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": Config.load(ROOT / ".env").sec_user_agent(),
                               "Accept-Encoding": "gzip, deflate"})
        self.gap, self.last = 1.0 / rps, 0.0

    def json(self, url):
        w = self.gap - (time.monotonic() - self.last)
        if w > 0:
            time.sleep(w)
        r = self.s.get(url, timeout=60)
        self.last = time.monotonic()
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()


def annual_and_quarterly(sec: Sec, cik: str, year: str) -> list[dict]:
    base = sec.json(f"https://data.sec.gov/submissions/CIK{cik}.json")
    if base is None:
        return []
    blocks = [base["filings"]["recent"]]
    for f in base["filings"].get("files", []):
        a, b = f.get("filingFrom"), f.get("filingTo")
        if a is None or b is None or not (b < f"{year}-01-01" or a > f"{year}-12-31"):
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
            if bl["filingDate"][i][:4] != year:
                continue
            rows.append({"form": bl["form"][i], "filing_date": bl["filingDate"][i],
                         "report_date": rep[i], "accession": acc[i],
                         "primary_document": doc[i],
                         "acceptance": adt[i]})
    return rows


def main() -> int:
    spec = json.loads((DERIVED / "stage2_pilot_sample.json").read_text(encoding="utf-8"))
    sec = Sec()
    out, forms_seen = [], {}
    for f in spec["firms"]:
        yr = ERA_YEAR[f["era"]]
        try:
            rows = annual_and_quarterly(sec, f["cik"], yr)
        except Exception as exc:                                # noqa: BLE001
            out.append(dict(f, error=type(exc).__name__))
            continue
        forms_seen[f["ticker"]] = sorted({r["form"] for r in rows})
        picked = []
        for want in ("10-K", "10-Q"):
            c = sorted((r for r in rows if r["form"] == want),
                       key=lambda r: r["filing_date"])
            if c:
                picked.append(c[0])
        if not picked:                       # foreign issuers, shells, etc.
            out.append(dict(f, year=yr, error="no 10-K or 10-Q that year",
                            forms_available=forms_seen[f["ticker"]][:8]))
            continue
        for r in picked:
            acc = r["accession"].replace("-", "")
            out.append(dict(f, year=yr, **r,
                            url=(f"https://www.sec.gov/Archives/edgar/data/"
                                 f"{int(f['cik'])}/{acc}/{r['primary_document']}")))

    p = DERIVED / "stage2_pilot_docs.json"
    p.write_text(json.dumps({"documents": out, "forms_seen": forms_seen},
                            indent=2), encoding="utf-8")
    ok = [d for d in out if "url" in d]
    print(f"documents resolved: {len(ok)} of {len(spec['firms'])} firms")
    for d in out:
        if "url" not in d:
            print(f"  MISSING {d['ticker']:<8} {d.get('error')} "
                  f"{d.get('forms_available', '')}")
    print(f"written -> {p.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
