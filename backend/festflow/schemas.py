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
