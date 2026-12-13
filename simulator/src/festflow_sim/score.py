"""The score of one evening, run headless: `festflow-sim score`.

The same evening is meant to be scored in several modes (dispatcher off, dispatcher on,
later an agent's commands replayed) and the scores compared side by side. There is no
single combined number on purpose: any weighting would be arbitrary.

How an evening is run (`run_evening`): the world, lineup and scenario are built as the
control room builds them, without events for the API. The clock advances on a fixed grid
of 60 simulated seconds up to `until_t` (default: the end of the run, 06:30), so nothing
depends on the machine. Scripted commands `(t, command)` are applied at their simulated
time, between grid points (a command may be a callable that reads the engine at `t` and
returns the commands to apply); one the engine refuses is recorded under `refused` and the
run goes on. At each grid point the samples are taken: every challenge the engine still lists
(it forgets an ended one after ten simulated minutes), every 600 s a timeline point, every
30 simulated minutes the failed `error` checks of `check_consistency()`, and at `until_t`
the engine's whole status. Reading these does not change the evening (`tests/test_score.py`).

Definitions of the figures (`score`, format 1); times in seconds, shares rounded to three
decimals, minutes and seconds to one:

- `people.total`: everyone the evening knows of (`status.totals.people`); `entered`:
  cumulative site entries, gates and direct spawns (`Engine.arrivals`); `no_show`:
  `status.totals.no_show`; `peak_inside`: the maximum of the `inside` series.
- `staff.total`: staff on the map at the start of the run; `at_end`: at `until_t`.
  `coverage_mean`: the mean of the per-minute `coverage` series over the evening, the
  points from 18:00 included to closing time (06:00) excluded, 720 for a whole evening;
  1.0 before 18:00. `uncovered_staff_minutes`, `moves`: the engine's cumulative values.
- `gates.by_gate[<gate>]`: `entered` is the gate's `in_total`; `queue_person_minutes` the
  sum over simulated minutes of the people queuing there (`queue:<gate>` series), for the
  site entrances and the Arena gate alike; `peak_queue` the maximum of that series.
  `gates.diverted_person_minutes` is the engine's `gate_diverted_person_minutes`: the
  minutes lost walking round to another entrance by everyone sent round by a closed one.
  `gates.queue_person_minutes` is the total over gates plus those diverted minutes: from
  the visitor's side, walking round a closed gate is time lost at the entrance exactly
  like queuing. `gates.max_wait_s` is the engine's cumulative value.
- `incidents`: `resolved`, `failed`, `cleared`, `avg_response_s` are the engine's
  counters (`avg_response_s` is null until someone has answered a challenge). `list`
  comes from the samples, ordered by `started_t` then `id`, with each challenge's last
  known state; a challenge the operator closed by hand ends `resolved`
  with the text "închisă de operator" in the engine (PROTOCOL.md) and is listed as
  `cleared`. The counts in `list` by final state must agree with the counters; a mismatch
  is reported under `consistency.failed` with the id `incidents`.
- `stands`: only stands where a line is served (`mode: "queue"`: drink, food, toilet,
  shop). `served`, `abandoned` are cumulative; `abandoned_share` = abandoned / (served +
  abandoned). `by_kind` per category, with the longest wait seen; `by_zone` sums the
  per-stand rows by the stand's `zone_id` (the perimeter id on the promenade) and category.
- `zones.over_capacity_minutes`: the minutes (series points) in which any zone's people
  exceeded its capacity at the end of the run; `peak`: the maximum of each `zone:<id>`.
- `consistency.failed`: every failed `error` check seen at a 30-minute sample or at the
  end, as `{"t", "id", "detail"}`. Any entry makes the command exit with status 1.
- `refused`: the scripted commands not applied, `{"t", "command", "message"}`.
- `timeline`: the cumulative figures every 600 simulated seconds from t = 600 up to the
  last multiple of 600 at or before `until_t`, plus a point at `until_t` when it is not a
  multiple; `last_t` is the time of the last point. Each key is defined exactly as the
  final figure it follows (`final_figures`), at that instant, so the last point equals
  the score: `coverage_mean` is the mean from 18:00 up to that instant (capped at closing,
  1.0 before 18:00), `avg_response_s` the engine's mean at that instant; all the others
  are cumulative since the start of the run. `score_at` reads the point at or before t.
"""

from __future__ import annotations

