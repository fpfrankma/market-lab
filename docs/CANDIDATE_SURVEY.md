# Candidate survey (literature only)

Ranked candidate pipeline. **No returns were computed and no strategy code was
touched.** Ten candidates, ranked by fit to this programme rather than by
literature prestige; where those two disagree the disagreement is stated.

Confidence is marked per candidate: **[verified]** means the citation and the
headline result were checked against sources during the survey; **[memory]**
means it is recalled and must be verified before any preregistration rests on
it.

---

## Three findings that should change how candidates are weighted

**1. Most well-evidenced niche anomalies are short-side, and a small
long-only account cannot short them.** Comment letters, late-filing notices, auditor
resignations, going-concern opinions and most accounting-red-flag signals all
predict *negative* returns. Realising them requires borrowing micro-cap shares,
which for a $1k–$100k retail account is usually unavailable, expensive, or
recallable at the worst moment. A long-side candidate with half the documented
alpha is worth more here than a short-side candidate with twice as much.
Short-side signals are still valuable — as **exclusion screens** on a long
book, which costs nothing and needs no borrow.

**2. EDGAR-native candidates are far cheaper than they look.** The index
enumerator, throttled client with a declared identity, acceptance-timestamp
parsing and SHA-256 manifest already exist and are proven over a 4,456-document
download and a Form 4 pipeline. A candidate whose event is a filing type is
mostly a query; a candidate needing a new vendor is a project. This asymmetry
is large enough to outrank a modest difference in expected alpha.

**3. Anything requiring semantic extraction from filing prose should be
discounted hard, on this codebase's own evidence.** The measurement V2 parser reached
100 % in-sample and 58.8 % hedge state accuracy held out. That is a measured
failure rate for "read a number out of a filing", in this repository, with
serious engineering applied. Candidates whose primary signal is a *filing-type
occurrence* or a *number from a structured vendor table* are in a different
risk class from candidates whose primary signal must be classified out of text.

---

## Ranking

| # | candidate | family | side | mechanism class | data | evidence |
|---|---|---|---|---|---|---|
| 1 | Dual-class share-class relative value | `SHARE_CLASS` | long-only implementable | segmentation between investor groups | **on disk** | thin on returns |
| 2 | Schedule 13D activist stake filings | `BLOCKHOLDER` ⚠ | long | asymmetric information + intervention | EDGAR | strong |
| 3 | SEC comment letter publication | `REGULATORY_DISCLOSURE` | short / screen | regulatory mechanics + low attention | EDGAR | good |
| 4 | Post-Chapter-11 emerged equity | `NEGLECT` | long | forced institutional non-holding | EDGAR + licensed vendor data | old |
| 5 | NT 10-K / NT 10-Q late-filing notice | `REGULATORY_DISCLOSURE` | short / screen | regulatory mechanics | EDGAR | good |
| 6 | Closed-end fund discount | `SEGMENTATION` | long | segmented demand, arbitrage cost | **needs NAV** | strong but old |
| 7 | Reg SHO threshold list / fails-to-deliver | `SHORT_CONSTRAINT` | long | costly shorting | SEC + exchange | contested |
| 8 | Auditor resignation (8-K Item 4.01) | `REGULATORY_DISCLOSURE` | short / screen | accounting mechanics | EDGAR | moderate |
| 9 | Earnings announcement premium | `ATTENTION` | long | attention / risk around scheduled dates | on disk | **decaying** |
| 10 | Same-calendar-month seasonality | `SEASONALITY` | long | unexplained | on disk | weak |

⚠ = family-collision risk requiring a family ruling before activation.

---

## 1. Dual-class share-class relative value

**Mechanism.** A single issuer's cash flows, two prices. The spread between a
voting and a non-voting class is set by who is allowed and able to buy each:
index funds track whichever class is in the index, some mandates exclude
non-voting shares outright, and the classes cannot be arbitraged into
convergence without borrowing the rich class and holding through an uncertain
corporate event. That is segmentation plus arbitrage cost — not investor
ignorance — and neither goes away on publication.

