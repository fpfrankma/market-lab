# Phase 1 inference — what "HAC t clustered by entry date" means in code

Clarifies the implementation of the pre-registered significance test. **The
profitability criterion itself is unchanged**: net mean excess return ≤ 0, or
t ≤ 3.0, is a failure. Only how t is computed is corrected.

## The defect

`PHASE1_PREREGISTRATION.md` says "HAC (Newey-West) t-statistic on the per-trade
excess-return series, clustered by entry date." The first implementation was:

```python
ex_net = ex_gross - costs          # one element per TRADE
m_n, t_n, n = mean_with_hac_t(ex_net)
```

That does not cluster. Three things go wrong at once:

1. **No clustering.** Every peer in an industry responding to the same announcer
   event on the same date is counted as an independent observation. They are one
   economic draw on a shared signal.

2. **The HAC correction is applied along the wrong axis.** `ols_hac` treats
   consecutive array elements as consecutive time periods. `selected` is grouped
   by date with hundreds of trades inside each, so "lag 1" pairs two trades on
   the *same* date rather than two adjacent dates. The autocorrelation being
   corrected is not the autocorrelation that exists.

3. **n is the trade count.** Standard errors scale as 1/√n, so reporting
   n = trades instead of n = dates inflates t by roughly
   √(n_trades / n_dates).

The third point dominates. With hundreds of trades per date the reported t can
be an order of magnitude too large, which would turn noise into a "discovery".

**The correction makes the bar harder to clear, not easier.** That is the
direction which indicates it is not motivated by the result — and the result was
not examined before the fix was written.

## The corrected implementation

```python
# 1. collapse to one equal-weighted strategy return per entry date
per_date[entry_session].append(excess_net)
date_net = [mean(per_date[d]) for d in sorted(per_date)]

# 2. mean of the date-level series
# 3. Newey-West ACROSS dates, lag = longest holding window in the selected set
hac_lags = max(hold for each selected trade)
m_n, t_n, n_dates = mean_with_hac_t(date_net, lags=hac_lags)
```

### Why the lag is the maximum holding window

Holding windows are event-bounded and run up to `MAX_HOLD = 60` sessions, so a
position opened today overlaps positions opened on up to 60 prior dates. The
date-level return series is therefore autocorrelated out to that horizon.

The automatic bandwidth rule, ⌊4(n/100)^(2/9)⌋, gives about 7 lags for ~2,700
dates — far too few for 60-session overlap. Setting the lag to the longest
observed holding window bounds the overlap rather than assuming it away. The
median holding window is reported alongside it so a reader can judge.

## What gets reported

- **number of individual trades** — the raw candidate and selected counts
- **number of independent entry dates** — the inference unit, and the `n` the
  t-statistic actually uses
- distinct peer securities, and trades per date (median and max)
- median and maximum holding sessions, and the HAC lag used
- **the naive per-trade t alongside the correct one, with their ratio**, so the
  size of the overstatement is on the record rather than quietly removed

## Robustness diagnostics (not the criterion)

- **Block bootstrap by entry date**, block length = the HAC lag, so a resample
  preserves the overlap structure instead of breaking it. 2,000 draws; reports
  the mean, a 2.5–97.5% interval, and the share of draws at or below zero.
- **Clustering by security**: collapse to one mean per peer security, then test
  across securities. Reports the maximum number of trades falling on any single
  security, so whether repeated securities are material is visible rather than
  assumed.

Neither diagnostic can change the verdict. The criterion remains the date-level
HAC t against 3.0.

## Related finding: repeated Item 2.02 events

Item 2.02 covers updated disclosures as well as the original earnings release, so
a short repeat may be an amendment rather than a new quarter. Measured over the
development window (2004-08-23 → 2014-12-31), 7,249 issuers, 175,173 consecutive
event pairs:

| gap | pairs | share |
|---|---|---|
| 0–7 days | 5,022 | 2.87% |
| 8–32 days | 11,094 | 6.33% |
| 33–60 days | 13,631 | 7.78% |
| 61–80 days | 22,469 | 12.83% |
| **81–100 days** | **95,446** | **54.49%** |
| 101–130 days | 20,726 | 11.83% |
| 131–400 days | 6,210 | 3.55% |
| 401+ days | 575 | 0.33% |

The 81–100 day mode is the quarterly cycle, as expected. **9.20% of pairs fall
inside 32 days**, which is the population where an amendment is plausible.

**No new filter has been added.** The pre-registered event definition already
implies a screen on the *peer* side — "no Item 2.02 event for P in the 45 calendar
days before D" excludes a peer whose recent event might be an amendment. It
implies **nothing on the announcer side**: an issuer filing an amendment five
days after its real release is still treated as a fresh announcer, and its
two-session "reaction" is mostly noise.

That is a known limitation of the frozen specification, recorded here. Adding an
announcer-side amendment screen would be a specification change and would require
re-registration, not an edit.
