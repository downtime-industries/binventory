"""workspaces users memberships

Adds the workspace tenancy boundary: workspaces/users/memberships tables,
and a workspace_id column (+ updated unique constraints) on locations,
items, and tags. Every existing row is backfilled into one auto-created
"Default" workspace, so an existing self-hosted install comes back up
looking identical from the user's point of view - see
get_or_create_user()/ensure_bootstrap_membership() in
app/services/workspaces.py for how the first user who logs in after this
migration gets attached to that same workspace as its owner.

Revision ID: bdce1dcf777a
Revises: f62a841560c5
Create Date: 2026-07-18 19:52:22.745636

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.database.fts import ITEMS_FTS_STATEMENTS

# revision identifiers, used by Alembic.
revision: str = 'bdce1dcf777a'
down_revision: Union[str, Sequence[str], None] = 'f62a841560c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'workspaces',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(), nullable=False),
        sa.Column('email', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email'),
    )
    op.create_index(op.f('ix_users_username'), 'users', ['username'], unique=True)
    op.create_table(
        'memberships',
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('workspace_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.Enum('owner', 'member', name='membershiprole'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'workspace_id'),
    )

    # One default workspace to own every row that predates workspaces.
    bind = op.get_bind()
    default_workspace_id = bind.execute(
        sa.text("INSERT INTO workspaces (name) VALUES ('Default') RETURNING id")
    ).scalar_one()

    # --- items: add workspace_id (nullable), backfill, then enforce ---
    with op.batch_alter_table('items', schema=None) as batch_op:
        batch_op.add_column(sa.Column('workspace_id', sa.Integer(), nullable=True))

    op.execute(sa.text("UPDATE items SET workspace_id = :wid").bindparams(wid=default_workspace_id))

    with op.batch_alter_table('items', schema=None) as batch_op:
        batch_op.alter_column('workspace_id', existing_type=sa.Integer(), nullable=False)
        batch_op.create_index('ix_items_workspace_id', ['workspace_id'])
        batch_op.create_foreign_key(
            'fk_items_workspace_id_workspaces', 'workspaces', ['workspace_id'], ['id'], ondelete='CASCADE'
        )

    # SQLite's batch-alter table rebuild (create new table, copy, drop old,
    # rename) drops any triggers defined on "items" along the way, since
    # SQLite auto-drops a table's triggers when it's dropped. Recreate them
    # (idempotent - CREATE ... IF NOT EXISTS) now that items has its final
    # shape for this migration.
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        for statement in ITEMS_FTS_STATEMENTS:
            op.execute(statement)

    # --- locations: add workspace_id, backfill, swap the unique constraint ---
    with op.batch_alter_table('locations', schema=None) as batch_op:
        batch_op.add_column(sa.Column('workspace_id', sa.Integer(), nullable=True))

    op.execute(sa.text("UPDATE locations SET workspace_id = :wid").bindparams(wid=default_workspace_id))

    with op.batch_alter_table('locations', schema=None) as batch_op:
        batch_op.alter_column('workspace_id', existing_type=sa.Integer(), nullable=False)
        batch_op.drop_constraint('uq_location_parent_type_name', type_='unique')
        batch_op.create_index('ix_locations_workspace_id', ['workspace_id'])
        batch_op.create_unique_constraint(
            'uq_location_workspace_parent_type_name', ['workspace_id', 'parent_id', 'type', 'name']
        )
        batch_op.create_foreign_key(
            'fk_locations_workspace_id_workspaces', 'workspaces', ['workspace_id'], ['id'], ondelete='CASCADE'
        )

    # --- tags: add workspace_id, backfill, name becomes unique per-workspace instead of globally ---
    with op.batch_alter_table('tags', schema=None) as batch_op:
        batch_op.add_column(sa.Column('workspace_id', sa.Integer(), nullable=True))

    op.execute(sa.text("UPDATE tags SET workspace_id = :wid").bindparams(wid=default_workspace_id))

    with op.batch_alter_table('tags', schema=None) as batch_op:
        batch_op.alter_column('workspace_id', existing_type=sa.Integer(), nullable=False)
        batch_op.drop_index('ix_tags_name')
        batch_op.create_index('ix_tags_name', ['name'], unique=False)
        batch_op.create_index('ix_tags_workspace_id', ['workspace_id'])
        batch_op.create_unique_constraint('uq_tag_workspace_name', ['workspace_id', 'name'])
        batch_op.create_foreign_key(
            'fk_tags_workspace_id_workspaces', 'workspaces', ['workspace_id'], ['id'], ondelete='CASCADE'
        )


def downgrade() -> None:
    with op.batch_alter_table('tags', schema=None) as batch_op:
        batch_op.drop_constraint('fk_tags_workspace_id_workspaces', type_='foreignkey')
        batch_op.drop_constraint('uq_tag_workspace_name', type_='unique')
        batch_op.drop_index('ix_tags_workspace_id')
        batch_op.drop_index('ix_tags_name')
        batch_op.create_index('ix_tags_name', ['name'], unique=True)
        batch_op.drop_column('workspace_id')

    with op.batch_alter_table('locations', schema=None) as batch_op:
        batch_op.drop_constraint('fk_locations_workspace_id_workspaces', type_='foreignkey')
        batch_op.drop_constraint('uq_location_workspace_parent_type_name', type_='unique')
        batch_op.drop_index('ix_locations_workspace_id')
        batch_op.create_unique_constraint('uq_location_parent_type_name', ['parent_id', 'type', 'name'])
        batch_op.drop_column('workspace_id')

    with op.batch_alter_table('items', schema=None) as batch_op:
        batch_op.drop_constraint('fk_items_workspace_id_workspaces', type_='foreignkey')
        batch_op.drop_index('ix_items_workspace_id')
        batch_op.drop_column('workspace_id')

    # Same trigger-loss issue as in upgrade() - the batch rebuild above drops
    # them, so put them back to match what the baseline migration alone
    # would produce.
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        for statement in ITEMS_FTS_STATEMENTS:
            op.execute(statement)

    op.drop_table('memberships')
    op.drop_index(op.f('ix_users_username'), table_name='users')
    op.drop_table('users')
    op.drop_table('workspaces')

    if bind.dialect.name == "postgresql":
        # Same standalone-TYPE cleanup as locationtype in the baseline
        # migration's downgrade - otherwise re-upgrading fails with
        # "type already exists".
        op.execute("DROP TYPE IF EXISTS membershiprole")
