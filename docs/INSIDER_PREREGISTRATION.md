# Preregistration — `INSIDER / OPPORTUNISTIC_CLUSTER`

**Family** `INSIDER` · **Variant** `OPPORTUNISTIC_CLUSTER` · **Trial** `T-007`
**Written** 2026-09-11, Study A (insider), before any data was loaded.
**Written before any Form 4 data was loaded and before any return was
computed.** At the time of writing `insider_transactions` is empty, so no
number in this document could have been chosen by looking at an outcome.

Validation attempts used by this family: **0**. Holdout: **0**.

---

## 1. Economic mechanism

An open-market purchase by a corporate insider costs that insider money and is
publicly attributed to them. Several insiders at one firm each choosing to pay
market price within a short window is a costly signal that is hard to fake and
hard to coordinate innocently.

Two filters sharpen it, and each is established separately in the literature:

- **Routine removal.** Cohen, Malloy & Pomorski (JF 2012): insiders who trade
  in the same calendar month three years running carry no information; the
  predictive content sits entirely in the rest.
- **Clustering.** Alldredge (JFR 2019): insiders cluster trades with
  colleagues, and do so more when informational advantages are larger.

**The claim under test is the interaction**, not either leg: that a cluster
composed of non-routine insiders is materially more informative than clustering
alone. The honest prior is weak — retail screens sell cluster-buy alerts — and
the specific bet is that those screens do not apply the routine filter, because
it requires three years of per-insider history.

## 2. Universe

US common stocks with a price and a market cap on the formation date
(licensed vendor data, not shipped), **including delisted securities**, which
must be present or the sample is survivorship-biased toward exactly the names
this signal would have avoided.

Excluded at formation: price below **$1.00** (penny-stock microstructure makes
the cost model meaningless); securities with no price on the entry
day; non-common-stock securities.

**No market-cap floor.** The literature places the effect in small and
illiquid names and the target account is small enough that this is an
advantage rather than a capacity problem.

## 3. Qualifying transaction

From Form 4 Table I (non-derivative):

| field | required value |
|---|---|
| `TRANS_CODE` | `P` — open-market purchase. Not `A` (award) or `M` (option exercise); neither is a decision to pay market price. |
| `TRANS_ACQUIRED_DISP_CD` | `A` |
| `DIRECT_INDIRECT_OWNERSHIP` | `D` — direct only |
| `TRANS_SHARES` | present and > 0 |
| `TRANS_PRICEPERSHARE` | present and > 0 |

**Purchase value** = `TRANS_SHARES × TRANS_PRICEPERSHARE`.

**Materiality floor: $25,000** per insider, summed across that insider's
qualifying purchases inside the window. Chosen a priori to exclude token and
optics purchases. It is a judgement, not a literature constant, and it is
recorded as such. Frozen robustness variants: $10,000 and $50,000. **Neither
may replace the primary on the basis of its result.**

**Ten-percent owners are excluded** (`RPTOWNER_RELATIONSHIP` containing
`TenPercentOwner` and neither `Director` nor `Officer`). Funds and activists
buy for mandate and control reasons, which is a different mechanism.

**10b5-1:** any purchase whose footnote states it was made under a plan is
excluded, using the existing footnote detector. The structured checkbox does
not exist before ~2022 and is not relied on. The count of exclusions is
reported.

## 4. The signal

A **qualifying cluster event** for firm *f* exists when, within a window of
**14 calendar days**:

1. at least **3 distinct** insiders (`RPTOWNERCIK`) each made qualifying
   purchases totalling **≥ $25,000**; and
2. **none of the counted insiders is classified routine** under CMP — routine
   meaning the insider traded in the same calendar month in each of the three
   preceding years. Insiders with fewer than three years of history are **not**
   routine and do count.

Each distinct insider counts once, using their total purchase value in the
window. Directors and officers both count.

**Window of 14 calendar days** chosen a priori: Form 4 is due within two
business days of the trade, so insiders reacting to the same information file
within days of one another. Thirty days risks pooling unrelated decisions;
five risks missing staggered trades.

**Three distinct insiders** chosen a priori as the common definition of a
cluster. Two is weak — one director following another is nearly mechanical.

