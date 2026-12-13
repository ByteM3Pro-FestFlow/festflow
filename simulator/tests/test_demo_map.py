"""The demo map: the layout taken from the official map, geometric rules, export, round trip."""

from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import replace
from pathlib import Path

import jsonschema
import pytest
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import Polygon

from festflow_sim.cli import MAP_DIR, SOURCE_NAME, main
from festflow_sim.demo_map import (
    POI_CATEGORIES,
    POI_COLUMNS,
    Anchor,
    dumps,
    from_geojson,
    load_source,
    poi_rows,
    to_geojson,
    to_local,
    to_pois_csv,
    to_pois_json,
    to_svg,
    to_wgs84,
    validate,
)
from festflow_sim.demo_map.model import (
    NODE_KINDS,
    PATH_TYPES,
    ZONE_TYPES,
    bounds,
    is_slug,
    point_in_ring,
    signed_area,
)
from festflow_sim.demo_map.preview import _count
from festflow_sim.demo_map.validate import _min_width

SOURCE = MAP_DIR / SOURCE_NAME


@pytest.fixture(scope="module")
def demo_map():
    return load_source(SOURCE)


@pytest.fixture(scope="module")
def collection(demo_map):
    return to_geojson(demo_map)


# --- The layout: docs/09 and the official map ---------------------------------


def test_map_respects_every_rule(demo_map):
    assert validate(demo_map) == []


def test_nine_zones_four_sensors(demo_map):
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
    assert len(demo_map.sensors) == 4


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
        "poarta-personal",
    }
    assert demo_map.gate("poarta-vest").zone_id == "perimetru"
    assert demo_map.gate("poarta-est").zone_id == "perimetru"
    assert demo_map.gate("poarta-arena").zone_id == "arena"
    for sensor in demo_map.sensors:
        assert sensor.position == demo_map.gate(sensor.gate_id).position
        # The real sensor of the demo stands at the staff entrance.
        assert sensor.virtual is (sensor.gate_id != "poarta-personal")

    perimeter = Polygon(demo_map.perimeter)
    for gate_id in ("poarta-vest", "poarta-est", "poarta-personal"):
        point = ShapelyPoint(demo_map.gate(gate_id).position)
        assert perimeter.exterior.distance(point) == pytest.approx(0, abs=1e-9)
    # North-west entrance on the west edge near the top, south-east one on the east edge.
    assert demo_map.gate("poarta-vest").position == (0, 432)
    assert demo_map.gate("poarta-est").position == (533, 58)


def test_no_path_leads_to_the_staff_entrance(demo_map):
    assert [g.id for g in demo_map.gates if g.staff_only] == ["poarta-personal"]
    assert "poarta-personal" not in {n.id for n in demo_map.nodes}
    ends = {end for p in demo_map.paths for end in (p.from_id, p.to_id)}
    assert "poarta-personal" not in ends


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


# --- Approach zones: outside the venue, one road per public entrance ----------


def test_two_approach_zones_lead_to_each_site_entrance(demo_map):
    assert [(z.id, z.gate_id) for z in demo_map.approach_zones] == [
        ("apropiere-vest-alee", "poarta-vest"),
        ("apropiere-vest-gara", "poarta-vest"),
        ("apropiere-est-faleza", "poarta-est"),
        ("apropiere-est-statiune", "poarta-est"),
    ]


def test_approach_zones_are_wide_outside_the_venue_and_inside_the_last_ring(demo_map):
    perimeter = Polygon(demo_map.perimeter)
    measured = {}
    for zone in demo_map.approach_zones:
        poly = Polygon(zone.polygon)
        gate = ShapelyPoint(demo_map.gate(zone.gate_id).position)
        assert _min_width(poly) >= 100.0, zone.id
        assert poly.distance(perimeter) >= 10.0, zone.id
        assert not any(demo_map.in_perimeter(p) for p in zone.polygon), zone.id
        far = max(gate.distance(ShapelyPoint(p)) for p in zone.polygon)
        assert far <= 1000.0, zone.id
        measured[zone.id] = (round(gate.distance(poly)), round(far))
    # The figures in map/README.md.
    assert measured == {
        "apropiere-vest-alee": (30, 335),
        "apropiere-vest-gara": (360, 904),
        "apropiere-est-faleza": (70, 353),
        "apropiere-est-statiune": (378, 941),
    }


