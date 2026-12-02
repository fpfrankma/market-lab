# `CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / V3`

**External calibration / correctness rerun.** The final planned one.

> **v3 exists solely to correct the one-to-many fiscal-period mapping defect
> detected by the pre-registered v2 construction integrity criterion, and to
> correct an erroneous criterion-3 test fixture.**

**This is the final planned correctness rerun unless v3 itself exposes another
independently demonstrable implementation defect. We are not creating a v4
merely because v3 performance is unattractive.**

Written before any v3 return is computed. v1 and v2 remain frozen and are not
edited. **Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**

---

## 1. The defect, and why the correction is required regardless of performance

The v2 construction gate reported `max_records_per_security_period = 3` where the
frozen criterion requires 1.

**v2 matched Item 2.02 events to every fundamentals row without first enforcing
one row per (security, fiscal period).** The published Compustat construction
uses one: after the `indfmt/datafmt/consol/popsrc` filters, `comp.fundq` supplies
**one observation per `(gvkey, datadate)`**. The one-to-many join therefore
manufactured earnings periods that never existed, and each phantom period
consumed a separate announcement event.

**In plain English: one fiscal quarter is announced once, however many records
refer to it.**

**v2 remained positive** (+2.094 % per quarter, Sharpe 0.598). The correction is
required because the mapping is wrong, not because the number was disappointing.

---

## 2. The fix — and only the fix

```
collapse the fundamentals table to one row per (security, fiscal period),
keeping the EARLIEST filing date (the first-reported row)
BEFORE any Item 2.02 event is matched
```

The earliest filing is kept because the filing date does exactly one job — it
bounds the candidate announcement window — and the announcement happened around
the **first** filing for the period, not around any later one.

A later row for the same period is dropped, so it **cannot**:

- create another fiscal-quarter observation;
- widen the earnings-event search window;
- create another RDQ approximation;
- contribute another peer announcement.

Implemented as `marketlab.studies.orf_events.collapse_restatements`, a pure
function applied to the period table before `build_announcements`.

---

## 3. The criterion-3 fixture, corrected

v2's criterion 3 was coded FAIL by an assertion of mine that Costco could never
be admitted. That was wrong: Costco's fiscal year ends on the Sunday nearest
31 August, so its Q4 period end falls in **September in 14 of 33 quarters**,
and `floor(20070902/100) = 200709` genuinely is the prior calendar quarter month.
The published condition admits those quarters, and so did our code.

**The production fiscal-quarter rule is not altered. It passed substantively.**
Recorded for the v2 history, verbatim and unrewritten:

> **C-ORF-v2 criterion 3: PASS on estimator substance; frozen automated
> criterion FAIL due to erroneous test fixture.**

(v2's aggregate verdict remains `CONSTRUCTION FAIL`, which criterion 4 caused
independently.)

**The replacement is a bidirectional test of the published condition itself**,
with no issuer-level fixture anywhere:

- every **admitted** record must satisfy `floor(FQTR/100) == dates(i-3)`;
- every **excluded** record must be attributable to a specific reason — wrong
  fiscal month, or an RDQ outside the quarter's three-month slice — and the count
  of unexplained exclusions must be **zero**.

Unit tests assert both directions on the Costco case: the September-ending Q4 is
**admitted**, the August-ending Q4 is **not**, and membership is shown to be a
property of the fiscal period rather than of the issuer.

---

## 4. Nothing else changes

Unchanged and imported rather than reimplemented: the RDQ approximation, the
earliest-Item-2.02 rule, the filing-date grace window, the fiscal-quarter filter,
the RDQ-month dedup, FF49 reconstruction, the market and risk-free factors, the
252-day Dimson beta, CAR3, the `1/d²` wCAR3 weighting, the 12-quarter oil
regression, the oil series and splice, the NYSE breakpoint approximation, the
portfolio arithmetic, minimum observations, and the cost treatment (still
withheld as not comparable).

**No shrinkage, standardisation, winsorisation change, minimum peer count, or
longer window. No new methodological idea enters v3.**

`scripts/run_orf_v3.py` imports its shared helpers from `run_orf_v2.py`, which
imports `sort_and_hold` from `run_orf_calibration.py`, so v2 and v3 differ in
exactly one function call.

---

## 5. Construction-only v2 → v3 impact

Computed before any v3 return. **This comparison did not decide whether to run
v3** — v3 is required because it is more faithful to the external specification,
however similar it turns out to be.

