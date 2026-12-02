"""Fama-French industry classification from SIC codes.

Ken French publishes the SIC-range definitions free (Siccodes49.zip and friends).
They are a pure mapping, so there is no `knowable_at`: the mapping is a research
convention, not a fact about the world we could have been ignorant of. What IS
point-in-time is which SIC an issuer carried at a given moment, which comes from
`issuer_sic_history` and ultimately from filing headers.

File format:

     1 Agric  Agriculture
              0100-0199 Agric production - crops
              0200-0299 Agric production - livestock

An industry header line, then indented SIC ranges. The last industry ("Other")
usually has no ranges: anything unmatched falls there, which is why
`classify()` returns the catch-all rather than None.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

HEADER_RE = re.compile(r"^\s*(\d{1,3})\s+([A-Za-z]\w*)\s*(.*)$")
RANGE_RE = re.compile(r"^\s+(\d{4})-(\d{4})\s*(.*)$")


@dataclass(frozen=True)
class Industry:
    code: int
    abbr: str
    name: str


@dataclass
class FamaFrenchMap:
    scheme: str
    industries: dict[int, Industry]
    #: (low, high, code), sorted. Ranges do not overlap in French's files.
    ranges: list[tuple[int, int, int]]

    def classify(self, sic: int | None) -> Industry | None:
        """Industry for a SIC code, or the catch-all when nothing matches.

        Returns None only when there is no catch-all defined and no range hits,
        which would mean a malformed definitions file rather than an unusual firm.
        """
        if sic is not None:
            for low, high, code in self.ranges:
                if low <= sic <= high:
                    return self.industries[code]
        # French's convention: the highest-numbered industry is "Other".
        if self.industries:
            return self.industries[max(self.industries)]
        return None

    def __len__(self) -> int:
        return len(self.industries)


def parse_definitions(text: str, scheme: str = "ff49") -> FamaFrenchMap:
    industries: dict[int, Industry] = {}
    ranges: list[tuple[int, int, int]] = []
    current: int | None = None

    for line in text.splitlines():
        if not line.strip():
            continue
        if m := RANGE_RE.match(line):
            if current is None:
                log.warning("SIC range before any industry header: %r", line[:60])
                continue
            low, high = int(m.group(1)), int(m.group(2))
            if low > high:
                log.warning("inverted SIC range %d-%d; skipping", low, high)
                continue
            ranges.append((low, high, current))
        elif m := HEADER_RE.match(line):
            current = int(m.group(1))
            industries[current] = Industry(current, m.group(2), m.group(3).strip())

    ranges.sort()
    _warn_on_overlaps(ranges)
    return FamaFrenchMap(scheme, industries, ranges)


def _warn_on_overlaps(ranges: list[tuple[int, int, int]]) -> None:
    """French's ranges should not overlap. If they do, first-match wins and the
    result depends on sort order -- worth knowing about, not worth failing on."""
    for (l1, h1, c1), (l2, h2, c2) in zip(ranges, ranges[1:]):
        if l2 <= h1:
            log.warning("overlapping SIC ranges: %d-%d (ind %d) and %d-%d (ind %d)",
                        l1, h1, c1, l2, h2, c2)


def load_definitions(path: Path, scheme: str = "ff49") -> FamaFrenchMap:
    return parse_definitions(Path(path).read_text(encoding="utf-8"), scheme)


def store(conn, mapping: FamaFrenchMap) -> int:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM ff_industry_map WHERE scheme = %s", (mapping.scheme,))
        rows = 0
        for low, high, code in mapping.ranges:
            ind = mapping.industries[code]
            cur.execute("""
                INSERT INTO ff_industry_map
                    (scheme, industry_code, industry_abbr, sic_low, sic_high)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (scheme, sic_low, sic_high) DO UPDATE SET
                    industry_code = EXCLUDED.industry_code,
                    industry_abbr = EXCLUDED.industry_abbr
            """, (mapping.scheme, code, ind.abbr, low, high))
            rows += 1
    return rows
