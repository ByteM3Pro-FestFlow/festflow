"""approach zone id

Revision ID: fb145df272d8
Revises: e94ea4d51ce6
"""

import sqlalchemy as sa
from alembic import op

revision: str = 'fb145df272d8'
down_revision: str | None = 'e94ea4d51ce6'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Zona de apropiere numită de un eveniment `approach`, doar dacă harta o cunoaște; altfel NULL.
    # Coloana nu are cheie străină: zonele de apropiere nu au tabel, sunt în harta din `seed_data`.
    op.add_column('location_events', sa.Column('approach_zone_id', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('location_events', 'approach_zone_id')
