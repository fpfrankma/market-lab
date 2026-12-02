# Hypothesis ledger

> The narrative history of what was tried and why. The operational record, with
> the final status of every trial, is [`RESEARCH_LEDGER.md`](RESEARCH_LEDGER.md);
> the summary counts directly below date from 2026-09-10.

Permanent. **Failures are never deleted** — the count of tested families is the
denominator of any eventual claim.

Budget status: **validation attempts used 0 of 5 · holdout attempts used 0 of 2**
Families tested: **2** (calibration, propagation) · Return-producing development variants: **3** · Research trials logged: **3** · External calibrations: **2** (IndRetBig, ORF pending)

| ID | proposed | before/after seeing | family | rationale | data | primary spec | dev | val | holdout | status |
|---|---|---|---|---|---|---|---|---|---|---|
| H-0a-A | 2026-09-10 | before any result | calibration | Hou intra-industry lead-lag | licensed vendor data | FF12 weekly big→small | H1 holds +0.169 t=+8.40; H3 fails 3/4 | n/a | n/a | CALIBRATION — not a strategy |
| H-0a-B | 2026-09-10 | before any result | calibration | reproduce OpenSourceAP IndRetBig | licensed vendor data + oracle | FF48 monthly relrank | B′ PASS on all 6 | n/a | n/a | VALIDATED (apparatus) |
| H-1A | 2026-09-10 | before any result | propagation | industry earnings signal → peer drift | licensed vendor earnings dates | FF48 industry CAR, top quintile | **FAIL AS SPECIFIED / INVALID** — signal constant within industry-date | not run | not run | **CLOSED — invalid instrument** |
| H-1B | 2026-09-10 | before any 1B result | PROPAGATION / PEER_LOADING | peer-specific underreaction via A→B loading | licensed vendor earnings dates | OLS slope loading, top quintile | **STATISTICAL FAIL** net −152.0 bp t=−9.72; gross −31.8 t=−2.00; structural PASS 100%; **all 3 placebos match the primary** | not run | not run | **CLOSED — failed** |
| H-2 | 2026-09-10 | **before** reading 1B full result | propagation | attention-conditioned propagation (abnormal volume as moderator) | price + volume (held) | not yet written | — | — | — | NOT TESTED |
| H-3 | 2026-09-10 | **before** reading 1B full result | propagation | TNIC hidden peers × obscurity | TNIC 1989–2023 | not yet written | — | — | — | NOT TESTED |
| H-4 | 2026-09-10 | **before** reading 1B full result | propagation | directed customer–supplier | 10-K >10% customers | not yet written | — | — | — | NOT TESTED — queued behind H-2 |
| H-5 | 2026-09-10 | **before** reading 1B full result | commodity | commodity → operating leverage → repricing | EIA, FRED/ALFRED, filings | not yet written | — | — | — | NOT TESTED |
| C-ORF | 2026-09-10 | after 1B closed, before any oil return | CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 | implementation validation vs an externally specified algorithm | FRED WTI + French daily factors + licensed vendor data | beta(wCAR3, lagged quarterly oil) x current oil change | **RUN 2026-09-10: construction FAIL, performance INCONCLUSIVE** | **forbidden** | **forbidden** | REPORTED |
| C-ORF-v2 | 2026-09-10 | after the v1 postmortem, before any v2 return | CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / v2 -- **external calibration / correctness rerun**, not a novel economic trial | same algorithm; two implementation defects corrected | + licensed fiscal-period end dates | unchanged estimator | **RUN 2026-09-10: CONSTRUCTION FAIL (criterion 4), PERFORMANCE INCONCLUSIVE** | **forbidden** | **forbidden** | REPORTED |
| C-ORF-v3 | 2026-09-11 | after the v2 construction gate fired, before any v3 return | CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / v3 -- **external calibration / correctness rerun** | same algorithm; one-to-many fiscal-period mapping corrected | fundamentals collapsed to the first-reported row per (security, fiscal period) | unchanged estimator | **RUN 2026-09-11: CONSTRUCTION PASS, PERFORMANCE INCONCLUSIVE** | **forbidden** | **forbidden** | REPORTED |
| H-6 | 2026-09-10 | **before** reading 1B full result | language | qualitative earnings language speed | transcripts (no lawful source yet) | not yet written | — | — | — | NOT TESTED — blocked on data |

