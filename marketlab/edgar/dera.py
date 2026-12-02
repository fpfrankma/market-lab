"""SEC DERA quarterly Form 3/4/5 data sets -> the Form 4 event store.

The per-filing EDGAR crawl in `jobs.backfill` parses ownership XML one
submission at a time. DERA publishes the same structured content as quarterly
TSV bundles from 2006 Q1, about 8-16 MB each, which turns a multi-day crawl
into a few hundred megabytes. This module loads those bundles into the same
tables `store_form4` writes, so everything downstream is unchanged.

Two fields the XML has and the bundles do not:

* **acceptance datetime.** SUBMISSION carries `FILING_DATE` at day granularity
  and nothing finer. `knowable_at` therefore falls back to the end of the
  filing day -- see `knowable_at_from_filing_date` for why that is 23:59:59
  *Eastern* and not UTC.
* **the structured 10b5-1 checkbox.** It postdates ~August 2022 and is absent
  from the bundles entirely, so `is_10b5_1` is left NULL, which the schema
  already documents as "predates the checkbox", not False. FOOTNOTES.tsv is
  present, so footnote-derived detection still works.

Loads only Form 4 and 4/A. Forms 3 and 5 are holdings reports and initial
statements, not transactions.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone

try:
    from zoneinfo import ZoneInfo
    EASTERN = ZoneInfo("America/New_York")
except Exception as exc:  # pragma: no cover - environment problem, not logic
    # Never fall back to UTC: end-of-day UTC is 18:59:59 Eastern, a look-ahead
    # of up to three hours on every filing this module timestamps.
    raise RuntimeError(
        "IANA timezone data unavailable; install the 'tzdata' package. "
        "Filing dates cannot be converted to knowable_at safely without it."
    ) from exc

__all__ = ["parse_dera_date", "knowable_at_from_filing_date",
           "parse_relationship", "Relationship", "QuarterLoad",
           "read_quarter", "quarter_url", "TRANSACTION_FORMS"]

#: Only transaction reports. Form 3 is an initial statement of holdings and
#: Form 5 is an annual catch-up; neither is a decision to trade at a price.
TRANSACTION_FORMS = frozenset({"4", "4/A"})

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
     "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}

_DERA_DATE = re.compile(r"^(\d{1,2})-([A-Z]{3})-(\d{4})$")


def quarter_url(year: int, quarter: int) -> str:
    return ("https://www.sec.gov/files/structureddata/data/"
            f"insider-transactions-data-sets/{year}q{quarter}_form345.zip")


def parse_dera_date(s: str | None) -> date | None:
    """``31-JAN-2013`` -> ``date(2013, 1, 31)``. Anything else is None.

    Returning None rather than guessing matters: a filing with an unparseable
    date has no knowable_at, and a row with no knowable_at must not enter the
    event store at all.
    """
    if not s:
        return None
    m = _DERA_DATE.match(s.strip().upper())
    if not m:
        return None
    try:
        return date(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1)))
    except (KeyError, ValueError):
        return None


def knowable_at_from_filing_date(d: date) -> datetime:
    """End of the filing day, Eastern, as an aware UTC instant.

    EDGAR accepts Form 4 filings until 22:00 Eastern, so the latest moment a
    filing dated *d* could have become public is the end of *d* in Eastern.
    Using 23:59:59 **UTC** instead -- which is 18:59:59 Eastern -- would claim
    the filing was knowable three to four hours before some filings are even
    accepted, and that is a look-ahead.

    Being late costs return. Being early fabricates it. This errs late.
    """
    return datetime.combine(d, time(23, 59, 59), tzinfo=EASTERN).astimezone(
        timezone.utc)


@dataclass(frozen=True)
class Relationship:
    is_director: bool
    is_officer: bool
    is_ten_percent_owner: bool
    is_other: bool


def parse_relationship(s: str | None) -> Relationship:
    """``"Director,Officer"`` -> flags.

    DERA gives the relationship as a comma-joined string rather than the four
    booleans the XML carries. An unrecognised or empty value yields all False,
    which the caller can tell apart from a genuine "other".
    """
    t = (s or "").lower()
    return Relationship(
        is_director="director" in t,
        is_officer="officer" in t,
        is_ten_percent_owner="tenpercent" in t.replace(" ", "").replace("-", ""),
        is_other="other" in t,
    )


@dataclass
class QuarterLoad:
    """Everything one quarterly bundle contributes, already joined."""

    quarter: str
    issuers: dict[int, tuple[str, str | None]] = field(default_factory=dict)
    insiders: dict[int, str] = field(default_factory=dict)
    filings: list[tuple] = field(default_factory=list)
    transactions: list[tuple] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)


def _rows(z: zipfile.ZipFile, name: str):
    """Stream one TSV as dicts. DERA uses tab separation and a header row."""
    if name not in z.namelist():
        return
    with z.open(name) as fh:
        text = io.TextIOWrapper(fh, encoding="utf-8", errors="replace",
                                newline="")
        header = text.readline().rstrip("\r\n").split("\t")
        for line in text:
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) < len(header):
                parts += [""] * (len(header) - len(parts))
            yield dict(zip(header, parts))


def _num(s: str | None) -> float | None:
    if s is None or s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _cik(s: str | None) -> int | None:
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        return None


def read_quarter(zip_bytes: bytes, quarter: str) -> QuarterLoad:
    """Parse one quarterly bundle into rows ready for insertion.

    Multi-owner filings are **dropped**, not split. A joint Form 4 reports one
    set of transactions for two or more reporting owners and the bundle does
    not say which owner each transaction belongs to. Attributing them to one
    owner undercounts the insiders in a cluster; attributing them to every
    owner multiplies the shares. Both are wrong in a way that matters for a
    signal built on counting distinct insiders, so those filings are excluded
    and counted in `stats["dropped_multi_owner"]`.
    """
    z = zipfile.ZipFile(io.BytesIO(zip_bytes))
    out = QuarterLoad(quarter=quarter)
    st = out.stats
    st.update(submissions=0, form4=0, dropped_multi_owner=0,
              dropped_no_date=0, dropped_no_owner=0, transactions=0,
              dropped_unknown_accession=0)

    subs: dict[str, dict] = {}
    for r in _rows(z, "SUBMISSION.tsv"):
        st["submissions"] += 1
        if r.get("DOCUMENT_TYPE") not in TRANSACTION_FORMS:
            continue
        fdate = parse_dera_date(r.get("FILING_DATE"))
        if fdate is None:
            st["dropped_no_date"] += 1
            continue
        icik = _cik(r.get("ISSUERCIK"))
        if icik is None:
            continue
        st["form4"] += 1
        subs[r["ACCESSION_NUMBER"]] = {
            "filing_date": fdate, "issuer_cik": icik,
            "issuer_name": r.get("ISSUERNAME") or "",
            "symbol": (r.get("ISSUERTRADINGSYMBOL") or "").strip() or None,
            "form_type": r["DOCUMENT_TYPE"],
        }

    owners: dict[str, list[dict]] = {}
    for r in _rows(z, "REPORTINGOWNER.tsv"):
        acc = r.get("ACCESSION_NUMBER")
        if acc not in subs:
            continue
        ocik = _cik(r.get("RPTOWNERCIK"))
        if ocik is None:
            continue
        owners.setdefault(acc, []).append({
            "cik": ocik, "name": r.get("RPTOWNERNAME") or "",
            "rel": parse_relationship(r.get("RPTOWNER_RELATIONSHIP")),
            "title": (r.get("RPTOWNER_TITLE") or "").strip() or None,
        })

    usable: dict[str, dict] = {}
    for acc, sub in subs.items():
        os_ = owners.get(acc, [])
        if not os_:
            st["dropped_no_owner"] += 1
            continue
        if len({o["cik"] for o in os_}) > 1:
            st["dropped_multi_owner"] += 1
            continue
        sub["owner"] = os_[0]
        usable[acc] = sub
        out.issuers[sub["issuer_cik"]] = (sub["issuer_name"], sub["symbol"])
        out.insiders[os_[0]["cik"]] = os_[0]["name"]
        out.filings.append((
            acc, os_[0]["cik"], sub["form_type"], sub["filing_date"],
            knowable_at_from_filing_date(sub["filing_date"]),
            f"dera/{quarter}_form345.zip#{acc}", "edgar_full"))

    seq_by_acc: dict[str, int] = {}
    for r in _rows(z, "NONDERIV_TRANS.tsv"):
        acc = r.get("ACCESSION_NUMBER")
        sub = usable.get(acc)
        if sub is None:
            st["dropped_unknown_accession"] += 1
            continue
        tdate = parse_dera_date(r.get("TRANS_DATE"))
        if tdate is None:
            # No transaction date at all: unusable for any event study, and
            # store_form4 drops these too.
            continue
        seq = seq_by_acc.get(acc, 0)
        seq_by_acc[acc] = seq + 1
        rel = sub["owner"]["rel"]
        ad = (r.get("TRANS_ACQUIRED_DISP_CD") or "").strip().upper() or None
        if ad not in ("A", "D"):
            ad = None
        out.transactions.append((
            acc, "non_derivative", seq, sub["issuer_cik"], sub["owner"]["cik"],
            tdate, knowable_at_from_filing_date(sub["filing_date"]),
            (r.get("TRANS_CODE") or "").strip() or None, ad,
            (r.get("SECURITY_TITLE") or "").strip() or None,
            _num(r.get("TRANS_SHARES")), _num(r.get("TRANS_PRICEPERSHARE")),
            _num(r.get("SHRS_OWND_FOLWNG_TRANS")),
            (r.get("DIRECT_INDIRECT_OWNERSHIP") or "").strip() or None,
            rel.is_director, rel.is_officer, rel.is_ten_percent_owner,
            rel.is_other, sub["owner"]["title"],
            None,      # is_10b5_1: the structured checkbox is not in the bundles
            False,     # is_10b5_1_from_footnote: set by a separate footnote pass
            "edgar_full"))
        st["transactions"] += 1

    return out
