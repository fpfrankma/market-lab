# `CALIBRATION / MOORE_VELIKOV_ORF / PRE2015`

**This is not a replication of Moore & Velikov.** It is an implementation
validation of our apparatus against an externally specified algorithm, run on
pre-2015 data only. Nothing here may read 2015 or later.

Written before any return is computed. **Revision 3.**

**Result: `docs/results/orf_calibration_pre2015.md`** -- construction FAIL on the economic sanity check, performance INCONCLUSIVE. Revision 3 was written before that run.

---

## Revision log

Eleven corrections over two revisions. Most were directed; four I found while
verifying the directed ones, and two of those were defects in revision 1's own
description of the published algorithm.

### Revision 2

| # | correction | source |
|---|---|---|
| 1 | the periodic-report filing date rejected as an announcement date | directed |
| 2 | market return is Fama-French / CRSP value-weighted, not our equal-weighted panel | directed |
| 3 | FF49 and NYSE breakpoints downgraded from EQUIVALENT after a point-in-time audit | directed |
| 4 | **`dcapmb` is the *sum* of the contemporaneous and lagged market betas.** Revision 1 said "the contemporaneous coefficient." Wrong. | found while verifying #2 |
| 5 | **`wCAR3` is the firm's *own* abnormal return on its peers' announcement days — not its peers' abnormal returns.** Revision 1 had the object backwards. | found while verifying #2 |
| 6 | verdict split into construction and performance; diagnostics frozen; Stage 2 framing corrected | directed |

### Revision 3

| # | correction | source |
|---|---|---|
| 7 | `dret` traced to source: CRSP **raw** return with the delisting return written in, no risk-free removed (§1b) | directed |
| 8 | `dmkt` / `drf` traced to `getFFDailyFactors.m` -- Ken French's daily file divided by 100, confirmed not inferred | directed |
| 9 | French factor, Dimson beta and FRED oil reclassified **EXACT DEFINITION / CURRENT-VINTAGE RECONSTRUCTION** | directed |
| 10 | *vendor-specific data note, omitted from this edition* | directed |
| 11 | the first formation is **2007-12**, not 2007-09: the published `x` window reaches back thirteen quarters from the formation, not twelve | found while implementing |


Corrections 4 and 5 matter more than the three that were directed. Revision 1
described a different estimator from the published one and would have passed its
own construction check while computing the wrong quantity.

---

## Why the label is not "replication"

1. Their published sample is **1975–2021**. Ours cannot be.
2. Their implementation rests on CRSP/Compustat conventions — `RDQ`, `FQTR`,
   permno, NYSE breakpoints — that we can only approximate.
3. Their universe differs from ours.

---

## THE CONTAMINATION PROBLEM, AND THE FIX

The paper's sample ends **December 2021**. Our partitions are development
through 2014-12-31, validation 2015–2019, holdout 2020–2024.

**Running the published strategy to its published endpoint would have exposed the
entire validation period and two years of holdout — for precisely the strategy
family we intend to extend — before the novel hypothesis existed.** The clean
periods cannot be restored.

**Hard boundary: no data, return, portfolio summary or strategy output dated
2015-01-01 or later may be loaded or examined.** Pre-2015 history needed to warm
up rolling estimates is permitted; post-2014 outputs are not.

Enforced in code — see §7.

---

## 1. The published algorithm, from the authors' MATLAB

