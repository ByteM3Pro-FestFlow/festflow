"""Fingerprints of an engine, to prove that an evening is reproducible.

Two functions, used by the determinism tests and by the command journal that builds on
them:

- `state_digest(engine)`: a sha256 of everything that decides how the evening continues.
  Two engines with the same digest continue identically under the same commands.
  `state_summary(engine)` gives the same thing per section (agents, groups, gates, …),
  so that when two digests differ a test can say where.
- `StreamDigest`: a running sha256 of everything the engine sends out (phone events,
  gate sensor readings, queue readings, new devices), whatever the rhythm at which the
  outbound buffers are drained.

`python -m festflow_sim.engine.digest` runs a scenario with a command script and prints
both, for the test that compares two processes.

The engine does not import this module.

How the state is read
---------------------

`vars(engine)` is walked with a canonicaliser instead of a hand-written list of fields, so
a field added later is covered without anyone remembering. Every attribute goes to a
section (`SECTIONS`); an attribute nobody placed lands in the section `other`, still
hashed. Only the attributes in `EXCLUDED` are skipped, each with its reason.

- Numbers, strings, booleans and None are taken as they are. A float is written by its
  exact `repr`; a float with an integral value is written as that integer, so `21600`
  and `21600.0` (the clock after `run_until(21600)` and after `advance(21600.0)`) are the
  same state. Booleans stay booleans.
- Lists, tuples and deques in order (a deque with a `maxlen` keeps it); dicts with their
  keys sorted; sets sorted.
- numpy arrays as the sha256 of their bytes, with dtype and shape; numpy scalars as
  Python numbers.
- `random.Random` by `getstate()`, `numpy.random.Generator` by `bit_generator.state`.
- Agents, groups, gates, challenges and autowalks held by the engine are referenced as
  `{"agent": id}` and so on wherever they appear; their own fields are written once, in
  their table. An agent or a group that no table holds (the private walker and group of
  a real phone's autowalk) is written by value.
- Any other object of the engine (goals, needs, performances, …) by class name and its
  slots, dataclass fields or `vars()`, with a guard against cycles.
- Objects of the map (`engine.world`, `demo_map`) are static input: written as their id.
- Anything else raises `TypeError`: an unknown type is never skipped in silence.

Pending events are written sorted by (time, sequence) without the sequence number
itself: the order is all that the sequence decides (the heap pops in that order, and
every later push gets a higher number), while the absolute number moves with pushes that
change nothing else, such as the sensor ticks of a different sensor window. The sensor
ticks themselves are in the section `sensors`, each with the number of other events due
at the same time that come before it (that decides in which window a crossing counts).

`emit`
------

`emit=True` and `emit=False` give the same state digest. What `emit` changes was checked
field by field and is all output, so it is excluded: the outbound buffers, the id
generators, the offline queue (with `emit` off it stays empty, its events reach the
stream when the network is back), what each queue sensor last reported (`q_reported`,
`q_reported_t`, read only to decide which readings are sent) and the `device_id` of a
simulated phone (drawn from `id_rng`, which also numbers the events, so it depends on how
many events were emitted before; it only labels what is sent). The `device_id` of a real
phone (`external`) comes from the API and seeds its autowalk, so it is kept.

Per-agent arrays (`AX`, `STATE`, `CONF`, … : the 1-D arrays as long as the allocation,
the ones `_grow` doubles) are hashed only over the ids handed out so far,
`[:len(engine.agents)]`. That is sound only because of an invariant of the engine, which
the digest relies on and does not check itself: **beyond the live range, every row of
every per-agent array holds its fill value** (`Engine._fill_value`: what `_alloc` and
`_grow` write there). The next agent created takes the next row as it is, so a row
written beyond the live range would change a later evening while the digest stayed the
same. `beyond_live(engine)` lists the arrays that break the invariant; the whole-evening
tests check it at every sampled instant. With the invariant, a different growth history
is the same state.

Not hashed: object identity, that is, which agents share one goal object. The engine
never changes a goal after it gives it to someone.

Known limit: the middle of a network outage
-------------------------------------------

During a simulated outage the phones' events wait in `offline_queue`. That queue is output
(see above), so it is outside the state digest, and `StreamDigest` sees its events only
when they leave, when the network is back. Two runs can therefore agree in state and in
stream in the middle of an outage while the events they hold differ; the difference shows
in the stream as soon as the outage ends (`tests/test_determinism.py`,
`test_held_events_show_in_the_stream_after_the_outage`).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import random
import re
import sys
from collections import deque
from datetime import datetime

import numpy as np

from .autowalk import AutoWalk
from .core import EV_SENSOR, STAFF, Agent, Engine, GateState, Group
from .dispatch import Challenge

VERSION = "festflow-state-v1"

# Attribute -> why it is not part of the state.
EXCLUDED: dict[str, str] = {
    "world": "static input; the map id is hashed instead (section settings)",
    "lineup": "static input; the programme the engine works on is `perfs`, which is hashed",
    "scenario": "static input; the scenario id is hashed instead (section settings)",
    "stands": "static: the queue sensors' points, read from the map at start",
    "stand_index": "static: index of `stands`",
    "emit": "decides only whether events are produced; the events are `StreamDigest`'s",
    "log_entries": "the log: the server writes wall-clock dependent lines into it",
    "command_log": "the commands applied; the tests compare it separately",
    "outbox": "outbound phone events; hashed by `StreamDigest`",
    "readings_outbox": "outbound gate sensor readings; hashed by `StreamDigest`",
    "queue_readings_outbox": "outbound queue readings; hashed by `StreamDigest`",
    "new_devices": "devices still to be announced; hashed by `StreamDigest`",
    "offline_queue": (
        "phone events held during an outage, output only: empty with emit off, they join "
        "`outbox` (and so `StreamDigest`) when the network is back"
    ),
    "id_rng": "numbers the events and the simulated devices; depends on how many were emitted",
    "queue_id_rng": "numbers the queue readings; drawn only when they are emitted",
    "q_reported": "what each queue sensor last reported; read only to decide what is sent",
    "q_reported_t": "when each queue sensor last reported; read only to decide what is sent",
    "_seq": "the order of the pending events is hashed; the absolute counter is not",
    "_consistency": "cache of the last `check_consistency()`, an observation; nothing reads it",
    "_failed_checks": "cache of the last `check_consistency()`, an observation; nothing reads it",
    "cap": (
        "allocation size of the per-agent arrays; they are hashed over the ids handed out, "
        "so a different growth history is the same state"
    ),
    "_aw_deep": (
        "cache of static map data: the deepest standing places each zone entry can see, "
        "computed from the map alone (`_aw_deep_spots`), never changed once filled"
    ),
}

# Agent field -> why it is not part of the state.
AGENT_EXCLUDED = {
    "device_id": (
        "for a simulated phone it is drawn from `id_rng` and only labels what is sent; "
        "kept for a real phone, where it comes from the API and seeds the autowalk"
    ),
}

SECTIONS: dict[str, str] = {}
for _section, _names in {
    "clock": "t end_t closing_t next_fix_t start_dt",
    "settings": "s mode",
    "agents": (
        "agents n_people approaching queued inside departed no_show spawned_inside "
        "ticketless_entries arrivals AX AY BX BY T0 T1 NEXT_T STATE FLAGS ZONE DEST EDGE "
        "ONMAP KIND INS MAN"
    ),
    "groups": "groups held waves _pending_groups notifications _notify_seq",
    "gates": "gates",
    "zones": (
        "zone_people zone_staff zone_closed zone_capacity zone_pull zone_in zone_out "
        "dwell_sum dwell_n zone_gate edge_n edge_closed _dist _next arena _zone_centroids"
    ),
    "staff": (
        "staff_list edge_stewards needs _need_since decisions dispatch_score _gate_joined "
        "orders staff_order"
    ),
    "challenges": "challenges _challenge_seq incidents _incident_seq network_down",
    "stands": (
        "q_len q_arrivals q_served q_abandoned q_nearby q_max_wait q_credit q_servers "
        "q_service q_patience q_per_hour q_appeal q_open q_zone q_kind _q_recent _q_tick "
        "_q_w _q_h _q_nearest"
    ),
    "phones": (
        "APP ACC SIG ERRX ERRY RX RY HASFIX CONF CAND CAND_T CANDX CANDY OUTC OUT_T OUTX "
        "OUTY PER_CONF PER_CAND PER_CAND_T PCX PCY PER_OUTC PER_OUT_T POX POY NEXT_LOC EVN "
        "ph_enter ph_exit per_enter per_exit fixes fixes_ignored ev_counts "
        "approach_zone_phones"
    ),
    "heap": "_heap",
    "generators": "rng nprng queue_rng notify_rng approach_rng",
    "autowalk": "autowalks playback_speed",
    "sensors": "sensor_window_s _sensor_start _sensor_epoch sensor_sent",
    "programme": "perfs",
    "observe": "series_data _cum _last_minute",
}.items():
    for _name in _names.split():
        SECTIONS[_name] = _section

# Every section `state_summary` returns, in a fixed order.
SECTION_NAMES = (
    "clock",
    "settings",
    "agents",
    "groups",
    "gates",
    "zones",
    "staff",
    "challenges",
    "stands",
    "phones",
    "heap",
    "generators",
    "autowalk",
    "sensors",
    "programme",
    "observe",
    "other",
)

_PRIMITIVE = frozenset((str, int, bool, type(None)))


def _slots(cls) -> list[str]:
    names: list[str] = []
    for klass in reversed(cls.__mro__):
        for name in getattr(klass, "__slots__", ()):
            if name not in names:
                names.append(name)
    return names


_AGENT_SLOTS = _slots(Agent)
_GROUP_SLOTS = _slots(Group)
_GATE_SLOTS = [n for n in _slots(GateState) if n not in ("win_in", "win_out")]


class _Canon:
    """Turns engine state into plain JSON values (lists, dicts with string keys, str,
    int, float, bool, None), the same for the same state in any process.

    These pairs hash the same, on purpose, because the engine treats them the same:

    - `0` and `-0.0`, `0` and `0.0`, `1` and `1.0`: a float with an integral value is
      written as that integer (the clock is an int after `run_until(21600)`);
    - a list and a tuple with the same items, and a deque without `maxlen`;
    - a numpy scalar and the Python number of the same value (`np.int64(3)` and `3`,
      `np.float64(0.5)` and `0.5`, `np.bool_(True)` and `True`).

    A bool stays a bool: `True` and `1` hash differently."""

    def __init__(self, engine: Engine):
        self.e = engine
        self.memo: dict[int, object] = {}  # id(goal-like object) -> its canonical form
        self.active: set[int] = set()  # objects being written by value (cycle guard)

    # ------------------------------------------------------------------ values

    def value(self, v):
        t = type(v)
        if t is float or t is np.float64:
            return int(v) if v.is_integer() else float(v)
        if t in _PRIMITIVE:
            return v
        if t is list or t is tuple:
            value = self.value
            return [x if type(x) in _PRIMITIVE else value(x) for x in v]
        if t is dict:
            return self.mapping(v)
        if t is deque:
            items = [self.value(x) for x in v]
            return items if v.maxlen is None else {"deque": v.maxlen, "items": items}
        if t is set or t is frozenset:
            return {"set": sorted((self.value(x) for x in v), key=_key)}
        if t is np.ndarray:
            return self.array(v)
        if isinstance(v, np.generic):
            return self.value(v.item())
        if t is Agent:
            e = self.e
            if 0 <= v.id < len(e.agents) and e.agents[v.id] is v:
                return {"agent": v.id}
            return self.by_value(v, lambda: self.agent_fields(v))
        if t is Group:
            if self.e.groups.get(v.id) is v:
                return {"group": v.id}
            return self.by_value(v, lambda: [self.value(getattr(v, n)) for n in _GROUP_SLOTS])
        if t is GateState:
            gates = self.e.gates
            i = v.info.index
            if 0 <= i < len(gates) and gates[i] is v:
                return {"gate": i}
            return self.by_value(v, lambda: self.gate_fields(v))
        if t is Challenge and self.e.challenges.get(v.id) is v:
            return {"challenge": v.id}
        if t is AutoWalk and self.e.autowalks.get(v.agent.id) is v:
            return {"autowalk": v.agent.id}
        if t is random.Random:
            return {"Random": self.value(v.getstate())}
        if t is np.random.Generator:
            return {"Generator": self.mapping(v.bit_generator.state)}
        if t is datetime:
            return {"datetime": v.isoformat()}
        module = getattr(t, "__module__", "")
        if module.startswith(("festflow_sim.demo_map", "festflow_sim.engine.world")):
            # The map: static input, named by its id.
            ref = getattr(v, "id", None)
            if ref is None:
                ref = getattr(v, "index", None)
            if isinstance(ref, (str, int)):
                return {"map": [t.__name__, ref]}
        if module.startswith("festflow_sim.") and not callable(v):
            return self.obj(v)
        raise TypeError(f"state_digest: tip necunoscut {t.__module__}.{t.__qualname__}")

    def mapping(self, d: dict) -> dict:
        value = self.value
        items = [[value(k), value(x)] for k, x in d.items()]
        items.sort(key=lambda kv: _key(kv[0]))
        return {"dict": items}

    @staticmethod
    def array(a: np.ndarray) -> dict:
        if a.dtype.hasobject:
            raise TypeError("state_digest: tablou numpy cu obiecte")
        data = np.ascontiguousarray(a)
        return {"ndarray": [a.dtype.str, list(a.shape), hashlib.sha256(data).hexdigest()]}

    def obj(self, v):
        """Any other engine object: class name and fields, once per object."""
        key = id(v)
        cached = self.memo.get(key)
        if cached is not None:
            return cached

        def fields():
            if dataclasses.is_dataclass(v):
                names = [f.name for f in dataclasses.fields(v)]
            elif hasattr(v, "__dict__"):
                names = sorted(vars(v))
            else:
                names = _slots(type(v))
            return [[n, self.value(getattr(v, n, None))] for n in names]

        out = self.by_value(v, fields)
        self.memo[key] = out
        return out

    def by_value(self, v, fields):
        key = id(v)
        if key in self.active:
            return {"cycle": type(v).__name__}
        self.active.add(key)
        try:
            return {"obj": type(v).__name__, "fields": fields()}
        finally:
            self.active.discard(key)

    # ------------------------------------------------------------------ tables

    def agent_fields(self, a: Agent) -> list:
        value = self.value
        out = []
        for name in _AGENT_SLOTS:
            v = getattr(a, name)
            t = type(v)
            if name == "device_id" and not a.external:
                out.append(None)  # AGENT_EXCLUDED
            elif t in _PRIMITIVE:
                out.append(v)
            elif t is float:
                out.append(int(v) if v.is_integer() else v)
            else:
                out.append(value(v))
        return out

    def gate_fields(self, g: GateState) -> list:
        out = []
        for name in _GATE_SLOTS:
            v = getattr(g, name)
            out.append(v.id if name == "info" else self.value(v))
        return out


def _key(v) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"))


def _sections(engine: Engine) -> dict[str, list]:
    """The canonical state, section by section, as `[name, value]` pairs."""
    c = _Canon(engine)
    live = len(engine.agents)
    out: dict[str, list] = {name: [] for name in SECTION_NAMES}
    for name in sorted(vars(engine)):
        if name in EXCLUDED:
            continue
        v = getattr(engine, name)
        section = SECTIONS.get(name, "other")
        if name == "agents":
            people, staff = [], []
            for a in v:
                (staff if a.kind == STAFF else people).append([a.id, c.agent_fields(a)])
            out["agents"].append(["agents", people])
            out["staff"].append(["staff_agents", staff])
        elif name == "groups":
            rows = [[g.id, [c.value(getattr(g, n)) for n in _GROUP_SLOTS]] for g in v.values()]
            rows.sort(key=lambda r: r[0])
            out[section].append([name, rows])
        elif name == "gates":
            out[section].append([name, [c.gate_fields(g) for g in v]])
            out["sensors"].append(["gate_windows", [[g.win_in, g.win_out] for g in v]])
        elif name == "challenges":
            rows = [[cid, c.obj(ch)] for cid, ch in v.items()]
            rows.sort(key=lambda r: r[0])
            out[section].append([name, rows])
        elif name == "autowalks":
            rows = [[aid, c.obj(aw)] for aid, aw in v.items()]
            rows.sort(key=lambda r: r[0])
            out[section].append([name, rows])
        elif name == "ev_counts":
            counts = {k: n for k, n in v.items() if k != "sensor_readings"}
            out[section].append([name, c.value(counts)])
            out["sensors"].append(["sensor_readings", c.value(v.get("sensor_readings"))])
        elif name == "_heap":
            # The sensor ticks go to their own section. Where a tick falls among the other
            # events due at the same time decides in which window a crossing is counted,
            # so each tick keeps how many of those come before it.
            events, sensor = [], []
            same_t, ahead = None, 0
            for t, _seq, kind, obj, arg in sorted(v, key=lambda x: (x[0], x[1])):
                if t != same_t:
                    same_t, ahead = t, 0
                row = [c.value(t), kind, c.value(obj), c.value(arg)]
                if kind == EV_SENSOR:
                    sensor.append([*row, ahead])
                else:
                    events.append(row)
                    ahead += 1
            out[section].append([name, events])
            out["sensors"].append(["sensor_events", sensor])
        elif type(v) is np.ndarray and v.ndim == 1 and len(v) == engine.cap:
            # A per-agent array (the ones `_grow` doubles): only the ids handed out.
            out[section].append([name, c.array(v[:live])])
        else:
            out[section].append([name, c.value(v)])
    scenario = engine.scenario
    out["settings"].append(["scenario_id", scenario.id if scenario is not None else None])
    out["settings"].append(["map_id", engine.world.map.id])
    return out


def _hash(value) -> str:
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def state_summary(engine: Engine) -> dict[str, str]:
    """One sha256 per section of the state. Pure: it changes nothing in the engine."""
    return {name: _hash(rows) for name, rows in _sections(engine).items()}


def state_digest(engine: Engine) -> str:
    """A sha256 of everything that decides how the evening continues (see the module
    docstring for what is in it, what is left out and why). Pure: no draw from any
    generator, no cache, nothing in the engine changes."""
    return combine(state_summary(engine))


def combine(summary: dict[str, str]) -> str:
    """The state digest made of a `state_summary`: `combine(state_summary(e))` is
    `state_digest(e)`."""
    return _hash([VERSION, [[name, summary[name]] for name in SECTION_NAMES]])


def diff_sections(a: dict[str, str], b: dict[str, str]) -> list[str]:
    """The sections in which two `state_summary` results differ."""
    return [name for name in SECTION_NAMES if a.get(name) != b.get(name)]


def beyond_live(engine: Engine) -> list[str]:
    """The per-agent arrays with a row beyond the live range that does not hold its fill
    value: the invariant `state_digest` relies on (module docstring) is broken for each
    one listed. An empty list is the healthy answer."""
    live = len(engine.agents)
    bad = []
    for name, v in sorted(vars(engine).items()):
        per_agent = type(v) is np.ndarray and v.ndim == 1 and len(v) == engine.cap
        if per_agent and not np.all(v[live:] == engine._fill_value(name)):
            bad.append(name)
    return bad


# ---------------------------------------------------------------------- the stream

STREAMS = ("devices", "events", "readings", "queue_readings")


class StreamDigest:
    """A running sha256 of everything the engine sends out, one per stream (new devices
    as the server would announce them, phone events, gate sensor readings, queue
    readings), each fed the canonical JSON of every item in order. Each stream is hashed
    on its own and in its own order, so the result does not depend on when `drain` is
    called. Needs an engine created with `emit=True`."""

    def __init__(self) -> None:
        self._h = {name: hashlib.sha256() for name in STREAMS}
        self.counts: dict[str, int] = {name: 0 for name in STREAMS}

    def _feed(self, name: str, items) -> None:
        h = self._h[name]
        for item in items:
            line = json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            h.update(line.encode("utf-8"))
            h.update(b"\n")
        self.counts[name] += len(items)

    def drain(self, engine: Engine) -> None:
        """Hash, then empty, the engine's outbound buffers (as `ControlRoom._drain`)."""
        if not engine.emit:
            raise ValueError("StreamDigest are nevoie de un motor cu emit=True")
        self._feed("devices", engine.device_manifest(engine.new_devices))
        self._feed("events", engine.outbox)
        self._feed("readings", engine.readings_outbox)
        self._feed("queue_readings", engine.queue_readings_outbox)
        engine.new_devices = []
        engine.outbox = []
        engine.readings_outbox = []
        engine.queue_readings_outbox = []

    def hexdigest(self) -> str:
        parts = [[name, self.counts[name], self._h[name].hexdigest()] for name in STREAMS]
        return _hash(["festflow-stream-v1", parts])


