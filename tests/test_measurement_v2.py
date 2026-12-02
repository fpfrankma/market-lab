"""MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V2 -- parser fixtures.

Each test names the v1 defect it exists to prevent. The adversarial period
fixture (`Q1=2, Q2 YTD=4, Q3 YTD=6, annual=8 -> 8`) is required by the measurement charter
and appears in both total-volume and daily-rate form.

No returns, prices or market data appear anywhere in this file.
"""

from __future__ import annotations

from datetime import date

import pytest

from marketlab.measurement.hedges import (HedgeState, extract_hedges,
                                          parse_contract_period)
from marketlab.measurement.production import (PLAUSIBLE_MAX_BBL,
                                              ProductionState,
                                              extract_production)
from marketlab.measurement.tables import read_tables
from marketlab.measurement.units import (Commodity, Dimension, TimeBasis,
                                         as_number, classify_commodity,
                                         parse_period, parse_scale, parse_unit,
                                         scale_is_currency, to_barrels)


def _doc(*tables: str) -> str:
    return "<html><body>" + "".join(tables) + "</body></html>"


# ==========================================================================
# units -- petroleum notation
# ==========================================================================

class TestUnits:
    def test_m_means_thousand_not_million(self):
        """`M` is Roman thousand. Reading it as mega is a clean 1,000x error."""
        assert parse_unit("MBbl").multiplier == 1e3
        assert parse_unit("MMBbl").multiplier == 1e6
        assert parse_unit("Bbl").multiplier == 1.0
        assert to_barrels(25, parse_unit("MBbl"))[0] == 25_000
        assert to_barrels(25, parse_unit("MMBbl"))[0] == 25_000_000

    def test_no_default_unit(self):
        """v1 fell back to `mbbl`, silently multiplying by 1,000."""
        assert parse_unit("Oil") is None
        assert to_barrels(25, None)[0] is None

    def test_price_is_not_a_volume(self):
        """`(per Bbl)` contains 'Bbl' and is still a price (defect H1)."""
        for t in ("(per Bbl)", "$ per Bbl", "Weighted Average Floor Price (per Bbl)"):
            assert parse_unit(t).dimension is Dimension.PRICE
            assert to_barrels(110.0, parse_unit(t))[0] is None

    def test_currency_is_not_a_volume(self):
        """The Encore failure: a fair value in thousands read as barrels."""
        u = parse_unit("Asset Fair Market Value (In thousands)")
        assert u.dimension is Dimension.CURRENCY
        v, why = to_barrels(342_063, u, 1e3)
        assert v is None and "CURRENCY" in why

    def test_boe_and_gas_refused(self):
        """Oil is never inferred from BOE with a guessed mix."""
        v, why = to_barrels(100, parse_unit("MBoe"))
        assert v is None and "BOE" in why
        v, why = to_barrels(100, parse_unit("Bcf"))
        assert v is None and "GAS" in why

    def test_daily_rate_needs_days(self):
        """Defect H2: a rate is not a volume until multiplied by covered days."""
        u = parse_unit("Bbls/D")
        assert u.time_basis is TimeBasis.PER_DAY
        assert to_barrels(11_630, u)[0] is None
        assert to_barrels(11_630, u, None, 365)[0] == 11_630 * 365

    def test_scale_parsing(self):
        assert parse_scale("($ in millions)") == 1e6
        assert parse_scale("(in thousands)") == 1e3
        assert parse_scale("no scale here") is None

    def test_number_parsing_rejects_non_numbers(self):
        assert as_number("1,234.5") == 1234.5
        assert as_number("(5,000)") == -5000
        assert as_number("—") is None
        assert as_number("2009(a)") is None


class TestConcepts:
    @pytest.mark.parametrize("label,expected", [
        ("Oil (mmbbl)(a)", Commodity.CRUDE_OIL),
        ("Crude oil", Commodity.CRUDE_OIL),
        ("Oil and condensate", Commodity.OIL_AND_CONDENSATE),
        ("Oil and NGLs", Commodity.LIQUIDS),
        ("Total liquids", Commodity.LIQUIDS),
        ("NGLs", Commodity.NGL),
        ("Natural gas equivalent (bcfe)", Commodity.BOE),
        ("Natural gas (bcf)", Commodity.GAS),
        # A combined revenue caption names no single production concept.
        ("Natural Gas and Oil Sales ($ in millions)", Commodity.UNKNOWN),
    ])
    def test_production_concepts_are_distinct(self, label, expected):
        assert classify_commodity(label) is expected


