# `CALIBRATION / MOORE_VELIKOV_ORF / PRE2015` — result

Run 2026-09-10, `--end 2014-12-31`. Pre-registration:
`docs/OIL_ORF_CALIBRATION_PREREGISTRATION.md` (revision 2).
Raw output: `data/derived/orf_calibration.json`. Runtime **105 s**.

Nothing dated 2015-01-01 or later was read. `assert_bounded` fired and logged at
every stage: daily sessions `max=20141231`, oil levels `max=201412`, quarter
months `max=201412`, monthly panel `max=201412`.

---

## Verdicts

| | |
|---|---|
| **A. CONSTRUCTION CALIBRATION** | **FAIL** — on criterion A.6 alone |
| **B. PERFORMANCE REPLICATION** | **INCONCLUSIVE** |

**A.6 is the economic sanity check**, and it is the one criterion designed to
confirm that the estimator measures oil exposure rather than something else. It
did not behave as pre-registered. Everything else passed. Details in §4.

**B is INCONCLUSIVE despite the right sign and clean monotonicity**, because
`t = 1.95` on 28 non-overlapping quarters is not significance, and the
pre-registration forbids reporting an insignificant positive result as a
replication pass.

---

## 1. Sample

| | |
|---|---|
| first / last signal formation | **2007-12 / 2014-12** (29 formations) |
| first / last formation with a complete holding return | **2007-12 / 2014-09** (**28**) |
| independent quarterly observations | **28**, non-overlapping |
| firms per formation (min / median / max) | 2,344 / **2,522** / 2,665 |
| securities with a wCAR3 per quarter | 3,217 / 3,542 / 3,962 |
| `min_quarters = 12` survival rate (beta ÷ wCAR3) | **69.5 %** |
| universe | 17,433 domestic/Canadian common on NYSE / NASDAQ / NYSEMKT |
| daily panel | 2003-06-02 → 2014-12-31, 2,918 sessions |

**The first formation is 2007-12, not 2007-09.** The published indexing is
`y = wCAR3(i-33:3:i)` and `x = oil(i-36:3:i-3)`, so `x` reaches back **thirteen**
quarters from the formation, not twelve. With the first fully covered
announcement quarter at 2004-12 that puts the first formation at 2007-12. The
estimate of ~30 formations in the pre-registration was off by one in the
optimistic direction; the realised count is 29 signals and 28 return
observations.

---

## 2. Primary result — `predictedCAR` on oil **changes**, NYSE breakpoints, value weighted

Quarterly formation, held the following calendar quarter.

| quintile | 1 (low) | 2 | 3 | 4 | 5 (high) |
|---|---|---|---|---|---|
| mean quarterly return | **1.237 %** | **1.978 %** | **2.271 %** | **2.749 %** | **3.834 %** |

**Monotone across all five quintiles, in the predicted direction, with no
inversion anywhere.**

| | |
|---|---|
| long–short mean | **+2.597 % per quarter** |
| long–short sd | 7.067 % |
| t (28 obs) | **1.945** |
| annualised gross Sharpe | **0.735** |
| positive quarters | 17 of 28 |

### Pre-registered robustness: all-stock breakpoints

| quintile | 1 | 2 | 3 | 4 | 5 | long–short | t | Sharpe |
|---|---|---|---|---|---|---|---|---|
| NYSE breakpoints | 1.237 | 1.978 | 2.271 | 2.749 | 3.834 | +2.597 % | 1.945 | 0.735 |
| all-stock breakpoints | 1.252 | 1.867 | 2.278 | 2.616 | 3.999 | +2.747 % | 1.958 | 0.740 |

The two agree closely, which is the expected result given that current exchange
labels are the only ones available (§5).

### Deciles, and the oil-**returns** variant

| specification | long–short | t | Sharpe | ordering |
|---|---|---|---|---|
| decile, NYSE bp, changes | +3.339 % | 1.968 | 0.744 | rising, with local reversals at deciles 4 and 8 |
| decile, all bp, changes | +2.636 % | 1.370 | 0.518 | **bottom decile 2.202 % sits above deciles 2–6** |
| quintile, NYSE bp, returns | +2.343 % | 1.686 | 0.637 | monotone |
| quintile, all bp, returns | +2.314 % | 1.556 | 0.588 | monotone |
| decile, NYSE bp, returns | +3.031 % | 1.703 | 0.644 | rising with reversals |
| decile, all bp, returns | +2.583 % | 1.372 | 0.519 | bottom decile out of order |

Deciles are noisier than quintiles on 28 observations, as expected. The
all-breakpoint decile sort is the one specification where the bottom bucket is
clearly out of order.

### On the published 0.50 Sharpe

**Not used as a threshold, and the comparison is not made.** Our 0.735 comes from
28 quarters spanning 2008 and the 2014 oil collapse — the regime the paper itself
says the effect is strongest in — on a different universe, with a different
market proxy vintage, different announcement dates and approximated industry
assignment. A higher number here is not evidence of a stronger effect and is not
treated as one.

### Net of costs — withheld

Our cost model is Corwin-Schultz plus a square-root impact term; the paper uses
the Novy-Marx/Velikov methodology. These are **not reasonably comparable**, so no
net figure is reported, per the pre-registration.

What can be said without a cost model: the beta rank correlation with its own lag
has a **median of 0.964** (§3), so consecutive sorts overlap heavily and turnover
is low. That is an inference from a reported diagnostic, not a measurement.

---

## 3. `commodityBeta` diagnostics

Units are CAR3 per dollar of quarterly oil change, so a beta of 0.0003 means a
$10 oil move shifts the predicted 3-day announcement-window reaction by ~0.3 pp.

