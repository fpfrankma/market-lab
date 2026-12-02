# Phase 1B pre-registration — peer-specific earnings information propagation

**Written and committed before any Phase 1B forward return is computed.** Phase
1A is closed and untouched. Calibration is closed and untouched.

## Hypothesis

An earnings shock to announcing firm A creates an expected response in
economically related peer B. The magnitude of that expected response differs by
peer according to the historically observed A→B relationship. **Peers that
initially move less than their expected response subsequently exhibit
predictable returns as the information is incorporated.**

The object predicted is `expected peer response − observed initial peer
response`, not an industry-level signal. Phase 1A's signal was constant within
an industry-date and could not rank peers; 1B exists to produce peer-specific
variation within the same announcer, industry and date.

## Provenance of the estimator decisions

The full text of Easton, Gao & Gao (2010) was not obtainable (SSRN, Oxford,
ResearchGate, QuantPedia and the 2025 JAR spillover paper all returned only
abstracts). What is known from the abstract: portfolios are formed on later
announcers' returns *"implied by the abnormal returns of earlier announcers and
the historical pair-wise covariance of the abnormal earnings announcement date
returns of earlier and later announcers."*

Every numeric choice below — window, lookback, minimum observations, caps — is
therefore **mine, made now, on stated grounds**. None is claimed to reproduce the
paper. A version that matches the paper's actual parameters, if they are later
obtained, is a separate preregistered variant.

---

## 1. `shock_A` — exact definition

For announcer A with an Item 2.02 event on session index `j` (date D):

```
R_A(j)   = adjclose_A[j+1] / adjclose_A[j−1] − 1          # sessions D and D+1, total return
M(j)     = (1 + m[j]) · (1 + m[j+1]) − 1                  # equal-weighted market, same sessions
shock_A(j) = clip( R_A(j) − M(j),  −0.30, +0.30 )
```

`m[t]` is the equal-weighted mean of single-session total returns across every
security in the loaded panel on session t. The ±30% cap is a fixed constant
applied identically wherever a two-session abnormal return is used (estimation
and current); it bounds the leverage of data errors and extreme corporate events
in a slope estimate and is **not** a data-derived percentile.

Two sessions because the event date carries no time of day: a
premarket release lands in D, an after-close release in D+1.

### Announcer event de-duplication

An announcer event at `j` is **excluded** if A has another Item 2.02 event in the
32 sessions before `j`. Measured in the development window, 9.20% of consecutive
Item 2.02 pairs fall inside 32 days — plausibly amendments and updates rather
than new quarters. An amendment carries ~zero news, so its "shock" is noise; this
rule mirrors the peer-side not-yet-announced rule in the other direction. Applied
identically to historical events used in estimation.

## 2. `loading_AB` — exact definition

The OLS slope of B's contemporaneous reaction on A's shock, across A's prior
announcement events:

```
P(A, j) = the most recent 20 announcer events e' of A with session index j' ≤ j − 3,
          after de-duplication, for which both shock_A(j') and react_B(j') are finite

react_B(j') = clip( (adjclose_B[j'+1] / adjclose_B[j'−1] − 1) − M(j'),  −0.30, +0.30 )

loading_AB(j) = Cov( react_B(j'), shock_A(j') ) / Var( shock_A(j') )    over e' ∈ P(A, j)
              = the slope of an OLS regression with intercept

loading_AB(j) := clip( loading_AB(j), −2.0, +2.0 )
```

| choice | value | reason |
|---|---|---|
| estimator | OLS slope (= cov/var) | expected_B = loading × shock is then in return units with the reading "B's expected move per unit of A's abnormal move" |
| lookback | most recent **20** prior events (~5 years quarterly) | long enough to estimate a slope on noisy two-session returns, short enough that the relationship is current |
| minimum paired events | **8** (~2 years) | below this an OLS slope on two-session returns is indistinguishable from noise |
| weighting | equal | no evidence-based reason to prefer a decay; introducing one is a free parameter |
| missing data | pair dropped if either side is non-finite; N counts surviving pairs | no imputation |
| winsorisation | inputs at ±30%; loading at ±2.0 | a peer that on average moves more than twice the announcer's abnormal move is estimation noise, not economics |
| negative loadings | **allowed** | competitors: A's good news can be B's bad news |
| minimum strength | **none** beyond N ≥ 8 | a strength filter would make eligibility depend on the signal-relevant quantity |
| degenerate variance | pair dropped if Var(shock_A) < 1e−8 over P | undefined slope |

**Causality.** `j' ≤ j − 3` means every past reaction window `[j'−1, j'+1]`
closes at least one full session before D. No price at or after session `j−1`
enters any loading. This is asserted in code, not assumed.

**Warm-up.** Item 2.02 begins 2004-08-23, so no pair reaches N ≥ 8 until roughly
2006–2007. Signals per year are reported; the effective development sample
starts when they appear.

## 3. `observed_B` and `underreaction_AB` — exact definition