def test_a_point_is_in_at_most_one_approach_zone(demo_map):
    polygons = [Polygon(z.polygon) for z in demo_map.approach_zones]
    for i, first in enumerate(polygons):
        for second in polygons[i + 1 :]:
            assert first.distance(second) > 0


def test_geojson_carries_the_approach_zones_last_and_keeps_the_venue_box(demo_map, collection):
    features = collection["features"]
    approach = [f for f in features if f["properties"]["kind"] == "approach_zone"]
    assert features[-len(approach) :] == approach
    assert [f["properties"] for f in approach][0] == {
        "kind": "approach_zone",
        "id": "apropiere-vest-alee",
        "name": "Aleea spre Accesul Vest",
        "gate_id": "poarta-vest",
    }
    assert all(f["geometry"]["type"] == "Polygon" for f in approach)
    # Read back, the zones are where the source puts them, to the centimetre.
    back = from_geojson(collection)
    for source, copy in zip(demo_map.approach_zones, back.approach_zones, strict=True):
        assert (copy.id, copy.name, copy.gate_id) == (source.id, source.name, source.gate_id)
        for there, here in zip(copy.polygon, source.polygon, strict=True):
            assert math.dist(there, here) < 0.02
    # The box stays the venue's: every approach zone reaches outside it.
    min_lon, min_lat, max_lon, max_lat = collection["bbox"]
    for feature in approach:
        assert any(
            not (min_lon <= lon <= max_lon and min_lat <= lat <= max_lat)
            for lon, lat in feature["geometry"]["coordinates"][0]
        )


def _with_approach(demo_map, zone_id, **changes):
    zones = tuple(replace(z, **changes) if z.id == zone_id else z for z in demo_map.approach_zones)
    return replace(demo_map, approach_zones=zones)


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        (
            {"polygon": ((-330, 372), (20, 372), (20, 492), (-330, 492))},
            "apropiere-vest-alee: overlaps the perimeter",
        ),
        (
            {"polygon": ((-330, 372), (-5, 372), (-5, 492), (-330, 492))},
            "apropiere-vest-alee: is 5.0 m from it",
        ),
        (
            {"polygon": ((-330, 372), (-30, 372), (-30, 452), (-330, 452))},
            "apropiere-vest-alee: narrower than 100 m (narrowest side 80.0 m)",
        ),
        (
            {"polygon": ((-1100, 372), (-30, 372), (-30, 492), (-1100, 492))},
            "apropiere-vest-alee: reaches 1102 m from poarta-vest, maximum is 1000 m",
        ),
        (
            {"polygon": ((-500, 372), (-30, 372), (-30, 492), (-500, 492))},
            "approach zones apropiere-vest-alee and apropiere-vest-gara overlap",
        ),
        ({"gate_id": "poarta-arena"}, "gate 'poarta-arena' is not a public site entrance"),
        ({"gate_id": "poarta-personal"}, "gate 'poarta-personal' is not a public site entrance"),
        ({"gate_id": "poarta-nord"}, "gate 'poarta-nord' is not a public site entrance"),
        ({"id": "arena"}, "approach zone id 'arena' is already the id of a zone"),
        ({"id": "toaleta-vest"}, "approach zone id 'toaleta-vest' is already the id of a poi"),
        ({"id": "apropiere-vest-gara"}, "approach zone id 'apropiere-vest-gara' is used 2 times"),
        (
            {"id": "Apropiere Vest"},
            "approach zone id 'Apropiere Vest' is not a lowercase-dash slug",
        ),
    ],
)
def test_validate_rejects_a_broken_approach_zone(demo_map, changes, problem):
    assert problem in _problems(_with_approach(demo_map, "apropiere-vest-alee", **changes))


def test_validate_wants_an_approach_zone_for_every_public_entrance(demo_map):
    west_only = tuple(z for z in demo_map.approach_zones if z.gate_id == "poarta-vest")
    problems = _problems(replace(demo_map, approach_zones=west_only))
    assert "gate poarta-est: no approach zone leads to this public entrance" in problems
    assert "poarta-arena" not in problems and "poarta-personal" not in problems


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


# --- Points of interest: everything on the official map too small for a zone ---


def _with_poi(demo_map, poi_id, **changes):
    pois = tuple(replace(p, **changes) if p.id == poi_id else p for p in demo_map.pois)
    return replace(demo_map, pois=pois)


def _legend_marks(demo_map, section):
    return {p.legend for p in demo_map.pois if p.legend_section == section}


