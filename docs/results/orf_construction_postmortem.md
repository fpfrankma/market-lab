# C-ORF construction postmortem

Run 2026-09-10, after the frozen result. **No forward return was computed.**
The recorded C-ORF verdicts are unchanged: `CONSTRUCTION FAIL`,
`PERFORMANCE INCONCLUSIVE`.

Reproducibility gate: the postmortem recomputes the construction variables and
its per-quarter beta counts match `data/derived/orf_calibration.json` for **29 of
29 quarters, zero mismatches**. It is describing what was frozen, not a variant.

Output: `data/derived/orf_postmortem.json`,
`data/derived/orf_fiscal_verification.json`.

---

## 1. Does the paper support the Oil-industry sanity criterion? **No.**

The criterion was ours. Nothing in the paper or the replication code implies it.

**What the authors document about industries.** Three places, all located:

| where | what it does |
|---|---|
| `make_tables.m`, Table 6 | "robustness to industry classification" — FF10/FF17/FF49/SIC2d/3d/4d, i.e. does the *strategy* survive a different peer definition |
| `make_tables.m`, Table 1 | reports `100*prt_char(wCAR3, ind)` as a portfolio characteristic — the industry-weighted CAR3 of each quintile, not a per-industry breakdown |
| `add_online_appendix_table.m` | the only per-industry table: for each FF49 industry, `100 × mean`, `100 × sd`, skewness and kurtosis **of the signed changes beta**, plus a within-industry long–short Sharpe |

**None of them is a claim about which industries carry the largest |beta|**, and
the appendix table reports the **signed mean**, never the absolute value. There
is no energy-concentration analysis and no discussion — anywhere we can reach —
of which industries oil helps or hurts. The abstract mentions no industry at all:

> "We provide evidence that equity investors are slow to process information
> about how current oil price changes affect future earnings announcements."

**The appendix table's design argues against our criterion.** Its core column is
built by masking the forecast to one industry and sorting *within* it:

```matlab
temp = oilResponseForecast;
temp(FF49~=i) = nan;
ind = makeUnivSortInd(temp, nPtf, NYSE);
res = runUnivSort(ret, ind, dates, me, ...);
```

A within-industry quintile sort only means something if `predictedCAR` varies
**inside** each industry. The authors built their robustness check on exactly
that premise. Our criterion assumed the opposite — that the interesting variation
is *across* industries, with Oil on top. Those are different objects.

**And the estimand is not physical oil exposure.** `commodityBeta` is the slope
of a firm's own 3-day abnormal return *on the days its industry reports earnings*
against **lagged** quarterly oil changes. It is a measure of how a firm's
earnings-season repricing loads on last quarter's oil move — not of how oil moves
an oil producer's cash flow. An oil producer whose exposure is already fully
priced by the time it reports would have a **small** beta, and that would be the
mechanism working, not failing.

**Conclusion: criterion A.6 was misspecified.** It tested an intuition the
published work neither states nor relies on. *The C-ORF verdict is not changed by
this* — the criterion was frozen, it failed, and the record stands.

---

## 2. External construction oracle: **none obtainable**

| artifact | status |
|---|---|
| intermediate `.mat` files in the repo | **absent** — every script writes to `Data\...`, which is not committed. The full tree is 73 paths: scripts, a plotting package, `Inputs/ExpectedOilKilianData.xlsx`, and a run log |
| saved `commodityBeta` / `predictedCAR` | absent |
| portfolio memberships | absent |
| summary tables / run outputs | `mv_raps_log_20230511.txt` records **timings only** — stage names (FF10, FF17, FF49, SIC2d/3d/4d, oil prices, betas, forecasts, figures) and no numbers |
| descriptive statistics | the per-industry beta table exists, but only as **published numbers** in the OUP online appendix, which is paywalled |
| SSRN working paper 3164353 | behind a bot-verification challenge, which I did not attempt to bypass |
| author's homepage | links only to the paywalled OUP page for this paper |

