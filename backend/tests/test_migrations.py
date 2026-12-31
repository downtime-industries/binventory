"""Exercises `alembic upgrade head` itself (not just the ORM models),
since that's the actual code path self-hosted installs and the hosted
service both rely on to create/update their schema.

Runs in a subprocess with its own environment so it doesn't depend on
whatever `app.core.config` already resolved DATABASE_URL to in this test
process (that module-level constant is fixed at first import).
"""

import asyncio
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]

# Same env var conftest.py uses to opt into testing against a real Postgres -
# see the note there for how to set it.
TEST_POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

EXPECTED_TABLES = {
    "locations",
    "items",
    "tags",
    "item_tags",
    "items_fts",
    "items_fts_data",
    "items_fts_idx",
    "items_fts_docsize",
    "items_fts_config",
    "alembic_version",
    "workspaces",
    "users",
    "memberships",
    "connected_apps",
    "connected_app_tokens",
    "search_documents",
    "search_queries",
}

EXPECTED_TRIGGERS = {"items_ai", "items_ad", "items_au"}


def test_alembic_upgrade_head_creates_expected_schema(tmp_path):
    db_path = tmp_path / "migration_test.db"
    env = {
        **os.environ,
        "DATA_DIR": str(tmp_path),
        "DATABASE_URL": f"sqlite+aiosqlite:///{db_path}",
    }

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr

    conn = sqlite3.connect(db_path)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        triggers = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            ).fetchall()
        }
    finally:
        conn.close()

    assert EXPECTED_TABLES <= tables
    assert EXPECTED_TRIGGERS <= triggers


def test_fts_triggers_still_fire_for_inserts_made_after_migrating(tmp_path):
    """Regression check: SQLite's batch-alter-table rebuild (used to add
    workspace_id to items) silently drops any triggers defined on that
    table, since SQLite auto-drops a table's triggers when it's dropped as
    part of the rebuild. The migration must recreate them - this proves it
    by inserting *after* migrating and confirming the row is searchable,
    not just that pre-existing indexed content survives."""
    db_path = tmp_path / "post_migration_fts.db"
    env = {
        **os.environ,
        "DATA_DIR": str(tmp_path),
        "DATABASE_URL": f"sqlite+aiosqlite:///{db_path}",
    }

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("INSERT INTO workspaces (name) VALUES ('W')")
        conn.execute(
            "INSERT INTO items (name, description, workspace_id, quantity, cost) "
            "VALUES ('Soldering Iron', 'Temperature controlled', 1, 1, 40.0)"
        )
        conn.commit()
        rows = conn.execute(
            "SELECT name FROM items_fts WHERE items_fts MATCH 'soldering'"
        ).fetchall()
    finally:
        conn.close()

    assert rows == [("Soldering Iron",)]


def test_upgrade_backfills_existing_data_into_default_workspace(tmp_path):
    """The critical compatibility case: an existing self-hosted install
    (pre-workspace data, at the baseline revision) upgrading to head must
    keep its data, with everything landing in one auto-created workspace."""
    db_path = tmp_path / "existing_install.db"
    env = {
        **os.environ,
        "DATA_DIR": str(tmp_path),
        "DATABASE_URL": f"sqlite+aiosqlite:///{db_path}",
    }

    baseline = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "f62a841560c5"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert baseline.returncode == 0, baseline.stderr

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("INSERT INTO locations (name, type, parent_id) VALUES ('Garage', 'area', NULL)")
        conn.execute("INSERT INTO locations (name, type, parent_id) VALUES ('Shelf A', 'container', 1)")
        conn.execute(
            "INSERT INTO items (name, description, location_id, quantity, cost) "
            "VALUES ('Hammer', 'Claw hammer', 2, 2, 15.5)"
        )
        conn.execute("INSERT INTO tags (name) VALUES ('tools')")
        conn.execute("INSERT INTO item_tags (item_id, tag_id) VALUES (1, 1)")
        conn.commit()
    finally:
        conn.close()

    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert upgrade.returncode == 0, upgrade.stderr

    conn = sqlite3.connect(db_path)
    try:
        workspaces = conn.execute("SELECT id, name FROM workspaces").fetchall()
        assert workspaces == [(1, "Default")]

        item_workspace_ids = {row[0] for row in conn.execute("SELECT workspace_id FROM items")}
        location_workspace_ids = {row[0] for row in conn.execute("SELECT workspace_id FROM locations")}
        tag_workspace_ids = {row[0] for row in conn.execute("SELECT workspace_id FROM tags")}
        assert item_workspace_ids == {1}
        assert location_workspace_ids == {1}
        assert tag_workspace_ids == {1}

        # Original data intact.
        assert conn.execute("SELECT name FROM items").fetchall() == [("Hammer",)]
        assert conn.execute(
            "SELECT name FROM items_fts WHERE items_fts MATCH 'hammer'"
        ).fetchall() == [("Hammer",)]
    finally:
        conn.close()


