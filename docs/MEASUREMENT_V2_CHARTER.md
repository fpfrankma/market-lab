# `MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V2`

**Objective:** can we recover economically correct oil-production and oil-hedge
quantities from historical filings, with known units, horizons and provenance?

**This is a measurement-calibration project, not a return-prediction project.**
No forward return may be loaded or examined. `STANDALONE_EXPOSURE` is **not**
preregistered and will not be until §8's gates pass.

**All existing datasets and results are preserved unchanged.** The Stage 2
fundamental dataset stays on disk exactly as produced, flagged invalid for
economic use. This project writes separately versioned outputs.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**

---

## 1. Root causes — production

Traced to specific tables in the local corpus, not inferred.

### The worked example: Chesapeake 10-Q, period 2011-09-30

v1 extracted **4,698,000,000 Bbl** of annual oil production. The table it read:

```
              | Three Months Ended |      | Nine Months Ended |
              |   September 30,    |      |   September 30,   |
              |   2011   |  2010   |      |  2011   |  2010   |
Net Production:
Natural gas (bcf)        | 254.2 | 252.8 | 731.9 | 689.6
Oil (mmbbl) (a)          |   8.7 |   4.5 |  21.9 |  12.8     <-- the real answer
Natural gas equivalent (bcfe) | 306.2 | 280.0 | 863.3 | 766.6
Natural Gas and Oil Sales ($ in millions):
Natural gas sales        | $ 861 | $ 828 | $2,412 | ...
...                                                  4,698   <-- what v1 took
```

The number taken was **$4,698 million of sales revenue**, from a row containing
the word "oil", multiplied by the table-wide unit `mmbbl`. Truth for this table
is **21.9 MMBbl for nine months**. Error factor **≈ 214×**.

### The five systematic transformations

| # | defect | mechanism |
|---|---|---|
| **P1** | **currency read as volume** | any row containing "oil"/"crude" qualifies, including `Natural Gas and Oil Sales ($ in millions)` |
| **P2** | **table-global unit** | `_unit_for()` takes the first barrel token anywhere in the table and applies it to every row, although units are **per row** (`bcf`, `mmbbl`, `bcfe`) and the sales block is `$ in millions` |
| **P3** | **`max()` across matching numbers** | picks the largest number in the table, which is systematically the revenue or fair-value figure, never the volume |
| **P4** | **period blindness** | `Three Months` and `Nine Months` columns sit side by side; even reading the correct row, `max` takes the nine-month figure and labels it annual |
| **P5** | **no dimensional check** | nothing verifies the quantity is a volume of crude oil over a stated period |

**`M` is not a typo risk here — it is the rule.** Petroleum notation uses
`MBbl` = thousand and `MMBbl` = million. v1's fallback unit when none was
detected was `mbbl`, so any unlabelled number was silently multiplied by 1,000.

## 2. Root causes — hedge

### The worked example: Encore Energy Partners 10-K, period 2008-12-31

v1 extracted **526,106 Bbl** of hedged volume against 1,124,922,000 Bbl of
"production" — a ratio of 0.00047. The table:

```
         | Average  Weighted | Average  Weighted | Average  Weighted | Asset
         | Daily    Average  | Daily    Average  | Daily    Average  | Fair
         | Floor    Floor    | Short Fl Short Fl | Swap     Swap     | Market
Period   | Volume   Price    | Volume   Price    | Volume   Price    | Value
         | (Bbl)    (per Bbl)| (Bbl)    (per Bbl)| (Bbl)    (per Bbl)| (In thousands)
2009(a)  |                                                            $ 342,063   <-- taken
  11,630 | $110.00 | ...
   8,000 |   80.00 | ... 440 | 97.75 | 500 | 89.39
2010     |                                                              17,618
    880  |   80.00 | ... 440 | 93.80
```

The number taken was **$342,063 thousand of derivative fair value** — a dollar
amount — read as barrels. The real positions are **daily** volumes: 11,630 +
8,000 Bbl/d of floors, 440 Bbl/d caps, 500 Bbl/d swaps for 2009.

