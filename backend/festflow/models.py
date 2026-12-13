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
    Identity,
    Index,
    MetaData,
    Sequence,
    Text,
    UniqueConstraint,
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
    approach_zone_id: Mapped[str | None]
    """Doar la `approach`: zona de apropiere numită, dacă harta are un `approach_zone` cu acel id.

    Nu apare în niciun răspuns, în MCP sau în jurnal; din ea se află doar poarta (`forecast.py`).
    """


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


class OperationsSnapshot(Base):
    """Ultimul tablou operațional al unui eveniment. Un tablou nou îl înlocuiește pe cel dinainte.

    `picture` este corpul `OperationsUpdate`, așa cum a sosit. `as_of` este pe ceasul
    evenimentului; `received_at` este ora reală a serverului.

    Orice tranzacție care scrie aici ia întâi `evening_lock.writing`, ca o golire a serii care
    rulează în același timp să nu lase în urmă rânduri din seara veche.
    """

    __tablename__ = "operations_snapshots"

    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), primary_key=True)
    run_id: Mapped[str]
    as_of: Mapped[datetime]
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())
    picture: Mapped[dict[str, Any]] = mapped_column(JSONB)


class SimulationCommand(Base):
    """Comenzile pe care le citește simulatorul, în ordinea din `sequence`.

    `sequence` îl dă doar baza și nu o ia niciodată de la capăt, nici după ce golirea serii
    șterge comenzile. `action` este corpul `Action`, iar `result` corpul `CommandResult`.
    `decision_id` și `action_id` nu au cheie străină: golirea șterge deciziile separat.

    `issued_at` este pe ceasul evenimentului, la intrarea în coadă. `created_at` și `resolved_at`
    sunt ore reale; `resolved_at` este momentul în care a sosit rezultatul sau a expirat comanda.

    Orice tranzacție care scrie aici ia întâi `evening_lock.writing`, ca o golire a serii care
    rulează în același timp să nu lase în urmă rânduri din seara veche.
    `sequence` se trage când rulează instrucțiunea, nu la commit. De aceea cine trage unul ia întâi
    blocajul de ordine (`commands.order_lock`), după `evening_lock.writing` și niciodată înaintea
    lui: numerele intră în ordinea în care au fost trase, iar un cititor care merge după
    `after` nu sare niciunul. Cititorii nu iau niciun blocaj.
    """

    __tablename__ = "simulation_commands"
    __table_args__ = (
        CheckConstraint("issuer IN ('agent', 'human')", name="issuer"),
        CheckConstraint("purpose IN ('apply', 'undo')", name="purpose"),
        CheckConstraint("status IN ('pending', 'applied', 'refused', 'expired')", name="status"),
        Index(None, "status", "sequence"),
    )

    sequence: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    id: Mapped[UUID] = mapped_column(unique=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"))
    # Rularea simulatorului din tabloul de atunci; lipsește cât nu a sosit niciun tablou.
    run_id: Mapped[str | None]
    issuer: Mapped[str]
    decision_id: Mapped[UUID | None]
    action_id: Mapped[UUID | None]
    purpose: Mapped[str] = mapped_column(server_default="apply")
    action: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(server_default="pending")
    issued_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    resolved_at: Mapped[datetime | None]


# De aici vine `agent_decisions.revision`, la scriere și la fiecare schimbare. O singură
# numărătoare pentru toate deciziile, trasă sub blocajul de ordine (vezi `AgentDecision`): decizia
# schimbată ultima are cel mai mare număr după ce tranzacția ei face commit. Golirea serii nu o
# atinge.
DECISION_REVISION = Sequence("agent_decision_revision_seq", metadata=Base.metadata)


class AgentDecision(Base):
    """O decizie a agentului: ce a văzut, ce a hotărât și ce a ieșit. Acțiunile ei au tabelul lor.

    La fiecare schimbare, serviciul pune din nou `revision = DECISION_REVISION.next_value()`.
    `trigger`, `evidence` și `outcome` sunt corpurile din contract.

    `decided_at` și `outcome_due_at` (când trebuie măsurat rezultatul) sunt pe ceasul
    evenimentului; `created_at` și `updated_at` sunt ore reale.

    Orice tranzacție care scrie aici ia întâi `evening_lock.writing`, ca o golire a serii care
    rulează în același timp să nu lase în urmă rânduri din seara veche.
    `revision` se trage când rulează instrucțiunea, nu la commit. De aceea cine trage unul ia întâi
    blocajul de ordine (`commands.order_lock`), după `evening_lock.writing` și niciodată înaintea
    lui: numerele intră în ordinea în care au fost trase, iar un cititor care merge după
    `after_revision` nu sare niciunul. Cititorii nu iau niciun blocaj.
    """

    __tablename__ = "agent_decisions"
    __table_args__ = (
        CheckConstraint("kind IN ('action', 'no_action', 'question')", name="kind"),
        CheckConstraint(
            "status IN ('proposed', 'executing', 'undoing', 'applied', 'undone', 'refused', "
            "'failed', 'rejected', 'expired', 'noted')",
            name="status",
        ),
        CheckConstraint("mode IN ('off', 'supervised', 'autonomous')", name="mode"),
        Index(None, "event_id", "revision"),
        Index(None, "event_id", "decided_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"))
    run_id: Mapped[str | None]
    revision: Mapped[int] = mapped_column(server_default=DECISION_REVISION.next_value(), unique=True)
    kind: Mapped[str]
    status: Mapped[str]
    # Modul agentului în clipa deciziei.
    mode: Mapped[str | None]
    trigger: Mapped[dict[str, Any]] = mapped_column(JSONB)
    summary: Mapped[str]
    reasoning: Mapped[str]
    question: Mapped[str | None]
    evidence: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    outcome: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    outcome_due_at: Mapped[datetime | None]
    model: Mapped[str | None]
    decided_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    simulated: Mapped[bool]


class AgentDecisionAction(Base):
    """Acțiunile unei decizii, în ordinea din `position`. Se șterg odată cu decizia.

    `action` este corpul `Action`; `refusal`, `effect` și `undo_refusal` sunt cele din contract.
    `command_id` și `undo_command_id` numesc comenzile trimise simulatorului, fără cheie străină.

    Toate momentele sunt pe ceasul evenimentului.

    Orice tranzacție care scrie aici ia întâi `evening_lock.writing`, ca o golire a serii care
    rulează în același timp să nu lase în urmă rânduri din seara veche.
    """

    __tablename__ = "agent_decision_actions"
    __table_args__ = (
        CheckConstraint("autonomy IN ('automatic', 'needs_acceptance')", name="autonomy"),
        CheckConstraint("position >= 0", name="position"),
        CheckConstraint(
            "status IN ('proposed', 'executing', 'applied', 'undoing', 'undone', 'refused', "
            "'failed', 'rejected', 'expired')",
            name="status",
        ),
        UniqueConstraint("decision_id", "position"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    decision_id: Mapped[UUID] = mapped_column(ForeignKey("agent_decisions.id", ondelete="CASCADE"))
    position: Mapped[int]
    action: Mapped[dict[str, Any]] = mapped_column(JSONB)
    summary: Mapped[str]
    autonomy: Mapped[str]
    status: Mapped[str]
    refusal: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    effect: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    undo_refusal: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    command_id: Mapped[UUID | None]
    undo_command_id: Mapped[UUID | None]
    expires_at: Mapped[datetime | None]
    accepted_at: Mapped[datetime | None]
    applied_at: Mapped[datetime | None]
    undo_until: Mapped[datetime | None]
    undone_at: Mapped[datetime | None]


class AgentPolicy(Base):
    """Regulile organizatorului pentru agent: texte scurte. Golirea serii nu le atinge.

    `created_at` este ora reală.
    """

    __tablename__ = "agent_policies"
    __table_args__ = (
        CheckConstraint("char_length(text) BETWEEN 1 AND 280", name="text"),
        CheckConstraint("source IN ('human', 'chat')", name="source"),
        Index(None, "event_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"))
    text: Mapped[str]
    source: Mapped[str] = mapped_column(server_default="human")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AgentState(Base):
    """Starea agentului, un rând pe eveniment. Fără rând, agentul este oprit.

    Golirea serii păstrează rândul și `mode`, ales de om, și golește pauza și ultimele momente;
    doar dacă a golit ceva, pune `updated_at` la ora reală.

    `last_decision_at` și `last_heartbeat_at` sunt pe ceasul evenimentului; `updated_at` este
    ora reală.
    """

    __tablename__ = "agent_state"
    __table_args__ = (
        CheckConstraint("mode IN ('off', 'supervised', 'autonomous')", name="mode"),
        # Codul și mesajul pauzei vin împreună.
        CheckConstraint("(paused_code IS NULL) = (paused_message IS NULL)", name="paused"),
    )

    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), primary_key=True)
    mode: Mapped[str] = mapped_column(server_default="off")
    # De ce s-a oprit singur agentul; goale cât merge sau cât este oprit de om.
    paused_code: Mapped[str | None]
    paused_message: Mapped[str | None]
    last_decision_at: Mapped[datetime | None]
    last_heartbeat_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SituationProblem(Base):
    """Problemele pe care detectorul le vede acum, ca „văzută prima oară” să țină între evaluări.

    `first_seen_at` și `last_seen_at` sunt pe ceasul evenimentului.

    Orice tranzacție care scrie aici ia întâi `evening_lock.writing`, ca o golire a serii care
    rulează în același timp să nu lase în urmă rânduri din seara veche.
    """

    __tablename__ = "situation_problems"
    __table_args__ = (
        CheckConstraint("severity BETWEEN 0 AND 1", name="severity"),
        CheckConstraint(
            "agent_severity IS NULL OR agent_severity BETWEEN 0 AND 1", name="agent_severity"
        ),
    )

    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), primary_key=True)
    problem_id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    severity: Mapped[float]
    first_seen_at: Mapped[datetime]
    last_seen_at: Mapped[datetime]
    # Gravitatea la care agentul s-a ocupat ultima oară de problemă și decizia de atunci.
    agent_severity: Mapped[float | None]
    agent_decision_id: Mapped[UUID | None]
