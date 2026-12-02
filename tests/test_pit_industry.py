"""Point-in-time SIC reconstruction.

A current SIC used historically assigns every firm its present-day industry.
In this study industry IS the peer set, so that error does not add noise -- it
replaces a firm's comparison group.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from marketlab.studies.pit_industry import SicChange, SicHistory, load_sic_history


def write_actions(tmp_path: Path, rows: list[tuple[str, str, str, str]]) -> Path:
    p = tmp_path / "actions.csv"
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "action", "ticker", "name", "value",
                    "contraticker", "contraname"])
        for d, a, t, v in rows:
            w.writerow([d, a, t, "NAME", v, "N/A", "N/A"])
    return p


def hist(changes, current):
    return SicHistory(changes=changes, current=current)


def test_no_change_returns_the_current_code():
    h = hist({}, {"P1": 1311})
    assert h.sic_at("P1", 20100101) == 1311


def test_one_change_splits_the_timeline():
    h = hist({"P1": [SicChange(20110615, 1311, 4923)]}, {"P1": 4923})
    assert h.sic_at("P1", 20110614) == 1311
    assert h.sic_at("P1", 20110616) == 4923


def test_the_change_takes_effect_on_its_own_date():
    h = hist({"P1": [SicChange(20110615, 1311, 4923)]}, {"P1": 4923})
    assert h.sic_at("P1", 20110615) == 4923


def test_a_chain_of_changes_walks_back_correctly():
    h = hist({"P1": [SicChange(20050101, 2911, 1311),
                     SicChange(20110615, 1311, 4923),
                     SicChange(20200101, 4923, 7372)]},
             {"P1": 7372})
    assert h.sic_at("P1", 20041231) == 2911
    assert h.sic_at("P1", 20050101) == 1311
    assert h.sic_at("P1", 20100101) == 1311
    assert h.sic_at("P1", 20150101) == 4923
    assert h.sic_at("P1", 20250101) == 7372


def test_a_post_boundary_change_is_what_makes_the_earlier_lookup_right():
    """The 2020 change is dated after the calibration window, yet dropping it
    would make a 2013 lookup return the 2020s code. Reading the `from` side of a
    later change is evidence about the past, not news from the future."""
    with_later = hist({"P1": [SicChange(20200101, 1311, 7372)]}, {"P1": 7372})
    without = hist({}, {"P1": 7372})
    assert with_later.sic_at("P1", 20130630) == 1311
    assert without.sic_at("P1", 20130630) == 7372


def test_unknown_security_yields_none_not_a_guess():
    assert hist({}, {}).sic_at("MISSING", 20100101) is None


def test_validate_counts_a_broken_chain_without_repairing_it():
    h = hist({"P1": [SicChange(20050101, 2911, 1311),
                     SicChange(20110615, 4923, 7372)]},     # 1311 != 4923
             {"P1": 7372})
    stats = h.validate()
    assert stats["broken_links"] == 1
    assert h.sic_at("P1", 20100101) == 4923, "still reported, still suspect"


def test_validate_flags_a_tail_that_disagrees_with_current_metadata():
    h = hist({"P1": [SicChange(20110615, 1311, 4923)]}, {"P1": 7372})
    assert h.validate()["tail_mismatches"] == 1


def test_loader_pairs_from_and_to_rows(tmp_path):
    p = write_actions(tmp_path, [
        ("2011-06-15", "sicchangefrom", "XOM", "1311.0"),
        ("2011-06-15", "sicchangeto", "XOM", "4923.0"),
    ])
    h = load_sic_history(p, {"XOM": 4923})
    assert h.sic_at("XOM", 20110101) == 1311
    assert h.sic_at("XOM", 20120101) == 4923


def test_loader_drops_an_unpaired_row_rather_than_inventing_the_other_side(tmp_path):
    p = write_actions(tmp_path, [("2011-06-15", "sicchangeto", "XOM", "4923.0")])
    h = load_sic_history(p, {"XOM": 4923})
    assert h.changes == {}
    assert h.sic_at("XOM", 20110101) == 4923


def test_loader_resolves_tickers_to_permatickers_when_spans_are_given(tmp_path):
    """A reused ticker must not inherit the previous company's industry."""
    class Spans:
        def resolve(self, ticker, ymd):
            return "OLD" if ymd < 20150101 else "NEW"

    p = write_actions(tmp_path, [
        ("2011-06-15", "sicchangefrom", "ABC", "1311.0"),
        ("2011-06-15", "sicchangeto", "ABC", "4923.0"),
        ("2020-06-15", "sicchangefrom", "ABC", "7372.0"),
        ("2020-06-15", "sicchangeto", "ABC", "7389.0"),
    ])
    h = load_sic_history(p, {"OLD": 4923, "NEW": 7389}, spans=Spans())
    assert set(h.changes) == {"OLD", "NEW"}
    assert h.sic_at("OLD", 20110101) == 1311
    assert h.sic_at("NEW", 20190101) == 7372


@pytest.mark.skipif(
    not (Path(__file__).resolve().parent.parent
         / "data/vendor/sharadar/actions.csv").exists(),
    reason="licensed actions file not present")
def test_real_action_log_chain_break_rate_is_bounded():
    """Runs only against a local licensed file. A broken link means the back-roll
    is wrong before that point, so the chain-break rate is asserted as a rate,
    matching the bound in the calibration diagnostics, rather than pinned to an
    exact count.
    """
    root = Path(__file__).resolve().parent.parent
    h = load_sic_history(root / "data/vendor/sharadar/actions.csv", {})
    stats = h.validate()
    assert stats["total_changes"] > 2000
    rate = stats["broken_links"] / stats["total_changes"]
    assert rate < 0.02, f"chain breaks at {rate:.2%}; the back-roll is unreliable"
