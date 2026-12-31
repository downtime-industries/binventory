"""Apps connected over OAuth, and their tokens

Revision ID: 3f9a6c21d7e8
Revises: 7c1e5d0a94b2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '3f9a6c21d7e8'
down_revision: Union[str, Sequence[str], None] = '7c1e5d0a94b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'connected_apps',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('workspace_id', sa.Integer(), nullable=False),
        sa.Column('client_id', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('can_write', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('connected_at', sa.DateTime(), nullable=True),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_connected_apps_user_id'), 'connected_apps', ['user_id'])
    op.create_index(op.f('ix_connected_apps_workspace_id'), 'connected_apps', ['workspace_id'])
    op.create_table(
        'connected_app_tokens',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('app_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('token_hash', sa.String(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=True),
        sa.Column('redirect_uri', sa.String(), nullable=True),
        sa.Column('code_challenge', sa.String(), nullable=True),
        sa.ForeignKeyConstraint(['app_id'], ['connected_apps.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_connected_app_tokens_app_id'), 'connected_app_tokens', ['app_id'])
    op.create_index(op.f('ix_connected_app_tokens_token_hash'), 'connected_app_tokens', ['token_hash'], unique=True)
    op.create_index(op.f('ix_connected_app_tokens_expires_at'), 'connected_app_tokens', ['expires_at'])


def downgrade() -> None:
    op.drop_table('connected_app_tokens')
    op.drop_table('connected_apps')