# ==========================================================================
# table structure
# ==========================================================================

class TestTableStructure:
    def test_colspan_and_stacked_headers(self):
        html = """<table>
          <tr><td></td><td colspan="2">Three Months Ended</td>
                       <td colspan="2">Nine Months Ended</td></tr>
          <tr><td></td><td>2011</td><td>2010</td><td>2011</td><td>2010</td></tr>
          <tr><td>Oil (mmbbl)</td><td>8.7</td><td>4.5</td><td>21.9</td><td>12.8</td></tr>
        </table>"""
        t = read_tables(_doc(html))[0]
        assert t.n_header_rows == 2
        assert t.column_header(1) == "Three Months Ended 2011"
        assert t.column_header(3) == "Nine Months Ended 2011"
        assert t.row_label(2) == "Oil (mmbbl)"

    def test_year_in_first_column_is_a_label_not_data(self):
        """Half of defect H3: `2009` read as the number 2009 ended the label."""
        html = ("<table><tr><td>Period</td><td>Volume (Bbl)</td></tr>"
                "<tr><td>2010</td><td>880</td></tr></table>")
        t = read_tables(_doc(html))[0]
        assert t.row_label(1) == "2010"

    def test_column_scale_does_not_leak_across_columns(self):
        """A `(In thousands)` money column must not scale the barrel column.

        Applying it table-wide is an exact 1,000x error manufactured from two
        individually correct readings.
        """
        html = """<table>
          <tr><td>Period</td><td>Swap Volume (Bbl)</td>
              <td>Fair Value (In thousands)</td></tr>
          <tr><td>2010</td><td>2,000</td><td>17,618</td></tr>
        </table>"""
        t = read_tables(_doc(html))[0]
        assert t.scale() is None                     # caption declares nothing
        assert t.column_scale(1) is None             # the Bbl column
        assert t.column_scale(2) == 1e3              # the money column only


# ==========================================================================
# production
# ==========================================================================

_ADVERSARIAL = """
<p>Net Production for the periods indicated:</p>
<table>
  <tr><td></td><td>Three Months Ended March 31, 2013</td>
      <td>Six Months Ended June 30, 2013</td>
      <td>Nine Months Ended September 30, 2013</td>
      <td>Year Ended December 31, 2013</td></tr>
  <tr><td>Oil (MMBbl)</td><td>2</td><td>4</td><td>6</td><td>8</td></tr>
</table>"""


