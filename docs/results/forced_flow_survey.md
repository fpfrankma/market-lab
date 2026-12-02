# Study B: forced-flow survey and ranked shortlist

**No forward returns were computed. No validation or holdout period was
touched.** This session did a literature and data survey only.

**Verdict: `CONTINUE`.** One candidate is clearly ahead, for reasons that are
mostly about data rather than about the strength of the published effect, and
that distinction is stated explicitly below.

---

## 1. The finding that reorders the priors

The two candidates named as most interesting — index deletion/reconstitution
and spinoffs — come out at opposite ends of the ranking, and neither for the
reason one would guess.

**The index effect is empirically dead, and we have no data for it either.**
Greenwood and Sammon (*Journal of Finance*, April 2025) document that the
abnormal return on S&P 500 addition fell from **7.4 % in the 1990s to under
1 % in the last decade**, and deletions from **−16.1 % in the 1990s to −0.6 %
in the 2010s** — despite indexed assets growing enormously over the same
period. Their explanation is that additions became predictable, so arbitrageurs
front-run the index demand. Russell reconstitution is in the same condition:
the 2007 banding change cut index turnover by design, and the practitioner view
is blunt — "there's no such thing as arbitrage around reconstitution anymore".

That alone would demote both. The data position makes it decisive: **market-lab
holds no index membership of any kind.** Reconstructing Russell
membership would mean rebuilding float-adjusted market-cap ranks and the
banding rules from share counts, which is a substantial project with real
classification error, aimed at an effect the literature says is largely gone.

**So the most intuitive mechanism is the one where the
constraint has been most thoroughly arbitraged.** That is worth sitting with: an
index fund still *must* buy the addition, exactly as the study's premise says —
and the effect vanished anyway, because the forced trade became predictable
enough to be front-run. A binding constraint is necessary for this study's thesis
but plainly not sufficient. **Predictability of the forced trade is what kills
it.** That test should be applied to every candidate from here on, and it is now
the first scoring criterion below.

## 2. Data inventory — what actually constrains this study

| asset | state |
|---|---|
| prices, market cap, corporate actions, security metadata, fundamentals, 8-K event dates | held (licensed vendor data, not shipped) |
| **index membership (S&P, Russell)** | **not held** |
| institutional holdings / 13F | not held, and penalised by the scope |

The unadjusted close matters more than it looks — any constraint that keys on an
actual traded price, such as the $5 institutional and margin threshold, must be
evaluated on the unadjusted price, not a split-adjusted series.

## 3. The distinction that decides what this study may test

The spinoff literature contains **two different claims that are routinely
conflated**, and only one of them belongs in Study B.

**Claim A — long-run outperformance.** Spun-off firms beat benchmarks over one
to three years (Cusatis, Miles & Woolridge 1993; Desai & Jain 1999). The Veld
and Veld-Merkoulova review finds this does *not* survive later, more refined
tests. More importantly for us, the mechanism is neglect or underreaction —
*the market is slow to appreciate the new entity*. **That is an information-
propagation story, not a forced-flow story.** It is the same shape as the
family this program has already tested and closed twice. Study B may not test
it.

**Claim B — mechanical forced selling at distribution.** Shareholders of the
parent receive stock in a smaller company they did not choose to own. Index
funds must sell it if it is not in their index; mandate-constrained holders must
sell if it falls below a size, price or listing threshold; and holders of a
fractional, odd-lot position sell without analysis because the position is too
small to justify the work. None of this is a view about value. **This is the
Study B claim**, it is short-horizon, and it is the one to pursue.

A 2007–2017 study of 249 US voluntary spin-offs reports abnormal returns "of
the same order of magnitude as earlier papers" with sustained significance,
which is the most encouraging modern datapoint available — but it measures
Claim A's territory, not Claim B's, and that limitation must be carried
forward rather than glossed.

**Honest gap: the survey did not find a peer-reviewed paper that isolates the
forced-selling channel in spinoffs with modern data.** The sources describing
it — the distribution-ratio argument, the "wait until 40–50 % of shares have
turned over" heuristic — are practitioner blogs and Forbes columns, not
evidence. Closing that gap is the next step's first job, and if it cannot be
closed, that materially weakens the candidate.

## 4. Why the mechanism has a testable, pre-observable conditioning variable

This is the reason the candidate ranks first rather than merely surviving.

The **distribution ratio** is known before the distribution — 0.5 means half a
share of the child per parent share — and it varies widely between spinoffs.
**At a ratio of 0.01, one child share per hundred parent shares,** a holder of
500 parent shares receives 5 shares of something they have never analysed. That
is precisely the case the forced-selling story says should produce the most
indiscriminate selling.

So the mechanism makes a **cross-sectional prediction that is observable before
the event and is not a return**: dislocation should scale with the fraction of
the holder base that is forced or inclined to sell, for which the distribution
ratio and the child's size relative to the parent are deterministic proxies.
A candidate that merely predicted "spinoffs go up" would be far weaker.

## 5. Feasibility, measured rather than assumed

| check | result |
|---|---|
| spinoff events through 2014-12-31 (development window) | **292** |

Roughly 20 events a year, so this is a small-sample study and the inference
must be built for that from the start. Price-coverage checks on the spinoff
children are vendor-specific and are not reported in this edition.

## 6. Ranked shortlist

Scored on the scope's ten criteria, with **predictability of the forced trade**
promoted to first on the strength of §1.

