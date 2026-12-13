"""The operations picture: what a real operations centre would know right now, built from
the engine and sent to the API with `PUT /v1/simulation/operations` (`OperationsUpdate`
in `contracts/openapi.yaml`).

`build_picture` only reads the engine: it never moves anyone, never draws from a
generator and never writes to the log, so a run with pictures is the same evening as one
without (`tests/test_operations.py`). It reads the engine's own read-outs
(`staffing_status`, `challenges_status`, `queues_status`, the gate rows of `status`) and
a few plain attributes (closed zones and alleys, the post of an incident on an alley).
`engine.status()` itself is not called: it also runs the consistency checks, which write
to the log when one fails.

What is deliberately left out: anything the simulation knows about visitors that a real
operations centre would not, such as how many people are in a zone (the engine's text of
a zone need says it), how many of a wave or a crowd have arrived (the engine's text and
progress of those incidents say it), how many the scenario sends (their labels) and the
dispatcher's forecast of who is on the way (its text of a gate need). Staff appear only
as numbers per place and role, and someone standing at an unnamed point or on patrol only
in `staff_pool`. The one exception, named as such by the contract, is `score`.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path

from .engine import settings as settings_mod
from .engine.dispatch import KEEP_ENDED_S, MAX_GATE_STAFF
from .score import baseline_path, totals_now

ROLES = ("gate", "security", "medical")  # the contract's `StaffRole`, in this order
ROLE_OF = {"poarta": "gate", "securitate": "security", "medical": "medical"}
# Who covers a standing need first, as in the dispatcher (`Need.roles`).
NEED_ROLES = {
    "gate": ("poarta", "securitate"),
    "zone": ("securitate", "poarta"),
    "path": ("securitate", "poarta"),
}
ACTIVE = ("open", "responding", "working")
AT_POST = ("post", "working")  # `staffing_status()["staff"][].state` of someone arrived
EN_ROUTE = ("moving", "responding")
LABEL_MAX, DETAIL_MAX, TEXT_MAX, NAME_MAX = 120, 200, 200, 80
PLACE_ORDER = {"gate": 0, "incident": 1, "path": 2, "poi": 3, "zone": 4}
# The engine's text of a failed wave says how many of its members got in: ground truth.
_WAVE_SHORT = re.compile(r"^după (\d+) min au intrat doar \d+$")


def clip(text: str, limit: int) -> str:
    """At most `limit` characters; a cut text ends with an ellipsis."""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------------- staff


def place_of(member: dict) -> tuple[str, str] | None:
    """The named place a staff member (a row of `staffing_status()["staff"]`) is at or
    heading to: an incident they answer, the alley they steward, their gate or zone. None
    for patrol and for an unnamed point: those are counted only in `staff_pool`."""
    if member.get("challenge_id") is not None:
        return ("incident", f"incident-{member['challenge_id']}")
    need = member.get("need_id") or ""
    if need.startswith("path:"):
        return ("path", need[5:])
    post = member["post"]
    if post["kind"] in ("gate", "zone"):
        return (post["kind"], post["id"])
    return None


def need_id_of(kind: str, place_id: str) -> str:
    """The engine's id of the need a place has, if it has one."""
    if kind == "incident":
        return f"challenge:{place_id.removeprefix('incident-')}"
    return f"{kind}:{place_id}"


def free_by_role(staff: list[dict], required: dict[str, int]) -> dict[str, int]:
    """Staff who could be sent somewhere now without uncovering anything, per role.

    `staff` are rows of `staffing_status()["staff"]` (`role`, `state`, `pinned`,
    `need_id`, `challenge_id`); `required` is how many each open need asks for, by need
    id. Free are those not pinned and not answering an incident who are on patrol, or
    stand (arrived) at a post beyond what its need asks for. At a post, the ones who cover
    the need are counted first: the pinned, then the roles the need prefers; the rest are
    the surplus. Someone at a post with no open need (a medic at their stage, a guard at a
    zone that needs nobody now) is surplus. Someone still walking is never free.
    """
    free = dict.fromkeys(ROLES, 0)
    by_need: dict[str | None, list[dict]] = {}
    for m in staff:
        if m.get("challenge_id") is not None:
            continue
        if m["state"] == "patrol":
            if not m["pinned"]:
                free[ROLE_OF[m["role"]]] += 1
        elif m["state"] == "post":
            by_need.setdefault(m.get("need_id"), []).append(m)
    for need_id, here in by_need.items():
        asked = required.get(need_id, 0) if need_id else 0
        prefer = NEED_ROLES.get((need_id or "").partition(":")[0], ())
        here.sort(
            key=lambda m: (
                not m["pinned"],
                prefer.index(m["role"]) if m["role"] in prefer else len(prefer),
            )
        )
        for m in here[asked:]:
            if not m["pinned"]:
                free[ROLE_OF[m["role"]]] += 1
    return free


