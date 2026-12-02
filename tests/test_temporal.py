"""The architectural guard.

This file exists to fail the build if the one rule ever erodes: research code
must not be able to reach occurred_at, and must not be able to ask a question
without saying when it is asking.

These tests are static -- no database required -- so they run on every commit
rather than only when someone remembers to start PostgreSQL.
"""

from __future__ import annotations

import dataclasses
import inspect
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from marketlab import pit

SQL = (Path(__file__).resolve().parent.parent / "sql" / "001_init.sql").read_text(encoding="utf-8")

# Views whose whole purpose is to be safe to SELECT * from.
PIT_VIEWS = ["pit_insider_transactions", "pit_open_market_buys", "pit_cluster_events"]


def _view_body(name: str) -> str:
    m = re.search(rf"CREATE VIEW {name} AS(.*?);", SQL, re.DOTALL)
    assert m, f"view {name} not found in migration"
    return m.group(1)


@pytest.mark.parametrize("view", PIT_VIEWS)
def test_pit_views_do_not_expose_occurred_at(view):
    """SELECT * from a pit view must be safe. If occurred_at is selectable, it
    will eventually be selected."""
    assert "occurred_at" not in _view_body(view), (
        f"{view} exposes occurred_at. The point-in-time layer must not offer the "
        "column at all -- filtering it in application code is not the same thing.")


def test_pit_views_are_not_select_star_over_base_tables():
    """A view defined as SELECT * FROM insider_transactions would pass the check
    above today and silently gain occurred_at the moment someone adds it back."""
    body = _view_body("pit_insider_transactions")
    assert not re.search(r"SELECT\s+\*\s+FROM\s+insider_transactions", body, re.IGNORECASE), (
        "pit views must enumerate their columns explicitly so a future ALTER TABLE "
        "cannot leak a new column into research code")


def test_pit_module_never_mentions_occurred_at():
    source = inspect.getsource(pit)
    # The prose in docstrings may name it; the code may not.
    code = re.sub(r'""".*?"""', "", source, flags=re.DOTALL)
    assert "occurred_at" not in code, (
        "marketlab.pit references occurred_at in executable code")


def test_pit_dataclasses_have_no_date_of_event():
    for name, obj in vars(pit).items():
        if dataclasses.is_dataclass(obj) and isinstance(obj, type):
            fields = {f.name for f in dataclasses.fields(obj)}
            leaked = fields & {"occurred_at", "transaction_date", "filing_date"}
            assert not leaked, f"{name} exposes {leaked}"


def test_pit_dataclasses_are_frozen():
    """Research code must not be able to mutate a row and re-use it as though it
    came from the database."""
    for name, obj in vars(pit).items():
        if dataclasses.is_dataclass(obj) and isinstance(obj, type):
            assert obj.__dataclass_params__.frozen, f"{name} is not frozen"


def test_naive_asof_is_rejected():
    """A naive datetime is up to a day of look-ahead depending on who reads it."""
    with pytest.raises(pit.LookaheadError):
        pit._check_asof(datetime(2026, 3, 15, 16, 30))


def test_non_datetime_asof_is_rejected():
    with pytest.raises(pit.LookaheadError):
        pit._check_asof("2026-03-15")
    with pytest.raises(pit.LookaheadError):
        pit._check_asof(None)


def test_aware_asof_is_accepted():
    aware = datetime(2026, 3, 15, 16, 30, tzinfo=timezone.utc)
    assert pit._check_asof(aware) is aware


def test_every_pit_reader_requires_asof():
    """Any public query function must take a keyword-only as_of. A default would
    make the dangerous call the short one."""
    readers = [f for n, f in vars(pit).items()
               if inspect.isfunction(f) and not n.startswith("_")
               and "conn" in inspect.signature(f).parameters]
    assert readers, "no reader functions found -- did the module move?"
    for fn in readers:
        params = inspect.signature(fn).parameters
        assert "as_of" in params, f"{fn.__name__} does not take as_of"
        assert params["as_of"].kind is inspect.Parameter.KEYWORD_ONLY, (
            f"{fn.__name__} takes as_of positionally; it must be keyword-only so "
            "call sites read as_of=... and are greppable")
        assert params["as_of"].default is inspect.Parameter.empty, (
            f"{fn.__name__} defaults as_of; there is no safe default")


def test_since_must_precede_asof(monkeypatch):
    """Guard against an inverted window silently returning the future."""
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a, **k): raise AssertionError("should not reach the database")
        def fetchall(self): return []

    class FakeConn:
        def cursor(self): return FakeCursor()

    now = datetime(2026, 3, 15, tzinfo=timezone.utc)
    with pytest.raises(pit.LookaheadError):
        pit.insider_buys(FakeConn(), as_of=now, since=now + timedelta(days=1))


def test_base_table_still_has_occurred_at():
    """The column must exist for audit and reconciliation -- the discipline is
    that research cannot reach it, not that we throw the data away."""
    m = re.search(r"CREATE TABLE insider_transactions \((.*?)\n\);", SQL, re.DOTALL)
    assert m and "occurred_at" in m.group(1)