**C-ORF result (2026-09-10).** 28 non-overlapping quarters, 2007-12 to 2014-09.
Quintile means on `predictedCAR` (oil changes, NYSE breakpoints, value weighted)
were monotone across all five buckets -- 1.24 / 1.98 / 2.27 / 2.75 / 3.83 % per
quarter, long-short +2.60 %, t = 1.95, gross annualised Sharpe 0.735.
**Construction FAILED** the frozen economic sanity check: FF49 Oil ranks 19th of
49 by median |commodityBeta|, and the extreme quintiles are ~4 % Oil at both
ends. **Performance INCONCLUSIVE** -- an insignificant positive result is not a
replication pass. The returns are a real monotone pattern of unestablished
origin, not evidence for or against the published mechanism. Consumed no
validation or holdout attempt. Full result:
`docs/results/orf_calibration_pre2015.md`.

**STAGE 2 DESIGN REVISION 3 (2026-09-11).** Four corrections; definitions now
frozen in code. Still design only: no forward return computed or examined, no
corpus downloaded, nothing after 2014-12-31 read.

**Primary estimator changed to pooled with quarter fixed effects**, clustered on
prediction quarter. Fama-MacBeth demoted to a preregistered robustness. Reason:
`dOil_q` is common within a quarter, so a per-quarter cross-section identifies
`b2` from `U_i x (a constant)`; when that constant is near zero the quarterly
coefficient is wildly imprecise yet FM gives it equal second-stage weight. Our
own oil series has such quarters -- -$0.04 in 2010-09 and -$0.22 in 2009-09
against -$62.88 in 2008-12. Pooling weights by the identifying variation actually
present. It does NOT create more than 28 independent oil shocks and the inference
does not pretend otherwise.

**Small-cluster inference frozen: wild cluster restricted bootstrap-t, Rademacher
weights, B=9,999, clustered on quarter** (CRVE over-rejects at G~28; Cameron,
Gelbach & Miller 2008). CRVE with the G/(G-1)(N-1)/(N-K) correction against
t(27) is secondary.

**Falsifications rebuilt to isolate the hedge component.** The shuffle now
permutes only `hedge_fraction` within a quarter, leaving each firm its own
production, market cap, ORF and industry-date -- revision 2's whole-`U` shuffle
destroyed the size structure at the same time, so a surviving coefficient could
not be told apart from a size effect. The stale test likewise replaces only the
hedge fraction with the one disclosed ~a year earlier, keeping production and
market cap current; replacing the whole vector would have tested nothing more
specific than "old data is worse". Still two, gas still dropped.

**Missing-data state machine frozen, seven states, no residual bucket.** Only
`EXPLICITLY_UNHEDGED` licenses hedge_fraction = 0. `NO_HEDGE_DISCLOSURE` is
deliberately separate: a small filer that never mentions hedging is not evidence
of an unhedged firm, and treating it as zero would manufacture the
high-exposure tail the hypothesis is trying to measure. Missingness to be
reported by year, size, form and survival before any return.

**Hedge-horizon normalisation frozen**: 12-month window anchored on the filing's
fiscal period end, partial buckets pro-rated, beyond-12-month volume dropped,
BOE/MBOE/gas/NGL units refused, basis positions excluded by definition, collar
legs counted once. **The `max(.,0)` floor on U is WITHDRAWN** -- a firm hedged
above 100% is net short oil, which is a real position with an informative sign,
and flooring would have equated "fully hedged" with "over-hedged". Fractions
above 1 are diagnosed in four bands instead of capped, with 1.25 as the
extraction-suspect threshold set before extraction.

