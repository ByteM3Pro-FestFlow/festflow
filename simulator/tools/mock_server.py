"""Tiny stand-in for the simulator server, for developing the control-room UI.

Serves `src/festflow_sim/ui/` at `/` and speaks PROTOCOL.md on `/ws` with a few
hundred random-walking dots on the real demo map. Not a simulation: numbers are
only shaped like the real ones.

    cd simulator && uv run python tools/mock_server.py [--port 8765] [--n 400]

It also plays the automatic dispatcher and the challenges from PROTOCOL.md
("Dispecerul automat și provocările") in a toy form, so the page can be built
before the engine has them: `hello.challenges`, `status.staffing`,
`status.challenges`, and the `challenge`, `challenge_clear` and `staff release`
commands.

The points of interest (`hello.map.pois`, `poi_categories`) come from
`mock_pois.json`, a snapshot of the 177 points of the detailed demo map.

`status.agent` (the Agent tab) has every part: the link, the backend's agent, an applied
and a refused command and a three-way score; `hello.moments` too. With `--agent off` it is
`{"enabled": false}`, as a simulator without `--publish --operations` sends it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import mimetypes
import random
import struct
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.http11 import Response

from festflow_sim.cli import MAP_DIR, SOURCE_NAME
from festflow_sim.demo_map.model import centroid, load_source

UI_DIR = Path(__file__).resolve().parents[1] / "src" / "festflow_sim" / "ui"
POIS = json.loads((Path(__file__).with_name("mock_pois.json")).read_text(encoding="utf-8"))
DM = load_source(MAP_DIR / SOURCE_NAME)
ZONE_INDEX = {z.id: i for i, z in enumerate(DM.zones)}

SETTINGS = [
    {
        "key": "walk_speed",
        "label": "Viteza de mers",
        "group": "Mișcare",
        "type": "number",
        "min": 0.5,
        "max": 2.0,
        "step": 0.05,
        "unit": "m/s",
        "live": True,
        "value": 1.15,
        "help": "Viteza medie a unui pieton.",
    },
    {
        "key": "dispatcher",
        "label": "Dispecer automat",
        "group": "Dispecer",
        "type": "bool",
        "live": True,
        "value": True,
        "help": "Mută singur personalul acolo unde e nevoie.",
    },
    {
        "key": "gps_error_m",
        "label": "Eroare GPS",
        "group": "Telefoane",
        "type": "number",
        "min": 0,
        "max": 30,
        "step": 1,
        "unit": "m",
        "live": True,
        "value": 9,
    },
    {
        "key": "publish",
        "label": "Trimite la backend",
        "group": "Publicare",
        "type": "bool",
        "live": True,
        "value": False,
    },
    {
        "key": "crowd",
        "label": "Mulțimea serii",
        "group": "Scenariu",
        "type": "select",
        "live": False,
        "value": "medie",
        "options": [
            {"value": "mica", "label": "Mică"},
            {"value": "medie", "label": "Medie"},
            {"value": "mare", "label": "Mare"},
        ],
    },
    {
        "key": "app_share",
        "label": "Ponderea aplicației",
        "group": "Telefoane",
        "type": "number",
        "min": 0.05,
        "max": 1,
        "step": 0.05,
        "unit": "",
        "live": False,
        "value": 0.35,
    },
]
LINEUP = [
    {
        "performance_id": "nav",
        "artist_id": "nav",
        "name": "NAV",
        "zone_id": "arena",
        "start_t": 15000,
        "end_t": 18900,
        "popularity": 0.7,
    },
    {
        "performance_id": "lil-tecca",
        "artist_id": "lil-tecca",
        "name": "Lil Tecca",
        "zone_id": "arena",
        "start_t": 19500,
        "end_t": 24000,
        "popularity": 0.8,
    },
    {
        "performance_id": "asap-rocky",
        "artist_id": "asap-rocky",
        "name": "A$AP Rocky",
        "zone_id": "arena",
        "start_t": 25200,
        "end_t": 30600,
        "popularity": 1.0,
    },
]


CHALLENGES = [
    {
        "kind": "medical",
        "label": "Urgență medicală",
        "description": "Cineva are nevoie de un medic.",
        "fields": [
            {"key": "place", "label": "Unde", "type": "place", "required": True},
            {
                "key": "severity",
                "label": "Gravitate",
                "type": "number",
                "min": 1,
                "max": 3,
                "step": 1,
                "default": 1,
            },
        ],
    },
    {
        "kind": "fight",
        "label": "Scandal",
        "description": "Securitatea trebuie să ajungă repede.",
        "fields": [
            {"key": "place", "label": "Unde", "type": "place", "required": True},
            {
                "key": "people",
                "label": "Oameni de securitate",
                "type": "number",
                "min": 1,
                "max": 6,
                "step": 1,
                "default": 2,
            },
        ],
    },
    {
        "kind": "gate_rush",
        "label": "Val la poartă",
        "description": "Un autocar descarcă lume la o intrare.",
        "fields": [
            {"key": "gate", "label": "Poarta", "type": "gate", "required": True},
            {
                "key": "count",
                "label": "Oameni",
                "type": "number",
                "min": 50,
                "max": 2000,
                "step": 50,
                "default": 600,
            },
        ],
    },
]
CHALLENGE_ROLE = {"medical": "medical", "fight": "securitate", "gate_rush": "poarta"}
ROLE_NAME = {"poarta": "Poartă", "securitate": "Securitate", "medical": "Medical"}
STAFF_SPEED = 2.0  # m/s simulated, straight lines: it is a mock
MOMENTS = [
    {
        "id": "deschidere",
        "title": "Porțile se deschid",
        "text": "Primul val la intrări.",
        "start_t": 0,
        "end_t": 5400,
    },
    {
        "id": "val-vest",
        "title": "Val la Acces rapid Vest",
        "text": "Un tren sosește.",
        "start_t": 8400,
        "end_t": 10800,
    },
    {
        "id": "urgenta",
        "title": "Urgență medicală în Arenă",
        "text": "",
        "start_t": 12600,
        "end_t": 14400,
    },
]


def mock_totals(t: float, k: float) -> dict:
    """`ScoreTotals` shaped like the real ones, growing with the evening; `k` is how well
    the run does (0 nobody, 1 the dispatcher, more with the agent)."""
    h = max(0.0, t) / 3600
    return {
        "coverage_mean": min(1.0, 0.7 + 0.1 * k),
        "uncovered_staff_minutes": round(60 * h / (1 + k), 1),
        "max_gate_wait_seconds": int(600 / (1 + k)),
        "gate_queue_person_minutes": round(900 * h / (1 + k), 1),
        "incidents_resolved": int(k * 2),
        "incidents_failed": max(0, 2 - int(k * 2)),
        "stand_served": int(1200 * h),
        "stand_abandoned": int(150 * h / (1 + k)),
        "entered": int(2000 * h),
        "moves": int(10 * k * h),
        **({"mean_response_seconds": int(140 / (1 + k))} if k else {}),
    }


class Sim:
    def __init__(self, n: int, run_id: int = 1, agent: bool = True) -> None:
        self.run_id = run_id
        self.agent_on = agent
        self.t = 9000.0
        self.running = True
        self.speed = 10.0
        self.mode = "auto"
        self.values = {s["key"]: s["value"] for s in SETTINGS}
        self.agents: list[dict] = []
        self.next_id = 1
        self.gates = {g.id: {"open": True, "lanes": 3} for g in DM.gates}
        self.zones = {
            z.id: {"closed": False, "pull": 1.0, "capacity": z.capacity} for z in DM.zones
        }
        self.paths = {p.id: False for p in DM.paths}
        self.incidents: list[dict] = []
        self.log: list[dict] = []
        self.history: dict[str, list[int]] = {}
        self.last_min = -1
        for _ in range(n):
            self.add_agent(self.random_point())
        self.challenges: list[dict] = []
        self.decisions: list[dict] = []
        self.resolved = self.failed = 0
        self.response_times: list[float] = []
        for g in DM.gates:
            for _ in range(2):
                self.add_staff("poarta", g.position, {"kind": "gate", "id": g.id})
        for _ in range(6):
            self.add_staff("securitate", self.random_point(), {"kind": "patrol"})
        for z in ("arena", "beraria"):
            self.add_staff("medical", centroid(DM.zone(z).polygon), {"kind": "zone", "id": z})
        self.add_log("info", "clock", f"Rulare nouă ({n} oameni, mock)")

    def random_point(self):
        x0, y0, x1, y1 = 0, 0, DM.width_m, DM.height_m
        while True:
            p = (random.uniform(x0, x1), random.uniform(y0, y1))
            if DM.in_perimeter(p):
                return p

    def add_agent(self, p, flags=None, state=None):
        a = {
            "id": self.next_id,
            "x": p[0],
            "y": p[1],
            "h": random.uniform(0, 6.28),
            "flags": flags
            if flags is not None
            else ((1 if random.random() < 0.6 else 0) | (2 if random.random() < 0.35 else 0)),
            "state": state or random.choice([2, 3, 4]),
            "dest": random.randrange(len(DM.zones)),
        }
        if a["flags"] & 2 and random.random() < 0.1:
            a["flags"] |= 16
        self.next_id += 1
        self.agents.append(a)
        return a

    def add_staff(self, role, p, post):
        a = self.add_agent(p, flags=4 | 2, state=3)
        n = sum(1 for s in self.staff() if s.get("role") == role) + 1
        a.update(role=role, label=f"{ROLE_NAME[role]} {n}", post=post, pinned=False)
        a.update(staff_state="patrol" if post["kind"] == "patrol" else "post", target=None)
        a.update(challenge=None)
        return a

    def staff(self):
        return [a for a in self.agents if a.get("role")]

    def post_xy(self, post):
        if post.get("kind") == "gate":
            return DM.gate(post["id"]).position
        if post.get("kind") == "zone":
            return centroid(DM.zone(post["id"]).polygon)
        return post.get("at")

    def send(self, a, xy, state):
        a["target"], a["staff_state"] = (xy[0], xy[1]), state

    def place_xy(self, msg):
        if msg.get("gate"):
            return DM.gate(msg["gate"]).position
        if msg.get("zone"):
            return centroid(DM.zone(msg["zone"]).polygon)
        return tuple(msg["at"])

    def start_challenge(self, msg):
        kind = msg["kind"]
        if kind not in CHALLENGE_ROLE:
            raise ValueError(f"provocare necunoscută: {kind}")
        if kind == "gate_rush":
            msg = {**msg, "gate": msg.get("gate") or DM.gates[0].id}
        x, y = self.place_xy(msg)
        required = {
            "medical": 1 + int(msg.get("severity", 1)) // 2,
            "fight": int(msg.get("people", 2)),
        }
        c = {
            "id": len(self.challenges) + 1,
            "kind": kind,
            "label": next(k["label"] for k in CHALLENGES if k["kind"] == kind),
            "state": "open",
            "x": round(x, 1),
            "y": round(y, 1),
            "started_t": self.t,
            "deadline_t": self.t + 300,
            "required": required.get(kind, 2),
            "present": 0,
            "responders": [],
            "response_s": None,
            "resolved_t": None,
            "progress": 0.0,
            "text": "Nimeni trimis încă",
        }
        for k in ("zone", "gate"):
            if msg.get(k):
                c[f"{k}_id"] = msg[k]
                name = DM.zone(msg[k]).name if k == "zone" else DM.gate(msg[k]).name
                c["label"] += f" la {name}"
        if kind == "gate_rush":
            for _ in range(min(400, int(msg.get("count", 600)) // 4)):
                self.add_agent((x + random.gauss(0, 8), y + random.gauss(0, 8)))
        self.challenges.append(c)
        self.add_log("warn", "challenge", f"Provocare: {c['label']}")
        return c["id"]

    def dispatch(self, dt):
        """The toy dispatcher: nearest free staff of the right role, straight lines."""
        for c in self.challenges:
            if c["state"] not in ("open", "responding", "working"):
                continue
            role = CHALLENGE_ROLE[c["kind"]]
            if self.values.get("dispatcher") and len(c["responders"]) < c["required"]:
                free = [
                    a
                    for a in self.staff()
                    if a["role"] == role and not a["pinned"] and a["challenge"] is None
                ]
                free.sort(key=lambda a: math.hypot(a["x"] - c["x"], a["y"] - c["y"]))
                for a in free[: c["required"] - len(c["responders"])]:
                    a["challenge"] = c["id"]
                    self.send(a, (c["x"], c["y"]), "responding")
                    c["responders"].append(a["id"])
                    self.decisions.append(
                        {
                            "seq": len(self.decisions) + 1,
                            "t": self.t,
                            "text": f"Trimit {a['label']} la {c['label']}",
                            "staff_ids": [a["id"]],
                            "need_id": f"challenge:{c['id']}",
                        }
                    )
            crew = [a for a in self.staff() if a["challenge"] == c["id"]]
            c["present"] = sum(1 for a in crew if a["staff_state"] == "working")
            if c["present"] and c["response_s"] is None:
                c["response_s"] = round(self.t - c["started_t"])
                self.response_times.append(c["response_s"])
            if c["present"] >= c["required"]:
                c["state"] = "working"
                c["progress"] = min(1.0, c["progress"] + dt / 180)
                c["text"] = f"{c['present']} oameni lucrează"
                if c["progress"] >= 1:
                    self.finish(c, "resolved")
            elif crew:
                c["state"] = "responding"
                eta = max(math.hypot(a["x"] - c["x"], a["y"] - c["y"]) / STAFF_SPEED for a in crew)
                c["text"] = f"{len(crew)} pe drum, ajung în {round(eta)} s"
            if c["state"] == "open" and self.t > c["deadline_t"]:
                self.finish(c, "failed")
        self.challenges = [
            c for c in self.challenges if c["resolved_t"] is None or self.t - c["resolved_t"] < 600
        ]

    def finish(self, c, state):
        c["state"], c["resolved_t"] = state, self.t
        c["text"] = "Rezolvată" if state == "resolved" else "Nimeni n-a ajuns la timp"
        if state == "resolved":
            self.resolved += 1
        else:
            self.failed += 1
        for a in self.staff():
            if a["challenge"] == c["id"]:
                a["challenge"] = None
                self.send(a, self.post_xy(a["post"]) or (a["x"], a["y"]), "moving")
        self.add_log(
            "info" if state == "resolved" else "warn", "challenge", f"{c['label']}: {c['text']}"
        )

    def move_staff(self, dt):
        for a in self.staff():
            if not a["target"]:
                continue
            tx, ty = a["target"]
            d = math.hypot(tx - a["x"], ty - a["y"])
            step = STAFF_SPEED * dt
            if d <= step:
                a["x"], a["y"], a["target"] = tx, ty, None
                at_challenge = a["staff_state"] == "responding"
                a["staff_state"] = "working" if at_challenge else "post"
            else:
                a["x"] += (tx - a["x"]) / d * step
                a["y"] += (ty - a["y"]) / d * step

    def staffing(self):
        rows, needs = [], []
        for a in self.staff():
            ch = next((c for c in self.challenges if c["id"] == a["challenge"]), None)
            post = a["post"]
            task = (
                f"Răspunde: {ch['label']}"
                if ch
                else "Patrulează"
                if post["kind"] == "patrol"
                else f"La post: {self.post_name(post)}"
            )
            eta = None
            if a["target"]:
                eta = round(
                    math.hypot(a["target"][0] - a["x"], a["target"][1] - a["y"]) / STAFF_SPEED
                )
            rows.append(
                {
                    "id": a["id"],
                    "role": a["role"],
                    "label": a["label"],
                    "state": a["staff_state"],
                    "pinned": a["pinned"],
                    "post": {k: v for k, v in post.items() if k in ("kind", "id")},
                    "task": task,
                    "need_id": f"challenge:{ch['id']}" if ch else None,
                    "eta_s": eta,
                }
            )
        for g in DM.gates:
            crew = [a for a in self.staff() if a["post"].get("id") == g.id]
            present = sum(1 for a in crew if a["staff_state"] == "post")
            rush = any(
                c["kind"] == "gate_rush" and c.get("gate_id") == g.id and c["state"] != "resolved"
                for c in self.challenges
            )
            required = 4 if rush else 2
            en_route = len(crew) - present
            short = max(0, required - present - en_route)
            needs.append(
                {
                    "id": f"gate:{g.id}",
                    "kind": "gate",
                    "ref": g.id,
                    "label": f"Coadă la {g.name}",
                    "required": required,
                    "present": present,
                    "en_route": en_route,
                    "shortfall": short,
                    "severity": round(short / required, 2),
                    "since_t": self.t,
                    "detail": "val de oameni" if rush else "",
                }
            )
        for c in self.challenges:
            if c["state"] in ("resolved", "failed"):
                continue
            en_route = len(c["responders"]) - c["present"]
            short = max(0, c["required"] - c["present"] - en_route)
            needs.append(
                {
                    "id": f"challenge:{c['id']}",
                    "kind": "medical" if c["kind"] == "medical" else "security",
                    "ref": f"challenge:{c['id']}",
                    "label": c["label"],
                    "required": c["required"],
                    "present": c["present"],
                    "en_route": en_route,
                    "shortfall": short,
                    "severity": 1.0 if short else 0.5,
                    "since_t": c["started_t"],
                    "detail": c["text"],
                }
            )
        needs.sort(key=lambda n: -n["severity"])
        covered = sum(1 for n in needs if n["shortfall"] == 0)
        times = self.response_times
        return {
            "auto": bool(self.values.get("dispatcher")),
            "staff": rows,
            "needs": needs,
            "decisions": self.decisions[-30:],
            "score": {
                "coverage": round(covered / len(needs), 2) if needs else 1.0,
                "needs_open": sum(1 for n in needs if n["shortfall"]),
                "challenges_open": sum(
                    1 for c in self.challenges if c["state"] not in ("resolved", "failed")
                ),
                "challenges_resolved": self.resolved,
                "challenges_failed": self.failed,
                "avg_response_s": round(sum(times) / len(times)) if times else None,
                "max_gate_wait_s": 90,
                "uncovered_staff_minutes": 0.0,
            },
        }

    def post_name(self, post):
        if post.get("kind") == "gate":
            return DM.gate(post["id"]).name
        if post.get("kind") == "zone":
            return DM.zone(post["id"]).name
        return "punct pe alei"

    def add_log(self, level, kind, text):
        self.log.append(
            {"seq": len(self.log) + 1, "t": self.t, "level": level, "kind": kind, "text": text}
        )

    def advance(self, dt_sim):
        self.t += dt_sim
        step = min(dt_sim, 30) * float(self.values["walk_speed"])
        self.move_staff(min(dt_sim, 60))
        self.dispatch(dt_sim)
        for a in self.agents:
            if a.get("pinned") or a.get("role"):
                continue
            a["h"] += random.uniform(-0.6, 0.6)
            nx, ny = a["x"] + math.cos(a["h"]) * step, a["y"] + math.sin(a["h"]) * step
            if DM.in_perimeter((nx, ny)):
                a["x"], a["y"] = nx, ny
            else:
                a["h"] += math.pi
        minute = int(self.t // 60)
        if minute != self.last_min:
            self.last_min = minute
            for k, v in self.series_point().items():
                self.history.setdefault(k, []).append(v)

    def zone_of(self, a):
        z = DM.zone_at((a["x"], a["y"]))
        return ZONE_INDEX[z.id] if z else 255

    def series_point(self):
        tick = sum(1 for a in self.agents if a["flags"] & 1)
        pt = {
            "inside": len(self.agents),
            "ticket_inside": tick,
            "promenade_inside": len(self.agents) - tick,
            "arrivals": random.randint(0, 30),
            "departures": random.randint(0, 10),
            "queued": 0,
            "approaching": 100,
        }
        counts = [0] * len(DM.zones)
        for a in self.agents:
            zi = self.zone_of(a)
            if zi != 255:
                counts[zi] += 1
        for z, c in zip(DM.zones, counts, strict=True):
            pt[f"zone:{z.id}"] = c
            pt[f"phone:{z.id}"] = round(c * 0.33)
        return pt

    def frame(self, reported: bool) -> bytes:
        n = len(self.agents)
        ids = struct.pack(f"<{n}I", *(a["id"] for a in self.agents))
        pos = struct.pack(
            f"<{2 * n}h",
            *(v for a in self.agents for v in (round(a["x"] * 10), round(a["y"] * 10))),
        )
        attrs = bytes(
            v for a in self.agents for v in (a["flags"], a["state"], self.zone_of(a), a["dest"])
        )
        out = struct.pack("<BBHId", 1, 1, 1 if reported else 0, n, self.t) + ids + pos + attrs
        if reported:
            rep = []
            for a in self.agents:
                if a["flags"] & 2:
                    rep += [
                        round((a["x"] + random.gauss(0, 7)) * 10),
                        round((a["y"] + random.gauss(0, 7)) * 10),
                    ]
                else:
                    rep += [-32768, -32768]
            out += struct.pack(f"<{2 * n}h", *rep)
        return out

    def hello(self):
        return {
            "type": "hello",
            "protocol": 1,
            "run_id": self.run_id,
            "clock": {"start_iso": "2025-07-12T14:00:00Z", "tz_offset_s": 10800, "end_t": 48600},
            "map": {
                "id": DM.id,
                "name": DM.name,
                "width_m": DM.width_m,
                "height_m": DM.height_m,
                "perimeter": {
                    "id": DM.perimeter_id,
                    "name": DM.perimeter_name,
                    "polygon": [list(p) for p in DM.perimeter],
                },
                "zones": [
                    {
                        "index": i,
                        "id": z.id,
                        "name": z.name,
                        "type": z.type,
                        "requires_ticket": z.requires_ticket,
                        "capacity": z.capacity,
                        "polygon": [list(p) for p in z.polygon],
                        "centroid": list(centroid(z.polygon)),
                    }
                    for i, z in enumerate(DM.zones)
                ],
                "gates": [
                    {
                        "id": g.id,
                        "name": g.name,
                        "x": g.position[0],
                        "y": g.position[1],
                        "zone_id": g.zone_id,
                        "sensor_id": f"senzor-{g.id}",
                    }
                    for g in DM.gates
                ],
                "nodes": [
                    {"id": n.id, "kind": n.kind, "x": n.position[0], "y": n.position[1]}
                    for n in DM.nodes
                ],
                "paths": [
                    {
                        "id": p.id,
                        "from": p.from_id,
                        "to": p.to_id,
                        "type": p.type,
                        "width_m": p.width_m,
                        "length_m": round(DM.edge_length(p), 1),
                    }
                    for p in DM.paths
                ],
                "pois": POIS["pois"],
                "poi_categories": POIS["poi_categories"],
            },
            "lineup": LINEUP,
            "scenarios": [
                {"id": "seara-demo", "name": "Seara demo", "description": "Seara fixă."},
                {"id": "furtuna", "name": "Furtună", "description": "Evacuare la 22:00."},
            ],
            "scenario": "seara-demo",
            "settings": [{**s, "value": self.values[s["key"]]} for s in SETTINGS],
            "staff_roles": [
                {"id": "poarta", "name": "Poartă"},
                {"id": "securitate", "name": "Securitate"},
                {"id": "medical", "name": "Medical"},
            ],
            "challenges": CHALLENGES,
            "moments": MOMENTS,
            "run_uid": f"mock{self.run_id:028d}",
        }

    def zone_rows(self):
        counts = [0] * len(DM.zones)
        for a in self.agents:
            zi = self.zone_of(a)
            if zi != 255:
                counts[zi] += 1
        rows = []
        for z, c in zip(DM.zones, counts, strict=True):
            ph = round(c * 0.33)
            rows.append(
                {
                    "id": z.id,
                    "people": c,
                    "devices": round(c * 0.35),
                    "phone_devices": ph,
                    "estimate": round(ph / 0.35),
                    "capacity": self.zones[z.id]["capacity"],
                    "closed": self.zones[z.id]["closed"],
                    "pull": self.zones[z.id]["pull"],
                    "in_5m": random.randint(0, 20),
                    "out_5m": random.randint(0, 20),
                    "avg_dwell_s": 1200,
                    "phone_false": random.randint(0, 2),
                }
            )
        return rows

    def status(self, watch=None):
        zones = self.zone_rows()
        inside = len(self.agents)
        in_zones = sum(z["people"] for z in zones)
        tick = sum(1 for a in self.agents if a["flags"] & 1)
        now = next((p for p in LINEUP if p["start_t"] <= self.t < p["end_t"]), None)
        nxt = next((p for p in LINEUP if p["start_t"] > self.t), None)
        departed = 300
        return {
            "type": "status",
            "run_id": self.run_id,
            "t": self.t,
            "clock": {
                "running": self.running,
                "speed": self.speed,
                "effective_speed": self.speed * 0.99 if self.running else 0,
                "iso": "",
                "local": "",
                "finished": False,
            },
            "mode": self.mode,
            "totals": {
                "people": inside + departed + 100,
                "approaching": 100,
                "queued": 0,
                "inside": inside,
                "departed": departed,
                "no_show": 0,
                "ticket_inside": tick,
                "promenade_inside": inside - tick,
                "devices_inside": sum(1 for a in self.agents if a["flags"] & 2),
                "staff": sum(1 for a in self.agents if a["flags"] & 4),
                "puppets": sum(1 for a in self.agents if a["flags"] & 8),
                "walking": 0,
                "in_zones": in_zones,
                "lingering": inside - in_zones,
                "arrivals_5m": 30,
                "departures_5m": 4,
            },
            "zones": zones,
            "promenade": {"people": inside - in_zones, "devices": 0},
            "gates": [
                {
                    "id": g,
                    "open": s["open"],
                    "queue": random.randint(0, 40),
                    "lanes": s["lanes"],
                    "rate_per_min": 25 * s["lanes"],
                    "in_total": 500,
                    "out_total": 100,
                    "in_5m": 20,
                    "out_5m": 3,
                    "wait_s": 30,
                }
                for g, s in self.gates.items()
            ],
            "paths": [
                {
                    "id": p.id,
                    "n": 3,
                    "density": random.random() * 1.5,
                    "speed_factor": 1.0,
                    "closed": self.paths[p.id],
                }
                for p in DM.paths
            ],
            "now_playing": now,
            "next_up": nxt,
            "incidents": self.incidents,
            "publisher": {
                "enabled": bool(self.values["publish"]),
                "online": True,
                "queued": 0,
                "sent_events": 0,
                "sent_readings": 0,
                "errors": 0,
                "target": "",
            },
            "events": {
                "zone_enter": 10,
                "zone_exit": 4,
                "location": 900,
                "approach": 40,
                "sensor_readings": 12,
            },
            "consistency": {
                "ok": True,
                "checked_t": self.t,
                "checks": [
                    {
                        "id": "conservation",
                        "label": "Oameni: sosiți = înăuntru + plecați",
                        "ok": True,
                        "detail": f"{inside + departed + 100} = 100 + {inside} + {departed}",
                    },
                    {
                        "id": "zones",
                        "label": "Zone: suma ≤ înăuntru",
                        "ok": in_zones <= inside,
                        "detail": f"{in_zones} ≤ {inside}",
                    },
                ],
            },
            "watch": watch,
            "staffing": self.staffing(),
            "challenges": self.challenges,
            "agent": self.agent(),
        }

    def agent(self):
        """`status.agent` with every part present (PROTOCOL.md, „Agentul de operațiuni”)."""
        if not self.agent_on:
            return {"enabled": False}
        t = self.t
        return {
            "enabled": True,
            "run_uid": f"mock{self.run_id:028d}",
            "link": {
                "pictures_sent": int(t // 30),
                "last_picture_age_s": 0.4,
                "commands_applied": 1,
                "commands_refused": 1,
                "ok": True,
                "error": None,
            },
            "backend": {
                "mode": "autonomous",
                "status": "running",
                "available": True,
                "paused_reason": None,
            },
            "commands": [
                {
                    "seq": 2,
                    "t": 9060.0,
                    "issuer": "human",
                    "kind": "set_gate_lanes",
                    "text": "Poarta „poarta-x”: 3 culoare de bază: Poarta „poarta-x” nu există "
                    "în simulator.",
                    "status": "refused",
                    "code": "unknown_place",
                    "decision": None,
                },
                {
                    "seq": 1,
                    "t": 9030.0,
                    "issuer": "agent",
                    "kind": "set_gate_lanes",
                    "text": "Acces rapid Vest: 3 culoare de bază",
                    "status": "applied",
                    "code": None,
                    "decision": "5be1c0d2",
                },
            ],
            "score": {
                "now": {
                    "coverage": 0.86,
                    "needs_open": 2,
                    "staff_shortfall": 3,
                    "incidents_open": 1,
                },
                "live": mock_totals(t, 1.4),
                "baselines": {
                    "no_dispatcher": mock_totals(t, 0.0),
                    "dispatcher_only": mock_totals(t, 1.0),
                },
            },
        }

    def staff_fields(self, a):
        if not a.get("role"):
            return {}
        post = a["post"]
        return {
            "staff_role": a["role"],
            "at_post": a["staff_state"] == "post",
            "post": post.get("id") if post["kind"] in ("gate", "zone") else None,
            "pinned": a["pinned"],
            "need_id": None,
            "challenge_id": a["challenge"],
            "route": [[a["x"], a["y"]], list(a["target"])] if a["target"] else [],
            "activity": f"{a['label']}: {a['staff_state']}",
            "shift": {"posts": [{"t": 0, "text": f"Început de tură: {self.post_name(post)}"}]},
        }

    def inspect(self, target):
        kind, val = next(iter(target.items()))
        if kind == "agent":
            a = next((a for a in self.agents if a["id"] == val), None)
            if a is None:
                raise ValueError(f"agent necunoscut: {val}")
            z = DM.zone_at((a["x"], a["y"]))
            return {
                "kind": "agent",
                "id": a["id"],
                "role": "puppet" if a["flags"] & 8 else "staff" if a["flags"] & 4 else "visitor",
                "staff_role": a.get("role"),
                "label": a.get("label"),
                "ticket": bool(a["flags"] & 1),
                "app": bool(a["flags"] & 2),
                "device_id": "00000000-mock",
                "group_id": 300 + a["id"] % 50,
                "group_size": 3,
                "wave_id": None,
                "state": a["state"],
                "state_label": "merge",
                "zone_id": z.id if z else None,
                "dest": DM.zones[a["dest"]].id,
                "pos": [a["x"], a["y"]],
                "reported": [a["x"] + 5, a["y"] - 3] if a["flags"] & 2 else None,
                "gps_error_m": 5.8,
                "accuracy_m": 9,
                "speed_mps": 1.1,
                "profile": "punctual",
                "favorites": [{"artist_id": "nav", "name": "NAV", "start_t": 15000}],
                "arrived_t": 9000,
                "leave_t": 31000,
                "next_decision_t": self.t + 300,
                "activity": "Se plimbă (mock)",
                "route": [[a["x"], a["y"]], list(centroid(DM.zones[a["dest"]].polygon))],
                "phone": {
                    "zone_id": z.id if z else None,
                    "candidate_zone_id": None,
                    "candidate_since_t": None,
                    "in_perimeter": True,
                    "events_sent": 3,
                },
                "visits": [{"zone_id": "beraria", "enter_t": 9500, "exit_t": 11000}],
                "history": [{"t": 9000, "text": "A intrat pe la Acces rapid Vest"}],
                "manual": bool(a["flags"] & 32),
                **self.staff_fields(a),
            }
        if kind == "group":
            members = [a["id"] for a in self.agents if 300 + a["id"] % 50 == val][:6]
            return {
                "kind": "group",
                "id": val,
                "size": len(members),
                "ticket": True,
                "members": members,
                "activity": "Împreună (mock)",
                "favorites": [],
                "centroid": [280, 200],
                "spread_m": 12.0,
                "wave_id": None,
            }
        if kind == "wave":
            return {
                "kind": "wave",
                "id": val,
                "label": f"Val {val}",
                "created_t": self.t,
                "count": 10,
                "inside": 10,
                "departed": 0,
                "members_sample": [1, 2, 3],
                "by_zone": {"arena": 4, "promenade": 6},
            }
        if kind == "zone":
            row = next(r for r in self.zone_rows() if r["id"] == val)
            z = DM.zone(val)
            h = self.history
            return {
                **row,
                "kind": "zone",
                "name": z.name,
                "type": z.type,
                "requires_ticket": z.requires_ticket,
                "ticket_people": row["people"] // 2,
                "promenade_people": row["people"] - row["people"] // 2,
                "staff": 0,
                "by_state": {"walking": 3, "dwelling": row["people"] - 3},
                "top_next": [{"dest": "beraria", "n": 4}],
                "sample": [1, 2, 3],
                "visits_total": 100,
                "series": {
                    "step_s": 60,
                    "t0": 9000,
                    "people": h.get(f"zone:{val}", []),
                    "phone_devices": h.get(f"phone:{val}", []),
                },
            }
        if kind == "gate":
            row = next(r for r in self.status()["gates"] if r["id"] == val)
            return {
                **row,
                "kind": "gate",
                "name": DM.gate(val).name,
                "sensor_id": f"senzor-{val}",
                "staff": [],
                "queue_sample": [4, 5],
                "series": {
                    "step_s": 60,
                    "t0": 9000,
                    "in": [1, 2, 3],
                    "out": [0, 1, 0],
                    "queue": [3, 5, 2],
                },
            }
        if kind == "path":
            p = next(p for p in DM.paths if p.id == val)
            return {
                "id": val,
                "n": 3,
                "density": 0.2,
                "speed_factor": 1.0,
                "closed": self.paths[val],
                "kind": "path",
                "from": p.from_id,
                "to": p.to_id,
                "type": p.type,
                "width_m": p.width_m,
                "length_m": DM.edge_length(p),
                "sample": [1],
            }
        if kind == "region":
            x, y, r = val["x"], val["y"], val["r"]
            inside = [a for a in self.agents if math.hypot(a["x"] - x, a["y"] - y) <= r]
            return {
                "kind": "region",
                "x": x,
                "y": y,
                "r": r,
                "people": len(inside),
                "ticket": sum(1 for a in inside if a["flags"] & 1),
                "promenade": sum(1 for a in inside if not a["flags"] & 1),
                "devices": sum(1 for a in inside if a["flags"] & 2),
                "staff": 0,
                "by_state": {"walking": len(inside)},
                "by_zone": {"promenade": len(inside)},
                "sample": [a["id"] for a in inside[:20]],
            }
        raise ValueError(f"țintă necunoscută: {kind}")


class Server:
    def __init__(self, n: int, agent: bool = True) -> None:
        self.n = n
        self.agent = agent
        self.sim = Sim(n, agent=agent)
        self.clients: dict = {}

    async def handler(self, ws):
        client = {"fps": 10, "reported": False, "watch": None, "log_seq": 0}
        self.clients[ws] = client
        sender = None
        try:
            await ws.send(json.dumps(self.sim.hello()))
            await self.send_log(ws, client)
            await ws.send(json.dumps(self.sim.status()))
            sender = asyncio.create_task(self.frames(ws, client))
            async for raw in ws:
                await self.command(ws, client, raw)
        finally:
            if sender:
                sender.cancel()
            self.clients.pop(ws, None)

    async def send_log(self, ws, client):
        new = [e for e in self.sim.log if e["seq"] > client["log_seq"]][-200:]
        if new:
            client["log_seq"] = new[-1]["seq"]
            await ws.send(json.dumps({"type": "log", "entries": new}))

    def watch_for(self, client):
        if not client["watch"]:
            return None
        try:
            return {
                "type": "inspect",
                "target": client["watch"],
                "data": self.sim.inspect(client["watch"]),
            }
        except (ValueError, StopIteration, KeyError):
            return None

    async def frames(self, ws, client):
        while True:
            await ws.send(self.sim.frame(client["reported"]))
            await asyncio.sleep(1 / client["fps"])

    async def command(self, ws, client, raw):
        sim = self.sim
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        cmd, req = msg.get("cmd"), msg.get("req")
        reply, result = None, {}
        try:
            if cmd == "clock":
                sim.running = msg.get("running", sim.running)
                sim.speed = float(msg.get("speed", sim.speed))
            elif cmd == "step":
                sim.advance(float(msg["seconds"]))
            elif cmd == "set":
                sim.values[msg["key"]] = msg["value"]
                sim.add_log("info", "settings", f"{msg['key']} = {msg['value']}")
                await ws.send(json.dumps({"type": "settings", "values": sim.values}))
            elif cmd == "restart":
                self.sim = Sim(self.n, sim.run_id + 1, agent=self.agent)
                self.sim.values.update(msg.get("settings") or {})
                for other, c in self.clients.items():
                    c["log_seq"] = 0
                    c["watch"] = None
                    await other.send(json.dumps(self.sim.hello()))
                    await self.send_log(other, c)
                sim = self.sim
            elif cmd == "mode":
                sim.mode = msg["mode"]
                sim.add_log("info", "manual", f"Mod {sim.mode}")
            elif cmd == "wave":
                p = msg.get("at") or (lambda g: (g.position[0], g.position[1]))(
                    DM.gate(msg["gate"])
                )
                for _ in range(int(msg["count"])):
                    sim.add_agent((p[0] + random.gauss(0, 5), p[1] + random.gauss(0, 5)))
                sim.add_log("info", "wave", f"Val de {msg['count']} (mock)")
                result = {"wave_id": 1}
            elif cmd == "puppet":
                if msg["action"] == "add":
                    a = sim.add_agent(
                        tuple(msg["at"]), flags=8 | 2 | (1 if msg.get("ticket") else 0)
                    )
                    a["pinned"] = True
                    result = {"id": a["id"]}
                elif msg["action"] == "move":
                    a = next(a for a in sim.agents if a["id"] == msg["id"])
                    a["x"], a["y"] = msg["at"]
                elif msg["action"] == "remove":
                    sim.agents = [a for a in sim.agents if a["id"] != msg["id"]]
            elif cmd == "staff":
                action = msg["action"]
                if action == "add":
                    for _ in range(int(msg.get("count", 1))):
                        post = (
                            {"kind": "gate", "id": msg["gate"]}
                            if msg.get("gate")
                            else {"kind": "zone", "id": msg["zone"]}
                            if msg.get("zone")
                            else {"kind": "point", "at": msg["at"]}
                            if msg.get("at")
                            else {"kind": "patrol"}
                        )
                        sim.add_staff(msg["role"], sim.post_xy(post) or sim.random_point(), post)
                elif action == "dispatch":
                    post = (
                        {"kind": "gate", "id": msg["gate"]}
                        if msg.get("gate")
                        else {"kind": "zone", "id": msg["zone"]}
                        if msg.get("zone")
                        else {"kind": "point", "at": msg["at"]}
                    )
                    for a in sim.staff():
                        if a["id"] in msg["ids"]:
                            a.update(post=post, pinned=True, challenge=None)
                            sim.send(a, sim.post_xy(post), "moving")
                elif action == "release":
                    for a in sim.staff():
                        if a["id"] in msg["ids"]:
                            a["pinned"] = False
                elif action == "remove":
                    sim.agents = [a for a in sim.agents if a["id"] not in msg["ids"]]
                else:
                    raise ValueError(f"acțiune necunoscută: {action}")
            elif cmd == "challenge":
                result = {"challenge_id": sim.start_challenge(msg)}
            elif cmd == "challenge_clear":
                c = next(c for c in sim.challenges if c["id"] == msg["id"])
                sim.finish(c, "resolved")
            elif cmd == "gate":
                g = sim.gates[msg["id"]]
                g["open"] = msg.get("open", g["open"])
                g["lanes"] = msg.get("lanes", g["lanes"])
            elif cmd == "zone":
                z = sim.zones[msg["id"]]
                for k in ("closed", "capacity", "pull"):
                    if k in msg:
                        z[k] = msg[k]
            elif cmd == "path":
                sim.paths[msg["id"]] = bool(msg["closed"])
            elif cmd == "incident":
                if msg["kind"] == "clear":
                    sim.incidents = [i for i in sim.incidents if i["id"] != msg["id"]]
                else:
                    sim.incidents.append(
                        {
                            "id": len(sim.incidents) + 1,
                            "kind": msg["kind"],
                            "label": msg["kind"],
                            "until_t": sim.t + 600,
                        }
                    )
                    sim.add_log("warn", "incident", f"Incident {msg['kind']}")
            elif cmd == "direct":
                result = {"affected": 7}
            elif cmd == "inspect":
                reply = {
                    "type": "inspect",
                    "req": req,
                    "target": msg["target"],
                    "data": sim.inspect(msg["target"]),
                }
            elif cmd == "watch":
                client["watch"] = msg.get("target")
            elif cmd == "series":
                keys = msg.get("keys") or list(sim.history)
                reply = {
                    "type": "series",
                    "req": req,
                    "step_s": 60,
                    "t0": 9000,
                    "keys": list(sim.history),
                    "data": {k: sim.history.get(k, []) for k in keys},
                }
            elif cmd == "subscribe":
                client["fps"] = max(1, min(30, float(msg.get("fps", client["fps"]))))
                client["reported"] = bool(msg.get("reported", client["reported"]))
            else:
                raise ValueError(f"comandă necunoscută: {cmd}")
        except (KeyError, ValueError, StopIteration, TypeError) as error:
            await ws.send(json.dumps({"type": "error", "req": req, "message": str(error)}))
            return
        if cmd == "restart":
            return
        await ws.send(json.dumps(reply or {"type": "ok", "req": req, "result": result}))
        if reply is None:
            await ws.send(json.dumps(sim.status(self.watch_for(client))))

    async def ticker(self):
        last = asyncio.get_running_loop().time()
        acc = 0.0
        while True:
            await asyncio.sleep(0.1)
            now = asyncio.get_running_loop().time()
            dt, last = now - last, now
            if self.sim.running:
                self.sim.advance(dt * self.sim.speed)
            acc += dt
            if acc >= 1.0:
                acc = 0.0
                for ws, c in list(self.clients.items()):
                    try:
                        await ws.send(json.dumps(self.sim.status(self.watch_for(c))))
                        await self.send_log(ws, c)
                    except Exception:  # noqa: BLE001 - client went away
                        pass


def static(connection, request):
    path = request.path.split("?")[0]
    if path == "/ws":
        return None
    name = "index.html" if path in ("/", "") else path.lstrip("/")
    file = (UI_DIR / name).resolve()
    if UI_DIR not in file.parents or not file.is_file():
        return connection.respond(404, "not found\n")
    ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    if file.suffix == ".js":
        ctype = "text/javascript"
    body = file.read_bytes()
    headers = Headers(
        [
            ("Content-Type", f"{ctype}; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
        ]
    )
    return Response(200, "OK", headers, body)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--n", type=int, default=400)
    parser.add_argument(
        "--agent", choices=("on", "off"), default="on", help="status.agent: every part, or off"
    )
    args = parser.parse_args()
    server = Server(args.n, agent=args.agent == "on")
    asyncio.create_task(server.ticker())
    async with serve(
        server.handler, "127.0.0.1", args.port, process_request=static, max_size=2**22
    ):
        print(f"mock on http://127.0.0.1:{args.port}/")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
