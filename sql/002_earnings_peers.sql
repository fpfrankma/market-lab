-- market-lab, migration 002: earnings events and the point-in-time peer graph.
--
-- WHAT CHANGED FROM THE ORIGINAL PLAN, AND WHY
-- ============================================
--
-- 1. The holding period is no longer a tuned parameter.
--    Easton, Gao & Gao (2010) find the drift runs from an EARLY announcer's
--    announcement to the LATE announcer's own announcement -- a window the event
--    structure defines rather than one we choose. So an event stores its peer's
--    next expected announcement, and the natural exit is that date. Fixed
--    horizons (+1/+5/+20/+60) are still measured, but as diagnostics, not as the
--    strategy. One fewer researcher degree of freedom.
--
-- 2. Peer edges are versioned and sourced.
--    GICS is proprietary to MSCI/S&P and is not usable here. The free ladder is
--    SIC (EDGAR, per-filing) -> Fama-French 49 (a pure SIC mapping, free) ->
--    TNIC (Hoberg-Phillips, free, recomputed annually from that year's 10-Ks and
--    therefore point-in-time by construction) -> LLM-extracted edges from filing
--    text. Each source has different knowable_at semantics, so `source` is not
--    metadata -- it is what tells you whether an edge is honest.
--
-- 3. Every edge carries knowable_at and valid_until.
--    A peer relationship asserted by a 10-K filed in March 2015 is not knowable
--    in February 2015, and should not be assumed to still hold in 2023. An edge
--    with no expiry is a slow look-ahead.

-- ---------------------------------------------------------------------------
-- Industry classification, point-in-time.
--
-- SIC comes from the filing header, so it is the classification the SEC held AT
-- FILING TIME -- not today's. That distinction is why we store it per filing and
-- reconstruct history from it, rather than joining to a current-classification
-- table. Companies get reclassified; today's map applied to 2009 is look-ahead.
-- ---------------------------------------------------------------------------

CREATE TABLE issuer_sic_history (
    issuer_cik      bigint NOT NULL REFERENCES issuers(issuer_cik),
    sic             integer NOT NULL,
    -- First filing acceptance at which we observed this issuer carrying this SIC.
    knowable_at     timestamptz NOT NULL,
    source_accession text,
    PRIMARY KEY (issuer_cik, sic, knowable_at)
);

CREATE INDEX sic_hist_lookup ON issuer_sic_history (issuer_cik, knowable_at DESC);

-- Fama-French industry definitions: a pure SIC-range -> industry mapping,
-- published free by Ken French. Static, so no knowable_at: the mapping is a
-- research convention, not a fact about the world that we could have been
-- ignorant of. Loaded from Siccodes49.zip.
CREATE TABLE ff_industry_map (
    scheme          text NOT NULL,        -- 'ff49', 'ff17', 'ff12'
    industry_code   integer NOT NULL,
    industry_abbr   text NOT NULL,
    sic_low         integer NOT NULL,
    sic_high        integer NOT NULL,
    PRIMARY KEY (scheme, sic_low, sic_high)
);

-- ---------------------------------------------------------------------------
-- The peer graph.
-- ---------------------------------------------------------------------------

CREATE TYPE peer_source AS ENUM (
    'sic',          -- same SIC at the time; coarse, free, always available
    'ff49',         -- same Fama-French 49 industry; coarse, free
    'tnic',         -- Hoberg-Phillips text-based network, annual vintages 1989-2023
    'filing_text',  -- extracted by an LLM from a filing, dated to that filing
    'segment'       -- revenue-segment overlap from filed financial data
);

CREATE TYPE peer_relation AS ENUM (
    'competitor', 'supplier', 'customer',
    'same_product_market', 'upstream', 'downstream'
);

CREATE TABLE peer_edges (
    id                bigserial PRIMARY KEY,
    source_cik        bigint NOT NULL REFERENCES issuers(issuer_cik),
    related_cik       bigint NOT NULL REFERENCES issuers(issuer_cik),
    relation          peer_relation NOT NULL,
    source            peer_source NOT NULL,
    -- Comparable within a source, NOT across sources. A TNIC similarity of 0.08
    -- and an LLM confidence of 0.8 are different units; the feature layer
    -- normalises within source before combining.
    strength          numeric,
    -- Earliest instant this edge could have been asserted from public data:
    --   sic/ff49     -> acceptance time of the filing carrying the SIC
    --   tnic         -> the vintage year's 10-K filing season cutoff
    --   filing_text  -> acceptance time of the filing it was extracted from
    knowable_at       timestamptz NOT NULL,
    -- When the edge stops being assumed to hold. Never NULL for vintaged sources:
    -- a 2015 TNIC edge asserts nothing about 2023.
    valid_until       timestamptz,
    source_document   text,               -- accession number or dataset vintage
    computed_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_cik, related_cik, relation, source, knowable_at)
);

