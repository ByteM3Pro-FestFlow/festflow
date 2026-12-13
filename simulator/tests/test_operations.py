"""The operations picture (`operations.py`) and how the control room sends it to
`PUT /v1/simulation/operations` (task S1, „tabloul operațional”).

The picture is validated against `contracts/schemas/operations-update.schema.json`, the
standalone `OperationsUpdate` that `contracts/scripts/build.py` generates from
`contracts/openapi.yaml` (the contracts' CI keeps it up to date), so the `$ref`s are
already resolved. Its figures are checked against the engine's raw state, recomputed
here without the helpers of `operations.py`.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import jsonschema
import pytest

from festflow_sim import publisher as publisher_mod
from festflow_sim import server as server_mod
from festflow_sim.cli import main
from festflow_sim.engine.core import GONE, STAFF
from festflow_sim.engine.dispatch import ACTIVE, KEEP_ENDED_S
from festflow_sim.operations import (
    build_picture,
    clip,
    comparable,
    cut_baseline,
    free_by_role,
    load_baselines,
)
from festflow_sim.publisher import OPERATIONS_PATH, Publisher
from festflow_sim.score import TIMELINE_KEYS, TIMELINE_STEP_S, score_at, totals_now
from festflow_sim.server import ControlRoom
from test_engine import LINEUP, at, digest, make
from test_server import wait_for

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(
    (ROOT / "contracts" / "schemas" / "operations-update.schema.json").read_text("utf-8")
)
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker())
EVENT = LINEUP.event_id
ROLE = {"poarta": "gate", "securitate": "security", "medical": "medical"}
TOP_KEYS = {
    "event_id",
    "run_id",
    "as_of",
    "dispatcher",
    "gates",
    "posts",
    "incidents",
    "staff_pool",
    "stands",
    "closed_zone_ids",
    "closed_path_ids",
    "score",
}

# What the backend knows (its `_places` rule, `backend/festflow/services/operations.py`):
# gates are the event's sensor gates, zones the event's zones with the perimeter, stands the
# `poi` features of the demo map, alleys its `path` features.
_FEATURES = [
    f["properties"]
    for f in json.loads((ROOT / "map" / "demo-map.geojson").read_text("utf-8"))["features"]
]
KNOWN = {
    "gate": {p["gate_id"] for p in _FEATURES if p["kind"] == "sensor"},
    "zone": {p["id"] for p in _FEATURES if p["kind"] in ("zone", "perimeter")},
    "poi": {p["id"] for p in _FEATURES if p["kind"] == "poi"},
    "path": {p["id"] for p in _FEATURES if p["kind"] == "path"},
}
POIS = {p["id"] for p in json.loads((ROOT / "map" / "pois.json").read_text("utf-8"))}


def picture(e, run_id: str = "run-test", baselines: dict | None = None) -> dict:
    return build_picture(e, event_id=EVENT, run_id=run_id, baselines=baselines)


def invalid(p: dict) -> list[str]:
    return [
        f"{'/'.join(map(str, error.absolute_path)) or '.'}: {error.message[:160]}"
        for error in VALIDATOR.iter_errors(p)
    ]


def places(p: dict):
    """Every place the picture names, as `(where, kind, id)`: the backend's `_places`."""
    for i, gate in enumerate(p["gates"]):
        yield f"gates[{i}].gate_id", "gate", gate["gate_id"]
    for i, post in enumerate(p["posts"]):
        yield f"posts[{i}].place", post["place"]["kind"], post["place"]["id"]
    for i, incident in enumerate(p["incidents"]):
        if "place" in incident:
            yield f"incidents[{i}].place", incident["place"]["kind"], incident["place"]["id"]
    for i, stand in enumerate(p.get("stands") or []):
        yield f"stands[{i}].poi_id", "poi", stand["poi_id"]
    for i, zone_id in enumerate(p.get("closed_zone_ids") or []):
        yield f"closed_zone_ids[{i}]", "zone", zone_id
    for i, path_id in enumerate(p.get("closed_path_ids") or []):
        yield f"closed_path_ids[{i}]", "path", path_id


def unknown_places(p: dict) -> list[tuple[str, str, str]]:
    known = {**KNOWN, "incident": {i["id"] for i in p["incidents"]}}
    return [(w, k, i) for w, k, i in places(p) if i not in known[k]]


def strings(p: dict) -> list[str]:
    """Every free text copied from the engine: labels, details, incident texts."""
    out = []
    for post in p["posts"]:
        out += [post[k] for k in ("label", "detail") if k in post]
    for incident in p["incidents"]:
        out += [incident[k] for k in ("label", "text") if k in incident]
    return out


def numbers(text: str) -> set[int]:
    return {int(n) for n in re.findall(r"\d+", text)}


def unposted(a) -> bool:
    """Raw state: someone on patrol or at an unnamed point, serving neither an incident nor
    an alley. Recomputed from the agent, not from the picture's helpers."""
    if a.challenge is not None or (a.need or "").startswith("path:"):
        return False
    return a.post is None or a.post[0] == "point"


# ---------------------------------------------------------------------- one whole evening


@dataclass
class Evening:
    """`seara-provocari` as written, with a picture built every 30 simulated seconds, as
    the control room does, and every picture checked while the engine is at its time."""

    pictures: int = 0
    invalid: list = field(default_factory=list)
    unknown: list = field(default_factory=list)
    stale_incident_posts: list = field(default_factory=list)
    truth: list = field(default_factory=list)
    truth_instants: int = 0
    ground_truth: list = field(default_factory=list)
    bounds: list = field(default_factory=list)
    shapes: list = field(default_factory=list)
    baseline_cuts: list = field(default_factory=list)
    cuts: dict = field(default_factory=dict)
    gaps: dict = field(default_factory=dict)
    small_counts: list = field(default_factory=list)
    live_vs_stored: list = field(default_factory=list)
    seen_states: dict = field(default_factory=dict)
    engine_states: dict = field(default_factory=dict)
    at_2300: dict = field(default_factory=dict)
    patterns: set = field(default_factory=set)
    sizes_checked: set = field(default_factory=set)
    last: dict = field(default_factory=dict)


