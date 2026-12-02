"""Stage 2 attrition breakdown: where the 367 selected securities went.

Read-only measurement. No return is computed. Answers, in order:
  * why the non-filing securities produced no 10-K/10-Q;
  * whether they would ever have been eligible at a Stage-2 formation date;
  * how many filing firms are positive-production oil producers;
  * how many ever yield a quantified hedge volume;
  * how many ever yield a valid denominator within 450 days.
"""
from __future__ import annotations

import csv
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from marketlab.config import Config                                # noqa: E402

VENDOR = ROOT / "data/vendor/sharadar"
EDGAR = ROOT / "data/vendor/edgar"
DERIVED = ROOT / "data/derived"
CIK_RE = re.compile(r"CIK=(\d{1,10})")
FORMATIONS = [y * 100 + m for y in range(2007, 2015) for m in (3, 6, 9, 12)
              if (y, m) >= (2007, 12)]


def main():
    user_agent = Config.load(ROOT / ".env").sec_user_agent()
    idx = json.loads((DERIVED / "stage2_corpus_index.json").read_text(encoding="utf-8"))
    manifest = [json.loads(l) for l in
                (EDGAR / "manifest.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    ext = json.loads((DERIVED / "stage2_extraction.json").read_text(encoding="utf-8"))

    filing = {r["permaticker"] for r in manifest}
    selected = set(idx)
    nonfiling = sorted(selected - filing)
    print(f"selected {len(selected)}, filing {len(filing)}, non-filing {len(nonfiling)}")

    # ---- would the non-filers ever have been eligible anyway? --------------
    betas = np.load(DERIVED / "orf_v3_betas.npz", allow_pickle=True)
    b_ix = {p: i for i, p in enumerate(betas["permatickers"])}
    q_ix = {int(q): i for i, q in enumerate(betas["qms"])}
    cb = betas["cbeta"]
    fcols = [q_ix[q] for q in FORMATIONS if q in q_ix]

    def ever_has_beta(p):
        i = b_ix.get(p)
        return bool(i is not None and np.isfinite(cb[i, fcols]).any())

    nf_with_beta = [p for p in nonfiling if ever_has_beta(p)]
    f_with_beta = [p for p in filing if ever_has_beta(p)]
    print(f"non-filers that ever have a v3 commodityBeta: {len(nf_with_beta)}")
    print(f"filers     that ever have a v3 commodityBeta: {len(f_with_beta)}")

    # ---- what DO the non-filers file? -------------------------------------
    cik = {}
    with (VENDOR / "tickers.csv").open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            p = row["permaticker"]
            if p in selected and p not in cik:
                m = CIK_RE.search(row.get("secfilings") or "")
                cik[p] = (m.group(1).zfill(10) if m else None, row["ticker"])

    s = requests.Session()
    s.headers.update({"User-Agent": user_agent,
                      "Accept-Encoding": "gzip, deflate"})
    reasons = Counter()
    detail = []
    last = 0.0
    for n, p in enumerate(nonfiling, 1):
        c, tkr = cik.get(p, (None, "?"))
        if not c:
            reasons["NO_CIK_IN_VENDOR_METADATA"] += 1
            continue
        w = 0.25 - (time.monotonic() - last)
        if w > 0:
            time.sleep(w)
        try:
            r = s.get(f"https://data.sec.gov/submissions/CIK{c}.json", timeout=60)
            last = time.monotonic()
            if r.status_code != 200:
                reasons[f"SUBMISSIONS_HTTP_{r.status_code}"] += 1
                continue
            j = r.json()
        except Exception as exc:                                   # noqa: BLE001
            reasons["SUBMISSIONS_ERROR"] += 1
            continue
        rec = j["filings"]["recent"]
        forms = set(rec["form"])
        dates = rec["filingDate"]
        in_window = [d for d in dates if "2007-01-01" <= d <= "2014-12-31"]
        has_annual = {"20-F", "40-F", "6-K"} & forms
        if has_annual and not ({"10-K", "10-Q"} & forms):
            why = "FOREIGN_PRIVATE_ISSUER"
        elif not dates:
            why = "NO_FILINGS_AT_ALL"
        elif not in_window and min(dates) > "2014-12-31":
            why = "FIRST_FILED_AFTER_WINDOW"
        elif not in_window and max(dates) < "2007-01-01":
            why = "LAST_FILED_BEFORE_WINDOW"
        elif not ({"10-K", "10-Q"} & forms):
            why = "NEVER_FILED_10K_OR_10Q"
        else:
            why = "10K_10Q_EXISTS_BUT_NONE_IN_WINDOW"
        reasons[why] += 1
        detail.append({"permaticker": p, "ticker": tkr, "reason": why,
                       "ever_eligible_beta": ever_has_beta(p),
                       "forms": sorted(forms)[:6]})
        if n % 40 == 0:
            print(f"  {n}/{len(nonfiling)} non-filers classified")

    print("\nnon-filer reasons:", json.dumps(dict(reasons), indent=1))
    nf_reason_eligible = Counter(d["reason"] for d in detail if d["ever_eligible_beta"])
    print("of which ever had a commodityBeta:", json.dumps(dict(nf_reason_eligible), indent=1))

    # ---- funnel over the 193 filing firms ---------------------------------
    rows = ext["rows"]
    by_firm = defaultdict(list)
    for r in rows:
        by_firm[r["permaticker"]].append(r)
    prod_firms = {p for p, v in by_firm.items() if any(x["oil_prod_bbl"] for x in v)}
    hedge_firms = {p for p, v in by_firm.items() if any(x["hedged_bbl"] for x in v)}

    cov_path = DERIVED / "stage2_coverage.json"
    valid_denom_firms, elig_firms = set(), set()
    if cov_path.exists():
        cov = json.loads(cov_path.read_text(encoding="utf-8"))
        for r in cov["rows"]:
            valid_denom_firms.add(r["permaticker"])
            if r["primary_eligible"]:
                elig_firms.add(r["permaticker"])

    funnel = {
        "selected_securities": len(selected),
        "produced_any_10K_or_10Q": len(filing),
        "ever_positive_oil_production": len(prod_firms),
        "ever_quantified_hedge_volume": len(hedge_firms),
        "ever_valid_denominator_within_450d": len(valid_denom_firms),
        "ever_primary_eligible": len(elig_firms),
        "of_filers_ever_with_commodityBeta": len(f_with_beta),
    }
    print("\nFUNNEL:", json.dumps(funnel, indent=1))

    out = {"funnel": funnel, "nonfiler_reasons": dict(reasons),
           "nonfiler_reasons_among_ever_eligible": dict(nf_reason_eligible),
           "nonfilers_ever_eligible": len(nf_with_beta),
           "nonfiler_detail": detail}
    (DERIVED / "stage2_attrition.json").write_text(
        json.dumps(out, indent=1), encoding="utf-8")
    print("\nwritten -> stage2_attrition.json")


if __name__ == "__main__":
    main()