| field | value |
|---|---|
| original work | voting-premium literature: Zingales (1995), Nenova (2003); dual-class governance: Gompers, Ishii & Metrick (2010) **[memory — verify]** |
| sample periods | 1980s–2000s in the founding papers |
| replication | the *existence* of a voting premium replicates widely and internationally; the **tradability of the spread is much less studied** |
| post-publication | the constraint is structural, so decay is less likely than for an information anomaly; unverified directly |
| expected gross alpha | unknown — this is the honest gap |
| turnover | low; the signal is a slow-moving relative valuation |
| data cost | **zero.** no new data needed (licensed vendor data, not shipped) |
| capacity | very small — exactly the target |
| point-in-time difficulty | moderate: class pairs must be linked as of date from point-in-time metadata, the same requirement behind the Stage-1 SIC back-roll |
| implementation ambiguity | moderate: matching classes, handling unifications, splits and differing dividends |
| infrastructure | the existing price, market-cap and corporate-action pipeline |

**Why it ranks first:** it is the only candidate that is long-only
implementable, needs no new data, has a mechanism that publication cannot
remove, and collides with no active family. **Its weakness is real and should
not be glossed:** of the top three it has the thinnest direct evidence that the
spread *predicts relative returns*. A second survey pass should establish that first, and
kill it quickly if the literature says the spread is a stable premium rather
than a predictable one.

## 2. Schedule 13D activist stake filings ⚠

**Mechanism.** An investor crossing 5 % with intent to influence must file
within a deadline. The filing is a hard, timestamped, public event carrying
private information plus a credible commitment to intervene.

| field | value |
|---|---|
| original work | Brav, Jiang, Partnoy & Thomas (2008), *The Returns to Hedge Fund Activism* **[verified]** |
| sample period | 2001–2006 |
| replication | widely replicated, including internationally **[verified]** |
| headline result | ≈ **7.2 % abnormal return over (−20, +20)**; ≈ 2 % on filing day and the day after; the drift continues to +20 **[verified]** |
| post-publication | Bebchuk, Brav & Jiang (2015) find **no long-run reversal** — the gains persist rather than unwind **[verified]**. I did **not** find a clean post-2015 study of whether the *announcement* return has decayed; filing activity is documented as declining, which suggests crowding **[verified]** |
| tradable portion | only the post-filing part. Much of the 7.2 % accrues before the filing, during accumulation, and is unavailable |
| turnover | low — event-driven, ~1–3 month horizon |
| data cost | zero beyond compute. `SC 13D` is an EDGAR form type reachable by the existing index enumerator |
| capacity | moderate; targets skew small but not micro |
| point-in-time difficulty | **low** — this is the candidate's best feature. Acceptance timestamp, hard form type, objective 5 % threshold |
| implementation ambiguity | low-moderate: distinguishing genuine activists from passive 13G converts and from 13D filings by insiders or acquirers |
| infrastructure | the Form 4 pipeline is the same machinery |

**⚠ Family-collision risk, to be ruled on before any activation.** Study A
(insider) is `INSIDER / OPPORTUNISTIC_CLUSTER`. Both are "an
informed party's stake becomes public through an SEC filing; does the market
underreact?" The agents differ (outside blockholder versus corporate insider)
and so do the mechanisms (intervention versus private information), which is a
real argument for separate families — but it is exactly the kind of argument
that, if wrong, produces two draws on one idea. **Do not activate this without
a ruling.**

**Structural break:** the SEC shortened the 13D deadline from 10 days to 5
business days effective 2024 **[memory — verify]**. That sits inside the
2020–2024 holdout window and would change both the run-up and the drift.

## 3. SEC comment letter publication

**Mechanism.** The SEC reviews filings and sends comment letters. Letter and
reply are published on EDGAR roughly 20 business days after the review closes —
a hard, observable date, attached to an event most investors never look at.

