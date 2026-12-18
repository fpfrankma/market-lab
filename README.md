# market-lab

A point-in-time database of SEC EDGAR events (Form 4 insider transactions and
8-K earnings releases) and an event-study toolkit for testing trading signals
against it, run under written preregistrations.

The project is built to **falsify** signals, not to find them. Every hypothesis
gets its pass/fail criteria, its costs and its placebo tests fixed in writing
before a single forward return is computed; every trial, including the failed
and invalid ones, stays in the ledger. The validation period (2015–2019) and
final holdout (2020–2024) have never been opened.

## The rule: `knowable_at`

Every event row carries two timestamps, and research code can only see one of
them.

| column | meaning |
| --- | --- |
| `occurred_at` | when it happened in the world: the insider's trade date, the period an earnings release covers |
| `knowable_at` | the earliest moment anyone outside could have known: EDGAR's acceptance time, converted from US/Eastern to UTC |

Form 4 is the classic look-ahead trap. Insiders have two business days to file,
so a backtest that enters on the trade date buys with information nobody had,
and produces a large, entirely fake edge. Here that mistake is ruled out by
structure, not by discipline:

- the `pit_*` views do not contain `occurred_at`, so `SELECT *` is safe, and they
  list their columns explicitly so a later `ALTER TABLE` cannot leak one in;
- `marketlab.pit` is the research read path; every reader takes a mandatory,
  keyword-only, timezone-aware `as_of` and returns only rows with
  `knowable_at < as_of`;
- when EDGAR gives no acceptance time (the SEC's bulk Form 3/4/5 data sets never
  do), `knowable_at` is 23:59:59 US/Eastern on the filing date: always late,
  never early;
- `tests/test_temporal.py` fails the build if any of this erodes, and also
  checks that research modules (`marketlab/studies`) never import the write
  path or name `occurred_at`.

The full rule set, including earnings timing and the next-open entry rule, is in
[`docs/KNOWABLE_AT.md`](docs/KNOWABLE_AT.md).

## Architecture

```mermaid
flowchart LR
    subgraph sources["Sources"]
        EDGAR["SEC EDGAR<br/>indexes, Form 4 XML, 8-K"]
        DERA["SEC DERA bulk<br/>Form 3/4/5 data sets"]
        VENDOR["Licensed vendor data and reference files<br/>Ken French, FRED, OpenSourceAP<br/>(not shipped)"]
    end

    subgraph ingest["Ingest: marketlab/edgar"]
        CLIENT["client.py<br/>declared User-Agent, rate limit, retries"]
        PARSE["form4.py, eightk.py, dera.py<br/>acceptance time to knowable_at"]
    end

    subgraph store["PostgreSQL event store"]
        BASE[("filings, insider_transactions,<br/>earnings_events, issuer_sic_history")]
        PIT[("pit_* views<br/>no occurred_at")]
    end

    FEAT["marketlab/features<br/>routine vs opportunistic,<br/>cluster buys"]
    PITPY["marketlab/pit.py<br/>as_of required"]

    subgraph research["Research"]
        PRICES["marketlab/prices<br/>PriceProvider, data grades,<br/>delisting returns"]
        STUDIES["marketlab/studies<br/>panels, lead-lag, IndRetBig, ORF,<br/>peer propagation, hedge exposure"]
        TOOLS["timing.py, costs.py, stats.py<br/>next-open entry, spread + impact,<br/>Newey-West, t &gt; 3"]
        RUNS["scripts/run_*, gates<br/>preregistered runs"]
    end

    DOCS["docs/<br/>preregistrations, ledger, results"]

    EDGAR --> CLIENT --> PARSE --> BASE
    DERA --> PARSE
    BASE --> FEAT --> BASE
    BASE --> PIT --> PITPY --> RUNS
    VENDOR --> PRICES --> STUDIES
    TOOLS --> STUDIES --> RUNS --> DOCS
```

## What works

