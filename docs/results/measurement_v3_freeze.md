# `MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V3` — taxonomy and frozen split

**DEV2 and SCORE2 are drawn and frozen. SCORE2 has not been opened.**
Architecture decision: **deterministic (option A)**, with the repair priority
reordered against the evidence below.

No stock return, price-as-signal or market behaviour was loaded at any point.

---

## 1. The split

`data/derived/measurement_v3_split.json`, seed **20260912**, written before any
filing was opened for its content.

| | |
|---|---|
| corpus | 4,456 documents |
| excluded — V2 gold sample | 72 (both halves) |
| excluded — single-document issuers | 1 |
| eligible | 4,384 documents, 192 issuers |
| **DEV2** | **50 documents, 37 issuers** |
| **SCORE2** | **50 documents, 38 issuers** |
| issuer overlap | **zero, by construction** |

Two changes from V2, both aimed at making the held-out number mean what it
claims.

**Issuers are disjoint.** V2 split documents, and two issuers — Stone Energy
and Abraxas — landed on both sides across five filings. Filings from one issuer
share a template, so repairing the parser against a DEV filing partly repairs
its SCORE twin and the held-out estimate is optimistic by however much that is
worth. Here an issuer belongs wholly to one side.

**The halves are matched.** V2 drew 72 and split at random, so the halves were
balanced on nothing and a held-out drop could not be told apart from a
composition difference. Issuers were allocated alternately within
`(size_class, dominant_hedge)` strata after a seeded shuffle, then documents
drawn to common marginal ceilings, at most 3 per issuer:

| dimension | DEV2 / SCORE2 |
|---|---|
| 10-K / 10-Q | 11 / 13 · 39 / 37 |
| 2007–2010 / 2011–2014 | 23 / 25 · 27 / 25 |
| html simple / medium / complex | 20 / 20 · 14 / 15 · 16 / 15 |
| issuer large / small / unknown | 23 / 24 · 25 / 23 · 2 / 3 |
| coarse hedge quantified | 7 / 10 |

Stratification used byte-level document features (size, `<table` count,
colspan/rowspan density, cp1252 dash count), filing metadata, and the v1
extractor's coarse state. **No disclosure was read and no quantity extracted
before the split was frozen.**

Year was collapsed to two bands rather than eight strata. The filing-generation
toolchain drifted steadily across the window — median `style=` attributes per
filing rose from about 5,000 in 2007 to 18,400 in 2014, measured over a
200-document sample — and 2011 is the midpoint. Eight single-year strata would
have left about six documents each per side, which balances nothing. No inline
XBRL exists in these primary documents: in 2007–2014 the XBRL was filed as
separate exhibits, so that marker separates nothing and was dropped.

**Expected hedge denominator.** Recorded now so it cannot be discovered late.
In V2's held-out set, v1's `QUANTIFIED_HEDGE` flag caught only **10 of the 24**
filings that turned out to carry an adjudicable hedge — the other 14 were
hidden under `EXPLICITLY_UNHEDGED`, `HEDGE_MENTIONED_UNQUANTIFIABLE` and
`NOT_OIL_PRODUCER`. SCORE2 holds 10 coarse-`quantified` filings, so roughly
**24 adjudicable hedges out of 50** is the expectation. If the realised count
is far below that, the hedge gate becomes imprecise and the scoring run must report
that as a limitation rather than treat a narrow pass or fail as decisive.

## 2. Baseline — the frozen V2 parser on DEV2

Parser hash `adf2bce9e5200be82c5cff2d5dc66a4b14f68dd2af321bba533c00e6e70b949a`,
unchanged.

| | QUANTIFIED | UNQUANTIFIABLE | NOT_DISCLOSED | other |
|---|---|---|---|---|
| production | 32 | 9 | 8 | 1 REVIEW_REQUIRED |
| hedge | 16 | **26** | 2 | 3 BASIS_ONLY, 3 EXPLICITLY_UNHEDGED |

## 3. The finding that reorders the work

The scope, written from V2's held-out failures, expected hostile layouts to
dominate — above all "the whole position written inside one cell", which was
seven filings and half the hedge state failures there. **On a
corpus-representative draw that is not what is wrong.**

Taking the 26 DEV2 documents where the parser declined the hedge, and asking
the mechanical question *does any table in this filing contain both an
instrument word and a barrel unit*:

| | count | what it is |
|---|---|---|
| **no oil position anywhere in the filing** | **22 of 26** | a **state-classification** problem |
| a real position present and unread | **4 of 26** | an **extraction** problem |

Twenty of the twenty-two contain a sentence saying so. Geokinetics is the
plainest: *"The Company is not a party to any hedge arrangements, commodity
swap agreement or other derivative financial instruments."* V2 reads that
document, finds the word "hedge", finds no position, and returns
`UNQUANTIFIABLE` — hedging mentioned but nothing quantified — when the filing
has told it the answer outright.

The structural hazards the scope listed turn out to run the **wrong way**:

