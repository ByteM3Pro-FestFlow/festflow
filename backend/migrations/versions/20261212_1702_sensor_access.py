"""sensor access

Revision ID: 3c9a41d7e2b6
Revises: 650ea005f75b
"""

import sqlalchemy as sa
from alembic import op

revision: str = '3c9a41d7e2b6'
down_revision: str | None = '650ea005f75b'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Senzorii existenți sunt la porți pentru vizitatori, în afară de cel de mai jos.
    op.add_column('sensors', sa.Column('access', sa.Text(), server_default='public', nullable=False))
    op.create_check_constraint(op.f('ck_sensors_access'), 'sensors', "access IN ('public', 'staff')")
    # Senzorul real stă la intrarea personalului. Fără asta, până la următoarea încărcare a
    # datelor demo, trecerile lui ar intra în reperul promenadei.
    op.execute("UPDATE sensors SET access = 'staff' WHERE gate_id = 'poarta-personal'")


def downgrade() -> None:
    op.drop_constraint(op.f('ck_sensors_access'), 'sensors', type_='check')
    op.drop_column('sensors', 'access')