def test_points_of_interest_by_category(demo_map):
    counts = {c: sum(p.category == c for p in demo_map.pois) for c in POI_CATEGORIES}
    assert counts == {
        "toilet": 3,
        "food": 53,
        "drink": 31,
        "shop": 29,
        "activation": 23,
        "attraction": 13,
        "service": 20,
        "medical": 5,
    }
    assert len(demo_map.pois) == 177


def test_every_numbered_stand_and_partner_of_the_official_legend_is_placed(demo_map):
    assert _legend_marks(demo_map, "Food Corner") == {str(n) for n in range(1, 49)}
    assert _legend_marks(demo_map, "Cafenea / Bar") == {str(n) for n in range(49, 57)}
    assert _legend_marks(demo_map, "Fashion Street") == {str(n) for n in range(1, 28)}
    assert _legend_marks(demo_map, "Parteneri") == set("ABCDEFGHJKLMNOPQRSTUVY")
    # The letters of the legend that are not zones already (A–G and I are).
    assert _legend_marks(demo_map, "Experiențe") == set("HJKLMN")
    assert _legend_marks(demo_map, "Sport") == set("OPQ")
    assert _legend_marks(demo_map, "Music Spot") == set("RSTV")
    assert {p.legend_section for p in demo_map.pois} == {
        "Food Corner",
        "Cafenea / Bar",
        "Fashion Street",
        "Parteneri",
        "Experiențe",
        "Sport",
        "Music Spot",
        "Facilități",
    }


def test_toilets_red_bull_and_the_other_things_the_owner_asked_for(demo_map):
    toilets = [p for p in demo_map.pois if p.category == "toilet"]
    assert [(p.id, p.zone_id) for p in toilets] == [
        ("toaleta-vest", "perimetru"),
        ("toaleta-nord", "perimetru"),
        ("toaleta-arena", "arena"),
    ]
    red_bull = [p for p in demo_map.pois if p.brand == "Red Bull"]
    assert [p.id for p in red_bull] == [
        "partener-red-bull",
        "partener-red-bull-2",
        "partener-red-bull-3",
    ]
    assert {(p.name, p.category, p.legend, p.zone_id) for p in red_bull} == {
        ("Red Bull", "activation", "U", "perimetru")
    }
    # Red Bull stands where the official map puts it: next to the big wheel in the
    # activation area, in the gardens above the Arena, and on the east boulevard.
    west, gardens, east = (p.position for p in red_bull)
    assert math.dist(west, demo_map.poi("roata-panoramica").position) < 40
    arena_top = max(y for _x, y in demo_map.zone("arena").polygon)
    assert arena_top < gardens[1] < demo_map.node("j-gradini").position[1]
    assert east[0] > demo_map.node("j-est-2").position[0]

    partners = [p for p in demo_map.pois if p.legend_section == "Parteneri"]
    assert all(p.brand for p in partners)
    assert sum(p.category == "activation" for p in partners) == 23
    assert demo_map.poi("partener-magazin-lidl").category == "shop"
    assert sum(p.name == "Bar" for p in demo_map.pois) == 21


def test_poi_ids_are_slugs_unique_in_the_whole_map(demo_map):
    ids = [p.id for p in demo_map.pois]
    assert all(is_slug(i) for i in ids)
    others = (
        [z.id for z in demo_map.zones]
        + [demo_map.perimeter_id]
        + [g.id for g in demo_map.gates]
        + [s.id for s in demo_map.sensors]
        + [n.id for n in demo_map.nodes]
    )
    assert len(set(ids)) == len(ids)
    assert not set(ids) & set(others)


def test_poi_zone_id_follows_the_geometry(demo_map):
    polygons = {z.id: Polygon(z.polygon) for z in demo_map.zones}
    perimeter = Polygon(demo_map.perimeter)
    for poi in demo_map.pois:
        point = ShapelyPoint(poi.position)
        assert perimeter.contains(point), poi.id
        inside = [zone_id for zone_id, poly in polygons.items() if poly.contains(point)]
        assert [poi.zone_id] == (inside or [demo_map.perimeter_id]), poi.id
        assert poi.zone_id == demo_map.area_id_at(poi.position)
        # Never on an edge: every client must agree on the zone.
        assert min(poly.exterior.distance(point) for poly in polygons.values()) >= 1.0, poi.id
    expected = {
        "mancare-kfc": "food-corner",
        "fashion-porc": "perimetru",
        "expo-reptile": "muzeul-planetelor",
        "the-bus": "muzeul-planetelor",
        "piateta-nibiru": "space-theatre",
        "partener-glo-hilo-join-the-circle": "arena",
        "zona-vip": "arena",
        "spital": "perimetru",
        "bar-01": "beraria",
    }
    assert {poi_id: demo_map.poi(poi_id).zone_id for poi_id in expected} == expected


