# Research ledger — program level

**Permanent. Failures are never deleted.** The count of economically distinct
return-producing trials is the denominator of any eventual claim.

This is the program-level ledger. It supersedes
`HYPOTHESIS_LEDGER.md` as the operational record and does not replace it:
that file remains the narrative history of what was tried and why, and is
still the authority for the detail of closed families.

---

## Budget

| | used | cap | note |
|---|---|---|---|
| **Validation 2015–2019** | **0** | 5 | one frozen candidate per family; caps are not targets |
| **Final holdout 2020–2024** | **0** | 2 | lifetime |
| Families with a return-producing trial | 2 | — | propagation, calibration |
| Economically distinct return-producing trials | 3 run, 1 preregistered | — | H-1A, H-1B, ORF portfolio formation; **T-007 preregistered, not run** |
| External calibration re-runs (not economic trials) | 3 | — | C-ORF v1, v2, v3 |

Work stopped on 2026-09-11 with the entries below as they stand.

**Neither validation nor holdout has been touched. Development is exploratory
through 2014-12-31 but every return-producing run is logged here.**

## Rules that decide what counts as a new trial

- A **correctness fix to an externally frozen implementation** is not a new
  economic trial. C-ORF v1→v2→v3 corrected defects in someone else's published
  algorithm; the estimator never changed. Three re-runs, one calibration.
- A **parameter change made after observing returns** is a new trial, and is
  logged as one whether or not it is run.
- A **specification that was invalid as written** is still logged. H-1A's
  signal was constant within industry-date; it is closed as invalid, not
  deleted.
- Studies that cannot compute returns (currently Study D, and the literature
  survey) create no trials at all.
- **No preregistration may rest on an unverified citation.** A survey may cite
  from memory if it marks the citation; a preregistration may not. Verify
  before the development run, not before the survey. Current debt: five of the
  literature survey's ten candidates are marked `[memory]`; Study B's decision to drop the
  index effect rests on Greenwood & Sammon (JF 2025), which is load-bearing and
  should be confirmed before that drop is treated as permanent.

### Families, not code projects

The validation cap is counted in **economic families**, not in backtests. Two
projects that consume the same mechanism are one family however separate their
codebases are:

| family | members | slots |
|---|---|---|
| `FUNDAMENTAL_OIL` | the measurement study (D) and the strategy study (C) | **one** — D is a prerequisite, not a second shot |
| `MECHANICAL_FLOW` | index deletions, spinoffs, Russell reconstitution, every other forced-flow event | **one** |
| `PROPAGATION` | FF48 membership, TNIC similarity, competitor mentions, customer–supplier | **one**, already spent twice |

Surveying several variants in development is allowed and expected. Promoting
whichever backtests best is several draws on one idea with the multiplicity
hidden, and is not.

### Standing family rulings

**`REGULATORY_DISCLOSURE` is one family.** SEC comment-letter publication,
NT 10-K/NT 10-Q late-filing notices and auditor resignations (8-K Item 4.01)
are three screens on the same mechanism: a regulatory filing reveals trouble
and attention is low. One slot between them, whichever is activated first.
The literature survey proposed this grouping itself and it is adopted.

**Post-spinoff long-run outperformance belongs to `PROPAGATION`, not
`MECHANICAL_FLOW`.** Study B separated the mechanical claim — index funds and
mandate holders must sell the child at distribution — from the neglect claim,
that the child is then underpriced for months. The second is the same shape as
the family already closed twice, and Study B may not test it. Recorded so it
cannot drift back in under a different name.

**`BLOCKHOLDER` versus `INSIDER` — conditional ruling, 2026-09-11.** Schedule
13D and Study A's Form 4 clusters are both "an informed party's stake becomes
public through an SEC filing". They are separate families **only if** the 13D
specification earns the distinction:

1. its primary signal **conditions on intervention intent** using something
   observable before the return window — Item 4 stated purpose, the filer's
   classification as an activist, a named plan — rather than treating any
   5 % crossing as a signal; **and**
2. its preregistration commits, before returns, to a falsification that the
   effect is **weaker or absent without intervention intent** — passive 13G
   converts, non-activist 13D filers.

If that falsification fails — passive filings drift the same way — the
mechanism was plain information asymmetry, the candidate collapses into
`INSIDER` retroactively, and it consumes Study A's slot rather than its own.
This makes the family assignment falsifiable instead of declarative, which is
the H-1B lesson: the placebos matching is what told us the mechanism was not
the one claimed.

