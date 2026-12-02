# CRSP share-code screen → our analogue

**Written and committed before the third B′ run, before seeing its result.**

OpenSourceAP's backbone (`SignalMasterTable.py:49`) applies:

```python
df = df[(df['shrcd'].isin([10, 11, 12])) & (df['exchcd'].isin([1, 2, 3]))]
```

This document fixes our closest analogue of that screen, built from the security
metadata in the licensed price data (not shipped). **It is an approximation, and
the ways it is inexact are listed below rather than discovered afterwards.**

Scope: this screen lives **only inside the 0a-B oracle-comparison runner**. It
exists to match someone else's paper. market-lab's general universe does not
inherit it, and neither the provider nor the shared panel builder knows it exists.

---

## What the CRSP codes mean

`shrcd` 10, 11, 12 are **ordinary common shares**. The distinction that matters
here is that **12 is ordinary common equity of an issuer incorporated outside the
US** — so the oracle *includes* foreign-incorporated ordinary common. Excluding
all non-US names would be wrong in the opposite direction.

`exchcd` 1, 2, 3 are NYSE, NYSE American (formerly AMEX), and NASDAQ.

ADRs, preferred shares and closed-end funds sit in different share-code families
and are excluded by the filter.

---

## Our screen

**Retained:**

- domestic ordinary common stock, all share classes. Secondary classes are kept
  because CRSP assigns a separate permno per share class and both carry
  shrcd 10/11 — a dual-class pair is two rows, not one;
- Canadian ordinary common stock, all share classes — **ordinary common, non-US
  incorporated → the shrcd 12 case**;
- exchanges NYSE, NASDAQ and NYSE American — the analogues of exchcd 1, 3 and 2.

**Excluded:** ADR common and preferred stock (a separate share-code family),
domestic and Canadian preferred stock (not ordinary common), and listings on
NYSE Arca, BATS or OTC (not in the CRSP major-exchange set). Funds, ETFs and
closed-end funds are already absent: the panel loads equity price rows only.

---

## Where this mapping is inexact

Stated now, not after the numbers arrive:

1. **REITs.** CRSP separates REIT ordinary common into its own share code, which
   the 10/11/12 filter excludes. Our screen has no REIT exclusion, so **we will
   include names the oracle excludes.** This is the largest known asymmetry and
   it pushes our coverage up.

2. **Units, SBIs, certificates.** CRSP gives these distinct share codes. Our
   screen does not separate them, so any classed as common stock are retained.

3. **"Canadian" is a nationality proxy, not an incorporation test.** shrcd 12
   covers non-US incorporation generally, not Canada specifically. A
   non-US-incorporated, non-Canadian issuer listed directly (not via ADR) may be
   classed as domestic common stock; such names are in the oracle too, so
   retaining them is correct — but our mapping is nationality-shaped where
   CRSP's is jurisdiction-shaped.

4. **Exchange at a point in time.** Our screen uses each security's current
   exchange; CRSP's `exchcd` is monthly. A firm that moved from NASDAQ to NYSE —
   or up from OTC — is screened by its latest exchange, so its early history is
   screened by its later venue.

5. **Delisting-year residue.** CRSP monthly rows end at the delisting month; our
   screen ends a security at its last price date. Edge months may differ by one.

Items 1 and 4 both push our coverage **above** the oracle's. If a residual gap
remains after this screen, those are the first two places to look.

---

## Prediction, recorded before running

From a base whose recipients ran 4,322/month, the screen should land coverage
somewhere near 3,500–3,700 against the oracle's 2,767 — i.e. **the gap should
narrow but not close**, with REITs the leading suspect for the remainder.

`coverage_corr` is the metric under test; it stood at 0.4633 against a 0.50 bar.
Whether it crosses is genuinely unknown at the time of writing.
