"""8-K parsing: Item 2.02 detection, point-in-time SIC, press-release datelines."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from marketlab.edgar import eightk
from marketlab.edgar.form4 import ParseError
from marketlab.timing import EASTERN

HEADER = """<SEC-DOCUMENT>0000320193-24-000081.txt : 20241031
<SEC-HEADER>0000320193-24-000081.hdr.sgml : 20241031
<ACCEPTANCE-DATETIME>20241031163012
CONFORMED SUBMISSION TYPE:\t8-K
CONFORMED PERIOD OF REPORT:\t20241031
{items}
FILER:
\tCOMPANY DATA:
\t\tCOMPANY CONFORMED NAME:\tEXAMPLE INDUSTRIES INC
\t\tCENTRAL INDEX KEY:\t\t0000320193
\t\tSTANDARD INDUSTRIAL CLASSIFICATION:\tSERVICES-PREPACKAGED SOFTWARE [7372]
</SEC-HEADER>
<DOCUMENT>
<TYPE>8-K
<TEXT>
<html><body>
<p>Item 2.02 Results of Operations and Financial Condition.</p>
<p>On October 31, 2024, Example Industries Inc. issued a press release.</p>
</body></html>
</TEXT>
</DOCUMENT>
{exhibit}
"""

EXHIBIT = """<DOCUMENT>
<TYPE>EX-99.1
<TEXT>
<html><body>
<p>CUPERTINO, Calif.--(BUSINESS WIRE)--October 31, 2024 4:30 PM ET--Example
Industries Inc. today announced financial results for its fiscal fourth
quarter.</p>
</body></html>
</TEXT>
</DOCUMENT>
"""


def submission(items="ITEM INFORMATION:\t\tResults of Operations and Financial Condition",
               exhibit=EXHIBIT):
    return HEADER.format(items=items, exhibit=exhibit).encode()


# ---------------------------------------------------------------------------
# Item detection
# ---------------------------------------------------------------------------

def test_detects_item_202_from_header_description():
    """Older EDGAR headers list items by description, not number."""
    f = eightk.parse_submission(submission(), "0000320193-24-000081")
    assert f.has_item_202
    assert "2.02" in f.items


def test_detects_item_202_from_body_when_header_is_silent():
    f = eightk.parse_submission(submission(items=""))
    assert f.has_item_202


def test_detects_numbered_item_in_header():
    f = eightk.parse_submission(submission(items="ITEM INFORMATION:\t\tItem 2.02"))
    assert "2.02" in f.items


def test_non_earnings_8k_is_not_flagged():
    body = submission(items="ITEM INFORMATION:\t\tEntry into a Material Definitive Agreement")
    body = body.replace(b"Item 2.02 Results of Operations and Financial Condition.",
                        b"Item 1.01 Entry into a Material Definitive Agreement.")
    f = eightk.parse_submission(body)
    assert not f.has_item_202
    assert "1.01" in f.items


def test_raw_descriptions_are_kept():
    """Coverage of the numeric mapping is incomplete by design; keeping the raw
    text is what lets us measure how incomplete."""
    f = eightk.parse_submission(submission())
    assert any("Results of Operations" in d for d in f.raw_item_descriptions)


# ---------------------------------------------------------------------------
# Point-in-time SIC
# ---------------------------------------------------------------------------

def test_extracts_sic_from_header():
    """This is the SEC's classification AT FILING TIME. Today's SIC applied to
    an old filing is look-ahead; issuers get reclassified."""
    assert eightk.parse_submission(submission()).sic == 7372


def test_missing_sic_is_none():
    body = submission().replace(
        b"STANDARD INDUSTRIAL CLASSIFICATION:\tSERVICES-PREPACKAGED SOFTWARE [7372]", b"")
    assert eightk.parse_submission(body).sic is None


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------

def test_acceptance_is_converted_from_eastern():
    f = eightk.parse_submission(submission())
    assert f.accepted_at == datetime(2024, 10, 31, 16, 30, 12, tzinfo=EASTERN)


def test_period_of_report():
    assert eightk.parse_submission(submission()).period_of_report == date(2024, 10, 31)


def test_press_release_time_parsed_from_dateline():
    f = eightk.parse_submission(submission())
    assert f.press_release_at == datetime(2024, 10, 31, 16, 30, tzinfo=EASTERN)


def test_press_release_precedes_or_equals_acceptance():
    """The wire release comes first; EDGAR acceptance is the conservative upper
    bound. If this inverts, one of the two parsers is wrong."""
    f = eightk.parse_submission(submission())
    assert f.press_release_at <= f.accepted_at


@pytest.mark.parametrize("text,expected", [
    ("NEW YORK--(BUSINESS WIRE)--Oct. 25, 2023 4:05 PM ET--Results...",
     datetime(2023, 10, 25, 16, 5, tzinfo=EASTERN)),
    ("The company reported at 8:30 a.m. ET on January 5, 2022.",
     datetime(2022, 1, 5, 8, 30, tzinfo=EASTERN)),
    ("Sept. 3, 2020, 4:15 p.m. Eastern Time",
     datetime(2020, 9, 3, 16, 15, tzinfo=EASTERN)),
])
def test_dateline_variants(text, expected):
    assert eightk.parse_press_release_time(text) == expected


@pytest.mark.parametrize("text", [
    "NEW YORK--(BUSINESS WIRE)--October 31, 2024--Example announced results.",
    "Reported at 4:05 PM on October 31, 2024.",          # no timezone
    "Results for the quarter ended October 31, 2024.",
    "",
])
def test_ambiguous_datelines_return_none(text):
    """A wrong timestamp is worse than a missing one: missing falls back to the
    conservative acceptance rule, wrong silently moves the entry price. An
    unzoned '4:05 PM' could be Pacific."""
    assert eightk.parse_press_release_time(text) is None


def test_missing_exhibit_leaves_press_release_time_unset():
    assert eightk.parse_submission(submission(exhibit="")).press_release_at is None


def test_non_edgar_body_raises():
    with pytest.raises(ParseError):
        eightk.parse_submission(b"<html>just a web page</html>")
