import os
import uuid
from typing import AsyncGenerator, Optional
from urllib.parse import urlsplit, urlunsplit

import pytest
import pytest_asyncio
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core import config
from app.database.fts import ITEMS_FTS_STATEMENTS, ITEMS_POSTGRES_SEARCH_STATEMENTS
from app.models import Base, Workspace
from app.storage.local import LocalStorageBackend
from app.storage.s3 import S3StorageBackend

# Set this to also run the whole suite against a real Postgres, e.g.:
#   TEST_POSTGRES_URL=postgresql+asyncpg://user:pass@localhost:5432/postgres pytest
# Points at a maintenance database ("postgres") - a fresh database is
# created and dropped per test for isolation, mirroring the
# one-file-per-test approach used for SQLite. Skipped entirely if unset, so
# the suite still runs with just `pytest` when Postgres isn't available.
TEST_POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

DIALECTS = ["sqlite"] + (["postgresql"] if TEST_POSTGRES_URL else [])


def _with_database(url: str, db_name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{db_name}"))


async def _admin_execute(statement: str) -> None:
    admin_engine = create_async_engine(TEST_POSTGRES_URL, isolation_level="AUTOCOMMIT")
    try:
        async with admin_engine.connect() as conn:
            await conn.execute(text(statement))
    finally:
        await admin_engine.dispose()


@pytest.fixture(autouse=True)
def _local_search(monkeypatch):
    """Whatever is in .env, tests never send anything to the real service."""
    monkeypatch.setattr(config, "RELEVAN_API_KEY", "")


@pytest_asyncio.fixture(params=DIALECTS)
async def engine(request, tmp_path):
    """A fresh, isolated engine per test - SQLite always, plus Postgres too
    when TEST_POSTGRES_URL is set, so every service-layer test runs against
    both without being written twice. Exposed separately from `session`
    (below) so anything that needs to open its own extra sessions against
    the same test database - e.g. mcp_server.py's module-level
    AsyncSessionLocal - can bind to it directly.

    Uses Base.metadata.create_all() directly (not Alembic) so these tests
    run fast and don't depend on Alembic's env-var-driven config - see
    test_migrations.py for the tests that exercise `alembic upgrade head`
    itself end-to-end, including against Postgres.
    """
    db_name: Optional[str] = None

    if request.param == "postgresql":
        db_name = f"test_{uuid.uuid4().hex}"
        await _admin_execute(f'CREATE DATABASE "{db_name}"')
        eng = create_async_engine(_with_database(TEST_POSTGRES_URL, db_name))
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for statement in ITEMS_POSTGRES_SEARCH_STATEMENTS:
                await conn.execute(text(statement))
    else:
        db_path = tmp_path / f"test_{uuid.uuid4().hex}.db"
        eng = create_async_engine(
            f"sqlite+aiosqlite:///{db_path}", connect_args={"check_same_thread": False}
        )

        @event.listens_for(eng.sync_engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for statement in ITEMS_FTS_STATEMENTS:
                await conn.execute(text(statement))

    yield eng

    await eng.dispose()
    if db_name:
        await _admin_execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')


@pytest_asyncio.fixture
async def session(engine) -> AsyncGenerator[AsyncSession, None]:
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as s:
        yield s


@pytest_asyncio.fixture
async def workspace_id(session: AsyncSession) -> int:
    """The workspace nearly every test operates in."""
    workspace = Workspace(name="Test Workspace")
    session.add(workspace)
    await session.commit()
    return workspace.id


@pytest_asyncio.fixture
async def other_workspace_id(session: AsyncSession) -> int:
    """A second, separate workspace - for isolation tests to prove the
    first workspace's data is unreachable from here."""
    workspace = Workspace(name="Other Workspace")
    session.add(workspace)
    await session.commit()
    return workspace.id


# Set this (pointed at a running MinIO/S3-compatible endpoint) to also run
# the attachment suite against a real S3 backend, e.g.:
#   TEST_S3_ENDPOINT_URL=http://localhost:45900 TEST_S3_BUCKET=binventory-test pytest
# Skipped entirely if unset, mirroring TEST_POSTGRES_URL above.
TEST_S3_ENDPOINT_URL = os.environ.get("TEST_S3_ENDPOINT_URL")
TEST_S3_BUCKET = os.environ.get("TEST_S3_BUCKET", "binventory-test")
TEST_S3_ACCESS_KEY = os.environ.get("TEST_S3_ACCESS_KEY", "minioadmin")
TEST_S3_SECRET_KEY = os.environ.get("TEST_S3_SECRET_KEY", "minioadmin123")

STORAGE_BACKENDS = ["local"] + (["s3"] if TEST_S3_ENDPOINT_URL else [])


@pytest_asyncio.fixture(params=STORAGE_BACKENDS)
async def storage_backend(request, tmp_path, monkeypatch):
    """A fresh storage backend per test - local filesystem always, plus a
    real S3-compatible one (MinIO) when TEST_S3_ENDPOINT_URL is set.
    Monkeypatches services.attachments' cached factory so attachment
    service/route tests exercise whichever backend is active without
    knowing which one it is.
    """
    if request.param == "s3":
        backend = S3StorageBackend(
            bucket=TEST_S3_BUCKET,
            endpoint_url=TEST_S3_ENDPOINT_URL,
            region="us-east-1",
            access_key=TEST_S3_ACCESS_KEY,
            secret_key=TEST_S3_SECRET_KEY,
        )
    else:
        backend = LocalStorageBackend(base_dir=tmp_path / "attachments")

    monkeypatch.setattr("app.services.attachments.get_storage_backend", lambda: backend)
    return backend
