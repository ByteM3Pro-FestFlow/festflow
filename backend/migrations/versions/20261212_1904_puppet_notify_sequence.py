"""puppet notify sequence

Revision ID: 8d2f6b1a4c57
Revises: 8d2f6b1c4e7a
"""

import sqlalchemy as sa
from alembic import op

revision: str = '8d2f6b1a4c57'
down_revision: str | None = '8d2f6b1c4e7a'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Câte notificări de activare s-au cerut pentru o marionetă. Zero pentru orice alt telefon.
    op.add_column(
        'devices', sa.Column('notify_sequence', sa.BigInteger(), server_default=sa.text('0'), nullable=False)
    )


def downgrade() -> None:
    op.drop_column('devices', 'notify_sequence')