Coverage gate CONFIRMED UNCHANGED (>=25 firms in >=22/28 quarters; >=12 with
0<hf<1; |Spearman(U, log ME)|<0.8) plus an explicit extraction-defect condition.
It will not be weakened after seeing corpus coverage.

Definitions live in `marketlab/studies/hedge_exposure.py`, pinned by
`tests/test_hedge_exposure.py` (40 tests). Suite 319 -> 359 passing.

**STAGE 2 DESIGN REVISION 2 (2026-09-11).** Nine directed corrections, plus a
larger coverage-only pilot. Still design only: no forward return computed or
examined, no corpus downloaded, nothing after 2014-12-31 read.

Estimator: **one**, Fama-MacBeth cross-sectional by prediction quarter, second
stage over T=28 with Newey-West lag 1 and a Student-t(27) critical value. The
"quarter fixed effects + Fama-MacBeth" phrasing is withdrawn -- it named two
estimators at once. **Power quantified and it binds:** clearing t>3 needs the
quarterly coefficient positive in ~72% of 28 quarters; the constraint is 28
independent oil shocks and no estimator relaxes it. INCONCLUSIVE is the most
likely outcome by construction.

Coverage pilot: 23 firms selected mechanically (SIC 1311 point-in-time, size x
era x survival, seed 20260911, recorded before any fetch), 22 documents scanned
across 12 firms, measured on HTML table elements rather than flattened text.
Hedge volume+price extractable in 14/22 overall but **10/11 large vs 4/11 small**;
production in 20/22; oil/gas split 18/22; swap-vs-option separable only 9/22.
**17% of selected firms file no 10-K/10-Q at all** (20-F/6-K foreign issuers).

Design consequences: instrument-aware `U` REJECTED as primary (41% separability,
1/11 among small firms) and demoted to a subset robustness with frozen deltas;
basis/differential positions excluded from hedged volume by definition, since
they do not hedge the flat price. Denominator switched from expected to
**trailing twelve-month oil production** (91% vs 68% prose guidance). Timing
frozen: `U` from the latest filing accepted strictly before the close of quarter
q-1, matching the baseline's own indexing -- the conservative pre-shock
alternative was rejected because it is exactly what falsification 1 applies.
Controls frozen to exactly one, `log(market cap)`, because U has market cap in
its denominator. Gas placebo DROPPED (18/22 documents show real gas exposure, so
it is not a placebo); two falsifications remain.

Usable universe revised DOWN to 30-45 firms/quarter (was 40-70). Coverage gate
re-frozen with three conditions, the new ones being **>=12 firms per quarter with
0 < hedge_fraction < 1** (else U collapses to production/size and the hypothesis
is not being tested) and **|Spearman(U, log ME)| < 0.8**. A gate failure ends
Stage 2 without computing a return.

Extraction architecture specified but NOT run: 4 req/s, content-addressed cache,
exponential backoff, no re-download, manifest with accession/URL/acceptance
timestamp/sha256, 2% re-extraction audit. Blocked until a User-Agent contact was
configured; no address was substituted.

`docs/STAGE2_DESIGN.md` revision 2; pilot data in
`data/derived/stage2_coverage_pilot.json`.

## `FUNDAMENTAL_OIL / ORF_INCREMENTAL` — CLOSED (2026-09-11)

**`STATUS: COVERAGE FAIL — NO RETURN TEST PERFORMED`.** Not a statistical failure
and not evidence against the economic hypothesis. The experiment was infeasible
under its own frozen measurement requirements. No returns were examined, so this
is a clean termination. The frozen coverage gate is NOT weakened, and Stage 2 as
preregistered is dead: no lowering of the >=25 threshold, no shortening of the ORF
beta history, no relaxing of the 450-day rule, no admitting unquantifiable hedges,
no treating missing disclosure as zero, no expanding to other industries to buy N.

