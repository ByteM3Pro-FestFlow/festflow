"""Modelele din `contracts/openapi.yaml`. Contractul este sursa; aici se oglindește."""

import re
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    SkipValidation,
    WithJsonSchema,
    model_validator,
)

MAX_BATCH = 1000
MAX_QUEUE_BATCH = 500
MAX_INTEGER = 2**31 - 1

UUID_FORM = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)
TIMESTAMP_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"
TIMESTAMP_FORM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _uuid_text(value: Any) -> Any:
    if isinstance(value, UUID) or (isinstance(value, str) and UUID_FORM.fullmatch(value)):
        return value
    raise ValueError("trebuie să fie un UUID")


def _utc_text(value: Any) -> Any:
    if isinstance(value, datetime) or (isinstance(value, str) and TIMESTAMP_FORM.fullmatch(value)):
        return value
    raise ValueError("trebuie să fie un moment UTC, de forma 2025-07-12T21:00:00Z")


def _format_utc(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _number(value: Any) -> Any:
    # Pydantic ar converti și texte sau valori logice, pe care schema nu le acceptă.
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("trebuie să fie un număr")
    return value


def _fits_database(value: int) -> int:
    # Altfel, o valoare absurdă ar da 500, iar clientul ar retrimite lotul la nesfârșit.
    if value > MAX_INTEGER:
        raise ValueError("este prea mare")
    return value


def _storable_text(value: str) -> str:
    # PostgreSQL nu poate păstra caracterul nul și nici jumătăți de pereche Unicode.
    if "\x00" in value or any("\ud800" <= character <= "\udfff" for character in value):
        raise ValueError("conține un caracter nepermis")
    return value


Uuid = Annotated[
    UUID, BeforeValidator(_uuid_text), WithJsonSchema({"type": "string", "format": "uuid"})
]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64)]
Timestamp = Annotated[
    datetime,
    BeforeValidator(_utc_text),
    PlainSerializer(_format_utc, return_type=str, when_used="unless-none"),
    WithJsonSchema({"type": "string", "format": "date-time", "pattern": TIMESTAMP_PATTERN}),
]
PlainText = Annotated[str, AfterValidator(_storable_text)]
Natural = Annotated[
    int, Field(ge=0), AfterValidator(_fits_database), BeforeValidator(_number)
]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False), BeforeValidator(_number)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False), BeforeValidator(_number)]
Accuracy = Annotated[float, Field(ge=0, allow_inf_nan=False), BeforeValidator(_number)]

TimeBasis = Literal["wall", "event"]
ZoneType = Literal["promenade", "stage", "bar", "stand", "attraction"]
Audience = Literal["ticket", "promenade"]
AudienceScope = Literal["all", "ticket", "promenade"]
PoiCategory = Literal[
    "toilet", "food", "drink", "shop", "activation", "attraction", "service", "medical"
]
Counted = Annotated[int, Field(ge=0)]


def _without_null_defaults(schema: dict[str, Any]) -> None:
    for field in schema.get("properties", {}).values():
        if field.get("default", ...) is None:
            del field["default"]


class Output(BaseModel):
    """Un câmp opțional are tipul lui simplu și valoarea implicită `None`, care înseamnă „lipsește”.

    Contractul nu are `null`: la primire este refuzat, iar la trimitere câmpul se omite
    (`response_model_exclude_none=True` pe fiecare rută).
    """

    model_config = ConfigDict(json_schema_extra=_without_null_defaults)

    @classmethod
    def of(cls, **values: Any) -> Self:
        """Construiește modelul din valori citite din bază, unde `NULL` înseamnă „lipsește”."""
        return cls(**{name: value for name, value in values.items() if value is not None})


class Input(Output):
    model_config = ConfigDict(extra="forbid")


class Error(Output):
    code: str
    message: str


class Coordinates(Input):
    lat: Latitude
    lon: Longitude


# --- Dispozitive ---


class DeviceRegistration(Input):
    virtual: Annotated[bool, Field(strict=True)]
    label: Annotated[PlainText, Field(max_length=64)] = None


class Device(Output):
    device_id: Uuid
    virtual: bool
    puppet: bool
    label: str = None
    created_at: Timestamp


class TicketRegistration(Input):
    code: Annotated[PlainText, Field(min_length=1, max_length=128)]


class Ticket(Output):
    code: str
    event_id: Slug
    device_id: Uuid
    status: Literal["issued", "registered", "scanned"]
    registered_at: Timestamp