def check_truth(e, p: dict) -> list[str]:
    """Acceptance 2: every field against the engine's raw state."""
    problems = []
    # Gates, as the engine holds them.
    cum = e._cum[0]["gate_in"] if e._cum else [0] * len(e.gates)
    expected = []
    for i, g in sorted(enumerate(e.gates), key=lambda x: x[1].info.id):
        rate = e._rate_per_min(g)
        expected.append(
            {
                "gate_id": g.info.id,
                "name": g.info.name,
                "open": g.open,
                "lanes": g.lanes + g.staff,
                "base_lanes": g.lanes,
                "staff": g.staff,
                "queue": len(g.queue),
                "wait_seconds": round(len(g.queue) / rate * 60) if rate > 0 else 0,
                "entries_5m": g.in_total - cum[i],
            }
        )
    if p["gates"] != expected:
        problems.append(f"gates: {p['gates']} != {expected}")
    # Staff: totals, the posts plus the unposted, the pinned.
    staff = [a for a in e.agents if a.kind == STAFF and a.state != GONE]
    pool = {row["role"]: row for row in p["staff_pool"]}
    for role, name in ROLE.items():
        mine = [a for a in staff if a.role == role]
        in_posts = sum(
            r["present"] + r["en_route"]
            for post in p["posts"]
            for r in post["staff"]
            if r["role"] == name
        )
        loose = sum(1 for a in mine if unposted(a))
        if pool[name]["total"] != len(mine) or in_posts + loose != len(mine):
            problems.append(f"{name}: total {pool[name]['total']}, posts {in_posts} + {loose}")
        if pool[name]["pinned"] != sum(1 for a in mine if a.pinned):
            problems.append(f"{name}: pinned {pool[name]['pinned']}")
        if pool[name]["free"] + pool[name]["pinned"] > pool[name]["total"]:
            problems.append(f"{name}: free and pinned overlap")
    pinned_posts = sum(post["pinned"] for post in p["posts"])
    pinned_loose = sum(1 for a in staff if a.pinned and unposted(a))
    if pinned_posts + pinned_loose != sum(1 for a in staff if a.pinned):
        problems.append(f"pinned: {pinned_posts} + {pinned_loose}")
    # Rule 7 of the dispatcher: someone answering an incident beside a gate is not one of
    # its lanes. The picture puts them on the incident's row, never on the gate's, so the
    # gate rows hold exactly the gate's lanes, and the incident rows those answering.
    for g in e.gates:
        row = next(
            (
                r
                for r in p["posts"]
                if r["place"] == {"kind": "gate", "id": g.info.id, "name": g.info.name}
            ),
            None,
        )
        at_gate = [
            a
            for a in staff
            if a.at_post and a.post and a.post[0] == "gate" and a.post[1] == g.info.index
        ]
        answering = [a for a in at_gate if a.challenge is not None]
        if (row["present"] if row else 0) != g.staff or len(at_gate) != g.staff + len(answering):
            problems.append(f"{g.info.id}: row {row and row['present']}, lanes {g.staff}")
    for ch in e.challenges.values():
        if ch.kind in ("medical", "security") and ch.state in ACTIVE:
            row = next((r for r in p["posts"] if r["place"]["id"] == f"incident-{ch.id}"), None)
            here = sum(1 for sid in ch.responders if e.agents[sid].at_post)
            if row is None or row["present"] != here:
                problems.append(f"incident-{ch.id}: row {row and row['present']}, {here} there")
    # Incidents: every one the engine lists (ended ones for ten minutes), same state.
    shown = {i["id"]: i for i in p["incidents"]}
    listed = {
        f"incident-{ch.id}": ch.state
        for ch in e.challenges.values()
        if ch.resolved_t is None or e.t - ch.resolved_t <= KEEP_ENDED_S
    }
    if {k: v["state"] for k, v in shown.items()} != listed:
        problems.append(f"incidents: {sorted(shown)} != {sorted(listed)}")
    # Stands: one row per queue sensor, its open flag and its servers.
    closed = e._stand_closed()
    stands = [
        {"poi_id": poi.id, "open": not bool(closed[i]), "servers": int(e.q_servers[i])}
        for i, poi in enumerate(e.stands)
    ]
    if p["stands"] != stands:
        problems.append("stands differ")
    zones = [z.id for i, z in enumerate(e.world.zones) if e.zone_closed[i]]
    paths = [x.id for i, x in enumerate(e.world.edges) if e.edge_closed[i]]
    if p["closed_zone_ids"] != zones or p["closed_path_ids"] != paths:
        problems.append("closed zones or paths differ")
    return problems