# ---------------------------------------------------------------------- scripts

DRAIN_EVERY_S = 600.0


class ScriptError(ValueError):
    """A command script that cannot be applied as written. `run_script` never applies a
    command at another time than its own, nor with a placeholder it cannot fill."""


_PLACEHOLDER = re.compile(r"\$([A-Za-z_][A-Za-z0-9_-]*)((?:\.[A-Za-z0-9_-]+)+)")


def resolve(value, results: dict):
    """Replace the placeholders of a command script with what earlier commands returned.

    A command with `"as": "name"` keeps its result under that name. A string of the exact
    form `"$name.key"` in a later command is replaced by that result's `key`, and
    `"$name.key.0"` by its first element (for a list such as `ids`). Any other string that
    starts with `$`, a `name` no earlier command declared, or a key the result does not
    have raises `ScriptError`."""
    if isinstance(value, str) and value.startswith("$"):
        m = _PLACEHOLDER.fullmatch(value)
        if m is None:
            raise ScriptError(f"nu este un loc de completat de forma $nume.cheie: {value!r}")
        name = m.group(1)
        if name not in results:
            raise ScriptError(f'{value!r}: nicio comandă de mai devreme nu are "as": {name!r}')
        out = results[name]
        for part in m.group(2)[1:].split("."):
            try:
                if isinstance(out, list):
                    out = out[int(part)]
                elif isinstance(out, dict):
                    out = out[part]
                else:
                    raise TypeError(type(out).__name__)
            except (KeyError, IndexError, ValueError, TypeError) as err:
                raise ScriptError(f"{value!r}: rezultatul nu are {part!r}") from err
        return out
    if isinstance(value, list):
        return [resolve(x, results) for x in value]
    if isinstance(value, dict):
        return {k: resolve(x, results) for k, x in value.items()}
    return value