**A CAUSAL FINDING I WAS ASKED TO RECORD IS WITHDRAWN INSTEAD.** The intended
record was "the binding constraint was not hedge-disclosure coverage but the
twelve-quarter commodityBeta requirement; 86% cleared the disclosure side against
48% with a beta". **That 86% is an artifact and must not be recorded as a
finding.** An inflated production denominator and an under-extracted hedge
numerator drove raw_hedge_ratio toward zero, so observations fell inside
0 <= r <= 1 without the ratio measuring anything: 35.1% of eligible observations
carry annual oil production above 100 MMBbl (larger than any US independent),
seven exceed Saudi Arabia's entire annual output, Chesapeake 2012-12 was
extracted at 4.688 bn Bbl against roughly 10 MMBbl actual, and the median hedge
ratio among recorded hedgers is 0.2% against a real-world 20-70%.

**What Stage 2 established, narrowly:** gate A failed on eligible firm count
(max 21 per quarter against a threshold of 25) and would have failed by MORE with
a correct extractor, since a smaller P pushes ratios above 1 and out of the
eligible band. **Which constraint is tighter is NOT established.**

**Gate D was too weak** -- parse failures and out-of-range ratios only, never
magnitude plausibility. A parser returning 4.7 bn Bbl yields no parse failure and
an in-range ratio of 0.0000. Future measurement gates need a magnitude envelope.

**INFRASTRUCTURE PRESERVED, not mutated:** the immutable 4,456-document corpus
with acceptance timestamps and SHA-256 checksums, the hedge and production
parsers, provenance, exposure definitions, the nine-state missing-data machine,
the 450-day production rule, and 58 hedge-exposure tests. A future study may
reuse the raw corpus and extraction primitives but must create a separately
versioned derived dataset -- `stage2b_standalone_coverage.json` is the first, and
`stage2_coverage.json` was read-only throughout.

---

## `FUNDAMENTAL_OIL / STANDALONE_EXPOSURE` — ASSESSED, NOT PREREGISTERED (2026-09-11)

New economic family. Question: does point-in-time disclosed hedge-adjusted oil
production exposure predict responses to oil shocks WITHOUT conditioning
eligibility on commodityBeta? **Consumes no validation or holdout attempt and
does not inherit Stage 2's budget** -- it would need its own preregistration.

Dropping the beta requirement doubles the sample: 470 -> **944 firm-quarters**,
80 firms, 29 quarters, median **32 firms per quarter**, 27 of 29 quarters at
>=25 and all 29 at >=12 with 0<r<1. **Every count-based condition is met.**

**But `corr(U, P/ME) = 0.99999` median (0.98 minimum).** U = (P-H)/ME differs
from production intensity only through H, so the hedge adjustment moves nothing
and the successor's central question is unanswerable by construction. The cause
is the extraction defect above, not economics -- and the hedge numerator is
under-extracted independently: even restricted to plausible production
(< 100 MMBbl), the median ratio is 0.00083.

**Recommendation: NOT YET.** Running it now would mean preregistering a study on
numbers already demonstrated to be wrong. The prerequisite is a MEASUREMENT
project, not a research run: repair the production parser to read annual oil
volume rather than reserves or cumulative columns, repair the hedge parser, and
validate both against a hand-checked sample with an explicit magnitude envelope.
Only if the repaired hedge-ratio distribution looks like real hedging is there a
variable worth preregistering.

Proposed specification for that future preregistration, researched but not
adopted: decompose rather than composite --
`CAR3 = a_q + b1*(P/ME) + b2*(H/ME)*dOil + g*logME`, entering production
intensity and the hedge adjustment separately so b2 is identified from hedge
variation alone. Both falsifications (stale hedge book, hedge-only shuffle)
remain valid in principle and untestable until H is measured.

Assessment: `docs/results/stage2b_standalone_assessment.md`.

---

## STAGE 2 STOPPED AT THE COVERAGE GATE (2026-09-11)

**`COVERAGE GATE: FAIL` -> `STOP`.** No return of any kind was computed or
examined; no regression was run. Validation 0/5, holdout 0/2 unchanged.