| signature | present in the 26 failures | present in the 16 successes |
|---|---|---|
| section rows | 35 % | 62 % |
| subtotal rows | 23 % | 62 % |
| deep header stacks | 27 % | 44 % |
| daily-rate columns | 4 % | 25 % |
| multiple as-of dates | 0 % | 25 % |

These are markers of a sophisticated filer with a real schedule, and V2 already
handles them. They are not what is breaking.

This does not contradict the V2 report; it re-weights it. V2's sample was
deliberately enriched — 33 of its 72 documents were selected for complex
collar-and-swap tables and 23 as quantified hedgers — so hostile layouts were
over-represented by construction. Both pictures are true and they answer
different questions: V2's describes hard filings, DEV2's describes the corpus.
The gate is scored on a corpus-representative held-out set, so the corpus view
is the one that governs this work.

## 4. The four genuine extraction failures

Examined individually. All four hold real oil positions.

| filing | layout |
|---|---|
| QRCP 10-Q 2008-03-31 | transposed — `Contract volumes (MMBtu)` is a *row* label, periods run across the columns |
| BreitBurn 10-Q 2010-06-30 | transposed — `Hedged volume (MMBtu/d)` as a row label, years across the columns, oil block beneath the gas block |
| EPEXQ 10-Q 2009-03-31 | position inside the row label — `04/07 Collar 1/1/2009 12/31/2009 $`, under `Crude Oil (2):` |
| W&T Offshore 10-Q 2008-09-30 | commodity in a column, position in the label — `Zero Cost Oil 10/1/2008 12/31/2008` |

So the two classes that matter for extraction are **transposed schedules** and
**positions written into row labels** — two of the scope's six, and in that
order.

## 5. Architecture decision: **deterministic (A)**

The hybrid was proposed for exactly one shape of problem: free text inside a
cell, where a bounded model beats a regex and provenance checking is cheap
because the answer must appear in the fragment it was given. That reasoning
still holds. It just applies to **4 of 50 documents**, two of which are
transposed tables that a model would not help with at all — a transposed
schedule is a geometry problem, not a language one.

Meanwhile **22 of 26** hedge failures need no extraction whatsoever. They need
the parser to distinguish two sentences, and that distinction is not a matter
of model capacity:

- *"The Company is not a party to any hedge arrangements"* — no position exists.
- *"These commodity contracts are **not designated as a hedge**"* — positions
  exist; this is an accounting statement about hedge accounting, and Tengasco
  makes exactly this statement while holding contracts.

A naive negative detector fires on both and would convert a real failure into a
confident wrong answer, which is worse than the silence V2 produces now. This
is a precision problem in a deterministic rule, and it is where the work's one
remaining attempt should go.

Spending that attempt building an LLM pipeline to reach 8 % of the sample,
while 44 % sits behind a state definition, would be misallocating against the
evidence. **Deterministic, and the hybrid is not carried forward.**

If the next repair pass closes the state problem and the transposed/in-label classes and
DEV2 still falls short, the hybrid can be reconsidered on that evidence — but
it would need its own justification, not this one.

## 6. Repair priority for the next pass (not run) — DEV2 only

1. **Distinguish "no oil position" from "unreadable oil position"** (22 of 26).
   Needs a state the frozen machine does not have — a complete derivative
   disclosure containing no oil is not the same as silence, and both differ
   from an unreadable position. V2's report already flagged this as an
   unresolved ambiguity class from Rosetta and Gasco; DEV2 says it is the
   single largest item.
2. **Precision on the negative sentence**, including the "not designated as a
   hedge" trap and non-oil books (a complete gas-only schedule).
3. **Transposed schedules** — periods across the columns, instruments and
   volumes down the rows.
4. **Positions written into row labels.**
5. **Production triage** — 17 of 50 produce nothing. Several are correct
   (Cheniere, CKX Lands and Ivanhoe are not oil producers in the relevant
   sense); the rest need diagnosis. Production is the healthier side and must
   not be regressed.

## 7. Risks

- **The state repair is a precision trap.** Converting silence into a confident
  `EXPLICITLY_UNHEDGED` is only an improvement if it is right; V2's one
  genuinely good property is that it declines rather than fabricates, and that
  must survive.
- **DEV2 may understate hostile layouts relative to SCORE2.** They are matched
  on five dimensions, but not on layout pathology, which cannot be measured
  without reading the filings. A rise in extraction failures on SCORE2 is
  possible and would be a real result.
- **Zero further attempts.** There is no SCORE3, and a gate miss on the hedge
  side stops the fundamental-oil branch.

---

## Session close

- **parser hash:** `adf2bce9e5200be82c5cff2d5dc66a4b14f68dd2af321bba533c00e6e70b949a` — unchanged, no parser code was modified this session
- **documents touched:** 50 DEV2 documents, plus byte-level feature computation over all 4,384 eligible documents
- **SCORE2 opened: NO.** Its 50 accessions and SHA-256s are recorded in the frozen split and have not been read
- **returns:** none, and none permitted
- **held-out attempts remaining:** 1
