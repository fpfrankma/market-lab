# Study A (insider): backfill and the coverage gate

Backfill and the preregistered coverage gate for `T-007`.
**No forward return was computed.**

**Gate status: 3 of 4 checks PASS. The fourth is UNRESOLVED, not failed — the
price-availability measurement is defective and has to be re-run before it
means anything.** The threshold has not been touched and will not be.

---

## 1. Backfill — done, and cheap

Loaded the SEC DERA quarterly bundles for 2006 Q1 – 2014 Q4 into the existing
event store. One HTTP request per quarter, cached under `data/vendor/dera/`, so
a re-run costs nothing.

| | 2006–2008 | 2009–2014 | total |
|---|---|---|---|
| Form 4 / 4-A filings | 706,291 | 1,182,225 | **1,888,516** |
| non-derivative transactions | 1,721,342 | 1,784,668 | **3,506,010** |
| joint filings dropped | 17,182 (2.37 %) | 27,335 (2.26 %) | 44,517 |

**Joint filings are dropped, not split.** A joint Form 4 reports one set of
transactions for two or more reporting owners and the bundle does not say which
owner each transaction belongs to. Attributing them to one owner undercounts
the insiders in a cluster; attributing them to every owner multiplies the
shares. Both are wrong for a signal built on *counting distinct insiders*, so
those filings are excluded and the count is reported. At 2.3 % the loss is
tolerable.

### One timing correction made in the new loader

`db.store_form4`'s existing fallback for a missing acceptance stamp is
23:59:59 **UTC** on the filing day — which is 18:59:59 Eastern. EDGAR accepts
Form 4 filings until 22:00 Eastern, so that instant is three to four hours
*before* some filings are even accepted. It is a small look-ahead, and on a
next-open design it changes nothing, but it is a look-ahead.

The DERA loader uses **23:59:59 Eastern**, converted to UTC, which is the
latest possible moment and errs late. `tests/test_dera.py` pins it, including
across daylight saving. The XML path's fallback was left as it was at the time: it is not on this
study's read path. **Fixed in the public release** (see the addendum).

### Data quality, measured rather than assumed

| | rows | share |
|---|---|---|
| `occurred_at` before 2005 | 4,347 | 0.161 % |
| `occurred_at` after 2015 H1 | 28 | 0.001 % |
| **`occurred_at` after its own `filing_date`** | **872** | **0.032 %** |

The last is impossible and is filer error. **None of it can create
look-ahead**, because `knowable_at` derives from the filing date and never from
the transaction date — a transaction misdated into the future does not become
knowable any earlier. The architecture absorbs this without help. *(Not entirely: see the addendum, point 2.)*

## 2. The coverage gate

Ran the definition in `docs/INSIDER_PREREGISTRATION.md` exactly: 14-day window,
≥3 distinct insiders, ≥$25,000 each, no routine insiders, no ten-percent-only
owners, direct ownership, open-market purchases, footnote 10b5-1 excluded,
event knowable at the *last* qualifying filing.

CMP classification produced 290,200 `insider_classifications` rows for
2009–2014, each using only filings knowable before 1 January of its year.

| check | threshold | measured | |
|---|---|---|---|
| qualifying cluster events | ≥ 500 | **1,546** | **PASS** — 3.1× |
| quarters with ≥ 10 events | ≥ 18 of 24 | **24 of 24** | **PASS** |
| distinct firms | ≥ 200 | **1,055** | **PASS** — 5.3× |
| priced on the entry day | ≥ 90 % | 61.1 % | **UNRESOLVED** |

The signal is not rare. 1,546 events over 24 quarters across 1,055 firms is a
usable sample, and the quarterly spread is perfect — every quarter clears ten.

## 3. Why the fourth check does not yet mean anything

61.1 % looked wrong, so I diagnosed it before reporting it. Stage 2 is the
precedent: that gate fired correctly and the *interpretation* attached to it
was later withdrawn because the measurement underneath was broken.

Of the 1,030 distinct event tickers, **my coverage script failed to resolve
332 (32.2 %) to any security at all**. A sample of those raw symbols, as
reported on the filings, shows what is wrong:

```
'(CHFC)', '(MCBC)', '(NYSE:FBC)', 'ACI', 'ACMP', 'ADT',
'AINV', 'ARCP', 'ASBC', 'ASGN', 'BAS', ...
```

Two distinct defects, both mine:

1. **Raw symbols are not clean tickers.** `(CHFC)`, `(NYSE:FBC)` — parentheses
   and exchange prefixes, straight from the filing. No normalisation was
   applied.
2. **I matched strings against a current-ticker list.** `ACI`, `ADT`, `ARCP`,
   `AINV`, `ASBC` are all real, well-known US listings. They fail to match
   because `issuers.trading_symbol` is *the ticker as reported on the filing at
   the time* — deliberately so — while my script matched against the ticker
   each security carries **now**. A company that changed ticker, was acquired or
   was delisted appears under one label in the filing and another today.

The second is the substantive one, and the codebase already says so. The
price adapter in `marketlab/prices/` treats the permanent security id as the
security identity and a ticker as an *observation* — a label attached at a
point in time.

and from the schema comment on `issuers.trading_symbol`:

> Deliberately not a foreign key to a current-ticker table: tickers get reused
> after delistings, and resolving through today's mapping is how survivorship
> bias gets in.

I resolved through today's mapping. The adapter's `resolve(ticker, day)`
exists precisely to avoid this and my coverage script bypassed it.

**This is not a reason to move the threshold.** It is a reason the number
measured is not the number the gate asks about.

## 4. Next action (not run)

Re-run the identical gate, at the identical threshold, with the price check
routed through the adapter's `resolve(ticker, day)` and the raw symbols normalised.
Nothing else changes: not the window, not the insider count, not the $25,000
floor, not the 90 %.

Two outcomes, both acceptable:

- the check clears 90 % and the gate passes, releasing the first return computation
  this study would produce;
- it does not, and `T-007` closes at the gate without a return test, as
  `ORF_INCREMENTAL` did.

**No returns. Validation 0/5. Holdout 0/2.**

---

## Addendum — public release review (2026-12-01)

Written during the review for the public copy of this repository. Nothing was
re-run: the numbers above are the recorded ones, produced by the code as it was
on 2026-09-11. The derived files they came from (`data/derived/insider_*.json`)
are not shipped.

1. **Two percentages in §1 used the wrong denominator.** The loader's `form4`
   count includes the joint filings it later drops, so 1,888,516 is the number
   of Form 4/4-A filings *read*; 1,843,999 were loaded. The joint-filing share
   is 44,517 / 1,888,516 = **2.36 %** (2.43 % for 2006–2008, 2.31 % for
   2009–2014), not 2.37 % / 2.26 %. The loader's printout is corrected.

2. **A narrow look-ahead path existed in the gate query.** The routine /
   opportunistic label was joined on the calendar year of the anchor's *trade
   date*. For the 872 rows whose trade date is after their own filing date, that
   could select a label computed from filings knowable after the event. The
   query now uses the label in force at the event's `knowable_at`, which also
   moves December trades filed in January onto the newer label. The effect on
   the 1,546 / 1,055 / 24 counts was **not measured**; it needs the database.

3. **The development window was bounded by trade date only.** A December 2014
   trade filed in January 2015 could have produced an event knowable inside the
   validation period. The recorded per-quarter table has no 2015 entry, so no
   such event was counted, but the query now enforces the bound explicitly.

4. **The XML-path fallback (§1, "one timing correction") is fixed.** Filings
   with no acceptance stamp now get 23:59:59 US/Eastern on the filing date, the
   same rule the DERA loader uses (`marketlab.db.knowable_at_for`, tested in
   `tests/test_temporal.py`). The DERA data behind this gate never used that
   path.

5. **The price-coverage check also converts `knowable_at` to a calendar date in
   the database session's time zone** before stepping to the next trading day.
   That can only make entry later, never earlier, but it is part of the
   measurement that §4 says must be redone.

The next action in §4 is unchanged and was never run: the study stopped here.