def test_panel_size_is_point_in_time_not_full_sample():
    """Regression guard for a real bug the first live run exposed.

    The panel builder originally took ONE median dollar volume over the whole
    sample and stamped it on every period, so a firm's 2024 turnover decided its
    2000 size rank. That is look-ahead arriving through the size door: the "big"
    portfolio becomes partly a portfolio of firms that grew later.

    A security whose volume explodes only in the second half must therefore rank
    small in the first half.
    """
    from datetime import date, timedelta
    from decimal import Decimal
    from marketlab.features.industry import parse_definitions
    from marketlab.prices.base import Bar, DelistingReason, Security
    from marketlab.prices.validation import InMemoryProvider
    from marketlab.studies.panel import build_weekly_panel

    start, end = date(2020, 1, 1), date(2021, 12, 31)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    midpoint = start + timedelta(days=365)

    securities, bars = {}, {}
    for name, early, late in (("QUIET", 1_000, 1_000), ("GROWER", 1_000, 5_000_000)):
        securities[name] = Security(name, name, name, None, start, end, None,
                                    DelistingReason.UNKNOWN, None)
        bars[name] = [
            Bar(name, d, None, Decimal("11"), Decimal("9"), Decimal("10"),
                early if d < midpoint else late)
            for d in days
        ]

    ff = parse_definitions(" 1 Test  Test\n          0100-9999\n", "test")
    build = build_weekly_panel(
        InMemoryProvider(securities, bars), ff,
        {"QUIET": 1000, "GROWER": 1000}, start, end)

    panel = build.panel
    grower = panel.security_ids.index("GROWER")
    quiet = panel.security_ids.index("QUIET")

    early_t = 20
    late_t = len(panel.periods) - 5
    assert panel.size[early_t, grower] == panel.size[early_t, quiet], (
        "in the first half both securities traded identically, so their size "
        "ranks must match -- a full-sample median would already rank GROWER big")
    assert panel.size[late_t, grower] > panel.size[late_t, quiet]
    assert "trailing" in build.size_basis


# ---------------------------------------------------------------------------
# Added in the public release review: guards for look-ahead paths that the
# tests above did not cover.
# ---------------------------------------------------------------------------

STUDIES = Path(__file__).resolve().parent.parent / "marketlab" / "studies"


@pytest.mark.parametrize("path", sorted(STUDIES.glob("*.py")), ids=lambda p: p.name)
def test_research_modules_cannot_reach_the_write_path(path):
    """marketlab.db can see occurred_at; research modules must not import it,
    open their own connection, or name the column in code."""
    source = path.read_text(encoding="utf-8")
    code = re.sub(r'""".*?"""', "", source, flags=re.DOTALL)
    code = re.sub(r"#.*", "", code)
    assert not re.search(r"\bfrom marketlab import db\b|\bmarketlab\.db\b|\bimport psycopg\b", code), (
        f"{path.name} imports the database write path")
    assert "occurred_at" not in code, f"{path.name} names occurred_at in code"


def test_missing_acceptance_time_falls_back_to_end_of_eastern_day():
    """The XML-path fallback used to be 23:59:59 UTC (18:59:59 Eastern), before
    some filings are even accepted. It must be the end of the Eastern day."""
    from datetime import date
    from marketlab.db import knowable_at_for

    summer = knowable_at_for(None, date(2013, 7, 1))     # EDT, UTC-4
    winter = knowable_at_for(None, date(2013, 1, 31))    # EST, UTC-5
    assert summer == datetime(2013, 7, 2, 3, 59, 59, tzinfo=timezone.utc)
    assert winter == datetime(2013, 2, 1, 4, 59, 59, tzinfo=timezone.utc)

    accepted = datetime(2013, 7, 1, 20, 15, tzinfo=timezone.utc)
    assert knowable_at_for(accepted, date(2013, 7, 1)) is accepted


def test_dera_has_no_silent_utc_fallback():
    """If IANA data is missing the DERA loader must fail, not quietly treat
    Eastern dates as UTC."""
    from zoneinfo import ZoneInfo
    from marketlab.edgar import dera

    assert isinstance(dera.EASTERN, ZoneInfo)
    assert dera.EASTERN.key == "America/New_York"
    src = inspect.getsource(dera)
    assert "EASTERN = timezone.utc" not in src


def test_insider_gate_labels_by_knowable_time_and_stops_at_the_period_end():
    """The T-007 coverage gate once picked the routine/opportunistic label by
    the anchor's trade year; a trade misdated after its own filing could then
    use a label computed from later filings. It must key on knowable_at, and
    events must be knowable by the end of the development period."""
    from scripts import insider_coverage_gate as gate

    sql = gate.EVENTS_SQL
    yr = re.search(r"EXTRACT\(YEAR FROM (.*?)\)::int AS yr", sql, re.DOTALL)
    assert yr and "knowable_at" in yr.group(1) and "occurred_at" not in yr.group(1)
    assert "b.knowable_at <= %(knowable_hi)s" in sql

    params = gate.query_params()
    assert params["knowable_hi"] == datetime(2015, 1, 1, 4, 59, 59, tzinfo=timezone.utc)
    assert params["knowable_hi"] < datetime(2015, 1, 1, 12, tzinfo=timezone.utc)


def test_raw_filing_store_is_never_overwritten():
    """The schema promises an immutable raw store. The upsert used to replace
    raw_body on conflict, and could null out a known acceptance stamp."""
    from marketlab import db

    src = inspect.getsource(db.record_filing)
    assert "raw_body = COALESCE(filings.raw_body, EXCLUDED.raw_body)" in src
    assert "accepted_at = COALESCE(EXCLUDED.accepted_at, filings.accepted_at)" in src
    assert "raw_body = EXCLUDED.raw_body" not in src