@pytest.fixture(scope="module")
def evening() -> Evening:
    e = make("seara-provocari")
    baselines = load_baselines("seara-provocari")
    out = Evening()
    truth_at = {at("18:00") + k * 1800 for k in range(20)}
    raw = re.compile(r"\d+([.,]\d+)?")
    while e.t < e.end_t:
        e.run_until(min(e.end_t, e.t + 30))
        if e.t == at("23:00"):  # acceptance 6, before the picture of this instant
            out.at_2300 = {
                "digest": digest(e),
                "rng": e.rng.getstate(),
                "nprng": e.nprng.bit_generator.state,
                "score": e.staffing_status()["score"],
            }
        for ch in e.challenges.values():
            out.engine_states.setdefault(ch.id, set()).add(ch.state)
        p = picture(e, baselines=baselines)
        out.pictures += 1
        out.last = p
        where = e.local()
        out.invalid += [(where, x) for x in invalid(p)]
        out.unknown += [(where, x) for x in unknown_places(p)]
        if set(p) != TOP_KEYS:
            out.shapes.append((where, sorted(set(p) ^ TOP_KEYS)))
        active = {i["id"] for i in p["incidents"] if i["state"] in ACTIVE}
        for post in p["posts"]:
            if post["place"]["kind"] not in ("gate", "zone", "path", "incident"):
                out.shapes.append((where, post["place"]))
            if post["place"]["kind"] == "incident" and post["place"]["id"] not in active:
                out.stale_incident_posts.append((where, post["place"]["id"]))
        for incident in p["incidents"]:
            out.seen_states.setdefault(incident["id"], set()).add(incident["state"])
        # Acceptance 2, no ground truth: no detail on zones and alleys, and no number of
        # visitors in a zone in any of its texts.
        people = {z.id: e.zone_people[i] for i, z in enumerate(e.world.zones)}
        for post in p["posts"]:
            kind, place_id = post["place"]["kind"], post["place"]["id"]
            if kind in ("zone", "path") and "detail" in post:
                out.ground_truth.append((where, kind, post["detail"]))
            if kind == "zone":
                said = numbers(post.get("label", "")) | numbers(post["place"].get("name", ""))
                if people[place_id] in said:
                    out.ground_truth.append((where, place_id, post.get("label")))
        for incident in p["incidents"]:
            zone = incident.get("place", {})
            if (
                zone.get("kind") == "zone"
                and people[zone["id"]] >= 10
                and people[zone["id"]] in numbers(incident.get("text", ""))
            ):
                out.ground_truth.append((where, incident["id"], incident["text"]))
        # Nothing about visitors not yet arrived: no forecast at a gate, and no wave's or
        # crowd's size (taken from the engine's challenges, not from the strings).
        for post in p["posts"]:
            if "așteptate" in post.get("detail", ""):
                out.ground_truth.append((where, "forecast", post["detail"]))
        sizes = {
            f"incident-{ch.id}": len(ch.extra["members"])
            for ch in e.challenges.values()
            if ch.kind in ("gate_surge", "crowd")
        }
        for incident in p["incidents"]:
            if incident["id"] in sizes:
                said = numbers(incident["label"]) | numbers(incident.get("text", ""))
                if sizes[incident["id"]] in said:
                    out.ground_truth.append((where, incident["id"], incident["label"]))
                out.sizes_checked.add(incident["id"])
        for post in p["posts"]:
            if post["place"]["id"] in sizes and sizes[post["place"]["id"]] in numbers(
                post.get("label", "") + post["place"].get("name", "")
            ):
                out.ground_truth.append((where, post["place"]["id"], post.get("label")))
        for post in p["posts"]:
            if len(post.get("label", "")) > 120 or len(post.get("detail", "")) > 200:
                out.bounds.append((where, post))
        for incident in p["incidents"]:
            if len(incident["label"]) > 120 or len(incident.get("text", "")) > 200:
                out.bounds.append((where, incident))
        for text in strings(p):
            out.patterns.add(raw.sub("N", text))
        # Acceptance 3: baselines cut at the same instant; at a timeline point, exactly it.
        cut = p["score"].get("baselines")
        if cut is None:
            out.baseline_cuts.append((where, "missing"))
        else:
            for name, mode in (("no_dispatcher", "off"), ("dispatcher_only", "on")):
                out.cuts.setdefault(name, []).append((where, cut[name]))
                on_grid = e.t % TIMELINE_STEP_S == 0 and e.t >= TIMELINE_STEP_S
                if on_grid and cut[name] != mapped(score_at(baselines[mode], e.t)):
                    out.baseline_cuts.append((where, name, cut[name]))
            # How far the cut lags the live run, against the plain step (`score_at`).
            if TIMELINE_STEP_S <= e.t < baselines["on"]["timeline"]["last_t"]:
                left = mapped(score_at(baselines["on"], e.t))
                right = mapped(
                    score_at(baselines["on"], (e.t // TIMELINE_STEP_S + 1) * TIMELINE_STEP_S)
                )
                live = p["score"]["live"]
                for key in CONTINUOUS:
                    if all(key in x for x in (live, cut["dispatcher_only"], left, right)):
                        out.gaps.setdefault(key, []).append(
                            (
                                abs(live[key] - cut["dispatcher_only"][key]),
                                abs(live[key] - left[key]),
                                abs(right[key] - left[key]),
                                where,
                            )
                        )
        # No count of 1 to 9 visitors, live or in a baseline; one is left out only then.
        raw_live = totals_now(e)
        for block, values in (("live", p["score"]["live"]), *(cut or {}).items()):
            for key in VISITOR_COUNTS:
                if values.get(key) in range(1, 10):
                    out.small_counts.append((where, block, key, values[key]))
        for key in VISITOR_COUNTS:
            if (key in p["score"]["live"]) == (raw_live[key] in range(1, 10)):
                out.small_counts.append((where, "live", key, "left out wrongly"))
        if e.t % TIMELINE_STEP_S == 0:
            # The run is the scenario as written, with the dispatcher on: its own figures
            # are the stored `on` baseline's, so the pictures did not steer it.
            point = score_at(baselines["on"], e.t)
            if point is not None and p["score"]["live"] != mapped(point):
                out.live_vs_stored.append((where, p["score"]["live"], mapped(point)))
        if e.t in truth_at:
            out.truth_instants += 1
            out.truth += [(where, x) for x in check_truth(e, p)]
    return out


VISITOR_COUNTS = ("stand_served", "stand_abandoned", "entered")
# The interpolated figures of a baseline cut; all but `coverage_mean` only grow.
CONTINUOUS = (
    "coverage_mean",
    "uncovered_staff_minutes",
    "gate_queue_person_minutes",
    "stand_served",
    "stand_abandoned",
    "entered",
    "moves",
)
GROWING = (
    *CONTINUOUS[1:],
    "incidents_resolved",
    "incidents_failed",
    "max_gate_wait_seconds",
)
STEPPED = ("incidents_resolved", "incidents_failed", "max_gate_wait_seconds")
ZERO = {  # a run's start, before the first timeline point
    "coverage_mean": 1.0,
    "uncovered_staff_minutes": 0.0,
    "max_gate_wait_seconds": 0,
    "gate_queue_person_minutes": 0.0,
    "incidents_resolved": 0,
    "incidents_failed": 0,
    "stand_served": 0,
    "stand_abandoned": 0,
    "entered": 0,
    "moves": 0,
}


def mapped(point: dict) -> dict:
    """A timeline point with the contract's names, recomputed here: without a count of
    visitors from 1 to 9."""
    out = {
        "coverage_mean": point["coverage_mean"],
        "uncovered_staff_minutes": point["uncovered_staff_minutes"],
        "max_gate_wait_seconds": int(round(point["max_gate_wait_s"])),
        "gate_queue_person_minutes": point["gate_queue_person_minutes"],
        "incidents_resolved": point["incidents_resolved"],
        "incidents_failed": point["incidents_failed"],
        "stand_served": point["stand_served"],
        "stand_abandoned": point["stand_abandoned"],
        "entered": point["entered"],
        "moves": point["moves"],
    }
    if point["avg_response_s"] is not None:
        out["mean_response_seconds"] = int(round(point["avg_response_s"]))
    return {k: v for k, v in out.items() if k not in VISITOR_COUNTS or v not in range(1, 10)}


# ---------------------------------------------------------------------- 1. valid


def test_every_picture_of_a_whole_challenge_evening_is_valid(evening):
    assert evening.pictures == 1620  # 06:30 − 17:00, one every 30 simulated seconds
    assert evening.invalid == []
    assert evening.shapes == []
    assert evening.small_counts == []
    # Every challenge was in a picture within 30 s of starting and of ending, in every
    # state the engine gave it on the grid.
    assert len(evening.seen_states) == 7
    for cid, states in evening.engine_states.items():
        assert evening.seen_states[f"incident-{cid}"] >= states
    assert all(s & {"resolved", "failed"} for s in evening.seen_states.values())


@pytest.mark.parametrize("scenario", ["seara-mica", "teren-gol"])
def test_pictures_of_other_evenings_are_valid(scenario):
    e = make(scenario)
    p = picture(e)
    assert invalid(p) == [] and unknown_places(p) == []
    while e.t < e.end_t:
        e.run_until(min(e.end_t, e.t + 600))
        p = picture(e)
        assert invalid(p) == [], (e.local(), invalid(p)[:3])
        assert unknown_places(p) == [], e.local()
    if scenario == "teren-gol":
        # Nobody comes: only the gates' minimum staff, no zone, alley or incident.
        assert {post["place"]["kind"] for post in p["posts"]} == {"gate"}
        assert p["incidents"] == [] and p["score"]["live"]["entered"] == 0


# ---------------------------------------------------------------------- 2. truthful


def test_every_field_equals_the_engine_state(evening):
    assert evening.truth_instants == 20
    assert evening.truth == []


def test_free_staff_constructed_cases():
    def m(role, state="patrol", pinned=False, need=None, challenge=None):
        return {
            "role": role,
            "state": state,
            "pinned": pinned,
            "need_id": need,
            "challenge_id": challenge,
        }

    # All on patrol: all free.
    assert free_by_role([m("securitate"), m("securitate"), m("medical")], {}) == {
        "gate": 0,
        "security": 2,
        "medical": 1,
    }
    # A pinned patroller is not free.
    assert free_by_role([m("securitate", pinned=True), m("securitate")], {})["security"] == 1
    # A post that needs 2 and has 3 there has 1 free; the one walking there is not free.
    at_gate = [m("poarta", "post", need="gate:poarta-vest") for _ in range(3)]
    walking = [m("poarta", "moving", need="gate:poarta-vest")]
    assert free_by_role(at_gate + walking, {"gate:poarta-vest": 2})["gate"] == 1
    # The surplus is the role the need wants least: a guard at a gate goes first.
    mixed = at_gate[:2] + [m("securitate", "post", need="gate:poarta-vest")]
    assert free_by_role(mixed, {"gate:poarta-vest": 2}) == {"gate": 0, "security": 1, "medical": 0}
    # The pinned cover the need first; only someone not pinned can be surplus.
    pinned = [m("poarta", "post", pinned=True, need="gate:poarta-est") for _ in range(2)]
    one_more = [m("poarta", "post", need="gate:poarta-est")]
    assert free_by_role(pinned + one_more, {"gate:poarta-est": 2})["gate"] == 1
    assert free_by_role(pinned + one_more, {"gate:poarta-est": 3})["gate"] == 0
    # A post with no open need: everyone not pinned there is free (a medic at the stage).
    assert free_by_role([m("medical", "post")], {})["medical"] == 1
    assert free_by_role([m("securitate", "post", need="zone:arena")], {})["security"] == 1
    # Someone answering or working at an incident is not free.
    busy = [
        m("medical", "responding", need="challenge:1", challenge=1),
        m("medical", "working", need="challenge:1", challenge=1),
    ]
    assert free_by_role(busy, {"challenge:1": 2})["medical"] == 0
    # A role with nobody: a row of zeros.
    e = make("seara-mica", staff_medical=0)
    pool = {r["role"]: r for r in picture(e)["staff_pool"]}
    assert pool["medical"] == {"role": "medical", "total": 0, "free": 0, "pinned": 0}
    assert [r["role"] for r in picture(e)["staff_pool"]] == ["gate", "security", "medical"]


# ---------------------------------------------------------------------- 4. no single person


def test_no_row_describes_one_person(evening):
    assert evening.shapes == []  # every post is a gate, a zone, an alley or an incident
    e = make("seara-mica")
    e.run_until(at("18:00"))
    guard = next(a for a in e.staff_list if a.role == "securitate" and a.post is None)
    w = e.world
    quiet = next(
        i
        for i in range(w.ne)
        if w.zone_at(*w.edge_point(i, w.edge_len[i] / 2, 0.0, 0.0)) < 0
        and f"path:{w.edges[i].id}" not in e.needs
        and w.edge_len[i] > 40
    )
    x, y = w.edge_point(quiet, w.edge_len[quiet] / 2, 0.0, 0.0)
    before = picture(e)
    e.command({"cmd": "staff", "action": "dispatch", "ids": [guard.id], "at": [x, y]})
    e.run_until(e.t + 900)
    assert guard.at_post and guard.post[0] == "point" and guard.pinned
    after = picture(e)
    assert invalid(after) == []
    assert all(post["place"]["id"] != w.edges[quiet].id for post in after["posts"])
    security = {r["role"]: r for r in after["staff_pool"]}["security"]
    assert security["total"] == {r["role"]: r for r in before["staff_pool"]}["security"]["total"]
    assert security["pinned"] == 1
    in_posts = sum(
        r["present"] + r["en_route"]
        for post in after["posts"]
        for r in post["staff"]
        if r["role"] == "security"
    )
    assert in_posts == sum(1 for a in e.staff_list if a.role == "securitate" and not unposted(a))


# ---------------------------------------------------------------------- 5. no ground truth


def test_no_ground_truth_about_visitors(evening):
    assert evening.ground_truth == []
    assert len(evening.sizes_checked) == 2  # the evening's wave and crowd were checked
    assert any(p.startswith("coadă N, așteptare N min") for p in evening.patterns)
    assert not any("așteptate" in p for p in evening.patterns)
    assert {"Val la Acces rapid Vest", "Mulțime spre Scena centrală"} <= evening.patterns
    # A wave's and a crowd's progress is the share of their members who arrived: not sent.
    for pattern in evening.patterns:
        assert not re.search(r"au intrat N din N|N din N au ajuns|au intrat doar", pattern)


def test_score_is_the_only_block_from_the_simulation_truth(evening):
    p = evening.last
    assert set(p["score"]) == {"now", "live", "baselines"}
    # Nothing outside `score` and the gates' counts at a point is a count of visitors: the
    # posts and incidents only carry staff numbers, waits, queues and entries.
    assert all("detail" not in post for post in p["posts"] if post["place"]["kind"] != "gate")


# ---------------------------------------------------------------------- 6. text bounds


def test_texts_stay_within_their_bounds(evening):
    assert evening.bounds == []
    assert clip("x" * 300, 120) == "x" * 119 + "…" and clip("scurt", 120) == "scurt"
    e = make("seara-provocari")
    e.run_until(at("18:00"))
    e.command({"cmd": "challenge", "kind": "medical", "zone": "arena", "severity": 2})
    ch = max(e.challenges.values(), key=lambda c: c.id)
    ch.label = "Urgență medicală la o scenă cu un nume foarte lung " * 8  # constructed
    e.run_until(e.t + 30)  # the need takes the label at the next dispatch cycle
    p = picture(e)
    assert invalid(p) == []
    incident = next(i for i in p["incidents"] if i["id"] == f"incident-{ch.id}")
    post = next(r for r in p["posts"] if r["place"]["id"] == f"incident-{ch.id}")
    assert len(incident["label"]) <= 120 and incident["label"].endswith("…")
    assert len(post["label"]) <= 120 and post["label"].endswith("…")
    assert len(post["place"]["name"]) <= 80 and post["place"]["name"].endswith("…")
    assert len(incident.get("text", "")) <= 200


# ---------------------------------------------------------------------- 7. score


def test_baselines_only_for_a_comparable_run(evening):
    assert evening.baseline_cuts == []
    assert evening.live_vs_stored == []
    stored = load_baselines("seara-provocari")
    e = make("seara-provocari")
    assert comparable(e)
    p = picture(e, baselines=stored)
    assert p["score"]["baselines"] == {"no_dispatcher": ZERO, "dispatcher_only": ZERO}
    e.command({"cmd": "set", "key": "walk_speed", "value": 1.3})  # live: still comparable
    assert "baselines" in picture(e, baselines=stored)["score"]
    for other in ({"people": 5000}, {"seed": 13}, {"staff_security": 10}):
        e = make("seara-provocari", **other)
        assert not comparable(e)
        assert "baselines" not in picture(e, baselines=stored)["score"], other
    assert load_baselines("seara-mica") is None  # a scenario without stored baselines
    assert "baselines" not in picture(make("seara-mica"))["score"]


def test_live_score_is_the_timeline_at_the_same_instant(evening):
    live = evening.last["score"]["live"]
    stored = load_baselines("seara-provocari")["on"]
    assert live == mapped(score_at(stored, 48600.0))
    assert set(TIMELINE_KEYS) == {
        "uncovered_staff_minutes",
        "max_gate_wait_s",
        "moves",
        "gate_queue_person_minutes",
        # Already inside `gate_queue_person_minutes`; the picture does not send it apart.
        "gate_diverted_person_minutes",
        "incidents_resolved",
        "incidents_failed",
        "avg_response_s",
        "stand_served",
        "stand_abandoned",
        "entered",
        "coverage_mean",
    }


def timeline_points(result: dict) -> list[tuple[float, dict]]:
    """The stored timeline as `(t, point)`, read here without `operations.py`."""
    tl = result["timeline"]
    n = len(tl["data"][tl["keys"][0]])
    return [
        (
            min(float(tl["t0"] + i * tl["step_s"]), float(tl["last_t"])),
            {k: tl["data"][k][i] for k in tl["keys"]},
        )
        for i in range(n)
    ]


@pytest.mark.parametrize("mode", ["off", "on"])
def test_a_baseline_cut_at_a_timeline_point_is_that_point(evening, mode):
    stored = load_baselines("seara-provocari")[mode]
    points = timeline_points(stored)
    assert len(points) == 81
    for t, point in points:
        assert cut_baseline(stored, t) == mapped(point), t
    # After the last point, the last point; before the first, the run's start.
    assert cut_baseline(stored, points[-1][0] + 3600) == mapped(points[-1][1])
    assert cut_baseline(stored, 0.0) == ZERO
    # In the evening's pictures, every one on the 600-second grid.
    assert evening.baseline_cuts == []


MIDWAY_ROUNDING = {
    "coverage_mean": 0.0005,
    "uncovered_staff_minutes": 0.05,
    "gate_queue_person_minutes": 0.05,
}


@pytest.mark.parametrize("mode", ["off", "on"])
def test_a_baseline_cut_midway_is_the_mean_of_the_two_points(mode):
    stored = load_baselines("seara-provocari")[mode]
    points = [(0.0, None), *timeline_points(stored)]
    checked = 0
    for (t0, a), (t1, b) in zip(points, points[1:], strict=False):
        left = ZERO if a is None else mapped(a)
        raw_left = ZERO if a is None else mapped_raw(a)
        raw_right = mapped_raw(b)
        cut = cut_baseline(stored, (t0 + t1) / 2)
        for key in CONTINUOUS:
            mean = (raw_left[key] + raw_right[key]) / 2
            if key not in cut:  # a count of 1 to 9 visitors, left out
                assert key in VISITOR_COUNTS and round(mean) in range(1, 10), (t0, key)
                continue
            # Within rounding: integers to the nearest, the rest to their decimals.
            tolerance = MIDWAY_ROUNDING.get(key, 0.5)
            assert abs(cut[key] - mean) <= tolerance + 1e-9, (t0, key, cut[key], mean)
            checked += 1
        for key in STEPPED:
            assert cut[key] == left[key], (t0, key)
        assert cut.get("mean_response_seconds") == left.get("mean_response_seconds")
    assert checked >= 80 * len(CONTINUOUS) - 10


def mapped_raw(point: dict) -> dict:
    """`mapped` without leaving out the small visitor counts."""
    return {
        **mapped(point),
        **{key: point[key] for key in VISITOR_COUNTS},
    }


def test_cut_every_30_seconds_never_goes_down(evening):
    for name, cuts in evening.cuts.items():
        assert len(cuts) == evening.pictures
        last: dict = {}
        for where, cut in cuts:
            for key in GROWING:
                if key in cut:  # a small visitor count is left out, not zero
                    assert cut[key] >= last.get(key, 0), (name, where, key)
                    last[key] = cut[key]
        assert set(last) == set(GROWING)


# The largest difference, over the challenge evening cut every 30 simulated seconds,
# between the live run (the scenario as written, the dispatcher on) and its own stored
# `dispatcher_only` baseline cut at the same instant: measured, rounded up a little. The
# old cut, the last point at or before the instant, lagged by up to a whole interval:
# 0.013, 17.5, 1279.0, 877, 643, 1067 and 7. Two peaks stay, where the evening jumps
# rather than bends: the wave at the Vest gate (19:30, 900 visitors in five minutes) for
# the queue's person-minutes, and the crowd of 21:40, whose 1 200 visitors are counted as
# entered all at once on the 21:40 point, so the line from 21:30 runs ahead of the live
# count for the whole interval (`entered`).
CUT_BOUND = {
    "coverage_mean": 0.01,
    "uncovered_staff_minutes": 8.0,
    "gate_queue_person_minutes": 520.0,
    "stand_served": 45,
    "stand_abandoned": 35,
    "entered": 1150,
    "moves": 5,
}


def test_the_cut_follows_a_live_run_within_one_intervals_curvature(evening):
    assert set(evening.gaps) == set(CONTINUOUS)
    for key, rows in evening.gaps.items():
        interpolated = [r[0] for r in rows]
        step = [r[1] for r in rows]
        assert len(rows) > 1500, key
        assert max(interpolated) <= CUT_BOUND[key], (key, max(interpolated))
        # On average, at most half of what the plain step lags behind (a little more for
        # `coverage_mean`, a running mean that does not only grow: 0.52 of it).
        assert sum(interpolated) <= sum(step) * (0.6 if key == "coverage_mean" else 0.5), key
        if key != "coverage_mean":  # a growing figure: never more than its interval grows
            assert all(gap <= growth + 1e-9 for gap, _, growth, _ in rows), key


def test_counts_of_1_to_9_visitors_are_left_out():
    # Constructed instants: a timeline whose first point has a few visitors.
    result = {
        "timeline": {
            "t0": 600,
            "step_s": 600,
            "last_t": 1200.0,
            "keys": list(TIMELINE_KEYS),
            "data": {
                **{k: [0, 0] for k in TIMELINE_KEYS},
                "coverage_mean": [1.0, 1.0],
                "avg_response_s": [None, None],
                "entered": [9, 40],
                "stand_served": [10, 12],
                "stand_abandoned": [0, 1],
            },
        }
    }
    assert cut_baseline(result, 0.0) == ZERO  # zeros are sent
    at_300 = cut_baseline(result, 300.0)  # entered 4.5 -> 4, served 5: left out
    assert "entered" not in at_300 and "stand_served" not in at_300
    assert at_300["stand_abandoned"] == 0
    at_600 = cut_baseline(result, 600.0)
    assert "entered" not in at_600 and at_600["stand_served"] == 10
    at_1200 = cut_baseline(result, 1200.0)
    assert at_1200["entered"] == 40 and at_1200["stand_served"] == 12
    assert "stand_abandoned" not in at_1200
    # The first visitors of a real evening: live and in the baselines, left out until 10.
    stored = load_baselines("seara-provocari")
    e = make("seara-provocari")
    seen = {"live": 0, "baseline": 0}
    while e.t < 900:
        e.run_until(e.t + 5)
        score = picture(e, baselines=stored)["score"]
        raw = totals_now(e)
        assert ("entered" in score["live"]) == (raw["entered"] not in range(1, 10)), e.t
        seen["live"] += raw["entered"] in range(1, 10)
        for cut in score["baselines"].values():
            assert all(cut.get(k) not in range(1, 10) for k in VISITOR_COUNTS), e.t
            seen["baseline"] += "entered" not in cut
    assert seen["live"] > 0 and seen["baseline"] > 0


def test_score_now_counts_places_short_even_with_those_on_the_way():
    e = make("seara-provocari")
    e.run_until(at("20:45") + 30)  # the medical emergency in the Arena: medics walking
    p = picture(e)
    now = p["score"]["now"]
    assert now["needs_open"] == sum(1 for r in p["posts"] if r["shortfall"] > 0)
    assert now["staff_shortfall"] == sum(r["shortfall"] for r in p["posts"])
    assert now["incidents_open"] == sum(1 for i in p["incidents"] if i["state"] in ACTIVE)
    assert now["coverage"] == e.staffing_status()["score"]["coverage"]


# ---------------------------------------------------------------------- 8. does not steer


def test_building_pictures_does_not_change_the_evening(evening):
    plain = make("seara-provocari")
    plain.run_until(at("23:00"))
    assert evening.at_2300["digest"] == digest(plain)
    assert evening.at_2300["rng"] == plain.rng.getstate()
    assert evening.at_2300["nprng"] == plain.nprng.bit_generator.state
    assert evening.at_2300["score"] == plain.staffing_status()["score"]


# ---------------------------------------------------------------------- 11. known places


def test_every_place_named_is_known_to_the_backend(evening):
    assert evening.unknown == []
    assert evening.stale_incident_posts == []
    assert KNOWN["gate"] >= {"poarta-vest", "poarta-est", "poarta-arena"}
    e = make("seara-mica")
    sensors = e.stands_hello()
    assert {s["id"].removeprefix("senzor-") for s in sensors} <= POIS  # a stand is its POI
    assert all(s["id"] == f"senzor-{s['poi_id']}" for s in sensors)


# ---------------------------------------------------------------------- sending


class OpsApi:
    """A fake API: 204 for the operations picture (or `ops_status`), 200 for the rest. It
    notes every operations call, with the real time it arrived and its answer."""

    def __init__(self):
        self.ops: list[tuple[float, int, dict]] = []
        self.paths: list[str] = []
        self.ops_status = 204
        self.ops_message = "posts[0].place: poarta poarta-x nu există în harta evenimentului."
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, status: int, payload: dict | None) -> None:
                body = json.dumps(payload).encode() if payload is not None else b""
                self.send_response(status)
                if body:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_GET(self):  # noqa: N802
                self._send(200, {"puppets": []})

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                outer.paths.append(self.path)
                if self.path != OPERATIONS_PATH:
                    self._send(200, {"accepted": 0, "duplicates": 0, "rejected": []})
                    return
                status = outer.ops_status
                outer.ops.append((time.monotonic(), status, body))
                if status == 204:
                    self._send(204, None)
                elif status == 422:
                    self._send(422, {"code": "invalid", "message": outer.ops_message})
                else:
                    self._send(status, {"code": "x", "message": "nu acum"} if status else None)

            do_POST = do_PUT = _handle  # noqa: N815

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def received(self) -> list[dict]:
        return [body for _, status, body in list(self.ops) if status == 204]


def stub(as_of: str, run_id: str = "r") -> dict:
    return {"event_id": EVENT, "run_id": run_id, "as_of": as_of}


def iso(k: int) -> str:
    return f"2025-07-12T15:{k // 60:02d}:{k % 60:02d}Z"


class Offers:
    """Records the engine time of every picture the control room hands over."""

    def __init__(self, room: ControlRoom):
        self.t: list[float] = []
        self.pictures: list[dict] = []
        original = room.publisher.offer_operations

        def offer(p):
            self.t.append(room.engine.t)
            self.pictures.append(p)
            original(p)

        room.publisher.offer_operations = offer


def quiet_publisher(**kwargs) -> Publisher:
    """Operations on, but nothing ever leaves: it waits for a start that never comes."""
    return Publisher(
        "http://127.0.0.1:9", "tok", EVENT, wait_for_start=True, operations=True, **kwargs
    )


@pytest.mark.parametrize("speed,ticks", [(1.0, 3600), (72.0, 300), (3600.0, 40)])
def test_pictures_follow_the_simulated_30_second_grid(speed, ticks, monkeypatch):
    monkeypatch.setattr(server_mod, "OPERATIONS_EVERY_WALL_S", 1e9)  # the grid only
    monkeypatch.setattr(server_mod, "STEP_BUDGET_S", 60.0)  # every tick reaches its target
    publisher = quiet_publisher()
    room = ControlRoom("seara-mica", publisher)
    offers = Offers(room)
    room.speed = speed
    room.running = True
    crossings = 0
    for _ in range(ticks):
        before = room.engine.t
        room.advance(1 / 30)
        crossings += int(room.engine.t // 30) - int(before // 30)
    publisher.close()
    t = offers.t
    assert t and all(b > a for a, b in zip(t, t[1:], strict=False))
    # One picture each time a multiple of 30 was crossed, at the engine's time then.
    assert [int(x // 30) for x in t] == sorted({int(x // 30) for x in t})
    assert len(t) <= crossings
    if speed / 30 < 30:  # never two multiples in one tick: one picture per multiple
        assert len(t) == crossings and all(x % 30 < speed / 30 * 1.01 for x in t)
    else:  # several multiples in one advance: one picture, fewer than the grid points
        assert len(t) < crossings
    assert all(invalid(p) == [] for p in offers.pictures[-3:])


def test_at_most_two_a_second_and_the_newest_wins():
    api = OpsApi()
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0, operations=True)
    offered = []
    started = time.monotonic()
    k = 0
    while time.monotonic() - started < 3.0:
        k += 1
        offered.append(stub(iso(k)))
        publisher.offer_operations(offered[-1])
        time.sleep(0.02)
    assert wait_for(lambda: api.received() and api.received()[-1] == offered[-1], seconds=5.0)
    publisher.close()
    times = [t for t, status, _ in api.ops]
    assert len(times) < len(offered) / 4  # far fewer than offered
    assert all(b - a >= 0.45 for a, b in zip(times, times[1:], strict=False))  # 2 a second
    assert publisher.stats()["sent_operations"] == len(api.received())
    sent = [b["as_of"] for b in api.received()]
    assert sent == sorted(sent)  # an older one never follows a newer one


def test_a_new_run_a_command_and_a_restart_each_send_a_picture():
    api = OpsApi()
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0, operations=True)
    room = ControlRoom("seara-provocari", publisher)
    first_run = room.run_uid
    assert room.hello()["run_uid"] == first_run and len(first_run) == 32
    assert wait_for(lambda: len(api.received()) == 1)
    p = api.received()[0]
    assert p["run_id"] == first_run and p["as_of"] == room.engine.iso(0) and invalid(p) == []
    assert "baselines" in p["score"]  # the scenario as written has stored baselines
    room.handle(None, {"cmd": "gate", "id": "poarta-est", "open": False})
    assert wait_for(
        lambda: any(
            g["gate_id"] == "poarta-est" and not g["open"]
            for g in (api.received() or [{}])[-1].get("gates", [])
        )
    )
    room.handle(None, {"cmd": "restart", "settings": {"seed": 13}})
    assert room.run_uid != first_run
    assert wait_for(lambda: api.received()[-1]["run_id"] == room.run_uid)
    p = api.received()[-1]
    assert "baselines" not in p["score"]  # another seed: not comparable any more
    assert all(g["open"] for g in p["gates"])
    status = room.status()["publisher"]
    assert status["operations_enabled"] and status["sent_operations"] == len(api.received())
    publisher.close()


def test_every_20_real_seconds_while_the_clock_stands():
    room = ControlRoom("seara-mica", quiet_publisher())
    offers = Offers(room)
    assert not room.running
    room.offer_operations(now=1000.0)
    assert room.operations_due(now=1019.9) is False
    assert room.operations_due(now=1020.0) is True
    assert room.operations_due(now=1030.0) is False
    assert room.operations_due(now=1040.0) is True
    assert offers.t == [0.0, 0.0, 0.0]  # the clock stands: the same instant, sent again
    room.publisher.close()


def test_an_api_without_the_endpoint_is_told_once_and_asked_again(monkeypatch, capsys):
    monkeypatch.setattr(publisher_mod, "OPERATIONS_MISSING_RETRY_S", 3.0)
    api = OpsApi()
    api.ops_status = 404
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0, operations=True)
    publisher.offer_operations(stub(iso(1)))
    publisher.offer([{"device_id": "d"}], [{"id": "e-0"}], [{"id": "r-0"}])
    assert wait_for(lambda: publisher.stats()["sent_events"] == 1 and api.ops)
    for k in range(1, 4):  # the rest keeps leaving
        publisher.offer_operations(stub(iso(1 + k)))
        publisher.offer([], [{"id": f"e-{k}"}], [])
        assert wait_for(lambda k=k: publisher.stats()["sent_events"] == k + 1, seconds=2.0)
    stats = publisher.stats()
    assert stats["online"] and stats["errors"] == 1 and stats["sent_operations"] == 0
    assert OPERATIONS_PATH in stats["last_error"] and "404" in stats["last_error"]
    assert len(api.ops) == 1  # not once per pass
    api.ops_status = 204
    assert wait_for(lambda: publisher.stats()["sent_operations"] == 1, seconds=8.0)
    publisher.close()
    assert api.received() == [stub(iso(4))]  # the newest
    said = [line for line in capsys.readouterr().out.splitlines() if "404" in line]
    assert len(said) == 1 and "tabloul operațional" in said[0]


def test_a_refused_picture_is_logged_and_dropped():
    api = OpsApi()
    api.ops_status = 422
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0, operations=True)
    room = ControlRoom("seara-mica", publisher)
    assert wait_for(lambda: publisher.stats()["rejected"] == 1)
    time.sleep(1.2)
    assert len(api.ops) == 1  # never sent again
    assert room.pull_operations_errors() == 1
    entry = room.engine.log_entries[-1]
    assert entry["level"] == "error" and entry["kind"] == "operations"
    assert api.ops_message in entry["text"]
    assert api.ops_message in publisher.stats()["last_error"]
    api.ops_status = 204
    room.offer_operations()  # the next picture goes as usual
    assert wait_for(lambda: len(api.received()) == 1)
    publisher.close()