| gate | threshold | result | |
|---|---|---|---|
| A sample size | >=25 eligible firms in >=22 of 28 quarters | **max 21, median 16; 0 of 29 quarters** | **FAIL** |
| B hedging variation | >=12 with 0<r<1 in those quarters | max 18, median 11; 11 of 29 | **FAIL** |
| C size degeneracy | median-quarter \|Spearman(U, logME)\| < 0.8 | -0.42 | PASS |
| D extraction defect | defect+review < 10% | 3.1%, 0 parse failures, audit exact | PASS |

Design revision 2 projected 30-45 usable firms per quarter; the realised figure
is 12-21. **The gate was frozen before the corpus was downloaded and is not
weakened now that the estimate proved wrong.**

Corpus: 367 securities selected, **4,456 documents fetched with 0 failures**,
5.86 GB, 4,456/4,456 unique SHA-256 and acceptance timestamps, 71.5 min at
4 req/s under the declared User-Agent. Flat across 2007-2014. Permanent and
immutable; never needs re-downloading.

Funnel: 367 selected -> 193 filed a 10-K/10-Q -> 154 ever positive oil
production -> 103 ever a quantified hedge volume -> 81 ever a valid denominator
within 450 days -> **42 ever primary-eligible**.

The 174 non-filers break down as 76 last filed before 2007, 37 first filed after
2014, 34 with no 10-K/10-Q inside the window, 24 foreign private issuers, 3 that
never filed either form. **Only 1 of the 174 ever has a v3 commodityBeta, so the
attrition is not a cause of the failure** -- those securities could never have
entered a formation quarter.

**WHAT ACTUALLY BINDS IS THE BASELINE, NOT THE DISCLOSURES.** Of 1,094 assembled
firm-quarters, 86% clear the disclosure side but only **48% have a
commodityBeta**. A commodityBeta needs twelve CONSECUTIVE quarters of wCAR3, and
upstream oil and gas is a sector of frequent IPOs, acquisitions, bankruptcies and
off-calendar filers; only 83 of 193 filers ever satisfy it. Even a perfect
extractor that also read forward guidance would cap near 18 firms per quarter,
still below the threshold of 25. **That is the transferable finding: the binding
constraint on any ORF-conditional fundamental study in this sector is the
twelve-quarter commodityBeta requirement.**

Known extractor limitation, flagged before the run and reported rather than
patched: FORWARD_GUIDANCE was never extracted, so every denominator is
TRAILING_PRODUCTION and horizon-mismatched by construction. Not the cause of the
failure.

2% re-extraction audit (seed 20260911): 89 of 89 documents re-parsed from disk,
0 missing, **0 mismatches, reproduces exactly**.

Full report: `docs/results/stage2_coverage_report.md`.

---

## C-ORF CALIBRATION CLOSED (2026-09-11)

**C-ORF-v3 is the terminal calibration version.** Recorded verdict:
`CONSTRUCTION PASS`, `PERFORMANCE INCONCLUSIVE`, with directionally consistent
descriptive evidence (+2.517% per quarter Q5-Q1, gross Sharpe 0.725, t 1.917,
15 of 28 quarters positive; monotone from Q2 to Q5).

**The Q1/Q2 wobble is accepted as an observed property of the correctly
constructed published-style signal in our short pre-2015 sample.** No attempt
will be made to improve the bottom-quintile ordering. **No C-ORF-v4** unless a
genuinely independent implementation defect is later discovered.

v1 and v2 remain frozen and superseded on fidelity alone.

---

**STAGE 2 -- DESIGN ONLY (2026-09-11).** `docs/STAGE2_DESIGN.md`. No forward
return computed, no fundamental dataset extracted, nothing after 2014-12-31 read.

Hypothesis: among upstream producers, point-in-time disclosed oil exposure
(expected production net of hedges) carries information about the next
earnings-announcement reaction to oil that is not already in the frozen
`commodityBeta`. Tested as an INCREMENT, not a replacement:
`CAR3 = a_q + b1*ORF + b2*(U x dOil) + controls`, primary hypothesis b2 > 0,
Fama-MacBeth over ~28 quarters. Sorting on `fundamental - statistical` is ruled
out in advance (Phase 1B).

