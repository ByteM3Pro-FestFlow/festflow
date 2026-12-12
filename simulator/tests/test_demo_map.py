"""The demo map: decisions from docs/09, geometric rules, export and round trip."""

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


# --- Decisions from docs/09-simulator-harta-demo.md ---------------------------


def test_map_respects_every_rule(demo_map):
    assert validate(demo_map) == []


def test_nine_zones_three_sensors(demo_map):
    assert len(demo_map.zones) == 9
    assert len(demo_map.sensors) == 3


def test_complex_is_650_by_300_metres(demo_map):
    assert (demo_map.width_m, demo_map.height_m) == (650, 300)
    assert bounds(demo_map.perimeter) == (0, 0, 650, 300)


def test_promenade_is_44_metres_wide_and_spans_the_complex(demo_map):
    min_x, min_y, max_x, max_y = bounds(demo_map.zone("promenada").polygon)
    assert max_y - min_y == 44
    assert (min_x, max_x) == (0, 650)


def test_smallest_zone_is_almost_100_metres_wide(demo_map):
    widths = {z.id: _min_width(Polygon(z.polygon)) for z in demo_map.zones if z.type != "promenade"}
    assert 95 <= min(widths.values()) < 100
    # Everything, promenade included, clears the 30-40 m GPS threshold.
    assert all(_min_width(Polygon(z.polygon)) >= 40 for z in demo_map.zones)


def test_only_arena_and_comedy_hall_need_a_ticket(demo_map):
    assert {z.id for z in demo_map.zones if z.requires_ticket} == {"arena", "sala-comedie"}


def test_main_stage_is_in_the_arena(demo_map):
    assert demo_map.zone("arena").stage_name == "Scena centrală"


def test_sensors_sit_at_both_promenade_entrances_and_the_arena_gate(demo_map):
    assert {s.gate_id for s in demo_map.sensors} == {"poarta-vest", "poarta-est", "poarta-arena"}
    assert demo_map.gate("poarta-vest").zone_id == "promenada"
    assert demo_map.gate("poarta-est").zone_id == "promenada"
    assert demo_map.gate("poarta-arena").zone_id == "arena"
    for sensor in demo_map.sensors:
        assert sensor.position == demo_map.gate(sensor.gate_id).position


def test_promenade_gates_are_on_the_perimeter(demo_map):
    perimeter = Polygon(demo_map.perimeter)
    for gate_id in ("poarta-vest", "poarta-est"):
        point = ShapelyPoint(demo_map.gate(gate_id).position)
        assert perimeter.exterior.distance(point) == pytest.approx(0, abs=1e-9)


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


def test_promenade_axis_runs_gate_to_gate(demo_map):
    assert _shortest(demo_map, "poarta-vest", "poarta-est") == pytest.approx(650)
    axis = sum(demo_map.edge_length(p) for p in demo_map.paths if p.type == "promenade")
    assert axis == pytest.approx(650)


def test_every_zone_hangs_off_the_promenade_by_one_short_alley(demo_map):
    alleys = [p for p in demo_map.paths if p.type == "alley"]
    assert len(alleys) == len(demo_map.zones) - 1
    reached = set()
    for alley in alleys:
        start, end = demo_map.node(alley.from_id), demo_map.node(alley.to_id)
        assert start.kind == "junction"
        assert end.kind in ("entry", "gate")
        assert demo_map.edge_length(alley) == pytest.approx(40)  # 22 m of promenade + 18 m gap
        reached.add(end.zone_id)
    assert reached == {z.id for z in demo_map.zones if z.type != "promenade"}


def test_walk_from_the_bar_to_the_stage(demo_map):
    # terasa-baruri (x=422) -> promenade -> Arena gate (x=260): 40 + 162 + 40 m.
    assert _shortest(demo_map, "in-terasa-baruri", "poarta-arena") == pytest.approx(242)


# --- Which zone is a point in -------------------------------------------------


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((260, 240), "arena"),
        ((260, 150), "promenada"),
        ((60, 240), "sala-comedie"),
        ((422, 60), "terasa-baruri"),
        ((260, 181), None),  # the alley between the promenade and the Arena
        ((20, 280), None),  # the cut corner of the comedy hall
        ((140, 280), None),  # the cut corner of the Arena
    ],
)
def test_zone_at(demo_map, point, expected):
    zone = demo_map.zone_at(point)
    assert (zone.id if zone else None) == expected
    assert demo_map.in_perimeter(point)


