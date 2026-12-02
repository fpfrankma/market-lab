# Stage 2 — research design and feasibility study

**Revision 5.1.** Design only. **No forward return was computed or examined at any
point.** Nothing after 2014-12-31 was read. No corpus has been downloaded and no
fundamental dataset has been extracted.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**

Baseline: `CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / V3` — terminal, frozen,
`CONSTRUCTION PASS` / `PERFORMANCE INCONCLUSIVE`.

Definitions in this document are frozen in code at
`marketlab/studies/hedge_exposure.py` and pinned by
`tests/test_hedge_exposure.py` (40 tests), so extraction cannot redefine them.

## Revision log

| rev | change | source |
|---|---|---|
| 2.1 | one estimator; instrument-aware `U` rejected as primary; denominator → trailing production; timing frozen; controls → one; gas placebo dropped; gate re-frozen | directed |
| **3.1** | **primary is now pooled with quarter fixed effects**, not Fama-MacBeth; small-cluster inference frozen as a wild cluster bootstrap | directed |
| **3.2** | falsifications rebuilt to isolate the **hedge component only** — both the shuffle and the stale test | directed |
| **3.3** | **missing-data state machine** frozen; missing is never zero | directed |
| **3.4** | **hedge-horizon normalisation** frozen; the `max(·,0)` floor on `U` withdrawn | directed |
| **4.1** | **"ratio > 1 ⇒ net short oil" WITHDRAWN.** The horizons do not match, so a trailing denominator cannot establish it. Ratios above 1 are flagged and held out of the primary | directed |
| **4.2** | `U` renamed a **disclosed hedge-adjusted oil-production exposure proxy**, not true unhedged exposure | directed |
| **4.3** | shuffle interpretation corrected: survival shows the information is **not specific to the hedge assignment**, which is weaker than "it is size" | directed |
| **5.1** | **cross-filing assembly rule frozen** — numerator and denominator need not share a filing | directed |
| **5.2** | **450-day maximum production-denominator age**, measured from the production period end | directed |
| **5.3** | **expired hedge books are dropped, never carried forward**; the numerator is re-windowed onto the formation cutoff | directed |
| **5.4** | two states added: `STALE_PRODUCTION_DENOMINATOR`, `HEDGE_EXPIRED_AT_FORMATION`; `old_production_flag` added as a non-exclusionary diagnostic | directed |
| 5.1a | documentation only: the identity `U = (P − H) / ME`, and the shuffle named as the key mechanism falsification. **No methodological change.** | directed |

---

## 1. Primary specification — pooled with quarter fixed effects

```
CAR3[i,q] = a_q + b1*ORF[i,q] + b2*FUND[i,q] + g*logME[i,q] + e[i,q]

    FUND[i,q] = U[i,t(q)] * dOil[q]        a_q = quarter fixed effects
```

**Primary hypothesis: `b2 > 0`, conditional on ORF.**

### Why this replaces Fama-MacBeth as the primary

`dOil_q` is common to every firm in quarter *q*. In a per-quarter cross-sectional
regression the entire identifying variation in `FUND` is `U_i × (a constant)`, so
when `dOil_q` is near zero the regressor is near zero for everyone and `b2_q`
becomes wildly imprecise — yet ordinary Fama-MacBeth gives that quarter **equal
weight** in the second-stage average. Our own frozen oil series contains exactly
such quarters: the calibration recorded a quarterly change of **−$0.04** in
2010-09 and **−$0.22** in 2009-09 against **−$62.88** in 2008-12.

Pooling with quarter fixed effects weights each quarter by the identifying
variation it actually contains: a near-zero-`dOil` quarter contributes almost
nothing to `X'X` instead of one vote out of 28.

**What pooling does not do.** It does **not** create more than 28 independent oil
shocks. The cluster count stays 28, the inference below respects that, and the
power arithmetic in §1a is unchanged in substance. The gain is estimator
efficiency and sane weighting, nothing more.

### Inference — frozen before returns

With ~28 clusters, the cluster-robust variance estimator over-rejects badly
(Cameron, Gelbach & Miller 2008), so the CRVE *t* is **not** the primary test.

