"""Determinism, tested hard: the same seed and the same commands at the same simulated
times give the same evening, at any slicing of the clock, with or without anyone looking,
with or without events going out, and in any process.

Two fingerprints from `engine/digest.py` carry the tests: `state_digest` (everything that
decides how the evening continues) and `StreamDigest` (everything the engine sends out).

The commands are in `tests/data/determinism-script.json`: a list of
`{"t": seconds since 17:00, "command": {...}}`, with every command the engine accepts. A
command with `"as": "name"` keeps its result; a later `"$name.key"` is replaced by that
result's `key` and `"$name.key.0"` by its first element (`digest.resolve`). That is how a
command reaches a staff member, a puppet, a wave or a challenge created earlier.
"""

from __future__ import annotations

import ast
import inspect
import json
import os
import subprocess
import sys
import textwrap
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from festflow_sim.engine import CommandError, Engine, load_scenario
from festflow_sim.engine.core import VISITOR
from festflow_sim.engine.digest import (
    EXCLUDED,
    SECTION_NAMES,
    SECTIONS,
    StreamDigest,
    combine,
    diff_sections,
    resolve,
    run_script,
    state_digest,
    state_summary,
    with_incidents,
)
from festflow_sim.engine.dispatch import CHALLENGE_SPECS
from festflow_sim.engine.scenario import local_to_t
from test_engine import LINEUP, WORLD, failures

SIM_DIR = Path(__file__).resolve().parents[1]
SCRIPT_PATH = Path(__file__).parent / "data" / "determinism-script.json"
SCRIPT = json.loads(SCRIPT_PATH.read_text(encoding="utf-8"))
SCENARIO = "seara-provocari"
UNTIL = local_to_t("23:30")
EARLY = local_to_t("21:00")  # where cases 4 and 8 stop: enough to tell, half the cost
CHECKPOINTS = (local_to_t("19:00"), EARLY, local_to_t("22:45"))
CROSS_UNTIL = "21:00"
HALF_HOUR = 1800.0
STARTED = time.perf_counter()


def make(scenario=SCENARIO, emit=True, **overrides) -> Engine:
    return Engine(WORLD, LINEUP, load_scenario(scenario), overrides, emit=emit)


@dataclass
class Run:
    """What a run leaves behind: the engine, and its fingerprints at every checkpoint."""

    engine: Engine
    stream: StreamDigest | None
    state: dict = field(default_factory=dict)  # t -> state digest
    streams: dict = field(default_factory=dict)  # t -> (stream digest, counts)
    problems: list = field(default_factory=list)  # failed consistency checks
    results: dict = field(default_factory=dict)

    def summary(self) -> dict:
        return state_summary(self.engine)


def play(
    scenario=SCENARIO,
    *,
    script=SCRIPT,
    until=UNTIL,
    emit=True,
    advance=None,
    checkpoints=CHECKPOINTS,
    on_stop=None,
    **overrides,
) -> Run:
    """Run the script; at every checkpoint (and at `until`) record both digests. With
    `emit`, the stream is drained at every stop and by `advance`, if it drains."""
    e = make(scenario, emit=emit, **overrides)
    run = Run(e, StreamDigest() if emit else None)

    def stop(engine: Engine) -> None:
        if run.stream is not None:
            run.stream.drain(engine)
        if engine.t in checkpoints or engine.t == until:
            run.state[engine.t] = state_digest(engine)
            if run.stream is not None:
                run.streams[engine.t] = (run.stream.hexdigest(), dict(run.stream.counts))
        if on_stop is not None:
            on_stop(engine, run)

    mover = (lambda eng, t: advance(eng, t, run)) if advance else None
    run.results = run_script(e, script, until, advance=mover, stops=checkpoints, on_stop=stop)
    return run


