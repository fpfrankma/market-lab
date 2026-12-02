# `knowable_at` rules

The doctrine: **being late costs return, being early fabricates it.** Every rule
below errs late. When a rule is uncertain, it resolves to the later instant.

`knowable_at` is when the information became public. `tradable_from` is when a
fill was obtainable. They are different and both are stored, because the gap
between them is where most fake edge lives.

---

## Form 4 (insider transactions)

| | |
|---|---|
| `occurred_at` | `transactionDate` from the ownership XML |
| `knowable_at` | `<ACCEPTANCE-DATETIME>` from the SGML header, US/Eastern → UTC |
| fallback | filing date at 23:59:59 **US/Eastern** when acceptance is absent (`db.knowable_at_for`; the SEC DERA bulk data sets carry no acceptance time, so every row loaded from them uses this rule) |

Section 16(a) gives insiders two business days to file, so `occurred_at` can
precede `knowable_at` by several days. Entering on `occurred_at` is the classic
fake-edge bug. Through the research read path (`marketlab.pit`) it is
structurally impossible: the `pit_*` views omit the column. Derived features
(`marketlab/features/insiders.py`) may read trade dates as a property of filings
that are already public, after filtering on `knowable_at` first.

The fallback is deliberately the *latest* instant in the filing day. A missing
timestamp makes us late, never early.

---

## Earnings (8-K Item 2.02)

| | |
|---|---|
| `occurred_at` | period covered, from the 8-K |
| `knowable_at` | **EDGAR acceptance of the Item 2.02 filing** |
| `press_release_at` | dateline parsed from the EX-99.1 exhibit, when present |
| `tradable_from` | `timing.next_open_after(knowable_at)` |

### Why acceptance, not the press release

The wire release almost always **precedes** the EDGAR filing: a company issues
through Business Wire or PR Newswire at 16:05 and the 8-K is accepted minutes to
hours later, occasionally the next morning. So EDGAR acceptance is a
**conservative upper bound** on the public instant. Using it means we are late by
the acceptance lag — we give up real return — but we can never claim to have
traded on information that was not yet filed.

`press_release_at` is parsed and stored **but not used as `knowable_at`**. It
becomes a candidate only after we have measured the acceptance-minus-release
distribution on our own corpus. That measurement is a task in its own right:

> For every 8-K Item 2.02 with an EX-99.1 carrying a parseable dateline, record
> `accepted_at - press_release_at`. Report the median, the 90th percentile, and
> the share exceeding one session. Only then decide whether a
> `press_release_at`-based rule is defensible, and for which subsample.

Until that runs, the conservative rule stands.

### Not every earnings release is an 8-K

Item 2.02 has been required since 2004 (the Reg FD-era amendments), but coverage
is imperfect:

- some issuers furnish results only in the 10-Q/10-K without a separate 8-K;
- foreign private issuers file 6-K, not 8-K;
- smaller reporting companies are less consistent;
- an 8-K may be filed on the day *after* an after-hours release.

`has_item_202` flags which events came from an Item 2.02 filing. **Phase 1 runs
on the Item 2.02 subsample only**, and the write-up must state the coverage rate
rather than assume it is complete. A universe silently missing the issuers who
file inconsistently is a selection bias, and it correlates with size — exactly
the dimension the hypothesis is about.

---

## `tradable_from`: from public instant to obtainable fill

Implemented in `marketlab/timing.py`, tested in `tests/test_timing.py`.

| Release session | Entry |
|---|---|
| premarket (before 09:30 ET, trading day) | that day's 09:30 open |
| intraday (09:30 → close) | **next** session's 09:30 open |
| after hours (at/after close) | next session's 09:30 open |
| weekend / holiday | next session's 09:30 open |

The intraday row is deliberate conservatism. A 10:00 release genuinely is
tradable at 10:01, and we give that up because a daily-bar backtest cannot
demonstrate the fill. Relax it in exactly one place — `timing.next_open_after` —
if an intraday price source ever lands, then re-run the calibration suite to see
how much of the measured edge was the assumption rather than the signal.

Early closes (1pm on the day after Thanksgiving and on a weekday Christmas Eve)
shift the after-hours boundary. NYSE full-day closures include Good Friday, which
needs an Easter computation, and ad-hoc closures (9/11, Sandy, funerals) which no
rule generates.

---

## Peer edges

Every edge carries `knowable_at` and `valid_until`. An edge with no expiry is a
slow look-ahead: a relationship asserted by a 2015 10-K says nothing about 2023.

| Source | `knowable_at` | `valid_until` |
|---|---|---|
| `sic` | acceptance of the filing carrying that SIC | superseded by the next observed SIC |
| `ff49` | same as the underlying SIC observation | same |
| `tnic` | that vintage's 10-K season cutoff | end of the vintage year |
| `filing_text` | acceptance of the filing it was extracted from | + 1 year, or next filing |
| `segment` | acceptance of the financial statement filed | next annual filing |

### The rule for LLM-extracted edges

An LLM extracting "who are this company's competitors" from a 2011 10-K **knows
what happened after 2011**. That knowledge must not enter the edge.

- The extractor sees the filing text and nothing else — no ticker lookups, no
  web access, no tool use.
- The prompt does not carry the filing date.
- Extracted names resolve to CIKs only through a company-name index built from
  filings accepted *before* that filing's acceptance time.
- A name that does not resolve is dropped, not guessed.
- The edge's `knowable_at` is the source filing's acceptance time. Never earlier.

An edge that cannot be traced to a specific document accepted before
`knowable_at` does not go in the table.

---

## Prices — resolved 2026-09-10

Resolved by the price adapter in `marketlab/prices/` (delisted securities
included; licensed vendor data, not shipped); see
[`DATA_DEPENDENCIES.md`](DATA_DEPENDENCIES.md). The original note follows.

None of the above is testable without a **point-in-time price series that
includes delisted securities**. A price source containing only currently-listed
tickers makes every backtest survivorship-biased, and the bias points the same
way as the hypothesis: firms that survived did better.

This is the one unresolved dependency and it gates Phase 0. It is a purchasing
decision, not an engineering one.
