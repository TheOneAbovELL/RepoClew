"""Rules for allowed dependencies.

Revision ID: 0008
"""
import sqlalchemy as sa
from alembic import op

from repoclew.models import UTCDateTime

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'rule_sets',
        sa.Column('repository_id', sa.String(length=32), nullable=False),
        sa.Column('rules', sa.JSON(), nullable=False),
        sa.Column('author', sa.String(length=120), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('repository_id'),
    )


def downgrade() -> None:
    op.drop_table('rule_sets')
