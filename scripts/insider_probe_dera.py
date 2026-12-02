"""Study A (insider) -- probe one quarter of the SEC DERA Form 3/4/5 data set.

Two questions decide whether this bulk source can replace a per-filing EDGAR
backfill:

1. does SUBMISSION carry an **acceptance datetime**, or only a filing date?
   `knowable_at` is the load-bearing field in this project. Without an
   acceptance stamp the store falls back to 23:59:59 on the filing day, which
   is deliberately pessimistic but throws away intraday timing.
2. is there a **Rule 10b5-1 indicator**? The structured checkbox postdates
   ~August 2022, so for a development window ending 2014 the honest answer is
   probably "no", and the three-state handling already in the codebase is what
   matters.

One request, declared User-Agent. The archive is read in memory and only its
schema is printed; nothing is written and no return is computed.
"""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marketlab.config import Config  # noqa: E402

QUARTER = "2013q1"
URL = ("https://www.sec.gov/files/structureddata/data/"
       f"insider-transactions-data-sets/{QUARTER}_form345.zip")


def main() -> int:
    cfg = Config.load()
    ua = cfg.sec_user_agent()

    r = requests.get(URL, headers={"User-Agent": ua,
                                   "Accept-Encoding": "gzip, deflate"},
                     timeout=60)
    print(f"GET {URL}\n  -> {r.status_code}, {len(r.content):,} bytes")
    if r.status_code != 200:
        print("  probe failed; the URL pattern may differ")
        return 1

    z = zipfile.ZipFile(io.BytesIO(r.content))
    print("\nfiles in the archive:")
    for info in z.infolist():
        print(f"  {info.filename:24s} {info.file_size:>12,} bytes")

    for name in ("SUBMISSION.tsv", "REPORTINGOWNER.tsv", "NONDERIV_TRANS.tsv"):
        if name not in z.namelist():
            continue
        with z.open(name) as fh:
            header = fh.readline().decode("utf-8", "replace").rstrip("\r\n")
            first = fh.readline().decode("utf-8", "replace").rstrip("\r\n")
        cols = header.split("\t")
        print(f"\n=== {name} -- {len(cols)} columns ===")
        for c in cols:
            print(f"    {c}")
        vals = first.split("\t")
        print("  first row (column = value), truncated:")
        for c, v in list(zip(cols, vals))[:14]:
            print(f"    {c:28s} {v[:40]!r}")

    blob = " ".join(z.namelist()).upper()
    hdrs = ""
    for name in z.namelist():
        if name.endswith(".tsv"):
            with z.open(name) as fh:
                hdrs += " " + fh.readline().decode("utf-8", "replace").upper()
    print("\n--- the two questions ---")
    print(f"  acceptance datetime present : "
          f"{'YES' if 'ACCEPT' in hdrs else 'NO'}")
    print(f"  10b5-1 indicator present    : "
          f"{'YES' if '10B5' in hdrs else 'NO'}")
    print(f"  (searched every .tsv header in {QUARTER})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
