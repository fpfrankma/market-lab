# `CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / v2`

**External calibration / correctness rerun.** Not a new economic hypothesis, not
a new specification search, and not a rescue attempt.

Written before any v2 return is computed. The v1 record
(`docs/results/orf_calibration_pre2015.md`) is frozen and is not edited by this
document.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**

---

## Why a rerun is scientifically justified

The v1 construction postmortem found two defects in the implementation, not in
the hypothesis:

1. **The announcement chosen for a firm-quarter depended on the sort order of an
   input file.** v1 deduplicated by streaming and keeping the first row seen;
   `events_item202_pre2015.csv` is in descending date order, so it kept the
   *latest* Item 2.02 event of each calendar quarter. Nothing in the
   pre-registration or the source paper specified that. Measured at construction
   level, the obvious alternative flipped the sign of **23.9 %** of betas.
2. **Firms reporting a different fiscal quarter entered the peer set.** v1 had no
   fiscal-period information, so every announcement in calendar quarter Q was
   assumed to report the quarter ending at Q−1. The published code excludes such
   firms outright. At least **13.1 %** of fiscal quarters end in a month that is
   not a calendar-quarter month.

**The distinction that matters: v1's returns were attractive.** Quintiles were
monotone across all five buckets, the long–short was +2.597 % per quarter, and
the gross annualised Sharpe was 0.735. A rerun motivated by performance would
have no reason to exist. This one exists because the central construction
variable was partly an artefact of a file's ordering and of a missing filter.

**v2 replaces v1 because it is more faithful to the externally specified
estimator — not because of its returns**, which have not been computed and will
not be until this document is approved.

---

## 1. The published announcement date: exact source and semantics

Traced through `mergeCRSPCOMP.m` and `getCOMPUSTATQuery.m` in the
AssayingAnomalies library update.

**Source: Compustat quarterly, `comp.fundq`.** The query is
`select gvkey, RDQ ...` from `COMP.FUNDQ`, filtered
`indfmt='INDL'`, `datafmt='STD'`, `consol='C'`, `popsrc='D'`. Not IBES, not
CRSP, not a filing-date proxy.

```matlab
% Drop observations with no RDQ or outside of our sample
idxToDrop = isnat(comp_fundq.rdq) | ... ;

% Create the dates variable in yyyymm format - assume available at the end
% of the RDQ month
comp_fundq_linked.dates = 100*year(comp_fundq_linked.rdq) + month(comp_fundq_linked.rdq);

adj_comp_fundq_linked.RDQ  = 10000*year(rdq)      + 100*month(rdq)      + day(rdq);
adj_comp_fundq_linked.FQTR = 10000*year(datadate) + 100*month(datadate) + day(datadate);
```

| variable | is | semantics |
|---|---|---|
| `RDQ` | `comp.fundq.rdq` as YYYYMMDD | **Report Date of Quarterly Earnings** — the date quarterly results are *first publicly reported*. A press-release date, not an SEC filing date. |
| `FQTR` | `comp.fundq.datadate` as YYYYMMDD | the **fiscal period end** of that same Compustat row |

The pair is native: one `fundq` row carries both. Linking to CRSP goes through
`crsp_ccmxpf_lnkhist`, with `datadate` required to lie inside `[linkdt, linkenddt]`,
and rows without a `permno` dropped.

**So the economic event the published estimator regards as "the quarterly
earnings announcement" is the first public report of that fiscal quarter's
earnings, and it arrives already bound to the fiscal period it reports.**

### The published duplicate rule, also recovered

```matlab
% Note: there are cases where multiple stock-quarter data points are
% associated with a single earnings announcement date (RDQ). These could be
% due to restatements, or delays in announcements.
% We'll deal with these by leaving the latest available fiscal quarter
% associated with each RDQ
comp_fundq_linked = sortrows(comp_fundq_linked, {'permno','rdq','datadate'});
adj = varfun(@(x) x(end,:), comp_fundq_linked, 'GroupingVariables', {'permno','dates'});
```

**This is not a rule for choosing between two earnings announcements of the same
quarter.** It groups by *(permno, RDQ month)* and keeps the record for the latest
fiscal period — it resolves several fiscal quarters landing on one announcement
month, which is the opposite problem. Compustat never presents two announcement
dates for one fiscal quarter, so the question v1 was implicitly answering does
not arise in the source.

---

## 2. The deterministic approximation

Two facts that Compustat holds in one row, we hold in two tables, so they are
joined:

| published | ours |
|---|---|
| `FQTR` = `comp.fundq.datadate` | **the fiscal period end from licensed fundamentals (not shipped)** |
| `RDQ` = `comp.fundq.rdq` | the earliest **Item 2.02** event in that period's window |

**The actual fiscal period end, never a calendar-normalised quarter date.**
Normalising a fiscal period to the nearest calendar quarter end would silently
re-admit exactly the 52/53-week filers the published filter excludes; only the
actual period end is Compustat's `datadate`.

**The frozen matching rule:**

```
window(P)  =  ( P , filing_date(P) + 7 days ]
RDQ(P)     =  earliest Item 2.02 event in window(P) that no earlier period
              has already claimed
```

