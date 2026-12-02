# Calibration pre-registration

**Written before any licensed vendor data has been seen. Committed with a timestamp so
the criteria cannot be adjusted after the fact.**

The question the first paid month must answer:

> Do the calibration experiments establish enough trust in market-lab to begin
> testing novel hypotheses?

Not "is there alpha". **No novel strategy is optimised during this phase.**

---

## Which experiment is the gate, and why

**0a-B is the primary gate. 0a-A and 0b are informative but non-gating.**

This is the load-bearing decision and it must be made now rather than after
seeing results, because the three experiments fail for different reasons:

- **0a-B** reproduces a *specific published implementation* over a period where
  we know what the answer should be, against outputs we can download. A
  disagreement means **our code is wrong** — there is no alternative reading.
- **0a-A** on 1999–2024 could legitimately come back null because the effect
  decayed after 2001. A null there is ambiguous between "our apparatus is broken"
  and "the world changed", and an ambiguous test cannot gate anything.
- **0b** customer momentum has only ~1999–2004 of its pre-discovery window
  inside the 1999–2024 study period. Six years is low power; a null is
  uninformative.

Letting an ambiguous test gate the project would mean either stopping on a true
negative about the market, or rationalising past a real bug. So the gate is the
unambiguous test.

---

## Pass / fail criteria

### 0a-B — IndRetBig vs OpenSourceAP · **GATING**

Levels run in order; the first that is feasible with available identifiers is the
one that gates.

**B′ and B are different tests and must not be merged.** An earlier draft of this
document gave B′ a "monthly cross-sectional correlation ≥ 0.95" bar while also
stating B′ needs no identifier crosswalk. That was incoherent: cross-sectional
correlation and sign agreement are **security-level** quantities and cannot be
computed without matching securities. Corrected below.

#### B′ — distributional oracle validation · no crosswalk · **GATING**

**These numbers are preregistered engineering tolerances, not statistical laws.**
They encode how much disagreement between two implementations on overlapping-
but-different universes we are willing to attribute to the universe difference
rather than to a bug. They carry no significance level and imply no distribution.
Their only job is to be fixed before the oracle arrives so the verdict cannot be
negotiated afterwards.

Compares *summary statistics per month*, never individual securities. Our
universe and theirs (CRSP) are built differently, so constituents and absolute
coverage will differ; what must agree is the **shape over time**.

This works because `IndRetBig` is an industry-average return dominated by large
firms, which both universes contain. Two correct implementations on overlapping
universes should produce closely tracking monthly aggregates even with different
constituent sets.

| Statistic | PASS | INVESTIGATE | FAIL |
|---|---|---|---|
| monthly cross-sectional **mean** series, correlation over the overlap | ≥ 0.90 | 0.70 – 0.90 | < 0.70 |
| monthly cross-sectional **sd** series, correlation | ≥ 0.70 | 0.50 – 0.70 | < 0.50 |
| median abs. difference of monthly means | ≤ 50 bp | 50 – 150 bp | > 150 bp |
| monthly **p10 / p50 / p90**, median abs. difference | ≤ 100 bp each | 100 – 300 bp | > 300 bp |
| **fraction masked as large firms** | in [0.25, 0.35] for ≥ 90% of months | in [0.20, 0.40] | outside [0.20, 0.40] |
| **coverage** ratio ours/theirs, sd of log ratio | ≤ 0.50 | 0.50 – 1.00 | > 1.00 |
| monthly **coverage** series, correlation | ≥ 0.70 | 0.50 – 0.70 | < 0.50 |
| **industry-level** monthly means, median correlation across FF48 | ≥ 0.80 | 0.60 – 0.80 | < 0.60 |

**What B′ can and cannot establish.** It detects gross implementation
disagreement — wrong industry scheme, wrong threshold, wrong masking, wrong sign,
month misalignment. It does **not** establish security-level equivalence, and a
B′ pass must never be reported as one.

#### B — security-level oracle validation · requires a crosswalk · non-gating until available

Runs only with a defensible CRSP `permno` ↔ our permanent security id mapping. Until
one exists, B is **not run** and is not substituted for by B′.

| | PASS | INVESTIGATE | FAIL |
|---|---|---|---|
| monthly cross-sectional correlation on matched observations | ≥ 0.95 | 0.70 – 0.95 | < 0.70 |
| sign agreement | ≥ 0.95 | 0.85 – 0.95 | < 0.85 |
| matched fraction of our observations | reported, not gated | | |

The ≥ 0.95 bar is justified here and only here: with securities matched, two
correct implementations of an identical arithmetic definition should agree almost
exactly, and residual disagreement is attributable to input data rather than
method.

#### C — portfolio machinery · non-gating