def test_no_two_pois_share_a_spot(demo_map):
    points = [ShapelyPoint(p.position) for p in demo_map.pois]
    closest = min(a.distance(b) for i, a in enumerate(points) for b in points[i + 1 :])
    assert closest >= demo_map.rules.min_poi_spacing_m
    assert closest == pytest.approx(4.3, abs=0.1)  # a bar and a shop on Fashion Street


def test_validate_rejects_bad_points_of_interest(demo_map):
    assert "poi bar-01: unknown category 'pub'" in _problems(
        _with_poi(demo_map, "bar-01", category="pub")
    )
    assert "poi bar-01: name is empty" in _problems(_with_poi(demo_map, "bar-01", name=" "))
    assert "poi spital: footprint must be positive" in _problems(
        _with_poi(demo_map, "spital", footprint_m=(39.0, 0.0))
    )
    assert "poi bar-01: lies outside the perimeter" in _problems(
        _with_poi(demo_map, "bar-01", position=(-5.0, 300.0))
    )
    # zone_id is generated from the position; a file that says otherwise is refused.
    assert "poi bar-01: zone_id is 'arena' but it lies in 'beraria'" in _problems(
        _with_poi(demo_map, "bar-01", zone_id="arena")
    )
    assert "poi help-desk: zone_id is 'food-corner' but it lies in 'perimetru'" in _problems(
        _with_poi(demo_map, "help-desk", zone_id="food-corner")
    )
    # On the edge of the Arena (y = 166), inside or outside is anybody's guess.
    assert "poi bar-01: 0.4 m from the edge of zone arena, minimum is 1 m" in _problems(
        _with_poi(demo_map, "bar-01", position=(300.0, 165.6), zone_id="arena")
    )
    first = demo_map.poi("bar-01").position
    same_spot = _with_poi(demo_map, "bar-02", position=(first[0] + 0.5, first[1]))
    assert "pois bar-01 and bar-02 are 0.5 m apart, minimum is 2 m" in _problems(same_spot)


def test_validate_wants_toilets_and_stands_within_reach(demo_map):
    # The south-west corner of the site: far from every zone and from every path.
    corner = (30.0, 45.0)
    assert demo_map.in_perimeter(corner)
    for poi_id in ("toaleta-vest", "mancare-kfc", "bar-01", "fashion-porc", "partener-red-bull"):
        moved = _with_poi(demo_map, poi_id, position=corner, zone_id="perimetru")
        assert f"poi {poi_id}: 73.4 m from the nearest path or zone, maximum is 40 m" in (
            _problems(moved)
        )
    # A deposit machine, a first-aid point or a roller rink may stand apart.
    for poi_id in ("garantie-2", "spital-est", "roller-rink"):
        assert validate(_with_poi(demo_map, poi_id, position=corner, zone_id="perimetru")) == []
    # Inside a zone, far from every path, a stand is still within reach.
    deep = _with_poi(demo_map, "mancare-kfc", position=(100.0, 200.0), zone_id="muzeul-planetelor")
    assert validate(deep) == []


def test_validate_rejects_poi_ids_that_clash(demo_map):
    twice = replace(demo_map, pois=demo_map.pois + (demo_map.pois[0],))
    assert "poi id 'toaleta-vest' is used 2 times" in _problems(twice)
    for taken, what in (
        ("arena", "zone"),
        ("perimetru", "zone"),
        ("poarta-vest", "gate"),
        ("senzor-poarta-est", "sensor"),
        ("j-sud", "node"),
    ):
        clash = _with_poi(demo_map, "bar-01", id=taken)
        assert f"poi id {taken!r} is already the id of a {what}" in _problems(clash)
    assert "poi id 'Bar 1' is not a lowercase-dash slug" in _problems(
        _with_poi(demo_map, "bar-01", id="Bar 1")
    )