def test_alembic_upgrade_is_idempotent(tmp_path):
    """Running upgrade head twice (e.g. two container restarts) must not error."""
    db_path = tmp_path / "migration_test.db"
    env = {
        **os.environ,
        "DATA_DIR": str(tmp_path),
        "DATABASE_URL": f"sqlite+aiosqlite:///{db_path}",
    }

    for _ in range(2):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr


def _with_database(url: str, db_name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{db_name}"))


async def _pg_admin_execute(statement: str) -> None:
    import asyncpg

    conn = await asyncpg.connect(TEST_POSTGRES_URL.replace("+asyncpg", ""))
    try:
        await conn.execute(statement)
    finally:
        await conn.close()


async def _pg_query(db_url: str, query: str) -> list:
    import asyncpg

    conn = await asyncpg.connect(db_url.replace("+asyncpg", ""))
    try:
        return await conn.fetch(query)
    finally:
        await conn.close()


@pytest.mark.skipif(not TEST_POSTGRES_URL, reason="TEST_POSTGRES_URL not set")
def test_postgres_migration_round_trip_survives_the_enum_type_gotcha():
    """Regression check: sa.Enum creates a standalone Postgres TYPE that
    dropping its table does NOT remove - without an explicit DROP TYPE in
    downgrade(), re-running upgrade() after a downgrade fails with
    "type already exists". Exercises upgrade -> idempotent re-upgrade ->
    downgrade -> re-upgrade (the exact sequence that surfaced the bug) plus
    a schema check that the tsvector/GIN search setup landed correctly.
    """
    db_name = f"test_migration_{uuid.uuid4().hex}"
    asyncio.run(_pg_admin_execute(f'CREATE DATABASE "{db_name}"'))
    db_url = _with_database(TEST_POSTGRES_URL, db_name)
    env = {**os.environ, "DATABASE_URL": db_url}

    def run(*args):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr

    try:
        run("upgrade", "head")
        run("upgrade", "head")  # idempotent
        run("downgrade", "base")
        run("upgrade", "head")  # the sequence that used to fail

        columns = asyncio.run(
            _pg_query(
                db_url,
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'items' AND column_name = 'search_vector'",
            )
        )
        assert len(columns) == 1

        indexes = asyncio.run(
            _pg_query(db_url, "SELECT indexname FROM pg_indexes WHERE indexname = 'ix_items_search_vector'")
        )
        assert len(indexes) == 1
    finally:
        asyncio.run(_pg_admin_execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))


def _alembic(env, *args):
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr


