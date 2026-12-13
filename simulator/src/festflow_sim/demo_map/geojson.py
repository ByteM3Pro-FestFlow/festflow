"""GeoJSON export and import of the demo map.

The export is what the app, the backend, the panels and the simulator all read:
one FeatureCollection in WGS84 (lon, lat), with `properties.kind` telling the
features apart. The top-level `festflow` member carries the anchor, so a consumer
that prefers metres can go back to the local frame with `from_geojson`.
"""

from __future__ import annotations

import json
import math

from .model import (
    Anchor,
    ApproachZone,
    DemoMap,
    Gate,
    Node,
    PathEdge,
    Poi,
    Point,
    Ring,
    Sensor,
    Zone,
    bounds,
    normalise_ring,
    signed_area,
)
from .projection import to_local, to_wgs84

_DECIMALS = 7  # about 1 cm


def _position(anchor: Anchor, point: Point) -> list[float]:
    lon, lat = to_wgs84(anchor, point)
    return [round(lon, _DECIMALS), round(lat, _DECIMALS)]


def _polygon(anchor: Anchor, ring: Ring) -> dict:
    coords = [_position(anchor, p) for p in ring]
    coords.append(coords[0])
    return {"type": "Polygon", "coordinates": [coords]}


def _feature(geometry: dict, **properties) -> dict:
    return {
        "type": "Feature",
        "properties": {k: v for k, v in properties.items() if v is not None},
        "geometry": geometry,
    }


def _monitor_circle(m: DemoMap) -> dict:
    """Smallest circle around the perimeter centred on its bounding box, for circular geofences."""
    min_x, min_y, max_x, max_y = bounds(m.perimeter)
    centre = ((min_x + max_x) / 2.0, (min_y + max_y) / 2.0)
    radius = max(math.dist(centre, p) for p in m.perimeter)
    return {"center": _position(m.anchor, centre), "radius_m": math.ceil(radius)}


def to_geojson(m: DemoMap) -> dict:
    a = m.anchor
    features = [
        _feature(
            _polygon(a, m.perimeter),
            kind="perimeter",
            id=m.perimeter_id,
            name=m.perimeter_name,
            area_m2=round(signed_area(m.perimeter)),
            monitor_circle=_monitor_circle(m),
        )
    ]
    for zone in m.zones:
        features.append(
            _feature(
                _polygon(a, zone.polygon),
                kind="zone",
                id=zone.id,
                name=zone.name,
                zone_type=zone.type,
                requires_ticket=zone.requires_ticket,
                capacity=zone.capacity,
                area_m2=round(signed_area(zone.polygon)),
                stage_name=zone.stage_name,
            )
        )
    for gate in m.gates:
        features.append(
            _feature(
                {"type": "Point", "coordinates": _position(a, gate.position)},
                kind="gate",
                id=gate.id,
                name=gate.name,
                radius_m=gate.radius_m,
                zone_id=gate.zone_id,
                access="staff" if gate.staff_only else None,
            )
        )
    for sensor in m.sensors:
        features.append(
            _feature(
                {"type": "Point", "coordinates": _position(a, sensor.position)},
                kind="sensor",
                id=sensor.id,
                name=sensor.name,
                gate_id=sensor.gate_id,
                virtual=sensor.virtual,
            )
        )
    for node in m.nodes:
        features.append(
            _feature(
                {"type": "Point", "coordinates": _position(a, node.position)},
                kind="path_node",
                id=node.id,
                node_kind=node.kind,
                zone_id=node.zone_id,
            )
        )
    for path in m.paths:
        line = [m.node(path.from_id).position, m.node(path.to_id).position]
        features.append(
            _feature(
                {"type": "LineString", "coordinates": [_position(a, p) for p in line]},
                kind="path",
                id=path.id,
                path_type=path.type,
                width_m=path.width_m,
                length_m=round(m.edge_length(path), 2),
                **{"from": path.from_id, "to": path.to_id},
            )
        )
    for poi in m.pois:
        features.append(
            _feature(
                {"type": "Point", "coordinates": _position(a, poi.position)},
                kind="poi",
                id=poi.id,
                name=poi.name,
                category=poi.category,
                zone_id=poi.zone_id,
                brand=poi.brand,
                legend=poi.legend,
                legend_section=poi.legend_section,
                footprint_m=None if poi.footprint_m is None else list(poi.footprint_m),
            )
        )
    for approach in m.approach_zones:  # last, so the features before them keep their place
        features.append(
            _feature(
                _polygon(a, approach.polygon),
                kind="approach_zone",
                id=approach.id,
                name=approach.name,
                gate_id=approach.gate_id,
            )
        )

    # The box of the venue: approach zones lie outside it, on the roads to the entrances.
    lon_lat = [_position(a, p) for p in m.perimeter]
    return {
        "type": "FeatureCollection",
        "name": m.id,
        "festflow": {
            "map_id": m.id,
            "map_name": m.name,
            "version": m.version,
            "simulated": True,
            "size_m": [m.width_m, m.height_m],
            "anchor": {
                "lat": a.lat,
                "lon": a.lon,
                "bearing_deg": a.bearing_deg,
                "local_m": list(a.local_m),
            },
        },
        "bbox": [
            min(p[0] for p in lon_lat),
            min(p[1] for p in lon_lat),
            max(p[0] for p in lon_lat),
            max(p[1] for p in lon_lat),
        ],
        "features": features,
    }


