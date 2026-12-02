"""Form 4 parsing, with the two things that must not be wrong: acceptance-time
conversion across DST, and 10b5-1 flag semantics."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from marketlab.edgar import form4


def submission(acceptance: str = "20260315163045", *, extra_doc: str = "",
               tx_code: str = "P", footnote: str = "") -> bytes:
    """A minimal but structurally faithful complete-submission text file."""
    return f"""<SEC-DOCUMENT>0001209191-26-012345.txt : 20260315
<SEC-HEADER>0001209191-26-012345.hdr.sgml : 20260315
<ACCEPTANCE-DATETIME>{acceptance}
ACCESSION NUMBER:\t\t0001209191-26-012345
CONFORMED SUBMISSION TYPE:\t4
</SEC-HEADER>
<DOCUMENT>
<TYPE>4
<TEXT>
<XML>
<?xml version="1.0"?>
<ownershipDocument>
    <schemaVersion>X0508</schemaVersion>
    <documentType>4</documentType>
    <periodOfReport>2026-03-13</periodOfReport>
    {extra_doc}
    <issuer>
        <issuerCik>0000320193</issuerCik>
        <issuerName>Example Industries Inc.</issuerName>
        <issuerTradingSymbol>EXI</issuerTradingSymbol>
    </issuer>
    <reportingOwner>
        <reportingOwnerId>
            <rptOwnerCik>0001234567</rptOwnerCik>
            <rptOwnerName>Doe Jane</rptOwnerName>
        </reportingOwnerId>
        <reportingOwnerRelationship>
            <isDirector>1</isDirector>
            <isOfficer>1</isOfficer>
            <isTenPercentOwner>0</isTenPercentOwner>
            <isOther>0</isOther>
            <officerTitle>Chief Financial Officer</officerTitle>
        </reportingOwnerRelationship>
    </reportingOwner>
    <nonDerivativeTable>
        <nonDerivativeTransaction>
            <securityTitle><value>Common Stock</value></securityTitle>
            <transactionDate><value>2026-03-13</value></transactionDate>
            <transactionCoding>
                <transactionFormType>4</transactionFormType>
                <transactionCode>{tx_code}</transactionCode>
            </transactionCoding>
            <transactionAmounts>
                <transactionShares><value>1500</value></transactionShares>
                <transactionPricePerShare><value>42.75</value></transactionPricePerShare>
                <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
            </transactionAmounts>
            <postTransactionAmounts>
                <sharesOwnedFollowingTransaction><value>18200</value></sharesOwnedFollowingTransaction>
            </postTransactionAmounts>
            <ownershipNature>
                <directOrIndirectOwnership><value>D</value></directOrIndirectOwnership>
            </ownershipNature>
        </nonDerivativeTransaction>
    </nonDerivativeTable>
    {footnote}
</ownershipDocument>
</XML>
</TEXT>
</DOCUMENT>
""".encode()


def test_parses_core_fields():
    form = form4.parse_submission(submission(), "0001209191-26-012345")
    assert form.issuer_cik == 320193
    assert form.trading_symbol == "EXI"
    assert form.owner_cik == 1234567
    assert form.officer_title == "Chief Financial Officer"
    assert form.is_director is True
    assert form.is_ten_percent_owner is False
    assert form.period_of_report == date(2026, 3, 13)

    (tx,) = form.transactions
    assert tx.table_kind == "non_derivative"
    assert tx.transaction_code == "P"
    assert tx.acquired_disposed == "A"
    assert tx.shares == Decimal("1500")
    assert tx.price_per_share == Decimal("42.75")
    assert tx.shares_owned_after == Decimal("18200")
    assert tx.occurred_at == date(2026, 3, 13)


def test_open_market_buys_filters_by_code():
    assert len(form4.parse_submission(submission(tx_code="P")).open_market_buys) == 1
    # A = grant/award, M = derivative exercise. Neither is a purchase, and
    # counting them is the single most common way to fake an insider signal.
    assert form4.parse_submission(submission(tx_code="A")).open_market_buys == []
    assert form4.parse_submission(submission(tx_code="M")).open_market_buys == []


@pytest.mark.parametrize("acceptance,expected", [
    # January: EST, UTC-5.
    ("20260115163045", datetime(2026, 1, 15, 21, 30, 45, tzinfo=timezone.utc)),
    # March 15 2026 is after the second Sunday in March: EDT, UTC-4.
    ("20260315163045", datetime(2026, 3, 15, 20, 30, 45, tzinfo=timezone.utc)),
    # July: EDT, UTC-4.
    ("20260710093000", datetime(2026, 7, 10, 13, 30, 0, tzinfo=timezone.utc)),
    # December: back to EST, UTC-5.
    ("20261201171500", datetime(2026, 12, 1, 22, 15, 0, tzinfo=timezone.utc)),
])
def test_acceptance_datetime_handles_dst(acceptance, expected):
    """EDGAR writes US/Eastern wall clock with no offset. Getting this wrong is a
    one-hour look-ahead for half the year, which is exactly large enough to
    matter for a filing accepted just before the close."""
    form = form4.parse_submission(submission(acceptance))
    assert form.accepted_at == expected


def test_missing_acceptance_is_none_not_guessed():
    body = submission().replace(b"<ACCEPTANCE-DATETIME>20260315163045", b"")
    form = form4.parse_submission(body)
    assert form.accepted_at is None, "a missing timestamp must stay unknown, not default to midnight"


def test_10b5_1_absent_means_unknown_not_false():
    """Filings before ~Aug 2022 have no checkbox. Unknown must not become False,
    or two decades of plan trades silently become 'discretionary'."""
    (tx,) = form4.parse_submission(submission()).transactions
    assert tx.is_10b5_1 is None
    assert tx.is_10b5_1_from_footnote is False


def test_10b5_1_structured_flag_is_read():
    form = form4.parse_submission(submission(extra_doc="<aff10b5One>1</aff10b5One>"))
    assert form.transactions[0].is_10b5_1 is True
    assert form.transactions[0].is_10b5_1_from_footnote is False

    form = form4.parse_submission(submission(extra_doc="<aff10b5One>0</aff10b5One>"))
    assert form.transactions[0].is_10b5_1 is False


def test_10b5_1_alternate_tag_spelling_is_matched():
    """The tag has been spelled more than one way across schema revisions, so we
    match the concept rather than a guessed element name."""
    form = form4.parse_submission(submission(extra_doc="<rule10b5One>true</rule10b5One>"))
    assert form.transactions[0].is_10b5_1 is True


def test_10b5_1_footnote_inference_is_flagged_as_weak():
    footnote = ('<footnotes><footnote id="F1">Sold pursuant to a Rule 10b5-1 '
                'trading plan adopted 1 January 2026.</footnote></footnotes>')
    (tx,) = form4.parse_submission(submission(footnote=footnote)).transactions
    assert tx.is_10b5_1 is True
    assert tx.is_10b5_1_from_footnote is True, (
        "footnote-derived flags must be marked weak: the same regex matches "
        "'NOT made pursuant to a 10b5-1 plan'")


def test_malformed_submission_raises_parse_error():
    with pytest.raises(form4.ParseError):
        form4.parse_submission(b"<SEC-DOCUMENT>nothing useful here</SEC-DOCUMENT>")
