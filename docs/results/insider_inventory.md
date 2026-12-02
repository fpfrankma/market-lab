# Study A (insider): data inventory, literature map and verdict

`INSIDER / OPPORTUNISTIC_CLUSTER`. **No forward return was computed.**
Verdict at the foot: **PREREGISTER**, with a coverage gate attached.

---

## 1. Data inventory — the headline is that the corpus does not exist yet

The scope required this before any literature work, and it is the single
most consequential thing found at this step.

**`insider_transactions` has never been populated.** Five independent pieces of
evidence:

| check | result |
|---|---|
| `MARKETLAB_DATABASE_URL` in `.env` | **present but empty** |
| `~/.market-lab` home directory | does not exist |
| insider or Form 4 artifacts in `data/derived/` | none |
| tests marked `db` | **zero collected** — 450 deselected |
| git history touching `form4.py` / `insiders.py` | one commit, `a69677c`, which built the schema and parser |

The schema is fully defined in `sql/001_init.sql` — `filings`, `issuers`,
`insiders`, `insider_transactions`, `insider_classifications`, `cluster_events`,
`pipeline_runs`, `index_cursor`, and the `pit_*` views. The parser has 12
passing tests. Nothing has ever been loaded into it.

A local PostgreSQL server was running, but market-lab had no database or
credentials configured on it. A dedicated database and non-superuser role were
provisioned the same day (`tests/test_database_wiring.py` exercises the wiring).

So the study is, as its scope anticipated, **data backfill first, research
second**. What follows is why that is much cheaper than it sounds.

## 2. The backfill is not a multi-year download

The scope assumed a per-filing EDGAR crawl. There is a far better source.

**SEC DERA publishes quarterly structured Form 3/4/5 data sets**, 2006 Q1
through 2026 Q2, at roughly 8–16 MB per quarter. I downloaded one quarter
(2013 Q1, 14.0 MB) with the declared User-Agent and read its schema directly
rather than trusting the documentation.

| | |
|---|---|
| tables | `SUBMISSION`, `REPORTINGOWNER`, `NONDERIV_TRANS`, `NONDERIV_HOLDING`, `DERIV_TRANS`, `DERIV_HOLDING`, `FOOTNOTES`, `OWNER_SIGNATURE` |
| transaction detail | `TRANS_CODE`, `TRANS_DATE`, `TRANS_SHARES`, `TRANS_PRICEPERSHARE`, `TRANS_ACQUIRED_DISP_CD`, `SHRS_OWND_FOLWNG_TRANS`, `DIRECT_INDIRECT_OWNERSHIP` — **all present** |
| issuer | `ISSUERCIK`, `ISSUERNAME`, `ISSUERTRADINGSYMBOL` |
| owner | `RPTOWNERCIK`, `RPTOWNERNAME`, `RPTOWNER_RELATIONSHIP` (e.g. `"Director,Officer"`), `RPTOWNER_TITLE` |
| footnotes | `FOOTNOTES.tsv`, 35 MB in one quarter — the largest file |

**The two load-bearing questions, answered from the file itself:**

- **Acceptance datetime: NO.** `SUBMISSION` carries `FILING_DATE` at day
  granularity (`31-JAN-2013`) and nothing finer. No column in any `.tsv`
  contains `ACCEPT`.
- **Structured 10b5-1 indicator: NO.** No column in any `.tsv` contains
  `10B5`. This is expected rather than alarming — the structured checkbox
  postdates about August 2022, which is why the existing store keeps the flag
  three-state. `FOOTNOTES.tsv` is present, so the footnote-derived detection
  already written in `form4.py` can still be applied.

### What the missing acceptance timestamp costs

Less than it first appears, and the literature says so. A 2024 study of Form 4
filings as trading signals tested prompt intraday reaction and found returns
"positive but lower than in previous studies", vanishing or turning negative
once the tradable amount per signal is capped, and **negatively correlated with
liquidity**. Speed is not where the edge is; illiquidity is.

That means a next-open entry is an acceptable design rather than a compromise,
and the day-granularity filing date supports it. `db.store_form4` already
handles a missing acceptance stamp by storing 23:59:59 on the filing day —
deliberately the most pessimistic instant, so a missing timestamp can only make
us later than reality, never earlier. That behaviour is exactly right here.

If intraday entry is ever wanted, acceptance stamps can be fetched for **only
the qualifying cluster filings** — likely tens of thousands, not the ~3 million
Form 4s in the period.

### Revised cost

| item | estimate |
|---|---|
| DERA bulk, 2006 Q1 – 2014 Q4 (36 quarters) | ~**400 MB**, minutes at one request per quarter |
| DERA bulk through 2024 Q4 (76 quarters) | ~**800 MB** |
| parse + load to Postgres | an hour or two of compute |
| optional 2003-06 – 2005-12 extension, per-filing EDGAR | ~750k fetches ≈ **35 hours** at 6 rps — probably not worth it, see below |

**A constraint the bulk source imposes.** DERA begins 2006 Q1, and the
Cohen–Malloy–Pomorski routine classification needs three years of an insider's
prior trading history. So the first year in which insiders can be classified is
**2009**, and the primary development window is **2009-01-01 to 2014-12-31**,
six years — not the nine that 2006 suggests. Extending to 2006 would require
the 35-hour crawl of 2003–2005, and I would not spend it before knowing the
event count.

