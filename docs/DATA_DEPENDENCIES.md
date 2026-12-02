# Data dependencies

**Written before any data was purchased.** What the calibration tracks need,
where each input comes from, and the interface that guards the input that is
easiest to get wrong. Licensed vendor data is not shipped, and the vendor
selection notes are omitted from this edition.

---

## 1. Why market equity must be point-in-time

Both calibration tracks rank firms by market equity *at the time*: Hou's size
split and OpenSourceAP's `relrank(mve_c)`. **Historical depth in prices is
worthless for these tracks if the size variable cannot be point-in-time.** A
source that offers only current shares outstanding, or market cap defined as
*current price × current shares outstanding*, cannot support either size sort,
however long its price history.

A short trial with a couple of years of history can validate an adapter but
cannot run Phase 0a historically, so it would confirm plumbing we could confirm
for free.

---

## 2. Dependency matrix

| Field | 0a-A Hou weekly VAR | 0a-B IndRetBig | 0b Customer momentum | Peer earnings | Source |
|---|---|---|---|---|---|
| Unadjusted prices | ● | ● | ● | ● | licensed vendor data (not shipped) |
| Adjusted prices / corporate actions | ● | ● | ● | ● | licensed vendor data (not shipped) |
| Returns | ● | ● | ● | ● | derived from the above |
| Volume | ○ liquidity screen | ○ | ○ | ● impact model | licensed vendor data (not shipped) |
| **Shares outstanding** | ● | ● | ○ | ○ | licensed vendor data (not shipped) |
| **Market equity** | ● **size split** | ● **relrank** | ● size controls | ○ | **licensed vendor data (not shipped)** |
| SIC | ● 12 industries | ● FF48 | ○ | ● peer sets | **EDGAR filing headers — free, already ingested** |
| Exchange | ○ NYSE/AMEX/Nasdaq split | ○ | ○ | ○ | licensed vendor data (not shipped) |
| Delisting status | ● | ● | ● | ● | licensed vendor data (not shipped) |
| **Delisting return** | ● | ● | ● | ● | **imputed** — Shumway imputation + sensitivity gate |
| Permanent security id | ● | ● | ● | ● | licensed vendor data (not shipped) |
| Earnings timestamps | — | — | — | ● | **EDGAR 8-K acceptance — free, already ingested** |
| Customer/supplier links | — | — | ● | ○ | **EDGAR 10-K major-customer disclosure — free** |

● required ○ helpful — not applicable

**The binding constraint is point-in-time market equity.** Everything else we
need is either free from EDGAR (SIC, timestamps, links) or comes with the same
licensed price data.

---

## 3. OpenSourceAP as an oracle — verified empirically

Their firm-level file for `IndRetBig` **exists and is public**. Verified by
resolving the URL through their own package and fetching it:

```
resolved: https://drive.google.com/uc?id=1SgbHeeYUMg-rxuICEPFG7dlcO80rhkYL
HTTP 200 -> "Google Drive - Quota exceeded"
```

HTTP 200 with a quota page means the file is there and world-readable, and we hit
Google Drive's daily download cap. **Not a permission gate, not a WRDS
requirement.** `dl_signal` failed identically for `BM` — a control predictor that
certainly exists — which confirms the failure is the transport, not the signal.

`pip install openassetpricing` works; `list_release()` and `list_port()` return
normally (they read small files). Retry the bulk download later.

**We do not need to reconstruct the 1972–2001 CRSP panel.** Their data runs
through **December 2024**, and the comparison window used here is
**1999–2024 — about 26 years**, which is far more than enough to validate an
apparatus. The 1972–2001 window only matters for matching *Hou's original
sample*, which is a different goal from testing whether our code works.

### Validation levels, kept distinct

| | What it proves | Feasible? |
|---|---|---|
| **A** Exact raw-input reconstruction | our pipeline reproduces theirs from identical CRSP inputs | **No.** CRSP/WRDS is academic-only and explicitly excludes unaffiliated researchers. Abandon. |
| **B** Independent computation vs their firm-level values | our signal construction is right | **Partial.** Needs historical market cap *and* a permno↔ticker crosswalk, which is the friction — CRSP's own mapping is licensed. |
| **B′** Distributional comparison | our signal is not grossly wrong | **Yes, free.** Compare per-month cross-sectional mean/sd/quantiles/coverage of our `IndRetBig` against theirs. No crosswalk needed. Catches wrong industry scheme, wrong threshold, wrong sign, wrong masking. |
| **C** Portfolio machinery | our backtest engine is right, independent of our signal | **Yes, with returns.** Feed *their* published firm-level signal into *our* portfolio code and compare against *their* published portfolio returns. Differences are then attributable to return data, not signal construction. |
| **D** Qualitative Hou mechanism | the lead-lag engine detects the documented structure | **Yes, now,** but weakened by the size proxy until market cap is available. |

Their outputs are the oracle in every case: **read, compared against, never fed
into our calculation.**

---

## 4. The modern-period calibration

Prices and market cap come from one licensed source (not shipped), under one
identifier scheme, with no crosswalk, and support:

- **a 1999–2024 OpenSourceAP comparison**, which is the useful window
- a 1999–2001 slice that overlaps Hou's original sample end

**This is not a replication of the 1972–2001 sample and must never be called
one.** It is an apparatus validation over a long modern period, which is what
Phase 0a is actually for.

---

## 5. Interfaces — built

`marketlab/prices/sizing.py`, 14 tests. `SizeProvider` exposes:

```python
shares_outstanding_at(security_id, day) -> Measurement | None
market_cap_at(security_id, day)         -> Measurement | None
require_market_cap_at(security_id, day) -> Measurement   # raises instead
```

`Measurement` carries `value`, `basis`, `as_of`, `grade`, `source`,
`staleness_days`. `SizeBasis` is `HISTORICAL` / `CURRENT_ONLY` / `PROXY`, and the
gate is a property on the enum rather than a list of rejected values — a basis
added later is refused by default.

**A current shares-outstanding value cannot satisfy a historical request.** There
is no override flag. Market cap is never derived from a `CURRENT_ONLY` share
count: the price would be historical, the shares would not, and the product is
neither. `require_market_cap_at` raises rather than returning `None`, because a
silent `None` degrades into a proxy sort downstream — which is exactly how a Hou
market-cap split quietly becomes a dollar-volume split.

Stale-but-historical values carry forward up to 200 days (a quarter plus filing
slack); beyond that they are refused. Carrying forward is legitimate; inventing
is not.

---

## Order of work — cheapest path to a trustworthy calibration

1. **Free, now — Level D.** Run the Hou mechanism test on free prices with the
   dollar-volume proxy, clearly labelled. Validates the engine on real data. Does
   not validate the size split.
2. **Free, on quota reset — Level B′ and C.** Download their firm-level
   `IndRetBig` and portfolio returns. B′ needs nothing else. C needs returns.
3. **Then, and only then — license historical prices and point-in-time market
   equity**, the one field that gates both tracks.

Steps 1 and 2 cost nothing and will expose most implementation errors. Step 3 is
the first thing worth paying for, and by then we will know whether our code is
worth pointing at licensed data.