```
observed_B(j) = clip( (adjclose_B[j+1] / adjclose_B[j−1] − 1) − M(j),  −0.30, +0.30 )

expected_AB(j)      = loading_AB(j) · shock_A(j)
underreaction_AB(j) = expected_AB(j) − observed_B(j)
```

Positive: B moved less positively / more negatively than the A→B relationship
implies — lagged good news, or overshot bad news. Either way the prediction is
that B rises from here. Negative: B moved more than expected.

### Aggregation when B has several announcers on date D

```
signal_B(j) = mean over announcers A with a valid loading_AB(j) of expected_AB(j)  −  observed_B(j)
```

Equal-weighted mean of the expected responses, then subtract B's single observed
reaction once. Summing instead of averaging would double-count when the loadings
were themselves estimated on days with co-announcers. **Decided now.**

### Structural requirement

If for any announcer-event with ≥ 2 eligible peers the peer signals are all
identical, the specification is broken. Criterion in §12.

## 4. Peer eligibility

B is an eligible peer of announcer A on session `j` when all of:

1. same Fama-French 48 industry as A — SIC is today's value, not
   point-in-time (documented limitation carried from 1A)
2. B ≠ A
3. B has no Item 2.02 event on session `j` or `j+1` — so `observed_B` is a reaction
   to A, not to B's own release
4. B has no Item 2.02 event in the 32 sessions before `j` — the not-yet-announced
   condition the mechanism requires
5. `loading_AB(j)` exists (N ≥ 8)
6. **baseline tradability as of `j`** (the same set used for the benchmark):
   - category ∈ {Domestic / Canadian Common Stock, incl. primary and secondary classes}
   - exchange ∈ {NYSE, NASDAQ, NYSEMKT}
   - ≥ 30 finite sessions in the trailing 60
   - trailing-60 median dollar volume ≥ $1,000,000
   - trailing-60 median traded price ≥ $5
7. finite adjusted prices at `j−1`, `j+1` and finite adjusted **open** at `j+2`
8. finite adjusted open at the scheduled exit session

The peer set is deterministic and historical. No LLM-derived peers. TNIC is not
used in the primary specification; if introduced later, the vintage must be the
one knowable at the event date.

## 5. Matched benchmark

Phase 1A compared a screened tradable subset against an unscreened industry
average. That is not repeated.

For peer B on session `j` with scheduled exit `x`, the benchmark set is every
security S in B's FF48 industry with:

- the **identical** baseline-tradability screen as §4 item 6, evaluated at `j`
- finite adjusted open at `j+2` and at `x`
- S ≠ B
- S not an Item 2.02 announcer on `j` or `j+1`

**Not required:** a loading, a not-yet-announced status, or any quantity that
enters the signal. Benchmark eligibility is independent of the signal value.

```
bench_B(j, x) = equal-weighted mean over S of ( adjopen_S[x] / adjopen_S[j+2] − 1 )
excess_B      = ( adjopen_B[x] / adjopen_B[j+2] − 1 ) − bench_B(j, x)
```

Minimum 3 benchmark members, else the trade is dropped.

**Regression test required before any return is computed:** changing the
liquidity screen must change the traded universe and the benchmark universe
consistently — a security that leaves one must leave the other.

## 6. Timing, entry, exit

```
reaction window   sessions j and j+1          (close j−1 → close j+1)
entry             adjusted OPEN of session j+2
exit              adjusted OPEN of session x, where
                    x = (B's next own Item 2.02 session) + 2, capped at (j+2) + 60
```

The announcer shock and B's observed reaction are both fully determined by the
close of `j+1`, before the entry print. No `j+2` close information, no future
event, and no relationship estimated from data at or after `j−1` enters the
signal.

`adjopen[t] = open[t] · adjclose[t] / close[t]` — scaling the open by the same
session's total-return factor puts open and close on one basis.

**Truncation.** If B's price series ends before `x`, the trade exits at B's last
finite adjusted close and is flagged `truncated`. The primary uses the last
close; the count is reported; a Shumway-adjusted variant is a diagnostic. For a
long position this biases returns **upward** — stated so the direction is known.

Phase 1A, on review, entered at the `j+2` **close** despite its text saying
open. 1B uses the open, as written here.

## 7. Lookback and minimum observations

Covered in §2: most recent 20 prior de-duplicated events of A with `j' ≤ j − 3`;
minimum 8 surviving pairs. Baseline screens use a trailing 60-session window with
≥ 30 finite observations.

## 8. Primary portfolio and ranking rule

On each entry session `j+2`, pool every eligible (B, j) across all industries.
Rank by `signal_B(j)`. **Long the top quintile** — signal ≥ the 80th percentile of
that session's cross-section — equal-weighted, requiring ≥ 5 candidates that
session. One open position per security; a new signal for a security already
held is ignored.

**Long-only, decided now.** The tradable account is long-only, so long-only is
the economically relevant test. Q5 − Q1 is reported as a diagnostic and is not
promoted to the primary regardless of how it looks.

## 9. Primary holding period

