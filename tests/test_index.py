"""EDGAR index parsing. Boring, and the place where filings silently disappear."""

from __future__ import annotations

from datetime import date

from marketlab.edgar import index

MASTER = """Description:           Master Index of EDGAR Dissemination Feed
Last Data Received:    September 10, 2026

CIK|Company Name|Form Type|Date Filed|Filename
--------------------------------------------------------------------------------
320193|Apple Inc.|4|2026-09-10|edgar/data/320193/0001209191-26-012345.txt
1234567|Doe Jane|4/A|2026-09-10|edgar/data/1234567/0001209191-26-012346.txt
789019|Microsoft Corp|8-K|2026-09-10|edgar/data/789019/0000789019-26-000099.txt
"""


def test_parses_and_filters_by_form():
    entries = index.parse_master_idx(MASTER, index.FORM4_TYPES)
    assert [e.form_type for e in entries] == ["4", "4/A"]
    assert entries[0].cik == 320193
    assert entries[0].filing_date == date(2026, 9, 10)
    assert entries[0].accession_no == "0001209191-26-012345"


def test_amendments_are_kept():
    """4/A restates an earlier filing. We keep both: an amendment is knowable at
    its own acceptance time and never rewrites what was knowable last week."""
    forms = {e.form_type for e in index.parse_master_idx(MASTER, index.FORM4_TYPES)}
    assert "4/A" in forms


def test_header_rows_are_not_parsed_as_filings():
    assert all(e.cik != 0 for e in index.parse_master_idx(MASTER))
    assert len(index.parse_master_idx(MASTER)) == 3


def test_company_name_containing_a_pipe_is_skipped_not_mangled():
    """A five-field split is the contract. A name with an embedded pipe yields
    six fields and is dropped loudly rather than shifting every column right."""
    bad = MASTER + "999|Weird | Name Inc.|4|2026-09-10|edgar/data/999/x.txt\n"
    entries = index.parse_master_idx(bad, index.FORM4_TYPES)
    assert all(e.cik != 999 for e in entries)


def test_bad_date_is_skipped():
    bad = MASTER + "111|Broken Corp|4|not-a-date|edgar/data/111/y.txt\n"
    assert all(e.cik != 111 for e in index.parse_master_idx(bad, index.FORM4_TYPES))


def test_quarter_of():
    assert index.quarter_of(date(2026, 1, 1)) == 1
    assert index.quarter_of(date(2026, 3, 31)) == 1
    assert index.quarter_of(date(2026, 4, 1)) == 2
    assert index.quarter_of(date(2026, 12, 31)) == 4