def test_an_unreachable_api_keeps_only_the_newest():
    api = OpsApi()
    api.ops_status = 503
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0, operations=True)
    publisher.offer_operations(stub(iso(1)))
    assert wait_for(lambda: api.ops and not publisher.stats()["online"])
    for k in range(2, 7):
        publisher.offer_operations(stub(iso(k)))
    assert not publisher.stats()["online"]
    api.ops_status = 204
    assert wait_for(lambda: api.received(), seconds=15.0)
    time.sleep(0.6)
    publisher.close()
    assert api.received() == [stub(iso(6))]


def test_pictures_keep_flowing_during_a_simulated_outage():
    api = OpsApi()
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0, operations=True)
    room = ControlRoom("seara-mica", publisher)
    room.handle(None, {"cmd": "step", "seconds": 3600})
    room.handle(None, {"cmd": "incident", "kind": "network_outage", "duration_s": 900})
    room.handle(None, {"cmd": "step", "seconds": 300})
    assert room.engine.network_down
    outage = room.engine.iso()
    assert wait_for(lambda: api.received() and api.received()[-1]["as_of"] == outage)
    publisher.close()


# ---------------------------------------------------------------------- 10. flag off


def test_without_the_flag_nothing_is_built_or_sent(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("no picture without --operations")

    monkeypatch.setattr(server_mod, "build_picture", boom)
    api = OpsApi()
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0)
    room = ControlRoom("seara-provocari", publisher)
    room.handle(None, {"cmd": "step", "seconds": 1800})
    room.handle(None, {"cmd": "gate", "id": "poarta-est", "lanes": 3})
    room.handle(None, {"cmd": "step", "seconds": 1800})
    assert room.operations_due(now=1e9) is False
    room.running = True
    room.advance(0.5)
    room.running = False
    assert wait_for(lambda: publisher.stats()["sent_devices"] > 0)
    time.sleep(0.6)
    publisher.close()
    status = room.status()["publisher"]
    assert status["operations_enabled"] is False and status["sent_operations"] == 0
    assert OPERATIONS_PATH not in api.paths
    plain = make("seara-provocari")
    plain.run_until(1800)
    plain.command({"cmd": "gate", "id": "poarta-est", "lanes": 3})
    plain.run_until(room.engine.t)
    assert digest(plain) == digest(room.engine)