Event-bounded: from the open of `j+2` to the open of `x` (§6). The mechanism is
incorporation of A's information into B's price before B's own announcement
resolves it, so B's own announcement is the natural terminus. Cap 60 sessions.

Diagnostics only, never promotable: fixed horizons +1, +5, +20, +60 sessions.

## 10. Cost model and inference

**Costs — unchanged from Phase 1A**, so nothing benefits from revising cost
assumptions after seeing 1A: Corwin-Schultz spread from daily high/low over the
trailing 60 sessions (median, ≥ 10 observations, else 2% fallback), 5 bp per side
additional slippage, square-root impact at $100 notional, SEC §31 and FINRA TAF on
sells, participation > 5% of trailing median dollar volume unexecutable. Gross
and net reported separately. The known upward bias of Corwin-Schultz is a
separately preregistered sensitivity, not an informal discount.

**Inference — date-level, not per-trade.**

```
strategy_return[d] = equal-weighted mean of excess_net over trades entered on d
primary statistic  = mean of strategy_return, with Newey-West t across d,
                     lag = max holding sessions among selected trades
```

Reported: candidate count, selected trade count, independent entry dates,
distinct securities, gross excess, modelled cost, net excess, date-level HAC t,
and the naive per-trade t **labelled diagnostic only** with its inflation ratio.
Block bootstrap by date (block = HAC lag, 2,000 draws) and clustering by security
are reported and cannot alter the verdict.

## 11. Development / validation / holdout

| | dates | rule |
|---|---|---|
| Development | 2004-08-23 → 2014-12-31 | all implementation and model decisions |
| Validation | 2015-01-01 → 2019-12-31 | **untouched**; run once after freeze, on your review |
| Holdout | 2020-01-01 → 2024-12-31 | **untouched** |

The daily panel is bounded by the run's end date, so development code cannot
read validation or holdout prices; the runner refuses any end ≥ 2015-01-01. Only
static master-table metadata (category, exchange, SIC, ticker spans) is read
without a date bound. Loadings use prior history only.

## 12. PASS / FAIL / INVESTIGATE — locked

Evaluated in this order; the first that applies is the verdict.

**STRUCTURAL FAIL → INVALID** (the test could not have worked)
- fewer than **95%** of announcer-events with ≥ 2 eligible peers produce more
  than one distinct `signal_B` value; or
- the code-level causality assertion (`max past event session ≤ j − 3`) fails
  anywhere; or
- the sign-inversion placebo (§13 P1) produces a **positive** date-level t > 2.

**PREDICTIVE FAIL**
- pooled Spearman ρ(signal, forward gross excess) ≤ 0; or
- Q5 − Q1 mean gross excess ≤ 0.

**ECONOMIC FAIL** — gross predictability exists, execution removes it
- Q5 gross excess > 0 with HAC t > 3, and Q5 net excess ≤ 0.

**STATISTICAL FAIL**
- Q5 net excess > 0 and HAC t ≤ **3.0**.

**PASS** — all of
- Q5 net excess > 0 and HAC t > 3.0
- Spearman ρ > 0 and Q5 − Q1 gross excess > 0
- all three placebos underperform: each placebo's date-level t < 2, or of
  opposite sign to the primary

**INVESTIGATE** — PASS conditions met but any of
- a placebo clears t > 2 in the same direction
- block-bootstrap 2.5th percentile ≤ 0
- more than 10% of selected trades are truncated
- distinct securities < 500, or independent entry dates < 500

INVESTIGATE is not a softer pass. It means: try to kill the result on
development data using only the diagnostics listed here, before anything else.

t > 3.0 is the Harvey–Liu–Zhu hurdle for a novel claim. Nothing in the
literature review argued for lowering it.

## 13. Placebo / falsification tests — exactly three

| | construction | expected under the hypothesis |
|---|---|---|
| **P1 sign inversion** | rank by `−signal_B`; long top quintile | negative or insignificant |
| **P2 shuffled announcers within date** | on each session, permute `shock_A` across that session's announcers (all industries), keep true loadings; recompute signals and rerun the primary | ≈ 0 — the A→B pairing is broken while date-level conditions are preserved |
| **P3 unrelated-industry peers** | for each announcer, draw a peer set of the same size from one randomly chosen *other* FF48 industry; estimate loadings and signals identically; rerun the primary | ≈ 0 — no economic link, so loadings are noise |

Random seed 0 for P2 and P3. These are null checks, not alternative
specifications; there are no others.

## Research discipline

Phase 1B is the first genuinely novel profitability claim in this project. The
first positive result is assumed to be caused by lookahead, duplicated events,
benchmark contamination, universe mismatch, adjustment-factor errors, correlated
observations, accidental future relationship information, cost mistakes, or a
bad join — until each has been excluded using the diagnostics above. Four bugs in
this project have already produced encouraging numbers first.

If the primary passes on development, the next step is to try to kill it on
development. If it fails cleanly, the failure is reported and thresholds are not
iterated.

Validation is not run until the development result has been reviewed.
