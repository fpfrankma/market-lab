# Phase 1 pre-registration — peer-earnings drift

**Written and committed before any Phase 1 result is computed.** Calibration is
closed and is not reopened by anything here.

Hypothesis, stated once:

> After the market has had access to an announcing firm's earnings information,
> economically related firms that have **not yet announced** exhibit incomplete
> adjustment, predicting abnormal returns over the subsequent window.

This is a claim about *delayed* adjustment, not about contemporaneous
information transfer. The 440k-announcement literature establishes the latter;
the former is what Easton, Gao & Gao report and what is under test here.

---

## Data constraint that shapes the design

Earnings events are 8-K Item 2.02 dates from licensed vendor data (not
shipped).

**The design uses the event date only, with no time of day.** The
`knowable_at` discipline built for EDGAR acceptance times does not reach here. An EDGAR 8-K backfill would
restore timestamps but is a multi-day crawl at our request rate; it would permit
entering one session earlier, and **that tightening would require a new
pre-registration, not an edit to this one.**

## Sample start

**2004-08-23**, when the Form 8-K amendments made Item 2.02 effective. Before
that, results were furnished under Item 12. We do not extend backwards and we do
not treat pre-2004 absence of Item 2.02 events as an economic observation — it is a
reporting-regime artifact.

---

## Specification

### Announcer event

An Item 2.02 earnings event on date **D**, for a security in the
universe below, with a valid return across the reaction window.

### Reaction window — sessions D and D+1

CAR_A = compounded announcer total return over sessions D and D+1 (close of D−1
→ close of D+1) **minus** the compounded equal-weighted market return over the
identical two sessions.

Two sessions, not one, because the event date carries no time of day: a premarket or
intraday release lands in session D, an after-close release lands in D+1. A
two-session window contains the reaction under either timing. Picking one would
be a coin flip that attenuates the signal whenever it lands wrong.

### Entry — open of session D+2

The reaction window closes at the close of D+1. With daily bars the earliest
demonstrable fill is the next open. **No entry before the close that the signal
depends on**, and no intraday fill is claimed.

### Peer definition

A security P qualifies for announcer A on date D when all hold:

1. same **Fama-French 48** industry as A (SIC is today's value, not
   point-in-time; a documented limitation)
2. P ≠ A
3. **P has not yet announced**: no Item 2.02 event for P in the 45 calendar days
   before D. This is the "late announcer" condition the mechanism requires.
4. valid prices on D+1 and D+2
5. ≥ 60 prior sessions of history
6. trailing 60-session median dollar volume ≥ **$1,000,000**
7. trailing 60-session median traded price ≥ **$5** (unadjusted scale)

### Signal

For peer P on date D:

```
signal(P, D) = mean over announcers A in P's industry with event date D of CAR_A
```

Equal-weighted. One open position per peer at a time; a second signal while a
position is open is ignored rather than averaged or added.

### Exit — event-bounded, capped

Exit at the **open of the session after P's own reaction window closes** — that
is, P's own next Item 2.02 date D′, exiting at the open of D′+2. This is the
window Easton, Gao & Gao describe, and it is defined by the event structure
rather than chosen by us.

- Hard cap **60 trading sessions**. If P has no own announcement inside 60
  sessions, exit at 60.
- If P stops trading, exit at the last observation and realise the delisting
  return through the existing Shumway imputation layer.

### Historical lookback / minimum history

60 sessions, used for the liquidity screen, the price screen and the
Corwin-Schultz spread estimate. No parameter is estimated from data after the
entry date.

### Benchmark

**Primary: the equal-weighted return of P's own FF48 industry over the identical
holding window**, excluding P and excluding the announcers. The claim is
relative-value — that P lags its industry — so an index benchmark would conflate
industry drift with the effect.

Diagnostic: equal-weighted market over the same window.

### Transaction costs

The existing model, unchanged: Corwin-Schultz spread from daily high/low
(trailing 60-session median, with the 2% fallback where under-determined), 5 bp
per side additional slippage, square-root market impact at the intended
**$100** notional, SEC Section 31 and FINRA TAF on sells. Participation above 5%
of trailing median dollar volume is unexecutable.

### Primary outcome — one number

**Mean net-of-cost excess return per trade**, over the primary benchmark, for an
equal-weighted portfolio of peers whose signal falls in the **top quintile of
that date's cross-section across all industries**.

Significance: **HAC (Newey-West) t-statistic on the per-trade excess-return
series**, clustered by entry date.

### Failure criterion

Phase 1 **FAILS** in the development sample if either holds:

- net mean excess return ≤ 0, or
- HAC t ≤ **3.0**

t > 3.0, not 2.0: this is a novel claim, and Harvey, Liu & Zhu argue that given
the extent of data mining in this field a new factor needs that hurdle. A
replication would be judged at 2.0; this is not a replication.

### Diagnostics — not promotable

Fixed horizons of **+1, +5, +20, +60** sessions are reported as diagnostics. The
primary is the event-bounded window above. **Whichever horizon looks best does
not become the primary.** Also diagnostic: signal-decile monotonicity, per-bucket
liquidity breakdown, capacity, and gross-versus-net decomposition.

---

## Sample splits

| | dates | use |
|---|---|---|
| **Development** | 2004-08-23 → 2014-12-31 | all decisions: thresholds, peer definition, debugging, economics |
| **Validation** | 2015-01-01 → 2019-12-31 | touched **once**, after freezing on development |
| **Holdout** | **2020-01-01 → 2024-12-31** | **UNTOUCHED.** Touched once, after validation, on a frozen model |

The holdout is not used for model selection, threshold choice, peer-definition
tuning, lookback-window choice, or debugging strategy economics. Not inspected,
not summarised, not plotted.

## What would reopen calibration

Only a newly discovered **factual defect** in a calibration input — a vendor
field misread, a mapping error, a bug in the shared panel or cost code. A Phase 1
result, however inconvenient, is not grounds to revisit calibration.