| # | candidate | mechanism | modern evidence | our data | capacity | verdict |
|---|---|---|---|---|---|---|
| **1** | **post-spinoff forced selling of the child** | strong, and *not* predictable in the way index events are — the forced sellers are dispersed and the timing of their exit is not a published calendar date | mixed; Claim B not directly established | held — 292 dev events | small, which suits a $1k–$100k account | **take to the next step** |
| 2 | price-threshold eligibility crossings (the $5 institutional and margin line) | real constraint, deterministic from the unadjusted close | not surveyed this session | held | small | **second look** — but severe confounding with distress and momentum; the constraint and the bad news arrive together |
| 3 | exchange delisting to OTC | forced selling is documented | the −8 to −9 % appears to be **permanent** repricing for lost liquidity, not a reversible dislocation | held | n/a | **low** — mechanism does not predict reversal, and the tradable side is OTC where a small account faces wide spreads and broker restrictions |
| 4 | merger completion / cash acquisitions | index deletion and arb unwind at completion | heavily mined | completion dates only; announcement dates and deal terms not held | small | **low** — the trade needs deal terms we do not hold |
| 5 | SPAC unit separation | genuinely mechanical | economics are trust-value arbitrage; concentrated in 2020–21 and heavily competed | held | small | **low** |
| 6 | Russell reconstitution | was strong | banding cut turnover from 2007; practitioner consensus that arb is gone | **membership data not held**; float reconstruction is error-prone | — | **drop** |
| 7 | S&P 500 addition / deletion | was the canonical case | **effect gone**: 7.4 % → <1 %, −16.1 % → −0.6 % | **membership data not held** | — | **drop** |

## 7. The risk that would kill candidate 1, named now

**Bid-ask bounce and illiquidity masquerading as forced selling.** A short-
horizon reversal in small, newly listed, thinly traded stocks is exactly what
microstructure noise produces on its own. If the design is not built against
this from the outset it will produce a positive result that means nothing.

Three defences, to be fixed before any return is computed:

1. measure from closing prices with a deliberate gap after the distribution,
   never from the first print;
2. require the effect to **scale with the forced-selling proxy** — the
   distribution ratio and relative size — rather than merely with illiquidity.
   An effect that is flat in the ratio but strong in bid-ask spread is
   microstructure, not forced selling, and must be reported as such;
3. carry a matched non-spinoff control of newly listed small caps.

Defence 2 is the one that matters, and it is only available because the
mechanism supplies a conditioning variable that illiquidity does not predict.

Two further hazards for the record. The practitioner "40–50 % turnover" rule is
a threshold begging to be mined; it will not be used to select an entry.
And survivorship: children that fail or are acquired quickly must be kept, with
delisting returns handled explicitly, since the ones that disappear are unlikely
to be a random sample.

## 8. Family accounting

Everything above is **one family, `MECHANICAL_FLOW`**, with seven development
variants. The family gets **one** validation slot however many of these are
looked at in development. Surveying all seven and promoting whichever backtests
best would be seven draws on one idea with the multiplicity hidden.

---

## Next step (not run) — exactly what to do

1. **Close the evidence gap on Claim B.** Find peer-reviewed work isolating the
   forced-selling channel at spinoff distribution, distinct from long-run
   drift. If none exists, say so plainly — it does not disqualify the candidate,
   but it changes it from "extend a documented effect" to "test an
   undocumented mechanism", and the preregistration must say which.
2. **Second look at candidate 2**, the $5 eligibility threshold, purely to
   establish whether the constraint can be separated from the distress that
   usually accompanies it. If it cannot, drop it and stop carrying it.
3. **Resolve the data semantics of a spinoff record**: which side is the
   parent and which the child, how the related records fit together, and what
   the ratio means when it is absent or greater than 1.
4. **Characterise the 292 events without computing a return**: child size
   relative to parent, first-day float, dollar volume, listing venue, and how
   many are large enough to have been in an index themselves.
5. Do **not** choose entry or exit rules yet, and do not compute returns.

`CONTINUE`.

---

Sources:
[The Disappearing Index Effect, Greenwood & Sammon, Journal of Finance 2025](https://onlinelibrary.wiley.com/doi/10.1111/jofi.13410) ·
[NBER working paper version](https://www.nber.org/system/files/working_papers/w30748/w30748.pdf) ·
[Russell index reconstitutions and short interest](https://www.sciencedirect.com/science/article/abs/pii/S1062976920301265) ·
[Slim pickings for Russell 2000 arbitrageurs](https://www.investmentnews.com/etfs/slim-pickings-for-russell-2000-arbitrageurs/9302) ·
[Firm performance and focus: long-run stock market performance following spinoffs](https://www.sciencedirect.com/science/article/abs/pii/S0304405X9900032X) ·
[Value creation through spin-offs: a review of the empirical evidence](https://onlinelibrary.wiley.com/doi/abs/10.1111/j.1468-2370.2008.00243.x) ·
[Spinoff announcement returns and long-term stock market performance: evidence from the US](https://aaltodoc.aalto.fi/items/2205e355-7665-4f76-94ff-034354473fd6) ·
[Stock spinoffs and indiscriminate selling](https://stockspinoffinvesting.com/stock-spinoffs-and-indiscriminate-selling/) ·
[Delisting and institutional liquidation, Dice Center working paper](https://files.fisher.osu.edu/department-finance/public/2008-06.pdf)
