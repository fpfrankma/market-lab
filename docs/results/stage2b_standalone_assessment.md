# `FUNDAMENTAL_OIL / STANDALONE_EXPOSURE` — pre-return assessment

Run 2026-09-11. **No return of any kind was computed or examined.** Construction
and coverage only. Reuses the immutable Stage 2 corpus read-only and writes a
separately versioned derived dataset (`stage2b_standalone_coverage.json`); the
Stage 2 dataset is unmodified.

---

# Headline

**I cannot recommend this successor, and I have to withdraw the causal finding I
was asked to record.**

Dropping the `commodityBeta` requirement does open up the sample — 470 → **944
firm-quarters**, 12–21 → **21–40 firms per quarter**. On sample size alone the
successor would clear a threshold Stage 2 could not.

**But the exposure numbers underneath are not credible**, and checking them is
what this assessment turned up.

---

## 1. The finding that stops it

`U = (P − H)/ME` correlates with pure production intensity `P/ME` at

| | |
|---|---|
| **median Pearson across quarters** | **0.99999** |
| minimum Pearson in any quarter | 0.98005 |
| median Spearman | 0.99733 |

`U` and `P/ME` differ *only* through `H`. A correlation of 0.99999 means the
hedge adjustment moves essentially nothing — so the successor's central question,
whether hedge information adds to production intensity, would be unanswerable by
construction.

**The reason is not economic. It is an extraction defect.**

| | |
|---|---|
| median `raw_hedge_ratio` among firms recorded as hedging | **0.00196 — 0.2 % of production** |
| p90 of the ratio across all eligible observations | 0.112 |
| deciles 1–4 of the ratio | 0.0000 |

Upstream producers routinely hedge **20–70 %** of production. A distribution
centred at 0.2 % is not a measurement of hedging.

## 2. Where it breaks — both sides

**The denominator is inflated.** `_production` takes the largest plausible
barrel figure from any table containing "production" and a row mentioning oil,
which also matches **reserves tables, revenue tables and multi-year cumulative
columns**.

| | |
|---|---|
| observations with annual oil production **> 100 MMBbl** — larger than any US independent | **331 of 944 (35.1 %)** |
| > 50 MMBbl | 398 (42.2 %) |
| **> 3.7 bn Bbl — Saudi Arabia's entire annual output** | **7** |

Worked examples:

| firm | quarter | extracted "annual oil production" | actual, approximately |
|---|---|---|---|
| Chesapeake | 2012-12 | **4,688,000,000 Bbl** | ~10 MMBbl — off by ~470× |
| Denbury | 2011-03 | **4,196,162,000 Bbl** | ~24 MMBbl — off by ~175× |

**The numerator is under-extracted too, and that is the part I might have
missed.** Restricting to observations whose production *is* plausible
(< 100 MMBbl), the median hedge ratio is still **0.00083**. So the problem is not
only a bad denominator: the hedge parser is capturing a small fraction of
disclosed volume as well. Both sides are broken, independently.

The handful of observations that look right — SM Energy 0.885, PDC 0.842,
Vanguard 0.965 — show the parsers *can* work; they just don't reliably.

## 3. What this does, and does not, change about Stage 2

**The Stage 2 `STOP` stands, and is more robust than reported.** Gate A failed on
a *count* — max 21 eligible firms per quarter against a threshold of 25. Fixing
the denominator makes `P` smaller, which pushes more ratios above 1 and *out* of
`PRIMARY_ELIGIBLE`. A correct parser would make gate A fail harder, never pass.

**But the causal explanation in `stage2_coverage_report.md` §11 must be
withdrawn.** That section said:

> 86 % clear the disclosure side but only 48 % carry a `commodityBeta` … the
> disclosure extraction is not the bottleneck, the baseline is.