| field | value |
|---|---|
| original work | Dechow, Lawrence & Ryans, *SEC Comment Letters and Insider Sales*; Ryans, *Textual Classification of SEC Comment Letters*, Review of Accounting Studies **[verified]**; Bozanic, Dietrich & Johnson (2017), J. Acc. & Public Policy **[verified]** |
| sample period | EDGAR publishes comment letters from August 2004 |
| headline result | small negative return at release and a **negative drift of 1–5 % over the following ~50 days**; textual signals predict negative returns over 3 and 90 days **[verified]** |
| replication | multiple independent papers; an active literature |
| post-publication | not established; the letters remain obscure, which is the source of the effect |
| turnover | low-moderate |
| data cost | zero. Form types `UPLOAD` (the SEC's letter) and `CORRESP` (the reply) |
| capacity | small; effects concentrate in smaller filers |
| point-in-time difficulty | low for *occurrence*; the publication date is the knowable date and the underlying review is not public before it |
| implementation ambiguity | **high if the signal needs text classification** — Ryans' result rests on Naive Bayes over letter text. A deterministic version (letter occurred, letter count, review duration, filer size) is much weaker but much safer |
| infrastructure | EDGAR machinery present |

**Short-side.** Best used as an **exclusion screen** on a long book rather than
as a standalone short. See finding 1 and finding 3 above — this is precisely
the candidate where semantic extraction risk bites.

## 4. Post-Chapter-11 emerged equity

**Mechanism.** Newly emerged reorganised equities are orphaned: no index
membership, no analyst coverage, many funds prohibited from holding them, and
the shares are distributed to creditors who did not want equity and sell it.
That is forced non-holding plus forced supply.

| field | value |
|---|---|
| original work | Eberhart, Altman & Aggarwal (1999), *The Equity Performance of Firms Emerging from Bankruptcy*, Journal of Finance **[memory — verify]** |
| sample period | roughly 1980–1993 **[memory]** |
| headline result | large positive abnormal returns over ~200 days post-emergence **[memory — verify]** |
| replication | thin and dated; modern replication unclear |
| post-publication | unknown; the constraint is structural so persistence is plausible |
| turnover | low |
| data cost | zero-ish: 8-K Item 1.03 and plan-of-reorganisation filings in EDGAR, plus licensed vendor corporate-action and delisting data (not shipped) |
| capacity | very small |
| point-in-time difficulty | **high.** Linking the pre-bankruptcy ticker to the post-emergence entity, and getting the emergence date right, is exactly the kind of identity problem that breaks silently |
| implementation ambiguity | high |
| infrastructure | partial |

Long-side and genuinely neglected, which is why it ranks this high despite an
old and thin evidence base. A second survey pass should check modern replication before
anything else.

## 5. NT 10-K / NT 10-Q late-filing notification

**Mechanism.** Rule 12b-25 forces a company that will miss a reporting deadline
to say so, on Form NT, within one business day. A hard date, an objective
trigger, and a filing nobody reads.

| field | value |
|---|---|
| original work | Bartov & Konchitchki, *Capital Market Consequences of Filing Late 10-Qs and 10-Ks* / *SEC Filings, Regulatory Deadlines, and Capital Market Consequences* **[verified]** |
| headline result | negative reaction and **continued negative drift in the months after the NT filing**; the reaction is significantly larger for NT 10-Q than NT 10-K; accounting-reason delays drive the NT 10-Q effect; ROA is significantly negative in the NT period and the next two quarters **[verified]** |
| replication | supported across several papers |
| post-publication | unknown |
| turnover | low |
| data cost | zero — `NT 10-K` / `NT 10-Q` are form types |
| capacity | small |
| point-in-time difficulty | **very low.** Among the cleanest signals in this backlog |
| implementation ambiguity | low for occurrence; moderate if the reason for delay must be classified |
| infrastructure | EDGAR machinery present |

Short-side. **Its highest-value use is almost certainly as a free exclusion
screen for whatever long strategy eventually reaches validation**, not as a
standalone study.

## 6. Closed-end fund discount

**Mechanism.** A CEF's price and its NAV are set by different buyers. Discounts
persist because arbitrage requires either an activist campaign or an
open-ending event. Classic segmentation.

| field | value |
|---|---|
| original work | Lee, Shleifer & Thaler (1991) and the long closed-end fund puzzle literature **[memory — verify]** |
| replication | the discount's existence and mean reversion are heavily documented |
| post-publication | discounts persist; the *tradability* is limited by the same costs that sustain them |
| turnover | low |
| data cost | **real.** No NAV series is held. NAV history must come from N-PORT (2019 onward only), N-CEN, or fund websites |
| capacity | small |
| point-in-time difficulty | moderate-high — NAV as-of-date and its reporting lag are the whole problem |
| implementation ambiguity | moderate |
| infrastructure | prices yes, NAV no |

Ranked below the EDGAR-native candidates purely on data cost. If a free
historical NAV source exists, it moves up sharply.

## 7. Reg SHO threshold list / fails-to-deliver

| field | value |
|---|---|
| original work | Boulton & Braga-Alves (2012); Autore, Boulton & Braga-Alves (2015) **[verified]** |
| headline result | stocks appearing on the Reg SHO threshold list earn **positive** abnormal returns **[verified]** |
| replication | **contested** — other work rejects the claim that FTD stocks are overpriced and argues FTDs reflect *non-binding* constraints **[verified]** |
| post-publication | Rule 204 (September 2008) sharply tightened close-out requirements, a structural break that plausibly removed most of the effect |
| data cost | SEC publishes FTD files free; **historical daily threshold lists are the hard part** |
| capacity | small |
| point-in-time difficulty | high |
| infrastructure | none |

Long-side, but contested evidence plus a known structural break plus awkward
historical data. Included for completeness rather than enthusiasm.

## 8. Auditor resignation and dismissal (8-K Item 4.01)

Accounting mechanics, EDGAR-native, an objective item code, low attention,
short-side. Literature exists but it was not verified in this survey
**[memory]**. Same screen logic as candidates 3 and 5; three short-side
regulatory-disclosure signals should be treated as **one family** if any is
ever pursued.

## 9. Earnings announcement premium

| field | value |
|---|---|
| original work | Frazzini & Lamont (2007), NBER w13090 **[verified]**; Barber, De George, Lehavy & Trueman (2013) international **[verified]** |
| headline result | prices rise around *scheduled* announcement dates; tied to volume and small-investor buying **[verified]** |
| post-publication | **there is a paper titled "The Disappearing Earnings Announcement Premium"** **[verified]**. That alone is enough to rank it here |
| data cost | zero — licensed vendor data already held (not shipped) |
| capacity | small-cap tilted |

Distinct from PEAD — it conditions on the *date*, not the surprise — but the
decay evidence is disqualifying unless a second pass finds the decay is confined to
large caps.

## 10. Same-calendar-month return seasonality

Heston & Sadka (2008) **[memory]**. Free data, trivially implementable, and
the single most likely candidate on this list to be a data-mining artefact. Kept
on the backlog only so that it is on the record as considered and deprioritised.

---

## Deliberately excluded

| idea | why excluded |
|---|---|
| tax-loss selling / turn-of-year micro-cap | the mechanism is calendar-driven forced-ish selling — almost certainly inside `MECHANICAL_FLOW`. Needs a family ruling before it could be surveyed further |
| IPO lockup expiry, reverse splits, listing-deficiency notices, index migration | `MECHANICAL_FLOW` — Study B's family |
| short interest, days-to-cover | short-side, and needs a FINRA ingest we do not have |
| options-implied signals (volatility spread, skew, put-call ratio) | no options data, and no cheap source |
| accruals, net operating assets, net share issuance | value/quality family and heavily arbitraged |
| analyst-coverage-based signals | needs I/B/E/S; expensive |
| SPAC arbitrage | the securities barely exist before 2015, so development through 2014 is impossible and almost all history sits in the holdout window |
| ADR–ordinary parity | needs foreign prices and FX; no source on disk |

---

## Recommendation

**Activate nothing now.** The survey may recommend at most one candidate to
replace a **stopped** study, and none was stopped: Study C is *blocked* on
Study D, not closed; Study E is dormant by design; A, B and D were active.
Adding a fifth active study would buy parallelism with the one currency this
programme is trying to conserve: validation attempts.

**Designated successor, if Study D returns `STOP` and `FUNDAMENTAL_OIL`
closes: candidate 1, dual-class share-class relative value.** It is long-only
implementable by a small account, needs no data that is not already on disk,
rests on a mechanism that publication cannot arbitrage away, and collides with
no active family. Its evidence gap — that the *level* of the voting premium is
well documented while its *predictive* content is not — is the first thing a
successor study should test, and is a clean kill criterion if the answer is
that the spread is a stable premium rather than a forecast.

**Runner-up: candidate 2, Schedule 13D** — better evidence, harder dates,
cheaper data — **conditional on first ruling whether it is a separate family
from Study A.** The ruling of record is conditional (`docs/RESEARCH_LEDGER.md`,
`BLOCKHOLDER` versus `INSIDER`): if passive filings drift the same way, it
collapses into `INSIDER` and competes for Study A's single validation slot.

---

## STATUS

- **survey:** 1 of n, completed 2026-09-11
- **candidates on the backlog:** 10
- **returns computed:** none, and none permitted
- **strategy code modified:** none
- **verification debt:** candidates 1, 4, 6, 8 and 10 rest partly on recalled
  citations marked **[memory]** and must be verified before any preregistration
  depends on them
- **next action:** survey 2 — settle whether the dual-class spread predicts
  relative returns or is only a stable premium; find a free historical CEF NAV
  source; check whether the earnings-announcement-premium decay is confined to
  large caps
