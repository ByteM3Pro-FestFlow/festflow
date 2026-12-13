"""Demo map model.

Everything here is in metres, in a local frame: origin at the south-west corner,
x towards east and y towards north (when the anchor bearing is 0).
"""

from __future__ import annotations

import math
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

Point = tuple[float, float]
Ring = tuple[Point, ...]

ZONE_TYPES = ("stage", "bar", "stand", "attraction")
PATH_TYPES = ("promenade", "alley")
NODE_KINDS = ("gate", "junction", "entry")
# What a point of interest is, for a visitor. A closed set: clients switch on it.
POI_CATEGORIES = (
    "toilet",  # toilet block
    "food",  # food stand
    "drink",  # bar, coffee stand
    "shop",  # merchant stand or store
    "activation",  # sponsor or partner activation
    "attraction",  # small venue, ride, sports ground, music spot
    "service",  # top-up, ATM, lockers, tickets, help desk, deposit return, police, VIP
    "medical",  # hospital, first aid
)

_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class MapError(ValueError):
    """The map source is malformed (missing key, wrong type, unknown reference)."""


@dataclass(frozen=True)
class Anchor:
    """Ties the local point `local_m` to a point on the globe.

    `bearing_deg` is the compass direction of the local +y axis (0 = north, 90 = east).
    """

    lat: float
    lon: float
    bearing_deg: float = 0.0
    local_m: Point = (0.0, 0.0)


@dataclass(frozen=True)
class Rules:
    min_zone_width_m: float = 40.0
    min_zone_gap_m: float = 8.0
    min_perimeter_margin_m: float = 10.0
    # Two points of interest closer than this are the same spot.
    min_poi_spacing_m: float = 2.0
    # A toilet or a stand must be this close to a path or to a zone, or nobody gets to it.
    max_poi_walk_m: float = 40.0
    # A point of interest keeps this distance from a zone edge, so that every client
    # agrees on the zone it belongs to.
    min_poi_edge_clearance_m: float = 1.0
    # An approach zone is matched on the phone with coarser fixes than a zone inside.
    min_approach_width_m: float = 100.0
    # Approach zones stay inside the last distance ring around their gate.
    max_approach_distance_m: float = 1000.0


@dataclass(frozen=True)
class Zone:
    id: str
    name: str
    type: str
    requires_ticket: bool
    capacity: int
    polygon: Ring
    stage_name: str | None = None


@dataclass(frozen=True)
class Gate:
    """An entrance: a point with a radius.

    `zone_id` is what you enter through it: a zone, or the perimeter for an
    entrance to the whole site. The gate sits on the edge of that area.
    """

    id: str
    name: str
    position: Point
    radius_m: float
    zone_id: str
    # The staff entrance: visitors never use it, so it is not part of the path graph.
    staff_only: bool = False


@dataclass(frozen=True)
class Sensor:
    id: str
    name: str
    gate_id: str
    virtual: bool
    position: Point


@dataclass(frozen=True)
class Node:
    """A node of the path graph. Gates are nodes too, with the gate's id."""

    id: str
    kind: str
    position: Point
    zone_id: str | None = None


@dataclass(frozen=True)
class PathEdge:
    from_id: str
    to_id: str
    type: str
    width_m: float

    @property
    def id(self) -> str:
        return f"{self.from_id}--{self.to_id}"


@dataclass(frozen=True)
class Poi:
    """A point of interest: something too small for a geofence (a stand, a toilet block).

    GPS cannot tell whether a phone is at a stand a few metres wide, so a point of
    interest is not a zone: it is a place to show on the map, to search, to route to,
    and to relate to the zone that contains it. `zone_id` is that zone, or the
    perimeter id when the point lies on the promenade.
    """

    id: str
    name: str
    category: str
    position: Point
    zone_id: str
    brand: str | None = None
    legend: str | None = None
    legend_section: str | None = None
    footprint_m: tuple[float, float] | None = None


@dataclass(frozen=True)
class ApproachZone:
    """A polygon outside the venue, on a road people take to one public entrance."""

    id: str
    name: str
    gate_id: str
    polygon: Ring


