import asyncio
from pathlib import Path
from typing import AsyncGenerator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ..core.config import DATABASE_URL

_is_sqlite = DATABASE_URL.startswith("sqlite")

# check_same_thread is an aiosqlite/pysqlite-only connect arg - asyncpg
# doesn't accept it (and doesn't need it; Postgres has no such concept).
engine = create_async_engine(
    DATABASE_URL, connect_args={"check_same_thread": False} if _is_sqlite else {}
)

AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


if _is_sqlite:
    # SQLite doesn't enforce foreign keys unless told to, per-connection.
    # Postgres always enforces them - nothing to opt into there.
    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


def _run_alembic_upgrade() -> None:
    # Alembic's command API (and our async env.py) calls asyncio.run()
    # internally, so this must run on a thread with no event loop of its
    # own - see init_db() below.
    from alembic import command
    from alembic.config import Config

    backend_dir = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    command.upgrade(cfg, "head")


async def init_db() -> None:
    """Bring the schema up to date by running Alembic migrations.

    Schema changes (including the items_fts virtual table + triggers) live
    entirely in alembic/versions/ from here forward - this is no longer a
    create_all() call.
    """
    await asyncio.to_thread(_run_alembic_upgrade)
