"""The map as the engine needs it: walk graph, zone interiors, fast geometry.

Everything here is derived once from the shared demo map and never changes during a
run, except what `Engine` owns (closures, congestion), which is passed in.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from shapely import prepared
from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as ShPoint

from ..demo_map.model import DemoMap
from ..demo_map.projection import to_wgs84

SPOTS_PER_ZONE = 260
SPOT_MARGIN_M = 5.0
INF = float("inf")


@dataclass
class GateInfo:
    index: int
    id: str
    name: str
    node: int
    x: float
    y: float
    zone: int  # zone index, or -1 for a site gate on the perimeter
    sensor_id: str
    edge: int  # the path edge that reaches the gate
    out_x: float  # unit vector pointing away from what the gate lets you into
    out_y: float


def points_in_ring(xs: np.ndarray, ys: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """Even-odd test for many points against one ring (K, 2)."""
    inside = np.zeros(len(xs), dtype=bool)
    k = len(ring)
    for i in range(k):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % k]
        if y0 == y1:
            continue
        crosses = (y0 > ys) != (y1 > ys)
        x_at = (x1 - x0) * (ys - y0) / (y1 - y0) + x0
        inside ^= crosses & (xs < x_at)
    return inside


def _is_convex(ring: np.ndarray) -> bool:
    sign = 0
    k = len(ring)
    for i in range(k):
        ax, ay = ring[i]
        bx, by = ring[(i + 1) % k]
        cx, cy = ring[(i + 2) % k]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cross) < 1e-9:
            continue
        s = 1 if cross > 0 else -1
        if sign == 0:
            sign = s
        elif s != sign:
            return False
    return True


class World:
    def __init__(self, m: DemoMap):
        self.map = m
        self.zones = list(m.zones)
        self.nz = len(self.zones)
        self.zone_index = {z.id: i for i, z in enumerate(self.zones)}
        self.zone_rings = [np.array(z.polygon, dtype=float) for z in self.zones]
        self.zone_polys = [Polygon(z.polygon) for z in self.zones]
        self.zone_bounds = [p.bounds for p in self.zone_polys]
        self.zone_convex = [_is_convex(r) for r in self.zone_rings]
        self._zone_prepared = [prepared.prep(p) for p in self.zone_polys]
        self.perimeter_ring = np.array(m.perimeter, dtype=float)
        self.perimeter_poly = Polygon(m.perimeter)

        self.nodes = list(m.nodes)
        self.nn = len(self.nodes)
        self.node_index = {n.id: i for i, n in enumerate(self.nodes)}
        self.node_xy = np.array([n.position for n in self.nodes], dtype=float)
        self.node_kind = [n.kind for n in self.nodes]
        self.node_zone = [
            self.zone_index.get(n.zone_id, -1) if n.zone_id else -1 for n in self.nodes
        ]

        # Edges. `edge_u[e]` is where s = 0, `edge_v[e]` is where s = length.
        self.edges = list(m.paths)
        self.ne = len(self.edges)
        self.edge_index = {e.id: i for i, e in enumerate(self.edges)}
        self.edge_u = [self.node_index[e.from_id] for e in self.edges]
        self.edge_v = [self.node_index[e.to_id] for e in self.edges]
        self.edge_len = [m.edge_length(e) for e in self.edges]
        self.edge_width = [e.width_m for e in self.edges]
        self.adj: list[list[tuple[int, int]]] = [[] for _ in range(self.nn)]
        self.edge_between: dict[tuple[int, int], int] = {}
        for i in range(self.ne):
            u, v = self.edge_u[i], self.edge_v[i]
            self.adj[u].append((i, v))
            self.adj[v].append((i, u))
            self.edge_between[(u, v)] = i
            self.edge_between[(v, u)] = i

        # Zone entries: entry nodes plus the gate node of a gated zone.
        self.zone_entries: list[list[int]] = [[] for _ in range(self.nz)]
        for i, n in enumerate(self.nodes):
            zi = self.node_zone[i]
            if zi >= 0 and n.kind in ("entry", "gate"):
                self.zone_entries[zi].append(i)

        sensor_of = {s.gate_id: s.id for s in m.sensors}
        self.gates: list[GateInfo] = []
        self.gate_index: dict[str, int] = {}
        self.gate_of_node: dict[int, int] = {}
        for g in m.gates:
            if g.staff_only:
                continue  # no path reaches it; its sensor is a real one
            node = self.node_index[g.id]
            edge, other = self.adj[node][0]
            gx, gy = g.position
            ox, oy = self.node_xy[other]
            d = math.hypot(gx - ox, gy - oy) or 1.0
            zone = self.zone_index.get(g.zone_id, -1)
            # A site gate queues outside the perimeter (away from the path); a zone
            # gate queues on the path that leads to it.
            sign = 1.0 if zone < 0 else -1.0
            info = GateInfo(
                index=len(self.gates),
                id=g.id,
                name=g.name,
                node=node,
                x=gx,
                y=gy,
                zone=zone,
                sensor_id=sensor_of.get(g.id, ""),
                edge=edge,
                out_x=sign * (gx - ox) / d,
                out_y=sign * (gy - oy) / d,
            )
            self.gate_index[g.id] = info.index
            self.gate_of_node[node] = info.index
            self.gates.append(info)
        self.site_gates = [g.index for g in self.gates if g.zone < 0]
        # The approach zones of each site gate, farthest first, with the nearest and the
        # farthest metre of each from the gate: people on the way have no position, only
        # a distance to their gate, so a zone is the stretch of road between the two.
        self.approach_bands: dict[int, list[tuple[str, float, float]]] = {}
        for z in m.approach_zones:
            gate = self.gates[self.gate_index[z.gate_id]]
            near = Polygon(z.polygon).distance(ShPoint(gate.x, gate.y))
            far = max(math.hypot(px - gate.x, py - gate.y) for px, py in z.polygon)
            self.approach_bands.setdefault(gate.index, []).append((z.id, near, far))
        for bands in self.approach_bands.values():
            bands.sort(key=lambda band: -band[2])

        self.node_radius = self._offset_radii()
        self._build_spots()
        self._build_affine()

    # ------------------------------------------------------------------ geometry

    def zones_of(self, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
        """Zone index of every point, -1 outside every zone."""
        out = np.full(len(xs), -1, dtype=np.int16)
        for zi, ring in enumerate(self.zone_rings):
            x0, y0, x1, y1 = self.zone_bounds[zi]
            box = np.flatnonzero((xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1))
            if len(box) == 0:
                continue
            hit = points_in_ring(xs[box], ys[box], ring)
            out[box[hit]] = zi
        return out

    def in_perimeter(self, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
        return points_in_ring(xs, ys, self.perimeter_ring)

    def zone_at(self, x: float, y: float) -> int:
        for zi in range(self.nz):
            x0, y0, x1, y1 = self.zone_bounds[zi]
            if x0 <= x <= x1 and y0 <= y <= y1 and self._zone_prepared[zi].contains(ShPoint(x, y)):
                return zi
        return -1

    def boundary_distance(self, zi: int, x: float, y: float) -> float:
        return self.zone_polys[zi].exterior.distance(ShPoint(x, y))

    def segment_in_zone(self, zi: int, ax: float, ay: float, bx: float, by: float) -> bool:
        if self.zone_convex[zi]:
            return True
        return self._zone_prepared[zi].covers(LineString([(ax, ay), (bx, by)]))

    def edge_point(self, e: int, s: float, ox: float, oy: float) -> tuple[float, float]:
        """Where a walker with personal offset (ox, oy) is at distance s along edge e."""
        u, v = self.edge_u[e], self.edge_v[e]
        f = s / self.edge_len[e]
        ux, uy = self.node_xy[u]
        vx, vy = self.node_xy[v]
        r = self.node_radius[u] + (self.node_radius[v] - self.node_radius[u]) * f
        return ux + (vx - ux) * f + r * ox, uy + (vy - uy) * f + r * oy

    def node_point(self, n: int, ox: float, oy: float) -> tuple[float, float]:
        r = self.node_radius[n]
        return self.node_xy[n][0] + r * ox, self.node_xy[n][1] + r * oy

    def snap_to_path(self, x: float, y: float) -> tuple[int, float, float]:
        """Nearest point on the walk graph: (edge, s, distance)."""
        best = (0, 0.0, INF)
        for e in range(self.ne):
            ux, uy = self.node_xy[self.edge_u[e]]
            vx, vy = self.node_xy[self.edge_v[e]]
            length = self.edge_len[e]
            f = ((x - ux) * (vx - ux) + (y - uy) * (vy - uy)) / (length * length)
            f = min(1.0, max(0.0, f))
            d = math.hypot(x - (ux + (vx - ux) * f), y - (uy + (vy - uy) * f))
            if d < best[2]:
                best = (e, f * length, d)
        return best

    def to_lonlat(self, x: float, y: float) -> tuple[float, float]:
        a = self._affine
        return a[0] + a[1] * x + a[2] * y, a[3] + a[4] * x + a[5] * y

    # ------------------------------------------------------------------ routing

    def shortest(self, weights: list[float]) -> tuple[np.ndarray, np.ndarray]:
        """All-pairs travel cost and next hop for the given edge weights (inf = closed)."""
        n = self.nn
        dist = np.full((n, n), INF)
        nxt = np.full((n, n), -1, dtype=np.int16)
        for i in range(n):
            dist[i, i] = 0.0
            nxt[i, i] = i
        for e in range(self.ne):
            w = weights[e]
            if w == INF:
                continue
            u, v = self.edge_u[e], self.edge_v[e]
            if w < dist[u, v]:
                dist[u, v] = dist[v, u] = w
                nxt[u, v] = v
                nxt[v, u] = u
        for k in range(n):
            via = dist[:, k : k + 1] + dist[k : k + 1, :]
            better = via < dist
            if better.any():
                dist = np.where(better, via, dist)
                nxt = np.where(better, nxt[:, k : k + 1], nxt)
        return dist, nxt

    # ------------------------------------------------------------------ set-up

    def _offset_radii(self) -> list[float]:
        """How far from a node's centre a walker may pass, staying on the alley,
        outside every zone and inside the perimeter."""
        radii = []
        boundary = self.perimeter_poly.exterior
        for i, n in enumerate(self.nodes):
            if n.kind != "junction":
                radii.append(0.0)
                continue
            p = ShPoint(n.position)
            r = 0.35 * min(self.edge_width[e] for e, _ in self.adj[i])
            r = min(r, boundary.distance(p) - 1.0)
            for poly in self.zone_polys:
                r = min(r, poly.distance(p) - 1.0)
            radii.append(max(0.0, r))
        # An edge may pass closer to a zone than its end nodes do.
        for e in range(self.ne):
            u, v = self.edge_u[e], self.edge_v[e]
            line = LineString([self.nodes[u].position, self.nodes[v].position])
            touching = {self.node_zone[u], self.node_zone[v]}
            at_site_gate = u in self.gate_of_node or v in self.gate_of_node
            clear = INF if at_site_gate else boundary.distance(line)
            for zi, poly in enumerate(self.zone_polys):
                if zi not in touching:
                    clear = min(clear, poly.distance(line))
            limit = max(0.0, clear - 1.0)
            radii[u] = min(radii[u], limit)
            radii[v] = min(radii[v], limit)
        return radii

    def _build_spots(self) -> None:
        """Standing places inside each zone, and which of them each entry can see."""
        rng = np.random.default_rng(20250712)
        self.spots: list[np.ndarray] = []
        self.entry_spots: dict[int, np.ndarray] = {}
        for zi, poly in enumerate(self.zone_polys):
            inner = poly.buffer(-SPOT_MARGIN_M)
            if inner.is_empty:
                inner = poly.buffer(-1.0)
            inner_prep = prepared.prep(inner)
            x0, y0, x1, y1 = inner.bounds
            pts: list[tuple[float, float]] = []
            while len(pts) < SPOTS_PER_ZONE:
                cand = rng.uniform((x0, y0), (x1, y1), size=(SPOTS_PER_ZONE, 2))
                pts.extend(
                    (float(x), float(y)) for x, y in cand if inner_prep.contains(ShPoint(x, y))
                )
            spots = np.array(pts[:SPOTS_PER_ZONE])
            self.spots.append(spots)
            for node in self.zone_entries[zi]:
                ex, ey = self.node_xy[node]
                seen = [
                    k
                    for k, (sx, sy) in enumerate(spots)
                    if self.zone_convex[zi]
                    or self._zone_prepared[zi].covers(LineString([(ex, ey), (sx, sy)]))
                ]
                self.entry_spots[node] = np.array(seen, dtype=np.int32)

    def _build_affine(self) -> None:
        """The metres → degrees projection is linear, so three points fix it."""
        a = self.map.anchor
        lon0, lat0 = to_wgs84(a, (0.0, 0.0))
        lon1, lat1 = to_wgs84(a, (1000.0, 0.0))
        lon2, lat2 = to_wgs84(a, (0.0, 1000.0))
        self._affine = (
            lon0,
            (lon1 - lon0) / 1000.0,
            (lon2 - lon0) / 1000.0,
            lat0,
            (lat1 - lat0) / 1000.0,
            (lat2 - lat0) / 1000.0,
        )