Primary variable: effective unhedged oil exposure,
`U = expected_oil_production x (1 - hedge_fraction) / market_cap`, in barrels per
dollar of equity, so `U x dOil` is dimensionless and directly comparable to ORF.
One variable only; ten others ranked and deferred as a future family, not tested
and selected from.

Feasibility survey, 13 documents mechanically selected and recorded before any
fetch (6 large / 7 small, 9 10-K / 4 10-Q, 2008/2011/2014): hedging mentioned in
11/13, swaps 10/13, instrument detail 7/13, but **expected production 5/13 and
percent-hedged 4/13 -- the denominator is the binding constraint, not the hedge
book**. Keyword matching on flattened text was verified unreliable in BOTH
directions, so extraction must work on HTML table cells. SIC 1311 is not the same
as "an oil producer": one of seven small firms was a royalty/land company with no
hedging at all, so a positive-production filter is mandatory.

Coverage gate frozen BEFORE extraction: abandon at construction if fewer than 30
firms per quarter in at least 20 of 28 quarters have both a `commodityBeta` and a
usable `U`. Realistic planning universe 40-70 firms per quarter.

Three falsifications frozen: stale hedge book; wrong commodity (gas); within-
quarter shuffle. No fourth will be added.

Honest novelty boundary: Jin & Jorion (JF 2006) already established that hedging
reduces oil sensitivity. What is untested is whether the DISCLOSED measure adds
anything to Moore-Velikov's ESTIMATED one for predicting the announcement
reaction.

Blocked on one config value: `www.sec.gov/Archives` returns 403 to this
project's User-Agent and `MARKETLAB_CONTACT` is unset.

**C-ORF-v3 result (2026-09-11). CONSTRUCTION PASS on all six criteria;
PERFORMANCE INCONCLUSIVE.** The calibration track's first clean construction.

Criterion 4, which failed in v2, now reports max 1 record per (security, fiscal
period). Criterion 3 is bidirectional with no issuer fixture: 0 admitted
violations, 0 admitted without a backing record, 22,768 wrong-fiscal-month
exclusions, 0 unexplained. 29 formations 2007-12..2014-12, 28 with returns,
136,392 admitted announcements, 1,986 firms per formation (median), 58,310 betas.

Primary (NYSE breakpoints, value weighted): quintiles 1.848 / 1.478 / 1.926 /
2.827 / 4.365 % per quarter. **Q5-Q1 +2.517%, gross Sharpe 0.725, t 1.917, 15 of
28 quarters positive.** All-stock breakpoints +2.152%, Sharpe 0.656, t 1.736.
Deciles secondary: NYSE +3.168%, t 2.007 -- not promoted, deciles are secondary.

Not CONSISTENT (quintiles not broadly monotone -- Q1 sits above Q2 -- and the
primary t is below 2; an insignificant positive is not a replication pass). Not
INCONSISTENT (right sign, top quintile highest, clean Q2->Q5 gradient, no
significant wrong-signed result). Net withheld, no new cost model, no diagnostic
added after seeing the result.

Historical, transparency only -- no version chosen for returns, hierarchy fixed
in advance as v3 > v2 > v1 on fidelity alone:
v1 +2.597% / 0.735 / 1.945 (construction FAIL); v2 +2.094% / 0.598 / 1.583
(construction FAIL); v3 +2.517% / 0.725 / 1.917 (construction PASS).

Full result: `docs/results/orf_v3_pre2015.md`.

**C-ORF-v3 (2026-09-11), external calibration / correctness rerun.** Corrects
exactly one defect, the one the frozen v2 construction gate found: v2 did not
enforce one fundamentals row per (security, fiscal period) before matching
events, while Compustat `fundq` supplies one observation per fiscal period. v3
keeps the first-reported row per (security, fiscal period), by earliest filing
date, before any event is matched. Required regardless of performance: v2 was
positive (+2.094%/qtr, Sharpe 0.598).

