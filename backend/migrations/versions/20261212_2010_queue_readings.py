"""queue readings

Revision ID: 8d2f6b1c4e7a
Revises: 3c9a41d7e2b6
"""

import sqlalchemy as sa
from alembic import op

revision: str = '8d2f6b1c4e7a'
down_revision: str | None = '3c9a41d7e2b6'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Citirile senzorilor de coadă de la standuri. Punctele de interes nu au tabel, deci
    # `poi_id` nu are cheie străină: se verifică la primire, cu harta.
    op.create_table(
        'queue_readings',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('poi_id', sa.Text(), nullable=False),
        sa.Column('measured_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('time_basis', sa.Text(), nullable=False),
        sa.Column('waiting', sa.BigInteger(), nullable=False),
        sa.Column('wait_seconds', sa.BigInteger(), nullable=True),
        sa.Column('virtual', sa.Boolean(), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("time_basis IN ('wall', 'event')", name=op.f('ck_queue_readings_time_basis')),
        sa.CheckConstraint('waiting >= 0', name=op.f('ck_queue_readings_waiting')),
        sa.CheckConstraint('wait_seconds >= 0', name=op.f('ck_queue_readings_wait_seconds')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_queue_readings')),
    )
    op.create_index(
        op.f('ix_queue_readings_poi_id_measured_at'), 'queue_readings', ['poi_id', 'measured_at'], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_queue_readings_poi_id_measured_at'), table_name='queue_readings')
    op.drop_table('queue_readings')
