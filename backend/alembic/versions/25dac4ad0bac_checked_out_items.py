"""checked out items

Adds checked_out_at/checked_out_from_location_id to items - a checked-out
item has location_id cleared (it's in use, not in any bin) while
checked_out_from_location_id remembers where it came from, so check-in can
default to putting it back there.

Revision ID: 25dac4ad0bac
Revises: b12fdf8679b2
Create Date: 2026-07-25 14:46:45.544060

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.database.fts import ITEMS_FTS_STATEMENTS


# revision identifiers, used by Alembic.
revision: str = '25dac4ad0bac'
down_revision: Union[str, Sequence[str], None] = 'b12fdf8679b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # items_fts* virtual tables/shadow tables aren't part of SQLAlchemy's
    # metadata (they're raw SQL - see app/database/fts.py), so autogenerate
    # misread them as removed; that part of the diff is dropped here. Only
    # the columns below are the actual schema change.
    #
    # Adding the plain columns doesn't need batch mode on SQLite (a bare
    # ALTER TABLE ADD COLUMN works directly), but adding the foreign key
    # constraint does - SQLite has no ALTER TABLE ADD CONSTRAINT, so batch
    # mode rebuilds the table for that one step.
    op.add_column('items', sa.Column('checked_out_at', sa.DateTime(), nullable=True))
    op.add_column('items', sa.Column('checked_out_from_location_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_items_checked_out_at'), 'items', ['checked_out_at'], unique=False)
    with op.batch_alter_table('items', schema=None) as batch_op:
        batch_op.create_foreign_key(
            'fk_items_checked_out_from_location_id_locations',
            'locations',
            ['checked_out_from_location_id'],
            ['id'],
            ondelete='SET NULL',
        )

    # batch_alter_table rebuilds the table on SQLite, which drops any
    # triggers defined on it (SQLite auto-drops a table's triggers when the
    # table itself is dropped) - recreate the FTS sync triggers now that
    # items has its final shape (idempotent - CREATE ... IF NOT EXISTS).
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        for statement in ITEMS_FTS_STATEMENTS:
            op.execute(statement)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('items', schema=None) as batch_op:
        batch_op.drop_constraint('fk_items_checked_out_from_location_id_locations', type_='foreignkey')
    op.drop_index(op.f('ix_items_checked_out_at'), table_name='items')
    op.drop_column('items', 'checked_out_from_location_id')
    op.drop_column('items', 'checked_out_at')

    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        for statement in ITEMS_FTS_STATEMENTS:
            op.execute(statement)