def test_points_outside_the_perimeter(demo_map):
    assert not demo_map.in_perimeter((-5, 150))
    assert not demo_map.in_perimeter((5, 5))  # outside the cut south-west corner
    assert demo_map.zone_at((-5, 150)) is None


def test_zone_at_agrees_with_shapely_on_a_grid(demo_map):
    polygons = {z.id: Polygon(z.polygon) for z in demo_map.zones}
    for x in range(-10, 661, 7):
        for y in range(-10, 311, 7):
            point = (x + 0.37, y + 0.41)
            expected = next(
                (zid for zid, poly in polygons.items() if poly.contains(ShapelyPoint(point))), None
            )
            zone = demo_map.zone_at(point)
            assert (zone.id if zone else None) == expected, point


# --- Validation catches broken maps -------------------------------------------


def _with_zone(demo_map, zone_id, **changes):
    zones = tuple(replace(z, **changes) if z.id == zone_id else z for z in demo_map.zones)
    return replace(demo_map, zones=zones)


def _problems(demo_map) -> str:
    return "\n".join(validate(demo_map))


def test_validate_rejects_a_zone_narrower_than_the_gps_threshold(demo_map):
    broken = _with_zone(
        demo_map, "beraria", polygon=((408, 190), (440, 190), (440, 288), (408, 288))
    )
    assert "zone beraria: narrower than 40 m" in _problems(broken)


def test_validate_rejects_zones_too_close_and_overlapping(demo_map):
    close = _with_zone(
        demo_map, "beraria", polygon=((396, 190), (518, 190), (518, 288), (396, 288))
    )
    assert "zones arena and beraria are 8.0 m apart" in _problems(close)
    overlapping = _with_zone(
        demo_map, "beraria", polygon=((380, 190), (518, 190), (518, 288), (380, 288))
    )
    assert "zones arena and beraria overlap" in _problems(overlapping)


def test_validate_rejects_a_zone_outside_or_too_close_to_the_perimeter(demo_map):
    outside = _with_zone(
        demo_map, "beraria", polygon=((408, 190), (518, 190), (518, 310), (408, 310))
    )
    assert "zone beraria: extends outside the perimeter" in _problems(outside)
    close = _with_zone(
        demo_map, "beraria", polygon=((408, 190), (518, 190), (518, 295), (408, 295))
    )
    assert "zone beraria: 5.0 m from the perimeter" in _problems(close)


def test_validate_rejects_a_disconnected_zone_and_a_misplaced_node(demo_map):
    without_alley = replace(
        demo_map, paths=tuple(p for p in demo_map.paths if p.to_id != "in-beraria")
    )
    problems = _problems(without_alley)
    assert "node in-beraria: not connected" in problems
    assert "zone beraria: no gate or entry node" in problems

    moved = replace(
        demo_map,
        nodes=tuple(
            replace(n, position=(463, 200)) if n.id == "in-beraria" else n for n in demo_map.nodes
        ),
    )
    problems = _problems(moved)
    assert "node in-beraria: an entry must lie on the edge of its zone" in problems
    assert "path j-beraria--in-beraria: runs inside zone beraria for 10.0 m" in problems


def test_validate_rejects_a_path_through_another_zone_and_unknown_references(demo_map):
    # An alley from the comedy hall straight to the beer hall runs along the Arena's edge.
    shortcut = replace(demo_map.paths[-1], from_id="in-sala-comedie", to_id="in-beraria")
    crossing = replace(demo_map, paths=demo_map.paths + (shortcut,))
    assert "path in-sala-comedie--in-beraria: crosses zone arena for 256.0 m" in _problems(crossing)

    sensors = (replace(demo_map.sensors[0], gate_id="poarta-nord"),) + demo_map.sensors[1:]
    assert "unknown gate 'poarta-nord'" in _problems(replace(demo_map, sensors=sensors))

    duplicate = replace(demo_map, zones=demo_map.zones + (demo_map.zones[0],))
    assert "zone id 'promenada' is used 2 times" in _problems(duplicate)