**So there is no compatible historical intermediate output to compare against.**

What was recovered instead is the appendix table's **exact definition**, so our
analogue is computed in precisely that form and a comparison becomes a one-step
job if you can obtain the appendix through a library:

```
indMean(i) = mean over quarters of ( cross-sectional mean of beta among industry i )
indStd(i)  = mean over quarters of ( cross-sectional sd   of beta among industry i )
reported as 100*indMean, 100*indStd, plus skewness and kurtosis
```

Ours, in that form (29 quarters, 2007-12…2014-12 — theirs is 1975-01 onward, so
the levels are not expected to match):

| FF49 | 100×mean | 100×sd | skew | kurt |
|---|---|---|---|---|
| Gold | −0.0536 | 0.0499 | 0.41 | 1.50 |
| Mines | −0.0176 | 0.0528 | — | — |
| **Oil** | **−0.0180** | **0.0480** | — | — |
| Coal | +0.0133 | 0.0546 | — | — |
| Banks | +0.0220 | 0.0496 | — | — |
| Softw | +0.0038 | 0.0611 | — | — |
| Util | −0.0037 | 0.0291 | 0.28 | 6.91 |

Full 49 rows in `data/derived/orf_postmortem.json`. Note that in the authors'
own summary the signed means are tiny and mixed in sign, and Oil is **negative**
while Banks is positive.

---

## 3. Why |beta| falls with industry size

Per-industry diagnostics, 49 industries, 72,729 betas. `se` is the textbook
standard error of the frozen 12-observation OLS, recovered by carrying the
residual sum of squares; the slope arithmetic is asserted identical to
`commodity_betas` on all 72,729 cells.

| Spearman across industries | |
|---|---|
| median &#124;beta&#124; vs **median se(beta)** | **+0.745** |
| median se(beta) vs peer-announcement count | **−0.363** |
| median &#124;beta&#124; vs peer-announcement count | −0.297 |
| median &#124;beta&#124; vs number of beta cells | −0.319 |
| median &#124;t&#124; vs peer-announcement count | −0.107 |

**The chain is: fewer peer announcements → noisier `wCAR3` → larger se(beta) →
larger |beta|.** The proximate driver is the standard error (+0.745), and
industry size is one of its causes (−0.363). The hypothesis is supported.

The ranking reads as a size ordering almost directly:

| top of the &#124;beta&#124; ranking | peer events | | bottom of the ranking | peer events |
|---|---|---|---|---|
| Gold | 8 | | Smoke | 5 |
| Txtls | 10 | | Util | 114 |
| Ships | 8 | | Insur | 133 |
| FabPr | 11 | | Food | 51 |
| PerSv | 48 | | Aero | 17 |

with Oil at rank 17/49 (133 peer events), Softw 19 (219), Coal 20 (12), Banks 29
(505).

*(The frozen result document reports Oil at 19/49. Both are right for what they
measure: that run classified each security by its industry in the **final**
quarter and pooled, while the postmortem uses the point-in-time industry at each
formation. The point-in-time version is the better measurement; neither changes
the verdict, and the frozen document is not edited.)*

### The stronger finding: the betas are barely distinguishable from noise

| | value | pure-noise reference |
|---|---|---|
| pooled median &#124;t&#124; on beta | **0.802** | 0.674 = median of &#124;N(0,1)&#124; |
| share &#124;t&#124; > 2 | 12.3 % | ≈7.3 % for t with 10 df |
| share &#124;t&#124; > 3 | 3.4 % | ≈1.3 % |

Median |t| per industry runs from 0.59 (Soda) to 1.18 (Gold). **A 12-observation
regression of a 3-day announcement-window abnormal return on lagged quarterly oil
produces an estimate whose typical magnitude is roughly what sampling error alone
would produce.** There is some signal — 12.3 % beyond |t|>2 against 7.3 % — but
individual betas carry little information, and a cross-sectional ranking of
|beta| is therefore mostly a ranking of estimation variance.