def test_the_flag_needs_publish(capsys):
    assert main(["run", "--operations", "--port", "8791"]) == 2
    assert "--publish" in capsys.readouterr().err
    assert Publisher("", "", EVENT, operations=True).operations_enabled is False


def test_run_id_never_comes_from_an_engine_generator(monkeypatch):
    room = ControlRoom("seara-mica", quiet_publisher())
    state = room.engine.rng.getstate(), room.engine.nprng.bit_generator.state
    uids = {room.run_uid}
    for _ in range(3):
        room.handle(None, {"cmd": "restart"})
        uids.add(room.run_uid)
    assert len(uids) == 4
    # Same seed, same generators: the name of the run is not drawn from them.
    assert (room.engine.rng.getstate(), room.engine.nprng.bit_generator.state) == state
    room.publisher.close()


# ---------------------------------------------------------------------- 12. a real backend

URL = os.environ.get("FESTFLOW_API_URL", "").rstrip("/")
TOKEN = os.environ.get("FESTFLOW_API_TOKEN", "")


@pytest.mark.skipif(not (URL and TOKEN), reason="cere FESTFLOW_API_URL și FESTFLOW_API_TOKEN")
@pytest.mark.skipif(
    bool(URL) and urllib.parse.urlsplit(URL).hostname not in {"127.0.0.1", "localhost", "::1"},
    reason="trimite un tablou pe API, deci rulează doar pe un backend local",
)
def test_a_picture_reaches_a_real_backend():
    e = make("seara-provocari")
    e.run_until(at("21:00"))
    p = picture(e, run_id=f"test-{time.time_ns()}", baselines=load_baselines("seara-provocari"))
    publisher = Publisher(URL, TOKEN, EVENT, timeout=10.0, operations=True)
    publisher.offer_operations(p)
    assert wait_for(lambda: publisher.stats()["sent_operations"] == 1, seconds=20.0), (
        publisher.stats()["last_error"]
    )
    publisher.close()
    request = urllib.request.Request(
        f"{URL}/v1/events/{EVENT}/operations", headers={"Authorization": f"Bearer {TOKEN}"}
    )
    with urllib.request.urlopen(request, timeout=10.0) as response:
        stored = json.loads(response.read())
    assert stored["run_id"] == p["run_id"] and stored["simulated"] is True
    for key in ("gates", "posts", "incidents", "staff_pool", "stands", "score"):
        assert stored[key] == p[key], key
