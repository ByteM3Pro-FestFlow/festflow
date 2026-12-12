"""ingestion tables

Revision ID: 7e137afa4f81
Revises: 
"""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision: str = '7e137afa4f81'
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Imaginea din infra/ are deja extensia; un PostgreSQL gol, nu.
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.create_table('artists',
    sa.Column('id', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_artists'))
    )
    op.create_table('devices',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('virtual', sa.Boolean(), nullable=False),
    sa.Column('puppet', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('label', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('virtual OR NOT puppet', name=op.f('ck_devices_puppet_is_virtual')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_devices'))
    )
    op.create_geospatial_table('events',
    sa.Column('id', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('timezone', sa.Text(), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('venue_name', sa.Text(), nullable=False),
    sa.Column('venue_location', Geometry(geometry_type='POINT', srid=4326, dimension=2, spatial_index=False, from_text='ST_GeomFromEWKT', name='geometry', nullable=False), nullable=False),
    sa.Column('approach_thresholds_m', postgresql.ARRAY(sa.BigInteger()), nullable=False),
    sa.Column('simulated', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_events'))
    )
    op.create_table('evenings',
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('evening', sa.Date(), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('ends_at > starts_at', name=op.f('ck_evenings_ends_after_start')),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_evenings_event_id_events')),
    sa.PrimaryKeyConstraint('event_id', 'evening', name=op.f('pk_evenings'))
    )
    op.create_table('preferences',
    sa.Column('device_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('favorite_artist_ids', postgresql.ARRAY(sa.Text()), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_preferences_device_id_devices')),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_preferences_event_id_events')),
    sa.PrimaryKeyConstraint('device_id', 'event_id', name=op.f('pk_preferences'))
    )
    op.create_table('tickets',
    sa.Column('code', sa.Text(), nullable=False),
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('device_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.Text(), server_default='issued', nullable=False),
    sa.Column('registered_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status = 'issued' OR (device_id IS NOT NULL AND registered_at IS NOT NULL)", name=op.f('ck_tickets_registered_has_device')),
    sa.CheckConstraint("status IN ('issued', 'registered', 'scanned')", name=op.f('ck_tickets_status')),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_tickets_device_id_devices')),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_tickets_event_id_events')),
    sa.PrimaryKeyConstraint('code', name=op.f('pk_tickets'))
    )
    op.create_index(op.f('ix_tickets_device_id_event_id'), 'tickets', ['device_id', 'event_id'], unique=False)
    op.create_geospatial_table('zones',
    sa.Column('id', sa.Text(), nullable=False),
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('map_order', sa.BigInteger(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('zone_type', sa.Text(), nullable=True),
    sa.Column('requires_ticket', sa.Boolean(), nullable=True),
    sa.Column('capacity', sa.BigInteger(), nullable=True),
    sa.Column('area_m2', sa.Double(), nullable=True),
    sa.Column('stage_name', sa.Text(), nullable=True),
    sa.Column('monitor_circle', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('geometry', Geometry(geometry_type='POLYGON', srid=4326, dimension=2, spatial_index=False, from_text='ST_GeomFromEWKT', name='geometry', nullable=False), nullable=False),
    sa.CheckConstraint("kind IN ('perimeter', 'zone')", name=op.f('ck_zones_kind')),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_zones_event_id_events')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_zones'))
    )
    op.create_geospatial_index('idx_zones_geometry', 'zones', ['geometry'], unique=False, postgresql_using='gist', postgresql_ops={})
    op.create_index(op.f('ix_zones_event_id'), 'zones', ['event_id'], unique=False)
    op.create_geospatial_table('location_events',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('device_id', sa.Uuid(), nullable=False),
    sa.Column('type', sa.Text(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('time_basis', sa.Text(), nullable=False),
    sa.Column('zone_id', sa.Text(), nullable=True),
    sa.Column('position', Geometry(geometry_type='POINT', srid=4326, dimension=2, spatial_index=False, from_text='ST_GeomFromEWKT', name='geometry'), nullable=True),
    sa.Column('accuracy_m', sa.Double(), nullable=True),
    sa.Column('distance_m', sa.BigInteger(), nullable=True),
    sa.Column('eta_seconds', sa.BigInteger(), nullable=True),
    sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("time_basis IN ('wall', 'event')", name=op.f('ck_location_events_time_basis')),
    sa.CheckConstraint("type IN ('zone_enter', 'zone_exit', 'location', 'approach')", name=op.f('ck_location_events_type')),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_location_events_device_id_devices')),
    sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], name=op.f('fk_location_events_zone_id_zones')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_location_events'))
    )
    op.create_index(op.f('ix_location_events_device_id_occurred_at'), 'location_events', ['device_id', 'occurred_at'], unique=False)
    op.create_table('performances',
    sa.Column('id', sa.Text(), nullable=False),
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('evening', sa.Date(), nullable=False),
    sa.Column('artist_id', sa.Text(), nullable=False),
    sa.Column('stage_zone_id', sa.Text(), nullable=False),
    sa.Column('stage_name', sa.Text(), nullable=True),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('ends_at > starts_at', name=op.f('ck_performances_ends_after_start')),
    sa.ForeignKeyConstraint(['artist_id'], ['artists.id'], name=op.f('fk_performances_artist_id_artists')),
    sa.ForeignKeyConstraint(['event_id', 'evening'], ['evenings.event_id', 'evenings.evening'], name=op.f('fk_performances_event_id_evening_evenings')),
    sa.ForeignKeyConstraint(['stage_zone_id'], ['zones.id'], name=op.f('fk_performances_stage_zone_id_zones')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_performances'))
    )
    op.create_index(op.f('ix_performances_event_id_starts_at'), 'performances', ['event_id', 'starts_at'], unique=False)

    # location_events este doar adăugat. Ștergerea rămâne posibilă pentru resetarea simulării.
    op.execute("""
        CREATE FUNCTION reject_location_event_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'location_events este doar adăugat';
        END $$
    """)
    op.execute("""
        CREATE TRIGGER location_events_append_only BEFORE UPDATE ON location_events
        FOR EACH STATEMENT EXECUTE FUNCTION reject_location_event_update()
    """)


def downgrade() -> None:
    op.drop_index(op.f('ix_performances_event_id_starts_at'), table_name='performances')
    op.drop_table('performances')
    op.drop_index(op.f('ix_location_events_device_id_occurred_at'), table_name='location_events')
    op.drop_geospatial_table('location_events')
    op.execute("DROP FUNCTION reject_location_event_update()")
    op.drop_index(op.f('ix_zones_event_id'), table_name='zones')
    op.drop_geospatial_index('idx_zones_geometry', table_name='zones', postgresql_using='gist', column_name='geometry')
    op.drop_geospatial_table('zones')
    op.drop_index(op.f('ix_tickets_device_id_event_id'), table_name='tickets')
    op.drop_table('tickets')
    op.drop_table('preferences')
    op.drop_table('evenings')
    op.drop_geospatial_table('events')
    op.drop_table('devices')
    op.drop_table('artists')