| | |
|---|---|
| **primary** | **wild cluster bootstrap-t, restricted (null imposed on `b2`), Rademacher weights, B = 9,999, clustered on prediction quarter** |
| secondary | CRVE with the finite-sample correction `c = [G/(G−1)]·[(N−1)/(N−K)]`, evaluated against Student-*t*(G−1) = *t*(27) |
| robustness | Fama-MacBeth by quarter, Newey-West lag 1, *t*(27) — pre-registered, reported once, never promoted |

Rademacher weights are safe here: 2^28 distinct draws is far past the point where
the too-few-clusters degeneracy bites. The project's `t > 3.0` bar applies to the
bootstrap-equivalent statistic.

### 1a. Power — unchanged and still binding

The number of independent oil shocks is 28 whatever the estimator. Expressed
through the Fama-MacBeth arithmetic, which is the transparent version:

| requirement | needed μ/σ of the quarterly coefficient | right sign in |
|---|---|---|
| t = 2.0 | 0.378 | ~65 % of quarters |
| **t = 3.0 (project bar)** | **0.567** | **~72 % of quarters** |
| 80 % power at α = 0.05 | 0.529 | ~70 % of quarters |

**An effect that is real but intermittent will not be detectable here.
`INCONCLUSIVE` remains the most likely outcome, by construction.**

---

## 2. Timing — frozen (unchanged from revision 2)

```
        quarter q-1                          prediction quarter q
 ├──────────────────────────────┤ ├──────────────────────────────────┤
 month i-2      i-1         month i          i+1      i+2        i+3
                                 │ FORMATION INSTANT
                                 │ = close of the last session of q-1

 dOil[q] = oil(month i) - oil(month i-3)     target: D-1..D+1 CAR3 of
 ORF[i]  = commodityBeta[i] * dOil[q]        announcements in q reporting the
 U[i]    = latest filing ACCEPTED strictly   fiscal quarter ended in month i
           before the formation instant
```

A filing accepted during *q−1* **may** update `U`. The conservative
"before *q−1* began" alternative is rejected because that is precisely the
treatment falsification #1 applies (§5); using it as the primary would collapse
the test and its own placebo into one specification. `knowable_at` is the SEC
`acceptanceDateTime`; a 16:05 acceptance is not usable that day.

---

## 3. Hedge-horizon normalisation — frozen

Numerator and denominator must cover comparable spans, so both are anchored on
the **fiscal period end of the disclosing filing** (`report_date`), not on the
filing date.

| question | frozen answer |
|---|---|
| what is "next-year" hedge volume? | positions whose delivery period overlaps `(report_date, report_date + 12 months]` |
| partial-year maturity buckets | **pro-rated by the fraction of the delivery period inside the window.** A calendar-2015 strip at a 2014-09-30 period end counts 273/365 of its volume |
| volume beyond 12 months | **dropped.** Never carried forward into a later period |
| positions ending before `report_date` | dropped |
| oil units accepted | `Bbl`, `MBbl` (×10³), `MMBbl` (×10⁶); rates `Bbl/d`, `MBbl/d`, `BOPD` × the day count of their delivery period |
| units **refused** | `MMBtu`, `Mcf`, `MMcf`, `Bcf`, `Dth`, `gal` — and **`BOE`/`MBOE`/`MMBOE`**, because a blended barrel folds gas in at an energy ratio that has nothing to do with oil-price exposure |
| NGL and gas | **excluded entirely** from the oil numerator. A combined "liquids" figure with no oil/NGL split → `HEDGE_MENTIONED_UNQUANTIFIABLE` |
| swaps / collars / puts / three-ways | included **at face volume, no instrument weighting** |
| collar disclosed as two legs | **counted once**, not once per leg |
| **basis / differential positions** | **excluded by definition.** They hedge the local-versus-benchmark spread and leave flat-price exposure untouched |
| duplicate tables (MD&A repeats the note) | deduplicated on `(period, instrument, volume)` |

### The variable — a proxy, and what a ratio above 1 does *not* mean

```
raw_hedge_ratio = hedged_oil_volume / ttm_oil_production            [-]
U               = ttm_oil_production * (1 - raw_hedge_ratio) / market_cap
                                                                    [Bbl per $]
FUND            = U * dOil                                          [-]
```

**`U` is a disclosed hedge-adjusted oil-production exposure proxy, not true
unhedged exposure.** Hedge instruments are simplified to face volume; trailing
production stands in for future production; some firms give no quantitative
disclosure; basis and maturity complexities are ignored. That is a perfectly
useful research variable. It is not ground truth, and this document no longer
calls it one.