import copy
import json
from collections import deque
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from .cli_paths import MAP_DIR, SOURCE_NAME
from .demo_map import load_source
from .engine import CommandError, Engine, World, load_lineup, load_scenario
from .engine.scenario import SIM_DIR

FORMAT = 1
GRID_S = 60  # simulated seconds between two samples
TIMELINE_STEP_S = 600
CONSISTENCY_EVERY_S = 1800
EVENING_T = 3600.0  # 18:00, one hour after the simulated clock starts
CLEARED_TEXT = "închisă de operator"  # PROTOCOL.md, `challenge_clear`
BASELINE_DIR = SIM_DIR / "baselines"
TIMELINE_KEYS = (
    "uncovered_staff_minutes",
    "max_gate_wait_s",
    "moves",
    "gate_queue_person_minutes",
    "gate_diverted_person_minutes",
    "incidents_resolved",
    "incidents_failed",
    "avg_response_s",
    "stand_served",
    "stand_abandoned",
    "entered",
    "coverage_mean",
)
CHALLENGE_FIELDS = ("id", "kind", "label", "state", "started_t", "resolved_t", "response_s")


@dataclass
class Samples:
    """What the run read from the engine while it went; `score` needs nothing else."""

    scenario: str
    overrides: dict
    until_t: float
    staff_start: int = 0
    challenges: dict[int, dict] = field(default_factory=dict)
    timeline: list[dict] = field(default_factory=list)
    consistency_failed: list[dict] = field(default_factory=list)
    refused: list[dict] = field(default_factory=list)
    final: dict = field(default_factory=dict)


@cache
def _world() -> World:
    return World(load_source(MAP_DIR / SOURCE_NAME))


def build_engine(scenario_id: str, overrides: dict | None = None) -> Engine:
    """The engine of a new run, as the control room builds it, without API events."""
    return Engine(_world(), load_lineup(), load_scenario(scenario_id), overrides, emit=False)


def _failed_checks(consistency: dict, t: float) -> list[dict]:
    return [
        {"t": round(float(t), 1), "id": c["id"], "detail": c["detail"]}
        for c in consistency["checks"]
        if not c["ok"] and c["severity"] == "error"
    ]


def _seconds(value) -> float | None:
    return None if value is None else round(float(value), 1)


def _queue_kinds(sensors: dict) -> list[dict]:
    return [k for k in sensors["kinds"] if k["mode"] == "queue"]


def _counters(engine: Engine) -> dict:
    """The engine's cumulative counters of a timeline point, read at the engine's time."""
    st = engine.staffing_status()["score"]
    kinds = _queue_kinds(engine.queues_status())
    return {
        "uncovered_staff_minutes": round(float(st["uncovered_staff_minutes"]), 1),
        "max_gate_wait_s": round(float(st["max_gate_wait_s"]), 1),
        "moves": st["moves"],
        "gate_diverted_person_minutes": round(float(st["gate_diverted_person_minutes"]), 1),
        "incidents_resolved": st["challenges_resolved"],
        "incidents_failed": st["challenges_failed"],
        "avg_response_s": _seconds(st["avg_response_s"]),
        "stand_served": sum(k["served"] for k in kinds),
        "stand_abandoned": sum(k["abandoned"] for k in kinds),
        "entered": engine.arrivals,
    }


def _coverage_mean(series: dict, t: float, closing_t: float) -> float:
    """The mean of the per-minute `coverage` series from 18:00 up to `t`, capped at
    closing; 1.0 before 18:00."""
    points = [
        v
        for i, v in enumerate(series.get("coverage", []))
        if EVENING_T <= GRID_S * (i + 1) <= t and GRID_S * (i + 1) < closing_t
    ]
    return round(sum(points) / len(points), 3) if points else 1.0


def _queue_minutes(series: dict, gate_id: str, t: float) -> float:
    """People × minutes at one gate's queue up to `t`."""
    return round(float(sum(_upto(series.get(f"queue:{gate_id}", []), t))), 1)


def totals_now(engine: Engine) -> dict:
    """The figures of a timeline point (`TIMELINE_KEYS`) for a live engine at its current
    time, computed by the same code as the timeline: at a grid point of a headless run it
    equals that point (`tests/test_score.py`). Reading it does not change the evening."""
    t = engine.t
    series = engine.series(None)["data"]
    counters = _counters(engine)
    return {
        **counters,
        # Queue minutes plus the minutes lost walking round a closed gate, as in the timeline.
        "gate_queue_person_minutes": round(
            sum(_queue_minutes(series, g.info.id, t) for g in engine.gates)
            + counters["gate_diverted_person_minutes"],
            1,
        ),
        "coverage_mean": _coverage_mean(series, t, engine.closing_t),
    }


