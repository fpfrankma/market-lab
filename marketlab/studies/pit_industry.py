"""Point-in-time SIC, reconstructed by rolling the current code backwards.

A current SIC used for a 2007-2014 study assigns firms the industry they are in
*today*. Industry here is not a control variable -- it *is* the peer set -- so a
wrong industry replaces a firm's entire comparison group.

The inputs are each security's current SIC and the dated SIC-change records in
the corporate-actions file (paired `sicchangefrom` / `sicchangeto` rows).

The reconstruction: start from the current SIC and walk the change log
backwards. For a day `d`, the SIC in force is the `from` side of the earliest
change dated strictly after `d`; with no such change, it is the current code.

**The change log is deliberately NOT truncated at the sample boundary.** Every
other loader in this project refuses to read past 2014-12-31, and that is right
for anything whose *value* enters a decision. This is the exception, and the
reason is structural rather than a convenience: a 2019 `sicchangefrom` row is a
statement about what the code was *before* 2019, so it is evidence about 2013,
not news from 2019. Truncating it would be worse than useless -- with the 2019
row dropped, a 2013 lookup would fall through to the current code and silently
reintroduce exactly the staleness this module exists to remove. Only the `from`
value is ever read; the existence and timing of a future change never reach a
signal.

What this does not fix: a reclassification absent from the change log. The
chain check reports how often the log is internally inconsistent.
"""

from __future__ import annotations

import bisect
import csv
import logging
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SicChange:
    day: int                    # yyyymmdd, the day the new code takes effect
    frm: int
    to: int


@dataclass
class SicHistory:
    """Change log and current code, both keyed by permaticker."""
    changes: dict[str, list[SicChange]] = field(default_factory=dict)
    current: dict[str, int] = field(default_factory=dict)
    broken_links: int = 0

    def sic_at(self, permaticker: str, day: int) -> int | None:
        """SIC in force for this security on `day`, or None if unknown.

        A change dated `day` takes effect that day, so `sic_at` on the change
        date returns the new code.
        """
        log_ = self.changes.get(permaticker)
        if not log_:
            return self.current.get(permaticker)
        k = bisect.bisect_right([c.day for c in log_], day)
        if k < len(log_):
            return log_[k].frm          # earliest change after `day`: its "from"
        return self.current.get(permaticker)

    def validate(self) -> dict[str, int]:
        """Chain consistency: change k's `to` should be change k+1's `from`, and
        the last change's `to` should be the current code.

        A break means the log missed a reclassification in between, so the
        back-roll is wrong before that point. Counted, never patched -- an
        interpolated industry would be indistinguishable from a real one.
        """
        broken = tail = 0
        for perma, log_ in self.changes.items():
            for a, b in zip(log_, log_[1:]):
                if a.to != b.frm:
                    broken += 1
            cur = self.current.get(perma)
            if cur is not None and log_ and log_[-1].to != cur:
                tail += 1
        self.broken_links = broken
        return {"securities_with_changes": len(self.changes),
                "total_changes": sum(len(v) for v in self.changes.values()),
                "broken_links": broken,
                "tail_mismatches": tail}


def load_sic_history(actions_csv: Path, current_sic: dict[str, int],
                     spans=None) -> SicHistory:
    """Pair the sicchangefrom/sicchangeto rows into a per-security change log.

    `actions.csv` is keyed by ticker, which is reused across companies, so when
    `spans` is supplied each change is resolved to the permaticker that held the
    ticker on the change date. Without `spans` the ticker is used as the key,
    which is only safe on data where no ticker is reused.
    """
    pending: dict[tuple[str, str], dict[str, int]] = {}
    with Path(actions_csv).open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            action = row.get("action")
            if action not in ("sicchangefrom", "sicchangeto"):
                continue
            raw = (row.get("value") or "").strip()
            if not raw:
                continue
            try:
                sic = int(float(raw))
            except ValueError:
                continue
            d = row.get("date") or ""
            if len(d) < 10:
                continue
            pending.setdefault((d, row["ticker"]), {})[action] = sic

    changes: dict[str, list[SicChange]] = {}
    unpaired = unresolved = 0
    for (d, ticker), sides in sorted(pending.items()):
        if len(sides) != 2:
            unpaired += 1
            continue
        ymd = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
        key = ticker
        if spans is not None:
            key = spans.resolve(ticker, ymd)
            if key is None:
                unresolved += 1
                continue
        changes.setdefault(key, []).append(
            SicChange(ymd, sides["sicchangefrom"], sides["sicchangeto"]))
    for v in changes.values():
        v.sort(key=lambda c: c.day)

    hist = SicHistory(changes=changes, current=dict(current_sic))
    stats = hist.validate()
    log.info("sic history: %d securities, %d changes, %d unpaired, %d unresolved, "
             "%d broken links, %d tail mismatches",
             stats["securities_with_changes"], stats["total_changes"], unpaired,
             unresolved, stats["broken_links"], stats["tail_mismatches"])
    return hist