class TestPeriodDoubleCounting:
    def test_overlapping_periods_are_never_summed(self):
        """Q1=2, YTD6=4, YTD9=6, annual=8 -> the answer is 8."""
        r = extract_production(_doc(_ADVERSARIAL), date(2013, 12, 31))
        assert r.state is ProductionState.QUANTIFIED
        assert r.barrels == 8_000_000          # not 20,000,000
        assert r.period.months == 12
        assert any("de-duplication" in n for n in r.notes)

    def test_same_fixture_as_daily_rates(self):
        """The same trap in rate form: the annual rate is not the sum of them."""
        html = """
        <p>Average daily production:</p>
        <table>
          <tr><td></td><td>Three Months Ended March 31, 2013</td>
              <td>Year Ended December 31, 2013</td></tr>
          <tr><td>Oil (Bbls/d)</td><td>1,000</td><td>1,200</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2013, 12, 31))
        assert r.state is ProductionState.QUANTIFIED
        assert r.period.months == 12
        assert r.barrels == pytest.approx(1_200 * 365, rel=0.01)

    def test_quarterly_filing_keeps_the_ytd_period(self):
        r = extract_production(_doc(_ADVERSARIAL), date(2013, 9, 30))
        assert r.barrels == 6_000_000
        assert r.period.months == 9


class TestProductionDefects:
    def test_currency_row_is_not_production(self):
        """The Chesapeake failure, reduced: $4,698 million of oil sales."""
        html = """
        <p>Net Production and Sales:</p>
        <table>
          <tr><td></td><td>Nine Months Ended September 30, 2011</td></tr>
          <tr><td>Oil (mmbbl)</td><td>21.9</td></tr>
          <tr><td>Oil sales ($ in millions)</td><td>4,698</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2011, 9, 30))
        assert r.barrels == 21_900_000
        assert r.chosen.row_label.startswith("Oil (mmbbl)")

    def test_max_is_not_the_selection_rule(self):
        """v1 took `max()` over every number matching 'oil'."""
        html = """
        <p>Production:</p>
        <table>
          <tr><td></td><td>Year Ended December 31, 2012</td></tr>
          <tr><td>Oil (MBbl)</td><td>500</td></tr>
          <tr><td>Natural gas equivalent (MBoe)</td><td>9,999</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2012, 12, 31))
        assert r.barrels == 500_000
        assert "BOE" in r.refused_concepts

    def test_boe_only_filer_is_unquantifiable_not_guessed(self):
        html = """
        <p>Production:</p>
        <table>
          <tr><td></td><td>Year Ended December 31, 2012</td></tr>
          <tr><td>Total production (MBoe)</td><td>4,000</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2012, 12, 31))
        assert r.state is ProductionState.UNQUANTIFIABLE
        assert r.barrels is None

    def test_reserves_are_not_production(self):
        html = """
        <p>Proved reserves and production:</p>
        <table>
          <tr><td></td><td>Year Ended December 31, 2012</td></tr>
          <tr><td>Proved developed oil reserves (MBbl)</td><td>120,000</td></tr>
          <tr><td>Oil production (MBbl)</td><td>1,500</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2012, 12, 31))
        assert r.barrels == 1_500_000

    def test_implausible_magnitude_is_flagged_not_clipped(self):
        """never clip a bad extraction into plausibility."""
        html = """
        <p>Production:</p>
        <table>
          <tr><td></td><td>Year Ended December 31, 2012</td></tr>
          <tr><td>Oil (MMBbl)</td><td>4,698</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2012, 12, 31))
        assert r.state is ProductionState.REVIEW_REQUIRED
        assert r.barrels == 4_698_000_000        # reported unchanged
        assert r.barrels > PLAUSIBLE_MAX_BBL
        assert any("NOT clipped" in n for n in r.notes)

    def test_table_scale_applies_when_the_caption_supplies_the_unit(self):
        html = """
        <p>Production volumes (in thousands of barrels):</p>
        <table>
          <tr><td></td><td>Year Ended December 31, 2012</td></tr>
          <tr><td>Oil</td><td>1,500</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2012, 12, 31))
        assert r.barrels == 1_500_000

    def test_explicit_unit_is_not_scaled_twice(self):
        """`MBbl` under an `(in thousands)` caption is not 1,000,000x."""
        html = """
        <p>Selected data (in thousands):</p>
        <table>
          <tr><td></td><td>Year Ended December 31, 2012</td></tr>
          <tr><td>Oil production (MBbl)</td><td>1,500</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2012, 12, 31))
        assert r.barrels == 1_500_000


# ==========================================================================
# hedges
# ==========================================================================

class TestContractPeriods:
    @pytest.mark.parametrize("label,start,end", [
        ("2010", date(2010, 1, 1), date(2010, 12, 31)),
        ("2009(a)", date(2009, 1, 1), date(2009, 12, 31)),
        ("First Quarter 2011", date(2011, 1, 1), date(2011, 3, 31)),
        ("Q3 2012", date(2012, 7, 1), date(2012, 9, 30)),
        ("Jan 2011 - Dec 2011", date(2011, 1, 1), date(2011, 12, 31)),
        ("July - December 2011", date(2011, 7, 1), date(2011, 12, 31)),
    ])
    def test_contract_period_forms(self, label, start, end):
        assert parse_contract_period(label) == (start, end)

    def test_unreadable_period_is_not_guessed(self):
        assert parse_contract_period("Various") == (None, None)