def in_grid(grid: float, *, drain=None, each=None):
    """An `advance` that stops on every multiple of `grid` seconds on the way, draining
    every `drain` seconds and calling `each(engine, run)` at every grid point."""

    def advance(e: Engine, target: float, run: Run) -> None:
        while e.t < target:
            e.run_until(min(target, (e.t // grid + 1) * grid))
            if run.stream is not None and drain and e.t % drain == 0:
                run.stream.drain(e)
            if each is not None and e.t % grid == 0:
                each(e, run)

    return advance


def sliced(e: Engine, target: float, run: Run) -> None:
    """Thousands of uneven slices that still land exactly on `target`; the stream is
    drained every 3,000 simulated seconds."""
    step = 0
    while e.t < target:
        step += 1
        before = e.t
        e.run_until(min(target, e.t + 0.37 + (step % 7) * 1.91))
        if run.stream is not None and e.t // 3000 != before // 3000:
            run.stream.drain(e)


def check_consistency(e: Engine, run: Run) -> None:
    if e.t % HALF_HOUR == 0:
        run.problems += [(e.local(), f) for f in failures(e)]


def where(a: Run, b: Run) -> str:
    return f"secțiuni diferite: {diff_sections(a.summary(), b.summary())}"


def cli(hash_seed: str) -> subprocess.Popen:
    env = {**os.environ, "PYTHONHASHSEED": hash_seed}
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "festflow_sim.engine.digest",
            "--scenario",
            SCENARIO,
            "--script",
            str(SCRIPT_PATH),
            "--until",
            CROSS_UNTIL,
        ],
        cwd=SIM_DIR,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


# ---------------------------------------------------------------------- the runs


@pytest.fixture(scope="module")
def processes():
    """Case 8 runs in two other processes; they start first and work alongside."""
    procs = [cli("0"), cli("4242")]
    yield procs
    for p in procs:
        if p.poll() is None:
            p.kill()


@pytest.fixture(scope="module")
def reference(processes) -> Run:
    """Straight to each command time and checkpoint, drained at each of them."""
    return play()


@pytest.fixture(scope="module")
def twin(reference) -> Run:
    """The same run again, clock in 30-second steps, drained every 30 s, with the
    consistency checks every half hour."""
    return play(advance=in_grid(30.0, drain=30.0, each=check_consistency))


@pytest.fixture(scope="module")
def chopped(reference) -> Run:
    return play(advance=sliced)


@pytest.fixture(scope="module")
def quiet(reference) -> Run:
    return play(emit=False)


# ---------------------------------------------------------------------- the script


# Incident kinds only a scenario file can issue: the operator's `{"cmd": "incident"}` with
# them is refused by the server (PROTOCOL.md, „Comenzi programate”). Each is covered by a
# case of its own below.
SCENARIO_ONLY = {"command": "test_scheduled_commands_are_deterministic"}

# Actions the script cannot use, with the reason and where they are covered instead.
ACTION_EXEMPT = {
    ("puppet", "auto"): "needs a real phone (`adopt_puppet`); test_a_real_phone_walking_*",
    ("puppet", "notify"): "needs a real phone and the server's API; test_server.py",
}


def compared(func, name: str) -> set[str]:
    """Every string a variable `name` is compared with in `func`, as `name == "x"` or
    `name in ("x", "y")` (a literal or a module constant), read from the source."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(func)))
    found: set[str] = set()

    def strings(node) -> set[str]:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return {node.value}
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return {e.value for e in node.elts if isinstance(e, ast.Constant)}
        if isinstance(node, ast.Name):
            value = func.__globals__.get(node.id)
            if isinstance(value, (tuple, list, set, frozenset)):
                return {v for v in value if isinstance(v, str)}
        return set()

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Compare) and isinstance(node.left, ast.Name)):
            continue
        if node.left.id != name:
            continue
        for op, right in zip(node.ops, node.comparators, strict=True):
            if isinstance(op, (ast.Eq, ast.In)):
                found |= strings(right)
    return found


def test_compared_sees_both_forms():
    def sample(kind, action):
        if kind == "a" or kind in ("b", "c"):
            return 1
        if action in ("x",) or action == "y":
            return 2
        return 0

    assert compared(sample, "kind") == {"a", "b", "c"}
    assert compared(sample, "action") == {"x", "y"}


def test_script_uses_every_command_incident_and_challenge():
    """The script cannot rot: a new `_cmd_*`, action, incident or challenge must be added to
    it (or to a named exemption, with its reason)."""
    commands = [entry["command"] for entry in SCRIPT]
    used = {c["cmd"] for c in commands}
    handlers = {name[len("_cmd_") :] for name in dir(Engine) if name.startswith("_cmd_")}
    assert handlers - used == set(), "comenzi pe care scriptul nu le folosește"

    incident_kinds = compared(Engine.incident, "kind")
    assert {"network_outage", "artist_delay", "evacuate", "arrival_delay", "clear"} <= (
        incident_kinds
    )
    used_incidents = {c["kind"] for c in commands if c["cmd"] == "incident"}
    assert incident_kinds - used_incidents - set(SCENARIO_ONLY) == set()
    assert set(SCENARIO_ONLY) <= incident_kinds  # an exemption that no longer exists goes

    challenge_kinds = {spec["kind"] for spec in CHALLENGE_SPECS}
    challenge_kinds |= compared(Engine._cmd_challenge, "kind")
    used_challenges = {c["kind"] for c in commands if c["cmd"] == "challenge"}
    assert challenge_kinds - used_challenges == set()
    assert any(c["cmd"] == "incident" and c["kind"] == "challenge" for c in commands)

    for handler in sorted(handlers):
        cmd_actions = compared(getattr(Engine, f"_cmd_{handler}"), "action")
        used_actions = {c.get("action") for c in commands if c["cmd"] == handler}
        exempt = {a for (cmd, a) in ACTION_EXEMPT if cmd == handler}
        assert cmd_actions - used_actions - exempt == set(), f"acțiuni {handler} nefolosite"
    assert {("direct", "goto"), ("puppet", "move"), ("staff", "dispatch")} <= {
        (h, a) for h in handlers for a in compared(getattr(Engine, f"_cmd_{h}"), "action")
    }
    assert all(a in compared(getattr(Engine, f"_cmd_{c}"), "action") for c, a in ACTION_EXEMPT)

    sets = [c["key"] for c in commands if c["cmd"] == "set"]
    assert any(k.startswith("disp_") for k in sets) and any(not k.startswith("disp") for k in sets)
    assert {c["mode"] for c in commands if c["cmd"] == "mode"} == {"manual", "auto"}
    gates = [c for c in commands if c["cmd"] == "gate"]
    assert {c.get("open") for c in gates} >= {True, False} and any("lanes" in c for c in gates)
    zones = [c for c in commands if c["cmd"] == "zone"]
    assert all(any(k in c for c in zones) for k in ("closed", "capacity", "pull"))
    assert {c["closed"] for c in commands if c["cmd"] == "path"} == {True, False}
    waves = [c for c in commands if c["cmd"] == "wave"]
    assert any("gate" in c for c in waves) and any("at" in c for c in waves)
    assert any(c.get("lead_s") for c in waves), "lipsește un val anunțat dinainte"
    surges = [c for c in commands if c["cmd"] == "challenge" and c["kind"] == "gate_surge"]
    assert any(c.get("lead_s") for c in surges), "lipsește un val la poartă anunțat"
    stands = [c for c in commands if c["cmd"] == "stand"]
    assert any(c.get("open") is False for c in stands) and any("servers" in c for c in stands)

    times = [entry["t"] for entry in SCRIPT]
    assert any(t != int(t) for t in times), "lipsește o oră care nu e rotundă"
    assert len(times) != len(set(times)), "lipsesc două comenzi la aceeași oră"
    assert max(times) < UNTIL


def test_placeholders_resolve():
    results = {"crew": {"ids": [41, 42]}, "ch": {"challenge_id": 3}}
    assert resolve({"ids": "$crew.ids", "id": "$ch.challenge_id"}, results) == {
        "ids": [41, 42],
        "id": 3,
    }
    assert resolve(["$crew.ids.1", {"x": "plain"}], results) == [42, {"x": "plain"}]


# ---------------------------------------------------------------------- the digest itself


def test_every_attribute_is_placed_or_excluded():
    """Nothing in the engine lands in `other` by accident, and every exclusion says why."""
    e = make(emit=False)
    names = set(vars(e))
    assert names - set(SECTIONS) - set(EXCLUDED) == set(), "atribute fără secțiune"
    assert set(EXCLUDED) <= names
    assert all(len(reason) > 20 for reason in EXCLUDED.values())
    assert set(SECTIONS.values()) <= set(SECTION_NAMES)


def test_digest_is_pure_and_fast(quiet):
    e = quiet.engine
    rng, nprng, qrng = (
        e.rng.getstate(),
        e.nprng.bit_generator.state,
        e.queue_rng.bit_generator.state,
    )
    started = time.perf_counter()
    first = state_digest(e)
    seconds = time.perf_counter() - started
    assert first == quiet.state[UNTIL]  # taken on the way, at 23:30: the same again
    assert state_digest(e) == first
    assert combine(state_summary(e)) == first
    assert e.rng.getstate() == rng
    assert e.nprng.bit_generator.state == nprng and e.queue_rng.bit_generator.state == qrng
    print(f"\nstate_digest, {len(e.agents)} oameni pe listă la 23:30: {seconds * 1000:.0f} ms")
    assert seconds < 1.5  # well under a second on a quiet machine; generous for CI


def test_int_and_float_clock_are_the_same_state():
    a, b = make(emit=False), make(emit=False)
    a.run_until(3600)
    b.run_until(3600.0)
    assert type(a.t) is int and type(b.t) is float
    assert state_digest(a) == state_digest(b)


def test_unknown_type_raises():
    e = make(emit=False)
    e.something_new = object()
    with pytest.raises(TypeError):
        state_digest(e)
    e.something_new = lambda: None
    with pytest.raises(TypeError):
        state_digest(e)
    e.something_new = 3  # an attribute nobody placed is still hashed, in `other`
    before = state_summary(e)["other"]
    e.something_new = 4
    assert state_summary(e)["other"] != before


# ---------------------------------------------------------------------- case 1


def test_same_seed_same_script_twice(reference, twin):
    for t, digest in reference.state.items():
        assert twin.state[t] == digest, f"la {reference.engine.local(t)}: {where(reference, twin)}"
    assert reference.streams == twin.streams
    assert reference.engine.command_log == twin.engine.command_log
    assert len(reference.engine.command_log) == len(SCRIPT)


# ---------------------------------------------------------------------- case 2


def test_slicing_does_not_change_the_evening(reference, chopped):
    assert chopped.state == reference.state, where(reference, chopped)
    assert chopped.streams[UNTIL] == reference.streams[UNTIL]
    assert chopped.engine.command_log == reference.engine.command_log


# ---------------------------------------------------------------------- case 3


def observe(e: Engine, run: Run) -> None:
    """Everything the control room and the server read, every simulated minute."""
    e.status()
    e.frame(reported=True)
    e.check_consistency()
    e.staffing_status()
    e.challenges_status()
    e.series(None)
    visitor = next(a.id for a in e.agents if a.kind == VISITOR and a.app)
    staff = e.staff_list[0].id if e.staff_list else visitor
    for target in (
        {"agent": visitor},
        {"agent": staff},
        {"group": 1},
        {"zone": "arena"},
        {"gate": "poarta-vest"},
        {"path": "j-nord-2--j-food-corner"},
        {"region": {"x": 300, "y": 300, "r": 60}},
    ):
        e.inspect(target)
    if e.waves:
        e.inspect({"wave": min(e.waves)})
    # The digest itself is an observation too. Every half hour (and at every checkpoint,
    # in `play`) rather than every minute: at about a fifth of a second per call on
    # 6,000 people, every minute would take the test file far past its budget.
    if e.t % HALF_HOUR == 0:
        state_digest(e)


def test_observation_is_free(reference):
    looked = play(advance=in_grid(60.0, each=observe))
    assert looked.state == reference.state, where(reference, looked)
    assert set(looked.state) == {*CHECKPOINTS, UNTIL}
    assert looked.streams[UNTIL] == reference.streams[UNTIL]


# ---------------------------------------------------------------------- case 4


def shifted(entry_index: int, **change) -> list[dict]:
    script = json.loads(json.dumps(SCRIPT))
    entry = script[entry_index]
    if "t" in change:
        entry["t"] = change.pop("t")
    entry["command"].update(change)
    return script


def test_the_digest_is_not_blind(reference):
    """Each run stops at 21:00, after the changed command: a difference cannot vanish."""
    base = reference.state[EARLY]

    def quick(**kw):
        return play(emit=False, checkpoints=(), until=EARLY, **kw).state[EARLY]

    assert quick(seed=4243) != base

    index = next(i for i, x in enumerate(SCRIPT) if x["command"]["cmd"] == "wave")
    assert SCRIPT[index]["t"] < EARLY
    assert quick(script=shifted(index, t=SCRIPT[index]["t"] + 0.5)) != base

    index = next(i for i, x in enumerate(SCRIPT) if x["command"]["cmd"] == "gate")
    assert SCRIPT[index]["t"] < EARLY
    lanes = SCRIPT[index]["command"]["lanes"] + 1
    assert quick(script=shifted(index, lanes=lanes)) != base


# ---------------------------------------------------------------------- case 5


@pytest.fixture(scope="module")
def pair():
    """Two identical engines at 19:35, five minutes into the gate surge, with people
    queuing at the west gate."""
    a, b = make(emit=False), make(emit=False)
    when = local_to_t("19:35")
    a.run_until(when)
    b.run_until(when)
    base = state_summary(a)
    assert state_summary(b) == base
    return a, b, base


def _swap_queue(e):
    gate = max(e.gates, key=lambda g: len(g.queue))
    assert len(gate.queue) >= 2
    gate.queue[0], gate.queue[1] = gate.queue[1], gate.queue[0]
    return lambda: _swap_queue(e)


def _set(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    return lambda: setattr(obj, name, old)


def _item(seq, key, value):
    old = seq[key]
    seq[key] = value
    return lambda: seq.__setitem__(key, old)


def _draw_rng(e):
    state = e.rng.getstate()
    e.rng.random()
    return lambda: e.rng.setstate(state)


def _draw_queue_rng(e):
    state = e.queue_rng.bit_generator.state
    e.queue_rng.random()

    def undo():
        e.queue_rng.bit_generator.state = state

    return undo


def _visitor(e):
    return next(a for a in e.agents if a.kind == VISITOR and e.ONMAP[a.id])


def _push_event(e):
    e._heap.append((float("inf"), e._seq + 1, 6, None, 0))  # a leaf: the heap stays valid
    return e._heap.pop


MUTATIONS = {
    "agent_speed": ("agents", lambda e: _set(_visitor(e), "speed", _visitor(e).speed + 0.01)),
    "group_arrive_t": ("groups", lambda e: _set(e.groups[7], "arrive_t", e.groups[7].arrive_t + 1)),
    "gate_queue_order": ("gates", _swap_queue),
    "zone_pull": ("zones", lambda e: _item(e.zone_pull, 2, 1.25)),
    "staff_pinned": (
        "staff",
        lambda e: _set(e.staff_list[0], "pinned", not e.staff_list[0].pinned),
    ),
    "rng_draw": ("generators", _draw_rng),
    "queue_rng_draw": ("generators", _draw_queue_rng),
    "performance_start": (
        "programme",
        lambda e: _set(e.perfs[6], "start_t", e.perfs[6].start_t + 60),
    ),
    "setting": ("settings", lambda e: _item(e.s, "walk_speed", e.s["walk_speed"] + 0.05)),
    "mode": ("settings", lambda e: _set(e, "mode", "manual")),
    "pending_event": ("heap", _push_event),
    "phone_candidate": (
        "phones",
        lambda e: _item(e.CAND, _visitor(e).id, (int(e.CAND[_visitor(e).id]) + 1) % 9),
    ),
    "stand_queue": ("stands", lambda e: _item(e.q_len, 0, int(e.q_len[0]) + 1)),
    "agent_array": ("agents", lambda e: _item(e.AX, _visitor(e).id, e.AX[_visitor(e).id] + 1)),
}


def test_beyond_the_live_agents_is_not_state(pair):
    """Per-agent arrays are hashed over the ids handed out, not over their allocation."""
    a, b, base = pair
    i = len(b.agents) + 3
    assert i < b.cap
    undo = [_item(b.AX, i, 123.0), _item(b.STATE, i, 5), _item(b.CONF, i, 4)]
    try:
        assert state_summary(b) == base
    finally:
        for u in undo:
            u()
    last = len(b.agents) - 1  # the edge of the live range is still inside it
    undo = _item(b.AX, last, b.AX[last] + 1.0)
    try:
        assert diff_sections(base, state_summary(b)) == ["agents"]
    finally:
        undo()
    grown = make("seara-mica", emit=False)
    grown.run_until(local_to_t("18:00"))
    before, cap = state_digest(grown), grown.cap
    grown._grow()  # another growth history, the same evening
    assert grown.cap == 2 * cap and state_digest(grown) == before


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_the_digest_sees_each_kind_of_difference(pair, name):
    a, b, base = pair
    section, mutate = MUTATIONS[name]
    undo = mutate(b)
    try:
        changed = state_summary(b)
        assert combine(changed) != combine(base)
        assert diff_sections(base, changed) == [section]
    finally:
        undo()
    assert state_summary(b) == base


# ---------------------------------------------------------------------- case 6


def test_emitting_does_not_steer(reference, quiet, twin, chopped):
    assert quiet.state == reference.state, where(reference, quiet)
    # Drained every 30 s (twin) and every 3,000 s (chopped): the same stream.
    assert twin.streams[UNTIL] == chopped.streams[UNTIL] == reference.streams[UNTIL]
    assert all(n > 0 for n in reference.streams[UNTIL][1].values()), reference.streams[UNTIL]


# ---------------------------------------------------------------------- case 7


def go_on(run: Run, until: float, changes=None) -> None:
    """Continue a run to `until`, calling `changes[t](engine)` at those times, then drain."""
    e = run.engine
    for t in sorted({*(changes or {}), until}):
        e.run_until(t)
        if changes and t in changes:
            changes[t](e)
    if run.stream is not None:
        run.stream.drain(e)


def test_sensor_window_and_playback_speed_do_not_steer(reference, chopped):
    """`chopped` has the same evening as `reference` at 23:30 (case 2); from there it goes
    on to 01:00 with other sensor windows and playback speeds, `reference` without."""
    assert chopped.state[UNTIL] == reference.state[UNTIL]
    changes = {
        local_to_t("23:35"): lambda e: e.set_sensor_window(10),
        local_to_t("23:50"): lambda e: e.set_playback_speed(1.0),
        local_to_t("00:10"): lambda e: e.set_sensor_window(120),
        local_to_t("00:20"): lambda e: e.set_playback_speed(600.0),
        local_to_t("00:30"): lambda e: e.set_sensor_window(7),
    }
    until = local_to_t("01:00")
    go_on(chopped, until, changes)
    go_on(reference, until)
    assert chopped.stream.counts["readings"] > reference.stream.counts["readings"]
    assert chopped.stream.hexdigest() != reference.stream.hexdigest()
    differ = diff_sections(reference.summary(), chopped.summary())
    # The sensor window is state of its own; the playback speed only shapes a real
    # phone's autowalk. Nothing else may move.
    assert differ == ["autowalk", "sensors"]
    chopped.engine.set_playback_speed(reference.engine.playback_speed)
    assert diff_sections(reference.summary(), chopped.summary()) == ["sensors"]


# ---------------------------------------------------------------------- case 8


def test_same_evening_in_other_processes(reference, processes):
    lines = []
    for p in processes:
        out, err = p.communicate(timeout=600)
        assert p.returncode == 0, err
        lines.append(out.strip())
    assert lines[0] == lines[1]
    got = json.loads(lines[0])
    t = local_to_t(CROSS_UNTIL)
    stream, counts = reference.streams[t]
    assert got == {"t": t, "state": reference.state[t], "stream": stream, "counts": counts}


# ---------------------------------------------------------------------- case 9


def refused(e: Engine) -> list[dict]:
    visitor = _visitor(e).id
    staff = e.staff_list[0].id
    return [
        {"cmd": "nimic"},
        {"cmd": "set", "key": "people", "value": 10},
        {"cmd": "set", "key": "walk_speed", "value": 99},
        {"cmd": "set", "key": "disp_gate_wait_s", "value": "mult"},
        {"cmd": "mode", "mode": "turbo"},
        {"cmd": "wave", "count": 0},
        {"cmd": "wave", "count": 100, "gate": "poarta-arena"},
        {"cmd": "wave", "count": 100, "dest": "nicaieri"},
        {"cmd": "gate", "id": "nicaieri", "open": False},
        {"cmd": "gate", "id": "poarta-vest", "lanes": 99},
        {"cmd": "gate", "id": "poarta-vest", "lanes": 4, "open": "da"},
        {"cmd": "zone", "id": "nicaieri", "closed": True},
        {"cmd": "zone", "id": "beraria", "pull": 2, "capacity": -5},
        {"cmd": "zone", "id": "beraria", "capacity": 10, "closed": "da"},
        {"cmd": "path", "id": "nu-exista", "closed": True},
        {"cmd": "path", "id": "j-nord-2--j-food-corner", "closed": "da"},
        {"cmd": "incident", "kind": "meteorit"},
        {"cmd": "incident", "kind": "network_outage", "duration_s": 0},
        {"cmd": "incident", "kind": "artist_delay", "performance_id": "badd-g", "delay_s": 600},
        {"cmd": "incident", "kind": "artist_delay", "performance_id": "nimeni", "delay_s": 600},
        {"cmd": "incident", "kind": "artist_delay", "performance_id": "ian", "delay_s": 1},
        {"cmd": "incident", "kind": "evacuate", "zone_id": "nicaieri"},
        {"cmd": "incident", "kind": "arrival_delay", "delay_s": 99999},
        {"cmd": "incident", "kind": "clear", "id": 999},
        {"cmd": "direct", "action": "goto", "target": {"all": True}},
        {"cmd": "direct", "action": "dans", "target": {"all": True}},
        {"cmd": "direct", "action": "leave", "target": {"agents": [10**9]}},
        {"cmd": "direct", "action": "leave", "target": {"zone": "nicaieri"}},
        {"cmd": "direct", "action": "goto", "zone": "nicaieri", "target": {"all": True}},
        {"cmd": "puppet", "action": "add", "at": "aici"},
        {"cmd": "puppet", "action": "move", "id": visitor, "at": [100, 100]},
        {"cmd": "puppet", "action": "remove", "id": visitor},
        {"cmd": "puppet", "action": "auto", "id": visitor, "on": True},
        {"cmd": "puppet", "action": "notify", "id": visitor},
        {"cmd": "staff", "action": "add", "role": "pompier"},
        {"cmd": "staff", "action": "add", "role": "securitate", "zone": "nicaieri"},
        {"cmd": "staff", "action": "add", "role": "securitate", "count": 0},
        {"cmd": "staff", "action": "dispatch", "ids": [visitor], "gate": "poarta-vest"},
        {"cmd": "staff", "action": "dispatch", "ids": [staff], "gate": "nicaieri"},
        {"cmd": "staff", "action": "remove", "ids": []},
        {"cmd": "staff", "action": "release", "ids": [staff, visitor]},
        {"cmd": "stand", "id": "senzor-nicaieri", "open": False},
        {"cmd": "stand", "id": "senzor-toaleta-vest"},
        {"cmd": "stand", "id": "senzor-toaleta-vest", "open": False, "servers": 0},
        {"cmd": "challenge", "kind": "vulcan"},
        {"cmd": "challenge", "kind": "medical"},
        {"cmd": "challenge", "kind": "medical", "zone": "arena", "severity": 9},
        {"cmd": "challenge", "kind": "security", "at": [5000, 5000]},
        {"cmd": "challenge", "kind": "gate_surge", "gate": "poarta-arena"},
        {"cmd": "challenge", "kind": "gate_surge", "gate": "poarta-vest", "count": 10},
        {"cmd": "challenge", "kind": "crowd", "zone": "arena", "count": 10},
        {"cmd": "challenge", "kind": "staff_shortage", "share": 2},
        {"cmd": "challenge", "kind": "staff_shortage", "role": "bucătar"},
        {"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-arena"},
        {"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-vest", "duration_s": 5},
        {"cmd": "challenge_clear", "id": 999},
        {"cmd": "challenge_clear", "id": 1},  # the 19:30 surge, over by now
        {"cmd": "challenge_clear", "id": True},
        {"cmd": "wave", "count": 10, "at": [277.0, 341.0], "lead_s": 60},
        {"cmd": "wave", "count": 10, "gate": "poarta-vest", "lead_s": 99999},
        {"cmd": "challenge", "kind": "gate_surge", "gate": "poarta-vest", "lead_s": -1},
        {"cmd": "incident", "kind": "artist_delay", "performance_id": "ian", "delay_s": 7200},
        {"cmd": "incident", "kind": "command", "id": "beraria", "pull": 2},
    ]


@pytest.fixture(scope="module")
def small_pair() -> tuple[Run, Run]:
    """Two emitting runs of the script on a smaller crowd (600 people): every refused
    command is checked with a full digest before and after, which a 6,000-person
    evening would make slow; what a refusal may touch does not depend on the crowd."""
    return play(checkpoints=(), people=600), play(checkpoints=(), people=600)


def trace(e: Engine) -> dict:
    """Everything a refused command could leave behind, the output included."""
    return {
        "state": state_digest(e),
        "id_rng": e.id_rng.getstate(),
        "queue_id_rng": e.queue_id_rng.getstate(),
        "outbox": json.dumps(e.outbox, sort_keys=True),
        "readings_outbox": json.dumps(e.readings_outbox, sort_keys=True),
        "queue_readings_outbox": json.dumps(e.queue_readings_outbox, sort_keys=True),
        "new_devices": list(e.new_devices),
        "offline_queue": json.dumps(e.offline_queue, sort_keys=True),
        "q_reported": list(e.q_reported),
        "q_reported_t": e.q_reported_t.tobytes(),
        "log": len(e.log_entries),  # the engine writes no line for a refusal
        "command_log": json.dumps(e.command_log, sort_keys=True),
    }


def test_refused_commands_change_nothing(small_pair):
    hit, untouched = small_pair
    e = hit.engine
    assert e.t == UNTIL and e.emit
    assert state_digest(e) == state_digest(untouched.engine)
    accepted = []
    before = trace(e)
    for c in refused(e):
        try:
            e.command(json.loads(json.dumps(c)))
        except CommandError:
            pass
        else:
            accepted.append(c)
            before = trace(e)
            continue
        after = trace(e)
        assert [k for k in before if before[k] != after[k]] == [], c
        before = after  # equal to `before` by the line above: the next command's start
    assert accepted == []
    # Ten more minutes: the same evening and the same stream as the engine that never
    # received the refused commands.
    for run in small_pair:
        run.engine.run_until(UNTIL + 600)
        run.stream.drain(run.engine)
    assert hit.stream.hexdigest() == untouched.stream.hexdigest()
    assert hit.stream.counts == untouched.stream.counts
    assert state_digest(e) == state_digest(untouched.engine)


# ---------------------------------------------------------------------- cases 10 and 11


def to_the_end(run: Run, *, walk: bool = False) -> Run:
    """On to `end_t`, with the consistency checks every half hour. With `walk`, the digest
    is taken every half hour too: it raises on any type it does not know, so this shows
    that the walk meets none during the whole evening."""
    e = run.engine
    while e.t < e.end_t:
        e.run_until(min(e.end_t, (e.t // HALF_HOUR + 1) * HALF_HOUR))
        if run.stream is not None:
            run.stream.drain(e)
        check_consistency(e, run)
        if walk:
            state_digest(e)
    run.state[e.t] = state_digest(e)
    return run


def whole(scenario: str, *, walk: bool = False) -> Run:
    e = make(scenario, emit=False)
    run = Run(e, None)
    for t in range(int(HALF_HOUR), int(UNTIL) + 1, int(HALF_HOUR)):  # same checks before
        e.run_until(float(t))
        check_consistency(e, run)
        if walk:
            state_digest(e)
    return to_the_end(run, walk=walk)


def test_a_whole_evening_with_challenges(reference, twin):
    a, b = to_the_end(reference, walk=True), to_the_end(twin)
    end = a.engine.end_t
    assert a.state[end] == b.state[end], where(a, b)
    assert a.stream.hexdigest() == b.stream.hexdigest()
    assert a.problems == [] and b.problems == []
    assert a.engine.challenges_status() == b.engine.challenges_status()


def test_a_whole_demo_evening():
    a, b = whole("seara-demo"), whole("seara-demo")
    end = a.engine.end_t
    assert a.state[end] == b.state[end], where(a, b)
    assert a.problems == [] and b.problems == []


def test_the_golden_evening_twice():
    a, b = whole("seara-mica", walk=True), whole("seara-mica")
    end = a.engine.end_t
    assert a.state[end] == b.state[end], where(a, b)
    assert a.problems == [] and b.problems == []


# ---------------------------------------------------------------------- autowalk


def test_a_real_phone_walking_is_in_the_state():
    """A real phone's autowalk (its own walker, group and generator) is hashed, and the
    same walk gives the same digest twice."""

    def walking():
        e = make("seara-mica", emit=False)
        aid = e.adopt_puppet("telefon-real-1", "Telefonul echipei", 300.0, 300.0)
        e.autowalk_favorites(aid, ["nav", "lil-tecca"])
        e.command({"cmd": "puppet", "action": "auto", "id": aid, "on": True})
        e.run_until(local_to_t("23:30"))
        return e, aid

    (a, aid), (b, _) = walking(), walking()
    assert a.autowalks[aid].stops > 0
    assert state_digest(a) == state_digest(b)
    base = state_summary(a)
    a.autowalks[aid].rng.random()
    assert diff_sections(base, state_summary(a)) == ["autowalk"]


def test_the_autowalk_cache_is_not_state():
    """`_aw_deep` holds static map data: filled or empty, the evening is the same."""
    a, b = make("seara-mica", emit=False), make("seara-mica", emit=False)
    a.run_until(local_to_t("18:00"))
    b.run_until(local_to_t("18:00"))
    zi = WORLD.zone_index["beraria"]
    for entry in WORLD.zone_entries[zi]:
        b._aw_deep_spots(entry, zi)
    assert b._aw_deep and not a._aw_deep
    assert state_digest(a) == state_digest(b)


def test_a_phone_that_walked_and_left():
    """A real phone that walked and was removed, against one that never walked: with the
    autowalk cache out of the state, only the gone marker's own record differs (its
    history, visits, last position and ticket, which `inspect` still shows), so only the
    section `agents` does. The crowd's evening is the same."""

    def run(walk: bool) -> Engine:
        e = make("seara-mica", emit=False)
        e.run_until(local_to_t("18:00"))
        aid = e.adopt_puppet("telefon-real-2", "Telefonul echipei", 300.0, 300.0)
        if walk:
            e.autowalk_favorites(aid, ["nav"])
            e.command({"cmd": "puppet", "action": "auto", "id": aid, "on": True})
        e.run_until(local_to_t("20:00"))
        e.drop_puppet(aid)
        e.run_until(local_to_t("21:00"))
        return e

    walked, still = run(True), run(False)
    assert walked._aw_deep and not still._aw_deep
    assert diff_sections(state_summary(walked), state_summary(still)) == ["agents"]


# ---------------------------------------------------------------------- scheduled commands

SCHEDULED = [
    {"t": local_to_t("18:10"), "kind": "command", "cmd": "zone", "id": "muzeul-planetelor",
     "pull": 0.2},
    {"t": local_to_t("18:40"), "kind": "command", "cmd": "wave", "gate": "poarta-est",
     "count": 80, "spread_s": 120, "lead_s": 600},
    {"t": local_to_t("19:15"), "kind": "command", "cmd": "gate", "id": "poarta-vest",
     "lanes": 3},
]  # fmt: skip
SCHEDULED_UNTIL = "21:00"


def scheduled(items) -> tuple[Engine, StreamDigest]:
    """`seara-mica` with scenario lines added, drained every 600 s like the CLI."""
    scenario = with_incidents(load_scenario("seara-mica"), items)
    e = Engine(WORLD, LINEUP, scenario, {}, emit=True)
    stream = StreamDigest()
    until = local_to_t(SCHEDULED_UNTIL)
    while e.t < until:
        e.run_until(min(until, (e.t // 600 + 1) * 600))
        stream.drain(e)
    return e, stream


def test_scheduled_commands_are_deterministic(tmp_path):
    """`kind = "command"` lines, which only a scenario can issue: the same evening twice
    in this process and once in another, and not the evening without them."""
    path = tmp_path / "incidents.json"
    path.write_text(json.dumps(SCHEDULED), encoding="utf-8")
    other = subprocess.Popen(
        [sys.executable, "-m", "festflow_sim.engine.digest", "--scenario", "seara-mica",
         "--until", SCHEDULED_UNTIL, "--incidents", str(path)],
        cwd=SIM_DIR, env={**os.environ, "PYTHONHASHSEED": "77"},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )  # fmt: skip
    (a, sa), (b, sb) = scheduled(SCHEDULED), scheduled(SCHEDULED)
    assert state_digest(a) == state_digest(b)
    assert sa.hexdigest() == sb.hexdigest() and sa.counts == sb.counts
    # They ran, and as the scenario's own: not in the operator's command log.
    assert a.zone_pull[WORLD.zone_index["muzeul-planetelor"]] == 0.2
    assert a.gates[WORLD.gate_index["poarta-vest"]].lanes == 3
    assert len(a.waves) == 1 and a.command_log == []
    plain, plain_stream = scheduled([])
    assert state_digest(plain) != state_digest(a)
    assert plain_stream.hexdigest() != sa.hexdigest()
    out, err = other.communicate(timeout=600)
    assert other.returncode == 0, err
    assert json.loads(out) == {
        "t": a.t,
        "state": state_digest(a),
        "stream": sa.hexdigest(),
        "counts": sa.counts,
    }


# ---------------------------------------------------------------------- an outage


def test_held_events_show_in_the_stream_after_the_outage():
    """The known limit: held events are output, so two runs that hold different events in
    the middle of an outage agree in state and stream; the stream tells them apart as
    soon as the network is back."""
    runs = [(make("seara-mica"), StreamDigest()) for _ in range(2)]
    for e, stream in runs:
        e.run_until(local_to_t("18:30"))
        e.command({"cmd": "incident", "kind": "network_outage", "duration_s": 1200})
        e.run_until(local_to_t("18:40"))
        stream.drain(e)
    (a, sa), (b, sb) = runs
    assert b.offline_queue and b.offline_queue == a.offline_queue
    b.offline_queue.pop()  # one held event lost
    assert state_digest(a) == state_digest(b)
    assert sa.hexdigest() == sb.hexdigest()
    for e, stream in runs:
        e.run_until(local_to_t("19:00"))
        stream.drain(e)
    assert not a.offline_queue and not b.offline_queue
    assert sa.hexdigest() != sb.hexdigest()
    assert sa.counts["events"] == sb.counts["events"] + 1
    assert state_digest(a) == state_digest(b)


def test_file_wall_time():
    """Not a check: prints how long the file took so far (it runs last)."""
    print(f"\ntest_determinism.py: {time.perf_counter() - STARTED:.1f} s")
