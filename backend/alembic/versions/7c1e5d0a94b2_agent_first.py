"""Keyless workspaces (claims) and agent signup events

Revision ID: 7c1e5d0a94b2
Revises: 25dac4ad0bac
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '7c1e5d0a94b2'
down_revision: Union[str, Sequence[str], None] = '25dac4ad0bac'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'workspace_claims',
        sa.Column('workspace_id', sa.Integer(), nullable=False),
        sa.Column('nonce', sa.String(), nullable=False),
        sa.Column('client_name', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('claimed_at', sa.DateTime(), nullable=True),
        sa.Column('claimed_by_user_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['claimed_by_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('workspace_id'),
    )
    op.create_index(op.f('ix_workspace_claims_expires_at'), 'workspace_claims', ['expires_at'])
    op.create_table(
        'agent_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('workspace_id', sa.Integer(), nullable=False),
        sa.Column('client_name', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_agent_events_kind'), 'agent_events', ['kind'])
    op.create_index(op.f('ix_agent_events_created_at'), 'agent_events', ['created_at'])


def downgrade() -> None:
    op.drop_table('agent_events')
    op.drop_table('workspace_claims')