# --- Projection ---------------------------------------------------------------


def _haversine_m(lon1, lat1, lon2, lat2) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((phi2 - phi1) / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371008.8 * math.asin(math.sqrt(a))


def test_anchor_maps_to_itself(demo_map):
    lon, lat = to_wgs84(demo_map.anchor, demo_map.anchor.local_m)
    assert (lon, lat) == (demo_map.anchor.lon, demo_map.anchor.lat)


def test_distances_survive_the_projection(demo_map):
    # Independent check on a sphere; it differs from the ellipsoid by under 0.3 %.
    west = to_wgs84(demo_map.anchor, (0, 150))
    east = to_wgs84(demo_map.anchor, (650, 150))
    south = to_wgs84(demo_map.anchor, (325, 0))
    north = to_wgs84(demo_map.anchor, (325, 300))
    assert _haversine_m(*west, *east) == pytest.approx(650, rel=3e-3)
    assert _haversine_m(*south, *north) == pytest.approx(300, rel=3e-3)
    assert east[0] > west[0]  # x grows towards east
    assert north[1] > south[1]  # y grows towards north


def test_bearing_turns_the_map_clockwise():
    anchor = Anchor(lat=44.0, lon=28.0, bearing_deg=90.0)
    lon, lat = to_wgs84(anchor, (0, 100))  # local +y now points east
    assert lon > 28.0
    assert lat == pytest.approx(44.0, abs=1e-9)
    lon, lat = to_wgs84(anchor, (100, 0))  # local +x now points south
    assert lat < 44.0
    assert lon == pytest.approx(28.0, abs=1e-9)


@pytest.mark.parametrize("bearing", [0.0, 37.5, 90.0, 213.0])
def test_projection_round_trip(bearing):
    anchor = Anchor(lat=43.9643, lon=28.643, bearing_deg=bearing, local_m=(325.0, 150.0))
    for point in [(0.0, 0.0), (650.0, 300.0), (12.0, 256.0), (325.0, 150.0)]:
        back = to_local(anchor, *to_wgs84(anchor, point))
        assert back == pytest.approx(point, abs=1e-6)


# --- GeoJSON ------------------------------------------------------------------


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
    ids = [(f["properties"]["kind"], f["id"]) for f in collection["features"]]
    assert len(ids) == len(set(ids))
    for feature in collection["features"]:
        assert feature["id"] == feature["properties"]["id"]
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


def test_geojson_default_anchor_sits_on_the_nibiru_site(collection):
    # Bounding box of the "Nibiru" venue in OpenStreetMap (Costinești), December 2026.
    osm_south, osm_north, osm_west, osm_east = 43.9616746, 43.9669280, 28.6386665, 28.6475507
    min_lon, min_lat, max_lon, max_lat = collection["bbox"]
    assert osm_west <= min_lon and max_lon <= osm_east
    assert osm_south <= min_lat and max_lat <= osm_north


def test_geojson_zone_properties(collection):
    zones = {
        f["id"]: f["properties"]
        for f in collection["features"]
        if f["properties"]["kind"] == "zone"
    }
    assert zones["arena"] == {
        "kind": "zone",
        "id": "arena",
        "name": "Arena",
        "zone_type": "stage",
        "requires_ticket": True,
        "capacity": 30000,
        "area_m2": 24064,
        "stage_name": "Scena centrală",
    }
    assert zones["promenada"]["area_m2"] == 650 * 44
    assert "stage_name" not in zones["beraria"]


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
    broken = source.read_text(encoding="utf-8").replace(
        "polygon = [[408, 190], [518, 190], [518, 288], [408, 288]]",
        "polygon = [[390, 190], [518, 190], [518, 288], [390, 288]]",
    )
    source.write_text(broken, encoding="utf-8")
    assert main(["map", "build", "--source", str(source)]) == 1
    assert "zones arena and beraria are 2.0 m apart" in capsys.readouterr().err


def test_point_in_ring_handles_concave_shapes():
    ring = ((0, 0), (10, 0), (10, 10), (5, 4), (0, 10))
    assert point_in_ring((2, 2), ring)
    assert not point_in_ring((5, 8), ring)