def _sample(engine: Engine, samples: Samples, t: float) -> None:
    for item in engine.challenges_status():
        view = {key: item[key] for key in CHALLENGE_FIELDS}
        view["text"] = item["text"]
        for key in ("zone_id", "gate_id"):
            if key in item:
                view[key] = item[key]
        samples.challenges[item["id"]] = view
    end = t >= samples.until_t
    if t % TIMELINE_STEP_S == 0 or end:
        samples.timeline.append({"t": float(t), **_counters(engine)})
    if end:
        samples.final = engine.status()  # includes the last consistency check
        samples.consistency_failed += _failed_checks(samples.final["consistency"], t)
    elif t % CONSISTENCY_EVERY_S == 0:
        samples.consistency_failed += _failed_checks(engine.check_consistency(), t)


def run_evening(
    scenario_id: str,
    overrides: dict | None = None,
    *,
    until_t: float | None = None,
    script: list[tuple[float, dict]] | None = None,
) -> tuple[Engine, Samples]:
    """Run one evening headless on the 60-second grid, applying `script` on the way.

    `script` is a list of `(t, command)` with `t` non-decreasing (else ValueError), applied
    in list order: the clock runs to `t`, then the command is applied with
    `engine.command`. A command is a dict, or a callable `f(engine) -> dict | list[dict] |
    None`, called once at `t`, whose dicts are applied in order (None or [] applies
    nothing). A callable must only read the engine, never change it: everything it does
    to the evening goes through the commands it returns. A command the engine refuses is
    recorded in `Samples.refused` (`t`, the refused dict, the message) and the run goes
    on; one after `until_t` is never applied and is recorded there as well. An exception
    raised by a callable is not caught: it stops the run, since a callable is test code
    and a bug in it must not be hidden.
    """
    items = list(script or [])
    for (a, _), (b, _) in zip(items, items[1:], strict=False):
        if float(b) < float(a):
            raise ValueError(f"script: comanda de la t={b:g} vine după una de la t={a:g}")
    engine = build_engine(scenario_id, overrides)
    until = float(engine.end_t if until_t is None else until_t)
    if not 0 < until <= engine.end_t:
        raise ValueError(f"until_t trebuie să fie între 0 și {engine.end_t:g}")
    samples = Samples(scenario_id, dict(overrides or {}), until)
    samples.staff_start = len(engine.staffing_status()["staff"])
    pending = deque(items)
    k = 0
    while engine.t < until:
        k += 1
        t = min(until, float(k * GRID_S))
        while pending and float(pending[0][0]) <= t:
            at, command = pending.popleft()
            engine.run_until(max(float(at), engine.t))
            _apply(engine, samples, command)
        engine.run_until(t)
        _sample(engine, samples, t)
    for at, command in pending:  # after the end of the run: never applied
        shown = command if isinstance(command, dict) else getattr(command, "__name__", "?")
        samples.refused.append(
            {"t": round(float(at), 1), "command": shown, "message": "după ora de oprire"}
        )
    return engine, samples


def _apply(engine: Engine, samples: Samples, command) -> None:
    if callable(command):
        made = command(engine)
        commands = [] if made is None else [made] if isinstance(made, dict) else list(made)
    else:
        commands = [command]
    for c in commands:
        try:
            engine.command(copy.deepcopy(c))
        except CommandError as error:
            samples.refused.append(
                {"t": round(engine.t, 1), "command": copy.deepcopy(c), "message": str(error)}
            )


# ---------------------------------------------------------------------- the score