**Withdrawn: "`ratio > 1` implies net short oil".** The numerator looks forward
twelve months and the denominator looks back twelve, so the two do not share a
horizon and the ratio cannot establish that a firm has hedged more than its
*future* production. A ratio above 1 is equally consistent with expected
production growth, an acquisition or divestiture, trailing production simply
being below forward production, a hedge-horizon mismatch, a unit or parsing
error — or genuine over-hedging. Those cannot be separated without a
forward-production denominator.

**Frozen treatment.** The raw ratio is kept for every observation as a
diagnostic, whatever its band, and is never capped:

| band | label | primary? |
|---|---|---|
| `r < 0` | `INVALID_NEGATIVE` | **no** — extraction error unless an explicit short or speculative position is demonstrable |
| `0 ≤ r ≤ 1` | `PRIMARY_ELIGIBLE` | **yes** |
| `1 < r ≤ 1.25` | `FLAGGED_HORIZON_MISMATCH` | **no**, retained and flagged — admissible only if a numeric forward-production denominator independently supports it, in which case the observation is rebuilt on that denominator |
| `r > 1.25` | `REVIEW_REQUIRED` | **no** — economic/extraction review, sampled manually |

**1.25 remains only a data-quality diagnostic.** It separates "probably a horizon
or unit problem" from "flagged", and establishes nothing about economic
net-short status — a trailing denominator cannot establish that at any value. It
was fixed before extraction and is not chosen on returns.

**Denominator bases must not be pooled silently.** `TTM_PRODUCTION` and
`FORWARD_GUIDANCE` observations carry an explicit basis tag; a forward/forward
ratio is horizon-matched and a forward/trailing ratio is not, so combining them
in one primary variable would need an explicit normalisation rule that does not
exist. Counts by basis are reported.

### The identity worth stating plainly

The two expressions are the same thing:

```
U = P * (1 - H/P) / ME   =   (P - H) / ME
```

**`U` is disclosed or estimated oil-production volume net of qualifying disclosed
hedge volume, scaled by market equity.** Barrels the firm expects to sell
unhedged, per dollar of equity. Written this way the ratio is revealed as
presentational: nothing depends on `H/P` as a quantity, only on the difference
`P − H`.

**And the approximation becomes obvious.** `P` is a *trailing* production
measurement wherever forward guidance is unavailable, while `H` is a *forward*
hedge volume. So `P − H` subtracts next year's hedged barrels from last year's
produced barrels. That mismatch — not the instrument simplification, not the
basis exclusion — **is the main approximation in the primary variable** whenever
`DenominatorBasis` is `TRAILING_PRODUCTION`, and it is the reason a ratio above
1 carries no economic interpretation (§3). Where `FORWARD_GUIDANCE` is
available, both terms are forward and the subtraction is horizon-matched.


---

## 3a. The cross-filing assembly rule — frozen before coverage was seen

```
raw_hedge_ratio[i,q] = H[i,q] / P[i,q]
U[i,q]               = P[i,q] * (1 - raw_hedge_ratio[i,q]) / ME[i,q]
```

| symbol | definition |
|---|---|
| `H` | the latest quantitatively usable forward oil-hedge volume disclosed before the formation cutoff, **re-windowed onto the formation's own next-12-month window** |
| `P` | the latest quantitatively usable oil-production measurement disclosed before the same cutoff |
| `ME` | point-in-time market cap under the already frozen convention |

**The two components need not come from the same filing. That is deliberate, not
an error.** A 10-Q carries the fresher hedge book and frequently omits
production, so the denominator then comes from the most recent filing that
disclosed one.

### Denominator hierarchy

1. **numeric forward oil-production guidance** covering approximately the hedge
   horizon, where it exists;
2. otherwise the **latest disclosed trailing or annual oil production**.

**Never** inferred from revenue, reserves, a BOE total containing unsplit gas or
NGL, an analyst estimate, or a later filing. Each observation carries
`DenominatorBasis = FORWARD_GUIDANCE | TRAILING_PRODUCTION`; the two are
reported separately and **never pooled silently**. The basis indicator is a
**construction diagnostic** and may not be introduced later as an
outcome-selected regression control.

### Maximum staleness — 450 days, frozen

Measured from the **production period end** to the formation cutoff, *not* from
the filing's acceptance date: a late filing does not make an old production year
current.