- **Earliest**, because Compustat's `rdq` is the date results are *first*
  publicly reported (§3).
- **Strictly after P**, because a release on the last day of a quarter cannot be
  that quarter's results.
- **Filing date + 7 days**, because a minority of issuers file the periodic
  report first and furnish the Item 2.02 within the following days; without the
  grace those announcements vanish. Measured: **8,835 periods (4.2 %)** have
  their first event within 7 days after the filing date.
- **An event is consumed by at most one period**, periods walked in ascending
  order. A very late filing therefore keeps its own announcement instead of
  stealing the next quarter's, and no event is double-counted.

Then the published month-level rule is applied unchanged: group by
*(security, month(RDQ))*, keep the record with the latest fiscal period end.

---

## 3. The duplicate-event rule, and the evidence for it

9.18 % of matched fiscal periods have more than one Item 2.02 event inside the
window. Thirty cases were selected mechanically (seeded shuffle, distinct
issuers, recorded to disk before any lookup) and classified from **EDGAR filing
metadata only** — the 8-K `items` list, the filing's `reportDate`, and position
in the window. **No market reaction was examined.**

| label | first event | later event |
|---|---|---|
| clean earnings release (2.02[,9.01]) | 18 | — |
| earnings release with Reg FD (7.01) | 5 | 4 |
| results bundled with governance/other items | 6 | 2 |
| second Item 2.02 for the same period | — | 24 |
| non-reliance / restatement (4.02) | — | 1 |
| no items metadata in EDGAR | 1 | — |

**The first event in the window was an earnings-type 8-K in 29 of 30 cases**, the
single exception being an EDGAR metadata gap rather than a different kind of
filing. Later events were overwhelmingly supplemental Item 2.02 filings for the
same period — several filed on the periodic filing date itself, several carrying
the *same* `reportDate` as the first — and in one case a restatement, which is
certainly not the announcement.

**Frozen rule: the earliest qualifying event.** It follows Compustat's own
definition, it is deterministic, it uses only objective metadata, and the sample
supports it. It is frozen before any v2 return is computed.

---

## 4. The off-calendar fiscal-quarter rule

The published condition, from `makeWghtFctn.m`:

```matlab
ind = isfinite(tempDataDateQ) & isfinite(tempRDQ) & (tempInds) > 0 & ...
      floor(tempDataDateQ/100) == dates(i-3);
```

**In plain English:** when the peer set is formed at the end of a calendar
quarter, an announcement is admitted only if the *fiscal* quarter it reports
ended in the month that closed the *previous* calendar quarter. A firm reporting
a quarter that ended in any other month is reporting a different period, so it is
not a peer for this one and does not enter the set at all.

That one condition removes:

- **January/February fiscal-year-end retailers** — Target (FYE 02-01) has
  quarters ending Apr/Jul/Oct/Jan, so its November announcement reports a quarter
  that ended 30 October, not 30 September;
- **any other non-calendar fiscal year** whose quarters miss the boundary —
  Costco (Aug), Adobe (Nov), Vail Resorts (Jul), Argan (Jan), Biomet (May);
- **52/53-week filers whose period slips into the next month** — KTII's
  `2009-Q4` ends 2010-01-02, and `floor(20100102/100) = 201001 ≠ 200912`;
- and it keeps 52/53-week periods that end a few days *early* in the right month
  (2010-09-26 is still September).

**Fiscal-quarter membership is never inferred from the announcement lag.** The
v1 postmortem's lag classifier was verified against EDGAR at 33/40 and its errors
were one-sided — Target, a genuinely off-calendar filer, reports only 48 days
after the prior calendar quarter end and was misclassified as aligned. v2 uses
the fiscal period end itself.

`lastQuarterEnd` is `mode(FQTR)` over the admitted members — one scalar per
quarter, exactly as the original computes it, so a handful of 52/53-week members
cannot move the `1/d²` weighting origin.

Tests: `tests/test_orf_events.py`, including each named issuer above, fast
reporters, and period ends on both sides of a calendar-quarter boundary.

---

## 5. Observations affected

| | v1 | v2 | change |
|---|---|---|---|
| Item 2.02 events in range | 182,422 | 182,422 | — |
| announcements entering peer sets | 159,317 | **136,286** | **−14.5 %** |
| excluded by the `floor(FQTR/100)` filter | 0 | **23,197** | — |
| fiscal periods matched to an announcement | n/a | 160,211 of 319,922 | |
| periods with >1 candidate event | n/a | 14,833 (**9.18 %** of matched) | |
| RDQ-month dedup collisions | n/a | 303 | |
| wCAR3 finite cells | 153,275 | **131,121** | −14.5 % |
| commodityBeta cells | 72,729 | **57,384** | **−21.1 %** |
| firms per formation, median | 2,522 | **1,936** | −23.2 % |
| peer events per industry-quarter, median | 150 | 134 | −10.7 % |
| formations | 29 (2007-12…2014-12) | 29 (2007-12…2014-12) | — |

**Construction-level agreement between v1 and v2** (no return involved):

