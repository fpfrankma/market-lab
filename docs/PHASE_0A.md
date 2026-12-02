# Phase 0a — apparatus validation

**Purpose: validation, not discovery.** Does our pipeline reproduce documented
empirical regularities? If not, nothing it says about a novel hypothesis is worth
reading.

Two independent tracks, kept separate because they test different things.

| | 0a-A | 0a-B |
|---|---|---|
| Target | Hou's mechanism | OpenSourceAP's `IndRetBig` |
| Source | Hou (2007) Table 2, weekly VAR | `Signals/pyCode/Predictors/IndRetBig.py` |
| Industries | **12**, SIC-derived | **Fama-French 48** |
| Frequency | weekly, Wed→Wed | monthly |
| Period | ~Jul 1963 – Dec 2001 | 1972 – 2001 |
| Oracle | none — qualitative predictions only | their published signals + portfolio returns |
| Verdict language | "modern partial Hou-style test" — never "replication" | "materially agrees / disagrees" |

Chen & Zimmermann's own SignalDoc confirms the split: *"Table 2 presents a VAR
with two states: return of big firms and return of small firms. Table 6 is easier
to compare to others."* Their standardised monthly implementation is **not** Hou's
weekly VAR, so merging the two tracks would let a pass on one paper over a failure
on the other.

---

## 0a-A — Hou-style mechanism reproduction

**We do not have Hou's full text** (SSRN, Oxford and the PDF route all returned
403), so this track tests sign and relative-magnitude predictions only.
`HouResult.verdict()` refuses the word "replication" and a test asserts that it
refuses.

### Specification

- **Universe** NYSE/AMEX/Nasdaq where the provider supports it, point-in-time,
  delisted names included.
- **Period** target ~Jul 1963 – Dec 2001. Reachable only with a research-grade
  provider.
- **Industries** 12, derived from four-digit SIC via Ken French's `Siccodes12`.
  Not FF49 — FF49 was the wrong choice for this mechanism and has been replaced.
- **Frequency** weekly, Wednesday close to Wednesday close. Midweek endpoints
  reduce the day-of-week and nonsynchronous-trading artefacts that could
  counterfeit the very cross-autocorrelation we are testing for. A Wednesday
  holiday falls back to the last trading day **on or before** it, never after.
- **Portfolios** equal-weighted, largest ~30% versus smallest ~30% by market
  capitalisation, ranked within each industry-period using only that period's data.
- **Regressions** pooled, HAC (Newey-West) errors, own-return lags included.

The own-lag control is not optional: small-cap portfolio returns autocorrelate
through nonsynchronous trading alone, and omitting it lets that mechanical effect
load onto the cross term and manufacture the finding.

### Predictions (not to be tuned toward)

1. lagged large-firm returns positively predict small-firm returns within industry
2. large→small is stronger than small→large
3. intra-industry lead-lag is stronger than inter-industry
4. the effect is stronger following negative information

H4 (small, less competitive, neglected industries) is deferred until the core
mechanism passes.

---

## 0a-B — OpenSourceAP quantitative reproduction

Their algorithm, **read from source rather than from a summary**:

1. load `permno`, month, `ret`, `mve_c`, `sicCRSP`
2. assign **Fama-French 48** industries from `sicCRSP`
3. drop rows with no industry
4. `relrank` of `mve_c` within (industry, month) → rank in (0, 1]
5. big firms are the top 30% by that rank
6. `IndRetBig` = equal-weighted mean `ret` of those big firms, per industry-month
7. merge back to all firms
8. set the signal to missing where the firm is itself big

`relrank` is Stata `cumul, equal`: ties take the average rank, singletons yield
1.0, missing propagates. Our implementation matches and is tested against each of
those properties.

### A discrepancy in their own two implementations

Their Stata selects big firms with `tempRK >= .7`; their Python uses
`tempRK > 0.7`. Both mask with `>= 0.7`.

So a firm sitting exactly on 0.7 is **in** the big group under Stata, **out** of
it under Python, and masked either way. With continuous market caps an exact tie
looks impossible — but `relrank` assigns ties the average rank, so any industry-
month where several firms share a market cap can land precisely there.

We implement both (`strict_stata=True/False`), record which rule produced the
numbers, and there is a test that constructs the boundary case and shows the two
rules giving different signal values. **If our numbers disagree with theirs, this
is the first thing to check, not the last.**

### Comparison protocol

Their outputs are an **oracle, never an input**. Nothing from them enters our
calculation; we compute independently, then compare on:

- security-level signal values where identifiers permit
- monthly cross-sectional correlation
- sign agreement
- mean magnitude
- **missing-observation asymmetry** — reported as prominently as correlation,
  because two implementations can agree perfectly on every value they share and
  still be measuring different things if one covers half the universe

`materially_agrees()` requires correlation ≥ 0.95 and a mean gap ≤ 20bp.

---

## Engine validation — done

`tests/test_leadlag.py` (12 tests) runs the lead-lag engine against synthetic
panels with **known planted structure**: it detects a planted effect at t > 3,
recovers approximately the planted magnitude rather than just the sign, and
**reports nothing when nothing is planted**. That null test carries as much weight
as the detection test — a detector that always fires is not a detector.

`tests/test_indretbig.py` (18 tests) pins every step of the OpenSourceAP algorithm
plus the `relrank` semantics.

**141 tests, no database required.**

## Still needed before either track runs on real data

- **Market capitalisation.** The panel builder currently falls back to median
  dollar volume and records `size_basis` accordingly. A dollar-volume split
  correlates with a market-cap split but is not the same thing, and 0a-A's
  "largest 30% by market capitalisation" is not satisfied by a proxy. This needs a
  research-grade provider.
- **Their published portfolio returns**, downloaded as the 0a-B oracle.
- **Point-in-time SIC per period** rather than one static map per security; the
  builder accepts a static map only for validation-grade runs and says so.

## Stop conditions

Superseded by `CALIBRATION_PREREGISTRATION.md`, which fixes pass/fail before any
vendor data is seen. In short: **0a-B is the gate**, because a disagreement there
means our code is wrong with no alternative reading. 0a-A on a modern window
could legitimately be null because the effect decayed, so it is informative but
non-gating.

## Free-data result

`RESULTS_0a_A_free.md` records the 2000–2024 Yahoo run:
**INCONCLUSIVE / INVALID FOR REPLICATION.** It found a real look-ahead bug in the
panel builder and confirmed the plumbing. Its coefficients are not evidence about
the economic effect in either direction.
