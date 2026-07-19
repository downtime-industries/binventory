"""entitlements

What a workspace is allowed - assigned only by the private billing control
plane's internal API (backend/app/routes/internal.py), never touched by
Stripe directly from this repo. No row = unlimited (see
services/entitlements.py::get_effective_entitlements), so self-hosted
installs and any not-yet-billed workspace never need this table populated.

Revision ID: 61fe89d597cf
Revises: 22e061cbce54
Create Date: 2026-07-19 13:06:12.540916

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '61fe89d597cf'
down_revision: Union[str, Sequence[str], None] = '22e061cbce54'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('entitlements',
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('plan_name', sa.String(), nullable=False),
    sa.Column('max_members', sa.Integer(), nullable=True),
    sa.Column('mcp_enabled', sa.Boolean(), nullable=False),
    sa.Column('storage_quota_bytes', sa.BigInteger(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('workspace_id')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('entitlements')
