# `MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V2` — results

**Verdict: STOP. Do not re-extract the corpus.**

The repaired parser reproduces a hand-read figure exactly on 19 of 30 held-out
filings that disclose oil production, and on 3 of 24 that disclose an oil
hedge. The gates frozen before scoring require 95 % state accuracy and under
1 % catastrophic error on both. Production misses; hedge misses by a wide
margin. **No forward return was loaded or examined at any point. Validation
attempts 0 of 5. Holdout attempts 0 of 2.**

---

## 1. What was measured, and why the split matters

Parser repair was developed *against* gold-sample filings, so accuracy on
those filings is in-sample. The 72-document sample was therefore split once,
before adjudication, into 36 **DEV** documents that could be diagnosed and
fixed against and 36 **SCORE** documents that were hand-labelled only. The
parser was frozen — modules hashed to `adf2bce9…` in
`measurement_v2_parser_freeze.json` — before a single SCORE filing was read,
and no change was made to it afterwards.

The two numbers are worth putting side by side, because the gap between them
*is* the finding:

| | DEV (in-sample, 6 adjudicated) | SCORE (held out, 36 adjudicated) |
|---|---|---|
| production state accuracy | 100 % | **80.6 %** |
| production median APE | 0.0 % | 0.0 % |
| production p90 APE | 0.0 % | **46.9 %** |
| production catastrophic (>2×) | 0 | **3 of 24 (12.5 %)** |
| hedge state accuracy | 100 % | **58.8 %** |
| hedge median APE | 0.0 % | **62.9 %** |
| hedge catastrophic | 0 | **4 of 10 (40 %)** |

Every DEV document is perfect because every DEV document was fixed. Reporting
that as parser accuracy would have been straightforwardly false.

## 2. Deliverable 5 — accuracy against the frozen gates

Held-out set, production and hedge scored independently. **No hedge ratio was
computed at any point**: a huge `P` with a tiny `H` gives a perfectly in-range
ratio, which is exactly how v1's gates passed a broken dataset.

| gate | production | result | hedge | result |
|---|---|---|---|---|
| state classification | ≥ 95 % | 80.6 % **FAIL** | ≥ 95 % | 58.8 % **FAIL** |
| median APE | ≤ 5 % | 0.0 % **PASS** | ≤ 10 % | 62.9 % **FAIL** |
| p90 APE | ≤ 20 % | 46.9 % **FAIL** | ≤ 25 % | 143.3 % **FAIL** |
| catastrophic (>2× or <0.5×) | < 1 % | 12.5 % **FAIL** | < 1 % | 40 % **FAIL** |
| unexplained order-of-magnitude | zero | 1 (explained) | zero | 0 |

For comparison, on the same held-out documents **v1** had a median absolute
percentage error of **7,769 %** for production, with 14 of 20 comparable
figures catastrophically wrong. v2's median error is zero. The distribution is
transformed; the tail is not yet controlled.

The failure direction is at least the safe one. Of 30 held-out filings with a
readable production figure the parser declined to answer on 6 and produced a
wrong number on 5; of 24 with a readable hedge it declined on 14 and produced
a wrong number on 6. On the 16 filings where truth is *not* quantifiable it
correctly refused 15 times. The parser is much better at knowing when to say
nothing than at reading an unfamiliar layout.

## 3. Deliverable 6 — before and after

All hand-checked against the filing.

| filing | quantity | v1 | v2 | truth |
|---|---|---|---|---|
| Chesapeake 10-Q Q3-2011 | production | 4,698,000,000 | **21,900,000** | 21,900,000 |
| Chesapeake 10-Q Q3-2011 | hedge | not found | **3,816,000** | 3,816,000 |
| Denbury 10-K FY2007 | production | 134,978,000 | **10,192,625** | 10,192,625 |
| Denbury 10-Q Q1-2008 | production | 313,197 | **2,744,924** | 2,744,924 |
| Denbury 10-Q Q1-2008 | hedge | "unhedged" | **550,000** | 550,000 |
| Denbury 10-Q Q3-2011 | hedge | 176,568 | **26,057,500** | 26,057,500 |
| Encore Acq. 10-K FY2009 | production | 1,124,922,000 | **10,016,000** | 10,016,000 |
| Encore Acq. 10-Q Q2-2008 | hedge | 1,981 | **16,323,270** | 16,323,270 |
| QEP 10-Q Q3-2013 | hedge | not found | **11,000,000** | 11,000,000 |
| Penn Virginia 10-Q Q2-2013 | production | not found | **1,457,104** | 1,457,100 |

