"""Verify the fiscal-quarter attribution against SEC EDGAR.

Our rule attributes every Item 2.02 event in calendar quarter Q to the fiscal
quarter ending at Q-1. That is right for any firm whose fiscal quarters end in
Mar/Jun/Sep/Dec -- including firms with a non-December fiscal YEAR end, whose
quarters still land on calendar quarter boundaries -- and wrong for firms whose
quarters end in other months (Jan/Apr/Jul/Oct or Feb/May/Aug/Nov, typical of
retailers on a 52/53-week calendar).

The authors avoid the problem entirely: `makeWghtFctn.m` keeps only rows where
`floor(tempDataDateQ/100) == dates(i-3)`, i.e. the fiscal quarter end IS the
prior calendar quarter end. We have no FQTR, so we cannot apply that filter.

The postmortem classifies firms by the median lag between the prior calendar
quarter end and their announcement: a lag above 60 days is the signature of a
fiscal quarter that ended after the quarter we attribute it to. This script
tests that classifier against EDGAR's own `period` field on 10-Q filings, which
carries the actual fiscal period end.

Sample is selected mechanically and written before any lookup.
"""

from __future__ import annotations

import calendar
import collections
import csv
import json
import random
import re
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.config import Config                                # noqa: E402
from marketlab.studies.monthly import load_ticker_spans        # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"
SEED = 20260910
PER_GROUP = 20
CUTOFF_DAYS = 60
CIK_RE = re.compile(r"CIK=(\d{1,10})")


def month_end_ord(y: int, m: int) -> int:
    return date(y, m, calendar.monthrange(y, m)[1]).toordinal()


def prev_quarter_end_ord(ymd: int) -> int:
    y, m = ymd // 10000, (ymd // 100) % 100
    qm = ((m - 1) // 3) * 3 + 3          # the calendar quarter the event sits in
    py, pm = (y, qm - 3) if qm > 3 else (y - 1, 12)
    return month_end_ord(py, pm)


def classify() -> dict[str, float]:
    """ticker -> median announcement lag in days, over firms with >= 8 events."""
    spans, _, _, _ = load_ticker_spans(VENDOR / "tickers.csv")
    gaps: dict[str, list[int]] = collections.defaultdict(list)
    with (DERIVED / "events_item202_pre2015.csv").open(encoding="utf-8") as fh:
        for line in fh:
            ticker, _, d = line.strip().partition(",")
            if not d:
                continue
            ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if spans.resolve(ticker, ymd) is None:
                continue
            o = date(ymd // 10000, (ymd // 100) % 100, ymd % 100).toordinal()
            gaps[ticker].append(o - prev_quarter_end_ord(ymd))
    return {t: float(np.median(v)) for t, v in gaps.items() if len(v) >= 8}


def cik_map() -> dict[str, str]:
    out: dict[str, str] = {}
    with (VENDOR / "tickers.csv").open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            m = CIK_RE.search(row.get("secfilings") or "")
            if m and row["ticker"] not in out:
                out[row["ticker"]] = m.group(1).zfill(10)
    return out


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


def fiscal_months(sec: Sec, cik: str) -> tuple[list[int], str | None]:
    """Months in which this issuer's 10-Q fiscal periods end, 2005-2014."""
    base = sec.get(f"https://data.sec.gov/submissions/CIK{cik}.json")
    if base is None:
        return [], None
    fye = base.get("fiscalYearEnd")
    blocks = [base["filings"]["recent"]]
    for f in base["filings"].get("files", []):
        lo, hi = f.get("filingFrom"), f.get("filingTo")
        if lo is None or hi is None or not (hi < "2005-01-01" or lo > "2014-12-31"):
            extra = sec.get(f"https://data.sec.gov/submissions/{f['name']}")
            if extra:
                blocks.append(extra)
    months = []
    for b in blocks:
        periods = b.get("reportDate") or b.get("period") or [""] * len(b["form"])
        for form, per, fd in zip(b["form"], periods, b["filingDate"]):
            if form != "10-Q" or not per or len(per) < 7:
                continue
            if not ("2005-01-01" <= fd <= "2014-12-31"):
                continue
            months.append(int(per[5:7]))
    return months, fye


def main() -> int:
    med = classify()
    rng = random.Random(SEED)
    aligned = sorted(t for t, g in med.items() if g <= CUTOFF_DAYS)
    off = sorted(t for t, g in med.items() if g > CUTOFF_DAYS)
    rng.shuffle(aligned)
    rng.shuffle(off)
    sample = ([{"ticker": t, "median_gap_days": med[t], "predicted": "calendar"}
               for t in aligned[:PER_GROUP]]
              + [{"ticker": t, "median_gap_days": med[t], "predicted": "off_calendar"}
                 for t in off[:PER_GROUP]])

    spath = DERIVED / "orf_fiscal_sample.json"
    spath.write_text(json.dumps(
        {"seed": SEED, "cutoff_days": CUTOFF_DAYS,
         "pool_calendar": len(aligned), "pool_off_calendar": len(off),
         "recorded_before_any_external_lookup": True, "sample": sample},
        indent=2), encoding="utf-8")
    print(f"pool: {len(aligned)} calendar, {len(off)} off-calendar; "
          f"sample recorded -> {spath.name}")

    ciks, sec, results = cik_map(), Sec(), []
    for row in sample:
        t = row["ticker"]
        cik = ciks.get(t)
        r = dict(row, cik=cik, n_10q=0, period_months=None, fiscal_year_end=None,
                 observed=None, agrees=None)
        if cik:
            try:
                months, fye = fiscal_months(sec, cik)
            except Exception as exc:                       # noqa: BLE001
                r["observed"] = f"ERROR {type(exc).__name__}"
                results.append(r)
                continue
            r["fiscal_year_end"] = fye
            r["n_10q"] = len(months)
            if months:
                c = collections.Counter(months)
                r["period_months"] = dict(sorted(c.items()))
                on_boundary = sum(v for k, v in c.items() if k in (3, 6, 9, 12))
                share = on_boundary / len(months)
                r["observed"] = "calendar" if share >= 0.8 else "off_calendar"
                r["agrees"] = (r["observed"] == row["predicted"])
        results.append(r)
        print(f"  {t:<7} gap={row['median_gap_days']:5.1f} "
              f"predicted={row['predicted']:<12} observed={str(r['observed']):<12} "
              f"fye={r['fiscal_year_end']} months={r['period_months']}")

    checked = [r for r in results if r["agrees"] is not None]
    agree = sum(1 for r in checked if r["agrees"])
    tally = collections.Counter((r["predicted"], r["observed"]) for r in checked)
    out = {"sample_file": spath.name, "cutoff_days": CUTOFF_DAYS,
           "checked": len(checked), "agreements": agree,
           "accuracy": round(agree / len(checked), 3) if checked else None,
           "confusion": {f"{a}->{b}": n for (a, b), n in tally.items()},
           "results": results}
    (DERIVED / "orf_fiscal_verification.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nchecked {len(checked)}, agree {agree} "
          f"({out['accuracy']}), confusion {out['confusion']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