This is a property of the estimator in a short sample, not evidence of a coding
error. It also explains A.6 fully without any appeal to oil economics.

---

## 4. Fiscal-quarter and event alignment audit

### 4a. An implementation defect: the duplicate rule that actually ran

**The frozen run did not apply the rule its write-up describes.**

`run_orf_calibration.py` dedupes while streaming and keeps the **first row it
encounters** for a (firm, quarter). `events_item202_pre2015.csv` is in
**descending** date order — it begins 2014-12-31 and ends 2004-08-23 — so the row
kept is the **latest** Item 2.02 event in the quarter. The sort by date happens
afterwards and does not change which row survived. The result document says
"first per firm-quarter kept"; that describes the post-sort order, not the code.

The postmortem reproduces the latest-event rule exactly (hence 29/29 agreement)
and computes the earliest-event alternative alongside, **at construction level
only, with no return calculated for either**:

| | |
|---|---|
| wCAR3 cells present under both rules | 153,231 |
| **share of wCAR3 cells that differ** | **98.2 %** |
| wCAR3 correlation between rules | **0.664** |
| beta correlation | **0.683** |
| beta rank correlation | 0.656 |
| median &#124;Δbeta&#124; ÷ median &#124;beta&#124; | **0.711** |
| **share of betas changing sign** | **23.9 %** |

The 98.2 % figure is not a typo and is not surprising once stated: changing which
date represents one firm changes the peer-date set for **every** firm in that
industry-quarter, so a rule affecting 11 % of announcements perturbs nearly all
of the weighted averages.

**An unspecified choice, decided accidentally by a file's sort order, moves the
central construction variable by about its own magnitude and flips the sign of
about a quarter of it.** That is an implementation defect, not a nuance.

Which rule is right is not settled here and is not tested against returns. The
economic object is the announcement of the fiscal quarter that just ended, which
argues for the earliest event; 20.7 % of duplicate pairs are within 7 days
(preliminary/final or amended releases) and 17.5 % are more than 45 days apart
(likely a *different* fiscal quarter landing in the same calendar quarter).

| duplicates | |
|---|---|
| raw announcements in range | 179,405 |
| kept after the rule | 159,317 |
| dropped | **20,088 (11.2 %)** |
| securities ever affected | **4,574** |
| gap between the pair: p10 / median / p90 | 3 / **21** / 56 days |

**Protocol deviation, recorded and not hidden:** the duplicate-handling rule was
decided after the pre-registration was written and before returns were computed.
It is now also known to have been *mis-described*. Both facts belong to the
record.

### 4b. Off-calendar fiscal filers — a second discrepancy from the published estimator

The authors keep only firms whose fiscal quarter end **is** the prior calendar
quarter end:

```matlab
ind = ... & floor(tempDataDateQ/100) == dates(i-3);
```

Firms whose quarters end in other months are excluded outright. We have no
`FQTR`, so our rule attributes every Item 2.02 event in calendar quarter Q to the
quarter ending at Q−1 — correct for any firm whose quarters land on calendar
boundaries (including non-December *fiscal year* ends such as June), wrong for
Jan/Apr/Jul/Oct and Feb/May/Aug/Nov filers, typically retailers.

Announcement lag from the prior calendar quarter end, all 179,405 events:

| p05 | p25 | median | p75 | p95 |
|---|---|---|---|---|
| 15 | 26 | **34** | 44 | 74 days |

41.9 % land in the first month of the quarter, 47.1 % in the second, 11.0 % in
the third. A median lag above 60 days is the signature of a fiscal quarter that
ended after the one we attribute it to: **287 of 5,680 securities with ≥8 events
(5.05 %)**.

**Verified against EDGAR**, not asserted. Sample of 40 recorded before any
lookup (seed 20260910, 20 from each predicted group), checked against the
`reportDate` on each issuer's 10-Q filings 2005–2014:

| predicted → observed | n |
|---|---|
| off-calendar → off-calendar | **18** |
| off-calendar → calendar | 2 |
| calendar → calendar | 15 |
| **calendar → off-calendar** | **5** |

