"""Infrastructure smoke test: the database is reachable and the schema applies.

Marked `db` and skipped unless `MARKETLAB_TEST_DATABASE_URL` is set, so the
default suite is unaffected on a machine with no cluster.

This exists because the marker was registered and the config key was defined
long before anything used either, so "the database works" rested entirely on
someone having run a command by hand. It tests the plumbing only -- connect,
migrate, the tables and point-in-time views the ingestion depends on -- and
deliberately not the Form 4 semantics, which belong with the parser tests.
"""

from __future__ import annotations

import dataclasses
import os

import pytest

from marketlab import db
from marketlab.config import Config

pytestmark = pytest.mark.db

TEST_URL = os.environ.get("MARKETLAB_TEST_DATABASE_URL", "")

pytest_skip = pytest.mark.skipif(
    not TEST_URL, reason="MARKETLAB_TEST_DATABASE_URL is not set")


@pytest.fixture(scope="module")
def conn():
    # Config is frozen; point a copy at the *test* database so a mistake here
    # can never touch the real store.
    cfg = dataclasses.replace(Config.load(), database_url=TEST_URL)
    with db.connect(cfg) as c:      # db.connect is a context manager
        yield c


@pytest_skip
def test_connects_as_the_market_lab_role(conn):
    """The role in the URL is market-lab's own, not a borrowed superuser."""
    with conn.cursor() as cur:
        cur.execute("SELECT current_user, current_database()")
        user, database = cur.fetchone()
    assert database.startswith("market_lab")
    with conn.cursor() as cur:
        cur.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
        (is_super,) = cur.fetchone()
    assert not is_super, (
        f"{user} is a superuser; market-lab should hold a role that cannot "
        f"damage the shared cluster or read another project's data")


@pytest_skip
def test_migrate_is_idempotent(conn):
    """A second run applies nothing. The ingestion jobs call this on startup."""
    db.migrate(conn)
    assert db.migrate(conn) == []


@pytest_skip
@pytest.mark.parametrize("table", [
    "filings", "issuers", "insiders", "insider_transactions",
    "insider_classifications", "cluster_events", "pipeline_runs",
    "index_cursor", "schema_migrations",
])
def test_ingestion_tables_exist(conn, table):
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass(%s)", (f"public.{table}",))
        (found,) = cur.fetchone()
    assert found is not None, f"{table} is missing after migrate"


@pytest_skip
def test_point_in_time_views_exist(conn):
    """The `pit_*` views are how every study reads the store.

    If they vanish, a study silently falls back to reading base tables and the
    knowable_at discipline stops being enforced by the database.
    """
    with conn.cursor() as cur:
        cur.execute("""
            SELECT table_name FROM information_schema.views
            WHERE table_schema = 'public' AND table_name LIKE 'pit%'
        """)
        views = {r[0] for r in cur.fetchall()}
    assert views, "no pit_* views found after migrate"