### The six systematic transformations

| # | defect | mechanism |
|---|---|---|
| **H1** | **dollar columns read as volumes** | "Asset Fair Market Value (In thousands)" sits in the same row band as volumes; `max()` takes it |
| **H2** | **daily rates never expanded** | volumes are `Bbl/day`; the unit detector returned `bbl`, so the covered-day multiplication never happened |
| **H3** | **year lives in a section row** | `2009(a)` is its own row and the data rows beneath carry no year. `_positions` requires a year *in the row*, so it silently dropped every real position and kept the section row |
| **H4** | **commodity never verified** | this table matched with `oily=False, gassy=False` — no commodity word at all. v1's logic only rejects a table when it is *positively* gas; an unlabelled table is admitted as oil |
| **H5** | **header hierarchy discarded** | column meaning (Volume vs Price vs Fair Value) is encoded across five stacked header rows; flattening destroys it |
| **H6** | **prose positions missed** | the footnote table immediately after declares `1,000 Bbls/D at $63.00` and a short floor of `1,000 Bbls/D` — real positions, invisible to a table-only parser |

**P and H share one root:** flattened text + `max()` + a table-global unit + no
column semantics. Neither parser ever knew what a cell *meant*.

### Why the v1 gates did not catch this

Gate D tested parse failures and out-of-range ratios. **A huge `P` and a tiny `H`
produce a perfectly in-range ratio near zero.** That is exactly why §6 below
forbids computing the ratio during calibration.

---

## 3. Gold sample — frozen

`data/derived/measurement_v2_gold_sample.json`, selected mechanically and written
to disk **before any hand labelling**. Seed 20260911, seeded shuffle of the
sorted `(security id, accession)` pool, quota fill per stratum, maximum 3
documents per firm.

| | |
|---|---|
| documents | **72** |
| distinct firms | **58** |
| 10-K / 10-Q | 16 / 56 |
| quantified hedgers | 23 |
| explicitly unhedged | 12 |
| complex collar/swap tables | 33 |
| table scale labels | 67 |
| daily-rate disclosures | 49 |
| annual-volume disclosures | 23 |
| **currently producing absurd output** | **23** |
| named troublesome (CHK, DNR, EAC) | 6 |

**Selection used filing metadata and v1 extractor output only. No stock return or
market behaviour entered selection, and none will enter adjudication.**

Each row carries `truth_oil_production_bbl`, `truth_oil_production_period`,
`truth_qualifying_hedge_bbl` and `truth_notes`, all currently `null`. Adjudication
is done by reading the actual table in the stored document.

---

## 4. Accuracy gates — frozen before scoring

**Production and hedge are scored independently. No ratio is computed during
calibration.**

| gate | production | hedge |
|---|---|---|
| state classification accuracy | **≥ 95 %** | **≥ 95 %** |
| median absolute percentage error | **≤ 5 %** | **≤ 10 %** |
| p90 absolute percentage error | **≤ 20 %** | **≤ 25 %** |
| catastrophic error (> 2× or < 0.5×) | **< 1 %** | **< 1 %** |
| unexplained order-of-magnitude error (≥ 10×) | **zero tolerance** | **zero tolerance** |

Hedge tolerances are looser than production by design, and the reason is stated
now rather than after scoring: a hedge book legitimately spans several
instruments, several maturity buckets and optional basis exclusion, so small
differences in which positions qualify are expected. Production is a single
disclosed number and has no such latitude.

"Unexplained" means an order-of-magnitude error with no identified cause. An
error traced to a documented ambiguity (§7) is a known limitation and counted
separately, not silently forgiven.

---

## 5. Design rules for the v2 parser

**Dimensional analysis.** Every production observation must resolve to *barrels
of crude oil over a defined period*, carrying `quantity dimension`, `commodity`
and `time basis`. `25 MBbl` → 25,000 Bbl. `25 MMBbl` → 25,000,000 Bbl.
`25 MBbl/day` → 25,000 Bbl/day, and becomes an annual volume **only** through an
explicit covered-day conversion. A number lacking unit or period information
becomes `UNQUANTIFIABLE`, never a guess.