- **EDGAR ingestion.** A polite client (declared contact, 6 requests/second by
  default against SEC's 10, exponential backoff), quarterly full-index backfill
  and a daily collector, both resumable and idempotent. Raw submission bodies are
  stored, and never overwritten, so a parser fix is a reparse rather than a
  re-download.
- **Form 4 parsing.** Acceptance time from the SGML header with daylight saving
  handled; transaction codes; director/officer/10 % owner flags as of the filing;
  Rule 10b5-1 as an honest three-state value (`true`, `false`, or unknown because
  the checkbox postdates the filing), with footnote-derived evidence kept
  separate.
- **SEC DERA bulk loader.** One request per quarter instead of one per filing
  (36 requests for 2006 Q1 – 2014 Q4), cached locally. Joint filings, whose transactions cannot be
  attributed to one insider, are dropped and counted.
- **8-K Item 2.02 earnings events**, with the issuer's SIC recorded as of each
  filing, giving a point-in-time industry map.
- **Insider features.** Cohen–Malloy–Pomorski routine/opportunistic labels using
  only filings knowable before each year starts; cluster buys timestamped at the
  acceptance of the filing that completes the cluster, not at any trade date.
- **Research toolkit.** A vendor-neutral `PriceProvider` with data grades (a
  `VALIDATION`-grade source cannot produce an alpha claim); an adapter for the
  licensed price data keyed on permanent security id, with ticker-change
  resolution and Shumway delisting-return imputation; an NYSE calendar with
  the next-open entry rule; a cost model (Corwin–Schultz spread plus
  size-dependent impact, with capacity);
  Newey–West HAC inference with a t > 3 bar; panel builders, a lead-lag engine,
  an independent reproduction of the published `IndRetBig` signal, and the
  Moore–Velikov oil-response construction.
- **Oil-exposure measurement.** A structure-aware parser for production and hedge
  tables in 10-K/10-Q filings, scored against a hand-labelled gold sample with a
  held-out split frozen before scoring.
- **Research governance.** Preregistrations for every return-producing run, a
  ledger that counts trials by economic family, and validation/holdout budgets.
  See [`docs/RESEARCH_PROGRAM.md`](docs/RESEARCH_PROGRAM.md) and
  [`docs/RESEARCH_LEDGER.md`](docs/RESEARCH_LEDGER.md).

## Results so far

Work stopped on 2026-09-11. Every figure below is from the linked write-up in
[`docs/results/`](docs/results/).

Preregistrations and results in this repository are edited for publication: vendor-specific data notes are omitted.

| study | outcome |
| --- | --- |
| **Calibration: `IndRetBig` reproduction** against OpenSourceAP's published signal, 311 months, 1999–2024 | **PASS** on all six preregistered distributional criteria ([0a_b_bprime](docs/results/0a_b_bprime.md)) |
| **Calibration: Hou (2007) intra-industry lead-lag**, real market cap, delisted firms included | big→small coefficient +0.169, t = 8.40, 1999–2024; the "stronger after bad news" prediction fails in 3 of 4 windows. Non-gating ([0a_a_and_gates](docs/results/0a_a_and_gates.md)) |
| **Data gates**: delisting-imputation sensitivity, data quality | PASS, after finding and fixing a gate that had been passing vacuously |
| **H-1A**: industry earnings shock → peer drift | **invalid as specified**: the signal was constant within industry-date, so it could not rank peers ([phase1_development](docs/results/phase1_development.md)) |
| **H-1B**: peer-specific earnings loading | **closed, failed.** Net excess −152.0 bp, t = −9.72; all three placebos matched the primary (shuffled announcers −153.5 bp), so the return was not coming from the peer link ([phase1b_development](docs/results/phase1b_development.md), [propagation_after_1b](docs/results/propagation_after_1b.md)) |
| **C-ORF v3**: Moore–Velikov oil-response calibration, pre-2015 | construction PASS; Q5−Q1 +2.517 % per quarter, t = 1.917 over 28 quarters: **inconclusive**, and reported as such ([orf_v3_pre2015](docs/results/orf_v3_pre2015.md)) |
| **Stage 2**: disclosed oil hedging adds to market oil beta | **stopped at the coverage gate** (at most 21 eligible firms in any quarter against 25 required); no return computed ([stage2_coverage_report](docs/results/stage2_coverage_report.md)) |
| **Measurement V2**: oil production and hedge extraction | **stop.** On the held-out set, production state accuracy 80.6 % and hedge 58.8 %, against a frozen 95 % gate ([measurement_v2_report](docs/results/measurement_v2_report.md)) |
| **T-007**: opportunistic insider clusters (≥ 3 non-routine insiders, ≥ $25,000 each, within 14 days) | preregistered before any data existed. SEC DERA 2006–2014 loaded: 1,888,516 Form 4/4-A filings read, 3,506,010 non-derivative transactions. Coverage gate, measured before this release's look-ahead fixes to the gate and not yet re-run: 1,546 events, 24 of 24 quarters, 1,055 firms (all pass); price coverage on the entry day 61.1 % against 90 %, traced to a ticker-resolution defect in the measurement. **No return computed** ([insider_backfill_and_gate](docs/results/insider_backfill_and_gate.md)) |

Validation attempts used: 0 of 5. Holdout attempts used: 0 of 2.

### Not run

- the T-007 price-coverage re-measurement and, if it passes, the preregistered
  return test;
- a preregistration for the forced-flow study (post-spinoff selling was the
  leading candidate, [forced_flow_survey](docs/results/forced_flow_survey.md));
- the measurement V3 scoring run (the held-out split is frozen and unopened,
  [measurement_v3_freeze](docs/results/measurement_v3_freeze.md));
- customer-momentum calibration (needs 10-K customer extraction, which does not
  exist);
- anything in the validation or holdout periods.

Every one of these needs historical prices with delisted securities. The project
used licensed vendor data under a personal licence, which does not allow
redistribution, so the public repository ships the code and the write-ups but no
price data. The EDGAR
side (ingestion, the DERA backfill, classification and the cluster definition)
runs on free public data.

## Quick start

Requires Python 3.12+ and any PostgreSQL 14+ you can connect to.

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m pytest                                  # no database or network needed

cp .env.example .env    # set MARKETLAB_DATABASE_URL and MARKETLAB_CONTACT
createdb market_lab
python -m marketlab migrate
```

`MARKETLAB_CONTACT` is required for anything that touches EDGAR. SEC asks
automated clients to identify themselves with a contact, and every request in
this repository builds its User-Agent through `Config.sec_user_agent()`, which
refuses to run without one.

Load the insider data and build the features:

```bash
python scripts/insider_backfill_dera.py --start-year 2006 --end-year 2014
python -m marketlab classify --start-year 2009 --end-year 2014
python -m marketlab clusters --window-days 30
python -m marketlab status
```

Or ingest from EDGAR directly (per filing, with acceptance timestamps):

```bash
python -m marketlab backfill --start-year 2024
python -m marketlab collect                       # yesterday; run nightly
```

Read in research code:

```python
from datetime import datetime, timezone
from marketlab import pit

buys = pit.insider_buys(conn, as_of=datetime(2014, 3, 15, tzinfo=timezone.utc))
```

There is no argument that returns a trade date.

The study runners in `scripts/` read vendor files from `data/vendor/` (see
below) and write raw output to `data/derived/`; both directories are
gitignored.

## Tests and CI

```bash
python -m compileall -q -f marketlab scripts tests
python -m pytest
```

The default suite needs no database, network or vendor data. Twelve
database-wiring tests run only when `MARKETLAB_TEST_DATABASE_URL` points at a
throwaway database (`pytest -m db`); two tests skip unless a local vendor file
is present. GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml))
runs the same two commands on Python 3.12 and 3.14.

## Data sources and terms

Nothing below is redistributed in this repository. The test fixtures are
synthetic.

| source | used for | terms |
| --- | --- | --- |
| [SEC EDGAR](https://www.sec.gov/os/accessing-edgar-data) | filings, indexes, 8-Ks | public information that may be copied or redistributed ([sec.gov/privacy](https://www.sec.gov/privacy)); automated access must declare a User-Agent with a contact and stay under 10 requests/second |
| [SEC DERA insider transactions data sets](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets) | bulk Form 4 data, 2006 onward | as EDGAR; SEC does not guarantee the extraction's accuracy |
| [Sharadar](https://sharadar.com/terms) | daily prices and fundamentals | licensed, personal subscription; nothing shipped |
| [Ken French data library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) | daily factors, FF12/48/49 industry definitions | copyright Fama and French, no stated licence; fetched at run time, never shipped |
| [FRED: DCOILWTICO](https://fred.stlouisfed.org/series/DCOILWTICO) | WTI oil price | series from the U.S. EIA, whose data is [public domain](https://www.eia.gov/about/copyrights_reuse.php); fetched at run time |
| [OpenSourceAP](https://www.openassetpricing.com/) (Chen & Zimmermann) | the `IndRetBig` comparison target | CC BY 4.0 on [Hugging Face](https://huggingface.co/datasets/OpenSourceAP/CrossSection), please cite Chen & Zimmermann (2022, *Critical Finance Review*); built from CRSP, so it is read for comparison only and never shipped |

Two free-price adapters from the private history (Yahoo Finance's chart
endpoint and Stooq) are not included: Yahoo's terms forbid automated
collection, and no terms of use could be found for Stooq.

## Known limits

- **Prices are licensed.** Every return result depends on licensed vendor data
  (not shipped); the write-ups carry the numbers, not the inputs.
- **Industry in the calibration and Phase 1 runs is today's SIC**, not
  point-in-time; the write-ups say so. The oil runs use a SIC history rebuilt from
  the corporate-actions log.
- **The bulk Form 4 data has day-level timing only.** Every DERA row is knowable
  at the end of its filing day, which suits next-open entry and nothing faster.
  The loader stores that inferred instant in `filings.accepted_at`, a column
  otherwise reserved for EDGAR's own stamp.
- **The `pit` layer covers the EDGAR store.** Studies on vendor files apply
  their own point-in-time rules (`pit_industry.py`, `timing.py`, boundary tests),
  and the T-007 gate script queries the base tables directly, using trade dates
  only to define the 14-day window.
- **Fixes made for this release were not re-run.** The review found and fixed a
  narrow look-ahead path in the T-007 gate query, a UTC end-of-day fallback that
  should have been Eastern, and contact-less User-Agents in several one-off
  scripts. The recorded gate numbers predate those fixes; see the addendum in
  [insider_backfill_and_gate](docs/results/insider_backfill_and_gate.md).
- **Commit SHAs cited in `docs/`** refer to the private development history;
  this repository is a single snapshot.

## Next steps

1. Re-run the T-007 coverage gate with symbols resolved through the price
   adapter's date-aware `resolve(ticker, day)`, at the unchanged 90 % threshold.
2. If it passes, run the preregistered return test (Fama–French intercept,
   Newey–West 21 lags, frozen costs, three falsifications) on 2009–2014.
3. Only a candidate that clears all nine promotion gates gets one of the five
   validation attempts.

## License

Code: MIT. See [LICENSE](LICENSE). No vendor data ships with the repository; each source keeps its own terms (see [Data sources and terms](#data-sources-and-terms)).
