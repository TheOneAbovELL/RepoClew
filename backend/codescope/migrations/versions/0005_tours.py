"""Guided tours that people write themselves.

Revision ID: 0005
"""
import sqlalchemy as sa
from alembic import op

from codescope.models import UTCDateTime

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'tours',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
        sa.Column('user_id', sa.String(length=32), nullable=False),
        sa.Column('repository_id', sa.String(length=32), nullable=False),
        sa.Column('title', sa.String(length=160), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('stops', sa.JSON(), nullable=False),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_tours_user_id', 'tours', ['user_id'])
    op.create_index('ix_tours_repository_id', 'tours', ['repository_id'])


def downgrade() -> None:
    op.drop_index('ix_tours_repository_id', 'tours')
    op.drop_index('ix_tours_user_id', 'tours')
    op.drop_table('tours')