**Provenance retained on every value:** `raw_value`, `raw_unit`, `table_scale`,
`period`, `normalized_value`, `normalization_formula`, plus the source cell
coordinates.

**Period de-duplication.** Tables carry `Three months ended`, `Nine months
ended`, `Year ended` and multiple years side by side. Overlapping periods must
never be summed. Adversarial fixture: Q1 = 2, Q2 YTD = 4, Q3 YTD = 6, annual = 8
MMBbl → **the annual observation is 8, not 20.** The same fixture in daily-rate
form.

**Concept separation.** Crude oil, oil + condensate, liquids, NGL, BOE, gas,
reserves, proved developed reserves and sales volume are **not**
interchangeable. Primary oil production requires explicitly oil-compatible units
and labels. **BOE, "liquids" and combined hydrocarbon totals stay unavailable
unless the oil component is separately identified. Oil is never inferred from BOE
with a guessed mix.**

**Structure over prose.** `table → header hierarchy → row concept → cell → unit →
period`, preserving row labels, column labels, colspan/rowspan, table-level
units, period headers and footnotes. Flattened text may *discover* a candidate
table; it is never the authority for a quantitative value.

**Magnitude envelopes trigger review, never clipping.** Implausible independent
annual production, hedge volume orders of magnitude above production, impossible
daily rates, and suspicious exact ×1,000 / ×1,000,000 / ×365 relationships all
raise `REVIEW_REQUIRED`. **A bad extraction is never clipped into plausibility.**

**Powers-of-ten forensics.** Once truth exists, the ratio of v1 output to truth is
tabulated for clustering near 10, 100, 365, 1,000, 1,000,000 and products such as
365 × 1,000. Chesapeake's ≈214× is consistent with a currency-for-volume
substitution rather than a clean multiplier, so the corpus-wide histogram is what
decides whether a single systematic bug dominates.

**No target hedge ratio.** The 20–70 % industry expectation is a smell test, not
an objective. **The target is agreement with the disclosure.** If correctly
extracted history genuinely shows low hedge ratios, that is the answer. No
industry distribution is hard-coded.

---

## 6. Success condition for returning to strategy research

No further return hypothesis is preregistered until **all five** hold:

1. gold-sample production extraction passes §4;
2. gold-sample hedge extraction passes §4;
3. catastrophic magnitude errors essentially eliminated;
4. repaired corpus distributions economically interpretable;
5. enough firm-quarters survive for a useful study.

**If parser accuracy cannot reach the frozen standard without extensive manual
interpretation, this research branch stops.**

---

## Status

| deliverable | state |
|---|---|
| 1. production root causes | **complete** — §1, five mechanisms, worked example |
| 2. hedge root causes | **complete** — §2, six mechanisms, worked example |
| 3. frozen gold sample | **complete** — 72 documents, 58 firms, frozen unlabelled |
| 4. accuracy thresholds | **complete** — §4, frozen before scoring |
| 5. repaired parser accuracy | **complete** — held-out FAIL on both sides |
| 6. before/after examples | **complete** — ten filings, hand-checked |
| 7. ambiguous disclosure classes | **complete** — nine named classes |
| 8. automation estimate | **complete** — 63 % production, 12.5 % hedge |
| 9. PROCEED / STOP on re-extraction | **STOP** |
| 10. powers-of-ten census | **complete** — one surviving x1,000 |

Results: [docs/results/measurement_v2_report.md](results/measurement_v2_report.md).

The sample was split 36 / 36 into a development half and a held-out half
before adjudication, and the parser was frozen before the held-out half was
read. In-sample accuracy is 100 % on everything; held-out accuracy is 80.6 %
production state and 58.8 % hedge state. The gap is the finding.

**No forward return was loaded or examined. Validation 0/5. Holdout 0/2.**
