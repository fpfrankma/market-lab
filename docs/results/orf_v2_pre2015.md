# `CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / V2` — result

Run 2026-09-10, `--end 2014-12-31`. Pre-registration:
`docs/OIL_ORF_CALIBRATION_V2_PREREGISTRATION.md`. Raw output:
`data/derived/orf_v2_result.json`. Runtime **110 s**.

Nothing dated 2015-01-01 or later was read: sessions `max=20141231`, oil months
`max=201412`, quarter months `max=201412`, monthly panel `max=201412`.

**v1 was superseded before v2 returns were observed because of implementation
defects.** v1 stays frozen at `docs/results/orf_calibration_pre2015.md`.

---

# Part 1 — Construction

| # | criterion | verdict |
|---|---|---|
| 1 | formula reproduction | **PASS** |
| 2 | timing integrity | **PASS** |
| 3 | fiscal-quarter matching | **PASS on substance, FAIL as coded** — see below |
| 4 | announcement-record integrity | **FAIL** |
| 5 | signal non-degeneracy | **PASS** |
| 6 | no unresolved mapping defect | **PASS** |

# `CONSTRUCTION FAIL`

The branch stops here. Criterion 4 found a real defect in v2's
approximation, and under the frozen rules a construction FAIL is not repaired by
tuning — a correction requires a v3 with its own pre-registration.

---

## 1. Formula reproduction — PASS

Constants read back at runtime: beta window **252**, weight exponent **2**,
horizon **36** months, `min_quarters` **12**, oil lag **1** quarter.
`marketlab/studies/orf_core.py` was imported unmodified, and
`scripts/run_orf_v2.py` imports v1's `sort_and_hold` rather than reimplementing
it, so the portfolio arithmetic is byte-identical and only the signal differs.

The raw-vs-excess convention, the compounded (not summed) CAR3 and the
hand-checked `1/d²` weight are pinned by `tests/test_orf_semantics.py` and
`tests/test_orf_construction.py`.

## 2. Timing integrity — PASS

| | |
|---|---|
| maximum session touched | 20141231 |
| maximum oil month | 201412 |
| maximum formation quarter | 201412 |
| announcements dated after the boundary | **0** |
| announcements at or before their quarter's weighting origin | **0** |

## 3. Fiscal-quarter matching — substance PASS, coded check FAIL

**The two substantive conditions both passed:**

| | |
|---|---|
| admitted members violating `floor(FQTR/100) == dates(i-3)` | **0** |
| admitted members with no backing announcement record | **0** |
| announcements excluded by the filter | **23,197** |

**The criterion was coded FAIL by an assertion of mine that was factually
wrong.** I listed five EDGAR-confirmed off-calendar issuers that "must contribute
zero admitted announcements". Four behaved as asserted — TGT 0, ADBE 0, AGX 0,
MTN 0 — and **Costco was admitted 4 times**.

Checking the data rather than assuming: Costco's fiscal year ends on the Sunday
nearest 31 August, so its Q4 period end falls in **September in 14 of its 33
recorded quarters** — 2007-09-02, 2012-09-02, and so on, against August in the
other 19. `floor(20070902/100) = 200709`, which genuinely *is* the prior calendar
quarter month for a December-2007 formation. **The published condition admits
those quarters too.** My fixture asserted something untrue about Costco's
calendar; the filter is correct.

This is reported rather than quietly relabelled. The criterion's substance holds;
its named-issuer assertion needs correcting in any v3, and that correction is a
factual one about a fiscal calendar, verifiable without reference to any return.

> **Recorded verbatim for the history, 2026-09-11:**
> **C-ORF-v2 criterion 3: PASS on estimator substance; frozen automated
> criterion FAIL due to erroneous test fixture.**
>
> The production fiscal-quarter rule was not altered. v3 replaces the fixture
> with a bidirectional test of `floor(FQTR/100) == dates(i-3)` itself. v2's
> aggregate verdict remains `CONSTRUCTION FAIL`, caused independently by
> criterion 4.

## 4. Announcement-record integrity — FAIL

| | |
|---|---|
| maximum announcement records per (security, fiscal period) | **3** — must be 1 |
| maximum periods claiming one event | 1 ✓ |
| maximum records per (security, RDQ month) | 1 ✓ |
| total records | 159,908 |

**The defect.** Compustat's `comp.fundq`, after the
`indfmt/datafmt/consol/popsrc` filters, holds **one row per (gvkey, datadate)**.
v2 walks the fundamentals period list and matches an event to each row without
first enforcing one row per (security, fiscal period), so one fiscal period
could produce two or three announcement records, each consuming a different
Item 2.02 event.