```
formation_cutoff - production_period_end > 450 days  ->  STALE_PRODUCTION_DENOMINATOR
```

excluded from the primary exposure sample. 450 days allows one annual reporting
cycle plus filing and reporting lag, while stopping a distressed or irregular
filer from carrying a years-old production level into a current hedge
calculation. **Frozen before coverage was seen and not to be altered after.**
Coverage — never returns — may be reported at nearby ages for understanding the
data; the primary threshold stays at 450.

### The hedge numerator cannot be stale either

The numerator is the latest eligible disclosure before the cutoff, **but its
positions must still overlap the frozen 12-month exposure window at the
formation date**. Expired volumes are dropped rather than carried forward, which
is why the extractor persists individual positions and the assembler re-windows
them.

**"Last quarter disclosed hedges, current quarter silent" becomes neither zero
nor an automatic carry-forward.** If nothing overlaps, the state is
`HEDGE_EXPIRED_AT_FORMATION` — missing, not zero. Only an explicit statement of
no hedging yields `hedge_fraction = 0`.

### Provenance retained on every observation

`hedge_accession`, `hedge_acceptance_time`, `hedge_period_end`,
`production_accession`, `production_acceptance_time`, `production_period_end`,
`production_age_days`, `source_gap_days`, `denominator_basis`.

**`knowable_at(U)` is the later of the two component acceptance timestamps**,
and both must precede the formation cutoff — the assembler raises if either does
not. No later filing may update either component retroactively.

### The source gap is diagnostic, not exclusionary

`hedge_period_end − production_period_end` and the acceptance-time difference are
both **reported as distributions**. A gap beyond one quarter sets
`old_production_flag`, which is a label only: **it never excludes an
observation**. The 450-day production-age rule is the primary protection, and no
further cutoff will be invented after seeing the histogram.

---

## 4. Missing-data state machine — frozen

**Missing hedge disclosure is never zero hedging.** Every firm-period gets
exactly one state, and there is no residual bucket.

| state | meaning | `hedge_fraction = 0`? | enters primary? |
|---|---|---|---|
| `STALE_PRODUCTION_DENOMINATOR` | production period ended > 450 days before the cutoff | n/a | **no** |
| `HEDGE_EXPIRED_AT_FORMATION` | every disclosed position had expired by the cutoff | **no — not zero, not carried forward** | **no** |
| `QUANTIFIED_HEDGE` | a hedge table with volumes was parsed | no — computed | **yes** |
| `EXPLICITLY_UNHEDGED` | the filing states the firm holds no commodity derivatives | **yes — the only state that licenses it** | **yes** |
| `HEDGE_MENTIONED_UNQUANTIFIABLE` | hedging discussed, no extractable volume (incl. unsplit "liquids") | no | no |
| `NO_HEDGE_DISCLOSURE` | no hedging language found at all | **no** | no |
| `NOT_OIL_PRODUCER` | SIC 1311 but no oil production (royalty/land companies) | n/a | no |
| `FOREIGN_FILER` | 20-F / 40-F / 6-K regime, no 10-K or 10-Q | n/a | no |
| `EXTRACTION_FAILED` | fetch or parse error | n/a | no |

`NO_HEDGE_DISCLOSURE` is the trap and is deliberately separated from
`EXPLICITLY_UNHEDGED`: a small filer that simply never mentions hedging is *not*
evidence of an unhedged firm, and treating it as `hf = 0` would manufacture the
high-exposure tail the hypothesis is trying to measure.

**Missingness must be reported** — before any return — broken down by **year,
size tercile, 10-K versus 10-Q, and surviving versus later-delisted**, together
with same-filing versus cross-filing share, median and p90/p95 production age,
exclusions at the 450-day limit, and the forward-guidance versus
trailing-production split. The pilot
already shows disclosure availability selects large firms (10/11 vs 4/11), so
this table is a first-class result, not a footnote.

---

## 5. Falsifications — two, both isolating the hedge component

### 1. Stale hedge information — **hedge only**

```
U_stale[i,q] = own_production[i,q] * (1 - hedge_fraction[i, q-4]) / own_market_cap[i,q]
```

Production, market cap, ORF and industry-date stay **current**; only the hedge
fraction is replaced by the one disclosed roughly a year earlier. Revision 2
replaced the whole exposure vector with an older observation, which also staled
production and market cap and would have tested nothing more specific than "old
data is worse".

