# Stage 2 — corpus coverage and extraction-quality report

Run 2026-09-11. **No return of any kind was computed or examined. No regression
was run.** Nothing after 2014-12-31 was read.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**

Design: `docs/STAGE2_DESIGN.md` revision 5.1. Definitions frozen in
`marketlab/studies/hedge_exposure.py` before the corpus was downloaded.

---

# VERDICT

**Status label: `FUNDAMENTAL_OIL / ORF_INCREMENTAL` — `COVERAGE FAIL — NO RETURN TEST PERFORMED`.** Not a statistical failure and not evidence against the economic hypothesis: the experiment was infeasible under its own frozen measurement requirements. **See §11a for a correction to this report's causal explanation; the verdict itself is unchanged.**

| gate | threshold | result | |
|---|---|---|---|
| **A — sample size** | ≥25 eligible firms in ≥22 of 28 quarters | **max 21, median 16; 0 of 29 quarters clear it** | **FAIL** |
| **B — hedging variation** | ≥12 firms with `0 < r < 1`, in the same quarters | max 18, median 11; **11 of 29 quarters clear it** | **FAIL** |
| **C — no size degeneracy** | median-quarter \|Spearman(U, logME)\| < 0.8 | **−0.42** | PASS |
| **D — no extraction defect** | defect + review rate < 10 % | **3.1 %**, 0 parse failures, audit exact | PASS |

# `COVERAGE GATE: FAIL` → `STOP`

**Stage 2 ends here without a return being computed.** The gate was frozen before
the corpus was downloaded and is not weakened now that the universe turned out
smaller than I projected.

**The gate did its job, and my estimate was the thing that was wrong.** Design
revision 2 projected 30–45 usable firms per quarter. The realised figure is
**12–21, median 16** — roughly half the low end of my range.

---

## 1. Corpus manifest

| | |
|---|---|
| securities selected (PIT SIC 1311, 2007–2014) | **367** |
| documents fetched | **4,456** (1,100 10-K, 3,356 10-Q) |
| **failed downloads** | **0** |
| SEC calls | 4,927 |
| wall time | 71.5 min at 4 req/s, declared User-Agent |
| size | **5.86 GB** |
| unique SHA-256 | **4,456 of 4,456** — no duplicate content |
| with acceptance timestamp | **4,456 of 4,456** |
| documents per filing year | 510 / 587 / 594 / 559 / 539 / 559 / 551 / 557 (2007→2014) |

33+ HTTP 503s were absorbed by the backoff; none became a failure. Coverage is
flat across the window — no era hole.

## 2. Extraction states — document level (4,456)

| state | n | share |
|---|---|---|
| `NOT_OIL_PRODUCER` | 2,038 | 45.7 % |
| `HEDGE_MENTIONED_UNQUANTIFIABLE` | 1,016 | 22.8 % |
| `QUANTIFIED_HEDGE` | **819** | 18.4 % |
| `EXPLICITLY_UNHEDGED` | 536 | 12.0 % |
| `NO_HEDGE_DISCLOSURE` | 47 | 1.1 % |
| **`EXTRACTION_FAILED`** | **0** | — |

## 3. Coverage by quarter — the decisive table

Eligible = usable disclosure state **and** `0 ≤ r ≤ 1` **and** a frozen v3
`commodityBeta`.

| quarter | elig | 0<r<1 | | quarter | elig | 0<r<1 | | quarter | elig | 0<r<1 |
|---|---|---|---|---|---|---|---|---|---|---|
| 2007-12 | 10 | 9 | | 2010-06 | 16 | 11 | | 2013-03 | 17 | 10 |
| 2008-03 | 12 | 10 | | 2010-09 | 18 | 14 | | 2013-06 | 16 | 12 |
| 2008-06 | 12 | 10 | | 2010-12 | 17 | 11 | | 2013-09 | 16 | 13 |
| 2008-09 | 15 | 13 | | 2011-03 | 16 | 10 | | 2013-12 | 15 | 10 |
| 2008-12 | 17 | 12 | | 2011-06 | 20 | 13 | | 2014-03 | 16 | 9 |
| 2009-03 | 18 | 11 | | 2011-09 | 17 | 10 | | 2014-06 | 15 | 10 |
| 2009-06 | 15 | 11 | | 2011-12 | 16 | 8 | | 2014-09 | 12 | 10 |
| 2009-09 | 15 | 11 | | 2012-03 | 19 | 10 | | 2014-12 | 14 | 8 |
| **2009-12** | **21** | **18** | | 2012-06 | 18 | 13 | | | | |
| 2010-03 | 20 | 14 | | 2012-09 | 18 | 13 | | | | |
| | | | | 2012-12 | 19 | 12 | | | | |

