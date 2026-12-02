# `CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / V3` — result

Run 2026-09-11, `--end 2014-12-31`. Pre-registration:
`docs/OIL_ORF_CALIBRATION_V3_PREREGISTRATION.md`. Raw output:
`data/derived/orf_v3_result.json`. Runtime **110 s**.

Nothing dated 2015-01-01 or later was read: sessions `max=20141231`, oil months
`max=201412`, quarter months `max=201412`, monthly panel `max=201412`,
announcements after the boundary **0**.

v1 and v2 remain frozen and superseded for fidelity reasons.
**v3 is the only calibration version eligible to inform the Stage-2 decision.**

---

# Part 1 — Construction

| # | criterion | verdict |
|---|---|---|
| 1 | formula reproduction | **PASS** |
| 2 | timing integrity | **PASS** |
| 3 | fiscal-quarter matching | **PASS** |
| 4 | announcement-record integrity | **PASS** |
| 5 | signal non-degeneracy | **PASS** |
| 6 | no unresolved mapping defect | **PASS** |

# `CONSTRUCTION PASS`

**3 — fiscal-quarter matching**, now bidirectional with no issuer fixture:
0 admitted records violating `floor(FQTR/100) == dates(i-3)`, 0 admitted without
a backing record, **22,768** excluded for a wrong fiscal month, 0 excluded for an
RDQ outside the quarter, and **0 unexplained exclusions**.

**4 — announcement-record integrity**, the criterion that failed in v2:
**max 1 record per (security, fiscal period)**, 1 period per event, 1 record per
(security, RDQ month), over 159,585 records. The first-reported-row collapse
is applied before any event is matched.

**5 — signal non-degeneracy:** `predictedCAR` sign flipped with the sign of the
quarterly oil change in **29 of 29** quarters; dispersion 2.7e-05 (2010-09, oil
change −$0.04) to 0.0643 (2008-12, −$62.88).

**6 — mapping:** unresolved tickers 1.15 %, off-calendar event dates 0.21 %;
SIC chain-break rate within its bound (chain-break and tail-mismatch values are
vendor-specific and omitted). 152,630 fiscal periods unmatched, of which 75,862
belong to securities with no Item 2.02 events at all; no Item 2.02 event exists
before 2004-08-23.

## Construction detail

| | |
|---|---|
| first / last formation | **2007-12 / 2014-12** |
| usable formations (signal) | **29** |
| formations with a complete holding return | **28** |
| **independent quarterly observations** | **28**, non-overlapping |
| announcements admitted to peer sets | **136,392** |
| wCAR3 records per formation | min 2,876 / median **3,118** / max 3,521 |
| firms with a signal per formation | min 1,835 / median **1,986** / max 2,174 |
| commodityBeta cells | 58,310 |
| beta share positive | 48.0 % … 60.8 %, median **55.9 %** |
| `predictedCAR` sd | 2.7e-05 … 0.0643, median 0.0065 |

---

# Part 2 — Performance

## `PERFORMANCE INCONCLUSIVE`

### Primary: NYSE breakpoints, value weighted, quarterly formation

| quintile | 1 (low) | 2 | 3 | 4 | 5 (high) |
|---|---|---|---|---|---|
| mean quarterly return | 1.848 % | **1.478 %** | 1.926 % | 2.827 % | **4.365 %** |

| | |
|---|---|
| **Q5 − Q1 gross** | **+2.517 % per quarter** |
| sd | 6.946 % |
| **annualised gross Sharpe** | **0.725** |
| **t (28 obs)** | **1.917** |
| **positive quarters** | **15 of 28** |
| independent quarterly observations | **28** |

Q2 through Q5 rise cleanly — 1.478 → 1.926 → 2.827 → 4.365 — and Q1 sits above
Q2. The long–short carries the predicted sign, the top quintile is the highest,
and nothing reaches significance.

### Pre-registered robustness: all-stock breakpoints

| quintile | 1 | 2 | 3 | 4 | 5 | Q5−Q1 | Sharpe | t | positive |
|---|---|---|---|---|---|---|---|---|---|
| **NYSE (primary)** | 1.848 | 1.478 | 1.926 | 2.827 | **4.365** | **+2.517 %** | **0.725** | **1.917** | 15/28 |
| all-stock | 2.153 | 1.403 | 2.100 | 2.833 | 4.305 | +2.152 % | 0.656 | 1.736 | 15/28 |

Same shape, same sign, same bottom-end wobble, same non-significance.

### Secondary: deciles, as already frozen

| | Q5−Q1 | Sharpe | t | positive |
|---|---|---|---|---|
| decile, NYSE bp | +3.168 % | 0.759 | **2.007** | 19/28 |
| decile, all bp | +2.748 % | 0.706 | 1.867 | 18/28 |

Decile NYSE crosses t = 2, but **deciles are the secondary specification and are
not promoted because they look better.** The primary is the quintile sort at
t = 1.917. The bottom-bucket pattern is the same at decile resolution: D1 =
2.473 % sits above D2–D6, then the series rises to D10 = 5.641 %.

### Verdict reasoning, against the frozen rules

- **Not CONSISTENT** — the quintiles are not broadly monotone (Q1 above Q2) and
  `t = 1.917` on the primary specification is not significance. An insignificant
  positive result may not be reported as a replication pass.
- **Not INCONSISTENT** — the sign is the predicted one, the top quintile is the
  highest, the gradient from Q2 to Q5 is clean, and there is no significant
  wrong-signed result anywhere.
- **INCONCLUSIVE**, which the pre-registration names as the expected outcome at
  28 quarterly observations.

**Net of costs: withheld.** No new cost model; ours remains not comparable to the
Novy-Marx/Velikov methodology. The published Sharpe ≈ 0.50 was not used as a
threshold and no comparison to it is made.

**No diagnostic was added after seeing the result.**

---

# Part 3 — Historical table

**Transparency only. No version is chosen for its returns.** The hierarchy was
fixed in advance: **v3 > v2 > v1, solely by implementation fidelity.** v1 and v2
are superseded because of defects established from source before their returns
were observed.

| | Q5 − Q1 | gross Sharpe | t (28 obs) | construction |
|---|---|---|---|---|
| v1 | +2.597 % | 0.735 | 1.945 | **FAIL** (misspecified criterion; two defects found later) |
| v2 | +2.094 % | 0.598 | 1.583 | **FAIL** (one-to-many period mapping) |
| **v3** | **+2.517 %** | **0.725** | **1.917** | **PASS** |

---

## Status

**CONSTRUCTION PASS. PERFORMANCE INCONCLUSIVE.**

Stopping. Stage 2 not started. 2015–2019 not inspected. 2020–2024 not inspected.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**
