"""Form 4 parsing.

Input is the *complete submission text file* (edgar/data/<cik>/<accession>.txt),
which carries both the SGML header (where the acceptance timestamp lives) and the
ownership XML (where the transactions live). We need both, and only this file has
both, which is why we fetch it rather than the bare XML document.

The two things this module exists to get right:

1. ACCEPTANCE TIME. <ACCEPTANCE-DATETIME> is US/Eastern wall clock with no offset
   marker. It is the moment the filing became knowable. Everything downstream
   depends on this being converted correctly, including across DST boundaries.

2. THE 10b5-1 FLAG. The structured checkbox only exists in ownership schema
   versions from roughly August 2022. Before that, plan trades can only be
   inferred from footnote prose. We record which of the two we did, because a
   footnote inference is materially weaker evidence and strict screens exclude it.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

try:
    from zoneinfo import ZoneInfo
    EASTERN = ZoneInfo("America/New_York")
except Exception as exc:  # pragma: no cover - environment problem, not logic
    raise RuntimeError(
        "IANA timezone data unavailable; install the 'tzdata' package. "
        "Acceptance times cannot be converted safely without it."
    ) from exc

log = logging.getLogger(__name__)

ACCEPTANCE_RE = re.compile(rb"<ACCEPTANCE-DATETIME>\s*(\d{14})")
OWNERSHIP_RE = re.compile(
    rb"<ownershipDocument>.*?</ownershipDocument>", re.DOTALL | re.IGNORECASE
)
# Any element whose tag mentions 10b5, at any depth. The SEC has used more than
# one spelling across schema revisions (aff10b5One, rule10b5One, ...), so we match
# the concept rather than a tag we would have to guess exactly right.
TAG_10B5_RE = re.compile(r"10b5", re.IGNORECASE)
FOOTNOTE_10B5_RE = re.compile(r"10b5\s*-?\s*1", re.IGNORECASE)

TRUEISH = {"1", "true", "yes", "y"}


class ParseError(ValueError):
    pass


@dataclass
class Transaction:
    table_kind: str            # 'non_derivative' | 'derivative'
    seq: int
    occurred_at: date | None   # transactionDate -- for audit only, never for entry
    transaction_code: str | None
    acquired_disposed: str | None
    security_title: str | None
    shares: Decimal | None
    price_per_share: Decimal | None
    shares_owned_after: Decimal | None
    direct_or_indirect: str | None
    is_10b5_1: bool | None
    is_10b5_1_from_footnote: bool = False


@dataclass
class Form4:
    accession_no: str | None
    accepted_at: datetime | None
    period_of_report: date | None
    issuer_cik: int
    issuer_name: str
    trading_symbol: str | None
    owner_cik: int
    owner_name: str
    is_director: bool | None
    is_officer: bool | None
    is_ten_percent_owner: bool | None
    is_other: bool | None
    officer_title: str | None
    transactions: list[Transaction] = field(default_factory=list)

    @property
    def open_market_buys(self) -> list[Transaction]:
        return [
            t for t in self.transactions
            if t.table_kind == "non_derivative"
            and t.transaction_code == "P"
            and t.acquired_disposed == "A"
            and t.shares
            and t.shares > 0
        ]


def sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def parse_acceptance(body: bytes) -> datetime | None:
    """<ACCEPTANCE-DATETIME>YYYYMMDDHHMMSS in US/Eastern -> aware UTC datetime.

    Returns None when absent; the caller decides whether to fall back to the
    coarser filing_date. We never invent a time: a missing acceptance stamp means
    the filing's knowable_at is uncertain, and uncertain is not the same as midnight.
    """
    m = ACCEPTANCE_RE.search(body)
    if not m:
        return None
    naive = datetime.strptime(m.group(1).decode(), "%Y%m%d%H%M%S")
    # fold=0 resolves the ambiguous hour in the autumn DST transition toward the
    # earlier (EDT) reading. EDGAR is closed at 01:30 ET so this is theoretical,
    # but leaving it implicit is how a one-hour look-ahead gets in once a year.
    return naive.replace(tzinfo=EASTERN, fold=0).astimezone(timezone.utc)


def _text(node, path: str) -> str | None:
    """Ownership XML wraps most scalars as <field><value>X</value></field>,
    but not always -- some elements carry text directly. Handle both."""
    el = node.find(path)
    if el is None:
        return None
    value = el.find("value")
    raw = (value.text if value is not None else el.text) or ""
    raw = raw.strip()
    return raw or None


def _decimal(node, path: str) -> Decimal | None:
    raw = _text(node, path)
    if raw is None:
        return None
    try:
        return Decimal(raw.replace(",", ""))
    except InvalidOperation:
        log.debug("unparseable decimal %r at %s", raw, path)
        return None


def _bool(node, path: str) -> bool | None:
    raw = _text(node, path)
    if raw is None:
        return None
    return raw.strip().lower() in TRUEISH


def _date(node, path: str) -> date | None:
    raw = _text(node, path)
    if not raw:
        return None
    try:
        return datetime.strptime(raw[:10], "%Y-%m-%d").date()
    except ValueError:
        log.debug("unparseable date %r at %s", raw, path)
        return None


def _cik(node, path: str) -> int | None:
    raw = _text(node, path)
    if raw is None:
        return None
    digits = re.sub(r"\D", "", raw)
    return int(digits) if digits else None


def _find_10b5_flag(node) -> bool | None:
    """Look for a structured 10b5-1 element anywhere under `node`.

    Returns True/False when such an element exists, None when it does not -- and
    None genuinely means "unknown", not "no". Filings before ~Aug 2022 predate
    the checkbox entirely, so treating None as False would silently reclassify
    two decades of plan trades as discretionary.
    """
    for el in node.iter():
        tag = el.tag.split("}")[-1]
        if TAG_10B5_RE.search(tag):
            value = el.find("value")
            raw = (value.text if value is not None else el.text) or ""
            raw = raw.strip().lower()
            if raw:
                return raw in TRUEISH
            # Present but empty: the filer rendered the element without setting it.
            return False
    return None


def _footnote_10b5(root) -> bool:
    """Fallback: does any footnote mention Rule 10b5-1?

    Crude on purpose. A footnote saying "this transaction was NOT made pursuant
    to a 10b5-1 plan" also matches. That is why the caller records
    is_10b5_1_from_footnote and why strict screens drop these rows rather than
    trusting them either way.
    """
    for el in root.iter():
        if el.tag.split("}")[-1].lower().startswith("footnote"):
            if el.text and FOOTNOTE_10B5_RE.search(el.text):
                return True
    return False


def parse_submission(body: bytes, accession_no: str | None = None) -> Form4:
    """Parse a complete Form 4 submission text file."""
    accepted_at = parse_acceptance(body)

    m = OWNERSHIP_RE.search(body)
    if not m:
        raise ParseError("no <ownershipDocument> block in submission")

    try:
        root = ElementTree.fromstring(m.group(0))
    except ElementTree.ParseError as exc:
        raise ParseError(f"malformed ownership XML: {exc}") from exc

    issuer_cik = _cik(root, "issuer/issuerCik")
    if issuer_cik is None:
        raise ParseError("missing issuerCik")

    # A single Form 4 can carry several reportingOwner blocks (a joint filing).
    # We take the first: the transactions belong to it, and multi-owner filings
    # are rare enough that splitting them is a later refinement, not a silent
    # mis-attribution. Logged so the assumption is visible in the backfill run.
    owners = root.findall("reportingOwner")
    if not owners:
        raise ParseError("no reportingOwner")
    if len(owners) > 1:
        log.info("%s has %d reporting owners; attributing to the first",
                 accession_no or "<unknown>", len(owners))
    owner = owners[0]

    owner_cik = _cik(owner, "reportingOwnerId/rptOwnerCik")
    if owner_cik is None:
        raise ParseError("missing rptOwnerCik")

    rel = owner.find("reportingOwnerRelationship")
    doc_10b5 = _find_10b5_flag(root)
    footnote_10b5 = _footnote_10b5(root)

    form = Form4(
        accession_no=accession_no,
        accepted_at=accepted_at,
        period_of_report=_date(root, "periodOfReport"),
        issuer_cik=issuer_cik,
        issuer_name=_text(root, "issuer/issuerName") or "",
        trading_symbol=_text(root, "issuer/issuerTradingSymbol"),
        owner_cik=owner_cik,
        owner_name=_text(owner, "reportingOwnerId/rptOwnerName") or "",
        is_director=_bool(rel, "isDirector") if rel is not None else None,
        is_officer=_bool(rel, "isOfficer") if rel is not None else None,
        is_ten_percent_owner=_bool(rel, "isTenPercentOwner") if rel is not None else None,
        is_other=_bool(rel, "isOther") if rel is not None else None,
        officer_title=_text(rel, "officerTitle") if rel is not None else None,
    )

    for kind, table, element in (
        ("non_derivative", "nonDerivativeTable", "nonDerivativeTransaction"),
        ("derivative", "derivativeTable", "derivativeTransaction"),
    ):
        tbl = root.find(table)
        if tbl is None:
            continue
        for seq, tx in enumerate(tbl.findall(element)):
            # Per-transaction flag wins over the document-level one when present.
            tx_10b5 = _find_10b5_flag(tx)
            flag = tx_10b5 if tx_10b5 is not None else doc_10b5
            from_footnote = False
            if flag is None and footnote_10b5:
                flag, from_footnote = True, True

            form.transactions.append(Transaction(
                table_kind=kind,
                seq=seq,
                occurred_at=_date(tx, "transactionDate"),
                transaction_code=_text(tx, "transactionCoding/transactionCode"),
                acquired_disposed=_text(tx, "transactionAmounts/transactionAcquiredDisposedCode"),
                security_title=_text(tx, "securityTitle"),
                shares=_decimal(tx, "transactionAmounts/transactionShares"),
                price_per_share=_decimal(tx, "transactionAmounts/transactionPricePerShare"),
                shares_owned_after=_decimal(
                    tx, "postTransactionAmounts/sharesOwnedFollowingTransaction"),
                direct_or_indirect=_text(tx, "ownershipNature/directOrIndirectOwnership"),
                is_10b5_1=flag,
                is_10b5_1_from_footnote=from_footnote,
            ))

    return form