def run_script(
    engine: Engine, script: list[dict], until: float, *, advance=None, stops=(), on_stop=None
) -> dict:
    """Run `engine` to `until`, applying each command of `script` when the clock reaches
    its `t`: `run_until(t)`, then `engine.command(...)`; commands with the same `t` keep
    their order in the script. `advance(engine, t)` moves the clock (default: one
    `run_until`); `stops` are extra times to stop at; `on_stop(engine)` is called at every
    stop, before the commands due then. Returns the results kept with `"as"`.

    A command is never applied at another time than its own; each of these raises
    `ScriptError` instead:

    - a command or a stop before the engine's time when the script starts;
    - a command after `until` (the script would end with it unapplied: pass only the
      commands up to `until`);
    - an `advance` that does not land exactly on the time it was asked for."""
    due: dict[float, list[dict]] = {}
    for entry in script:
        due.setdefault(float(entry["t"]), []).append(entry)
    late = sorted(t for t in due if t > until)
    if late:
        raise ScriptError(
            f"{sum(len(due[t]) for t in late)} comenzi după sfârșit ({until}): prima la {late[0]}"
        )
    times = sorted({*due, *(float(t) for t in stops if t <= until), float(until)})
    if times[0] < engine.t:
        raise ScriptError(f"o comandă sau o oprire la {times[0]}, înainte de ora motorului")
    move = advance or (lambda e, t: e.run_until(t))
    results: dict = {}
    for t in times:
        if t > engine.t:
            move(engine, t)
        if engine.t != t:
            raise ScriptError(f"motorul a ajuns la {engine.t} în loc de {t}")
        if on_stop is not None:
            on_stop(engine)
        for entry in due.get(t, ()):
            result = engine.command(resolve(entry["command"], results))
            if "as" in entry:
                results[entry["as"]] = result
    return results