def _staff_pool(staff: list[dict], required: dict[str, int]) -> list[dict]:
    free = free_by_role(staff, required)
    rows = []
    for role in ROLES:
        mine = [m for m in staff if ROLE_OF[m["role"]] == role]
        rows.append(
            {
                "role": role,
                "total": len(mine),
                "free": free[role],
                "pinned": sum(1 for m in mine if m["pinned"]),
            }
        )
    return rows


# ---------------------------------------------------------------------- places


def _names(engine) -> dict[tuple[str, str], str]:
    w = engine.world
    names = {("gate", g.info.id): g.info.name for g in engine.gates}
    names.update({("zone", z.id): z.name for z in w.zones})
    return names


def _place(kind: str, place_id: str, names: dict, name: str | None = None) -> dict:
    place = {"kind": kind, "id": place_id}
    shown = name if name is not None else names.get((kind, place_id))
    if shown:
        place["name"] = clip(shown, NAME_MAX)
    return place


def _open_needs(staffing: dict, active: set[str]) -> dict[tuple[str, str], dict]:
    """The engine's needs by place. The needs are those of the last dispatch cycle, so an
    incident that ended since may still have one for up to 30 simulated seconds: it is
    left out, as nobody is needed there any more."""
    needs = {}
    for need in staffing["needs"]:
        if need["kind"] in ("gate", "zone", "path"):
            key = (need["kind"], need["ref"])
        else:  # an incident answered on the spot: medical or security
            key = ("incident", f"incident-{need['id'].partition(':')[2]}")
            if key[1] not in active:
                continue
        needs[key] = need
    return needs


def gate_detail(gate: dict) -> str:
    """The figures behind a gate's need, from the gate's own row (`GateOperations`): only
    counts at the gate, like a sensor's. Built here, not cut from the engine's text, which
    also carries the dispatcher's forecast of who is on the way (the simulation's knowledge
    of visitors not yet arrived)."""
    return (
        f"coadă {gate['queue']}, așteptare {gate['wait_seconds'] / 60:.1f} min, "
        f"intrări {gate['entries_5m']} în 5 min"
    )


def _posts(
    engine, staffing: dict, needs: dict, names: dict, labels: dict[str, str], gates: dict
) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = {key: [] for key in needs}
    for member in staffing["staff"]:
        key = place_of(member)
        if key is not None:
            groups.setdefault(key, []).append(member)
    rows = []
    for key, members in groups.items():
        kind, place_id = key
        need = needs.get(key)
        serving = need_id_of(kind, place_id)
        # `present` and `en_route` count those who cover the place's need, as the engine
        # does; `staff` shows everyone there, so a medic waiting at their stage is seen.
        mine = [m for m in members if m.get("need_id") == serving]
        present = sum(1 for m in mine if m["state"] in AT_POST)
        en_route = sum(1 for m in mine if m["state"] in EN_ROUTE)
        required = need["required"] if need else 0
        by_role = []
        for role in ROLES:
            of_role = [m for m in members if ROLE_OF[m["role"]] == role]
            if of_role:
                by_role.append(
                    {
                        "role": role,
                        "present": sum(1 for m in of_role if m["state"] in AT_POST),
                        "en_route": sum(1 for m in of_role if m["state"] in EN_ROUTE),
                    }
                )
        row = {
            "place": _place(kind, place_id, names, labels.get(place_id)),
            "required": required,
            "present": present,
            "en_route": en_route,
            "pinned": sum(1 for m in members if m["pinned"]),
            "shortfall": max(0, required - present - en_route),
            "severity": float(need["severity"]) if need else 0.0,
            "staff": by_role,
        }
        if need:
            row["label"] = clip(labels.get(place_id, need["label"]), LABEL_MAX)
            row["since"] = engine.iso(need["since_t"])
            # Only at a gate: queue, wait and entries are counts at a point, like a sensor.
            # A zone's text says how many visitors are in it, which is the simulation's
            # ground truth; an alley's, how dense the crowd on it is.
            if kind == "gate" and place_id in gates:
                row["detail"] = clip(gate_detail(gates[place_id]), DETAIL_MAX)
        rows.append(row)
    rows.sort(key=lambda r: (-r["severity"], PLACE_ORDER[r["place"]["kind"]], r["place"]["id"]))
    return rows