## 3. Literature map

### Established, and not the deliverable

- **Purchases predict, sales much less so.** Lakonishok & Lee (RFS 2001):
  heavy-insider-buying stocks outperformed by roughly 4.8 % over 12 months.
  Seyhun's earlier work in the same direction.
- **Routine trades carry nothing; opportunistic trades carry it all.**
  Cohen, Malloy & Pomorski, *Decoding Inside Information* (JF 2012). Routine
  trades — same calendar month three years running — are over half the
  universe. An opportunistic-only portfolio earned **82 bp per month**
  value-weighted; routine was indistinguishable from zero. The most informed
  were local, non-executive insiders at geographically concentrated, poorly
  governed firms.
- **Clusters beat single purchases.** Alldredge (JFR 2019) documents that
  insiders cluster trades with colleagues, more so when informational
  advantages are larger — low attention, high uncertainty, high information
  asymmetry — and that clustered purchases are followed by abnormal returns
  above 2 % in the subsequent month. Practitioner sources put cluster buys at
  roughly double single-buy excess returns, 3.8 % vs 2.0 % over 21 trading
  days, widening toward 90 days.
- **The effect concentrates in small caps and illiquid names.**
- **Speed is not the edge.** See §2.

### The decay, which has to be priced in

McLean & Pontiff (2016): anomaly returns fall about 58 % from in-sample to
post-publication, worst three to four years after publication. Replication work
on CMP specifically finds the opportunistic-buy alpha dropping from
**1.2–1.6 % per month** in the original 1989–2007 sample to about
**0.3–0.4 % per month** out of sample, a 60–70 % decline, with opportunistic
*sells* losing significance entirely.

**This matters for our window.** CMP was published in 2012 and our development
period is 2009–2014, straddling it. Some of the development sample is
pre-publication and will flatter the result. Any development number must be
reported with that stated, and the validation window 2015–2019 sits entirely
in the decayed regime.

### What is plausibly left

Each leg is taken. What is not well covered in the academic literature is the
**interaction**: whether a cluster composed specifically of *non-routine*
insiders is materially more informative than either filter alone, in the
post-publication regime, at a size where capacity is irrelevant.

That is a narrow claim and it may well be false. It is also cheap to test, uses
infrastructure that already exists, and — critically — has a falsification that
can kill it outright (§5 of the preregistration).

I want to be plain about the honest prior: three practitioner services already
sell cluster-buy screens, which is weak evidence that the simple version is
arbitraged. The specific bet is that the *routine filter* is the part retail
screens do not apply, because it needs three years of per-insider history.

## 4. What the existing infrastructure already supports

Verified by reading the code, not assumed:

- `marketlab/edgar/form4.py` — submission parsing, acceptance timestamps,
  transaction codes, `open_market_buys`, director/officer flags, two-tier
  10b5-1 detection with the footnote fallback flagged separately.
- `marketlab/features/insiders.py` — CMP routine/opportunistic classification
  (`LOOKBACK_YEARS = 3`) and cluster-buy detection, with a documented
  `occurred_at` / `knowable_at` discipline: rows are filtered by `knowable_at`
  first, and only then may `occurred_at` be consulted as a property of an
  already-public event.
- `marketlab/jobs.py`, `marketlab/db.py` — ingestion, backfill, daily collect.
- `marketlab/pit.py` — the only sanctioned research read path, requiring a
  tz-aware keyword-only `as_of`; `tests/test_temporal.py` fails the build if
  that erodes.
- licensed vendor prices, market cap and delisted names (not shipped);
  `marketlab/costs.py` for the frozen cost model.

**A new loader is needed** for the DERA TSV format — the existing ingestion
parses Form 4 XML submissions, not the bulk tables. That is a bounded piece of
work and the target schema already exists.

## 5. Verdict

**PREREGISTER.**

The mechanism is fixed, the thresholds come from the literature rather than
from anything observed, and the falsifications are designed so that a match is
fatal. The preregistration is written at
[`docs/INSIDER_PREREGISTRATION.md`](../INSIDER_PREREGISTRATION.md) and carries a
**coverage gate that must pass before any return is computed** — the same
structure that let Stage 2 close without consuming a validation attempt.

Stopping here. No returns.

---

## Sources

- [Cohen, Malloy & Pomorski, *Decoding Inside Information*, SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1692517) · [NBER working paper](https://www.nber.org/system/files/working_papers/w16454/w16454.pdf) · [Journal of Finance](https://onlinelibrary.wiley.com/doi/abs/10.1111/j.1540-6261.2012.01740.x)
- [Alldredge, *Do Insiders Cluster Trades with Colleagues?*, Journal of Financial Research](https://onlinelibrary.wiley.com/doi/10.1111/jfir.12172)
- [*Insider filings as trading signals — Does it pay to be fast?*, Finance Research Letters](https://www.sciencedirect.com/science/article/pii/S1544612324015435)
- [*Insider trading and anomalies*, Journal of Empirical Finance 2025](https://ideas.repec.org/a/eee/empfin/v84y2025ics092753982500088x.html)
- [*Insider Purchase Signals in Microcap Equities*, arXiv](https://arxiv.org/html/2602.06198)
- [SEC Insider Transactions Data Sets](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets) · [readme](https://www.sec.gov/files/insider_transactions_readme.pdf)
