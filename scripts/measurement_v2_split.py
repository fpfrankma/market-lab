"""Freeze the development / scoring split of the V2 gold sample.

Parser repair is being developed *against* gold-sample filings, so accuracy
measured on those same filings is in-sample and would overstate the result.
The sample is therefore split once, now, before any further adjudication:

* ``DEV``   -- may be read, diagnosed and fixed against;
* ``SCORE`` -- hand-labelled only. **No parser change may be made in response
  to a SCORE document.** It is read once, at scoring time.

The four documents already used to diagnose v1 (Chesapeake, Encore and the two
Denbury filings) are forced into DEV, because they have already informed the
parser and can never be treated as held out.

No returns, prices or market data are used.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DERIVED = ROOT / "data/derived"
SAMPLE = DERIVED / "measurement_v2_gold_sample.json"
SPLIT = DERIVED / "measurement_v2_split.json"

SEED = 20260911
#: Already used for diagnosis, so never held out.
ALREADY_SEEN = {
    "0001193125-11-304766",   # Chesapeake 10-Q  -- production worked example
    "0000950134-08-003807",   # Denbury 10-K     -- reserves-as-production
    "0000950134-08-008586",   # Denbury 10-Q     -- revenue-as-production
}
ENCORE_PATH_FRAGMENT = "000095013409003596"   # Encore 10-K, hedge worked example


def main() -> int:
    if SPLIT.exists():
        print(f"{SPLIT.name} already exists; the split is frozen. "
              f"Refusing to rewrite it.")
        return 1

    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    docs = sample["documents"]

    forced = set(ALREADY_SEEN)
    for d in docs:
        if ENCORE_PATH_FRAGMENT in d["path"].replace("\\", "/"):
            forced.add(d["accession"])

    rest = sorted(d["accession"] for d in docs if d["accession"] not in forced)
    rng = random.Random(SEED)
    rng.shuffle(rest)

    target_dev = len(docs) // 2
    dev = sorted(forced) + rest[:max(0, target_dev - len(forced))]
    score = rest[max(0, target_dev - len(forced)):]

    by_acc = {d["accession"]: d for d in docs}
    out = {
        "project": "MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V2",
        "seed": SEED,
        "rule": ("Documents already used to diagnose v1 are forced into DEV. "
                 "The remainder is split by a seeded shuffle. SCORE documents "
                 "are hand-labelled only; no parser change may be made in "
                 "response to one."),
        "frozen": True,
        "returns_used": False,
        "n_dev": len(dev),
        "n_score": len(score),
        "forced_into_dev": sorted(forced),
        "dev": dev,
        "score": score,
        "dev_forms": _forms(by_acc, dev),
        "score_forms": _forms(by_acc, score),
        "dev_firms": len({by_acc[a]["permaticker"] for a in dev}),
        "score_firms": len({by_acc[a]["permaticker"] for a in score}),
    }
    SPLIT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items()
                      if k not in ("dev", "score")}, indent=1))
    print(f"\nfrozen -> {SPLIT.name}")
    return 0


def _forms(by_acc: dict, accs: list[str]) -> dict:
    out: dict[str, int] = {}
    for a in accs:
        out[by_acc[a]["form"]] = out.get(by_acc[a]["form"], 0) + 1
    return out


if __name__ == "__main__":
    sys.exit(main())
