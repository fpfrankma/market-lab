"""Stage 2 exposure definitions, pinned before any corpus is extracted.

These tests exist so that extraction cannot quietly redefine what a number
means. Nothing here reads a return.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from marketlab.studies.hedge_exposure import (
    DenominatorBasis, DisclosureState, FirmQuarter, HedgePosition, SUSPECT_RATIO,
    UnitError, add_months, classify_ratio, exposure_u, fund, horizon_window,
    implies_zero_hedging, is_primary_eligible, is_usable, next_year_hedged_volume,
    overlap_fraction, raw_hedge_ratio, shuffle_hedge_only, stale_hedge_u,
    to_barrels,
)

RD = date(2014, 9, 30)          # a fiscal period end


# ------------------------------------------------------- missing-data states

def test_only_an_explicit_statement_means_zero_hedging():
    """The single most important rule in Stage 2: absence of a disclosure is
    not evidence of absence of hedging."""
    assert implies_zero_hedging(DisclosureState.EXPLICITLY_UNHEDGED)
    for s in (DisclosureState.NO_HEDGE_DISCLOSURE,
              DisclosureState.HEDGE_MENTIONED_UNQUANTIFIABLE,
              DisclosureState.EXTRACTION_FAILED,
              DisclosureState.NOT_OIL_PRODUCER,
              DisclosureState.FOREIGN_FILER,
              DisclosureState.QUANTIFIED_HEDGE):
        assert not implies_zero_hedging(s), s


def test_only_two_states_are_usable_in_the_primary():
    usable = {s for s in DisclosureState if is_usable(s)}
    assert usable == {DisclosureState.QUANTIFIED_HEDGE,
                      DisclosureState.EXPLICITLY_UNHEDGED}


def test_every_state_is_accounted_for():
    """Nine states, no residual bucket, so nothing can fall through
    unclassified into the regression."""
    assert len(DisclosureState) == 9
    assert DisclosureState.STALE_PRODUCTION_DENOMINATOR in DisclosureState
    assert DisclosureState.HEDGE_EXPIRED_AT_FORMATION in DisclosureState


# ------------------------------------------------------------------- units

@pytest.mark.parametrize("vol,unit,want", [
    (1000, "Bbl", 1000), (1000, "bbls", 1000),
    (1000, "MBbl", 1_000_000), (2.5, "MMBbl", 2_500_000),
])
def test_oil_volume_units(vol, unit, want):
    assert to_barrels(vol, unit) == pytest.approx(want)


def test_rate_units_need_a_day_count():
    assert to_barrels(1000, "Bbl/d", days=365) == pytest.approx(365_000)
    with pytest.raises(UnitError):
        to_barrels(1000, "Bbl/d")


@pytest.mark.parametrize("unit", ["MMBtu", "Mcf", "Bcf", "BOE", "MBOE", "NGL"])
def test_gas_ngl_and_blended_boe_are_refused(unit):
    """BOE folds gas into the oil number at an energy ratio that has nothing to
    do with oil-price exposure."""
    with pytest.raises(UnitError):
        to_barrels(1000, unit)


def test_an_unknown_unit_raises_rather_than_guessing():
    with pytest.raises(UnitError):
        to_barrels(1000, "wagonloads")


# ----------------------------------------------------------- horizon window

def test_horizon_is_the_twelve_months_after_the_period_end():
    assert horizon_window(RD) == (date(2014, 9, 30), date(2015, 9, 30))


def test_add_months_clamps_to_month_end():
    assert add_months(date(2014, 1, 31), 1) == date(2014, 2, 28)


def test_a_strip_fully_inside_the_window_counts_in_full():
    p = HedgePosition(date(2014, 10, 1), date(2015, 1, 1), "swap", 90_000)
    assert overlap_fraction(p, horizon_window(RD)) == pytest.approx(1.0)


def test_a_calendar_year_strip_is_prorated_by_overlap():
    """Calendar 2015 disclosed at a 2014-09-30 period end: the window ends
    2015-09-30, so nine of twelve months overlap."""
    p = HedgePosition(date(2015, 1, 1), date(2016, 1, 1), "swap", 1_200_000)
    f = overlap_fraction(p, horizon_window(RD))
    assert f == pytest.approx(273 / 365, abs=0.01)
    vol, _ = next_year_hedged_volume([p], RD)
    assert vol == pytest.approx(1_200_000 * f)


def test_volume_beyond_twelve_months_is_dropped_not_carried_forward():
    p = HedgePosition(date(2016, 1, 1), date(2017, 1, 1), "swap", 1_000_000)
    vol, st = next_year_hedged_volume([p], RD)
    assert vol == 0.0 and st["outside_window"] == 1


def test_a_position_ending_before_the_period_end_is_dropped():
    p = HedgePosition(date(2014, 1, 1), date(2014, 6, 30), "swap", 500_000)
    vol, _ = next_year_hedged_volume([p], RD)
    assert vol == 0.0


# --------------------------------------------------------- instrument rules

def test_basis_positions_are_excluded_by_definition():
    """A basis hedge covers the local-versus-benchmark spread and leaves flat
    price exposure untouched, so counting it as hedging is simply wrong."""
    swap = HedgePosition(date(2014, 10, 1), date(2015, 9, 30), "swap", 300_000)
    basis = HedgePosition(date(2014, 10, 1), date(2015, 9, 30), "basis swap",
                          900_000, is_basis=True)
    vol, st = next_year_hedged_volume([swap, basis], RD)
    assert vol == pytest.approx(300_000)
    assert st["basis_excluded"] == 1


def test_collar_legs_are_counted_once_not_twice():
    """A costless collar disclosed as a purchased put and a sold call at the
    same volume is one position, not two."""
    put = HedgePosition(date(2014, 10, 1), date(2015, 9, 30), "put", 400_000,
                        leg_of="collar-2015")
    call = HedgePosition(date(2014, 10, 1), date(2015, 9, 30), "call", 400_000,
                         leg_of="collar-2015")
    vol, st = next_year_hedged_volume([put, call], RD)
    assert vol == pytest.approx(400_000)
    assert st["legs_collapsed"] == 1


def test_separate_collars_with_different_ids_both_count():
    a = HedgePosition(date(2014, 10, 1), date(2015, 3, 31), "collar", 100_000,
                      leg_of="c1")
    b = HedgePosition(date(2015, 4, 1), date(2015, 9, 30), "collar", 100_000,
                      leg_of="c2")
    vol, _ = next_year_hedged_volume([a, b], RD)
    assert vol == pytest.approx(200_000)


def test_instruments_are_not_weighted_in_the_primary():
    """Swaps, collars and puts enter at face volume. Delta weighting is a
    subset robustness and may never be promoted on a result."""
    common = (date(2014, 10, 1), date(2015, 9, 30))
    rows = [HedgePosition(*common, "swap", 100_000),
            HedgePosition(*common, "collar", 100_000, leg_of="c"),
            HedgePosition(*common, "put", 100_000)]
    vol, _ = next_year_hedged_volume(rows, RD)
    assert vol == pytest.approx(300_000)


# -------------------------------------------------------- fraction and U

def test_raw_ratio_and_u_units():
    r = raw_hedge_ratio(600_000, 1_000_000)
    assert r == pytest.approx(0.6)
    u = exposure_u(1_000_000, 600_000, 400_000_000)
    assert u == pytest.approx(400_000 / 400_000_000)     # Bbl per dollar
    assert fund(u, 10.0) == pytest.approx(0.01)          # dimensionless


@pytest.mark.parametrize("r,want", [
    (-0.1, "INVALID_NEGATIVE"), (0.0, "PRIMARY_ELIGIBLE"),
    (0.8, "PRIMARY_ELIGIBLE"), (1.0, "PRIMARY_ELIGIBLE"),
    (1.1, "FLAGGED_HORIZON_MISMATCH"),
    (SUSPECT_RATIO, "FLAGGED_HORIZON_MISMATCH"), (1.5, "REVIEW_REQUIRED"),
])
def test_ratio_bands(r, want):
    assert classify_ratio(r) == want


def test_a_ratio_above_one_is_held_out_of_the_primary():
    """The numerator looks forward 12 months and the denominator looks back 12,
    so a ratio above 1 is consistent with production growth, an acquisition, a
    horizon mismatch or a unit error -- not only with over-hedging."""
    assert not is_primary_eligible(1.1)
    assert not is_primary_eligible(1.5)
    assert is_primary_eligible(0.9)


def test_a_flagged_ratio_is_admissible_only_with_forward_production_support():
    assert is_primary_eligible(1.1, forward_supported=True)
    assert not is_primary_eligible(1.5, forward_supported=True),         "review band is never admitted, forward support or not"
    assert not is_primary_eligible(-0.05, forward_supported=True)


def test_no_net_short_claim_is_made_from_a_trailing_denominator():
    """`exposure_u` still computes a number above ratio 1 because the raw value
    is a diagnostic -- but that observation is not primary-eligible, so the
    negative sign never reaches the regression as evidence of a short."""
    u = exposure_u(1_000_000, 1_100_000, 100_000_000)
    assert u < 0
    assert not is_primary_eligible(raw_hedge_ratio(1_100_000, 1_000_000))


def test_the_suspect_threshold_is_a_data_quality_diagnostic_only():
    """1.25 separates 'probably a horizon or unit problem' from 'flagged'. It
    establishes nothing about economic net-short status at any value."""
    assert SUSPECT_RATIO == 1.25
    assert classify_ratio(1.24) == "FLAGGED_HORIZON_MISMATCH"
    assert classify_ratio(1.26) == "REVIEW_REQUIRED"


def test_denominator_bases_are_distinct_and_must_not_be_pooled_silently():
    assert DenominatorBasis.TRAILING_PRODUCTION != DenominatorBasis.FORWARD_GUIDANCE
    a = FirmQuarter("A", 201409, 1_000_000, 1_100_000, 500e6, 0.01)
    assert a.basis is DenominatorBasis.TRAILING_PRODUCTION
    assert not a.primary_eligible
    b = FirmQuarter("B", 201409, 1_000_000, 1_100_000, 500e6, 0.01,
                    basis=DenominatorBasis.FORWARD_GUIDANCE,
                    forward_supported=True)
    assert b.primary_eligible


def test_an_unusable_disclosure_state_is_never_primary_eligible():
    for st in (DisclosureState.NO_HEDGE_DISCLOSURE,
               DisclosureState.HEDGE_MENTIONED_UNQUANTIFIABLE,
               DisclosureState.EXTRACTION_FAILED):
        r = FirmQuarter("A", 201409, 1_000_000, 500_000, 500e6, 0.01, state=st)
        assert not r.primary_eligible, st


def test_zero_production_is_an_error_not_an_infinite_ratio():
    with pytest.raises(ValueError):
        raw_hedge_ratio(100.0, 0.0)


# ------------------------------------------------------------ falsifications

def rows_for_shuffle():
    return [
        FirmQuarter("A", 201409, 1_000_000, 800_000, 500e6, 0.01),
        FirmQuarter("B", 201409, 2_000_000, 0.0, 900e6, 0.02),
        FirmQuarter("C", 201409, 500_000, 250_000, 100e6, -0.01),
        FirmQuarter("D", 201409, 4_000_000, 1_000_000, 2_000e6, 0.00),
    ]


def test_hedge_only_shuffle_keeps_production_and_market_cap_with_the_firm():
    """The correction to revision 2: shuffling the whole of U destroyed the
    size structure too, so a surviving coefficient could not be told apart from
    a size effect. Here only the hedge fraction moves."""
    rows = rows_for_shuffle()
    shuffled = shuffle_hedge_only(rows, random.Random(0))
    original_fracs = sorted(r.hedge_fraction for r in rows)
    implied = sorted(1.0 - s * r.market_cap_usd / r.trailing_prod_bbl
                     for r, s in zip(rows, shuffled))
    assert implied == pytest.approx(original_fracs)


def test_hedge_only_shuffle_is_a_permutation_not_a_redraw():
    rows = rows_for_shuffle()
    shuffled = shuffle_hedge_only(rows, random.Random(7))
    got = sorted(round(1.0 - s * r.market_cap_usd / r.trailing_prod_bbl, 9)
                 for r, s in zip(rows, shuffled))
    want = sorted(round(r.hedge_fraction, 9) for r in rows)
    assert got == want


def test_shuffle_refuses_to_cross_quarters():
    rows = rows_for_shuffle()
    rows[0] = FirmQuarter("A", 201406, 1_000_000, 800_000, 500e6, 0.01)
    with pytest.raises(ValueError):
        shuffle_hedge_only(rows, random.Random(0))


def test_stale_falsification_stales_only_the_hedge_fraction():
    """Production, market cap and ORF stay current; replacing the whole vector
    would test nothing more specific than 'old data is worse'."""
    r = FirmQuarter("A", 201409, 1_000_000, 800_000, 500e6, 0.01)
    current = r.u
    stale = stale_hedge_u(r, stale_hedge_fraction=0.2)
    assert current == pytest.approx(200_000 / 500e6)
    assert stale == pytest.approx(800_000 / 500e6)
    # the denominator and the production are untouched
    assert stale * 500e6 / 1_000_000 == pytest.approx(1.0 - 0.2)


def test_stale_equals_current_when_the_hedge_book_did_not_change():
    r = FirmQuarter("A", 201409, 1_000_000, 800_000, 500e6, 0.01)
    assert stale_hedge_u(r, r.hedge_fraction) == pytest.approx(r.u)


# ------------------------------------------- the frozen cross-filing assembly

from datetime import datetime                                     # noqa: E402

from marketlab.studies.hedge_exposure import (                    # noqa: E402
    MAX_PRODUCTION_AGE_DAYS, OLD_PRODUCTION_GAP_DAYS, assemble,
)

CUTOFF = datetime(2014, 9, 30)


def hdoc(period_end=date(2014, 6, 30), bbl=600_000, acc="h1",
         accept=datetime(2014, 8, 5)):
    return {"accession": acc, "acceptance": accept, "period_end": period_end,
            "hedged_bbl_at_formation": bbl}


def pdoc(period_end=date(2013, 12, 31), bbl=1_000_000, acc="p1",
         accept=datetime(2014, 3, 1), basis=DenominatorBasis.TRAILING_PRODUCTION):
    return {"accession": acc, "acceptance": accept, "period_end": period_end,
            "production_bbl": bbl, "basis": basis}


def test_numerator_and_denominator_may_come_from_different_filings():
    """Deliberate, not an error: the 10-Q carries the fresher hedge book and
    frequently omits production."""
    obs, st = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                       hedge_doc=hdoc(), production_doc=pdoc(),
                       market_cap_usd=500e6)
    assert st is DisclosureState.QUANTIFIED_HEDGE
    assert obs.hedge_accession != obs.production_accession
    assert obs.raw_hedge_ratio == pytest.approx(0.6)
    assert obs.u == pytest.approx(400_000 / 500e6)
    assert obs.primary_eligible


def test_knowable_at_is_the_later_of_the_two_component_timestamps():
    obs, _ = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                      hedge_doc=hdoc(accept=datetime(2014, 8, 5)),
                      production_doc=pdoc(accept=datetime(2014, 3, 1)),
                      market_cap_usd=500e6)
    assert obs.knowable_at == datetime(2014, 8, 5)
    assert obs.knowable_at < CUTOFF


def test_a_component_accepted_after_the_cutoff_is_refused():
    with pytest.raises(ValueError):
        assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                 hedge_doc=hdoc(accept=datetime(2014, 10, 20)),
                 production_doc=pdoc(), market_cap_usd=500e6)


def test_production_older_than_450_days_is_excluded_as_stale():
    """Measured from the PRODUCTION PERIOD END, not the acceptance date -- a
    late filing does not make an old production year current."""
    old = pdoc(period_end=date(2013, 6, 30))          # 457 days before cutoff
    assert (CUTOFF.date() - date(2013, 6, 30)).days > MAX_PRODUCTION_AGE_DAYS
    obs, st = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                       hedge_doc=hdoc(), production_doc=old, market_cap_usd=500e6)
    assert obs is None
    assert st is DisclosureState.STALE_PRODUCTION_DENOMINATOR


def test_production_just_inside_450_days_is_kept():
    edge = pdoc(period_end=CUTOFF.date() - timedelta(days=MAX_PRODUCTION_AGE_DAYS))
    obs, st = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                       hedge_doc=hdoc(), production_doc=edge, market_cap_usd=500e6)
    assert st is DisclosureState.QUANTIFIED_HEDGE
    assert obs.production_age_days == MAX_PRODUCTION_AGE_DAYS


def test_an_expired_hedge_book_is_not_carried_forward():
    """'Last quarter disclosed hedges, current quarter silent' becomes neither
    zero nor an automatic carry-forward."""
    obs, st = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                       hedge_doc=hdoc(bbl=0.0), production_doc=pdoc(),
                       market_cap_usd=500e6)
    assert obs is None
    assert st is DisclosureState.HEDGE_EXPIRED_AT_FORMATION


def test_zero_hedge_volume_is_only_zero_when_the_filing_says_so():
    obs, st = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                       hedge_doc=hdoc(bbl=0.0), production_doc=pdoc(),
                       market_cap_usd=500e6, explicitly_unhedged=True)
    assert st is DisclosureState.EXPLICITLY_UNHEDGED
    assert obs.raw_hedge_ratio == 0.0
    assert obs.primary_eligible


def test_no_hedge_disclosure_at_all_is_missing_not_zero():
    obs, st = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                       hedge_doc=None, production_doc=pdoc(), market_cap_usd=500e6)
    assert obs is None and st is DisclosureState.NO_HEDGE_DISCLOSURE


def test_no_production_at_all_is_not_an_oil_producer():
    obs, st = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                       hedge_doc=hdoc(), production_doc=None, market_cap_usd=500e6)
    assert obs is None and st is DisclosureState.NOT_OIL_PRODUCER


def test_old_production_flag_is_diagnostic_and_never_exclusionary():
    far = pdoc(period_end=date(2013, 12, 31))         # 181 days before the hedge
    obs, st = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                       hedge_doc=hdoc(period_end=date(2014, 6, 30)),
                       production_doc=far, market_cap_usd=500e6)
    assert obs.source_gap_days > OLD_PRODUCTION_GAP_DAYS
    assert obs.old_production_flag is True
    assert obs.primary_eligible, "the flag must not exclude"


def test_same_filing_sources_carry_a_zero_gap_and_no_flag():
    d = date(2014, 6, 30)
    obs, _ = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                      hedge_doc=hdoc(period_end=d, acc="x1"),
                      production_doc=pdoc(period_end=d, acc="x1"),
                      market_cap_usd=500e6)
    assert obs.source_gap_days == 0 and obs.old_production_flag is False


def test_denominator_basis_is_carried_through_not_inferred():
    obs, _ = assemble(security="A", quarter=201409, formation_cutoff=CUTOFF,
                      hedge_doc=hdoc(),
                      production_doc=pdoc(basis=DenominatorBasis.FORWARD_GUIDANCE),
                      market_cap_usd=500e6)
    assert obs.denominator_basis is DenominatorBasis.FORWARD_GUIDANCE


def test_the_450_day_limit_is_the_frozen_value():
    assert MAX_PRODUCTION_AGE_DAYS == 450
