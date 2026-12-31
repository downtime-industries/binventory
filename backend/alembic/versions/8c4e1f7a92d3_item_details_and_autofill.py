"""Brand, model, serial number and dates on items, and autofill limits

Revision ID: 8c4e1f7a92d3
Revises: 5b8d3e70c1fa
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '8c4e1f7a92d3'
down_revision: Union[str, Sequence[str], None] = '5b8d3e70c1fa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('items', sa.Column('brand', sa.String(), nullable=True))
    op.add_column('items', sa.Column('model', sa.String(), nullable=True))
    op.add_column('items', sa.Column('serial_number', sa.String(), nullable=True))
    op.add_column('items', sa.Column('purchase_date', sa.Date(), nullable=True))
    op.add_column('items', sa.Column('warranty_until', sa.Date(), nullable=True))
    op.add_column('entitlements', sa.Column('autofill_monthly_limit', sa.Integer(), nullable=True))
    op.create_table(
        'autofill_usage',
        sa.Column('workspace_id', sa.Integer(), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('month', sa.String(length=7), primary_key=True),
        sa.Column('used', sa.Integer(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('autofill_usage')
    op.drop_column('entitlements', 'autofill_monthly_limit')
    for column in ('warranty_until', 'purchase_date', 'serial_number', 'model', 'brand'):
        op.drop_column('items', column)
