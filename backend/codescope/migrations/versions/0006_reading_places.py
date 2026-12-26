"""Where a person was in a repository, so that they can go on there.

Revision ID: 0006
"""
import sqlalchemy as sa
from alembic import op

from codescope.models import UTCDateTime

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'reading_places',
        sa.Column('user_id', sa.String(length=32), nullable=False),
        sa.Column('repository_id', sa.String(length=32), nullable=False),
        sa.Column('places', sa.JSON(), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'repository_id'),
    )


def downgrade() -> None:
    op.drop_table('reading_places')
