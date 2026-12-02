"""C-ORF-v2 announcement records: the (RDQ, FQTR) pair, reconstructed.

The published estimator's unit of record is a single Compustat quarterly row
carrying both facts at once (`mergeCRSPCOMP.m`):

    comp_fundq_linked.dates = 100*year(rdq) + month(rdq)     % the RDQ month
    adj = varfun(@(x) x(end,:), sorted by {permno, rdq, datadate},
                 'GroupingVariables', {'permno','dates'})     % month-level dedup
    RDQ  = 10000*year(rdq)      + 100*month(rdq)      + day(rdq)
    FQTR = 10000*year(datadate) + 100*month(datadate) + day(datadate)

`rdq` is Compustat's Report Date of Quarterly Earnings -- the date quarterly
results are first publicly reported. `datadate` is the fiscal period end of the
same row. Rows without an `rdq` are dropped before any of this.

We hold those two facts in different tables, so v2 joins them:

    FQTR  <- the fundamentals `reportperiod`  (the ACTUAL fiscal period end,
             never a calendar-normalised quarter date, which would silently
             re-admit the 52/53-week filers the published filter excludes)
    RDQ   <- the earliest Item 2.02 event in that period's announcement window

v1 had neither: it bucketed announcements into calendar quarters and deduplicated
by whichever row the input file happened to present first. Both defects are
addressed here, and the beta estimator is untouched.
"""

from __future__ import annotations

import bisect
import collections
import csv
import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

log = logging.getLogger(__name__)

#: Days after the periodic filing date that still count as that period's
#: announcement window. A minority of issuers furnish the Item 2.02 a few days
#: after filing the 10-Q; without a grace period those announcements vanish.
#: Events are consumed in order and never shared between periods, so the grace
#: window cannot let one quarter claim the next quarter's release.
FILING_GRACE_DAYS = 7


def ymd(s: str) -> int:
    return int(s[0:4]) * 10000 + int(s[5:7]) * 100 + int(s[8:10]) if len(s) >= 10 else 0


