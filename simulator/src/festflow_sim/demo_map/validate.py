"""Geometric and structural rules of the demo map.

`validate` returns a list of human-readable problems; an empty list means the map
respects every rule. The thresholds come from `DemoMap.rules`.
"""

from __future__ import annotations

from collections import Counter

from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as ShapelyPoint

from .model import NODE_KINDS, PATH_TYPES, ZONE_TYPES, DemoMap, bounds, is_slug

_TOLERANCE_M = 0.01


def validate(m: DemoMap) -> list[str]:
    problems: list[str] = []
    problems += _check_ids(m)
    problems += _check_anchor(m)

    perimeter = Polygon(m.perimeter)
    zone_polygons = {z.id: Polygon(z.polygon) for z in m.zones}
    if not perimeter.is_valid:
        problems.append("perimeter: polygon is not valid (self-intersecting?)")
        return problems
    invalid = [zid for zid, poly in zone_polygons.items() if not poly.is_valid]
    if invalid:
        problems += [f"zone {zid}: polygon is not valid (self-intersecting?)" for zid in invalid]
        return problems

    problems += _check_extent(m)
    problems += _check_zones(m, perimeter, zone_polygons)
    problems += _check_gates_and_sensors(m, perimeter, zone_polygons)
    problems += _check_graph(m, perimeter, zone_polygons)
    return problems


def _check_ids(m: DemoMap) -> list[str]:
    problems = []
    groups = {
        "zone": [z.id for z in m.zones] + [m.perimeter_id],
        "gate": [g.id for g in m.gates],
        "sensor": [s.id for s in m.sensors],
        "node": [n.id for n in m.nodes],
        "path": [p.id for p in m.paths],
    }
    for what, ids in groups.items():
        for item_id, count in Counter(ids).items():
            if count > 1:
                problems.append(f"{what} id {item_id!r} is used {count} times")
        for item_id in ids:
            if what != "path" and not is_slug(item_id):
                problems.append(f"{what} id {item_id!r} is not a lowercase-dash slug")
    if not is_slug(m.id):
        problems.append(f"map id {m.id!r} is not a lowercase-dash slug")
    return problems


def _check_anchor(m: DemoMap) -> list[str]:
    problems = []
    if not -90.0 <= m.anchor.lat <= 90.0:
        problems.append(f"anchor: latitude {m.anchor.lat} out of range")
    if not -180.0 <= m.anchor.lon <= 180.0:
        problems.append(f"anchor: longitude {m.anchor.lon} out of range")
    if not 0.0 <= m.anchor.bearing_deg < 360.0:
        problems.append(f"anchor: bearing {m.anchor.bearing_deg} must be in [0, 360)")
    return problems


def _check_extent(m: DemoMap) -> list[str]:
    actual = bounds(m.perimeter)
    expected = (0.0, 0.0, m.width_m, m.height_m)
    if any(abs(a - e) > _TOLERANCE_M for a, e in zip(actual, expected, strict=True)):
        return [f"perimeter: bounding box {actual} does not match the map extent {expected}"]
    return []


def _check_zones(m: DemoMap, perimeter: Polygon, polygons: dict[str, Polygon]) -> list[str]:
    problems = []
    rules = m.rules
    for zone in m.zones:
        poly = polygons[zone.id]
        if zone.type not in ZONE_TYPES:
            problems.append(f"zone {zone.id}: unknown type {zone.type!r}")
        if zone.capacity <= 0:
            problems.append(f"zone {zone.id}: capacity must be positive")
        if poly.difference(perimeter).area > _TOLERANCE_M:
            problems.append(f"zone {zone.id}: extends outside the perimeter")
        else:
            margin = poly.distance(perimeter.exterior)
            if margin < rules.min_perimeter_margin_m - _TOLERANCE_M:
                problems.append(
                    f"zone {zone.id}: {margin:.1f} m from the perimeter, "
                    f"minimum is {rules.min_perimeter_margin_m:g} m"
                )
        width = _min_width(poly)
        # A zone must hold a disc of the minimum width and must not pinch into pieces
        # when shrunk by half of it; a tolerance keeps exactly-wide zones valid.
        eroded = poly.buffer(-(rules.min_zone_width_m / 2.0 - _TOLERANCE_M))
        too_thin = eroded.is_empty or eroded.geom_type != "Polygon"
        if width < rules.min_zone_width_m - _TOLERANCE_M or too_thin:
            problems.append(
                f"zone {zone.id}: narrower than {rules.min_zone_width_m:g} m "
                f"(narrowest side {width:.1f} m)"
            )
    zones = list(m.zones)
    for i, first in enumerate(zones):
        for second in zones[i + 1 :]:
            gap = polygons[first.id].distance(polygons[second.id])
            if gap < rules.min_zone_gap_m - _TOLERANCE_M:
                what = "overlap" if gap == 0 else f"are {gap:.1f} m apart"
                problems.append(
                    f"zones {first.id} and {second.id} {what}, "
                    f"minimum gap is {rules.min_zone_gap_m:g} m"
                )
    return problems


def _min_width(poly: Polygon) -> float:
    """Short side of the minimum rotated bounding rectangle."""
    xs, ys = poly.minimum_rotated_rectangle.exterior.coords.xy
    side_a = ((xs[1] - xs[0]) ** 2 + (ys[1] - ys[0]) ** 2) ** 0.5
    side_b = ((xs[2] - xs[1]) ** 2 + (ys[2] - ys[1]) ** 2) ** 0.5
    return min(side_a, side_b)


