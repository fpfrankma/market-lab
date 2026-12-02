"""MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V2 -- hand-adjudication support.

Displays the disclosure evidence in a gold-sample filing so a human can read
the actual numbers and record truth. This script *shows* filings; it decides
nothing. Truth is written by hand into
`data/derived/measurement_v2_gold_truth.json`, keyed by accession, leaving the
frozen sample file untouched.

Two views:

* ``--view rows`` (default) -- an inventory of every candidate oil-volume row
  in the document: table, row label, column header, raw cell value. Compact
  enough to read a dozen filings at a time.
* ``--view table --table N`` -- a full rendering of one table, for the cases
  the inventory cannot settle.

No returns, prices or market data are loaded here.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marketlab.measurement.tables import Table, read_tables  # noqa: E402
from marketlab.measurement.units import (RESERVE_CONCEPT,  # noqa: E402
                                         Dimension, classify_commodity,
                                         parse_unit)

DERIVED = ROOT / "data/derived"
SAMPLE = DERIVED / "measurement_v2_gold_sample.json"
SPLIT = DERIVED / "measurement_v2_split.json"
TRUTH = DERIVED / "measurement_v2_gold_truth.json"

_BBL_TOK = re.compile(r"\b(mm?bbls?|bbls?|barrels?|bopd|bo/d)\b", re.I)
_OIL_ROW = re.compile(r"\b(oil|crude|liquids?|condensate)\b", re.I)
_MONEY = re.compile(r"\$|\bsales\b|\brevenues?\b|\bincome\b|\bexpenses?\b"
                    r"|\bcosts?\b|\bvalue\b|\bprice", re.I)
_PROD_CTX = re.compile(r"\bproduction\b|\bproduced\b|\bvolumes?\b|\bdaily\b"
                       r"|\boutput\b", re.I)
_HEDGE_CTX = re.compile(r"\bswaps?\b|\bcollars?\b|\bputs?\b|\bfloors?\b"
                        r"|\bceilings?\b|\bcaps?\b|\bderivative\b|\bhedg\w+"
                        r"|costless|three[-\s]way|\bnotional\b", re.I)
_NO_HEDGE = re.compile(
    r"[^.]{0,170}\b(no|not|none|without)\b[^.]{0,110}"
    r"(hedg\w+|derivative|swap|collar)[^.]{0,150}\.", re.I)


def _nums(t: Table, r: int) -> list[tuple[int, float]]:
    out = []
    for c in range(t.n_cols):
        cell = t.cell(r, c)
        if cell is None or cell.spanned:
            continue
        v = cell.number
        if v is not None:
            out.append((c, v))
    return out


def _dollar_left(t: Table, r: int, c: int) -> bool:
    for back in (1, 2):
        cell = t.cell(r, c - back)
        if cell is not None and cell.text.strip() in {"$", "US$"}:
            return True
    return False


def _short(s: str, n: int) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "~"


def production_rows(ts: list[Table]) -> list[str]:
    """Every body row that could be an oil production volume."""
    out: list[str] = []
    for t in ts:
        ctx = " ".join(t.column_header(c) for c in range(t.n_cols)) + " " + t.caption
        if not _PROD_CTX.search(t.text() + " " + t.caption):
            continue
        for r in range(t.n_header_rows, t.n_rows):
            lab = t.row_label(r)
            if not lab or not _OIL_ROW.search(lab):
                continue
            if RESERVE_CONCEPT.search(lab):
                continue
            nums = _nums(t, r)
            if not nums:
                continue
            money = bool(_MONEY.search(lab)) or any(_dollar_left(t, r, c)
                                                    for c, _ in nums)
            if money:
                continue                     # revenue rows are not production
            unit_src = (lab if _BBL_TOK.search(lab)
                        else ("CTX" if _BBL_TOK.search(ctx) else ""))
            concept = classify_commodity(lab).value
            cols = "  ".join(f"[{c}]{v:,.6g}" for c, v in nums[:8])
            out.append(f"   t{t.index:<4d} {concept:<18s} {_short(lab, 40):<40s} {cols}")
            out.append(f"        scale={t.scale()} unit_from={_short(unit_src, 40)!r}"
                       f"  cols: " + " || ".join(
                           _short(t.column_header(c), 30) for c, _ in nums[:4]))
    return out


def hedge_rows(ts: list[Table]) -> list[str]:
    """Every numeric row in a derivative table that mentions barrels."""
    out: list[str] = []
    for t in ts:
        headers = [t.column_header(c) for c in range(t.n_cols)]
        ctx = " ".join(headers) + " " + t.caption
        labels = " ".join(t.row_label(r)
                          for r in range(t.n_header_rows, t.n_rows))
        sections = " ".join(t.section_label(r) or ""
                            for r in range(t.n_header_rows, t.n_rows))
        # A derivative schedule names its instrument in the caption, the
        # column headers, or a section row ("Swap Contracts"). Matching any
        # row label drags in every operating table with a fair-value line.
        if not _HEDGE_CTX.search(ctx + " " + sections):
            continue
        if not _BBL_TOK.search(ctx + " " + labels):
            continue
        # A schedule of positions has at least one barrel *volume* column.
        # Without this, price and differential tables -- which are full of
        # "$/Bbl" -- present themselves as hedge disclosures.
        has_vol = False
        for c in range(t.n_cols):
            for hr in range(t.n_header_rows - 1, -1, -1):
                cell = t.cell(hr, c)
                if cell is None or not cell.text:
                    continue
                u = parse_unit(cell.text)
                if u is None:
                    continue
                if (u.dimension is Dimension.VOLUME
                        and _BBL_TOK.search(cell.text)):
                    has_vol = True
                break
            if has_vol:
                break
        if not has_vol:
            continue
        numeric_cols = sorted({c for r in range(t.n_header_rows, t.n_rows)
                               for c, _ in _nums(t, r)})
        if not numeric_cols:
            continue
        out.append(f"   t{t.index} caption: {_short(t.caption[-160:], 160)}")
        for c in numeric_cols:
            h = headers[c] if c < len(headers) else ""
            if not h:
                continue
            u = parse_unit(h)
            out.append(f"        col {c:2d}: {(u.dimension.value if u else '-'):8s} "
                       f"{_short(h, 60)}")
        for r in range(t.n_header_rows, t.n_rows):
            nums = _nums(t, r)
            if not nums:
                continue
            lab = t.row_label(r)
            cells = []
            for c, v in nums[:10]:
                h = headers[c] if c < len(headers) else ""
                u = parse_unit(h)
                kind = ("$" if ((u and u.dimension is Dimension.CURRENCY)
                                or _dollar_left(t, r, c)) else
                        ("p" if u and u.dimension is Dimension.PRICE else
                         ("V" if u and u.dimension is Dimension.VOLUME else "?")))
                cells.append(f"[{c}{kind}]{v:,.6g}")
            out.append(f"     r{r:<3d} {_short(lab, 26):<26s} " + "  ".join(cells))
    return out


_INLINE_VOL = re.compile(
    r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(MMBbls?|MBbls?|Bbls?)\s*(?:/|per\s+)?"
    r"\s*(day|d|month|mo)?\b", re.I)


def inline_volumes(ts: list[Table]) -> list[str]:
    """Hedge volumes written into a row label rather than a column.

    Unit Corp writes the whole position on one line: "Apr'10 - Dec'10 Crude
    oil - swap 1,500 Bbl/day". No column holds it.
    """
    out: list[str] = []
    for t in ts:
        blob = t.caption + " " + t.header_text()
        for r in range(t.n_header_rows, t.n_rows):
            lab = t.row_label(r)
            if not lab or not _INLINE_VOL.search(lab):
                continue
            if not (_HEDGE_CTX.search(lab) or _HEDGE_CTX.search(blob)):
                continue
            out.append(f"   t{t.index} r{r}: {_short(lab, 118)}")
    return out


def derivative_tables(ts: list[Table]) -> list[str]:
    """Any table whose caption or headers speak of derivatives."""
    out: list[str] = []
    for t in ts:
        blob = t.caption[-200:] + " " + t.header_text()
        if not _HEDGE_CTX.search(blob):
            continue
        if not _BBL_TOK.search(t.text() + " " + blob):
            continue
        rows = [r for r in range(t.n_header_rows, t.n_rows) if _nums(t, r)]
        if not rows:
            continue
        out.append(f"   t{t.index}: {_short(t.caption[-130:], 130)}")
        for c in range(t.n_cols):
            h = t.column_header(c)
            if h:
                u = parse_unit(h)
                out.append(f"       col {c:2d} {(u.dimension.value if u else '-'):8s} "
                           f"{_short(h, 56)}")
        for r in rows[:10]:
            out.append(f"     r{r:<3d} {_short(t.row_label(r), 34):<34s} "
                       + "  ".join(f"[{c}]{v:,.6g}" for c, v in _nums(t, r)[:7]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--count", type=int, default=6)
    ap.add_argument("--view", choices=["rows", "table"], default="rows")
    ap.add_argument("--table", type=int, default=None)
    ap.add_argument("--kind", choices=["production", "hedge", "both"],
                    default="both")
    ap.add_argument("--only", default=None, help="single accession")
    ap.add_argument("--maxlines", type=int, default=26)
    ap.add_argument("--group", choices=["dev", "score", "all"], default="all",
                    help="restrict to one side of the frozen split")
    args = ap.parse_args()

    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    docs = sample["documents"]
    if args.group != "all":
        split = json.loads(SPLIT.read_text(encoding="utf-8"))
        keep = set(split[args.group])
        docs = [d for d in docs if d["accession"] in keep]
    idx = {d["accession"]: i for i, d in enumerate(docs)}
    if args.only:
        sel = [(idx[a["accession"]], a) for a in docs
               if a["accession"] == args.only]
    else:
        sel = list(enumerate(docs))[args.start:args.start + args.count]

    for i, d in sel:
        body = (ROOT / d["path"]).read_text(encoding="utf-8", errors="replace")
        ts = read_tables(body)
        print("=" * 92)
        print(f"[{i}] {d['ticker']} {d['form']} report={d['report_date']} "
              f"acc={d['accession']}  v1_prod={d['v1_oil_prod_bbl']} "
              f"v1_hedge={d['v1_hedged_bbl']} v1_state={d['v1_state']}")

        if args.view == "table":
            for t in ts:
                if t.index != args.table:
                    continue
                print(f"  caption: ...{t.caption[-200:]}")
                for r in range(t.n_rows):
                    cells = [("" if (c := t.cell(r, k)) is None or c.spanned
                              else c.text)[:18] for k in range(t.n_cols)]
                    if any(cells):
                        mark = ("H" if r < t.n_header_rows else
                                ("S" if t.row_is_section(r) else " "))
                        print(f"  {mark}{r:3d} | " + " | ".join(cells))
            continue

        if args.kind in ("production", "both"):
            print("  [PRODUCTION ROWS]")
            lines = production_rows(ts)
            for ln in lines[:args.maxlines]:
                print(ln)
            if len(lines) > args.maxlines:
                print(f"   ... {len(lines) - args.maxlines} more lines")
            if not lines:
                print("   (no oil-volume row found)")
        if args.kind in ("hedge", "both"):
            print("  [HEDGE ROWS]")
            lines = hedge_rows(ts)
            for ln in lines[:args.maxlines]:
                print(ln)
            if len(lines) > args.maxlines:
                print(f"   ... {len(lines) - args.maxlines} more lines")
            if not lines:
                print("   (no barrel-volume hedge column found)")
                inl = inline_volumes(ts)
                if inl:
                    print("   [VOLUMES INSIDE ROW LABELS]")
                    for ln in inl[:12]:
                        print(ln)
                dt = derivative_tables(ts)
                if dt:
                    print("   [DERIVATIVE TABLES]")
                    for ln in dt[:args.maxlines]:
                        print(ln)
                if not inl and not dt:
                    flat = " ".join(re.sub(r"<[^>]+>", " ", body).split())
                    m = _NO_HEDGE.search(flat)
                    if m:
                        print("   negative statement: "
                              + _short(m.group(0), 210))
    return 0


if __name__ == "__main__":
    sys.exit(main())