If the mechanism is timeliness, current must beat stale. If stale does as well,
we are measuring a persistent firm characteristic, not news, and the novelty
claim in §11 fails on its own terms.

### 2. Within-quarter shuffle — **hedge fraction only**

```
U_shuffle[i,q] = own_production[i,q] * (1 - PERMUTED hedge_fraction) / own_market_cap[i,q]
```

Each firm keeps its own production, market cap, ORF and industry-date; only
`hedge_fraction` is permuted across the eligible firms of that quarter. 200
repetitions give a null distribution for `b2`.

Revision 2 shuffled the whole of `U`, which destroyed the production-and-size
structure simultaneously — so a surviving coefficient could not be told apart
from anything else at all.

**Correct interpretation if the effect survives:** the predictive information is
**not specific to the firm's hedge assignment**. It may come from production
intensity, market-cap scaling, a residual size effect, industry composition, or
any other characteristic the shuffle preserves. `logME` controls for one of
those. **Survival does not prove that size specifically is the channel** — the
earlier wording said it did, and that was too strong.

**This is the key mechanism falsification for Stage 2**, and its two outcomes are
stated before either is computed:

- **actual hedge assignment predicts incrementally, shuffled does not** →
  supports **firm-specific hedge information**. The effect depends on *which*
  firm holds *which* hedge book, which is what the hypothesis claims.
- **both perform similarly** → the result is **likely attributable to preserved
  characteristics** — production intensity, market-cap scaling, industry
  composition, or another non-hedge component — **rather than the firm's actual
  hedge book**. The shuffle keeps all of those intact by construction.

Neither result has been calculated.


**The gas placebo stays dropped** (18/22 pilot documents show real oil-and-gas
exposure, so gas is not a placebo for this universe). **Two falsifications, and
no third will be added later.**

---

## 6. Coverage pilot — results (unchanged from revision 2)

23 firms selected mechanically (SIC 1311 point-in-time, size × era × survival,
seed 20260911, written to disk before any fetch); **22 documents scanned across
12 firms**; measured on HTML table elements, not flattened text.

| group | n | hedge vol+price | swap/option separable | production | oil/gas split |
|---|---|---|---|---|---|
| **all** | 22 | **14 (64 %)** | 9 (41 %) | **20 (91 %)** | 18 (82 %) |
| large | 11 | **10 (91 %)** | 8 (73 %) | 10 (91 %) | 10 (91 %) |
| small | 11 | **4 (36 %)** | **1 (9 %)** | 10 (91 %) | 8 (73 %) |
| survivor | 11 | 9 (82 %) | 6 | 10 | 9 |
| disappeared | 11 | 5 (45 %) | 3 | 10 | 9 |
| early / middle / late | 9/6/7 | 6 / 5 / **3** | 4 / 3 / 2 | 9 / 6 / 5 | 7 / 6 / 5 |
| 10-K / 10-Q | 18/4 | 10 / **4 (100 %)** | 6 / 3 | 16 / 4 | 15 / 3 |

**4 of 23 firms (17 %) file no 10-K or 10-Q at all** — 20-F/6-K foreign issuers
and one not-yet-filer. Production is better covered than hedging (91 % vs 64 %),
which is what makes the trailing-production denominator viable. 10-Qs are the
**better** source, and the timing rule already takes the latest filing of either
type.

**Planning estimate: 30–45 usable firms per quarter**, central ≈ 35–40, with real
downside risk in the late era (3/7).

---

## 7. Coverage gate — UNCHANGED

Confirmed identical to revision 2. Evaluated on the extracted construction
**before any return is computed**. All four must hold.

| gate | condition |
|---|---|
| **A — sample size** | ≥ **25** firms with both a `commodityBeta` and a usable `U` in ≥ **22 of 28** quarters |
| **B — hedging variation** | in those quarters, ≥ **12** firms with `0 < hedge_fraction < 1` |
| **C — no size degeneracy** | median-quarter \|Spearman(`U`, log market cap)\| < **0.8** |
| **D — no systematic extraction defect** | `EXTRACTION_SUSPECT` + `EXTRACTION_FAILED` below 10 % of firm-periods, and the 2 % re-extraction audit reproduces stored values exactly |

**The gate will not be weakened after seeing corpus coverage.** A failure ends
Stage 2 without a return calculation and without a revision 4 of this document.

---

## 8. Controls — frozen, exactly one

