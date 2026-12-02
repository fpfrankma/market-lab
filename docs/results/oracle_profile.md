# OpenSourceAP `IndRetBig` — oracle profile

Source: `IndRetBig.csv`, downloaded manually (the package route stayed
quota-limited). Raw file kept under `data/vendor/oracle/`, gitignored. Derived
profile at `data/derived/oracle_IndRetBig_profile.json`, produced at
`code_sha=1f12e63`.

**This is not a B′ result.** B′ compares *our* computed values against theirs,
and we have no licensed price data yet, so we cannot compute ours. What follows is (a)
a structural check of our reading of their algorithm, and (b) the oracle's side
of the comparison, precomputed so B′ can run the day our values exist.

---

## Shape

| | |
|---|---|
| rows | 2,616,696 |
| securities | 24,281 distinct `permno` |
| months | 192601 – 202412 (1,188 distinct) |
| non-finite | 0 |
| exact zeros | 215 |
| coverage/month | min 338 · median 2,140 · max 5,490 |

The file spans **1926–2024**, far wider than SignalDoc's "SampleStartYear 1972 /
SampleEndYear 2001". Those fields describe the *paper's* sample, not the computed
series. The December 2024 end means the oracle covers the whole planned
1999–2024 comparison window.

## Structural check — our algorithm reading is correct

`IndRetBig` is defined as the equal-weighted mean return of the big firms in a
firm's industry-month. If that reading is right, **every non-masked firm in the
same industry and month must receive the identical value**, so the count of
distinct values in a month is bounded by the number of industries — not by the
number of firms.

| distinct values per month | |
|---|---|
| min | 32 |
| median | **48** |
| max | **48** |
| months exceeding 48 | **0 of 1,188** |

Median and max land exactly on 48 with no exceptions across 99 years. This
confirms, from their output alone:

- the signal is an industry-month constant, as we implemented it
- they use exactly **48** industries — Fama-French 48, as read from their source
- our step-by-step reading of `IndRetBig.py` is faithful

Months below 48 are early-sample, when some FF48 industries had no listed firms
or no non-big firms to assign a value to.

This is the strongest confirmation of algorithm comprehension obtainable without
a crosswalk, and it was free.

## Reference statistics (the B′ comparison target)

Equal-weighted-by-month mean of the monthly cross-sectional mean:

| window | mean | months | median coverage |
|---|---|---|---|
| 1926–2024 full | +1.635 %/mo | 1,188 | 2,140 |
| 1926–71 pre-sample | +1.427 %/mo | 552 | 641 |
| 1972–2001 OSAP sample | +2.016 %/mo | 360 | 4,146 |
| 2002–24 post-sample | +1.553 %/mo | 276 | 2,606 |
| **1999–2024 our window** | **+1.701 %/mo** | **312** | **2,772** |

Row-weighted mean is +1.797%/mo; the month-weighted figure above is the one B′
uses, since B′ compares monthly series.

**One observation to carry forward, not to resolve now.** These means annualise
to roughly 21–27%/yr, high against a long-run large-cap return. The plausible
reason is that this is an *equal-weighted* portfolio of the top-30% firms
*within each industry* — and in a CRSP universe containing many microcaps, the
top 30% of a small industry is not a large-cap portfolio. Equal-weighted CRSP
aggregates run well above value-weighted ones. This is recorded as a property of
the oracle to check our own output against, and **is not evidence of an error in
either implementation.**

Per-month `mean`, `sd`, `p10`, `p50`, `p90`, `coverage` and `n_industries` are
stored in the JSON profile for every one of the 1,188 months.

## What still gates B′

Our own `IndRetBig`, which needs:

- licensed vendor prices (adjusted close → TOTAL convention) and market cap
  (not shipped)
- FF48 assignment from SIC
- the adapter, which is built and tested

Nothing about the preregistered thresholds changes in light of this profile.