def dumps(collection: dict) -> str:
    """Stable text form: one feature per line, so diffs stay readable."""

    def compact(value) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))

    lines = ["{"]
    for key, value in collection.items():
        if key == "features":
            continue
        lines.append(f"  {json.dumps(key)}: {compact(value)},")
    lines.append('  "features": [')
    features = collection["features"]
    for index, feature in enumerate(features):
        comma = "," if index < len(features) - 1 else ""
        lines.append(f"    {compact(feature)}{comma}")
    lines.append("  ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def from_geojson(collection: dict) -> DemoMap:
    """Rebuild the map in local metres from an exported FeatureCollection.

    Coordinates come back within about a centimetre of the source, because the
    export rounds degrees to 7 decimals.
    """
    meta = collection["festflow"]
    anchor = Anchor(
        lat=meta["anchor"]["lat"],
        lon=meta["anchor"]["lon"],
        bearing_deg=meta["anchor"]["bearing_deg"],
        local_m=tuple(meta["anchor"]["local_m"]),
    )

    def local(position) -> Point:
        return to_local(anchor, position[0], position[1])

    by_kind: dict[str, list[dict]] = {}
    for feature in collection["features"]:
        by_kind.setdefault(feature["properties"]["kind"], []).append(feature)

    def ring(feature) -> Ring:
        return normalise_ring([local(p) for p in feature["geometry"]["coordinates"][0]])

    (perimeter,) = by_kind["perimeter"]
    return DemoMap(
        id=meta["map_id"],
        name=meta["map_name"],
        version=meta["version"],
        width_m=meta["size_m"][0],
        height_m=meta["size_m"][1],
        anchor=anchor,
        perimeter_id=perimeter["properties"]["id"],
        perimeter_name=perimeter["properties"]["name"],
        perimeter=ring(perimeter),
        zones=tuple(
            Zone(
                id=f["properties"]["id"],
                name=f["properties"]["name"],
                type=f["properties"]["zone_type"],
                requires_ticket=f["properties"]["requires_ticket"],
                capacity=f["properties"]["capacity"],
                polygon=ring(f),
                stage_name=f["properties"].get("stage_name"),
            )
            for f in by_kind.get("zone", [])
        ),
        gates=tuple(
            Gate(
                id=f["properties"]["id"],
                name=f["properties"]["name"],
                position=local(f["geometry"]["coordinates"]),
                radius_m=f["properties"]["radius_m"],
                zone_id=f["properties"]["zone_id"],
                staff_only=f["properties"].get("access") == "staff",
            )
            for f in by_kind.get("gate", [])
        ),
        sensors=tuple(
            Sensor(
                id=f["properties"]["id"],
                name=f["properties"]["name"],
                gate_id=f["properties"]["gate_id"],
                virtual=f["properties"]["virtual"],
                position=local(f["geometry"]["coordinates"]),
            )
            for f in by_kind.get("sensor", [])
        ),
        nodes=tuple(
            Node(
                id=f["properties"]["id"],
                kind=f["properties"]["node_kind"],
                position=local(f["geometry"]["coordinates"]),
                zone_id=f["properties"].get("zone_id"),
            )
            for f in by_kind.get("path_node", [])
        ),
        paths=tuple(
            PathEdge(
                from_id=f["properties"]["from"],
                to_id=f["properties"]["to"],
                type=f["properties"]["path_type"],
                width_m=f["properties"]["width_m"],
            )
            for f in by_kind.get("path", [])
        ),
        pois=tuple(
            Poi(
                id=f["properties"]["id"],
                name=f["properties"]["name"],
                category=f["properties"]["category"],
                position=local(f["geometry"]["coordinates"]),
                zone_id=f["properties"]["zone_id"],
                brand=f["properties"].get("brand"),
                legend=f["properties"].get("legend"),
                legend_section=f["properties"].get("legend_section"),
                footprint_m=(
                    tuple(f["properties"]["footprint_m"])
                    if "footprint_m" in f["properties"]
                    else None
                ),
            )
            for f in by_kind.get("poi", [])
        ),
        approach_zones=tuple(
            ApproachZone(
                id=f["properties"]["id"],
                name=f["properties"]["name"],
                gate_id=f["properties"]["gate_id"],
                polygon=ring(f),
            )
            for f in by_kind.get("approach_zone", [])
        ),
    )
