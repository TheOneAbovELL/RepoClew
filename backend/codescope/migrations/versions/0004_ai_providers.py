"""Model providers that people set up for themselves, and which of them a use belongs to.

Revision ID: 0004
"""
import sqlalchemy as sa
from alembic import op

from codescope.models import UTCDateTime

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'ai_providers',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.String(length=32), nullable=False),
        sa.Column('vendor', sa.String(length=20), nullable=False),
        sa.Column('base_url', sa.String(length=300), nullable=False),
        sa.Column('key_encrypted', sa.Text(), nullable=False),
        sa.Column('key_hint', sa.String(length=8), nullable=False),
        sa.Column('model', sa.String(length=160), nullable=False),
        sa.Column('fast_model', sa.String(length=160), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('fallback', sa.Boolean(), nullable=False),
        sa.Column('input_tokens', sa.Integer(), nullable=False),
        sa.Column('daily_tokens', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('status_text', sa.String(length=300), nullable=False),
        sa.Column('status_at', UTCDateTime(), nullable=True),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ai_providers_user_id', 'ai_providers', ['user_id'])
    with op.batch_alter_table('usage_records') as batch_op:
        batch_op.add_column(sa.Column('provider_id', sa.String(length=32), nullable=True))
        batch_op.create_foreign_key('fk_usage_records_provider', 'ai_providers', ['provider_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    with op.batch_alter_table('usage_records') as batch_op:
        batch_op.drop_constraint('fk_usage_records_provider', type_='foreignkey')
        batch_op.drop_column('provider_id')
    op.drop_index('ix_ai_providers_user_id', 'ai_providers')
    op.drop_table('ai_providers')
