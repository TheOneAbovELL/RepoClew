"""Blocks of ids for imports, the size of a job, and an index for the members of a class.

Revision ID: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('id_blocks',
        sa.Column('name', sa.String(length=40), nullable=False),
        sa.Column('next', sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint('name', name=op.f('pk_id_blocks')),
    )
    # Not in batch mode: SQLite adds a column in place, without copying the table.
    op.add_column('jobs', sa.Column('size', sa.BigInteger(), server_default='0', nullable=False))
    op.create_index(op.f('ix_symbols_parent_id'), 'symbols', ['parent_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_symbols_parent_id'), table_name='symbols')
    with op.batch_alter_table('jobs') as batch_op:
        batch_op.drop_column('size')
    op.drop_table('id_blocks')
