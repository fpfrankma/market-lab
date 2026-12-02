"""Verify the recorded Item-2.02 spot-check sample against SEC EDGAR.

The sample in `data/derived/orf_event_spotcheck_sample.json` was selected
mechanically and written to disk before this script was run. This script only
checks it.

For each (ticker, event date) it asks EDGAR: does this issuer have an 8-K
whose filing date matches, and does that 8-K carry item 2.02? The `items` field
on EDGAR's submissions feed is the SEC's own item labelling.

A one-business-day tolerance is allowed and reported separately: an issuer that
releases after the close on day D routinely files the 8-K on D+1.
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.config import Config                       # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data/derived/orf_event_spotcheck_sample.json"
OUT = ROOT / "data/derived/orf_event_spotcheck_result.json"
TICKERS = ROOT / "data/vendor/sharadar/tickers.csv"

CIK_RE = re.compile(r"CIK=(\d{1,10})")


def cik_map() -> dict[str, list[str]]:
    """ticker -> CIKs, read out of the security master's secfilings URL."""
    import csv
    out: dict[str, list[str]] = {}
    with TICKERS.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            m = CIK_RE.search(row.get("secfilings") or "")
            if not m:
                continue
            out.setdefault(row["ticker"], [])
            c = m.group(1).zfill(10)
            if c not in out[row["ticker"]]:
                out[row["ticker"]].append(c)
    return out


class Sec:
    def __init__(self, user_agent: str, rps: float = 5.0):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": user_agent,
            "Accept-Encoding": "gzip, deflate",
        })
        self.gap = 1.0 / rps
        self.last = 0.0

    def get_json(self, url: str):
        wait = self.gap - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        r = self.s.get(url, timeout=45)
        self.last = time.monotonic()
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()


def filings_for(sec: Sec, cik: str, want: date) -> list[tuple[str, str, str]]:
    """All (filingDate, form, items) rows for this CIK covering `want`."""
    base = sec.get_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
    if base is None:
        return []
    blocks = [base["filings"]["recent"]]
    target = want.isoformat()
    shards = base["filings"].get("files", [])
    for f in shards:
        lo, hi = f.get("filingFrom"), f.get("filingTo")
        # Fetch the shard covering the date; if the manifest does not say,
        # fetch it anyway rather than silently missing an older filing.
        if lo is None or hi is None or lo <= target <= hi:
            extra = sec.get_json(f"https://data.sec.gov/submissions/{f['name']}")
            if extra:
                blocks.append(extra)
    rows = []
    for b in blocks:
        items = b.get("items") or [""] * len(b["filingDate"])
        for d, form, it in zip(b["filingDate"], b["form"], items):
            rows.append((d, form, it or ""))
    return rows


def main() -> int:
    cfg = Config.load(ROOT / ".env")
    # SEC requires a declared contact; this raises if MARKETLAB_CONTACT is unset.
    ua = cfg.sec_user_agent()
    print(f"user-agent: {ua}")
    sec = Sec(ua)
    ciks = cik_map()
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))

    results = []
    for row in sample["sample"]:
        t, d = row["ticker"], row["sharadar_event_date"]
        want = date(*(int(x) for x in d.split("-")))
        found = {"ticker": t, "sharadar_event_date": d, "bucket": row["bucket"],
                 "cik": None, "verdict": "NO_CIK", "detail": ""}
        for cik in ciks.get(t, []):
            try:
                rows = filings_for(sec, cik, want)
            except Exception as exc:                        # noqa: BLE001
                found.update(cik=cik, verdict="ERROR", detail=f"{type(exc).__name__}: {exc}")
                continue
            if not rows:
                found.update(cik=cik, verdict="NO_FILINGS")
                continue
            eightk = {fd: it for fd, form, it in rows if form.startswith("8-K")}
            exact = eightk.get(d)
            nxt = eightk.get((want + timedelta(days=1)).isoformat())
            nxt2 = eightk.get((want + timedelta(days=3)).isoformat())  # Fri -> Mon
            found["cik"] = cik
            if exact is not None and "2.02" in exact:
                found.update(verdict="MATCH_SAME_DAY", detail=exact)
            elif nxt is not None and "2.02" in nxt:
                found.update(verdict="MATCH_NEXT_DAY", detail=nxt)
            elif nxt2 is not None and "2.02" in nxt2:
                found.update(verdict="MATCH_NEXT_BUSINESS_DAY", detail=nxt2)
            elif exact is not None:
                found.update(verdict="8K_NO_202", detail=exact)
            else:
                near = sorted(fd for fd in eightk
                              if abs((date(*(int(x) for x in fd.split("-"))) - want).days) <= 7)
                found.update(verdict="NO_8K_ON_DATE", detail=",".join(near))
            break
        results.append(found)
        print(f"  {t:<7} {d}  {found['verdict']:<24} {found['detail'][:40]}")

    tally: dict[str, int] = {}
    for r in results:
        tally[r["verdict"]] = tally.get(r["verdict"], 0) + 1
    OUT.write_text(json.dumps({"sample_file": SAMPLE.name, "results": results,
                               "tally": tally}, indent=2), encoding="utf-8")
    print("\ntally:", tally)
    print("written ->", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
