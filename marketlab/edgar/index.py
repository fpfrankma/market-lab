"""EDGAR index parsing and enumeration.

We read master.idx rather than form.idx: master is pipe-delimited, form.idx is
fixed-width. Company names contain pipes far less often than they contain the
column-alignment surprises that break fixed-width parsing (long names, non-ASCII,
embedded multiple spaces), and a mis-split line here silently drops filings.

Two enumeration modes:
  full  -- full-index/{year}/QTR{q}/master.idx, for backfill
  daily -- daily-index/{year}/QTR{q}/master.{yyyymmdd}.idx, for the nightly job
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

from marketlab.edgar.client import EdgarClient

log = logging.getLogger(__name__)

# Form 4 and its amendments. 4/A restates an earlier filing; we keep them so the
# record is complete, and let the feature layer decide how to treat a restatement
# (the honest treatment is: the amendment is knowable at ITS acceptance time, and
# the original stays knowable at the original's -- an amendment never rewrites
# what you knew last week).
FORM4_TYPES = {"4", "4/A"}


@dataclass(frozen=True)
class IndexEntry:
    cik: int
    company: str
    form_type: str
    filing_date: date
    source_path: str    # edgar/data/320193/0001209191-26-012345.txt

    @property
    def accession_no(self) -> str:
        return self.source_path.rsplit("/", 1)[-1].removesuffix(".txt")


def quarter_of(d: date) -> int:
    return (d.month - 1) // 3 + 1


def parse_master_idx(text: str, forms: set[str] | None = None) -> list[IndexEntry]:
    """Parse a master.idx body. Malformed lines are skipped, loudly."""
    entries: list[IndexEntry] = []
    for line in text.splitlines():
        parts = line.split("|")
        if len(parts) != 5:
            continue                      # header, separator, or blank
        cik_raw, company, form_type, date_raw, path = (p.strip() for p in parts)
        if not cik_raw.isdigit():
            continue                      # the 'CIK|Company Name|...' header row
        if forms is not None and form_type not in forms:
            continue
        try:
            filing_date = date.fromisoformat(date_raw)
        except ValueError:
            log.warning("skipping index line with bad date: %r", line[:120])
            continue
        if not path.endswith(".txt"):
            log.warning("skipping index line with unexpected path: %r", path)
            continue
        entries.append(IndexEntry(
            cik=int(cik_raw), company=company, form_type=form_type,
            filing_date=filing_date, source_path=path,
        ))
    return entries


def fetch_quarter(client: EdgarClient, year: int, quarter: int,
                  forms: set[str] | None = FORM4_TYPES) -> list[IndexEntry]:
    resp = client.get(f"Archives/edgar/full-index/{year}/QTR{quarter}/master.idx")
    assert resp is not None                        # full indexes always exist
    entries = parse_master_idx(resp.text, forms)
    log.info("full-index %d QTR%d: %d matching filings", year, quarter, len(entries))
    return entries


def fetch_day(client: EdgarClient, day: date,
              forms: set[str] | None = FORM4_TYPES) -> list[IndexEntry] | None:
    """Returns None when EDGAR has no index for that day (weekend or holiday)."""
    path = (f"Archives/edgar/daily-index/{day.year}/QTR{quarter_of(day)}/"
            f"master.{day:%Y%m%d}.idx")
    resp = client.get(path, allow_404=True)
    if resp is None:
        log.debug("no daily index for %s (weekend or holiday)", day)
        return None
    entries = parse_master_idx(resp.text, forms)
    log.info("daily-index %s: %d matching filings", day, len(entries))
    return entries


def fetch_submission(client: EdgarClient, entry: IndexEntry) -> bytes:
    resp = client.get(f"Archives/{entry.source_path}")
    assert resp is not None
    return resp.body
