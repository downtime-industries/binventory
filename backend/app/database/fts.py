"""Full-text search DDL for items - one implementation per dialect, neither
representable as plain SQLAlchemy ORM models (virtual tables/triggers on
SQLite; generated columns on Postgres). Lives here as raw SQL and is applied
both by the baseline Alembic migration and by the test suite's fast
(non-Alembic) schema setup - one source of truth for the statements either
way, per dialect.

SQLite: an external-content FTS5 virtual table kept in sync via triggers.
Postgres: a STORED generated tsvector column + GIN index - Postgres keeps
it in sync automatically, no triggers needed.
"""

ITEMS_FTS_TABLE = """
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5 (
    name,
    description,
    content='items',
    content_rowid='id',
    tokenize='porter'
)
"""

ITEMS_FTS_TRIGGERS = [
    """
    CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN
        INSERT INTO items_fts(rowid, name, description) VALUES (new.id, new.name, new.description);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN
        INSERT INTO items_fts(items_fts, rowid, name, description) VALUES('delete', old.id, old.name, old.description);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE ON items BEGIN
        INSERT INTO items_fts(items_fts, rowid, name, description) VALUES('delete', old.id, old.name, old.description);
        INSERT INTO items_fts(rowid, name, description) VALUES (new.id, new.name, new.description);
    END
    """,
]

ITEMS_FTS_STATEMENTS = [ITEMS_FTS_TABLE, *ITEMS_FTS_TRIGGERS]

ITEMS_FTS_DROP_STATEMENTS = [
    "DROP TRIGGER IF EXISTS items_au",
    "DROP TRIGGER IF EXISTS items_ad",
    "DROP TRIGGER IF EXISTS items_ai",
    "DROP TABLE IF EXISTS items_fts",
]

# Postgres: a generated column is automatically maintained by the database
# itself on every insert/update - no trigger-loss risk like SQLite's batch
# table rebuild had (see the workspaces migration for that story).
ITEMS_SEARCH_VECTOR_COLUMN = """
ALTER TABLE items ADD COLUMN IF NOT EXISTS search_vector tsvector
    GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(name, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(description, '')), 'B')
    ) STORED
"""

ITEMS_SEARCH_VECTOR_INDEX = (
    "CREATE INDEX IF NOT EXISTS ix_items_search_vector ON items USING GIN (search_vector)"
)

ITEMS_POSTGRES_SEARCH_STATEMENTS = [ITEMS_SEARCH_VECTOR_COLUMN, ITEMS_SEARCH_VECTOR_INDEX]

ITEMS_POSTGRES_SEARCH_DROP_STATEMENTS = [
    "DROP INDEX IF EXISTS ix_items_search_vector",
    "ALTER TABLE items DROP COLUMN IF EXISTS search_vector",
]
