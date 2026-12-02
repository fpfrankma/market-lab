"""DERA bulk-loader fixtures.

The load-bearing test is `test_knowable_at_is_end_of_eastern_day`: the bundles
carry no acceptance time, so every row's knowable_at comes from the filing date
alone, and getting the timezone wrong there is a silent look-ahead on every
Form 4 in the corpus.

No returns, prices or market data appear in this file.
"""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, timezone

import pytest

from marketlab.edgar import dera


def _zip(**files: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, body in files.items():
            z.writestr(name.replace("__", "."), body)
    return buf.getvalue()


SUB_HDR = ("ACCESSION_NUMBER\tFILING_DATE\tPERIOD_OF_REPORT\tDOCUMENT_TYPE\t"
           "ISSUERCIK\tISSUERNAME\tISSUERTRADINGSYMBOL")
OWN_HDR = ("ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNERNAME\t"
           "RPTOWNER_RELATIONSHIP\tRPTOWNER_TITLE")
TX_HDR = ("ACCESSION_NUMBER\tSECURITY_TITLE\tTRANS_DATE\tTRANS_CODE\t"
          "TRANS_SHARES\tTRANS_PRICEPERSHARE\tTRANS_ACQUIRED_DISP_CD\t"
          "SHRS_OWND_FOLWNG_TRANS\tDIRECT_INDIRECT_OWNERSHIP")


class TestDates:
    @pytest.mark.parametrize("s,expected", [
        ("31-JAN-2013", date(2013, 1, 31)),
        ("1-MAR-2007", date(2007, 3, 1)),
        ("29-FEB-2008", date(2008, 2, 29)),
    ])
    def test_parse(self, s, expected):
        assert dera.parse_dera_date(s) == expected

    @pytest.mark.parametrize("s", ["", None, "2013-01-31", "31-XXX-2013",
                                   "31-FEB-2013"])
    def test_unparseable_is_none_not_a_guess(self, s):
        """A row with no usable date has no knowable_at and must not load."""
        assert dera.parse_dera_date(s) is None

    def test_knowable_at_is_end_of_eastern_day(self):
        """EDGAR accepts Form 4 filings until 22:00 Eastern.

        23:59:59 UTC is 18:59:59 Eastern -- earlier than some filings are even
        accepted, which would be a look-ahead of three to four hours on every
        row. The end of the Eastern day is the latest possible instant, and
        erring late is the safe direction.
        """
        got = dera.knowable_at_from_filing_date(date(2013, 1, 31))
        assert got == datetime(2013, 2, 1, 4, 59, 59, tzinfo=timezone.utc)
        assert got > datetime(2013, 1, 31, 23, 59, 59, tzinfo=timezone.utc)

    def test_knowable_at_follows_daylight_saving(self):
        """Summer is UTC-4, winter UTC-5. A fixed offset is wrong for half
        the year, which is exactly the once-a-year one-hour look-ahead the
        XML path already guards against."""
        summer = dera.knowable_at_from_filing_date(date(2013, 7, 15))
        winter = dera.knowable_at_from_filing_date(date(2013, 1, 15))
        assert summer.hour == 3      # 23:59:59 EDT -> 03:59:59Z next day
        assert winter.hour == 4      # 23:59:59 EST -> 04:59:59Z next day


class TestRelationship:
    @pytest.mark.parametrize("s,flags", [
        ("Director", (True, False, False, False)),
        ("Officer", (False, True, False, False)),
        ("Director,Officer", (True, True, False, False)),
        ("TenPercentOwner", (False, False, True, False)),
        ("Director,TenPercentOwner,Other", (True, False, True, True)),
    ])
    def test_comma_joined_string_becomes_flags(self, s, flags):
        r = dera.parse_relationship(s)
        assert (r.is_director, r.is_officer, r.is_ten_percent_owner,
                r.is_other) == flags

    def test_empty_is_all_false_not_other(self):
        r = dera.parse_relationship("")
        assert not any((r.is_director, r.is_officer, r.is_ten_percent_owner,
                        r.is_other))


class TestReadQuarter:
    def _bundle(self, subs, owners, txs):
        return _zip(SUBMISSION__tsv="\n".join([SUB_HDR] + subs),
                    REPORTINGOWNER__tsv="\n".join([OWN_HDR] + owners),
                    NONDERIV_TRANS__tsv="\n".join([TX_HDR] + txs))

    def test_loads_a_form4_purchase(self):
        blob = self._bundle(
            ["0001-13-000001\t31-JAN-2013\t29-JAN-2013\t4\t320193\tApple Inc.\tAAPL"],
            ["0001-13-000001\t111\tDoe Jane\tDirector\tChair"],
            ["0001-13-000001\tCommon Stock\t29-JAN-2013\tP\t1000\t55.25\tA\t5000\tD"])
        out = dera.read_quarter(blob, "2013q1")
        assert out.stats["form4"] == 1
        assert out.stats["transactions"] == 1
        assert out.issuers == {320193: ("Apple Inc.", "AAPL")}
        assert out.insiders == {111: "Doe Jane"}
        tx = out.transactions[0]
        assert tx[0] == "0001-13-000001"
        assert tx[5] == date(2013, 1, 29)                  # occurred_at
        assert tx[7] == "P" and tx[8] == "A"
        assert tx[10] == 1000.0 and tx[11] == 55.25
        assert tx[14] is True                               # is_director
        assert tx[19] is None                               # is_10b5_1 unknown

    def test_forms_3_and_5_are_not_transactions(self):
        blob = self._bundle(
            ["0001-13-000002\t31-JAN-2013\t29-JAN-2013\t3\t320193\tApple Inc.\tAAPL",
             "0001-13-000003\t31-JAN-2013\t29-JAN-2013\t5\t320193\tApple Inc.\tAAPL"],
            ["0001-13-000002\t111\tDoe Jane\tDirector\t",
             "0001-13-000003\t111\tDoe Jane\tDirector\t"],
            ["0001-13-000002\tCommon Stock\t29-JAN-2013\tP\t10\t1\tA\t10\tD"])
        out = dera.read_quarter(blob, "2013q1")
        assert out.stats["form4"] == 0
        assert out.transactions == []

    def test_multi_owner_filings_are_dropped_not_split(self):
        """A joint Form 4 reports one set of transactions for two owners and
        does not say which owner each belongs to. Attributing to one undercounts
        the insiders in a cluster; attributing to both multiplies the shares.
        Both are wrong for a signal built on counting distinct insiders."""
        blob = self._bundle(
            ["0001-13-000004\t31-JAN-2013\t29-JAN-2013\t4\t320193\tApple Inc.\tAAPL"],
            ["0001-13-000004\t111\tDoe Jane\tDirector\t",
             "0001-13-000004\t222\tRoe John\tOfficer\tCFO"],
            ["0001-13-000004\tCommon Stock\t29-JAN-2013\tP\t1000\t55.25\tA\t5000\tD"])
        out = dera.read_quarter(blob, "2013q1")
        assert out.stats["dropped_multi_owner"] == 1
        assert out.transactions == []
        assert out.filings == []

    def test_a_row_with_no_transaction_date_is_skipped(self):
        blob = self._bundle(
            ["0001-13-000005\t31-JAN-2013\t29-JAN-2013\t4\t320193\tApple Inc.\tAAPL"],
            ["0001-13-000005\t111\tDoe Jane\tDirector\t"],
            ["0001-13-000005\tCommon Stock\t\tP\t1000\t55.25\tA\t5000\tD"])
        out = dera.read_quarter(blob, "2013q1")
        assert out.stats["transactions"] == 0

    def test_seq_is_per_accession_so_upserts_are_stable(self):
        blob = self._bundle(
            ["0001-13-000006\t31-JAN-2013\t29-JAN-2013\t4\t320193\tApple Inc.\tAAPL"],
            ["0001-13-000006\t111\tDoe Jane\tDirector\t"],
            ["0001-13-000006\tCommon Stock\t29-JAN-2013\tP\t10\t1\tA\t10\tD",
             "0001-13-000006\tCommon Stock\t29-JAN-2013\tP\t20\t2\tA\t30\tD"])
        out = dera.read_quarter(blob, "2013q1")
        assert [t[2] for t in out.transactions] == [0, 1]

    def test_acquired_disposed_is_constrained_to_A_or_D(self):
        """The column is CHECK-constrained in the schema; anything else must
        become NULL rather than fail the insert."""
        blob = self._bundle(
            ["0001-13-000007\t31-JAN-2013\t29-JAN-2013\t4\t320193\tApple Inc.\tAAPL"],
            ["0001-13-000007\t111\tDoe Jane\tDirector\t"],
            ["0001-13-000007\tCommon Stock\t29-JAN-2013\tP\t10\t1\tX\t10\tD"])
        out = dera.read_quarter(blob, "2013q1")
        assert out.transactions[0][8] is None
