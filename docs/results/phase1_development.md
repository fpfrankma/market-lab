# Phase 1A — CLOSED

**Final status: FAIL AS SPECIFIED / INVALID FOR TESTING THE INTENDED
PEER-DRIFT HYPOTHESIS.**

The frozen specification was executed correctly, but the signal was constant
within an industry-date while the benchmark was the same industry. Therefore the
test lacked the within-industry variation necessary to rank peers. The negative
excess-return result primarily measured composition differences between a
screened tradable subset and an unscreened benchmark.

**Phase 1A is not evidence that peer-earnings drift is negative or absent.**
It is not rescued and not modified. Its validation (2015–2019) and holdout
(2020–2024) periods were never run and remain untouched for Phase 1B.

---

## Implementation discrepancy disclosed at closure

On review during Phase 1B design: the pre-registration text specified entry at
the **open** of D+2, but `panel.ret(p, j+2, exit_j)` is close-to-close, so 1A
actually entered at the D+2 **close** — one session later than written.
Conservative direction, but a discrepancy between text and code. Recorded, not
corrected: 1A is closed. Phase 1B loads adjusted opens and enters at the open.

## Development result as recorded at closure

`code_sha=0750c13`, window 2004-08-23 → 2014-12-31. Specification frozen at
`a96ed31`, inference corrected at `6ab3108`. Nothing changed after seeing these
numbers.

## The nine reported items

| # | item | value |
|---|---|---|
| 1 | **gross excess return** | **−90.8 bp** per trade (t = −4.52) |
| 2 | **modelled costs** | **108.2 bp** mean round trip (median 93.2) |
| 3 | **net excess return** | **−199.1 bp** per trade |
| 4 | **corrected date-level HAC t** | **−8.60**, n_dates = 2,537, HAC lag 59 |
| 5 | naive per-trade t (diagnostic only) | −64.40 on n = 499,144 — **7.5× overstated** |
| 6 | Q1–Q5 monotonicity | −204.9 / −172.7 / −164.3 / −164.7 / −194.3 bp — **U-shaped, no ranking** |
| 7 | number of trades | 1,996,800 candidates → **499,144 selected** |
| 8 | independent entry dates | **2,537** |
| 9 | spread-fallback incidence | **0% fallback**, 100% measured Corwin-Schultz |

**FAILURE CRITERION (net ≤ 0 or t ≤ 3.0): FAIL.**

## The inference correction mattered

The naive per-trade t of −64.40 against the correct date-level −8.60 is a **7.5×
overstatement**, close to √(499,144 / 2,537) = 14 attenuated by the HAC lag. Had
the sign been positive, the naive figure would have presented a t of +64 where
the defensible number was +8.6. The correction was written before this result
existed.

## Costs are not the cause

Gross excess is **−90.8 bp at t = −4.52**. At zero cost the result is still
negative and still significant. Costs deepen an existing hole; they did not dig
one.

The cost model is also more pessimistic than reality: 0% fallback usage means
every figure comes from Corwin-Schultz, which at 73.2 bp round trip for
$100M+/day names implies a ~31 bp effective spread where 5–15 bp is realistic.
Known upward bias in that estimator. Recorded, not changed.

## The interpretive problem — a defect in the specification, not the data

**The signal is constant within an industry-date.** From the frozen spec:

```
signal(P, D) = mean over announcers A in P's industry with event date D of CAR_A
```

Every qualifying peer in the same FF48 industry on the same date receives the
**identical** signal value. The benchmark is then *the equal-weighted return of
that same industry, excluding P and the announcers*.

So the primary test compares each peer against other peers **carrying the same
signal**. A signal with no within-industry variation cannot rank securities
against a within-industry benchmark. The flat, U-shaped Q1–Q5 profile is what
that looks like: not weak ranking power, but **no mechanism by which ranking
power could appear.**

This also explains the sign. The benchmark pool is *all* non-announcing industry
members, while the selected set is screened (≥$1M/day, ≥$5, ≥60 sessions'
history, valid exit). Screened peers are measured against an unscreened pool
containing illiquid and sub-$5 names, whose equal-weighted average over ~18
sessions sits higher. Corroborating: the **+60-session raw peer return is
+195.5 bp (t = +22.31)** — peers rise in absolute terms, so the negative excess
is entirely a property of the comparison, not of the peers.

**Consequence: this run does not test the hypothesis it was written to test.**
It reports a composition difference between a screened subset and an unscreened
benchmark. The −90.8 bp is real arithmetic and a true description of the
specification; it is not evidence about peer-earnings drift.

That is my error, made at registration time, and it is exactly the class of thing
pre-registration is supposed to surface before capital is involved rather than
after. It cost compute, not money.

## Status

The frozen specification has been executed faithfully and **fails**. No
parameter, threshold, benchmark, screen, or boundary has been altered.

Validation (2015–2019) and holdout (2020–2024) remain untouched. Running either
would be wasted: they would measure the same composition artifact.

A corrected design would need a signal with within-industry variation — a
peer-specific loading on the announcer surprise, which is what Easton, Gao & Gao
actually use via historical pairwise covariance — and a benchmark screened
identically to the tradable set. **That is a new hypothesis and requires a new
pre-registration, not an edit to this one.**