**33 of 40 (82.5 %).** The error is one-sided and it matters: the classifier
catches genuine off-calendar filers well (18/20) but **misses them among the
firms it calls aligned (5/20)**. The clean miss is Target — fiscal year end
02-01, 10-Q periods in Apr/May/Jul/Aug/Oct/Nov, yet a median lag of only 48 days
because it reports quickly. Confirmed off-calendar cases in the sample include
Costco (Aug FYE, periods Feb/May/Nov), Adobe (Nov FYE), Vail Resorts (Jul FYE),
Argan (Jan FYE, periods Apr/Jul/Oct) and Biomet (May FYE).

**So 5.05 % is a floor, not an estimate.** The sample's false-negative rate
suggests the true share of misattributed firms is materially higher — the
confusion matrix taken at face value puts it in the 10–25 % range, on 20 firms
per cell, so treat it as an order of magnitude and not a number.

### 4c. The remaining checks

| check | result |
|---|---|
| can one firm contribute two announcements to one fiscal quarter? | **No** after the rule — deduplication is by `(security, calendar quarter)` and is exhaustive |
| announcements on or before the quarter end (`1/d²` undefined) | **0** |
| events on a non-trading date | 381 (0.21 %), dropped |
| ticker unresolvable to a permanent security id | 2,091 (1.1 %) |
| does our rule match the economic object? | **Only for calendar-aligned firms.** For the rest the announcement is attributed to a quarter it does not report, and it also pollutes the peer-date set of every firm in that industry |

---

## 5. Does an implementation defect remain? **Yes — two.**

1. **The duplicate rule was undocumented, accidental and materially consequential**
   (§4a): 23.9 % of betas change sign under the obvious alternative, and the
   write-up described the opposite of what ran.
2. **Off-calendar fiscal filers are included with a misattributed quarter**
   (§4b), where the published estimator excludes them. Floor of 5 %, EDGAR
   evidence suggesting more, affecting peer sets and not just the firms
   themselves.

Neither is the cause of the A.6 failure — §1 and §3 account for that fully, and
A.6 was misspecified in the first place. But both are genuine departures from the
published estimator that were not visible before this audit.

**This is case A in your framing.** Reported, and stopping. Any corrected
calibration needs a new pre-registration and version label; the existing C-ORF
record stays exactly as it is.

---

## 6. Ideas recorded, not tested

Suggested by §3 and **not evaluated against any return** — proposing them after
seeing the return result already makes them post-hoc, so they are logged as
candidates for a future novel estimator with its own pre-registration:

- shrinkage of `commodityBeta` toward zero or an industry mean;
- standardising beta by its own standard error (a t-statistic signal);
- a minimum peer-announcement count per industry-quarter;
- weighting by estimation uncertainty rather than equally;
- lengthening the estimation window beyond 12 quarters.

---

## 7. The performance result, characterised

`PERFORMANCE INCONCLUSIVE` stands. Separately, as **directionally consistent
descriptive evidence and nothing stronger**:

- the predicted direction;
- monotone across all five quintiles;
- +2.597 % quarterly Q5−Q1;
- gross annualised Sharpe 0.735;
- t = 1.945 on 28 quarters;
- sign and magnitude robust to the pre-registered all-stock-breakpoint variant
  (+2.747 %, t = 1.958).

No additional return diagnostic was computed.

---

## 8. Recommendation

# `DO NOT PROCEED`

Not because the sanity criterion failed — that criterion was misspecified, and
§1 and §3 explain the failure without implicating the code. **Because the audit
it triggered found two real construction defects that were previously invisible**,
one of which moves the central variable by its own magnitude.

Stage 2 rests on `commodityBeta` being a trustworthy point-in-time construction.
Right now it is a quantity whose value depends on an accidental file ordering and
whose peer sets include firms reporting a different fiscal quarter. That has to
be settled first, under a new pre-registration.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.** No forward return was
computed in this postmortem.
