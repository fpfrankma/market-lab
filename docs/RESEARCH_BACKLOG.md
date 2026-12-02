# Research backlog — hypotheses only, nothing tested

**Committed before reading the completed Phase 1B development output.** No forward
return is computed for anything here. Nothing in this document may alter Phase
1B, which is frozen and running.

---

## The structural point that should govern the whole program

Candidates 1, 2, 3 and 4 are **not four hypotheses. They are one hypothesis
family with four different relationship graphs:**

> an earnings shock at A predicts a delayed response in a related B

FF48 membership, TNIC product similarity, explicit competitor mentions, and
directed customer–supplier links are four ways of drawing the A→B edge. The
returns they generate will be **highly correlated** — many pairs appear in
several graphs — so testing all four and keeping the best is close to four draws
on one idea with the multiplicity hidden.

Candidate 5 (commodity operating leverage) and Candidate 6 (qualitative language)
are genuinely orthogonal: different shock, different mechanism, different data.

**Program implication: test the single best member of the propagation family,
not all of it.** Variants within a family count once against the validation
budget and are reported together.

---

## Candidate 1 — TNIC hidden-peer propagation

**Mechanism.** Conventional classifications place firms by what they *are*; TNIC
places them by what they *sell*, from 10-K product text. Two firms can be close
product-market substitutes while sitting in different SIC codes — and exactly
those relationships are the ones an investor scanning by industry will miss. If
attention is the friction, information should propagate *more slowly* across
non-obvious edges.

**Evidence it existed — corrected.** An earlier draft leaned on a Chinese
A-share study and understated the support. The direct evidence is American,
award-winning, and tests almost exactly our mechanism:

