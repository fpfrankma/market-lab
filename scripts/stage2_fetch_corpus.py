"""Stage 2 corpus fetch: upstream 10-K and 10-Q filings, 2007-2014.

Coverage work only. No return of any kind is computed, and nothing dated after
2014-12-31 is requested.

Policy, as pre-registered in docs/STAGE2_DESIGN.md §10:
  * declared User-Agent carrying the project name and the administrative contact
    from MARKETLAB_CONTACT -- never a personal address;
  * 4 requests/second, one connection, well under the SEC's 10/s ceiling;
  * exponential backoff with jitter, abort after 5 consecutive failures;
  * immutable content-addressed cache -- a stored filing is never re-fetched;
  * a manifest row per document carrying the accession, URL, acceptance
    timestamp and SHA-256.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import random
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.config import Config                              # noqa: E402
from marketlab.studies.monthly import load_ticker_spans          # noqa: E402
from marketlab.studies.pit_industry import load_sic_history      # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("corpus")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
EDGAR = ROOT / "data/vendor/edgar"
DERIVED = ROOT / "data/derived"
MANIFEST = EDGAR / "manifest.jsonl"

UPSTREAM_SIC = 1311
START, END = "2007-01-01", "2014-12-31"
RPS = 4.0
MAX_CONSECUTIVE_FAILURES = 5
COMMON_CATEGORIES = {
    "Domestic Common Stock", "Domestic Common Stock Primary Class",
    "Domestic Common Stock Secondary Class", "Canadian Common Stock",
    "Canadian Common Stock Primary Class", "Canadian Common Stock Secondary Class",
}
MAJOR_EXCHANGES = {"NYSE", "NASDAQ", "NYSEMKT"}
CIK_RE = re.compile(r"CIK=(\d{1,10})")


class Sec:
    def __init__(self, user_agent: str, rps: float = RPS):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": user_agent,
            "Accept-Encoding": "gzip, deflate",
        })
        self.gap, self.last = 1.0 / rps, 0.0
        self.fails = 0
        self.calls = 0

    def _throttle(self):
        w = self.gap - (time.monotonic() - self.last)
        if w > 0:
            time.sleep(w)
        self.last = time.monotonic()

    def get(self, url: str, *, binary: bool = False):
        for attempt in range(5):
            self._throttle()
            try:
                r = self.s.get(url, timeout=90)
                self.calls += 1
            except Exception as exc:                              # noqa: BLE001
                log.warning("network %s on %s", type(exc).__name__, url[-60:])
                time.sleep((2 ** attempt) + random.random())
                continue
            if r.status_code == 404:
                self.fails = 0
                return None
            if r.status_code == 200:
                self.fails = 0
                return r.content if binary else r.json()
            log.warning("HTTP %s on %s (attempt %d)", r.status_code, url[-60:],
                        attempt + 1)
            time.sleep((2 ** attempt) + random.random())
        self.fails += 1
        if self.fails >= MAX_CONSECUTIVE_FAILURES:
            raise SystemExit(f"aborting: {self.fails} consecutive failures at {url}")
        return None


def universe() -> dict[str, dict]:
    """Securities that are SIC 1311 at any quarter end 2007-2014."""
    spans, sic_now, exch, cat = load_ticker_spans(VENDOR / "tickers.csv")
    hist = load_sic_history(VENDOR / "actions.csv", sic_now, spans=spans)
    allowed = {p for p in exch
               if cat.get(p, "") in COMMON_CATEGORIES
               and exch.get(p, "") in MAJOR_EXCHANGES}
    days = [y * 10000 + m * 100 + 28
            for y in range(2007, 2015) for m in (3, 6, 9, 12)]
    keep = {p for p in allowed if any(hist.sic_at(p, d) == UPSTREAM_SIC
                                      for d in days)}
    meta: dict[str, dict] = {}
    with (VENDOR / "tickers.csv").open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            p = row["permaticker"]
            if p not in keep or p in meta:
                continue
            m = CIK_RE.search(row.get("secfilings") or "")
            meta[p] = {"ticker": row["ticker"], "name": row["name"],
                       "cik": m.group(1).zfill(10) if m else None,
                       "exchange": exch.get(p, "")}
    log.info("upstream universe 2007-2014: %d securities, %d with a CIK",
             len(meta), sum(1 for v in meta.values() if v["cik"]))
    return meta


def filings(sec: Sec, cik: str) -> list[dict]:
    base = sec.get(f"https://data.sec.gov/submissions/CIK{cik}.json")
    if base is None:
        return []
    blocks = [base["filings"]["recent"]]
    for f in base["filings"].get("files", []):
        a, b = f.get("filingFrom"), f.get("filingTo")
        if a is None or b is None or not (b < START or a > END):
            extra = sec.get(f"https://data.sec.gov/submissions/{f['name']}")
            if extra:
                blocks.append(extra)
    out = []
    for bl in blocks:
        n = len(bl["filingDate"])
        get = lambda k: bl.get(k) or [""] * n                     # noqa: E731
        acc, doc, rep, adt = (get("accessionNumber"), get("primaryDocument"),
                              get("reportDate"), get("acceptanceDateTime"))
        for i in range(n):
            if bl["form"][i] not in ("10-K", "10-Q"):
                continue
            if not (START <= bl["filingDate"][i] <= END):
                continue
            if not acc[i] or not doc[i]:
                continue
            out.append({"form": bl["form"][i], "filing_date": bl["filingDate"][i],
                        "report_date": rep[i], "accession": acc[i],
                        "primary_document": doc[i], "acceptance": adt[i]})
    # one row per accession
    return list({r["accession"]: r for r in out}.values())


def load_manifest() -> dict[str, dict]:
    if not MANIFEST.exists():
        return {}
    out = {}
    with MANIFEST.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                r = json.loads(line)
                out[r["accession"]] = r
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit-firms", type=int, default=0)
    args = ap.parse_args()

    user_agent = Config.load(ROOT / ".env").sec_user_agent()
    log.info("SEC contact configured; user-agent declares it")
    EDGAR.mkdir(parents=True, exist_ok=True)

    meta = universe()
    done = load_manifest()
    log.info("manifest already holds %d documents", len(done))

    sec = Sec(user_agent)
    firms = [(p, v) for p, v in sorted(meta.items()) if v["cik"]]
    if args.limit_firms:
        firms = firms[:args.limit_firms]

    index_path = DERIVED / "stage2_corpus_index.json"
    index: dict[str, list] = {}
    fetched = skipped = failed = 0
    t0 = time.time()

    with MANIFEST.open("a", encoding="utf-8") as mf:
        for n, (perma, v) in enumerate(firms, 1):
            try:
                fl = filings(sec, v["cik"])
            except SystemExit:
                raise
            except Exception as exc:                              # noqa: BLE001
                log.warning("%s submissions failed: %s", v["ticker"],
                            type(exc).__name__)
                continue
            index[perma] = [dict(f, ticker=v["ticker"], cik=v["cik"]) for f in fl]
            for f in fl:
                if f["accession"] in done:
                    skipped += 1
                    continue
                accs = f["accession"].replace("-", "")
                url = (f"https://www.sec.gov/Archives/edgar/data/"
                       f"{int(v['cik'])}/{accs}/{f['primary_document']}")
                body = sec.get(url, binary=True)
                if body is None:
                    failed += 1
                    continue
                dest = EDGAR / v["cik"] / accs / f["primary_document"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(body)
                row = {"permaticker": perma, "ticker": v["ticker"],
                       "cik": v["cik"], **f, "url": url,
                       "path": str(dest.relative_to(ROOT)),
                       "bytes": len(body),
                       "sha256": hashlib.sha256(body).hexdigest(),
                       "fetched_at": datetime.now(timezone.utc).isoformat()}
                mf.write(json.dumps(row) + "\n")
                mf.flush()
                done[f["accession"]] = row
                fetched += 1
            if n % 25 == 0:
                log.info("%d/%d firms | fetched %d, cached %d, failed %d | "
                         "%.0f min elapsed", n, len(firms), fetched, skipped,
                         failed, (time.time() - t0) / 60)

    index_path.write_text(json.dumps(index, indent=1), encoding="utf-8")
    log.info("DONE: %d firms, %d fetched, %d already cached, %d failed, "
             "%d SEC calls, %.1f min", len(firms), fetched, skipped, failed,
             sec.calls, (time.time() - t0) / 60)
    print(json.dumps({"firms": len(firms), "documents_in_manifest": len(done),
                      "fetched_now": fetched, "already_cached": skipped,
                      "failed": failed, "minutes": round((time.time()-t0)/60, 1)},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
