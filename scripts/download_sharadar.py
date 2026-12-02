"""Bulk-download Sharadar tables from api.sharadar.com.

NOT data.nasdaq.com. Sharadar's own guidance is explicit: "Do not call
data.nasdaq.com or use the nasdaqdatalink / quandl libraries with a sharadar.com
key." An earlier version of this script did exactly that and would have failed.

Bulk export is `GET /data/{table}?years=full`, which 302-redirects to a
pre-signed zip. Their docs also say plainly: "Do not page a full table with
limit and skip / offset." Paging `stocks` would take days and burn quota.

The key travels in the `x-api-key` HEADER, never in a query string, so it cannot
leak through a redirect chain, a proxy log or an error message that echoes the
URL. Raw files land in data/vendor/sharadar/, gitignored -- a personal
subscription does not permit redistribution.
"""

from __future__ import annotations

import logging
import sys
import time
import zipfile
from pathlib import Path

import requests

from marketlab.config import Config, ConfigError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("sharadar-dl")

BASE = "https://api.sharadar.com/v1.0"
DEST = Path(__file__).resolve().parent.parent / "data/vendor/sharadar"

# tickers and actions first: the securities master must exist before anything
# ticker-keyed can be resolved, and they are small enough to fail fast on a bad
# key or an unentitled table. `stocks` is the modern name for SEP.
TABLES = ["tickers", "actions", "events", "daily", "stocks"]

# Try the deepest history the subscription allows, stepping down on refusal.
HISTORY_TIERS = ["full", "10", "5"]


def _redact(text: str, key: str) -> str:
    return text.replace(key, "***") if key else text


def fetch_table(session: requests.Session, table: str, key: str) -> Path:
    """Bulk-download one table, stepping down history tiers on refusal."""
    last_error = ""
    for years in HISTORY_TIERS:
        log.info("%s: requesting years=%s", table, years)
        resp = session.get(f"{BASE}/data/{table}", params={"years": years},
                           stream=True, timeout=(30, 1800))

        if resp.status_code == 401:
            raise RuntimeError("401: no valid API key. Check MARKETLAB_NASDAQ_API_KEY "
                               "in .env against https://sharadar.com/account")
        if resp.status_code == 403:
            # Either the tier does not include this depth, or we are running as
            # free tier. Step down and let the loop decide.
            last_error = f"403 at years={years}: {_redact(resp.text[:200], key)}"
            log.warning("%s: %s", table, last_error)
            resp.close()
            continue
        if resp.status_code != 200:
            resp.close()
            raise RuntimeError(f"{table}: HTTP {resp.status_code} "
                               f"{_redact(resp.text[:300], key)}")

        zip_path = DEST / f"{table}.zip"
        total = int(resp.headers.get("Content-Length") or 0)
        seen = 0
        with resp, zip_path.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                fh.write(chunk)
                seen += len(chunk)
                if seen % (64 << 20) < (1 << 20):
                    log.info("  %s: %.0f MB%s", table, seen / 1e6,
                             f" / {total/1e6:.0f}" if total else "")
        log.info("%s: %.1f MB downloaded (years=%s)", table,
                 zip_path.stat().st_size / 1e6, years)

        target = DEST / f"{table}.csv"
        try:
            with zipfile.ZipFile(zip_path) as zf:
                name = zf.namelist()[0]
                with zf.open(name) as src, target.open("wb") as dst:
                    while chunk := src.read(1 << 20):
                        dst.write(chunk)
        except zipfile.BadZipFile:
            head = zip_path.read_bytes()[:300].decode("utf-8", "replace")
            raise RuntimeError(f"{table}: response was not a zip -- "
                               f"{_redact(head, key)}") from None
        zip_path.unlink()
        log.info("%s: extracted -> %s (%.1f MB)", table, target.name,
                 target.stat().st_size / 1e6)
        return target

    raise RuntimeError(f"{table}: refused at every history tier. {last_error}")


def main() -> int:
    try:
        config = Config.load()
        key = config.require_nasdaq_key()
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    DEST.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({
        "User-Agent": "market-lab/0.1 research",
        # Header, not query string: a key in a URL survives redirects and logs.
        "x-api-key": key,
    })

    results = {}
    for table in TABLES:
        existing = DEST / f"{table}.csv"
        if existing.exists():
            log.info("%s: already present (%.1f MB); skipping",
                     table, existing.stat().st_size / 1e6)
            results[table] = existing
            continue
        try:
            results[table] = fetch_table(session, table, key)
        except Exception as exc:
            log.error("%s failed: %s", table, _redact(str(exc), key))
            return 1

    print("\nDownloaded:")
    for table, path in results.items():
        print(f"  {table:9} {path.stat().st_size / 1e6:9.1f} MB  {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