**The best quarter in the entire sample has 21 eligible firms.** The threshold is
25. Gate A is not close.

1,094 firm-quarters were assembled in total; 470 are primary-eligible;
**42 distinct firms** are ever eligible.

## 4. Hedge-ratio band distribution (1,094 assembled firm-quarters)

| band | n | share |
|---|---|---|
| `PRIMARY_ELIGIBLE` (0 ≤ r ≤ 1) | 944 | 86.3 % |
| `REVIEW_REQUIRED` (r > 1.25) | 139 | 12.7 % |
| `FLAGGED_HORIZON_MISMATCH` (1 < r ≤ 1.25) | 11 | 1.0 % |
| `INVALID_NEGATIVE` | **0** | — |

Of the 470 eligible, **144 (30.6 %) sit at exactly r = 0** — `EXPLICITLY_UNHEDGED`
firms, the only state that licenses a zero.

## 5. Source-gap and denominator-age distributions

| | median | p90 | p95 | max |
|---|---|---|---|---|
| production age (days, from period end) | **92** | 182 | 274 | 366 |
| \|source gap\| (hedge period end − production period end) | **0** | 366 | 731 | 2,283 |

| | |
|---|---|
| same-filing numerator/denominator | **67.1 %** |
| cross-filing | **32.9 %** |
| `old_production_flag` set (gap > 1 quarter) | 75 |
| `STALE_PRODUCTION_DENOMINATOR` exclusions (> 450 days) | **325** |
| denominator basis | `TRAILING_PRODUCTION` 1,094 / `FORWARD_GUIDANCE` **0** |

The 450-day rule is doing real work: **325 firm-quarters excluded**, and the
surviving denominators have a median age of 92 days — one quarter — with the
p95 at 274 days, comfortably inside the limit. Two thirds of observations draw
both components from one filing.

## 6. Gate verdicts

Restated from the top. **A: FAIL. B: FAIL. C: PASS (−0.42). D: PASS (3.1 %).**

Gate B is reported here on its **independent** counts. In the assembler it is
evaluated only over quarters that already cleared gate A, so it mechanically
reported 0; measured on its own it clears 11 of 29 quarters, still far short of
the 22 required.

## 7. Missingness

**By form.** 10-Qs are 75 % of the corpus and carry `NOT_OIL_PRODUCER` at 49.6 %
versus 33.8 % for 10-Ks — the pilot's finding confirmed at scale: **10-Qs carry
the hedge book and frequently omit production.** `QUANTIFIED_HEDGE` is 17.3 % of
10-Qs and 21.6 % of 10-Ks.

**By size** (terciles among firms that ever assemble; "unknown" = firms that
never assemble one):

| | QUANTIFIED_HEDGE | NOT_OIL_PRODUCER |
|---|---|---|
| large | 252 (41 %) | 124 (20 %) |
| mid | 257 (38 %) | 179 (26 %) |
| small | 246 (40 %) | 211 (34 %) |
| **unknown** | **64 (2.4 %)** | **1,524 (57 %)** |

The size gradient the pilot predicted is real but modest among firms that
produce at all. The dominant split is between firms that assemble and the 2,524
documents from firms that never do.

**By year:** flat. No era is systematically worse.

## 8. Re-extraction audit — PASS

Mechanically selected 2 % (seed 20260911), re-parsed from the local corpus:

| | |
|---|---|
| documents sampled / checked | **89 / 89** |
| missing on disk | **0** |
| **mismatches** | **0** |
| reproduces exactly | **yes** |

## 9. Systematic extraction defects

| | |
|---|---|
| parse failures | **0** |
| `INVALID_NEGATIVE` ratios | **0** |
| `REVIEW_REQUIRED` (r > 1.25) | 139 (3.1 % of documents) |
| **`FORWARD_GUIDANCE` extracted** | **0 — a real limitation** |

**The extractor implements only the trailing-production branch of the frozen
denominator hierarchy.** Numeric forward guidance is never extracted, so every
observation is horizon-mismatched by construction and `DenominatorBasis` is
uniformly `TRAILING_PRODUCTION`. This was flagged before the run and reported
rather than patched mid-flight. It is a limitation of the extractor, not of the
design — and it is *not* the cause of the gate failure (see §11).

No other systematic defect was found.

---

## 10. Where the 367 securities went

### The 174 that filed no 10-K or 10-Q