| | PASS | INVESTIGATE | FAIL |
|---|---|---|---|
| our portfolio returns built from *their* signal vs their published portfolio returns | ≥ 0.90 | 0.70 – 0.90 | < 0.70 |

**INVESTIGATE means stop and diagnose, not proceed.** First things to check, in
order: the `>= 0.7` versus `> 0.7` big-firm rule (their own two implementations
disagree); FF48 assignment; month alignment; return convention (adjusted-close
total return vs split-adjusted close price return); identifier mapping.

### Delisting-imputation sensitivity · **GATING**

Re-run 0a-B under `shumway`, `total_loss`, `half_loss`, `no_adjustment`.

- **PASS** — the 0a-B verdict is unchanged across all four.
- **FAIL** — any scenario flips the verdict. The result would then be a statement
  about our imputation, not about the data.

### 0a-A — modern partial Hou-style test · non-gating

Labelled **"modern partial Hou-style test, 1999–2024"**, never "replication".
Different period, different universe construction, different vendor.

- **CONSISTENT** — big→small positive, HAC t > 2.0, |forward| > |reverse|, intra > cross.
- **INCONCLUSIVE** — null, or mixed conditions. Expected if the effect decayed.
- **CONCERNING** — negative with t < −2.0, or diagnostics that cannot be
  explained (R² > 0.5 on weekly cross-lags, |coefficient| > 1, coverage collapse).
  Concerning triggers investigation even though 0a-A is non-gating.

### 0b — customer momentum · non-gating

- **CONSISTENT** — positive in the reachable pre-discovery window, attenuating
  after 2005.
- **INCONCLUSIVE** — expected. Low power on ~6 pre-discovery years.
- **CONCERNING** — large, significant, *growing* post-2005, contradicting the
  documented decay. That pattern suggests leakage and triggers investigation.

### Data-quality gates · **GATING**

Independent of any coefficient:

- no returns implying |weekly move| > 100% that are not explained by a corporate action
- no security whose price history contains a split not reflected in `adj_factor`
- delisted securities present in the universe at dates before their delisting
- the permanent security id stable across observed ticker changes; no two
  distinct security ids sharing a ticker at the same date
- point-in-time SIC coverage rate reported, not assumed

---

## Overall verdict rule

**PROCEED to novel hypotheses** — **B′ passes**, the delisting sensitivity does
not flip it, and all data-quality gates pass. B and C are run when feasible and
strengthen the case, but B′ is the gate because it is the strongest test
obtainable without a crosswalk we may never have.

The cost of gating on B′ is stated plainly: **it leaves open the possibility of
compensating per-security errors that cancel in the aggregate.** We accept that
risk knowingly rather than pretend B′ proves more than it does, and any write-up
says "distributionally consistent with the public implementation", never
"reproduces it".

**DO NOT PROCEED** — 0a-B lands in INVESTIGATE or FAIL, or sensitivity flips the
verdict, or a data-quality gate fails. Fix and re-run before anything else.

**0a-A and 0b results are recorded and reported either way, and do not change
this verdict.**

---

## The paid month — order of operations

Written in advance so the licence period is spent running, not coding.

1. bulk-download the licensed price, market-cap, security-master and corporate-action
   tables to local parquet
2. build the historical universe **including delisted firms**, keyed on the permanent
   security id
3. attach historical market cap; attach point-in-time SIC from EDGAR where available
4. run 0a-B → B′, then B, then C
5. run the delisting-imputation sensitivity
6. run 0a-A on 1999–2024
7. run 0b where feasible
8. **stop and report before touching peer-earnings alpha**

### Storage separation

Vendor raw data and derived research output live apart, and only the second is
ever committed:

```
data/vendor/…/            raw parquet, gitignored, licence-encumbered
data/derived/             universes, panels, signals, coefficients, backtests
docs/results/             written findings, committed
```

Derived results carry the vendor snapshot date and the git SHA that produced
them, so any number can be traced back to both its inputs and its code.

---

## Licensing constraint

A **personal** data subscription covers personal research and personal
trading. It does **not** license redistribution, and it does not license serving
the data — or values derived closely from it — inside a commercial product.

Concretely:

- Fine: using it to decide our own trades.
- Not fine: a public dashboard, an API, or a paid analytics product whose output
  is a thin transformation of vendor values; anything else the vendor's terms
  restrict.

This matters for any product built on this work. **An analytics-product
path must be architected on redistributable sources — EDGAR, EIA, FRED/ALFRED,
BEA — and must not silently acquire a licensed-vendor dependency.** The provider
abstraction already keeps vendors swappable; the discipline needed here is that
any product-facing code path declares which sources it may touch.

Verify the exact licence terms at checkout before subscribing.