| | v2 (frozen) | v3 |
|---|---|---|
| unique fiscal periods | 319,922 | **312,312** |
| periods matched to an announcement | 160,211 | 159,682 |
| RDQ-month dedup collisions | 303 | **97** |
| announcement records | 159,908 | 159,585 |
| **announcements retained in peer sets** | 136,286 | **136,392** |
| excluded by the fiscal-quarter filter | 23,197 | 22,768 |
| wCAR3 finite cells | 131,121 | 131,356 |
| commodityBeta cells | 57,384 | **58,310** |
| firms per formation, median | 1,936 | **1,986** |
| peer events per industry-quarter, median | 134 | 134 |
| formations | 29 | 29 |

**Signal agreement:**

| | |
|---|---|
| wCAR3 correlation | **0.9946** |
| commodityBeta Pearson correlation | **0.9944** |
| commodityBeta rank correlation | **0.9931** |
| **beta sign-change rate** | **1.30 %** |
| median &#124;Δbeta&#124; ÷ median &#124;beta&#124; | 0.0081 |
| `predictedCAR` correlation | **0.9956** |
| usable-signal fraction | 1,986 of ~3,200 wCAR3 records per formation |

### Does the deduplication have a much larger effect on the signal?

**No — and that is worth stating explicitly, because the previous correction
did.**

| correction | source-level size | beta sign changes | beta correlation |
|---|---|---|---|
| v1 → v2 (event ordering + fiscal filter) | 11 % of announcements re-selected, 13 % of periods off-calendar | **24.2 %** | 0.653 |
| v2 → v3 (first-reported-row collapse) | fiscal periods 319,922 → 312,312 | **1.30 %** | **0.9944** |

The v1→v2 corrections were **structural**: they changed which firms belong to a
peer set at all, so every firm's weighted average moved. The v3 correction is a
**narrow deduplication**: it removes phantom periods, and the events those
phantoms had consumed return to their genuine periods. That *raises* coverage
slightly — 57,384 → 58,310 betas, 1,936 → 1,986 firms per formation — while
leaving the signal almost unchanged.

The defect was real and the correction is mandatory on fidelity grounds. Its
consequence happens to be small. Both facts are reported.

The v2 replica embedded in the v3 runner reproduces the frozen v2 construction
exactly — **57,384 beta cells**, matching `orf_v2_result.json` — so the
comparison is like-for-like.

---

## 6. Frozen v3 criteria

**Identical to v2's**, with criterion 3's fixture replaced by the bidirectional
test described in §3. No economic sanity gate; the retired Oil-dominance
criterion is preserved in the v1 record and is not applied.

### A. CONSTRUCTION — `PASS` / `FAIL`

1. formula reproduction · 2. timing integrity · 3. fiscal-quarter matching
(bidirectional) · 4. announcement-record integrity · 5. signal non-degeneracy ·
6. no unresolved mapping defect.

**Result of the construction run, already executed and reported below: all six
PASS, aggregate `CONSTRUCTION PASS`.**

### B. PERFORMANCE — `CONSISTENT` / `INCONCLUSIVE` / `INCONSISTENT`

Unchanged, including both prohibitions: an insignificant positive result may not
be reported as a replication pass, and the published Sharpe ≈ 0.50 may not be
used as a threshold. Report Q1–Q5, Q5−Q1, gross Sharpe, t, positive quarters,
NYSE-breakpoint primary and all-stock robustness, deciles secondary. **No new
diagnostics after seeing returns. No new cost model.**

### Interpretation hierarchy, fixed in advance

```
v3 supersedes v2 supersedes v1 — solely by implementation fidelity
```

A three-version table will be shown for transparency. **Only v3 is eligible to
inform the Stage-2 decision.** No version is chosen for its returns.

---

## 7. Boundaries

| | |
|---|---|
| calibration window | formations 2007-12 → 2014-12 |
| forbidden | any data or output dated ≥ 2015-01-01 |
| validation 2015–2019 | untouched |
| holdout 2020–2024 | untouched |

`scripts/run_orf_v3.py` refuses `--end ≥ 2015-01-01` with exit 2 before loading
anything, and exits 3 on the portfolio stage until this document is approved.
The construction run logged `sessions max=20141231`, `oil months max=201412`,
`quarter months max=201412`; fundamentals rows with a fiscal period end after
`end` are dropped on read, and `announcements_after_end = 0`.

No hedge or fundamental extraction has begun.

## 8. Ledger

Logged as **`C-ORF-v3`, external calibration / correctness rerun** — not a novel
economic trial, consuming no validation or holdout attempt.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**