Read from [github.com/velikov-mihail/Moore-Velikov](https://github.com/velikov-mihail/Moore-Velikov),
run order from `mv.m`: `make_daily_betas` → `make_weighting_function` →
`make_oil_prices` → `make_oil_response_forecasts` → `make_ad_hoc_data_results` →
`make_tables` → `make_figures`.

### Step 1 — daily market betas (`make_daily_betas.m`)

```matlab
load dret ; load dff ; load ddates
hor = 252;
X = [dmkt lag(dmkt,1,nan)];
for i = (b+hor-1):nDays
    thisY = dret(dRange,:) - repmat(drf(dRange), 1, size(dret,2));
    res = ols(thisY(:,j), [const thisX]);
    dcapmb(i,j) = res.beta(2) + res.beta(3);        % <-- the SUM
end
```

**`dcapmb` is `beta(2) + beta(3)` — the Dimson sum, not the contemporaneous
coefficient.** Revision 1 had this wrong.

Two further exactness details that only appear in the code:

- the regression's **left side is `dret − drf`** (excess), while `dmkt` is
  already an excess return;
- the window is `i−251 … i` **inclusive of day `i`**, so the beta in force on a
  day is estimated using that day. That is a look-ahead by our project's
  standards. We reproduce it, because reproducing the published estimator is the
  whole point, and we record it as a known deviation from `knowable_at` that must
  not survive into any novel work.

### Step 2 — CAR3 (`make_weighting_function.m`)

```matlab
xret = dret - dcapmb .* repmat(dmkt,1,size(dret,2));
xret = (1+lag(xret,1,nan)).*(1+xret).*(1+lead(xret,1,nan))-1;
```

A 3-day compounded abnormal return over **D−1 … D+1**. Note that `xret`
subtracts `dcapmb·dmkt` from the **raw** return, not the excess return, so the
risk-free rate is left in. It is a small inconsistency in the published code; we
reproduce it rather than improve it.

`xret_tab` is then the long `(permno, ddates, xret)` table for **all** stocks.

### Step 3 — wCAR3 (`makeWghtFctn.m`) — the correction that matters

```matlab
for j = 1:height(tempData)
    indData = tempData(tempData.inds==tempData.inds(j), :);   % same-industry announcements
    indData.permno = repmat(tempData.permno(j), height(indData), 1);   % <-- overwritten to j
    temp_xret_teb = xret_tab(xret_tab.permno==tempData.permno(j), :);  % <-- firm j only
    indData = outerjoin(indData, temp_xret_teb, 'Type','Left','MergeKeys',1);
    tempRes(r) = sum(indData.rawWeight .* indData.xret) / sum(indData.rawWeight);
end
```

The peer permnos are **deliberately overwritten with firm `j`'s**, and the joined
abnormal-return table is filtered to firm `j` alone. The join keys (`MergeKeys,1`
on the shared column names) are `ddates` and `permno`.

**So `wCAR3(i,j)` is the weighted average of firm *j*'s own CAR3, measured on
each day a same-industry firm announced during the quarter.** It is not the
peers' CAR3s. It measures *how much stock j moves when its industry reports*.
Firm j's own announcement day is one of those days and is included.

Revision 1 said "same-industry peers' announcement CAR3s." That is a different
object, and building it would have produced a plausible-looking result that was
not the published estimator.

The rest of the step, confirmed line by line:

| element | code |
|---|---|
| sample start | `s = find(dates==197003)` |
| quarter-end months only | `ismember(mths(i), [3 6 9 12])` |
| announcements searched | `RDQ(i-2:i,:)` — the three months of the quarter |
| fiscal-quarter filter | `floor(tempDataDateQ/100) == dates(i-3)` |
| origin for the weight | `lastQuarterEnd = mode(tempDataDateQ(ind))` |
| weight | `1 ./ (daysSinceQtrStart .^ 2)` |
| assignment | `retMatrix(i,:)` — the calendar quarter-end month |

Six industry definitions are run: **FF10, FF17, FF49, SIC2d, SIC3d, SIC4d**
(confirmed in the repo's own run log). FF49 is primary.

### Step 4 — oil (`make_oil_prices.m`)

```matlab
getFredData('OILPRICE',   '1970-01-01', '2013-07-01', 'lin','m','eop')
getFredData('MCOILWTICO', '2013-08-01', [],           'lin','m','eop')
yyyymm = 100*year(data.date) + month(data.date);
quarterlyChanges = quarterly - lag(quarterly,3,nan);
quarterlyReturns = quarterly ./ lag(quarterly,3,nan) - 1;
```

Verified reachable: `OILPRICE` returns 812 monthly rows ending **2013-07**;
`MCOILWTICO` begins **1986-01**. Both are monthly-native, so `frequency=m,
aggregation=eop` is an identity on them and FRED's plain CSV is the same data.
A FRED observation is dated at its own month, so `2013-07-01` is July 2013.

### Step 5 — commodity beta (`makeCommodityBetas.m`)

```
y = wCAR3 (i-horizon+3 : 3 : i)              % 12 quarter-end observations, ending at i
x = quarterlyChanges (i-horizon : 3 : i-3)   % 12 observations, LAGGED one quarter
horizon = 12*3 = 36 ;  min_quarters = 12 ;  constant included ; nanols
```

**Both** an oil-*changes* beta and an oil-*returns* beta are produced.

### Step 6 — signal (`makePredictedCAR.m`)

```matlab
predictedCAR.Changes = commodityBetas.Changes .* rptdChanges;
predictedCAR.Returns = commodityBetas.Returns .* rptdReturns;
```

`beta_t × oil_t`, element-wise, no further lag. **No observed response is
subtracted** — it forecasts an upcoming reaction rather than correcting an
observed one, which is why it avoids the extreme-residual selection that produced
Phase 1B's U-shape.

### Step 7 — portfolios

Quarterly formation, sort on `predictedCAR`, **NYSE breakpoints,
value-weighted, long–short**.

---

## 1a. Event dates — periodic-report filing dates are rejected

**Revision 1's open item is withdrawn, not deferred.** It asked whether a
periodic-report filing date could extend usable announcement dates further
back and so lengthen the window.

A 10-Q/10-K filing date is not the earnings announcement: results are often
released days, or occasionally weeks, earlier in a separate 8-K. CAR3 spans
D−1…D+1 around a single information event. Centring it on a filing that lands
days or weeks after the actual release would measure a window in which the news
has already been absorbed, attenuating or distorting the very reaction the
estimator exists to capture. **A longer sample built from a semantically
different date is worse than a short sample built from the right one.**

**Decision: 8-K Item 2.02 earnings-event dates (licensed vendor data, not
shipped) remain the only event source** unless a genuine historical
earnings-announcement source is found.

**Coverage limitation, stated as a limitation and not solved:**

- SEC Item 2.02 (Results of Operations and Financial Condition) took effect on
  2004-08-23, so Item 2.02 events begin there;
- the beta needs 12 quarters of `wCAR3`, each needing a quarter of announcements;
- first usable formation ≈ **2007 Q3**;
- **≈ 30 quarterly formations** to 2014-12-31.

---

## 1b. Return semantics, traced through every transformation

`make_daily_betas.m` opens with `load dret`, `load dff`, `load ddates` and uses
`dmkt` and `drf` without loading anything else. Both files are built by the
AssayingAnomalies library-update functions, so the trace continues there.

### `dret`

`makeCRSPDailyData.m`:

```matlab
dret_x_dl(rowIndex, c) = crsp_dsf.ret(indInTable);
...
save dret_x_dl.mat
```

CRSP `dsf.ret` -- the **raw daily holding-period return**, dividends included,
risk-free rate not removed. The suffix `_x_dl` is "excluding delisting".

`makeCRSPDailyDerivedVariables.m`:

```matlab
load dret_x_dl
dret = dret_x_dl;
for i = 1:height(crsp_dsedelist)
    ...
    if ~isempty(r)
        dret(r+1,c) = crsp_dsedelist.dlret(i);
    end
end
save dret.mat
```

So **`dret` is the raw return with the CRSP delisting return written into the day
after the security's last observation. No risk-free rate is subtracted anywhere
in its construction.**

### `dmkt` and `drf`

`getFFDailyFactors.m` downloads

```
http://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_daily_CSV.zip
```

and saves `dff.mat` holding `dmkt`, `drf`, `dsmb`, `dhml` and others, **each
divided by 100**. So `dmkt` is Ken French's `Mkt-RF` -- already an excess return --
and `drf` is `RF`. Confirmation from the toolkit's own code, not inference from
variable names.

### The formulas the authors therefore implement

Daily beta, for security *j* at session *t*, over the 252 sessions ending at *t*:

```
  r[j,s] - rf[s]  =  a[j] + b0[j]*m[s] + b1[j]*m[s-1] + e[j,s],    s in (t-252, t]

  beta[j,t]       =  b0[j] + b1[j]                    <- res.beta(2) + res.beta(3)
```

`m` is `Mkt-RF` and `rf` is `RF`. Only windows whose **252** left-hand
observations are all finite are estimated (`isfinite(sum(thisY,1))`).

Abnormal return and CAR3:

```
  x[j,t]     =  r[j,t] - beta[j,t] * m[t]

  CAR3[j,t]  =  (1 + x[j,t-1]) * (1 + x[j,t]) * (1 + x[j,t+1]) - 1
```

**Note what is and is not subtracted.** The risk-free rate is removed on the left
of the beta regression and is *not* removed in `x[j,t]`, which puts a raw return
against an excess market return. The two conventions sit three lines apart in the
published code. We reproduce both rather than tidy either.

**CAR3 is a product of gross returns, not a sum** -- verbatim from
`make_weighting_function.m`:

```matlab
xret = (1+lag(xret,1,nan)).*(1+xret).*(1+lead(xret,1,nan))-1;
```

A hand-calculated three-day example pinning both points is in
`tests/test_orf_semantics.py`. With beta = 1.5, m = [1.00, -2.00, 0.50] %,
rf = 0.10 % and r = [2.00, -1.00, 1.50] %:

| | |
|---|---|
| correct CAR3 | **0.03278825** |
| if `rf` were also removed from `r` | 0.029725994 (30.6 bp apart) |
| if CAR3 were summed instead of compounded | 0.0325 |

A companion test recovers a beta of **2.5** under the correct convention and
**2.55** when `drf` is omitted, using a risk-free rate correlated with the market
so the intercept cannot absorb the mistake.

### One deviation from `knowable_at`, recorded deliberately

The 252-day window is `i-251 ... i` **inclusive of day i**, so the beta in force
on a day is estimated using that day's return; and CAR3 uses day D+1. Both are
look-aheads by this project's standards. They are reproduced because reproducing
the published estimator is the purpose, and they **must not survive into any
novel specification.**

---

## 2. Market return — the exact construction

### What the authors actually use

`make_daily_betas.m` loads `dret`, `dff`, `ddates`, then uses `dmkt` and `drf`
without loading anything else. Both therefore come from `dff` — the daily
Fama-French factor file of the AssayingAnomalies toolkit. The Fama-French market
factor *is* the CRSP value-weighted excess return on US common stocks; French's
own daily file says so in its first line:

> "This file was created by using the 202607 CRSP database."

**So the closest feasible series is not something we rebuild from the licensed
price data — it is French's published daily `Mkt-RF` and `RF`, which are
free.** Verified downloadable: 26,303 lines, 1926-07-01 onward,
`yyyymmdd,Mkt-RF,SMB,HML,RF` in percent.

Whether the toolkit downloads French's file or rebuilds the factor from CRSP does
not change the answer, because the two are the same series by construction. That
is the one residual uncertainty here and it is immaterial.

**Decision: `dmkt` = French daily `Mkt-RF`, `drf` = French daily `RF`.** This
upgrades the market series from APPROXIMATION to EXACT and removes an
approximation that revision 1 propagated into both the beta and CAR3.


### Why the market factor is not simply EXACT

The *definition* is exact: the same series, from the same publisher, fetched by
the same code path the authors use. The *vintage* is not. French's current file
says it "was created by using the 202607 CRSP database"; the authors' run log is
dated 2023-05-11. CRSP applies corrections and backfills, so today's `Mkt-RF` for
a day in 2008 need not be bit-for-bit the value the authors saw.

This is not look-ahead in the strategy-design sense -- we are reconstructing an
externally published historical strategy, not trading on revised data. But the
distinction has to be kept, for two reasons: we may not claim data-vintage
replication, and we must not later treat a retrospectively revised series as
though it had been available in that form in real time. The same caveat applies to
the FRED oil series and to the licensed vendor data.

### A value-weighted series from our own panel is still built — as a diagnostic

It is no longer the market proxy, but it answers a different question worth
answering before anything is built on our panel: *how representative is our
eligible universe?*

```
R_m,t = Σ_i ( MCap_i,t-1 × R_i,t ) / Σ_i ( MCap_i,t-1 )
```

- the weight is the market cap at **t−1**, known before the return over (t−1, t);
- the return uses total-return (dividend- and split-adjusted) prices;
- a name counts at t only if its t−1 cap is finite and positive, its return over
  (t−1, t) is finite, and its eligibility mask was true at **t−1**;
- anything else — delisting, missing cap, first session — leaves both numerator
  and denominator, so weights still sum to one over contributors.

`compare_series` reports correlation, means, annualised vols, RMSE and the
regression beta of one on the other — **construction statistics only.** It cannot
report a Sharpe or an alpha, and the EW/VW choice is already made above on the
basis of what the authors used. Nothing about ORF profitability may enter it.

Implemented in `marketlab/studies/market_return.py`. Tests in
`tests/test_market_return.py` cover each failure the instruction named:
lagged-weight timing (a cap that explodes on the return day must not weight that
day's return), delisted securities, missing market cap, newly listed securities,
split-adjusted returns, the eligibility mask being read at t−1, and truncation
admitting no 2015+ observation.

---

## 3. Point-in-time audit of FF49 and exchange

Revision 1 called both FUNCTIONALLY EQUIVALENT. **That was not established, and
the audit says it is wrong.**

### Where they come from

The price adapter (`marketlab/prices/`) and `marketlab/studies/monthly.py` both
took SIC and exchange as a single current value per security, with no date
attached.

**One value per security with no date is current metadata.** Using it for
2007–2014 assigns firms the industry and venue they occupy today.

### SIC — reconstructable, and the error is large

The corporate-actions file carries dated SIC-change records (paired
`from` / `to` rows), so the SIC history can be rolled back.

The direct measurement of the damage: **at 2010-06-30, 5.62% of tickers are
assigned a different FF49 industry by current SIC than by point-in-time
reconstruction.**

Industry here is not a control variable; it *is* the peer set. A wrong industry
does not add noise, it replaces the firm's entire comparison group and therefore
replaces its `wCAR3`.

**Decision: reconstruct point-in-time SIC by rolling the current code backwards
through the change log.** For day `d`, the SIC in force is the `from` side of the
earliest change dated after `d`.

**The change log is deliberately not truncated at 2014-12-31.** This is the one
exception to the boundary and it is structural, not a convenience: a 2019
SIC-change record is a statement about what the code was *before* 2019, so it
is evidence about 2013. Truncating it would make a 2013 lookup fall through to
the current code and silently reintroduce the staleness. Only the `from` value is
ever read; the existence and timing of a later change never reach a signal. A
test pins this.

**Completeness is checked, not assumed:** the back-roll counts broken chain
links and tail mismatches against the current SIC, and both go into the
diagnostics. Reclassifications that never appear in the log cannot be
recovered, which is why the result is an APPROXIMATION and not EXACT.

Cross-check available if needed: `issuer_sic_history` already exists in
`marketlab/db.py:286`, fed from EDGAR filing headers with a `knowable_at`. Since
we already ingest 8-K filings for the event dates, SIC-at-filing-date is free to
capture. Not built for this calibration; recorded as the escalation path if the
chain-break rate turns out to matter.

### Exchange — not reconstructed

The pipeline uses current exchange labels; it does not reconstruct historical
exchange membership. Nasdaq→NYSE uplisting is the common direction of travel, so
current labels over-assign NYSE historically; smaller firms then enter the
NYSE-only distribution and pull the breakpoints down. That is reasoning about
the direction of the bias, not a measurement, and it is labelled as such.

**Decision: use current exchange labels as the primary, classified APPROXIMATION,
and pre-register an all-stock-breakpoint variant reported alongside it.** Both
are frozen now; neither is chosen after seeing returns.

### Revised classification

| component | ours | class |
|---|---|---|
| oil series, FRED `OILPRICE` + `MCOILWTICO` | identical series, splice verified at the seam, retrieved 2026-09-10 | **EXACT DEFINITION / CURRENT-VINTAGE RECONSTRUCTION** |
| quarterly oil changes and returns | identical arithmetic | **EXACT** |
| `dmkt`, `drf` | French daily `Mkt-RF` / `RF`, confirmed in `getFFDailyFactors.m` | **EXACT DEFINITION / CURRENT-VINTAGE RECONSTRUCTION** |
| 252-day Dimson beta, `beta(2)+beta(3)` | identical estimator, same market definition, later vintage | **EXACT DEFINITION / CURRENT-VINTAGE RECONSTRUCTION** |
| CAR3 over D−1…D+1 | identical | **EXACT** |
| `1/d²` weighting from the prior quarter-end | identical | **EXACT** |
| 12-quarter horizon, min 12, one-quarter lag, constant | identical | **EXACT** |
| `predictedCAR = beta × change` | identical | **EXACT** |
| `wCAR3` (own return on peer announcement days) | identical arithmetic, different event set | **FUNCTIONALLY EQUIVALENT** |
| permno | permanent security id (licensed vendor data, not shipped) | *vendor-specific; classification omitted* |
| value weighting | market cap (licensed vendor data, not shipped) | *vendor-specific; classification omitted* |
| FF49 industry | Ken French `Siccodes49`, SIC reconstructed from the change log | **APPROXIMATION** *(was: equivalent)* |
| NYSE breakpoints | current exchange labels; historical venue not reconstructed | **APPROXIMATION** *(was: equivalent)* |
| announcement date `RDQ` | 8-K Item 2.02 event dates, from 2004-08-23 (licensed vendor data, not shipped) | *vendor-specific; classification omitted* |
| fiscal quarter `FQTR` | inferred from event spacing; periodic-report filing dates **rejected** (§1a) | **APPROXIMATION** |
| delisting returns | Shumway imputation | **APPROXIMATION** |
| transaction costs | Corwin-Schultz + impact, not Novy-Marx/Velikov | **APPROXIMATION** |
| sample 1975–2021 | ours is 2007–2014 | **UNAVAILABLE** |
| six-factor adjustment | factor series not held | **UNAVAILABLE** |
| Kilian decomposition | auxiliary input not held | **UNAVAILABLE** |

Ken French's `Siccodes49.txt`, `Siccodes17.txt` and `Siccodes10.txt` are
downloaded into `data/ff/` (free, redistributable). FF49 parses to 49 industries
over 598 SIC ranges.

---

## 4. Boundaries

| | |
|---|---|
| calibration window | first usable formation (~2007 Q3) → **2014-12-31** |
| warm-up reads | pre-2015 prices and events only |
| forbidden | **any** data or output dated ≥ 2015-01-01 |
| sole exception | the SIC change log, `from` values only, argued in §3 |
| validation 2015–2019 | untouched |
| holdout 2020–2024 | untouched |

---

## 5. Verdicts — two of them, reported separately

Revision 1 had one PASS that could have meant either "the machinery works" or "we
reproduced the anomaly." On ~30 quarterly formations those are not the same claim
and must not share a verdict.

### A. CONSTRUCTION CALIBRATION — `PASS` / `FAIL`

Passes only if **all** hold:

1. **Formulas match.** `dcapmb = beta(2)+beta(3)` over 252 days; CAR3 compounded
   over D−1…D+1; `wCAR3` is the firm's own CAR3 on peer announcement days,
   weighted `1/d²` from the prior quarter-end; the beta regression uses exactly
   12 quarterly pairs with oil lagged one quarter and a constant;
   `predictedCAR = beta × current quarterly oil change`.
2. **`1/d²` reproduces by hand** on a constructed example with known dates.
3. **Timing tests pass.** A unit test asserts no oil observation dated at or after
   the CAR3 quarter enters a beta; another asserts the truncated oil series
   produces identical changes to the untruncated one over the shared range.
4. **No future accounting or oil information enters**, and no session index maps
   past 2014-12-31.
5. **Signal distribution is non-degenerate** — dispersed, sign-varying, and the
   sign flips with the sign of the quarterly oil change.
6. **Industry exposure behaves sensibly** — see §6.
7. **Portfolio construction follows the recovered algorithm** — quarterly
   formation, sort on `predictedCAR`, NYSE breakpoints, value-weighted.
8. **No unresolved data-mapping defect** — the SIC chain-break count, the
   unresolved-ticker count and the FF49 assignment rate are all reported and
   within the bounds stated in §3.

A construction FAIL stops the branch. It is not repaired by tuning.

### B. PERFORMANCE REPLICATION — `CONSISTENT` / `INCONSISTENT` / `INCONCLUSIVE`

- **CONSISTENT** — right sign, broadly monotone quintiles, magnitude not absurd.
- **INCONSISTENT** — wrong sign at |t| > 2, or a U-shape or inversion. We are
  measuring something else, and that is a finding.
- **INCONCLUSIVE** — anything else. **On ~30 quarterly observations this is the
  expected outcome and is not a failure.**

Two things are forbidden in advance:

- **an insignificant positive result may not be reported as a replication pass;**
- **the published 1975–2021 Sharpe ≈ 0.50 may not be demanded of a 2007–2014
  sample**, and failure to reach it is not evidence against the paper.

A construction PASS with a performance INCONCLUSIVE is a **successful
calibration**. That is the outcome this exercise is designed to produce.

### On the published magnitudes

The abstract's mechanism — investors slow to process how oil affects future
earnings announcements, stronger after large oil moves and during peak earnings
season — is the paper's own characterisation. The anomaly-assaying figures (gross
Sharpe ≈0.45, net ≈0.30, net six-factor alpha ≈32 bp/month t≈2.46, ≈32 bp t≈2.11
after related-anomaly controls) remain **user-supplied and unverified by me** —
the PDF would not yield text, and the repo's run log records timings only, no
tables. They change no criterion above, all of which concern construction.

---

## 6. Frozen diagnostics

Computed and reported every run, before any verdict. **These are construction
diagnostics. None of them is a parameter, and none may be adjusted after seeing
returns.**

**On `commodityBeta`:**

1. cross-sectional distribution — mean, sd, deciles — per formation quarter;
2. percent positive / negative;
3. quarter-to-quarter stability: rank correlation of beta with its own lag, and
   the fraction changing sign;
4. number of valid `wCAR3` observations entering each beta (the `min_quarters`
   binding rate).

**On `predictedCAR`:**

5. cross-sectional distribution per quarter;
6. concentration of extreme predictions by FF49 industry — the share of the top
   and bottom quintile coming from each industry;
7. fraction of the eligible universe producing a usable signal each quarter.

**Economic sanity, directional and pre-committed:** FF49 Oil, Mines and Coal
should carry systematically larger |beta| than Banks and Software. Utilities is
ambiguous and excluded from the check.

**Concentration disclosure:** if a handful of industries or firms generate almost
the entire signal, that is disclosed in the result, whatever the returns look
like.

**Data-quality diagnostics** carried alongside: SIC chain breaks and tail
mismatches; tickers unresolvable to a permanent security id; panel sessions with no
Fama-French row; oil month-sequence gaps; and the EW-vs-VW-vs-French market
comparison from §2.

---

## 7. Proof the runner cannot read 2015+ data

| guard | where |
|---|---|
| `refuse_if_not_pre2015(end)` raises `BoundaryViolation` | `marketlab/studies/orf.py` |
| the CLI catches it and exits **2** with `REFUSED` | `scripts/run_orf_calibration.py` |
| signal and portfolio stages exit **3** with `BLOCKED` until this document is approved | same |
| `parse_ff_daily(..., end=)` drops every later row and re-asserts the maximum | `market_return.py` |
| `load_oil_monthly(..., end_ym=)` truncates the splice and calls `assert_bounded` | `orf.py` |
| `load_daily_marketcap(..., end=)` skips rows past the boundary on read | `market_return.py` |
| `assert_bounded(days, label)` accepts both `yyyymmdd` and `yyyymm` | `orf.py` |
| `build_daily_panel(start, end)` never materialises prices outside the bound | existing |

Tested from three directions in `tests/test_orf.py`: five forbidden end dates each
raise; the published sample end 2021-12-31 raises by name; the CLI is invoked as a
subprocess and its exit codes checked; `assert_bounded` is checked at both
granularities; the FF parser is asserted to admit no 2015 observation under any
reading.

The blocked-stage guard is deliberate. A runner that could produce ORF returns
today is a runner that could produce them by accident.

---

## 8. Test status

**254 passed, 1 skipped** (the skip is a network test). Revision 1 stood at 211.
The 43 new tests are:

| file | covers |
|---|---|
| `tests/test_orf.py` (18) | frozen constants against the MATLAB lines they came from; the boundary from three directions; FRED month mapping; the three-month lag; that the transform never reaches forward |
| `tests/test_market_return.py` (13) | FF parsing and truncation; NaN-not-zero alignment; lagged vs contemporaneous weights; delisting; missing cap; new listings; split adjustment; eligibility read at t−1; EW vs VW |
| `tests/test_pit_industry.py` (12) | back-roll correctness; effect on the change date; chains; that a post-boundary change is what makes an earlier lookup right; unpaired rows dropped rather than half-invented; ticker reuse; chain-break counting without repair; a bounded chain-break rate on the local change log, when present |

---

## 9. Compute

Betas form **quarterly**: ~30 formation quarters × ~7,000 securities ≈ **210,000
OLS fits of 12 observations**. Trivial, vectorised. The heavy step is CAR3 and
`wCAR3`; the authors' ~10 hours per industry definition is a per-firm MATLAB
loop, and by industry-quarter this is minutes. **RAM ~3 GB, disk +<10 MB, runtime
5–15 minutes.** No hardware purchase.

Rolling sufficient statistics (N, ΣA, ΣB, ΣA², ΣAB) for the 252-day beta.
**Benchmark one industry × 8 quarters first**, with wall time and RSS recorded to
the ledger so future estimates become empirical. Parquet conversion of
the daily price file first — it is re-parsed at ~3 minutes per invocation.

The hard problem here is data semantics, not processing power. Every correction
in this revision is semantic.

---

## 10. Stage 2 — survey only, nothing extracted

The novel question stands: **does point-in-time fundamental exposure carry
information incremental to the published statistical oil-response forecast?**

### The "estimate versus fact" framing is withdrawn

Revision 1 said the fundamental measure differs from Phase 1B's residual because
it is "a difference between an estimate and a disclosed fact." **That overstates
what a hedge disclosure is.** Disclosures are incomplete, heterogeneous and
economically complicated: swaps, collars, puts and three-ways price differently;
basis differs from benchmark; grades differ (WTI vs Brent vs regional); maturities
differ; oil, NGL and gas are separate exposures reported together; volumes appear
in inconsistent units; and the hedge book disclosed at a filing date is not the
book in force three months later.

**Correct framing: fundamental exposure is a second measurement model, built from
disclosed facts rather than from realised returns.** It is not ground truth.

The argument for it survives the correction, in a weaker and more honest form:
**its errors are economically different in kind from the historical-return
estimator's.** The statistical beta is wrong when the last 12 quarters are
unrepresentative; the fundamental measure is wrong when a disclosure is
incomplete or stale. Two measurement models with uncorrelated error structures
can carry incremental information about the same quantity. That possibility — not
a claim of superiority — is what makes the question worth asking.

### Still the most promising variable

**Effective unhedged exposure** — next-year production net of hedged volume. Two
producers with near-identical fitted `commodityBeta` have different forward
economics if one has hedged 80% of next year's output at a fixed strike. Prefer
one defensible variable to forty weakly standardised ones: extracting a hedge
table into `{period, volume, weighted-average price}` is a narrow, checkable
classification task; a 40-feature "fundamental exposure score" is not.

### Feasibility, unchanged and still unestablished

ASC 815 / Item 7A hedge tables appear common and tabular across 2009–2018 filers
(Cabot, St. Mary, Ultra Petroleum, Carrizo, Stone Energy). **Not established:**
coverage rate across a representative sample; whether *volumes* rather than only
fair values are consistently given; how far back consistent formatting extends;
how often the table is an image. **A representative-sample survey comes before any
extraction**, and it examines filings only — never forward returns.

### Design constraint, decided in advance

Do **not** sort on `fundamental − statistical`. Phase 1B showed how a difference
of estimated quantities selects extreme noise at both tails. The likely correct
form is a **cross-sectional regression testing whether fundamental exposure
carries information incremental to the statistical loading**. That choice is made
before forward returns are opened, in its own pre-registration.

---

## 11. Publication date

**2018–2021 is not clean post-publication evidence.** The working paper appeared
in 2018 but the published specification uses data through 2021, so those years sit
inside the final paper's sample. **2022 onward is the genuinely untouched era for
the published ORF strategy.** Our holdout 2020–2024 straddles that boundary; only
its last three years are post-sample for the published strategy.

## 12. Causality language

Withdrawn: *"physical causality means publication cannot destroy the effect."*

Correct: **oil's effect on firm economics is causal, but predictable stock returns
can still disappear if investors learn to incorporate that exposure promptly.** A
well-understood causal channel is exactly the kind that gets priced quickly.

## 13. Budget

**Validation attempts: 0 of 5. Holdout attempts: 0 of 2.** Neither has been read.

This calibration consumes neither — the algorithm was specified externally, before
this project, by other authors. It is recorded in the ledger as `C-ORF` so it
never disappears from the search history.