@dataclass(frozen=True)
class DemoMap:
    id: str
    name: str
    version: int
    width_m: float
    height_m: float
    anchor: Anchor
    perimeter_id: str
    perimeter_name: str
    perimeter: Ring
    zones: tuple[Zone, ...]
    gates: tuple[Gate, ...]
    sensors: tuple[Sensor, ...]
    nodes: tuple[Node, ...]
    paths: tuple[PathEdge, ...]
    rules: Rules = field(default_factory=Rules)
    pois: tuple[Poi, ...] = ()
    approach_zones: tuple[ApproachZone, ...] = ()

    def zone(self, zone_id: str) -> Zone:
        return _by_id(self.zones, zone_id, "zone")

    def poi(self, poi_id: str) -> Poi:
        return _by_id(self.pois, poi_id, "poi")

    def gate(self, gate_id: str) -> Gate:
        return _by_id(self.gates, gate_id, "gate")

    def node(self, node_id: str) -> Node:
        return _by_id(self.nodes, node_id, "node")

    def edge_length(self, edge: PathEdge) -> float:
        return math.dist(self.node(edge.from_id).position, self.node(edge.to_id).position)

    def in_perimeter(self, point: Point) -> bool:
        return point_in_ring(point, self.perimeter)

    def zone_at(self, point: Point) -> Zone | None:
        """The zone a point falls in, or None. Zones do not overlap."""
        for zone in self.zones:
            if point_in_ring(point, zone.polygon):
                return zone
        return None

    def area_id_at(self, point: Point) -> str:
        """The id of the zone a point falls in, or the perimeter id on the promenade."""
        zone = self.zone_at(point)
        return zone.id if zone else self.perimeter_id


def _by_id(items, item_id: str, what: str):
    for item in items:
        if item.id == item_id:
            return item
    raise KeyError(f"unknown {what}: {item_id!r}")


def is_slug(value: str) -> bool:
    return bool(_SLUG.match(value))


def signed_area(ring: Ring) -> float:
    """Positive for a counter-clockwise ring."""
    total = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        total += x1 * y2 - x2 * y1
    return total / 2.0


def centroid(ring: Ring) -> Point:
    area = signed_area(ring)
    cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        cross = x1 * y2 - x2 * y1
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    return (cx / (6.0 * area), cy / (6.0 * area))


def bounds(ring: Ring) -> tuple[float, float, float, float]:
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return (min(xs), min(ys), max(xs), max(ys))


def point_in_ring(point: Point, ring: Ring) -> bool:
    """Ray casting. Points exactly on the boundary may fall on either side."""
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def normalise_ring(points) -> Ring:
    """Open ring (no repeated closing point), counter-clockwise."""
    ring = [(float(x), float(y)) for x, y in points]
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring.pop()
    if len(ring) < 3:
        raise MapError("a polygon needs at least 3 points")
    result = tuple(ring)
    if signed_area(result) < 0:
        result = tuple(reversed(result))
    return result


def _access(value: object, where: str) -> str:
    if value not in ("public", "staff"):
        raise MapError(f'{where}: access must be "public" or "staff", not {value!r}')
    return str(value)


def _bool(value, what: str) -> bool:
    if not isinstance(value, bool):
        raise MapError(f"{what} must be true or false, not {value!r}")
    return value


def _text(value, what: str) -> str:
    if not isinstance(value, str):
        raise MapError(f"{what} must be a string, not {value!r}")
    return value


def _point(value) -> Point:
    x, y = value
    return (float(x), float(y))


def _optional_text(value, what: str) -> str | None:
    return None if value is None else _text(value, what)


def _pois(raw: list, zones: tuple[Zone, ...], perimeter_id: str) -> tuple[Poi, ...]:
    """Points of interest. `zone_id` is not written in the source: it follows from the position."""
    pois = []
    for p in raw:
        poi_id = _text(p["id"], "poi id")
        position = _point(p["position"])
        inside = next((z.id for z in zones if point_in_ring(position, z.polygon)), perimeter_id)
        footprint = p.get("footprint_m")
        pois.append(
            Poi(
                id=poi_id,
                name=_text(p["name"], f"poi {poi_id}: name"),
                category=_text(p["category"], f"poi {poi_id}: category"),
                position=position,
                zone_id=inside,
                brand=_optional_text(p.get("brand"), f"poi {poi_id}: brand"),
                legend=_optional_text(p.get("legend"), f"poi {poi_id}: legend"),
                legend_section=_optional_text(
                    p.get("legend_section"), f"poi {poi_id}: legend_section"
                ),
                footprint_m=None if footprint is None else _point(footprint),
            )
        )
    return tuple(pois)