class TestHedgeDefects:
    def test_daily_rate_expanded_by_covered_days(self):
        """Defect H2, and the year carried down from a section row (H3)."""
        html = """
        <p>Our open oil derivative contracts as of December 31, 2008:</p>
        <table>
          <tr><td>Period</td><td>Average Daily Swap Volume (Bbl)</td>
              <td>Weighted Average Swap Price (per Bbl)</td></tr>
          <tr><td>2009</td><td></td><td></td></tr>
          <tr><td></td><td>2,000</td><td>90.46</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2008, 12, 31))
        assert r.state is HedgeState.QUANTIFIED
        assert r.qualifying_bbl == 2_000 * 365
        p = r.positions[0]
        assert p.time_basis is TimeBasis.PER_DAY and p.covered_days == 365
        assert p.strike == 90.46

    def test_fair_value_column_is_never_a_volume(self):
        """The Encore failure: $342,063 thousand read as 342,063 barrels."""
        html = """
        <p>Our open oil derivative contracts as of December 31, 2008:</p>
        <table>
          <tr><td>Period</td><td>Average Daily Swap Volume (Bbl)</td>
              <td>Asset Fair Market Value (In thousands)</td></tr>
          <tr><td>2009</td><td>1,000</td><td>342,063</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2008, 12, 31))
        assert r.qualifying_bbl == 1_000 * 365
        assert all(p.raw_volume != 342_063 for p in r.positions)

    def test_monthly_volume_is_expanded_by_the_interval(self):
        html = """
        <p>Our oil swaps as of December 31, 2010:</p>
        <table>
          <tr><td>Period</td><td>Volume (Bbl per month)</td></tr>
          <tr><td>2011</td><td>30,000</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2010, 12, 31))
        assert r.positions[0].per_month
        assert r.qualifying_bbl == pytest.approx(30_000 * 12, rel=0.02)

    def test_mbbl_hedge_volume_is_thousands(self):
        html = """
        <p>Our oil swaps as of December 31, 2010:</p>
        <table>
          <tr><td>Period</td><td>Swap Volume (MBbl)</td></tr>
          <tr><td>2011</td><td>1,200</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2010, 12, 31))
        assert r.qualifying_bbl == 1_200_000

    def test_collar_legs_counted_once(self):
        """A costless collar's put and call sit on the same barrels."""
        html = """
        <p>Our oil collars as of December 31, 2010:</p>
        <table>
          <tr><td>Period</td><td>Floor Volume (Bbl)</td><td>Floor Price (per Bbl)</td>
              <td>Ceiling Volume (Bbl)</td><td>Ceiling Price (per Bbl)</td></tr>
          <tr><td>2011</td><td>500,000</td><td>70.00</td><td>500,000</td><td>95.00</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2010, 12, 31))
        assert r.qualifying_bbl == 500_000          # not 1,000,000
        assert any(p.leg_of for p in r.positions)

    def test_short_leg_adds_no_protection(self):
        """A sold put in a three-way does not extend the floor."""
        html = """
        <p>Our oil contracts as of December 31, 2008:</p>
        <table>
          <tr><td>Period</td><td>Average Daily Floor Volume (Bbl)</td>
              <td>Average Daily Short Floor Volume (Bbl)</td></tr>
          <tr><td>2009</td><td>1,000</td><td>(5,000)</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2008, 12, 31))
        assert r.qualifying_bbl == 1_000 * 365
        short = [p for p in r.positions if p.is_short_leg]
        assert short and short[0].raw_volume == 5_000   # recorded, not counted

    def test_unlabelled_table_is_not_assumed_to_be_oil(self):
        """Defect H4: v1 admitted a table only because it was not *gas*."""
        html = """
        <p>Our natural gas swap contracts as of December 31, 2010:</p>
        <table>
          <tr><td>Period</td><td>Swap Volume (MMBtu)</td></tr>
          <tr><td>2011</td><td>1,200,000</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2010, 12, 31))
        assert r.qualifying_bbl in (None, 0.0)

    def test_basis_positions_excluded(self):
        html = """
        <p>Our oil basis differential swaps as of December 31, 2010:</p>
        <table>
          <tr><td>Period</td><td>Swap Volume (MBbl)</td></tr>
          <tr><td>2011</td><td>1,200</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2010, 12, 31))
        assert r.state is HedgeState.BASIS_ONLY
        assert r.qualifying_bbl == 0.0

    def test_a_separately_named_book_is_excluded(self):
        """A filing may print a second, separately named derivative book.

        Encore Acquisition Company's 10-K prints both "our" contracts and
        "EAC's" contracts, and EAC is itself the registrant -- the second
        table is a sub-consolidation breakout. Whether the second book belongs
        to a parent, an affiliate or a slice of the registrant, it must not be
        added to the first-person book.
        """
        html = """
        <p>The following table summarizes our open oil derivative contracts as of
        December 31, 2008:</p>
        <table>
          <tr><td>Period</td><td>Swap Volume (MBbl)</td></tr>
          <tr><td>2009</td><td>1,000</td></tr>
        </table>
        <p>The following table summarizes EAC's open oil derivative contracts as of
        December 31, 2008:</p>
        <table>
          <tr><td>Period</td><td>Swap Volume (MBbl)</td></tr>
          <tr><td>2009</td><td>7,500</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2008, 12, 31))
        assert r.qualifying_bbl == 1_000_000
        assert any("separately named book" in n for n in r.notes)

    def test_explicit_no_hedging_is_not_missing_data(self):
        html = ("<p>We had no commodity derivative instruments outstanding at "
                "December 31, 2010. Our oil production was unhedged.</p>")
        r = extract_hedges(_doc(html), date(2010, 12, 31))
        assert r.state is HedgeState.EXPLICITLY_UNHEDGED
        assert r.qualifying_bbl == 0.0

    def test_silence_is_not_zero_hedging(self):
        r = extract_hedges(_doc("<p>Our oil wells are in Texas.</p>"),
                           date(2010, 12, 31))
        assert r.state is HedgeState.NO_DISCLOSURE
        assert r.qualifying_bbl is None


class TestPowersOfTen:
    """the classic multiplier signatures must not reappear."""

    def test_no_thousand_or_day_multiplier_on_a_plain_barrel_table(self):
        html = """
        <p>Our oil swaps as of December 31, 2010:</p>
        <table>
          <tr><td>Period</td><td>Swap Volume (Bbl)</td></tr>
          <tr><td>2011</td><td>730,000</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2010, 12, 31))
        got = r.qualifying_bbl
        for bad in (10, 100, 365, 1_000, 1_000_000, 365_000):
            assert got != 730_000 * bad
            assert got != 730_000 / bad
        assert got == 730_000

