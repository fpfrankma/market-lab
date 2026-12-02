"""C-ORF-v2 announcement records, and the off-calendar filter.

The two v1 defects, in test form:

  * v1 deduplicated announcements by whichever row its input file presented
    first, which the source file's descending date order turned into
    "keep the latest". v2 matches each announcement to a fiscal period and
    reproduces the published month-level rule instead.
  * v1 had no fiscal-period information at all, so an announcement in calendar
    quarter Q was assumed to report the quarter ending at Q-1. v2 applies the
    published condition `floor(FQTR/100) == dates(i-3)`.

Real issuers appear here by name because they were identified from EDGAR during
the v1 postmortem: Target (Feb fiscal year end), Costco (Aug), Adobe (Nov),
Argan (Jan), and KTII, whose 52/53-week "2009-Q4" ends on 2 January 2010.
"""

from __future__ import annotations

import pytest

from marketlab.studies.orf_events import (
    Announcement, build_announcements, dedupe_by_rdq_month, quarter_members,
)


def build(periods, events, **kw):
    return build_announcements(periods, events, **kw)


# ------------------------------------------------------------- the match window

def test_earliest_event_in_the_window_is_the_announcement():
    """Compustat's rdq is the date results are FIRST publicly reported."""
    anns, st = build({"A": [(20100930, 20101105)]},
                     {"A": [20101020, 20101028, 20101105]})
    assert [a.rdq for a in anns] == [20101020]
    assert anns[0].fqtr == 20100930
    assert st["period_multi_candidate"] == 1


def test_an_event_on_the_period_end_itself_is_not_in_the_window():
    """The window opens strictly after the period end: a release on the last day
    of the quarter cannot be that quarter's results."""
    anns, _ = build({"A": [(20100930, 20101105)]}, {"A": [20100930, 20101020]})
    assert [a.rdq for a in anns] == [20101020]


def test_the_grace_period_recovers_a_release_just_after_the_filing():
    """Some issuers file the 10-Q first and furnish the Item 2.02 days later."""
    anns, _ = build({"A": [(20100930, 20101105)]}, {"A": [20101110]})
    assert [a.rdq for a in anns] == [20101110]
    none, st = build({"A": [(20100930, 20101105)]}, {"A": [20101110]}, grace_days=0)
    assert none == [] and st["period_unmatched"] == 1


def test_a_late_filing_cannot_reach_into_the_next_period():
    """Window capped at the next fiscal period end, so one event never counts
    for two quarters."""
    periods = {"A": [(20100930, 20110215), (20101231, 20110315)]}
    events = {"A": [20110210, 20110225]}
    anns, _ = build(periods, events)
    by_fqtr = {a.fqtr: a.rdq for a in anns}
    assert by_fqtr[20100930] == 20110210
    assert by_fqtr[20101231] == 20110225
    assert len({a.rdq for a in anns}) == 2, "an event was claimed twice"


def test_a_period_with_no_event_is_dropped_not_guessed():
    anns, st = build({"A": [(20100930, 20101105)]}, {"A": [20110301]})
    assert anns == [] and st["period_unmatched"] == 1


def test_a_security_with_no_events_contributes_nothing():
    anns, st = build({"A": [(20100930, 20101105)]}, {})
    assert anns == [] and st["periods_without_events"] == 1


# ------------------------------------------------------ the published month rule

def test_rdq_month_dedup_keeps_the_latest_fiscal_period():
    """mergeCRSPCOMP.m: sort by {permno, rdq, datadate}, group by
    {permno, RDQ month}, keep the last row."""
    a = Announcement("A", 20101020, 20100630, 20101105)   # a delayed quarter
    b = Announcement("A", 20101028, 20100930, 20101105)   # the current one
    kept, collisions = dedupe_by_rdq_month([a, b])
    assert [x.fqtr for x in kept] == [20100930]
    assert collisions == 1


def test_dedup_does_not_merge_across_months():
    a = Announcement("A", 20101028, 20100930, 20101105)
    b = Announcement("A", 20101115, 20100930, 20101105)
    kept, collisions = dedupe_by_rdq_month([a, b])
    assert len(kept) == 2 and collisions == 0


def test_dedup_is_per_security():
    a = Announcement("A", 20101028, 20100930, 20101105)
    b = Announcement("B", 20101028, 20100930, 20101105)
    kept, _ = dedupe_by_rdq_month([a, b])
    assert len(kept) == 2


# --------------------------------------------------- floor(FQTR/100) == dates(i-3)