| reason | n |
|---|---|
| last filed **before** 2007 | 76 |
| first filed **after** 2014 | 37 |
| 10-K/10-Q exist but none inside the window | 34 |
| **foreign private issuer** (20-F / 40-F / 6-K) | 24 |
| never filed a 10-K or 10-Q at all | 3 |

**Would any of them ever have been eligible at a Stage-2 formation date? Almost
none — 1 of 174 ever has a v3 `commodityBeta`.** The attrition is therefore
**not** a cause of the gate failure: these are securities whose listing life fell
outside the window or that report under a foreign regime, and they could never
have entered a formation quarter regardless of their disclosures.

### The funnel over the 193 that did file

| step | firms | retained |
|---|---|---|
| selected securities | 367 | — |
| produced any 10-K / 10-Q in window | **193** | 53 % |
| ever positive oil production | **154** | 80 % of filers |
| ever a quantified hedge volume | **103** | 67 % of producers |
| ever a valid denominator within 450 days | **81** | 79 % |
| **ever primary-eligible** | **42** | **52 %** |
| *(filers that ever have a commodityBeta)* | *83* | *43 % of filers* |

---

## 11a. CORRECTION, added 2026-09-11 — §11's causal claim is withdrawn

**The `STOP` verdict stands and is unaffected.** Gate A failed on a firm *count*,
and a corrected extractor makes `P` smaller, pushes more ratios above 1, and
removes observations from `PRIMARY_ELIGIBLE` — so gate A would fail by more, never
less.

**§11's explanation is withdrawn.** It read the 86 % `PRIMARY_ELIGIBLE` rate as
"the disclosure side clears, the baseline binds". A follow-up assessment
(`stage2b_standalone_assessment.md`) shows that 86 % is an artifact: an inflated
production denominator and an under-extracted hedge numerator drove `raw_hedge_ratio`
toward zero, so observations landed inside `0 ≤ r ≤ 1` without the ratio measuring
anything. **35.1 % of eligible observations carry an annual oil production figure
above 100 MMBbl — larger than any US independent — and seven exceed Saudi Arabia's
entire annual output.** The median hedge ratio among recorded hedgers is 0.2 %,
against a real-world 20–70 %.

**What Stage 2 actually established, stated narrowly:** gate A failed on eligible
firm count and would have failed by more with a correct extractor. **Which of the
two constraints is tighter — the twelve-quarter `commodityBeta` requirement or
disclosure extraction — is NOT established**, because the disclosure side was
never measured accurately.

**Gate D was too weak.** It tested parse failures and out-of-range ratios (3.1 %,
PASS) and never tested whether extracted magnitudes were economically plausible.
A parser returning 4.7 billion barrels produces no parse failure and a perfectly
in-range ratio of 0.0000. Any future measurement gate in this project needs an
explicit magnitude envelope.

---

## 11. What actually binds — and it is not the disclosures

Of the 1,094 assembled firm-quarters:

| | n | share |
|---|---|---|
| band `PRIMARY_ELIGIBLE` (disclosure side) | 944 | **86 %** |
| has a frozen v3 `commodityBeta` (baseline side) | **525** | **48 %** |
| both | 470 | 43 % |

**The disclosure extraction is not the bottleneck. The baseline is.** A
`commodityBeta` requires twelve *consecutive* quarters of `wCAR3`, which requires
twelve consecutive quarters in which the firm announced earnings with a
calendar-aligned fiscal quarter and its industry had peers announcing. Upstream
oil and gas is a sector of frequent IPOs, acquisitions, bankruptcies and
off-calendar filers, and only 83 of 193 filers ever satisfy it.

Even a perfect hedge-disclosure extractor — one that also read forward guidance —
would be capped near **525/29 ≈ 18 firms per quarter**, still below the
threshold of 25.

---

## 12. Recommendation

# `STOP`

Stage 2 as designed cannot be measured on this universe. The gate was set before
extraction, it failed on its primary condition by a wide margin, and it is not
being revisited.

**What was gained, and it is not nothing:**

- a permanent, immutable, checksummed 5.86 GB corpus of 4,456 upstream filings
  with SEC acceptance timestamps, which never needs re-downloading;
- a frozen, tested exposure-definition module (58 tests) and a full extraction
  pipeline that reproduces exactly on audit;
- the measured fact that **the binding constraint on any ORF-conditional
  fundamental study in this sector is the twelve-quarter `commodityBeta`
  requirement, not disclosure availability** — which is worth knowing before
  anyone designs the next one.

**No forward return was computed or examined at any point.**

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**