def to_ord(v: int) -> int:
    return date(v // 10000, (v // 100) % 100, v % 100).toordinal()


@dataclass(frozen=True)
class Announcement:
    """One reconstructed Compustat-style quarterly row."""
    security: str
    rdq: int            # yyyymmdd, the announcement date
    fqtr: int           # yyyymmdd, the fiscal period end it reports
    filing: int         # yyyymmdd, the periodic filing date (provenance only)

    @property
    def rdq_month(self) -> int:
        return self.rdq // 100

    @property
    def fqtr_month(self) -> int:
        return self.fqtr // 100


def load_sf1_periods(sf1_arq_csv: Path, spans, *, end_i: int
                     ) -> dict[str, list[tuple[int, int]]]:
    """security -> sorted [(reportperiod, filing date)], both yyyymmdd."""
    out: dict[str, list[tuple[int, int]]] = collections.defaultdict(list)
    rows = dropped = 0
    with Path(sf1_arq_csv).open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            rp, fd = ymd(r["reportperiod"]), ymd(r["date"])
            rows += 1
            if not rp or not fd or rp > end_i:
                dropped += 1
                continue
            p = spans.resolve(r["ticker"], rp)
            if p is None:
                dropped += 1
                continue
            out[p].append((rp, fd))
    for v in out.values():
        v.sort()
    log.info("sf1 ARQ: %d rows, %d usable over %d securities (%d dropped)",
             rows, sum(len(v) for v in out.values()), len(out), dropped)
    return out


def collapse_restatements(periods: dict[str, list[tuple[int, int]]]
                          ) -> tuple[dict[str, list[tuple[int, int]]], dict[str, int]]:
    """One row per (security, fiscal period end), keeping the EARLIEST filing.

    **In plain English: one fiscal quarter is announced once, however many rows
    refer to it.**

    Compustat's `comp.fundq`, after the `indfmt/datafmt/consol/popsrc` filters,
    supplies exactly one observation per (gvkey, datadate). Joining events to a
    period table one-to-many would manufacture extra earnings periods that never
    existed, so this keeps the first-reported row per period before any event
    is matched.

    The surviving row keeps the earliest filing date for that period. That
    matters because the filing date only ever bounds the announcement search
    window, and the announcement happened around the FIRST filing, not around a
    later one. A later row for the same period therefore cannot widen the
    window, cannot supply a second RDQ, and cannot contribute a second peer
    announcement.

    Nothing else about the mapping changes.
    """
    out: dict[str, list[tuple[int, int]]] = {}
    st: collections.Counter = collections.Counter()
    for sec, plist in periods.items():
        earliest: dict[int, int] = {}
        for rp, fd in plist:
            st["rows_in"] += 1
            if rp in earliest:
                st["restatement_rows_removed"] += 1
                if fd < earliest[rp]:
                    st["earlier_filing_found_later_in_list"] += 1
                    earliest[rp] = fd
            else:
                earliest[rp] = fd
        if len(earliest) < len(plist):
            st["securities_with_restatements"] += 1
        out[sec] = sorted(earliest.items())
        st["rows_out"] += len(earliest)
    for k in ("rows_in", "rows_out", "restatement_rows_removed",
              "securities_with_restatements", "earlier_filing_found_later_in_list"):
        st.setdefault(k, 0)             # report zeros, do not omit the key
    st["unique_periods"] = st["rows_out"]
    log.info("restatement collapse: %d rows -> %d unique (security, reportperiod) "
             "pairs; %d restatement rows removed across %d securities",
             st["rows_in"], st["rows_out"], st["restatement_rows_removed"],
             st["securities_with_restatements"])
    return out, dict(st)


def build_announcements(periods: dict[str, list[tuple[int, int]]],
                        events: dict[str, list[int]], *,
                        grace_days: int = FILING_GRACE_DAYS
                        ) -> tuple[list[Announcement], dict[str, int]]:
    r"""Match one Item 2.02 event to each fiscal period.

        window(P) = ( P , filing(P) + grace ]
        RDQ(P)    = earliest event in window(P) not already claimed by an
                    earlier period

    The earliest event in the window, because Compustat's `rdq` is the date
    results are *first* publicly reported. On a 30-case EDGAR sample classified
    from filing metadata alone, the first event in the window was an
    earnings-type 8-K in 29 of 30; later events were supplemental Item 2.02
    filings for the same period, filings made on the periodic filing date
    itself, or in one case a non-reliance (Item 4.02) restatement -- none of
    which is the announcement.

    Periods are walked in ascending order and an event is consumed by at most
    one of them, so a very late filing cannot claim the next quarter's release:
    the late Q3 announcement goes to Q3, and Q4 takes the next one. A hard cap at
    the next period end would instead have thrown the late announcement away.
    """
    out: list[Announcement] = []
    st: collections.Counter = collections.Counter()
    for sec, plist in periods.items():
        ev = events.get(sec)
        if not ev:
            st["security_without_events"] += 1
            st["periods_without_events"] += len(plist)
            continue
        cursor = 0                      # first event not yet claimed by a period
        for rp, fd in plist:            # ascending by period end
            st["periods"] += 1
            hi_ord = to_ord(fd) + grace_days
            j = max(bisect.bisect_right(ev, rp), cursor)
            if j >= len(ev) or to_ord(ev[j]) > hi_ord:
                st["period_unmatched"] += 1
                continue
            chosen = ev[j]
            m = j
            while m < len(ev) and to_ord(ev[m]) <= hi_ord:
                m += 1
            if m - j > 1:
                st["period_multi_candidate"] += 1
            cursor = j + 1              # an event serves at most one period
            st["matched"] += 1
            out.append(Announcement(sec, chosen, rp, fd))
    out.sort(key=lambda a: (a.security, a.rdq, a.fqtr))
    log.info("announcements: %d matched of %d periods (%d unmatched, "
             "%d multi-candidate)", st["matched"], st["periods"],
             st["period_unmatched"], st["period_multi_candidate"])
    return out, dict(st)


def dedupe_by_rdq_month(anns: list[Announcement]
                        ) -> tuple[list[Announcement], int]:
    r"""The published month-level rule, reproduced.

    `mergeCRSPCOMP.m` sorts by {permno, rdq, datadate}, groups by
    {permno, RDQ-month} and keeps the LAST row -- i.e. within one calendar month
    of announcements it retains the record for the latest fiscal period end,
    with the latest rdq among ties. Its own comment says why: multiple
    stock-quarter rows can share an announcement date "due to restatements, or
    delays in announcements", and it resolves them by "leaving the latest
    available fiscal quarter associated with each RDQ".

    Note what this is NOT: it is not a rule for picking between two earnings
    announcements of the SAME quarter. That question is settled upstream, by the
    announcement window in `build_announcements`.
    """
    best: dict[tuple[str, int], Announcement] = {}
    collisions = 0
    for a in sorted(anns, key=lambda x: (x.security, x.rdq, x.fqtr)):
        key = (a.security, a.rdq_month)
        if key in best:
            collisions += 1
        best[key] = a                      # sorted ascending, so this keeps last
    kept = sorted(best.values(), key=lambda a: (a.security, a.rdq))
    log.info("rdq-month dedup: %d -> %d (%d collisions)",
             len(anns), len(kept), collisions)
    return kept, collisions


def quarter_members(anns: list[Announcement], quarter_month: int,
                    prior_quarter_month: int
                    ) -> tuple[list[Announcement], int | None]:
    r"""`makeWghtFctn.m`'s peer-set filter, in plain English and in code.

        ind = isfinite(FQTR) & isfinite(RDQ) & inds > 0 &
              floor(FQTR/100) == dates(i-3)

    **In plain English:** when forming the peer set at the end of a calendar
    quarter, keep only the announcements whose *fiscal* quarter ended in the
    month that closed the *previous* calendar quarter. A firm reporting a
    quarter that ended in any other month is reporting a different period, so it
    is not a peer for this one and does not enter the set at all.

    That single condition is what excludes off-calendar filers -- a January
    fiscal-year-end retailer whose quarters end in Apr/Jul/Oct, and a 52/53-week
    filer whose "December" quarter actually ends on 2 January, are both dropped,
    because `floor(FQTR/100)` is not the prior calendar quarter's month.

    The announcement itself must fall inside the three months of the current
    calendar quarter, which is the `RDQ(i-2:i,:)` slice in the original.

    Returns the members and `lastQuarterEnd`, the MODE of their fiscal period
    ends -- one scalar per quarter, exactly as the original computes it.
    """
    lo = (quarter_month // 100) * 10000 + ((quarter_month % 100) - 2) * 100 + 1
    members = [a for a in anns
               if a.fqtr_month == prior_quarter_month
               and lo <= a.rdq <= quarter_month * 100 + 31]
    if not members:
        return [], None
    mode = collections.Counter(a.fqtr for a in members).most_common(1)[0][0]
    return members, mode