CREATE INDEX peer_edges_lookup ON peer_edges (source_cik, knowable_at, valid_until);
CREATE INDEX peer_edges_reverse ON peer_edges (related_cik, knowable_at, valid_until);

-- ---------------------------------------------------------------------------
-- Earnings events.
--
-- knowable_at rules are documented in full in docs/KNOWABLE_AT.md. Summary:
--   * EDGAR acceptance of the 8-K carrying Item 2.02 is the DEFAULT, and it is
--     conservative -- the wire release almost always precedes the filing, so we
--     are late, never early. Late costs return; early fabricates it.
--   * press_release_at is parsed from the EX-99.1 dateline when present. It is
--     recorded for measurement but is NOT used as knowable_at until we have
--     measured the acceptance-vs-release distribution on real data.
--   * session tells you which price is reachable: a 16:15 release cannot be
--     traded at the 16:00 close.
-- ---------------------------------------------------------------------------

CREATE TYPE market_session AS ENUM ('premarket', 'intraday', 'afterhours', 'unknown');

CREATE TABLE earnings_events (
    id                  bigserial PRIMARY KEY,
    accession_no        text NOT NULL REFERENCES filings(accession_no),
    issuer_cik          bigint NOT NULL REFERENCES issuers(issuer_cik),

    -- Period the results cover (from the 8-K). Audit only, never an entry trigger.
    occurred_at         date,
    -- EDGAR acceptance of the Item 2.02 filing. The conservative public instant.
    knowable_at         timestamptz NOT NULL,
    -- Dateline time parsed out of the press release exhibit, when we can find
    -- one. Measurement input for calibrating the rule above; never a trigger.
    press_release_at    timestamptz,
    session             market_session NOT NULL DEFAULT 'unknown',

    -- Earliest instant a fill was actually obtainable. Derived from knowable_at
    -- and session by marketlab.timing, stored so a backtest cannot recompute it
    -- differently in two places.
    tradable_from       timestamptz NOT NULL,

    has_item_202        boolean NOT NULL DEFAULT true,
    prov                provenance NOT NULL,
    UNIQUE (accession_no, issuer_cik)
);

CREATE INDEX earnings_issuer_knowable ON earnings_events (issuer_cik, knowable_at);
CREATE INDEX earnings_knowable ON earnings_events (knowable_at);

-- ---------------------------------------------------------------------------
-- Point-in-time read layer. occurred_at and press_release_at are absent by
-- construction, as in migration 001.
-- ---------------------------------------------------------------------------

CREATE VIEW pit_earnings_events AS
SELECT
    e.id,
    e.accession_no,
    e.issuer_cik,
    i.trading_symbol,
    e.knowable_at,
    e.tradable_from,
    e.session,
    e.has_item_202
FROM earnings_events e
JOIN issuers i ON i.issuer_cik = e.issuer_cik;

CREATE VIEW pit_peer_edges AS
SELECT
    p.id,
    p.source_cik,
    p.related_cik,
    p.relation,
    p.source,
    p.strength,
    p.knowable_at,
    p.valid_until
FROM peer_edges p;

-- ---------------------------------------------------------------------------
-- Calibration runs.
--
-- Phase 0 reproduces a KNOWN-DEAD anomaly (Cohen-Frazzini customer momentum) as
-- a test of the apparatus. Results are stored so the check is a record, not a
-- thing someone remembers doing once. A pipeline that finds customer momentum
-- alive after 2005 is leaking the future; that is the alarm this table exists
-- to raise.
-- ---------------------------------------------------------------------------

CREATE TABLE calibration_runs (
    id              bigserial PRIMARY KEY,
    anomaly         text NOT NULL,          -- 'customer_momentum'
    period_label    text NOT NULL,          -- 'in_sample_1980_2004' | 'post_2005'
    period_start    date NOT NULL,
    period_end      date NOT NULL,
    n_observations  integer NOT NULL,
    mean_monthly_return numeric,
    t_stat          numeric,
    -- What the literature says we should see. Set from the paper BEFORE running.
    expected_sign   text NOT NULL CHECK (expected_sign IN ('positive', 'null_or_negative')),
    passed          boolean,
    notes           text,
    code_sha        text,                   -- git commit the run was produced by
    run_at          timestamptz NOT NULL DEFAULT now()
);