# ==========================================================================
# defect classes found by adjudicating gold-sample DEV filings
# ==========================================================================

class TestSectionGovernance:
    """P6. A section row states the concept once; the rows beneath carry only
    a unit. Reading row labels alone cannot tell production from reserves."""

    _DENBURY = """
    <p>Selected Financial Data (In thousands, unaudited)</p>
    <table>
      <tr><td></td><td>Year Ended December 31, 2007</td></tr>
      <tr><td>Revenues</td><td>971,950</td></tr>
      <tr><td>Production (Daily):</td><td></td></tr>
      <tr><td>Oil (Bbls)</td><td>27,925</td></tr>
      <tr><td>Natural gas (Mcf)</td><td>97,141</td></tr>
      <tr><td>Unit Sales Price (excluding derivatives):</td><td></td></tr>
      <tr><td>Oil (per Bbl)</td><td>69.80</td></tr>
      <tr><td>Proved Reserves:</td><td></td></tr>
      <tr><td>Oil (MBbls)</td><td>134,978</td></tr>
    </table>"""

    def test_reserves_under_a_section_are_not_production(self):
        r = extract_production(_doc(self._DENBURY), date(2007, 12, 31))
        assert r.barrels == 27_925 * 365
        assert r.chosen.row_label.startswith("Oil (Bbls)")

    def test_caption_scale_does_not_reach_a_row_with_its_own_unit(self):
        """P10. "(In thousands)" governs the dollar rows, not `Oil (Bbls)`.

        Applying it here is exactly 1,000x, built from two correct readings.
        """
        r = extract_production(_doc(self._DENBURY), date(2007, 12, 31))
        assert r.barrels == 27_925 * 365          # not 10,192,625,000
        assert r.chosen.quantity.table_scale is None

    def test_unit_only_row_takes_its_concept_from_the_unit(self):
        """A row labelled `Bbls/d` beside `Mcf/d` is the oil row."""
        html = """
        <p>Operating statistics for the quarter:</p>
        <table>
          <tr><td></td><td>Three Months Ended March 31, 2008</td></tr>
          <tr><td>Average daily production:</td><td></td></tr>
          <tr><td>Bbls/d</td><td>30,164</td></tr>
          <tr><td>Mcf/d</td><td>88,419</td></tr>
          <tr><td>BOE/d</td><td>44,900</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2008, 3, 31))
        assert r.barrels == 30_164 * 91
        assert r.chosen.row_label == "Bbls/d"

    def test_a_per_share_caption_does_not_disqualify_the_table(self):
        """P7. "In thousands, except per share data" says nothing about the
        production rows beneath it."""
        html = """
        <p>In thousands, except per share and unit data. Operating results:</p>
        <table>
          <tr><td></td><td>Nine Months Ended September 30, 2011</td></tr>
          <tr><td>Net income per common share - basic</td><td>1.31</td></tr>
          <tr><td>Average daily production volumes:</td><td></td></tr>
          <tr><td>Bbls/d</td><td>60,007</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2011, 9, 30))
        assert r.barrels == 60_007 * 273