**CONSTRUCTION PASS on all six criteria.** Criterion 4 now reports 1 record per
(security, fiscal period). Criterion 3's issuer fixture is replaced by a
bidirectional test of `floor(FQTR/100)==dates(i-3)`: 0 admitted violations, 0
admitted without a backing record, 22,768 excluded for a wrong fiscal month, and
**0 unexplained exclusions**. The v2 criterion-3 record stands verbatim as
"PASS on estimator substance; frozen automated criterion FAIL due to erroneous
test fixture"; v2's aggregate FAIL was criterion 4 and is unchanged.

**The defect was real but nearly inert on the signal**, unlike v1->v2: wCAR3
correlation 0.9946, beta correlation 0.9944, rank correlation 0.9931, **1.30% of
beta signs change**, predictedCAR correlation 0.9956. Coverage rises slightly
(57,384 -> 58,310 betas; 1,936 -> 1,986 firms per formation) because events the
phantom periods had consumed return to their genuine periods. Compare v1->v2:
24.2% sign changes, beta correlation 0.653.

Hierarchy fixed in advance: **v3 supersedes v2 supersedes v1, solely by
implementation fidelity.** Only v3 is eligible to inform the Stage-2 decision.
Final planned correctness rerun unless v3 itself exposes another independently
demonstrable defect; no v4 merely because v3 performance is unattractive.
Pre-registration: `docs/OIL_ORF_CALIBRATION_V3_PREREGISTRATION.md`.

**C-ORF-v2 result (2026-09-10).** Approved and run through 2014-12-31.
**CONSTRUCTION FAIL on criterion 4**; criteria 1, 2, 5, 6 pass and criterion 3
passes on substance.

Criterion 4 caught a real defect in v2's approximation: Compustat `fundq`
holds one row per (gvkey, datadate), but v2 matched an event to every
fundamentals row without first enforcing one row per (security, fiscal period),
producing up to 3 announcement records for one fiscal period. Fix for a future
v3: keep the first-reported row per (security, fiscal period), by earliest
filing date. Not applied -- a construction FAIL is not repaired by tuning.

Criterion 3's substance passed (0 members violating `floor(FQTR/100)`, 0 without
a backing record, 23,197 excluded by the filter). It was *coded* FAIL by a
factually wrong fixture of mine: I asserted Costco could never be admitted, but
its 52/53-week year ends on the Sunday nearest 31 August, so 14 of its 33 period
ends fall in September and the published condition admits them. TGT/ADBE/AGX/MTN
were all zero as asserted.

**PERFORMANCE INCONCLUSIVE.** Quintiles 1.956 / 1.481 / 1.912 / 3.014 / 4.050 %
per quarter -- the monotone staircase is gone, Q1 sits above Q2 -- Q5-Q1
+2.094%, t 1.583, gross Sharpe 0.598, 15 of 28 quarters positive. Robust in
shape to all-stock breakpoints. Not CONSISTENT (not broadly monotone, not
significant); not INCONSISTENT (right sign, top quintile highest).

Descriptive only, no choice made: v1's Q5 3.834% -> v2 4.050%, while v1's Q1
1.237% -> v2 1.956%. What the corrections removed was the bottom of the sort.
**v1 was superseded before v2 returns were observed because of implementation
defects.** Full result: `docs/results/orf_v2_pre2015.md`.

**C-ORF-v2 (2026-09-10), external calibration / correctness rerun.** Justified by
correctness, not performance: v1's returns were attractive (monotone quintiles,
+2.60%/quarter, Sharpe 0.735) and are being discarded anyway because the central
construction variable partly depended on an input file's sort order and on a
missing fiscal-quarter filter.

Recovered from source: the published announcement date is **Compustat
`comp.fundq.rdq`** -- Report Date of Quarterly Earnings, the first public report
of a quarter's results -- paired natively with **`datadate`** as `FQTR`, linked to
CRSP via `crsp_ccmxpf_lnkhist`. The published month-level dedup groups by
*(permno, RDQ month)* and keeps the latest fiscal period; it never chooses
between two announcements of the same quarter, because Compustat never presents
two.