The fix is not applied here: collapse the fundamentals table to one row per
(security, fiscal period), keeping the earliest filing date — the first-reported
row, which is when the announcement actually happened. That is a v3 change and
needs its own pre-registration.

**This is what a frozen construction criterion is for.** It caught a defect that
the returns would never have revealed.

## 5. Signal non-degeneracy — PASS

29 formation quarters checked; `predictedCAR` sign flipped with the sign of the
quarterly oil change in **29 of 29**. Cross-sectional dispersion ranged from
**2.7e-05** (2010-09, oil change −$0.04) to **0.0645** (2008-12, oil change
−$62.88) — driven by the oil change, exactly as `beta × shock` requires.

## 6. No unresolved mapping defect — PASS

| | rate | bound |
|---|---|---|
| events with an unresolvable ticker | 1.15 % | < 5 % |
| events on a non-trading date | 0.21 % | < 1 % |
| SIC chain-break rate | within bound *(value vendor-specific; omitted)* | < 2 % |
| SIC tail mismatches | *vendor-specific; omitted* | reported |
| fiscal periods with no matched announcement | 159,711 of 319,922 | reported |

The unmatched-period count is large but expected and is not a defect: no
Item 2.02 event exists before 2004-08-23, and 80,433 periods belong to
securities with no Item 2.02 events at all.

---

## Construction detail

| | |
|---|---|
| first / last formation | **2007-12 / 2014-12** |
| usable formations (signal) | **29** |
| formations with a complete holding return | **28** |
| independent quarterly observations | **28**, non-overlapping |
| announcements entering peer sets | **136,286** |
| announcements per formation (wCAR3 cells) | min 2,876 / median **3,192** / max 3,516 |
| firms with a signal per formation | min 1,791 / median **1,936** / max 2,136 |
| fiscal periods matched to an announcement | 160,211 |
| periods with >1 candidate event | 14,833 (9.18 % of matched) |
| RDQ-month dedup collisions | 303 |
| excluded by fiscal-quarter matching | **23,197** |

**Beta distribution.** Per-quarter mean ranges −0.000072 … +0.000172.
**Sign split:** share positive runs 46.3 % … 60.8 %, median **55.7 %**.
**`predictedCAR` dispersion:** 2.7e-05 … 0.0645, median 0.0065.
**Persistence:** unchanged in character from v1 — consecutive 12-quarter windows
share 11 of 12 observations, so high rank correlation is mechanical.

**Usable-signal coverage, v1 → v2:**

| quarter | wCAR3 v1 | wCAR3 v2 | beta v1 | beta v2 |
|---|---|---|---|---|
| 2007-12 | 3,928 | 3,479 | 2,434 | 1,791 |
| 2008-03 | 3,860 | 3,429 | 2,441 | 1,798 |
| 2014-09 | 3,500 | 3,142 | 2,366 | 1,933 |
| 2014-12 | 3,542 | 3,178 | 2,365 | 2,037 |

### Signed FF49 summaries, in the authors' published form

`add_online_appendix_table.m` reports `100 × mean` of the signed changes beta per
industry. **These gate nothing** — the old Oil-dominance criterion is not a v2
gate and is not applied. Preserved in the v1 record only.

| industry | n | 100×mean | industry | n | 100×mean |
|---|---|---|---|---|---|
| Agric | 61 | **+0.0569** | Chems | 1,028 | −0.0136 |
| Ships | 146 | −0.0246 | Fin | 4,511 | +0.0125 |
| FabPr | 109 | +0.0106 | Mach | 1,242 | −0.0107 |
| Txtls | 81 | +0.0111 | Aero | 152 | −0.0043 |
| Hardw | 1,001 | −0.0217 | Util | 2,361 | −0.0052 |
| Mines | 306 | −0.0286 | Smoke | 115 | +0.0103 |

Oil **+0.0147** (rank 15/48 by |beta|), Coal **+0.0302** (17), Mines **−0.0286**
(7), Softw **−0.0137** (16), Banks **+0.0123** (41). Signed means remain small
and mixed in sign, as in v1.

---

# Part 2 — Performance

**Reported as instructed. It does not alter the construction verdict, and with
construction FAILED it does not constitute a valid calibration of the published
strategy.**

## `PERFORMANCE INCONCLUSIVE`

### Primary: `predictedCAR` on oil changes, NYSE breakpoints, value weighted

| quintile | 1 (low) | 2 | 3 | 4 | 5 (high) |
|---|---|---|---|---|---|
| mean quarterly return | 1.956 % | **1.481 %** | 1.912 % | 3.014 % | **4.050 %** |