def load_source(path: Path | str) -> DemoMap:
    """Read the map source (TOML, metres). Structural errors raise MapError;
    geometric rules are checked separately by `validate`."""
    try:
        with open(path, "rb") as handle:
            raw = tomllib.load(handle)
        return _from_source(raw)
    except (OSError, KeyError, TypeError, ValueError) as error:
        if isinstance(error, MapError):
            raise
        raise MapError(f"{path}: {type(error).__name__}: {error}") from error


def _from_source(raw: dict) -> DemoMap:
    meta = raw["map"]
    anchor = raw["anchor"]
    perimeter = raw["perimeter"]
    graph = raw["graph"]

    zones = tuple(
        Zone(
            id=_text(z["id"], "zone id"),
            name=z["name"],
            type=z["type"],
            requires_ticket=_bool(z["requires_ticket"], f"zone {z['id']}: requires_ticket"),
            capacity=int(z["capacity"]),
            polygon=normalise_ring(z["polygon"]),
            stage_name=z.get("stage_name"),
        )
        for z in raw["zones"]
    )
    gates = tuple(
        Gate(
            id=_text(g["id"], "gate id"),
            name=g["name"],
            position=_point(g["position"]),
            radius_m=float(g["radius_m"]),
            zone_id=g["zone"],
            staff_only=_access(g.get("access", "public"), f"gate {g['id']}") == "staff",
        )
        for g in raw["gates"]
    )
    gate_positions = {g.id: g.position for g in gates}
    sensors = []
    for s in raw["sensors"]:
        if "position" in s:
            position = _point(s["position"])
        elif s["gate"] in gate_positions:
            position = gate_positions[s["gate"]]
        else:
            raise MapError(f"sensor {s['id']!r}: unknown gate {s['gate']!r}")
        sensors.append(
            Sensor(
                id=_text(s["id"], "sensor id"),
                name=s["name"],
                gate_id=s["gate"],
                virtual=_bool(s["virtual"], f"sensor {s['id']}: virtual"),
                position=position,
            )
        )
    nodes = [
        Node(id=g.id, kind="gate", position=g.position, zone_id=g.zone_id)
        for g in gates
        if not g.staff_only
    ]
    nodes += [
        Node(
            id=_text(n["id"], "node id"),
            kind=n["kind"],
            position=_point(n["position"]),
            zone_id=n.get("zone"),
        )
        for n in graph["nodes"]
    ]
    paths = tuple(
        PathEdge(
            from_id=_text(p["from"], "path from"),
            to_id=_text(p["to"], "path to"),
            type=p["type"],
            width_m=float(p["width_m"]),
        )
        for p in graph["paths"]
    )
    perimeter_id = _text(perimeter["id"], "perimeter id")
    return DemoMap(
        id=_text(meta["id"], "map id"),
        name=meta["name"],
        version=int(meta["version"]),
        width_m=float(meta["width_m"]),
        height_m=float(meta["height_m"]),
        anchor=Anchor(
            lat=float(anchor["lat"]),
            lon=float(anchor["lon"]),
            bearing_deg=float(anchor.get("bearing_deg", 0.0)),
            local_m=_point(anchor["local_m"]),
        ),
        perimeter_id=perimeter_id,
        perimeter_name=perimeter["name"],
        perimeter=normalise_ring(perimeter["polygon"]),
        zones=zones,
        gates=gates,
        sensors=tuple(sensors),
        nodes=tuple(nodes),
        paths=paths,
        rules=Rules(**{k: float(v) for k, v in raw.get("rules", {}).items()}),
        pois=_pois(raw.get("pois", []), zones, perimeter_id),
        approach_zones=tuple(
            ApproachZone(
                id=_text(z["id"], "approach zone id"),
                name=_text(z["name"], f"approach zone {z['id']}: name"),
                gate_id=_text(z["gate"], f"approach zone {z['id']}: gate"),
                polygon=normalise_ring(z["polygon"]),
            )
            for z in raw.get("approach_zones", [])
        ),
    )