def with_incidents(scenario, items: list[dict]):
    """The scenario with more scenario lines (`{"t": seconds, "kind": ...}`), after its
    own: a test can schedule `kind = "command"` lines without a scenario file."""
    return dataclasses.replace(scenario, incidents=[*scenario.incidents, *items])


def main(argv: list[str] | None = None) -> int:
    from pathlib import Path

    from ..cli_paths import MAP_DIR, SOURCE_NAME
    from ..demo_map import load_source
    from . import World, load_lineup, load_scenario
    from .scenario import local_to_t

    parser = argparse.ArgumentParser(
        prog="python -m festflow_sim.engine.digest",
        description="Rulează un scenariu cu o listă de comenzi și scrie amprentele serii.",
    )
    parser.add_argument("--scenario", default="seara-provocari")
    parser.add_argument("--until", required=True, help="ora locală, HH:MM")
    parser.add_argument("--script", help="fișier JSON: [{'t': secunde, 'command': {...}}]")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument(
        "--incidents",
        help="fișier JSON: rânduri de scenariu adăugate, [{'t': secunde, 'kind': ...}]",
    )
    args = parser.parse_args(argv)

    overrides = {}
    for item in args.set:
        key, _, raw = item.partition("=")
        try:
            overrides[key] = json.loads(raw)
        except ValueError:
            overrides[key] = raw
    script = json.loads(Path(args.script).read_text(encoding="utf-8")) if args.script else []
    until = local_to_t(args.until)
    scenario = load_scenario(args.scenario)
    if args.incidents:
        extra = json.loads(Path(args.incidents).read_text(encoding="utf-8"))
        scenario = with_incidents(scenario, extra)

    engine = Engine(
        World(load_source(MAP_DIR / SOURCE_NAME)),
        load_lineup(),
        scenario,
        overrides,
        emit=True,
    )
    stream = StreamDigest()

    def step(e: Engine, target: float) -> None:
        while e.t < target:
            e.run_until(min(target, (e.t // DRAIN_EVERY_S + 1) * DRAIN_EVERY_S))
            stream.drain(e)

    try:
        run_script(engine, script, until, advance=step)
    except ScriptError as err:
        parser.error(str(err))
    stream.drain(engine)
    out = {
        "t": engine.t,
        "state": state_digest(engine),
        "stream": stream.hexdigest(),
        "counts": stream.counts,
    }
    sys.stdout.write(json.dumps(out, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