**No threshold will be tuned on returns.** The frozen robustness variants are
2 and 4 insiders and 7 and 30 days; none may replace the primary.

## 5. Timing — point-in-time

The event's `knowable_at` is the **latest** filing among its qualifying
purchases. DERA carries `FILING_DATE` at day granularity and no acceptance
time, so the event becomes knowable at **23:59:59 on that filing date**, the
existing conservative fallback.

**Entry: the open of the next trading day after that filing date.** Strictly
later than any intraday entry; it cannot be early.

The routine classification for year *y* uses only trades knowable before
1 January of year *y*, read through `marketlab.pit` with an explicit `as_of`.

## 6. Holding period, benchmark, costs

- **Holding period: 60 trading days**, fixed. The cluster literature reports
  the advantage over single purchases widening from 21 to 90 days; 60 is an
  a priori midpoint.
- **Portfolio: calendar-time, equal-weighted.** On each trading day hold every
  name with an active signal. This is the construction that handles
  overlapping event windows correctly, which matters because clusters arrive
  in waves.
- **Benchmark and inference:** regress the daily calendar-time portfolio
  return on the Fama–French factors already loaded via `getFFDailyFactors`.
  **The primary statistic is the intercept and its t-statistic**, Newey–West
  with 21 lags.
- **Costs:** the frozen model in `marketlab/costs.py`. Gross and net both
  reported; **net is the primary**.

## 7. Coverage gate — must pass before any return is computed

Modelled on Stage 2, which closed at its gate without consuming a return test.

| gate | threshold |
|---|---|
| qualifying cluster events, 2009-01-01 to 2014-12-31 | **≥ 500** |
| quarters with ≥ 10 events | **≥ 18 of 24** |
| distinct firms | **≥ 200** |
| events with a price on the entry day | **≥ 90 %** |

**If the gate fails, the study stops without a return test** and the failure is
logged as a closed trial. The thresholds are not to be weakened afterwards.

The development window is 2009–2014 because CMP classification needs three
years of history and the bulk data begins 2006 Q1.

## 8. Falsifications — three, and a match is fatal

Stated in advance, with the kill condition explicit. H-1B is the precedent:
its placebos matched the primary and that is what closed it.

**F1 — routine placebo.** The identical construction, except every counted
insider *must* be CMP-routine. If the routine-cluster portfolio's net alpha is
within one standard error of the primary's, the routine filter is doing
nothing and **the hypothesis is dead**, whatever the primary shows.

**F2 — cluster identity shuffle.** Preserve the number of purchases, their
dollar sizes and their dates, but reassign each to a different firm drawn from
the same calendar month and the same size decile. This destroys "same firm,
same window" while holding the calendar, the size exposure and the trade-size
distribution fixed. If the shuffled portfolio matches the primary, the cluster
structure is not the source and **the hypothesis is dead**.

**F3 — sales placebo.** Clusters of ≥3 non-routine *sales* (`TRANS_CODE = S`).
Replication work finds opportunistic sells have lost significance. A strongly
symmetric negative alpha here would indicate a construction or benchmark
artifact rather than an insider effect, and requires the construction to be
audited before the primary is believed.

## 9. Capacity

Reported, not assumed: the distribution of the entry-day dollar volume of the
qualifying names, and the position size at which a $100,000 account would
exceed 1 % of a name's median daily dollar volume.

The expectation is that capacity will not bind at $1k–$100k and that the
**bid-ask spread in microcaps** will be the real constraint. That is what the
net-of-costs primary is there to expose.

## 10. What would make this a failure

Any of: the coverage gate fails; net alpha is not positive at the preregistered
hurdle; F1 or F2 matches the primary; the result is concentrated in a handful
of dates or securities; or an unresolved timing defect is found.

**A development result that passes is not a validated strategy.** It earns the
right to one frozen candidate for 2015–2019, which is this family's only
validation slot. The 2015–2019 window sits entirely in the post-publication
regime where the CMP alpha has been measured at 0.3–0.4 % per month against the
original 1.2–1.6 %, and part of the 2009–2014 development window sits *before*
publication and will flatter the development number. Both facts are recorded
here, before any number exists.
