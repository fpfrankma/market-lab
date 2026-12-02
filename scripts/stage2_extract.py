"""Stage 2 coverage extraction: hedge volumes and oil production from the corpus.

Coverage and extraction-quality measurement only. **No return of any kind is
computed or read**, and no regression is run. The output is the evidence the
pre-registered coverage gate is evaluated on.

Every definition used here comes from `marketlab.studies.hedge_exposure`, which
was frozen and tested before the corpus was downloaded.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketlab.studies.hedge_exposure import (                    # noqa: E402
    DenominatorBasis, DisclosureState, HedgePosition, add_months, classify_ratio,
    next_year_hedged_volume, to_barrels, UnitError,
)

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("extract")

ROOT = Path(__file__).resolve().parent.parent
EDGAR = ROOT / "data/vendor/edgar"
DERIVED = ROOT / "data/derived"

TABLE = re.compile(r"<table[^>]*>(.*?)</table>", re.I | re.S)
ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.I | re.S)
CELL = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.I | re.S)
TAG = re.compile(r"<[^>]+>")
NUM = re.compile(r"^\(?\$?\s*([\d]{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*\)?$")

INSTR = re.compile(r"\b(swap|collar|put|floor|ceiling|three[- ]way|costless)\b", re.I)
BASIS = re.compile(r"\b(basis|differential)\b", re.I)
OIL_HINT = re.compile(r"\b(oil|crude|WTI|liquids)\b", re.I)
GAS_HINT = re.compile(r"\b(gas|MMBtu|Mcf|MMcf|Bcf|henry hub)\b", re.I)
NGL_HINT = re.compile(r"\b(NGL|natural gas liquids)\b", re.I)
BBL_UNIT = re.compile(r"\b(MBbls?|MMBbls?|Bbls?|BOPD|Bbls?\s*/\s*d)\b", re.I)
PROD_HINT = re.compile(r"\bproduction\b", re.I)
NO_HEDGE = re.compile(
    r"(we (do|did) not (currently )?(use|have|hold|enter into|utilize)[^.]{0,60}"
    r"(derivative|hedg|commodity)"
    r"|no (commodity )?(derivative|hedg)[a-z]* (instruments|contracts|positions)"
    r"[^.]{0,40}(outstanding|in place|as of)"
    r"|not (currently )?(a )?part(y|ies) to any (commodity )?(derivative|hedg))", re.I)
HEDGE_WORD = re.compile(r"\b(hedg\w+|derivative instrument|commodity derivative)\b", re.I)
YEARQ = re.compile(r"\b(20[01]\d)\b")


def text_of(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(TAG.sub(" ", fragment))).strip()


def cells(row_html: str) -> list[str]:
    return [text_of(c) for c in CELL.findall(row_html)]


def as_number(s: str) -> float | None:
    s = s.replace("—", "").replace("–", "").strip()
    m = NUM.match(s)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def year_from(cells_: list[str]) -> int | None:
    for c in cells_:
        m = YEARQ.search(c)
        if m:
            return int(m.group(1))
    return None


def scan_document(body: str, report_date: date) -> dict:
    """Extract oil hedge volumes and oil production from one filing.

    Conservative by design: a table only contributes hedge volume if it names an
    instrument, carries a barrel unit and mentions oil rather than only gas. The
    goal is a defensible coverage number, not maximal recall.
    """
    out = {"hedge_tables": 0, "oil_hedge_tables": 0, "positions": [],
           "gas_only_tables": 0, "unsplit_liquids": False,
           "prod_tables": 0, "oil_prod_bbl": None,
           "explicit_no_hedge": False, "mentions_hedging": False}

    plain = text_of(body)
    out["mentions_hedging"] = bool(HEDGE_WORD.search(plain))
    out["explicit_no_hedge"] = bool(NO_HEDGE.search(plain))

    for frag in TABLE.findall(body):
        t = text_of(frag)
        if not t:
            continue
        has_instr = bool(INSTR.search(t))
        has_bbl = bool(BBL_UNIT.search(t))
        oily = bool(OIL_HINT.search(t))
        gassy = bool(GAS_HINT.search(t))

        if has_instr and (has_bbl or gassy):
            out["hedge_tables"] += 1
            if not oily and gassy:
                out["gas_only_tables"] += 1
                continue
            if not has_bbl:
                continue
            if NGL_HINT.search(t) and not re.search(r"\boil\b|\bcrude\b", t, re.I):
                out["unsplit_liquids"] = True
                continue
            out["oil_hedge_tables"] += 1
            out["positions"].extend(_positions(frag, t, report_date))

        if PROD_HINT.search(t) and has_bbl and oily:
            out["prod_tables"] += 1
            v = _production(frag)
            if v and (out["oil_prod_bbl"] is None or v > out["oil_prod_bbl"]):
                out["oil_prod_bbl"] = v
    return out


def _unit_for(text: str) -> str | None:
    m = BBL_UNIT.search(text)
    if not m:
        return None
    u = m.group(1).lower().replace(" ", "")
    return {"bbl": "bbl", "bbls": "bbl", "mbbl": "mbbl", "mbbls": "mbbl",
            "mmbbl": "mmbbl", "mmbbls": "mmbbl", "bopd": "bopd",
            "bbl/d": "bbl/d", "bbls/d": "bbl/d"}.get(u)


def _positions(frag: str, table_text: str, report_date: date
               ) -> list[HedgePosition]:
    """One position per row that carries a year and a volume."""
    unit = _unit_for(table_text) or "bbl"
    is_basis_table = bool(BASIS.search(table_text))
    pos: list[HedgePosition] = []
    for r in ROW.findall(frag):
        cs = cells(r)
        if len(cs) < 2:
            continue
        joined = " ".join(cs)
        yr = year_from(cs)
        if yr is None:
            continue
        nums = [as_number(c) for c in cs]
        nums = [n for n in nums if n is not None and n >= 1]
        if not nums:
            continue
        vol_raw = max(nums)
        if vol_raw > 5e8:                       # not a volume; a dollar figure
            continue
        days = 365
        try:
            vol = to_barrels(vol_raw, unit, days=days)
        except UnitError:
            continue
        start = date(yr, 1, 1)
        end = date(yr + 1, 1, 1)
        if end <= report_date or start >= add_months(report_date, 12):
            continue
        pos.append(HedgePosition(
            start, end, "disclosed", vol,
            is_basis=is_basis_table or bool(BASIS.search(joined)),
            leg_of=None))
    return pos


def _production(frag: str) -> float | None:
    """Largest plausible annual oil volume in a production table."""
    best = None
    unit = None
    for r in ROW.findall(frag):
        cs = cells(r)
        if not cs:
            continue
        line = " ".join(cs)
        u = _unit_for(line)
        if u:
            unit = u
        if not re.search(r"\b(oil|crude)\b", line, re.I):
            continue
        nums = [as_number(c) for c in cs]
        nums = [n for n in nums if n is not None and n > 0]
        if not nums:
            continue
        try:
            v = to_barrels(max(nums), unit or "mbbl", days=365)
        except UnitError:
            continue
        if 1e3 <= v <= 5e9 and (best is None or v > best):
            best = v
    return best


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    manifest = [json.loads(l) for l in
                (EDGAR / "manifest.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit:
        manifest = manifest[:args.limit]
    log.info("documents to scan: %d", len(manifest))

    rows, tally = [], Counter()
    for n, m in enumerate(manifest, 1):
        p = ROOT / m["path"]
        if not p.exists():
            tally[DisclosureState.EXTRACTION_FAILED] += 1
            continue
        rd = m.get("report_date") or ""
        if len(rd) < 10:
            tally[DisclosureState.EXTRACTION_FAILED] += 1
            continue
        report_date = date(int(rd[:4]), int(rd[5:7]), int(rd[8:10]))
        try:
            body = p.read_bytes().decode("utf-8", "replace")
            res = scan_document(body, report_date)
        except Exception as exc:                                  # noqa: BLE001
            log.warning("%s parse failed: %s", m["accession"], type(exc).__name__)
            tally[DisclosureState.EXTRACTION_FAILED] += 1
            continue

        hedged, st = next_year_hedged_volume(res["positions"], report_date)
        # Persist the positions themselves. Assembly must be able to re-window
        # them onto the FORMATION cutoff's own next-12-month window, because a
        # hedge book that has expired by then is not current exposure and is
        # never carried forward.
        positions = [{"start": p_.start.isoformat(), "end": p_.end.isoformat(),
                      "volume_bbl": p_.volume_bbl, "is_basis": p_.is_basis}
                     for p_ in res["positions"]]
        if res["oil_prod_bbl"] is None:
            state = DisclosureState.NOT_OIL_PRODUCER
        elif hedged > 0:
            state = DisclosureState.QUANTIFIED_HEDGE
        elif res["explicit_no_hedge"]:
            state = DisclosureState.EXPLICITLY_UNHEDGED
        elif res["mentions_hedging"] or res["unsplit_liquids"] or res["hedge_tables"]:
            state = DisclosureState.HEDGE_MENTIONED_UNQUANTIFIABLE
        else:
            state = DisclosureState.NO_HEDGE_DISCLOSURE
        tally[state] += 1

        ratio = (hedged / res["oil_prod_bbl"]) if res["oil_prod_bbl"] else None
        rows.append({
            "permaticker": m["permaticker"], "ticker": m["ticker"],
            "form": m["form"], "filing_date": m["filing_date"],
            "report_date": m["report_date"], "acceptance": m["acceptance"],
            "accession": m["accession"], "sha256": m["sha256"][:16],
            "state": state.value,
            "oil_prod_bbl": res["oil_prod_bbl"],
            "hedged_bbl": hedged if hedged > 0 else None,
            "raw_hedge_ratio": ratio,
            "band": classify_ratio(ratio) if ratio is not None else None,
            "oil_hedge_tables": res["oil_hedge_tables"],
            "gas_only_tables": res["gas_only_tables"],
            "prod_tables": res["prod_tables"],
            "positions_counted": st["counted"],
            "basis_excluded": st["basis_excluded"],
            "positions": positions,
            "explicit_no_hedge": res["explicit_no_hedge"],
            "mentions_hedging": res["mentions_hedging"],
            "denominator_basis": DenominatorBasis.TRAILING_PRODUCTION.value,
        })
        if n % 500 == 0:
            log.info("%d/%d scanned", n, len(manifest))

    out = {"documents": len(manifest), "state_tally": {k.value: v for k, v in tally.items()},
           "rows": rows}
    (DERIVED / "stage2_extraction.json").write_text(
        json.dumps(out, indent=1), encoding="utf-8")
    log.info("states: %s", {k.value: v for k, v in tally.items()})
    print(json.dumps({k.value: v for k, v in tally.items()}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