v2 joins each fiscal period end (the actual period end, never a
calendar-normalised quarter date) to Item 2.02 events: the announcement is the
earliest event in `(period end, filing + 7 days]` not already claimed by an
earlier period. Rule frozen before any return, and
supported by a 30-case EDGAR metadata classification (first event was
earnings-type in 29 of 30; later events were supplements, filing-day duplicates,
or a restatement). No market reaction was examined.

Construction impact vs frozen v1: announcements 159,317 -> 136,286 (-14.5%);
23,197 excluded by `floor(FQTR/100) == dates(i-3)`; beta cells 72,729 -> 57,384
(-21.1%); firms per formation 2,522 -> 1,936; wCAR3 correlation 0.614, beta
correlation 0.653, **24.2% of beta signs change**. Estimator untouched.

**C-ORF-v1 A.6 FAILED as preregistered. Postmortem determined A.6 was not implied
by the source paper and was therefore a misspecified calibration criterion.** v2
carries no economic sanity gate and no substitute; signed industry summaries are
reported in the authors' own form but gate nothing.

Pre-registration: `docs/OIL_ORF_CALIBRATION_V2_PREREGISTRATION.md`.

**C-ORF construction postmortem (2026-09-10).** Construction-only, no forward
return computed; the frozen C-ORF verdicts are unchanged. Findings:

- the failed economic-sanity criterion **was misspecified**. The paper's only
  per-industry table (`add_online_appendix_table.m`) reports the *signed* mean
  and cross-sectional sd of the beta and runs *within*-industry sorts; nowhere do
  the authors claim Oil should lead on |beta|, and `commodityBeta` is not a
  measure of physical oil exposure.
- **no external construction oracle exists.** The repo commits no intermediate
  `.mat` outputs, the run log has timings only, and the industry table's numbers
  are in the paywalled OUP online appendix. Its exact definition was recovered
  and our analogue computed in that form.
- **|beta| ranks estimation noise, not exposure.** Spearman(median |beta|,
  median se) = +0.745; Spearman(median se, peer-event count) = -0.363; pooled
  median |t| on beta is 0.802 against 0.674 for pure noise.
- **two implementation defects found.** (1) The duplicate-event rule that ran
  kept the *latest* Item 2.02 event per firm-quarter, not the first as
  documented, because the source file is in descending date order; the
  alternative rule flips **23.9%** of beta signs. (2) Off-calendar fiscal filers
  are included with a misattributed quarter where the published estimator
  excludes them -- floor 5.05%, EDGAR check on 40 firms (33/40 correct) shows
  the classifier under-detects, so the true share is higher.

Recommendation recorded: **DO NOT PROCEED to Stage 2.** A corrected calibration
requires a new pre-registration and version label.

**Ideas logged, never tested against returns** (post-hoc if proposed after the
return result, so they belong to a future estimator's own pre-registration):
beta shrinkage; standardising beta by its standard error; a minimum
peer-announcement count; weighting by estimation uncertainty; a longer estimation
window. Full postmortem: `docs/results/orf_construction_postmortem.md`.

**C-ORF revision 2** corrected two defects in revision 1's reading of the
published algorithm, both found while verifying a different instruction:
`dcapmb` is the *sum* of the contemporaneous and lagged market betas, not the
contemporaneous coefficient; and `wCAR3` is the firm's *own* abnormal return on
its peers' announcement days, not its peers' abnormal returns. Revision 1 would
have passed its own construction check while computing the wrong quantity. The
corrections were made before any return was computed, which is the only reason
they cost nothing.

Revision 2 also downgraded FF49 and NYSE breakpoints from FUNCTIONALLY
EQUIVALENT to APPROXIMATION, because the pipeline had assigned each security a
single current SIC and exchange, and 5.62% of tickers get a different FF49
industry at 2010-06-30 under point-in-time reconstruction.

H-2, H-3 and H-4 belong to the **propagation family** and count **once**
against the validation budget. Each is listed separately so the true search
breadth stays visible.
