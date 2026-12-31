"""Borrowers, loans, front desks and webhooks

Revision ID: 9d2b6f4e1c85
Revises: 8c4e1f7a92d3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '9d2b6f4e1c85'
down_revision: Union[str, Sequence[str], None] = '8c4e1f7a92d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # SQLite keeps roles as plain text, so only Postgres has a type to extend.
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("ALTER TYPE membershiprole ADD VALUE IF NOT EXISTS 'borrower'")

    op.add_column('memberships', sa.Column('name', sa.String(), nullable=True))
    op.add_column('workspaces', sa.Column('loan_days', sa.Integer(), nullable=True))
    op.add_column('workspaces', sa.Column('join_token', sa.String(), nullable=True))
    op.create_index('uq_workspaces_join_token', 'workspaces', ['join_token'], unique=True)

    op.create_table(
        'loans',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('workspace_id', sa.Integer(), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('item_id', sa.Integer(), sa.ForeignKey('items.id', ondelete='SET NULL'), nullable=True),
        sa.Column('item_name', sa.String(), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('borrower_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('borrower_name', sa.String(), nullable=True),
        sa.Column('taken_at', sa.DateTime(), nullable=False),
        sa.Column('due_on', sa.Date(), nullable=True),
        sa.Column('returned_at', sa.DateTime(), nullable=True),
        sa.Column('overdue_sent_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_loans_workspace_id', 'loans', ['workspace_id'])
    op.create_index('ix_loans_item_id', 'loans', ['item_id'])
    op.create_index('ix_loans_borrower_user_id', 'loans', ['borrower_user_id'])
    # Whatever is out already becomes a loan, to nobody in particular.
    op.execute(
        "INSERT INTO loans (workspace_id, item_id, item_name, quantity, taken_at) "
        "SELECT workspace_id, id, name, CASE WHEN quantity > 1 THEN quantity ELSE 1 END, checked_out_at FROM items WHERE checked_out_at IS NOT NULL"
    )

    op.create_table(
        'desks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('workspace_id', sa.Integer(), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('token_hash', sa.String(), nullable=False, unique=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_desks_workspace_id', 'desks', ['workspace_id'])
    op.create_table(
        'people',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('workspace_id', sa.Integer(), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_people_workspace_id', 'people', ['workspace_id'])

    op.create_table(
        'webhooks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('workspace_id', sa.Integer(), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('url', sa.String(), nullable=False),
        sa.Column('events', sa.String(), nullable=False),
        sa.Column('secret', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('last_success_at', sa.DateTime(), nullable=True),
        sa.Column('last_error', sa.String(), nullable=True),
        sa.Column('last_error_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_webhooks_workspace_id', 'webhooks', ['workspace_id'])
    op.create_table(
        'webhook_deliveries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('webhook_id', sa.Integer(), sa.ForeignKey('webhooks.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event', sa.String(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('next_attempt_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_webhook_deliveries_webhook_id', 'webhook_deliveries', ['webhook_id'])
    op.create_index('ix_webhook_deliveries_next_attempt_at', 'webhook_deliveries', ['next_attempt_at'])


def downgrade() -> None:
    op.drop_table('webhook_deliveries')
    op.drop_table('webhooks')
    op.drop_table('people')
    op.drop_table('desks')
    op.drop_table('loans')
    # The old code has no borrowers, and making them members would let them
    # change everything. Postgres can't drop the value from its type.
    op.execute("DELETE FROM memberships WHERE CAST(role AS VARCHAR) = 'borrower'")
    op.execute("DELETE FROM invitations WHERE CAST(role AS VARCHAR) = 'borrower'")
    op.drop_index('uq_workspaces_join_token', 'workspaces')
    op.drop_column('workspaces', 'join_token')
    op.drop_column('workspaces', 'loan_days')
    op.drop_column('memberships', 'name')