def test_the_readme_lists_every_point_of_interest(demo_map):
    readme = (MAP_DIR / "README.md").read_text(encoding="utf-8")
    assert f"{len(demo_map.pois)} de puncte de interes" in readme
    for poi in demo_map.pois:
        row = (
            f"| {poi.legend or '–'} | {poi.name} | `{poi.id}` | `{poi.category}` | "
            f"{poi.brand or '–'} | `{poi.zone_id}` |"
        )
        assert row in readme, poi.id
    row = re.compile(r"^\| [^|]+ \| [^|]+ \| `[a-z0-9-]+` \| `[a-z]+` \| [^|]+ \| `[a-z-]+` \|$")
    assert sum(bool(row.match(line)) for line in readme.splitlines()) == len(demo_map.pois)
    for category in POI_CATEGORIES:
        count = sum(p.category == category for p in demo_map.pois)
        assert any(
            line.startswith(f"| `{category}` |") and line.endswith(f"| {count} |")
            for line in readme.splitlines()
        ), category


def test_a_source_without_points_of_interest_still_loads(tmp_path: Path):
    text = SOURCE.read_text(encoding="utf-8")
    source = tmp_path / "demo-map.toml"
    source.write_text(text[: text.index("\n[[pois]]\n")], encoding="utf-8")
    bare = load_source(source)
    assert bare.pois == ()
    assert validate(bare) == []
    assert '"kind": "poi"' not in dumps(to_geojson(bare))
    assert "puncte de interes" not in to_svg(bare)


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
        "gate": 4,
        "sensor": 4,
        "path_node": len(demo_map.nodes),
        "path": len(demo_map.paths),
        "poi": len(demo_map.pois),
        "approach_zone": 4,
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
        if feature["properties"]["kind"] == "approach_zone":
            continue  # outside the venue, so outside its box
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
        "poarta-personal": 20.0,
    }
    assert {g: f["properties"].get("access") for g, f in gates.items()} == {
        "poarta-vest": None,
        "poarta-est": None,
        "poarta-arena": None,
        "poarta-personal": "staff",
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
        assert sensor["properties"]["virtual"] is (gate["properties"]["id"] != "poarta-personal")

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


def test_geojson_points_of_interest(demo_map, collection):
    pois = _features(collection, "poi")
    assert list(pois) == [p.id for p in demo_map.pois]
    assert all(f["geometry"]["type"] == "Point" for f in pois.values())
    assert pois["partener-red-bull"]["properties"] == {
        "kind": "poi",
        "id": "partener-red-bull",
        "name": "Red Bull",
        "category": "activation",
        "zone_id": "perimetru",
        "brand": "Red Bull",
        "legend": "U",
        "legend_section": "Parteneri",
    }
    assert pois["toaleta-vest"]["properties"] == {
        "kind": "poi",
        "id": "toaleta-vest",
        "name": "Toaletă",
        "category": "toilet",
        "zone_id": "perimetru",
        "legend_section": "Facilități",
        "footprint_m": [17.0, 30.0],
    }
    assert pois["mancare-kfc"]["properties"] == {
        "kind": "poi",
        "id": "mancare-kfc",
        "name": "KFC",
        "category": "food",
        "zone_id": "food-corner",
        "legend": "20",
        "legend_section": "Food Corner",
    }
    areas = set(_features(collection, "zone")) | set(_features(collection, "perimeter"))
    allowed = {"kind", "id", "name", "category", "zone_id"}
    allowed |= {"brand", "legend", "legend_section", "footprint_m"}
    for feature in pois.values():
        properties = feature["properties"]
        assert properties["category"] in POI_CATEGORIES
        assert properties["zone_id"] in areas
        assert set(properties) <= allowed
    # The exported position is the source position, to the centimetre.
    lon, lat = pois["partener-red-bull"]["geometry"]["coordinates"]
    back = to_local(demo_map.anchor, lon, lat)
    assert math.dist(back, demo_map.poi("partener-red-bull").position) < 0.02


def test_validate_catches_a_geojson_zone_id_that_contradicts_the_position(collection):
    tampered = json.loads(dumps(collection))
    for feature in tampered["features"]:
        if feature["properties"]["id"] == "mancare-kfc":
            feature["properties"]["zone_id"] = "arena"
    assert validate(from_geojson(tampered)) == [
        "poi mancare-kfc: zone_id is 'arena' but it lies in 'food-corner'"
    ]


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


def test_svg_shows_the_points_of_interest_and_lists_them(demo_map):
    svg = to_svg(demo_map)
    assert "Harta demo · 9 zone, 177 de puncte de interes, 4 senzori, la scară" in svg
    for line in ("Red Bull ×3", "Toaletă ×3", "Bar ×21", "5 To Go ×3", "KFC", "Roata panoramică"):
        assert f">{line}<" in svg
    for label in ("toaletă (3)", "mâncare (53)", "activare de partener (23)", "medical (5)"):
        assert f">{label}<" in svg
    # A marker for every point, plus the one in the list and the one in the legend.
    assert svg.count(">WC<") == 3 + 1 + 1
    assert svg.count(">U<") == 3 + 1
    # Zone names are drawn after the markers of the map, so they stay on top; the
    # legend and the list come after them.
    toilets = [i for i in range(len(svg)) if svg.startswith(">WC<", i)]
    assert toilets[2] < svg.index(">Food Corner<") < toilets[3]


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (0, "0 puncte"),
        (1, "1 punct"),
        (2, "2 puncte"),
        (19, "19 puncte"),
        (20, "20 de puncte"),
        (101, "101 puncte"),
        (119, "119 puncte"),
        (120, "120 de puncte"),
        (177, "177 de puncte"),
    ],
)
def test_romanian_counts(n, expected):
    assert _count(n, "punct", "puncte") == expected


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
    assert len(restored.pois) == len(demo_map.pois)
    for original, back in zip(demo_map.pois, restored.pois, strict=True):
        assert replace(back, position=original.position) == original
        assert math.dist(original.position, back.position) < 0.02


