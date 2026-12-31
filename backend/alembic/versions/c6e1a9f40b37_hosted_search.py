"""What the hosted search index holds, and recent searches

Revision ID: c6e1a9f40b37
Revises: a4d7c2e85f10
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c6e1a9f40b37'
down_revision: Union[str, Sequence[str], None] = 'a4d7c2e85f10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'search_documents',
        sa.Column('item_id', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('content_hash', sa.String(), nullable=True),
        sa.Column('queued_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_search_documents_queued_at', 'search_documents', ['queued_at'])
    op.create_table(
        'search_queries',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('workspace_id', sa.Integer(), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('searcher', sa.String(), nullable=False),
        sa.Column('session_id', sa.String(), nullable=False),
        sa.Column('item_ids', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_search_queries_searcher', 'search_queries', ['workspace_id', 'searcher', 'created_at'])
    op.create_index('ix_search_queries_created_at', 'search_queries', ['created_at'])


def downgrade() -> None:
    op.drop_table('search_queries')
    op.drop_table('search_documents')