def _check_gates_and_sensors(
    m: DemoMap, perimeter: Polygon, polygons: dict[str, Polygon]
) -> list[str]:
    problems = []
    gate_ids = {g.id for g in m.gates}
    for gate in m.gates:
        if gate.radius_m <= 0:
            problems.append(f"gate {gate.id}: radius must be positive")
        if gate.zone_id == m.perimeter_id:
            edge, where = perimeter.exterior, "the perimeter"
        elif gate.zone_id in polygons:
            edge, where = polygons[gate.zone_id].exterior, f"the edge of zone {gate.zone_id}"
        else:
            problems.append(f"gate {gate.id}: unknown zone {gate.zone_id!r}")
            continue
        distance = edge.distance(ShapelyPoint(gate.position))
        if distance > _TOLERANCE_M:
            problems.append(f"gate {gate.id}: {distance:.1f} m away from {where}")
    gates = {g.id: g for g in m.gates}
    for sensor in m.sensors:
        if sensor.gate_id not in gate_ids:
            problems.append(f"sensor {sensor.id}: unknown gate {sensor.gate_id!r}")
            continue
        gate = gates[sensor.gate_id]
        distance = ShapelyPoint(sensor.position).distance(ShapelyPoint(gate.position))
        if distance > gate.radius_m + _TOLERANCE_M:
            problems.append(
                f"sensor {sensor.id}: {distance:.1f} m away from gate {gate.id}, "
                f"outside its {gate.radius_m:g} m radius"
            )
    return problems


def _check_graph(m: DemoMap, perimeter: Polygon, polygons: dict[str, Polygon]) -> list[str]:
    problems = []
    nodes = {n.id: n for n in m.nodes}
    gates = {g.id: g for g in m.gates}
    padded_perimeter = perimeter.buffer(_TOLERANCE_M)

    for node in m.nodes:
        point = ShapelyPoint(node.position)
        if node.kind not in NODE_KINDS:
            problems.append(f"node {node.id}: unknown kind {node.kind!r}")
        elif node.kind == "gate":
            gate = gates.get(node.id)
            if gate is None:
                problems.append(f"node {node.id}: a gate node must have the id of a gate")
            elif gate.position != node.position or gate.zone_id != node.zone_id:
                problems.append(f"node {node.id}: does not match the gate with the same id")
        elif node.kind == "junction":
            inside = [zid for zid, poly in polygons.items() if poly.distance(point) < _TOLERANCE_M]
            if inside:
                problems.append(f"node {node.id}: a junction must lie outside zone {inside[0]}")
            elif not padded_perimeter.covers(point):
                problems.append(f"node {node.id}: a junction must lie inside the perimeter")
        elif node.kind == "entry":
            if node.zone_id not in polygons:
                problems.append(f"node {node.id}: unknown zone {node.zone_id!r}")
            elif polygons[node.zone_id].exterior.distance(point) > _TOLERANCE_M:
                problems.append(f"node {node.id}: an entry must lie on the edge of its zone")

    adjacency: dict[str, set[str]] = {node_id: set() for node_id in nodes}
    for path in m.paths:
        if path.from_id not in nodes or path.to_id not in nodes:
            problems.append(f"path {path.id}: unknown node")
            continue
        if path.from_id == path.to_id:
            problems.append(f"path {path.id}: starts and ends at the same node")
            continue
        if path.type not in PATH_TYPES:
            problems.append(f"path {path.id}: unknown type {path.type!r}")
        if path.width_m <= 0:
            problems.append(f"path {path.id}: width must be positive")
        adjacency[path.from_id].add(path.to_id)
        adjacency[path.to_id].add(path.from_id)

        line = LineString([nodes[path.from_id].position, nodes[path.to_id].position])
        if not padded_perimeter.covers(line):
            problems.append(f"path {path.id}: leaves the perimeter")
        # Paths run between zones; they only touch the edge of the zone they lead to.
        targets = {nodes[path.from_id].zone_id, nodes[path.to_id].zone_id}
        for zone in m.zones:
            inside = line.intersection(polygons[zone.id]).length
            if inside > _TOLERANCE_M:
                where = "runs inside" if zone.id in targets else "crosses"
                problems.append(f"path {path.id}: {where} zone {zone.id} for {inside:.1f} m")

    if nodes:
        start = next(iter(nodes))
        seen = {start}
        frontier = [start]
        while frontier:
            for neighbour in adjacency[frontier.pop()]:
                if neighbour not in seen:
                    seen.add(neighbour)
                    frontier.append(neighbour)
        for node_id in nodes:
            if node_id not in seen:
                problems.append(f"node {node_id}: not connected to the rest of the path graph")

    reachable = {n.zone_id for n in m.nodes if n.kind in ("entry", "gate") and adjacency[n.id]}
    if not any(g.zone_id == m.perimeter_id for g in m.gates):
        problems.append("map: no gate on the perimeter, so nobody can enter the site")
    for zone in m.zones:
        if zone.id not in reachable:
            problems.append(f"zone {zone.id}: no gate or entry node connects it to the paths")
    return problems