def test_calendar_aligned_firm_is_a_member():
    a = Announcement("A", 20101028, 20100930, 20101105)
    members, mode = quarter_members([a], 201012, 201009)
    assert members == [a] and mode == 20100930


def test_target_style_january_fiscal_year_end_is_excluded():
    """Target: fiscal year ends 1 February, so quarters end Apr/Jul/Oct/Jan. Its
    quarter ending 2010-10-30 is announced in November, inside calendar Q4, but
    it is NOT reporting the quarter that ended 2010-09-30."""
    tgt = Announcement("TGT", 20101117, 20101030, 20101124)
    members, _ = quarter_members([tgt], 201012, 201009)
    assert members == []


def test_a_fast_off_calendar_reporter_is_still_excluded():
    """The v1 postmortem's clean miss: Target's lag from the prior calendar
    quarter end was only 48 days, so a lag-based classifier called it aligned.
    The fiscal-period condition does not care about the lag."""
    fast = Announcement("TGT", 20101118, 20101030, 20101124)
    assert (20101118 - 20100930) < 20000        # a short lag, by construction
    assert quarter_members([fast], 201012, 201009)[0] == []


def test_periods_ending_in_the_wrong_month_are_excluded():
    """Named issuers appear only as realistic date patterns. Nothing here
    asserts that an ISSUER is permanently inadmissible -- see
    `test_52_53_week_filer_is_admitted_when_its_period_ends_in_the_right_month`
    for the same companies being admitted when their period lands correctly."""
    cases = [
        ("COST", 20101208, 20101114),   # a November period end
        ("ADBE", 20101216, 20101203),   # a December period end
        ("AGX", 20101208, 20101031),    # an October period end
    ]
    anns = [Announcement(t, r, f, r + 10) for t, r, f in cases]
    assert quarter_members(anns, 201012, 201009)[0] == []


def test_52_53_week_period_ending_two_days_into_january_is_excluded():
    """KTII's `2009-Q4` has reportperiod 2010-01-02. floor(20100102/100) is
    201001, not 200912, so the published condition drops it. Using a
    calendar-normalised quarter date (2009-12-31) instead would silently re-admit
    it -- which is why v2 reads the actual period end."""
    ktii = Announcement("KTII", 20100315, 20100102, 20100315)
    assert quarter_members([ktii], 201003, 200912)[0] == []


def test_52_53_week_period_ending_a_few_days_early_is_still_a_member():
    """A period ending 2010-09-26 is in September, so it passes -- the condition
    is on the month, not on the exact day."""
    a = Announcement("A", 20101028, 20100926, 20101105)
    members, mode = quarter_members([a], 201012, 201009)
    assert members == [a] and mode == 20100926


def test_last_quarter_end_is_the_mode_not_the_month_end():
    """makeWghtFctn.m takes `mode(tempDataDateQ(ind))` -- one scalar per quarter,
    so a handful of 52/53-week members do not move the weighting origin."""
    anns = [Announcement(f"S{i}", 20101028, 20100930, 20101105) for i in range(5)]
    anns.append(Announcement("odd", 20101028, 20100926, 20101105))
    members, mode = quarter_members(anns, 201012, 201009)
    assert len(members) == 6 and mode == 20100930


def test_announcement_outside_the_calendar_quarter_is_not_a_member():
    """RDQ(i-2:i,:) is a three-month slice: an announcement in September cannot
    join the December quarter's peer set even with the right fiscal period."""
    early = Announcement("A", 20100928, 20100930, 20101105)
    assert quarter_members([early], 201012, 201009)[0] == []


def test_all_three_months_of_the_quarter_are_in_scope():
    for day in (20101001, 20101115, 20101231):
        a = Announcement("A", day, 20100930, 20110105)
        assert quarter_members([a], 201012, 201009)[0] == [a], day


def test_march_quarter_slice_starts_in_january():
    a = Announcement("A", 20100115, 20091231, 20100215)
    assert quarter_members([a], 201003, 200912)[0] == [a]
    b = Announcement("B", 20091231, 20091231, 20100215)
    assert quarter_members([b], 201003, 200912)[0] == []


def test_empty_quarter_yields_no_mode():
    assert quarter_members([], 201012, 201009) == ([], None)


# ------------------------------------------------- restatement collapse (v3)

from marketlab.studies.orf_events import collapse_restatements  # noqa: E402


