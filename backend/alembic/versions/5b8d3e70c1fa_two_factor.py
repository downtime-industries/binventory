"""Two-factor sign-in

Revision ID: 5b8d3e70c1fa
Revises: 3f9a6c21d7e8
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '5b8d3e70c1fa'
down_revision: Union[str, Sequence[str], None] = '3f9a6c21d7e8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('totp_secret', sa.String(), nullable=True))
    op.add_column('users', sa.Column('totp_last_step', sa.Integer(), nullable=True))
    op.add_column('users', sa.Column('recovery_codes', sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'recovery_codes')
    op.drop_column('users', 'totp_last_step')
    op.drop_column('users', 'totp_secret')