def test_dumps_is_valid_json_with_one_feature_per_line(collection):
    text = dumps(collection)
    assert json.loads(text) == collection
    assert sum(line.startswith('    {"type": "Feature"') for line in text.splitlines()) == len(
        collection["features"]
    )


# --- Generated files and the command line -------------------------------------


def test_committed_files_are_up_to_date(demo_map, collection):
    assert (MAP_DIR / "demo-map.geojson").read_text(encoding="utf-8") == dumps(collection)
    assert (MAP_DIR / "demo-map.svg").read_text(encoding="utf-8") == to_svg(demo_map)
    assert (MAP_DIR / "pois.json").read_text(encoding="utf-8") == to_pois_json(demo_map)
    assert (MAP_DIR / "pois.csv").read_text(encoding="utf-8") == to_pois_csv(demo_map)


# --- The JSON Schema of the export --------------------------------------------

SCHEMA_PATH = MAP_DIR / "demo-map.schema.json"


@pytest.fixture(scope="module")
def schema():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return schema


def _schema_errors(schema, document) -> list[str]:
    validator = jsonschema.Draft202012Validator(schema)
    return [error.message for error in validator.iter_errors(document)]


def test_the_export_matches_the_json_schema(schema, collection):
    assert _schema_errors(schema, collection) == []
    committed = json.loads((MAP_DIR / "demo-map.geojson").read_text(encoding="utf-8"))
    assert _schema_errors(schema, committed) == []


def test_the_schema_enums_are_the_model_ones(schema):
    defs = schema["$defs"]
    assert defs["PoiCategory"]["enum"] == list(POI_CATEGORIES)
    assert defs["ZoneType"]["enum"] == list(ZONE_TYPES)
    node_kind = defs["PathNodeFeature"]["properties"]["properties"]["properties"]["node_kind"]
    assert node_kind["enum"] == list(NODE_KINDS)
    path_type = defs["PathFeature"]["properties"]["properties"]["properties"]["path_type"]
    assert path_type["enum"] == list(PATH_TYPES)
    kinds = {
        ref["$ref"].removeprefix("#/$defs/")
        for ref in schema["properties"]["features"]["items"]["oneOf"]
    }
    assert {defs[k]["properties"]["properties"]["properties"]["kind"]["const"] for k in kinds} == {
        "perimeter", "zone", "gate", "sensor", "path_node", "path", "poi", "approach_zone",
    }  # fmt: skip


def _tamper(collection, feature_id, **changes):
    document = json.loads(dumps(collection))
    for feature in document["features"]:
        if feature["properties"]["id"] == feature_id:
            feature["properties"].update(changes)
            for key in [k for k, v in changes.items() if v is None]:
                del feature["properties"][key]
    return document


