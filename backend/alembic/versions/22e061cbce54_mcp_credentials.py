"""mcp credentials

Workspace-bound, revocable bearer tokens for MCP access - replaces the
single global MCP_WORKSPACE_ID/API_TOKEN stopgap from Phase 1. Only a
sha256 hash of each token is stored; the raw value is shown once, at
creation time.

Revision ID: 22e061cbce54
Revises: a23585eb9b1f
Create Date: 2026-07-19 07:38:46.448820

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '22e061cbce54'
down_revision: Union[str, Sequence[str], None] = 'a23585eb9b1f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('mcp_credentials',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('token_hash', sa.String(), nullable=False),
    sa.Column('token_prefix', sa.String(), nullable=False),
    sa.Column('scope', sa.Enum('read_only', 'read_write', name='mcpcredentialscope'), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('last_used_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash')
    )
    op.create_index(op.f('ix_mcp_credentials_token_hash'), 'mcp_credentials', ['token_hash'], unique=True)
    op.create_index(op.f('ix_mcp_credentials_workspace_id'), 'mcp_credentials', ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_mcp_credentials_workspace_id'), table_name='mcp_credentials')
    op.drop_index(op.f('ix_mcp_credentials_token_hash'), table_name='mcp_credentials')
    op.drop_table('mcp_credentials')
    # Standalone Postgres enum type - DROP TABLE doesn't remove it, and a
    # fresh re-upgrade would otherwise collide with it still existing.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TYPE IF EXISTS mcpcredentialscope")