# ---------------------------------------------------------------------- incidents


def _incident_place(engine, item: dict, names: dict) -> dict | None:
    if "gate_id" in item:
        return _place("gate", item["gate_id"], names)
    if "zone_id" in item:
        return _place("zone", item["zone_id"], names)
    challenge = engine.challenges.get(item["id"])
    post = challenge.post if challenge is not None else None
    if post is not None and post[0] == "point":  # on the promenade: the alley it lies on
        return _place("path", engine.world.edges[post[1]].id, names)
    return None


def incident_label(item: dict, names: dict) -> str:
    """The engine's label, except for a wave and a crowd: theirs ends with how many
    visitors the scenario sends („: 900 oameni”), which no operations centre knows. Those
    are said with the place only, built here from the map's names."""
    if item["kind"] == "gate_surge" and "gate_id" in item:
        return f"Val la {names.get(('gate', item['gate_id']), item['gate_id'])}"
    if item["kind"] == "crowd" and "zone_id" in item:
        return f"Mulțime spre {names.get(('zone', item['zone_id']), item['zone_id'])}"
    return item["label"]


def _incident_text(item: dict, gates: dict[str, dict]) -> str:
    """The engine's text, except where it carries the truth about visitors: how many of
    a wave got in, how many of a crowd reached the zone. Those are said with what the
    operations centre measures instead: the gate's queue and wait, the guards there."""
    text = item["text"]
    if item["state"] in ACTIVE:
        if item["kind"] == "gate_surge":
            gate = gates.get(item.get("gate_id", ""))
            measured = (
                f"coadă {gate['queue']}, așteptare {gate['wait_seconds'] / 60:.1f} min"
                if gate
                else ""
            )
            if text.startswith("sosesc de la "):  # announced, still on the way
                return f"{text.partition(';')[0]}; {measured}" if measured else text
            return measured
        if item["kind"] == "crowd":
            return f"securitate {item['present']} din {item['required']}"
        return text
    if item["kind"] == "gate_surge":
        short = _WAVE_SHORT.match(text)
        if short:
            return f"după {short.group(1)} min nu intraseră toți"
    return text


def _incidents(engine, challenges: list[dict], names: dict, gates: dict) -> list[dict]:
    out = []
    for item in challenges:
        if item["resolved_t"] is not None and engine.t - item["resolved_t"] > KEEP_ENDED_S:
            continue
        row = {
            "id": f"incident-{item['id']}",
            "kind": item["kind"],
            "label": clip(incident_label(item, names), LABEL_MAX),
            "state": item["state"],
            "opened_at": engine.iso(item["started_t"]),
            "required": int(item["required"]),
            "present": int(item["present"]),
            "responding": len(item["responders"]),
        }
        place = _incident_place(engine, item, names)
        if place is not None:
            row["place"] = place
        # A failed gate's end is when it reopens, not a time by which someone must come.
        if item["kind"] != "gate_failure":
            row["deadline_at"] = engine.iso(item["deadline_t"])
        if item["resolved_t"] is not None:
            row["resolved_at"] = engine.iso(item["resolved_t"])
        # The progress of a wave or a crowd is the share of its members who arrived.
        if item["state"] == "working" and item["kind"] not in ("gate_surge", "crowd"):
            row["progress"] = min(1.0, max(0.0, float(item["progress"])))
        text = _incident_text(item, gates)
        if text:
            row["text"] = clip(text, TEXT_MAX)
        out.append(row)
    return out


# ---------------------------------------------------------------------- score