LENDING_BEFORE = [
    "INSERT INTO users (id, username) VALUES (1, 'a'), (2, 'b')",
    "INSERT INTO memberships (user_id, workspace_id, role) VALUES (1, 1, 'owner')",
    "INSERT INTO items (name, workspace_id, quantity, cost, checked_out_at) VALUES "
    "('Out', 1, 3, 0, '2026-01-02 03:04:05'), ('In', 1, 1, 0, NULL)",
]
LENDING_LOANS = "SELECT item_name, quantity, borrower_name, returned_at FROM loans"
LENDING_ROLES = "SELECT CAST(role AS VARCHAR) FROM memberships ORDER BY user_id"


def test_lending_migration_keeps_what_is_out_and_can_be_undone(tmp_path):
    db_path = tmp_path / "lending.db"
    env = {**os.environ, "DATA_DIR": str(tmp_path), "DATABASE_URL": f"sqlite+aiosqlite:///{db_path}"}
    _alembic(env, "upgrade", "8c4e1f7a92d3")
    with sqlite3.connect(db_path) as conn:
        for statement in LENDING_BEFORE:
            conn.execute(statement)
    _alembic(env, "upgrade", "head")
    with sqlite3.connect(db_path) as conn:
        assert conn.execute(LENDING_LOANS).fetchall() == [("Out", 3, None, None)]
        conn.execute("INSERT INTO memberships (user_id, workspace_id, role) VALUES (2, 1, 'borrower')")
    _alembic(env, "downgrade", "8c4e1f7a92d3")
    with sqlite3.connect(db_path) as conn:
        assert conn.execute(LENDING_ROLES).fetchall() == [("owner",)]
    _alembic(env, "upgrade", "head")


@pytest.mark.skipif(not TEST_POSTGRES_URL, reason="TEST_POSTGRES_URL not set")
async def test_lending_migration_on_postgres(tmp_path):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from tests.conftest import _admin_execute, _with_database

    name = f"lending_{uuid.uuid4().hex}"
    await _admin_execute(f'CREATE DATABASE "{name}"')
    url = _with_database(TEST_POSTGRES_URL, name)
    env = {**os.environ, "DATA_DIR": str(tmp_path), "DATABASE_URL": url}
    engine = create_async_engine(url)
    try:
        await asyncio.to_thread(_alembic, env, "upgrade", "8c4e1f7a92d3")
        async with engine.begin() as conn:
            for statement in LENDING_BEFORE:
                await conn.execute(text(statement))
        await asyncio.to_thread(_alembic, env, "upgrade", "head")
        async with engine.begin() as conn:
            assert (await conn.execute(text(LENDING_LOANS))).all() == [("Out", 3, None, None)]
            await conn.execute(text("INSERT INTO memberships (user_id, workspace_id, role) VALUES (2, 1, 'borrower')"))
        await asyncio.to_thread(_alembic, env, "downgrade", "8c4e1f7a92d3")
        async with engine.begin() as conn:
            assert (await conn.execute(text(LENDING_ROLES))).all() == [("owner",)]
        await asyncio.to_thread(_alembic, env, "upgrade", "head")
    finally:
        await engine.dispose()
        await _admin_execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def test_training_migration_keeps_search_working_and_can_be_undone(tmp_path):
    db_path = tmp_path / "training.db"
    env = {**os.environ, "DATA_DIR": str(tmp_path), "DATABASE_URL": f"sqlite+aiosqlite:///{db_path}"}
    _alembic(env, "upgrade", "head")
    _alembic(env, "downgrade", "9d2b6f4e1c85")
    _alembic(env, "upgrade", "head")
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("INSERT INTO trainings (id, workspace_id, name) VALUES (1, 1, 'Laser')")
        conn.execute("INSERT INTO items (name, workspace_id, quantity, cost, training_id) VALUES ('Cutter', 1, 1, 0, 1)")
        assert conn.execute("SELECT count(*) FROM items_fts WHERE items_fts MATCH 'cutter'").fetchone() == (1,)
        conn.execute("DELETE FROM trainings")
        assert conn.execute("SELECT training_id FROM items").fetchall() == [(None,)]