[**Text-Based Industry Momentum**](https://ideas.repec.org/a/cup/jfinqa/v53y2018i06p2355-2388_00.html),
Hoberg & Phillips, *JFQA* 53(6):2355–2388, December 2018 — **JFQA Sharpe Award
for best paper**.

| | |
|---|---|
| hypothesis tested | whether **low-visibility shocks to TNIC peers** explain industry momentum |
| peer construction | 10-K product-description text |
| visibility definition | operationalised as **whether the peer shares a common SIC code**; the paper focuses on links that do *not* |
| headline result | shocks to **less visible** peers generate **"economically large momentum profits"**, **stronger than own-firm momentum variables** |
| contrast | **"more visible traditional SIC-based peers generate only small, short-lived momentum profits"** |
| stated mechanism | **"inattention to economic links of less visible industry peers"** |
| 10-K text sample | **1996–2011** |
| publication | 2018 (SSRN working paper 2504738, c. 2014) |

**Not obtained:** exact monthly magnitudes, t-statistics, holding period,
transaction-cost treatment, post-publication decay evidence. SSRN, Cambridge and
the author's own PDF all refused. Those gaps are real and are not filled with
guesses.

The Chinese A-share result is demoted to corroboration: text momentum 0.0227
(t = 2.27) vs conventional 0.0134 (t = 1.34), **"invisible momentum 50% larger"**,
monthly FF3 alpha t = 1.68 over five reporting periods 2015–2018.

### What in C1 is already known, and what would actually be novel

**Already published, essentially in full.** That hidden-TNIC-peer shocks predict a
firm's returns; that the effect is larger for peers not sharing a SIC code; that
visible SIC peers give only small short-lived effects; and that inattention is the
mechanism. Hoberg & Phillips did this, won a prize for it, and published the peer
data free.

**What would differ in ours.** Theirs uses **peer returns** as the shock — generic
price momentum propagating through hidden links. Ours would use **earnings
announcements**, adding a known information-arrival date, a bounded reaction
window, identifiable economic content, and an exit defined by the peer's own
announcement.

**Honest assessment: a narrow increment on a published result.** Earnings days are
a small subset of the return shocks they already use, so the likeliest outcome is
a lower-powered version of their finding.

And the post-publication survival argument is the **weakest of any candidate
here**. The inefficiency was attributed to inattention to non-obvious links, and
the paper's own contribution was to publish those links and make the data free to
download. Publishing "here are the relationships nobody notices" is the most
direct imaginable way to destroy the friction it documents. Our validation and
holdout both sit entirely after the working paper and publication — the right
test, and a raised prior of decay.

**Failure modes.** Stale vintage applied across a year in which products changed;
the similarity threshold becoming a tuned parameter; "different FF48" being a
classification artifact rather than genuine non-obviousness; 8–10 years of
post-publication decay since 2016–2018.

## Candidate 2 — attention-conditioned propagation

**Mechanism.** If A's release is economically relevant to B and B nonetheless
sees little abnormal trading, the plausible reading is that nobody traded on the
implication. Low attention is then a *precondition* for delayed incorporation,
not a competing predictor.

**Evidence — substantially weaker than an earlier draft claimed.**

**The Friday argument is withdrawn.** DellaVigna & Pollet did report 15% lower
immediate response, 70% higher delayed response and 8% lower volume on Fridays.
But [**Michaely, Rubin & Vedrashko, "Are Friday announcements special? Overcoming
selection bias," *JFE* 122(1):65–85, 2016**](https://www.sciencedirect.com/science/article/abs/pii/S0304405X16300976)
shows those findings are **selection bias**: firms that announce on Fridays get
reduced market responses **on any weekday**, and share common unobserved
characteristics across announcement types — dividends, SEOs, repurchases,
earnings *and* mergers. After correcting for firm heterogeneity they find **no
evidence that investors pay less attention to Friday announcements.**

So "Friday is still Friday in 2024, therefore the friction structurally survives"
is dead as an argument. Worse, **the failure mode it illustrates is the one our
proposed design is most exposed to:** low-abnormal-volume peers may simply be
*different firms*, not attentively-neglected ones. That is the same selection bias
wearing a different costume, and nothing in our specification would distinguish
them by default.

**Pinchuk, characterised accurately.** [Customer
Momentum](https://arxiv.org/pdf/2301.11394) does use supplier abnormal volume
around the customer's earnings announcement as a proxy for attention to the link,
and finds stronger customer momentum among low-attention links. But:

- the pattern appears in **equally weighted portfolios and is absent in
  value-weighted ones** — the paper calls its own evidence **mixed**;
- **customer momentum itself becomes smaller and statistically insignificant in
  the post-discovery sample**, with the VW factor negative 2005–2018.

**And the 2014 customer–supplier paper concludes the predictability is *not
entirely* explained by limited investor attention.** So attention is one channel
among several, not the established mechanism.

What remains: abnormal volume is a **plausible mechanism and a directly usable
measurement idea**. It is *not* validation of a specification that applies it to
FF48 peers.

### Three propositions that must not be conflated

| | proposition | status |
|---|---|---|
| **A** | attention affects the reaction to a firm's **own** earnings | **well established** — DellaVigna–Pollet is exactly this |
| **B** | attention affects **propagation** from A to related B | supported, less firmly — the customer–supplier attention paper, and Hoberg–Phillips' inattention mechanism |
| **C** | **abnormal volume in B specifically identifies whether investors noticed the A→B implication** | **the weakest link, and the one a strategy depends on** |

Evidence for A is not evidence for C. B's abnormal volume rises for many reasons
unrelated to A: its own news, index flows, sector rotation, sympathetic moves. The
customer–supplier paper's use of NAV on the customer's announcement day is the
closest available support for C, and it is one paper on 1,083 hand-matched
relationships.

**Any pre-registration must treat C as an assumption under test, not a
measurement.** A placebo conditioning on B's abnormal volume on an *unrelated*
day would test whether the conditioning carries event-specific information at all.

**This answers the form question from the literature rather than from a
backtest.** Abnormal volume is used as a **conditioning / moderating variable on
an existing propagation effect** — not as a standalone predictor, not as a hard
filter. Any future pre-registration should follow that, and should say so.

### Correction 3 — the relationship-type problem

The event-specific-volume evidence is strongest for **explicit customer–supplier
links**, where the information channel has a direction and a magnitude: a named
customer above 10% of revenue is a quantified dependency, so "did the supplier's
volume move when its customer reported" is a meaningful question.

**FF48 membership has no such property.** Industry members include close
substitutes, weak complements, firms with *opposite* exposures (a refiner and a
producer both sit in Oil), and firms whose only commonality is a SIC range. Asking
"did B's volume move when A reported" presumes a specific A→B implication that
FF48 does not establish exists.

**So FF48 is not obviously precise enough for this interaction, and it should not
be chosen because the data are already here.** Three designs, conceptually, all
correlated variants of one family:

| design | channel precision | data cost | specification freedom |
|---|---|---|---|
| FF48 × event attention | **weakest** — membership implies no direction | none | high |
| TNIC edge × event attention | product-market substitutes, undirected | free, vintaged, ends 2023 | high |
| customer/supplier × event attention | **strongest** — directed and quantified | 10-K parsing, not built | moderate |

The design with the best literature support is the one with the highest data cost,
and the one with free data has the weakest channel. That is an uncomfortable
ranking rather than a convenient one.

**Data.** Price and volume, already held. Zero acquisition cost, trivially
point-in-time, no licensing question — but see the channel problem above.

**Critical caveat.** A conditioning variable needs a base effect to condition.
Phase 1B's base signal failed predictively on its smoke window, so this must be
framed on a **simpler base** — announcer CAR → peer forward return, in the
Cohen–Frazzini/Ramnath form — and **not** as a rescue of the 1B residual.
Conditioning a signal that has no ordering cannot create one.

**Failure modes.** Abnormal volume is itself a volatility proxy, so a low-volume
condition partly selects low-volatility names and the result may be a defensive
tilt; the volume normalisation window becomes a free parameter; Friday/holiday
clustering correlates with month-end and index events.

## Candidate 3 — relationship obscurity

**Not a separate branch. This is the interaction that makes 1 and 2 one test.**

The hypothesis is explicitly *not* "stronger relationship → more
predictability." It is **strong economic link × low investor visibility → slower
diffusion**. The "invisible momentum 50% larger" result and the
fewer-analysts-stronger-effect result are both instances of it.

If tested, visibility must be defined quantitatively and in advance. Candidate
measures, all available: analyst-coverage count, same-vs-different FF48 given
high TNIC similarity, peer abnormal volume, market capitalisation, institutional
ownership. **The obvious trap is building a visibility index with five
components and four thresholds** — which is a multiple-testing engine wearing a
single hypothesis's clothes. One measure, chosen in advance.

## Candidate 4 — directed customer–supplier propagation

**Mechanism.** The most economically explicit edge available: a >10% customer
disclosed in a 10-K is a named, directional, quantified dependency. Direction
should matter — a customer's demand shock hits its supplier's order book far more
mechanically than the reverse.

**Evidence, and the problem with it.** Cohen & Frazzini (2008) is the flagship.
But the follow-up work is unambiguous: **post-discovery the effect loses
statistical significance, and the value-weighted long-short factor ran negative
over 2005–2018.** This project already designated customer momentum as a
*known-dead calibration target* for exactly that reason.

The attention-conditioned version is the live question — the 1,083-relationship
study covers 1983–2011 and finds the effect concentrated where attention is low —
but that is Candidate 2 applied to this graph, not an independent idea.

**Cost.** Requires 10-K major-customer extraction, which does not exist. That is
a substantial parsing project for a graph whose unconditional effect is
documented dead.

**Recommendation: do not build the parser on this rationale alone.** If the
attention-conditioned propagation test succeeds on the free FF48/TNIC graph, the
directed graph becomes a justified extension. Sequence matters.

## Candidate 5 — oil-price exposure and delayed earnings repricing

**Corrected: this was scored 2/5 on evidence and that was wrong.**

[**Moore & Velikov, "Oil Price Exposure and the Cross-Section of Stock Returns,"
*Review of Asset Pricing Studies* 14(2):274–309, June
2024**](https://academic.oup.com/raps/article-abstract/14/2/274/7484678).

> "Equity investors are slow to process information about how current oil price
> changes affect future earnings announcements. Stock prices respond to lagged
> quarterly oil price changes when firms start announcing earnings in the next
> quarter."

| | |
|---|---|
| strategy performance | **annualised Sharpe ≈ 0.50** |
| stronger when | after **large absolute oil moves**, in recessions/bear markets, during **peak earnings season** |
| mechanism | **limited attention**, explicitly **not** risk-factor exposure |
| robustness | "survives several robustness tests" |
| working paper | SSRN 3164353, **2018** |

### The estimator, read from the authors' public replication code

[github.com/velikov-mihail/Moore-Velikov](https://github.com/velikov-mihail/Moore-Velikov),
MATLAB, built on the Novy-Marx & Velikov *Assaying Anomalies* toolkit — which
matters, because those authors are the transaction-cost-in-anomalies authors.

From `makeCommodityBetas.m`, `makeWghtFctn.m` and `makePredictedCAR.m`:

1. **`wCAR3`** — a 3-day earnings-announcement abnormal return, aggregated across
   a firm's **industry peers** and weighted by **1/(days since quarter start)²**,
   so early announcers in the quarter dominate.
2. **`commodityBeta`** — OLS slope of `wCAR3` on **lagged quarterly oil price
   changes**, rolling, quarter-end observations only, with a minimum-quarters
   requirement.
3. **`predictedCAR = commodityBeta × this quarter's oil price change`**.
4. Cross-sectional sort on `predictedCAR`.
5. Oil prices come **from FRED** (`make_oil_prices.m`) — free and redistributable.

**Two observations that change the assessment materially.**

First, **the published exposure is not a crude stock-price beta to oil.** It is the
beta of the firm's *earnings-announcement abnormal return* to oil — already an
earnings-channel estimator. So "replace price beta with fundamental exposure" is a
smaller increment than it first appears, and must be argued against what they
actually did.

Second, and more useful: **`predictedCAR` is `loading × shock` with no observed
response subtracted.** It forecasts an *upcoming* earnings reaction. Phase 1B's
signal was `expected − observed`, a residual — and residuals of estimated
quantities select extreme noise at both tails, which is exactly the U-shape 1B
produced. **The published construction avoids the failure mode that killed 1B by
design, not by luck.**

**Data we would need, and whether we have it:** oil prices — FRED, free.
Earnings announcement dates — held (licensed vendor data, not shipped). Daily
returns and abnormal returns — held. Industry — FF48 from SIC, held. Fiscal-quarter alignment —
approximable from event dates; Compustat `FQTR`/`RDQ` exactly is **not** held.
**No paid dataset beyond the existing licensed vendor subscription.**

**Novelty — the honest problem.** The working paper is from 2018, so 2018–2024 is
the only genuinely post-publication window, and our holdout is 2020–2024. A
straight reproduction is a *replication*, not a discovery, and should consume no
validation budget — it belongs in the calibration track alongside IndRetBig.

**What a genuinely novel extension would be:** replace the statistically estimated
`commodityBeta` with a **point-in-time fundamentally estimated exposure** from
filings — production mix, realised price, hedge book, lifting cost, reserve life.
The research question becomes *does fundamentally measured exposure beat the
market's statistical proxy for exposure* — which is a different question from the
paper's, and one the paper cannot answer. That requires 10-K parsing and should be
committed to only after the reproduction works.

**Failure modes.** Oil has strong regime structure, so a rolling beta is unstable
across 2008 and 2014–16; quarterly frequency means few effective observations;
energy names carry the worst spreads in our cost model; and the published Sharpe
of 0.50 is a long-short gross figure whose long-only, cost-laden, small-account
version may be much smaller.

## Candidate 6 — qualitative earnings language ("slow language")

**Mechanism.** Quantitative surprise is priced in minutes; tone, hedging,
wording changes from the prior quarter, and evasiveness in Q&A plausibly are
not. This is where a language model has a real comparative advantage: deterministic code
handles prices and statistics, the model converts unstructured language into
predefined structured variables that go through the identical backtest as any
other feature.

**Evidence — real but very new.** LLM embeddings of transcripts outperform
TF-IDF benchmarks on risk-adjusted performance; **textual change across
consecutive transcripts carries incremental predictability**; Koijen & Levy
(2026) build a real-time out-of-sample benchmark on 1,849 Q4-2025 announcements.

**The blockers are data and novelty, not mechanism.**
- Transcripts are licensed. No source is established. **No scraping.**
- The literature is 2025–2026, so there is no post-publication decay evidence
  either way — and the crowding risk is the opposite of the usual one: everyone
  is running this *now*.
- Look-ahead is acute: an LLM asked about a 2015 call knows 2016.

**Classification: later stage.** Not because the idea is weak — it may be the
most interesting use of the model in the whole project — but because it is a
data-acquisition project before it is a research project, and this program has
already demonstrated that the apparatus is where the bugs live.

---

## Ranking

Scores 1–5; higher is better, so "arbitrage risk" is scored inverted (5 = least
likely already arbitraged).

| | C1 TNIC | C2 attention | C5 **oil** | C4 cust/supp | C6 language |
|---|---|---|---|---|---|
| economic mechanism | 4 | 3 | **5** | 4 | 3 |
| direct empirical support | **5** | 2 | **5** | 3 | 2 |
| post-publication evidence | 1 | **1** | 3 | 1 (dead) | 0 (too new) |
| novelty available to us | 2 | 4 | 3 | 3 | **5** |
| data cleanliness / point-in-time | **5** | **5** | **5** | 4 | 2 |
| execution-cost burden | 3 | 3 | 2 | 3 | 3 |
| small-account capacity | 4 | **5** | 3 | 3 | 3 |
| **low specification freedom** | 2 | **1** | **5** | 2 | 1 |
| unique language-model contribution | 2 | 1 | 3 | 3 | **5** |
| **total** | **28** | **25** | **34** | **26** | **24** |

C3 is the C1×C2 interaction, not a separate row.

**What moved, and why.**

- **C2 falls from 37 to 25.** Its two supporting pillars were the Friday
  experiment (now attributed to selection bias) and Pinchuk's attention split
  (EW-only, self-described as mixed, on an anomaly that is itself dead
  post-discovery). Its survival argument was the Friday one. And it scores worst
  on specification freedom: before any signal exists we must choose an abnormal-
  volume window, a normalisation, a threshold or interaction form, and a way to
  separate "low attention to A→B" from "B is a low-volume stock" — while the
  relationship channel (FF48) is the weakest of the three available.
- **C1 falls from 32 to 28** on the post-publication row, unchanged in substance:
  strong evidence, weak residual opportunity.
- **C5 rises from 26 to 34.** Peer-reviewed 2024, Sharpe 0.50, explicitly not
  risk-driven, mechanism physically causal — oil changes firms' economics, it does
  not merely co-move — and **the estimator is fully specified in the authors' public
  replication code**, which is why it scores 5 on specification freedom where
  everything else scores 1 or 2. Almost nothing is left to our discretion.

## Post-publication-decay record

| | original sample end | published | our dev period post-pub? | post-pub persistence shown? |
|---|---|---|---|---|
| C1 TNIC hidden peers | **2011** | 2018 (WP ~2014) | dev 2004–14 mostly **pre**; val + holdout **fully post** | **not found** |
| C2 attention (own-firm, A) | ~2004 | 2009 | dev fully post | yes, widely replicated |
| C2 attention (propagation, B/C) | **2011** | 2014 | dev partly post | **not found** |
| C4 customer–supplier | 2004 | 2008 | dev fully post | **yes — documented DEAD**, VW factor negative 2005–18 |
| C5 commodity leverage | n/a | n/a | n/a | continuously modelled by the industry |
| C6 language | 2025 | 2025–26 | dev entirely **pre** | too new to know |

The only row with *affirmative* post-publication evidence is C4, and it says the
effect died. Everything else is unknown — which is a reason for humility about all
of them, not a reason to prefer the unmeasured ones.

## Recommended top three — not to be tested without approval

**1. Attention-conditioned propagation (C2), on the existing FF48 graph.**
The base effect is the documented Ramnath/Cohen–Frazzini form, not the 1B
residual. Abnormal volume enters as a conditioning variable because that is how
the literature uses it. Costs nothing to run, needs no new data, is trivially
point-in-time, and the pipeline already exists. **If the free version fails,
every graph-refinement idea above is worth less.**

**2. TNIC hidden peers (C1 × C3).** The natural second step and the one with the
best data property in the document — annual vintages from filing text. Run only
after C2, and specified as a *refinement of the same family*, counting once.

**3. Commodity operating leverage (C5).** Recommended for **diversification, not
expected return**. If the propagation family dies, this is the only thing left
that is not a variant of it.

C6 stays queued pending a lawful transcript source. C4 stays queued pending C2's
outcome.

---

## Validation-budget and multiple-testing policy

### Why a threshold is not a budget

An earlier draft argued that t > 3.0 is p ≈ 0.0027, so at family-wise α = 0.05 the
program could afford ~18 independent tests. **That reasoning is withdrawn.** It is
wrong three ways:

1. **The tests are not independent.** Variants share a universe, a cost model, an
   event set and mostly the same pairs. Bonferroni arithmetic on correlated tests
   bounds nothing.
2. **The search is adaptive.** Each specification is informed by the previous
   failure — a form of selection no fixed count captures.
3. **The 3.0 hurdle is already spent.** Harvey, Liu & Zhu propose t > 3.0
   *because the literature has already searched hundreds of factors and
   correlated specifications*. It is a haircut for the profession's prior mining,
   not an allowance we may draw against for our own.

**t > 3.0 is a conservative minimum evidence hurdle and nothing more — not a
licence for a fixed number of discoveries.** The real protections are the ledger
and the untouched validation and holdout sets, which cannot be re-spent.

### Policy

**Development (2004-08-23 → 2014-12-31)** — exploratory, but **every economically
distinct return-producing specification is logged**. No hidden unlimited search.
Every return-producing run gets a `research_trial_id`; the ledger counts families
proposed, variants evaluated, parameterisations whose forward returns were
examined, failures and successes.

Bugs and correctness fixes do **not** count as new economic tests when they
restore a previously frozen definition — the leave-one-out benchmark rewrite, the
NaN-sentinel fix and the inference correction are all in that category.

These **do** count: changing a lookback because returns looked poor; changing a
signal transformation; switching top quintile to top decile; changing the holding
period after seeing results; and trying FF48, TNIC, customers, suppliers and
competitors then keeping the winner.

**Validation (2015-01-01 → 2019-12-31) — 5 family attempts is an absolute
maximum, not a target. Prefer fewer.** One attempt per *family*, not per variant,
and the candidate must be **frozen before validation is opened**.

A family earns its attempt only by meeting **all ten** on development:

1. structurally valid — signal varies where it must; causality assertions pass
2. economically interpretable, mechanism stated in advance
3. predetermined signal direction
4. sensible monotonic / ranking behaviour where applicable
5. **positive gross** excess return
6. **positive net** excess return under the frozen cost model
7. date-level HAC **t > 3.0**
8. preregistered placebos behave as expected
9. result **not concentrated in a tiny period or a handful of securities**
10. **no unresolved correctness or data-quality issue** could plausibly explain it

A family that fails validation is closed. **It does not get a second attempt with
a modified specification** — that would be using validation as a second
development set, which is the exact failure this policy exists to prevent.

**Holdout (2020-01-01 → 2024-12-31) — 2 attempts ever is an absolute maximum,
and passing validation does not by itself open it.** Before one of the two
lifetime attempts is spent, require: development PASS; validation PASS; **same
sign and same economic mechanism across both**; no major parameter instability;
realistic capacity at the intended account size; a frozen implementation pinned to
a git SHA; and the final portfolio simulation already defined.

The holdout is the final examination, not another research dataset.

### Accounting rules

- Every hypothesis gets a ledger row before any return is computed, including
  whether it was proposed **before or after** seeing which results.
- **Failures are never deleted.** The count of tested families is the
  denominator of any eventual claim.
- Every row carries both `family_id` and `variant_id`, e.g.
  `PROPAGATION / FF48_ATTENTION`, `PROPAGATION / TNIC_HIDDEN_PEERS`,
  `PROPAGATION / CUSTOMER_SUPPLIER`. They consume one validation slot
  collectively, and **the write-up must disclose how many development variants
  competed for that slot.**
- **Post-publication-decay record, required for every literature-derived
  candidate:** original sample end, publication year, how much of our development
  period is post-publication, and whether post-publication persistence has been
  shown anywhere. **Post-publication evidence outweighs original-paper magnitude
  when ranking candidates for actual trading.** Enormous pre-publication returns
  with nothing after are academically interesting and useless here.
- Any eventual write-up states: families tested, variants run, validation
  attempts used, holdout attempts used. A t-statistic without those four numbers
  is not interpretable.

---

## Compute-scaling assessment for the top three

Universe ~7,000–10,000 securities, ~6,300 sessions over 25 years. The Phase 1
stall was **algorithmic complexity, not capacity** — O(members²) benchmark
recomputation — and nothing here needs new hardware.

**Rolling sufficient statistics, for any covariance/beta-like relationship.**
Maintain `N, ΣA, ΣB, ΣA², ΣAB` per pair and update incrementally; a slope is then
`(N·ΣAB − ΣA·ΣB) / (N·ΣA² − (ΣA)²)` in constant time per update, with no rescan
of history. Phase 1B recomputes a 20-event slope per (announcer, peer, event) —
correct but O(events × peers × lookback). Sufficient statistics make it
O(events × peers).

| | C2 attention | C1 TNIC hidden peers | C5 commodity |
|---|---|---|---|
| new data | none | TNIC ~1–3 GB zipped, 1989–2023 | EIA API, < 100 MB |
| relationship store | none (FF48 membership) | **sparse top-K neighbours, K ≈ 50** — never the dense 10⁴×10⁴ | per-firm scalars |
| RAM | ~2–3 GB (existing daily panel) | + ~0.5 GB for the sparse graph | ~2 GB |
| disk | existing 5.7 GB vendor | + ~5 GB extracted TNIC | + negligible |
| time complexity | O(events × peers) | O(events × K), K ≈ 50 — **cheaper than FF48**, where a large industry has 500+ members | O(firms × months) |
| expected runtime | **2–5 min** development | 5–15 min | minutes |

The TNIC version is *less* expensive than the FF48 version, because top-K
neighbours bound the peer count where industry membership does not.

**Two changes worth making before the next strategy, both already indicated by
Phase 1B:** convert the vendor CSVs to Parquet once (the daily price file is
re-parsed on every run, costing ~3 minutes per invocation), and keep the
per-candidate record as columnar arrays rather than a list of dicts — Phase 1B
holds ~2M dicts, which is the bulk of its RAM.

---

## Recorded methodological risk — not a Phase 1B fix

A residual signal of the form `expected response − observed response` can become
mechanically extreme when the peer has large idiosyncratic volatility, because
both terms scale with volatility. The Phase 1B 2004–2008 Q1/Q5 U-shape is
**consistent with** this and **does not demonstrate it**; no control in that run
tests it, and asserting it as the explanation would repeat an error already made
once in this project with short-term reversal.

Relevant literature for any *future, independently preregistered* estimator:

- **Errors-in-variables attenuation** — a noisily measured regressor attenuates
  its slope in proportion to its signal-to-noise ratio. A 20-observation pairwise
  beta is a noisy regressor.
- **Vasicek (1973) and Blume (1975) beta shrinkage** — the established
  adjustments, developed for market betas and directly analogous for pairwise
  betas.
- **Covariance shrinkage** — the sample covariance matrix is a notoriously noisy
  high-dimensional estimate; recent work finds contemporary shrinkage still
  retains material estimation error.
- **Standardising the residual** by the peer's own return volatility, which is the
  obvious candidate fix for the U-shape and therefore the one most in need of
  being preregistered rather than discovered.

**None of these may be applied to Phase 1B.** If the U-shape is to be explained,
it is explained by a test, in a separate preregistered experiment, with the
volatility hypothesis stated in advance.