**The 86 % is an artifact.** Observations landed inside `0 ≤ r ≤ 1` largely
because an inflated `P` and an under-extracted `H` drove `r` toward zero. A band
check confirms a ratio is in range; it does not confirm the ratio is a
measurement of anything. **The disclosure side did not clear. It failed silently
inside a passing range check.**

The honest statement of what Stage 2 established is narrower:

> Gate A failed on eligible firm count, and it would have failed by more with a
> correct extractor. Whether the `commodityBeta` requirement or the disclosure
> extraction is the tighter constraint **is not established**, because the
> disclosure side was never measured accurately.

## 4. Gate D was too weak — the design lesson

Gate D asked for "no unresolved systematic extraction defect" and I operationalised
it as **parse failures plus out-of-range ratios: 3.1 %, PASS.**

It never asked whether the extracted quantities were **economically plausible**.
A parser that returns 4.7 billion barrels of annual oil production produces no
parse failure and a perfectly in-range hedge ratio of 0.0000. **Both frozen
checks passed on numbers that are obviously wrong to anyone who knows the
industry.**

Any future measurement gate in this project needs a magnitude sanity condition —
for example, that extracted annual oil production sits inside a defensible
envelope for a listed independent, and that the hedge-ratio distribution is not
concentrated within a rounding error of zero.

---

## 5. The five requested answers

**1. Does standalone fundamental exposure have adequate pre-return coverage?**
**On count, yes; on measurement, no.** 944 firm-quarters, 80 firms, 29 quarters,
median 32 firms per quarter, 27 of 29 quarters at ≥25 and all 29 at ≥12 with
`0 < r < 1`. Every count-based condition is met. The values are not trustworthy,
so the coverage is not adequate.

**2. Proposed primary model.** Had the measurement held, the right specification
is the decomposed one, not a composite:

```
CAR3[i,q] = a_q + b1*(P/ME)[i,q] + b2*(H/ME)[i,q]*dOil[q] + g*logME[i,q] + e[i,q]
```

entering production intensity and the hedge adjustment **separately**, so `b2`
is identified from the hedge term alone rather than hidden inside `U`. Pooled
with quarter fixed effects, wild cluster bootstrap on ~28 quarters — the Stage 2
inference design carries over unchanged.

**3. How it isolates hedge information from production intensity.** Two ways,
and both are currently unusable. The decomposition above gives `b1` the
production channel explicitly, leaving `b2` to carry only hedge variation. The
hedge-only shuffle then tests the same thing non-parametrically. **Neither can
work at `corr(U, P/ME) = 0.99999`** — with `H` that small there is no hedge
variation for either to find, and `b2` would be estimated off noise.

**4. Expected power with the larger sample.** The cross-section roughly doubles
(16 → 32 firms per quarter), which improves each quarter's precision. **It
changes nothing about the binding constraint**: still 28 independent oil shocks,
still needing the coefficient right-signed in ~72 % of quarters to clear `t > 3`.
A doubled cross-section on an unchanged time series is a second-order gain.

**5. Is this worth a new preregistered development run?**

# `NOT YET`

Not because the hypothesis is bad — it is untouched, and the corpus that would
test it is already downloaded and checksummed. **Because running it now would
mean preregistering a study on numbers we have just demonstrated are wrong.**

The prerequisite is a **measurement project, not a research run**: repair the
production parser so it reads annual oil volume rather than reserves or
cumulative columns; repair the hedge parser so disclosed volumes are captured in
full; and validate both against a hand-checked sample with an explicit magnitude
envelope. Only if the repaired hedge-ratio distribution looks like real hedging —
a mass in the 20–70 % range rather than at 0.2 % — is there a variable worth
preregistering a test on.

**Both falsifications remain valid in principle** — stale hedge book and
hedge-only shuffle both isolate the hedge component and neither depends on the
`commodityBeta`. They are simply not testable until `H` is measured.

---

## Status

`FUNDAMENTAL_OIL / STANDALONE_EXPOSURE` — **assessed, not preregistered, not
run.** No forward return computed or examined.

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.**