`log(market cap)`, and nothing else, because `U` has market cap in its
denominator by construction and no placebo can separate that confound. Robustness
specifications — gas share, book leverage, book-to-market, instrument-weighted
`U`, Fama-MacBeth — are reported once alongside and **may not redefine the
primary after returns are seen**.

---

## 9. Secondary portfolio — frozen transformation

```
resid[i,q] = FUND[i,q] - ( g0_q + g1_q * ORF[i,q] )      per-quarter OLS
sort on resid; terciles; all-stock breakpoints; value-weighted primary,
equal-weighted alongside; hold the following quarter; benchmark = the ORF-only
portfolio on the same universe; existing Corwin-Schultz + impact cost model.
```

Terciles and all-stock breakpoints because 30–45 names cannot support five
value-weighted buckets. **No new cost model.** The primary result is `b2`, not
this.

---

## 10. Bulk-extraction architecture

| component | specification |
|---|---|
| User-Agent | project name + an administrative contact from `MARKETLAB_CONTACT`. No address is used or inferred if it is unset |
| throttle | **4 requests/second**, single connection |
| backoff | exponential with jitter on 403/429/5xx (1,2,4,8,16 s); abort after 5 consecutive failures |
| cache | immutable, content-addressed at `data/vendor/edgar/<cik>/<accession>/<document>`; **a stored filing is never re-fetched** |
| manifest | JSON-lines: `accession`, `cik`, `form`, `filing_date`, `report_date`, **`acceptance_datetime`**, `primary_document`, `url`, `bytes`, **`sha256`**, `fetched_at` |
| idempotence | re-runs resume from the manifest; a checksum mismatch is an error, never a silent overwrite |
| extraction | HTML `<table>` parsing into `(period, instrument, volume, unit, price)`; LLM fallback only for tables the parser rejects, written to the same schema and flagged by source |
| provenance | every extracted value stores the accession and acceptance timestamp it came from — that is what makes §2 enforceable |
| audit | mechanically selected 2 % re-extraction must reproduce stored values exactly (gate D) |
| storage | ~4,500–6,000 documents, 5–10 GB raw, gitignored; derived < 50 MB |

---

## 11. Novelty — unchanged

**Not novel:** hedging reduces a producer's oil sensitivity — Jin & Jorion
(2006), *JF* 61(2). **Novel relative to Moore & Velikov:** their exposure is
*estimated* from twelve quarters of past announcement reactions; ours is
*disclosed* on a dated filing and readable the moment it is accepted. Whether the
disclosed measure adds to the estimated one for predicting the announcement
reaction appears untested.

**Honest counterweight:** §1a shows we can only detect an effect present in ~72 %
of 28 quarters; §6 shows a 30–45 firm universe with a 91 %/36 % size gradient in
data availability. A well-specified test with modest power on a narrow universe,
worth running because extraction is cheap and reusable and a clean null is
informative.

---

## 12. Tests

`tests/test_hedge_exposure.py` — **58 tests**, all passing, pinning every
definition above before extraction:

| area | pinned |
|---|---|
| state machine | only `EXPLICITLY_UNHEDGED` implies zero; exactly two usable states; all 7 states enumerated with no residual bucket |
| units | Bbl/MBbl/MMBbl conversions; rates require a day count; **MMBtu, Mcf, Bcf, BOE, MBOE, NGL all refused**; unknown units raise rather than guess |
| horizon | 12-month window from the period end; month-end clamping; full overlap; **273/365 pro-rating** of a calendar-2015 strip at a 2014-09-30 period end; beyond-12-month volume dropped, not carried forward; pre-period positions dropped |
| instruments | basis excluded by definition; collar legs counted once; distinct collars both counted; **no instrument weighting in the primary** |
| exposure | unit algebra of `U` and `FUND`; the four ratio bands; **a ratio above 1 is held out of the primary and makes no net-short claim**; the flagged band is admissible only with forward-production support; unusable disclosure states are never eligible; denominator bases distinct; zero production raises |
| falsifications | hedge-only shuffle is a permutation that leaves production and market cap with the firm; refuses to cross quarters; stale test moves only the hedge fraction and equals current when the book is unchanged |

Full suite: **377 tests passing.**

---

## Status

Design only. **No forward return was computed or examined.** No corpus
downloaded, no fundamental dataset extracted, nothing after 2014-12-31 read.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**