# Counts of visitors in `ScoreTotals`: the project never lets a figure about fewer than
# 10 visitors leave the simulator's own page, so a value from 1 to 9 is left out (the
# contract makes all three optional). 0 and 10 or more are sent.
VISITOR_COUNTS = ("stand_served", "stand_abandoned", "entered")
SMALL_GROUP = range(1, 10)


def _totals(values: dict) -> dict:
    """A timeline point (`score.TIMELINE_KEYS`) with the contract's names (`ScoreTotals`),
    without a visitor count from 1 to 9."""
    out = {
        "coverage_mean": float(values["coverage_mean"]),
        "uncovered_staff_minutes": float(values["uncovered_staff_minutes"]),
        "max_gate_wait_seconds": int(round(values["max_gate_wait_s"])),
        "gate_queue_person_minutes": float(values["gate_queue_person_minutes"]),
        "incidents_resolved": int(values["incidents_resolved"]),
        "incidents_failed": int(values["incidents_failed"]),
        "stand_served": int(values["stand_served"]),
        "stand_abandoned": int(values["stand_abandoned"]),
        "entered": int(values["entered"]),
        "moves": int(values["moves"]),
    }
    if values["avg_response_s"] is not None:
        out["mean_response_seconds"] = int(round(values["avg_response_s"]))
    for key in VISITOR_COUNTS:
        if out[key] in SMALL_GROUP:
            del out[key]
    return out


# How a stored baseline is cut at any instant (`cut_baseline`). The timeline has a point
# every 600 simulated seconds; between two points, the figures that grow continuously are
# interpolated, so that a live run is not compared with a baseline up to ten minutes old.
INTERPOLATED = {  # timeline key -> decimals (0: an integer)
    "coverage_mean": 3,
    "uncovered_staff_minutes": 1,
    "gate_queue_person_minutes": 1,
    "stand_served": 0,
    "stand_abandoned": 0,
    "entered": 0,
    "moves": 0,
}
# The figures that change by events keep the last point at or before the instant.
STEPPED = ("incidents_resolved", "incidents_failed", "max_gate_wait_s", "avg_response_s")
START = {
    **dict.fromkeys(INTERPOLATED, 0),
    "coverage_mean": 1.0,
    "incidents_resolved": 0,
    "incidents_failed": 0,
    "max_gate_wait_s": 0,
    "avg_response_s": None,
}  # the run's start, before the first point


def cut_baseline(result: dict, t: float) -> dict:
    """A stored score (`score.score`) cut at `t`, with the contract's names. The figures
    that grow continuously are interpolated linearly between the two timeline points
    around `t` (from the start, with `coverage_mean` 1, before the first point); those
    that change by events are the last point at or before `t`. After the last point, the
    last point. At a timeline point, exactly that point."""
    timeline = result["timeline"]
    keys, data = timeline["keys"], timeline["data"]
    step, t0, last_t = timeline["step_s"], timeline["t0"], timeline["last_t"]
    n = len(data[keys[0]]) if keys else 0
    times = [min(float(t0 + i * step), float(last_t)) for i in range(n)]
    points = [{k: data[k][i] for k in keys} for i in range(n)]
    before = max((i for i, ti in enumerate(times) if ti <= t), default=None)
    left_t, left = (0.0, START) if before is None else (times[before], points[before])
    after = 0 if before is None else before + 1
    values = dict(left)
    if after < n and times[after] > left_t:
        share = (t - left_t) / (times[after] - left_t)
        right = points[after]
        for key, decimals in INTERPOLATED.items():
            value = left[key] + (right[key] - left[key]) * share
            values[key] = round(value) if decimals == 0 else round(value, decimals)
    return _totals(values)


@cache
def _read_baselines(off: Path, on: Path, stamp: tuple) -> dict:
    return {
        "off": json.loads(off.read_text(encoding="utf-8")),
        "on": json.loads(on.read_text(encoding="utf-8")),
    }


def load_baselines(scenario_id: str) -> dict | None:
    """The stored baselines of a scenario, `{"off": score, "on": score}`, or None when
    one of the two files is missing."""
    off, on = baseline_path(scenario_id, False), baseline_path(scenario_id, True)
    if not (off.is_file() and on.is_file()):
        return None
    return _read_baselines(off, on, (off.stat().st_mtime_ns, on.stat().st_mtime_ns))