---

## Trials

### `H-0a-A` — calibration / intra-industry lead-lag

| field | value |
|---|---|
| family / variant / trial | `CALIBRATION` / `HOU_LEADLAG` / `T-001` |
| proposed | 2026-09-10, before any result |
| mechanism | large firms in an industry lead small firms (Hou 2007) |
| signal | FF12 weekly big-portfolio return → small-portfolio return |
| universe / timing / holding | licensed vendor data (not shipped), weekly, 1 week |
| cost model | none (apparatus check) |
| primary test | sign and magnitude of the lead coefficient |
| development | H1 holds, +0.169, t = +8.40; H3 fails 3 of 4 |
| validation / holdout | n/a |
| **status** | **CALIBRATION — not a strategy** |

### `H-0a-B` — calibration / IndRetBig reproduction

| field | value |
|---|---|
| family / variant / trial | `CALIBRATION` / `INDRETBIG` / `T-002` |
| proposed | 2026-09-10, before any result |
| mechanism | reproduce an externally published signal to validate the apparatus |
| signal | FF48 monthly relative-rank IndRetBig |
| development | B′ passes all six criteria |
| **status** | **VALIDATED (apparatus)** |

### `H-1A` — propagation / industry earnings → peer drift

| field | value |
|---|---|
| family / variant / trial | `PROPAGATION` / `INDUSTRY_CAR` / `T-003` |
| proposed | 2026-09-10, before any result |
| mechanism | an earnings shock at A predicts delayed response in related B |
| signal | FF48 industry CAR, top quintile |
| development | **INVALID AS SPECIFIED** — the signal is constant within industry-date |
| **status** | **CLOSED — invalid instrument.** Consumed no validation attempt. |

### `H-1B` — propagation / peer-specific loading

| field | value |
|---|---|
| family / variant / trial | `PROPAGATION` / `PEER_LOADING` / `T-004` |
| proposed | 2026-09-10, before any 1B result |
| mechanism | peer-specific underreaction via an estimated A→B loading |
| signal | OLS A→B loading, top quintile |
| development | **FAIL.** net −152.0 bp, t = −9.72; gross −31.8 bp, t = −2.00; structure 100 % valid; **all three placebos match the primary** |
| **status** | **CLOSED — failed.** The placebos matching is the decisive fact: whatever produced the return was not the peer link. |

### `C-ORF` v1 / v2 / v3 — calibration / Moore–Velikov oil response

| field | value |
|---|---|
| family / variant / trial | `CALIBRATION` / `MOORE_VELIKOV_ORF` / `T-005` |
| proposed | 2026-09-10, after 1B closed, before any oil return |
| mechanism | external calibration of a published estimator, not a novel claim |
| signal | `beta(wCAR3, lagged quarterly oil change) × current oil change` |
| universe / timing / holding | licensed vendor data (not shipped) + FRED WTI + French daily factors; quarterly; 1 quarter |
| primary test | construction criteria first, then quintile spread |
| development | v1 construction FAIL / performance INCONCLUSIVE; v2 construction FAIL (criterion 4) / INCONCLUSIVE; **v3 construction PASS / performance INCONCLUSIVE** |
| v3 numbers | 28 quarters, quintiles 1.848 / 1.478 / 1.926 / 2.827 / 4.365 %, Q5−Q1 +2.517 %, Sharpe 0.725, t = 1.917, 15 of 28 positive |
| validation / holdout | **forbidden** |
| **status** | **TERMINAL — reported.** An insignificant positive is not a replication pass. 28 pre-2015 quarters cannot resolve it. |

### `FUNDAMENTAL_OIL / ORF_INCREMENTAL` — stopped at the coverage gate

| field | value |
|---|---|
| family / variant / trial | `FUNDAMENTAL_OIL` / `ORF_INCREMENTAL` / `T-006` |
| proposed | 2026-09-11, before any return |
| mechanism | disclosed production net of hedging adds to a market-estimated oil beta |
| development | **COVERAGE FAIL — NO RETURN TEST PERFORMED.** Gate A max 21 firms vs 25 required, 0 of 29 quarters; gate B 11 of 29 |
| **status** | **CLOSED at the gate.** Consumed no return test and no validation attempt. |

### `FUNDAMENTAL_OIL / STANDALONE_EXPOSURE` — never preregistered