| | min | median | max |
|---|---|---|---|
| firms per formation | 2,344 | 2,522 | 2,665 |
| share of betas positive | **41.0 %** | 56.9 % | **59.7 %** |
| rank correlation with prior quarter's beta | **0.32** | **0.964** | 0.999 |
| share changing sign quarter to quarter | 0.8 % | **7.4 %** | 37.9 % |
| `predictedCAR` cross-sectional sd | 0.00002 | 0.00569 | **0.05798** |

**Persistence is very high and that is mechanical, not reassuring** — consecutive
12-quarter windows share 11 of 12 observations. The interesting entries are the
breaks: rank correlation falls to 0.53 / 0.52 in 2008-09 and 2008-12, and to 0.32
in 2012-03, with sign flips at 30 % and 38 %. The estimator is unstable exactly
where oil regimes change.

**`predictedCAR` dispersion is driven by the oil change, as the formula requires.**
The smallest dispersion (0.00002) is 2010-09, when the quarterly oil change was
−$0.04; the largest (0.058) is 2008-12, when it was −$62.88.

**The sign flips with the oil change, exactly.** When the quarterly change is
positive the share of positive `predictedCAR` equals the share of positive beta
(2007-12: oil +11.80, both 41.0 %); when it is negative the shares are
complements (2008-09: oil −30.03, beta 52.6 % positive, `predictedCAR` 47.4 %).

---

## 4. The economic sanity check — A.6, FAILED

Pre-registered: *"FF49 Oil, Mines and Coal carry systematically larger |beta|
than Banks and Software."*

Median |beta| pooled across formations:

| | median &#124;beta&#124; | n |
|---|---|---|
| Mines | 0.00037 | 321 |
| Coal | 0.00036 | 216 |
| **Oil** | **0.00034** | 2,283 |
| Softw | 0.00032 | 3,705 |
| Banks | 0.00029 | 9,634 |

**The ordering holds — all three oil-sensitive industries exceed both
insensitive ones — but not "systematically".** Oil exceeds Software by 6 %, and
**Oil ranks 19th of 49 industries.** Ahead of it: Gold (0.00074), Txtls, Ships,
FabPr, PerSv, Books, Agric, Toys, Cnstr, Hardw, Chems. An estimator cleanly
measuring oil exposure should not rank Oil behind Toys and Books.

Called **FAIL** on the operative word. The ordering alone is too weak to carry
the claim the criterion exists to test.

### Two facts that bear on why, reported without further diagnosis

**The ranking is partly a size artefact.** Spearman correlation between median
|beta| and the number of observations per industry is **−0.347** (Pearson against
log n, −0.398). The top of the list is small industries — Gold 67, Agric 70,
Ships 187, FabPr 190 — and the bottom is the largest: Banks 9,634, Util 2,422,
Insur 2,900. Fewer peers in the `1/d²` average means a noisier `wCAR3` and a
larger fitted |beta|. **Partly, not wholly:** −0.35 leaves most of the dispersion
unexplained.

**The extreme portfolios are not oil firms.** `predictedCAR = beta × oil_change`
and the oil change is common to every firm, so the cross-sectional sort is a sort
on beta alone. Industry shares of the extreme quintiles:

| | Banks | Drugs | Chips | BusSv | Softw | Rtail | Fin | Oil |
|---|---|---|---|---|---|---|---|---|
| top quintile | 13.5 % | 6.4 % | 6.2 % | 5.7 % | 5.6 % | 4.3 % | 5.0 % | **4.1 %** |
| bottom quintile | 12.1 % | 6.6 % | 6.3 % | 6.1 % | 5.8 % | 5.2 % | 4.7 % | **4.2 %** |

Nearly identical top and bottom, and Oil at ~4 % of each. **The strategy that
produced §2's monotone quintiles is not selecting oil-exposed firms in any
visible way.** Per the stopping rule, that observation is recorded and not
pursued here.

---

## 5. Data-quality diagnostics

| | |
|---|---|
| Item 2.02 events in range | 182,422 |
| used | 159,317 |
| on a date outside the Fama-French/CRSP calendar | 381 (**0.21 %**) |
| ticker unresolvable to a permanent security id | 2,091 (**1.1 %**) |
| later-in-quarter duplicates dropped | 20,088 (**11.0 %**) |
| announcements on or before the quarter end (weight undefined) | **0** |
| SIC chain breaks / tail mismatches | *vendor-specific; omitted* |
| securities changing FF49 inside the window | **496** |
| price rows on a date outside the calendar | **0** |

The 11 % duplicate rate was not anticipated in the pre-registration and is
reported as a new figure: firms file more than one Item 2.02 8-K in a quarter
often enough to matter. It is the one specification detail in this run that the
pre-registration did not pin.

> **Correction, added 2026-09-10 after the construction postmortem.** This
> section originally said the *first* event per firm-quarter was kept. It was
> not. The runner dedupes while streaming and the event file is in descending
> date order, so the event actually kept is the **latest** in the quarter. The
> run itself is unchanged and the verdicts stand; the description was wrong.
> `docs/results/orf_construction_postmortem.md` §4a measures what the choice is
> worth: 23.9 % of betas change sign under the earliest-event alternative.

---

## 6. Event-date spot check

A check of the licensed event dates against EDGAR. Vendor-specific; omitted from
this edition.

---

## 7. What the two verdicts mean together

A construction FAIL on the sanity check and an INCONCLUSIVE performance verdict
is **not** "the strategy does not work" and **not** "we reproduced the paper."

What was established: the apparatus computes the published formulas, on the
published market series, with the published timing, and every boundary held.
What was not established: that the `commodityBeta` our pipeline produces is
recognisably a measure of oil exposure.

Until A.6 is resolved, the §2 returns cannot be attributed to the published
mechanism. They are a real, monotone, right-signed pattern in our data of
unestablished origin.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.** Unchanged.