| | |
|---|---|
| wCAR3 correlation | **0.614** |
| commodityBeta correlation | **0.653** |
| commodityBeta rank correlation | 0.637 |
| **beta sign-change rate** | **24.2 %** |
| median &#124;Δbeta&#124; ÷ median &#124;beta_v1&#124; | 0.661 |
| predictedCAR correlation | 0.674 |

The corrections materially alter the signal, as expected and as stated in
advance. **v2's wCAR3 cells are a strict subset of v1's** (131,121 in both), so
the change is a removal of wrongly-admitted records plus a re-selection of which
event represents each firm-quarter.

The v1 replica embedded in the v2 runner reproduces the frozen v1 construction
exactly — **72,729 beta cells**, matching `orf_calibration.json` — so the
comparison is like-for-like.

---

## 6. The estimator is unchanged

Deliberately **not** introduced, and not to be introduced in v2: shrinkage,
standardisation by standard error, minimum t-statistics, minimum industry size,
beta-SE weighting, changed winsorisation, longer estimation windows.

That 12-quarter betas are noisy — pooled median |t| of 0.802 against 0.674 for
pure noise — is a property of the published estimator on a short sample. Stage
1's job is to implement Moore–Velikov faithfully. Those ideas stay in the ledger
as candidates for a separate novel experiment with its own pre-registration.

`marketlab/studies/orf_core.py` is imported by the v2 runner unmodified.

---

## 7. Frozen v2 calibration criteria

### The removed criterion, recorded rather than erased

> **C-ORF-v1 A.6 FAILED as preregistered. Postmortem determined A.6 was not
> implied by the source paper and was therefore a misspecified calibration
> criterion.**

**v2 has no economic sanity gate.** No substitute outcome-informed check is
introduced. Signed industry summaries are *reported* in the authors' own form but
gate nothing.

### A. CONSTRUCTION — `PASS` / `FAIL`

1. **Exact formula reproduction.** `dcapmb = beta(2)+beta(3)` over 252 sessions;
   `xret = dret − dcapmb·dmkt` on the raw return; CAR3 the product of three gross
   abnormal returns over D−1…D+1; `1/d²` weights from `mode(FQTR)`; the beta
   regression exactly 12 quarterly pairs with oil lagged one quarter and a
   constant; `predictedCAR = beta × current quarterly oil change`.
2. **Timing.** No oil observation dated at or after the CAR3 quarter enters a
   beta; the quarterly transform never reaches forward; no session, month or
   output dated ≥ 2015-01-01 is read.
3. **Fiscal-quarter matching.** Every admitted member's `floor(FQTR/100)` equals
   the prior calendar quarter month; the named off-calendar issuers are excluded;
   52/53-week periods are classified by the actual fiscal period end, not a
   calendar-normalised date.
4. **Announcement-record integrity.** At most one announcement per
   (security, fiscal period); no Item 2.02 event serves two periods; the
   RDQ-month dedup reproduces the published `varfun(@(x) x(end,:))` rule.
5. **Signal non-degeneracy.** `predictedCAR` is cross-sectionally dispersed and
   sign-varying, and its sign flips with the sign of the quarterly oil change.
6. **No unresolved data-mapping defect.** Unresolved tickers, off-calendar-date
   events, SIC chain breaks and unmatched fiscal periods are all reported and
   within the bounds stated in §5.

FAIL on any of these stops the branch; it is not repaired by tuning.

### B. PERFORMANCE — `CONSISTENT` / `INCONSISTENT` / `INCONCLUSIVE`

Unchanged from v1, including both prohibitions:

- an insignificant positive result **may not** be reported as a replication pass;
- the published 1975–2021 Sharpe ≈ 0.50 **may not** be used as a threshold.

On ~28 quarterly observations INCONCLUSIVE remains the expected outcome and is
not a failure.

**And one addition specific to a rerun: v1 and v2 are not compared to decide
which is better.** v2 supersedes v1 on fidelity grounds already established.
Whether v2's returns are better, worse, flat or inverted, the v2 number is the
one that stands, and the result is reported either way.

### Reported, gating nothing

Signed industry summaries in `add_online_appendix_table.m` form (100×mean,
100×sd, skewness, kurtosis per FF49); the per-quarter beta and `predictedCAR`
distributions; peer-event counts; usable-signal coverage; and a comparison
against the published appendix table **if** it is ever obtained.

---

## 8. Boundaries and enforcement

| | |
|---|---|
| calibration window | 2007-12 → 2014-12 formation quarters |
| forbidden | any data or output dated ≥ 2015-01-01 |
| validation 2015–2019 | untouched |
| holdout 2020–2024 | untouched |

`scripts/run_orf_v2.py` refuses any `--end ≥ 2015-01-01` with exit 2, and exits 3
on the portfolio stage until this document is approved. `assert_bounded` fires on
sessions, oil months and quarter months. Fundamentals rows with a fiscal period
end after `end` are dropped on read.

## 9. Ledger

Logged as **`C-ORF-v2`, external calibration / correctness rerun** — not a novel
economic trial. It consumes no validation or holdout attempt, as v1 did not.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**
