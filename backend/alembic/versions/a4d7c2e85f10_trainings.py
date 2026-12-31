"""Trainings that some items need

Revision ID: a4d7c2e85f10
Revises: 9d2b6f4e1c85
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a4d7c2e85f10'
down_revision: Union[str, Sequence[str], None] = '9d2b6f4e1c85'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'trainings',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('workspace_id', sa.Integer(), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
    )
    op.create_index('ix_trainings_workspace_id', 'trainings', ['workspace_id'])
    op.create_table(
        'trained_people',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('training_id', sa.Integer(), sa.ForeignKey('trainings.id', ondelete='CASCADE'), nullable=False),
        sa.Column('workspace_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('person_id', sa.Integer(), sa.ForeignKey('people.id', ondelete='CASCADE'), nullable=True),
        sa.Column('trained_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ['user_id', 'workspace_id'], ['memberships.user_id', 'memberships.workspace_id'], ondelete='CASCADE'
        ),
        sa.UniqueConstraint('training_id', 'user_id'),
        sa.UniqueConstraint('training_id', 'person_id'),
    )
    op.create_index('ix_trained_people_member', 'trained_people', ['user_id', 'workspace_id'])
    op.create_index('ix_trained_people_person_id', 'trained_people', ['person_id'])
    # Written out because Alembic adds the foreign key in a second step, which
    # SQLite can only do by rebuilding the table, and that loses its triggers.
    op.execute('ALTER TABLE items ADD COLUMN training_id INTEGER REFERENCES trainings(id) ON DELETE SET NULL')
    op.create_index('ix_items_training_id', 'items', ['training_id'])


def downgrade() -> None:
    op.drop_index('ix_items_training_id', 'items')
    op.drop_column('items', 'training_id')
    op.drop_table('trained_people')
    op.drop_table('trainings')