def _unique(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("conține valori repetate")
    return values


FavoriteArtists = Annotated[
    list[Slug],
    Field(max_length=50, json_schema_extra={"uniqueItems": True}),
    AfterValidator(_unique),
]


class PreferencesUpdate(Input):
    favorite_artist_ids: FavoriteArtists


class Preferences(Output):
    device_id: Uuid
    event_id: Slug
    favorite_artist_ids: list[Slug]
    updated_at: Timestamp = None


class VisitorZoneTime(Output):
    zone_id: Slug
    name: str
    zone_type: ZoneType
    seconds: Counted
    visits: Counted


class VisitorTypeTime(Output):
    zone_type: ZoneType
    seconds: Counted


class VisitorVisit(Output):
    zone_id: Slug
    start: Timestamp
    end: Timestamp


class VisitorStay(Output):
    arrival: Timestamp
    departure: Timestamp


class VisitorStats(Output):
    device_id: Uuid
    event_id: Slug
    evening: date
    as_of: Timestamp
    simulated: bool
    in_venue: bool
    current_zone_id: Slug = None
    total_seconds: Counted
    zones: list[VisitorZoneTime]
    by_type: list[VisitorTypeTime]
    # Opțională doar în contract, pentru clienții care citesc un server mai vechi.
    # De aici pleacă mereu.
    visits: list[VisitorVisit] = None
    stay: VisitorStay = None


# --- Conținut ---


class Evening(Output):
    evening: date
    starts_at: Timestamp
    ends_at: Timestamp


class Venue(Output):
    name: str
    location: Coordinates


class Event(Output):
    event_id: Slug
    name: str
    timezone: str
    starts_at: Timestamp
    ends_at: Timestamp
    evenings: list[Evening]
    venue: Venue
    approach_thresholds_m: list[Annotated[int, Field(ge=1)]]
    simulated: bool


class EventList(Output):
    events: list[Event]


class Artist(Output):
    artist_id: Slug
    name: str


class Performance(Output):
    performance_id: Slug
    artist: Artist
    stage_zone_id: Slug
    stage_name: str = None
    evening: date
    starts_at: Timestamp
    ends_at: Timestamp


class Lineup(Output):
    event_id: Slug
    performances: list[Performance]


LonLat = Annotated[list[float], Field(min_length=2, max_length=2)]


class PolygonGeometry(Output):
    type: Literal["Polygon"]
    coordinates: Annotated[
        list[Annotated[list[LonLat], Field(min_length=4)]], Field(min_length=1)
    ]


class MonitorCircle(Output):
    center: LonLat
    radius_m: Annotated[float, Field(ge=0)]


class ZoneProperties(Output):
    kind: Literal["perimeter", "zone"]
    id: Slug
    name: str
    zone_type: ZoneType = None
    requires_ticket: bool = None
    capacity: Annotated[int, Field(ge=0)] = None
    area_m2: Annotated[float, Field(ge=0)] = None
    stage_name: str = None
    monitor_circle: MonitorCircle = None


class ZoneFeature(Output):
    type: Literal["Feature"]
    geometry: PolygonGeometry
    properties: ZoneProperties


class ZoneCollection(Output):
    type: Literal["FeatureCollection"]
    features: list[ZoneFeature]


class PointGeometry(Output):
    type: Literal["Point"]
    coordinates: LonLat


class PoiProperties(Output):
    kind: Literal["poi"]
    id: Slug
    name: str
    category: PoiCategory
    zone_id: Slug
    brand: str = None
    legend: str = None
    legend_section: str = None
    footprint_m: Annotated[
        list[Annotated[float, Field(gt=0)]], Field(min_length=2, max_length=2)
    ] = None


class PoiFeature(Output):
    type: Literal["Feature"]
    geometry: PointGeometry
    properties: PoiProperties


class PoiCollection(Output):
    type: Literal["FeatureCollection"]
    features: list[PoiFeature]


# --- Ingestie ---


class Position(Coordinates):
    accuracy_m: Accuracy


class _LocationEvent(Input):
    id: Uuid
    device_id: Uuid
    occurred_at: Timestamp
    time_basis: TimeBasis


class ZoneEnterEvent(_LocationEvent):
    type: Literal["zone_enter"]
    zone_id: Slug
    position: Position = None


class ZoneExitEvent(_LocationEvent):
    type: Literal["zone_exit"]
    zone_id: Slug
    position: Position = None


class LocationPointEvent(_LocationEvent):
    type: Literal["location"]
    position: Position


class ApproachEvent(_LocationEvent):
    type: Literal["approach"]
    distance_m: Natural
    eta_seconds: Natural = None
    # Se păstrează dacă harta cunoaște zona (altfel NULL); nu apare în niciun răspuns. Cifrele pe
    # intrări care ies din ea apar doar cu `APPROACH_ZONES_ENABLED`.
    approach_zone_id: Slug = None


LocationEvent = Annotated[
    ZoneEnterEvent | ZoneExitEvent | LocationPointEvent | ApproachEvent, Field(discriminator="type")
]


class LocationEventBatch(Input):
    # Evenimentele se validează unul câte unul în serviciu: cel greșit este refuzat, nu tot lotul.
    events: Annotated[
        list[SkipValidation[LocationEvent]], Field(min_length=1, max_length=MAX_BATCH)
    ]


class SensorReading(Input):
    id: Uuid
    sensor_id: Slug
    measured_at: Timestamp
    time_basis: TimeBasis
    window_seconds: Annotated[
        int, Field(ge=1), AfterValidator(_fits_database), BeforeValidator(_number)
    ]
    count: Natural
    direction: Literal["in", "out", "unknown"]
    virtual: Annotated[bool, Field(strict=True)]
    # Primite și nepăstrate: tabelul nu are încă coloane pentru ele (#390).
    people_now: Annotated[int, Field(ge=0, le=3), BeforeValidator(_number)] = None
    inferred_count: Natural = None
    saturated: Annotated[bool, Field(strict=True)] = None

    @model_validator(mode="after")
    def _inferred_within_count(self) -> Self:
        if self.inferred_count is not None and self.inferred_count > self.count:
            raise ValueError("`inferred_count` este cel mult `count`")
        return self


# Câmpurile din contract pe care `sensor_readings` nu le păstrează încă.
UNSTORED_READING_FIELDS = frozenset({"people_now", "inferred_count", "saturated"})


class SensorReadingBatch(Input):
    readings: Annotated[
        list[SkipValidation[SensorReading]], Field(min_length=1, max_length=MAX_BATCH)
    ]


class QueueReading(Input):
    reading_id: Uuid
    poi_id: Slug
    measured_at: Timestamp
    time_basis: TimeBasis
    waiting: Natural
    wait_seconds: Natural = None
    virtual: Annotated[bool, Field(strict=True)]


class QueueReadingBatch(Input):
    readings: Annotated[
        list[SkipValidation[QueueReading]], Field(min_length=1, max_length=MAX_QUEUE_BATCH)
    ]


class IngestRejection(Output):
    id: Uuid
    reason: Literal["unknown_device", "unknown_zone", "unknown_sensor", "unknown_poi", "invalid"]


class IngestResult(Output):
    accepted: Annotated[int, Field(ge=0)]
    duplicates: Annotated[int, Field(ge=0)]
    rejected: list[IngestRejection]


# --- Agregate ---


class Estimate(Output):
    hidden: bool
    people: Counted = None
    devices: Counted = None


class AudienceBreakdown(Output):
    total: Estimate
    ticket: Estimate
    promenade: Estimate


class ZoneOccupancy(Output):
    zone_id: Slug
    name: str
    zone_type: ZoneType
    requires_ticket: bool
    stage_name: str = None
    capacity: Counted = None
    people: AudienceBreakdown
    load: Annotated[float, Field(ge=0)] = None
    trend: Literal["up", "down", "flat"] = None


class Occupancy(Output):
    event_id: Slug
    as_of: Timestamp
    simulated: bool
    inside: AudienceBreakdown
    departed_last_hour: Estimate
    zones: list[ZoneOccupancy]


class ZoneDwell(Output):
    zone_id: Slug
    name: str
    zone_type: ZoneType
    stage_name: str = None
    hidden: bool
    visits: Counted = None
    devices: Counted = None
    avg_seconds: Counted = None
    median_seconds: Counted = None


class Dwell(Output):
    event_id: Slug
    evening: date
    as_of: Timestamp
    simulated: bool
    audience: AudienceScope
    zones: list[ZoneDwell]


class SplitInterval(Output):
    starts_at: Timestamp
    ends_at: Timestamp
    people: AudienceBreakdown


class VisitorSplit(Output):
    event_id: Slug
    evening: date
    as_of: Timestamp
    simulated: bool
    interval_minutes: int
    now: AudienceBreakdown
    series: list[SplitInterval]


# --- Senzori și scalare ---


class Count(Output):
    hidden: bool
    value: Counted = None


class ScalingFactor(Output):
    audience: Audience
    factor: Annotated[float, Field(ge=1)]
    basis: Literal["sensors", "none"]
    reference_count: Counted = None
    sample_entries: Count


SensorStatus = Literal["ok", "no_data"]


class SampleSize(Output):
    active_devices: Count
    devices_inside: Count


class SensorHealth(Output):
    sensor_id: Slug
    status: SensorStatus
    virtual: bool
    last_reading_at: Timestamp = None


class DataQuality(Output):
    event_id: Slug
    as_of: Timestamp
    simulated: bool
    min_group_size: int
    last_event_at: Timestamp = None
    freshness_seconds: Counted = None
    sample: SampleSize
    scaling: list[ScalingFactor]
    sensors: list[SensorHealth]


class PoiQueue(Output):
    poi_id: Slug
    name: str
    category: PoiCategory
    zone_id: Slug = None
    brand: str = None
    waiting: Counted
    wait_seconds: Counted = None
    level: Literal["free", "moderate", "busy"]
    trend: Literal["falling", "steady", "rising"]
    measured_at: Timestamp
    status: SensorStatus


class Queues(Output):
    event_id: Slug
    as_of: Timestamp
    simulated: bool
    queues: list[PoiQueue]


class SensorCalibration(Output):
    measured_on: date
    sample_passes: Annotated[int, Field(ge=1)]
    error_percent: Annotated[float, Field(ge=0)]


class SensorCount(Output):
    sensor_id: Slug
    name: str
    gate_id: Slug
    zone_id: Slug = None
    access: Literal["public", "staff"] = None
    location: Coordinates
    virtual: bool
    status: SensorStatus
    last_reading_at: Timestamp = None
    total: Counted = None
    total_in: Counted = None
    total_out: Counted = None
    last_5m: Counted = None
    # Declarate, dar neîntoarse până nu se păstrează citirile care le dau (#390).
    people_now: Annotated[int, Field(ge=0, le=3)] = None
    inferred_total: Counted = None
    saturated: bool = None
    calibration: SensorCalibration = None


class SensorCounts(Output):
    event_id: Slug
    evening: date
    as_of: Timestamp
    simulated: bool
    sensors: list[SensorCount]


# --- Live și ceas ---


class Clock(Output):
    mode: Literal["real", "simulated"]
    running: bool
    speed: Annotated[float, Field(gt=0)]
    now: Timestamp
    wall_now: Timestamp
    anchor_event: Timestamp
    anchor_wall: Timestamp


class ClockUpdate(Input):
    now: Timestamp
    speed: Annotated[float, Field(gt=0, le=3600, allow_inf_nan=False), BeforeValidator(_number)]
    running: Annotated[bool, Field(strict=True)]


class LiveDot(Output):
    dot_id: str
    lat: float
    lon: float
    audience: Audience
    virtual: bool
    puppet_device_id: Uuid = None


class LivePositions(Output):
    as_of: Timestamp
    dots: list[LiveDot]


class ZoneChange(Output):
    zone_id: Slug
    entered: Count
    left: Count


class PuppetMove(Output):
    device_id: Uuid
    label: str = None
    from_zone_id: Slug = None
    to_zone_id: Slug = None


class ZoneActivity(Output):
    as_of: Timestamp
    zones: list[ZoneChange]
    puppets: list[PuppetMove]


class AggregatesUpdated(Output):
    as_of: Timestamp
    topics: list[Literal["dwell", "arrivals", "visitor_split", "forecast", "data_quality"]]


# --- Simulare ---


class VirtualDevice(Input):
    device_id: Uuid
    label: Annotated[PlainText, Field(max_length=64)] = None
    puppet: Annotated[bool, Field(strict=True)] = None
    has_ticket: Annotated[bool, Field(strict=True)]
    favorite_artist_ids: FavoriteArtists


class VirtualDeviceBatch(Input):
    event_id: Slug
    devices: Annotated[list[VirtualDevice], Field(min_length=1, max_length=5000)]


class ProvisionResult(Output):
    devices: Counted


class Puppet(Output):
    device_id: Uuid
    label: str = None
    target: Coordinates = None
    sequence: Counted
    notify_sequence: Counted


class PuppetList(Output):
    puppets: list[Puppet]


# --- Prognoză (la sfârșitul fișierului, ca să nu se calce cu schimbările de la agregate) ---


class CurvePoint(Output):
    starts_at: Timestamp
    ends_at: Timestamp
    predicted: Estimate
    corrected: Estimate
    actual: Estimate = None


class Arrivals(Output):
    event_id: Slug
    evening: date
    as_of: Timestamp
    simulated: bool
    interval_minutes: int
    next_15m: Estimate
    next_30m: Estimate
    next_60m: Estimate
    intervals: list[CurvePoint]


class ApproachRing(Output):
    distance_m: Annotated[int, Field(ge=1)]
    on_the_way: Estimate
    arriving_15m: Estimate


class ApproachGate(Output):
    gate_id: Slug
    name: str = None
    on_the_way: Estimate


class PuppetApproach(Output):
    device_id: Uuid
    label: str
    distance_m: Annotated[int, Field(ge=1)]
    eta_seconds: Counted = None


class ApproachRings(Output):
    event_id: Slug
    evening: date
    as_of: Timestamp
    simulated: bool
    rings: list[ApproachRing]
    gates: list[ApproachGate] = None
    puppets: list[PuppetApproach]


class PeakInterval(Output):
    starts_at: Timestamp
    ends_at: Timestamp
    people: Estimate


class ForecastPeaks(Output):
    predicted: PeakInterval
    corrected: PeakInterval
    actual: PeakInterval = None


class ArtistCard(Output):
    performance_id: Slug
    artist: Artist
    stage_zone_id: Slug
    starts_at: Timestamp
    ends_at: Timestamp
    status: Literal["upcoming", "live", "ended"]
    chosen: Estimate
    inside: Estimate
    on_time: Estimate
    late: Estimate
    not_departed: Estimate
    expected_at_start: Estimate
    actual_at_start: Estimate = None


class Forecast(Output):
    event_id: Slug
    evening: date
    as_of: Timestamp
    simulated: bool
    interval_minutes: int
    curve: list[CurvePoint]
    peak: ForecastPeaks
    artists: list[ArtistCard]


# --- Operațiuni și agent (C1) ---
# Ce trimite simulatorul (tabloul, rezultatele comenzilor) și ce trimite panoul (modul
# agentului, regulile, chatul) are `additionalProperties: false`: modelele moștenesc `Input`.
# Valorile lor sunt stricte: un text în loc de număr sau de valoare logică este refuzat.
# Un întreg se citește ca `Natural`: contractul este JSON Schema 2020-12, unde `115.0` este
# un `integer` valid, deci `3.0` trece și se păstrează ca `3`, iar `2.5`, `"3"` și `true` nu.
# Fără plafonul lui `Natural`: tabloul și comenzile stau în JSONB, nu în coloane întregi.
# Răspunsurile moștenesc `Output`.

Flag = Annotated[bool, Field(strict=True)]
Quantity = Annotated[int, Field(ge=0), BeforeValidator(_number)]
Share = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
Ratio = Annotated[float, Field(ge=0, le=1)]
UniqueSlugs = Annotated[
    list[Slug], Field(json_schema_extra={"uniqueItems": True}), AfterValidator(_unique)
]

PathId = Annotated[
    str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*--[a-z0-9]+(-[a-z0-9]+)*$", max_length=130)
]
PlaceId = Annotated[str, Field(pattern=r"^[a-z0-9]+(-{1,2}[a-z0-9]+)*$", max_length=130)]
PlaceKind = Literal["gate", "zone", "path", "poi", "incident"]
StaffRole = Literal["gate", "security", "medical"]
IncidentKind = Literal[
    "medical", "security", "gate_surge", "crowd", "staff_shortage", "gate_failure"
]
IncidentState = Literal["open", "responding", "working", "resolved", "failed"]
UniquePathIds = Annotated[
    list[PathId], Field(json_schema_extra={"uniqueItems": True}), AfterValidator(_unique)
]


class PlaceRef(Input):
    kind: PlaceKind
    id: PlaceId


class Place(Input):
    """Un loc cu nume din harta demo sau un incident; fără coordonate, deci fără poziția unui om."""

    kind: PlaceKind
    id: PlaceId
    name: Annotated[PlainText, Field(max_length=80)] = None


class DispatcherSettings(Input):
    enabled: Flag
    gate_target_wait_seconds: Annotated[int, Field(ge=1), BeforeValidator(_number)]
    gate_lane_rate_per_minute: Annotated[
        float, Field(strict=True, gt=0, allow_inf_nan=False)
    ]
    gate_min_staff: Quantity
    gate_max_staff: Quantity


class GateOperations(Input):
    gate_id: Slug
    name: Annotated[PlainText, Field(max_length=80)] = None
    open: Flag
    lanes: Annotated[int, Field(ge=0, le=100), BeforeValidator(_number)]
    base_lanes: Annotated[int, Field(ge=1, le=40), BeforeValidator(_number)]
    staff: Quantity
    queue: Quantity
    wait_seconds: Quantity
    entries_5m: Quantity


class PostStaffByRole(Input):
    role: StaffRole
    present: Quantity
    en_route: Quantity


class PostStaffing(Input):
    place: Place
    label: Annotated[PlainText, Field(max_length=120)] = None
    required: Quantity
    present: Quantity
    en_route: Quantity
    pinned: Quantity
    shortfall: Quantity
    severity: Share
    since: Timestamp = None
    detail: Annotated[PlainText, Field(max_length=200)] = None
    staff: list[PostStaffByRole]


class Incident(Input):
    id: Annotated[str, Field(pattern=r"^incident-[0-9]{1,9}$")]
    kind: IncidentKind
    label: Annotated[PlainText, Field(max_length=120)]
    place: Place = None
    state: IncidentState
    opened_at: Timestamp
    deadline_at: Timestamp = None
    resolved_at: Timestamp = None
    required: Quantity
    present: Quantity
    responding: Quantity
    progress: Share = None
    text: Annotated[PlainText, Field(max_length=200)] = None


class StaffPool(Input):
    role: StaffRole
    total: Quantity
    free: Quantity
    pinned: Quantity


class StandOperations(Input):
    poi_id: Slug
    open: Flag
    servers: Annotated[int, Field(ge=1, le=40), BeforeValidator(_number)]


class ScoreNow(Input):
    coverage: Share
    needs_open: Quantity
    staff_shortfall: Quantity
    incidents_open: Quantity


class ScoreTotals(Input):
    coverage_mean: Share
    uncovered_staff_minutes: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
    max_gate_wait_seconds: Quantity
    gate_queue_person_minutes: Annotated[
        float, Field(strict=True, ge=0, allow_inf_nan=False)
    ] = None
    incidents_resolved: Quantity
    incidents_failed: Quantity
    mean_response_seconds: Quantity = None
    stand_served: Quantity = None
    stand_abandoned: Quantity = None
    entered: Quantity = None
    moves: Quantity


class ScoreBaselines(Input):
    no_dispatcher: ScoreTotals
    dispatcher_only: ScoreTotals


class OperationsScore(Input):
    """Scorul simulatorului, din adevărul simulării: se arată ca atare și nu ajunge la agent."""

    now: ScoreNow
    live: ScoreTotals
    baselines: ScoreBaselines = None


class OperationsUpdate(Input):
    """Tabloul operațional complet trimis de simulator; îl înlocuiește pe cel dinainte."""

    event_id: Slug
    run_id: Annotated[PlainText, Field(min_length=1, max_length=64)]
    as_of: Timestamp
    dispatcher: DispatcherSettings
    gates: list[GateOperations]
    posts: list[PostStaffing]
    incidents: list[Incident]
    staff_pool: list[StaffPool]
    stands: list[StandOperations] = None
    closed_zone_ids: UniqueSlugs = None
    closed_path_ids: UniquePathIds = None
    score: OperationsScore


class Operations(Output):
    event_id: Slug
    run_id: str = None
    as_of: Timestamp = None
    received_at: Timestamp = None
    age_seconds: Counted = None
    status: SensorStatus
    simulated: bool
    dispatcher: DispatcherSettings = None
    gates: list[GateOperations]
    posts: list[PostStaffing]
    incidents: list[Incident]
    staff_pool: list[StaffPool]
    stands: list[StandOperations] = None
    closed_zone_ids: list[Slug] = None
    closed_path_ids: list[PathId] = None
    score: OperationsScore = None


class OperationsUpdated(Output):
    as_of: Timestamp
    topics: list[Literal["operations", "gate_staffing", "situation", "decisions"]]


# --- Comenzi pentru simulator (C1) ---


class MoveStaffAction(Input):
    # `from` este cuvânt rezervat în Python: câmpul se numește `from_`, dar pe rețea rămâne `from`.
    model_config = ConfigDict(serialize_by_alias=True)

    kind: Literal["move_staff"]
    role: StaffRole
    count: Annotated[int, Field(ge=1, le=20), BeforeValidator(_number)]
    from_: Annotated[PlaceRef, Field(alias="from")] = None
    to: PlaceRef

    @classmethod
    def of(cls, **values: Any) -> Self:
        """Construiește mutarea din cod, cu numele din Python: `of(..., from_=loc)`.

        Pe rețea rămâne doar `from`. `validate_by_name` ar face și `from_` primit de oricine
        validează fără `by_name=False`, inclusiv corpurile din FastAPI, deci nu se folosește.
        """
        if "from_" in values:
            if "from" in values:
                raise TypeError("`from` și `from_` sunt același câmp; dă-l o singură dată")
            values["from"] = values.pop("from_")
        return super().of(**values)


class ReleaseStaffAction(Input):
    kind: Literal["release_staff"]
    command_id: Uuid


class SetGateLanesAction(Input):
    kind: Literal["set_gate_lanes"]
    gate_id: Slug
    lanes: Annotated[int, Field(ge=1, le=40), BeforeValidator(_number)]


class SetGateOpenAction(Input):
    kind: Literal["set_gate_open"]
    gate_id: Slug
    open: Flag


class SetStandServersAction(Input):
    kind: Literal["set_stand_servers"]
    poi_id: Slug
    servers: Annotated[int, Field(ge=1, le=40), BeforeValidator(_number)]


class SetStandOpenAction(Input):
    kind: Literal["set_stand_open"]
    poi_id: Slug
    open: Flag


class SetZoneClosedAction(Input):
    kind: Literal["set_zone_closed"]
    zone_id: Slug
    closed: Flag


class SetPathClosedAction(Input):
    kind: Literal["set_path_closed"]
    path_id: PathId
    closed: Flag


class NotifyVisitorsAction(Input):
    kind: Literal["notify_visitors"]
    target: PlaceRef
    suggest: PlaceRef = None
    message: Annotated[PlainText, Field(min_length=1, max_length=180)]


class SetDispatcherAction(Input):
    kind: Literal["set_dispatcher"]
    enabled: Flag


# Ordinea este cea din `oneOf` în contract.
Action = Annotated[
    MoveStaffAction
    | ReleaseStaffAction
    | SetGateLanesAction
    | SetGateOpenAction
    | SetStandServersAction
    | SetStandOpenAction
    | SetZoneClosedAction
    | SetPathClosedAction
    | NotifyVisitorsAction
    | SetDispatcherAction,
    Field(discriminator="kind"),
]

CommandIssuer = Literal["agent", "human"]
CommandStatus = Literal["pending", "applied", "refused", "expired"]


class Refusal(Input):
    code: Annotated[str, Field(pattern=r"^[a-z0-9]+(_[a-z0-9]+)*$", max_length=64)]
    message: Annotated[PlainText, Field(max_length=300)]


class NotifiedCount(Input):
    """Ca `Count`, dar trimis de simulator: între 1 și 9 telefoane, `hidden` și fără `value`."""

    hidden: Flag
    value: Quantity = None


class CommandEffect(Input):
    staff_moved: Quantity = None
    previous_lanes: Annotated[int, Field(ge=1, le=40), BeforeValidator(_number)] = None
    previous_servers: Annotated[int, Field(ge=1, le=40), BeforeValidator(_number)] = None
    previous_open: Flag = None
    previous_closed: Flag = None
    previous_enabled: Flag = None
    notified: NotifiedCount = None


class AppliedResult(Input):
    status: Literal["applied"]
    applied_at: Timestamp
    effect: CommandEffect = None


class RefusedResult(Input):
    status: Literal["refused"]
    applied_at: Timestamp
    reason: Refusal


CommandResult = Annotated[AppliedResult | RefusedResult, Field(discriminator="status")]


class SimulationCommand(Input):
    id: Uuid
    sequence: Annotated[int, Field(ge=1)]
    event_id: Slug
    run_id: Annotated[str, Field(min_length=1, max_length=64)] = None
    issuer: CommandIssuer
    decision_id: Uuid = None
    action: Action
    status: CommandStatus
    created_at: Timestamp
    result: CommandResult = None


class SimulationCommandList(Output):
    commands: Annotated[list[SimulationCommand], Field(max_length=100)]


# --- Necesar pe porți și probleme (C1) ---


class GateStaffingRow(Output):
    gate_id: Slug
    name: str = None
    zone_id: Slug
    open: bool = None
    arriving_15m: Estimate = None
    arrival_share: Ratio = None
    entries_5m: Counted = None
    queue: Counted = None
    wait_seconds: Counted = None
    lanes: Counted = None
    base_lanes: Counted = None
    lanes_needed: Counted = None
    staff_needed: Counted = None
    staff_present: Counted = None
    staff_en_route: Counted = None
    gap: int = None
    inputs: Annotated[
        list[Literal["arrivals", "approach_zones", "entry_share", "queue", "entries", "operations"]],
        Field(json_schema_extra={"uniqueItems": True}),
        AfterValidator(_unique),
    ]


class GateStaffing(Output):
    event_id: Slug
    as_of: Timestamp
    simulated: bool
    horizon_seconds: int
    arrivals_source: Literal["approach_zones", "entry_share"]
    operations_status: SensorStatus
    operations_as_of: Timestamp = None
    target_wait_seconds: int
    lane_rate_per_minute: float
    min_staff: int
    max_staff: int
    gates: list[GateStaffingRow]


ProblemKind = Literal[
    "zone_near_capacity",
    "zone_over_capacity",
    "stand_queue",
    "gate_understaffed",
    "incident_understaffed",
    "incident_deadline",
    "forecast_peak",
    "stale_data",
]
EvidenceSource = Literal[
    "occupancy",
    "arrivals",
    "approach",
    "forecast",
    "queues",
    "sensors",
    "operations",
    "gate_staffing",
    "lineup",
    "data_quality",
]
MetricKey = Annotated[str, Field(pattern=r"^[a-z0-9_]+(\.[a-z0-9_]+)*$", max_length=64)]
MetricUnit = Literal["people", "staff", "lanes", "seconds", "ratio", "count"]


class Evidence(Output):
    """O cifră din spatele unei probleme sau decizii: exact unul dintre `value` și `estimate`."""

    metric: MetricKey
    label: str
    unit: MetricUnit = None
    place: Place = None
    value: float = None
    estimate: Estimate = None
    source: EvidenceSource
    as_of: Timestamp


class Problem(Output):
    id: Annotated[str, Field(max_length=200)]
    kind: ProblemKind
    place: Place = None
    severity: Ratio
    first_seen_at: Timestamp
    summary: str
    evidence: list[Evidence]


class Situation(Output):
    event_id: Slug
    as_of: Timestamp
    simulated: bool
    problems: list[Problem]


# --- Agent (C1) ---

AgentMode = Literal["off", "supervised", "autonomous"]
ActionAutonomy = Literal["automatic", "needs_acceptance"]
ActionStatus = Literal[
    "proposed", "executing", "applied", "undoing", "undone", "refused", "failed", "rejected", "expired"
]
DecisionStatus = Literal[
    "proposed",
    "executing",
    "undoing",
    "applied",
    "undone",
    "refused",
    "failed",
    "rejected",
    "expired",
    "noted",
]
DecisionKind = Literal["action", "no_action", "question"]


class AgentModeUpdate(Input):
    mode: AgentMode


class AgentState(Output):
    event_id: Slug
    mode: AgentMode
    status: Literal["off", "running", "paused"]
    available: bool
    paused_reason: Refusal = None
    model: str = None
    last_decision_at: Timestamp = None
    updated_at: Timestamp


class RefusalBy(Output):
    by: Literal["guardrail", "simulator"]
    code: Annotated[str, Field(pattern=r"^[a-z0-9]+(_[a-z0-9]+)*$", max_length=64)]
    message: Annotated[str, Field(max_length=300)]


class DecisionTrigger(Output):
    kind: Literal["problem", "incident", "heartbeat"]
    problem_id: Annotated[str, Field(max_length=200)] = None
    problem_kind: ProblemKind = None
    incident_id: Slug = None
    place: Place = None


class DecisionAction(Output):
    id: Uuid
    action: Action
    summary: Annotated[str, Field(max_length=200)]
    autonomy: ActionAutonomy
    status: ActionStatus
    refusal: RefusalBy = None
    command_id: Uuid = None
    expires_at: Timestamp = None
    accepted_at: Timestamp = None
    applied_at: Timestamp = None
    effect: CommandEffect = None
    undoable: bool
    undo_until: Timestamp = None
    undo_command_id: Uuid = None
    undone_at: Timestamp = None
    undo_refusal: Refusal = None


class OutcomeFigure(Output):
    metric: MetricKey
    label: str
    unit: MetricUnit = None
    place: Place = None
    source: EvidenceSource
    before: float = None
    after: float = None
    before_estimate: Estimate = None
    after_estimate: Estimate = None
    better: Literal["lower", "higher"] = None


class DecisionOutcome(Output):
    measured_at: Timestamp
    figures: list[OutcomeFigure]


class Decision(Output):
    id: Uuid
    event_id: Slug
    run_id: str = None
    revision: Annotated[int, Field(ge=1)]
    kind: DecisionKind
    status: DecisionStatus
    mode: AgentMode = None
    trigger: DecisionTrigger
    summary: Annotated[str, Field(max_length=200)]
    reasoning: Annotated[str, Field(max_length=1000)]
    question: Annotated[str, Field(max_length=300)] = None
    evidence: list[Evidence]
    actions: list[DecisionAction]
    outcome: DecisionOutcome = None
    model: str = None
    decided_at: Timestamp
    created_at: Timestamp
    updated_at: Timestamp
    simulated: bool


class DecisionList(Output):
    event_id: Slug
    as_of: Timestamp
    simulated: bool
    revision: Counted
    decisions: list[Decision]


PolicySource = Literal["human", "chat"]


class Policy(Output):
    id: Uuid
    text: Annotated[str, Field(min_length=1, max_length=280)]
    source: PolicySource
    created_at: Timestamp


class PolicyCreate(Input):
    text: Annotated[PlainText, Field(min_length=1, max_length=280)]
    source: PolicySource = None


class PolicyList(Output):
    event_id: Slug
    policies: Annotated[list[Policy], Field(max_length=20)]


class ChatMessage(Input):
    role: Literal["user", "assistant"]
    text: Annotated[PlainText, Field(min_length=1, max_length=4000)]


class ChatRequest(Input):
    messages: Annotated[list[ChatMessage], Field(min_length=1, max_length=40)]


class ChatDelta(Output):
    text: str


class ChatPolicyProposal(Output):
    text: Annotated[str, Field(min_length=1, max_length=280)]


class ChatDone(Output):
    decision_ids: list[Uuid]


class ChatError(Output):
    code: str
    message: str