| field | value |
|---|---|
| family / variant / trial | `FUNDAMENTAL_OIL` / `STANDALONE_EXPOSURE` / **not issued** |
| **status** | **BLOCKED ON `MEASUREMENT_V3`** (decision of record, 2026-09-11). If Study D passes, this family gets **one** preregistered shot. If Study D fails, the family **closes**. Study D has one held-out attempt left and there is no SCORE3. |

### `T-007` — insider / opportunistic cluster

| field | value |
|---|---|
| family / variant / trial | `INSIDER` / `OPPORTUNISTIC_CLUSTER` / `T-007` |
| proposed | 2026-09-11, **before any return and before the data existed** |
| mechanism | three or more non-routine insiders paying market price within days of one another reveals information one purchase does not |
| signal | ≥ 3 distinct insiders, each ≥ $25,000 of `TRANS_CODE = P` direct open-market purchases, within 14 calendar days, none routine under Cohen–Malloy–Pomorski |
| universe | licensed vendor data (not shipped), 2009-01-01 to 2014-12-31 — DERA bulk begins 2006 Q1 and CMP needs three prior years, so 2009 is the first classifiable year |
| timing | `knowable_at` = 23:59:59 on the latest qualifying filing date (DERA has no acceptance time); entry at the **next day's open** |
| holding | 60 trading days, calendar-time equal-weighted portfolio |
| cost model | frozen `marketlab/costs.py`; **net is primary** |
| primary test | Fama–French intercept and t-statistic, Newey–West 21 lags |
| coverage gate | ≥ 500 events, ≥ 18 of 24 quarters with ≥ 10 events, ≥ 200 firms, ≥ 90 % priced — **must pass before any return** |
| falsifications | routine placebo, cluster-identity shuffle, role falsification. **A match is fatal** |
| development | **coverage gate run; no return computed.** Database provisioned 2026-09-11 (dedicated non-superuser role, 12 wiring tests). SEC DERA bundles 2006 Q1 – 2014 Q4 loaded: 1,888,516 Form 4/4-A filings read, 3,506,010 non-derivative transactions. Gate (measured before the look-ahead fixes to the gate script; not re-run): 1,546 events (≥ 500, PASS), 24 of 24 quarters with ≥ 10 (PASS), 1,055 firms (≥ 200, PASS), 61.1 % priced on the entry day (< 90 %; the script's verdict is FAIL, diagnosed as a ticker-resolution defect in the measurement and not yet re-measured). `docs/results/insider_backfill_and_gate.md` |
| validation / holdout | not run |
| **status** | **PREREGISTERED; GATE NOT PASSED.** The specification was fixed while `insider_transactions` was empty, so no threshold could have been chosen by looking at an outcome. The coverage gate must pass before any return. |

---

## Withdrawn claims

**2026-09-11.** The causal finding recorded at Stage 2's close — that the
binding constraint was Moore–Velikov's 12-consecutive-quarter `commodityBeta`
requirement rather than hedge-disclosure coverage — was **withdrawn**. The
86 % disclosure pass rate was an artifact of an inflated denominator and a
starved numerator: `corr(U, P/ME) = 0.99999`, 35.1 % of eligible observations
had production above 100 MMBbl, and the median hedge ratio was 0.2 %. Gate D
had no magnitude plausibility check. Recorded in
`docs/results/stage2_coverage_report.md` §11a.

---

## Study register

| study | scope | may compute returns | status |
|---|---|---|---|
| **A** | `INSIDER / OPPORTUNISTIC_CLUSTER` | yes — **preregistered `T-007`** | PAUSED 2026-09-11 — DERA 2006–2014 loaded, coverage gate 3 of 4, price-coverage check to be re-measured (`docs/results/insider_backfill_and_gate.md`) |
| **B** | `MECHANICAL_FLOW / FORCED_BUYING_SELLING` | yes, once preregistered | PAUSED 2026-09-11 after the survey; leading candidate post-spinoff forced selling, not preregistered |
| **C** | commodity / oil response | yes, once preregistered | **BLOCKED ON `MEASUREMENT_V3`** |
| **D** | `MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V3` | **no, ever** | PAUSED 2026-09-11 — DEV2/SCORE2 frozen, SCORE2 unopened, one attempt left |
| **E** | hidden-peer / TNIC propagation | — | **BACKLOG** — see `docs/results/propagation_after_1b.md` |
| survey | literature only | **no** | 10 candidates ranked, none activated (`docs/CANDIDATE_SURVEY.md`) |

The study structure and its rules are in `docs/RESEARCH_PROGRAM.md`.
