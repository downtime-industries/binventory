"""recent item locations

Tracks, per (user, workspace, location), the last time that location was
resolved while creating an item - powers the New Item form's "recently
used" area/container/bin suggestions.

Revision ID: b12fdf8679b2
Revises: 61fe89d597cf
Create Date: 2026-07-25 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b12fdf8679b2'
down_revision: Union[str, Sequence[str], None] = '61fe89d597cf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('recent_item_locations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=False),
    sa.Column('last_used_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'workspace_id', 'location_id', name='uq_recent_item_location_user_workspace_location')
    )
    op.create_index(op.f('ix_recent_item_locations_location_id'), 'recent_item_locations', ['location_id'], unique=False)
    op.create_index(op.f('ix_recent_item_locations_user_id'), 'recent_item_locations', ['user_id'], unique=False)
    op.create_index(op.f('ix_recent_item_locations_workspace_id'), 'recent_item_locations', ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_recent_item_locations_workspace_id'), table_name='recent_item_locations')
    op.drop_index(op.f('ix_recent_item_locations_user_id'), table_name='recent_item_locations')
    op.drop_index(op.f('ix_recent_item_locations_location_id'), table_name='recent_item_locations')
    op.drop_table('recent_item_locations')