Chesapeake's 4.698 billion barrels was $4,698 million of sales revenue, taken
from a row containing the word "oil" and multiplied by a table-wide `mmbbl`
unit. Denbury's 134,978,000 was its proved oil reserve, sitting three rows
below the production figure under a different section heading. Encore's
1,124,922,000 and its 1,981-barrel hedge came from the same table: a
$342,063-thousand derivative fair value read as barrels while every real
position — 11,630 and 8,000 Bbl/day of floors, 3,500 Bbl/day of swaps — was
dropped because the contract year sat in a section row.

Penn Virginia is worth one line of its own: v2 reads 1,457,104 barrels from
the Bbl/day column and the filing's own MBbl column says 1,457.1 MBbl. The two
disclosed figures agree to three parts in a million, which checks the
day-count arithmetic as much as the extraction.

## 4. Deliverable 7 — the ambiguous and hostile disclosure classes

Each of these was found in a held-out filing and is the direct cause of a
scored failure.

**Hedge — the volume is not in a volume column.** Seven of the 36 held-out
filings write the entire position as one line of text inside a single cell:
Unit Corp's `Apr'10 – Dec'10 Crude oil – swap 1,500 Bbl/day`, Plains
Exploration's `Apr - Dec Three-way collars (2) 40,000 Bbls $100.00 Floor with
an $80.00 Limit - Brent`, Energen's `2010 2,988 MBbl $86.30 Bbl NYMEX Swaps`,
PetroQuest's, Warren's. No column holds the number. This single class accounts
for half the hedge state failures.

**Hedge — the schedule is transposed.** Pioneer Southwest puts the periods
across the columns and the instruments down the rows, so "Volume (Bbls per
day)" is a *row* label and Q3 2010 is a column header.

**Hedge — one column, two commodities.** PDC Energy heads a quantity column
`Gas - BBtu, Oil - MBbls` and lets the section decide. Bonanza Creek heads one
`Total Volumes (Bbls/MMBtu per day)`. Cabot puts the unit in a column of its
own beside the number.

**Hedge — which book, as of when.** Filings print, side by side and in the
same shape: the registrant's book and a parent's or a sub-consolidation's
(Encore); the as-of-date book and one updated weeks later (SM Energy's
collars entered through 18 February 2011, Stone Energy's only volume table
dated 11 February 2008, Warren's dated 5 March 2013); an as-of-date block and
a subsequent-event block *inside the same table*, separated by a section row
reading "After March 31, 2011, we entered into the following cash flow
hedges" (Unit Corp); and the registrant's column beside one headed
"Third-party Public Holders of Trust Units" (Whiting). Diamondback's expired
rows are distinguishable only by which fair-value column carries a number.

**Hedge — instrument semantics.** Three-way collars floor only down to a
limit. Short floors and sold calls are recorded in the same columns as
protection but add none. Chesapeake's knockout swaps stop protecting below a
barrier. Whether these count is a judgement, not a parse.

**Production — the concept is not in the row.** Marathon Oil's largest
oil-shaped number is refinery throughput it bought. Its own output is
disclosed as "Liquid hydrocarbons", from which oil cannot be recovered without
a guessed mix, leaving only one segment's synthetic-crude *sales*. EQT and
BreitBurn fold oil into a combined Mcfe or BOE line throughout. MarkWest's
barrels are pipeline throughput; New Concept Energy's business is real estate.

**Production — disclosed only in prose.** Plains Exploration publishes no
production table at all. The only volume in the filing is a sentence: "Oil
sales volumes increased 5.6 MBbls per day to 49.7 MBbls per day in 2012".

**Production — the scale rule has a genuine counter-example.** v2 refuses to
apply a money-shaped scale ("$ in thousands", "in millions, except per share")
to a barrel figure, because Rex Energy's production-and-revenue table is
captioned that way and applying it gave 776,185,000 barrels for a company
producing 776,185. Ultra Petroleum heads a table "Year ended December 31, 2011
(In thousands, except per unit data)" and the scale *does* govern the barrel
row — 1,408 means 1.408 million barrels. The two filings are indistinguishable
by their captions. This one cannot be resolved by a rule about wording.

## 5. Deliverable 8 — how much of the corpus can be automated

On held-out documents, taking agreement within 0.5 % of a hand reading as
success:

| | reproduced exactly | declined to answer | produced a wrong number |
|---|---|---|---|
| production (30 quantifiable filings) | **19 (63 %)** | 6 (20 %) | 5 (17 %) |
| hedge (24 quantifiable filings) | **3 (12.5 %)** | 14 (58 %) | 6 (25 %) |

Widening the tolerance to 20 % changes almost nothing — 19 of 30 and 4 of 24 —
because the errors are not small mis-readings. They are the parser taking a
different number entirely, or none.

Correct refusal is the one strong result: on the 16 filings where no oil
figure is disclosable, v2 agreed 15 times.

Scaled to the 4,456-document corpus, roughly three fifths of production
figures and one eighth of hedge figures would be right, with about a fifth of
production figures wrong rather than absent. A dataset built on that would
have a plausible-looking distribution and would be wrong in a fifth of its
rows, which is the same failure mode as v1 with a smaller error bar.

## 6. Deliverable 10 — the powers-of-ten census

Against adjudicated truth, one order-of-magnitude error survives in the
held-out set: Eagle Rock Energy at **exactly ×1,000**, a table scale applied
to a figure already in barrels. Pioneer Southwest's two production failures
are ×1/181 and ×1/181 — a daily rate never expanded, which is the day-count
signature rather than a power of ten. Nothing else in the held-out set lands
near 10, 100, 365, 1,000, 1,000,000 or 365 × 1,000.

The v1 census on the same documents is the contrast: of 20 comparable
production figures, 14 were catastrophically wrong, with a median error of
7,769 % and clusters at ×1,000 (the default `mbbl` unit) and at arbitrary
ratios (a currency figure substituted for a volume, which produces no clean
multiplier — Chesapeake's ≈214× is not a power of ten because $4,698 million
of revenue bears no fixed relation to 21.9 million barrels).

## 7. Deliverable 9 — proceed or stop

**STOP. Do not re-extract the corpus, and do not preregister
`STANDALONE_EXPOSURE`.**

The charter's condition (§6) for returning to strategy research required gold-sample
production *and* hedge to pass, with catastrophic magnitude errors essentially
eliminated. Production is close on the middle of the distribution and not on
the tail. Hedge is not close.

Two further points bear on any decision to continue.

First, the remaining failures are concentrated and named. Nine classes in §4
account for nearly all of them, and most are mechanical: a volume written in a
row label, a transposed schedule, a subsequent-event block, an expired row.
A further repair round is plausible and would probably move production past
its gate. Whether it moves hedge from 12.5 % to 95 % is a different question,
and the honest answer is that nobody knows until it is tried.

Second — and this constrains any retry — **the held-out set is now spent.**
Having been read, these 36 filings can no longer measure anything. A further
repair round would need a fresh sample drawn from the remaining corpus and
frozen before it is touched. Recycling this one would reproduce the DEV
column of §1: a perfect score that means nothing.

The scale-rule counter-example in §4 is the one finding that is not a matter
of more engineering. Rex Energy and Ultra Petroleum caption their tables
identically and mean different things by it. Some fraction of this corpus is
not mechanically resolvable at all, and that fraction is currently unknown.

## 8. What exists now

- `marketlab/measurement/` — units, tables, production, hedges. 73 fixtures,
  each naming the defect it prevents, including the charter's adversarial period
  test (Q1 = 2, YTD = 4, YTD = 6, annual = 8 → 8, not 20) in both
  total-volume and daily-rate form. Suite 450 passing.
- `scripts/measurement_v2_truth.py` — 42 hand-adjudicated filings as source,
  each recording the cell the figure was read from, so every value is
  auditable against the document.
- The frozen sample, split, parser hash and both score files under
  `data/derived/`.
- The Stage-2 corpus and its extraction are untouched, and remain flagged
  invalid for economic use.