def _upto(values: list, t: float) -> list:
    """The series points at or before `t` (point i is at 60 × (i + 1))."""
    return values[: max(0, int(t // GRID_S))]


def score(engine: Engine, samples: Samples) -> dict:
    """The score of the run, built only from what the engine exposes and the samples."""
    final = samples.final
    until = samples.until_t
    series = engine.series(None)["data"]
    hello = engine.hello()
    perimeter = hello["map"]["perimeter"]["id"]
    st = final["staffing"]["score"]
    closing_t = engine.closing_t

    def coverage_mean(t: float) -> float:
        return _coverage_mean(series, t, closing_t)

    gate_ids = [g["id"] for g in final["gates"]]
    diverted = round(float(st["gate_diverted_person_minutes"]), 1)

    def queue_minutes(gid: str, t: float) -> float:
        return _queue_minutes(series, gid, t)

    by_gate = {}
    for g in final["gates"]:
        queue = series.get(f"queue:{g['id']}", [])
        by_gate[g["id"]] = {
            "entered": g["in_total"],
            "peak_queue": max(queue, default=0),
            "queue_person_minutes": queue_minutes(g["id"], until),
        }

    challenges = []
    for item in samples.challenges.values():
        view = {k: v for k, v in item.items() if k != "text"}
        if item["state"] == "resolved" and item["text"] == CLEARED_TEXT:
            view["state"] = "cleared"
        for key in ("started_t", "resolved_t", "response_s"):
            if view[key] is not None:
                view[key] = round(float(view[key]), 1)
        challenges.append(view)
    challenges.sort(key=lambda c: (c["started_t"], c["id"]))
    incidents = {
        "resolved": st["challenges_resolved"],
        "failed": st["challenges_failed"],
        "cleared": st["challenges_cleared"],
        "avg_response_s": _seconds(st["avg_response_s"]),
        "list": challenges,
    }
    failed = list(samples.consistency_failed)
    for state in ("resolved", "failed", "cleared"):
        listed = sum(1 for c in challenges if c["state"] == state)
        if listed != incidents[state]:
            failed.append(
                {
                    "t": round(until, 1),
                    "id": "incidents",
                    "detail": f"{state}: {listed} în listă, {incidents[state]} în motor",
                }
            )

    kinds = _queue_kinds(final["sensors"])
    served = sum(k["served"] for k in kinds)
    abandoned = sum(k["abandoned"] for k in kinds)
    by_zone: dict[str, dict] = {}
    for spec, row in zip(hello["map"]["queue_sensors"], final["sensors"]["rows"], strict=True):
        if spec["mode"] != "queue":
            continue
        zone = by_zone.setdefault(spec["zone_id"] or perimeter, {})
        cell = zone.setdefault(spec["category"], {"served": 0, "abandoned": 0})
        cell["served"] += row[2]
        cell["abandoned"] += row[4]

    capacity = {z["id"]: z["capacity"] for z in final["zones"]}
    zone_series = {zid: series.get(f"zone:{zid}", []) for zid in capacity}
    n_points = len(series.get("inside", []))
    over = sum(
        1
        for i in range(n_points)
        if any(values[i] > capacity[zid] for zid, values in zone_series.items())
    )

    timeline_data: dict[str, list] = {key: [] for key in TIMELINE_KEYS}
    for point in samples.timeline:
        t = point["t"]
        point = {
            **point,
            "gate_queue_person_minutes": round(
                sum(queue_minutes(g, t) for g in gate_ids) + point["gate_diverted_person_minutes"],
                1,
            ),
            "coverage_mean": coverage_mean(t),
        }
        for key in TIMELINE_KEYS:
            timeline_data[key].append(point[key])

    result = {
        "format": FORMAT,
        "simulated": True,
        "scenario": samples.scenario,
        "seed": int(engine.s["seed"]),
        "dispatcher": bool(engine.s["dispatcher"]),
        "overrides": samples.overrides,
        "until_t": round(until, 1),
        "people": {
            "total": final["totals"]["people"],
            "entered": engine.arrivals,
            "no_show": final["totals"]["no_show"],
            "peak_inside": max(series.get("inside", []), default=0),
        },
        "staff": {
            "total": samples.staff_start,
            "at_end": len(final["staffing"]["staff"]),
            "coverage_mean": coverage_mean(until),
            "uncovered_staff_minutes": round(float(st["uncovered_staff_minutes"]), 1),
            "moves": st["moves"],
        },
        "gates": {
            "max_wait_s": round(float(st["max_gate_wait_s"]), 1),
            "queue_person_minutes": round(
                sum(queue_minutes(g, until) for g in gate_ids) + diverted, 1
            ),
            "diverted_person_minutes": diverted,
            "by_gate": by_gate,
        },
        "incidents": incidents,
        "stands": {
            "served": served,
            "abandoned": abandoned,
            "abandoned_share": round(abandoned / (served + abandoned), 3)
            if served + abandoned
            else 0.0,
            "by_kind": {
                k["id"]: {
                    "served": k["served"],
                    "abandoned": k["abandoned"],
                    "max_wait_s": round(float(k["max_wait_s"]), 1),
                }
                for k in kinds
            },
            "by_zone": by_zone,
        },
        "zones": {
            "over_capacity_minutes": over,
            "peak": {zid: max(values, default=0) for zid, values in zone_series.items()},
        },
        "consistency": {"ok": not failed, "failed": failed},
        "refused": samples.refused,
        "timeline": {
            "step_s": TIMELINE_STEP_S,
            "t0": TIMELINE_STEP_S,
            "last_t": samples.timeline[-1]["t"] if samples.timeline else round(until, 1),
            "keys": list(TIMELINE_KEYS),
            "data": timeline_data,
        },
    }
    return result


def final_figures(result: dict) -> dict:
    """The end-of-run figures that the timeline keys follow, by timeline key."""
    return {
        "uncovered_staff_minutes": result["staff"]["uncovered_staff_minutes"],
        "max_gate_wait_s": result["gates"]["max_wait_s"],
        "moves": result["staff"]["moves"],
        "gate_queue_person_minutes": result["gates"]["queue_person_minutes"],
        "gate_diverted_person_minutes": result["gates"]["diverted_person_minutes"],
        "incidents_resolved": result["incidents"]["resolved"],
        "incidents_failed": result["incidents"]["failed"],
        "avg_response_s": result["incidents"]["avg_response_s"],
        "stand_served": result["stands"]["served"],
        "stand_abandoned": result["stands"]["abandoned"],
        "entered": result["people"]["entered"],
        "coverage_mean": result["staff"]["coverage_mean"],
    }


def score_at(result: dict, t: float) -> dict | None:
    """The timeline point at or before `t`, as `{key: value, "t": t_point}`; None before
    the first point. Points are at t0, t0 + step, … and the last one at `last_t`."""
    timeline = result["timeline"]
    step, t0, last_t = timeline["step_s"], timeline["t0"], timeline["last_t"]
    n = len(timeline["data"][timeline["keys"][0]]) if timeline["keys"] else 0
    times = [min(float(t0 + i * step), float(last_t)) for i in range(n)]
    index = max((i for i, ti in enumerate(times) if ti <= t), default=None)
    if index is None:
        return None
    return {"t": times[index], **{k: timeline["data"][k][index] for k in timeline["keys"]}}


def dumps(result: dict) -> str:
    """The stable text of a score: sorted keys, two-space indent, one final newline."""
    return json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------------- baselines


def evening_score(scenario_id: str, overrides: dict) -> dict:
    engine, samples = run_evening(scenario_id, overrides)
    return score(engine, samples)


def baseline_path(scenario_id: str, dispatcher: bool) -> Path:
    return BASELINE_DIR / f"{scenario_id}.{'on' if dispatcher else 'off'}.json"


def baseline_key(path: Path) -> tuple[str, str]:
    """`seara-provocari.on.json` -> ("seara-provocari", "on")."""
    stem = path.name.removesuffix(".json")
    scenario_id, _, mode = stem.rpartition(".")
    if not scenario_id or mode not in ("on", "off") or not path.name.endswith(".json"):
        raise ValueError(f"{path.name}: numele unui reper este <scenariu>.<on|off>.json")
    return scenario_id, mode


def _flatten(value, prefix: str = "") -> dict:
    if not isinstance(value, dict):
        return {prefix: value}
    out = {}
    for key, inner in value.items():
        out.update(_flatten(inner, f"{prefix}.{key}" if prefix else str(key)))
    return out


def differing_keys(stored: dict, current: dict) -> list[str]:
    a, b = _flatten(stored), _flatten(current)
    missing = object()
    return sorted(k for k in a.keys() | b.keys() if a.get(k, missing) != b.get(k, missing))


def check_baselines(directory: Path | None = None) -> dict[str, list[str]]:
    """Re-run every stored baseline; the files that differ, with the keys that differ."""
    directory = BASELINE_DIR if directory is None else directory
    out = {}
    for path in sorted(directory.glob("*.json")):
        try:
            scenario_id, mode = baseline_key(path)
            current = evening_score(scenario_id, {"dispatcher": mode == "on"})
        except ValueError as error:  # a bad file name or a scenario that no longer exists
            out[path.name] = [f"({error})"]
            continue
        text = path.read_text(encoding="utf-8")
        if text == dumps(current):
            continue
        try:
            out[path.name] = differing_keys(json.loads(text), current) or ["(formatul textului)"]
        except json.JSONDecodeError:
            out[path.name] = ["(JSON invalid)"]
    return out