@pytest.mark.parametrize(
    ("feature_id", "changes"),
    [
        ("partener-red-bull", {"category": "sponsor"}),  # unknown category
        ("partener-red-bull", {"zone_id": None}),  # required
        ("partener-red-bull", {"id": "Red Bull"}),  # not a slug
        ("partener-red-bull", {"opening_hours": "18-06"}),  # property the schema does not know
        ("toaleta-vest", {"footprint_m": [17.0]}),
        ("arena", {"zone_type": "promenade"}),
        ("arena", {"capacity": "30000"}),
        ("poarta-vest", {"radius_m": 0}),
    ],
)
def test_the_schema_rejects_a_tampered_export(schema, collection, feature_id, changes):
    assert _schema_errors(schema, _tamper(collection, feature_id, **changes)) != []


# --- Flat lists of the points of interest -------------------------------------


def test_poi_rows_follow_the_geojson(demo_map, collection):
    rows = poi_rows(demo_map)
    pois = _features(collection, "poi")
    assert [r["id"] for r in rows] == list(pois)
    for row in rows:
        feature = pois[row["id"]]
        properties = {k: v for k, v in feature["properties"].items() if k != "kind"}
        assert {k: row[k] for k in properties} == properties
        assert [row["lon"], row["lat"]] == feature["geometry"]["coordinates"]
        assert set(row) - set(properties) == {"lat", "lon", "x_m", "y_m"}
        poi = demo_map.poi(row["id"])
        assert math.dist((row["x_m"], row["y_m"]), poi.position) < 0.01
        assert list(row) == [c for c in POI_COLUMNS if c in row]
    assert rows[[r["id"] for r in rows].index("partener-red-bull")] == {
        "id": "partener-red-bull",
        "name": "Red Bull",
        "category": "activation",
        "brand": "Red Bull",
        "legend": "U",
        "legend_section": "Parteneri",
        "zone_id": "perimetru",
        "lat": pois["partener-red-bull"]["geometry"]["coordinates"][1],
        "lon": pois["partener-red-bull"]["geometry"]["coordinates"][0],
        "x_m": 150.7,
        "y_m": 350.8,
    }


def test_pois_json_is_the_rows_one_per_line(demo_map):
    text = to_pois_json(demo_map)
    assert json.loads(text) == poi_rows(demo_map)
    lines = text.splitlines()
    assert lines[0] == "[" and lines[-1] == "]"
    assert len(lines) == len(demo_map.pois) + 2
    assert "null" not in text


def test_pois_csv_has_the_same_columns_and_values(demo_map):
    text = to_pois_csv(demo_map)
    reader = csv.DictReader(io.StringIO(text))
    assert tuple(reader.fieldnames) == POI_COLUMNS
    parsed = list(reader)
    assert len(parsed) == len(demo_map.pois)
    numbers = {"lat", "lon", "x_m", "y_m"}
    for row, cells in zip(poi_rows(demo_map), parsed, strict=True):
        for column in POI_COLUMNS:
            cell = cells[column]
            if column not in row:
                assert cell == ""
            elif column in numbers:
                assert float(cell) == row[column]
            elif column == "footprint_m":
                assert json.loads(cell) == row[column]
            else:
                assert cell == row[column]
    assert sum(c["category"] == "toilet" for c in parsed) == 3


SPACE_THEATRE = "polygon = [[355, 271], [414, 271], [414, 229], [355, 229]]"


def test_cli_build_and_check(tmp_path: Path, capsys):
    source = tmp_path / "demo-map.toml"
    source.write_text(SOURCE.read_text(encoding="utf-8"), encoding="utf-8")
    assert main(["map", "check", "--source", str(source)]) == 1  # nothing generated yet
    assert main(["map", "build", "--source", str(source)]) == 0
    assert main(["map", "check", "--source", str(source)]) == 0
    for name in ("demo-map.geojson", "demo-map.svg", "pois.json", "pois.csv"):
        assert (tmp_path / name).read_text(encoding="utf-8") == (MAP_DIR / name).read_text(
            encoding="utf-8"
        )
    # A stale or missing derivative fails the check.
    (tmp_path / "pois.csv").write_text("id\n", encoding="utf-8")
    assert main(["map", "check", "--source", str(source)]) == 1
    assert "pois.csv" in capsys.readouterr().err
    (tmp_path / "pois.csv").unlink()
    assert main(["map", "check", "--source", str(source)]) == 1
    assert main(["map", "build", "--source", str(source)]) == 0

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
        ('category = "toilet"', "category = 7", "poi toaleta-vest: category must be a string"),
        ("position = [21, 365.9]", "", "KeyError: 'position'"),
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
