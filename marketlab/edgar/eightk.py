"""8-K parsing, for Item 2.02 earnings events and point-in-time SIC.

Three things come out of an 8-K submission:

1. WHETHER IT IS AN EARNINGS RELEASE. Item 2.02, "Results of Operations and
   Financial Condition". The SGML header lists items by DESCRIPTION in older
   vintages and the document body uses NUMBERS, so both are matched.

2. THE ISSUER'S SIC AT FILING TIME. The header carries
   `STANDARD INDUSTRIAL CLASSIFICATION: ... [7372]`. This is the classification
   the SEC held when the filing was accepted -- which is the only version of it
   that is point-in-time. Today's SIC applied to a 2009 filing is look-ahead,
   and reclassifications are common enough to matter.

3. A BEST-EFFORT PRESS-RELEASE TIMESTAMP from the EX-99.1 exhibit.

On (3), expect low coverage and do not be disappointed by it. Most press
releases carry a dateline with a DATE but no TIME; an explicit clock time is the
exception. That is precisely why `press_release_at` is a measurement input and
not the `knowable_at` rule -- see docs/KNOWABLE_AT.md. The coverage rate this
parser achieves is itself the finding.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

from marketlab.edgar.form4 import ParseError, parse_acceptance

log = logging.getLogger(__name__)

EASTERN = ZoneInfo("America/New_York")

SIC_RE = re.compile(rb"STANDARD INDUSTRIAL CLASSIFICATION:.*?\[(\d{2,4})\]", re.IGNORECASE)
PERIOD_RE = re.compile(rb"CONFORMED PERIOD OF REPORT:\s*(\d{8})")
ITEM_HEADER_RE = re.compile(rb"ITEM INFORMATION:\s*(.+)")
# "Item 2.02", "ITEM 2.02", "Item&#160;2.02" once tags are stripped.
ITEM_BODY_RE = re.compile(r"item\s*(\d{1,2})\.(\d{2})", re.IGNORECASE)

# EDGAR listed 8-K items by description before the numbered scheme became
# universal in filings. Only the ones we act on are mapped; anything else stays
# as its raw description so the coverage question remains visible.
ITEM_DESCRIPTIONS = {
    "results of operations and financial condition": "2.02",
    "financial statements and exhibits": "9.01",
    "regulation fd disclosure": "7.01",
    "entry into a material definitive agreement": "1.01",
    "departure of directors or certain officers": "5.02",
}

# Exhibit 99.x is where a press release lives; 99.1 is the overwhelming default.
EXHIBIT_RE = re.compile(
    rb"<TYPE>EX-99[^\n]*\n(.*?)</DOCUMENT>", re.DOTALL | re.IGNORECASE
)
TAG_RE = re.compile(r"<[^>]+>")

# Datelines that actually carry a clock time. Deliberately narrow: a wrong
# timestamp is far worse than a missing one, because a missing one falls back to
# the conservative acceptance rule while a wrong one silently moves entry.
TIME_PATTERNS = [
    # "Oct. 25, 2023 4:05 PM ET" / "October 25, 2023, 4:05 p.m. Eastern Time"
    re.compile(
        r"(?P<month>[A-Z][a-z]{2,8})\.?\s+(?P<day>\d{1,2}),?\s+(?P<year>\d{4})"
        r"[\s,—–-]*(?P<hour>\d{1,2}):(?P<minute>\d{2})\s*(?P<ampm>[ap])\.?m\.?"
        r"\s*(?:ET|EST|EDT|Eastern)",
        re.IGNORECASE),
    # "4:05 PM ET on October 25, 2023"
    re.compile(
        r"(?P<hour>\d{1,2}):(?P<minute>\d{2})\s*(?P<ampm>[ap])\.?m\.?\s*"
        r"(?:ET|EST|EDT|Eastern)[^\n]{0,20}?on\s+"
        r"(?P<month>[A-Z][a-z]{2,8})\.?\s+(?P<day>\d{1,2}),?\s+(?P<year>\d{4})",
        re.IGNORECASE),
]

MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], start=1)}


@dataclass
class EightK:
    accession_no: str | None
    accepted_at: datetime | None
    period_of_report: date | None
    sic: int | None
    items: set[str] = field(default_factory=set)
    raw_item_descriptions: list[str] = field(default_factory=list)
    press_release_at: datetime | None = None

    @property
    def has_item_202(self) -> bool:
        return "2.02" in self.items


def _month_number(name: str) -> int | None:
    name = name.lower().rstrip(".")
    if name in MONTHS:
        return MONTHS[name]
    for full, num in MONTHS.items():
        if full.startswith(name):        # "Sept" -> September, "Oct" -> October
            return num
    return None


def parse_press_release_time(text: str) -> datetime | None:
    """Best-effort clock time from a press-release dateline.

    Returns None far more often than not, by design. Only explicit Eastern-time
    datelines are accepted: a release stamped "4:05 PM" with no zone could be
    Pacific, and guessing would move the entry price.
    """
    for pattern in TIME_PATTERNS:
        m = pattern.search(text)
        if not m:
            continue
        month = _month_number(m.group("month"))
        if month is None:
            continue
        hour = int(m.group("hour")) % 12
        if m.group("ampm").lower() == "p":
            hour += 12
        try:
            return datetime(
                int(m.group("year")), month, int(m.group("day")),
                hour, int(m.group("minute")), tzinfo=EASTERN,
            )
        except ValueError:
            log.debug("dateline matched but produced an invalid datetime: %r", m.group(0))
    return None


def _strip_tags(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    text = TAG_RE.sub(" ", text)
    text = text.replace("&nbsp;", " ").replace("&#160;", " ").replace("&amp;", "&")
    return re.sub(r"\s+", " ", text)


def parse_submission(body: bytes, accession_no: str | None = None) -> EightK:
    """Parse a complete 8-K submission text file."""
    if b"<SEC-HEADER>" not in body and b"<SEC-DOCUMENT>" not in body:
        raise ParseError("not an EDGAR complete submission")

    filing = EightK(
        accession_no=accession_no,
        accepted_at=parse_acceptance(body),
        period_of_report=None,
        sic=None,
    )

    if m := PERIOD_RE.search(body):
        try:
            filing.period_of_report = datetime.strptime(m.group(1).decode(), "%Y%m%d").date()
        except ValueError:
            log.debug("%s has an unparseable period of report", accession_no)

    if m := SIC_RE.search(body):
        filing.sic = int(m.group(1))

    # Items from the SGML header, by description.
    header_end = body.find(b"</SEC-HEADER>")
    header = body[:header_end if header_end > 0 else 20000]
    for m in ITEM_HEADER_RE.finditer(header):
        desc = m.group(1).decode("utf-8", errors="replace").strip()
        filing.raw_item_descriptions.append(desc)
        # Newer headers carry the number directly, e.g. "Item 2.02".
        if num := ITEM_BODY_RE.search(desc):
            filing.items.add(f"{int(num.group(1))}.{num.group(2)}")
            continue
        key = desc.lower().strip(" .")
        if key in ITEM_DESCRIPTIONS:
            filing.items.add(ITEM_DESCRIPTIONS[key])

    # Items from the document body, by number. Only the first stretch is scanned:
    # exhibits quote item numbers in boilerplate and would produce false hits.
    doc_start = body.find(b"<DOCUMENT>")
    if doc_start >= 0:
        head = _strip_tags(body[doc_start:doc_start + 60000])
        for m in ITEM_BODY_RE.finditer(head):
            major = int(m.group(1))
            if 1 <= major <= 9:
                filing.items.add(f"{major}.{m.group(2)}")

    if exhibit := EXHIBIT_RE.search(body):
        filing.press_release_at = parse_press_release_time(
            _strip_tags(exhibit.group(1))[:4000])

    return filing
