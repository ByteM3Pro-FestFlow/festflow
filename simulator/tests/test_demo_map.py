"""The demo map: the layout taken from the official map, geometric rules, export, round trip."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import Polygon

from festflow_sim.cli import DATA_DIR, SOURCE_NAME, main
from festflow_sim.demo_map import (
    Anchor,
    dumps,
    from_geojson,
    load_source,
    to_geojson,
    to_local,
    to_svg,
    to_wgs84,
    validate,
)
from festflow_sim.demo_map.model import bounds, point_in_ring, signed_area
from festflow_sim.demo_map.validate import _min_width

SOURCE = DATA_DIR / SOURCE_NAME


@pytest.fixture(scope="module")
def demo_map():
    return load_source(SOURCE)


@pytest.fixture(scope="module")
def collection(demo_map):
    return to_geojson(demo_map)


# --- The layout: docs/09 and the official map ---------------------------------


def test_map_respects_every_rule(demo_map):
    assert validate(demo_map) == []


def test_nine_zones_three_sensors(demo_map):
    assert [z.id for z in demo_map.zones] == [
        "arena",
        "scena-centrala",
        "beraria",
        "sala-comedie",
        "loc-joaca",
        "parc-distractii",
        "muzeul-planetelor",
        "space-theatre",
        "food-corner",
    ]
    assert len(demo_map.sensors) == 3


def test_site_size(demo_map):
    assert (demo_map.width_m, demo_map.height_m) == (574, 462)
    assert bounds(demo_map.perimeter) == (0, 0, 574, 462)
    # The real site has about 205,000 m2; the official drawing is a little more generous.
    assert 200_000 < signed_area(demo_map.perimeter) < 240_000


def test_every_zone_clears_the_gps_threshold(demo_map):
    widths = {z.id: _min_width(Polygon(z.polygon)) for z in demo_map.zones}
    assert min(widths.values()) >= 40
    assert min(widths, key=widths.get) == "sala-comedie"


def test_only_the_arena_and_the_comedy_hall_need_a_ticket(demo_map):
    assert {z.id for z in demo_map.zones if z.requires_ticket} == {"arena", "sala-comedie"}


def test_zones_sit_where_the_official_map_puts_them(demo_map):
    centre = {z.id: Polygon(z.polygon).centroid for z in demo_map.zones}
    # North side, west to east: amusement park, then the central stage in the north-east corner.
    assert centre["parc-distractii"].y > 380 and centre["scena-centrala"].y > 380
    assert centre["parc-distractii"].x < centre["scena-centrala"].x
    # West side: the beer hall above the planet museum.
    assert centre["beraria"].x < 100 and centre["muzeul-planetelor"].x < 200
    assert centre["beraria"].y > centre["muzeul-planetelor"].y
    # South side: the Arena in the middle, Hype Play to its east.
    assert centre["arena"].y < 150 and centre["loc-joaca"].y < 150
    assert centre["muzeul-planetelor"].x < centre["arena"].x < centre["loc-joaca"].x
    # Centre: food corner, then the space theatre, then The Fool, going south to the Arena.
    assert (
        centre["food-corner"].y
        > centre["space-theatre"].y
        > centre["sala-comedie"].y
        > centre["arena"].y
    )


def test_two_site_entrances_and_the_arena_gate_each_with_a_sensor(demo_map):
    assert {s.gate_id for s in demo_map.sensors} == {
        "poarta-vest",
        "poarta-est",
        "poarta-arena",
    }
    assert demo_map.gate("poarta-vest").zone_id == "perimetru"
    assert demo_map.gate("poarta-est").zone_id == "perimetru"
    assert demo_map.gate("poarta-arena").zone_id == "arena"
    for sensor in demo_map.sensors:
        assert sensor.position == demo_map.gate(sensor.gate_id).position
        assert sensor.virtual is True

    perimeter = Polygon(demo_map.perimeter)
    for gate_id in ("poarta-vest", "poarta-est"):
        point = ShapelyPoint(demo_map.gate(gate_id).position)
        assert perimeter.exterior.distance(point) == pytest.approx(0, abs=1e-9)
    # North-west entrance on the west edge near the top, south-east one on the east edge.
    assert demo_map.gate("poarta-vest").position == (0, 432)
    assert demo_map.gate("poarta-est").position == (533, 58)


# --- Paths --------------------------------------------------------------------


def _shortest(demo_map, start: str, goal: str) -> float:
    """Dijkstra over the path graph, in metres."""
    neighbours: dict[str, list[tuple[str, float]]] = {n.id: [] for n in demo_map.nodes}
    for edge in demo_map.paths:
        length = demo_map.edge_length(edge)
        neighbours[edge.from_id].append((edge.to_id, length))
        neighbours[edge.to_id].append((edge.from_id, length))
    best = {start: 0.0}
    queue = [start]
    while queue:
        queue.sort(key=best.__getitem__)
        current = queue.pop(0)
        for other, length in neighbours[current]:
            if best[current] + length < best.get(other, math.inf):
                best[other] = best[current] + length
                queue.append(other)
    return best[goal]


def test_walk_across_the_site_from_gate_to_gate(demo_map):
    # North boulevard, then east boulevard; each leg added by hand from the source.
    legs = [84.12, 31.83, 52.47, 123, 131, 30.59, 68.26, 56, 109, 98, 54.42]
    assert _shortest(demo_map, "poarta-vest", "poarta-est") == pytest.approx(sum(legs), abs=0.05)


def test_walk_from_the_bar_to_the_stage(demo_map):
    # Beer hall -> west alley -> central axis -> Arena gate: 13 + 55 + 175 + 85 + 46 + 28 + 9 m.
    assert _shortest(demo_map, "in-beraria", "poarta-arena") == pytest.approx(411)


def test_every_zone_has_a_way_in(demo_map):
    entries: dict[str, int] = {}
    for node in demo_map.nodes:
        if node.zone_id:
            entries[node.zone_id] = entries.get(node.zone_id, 0) + 1
    assert entries == {
        "perimetru": 2,
        "arena": 1,
        "scena-centrala": 1,
        "beraria": 1,
        "sala-comedie": 1,
        "loc-joaca": 1,
        "parc-distractii": 1,
        "muzeul-planetelor": 2,
        "space-theatre": 1,
        "food-corner": 2,
    }
    for zone in demo_map.zones:
        assert _shortest(demo_map, "poarta-vest", _entry(demo_map, zone.id)) < 900
    assert "perimetru" not in {z.id for z in demo_map.zones}


def _entry(demo_map, zone_id: str) -> str:
    return next(n.id for n in demo_map.nodes if n.zone_id == zone_id)


# --- Which zone is a point in -------------------------------------------------


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((300, 100), "arena"),
        ((480, 390), "scena-centrala"),
        ((60, 360), "beraria"),
        ((400, 200), "sala-comedie"),
        ((420, 100), "loc-joaca"),
        ((150, 420), "parc-distractii"),
        ((150, 200), "muzeul-planetelor"),
        ((385, 250), "space-theatre"),
        ((350, 310), "food-corner"),
        ((277, 300), None),  # on the central axis: promenade
        ((150, 60), None),  # the south-west lawn
        ((60, 280), None),  # the notch in the planet museum, below the beer hall
        ((460, 320), None),  # past the slanted edge of the food corner
    ],
)
def test_zone_at(demo_map, point, expected):
    zone = demo_map.zone_at(point)
    assert (zone.id if zone else None) == expected
    assert demo_map.in_perimeter(point)


def test_points_outside_the_perimeter(demo_map):
    assert not demo_map.in_perimeter((-5, 432))
    assert not demo_map.in_perimeter((560, 100))  # east of the south-east entrance
    assert not demo_map.in_perimeter((300, 440))  # the notch in the north edge
    assert demo_map.zone_at((-5, 432)) is None


def test_zone_at_agrees_with_shapely_on_a_grid(demo_map):
    polygons = {z.id: Polygon(z.polygon) for z in demo_map.zones}
    perimeter = Polygon(demo_map.perimeter)
    for x in range(-10, 585, 7):
        for y in range(-10, 473, 7):
            point = (x + 0.37, y + 0.41)
            expected = next(
                (zid for zid, poly in polygons.items() if poly.contains(ShapelyPoint(point))), None
            )
            zone = demo_map.zone_at(point)
            assert (zone.id if zone else None) == expected, point
            assert demo_map.in_perimeter(point) == perimeter.contains(ShapelyPoint(point)), point


# --- Validation catches broken maps -------------------------------------------


def _with_zone(demo_map, zone_id, **changes):
    zones = tuple(replace(z, **changes) if z.id == zone_id else z for z in demo_map.zones)
    return replace(demo_map, zones=zones)


def _with_node(demo_map, node_id, **changes):
    nodes = tuple(replace(n, **changes) if n.id == node_id else n for n in demo_map.nodes)
    return replace(demo_map, nodes=nodes)


def _problems(demo_map) -> str:
    return "\n".join(validate(demo_map))


def test_validate_rejects_a_zone_narrower_than_the_gps_threshold(demo_map):
    narrow = ((37, 327), (70, 327), (70, 388), (37, 388))
    assert "zone beraria: narrower than 40 m" in _problems(
        _with_zone(demo_map, "beraria", polygon=narrow)
    )
    # An L of two 25 m arms: its bounding rectangle is wide, the zone itself is not.
    l_shape = ((37, 327), (89, 327), (89, 352), (62, 352), (62, 388), (37, 388))
    assert "zone beraria: narrower than 40 m" in _problems(
        _with_zone(demo_map, "beraria", polygon=l_shape)
    )


def test_validate_rejects_zones_too_close_and_overlapping(demo_map):
    close = _with_zone(
        demo_map, "space-theatre", polygon=((355, 224), (414, 224), (414, 271), (355, 271))
    )
    assert "zones sala-comedie and space-theatre are 3.0 m apart" in _problems(close)
    overlapping = _with_zone(
        demo_map, "space-theatre", polygon=((355, 215), (414, 215), (414, 271), (355, 271))
    )
    assert "zones sala-comedie and space-theatre overlap" in _problems(overlapping)


def test_validate_rejects_a_zone_outside_or_too_close_to_the_perimeter(demo_map):
    outside = _with_zone(
        demo_map, "beraria", polygon=((-10, 327), (89, 327), (89, 388), (-10, 388))
    )
    assert "zone beraria: extends outside the perimeter" in _problems(outside)
    close = _with_zone(demo_map, "beraria", polygon=((5, 327), (89, 327), (89, 388), (5, 388)))
    assert "zone beraria: 5.0 m from the perimeter" in _problems(close)


def test_validate_rejects_a_disconnected_zone_and_a_misplaced_entry(demo_map):
    without_alley = replace(
        demo_map, paths=tuple(p for p in demo_map.paths if p.to_id != "in-beraria")
    )
    problems = _problems(without_alley)
    assert "node in-beraria: not connected" in problems
    assert "zone beraria: no gate or entry node" in problems

    problems = _problems(_with_node(demo_map, "in-beraria", position=(80, 361)))
    assert "node in-beraria: an entry must lie on the edge of its zone" in problems
    assert "path j-beraria--in-beraria: runs inside zone beraria for 9.0 m" in problems


def test_validate_rejects_paths_and_junctions_inside_zones_or_outside_the_site(demo_map):
    # A shortcut from the west roundabout to the south alley cuts through the planet museum.
    shortcut = replace(demo_map.paths[0], from_id="j-rond-vest", to_id="j-sud")
    crossing = replace(demo_map, paths=demo_map.paths + (shortcut,))
    assert "path j-rond-vest--j-sud: crosses zone muzeul-planetelor for" in _problems(crossing)

    inside = _with_node(demo_map, "j-beraria", position=(60, 361))
    assert "node j-beraria: a junction must lie outside zone beraria" in _problems(inside)

    outside = _with_node(demo_map, "j-est-3", position=(545, 77))
    problems = _problems(outside)
    assert "node j-est-3: a junction must lie inside the perimeter" in problems
    assert "path j-est-2--j-est-3: leaves the perimeter" in problems


def test_validate_rejects_misplaced_gates_and_sensors(demo_map):
    fake_gate = _with_node(demo_map, "in-beraria", kind="gate")
    assert "node in-beraria: a gate node must have the id of a gate" in _problems(fake_gate)

    moved_gate_node = _with_node(demo_map, "poarta-arena", position=(305, 180))
    assert "node poarta-arena: does not match the gate with the same id" in _problems(
        moved_gate_node
    )

    def with_gate(gate_id, **changes):
        gates = tuple(replace(g, **changes) if g.id == gate_id else g for g in demo_map.gates)
        return replace(demo_map, gates=gates)

    assert "gate poarta-arena: 16.0 m away from the edge of zone arena" in _problems(
        with_gate("poarta-arena", position=(305, 150))
    )
    assert "gate poarta-vest: 10.0 m away from the perimeter" in _problems(
        with_gate("poarta-vest", position=(10, 432))
    )
    assert "gate poarta-arena: unknown zone 'stadion'" in _problems(
        with_gate("poarta-arena", zone_id="stadion")
    )

    only_arena_gate = replace(demo_map, gates=(demo_map.gate("poarta-arena"),))
    assert "map: no gate on the perimeter" in _problems(only_arena_gate)

    sensors = (replace(demo_map.sensors[0], position=(100, 432)),) + demo_map.sensors[1:]
    assert "sensor senzor-poarta-vest: 100.0 m away from gate poarta-vest" in _problems(
        replace(demo_map, sensors=sensors)
    )
    sensors = (replace(demo_map.sensors[0], gate_id="poarta-nord"),) + demo_map.sensors[1:]
    assert "unknown gate 'poarta-nord'" in _problems(replace(demo_map, sensors=sensors))


def test_validate_rejects_bad_metadata(demo_map):
    assert "perimeter: bounding box" in _problems(replace(demo_map, width_m=700.0))
    assert "anchor: latitude 143.0 out of range" in _problems(
        replace(demo_map, anchor=replace(demo_map.anchor, lat=143.0))
    )
    assert "anchor: bearing 360.0 must be in [0, 360)" in _problems(
        replace(demo_map, anchor=replace(demo_map.anchor, bearing_deg=360.0))
    )
    assert "zone id 'Berăria Mare' is not a lowercase-dash slug" in _problems(
        _with_zone(demo_map, "beraria", id="Berăria Mare")
    )
    assert "zone beraria: unknown type 'promenade'" in _problems(
        _with_zone(demo_map, "beraria", type="promenade")
    )
    assert "zone beraria: capacity must be positive" in _problems(
        _with_zone(demo_map, "beraria", capacity=0)
    )
    bow_tie = ((37, 327), (89, 388), (89, 327), (37, 388))
    assert "zone beraria: polygon is not valid" in _problems(
        _with_zone(demo_map, "beraria", polygon=bow_tie)
    )
    dangling = demo_map.paths + (replace(demo_map.paths[-1], to_id="in-nicaieri"),)
    assert "path j-loc-joaca--in-nicaieri: unknown node" in _problems(
        replace(demo_map, paths=dangling)
    )
    duplicate = replace(demo_map, zones=demo_map.zones + (demo_map.zones[0],))
    assert "zone id 'arena' is used 2 times" in _problems(duplicate)


# --- Projection ---------------------------------------------------------------


def _metres_per_degree(lat_deg: float) -> tuple[float, float]:
    """Length of one degree of longitude and of latitude on WGS84, from the standard
    series expansion: independent of the radii of curvature used by the projection."""
    phi = math.radians(lat_deg)
    per_lat = 111132.92 - 559.82 * math.cos(2 * phi) + 1.175 * math.cos(4 * phi)
    per_lon = 111412.84 * math.cos(phi) - 93.5 * math.cos(3 * phi) + 0.118 * math.cos(5 * phi)
    return per_lon, per_lat


def test_anchor_maps_to_itself(demo_map):
    lon, lat = to_wgs84(demo_map.anchor, demo_map.anchor.local_m)
    assert (lon, lat) == (demo_map.anchor.lon, demo_map.anchor.lat)


def test_distances_survive_the_projection():
    anchor = Anchor(lat=43.9643, lon=28.643, bearing_deg=0.0, local_m=(325.0, 150.0))
    per_lon, per_lat = _metres_per_degree(anchor.lat)
    west = to_wgs84(anchor, (0, 150))
    east = to_wgs84(anchor, (650, 150))
    south = to_wgs84(anchor, (325, 0))
    north = to_wgs84(anchor, (325, 300))
    # x grows towards east, y towards north, and metres stay metres to within 2 cm.
    assert (east[0] - west[0]) * per_lon == pytest.approx(650, abs=0.02)
    assert (north[1] - south[1]) * per_lat == pytest.approx(300, abs=0.02)
    assert east[1] == west[1]
    assert north[0] == south[0]


def test_bearing_turns_the_map_clockwise():
    anchor = Anchor(lat=44.0, lon=28.0, bearing_deg=90.0)
    lon, lat = to_wgs84(anchor, (0, 100))  # local +y now points east
    assert lon > 28.0
    assert lat == pytest.approx(44.0, abs=1e-9)
    lon, lat = to_wgs84(anchor, (100, 0))  # local +x now points south
    assert lat < 44.0
    assert lon == pytest.approx(28.0, abs=1e-9)


@pytest.mark.parametrize("bearing", [0.0, 20.0, 90.0, 213.0])
def test_projection_round_trip(bearing):
    anchor = Anchor(lat=43.9643, lon=28.643, bearing_deg=bearing, local_m=(325.0, 150.0))
    for point in [(0.0, 0.0), (650.0, 300.0), (12.0, 256.0), (325.0, 150.0)]:
        back = to_local(anchor, *to_wgs84(anchor, point))
        assert back == pytest.approx(point, abs=1e-6)


def test_the_map_lies_on_the_real_site_turned_twenty_degrees(demo_map):
    assert demo_map.anchor.bearing_deg == 20.0
    north_west = to_wgs84(demo_map.anchor, demo_map.gate("poarta-vest").position)
    south_east = to_wgs84(demo_map.anchor, demo_map.gate("poarta-est").position)
    per_lon, per_lat = _metres_per_degree(demo_map.anchor.lat)
    east = (south_east[0] - north_west[0]) * per_lon
    north = (south_east[1] - north_west[1]) * per_lat
    # The two entrances are 651 m apart; on the ground the line between them heads
    # south-east at 145 degrees: 125 degrees on the drawing plus the 20 degree turn.
    assert math.hypot(east, north) == pytest.approx(math.hypot(533, 374), abs=0.05)
    assert math.degrees(math.atan2(east, north)) == pytest.approx(
        math.degrees(math.atan2(533, -374)) + 20.0, abs=0.01
    )

    # Bounding box of the "Nibiru" venue in OpenStreetMap (Costinești), December 2026.
    osm_south, osm_north, osm_west, osm_east = 43.9616746, 43.9669280, 28.6386665, 28.6475507
    points = [g.position for g in demo_map.gates]
    points += [tuple(Polygon(z.polygon).centroid.coords[0]) for z in demo_map.zones]
    for point in points:
        lon, lat = to_wgs84(demo_map.anchor, point)
        assert osm_west <= lon <= osm_east, point
        assert osm_south <= lat <= osm_north, point


# --- GeoJSON ------------------------------------------------------------------


def _features(collection, kind):
    return {
        f["properties"]["id"]: f for f in collection["features"] if f["properties"]["kind"] == kind
    }


def test_geojson_structure(demo_map, collection):
    assert collection["type"] == "FeatureCollection"
    assert collection["festflow"]["simulated"] is True
    kinds = [f["properties"]["kind"] for f in collection["features"]]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        "perimeter": 1,
        "zone": 9,
        "gate": 3,
        "sensor": 3,
        "path_node": len(demo_map.nodes),
        "path": len(demo_map.paths),
    }
    ids = [(f["properties"]["kind"], f["properties"]["id"]) for f in collection["features"]]
    assert len(ids) == len(set(ids))
    for feature in collection["features"]:
        assert "id" not in feature  # gates are also path nodes: ids are unique per kind only
        assert None not in feature["properties"].values()

    min_lon, min_lat, max_lon, max_lat = collection["bbox"]
    for feature in collection["features"]:
        geometry = feature["geometry"]
        if geometry["type"] == "Polygon":
            (ring,) = geometry["coordinates"]
            assert ring[0] == ring[-1]
            # RFC 7946: exterior rings are counter-clockwise.
            assert signed_area(tuple(tuple(p) for p in ring[:-1])) > 0
            positions = ring
        elif geometry["type"] == "LineString":
            positions = geometry["coordinates"]
        else:
            positions = [geometry["coordinates"]]
        for lon, lat in positions:
            assert min_lon <= lon <= max_lon
            assert min_lat <= lat <= max_lat


def test_geojson_zone_properties(collection):
    zones = {zone_id: f["properties"] for zone_id, f in _features(collection, "zone").items()}
    assert zones["arena"] == {
        "kind": "zone",
        "id": "arena",
        "name": "Nibiru Arena",
        "zone_type": "stage",
        "requires_ticket": True,
        "capacity": 30000,
        "area_m2": 132 * 116,
    }
    assert zones["sala-comedie"]["requires_ticket"] is True
    assert zones["scena-centrala"] == {
        "kind": "zone",
        "id": "scena-centrala",
        "name": "Scena centrală",
        "zone_type": "stage",
        "requires_ticket": False,
        "capacity": 5000,
        "area_m2": 6115,
    }
    assert {p["zone_type"] for p in zones.values()} == {"stage", "bar", "stand", "attraction"}


def test_geojson_gates_sensors_and_paths(demo_map, collection):
    anchor = demo_map.anchor

    def metres(position):
        return to_local(anchor, *position)

    gates = _features(collection, "gate")
    assert {g: f["properties"]["radius_m"] for g, f in gates.items()} == {
        "poarta-vest": 20.0,
        "poarta-est": 20.0,
        "poarta-arena": 20.0,
    }
    assert gates["poarta-vest"]["properties"]["zone_id"] == "perimetru"
    assert gates["poarta-est"]["properties"]["zone_id"] == "perimetru"
    assert gates["poarta-arena"]["properties"]["zone_id"] == "arena"
    for gate_id, expected in {
        "poarta-vest": (0, 432),
        "poarta-est": (533, 58),
        "poarta-arena": (305, 166),
    }.items():
        assert metres(gates[gate_id]["geometry"]["coordinates"]) == pytest.approx(
            expected, abs=0.02
        )
    for sensor in _features(collection, "sensor").values():
        gate = gates[sensor["properties"]["gate_id"]]
        assert sensor["geometry"]["coordinates"] == gate["geometry"]["coordinates"]
        assert sensor["properties"]["virtual"] is True

    nodes = _features(collection, "path_node")
    paths = _features(collection, "path")
    for path in paths.values():
        start, end = path["geometry"]["coordinates"]
        assert start == nodes[path["properties"]["from"]]["geometry"]["coordinates"]
        assert end == nodes[path["properties"]["to"]]["geometry"]["coordinates"]
        assert path["properties"]["length_m"] == pytest.approx(
            math.dist(metres(start), metres(end)), abs=0.02
        )
    assert paths["j-arena--poarta-arena"]["properties"] == {
        "kind": "path",
        "id": "j-arena--poarta-arena",
        "path_type": "alley",
        "width_m": 12.0,
        "length_m": 9.0,
        "from": "j-arena",
        "to": "poarta-arena",
    }
    assert paths["j-nord-2--j-food-corner"]["properties"]["path_type"] == "promenade"


def test_geojson_perimeter_circle_and_bbox(demo_map, collection):
    (perimeter,) = _features(collection, "perimeter").values()
    circle = perimeter["properties"]["monitor_circle"]
    centre = to_local(demo_map.anchor, *circle["center"])
    furthest = max(math.dist(centre, p) for p in demo_map.perimeter)
    assert furthest <= circle["radius_m"] < furthest + 1.5  # covers the perimeter, tightly
    ring = perimeter["geometry"]["coordinates"][0]
    assert collection["bbox"] == [
        min(p[0] for p in ring),
        min(p[1] for p in ring),
        max(p[0] for p in ring),
        max(p[1] for p in ring),
    ]


def test_svg_draws_the_top_of_the_official_map_at_the_top(demo_map):
    svg = to_svg(demo_map)

    def y_of(label: str) -> float:
        position = svg.index(f">{label}<")
        start = svg.rindex(' y="', 0, position) + 4
        return float(svg[start : svg.index('"', start)])

    assert y_of("Parcul de distracții") < y_of("Food Corner") < y_of("Nibiru Arena")


def test_geojson_round_trip_to_metres(demo_map, collection):
    restored = from_geojson(json.loads(dumps(collection)))
    assert validate(restored) == []
    assert [z.id for z in restored.zones] == [z.id for z in demo_map.zones]
    assert restored.paths == demo_map.paths
    for original, back in zip(demo_map.zones, restored.zones, strict=True):
        assert replace(back, polygon=original.polygon) == original
        for p, q in zip(original.polygon, back.polygon, strict=True):
            assert math.dist(p, q) < 0.02
    for original, back in zip(demo_map.nodes, restored.nodes, strict=True):
        assert (back.id, back.kind, back.zone_id) == (original.id, original.kind, original.zone_id)
        assert math.dist(original.position, back.position) < 0.02
    for original, back in zip(demo_map.perimeter, restored.perimeter, strict=True):
        assert math.dist(original, back) < 0.02
    for original, back in zip(demo_map.gates, restored.gates, strict=True):
        assert replace(back, position=original.position) == original
        assert math.dist(original.position, back.position) < 0.02
    for original, back in zip(demo_map.sensors, restored.sensors, strict=True):
        assert math.dist(original.position, back.position) < 0.02
    assert [(s.id, s.gate_id, s.virtual) for s in restored.sensors] == [
        (s.id, s.gate_id, s.virtual) for s in demo_map.sensors
    ]


def test_dumps_is_valid_json_with_one_feature_per_line(collection):
    text = dumps(collection)
    assert json.loads(text) == collection
    assert sum(line.startswith('    {"type": "Feature"') for line in text.splitlines()) == len(
        collection["features"]
    )


# --- Generated files and the command line -------------------------------------


def test_committed_files_are_up_to_date(demo_map, collection):
    assert (DATA_DIR / "demo-map.geojson").read_text(encoding="utf-8") == dumps(collection)
    assert (DATA_DIR / "demo-map.svg").read_text(encoding="utf-8") == to_svg(demo_map)


SPACE_THEATRE = "polygon = [[355, 271], [414, 271], [414, 229], [355, 229]]"


def test_cli_build_and_check(tmp_path: Path, capsys):
    source = tmp_path / "demo-map.toml"
    source.write_text(SOURCE.read_text(encoding="utf-8"), encoding="utf-8")
    assert main(["map", "check", "--source", str(source)]) == 1  # nothing generated yet
    assert main(["map", "build", "--source", str(source)]) == 0
    assert main(["map", "check", "--source", str(source)]) == 0
    assert (tmp_path / "demo-map.geojson").read_text(encoding="utf-8") == (
        DATA_DIR / "demo-map.geojson"
    ).read_text(encoding="utf-8")

    # A source that breaks a rule is refused and nothing is rewritten.
    text = source.read_text(encoding="utf-8")
    assert SPACE_THEATRE in text
    source.write_text(text.replace(SPACE_THEATRE, SPACE_THEATRE.replace("229", "224")), "utf-8")
    before = (tmp_path / "demo-map.geojson").read_bytes()
    assert main(["map", "build", "--source", str(source)]) == 1
    assert "zones sala-comedie and space-theatre are 3.0 m apart" in capsys.readouterr().err
    assert (tmp_path / "demo-map.geojson").read_bytes() == before


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("requires_ticket = true", 'requires_ticket = "false"', "requires_ticket must be true or"),
        ('id = "beraria"', "id = 5", "zone id must be a string"),
        ("[graph]", "[graph", "TOMLDecodeError"),
        ("radius_m = 20.0", "", "KeyError: 'radius_m'"),
    ],
)
def test_cli_reports_a_malformed_source(tmp_path: Path, capsys, old, new, message):
    text = SOURCE.read_text(encoding="utf-8")
    assert old in text
    source = tmp_path / "demo-map.toml"
    source.write_text(text.replace(old, new, 1), encoding="utf-8")
    assert main(["map", "build", "--source", str(source)]) == 1
    assert message in capsys.readouterr().err
    assert not (tmp_path / "demo-map.geojson").exists()


def test_cli_refuses_a_missing_or_non_toml_source(tmp_path: Path, capsys):
    assert main(["map", "build", "--source", str(tmp_path / "missing.toml")]) == 1
    assert "FileNotFoundError" in capsys.readouterr().err
    other = tmp_path / "demo-map.geojson"
    other.write_text("{}", encoding="utf-8")
    assert main(["map", "build", "--source", str(other)]) == 1
    assert "must be a .toml file" in capsys.readouterr().err
    assert other.read_text(encoding="utf-8") == "{}"


def test_point_in_ring_handles_concave_shapes():
    ring = ((0, 0), (10, 0), (10, 10), (5, 4), (0, 10))
    assert point_in_ring((2, 2), ring)
    assert not point_in_ring((5, 8), ring)