class TestPeriodPrecision:
    def test_month_end_periods_use_exact_day_counts(self):
        """Nine months ended 30 September is 273 days, not 274."""
        assert parse_period("Nine Months Ended September 30, 2011").days == 273
        assert parse_period("Three Months Ended March 31, 2008").days == 91
        assert parse_period("Year Ended December 31, 2008").days == 366

    def test_ordinal_quarter_headers(self):
        """P8. "First Quarter 2011" is a period with no "ended" in sight."""
        p = parse_period("Average Daily Production (Bbls/d) Third Quarter 2011")
        assert p.months == 3 and p.end == date(2011, 9, 30)


class TestScopeSelection:
    def test_company_total_beats_a_segment_subtotal(self):
        """P9. Segment volumes are a subset of the company total."""
        html = """
        <p>Average daily production by area:</p>
        <table>
          <tr><td></td><td>Nine Months Ended September 30, 2011</td></tr>
          <tr><td>Tertiary oil production (Bbls/d)</td><td>30,771</td></tr>
        </table>
        <p>Average daily production volumes:</p>
        <table>
          <tr><td></td><td>Nine Months Ended September 30, 2011</td></tr>
          <tr><td>Oil (Bbls/d)</td><td>60,007</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2011, 9, 30))
        assert r.barrels == 60_007 * 273
        assert any("most inclusive" in n for n in r.notes)


class TestHedgeScheduleShapes:
    def test_subtotal_row_is_not_added_to_its_components(self):
        """H9. Denbury prints each instrument and then a quarter total."""
        html = """
        <p>Our outstanding commodity derivative contracts as of September 30, 2011:</p>
        <table>
          <tr><td>Year</td><td>Bbls/d</td></tr>
          <tr><td>2011 Oct - Dec Swap</td><td>625</td></tr>
          <tr><td>Collar</td><td>45,500</td></tr>
          <tr><td>Put</td><td>6,625</td></tr>
          <tr><td>Total Oct - Dec 2011</td><td>52,750</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2011, 9, 30))
        assert r.qualifying_bbl == 52_750 * 92        # not 105,500 x 92
        assert any("subtotal" in n for n in r.notes)

    def test_unit_declared_only_by_a_section_row(self):
        """H10. Chesapeake heads the block "Oil (mbbl):" and titles the
        column nothing but "Volume"."""
        html = """
        <p>Our open natural gas and oil derivative instruments as of
           September 30, 2011:</p>
        <table>
          <tr><td></td><td>September 30, 2011 Volume</td>
              <td>September 30, 2011 Fair Value</td></tr>
          <tr><td>Oil (mbbl):</td><td></td><td></td></tr>
          <tr><td>Fixed-price swaps</td><td>2,808</td><td>11</td></tr>
          <tr><td>Call options</td><td>89,243</td><td>(946)</td></tr>
          <tr><td>Total oil</td><td>92,051</td><td>(935)</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2011, 9, 30))
        assert r.qualifying_bbl == 2_808_000        # sold calls add no floor
        assert all(p.raw_volume != 92_051 for p in r.positions)

    def test_negative_volume_is_a_written_position(self):
        """H11. A parenthesised volume is sold, not a negative quantity."""
        html = """
        <p>Our open oil derivative instruments as of September 30, 2011:</p>
        <table>
          <tr><td></td><td>September 30, 2011 Volume</td></tr>
          <tr><td>Oil (mbbl):</td><td></td></tr>
          <tr><td>Fixed-price swaps</td><td>2,808</td></tr>
          <tr><td>Put options</td><td>(16,560)</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2011, 9, 30))
        assert r.qualifying_bbl == 2_808_000
        sold = [p for p in r.positions if p.is_short_leg]
        assert sold and sold[0].raw_volume == 16_560

    def test_prior_period_comparative_column_is_excluded(self):
        """H12. The book as at last year-end was never outstanding now."""
        html = """
        <p>Our open oil derivative instruments as of September 30, 2011:</p>
        <table>
          <tr><td></td><td>September 30, 2011 Volume</td>
              <td>December 31, 2010 Volume</td></tr>
          <tr><td>Oil (mbbl):</td><td></td><td></td></tr>
          <tr><td>Fixed-price swaps</td><td>2,808</td><td>4,385</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2011, 9, 30))
        assert r.qualifying_bbl == 2_808_000        # not 7,193,000

    def test_bare_month_range_takes_the_year_from_above(self):
        """H13. The schedule states the year once, then bare quarters."""
        html = """
        <p>Our outstanding oil derivative contracts as of September 30, 2011:</p>
        <table>
          <tr><td>Year</td><td>Bbls/d</td></tr>
          <tr><td>2012 Jan - Mar Swap</td><td>1,000</td></tr>
          <tr><td>Apr-June Swap</td><td>1,000</td></tr>
          <tr><td>July-Sept Swap</td><td>1,000</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2011, 9, 30))
        spans = sorted((p.start, p.end) for p in r.positions)
        assert spans == [(date(2012, 1, 1), date(2012, 3, 31)),
                         (date(2012, 4, 1), date(2012, 6, 30)),
                         (date(2012, 7, 1), date(2012, 9, 30))]
        assert r.qualifying_bbl == 1_000 * (91 + 91 + 92)

    def test_period_declared_in_the_stub_column_header(self):
        """H14. Encore heads column 0 "Period July - Dec. 2008" and leaves
        the rows beneath unlabelled."""
        html = """
        <p>The following table summarizes our open oil derivative contracts
           as of June 30, 2008:</p>
        <table>
          <tr><td>Period July - Dec. 2008</td>
              <td>Average Daily Swap Volume (Bbls)</td></tr>
          <tr><td></td><td>5,000</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2008, 6, 30))
        assert r.positions[0].start == date(2008, 7, 1)
        assert r.positions[0].end == date(2008, 12, 31)
        assert r.qualifying_bbl == 5_000 * 184

    def test_a_gas_block_inside_an_oil_table_is_not_oil(self):
        """H8. Denbury prints both commodities in one table, each with its
        own unit header mid-body."""
        html = """
        <p>Our oil and natural gas derivative contracts at December 31, 2007:</p>
        <table>
          <tr><td>Crude Oil Contracts:</td><td></td></tr>
          <tr><td>Type of Contract and Period</td><td>Bbls/d</td></tr>
          <tr><td>Swap Contracts</td><td></td></tr>
          <tr><td>Jan. 2008 - Dec. 2008</td><td>2,000</td></tr>
          <tr><td>Natural Gas Contracts:</td><td></td></tr>
          <tr><td>Type of Contract and Period</td><td>MMBtu/d</td></tr>
          <tr><td>Swap Contracts</td><td></td></tr>
          <tr><td>Jan. 2008 - Dec. 2008</td><td>20,000</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2007, 12, 31))
        assert r.qualifying_bbl == 2_000 * 366
        assert all(p.raw_volume != 20_000 for p in r.positions)

