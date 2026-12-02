-- market-lab, migration 001: point-in-time event store.
--
-- THE ONE RULE
-- ============
-- Every event row carries two timestamps and they are never conflated:
--
--   occurred_at   when the thing happened in the world (trade date, period of report)
--   knowable_at   the earliest moment WE could have known it (EDGAR acceptance time)
--
-- occurred_at exists for reporting, reconciliation and debugging. It MUST NOT reach
-- a backtest. That is enforced structurally, not by convention:
--
--   * the point-in-time views below do not expose occurred_at at all;
--   * the marketlab.pit module is the only sanctioned read path for research code;
--   * tests/test_temporal.py fails the build if occurred_at appears in a pit view.
--
-- Form 4 is the worst offender in all of finance for this mistake: the filing lags
-- the trade by up to two business days (Section 16(a), post-2002). A backtest that
-- enters on transaction_date instead of acceptance time buys with information nobody
-- had, and produces a beautiful, entirely fake edge.
--
-- Conventions:
--   * all timestamps are timestamptz stored in UTC;
--   * provenance records how a row entered the database;
--   * raw payloads are kept immutably so a parser bug is a reparse, not a re-download.

CREATE TYPE provenance AS ENUM (
    'edgar_daily',      -- pulled from the EDGAR daily index at/near real time
    'edgar_full',       -- bulk backfill from an EDGAR quarterly full index
    'derived'           -- computed by us from other rows
);

-- ---------------------------------------------------------------------------
-- Raw filing store. Immutable. Reparse target.
-- ---------------------------------------------------------------------------

CREATE TABLE filings (
    accession_no        text PRIMARY KEY,          -- 0001209191-26-012345
    cik                 bigint NOT NULL,           -- filer CIK (the reporting owner for Form 4)
    form_type           text NOT NULL,             -- '4', '4/A', '8-K', ...
    -- EDGAR's own filing date (calendar date, US/Eastern). Coarse: use accepted_at.
    filing_date         date NOT NULL,
    -- <ACCEPTANCE-DATETIME> from the SGML header, converted from US/Eastern to UTC.
    -- This is knowable_at for everything the filing contains.
    accepted_at         timestamptz,
    source_path         text NOT NULL,             -- edgar/data/320193/0001209191-26-012345.txt
    raw_body            bytea,                     -- complete submission text, as fetched
    raw_sha256          text,
    prov                provenance NOT NULL,
    fetched_at          timestamptz NOT NULL DEFAULT now(),
    parsed_at           timestamptz,               -- NULL until a parser has run over it
    parse_error         text                       -- set instead of parsed_at on failure
);

CREATE INDEX filings_form_date ON filings (form_type, filing_date);
CREATE INDEX filings_unparsed ON filings (form_type) WHERE parsed_at IS NULL AND parse_error IS NULL;

-- ---------------------------------------------------------------------------
-- Issuers and insiders.
-- ---------------------------------------------------------------------------