def comparable(engine) -> bool:
    """Whether this run is the scenario as written: every setting that only applies at a
    restart (population, seed, shares, staff numbers) is the scenario's own. Settings
    changed during the run and commands do not count: that is what is being compared."""
    if engine.scenario is None:
        return False
    own = settings_mod.defaults()
    own.update(engine.scenario.settings)
    for spec in settings_mod.SPECS:
        if spec["live"]:
            continue
        key = spec["key"]
        if settings_mod.coerce(key, own[key]) != settings_mod.coerce(key, engine.s[key]):
            return False
    return True


def _score(engine, staffing: dict, posts: list[dict], baselines: dict | None) -> dict:
    st = staffing["score"]
    out = {
        "now": {
            "coverage": float(st["coverage"]),
            # The contract counts a place as open when even those on the way do not cover
            # it, so both figures come from the posts' shortfall, not the engine's score.
            "needs_open": sum(1 for p in posts if p["shortfall"] > 0),
            "staff_shortfall": sum(p["shortfall"] for p in posts),
            "incidents_open": int(st["challenges_open"]),
        },
        "live": _totals(totals_now(engine)),
    }
    if baselines is not None and comparable(engine):
        out["baselines"] = {
            "no_dispatcher": cut_baseline(baselines["off"], engine.t),
            "dispatcher_only": cut_baseline(baselines["on"], engine.t),
        }
    return out


# ---------------------------------------------------------------------- the picture


def build_picture(engine, *, event_id: str, run_id: str, baselines: dict | None = None) -> dict:
    """The operations picture at the engine's current time, valid against
    `OperationsUpdate`. `baselines` are the scenario's stored baselines
    (`load_baselines`); they are cut at this instant, and only for a comparable run."""
    s = engine.s
    w = engine.world
    names = _names(engine)
    staffing = engine.staffing_status()
    challenges = engine.challenges_status()
    gate_rows = sorted(engine._gate_rows(), key=lambda g: g["id"])
    gates = [
        {
            "gate_id": g["id"],
            "name": clip(names[("gate", g["id"])], NAME_MAX),
            "open": bool(g["open"]),
            "lanes": int(g["lanes"]),
            "base_lanes": int(g["base_lanes"]),
            "staff": int(g["staff"]),
            "queue": int(g["queue"]),
            "wait_seconds": int(g["wait_s"]),
            "entries_5m": int(g["in_5m"]),
        }
        for g in gate_rows
    ]
    labels = {f"incident-{c['id']}": incident_label(c, names) for c in challenges}
    active = {f"incident-{c['id']}" for c in challenges if c["state"] in ACTIVE}
    needs = _open_needs(staffing, active)
    by_gate = {g["gate_id"]: g for g in gates}
    posts = _posts(engine, staffing, needs, names, labels, by_gate)
    required = {n["id"]: n["required"] for n in needs.values()}
    sensors = engine.stands_hello()
    rows = engine.queues_status()["rows"]
    return {
        "event_id": event_id,
        "run_id": run_id,
        "as_of": engine.iso(),
        "dispatcher": {
            "enabled": bool(s["dispatcher"]),
            "gate_target_wait_seconds": int(s["disp_gate_wait_s"]),
            "gate_lane_rate_per_minute": float(s["gate_rate"]),
            "gate_min_staff": int(s["disp_gate_min"]),
            "gate_max_staff": MAX_GATE_STAFF,
        },
        "gates": gates,
        "posts": posts,
        "incidents": _incidents(engine, challenges, names, by_gate),
        "staff_pool": _staff_pool(staffing["staff"], required),
        "stands": [
            {
                "poi_id": spec["id"].removeprefix("senzor-"),
                "open": bool(row[7]),
                "servers": int(row[6]),
            }
            for spec, row in zip(sensors, rows, strict=True)
        ],
        "closed_zone_ids": [z.id for zi, z in enumerate(w.zones) if engine.zone_closed[zi]],
        "closed_path_ids": [e.id for ei, e in enumerate(w.edges) if engine.edge_closed[ei]],
        "score": _score(engine, staffing, posts, baselines),
    }