# ==========================================================================
# concept traps: things that look like oil volumes and are not
# ==========================================================================

class TestConceptTraps:
    def test_dollar_scale_never_multiplies_barrels(self):
        """P16. Rex Energy: "Production and Revenue by Region ($ in thousands)".

        The scale is real and belongs to the revenue columns. Applied to the
        barrel column it gave 776,185,000 for a company producing 776,185.
        """
        assert scale_is_currency("($ in thousands)")
        assert scale_is_currency("(in millions, except per share amounts)")
        assert not scale_is_currency("(in thousands of barrels)")
        html = """
        <p>Production and Revenue by Region ($ in thousands)</p>
        <table>
          <tr><td></td><td>Year Ended December 31, 2010</td></tr>
          <tr><td>Oil Production (Bbls)</td><td>776,185</td></tr>
          <tr><td>Oil Revenue</td><td>57,894</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2010, 12, 31))
        assert r.barrels == 776_185

    def test_a_hedge_schedule_is_not_production(self):
        """P18. Its rows say "volume" and carry barrel units, and being a
        multi-year total it dwarfs a quarter's output."""
        html = """
        <p>Production and derivative volumes:</p>
        <table>
          <tr><td></td><td>Three Months Ended March 31, 2013</td></tr>
          <tr><td>Oil production (Bbl)</td><td>1,422,000</td></tr>
        </table>
        <table>
          <tr><td></td><td>Three Months Ended March 31, 2013</td></tr>
          <tr><td>Total volume hedged (Bbl)</td><td>4,452,000</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2013, 3, 31))
        assert r.barrels == 1_422_000
        assert "HEDGE_SCHEDULE" in r.refused_concepts

    def test_a_reserve_row_marks_its_section(self):
        """P19. Arena Resources: only two rows of three name a category, and
        the third is 59.7 million barrels that reads like a production total."""
        html = """
        <p>Production volumes and our proved oil and natural gas reserves
           are shown below.</p>
        <table>
          <tr><td></td><td>For the Years Ended December 31, 2009</td></tr>
          <tr><td>Oil (Bbls)</td><td></td></tr>
          <tr><td>Developed</td><td>21,144,906</td></tr>
          <tr><td>Undeveloped</td><td>38,570,606</td></tr>
          <tr><td>Total</td><td>59,715,512</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2009, 12, 31))
        assert r.state is not ProductionState.QUANTIFIED
        assert "RESERVES" in r.refused_concepts

    def test_an_explicit_production_row_clears_the_reserve_mark(self):
        html = """
        <p>Reserves and production:</p>
        <table>
          <tr><td></td><td>Year Ended December 31, 2012</td></tr>
          <tr><td>Proved developed oil reserves (MBbl)</td><td>120,000</td></tr>
          <tr><td>Oil production (MBbl)</td><td>1,500</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2012, 12, 31))
        assert r.barrels == 1_500_000

    def test_refinery_throughput_is_not_production(self):
        """P20. Marathon refined 1,010 MBbl/d it did not produce."""
        html = """
        <p>Refining operations:</p>
        <table>
          <tr><td></td><td>2007</td></tr>
          <tr><td>Crude oil refined (thousands of barrels per day)</td>
              <td>1,010</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2007, 12, 31))
        assert r.state is not ProductionState.QUANTIFIED
        assert "NOT_PRODUCTION" in r.refused_concepts

    def test_pipeline_miles_are_not_barrels(self):
        """P22. "Crude oil trunk lines 1,500" is miles of pipe."""
        html = """
        <p>Pipeline systems, production and miles operated:</p>
        <table>
          <tr><td></td><td>2007</td></tr>
          <tr><td>Crude oil trunk lines</td><td>1,500</td></tr>
          <tr><td>Crude oil gathering lines</td><td>17</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2007, 12, 31))
        assert r.state is not ProductionState.QUANTIFIED
        assert "NOT_A_VOLUME" in r.refused_concepts

    def test_variance_column_is_not_a_quantity(self):
        """P21. Mexco's "% Difference" column: 4.3 is a percentage."""
        html = """
        <p>Production comparison:</p>
        <table>
          <tr><td></td><td>Three Months Ended June 30, 2010 Volume (bbls)</td>
              <td>Three Months Ended June 30, 2009 Volume (bbls)</td>
              <td>% Difference</td></tr>
          <tr><td>Oil (bbls)</td><td>1,129</td><td>1,082</td><td>4.3</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2010, 6, 30))
        assert r.barrels == 1_129

    def test_sales_subtotal_with_a_refused_company_concept_is_flagged(self):
        """P23. Marathon discloses output as "Liquid hydrocarbons", which is
        refused; what remains is one segment's sales. Reporting that as the
        company's production is wrong by an order of magnitude, and no
        magnitude envelope catches it -- the number is plausible for *a*
        company, just not for this one."""
        html = """
        <p>Segment production results:</p>
        <table>
          <tr><td></td><td>2007</td></tr>
          <tr><td>Liquid hydrocarbons (thousands of barrels per day)</td>
              <td>230</td></tr>
          <tr><td>Net Synthetic Crude Sales (thousands of barrels per day)</td>
              <td>4</td></tr>
        </table>"""
        r = extract_production(_doc(html), date(2007, 12, 31))
        assert r.state is ProductionState.REVIEW_REQUIRED
        assert "LIQUIDS" in r.refused_concepts


class TestHedgeMagnitudeEnvelope:
    def test_an_absurd_hedge_is_flagged_not_clipped(self):
        """H17. The no-clipping rule applies to hedges as well as production."""
        html = """
        <p>Our open oil derivative contracts as of December 31, 2010:</p>
        <table>
          <tr><td>Period</td><td>Average Daily Swap Volume (MBbl)</td></tr>
          <tr><td>2011</td><td>6,281</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2010, 12, 31))
        assert r.state is HedgeState.REVIEW_REQUIRED
        assert r.qualifying_bbl == 6_281 * 1_000 * 365   # reported unchanged
        assert any("NOT clipped" in n for n in r.notes)

    def test_an_unheaded_column_is_never_a_volume(self):
        """H15. Penn Virginia's regional table has a dozen of them."""
        html = """
        <p>Our open oil derivative contracts as of December 31, 2010:</p>
        <table>
          <tr><td>Region</td><td>Swap Volume (MBbl)</td><td></td></tr>
          <tr><td>Oil (MBbl):</td><td></td><td></td></tr>
          <tr><td>South Texas</td><td>500</td><td>5,516</td></tr>
        </table>"""
        r = extract_hedges(_doc(html), date(2010, 12, 31))
        assert r.qualifying_bbl == 500_000
        assert all(p.raw_volume != 5_516 for p in r.positions)