CREATE TABLE issuers (
    issuer_cik      bigint PRIMARY KEY,
    name            text NOT NULL,
    -- The ticker AS REPORTED ON THE FILING. Deliberately not a foreign key to a
    -- current-ticker table: tickers get reused after delistings, and resolving
    -- through today's mapping is how survivorship bias gets in.
    trading_symbol  text,
    first_seen_at   timestamptz NOT NULL DEFAULT now(),
    last_seen_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE insiders (
    owner_cik       bigint PRIMARY KEY,
    name            text NOT NULL,
    first_seen_at   timestamptz NOT NULL DEFAULT now(),
    last_seen_at    timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Form 4 transactions. The core event table.
-- ---------------------------------------------------------------------------

CREATE TABLE insider_transactions (
    id                      bigserial PRIMARY KEY,
    accession_no            text NOT NULL REFERENCES filings(accession_no),
    -- Ordinal within the filing's table, so (accession_no, table_kind, seq) is stable
    -- across reparses and a reparse can upsert rather than duplicate.
    table_kind              text NOT NULL CHECK (table_kind IN ('non_derivative', 'derivative')),
    seq                     integer NOT NULL,

    issuer_cik              bigint NOT NULL REFERENCES issuers(issuer_cik),
    owner_cik               bigint NOT NULL REFERENCES insiders(owner_cik),

    -- ---- the two timestamps -------------------------------------------------
    -- transactionDate from the XML. The day the insider actually traded.
    occurred_at             date NOT NULL,
    -- filings.accepted_at. Copied here (denormalised) so the pit views can filter
    -- without a join, and so an accidental omission of the join is impossible.
    knowable_at             timestamptz NOT NULL,
    -- -------------------------------------------------------------------------

    -- Table I / II transaction code. 'P' = open-market or private purchase,
    -- 'S' = sale, 'A' = grant/award, 'M' = derivative exercise, 'G' = gift,
    -- 'F' = tax withholding, 'D' = disposition to issuer.
    transaction_code        text,
    -- 'A' acquired / 'D' disposed.
    acquired_disposed       text CHECK (acquired_disposed IN ('A', 'D')),
    security_title          text,
    shares                  numeric,
    price_per_share         numeric,
    shares_owned_after      numeric,
    direct_or_indirect      text,

    -- Reporting-owner relationship AS OF THIS FILING. Denormalised deliberately:
    -- an insider's role changes over time and the role at filing time is the
    -- point-in-time truth. Joining to a current-role table would leak the future.
    is_director             boolean,
    is_officer              boolean,
    is_ten_percent_owner    boolean,
    is_other                boolean,
    officer_title           text,

    -- Rule 10b5-1 affirmative-defense checkbox. Only exists in the XML schema from
    -- ~August 2022; NULL means "the filing predates the checkbox or did not set it",
    -- which is NOT the same as false. See marketlab/edgar/form4.py for how this is
    -- extracted and why the extraction is deliberately fuzzy.
    is_10b5_1               boolean,
    -- true when the 10b5-1 status was inferred from footnote text rather than read
    -- from a structured field. Lower confidence; excluded from strict screens.
    is_10b5_1_from_footnote boolean NOT NULL DEFAULT false,

    prov                    provenance NOT NULL,
    UNIQUE (accession_no, table_kind, seq)
);

CREATE INDEX itx_issuer_knowable ON insider_transactions (issuer_cik, knowable_at);
CREATE INDEX itx_owner_knowable  ON insider_transactions (owner_cik, knowable_at);
-- Partial index for the only screen we actually run at scale: open-market buys.
CREATE INDEX itx_purchases ON insider_transactions (issuer_cik, knowable_at)
    WHERE transaction_code = 'P' AND acquired_disposed = 'A' AND table_kind = 'non_derivative';

-- ---------------------------------------------------------------------------
-- Point-in-time read layer.
--
-- These views are what research code sees. occurred_at is ABSENT, not hidden:
-- there is no column to accidentally select, no join that reintroduces it, and
-- SELECT * is safe. The absence is asserted by tests/test_temporal.py.
-- ---------------------------------------------------------------------------

CREATE VIEW pit_insider_transactions AS
SELECT
    t.id,
    t.accession_no,
    t.issuer_cik,
    i.trading_symbol,
    t.owner_cik,
    t.knowable_at,
    t.transaction_code,
    t.acquired_disposed,
    t.table_kind,
    t.security_title,
    t.shares,
    t.price_per_share,
    t.shares_owned_after,
    t.direct_or_indirect,
    t.is_director,
    t.is_officer,
    t.is_ten_percent_owner,
    t.is_other,
    t.officer_title,
    t.is_10b5_1,
    t.is_10b5_1_from_footnote,
    -- Notional at the reported price. NULL when price is absent (gifts, some awards).
    (t.shares * t.price_per_share) AS notional
FROM insider_transactions t
JOIN issuers i ON i.issuer_cik = t.issuer_cik;

CREATE VIEW pit_open_market_buys AS
SELECT * FROM pit_insider_transactions
WHERE transaction_code = 'P'
  AND acquired_disposed = 'A'
  AND table_kind = 'non_derivative'
  AND shares > 0;

-- ---------------------------------------------------------------------------
-- Derived: routine/opportunistic classification (Cohen, Malloy & Pomorski 2012).
--
-- An insider is ROUTINE at time t if they traded in the same calendar month in
-- each of the three preceding years. Routine trades carry ~zero predictive power;
-- opportunistic trades carried ~82bp/month in the original study.
--
-- The classification is itself point-in-time: it may only use trades that were
-- knowable before the trade being classified. classified_at records the boundary
-- so a stale classification can never be silently reused.
-- ---------------------------------------------------------------------------

CREATE TABLE insider_classifications (
    owner_cik       bigint NOT NULL REFERENCES insiders(owner_cik),
    issuer_cik      bigint NOT NULL REFERENCES issuers(issuer_cik),
    -- The classification is valid for decisions made at or after this instant and
    -- before the next row for the same (owner, issuer).
    effective_from  timestamptz NOT NULL,
    -- 'routine' | 'opportunistic' | 'unclassified' (insufficient history)
    class           text NOT NULL CHECK (class IN ('routine', 'opportunistic', 'unclassified')),
    -- Years of prior history the decision was based on, for auditing.
    history_years   integer NOT NULL,
    computed_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_cik, issuer_cik, effective_from)
);

-- ---------------------------------------------------------------------------
-- Derived: cluster buy events.
--
-- >= 2 distinct insiders making open-market purchases in the same issuer within a
-- rolling window. The critical temporal detail: a cluster becomes knowable at the
-- acceptance time of the SECOND qualifying filing, not the first, and not at the
-- transaction date of either. cluster_knowable_at encodes that.
-- ---------------------------------------------------------------------------

CREATE TABLE cluster_events (
    id                    bigserial PRIMARY KEY,
    issuer_cik            bigint NOT NULL REFERENCES issuers(issuer_cik),
    -- When you could first have known a cluster existed.
    cluster_knowable_at   timestamptz NOT NULL,
    window_days           integer NOT NULL,
    distinct_insiders     integer NOT NULL,
    -- Insiders in the cluster that were classified opportunistic at the time.
    opportunistic_insiders integer NOT NULL,
    total_notional        numeric,
    -- Set of transaction ids that formed the cluster, for auditing.
    transaction_ids       bigint[] NOT NULL,
    prov                  provenance NOT NULL DEFAULT 'derived',
    computed_at           timestamptz NOT NULL DEFAULT now(),
    UNIQUE (issuer_cik, cluster_knowable_at, window_days)
);

CREATE INDEX cluster_knowable ON cluster_events (cluster_knowable_at);

CREATE VIEW pit_cluster_events AS
SELECT
    c.id,
    c.issuer_cik,
    i.trading_symbol,
    c.cluster_knowable_at,
    c.window_days,
    c.distinct_insiders,
    c.opportunistic_insiders,
    c.total_notional
FROM cluster_events c
JOIN issuers i ON i.issuer_cik = c.issuer_cik;

-- ---------------------------------------------------------------------------
-- Pipeline bookkeeping.
-- ---------------------------------------------------------------------------

CREATE TABLE pipeline_runs (
    id            bigserial PRIMARY KEY,
    job_name      text NOT NULL,
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    ok            boolean,
    detail        jsonb
);

CREATE INDEX pipeline_runs_job ON pipeline_runs (job_name, started_at DESC);

-- Which EDGAR index files have been fully consumed, so backfill is resumable
-- and idempotent on a desktop machine that sleeps mid-run.
CREATE TABLE index_cursor (
    index_key     text PRIMARY KEY,     -- 'full:2026:QTR3' | 'daily:2026-09-10'
    completed_at  timestamptz,
    filings_seen  integer NOT NULL DEFAULT 0,
    filings_kept  integer NOT NULL DEFAULT 0
);