def test_original_row_only_is_untouched():
    periods = {"A": [(20100630, 20100805), (20100930, 20101105)]}
    out, st = collapse_restatements(periods)
    assert out["A"] == [(20100630, 20100805), (20100930, 20101105)]
    assert st["restatement_rows_removed"] == 0
    assert st["unique_periods"] == 2


def test_original_plus_one_restatement_yields_one_period():
    """Two rows for one fiscal period collapse to one period, keeping the
    earliest filing."""
    periods = {"A": [(20100930, 20101105), (20100930, 20120214)]}
    out, st = collapse_restatements(periods)
    assert out["A"] == [(20100930, 20101105)], "must keep the ORIGINAL filing"
    assert st["restatement_rows_removed"] == 1
    assert st["securities_with_restatements"] == 1


def test_original_plus_multiple_restatements_yields_one_period():
    periods = {"A": [(20100930, 20101105), (20100930, 20110630),
                     (20100930, 20120214), (20100930, 20130101)]}
    out, st = collapse_restatements(periods)
    assert out["A"] == [(20100930, 20101105)]
    assert st["restatement_rows_removed"] == 3


def test_restatement_with_changed_values_but_the_same_period_is_still_one_period():
    """The mapping table carries only (reportperiod, filing date), so rows for
    the same period collapse to one whatever their other columns hold."""
    periods = {"A": [(20100930, 20101105), (20100930, 20120214)]}
    out, _ = collapse_restatements(periods)
    assert len(out["A"]) == 1


def test_restatements_arriving_out_of_order_still_keep_the_earliest_filing():
    periods = {"A": [(20100930, 20120214), (20100930, 20101105)]}
    out, st = collapse_restatements(periods)
    assert out["A"] == [(20100930, 20101105)]
    assert st["earlier_filing_found_later_in_list"] == 1


def test_multiple_legitimate_fiscal_periods_all_survive():
    periods = {"A": [(20091231, 20100215), (20100331, 20100510),
                     (20100630, 20100805), (20100930, 20101105)]}
    out, st = collapse_restatements(periods)
    assert len(out["A"]) == 4
    assert st["restatement_rows_removed"] == 0


def test_collapse_is_per_security():
    periods = {"A": [(20100930, 20101105), (20100930, 20120214)],
               "B": [(20100930, 20101108)]}
    out, st = collapse_restatements(periods)
    assert len(out["A"]) == 1 and len(out["B"]) == 1
    assert st["securities_with_restatements"] == 1


def test_a_restatement_cannot_widen_the_announcement_window():
    """The defect in operational terms: without the collapse the restatement's
    2012 filing date opens a second window and claims a second event."""
    periods = {"A": [(20100930, 20101105), (20100930, 20120214)]}
    events = {"A": [20101020, 20111102]}
    uncollapsed, _ = build_announcements(periods, events)
    assert len({a.fqtr for a in uncollapsed}) == 1
    assert len(uncollapsed) == 2, "the defect v3 exists to remove"

    collapsed, _ = build_announcements(collapse_restatements(periods)[0], events)
    assert len(collapsed) == 1
    assert collapsed[0].rdq == 20101020


# --------------------------- the published condition, replacing a bad fixture

def test_52_53_week_filer_is_admitted_when_its_period_ends_in_the_right_month():
    """Replaces the v2 fixture that asserted Costco could never be admitted.

    Costco's fiscal year ends on the Sunday nearest 31 August, so its Q4 period
    end falls in September in some years and August in others. The published
    condition is `floor(FQTR/100) == dates(i-3)` and nothing else, so the
    September years ARE admitted and the August years are not. Both directions
    are asserted here.
    """
    sept = Announcement("COST", 20071010, 20070902, 20071015)   # FY2007 Q4
    assert quarter_members([sept], 200712, 200709)[0] == [sept]

    august = Announcement("COST", 20081008, 20080831, 20081015)  # FY2008 Q4
    assert quarter_members([august], 200812, 200809)[0] == []
    assert quarter_members([august], 200809, 200806)[0] == []


def test_the_condition_is_on_the_month_alone_not_the_issuer():
    """No issuer is permanently admissible or inadmissible: membership is a
    property of the fiscal period, evaluated quarter by quarter."""
    for fqtr, prior, expected in [(20100930, 201009, True),
                                  (20100926, 201009, True),
                                  (20101002, 201009, False),
                                  (20101030, 201009, False),
                                  (20100831, 201009, False)]:
        a = Announcement("X", 20101110, fqtr, 20101120)
        got = quarter_members([a], 201012, prior)[0] == [a]
        assert got is expected, (fqtr, prior)
