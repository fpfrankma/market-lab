"""Structure-preserving HTML table reader.

The v1 extractor flattened every table to a string and hunted for regexes near
the word "production". That destroyed the only thing that tells you what a
number means: its position in a header hierarchy. Defects P2, P4, H1, H3 and
H5 are all consequences of flattening.

This module reads `table -> header hierarchy -> row concept -> cell`, keeping
colspan/rowspan geometry, stacked column headers, the caption text that carries
the table scale, and the coordinates of every cell so any extracted number can
be traced back to the exact place it came from.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from lxml import html as lxml_html

from .units import Period, as_number, parse_period, parse_scale

__all__ = ["Cell", "Table", "read_tables"]

_WS = re.compile(r"[\s   ]+")
_YEARISH = re.compile(r"^\(?\s*((?:19|20)\d{2})\s*\)?\s*(\([a-z0-9]\))?$", re.I)


def _norm(s: str) -> str:
    return _WS.sub(" ", (s or "").replace(" ", " ")).strip()


@dataclass(frozen=True)
class Cell:
    """One grid position, after colspan/rowspan expansion."""

    text: str
    row: int
    col: int
    is_header: bool = False
    #: True when this position was filled by a span rather than its own element.
    spanned: bool = False

    @property
    def number(self) -> float | None:
        return as_number(self.text)

    @property
    def coord(self) -> str:
        return f"r{self.row}c{self.col}"


@dataclass
class Table:
    """A parsed table with its header hierarchy intact."""

    index: int
    grid: list[list[Cell]]
    caption: str = ""
    n_header_rows: int = 0
    depth: int = 0

    # -- geometry ----------------------------------------------------------
    @property
    def n_rows(self) -> int:
        return len(self.grid)

    @property
    def n_cols(self) -> int:
        return max((len(r) for r in self.grid), default=0)

    def cell(self, r: int, c: int) -> Cell | None:
        if 0 <= r < len(self.grid) and 0 <= c < len(self.grid[r]):
            return self.grid[r][c]
        return None

    def text(self) -> str:
        """Flat text. For *discovery only* -- never the authority for a value."""
        return " ".join(c.text for row in self.grid for c in row
                        if c.text and not c.spanned)

    # -- semantics ---------------------------------------------------------
    def column_header(self, col: int) -> str:
        """The stacked header path for a column, top row first.

        Encore's volume columns are titled across five header rows
        (``Average`` / ``Daily`` / ``Floor`` / ``Volume`` / ``(Bbl)``); the
        joined path is what distinguishes them from the adjacent price and
        fair-value columns. Flattening lost exactly this (defect H5).
        """
        parts: list[str] = []
        for r in range(self.n_header_rows):
            c = self.cell(r, col)
            if c is None or not c.text:
                continue
            if parts and parts[-1] == c.text:
                continue
            parts.append(c.text)
        return " ".join(parts)

    def row_label(self, row: int) -> str:
        """The concept named by a row: its leading non-data cells.

        A bare four-digit year is label, not data. Hedge schedules put the
        contract year in the first column, and treating it as a number ended
        the label before it began -- half of defect H3.
        """
        parts: list[str] = []
        for c in self.grid[row] if row < len(self.grid) else []:
            if c.number is not None and not _YEARISH.match(c.text):
                break
            if c.text and (not parts or parts[-1] != c.text):
                parts.append(c.text)
        return " ".join(parts)

    def section_label(self, row: int) -> str | None:
        """The label of a body row that titles the rows beneath it.

        Filings state a concept once and then list units under it::

            Production (Daily):
              Oil (Bbls)        27,925
            Proved Reserves:
              Oil (MBbls)      134,978

        Both rows read `Oil (...)`. Only the section above them says which is
        production and which is a reserve -- and v1, reading row labels alone,
        took the reserve.
        """
        if row < self.n_header_rows or row >= self.n_rows:
            return None
        filled = [c for c in self.grid[row] if c.text and not c.spanned]
        if not filled:
            return None
        if any(c.number is not None and not _YEARISH.match(c.text)
               for c in filled):
            return None
        label = " ".join(dict.fromkeys(c.text for c in filled))
        return label or None

    def row_is_section(self, row: int) -> bool:
        """True for a body row that names a period but carries no data.

        Encore's ``2009(a)`` row is one of these. v1 required the year to sit
        in the row that held the volume, so every real position below such a
        header was dropped (defect H3).
        """
        if row < self.n_header_rows or row >= self.n_rows:
            return False
        texts = [c.text for c in self.grid[row] if c.text and not c.spanned]
        nums = [c for c in self.grid[row]
                if c.number is not None and not c.spanned]
        if not texts:
            return False
        if any(_YEARISH.match(t) for t in texts) and not nums:
            return True
        # A lone year cell whose only "number" is that year.
        if len(nums) <= 1 and len(texts) <= 2:
            joined = " ".join(texts)
            if _YEARISH.match(joined.strip()):
                return True
        return False

    def scale(self) -> float | None:
        """Table-wide numeric scale, from the caption only.

        A scale declared inside one column's header -- Encore's ``Asset Fair
        Market Value (In thousands)`` -- governs that column and nothing else.
        Applying it to the barrel columns beside it would be a clean 1,000x
        error, which is precisely the class of defect this project exists to
        remove. Use `column_scale` to resolve a scale for a specific cell.
        """
        return parse_scale(self.caption)

    def column_scale(self, col: int) -> float | None:
        """Scale governing one column: its own header, else the caption."""
        s = parse_scale(self.column_header(col))
        if s is not None:
            return s
        return parse_scale(self.caption)

    def column_period(self, col: int, fiscal_end: date | None = None) -> Period | None:
        """The reporting period a column belongs to, from its header path."""
        return parse_period(self.column_header(col), fiscal_end)

    def header_text(self) -> str:
        return " ".join(self.cell(r, c).text
                        for r in range(self.n_header_rows)
                        for c in range(self.n_cols)
                        if self.cell(r, c) and self.cell(r, c).text)


# --------------------------------------------------------------------------
# parsing
# --------------------------------------------------------------------------

def _expand(el) -> tuple[list[list[Cell]], int]:
    """Expand one <table> into a dense grid honouring colspan and rowspan."""
    grid: list[list[Cell]] = []
    pending: dict[tuple[int, int], tuple[str, bool]] = {}   # (row, col) -> text
    r = 0
    for tr in el.xpath(".//tr"):
        # A <tr> belonging to a nested table is handled by that table.
        if tr.xpath("ancestor::table[1]") and tr.xpath("ancestor::table[1]")[0] is not el:
            continue
        row: list[Cell] = []
        c = 0
        for td in tr.xpath("./td|./th"):
            while (r, c) in pending:
                txt, hdr = pending.pop((r, c))
                row.append(Cell(txt, r, c, hdr, spanned=True))
                c += 1
            txt = _norm(td.text_content())
            is_hdr = td.tag == "th"
            try:
                cs = max(1, int(td.get("colspan", "1")))
            except ValueError:
                cs = 1
            try:
                rs = max(1, int(td.get("rowspan", "1")))
            except ValueError:
                rs = 1
            cs, rs = min(cs, 64), min(rs, 64)
            for k in range(cs):
                row.append(Cell(txt, r, c + k, is_hdr, spanned=k > 0))
                for extra in range(1, rs):
                    pending[(r + extra, c + k)] = (txt, is_hdr)
            c += cs
        while (r, c) in pending:
            txt, hdr = pending.pop((r, c))
            row.append(Cell(txt, r, c, hdr, spanned=True))
            c += 1
        grid.append(row)
        r += 1

    width = max((len(x) for x in grid), default=0)
    for i, row in enumerate(grid):
        while len(row) < width:
            row.append(Cell("", i, len(row)))
    return grid, width


def _count_header_rows(grid: list[list[Cell]]) -> int:
    """Rows above the first data row, i.e. the rows that title the columns.

    A data row holds a number that is not a bare four-digit year -- column
    headers are routinely just ``2011 | 2010``. Blank spacer rows between
    header rows do not end the header: inline XBRL filings are full of them,
    and treating one as the end of the header throws away the rows carrying
    the units and the periods.

    The header still stops early at a row with text only in the stub column,
    once some earlier row has titled the columns. Such a row titles nothing --
    ``Net Production:``, ``Oil (mbbl):``, ``Swap Contracts`` -- it opens a
    section of the body, and the concept it declares governs the rows beneath.
    """
    n = 0
    titled_a_column = False
    for i, row in enumerate(grid):
        filled = [c for c in row if c.text and not c.spanned]
        if any(c.number is not None and not _YEARISH.match(c.text)
               for c in filled):
            break
        if filled:
            stub_only = all(c.col == 0 for c in filled)
            if stub_only and (titled_a_column
                              or _YEARISH.match(filled[0].text)):
                break
            if not stub_only:
                titled_a_column = True
        n = i + 1
        if n >= 12:
            break
    return min(n, len(grid))


def _caption_for(el, limit: int = 400) -> str:
    """Text immediately preceding a table.

    Scale declarations ("(in thousands)") and section titles ("Net
    Production:") live in the paragraph above the table at least as often as
    inside it.
    """
    out: list[str] = []
    node = el
    hops = 0
    while node is not None and sum(len(s) for s in out) < limit and hops < 40:
        prev = node.getprevious()
        while prev is not None and sum(len(s) for s in out) < limit and hops < 40:
            hops += 1
            try:
                t = _norm(prev.text_content())
            except (ValueError, AttributeError):
                t = ""      # comments and processing instructions carry no text
            if t:
                out.append(t)
            prev = prev.getprevious()
        node = node.getparent()
    return " ".join(reversed(out))[-limit:]


def read_tables(body: str, innermost_only: bool = True) -> list[Table]:
    """Parse every table in an HTML document.

    SEC filings use tables for page layout, so an outer table is often just a
    frame around the real one. With `innermost_only`, tables that contain
    another table are skipped -- but their caption text is still available to
    the inner table through `_caption_for`.
    """
    try:
        doc = lxml_html.fromstring(body)
    except Exception:
        return []
    out: list[Table] = []
    for i, el in enumerate(doc.xpath("//table")):
        if innermost_only and el.xpath(".//table"):
            continue
        grid, width = _expand(el)
        if not grid or width == 0:
            continue
        nh = _count_header_rows(grid)
        out.append(Table(
            index=i,
            grid=grid,
            caption=_caption_for(el),
            n_header_rows=nh,
            depth=len(el.xpath("ancestor::table")),
        ))
    return out


def render(t: Table, max_rows: int = 40, width: int = 22) -> str:
    """Human-readable dump of a table. Used for hand adjudication."""
    lines = [f"--- table {t.index} | header_rows={t.n_header_rows} "
             f"| scale={t.scale()} | {t.n_rows}x{t.n_cols}",
             f"    caption: {t.caption[-200:]}"]
    for r in range(min(t.n_rows, max_rows)):
        cells = []
        for c in range(t.n_cols):
            cell = t.cell(r, c)
            s = "" if cell is None or cell.spanned else cell.text
            cells.append(s[:width])
        mark = "H" if r < t.n_header_rows else ("S" if t.row_is_section(r) else " ")
        if any(cells):
            lines.append(f" {mark}{r:3d} | " + " | ".join(x for x in cells))
    if t.n_rows > max_rows:
        lines.append(f"    ... {t.n_rows - max_rows} more rows")
    return "\n".join(lines)