| | |
|---|---|
| Q5 − Q1 | **+2.094 % per quarter** |
| sd | 7.001 % |
| t (28 obs) | **1.583** |
| annualised gross Sharpe | **0.598** |
| positive quarters | **15 of 28** |
| independent quarterly observations | **28** |

**The monotone staircase is gone.** Q2 through Q5 rise cleanly
(1.481 → 1.912 → 3.014 → 4.050), but Q1 sits *above* Q2. The long–short keeps the
predicted sign and the top quintile is still the highest, and none of it is
significant.

### Pre-registered robustness: all-stock breakpoints

| quintile | 1 | 2 | 3 | 4 | 5 | Q5−Q1 | t | Sharpe |
|---|---|---|---|---|---|---|---|---|
| NYSE breakpoints | 1.956 | 1.481 | 1.912 | 3.014 | 4.050 | +2.094 % | 1.583 | 0.598 |
| all-stock breakpoints | 2.411 | 1.395 | 2.078 | 2.852 | 4.276 | +1.865 % | 1.477 | 0.558 |

Same shape, same sign, same non-significance, and the same Q1-above-Q2 wobble.

### Secondary: deciles, as pre-registered

| | Q5−Q1 | t | Sharpe | positive | ordering |
|---|---|---|---|---|---|
| decile, NYSE bp | +2.562 % | 1.599 | 0.604 | 17/28 | rises from D2 to D10; **D1 = 2.672 % sits above D2–D7** |
| decile, all bp | +2.456 % | 1.588 | 0.600 | 17/28 | same pattern, D1 = 3.069 % |

The bottom-bucket wobble is clearer at decile resolution: D1 is high, D2–D4 are
the trough, then the series rises to D10 = 5.233 %.

### Verdict reasoning, against the frozen rules

- **Not CONSISTENT**: the quintiles are not broadly monotone — the bottom two
  invert — and `t = 1.583` is not significance. A positive-but-insignificant
  result may not be called a replication pass.
- **Not INCONSISTENT**: the sign is the predicted one, the top quintile is the
  highest, and there is no significant wrong-signed result. The bottom-end
  inversion on 28 observations is not strong evidence against the published
  effect.
- **INCONCLUSIVE**, which the pre-registration names as the expected outcome at
  this sample length.

**Net of costs: withheld.** No new cost model was introduced, and ours remains
not comparable to the Novy-Marx/Velikov methodology.

---

# Part 3 — Descriptive comparison with v1

**Documentation only. No choice between specifications is being made here.**
**v1 was superseded before v2 returns were observed because of implementation
defects.**

| | v1 (frozen) | v2 |
|---|---|---|
| announcements entering peer sets | 159,317 | 136,286 |
| firms per formation, median | 2,522 | 1,936 |
| Q1 | 1.237 % | 1.956 % |
| Q2 | 1.978 % | 1.481 % |
| Q3 | 2.271 % | 1.912 % |
| Q4 | 2.749 % | 3.014 % |
| Q5 | 3.834 % | 4.050 % |
| Q5 − Q1 | +2.597 % | **+2.094 %** |
| annualised gross Sharpe | 0.735 | **0.598** |
| t (28 obs) | 1.945 | **1.583** |
| positive quarters | 17 / 28 | 15 / 28 |
| quintile ordering | monotone across all five | monotone from Q2; Q1 above Q2 |

Construction agreement, measured before returns were seen: wCAR3 correlation
**0.614**, beta correlation **0.653**, beta rank correlation **0.637**,
`predictedCAR` correlation **0.674**, and **24.2 %** of betas change sign.

The v1 replica embedded in the v2 runner reproduces the frozen v1 construction
exactly — **72,729 beta cells** — so the comparison is like-for-like.

What the comparison shows, stated without inference about which is "better": the
top of the sort survives the corrections almost unchanged (Q5 3.834 → 4.050), and
what disappears is the *bottom* of the sort. v1's Q1 was 1.237 %; v2's is
1.956 %. The monotone staircase that made v1 attractive rested substantially on
firms that the corrected fiscal-quarter matching excludes, or on the event the
accidental ordering happened to pick.

---

## Status

**CONSTRUCTION FAIL** (criterion 4). **PERFORMANCE INCONCLUSIVE.**

Stopping as instructed. Stage 2 not started. 2015–2019 not inspected. 2020–2024
not inspected. No shrinkage, SE weighting, minimum peer counts, longer histories,
alternative event rules, hedge data or alternative oil measures were tested.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**
