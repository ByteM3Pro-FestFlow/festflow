"""Tabelele din PostgreSQL. Schema se schimbă doar prin migrări Alembic.

Zonele, artiștii și concertele au id-uri text unice în tot sistemul, nu doar în cadrul unui
eveniment: un eveniment de locație spune doar `zone_id`, fără festival.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True), date: Date, int: BigInteger}


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (CheckConstraint("virtual OR NOT puppet", name="puppet_is_virtual"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    virtual: Mapped[bool]
    puppet: Mapped[bool] = mapped_column(server_default=text("false"))
    label: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # Doar pentru marionete: câte notificări de activare s-au cerut. Stă aici, nu lângă țintă,
    # fiindcă o marionetă care nu a fost mutată încă nu are rând în `puppet_targets`.
    notify_sequence: Mapped[int] = mapped_column(server_default=text("0"))


class Event(Base):
    __tablename__ = "events"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    timezone: Mapped[str]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    venue_name: Mapped[str]
    # Punctul față de care se măsoară distanța și ETA.
    venue_location: Mapped[Any] = mapped_column(Geometry("POINT", 4326, spatial_index=False))
    approach_thresholds_m: Mapped[list[int]] = mapped_column(ARRAY(BigInteger))
    simulated: Mapped[bool]


class Evening(Base):
    """O seară trece de miezul nopții și poartă data locală la care începe."""

    __tablename__ = "evenings"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="ends_after_start"),)

    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), primary_key=True)
    evening: Mapped[date] = mapped_column(primary_key=True)
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]


class Zone(Base):
    """Perimetrul și zonele din harta demo. `map_order` păstrează ordinea din fișier."""

    __tablename__ = "zones"
    __table_args__ = (CheckConstraint("kind IN ('perimeter', 'zone')", name="kind"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), index=True)
    map_order: Mapped[int]
    kind: Mapped[str]
    name: Mapped[str]
    zone_type: Mapped[str | None]
    requires_ticket: Mapped[bool | None]
    capacity: Mapped[int | None]
    area_m2: Mapped[float | None]
    stage_name: Mapped[str | None]
    monitor_circle: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    geometry: Mapped[Any] = mapped_column(Geometry("POLYGON", 4326))


class Artist(Base):
    __tablename__ = "artists"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]


class Performance(Base):
    __tablename__ = "performances"
    __table_args__ = (
        ForeignKeyConstraint(["event_id", "evening"], ["evenings.event_id", "evenings.evening"]),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        Index(None, "event_id", "starts_at"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    event_id: Mapped[str]
    evening: Mapped[date]
    artist_id: Mapped[str] = mapped_column(ForeignKey("artists.id"))
    stage_zone_id: Mapped[str] = mapped_column(ForeignKey("zones.id"))
    stage_name: Mapped[str | None]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        CheckConstraint("status IN ('issued', 'registered', 'scanned')", name="status"),
        CheckConstraint(
            "status = 'issued' OR (device_id IS NOT NULL AND registered_at IS NOT NULL)",
            name="registered_has_device",
        ),
        Index(None, "device_id", "event_id"),
    )

    code: Mapped[str] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"))
    device_id: Mapped[UUID | None] = mapped_column(ForeignKey("devices.id"))
    status: Mapped[str] = mapped_column(server_default="issued")
    registered_at: Mapped[datetime | None]


class Preference(Base):
    """Favoriții unui telefon, în ordine. Lista se înlocuiește întreagă la fiecare salvare."""

    __tablename__ = "preferences"

    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), primary_key=True)
    favorite_artist_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    updated_at: Mapped[datetime]


class LocationEvent(Base):
    """Evenimentele brute de la telefoane, așa cum au sosit. Un trigger oprește modificarea lor.

    `occurred_at` este pe ceasul din `time_basis`; `received_at` este ora reală a serverului.
    """

    __tablename__ = "location_events"
    __table_args__ = (
        CheckConstraint("type IN ('zone_enter', 'zone_exit', 'location', 'approach')", name="type"),
        CheckConstraint("time_basis IN ('wall', 'event')", name="time_basis"),
        # Ultimul semn al unui telefon se caută separat pe fiecare ceas.
        Index(None, "device_id", "time_basis", "occurred_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id"))
    type: Mapped[str]
    occurred_at: Mapped[datetime]
    time_basis: Mapped[str]
    zone_id: Mapped[str | None] = mapped_column(ForeignKey("zones.id"))
    position: Mapped[Any | None] = mapped_column(Geometry("POINT", 4326, spatial_index=False))
    accuracy_m: Mapped[float | None]
    distance_m: Mapped[int | None]
    eta_seconds: Mapped[int | None]
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Sensor(Base):
    """Senzorii din harta demo. `zone_id` este zona, sau perimetrul, în care se intră prin poartă.

    `access` este al porții: pe la `staff` nu trec vizitatori, deci nu intră în niciun reper.
    """

    __tablename__ = "sensors"
    __table_args__ = (CheckConstraint("access IN ('public', 'staff')", name="access"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), index=True)
    map_order: Mapped[int]
    name: Mapped[str]
    gate_id: Mapped[str]
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.id"))
    location: Mapped[Any] = mapped_column(Geometry("POINT", 4326, spatial_index=False))
    virtual: Mapped[bool]
    access: Mapped[str] = mapped_column(server_default="public")


class SensorReading(Base):
    """Citirile brute, așa cum au sosit. `measured_at` este pe ceasul din `time_basis`."""

    __tablename__ = "sensor_readings"
    __table_args__ = (
        CheckConstraint("time_basis IN ('wall', 'event')", name="time_basis"),
        CheckConstraint("direction IN ('in', 'out', 'unknown')", name="direction"),
        Index(None, "sensor_id", "measured_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    sensor_id: Mapped[str] = mapped_column(ForeignKey("sensors.id"))
    measured_at: Mapped[datetime]
    time_basis: Mapped[str]
    window_seconds: Mapped[int]
    count: Mapped[int]
    direction: Mapped[str]
    virtual: Mapped[bool]
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())


class QueueReading(Base):
    """Citirile senzorilor de coadă de la standuri, așa cum au sosit.

    `measured_at` este pe ceasul din `time_basis`. Punctele de interes nu au tabel: `poi_id`
    se verifică la primire, cu harta din `seed_data`.
    """

    __tablename__ = "queue_readings"
    __table_args__ = (
        CheckConstraint("time_basis IN ('wall', 'event')", name="time_basis"),
        CheckConstraint("waiting >= 0", name="waiting"),
        CheckConstraint("wait_seconds >= 0", name="wait_seconds"),
        Index(None, "poi_id", "measured_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    poi_id: Mapped[str]
    measured_at: Mapped[datetime]
    time_basis: Mapped[str]
    waiting: Mapped[int]
    wait_seconds: Mapped[int | None]
    virtual: Mapped[bool]
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ClockAnchor(Base):
    """Istoricul ceasului simulat. Fără nicio ancoră, ceasul evenimentului este cel real."""

    __tablename__ = "clock_anchors"
    __table_args__ = (CheckConstraint("speed > 0", name="speed"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    wall: Mapped[datetime]
    event: Mapped[datetime]
    speed: Mapped[float]
    running: Mapped[bool]


class PuppetTarget(Base):
    """Unde trebuie să ajungă o marionetă. `sequence` crește la fiecare mutare."""

    __tablename__ = "puppet_targets"

    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    lat: Mapped[float]
    lon: Mapped[float]
    sequence: Mapped[int]
