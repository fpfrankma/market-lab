# Phase 1B development — STATISTICAL FAIL, family CLOSED

Frozen spec `7bf2873`, code `75bd627`, window 2004-08-23 → 2014-12-31. Nothing
changed after seeing these numbers. Validation and holdout never opened.

## Frozen verdict

| | |
|---|---|
| candidates | 1,266,478 |
| selected (top quintile) | 254,134 |
| independent entry dates | 2,085 |
| distinct securities | 4,466 |
| **gross excess** | **−31.8 bp**, t = −2.00 |
| modelled cost | 121.8 bp |
| **net excess** | **−152.0 bp**, t = **−9.72** |
| naive per-trade t *(diagnostic)* | −46.62, **4.8× overstated** |

**VERDICT: STATISTICAL FAIL** — net excess ≤ 0.

## Observation, separated from explanation

### What the structural test shows — the 1A defect is fixed

Of **104,808** announcer-events with ≥2 eligible peers, **100.00%** produced more
than one distinct signal. Signal sd 358.5 bp, p1–p99 spanning −1046 to +1011 bp.
Two peers of one announcer now receive genuinely different predictions. That was
the point of 1B and it worked.

### What the placebos show — and this is the finding

| | net excess | t |
|---|---|---|
| **primary** | **−152.0 bp** | **−9.72** |
| P1 sign inversion | −179.7 bp | −14.94 |
| P2 shuffled announcers | −153.5 bp | −10.28 |
| P3 unrelated industries | −153.4 bp | −10.18 |

**P2 destroys the A→B pairing and returns −153.5 against the primary's −152.0.
P3 draws peers from unrelated industries and returns −153.4.** The three are
indistinguishable from each other and from the real signal.

**Observation:** whatever produces −152 bp is common to all four runs and is
therefore not the A→B relationship. The signal carries no incremental
information — that is established, not inferred.

Note also that the placebo condition in the frozen ladder would have caught a
false positive: all three are the *same* sign as the primary and hugely
significant, so even a positive net result would have failed the placebo gate.

### What is consistent but NOT established

The quintile profile remains U-shaped — Q1 −58.7, Q2 −5.4, Q3 +5.0, Q4 +2.8,
Q5 −44.3 bp gross excess. Extremes worst, middle near zero. All four runs select
on extreme |signal|.

This is **consistent with** extreme-value selection on a noisy estimated residual
picking high-volatility observations at both tails. **It is not demonstrated.** No
control in this run tests it, and asserting it would repeat the short-term-reversal
error made earlier in this project.

### A weakness in my own verdict ladder, recorded

The ladder passed the PREDICTIVE gate — Spearman +0.0073 > 0 and Q5−Q1 +14.4 bp
> 0 — because I wrote those conditions as **sign tests with no magnitude floor**.
A Spearman of 0.007 and a 14 bp spread against a 122 bp cost are economically
zero. The gate was satisfied by noise of the right sign.

Recorded as a design lesson for the next pre-registration: ranking gates need a
magnitude threshold, not just a sign. **Not retrofitted to 1B.**

## Why it failed

The honest answer is not "costs killed it." Gross excess is −31.8 bp at t = −2.00,
so there was nothing for costs to kill. And it is not "the effect is absent from
the market" — the placebos show this instrument had no ability to detect one either
way.

`expected_AB − observed_B`, as specified, did not order peers by subsequent return.
The construction produced genuine peer-specific variation and that variation was
uninformative about forward returns.

## Status

**Phase 1B is CLOSED as a failure. Not rescued, not modified.** Per the frozen
ladder it earned no validation attempt. Validation (2015–2019) and holdout
(2020–2024) remain untouched and unspent.
