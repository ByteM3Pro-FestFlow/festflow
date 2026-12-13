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

No test changes a module fixture that another test reads: the fixtures do all their work
when they are built (the reference runs go on to the end of the evening there) and are
only read afterwards. The tests that change an engine build their own, except the case 5
mutations, which undo each change and check that the fixture is back as it was.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import json
import math
import os
import random
import subprocess
import sys
import textwrap
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from festflow_sim.engine import CommandError, Engine, load_scenario
from festflow_sim.engine import digest as digest_module
from festflow_sim.engine.autowalk import AutoWalk
from festflow_sim.engine.core import VISITOR, Agent, GateState, Group
from festflow_sim.engine.digest import (
    AGENT_EXCLUDED,
    EXCLUDED,
    SECTION_NAMES,
    SECTIONS,
    ScriptError,
    StreamDigest,
    beyond_live,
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
EARLY = local_to_t("21:00")  # where case 4 stops: after the commands it changes
CHECKPOINTS = (local_to_t("19:00"), EARLY, local_to_t("22:45"))
HALF_HOUR = 1800.0
HALF_HOURS = tuple(float(t) for t in range(int(HALF_HOUR), int(UNTIL) + 1, int(HALF_HOUR)))
WATCHED = tuple(sorted({*CHECKPOINTS, *HALF_HOURS}))  # the reference and case 3 record here
STARTED = time.perf_counter()


def upto(until: float, script=SCRIPT) -> list[dict]:
    """The commands of the script up to `until` (`run_script` refuses any after it)."""
    return [entry for entry in script if entry["t"] <= until]


def make(scenario=SCENARIO, emit=True, **overrides) -> Engine:
    return Engine(WORLD, LINEUP, load_scenario(scenario), overrides, emit=emit)


@dataclass
class Run:
    """What a run leaves behind: the engine, and its fingerprints at every checkpoint."""

    engine: Engine
    stream: StreamDigest | None
    state: dict = field(default_factory=dict)  # t -> state digest
    summaries: dict = field(default_factory=dict)  # t -> state summary
    streams: dict = field(default_factory=dict)  # t -> (stream digest, counts)
    problems: list = field(default_factory=list)  # failed consistency checks, invariants
    results: dict = field(default_factory=dict)
    final: dict = field(default_factory=dict)  # read at the end of the evening

    def summary(self) -> dict:
        return state_summary(self.engine)

    def record(self) -> None:
        e = self.engine
        self.summaries[e.t] = summary = state_summary(e)
        self.state[e.t] = combine(summary)
        if self.stream is not None:
            self.streams[e.t] = (self.stream.hexdigest(), dict(self.stream.counts))
        self.problems += [(e.local(), "beyond_live", name) for name in beyond_live(e)]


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
    """Run the script; at every checkpoint (and at `until`) record both digests and the
    state summary. With `emit`, the stream is drained at every stop and by `advance`, if
    it drains."""
    e = make(scenario, emit=emit, **overrides)
    run = Run(e, StreamDigest() if emit else None)

    def stop(engine: Engine) -> None:
        if run.stream is not None:
            run.stream.drain(engine)
        if engine.t in checkpoints or engine.t == until:
            run.record()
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


def every(step: float, each):
    """An `advance` that stops at every multiple of `step` seconds on the way and calls
    `each(engine, run)` there. With a step such as 47.3 s the stops fall between the
    dispatcher's 30-second cycles, where a server's reads fall too."""

    def advance(e: Engine, target: float, run: Run) -> None:
        k = math.floor(e.t / step) + 1
        while e.t < target:
            while k * step <= e.t:
                k += 1
            nxt = k * step
            e.run_until(min(target, nxt))
            if e.t == nxt:
                each(e, run)

    return advance


def check_consistency(e: Engine, run: Run) -> None:
    """Every half hour: the engine's consistency checks, and the invariant the digest
    relies on (rows beyond the live range hold their fill value)."""
    if e.t % HALF_HOUR == 0:
        run.problems += [(e.local(), f) for f in failures(e)]
        run.problems += [(e.local(), "beyond_live", name) for name in beyond_live(e)]


def where(a: Run, b: Run, t: float | None = None) -> str:
    """The sections in which two runs differ: at `t` from what they recorded, else now."""
    if t is not None:
        return f"la {a.engine.local(t)}: {diff_sections(a.summaries[t], b.summaries[t])}"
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
            "23:30",
        ],
        cwd=SIM_DIR,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


# ---------------------------------------------------------------------- the runs
#
# Built once, then only read: each fixture does all of its work here, the reference runs
# included, which go on to the end of the evening for cases 10 and 11.


@pytest.fixture(scope="module")
def processes():
    """Case 8 runs in two other processes, to 23:30; they start first and work alongside."""
    procs = [cli("0"), cli("4242")]
    yield procs
    for p in procs:
        if p.poll() is None:
            p.kill()


@pytest.fixture(scope="module")
def reference(processes) -> Run:
    """Straight to each command time and to every half hour, drained at each of them and
    recorded at every half hour; then on to the end of the evening (`to_the_end`)."""
    return to_the_end(play(checkpoints=WATCHED), walk=True)


@pytest.fixture(scope="module")
def twin(reference) -> Run:
    """The same run again, clock in 30-second steps, drained every 30 s, with the
    consistency checks every half hour; then on to the end of the evening."""
    return to_the_end(play(advance=in_grid(30.0, drain=30.0, each=check_consistency)))


@pytest.fixture(scope="module")
def chopped(reference) -> Run:
    return play(advance=sliced)


@pytest.fixture(scope="module")
def quiet(reference) -> Run:
    return play(emit=False)


# ---------------------------------------------------------------------- the script


# Incident kinds only a scenario file can issue. The engine refuses them from the operator:
# for `command`, `Engine.incident` takes the line's own `cmd` as the command to run, and an
# operator's line has `cmd = "incident"`, which is not one a scenario may schedule
# (`SCRIPTED_COMMANDS`; PROTOCOL.md, „Comenzi programate”). Case 9 sends one and checks the
# refusal. Each kind is covered by a case of its own below.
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


@pytest.mark.parametrize(
    "bad",
    [
        "$crew",  # no key
        "$crew.",  # empty key
        "$crew ids",  # not the exact form
        "$ 5 lei",
        "$$crew.ids",
        "$crew.ids.x",  # a list needs an index
        "$crew.ids.7",  # no such element
        "$crew.nothing",  # no such key
        "$later.id",  # no earlier command declared `later`
        "$ch.challenge_id.0",  # a number has no parts
    ],
)
def test_a_placeholder_that_cannot_be_filled_raises(bad):
    results = {"crew": {"ids": [41, 42]}, "ch": {"challenge_id": 3}}
    with pytest.raises(ScriptError):
        resolve({"cmd": "staff", "ids": bad}, results)


def test_run_script_never_misapplies():
    """A command is applied at its own time or not at all: `run_script` raises instead."""
    gate = {"cmd": "gate", "id": "poarta-vest", "lanes": 3}
    e = make("seara-mica", emit=False)
    e.run_until(600)
    with pytest.raises(ScriptError, match="înainte"):  # its time has passed
        run_script(e, [{"t": 300, "command": gate}], 1200)
    assert e.t == 600 and e.command_log == []
    with pytest.raises(ScriptError, match="după"):  # it would be left unapplied
        run_script(e, [{"t": 900, "command": gate}, {"t": 1500, "command": gate}], 1200)
    assert e.t == 600 and e.command_log == []

    def overshoot(eng, t):
        eng.run_until(t + 1)

    with pytest.raises(ScriptError, match="în loc de"):
        run_script(e, [{"t": 900, "command": gate}], 1200, advance=overshoot)
    assert e.t == 901 and e.command_log == []

    def short(eng, t):
        eng.run_until(t - 1)

    with pytest.raises(ScriptError, match="în loc de"):
        run_script(e, [{"t": 1000, "command": gate}], 1200, advance=short)
    assert e.command_log == []
    with pytest.raises(ScriptError):  # a placeholder no command declared: nothing applied
        run_script(e, [{"t": 1100, "command": {**gate, "lanes": "$x.lanes"}}], 1200)
    assert e.command_log == []
    # And the right way still works, a command at the engine's own time included.
    assert e.t == 1100
    run_script(e, [{"t": 1100, "command": gate}, {"t": 1200, "command": gate}], 1200)
    assert [c["t"] for c in e.command_log] == [1100, 1200]


# ---------------------------------------------------------------------- the digest itself


def test_every_attribute_is_placed_or_excluded():
    """Nothing in the engine lands in `other` by accident, and every exclusion says why."""
    e = make(emit=False)
    names = set(vars(e))
    assert names - set(SECTIONS) - set(EXCLUDED) == set(), "atribute fără secțiune"
    assert set(EXCLUDED) <= names
    assert all(len(reason) > 20 for reason in EXCLUDED.values())
    assert set(SECTIONS.values()) <= set(SECTION_NAMES)


def own_slots(cls) -> list[str]:
    """A class's slots, read here and not through the digest."""
    return [n for k in reversed(cls.__mro__) for n in getattr(k, "__slots__", ())]


def test_what_is_left_out_is_pinned():
    """Leaving something out of the state is a visible change to this test: the excluded
    engine attributes and the fields written for each table class are listed here."""
    assert set(EXCLUDED) == {
        "_aw_deep", "_consistency", "_failed_checks", "_seq", "cap", "command_log", "emit",
        "id_rng", "lineup", "log_entries", "new_devices", "offline_queue", "outbox",
        "q_reported", "q_reported_t", "queue_id_rng", "queue_readings_outbox",
        "readings_outbox", "scenario", "stand_index", "stands", "world",
    }  # fmt: skip
    assert set(AGENT_EXCLUDED) == {"device_id"}  # written as None for a simulated phone only
    agent = [
        "id", "kind", "ticket", "app", "group", "wave", "speed", "ox", "oy", "state", "epoch",
        "node", "edge", "s", "zone", "entry", "queue", "q_t", "steps", "leg", "goal", "manual",
        "arrived_t", "gone_t", "history", "visits", "role", "post", "label", "device_id",
        "external", "at_post", "pinned", "home", "need", "challenge", "shift", "moved_t",
        "lane",
    ]  # fmt: skip
    group = [
        "id", "members", "ticket", "favs", "profile", "arrive_t", "gate", "leave_t", "wave",
        "goal", "seq", "lead", "origin_m", "scripted", "avoid", "first_goal", "arrived",
        "stay_s",
    ]  # fmt: skip
    gate = [
        "info", "open", "lanes", "staff", "queue", "in_total", "out_total", "busy", "epoch",
        "wait_s", "joined", "closed_t", "queued_t", "closed_rate", "closed_lanes",
    ]  # fmt: skip
    assert digest_module._AGENT_SLOTS == agent == own_slots(Agent)
    assert digest_module._GROUP_SLOTS == group == own_slots(Group)
    assert gate == digest_module._GATE_SLOTS
    # The two gate fields not in the gate's row are the sensor windows, hashed in `sensors`.
    assert [n for n in own_slots(GateState) if n not in gate] == ["win_in", "win_out"]


def generators(e: Engine) -> dict:
    """The state of every generator of the engine, the output ones and each real phone's
    autowalk included, and the event counter."""
    out: dict = {"_seq": e._seq}
    for name, v in sorted(vars(e).items()):
        if isinstance(v, random.Random):
            out[name] = v.getstate()
        elif isinstance(v, np.random.Generator):
            out[name] = v.bit_generator.state
    for aid, aw in sorted(e.autowalks.items()):
        for name in own_slots(AutoWalk):
            v = getattr(aw, name, None)
            if isinstance(v, random.Random):
                out[f"autowalk[{aid}].{name}"] = v.getstate()
            elif isinstance(v, np.random.Generator):
                out[f"autowalk[{aid}].{name}"] = v.bit_generator.state
    return out


def test_digest_is_pure_and_fast(quiet):
    e = quiet.engine
    before = generators(e)
    assert {"rng", "nprng", "queue_rng", "id_rng", "queue_id_rng", "_seq"} <= set(before)
    started = time.perf_counter()
    first = state_digest(e)
    seconds = time.perf_counter() - started
    assert first == quiet.state[UNTIL]  # taken on the way, at 23:30: the same again
    assert state_digest(e) == first
    assert combine(state_summary(e)) == first
    assert generators(e) == before
    print(f"\nstate_digest, {len(e.agents)} oameni pe listă la 23:30: {seconds * 1000:.0f} ms")
    assert seconds < 1.5  # well under a second on a quiet machine; generous for CI
    # With a real phone walking on its own: its generator is left alone as well.
    rich = varied()
    before = generators(rich)
    assert any(k.startswith("autowalk[") for k in before)
    first = state_digest(rich)
    assert state_digest(rich) == first and generators(rich) == before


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
    assert set(twin.state) == {*CHECKPOINTS, UNTIL, twin.engine.end_t}
    for t, digest in twin.state.items():
        assert reference.state[t] == digest, where(reference, twin, t)
    for t, stream in twin.streams.items():
        assert reference.streams[t] == stream, twin.engine.local(t)
    assert reference.engine.command_log == twin.engine.command_log
    assert len(reference.engine.command_log) == len(SCRIPT)


# ---------------------------------------------------------------------- case 2


def test_slicing_does_not_change_the_evening(reference, chopped):
    assert set(chopped.state) == {*CHECKPOINTS, UNTIL}
    for t, digest in chopped.state.items():
        assert reference.state[t] == digest, where(reference, chopped, t)
    assert chopped.streams[UNTIL] == reference.streams[UNTIL]
    assert chopped.engine.command_log == reference.engine.command_log


# ---------------------------------------------------------------------- case 3


def readers(e: Engine) -> dict:
    """Everything the control room and the server read: `hello` (at every connection),
    `status`, the frame, the checks, staffing, challenges, series and `inspect`."""
    visitor = next(a.id for a in e.agents if a.kind == VISITOR and a.app)
    staff = e.staff_list[0].id if e.staff_list else visitor
    targets = [
        {"agent": visitor},
        {"agent": staff},
        {"group": 1},
        {"zone": "arena"},
        {"gate": "poarta-vest"},
        {"path": "j-nord-2--j-food-corner"},
        {"region": {"x": 300, "y": 300, "r": 60}},
    ]
    if e.waves:
        targets.append({"wave": min(e.waves)})
    return {
        "hello": e.hello,
        "status": e.status,
        "frame": lambda: e.frame(reported=True),
        "check_consistency": e.check_consistency,
        "staffing_status": e.staffing_status,
        "challenges_status": e.challenges_status,
        "series": lambda: e.series(None),
        "inspect": lambda: [e.inspect(t) for t in targets],
    }


def observe(e: Engine, run: Run) -> None:
    for read in readers(e).values():
        read()


@pytest.mark.parametrize("step", [60.0, 47.3, 13.7], ids=["minute", "47.3s", "13.7s"])
def test_observation_is_free(reference, step):
    """Read the engine like the server does, at every `step` simulated seconds: on the
    minute grid, and at two cadences that fall between the dispatcher's 30-second cycles.
    The state is compared at every half hour (the digest, taken there, is a read too)."""
    looked = play(advance=every(step, observe), checkpoints=WATCHED)
    assert set(looked.state) == set(WATCHED)
    differ = [where(reference, looked, t) for t in WATCHED if looked.state[t] != reference.state[t]]
    assert differ == []
    assert looked.streams[UNTIL] == reference.streams[UNTIL]
    assert looked.problems == []


def five_challenges() -> Engine:
    """600 people and five staffed challenges at once, opened off the 30-second grid."""
    e = make(emit=False, people=600, staff_medical=6, staff_security=14, seed=4242)
    e.run_until(local_to_t("19:00") + 3.7)
    for c in (
        {"cmd": "challenge", "kind": "medical", "zone": "beraria", "severity": 3},
        {"cmd": "challenge", "kind": "security", "zone": "scena-centrala", "guards": 5},
        {"cmd": "challenge", "kind": "medical", "at": [300, 376], "severity": 3},
        {"cmd": "challenge", "kind": "security", "gate": "poarta-vest", "guards": 6},
        {"cmd": "challenge", "kind": "security", "zone": "arena", "guards": 3},
    ):
        e.command(c)
    return e


def test_reading_between_dispatcher_cycles_is_free():
    """Reads that fall between the dispatcher's 30-second cycles, while challenges are
    being worked: each reader, on its own, leaves the state as it was (the digest just
    before and just after it); and an evening read every 0.773 s for a quarter of an hour
    is the evening nobody read."""
    e = five_challenges()
    start = e.t
    writes = {}
    for k in range(1, 25):
        e.run_until(start + k * 47.3)
        name, read = list(readers(e).items())[k % 8]
        before = state_summary(e)
        read()
        if state_summary(e) != before:
            writes.setdefault(name, (e.local(), diff_sections(before, state_summary(e))))
    assert writes == {}

    unread, read = five_challenges(), five_challenges()
    run = Run(read, None)
    t, stop = unread.t, local_to_t("19:15")
    while t < stop:
        t = min(stop, t + 0.773)
        unread.run_until(t)
        read.run_until(t)
        observe(read, run)
    for t in (local_to_t("19:45"), local_to_t("20:30")):
        unread.run_until(t)
        read.run_until(t)
        assert diff_sections(state_summary(unread), state_summary(read)) == [], read.local()


# ---------------------------------------------------------------------- case 4


def shifted(entry_index: int, **change) -> list[dict]:
    script = json.loads(json.dumps(SCRIPT))
    entry = script[entry_index]
    if "t" in change:
        entry["t"] = change.pop("t")
    entry["command"].update(change)
    return script


def test_the_digest_is_not_blind():
    """Each run stops at 21:00, after the changed command: a difference cannot vanish. On
    600 people: what is proved is that one small change moves the digest, whatever the
    size of the crowd."""

    def quick(script=SCRIPT, **kw):
        run = play(emit=False, checkpoints=(), until=EARLY, script=upto(EARLY, script),
                   people=600, **kw)  # fmt: skip
        return run.state[EARLY]

    base = quick()
    assert quick() == base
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


def _per_agent(e: Engine) -> list[str]:
    return [
        name
        for name, v in sorted(vars(e).items())
        if type(v) is np.ndarray and v.ndim == 1 and len(v) == e.cap
    ]


def test_rows_beyond_the_live_range_hold_their_fill_value(pair):
    """The digest hashes per-agent arrays over the live range only. That is sound only
    while every row beyond it holds its fill value, since the next agent created takes
    the next row as it is. So: the invariant holds (and is checked through every whole
    evening, `check_consistency`); a row written beyond the range is caught by the
    invariant, not by the digest; such a row does change a later evening; the edge of the
    live range is hashed; a different growth history is the same state."""
    a, b, base = pair
    assert beyond_live(b) == []
    i = len(b.agents) + 3
    assert i < b.cap
    undo = [_item(b.AX, i, 123.0), _item(b.STATE, i, 5), _item(b.CONF, i, 4)]
    try:
        assert state_summary(b) == base  # the digest does not see it ...
        assert beyond_live(b) == ["AX", "CONF", "STATE"]  # ... the invariant does
    finally:
        for u in undo:
            u()
    last = len(b.agents) - 1  # the edge of the live range is still inside it
    undo = _item(b.AX, last, b.AX[last] + 1.0)
    try:
        assert diff_sections(base, state_summary(b)) == ["agents"]
    finally:
        undo()
    assert state_summary(b) == base

    # Why the invariant matters: rows written beyond the live range, then a wave whose
    # people take those rows. The same digest before the wave, another evening after it.
    clean, dirty = make("seara-mica", emit=False), make("seara-mica", emit=False)
    for e in (clean, dirty):
        e.run_until(local_to_t("18:00"))
    live = len(dirty.agents)
    for name in _per_agent(dirty):
        v = getattr(dirty, name)
        v[live : live + 200] = True if v.dtype == bool else 1
    assert state_digest(dirty) == state_digest(clean) and beyond_live(dirty)
    for e in (clean, dirty):
        e.command({"cmd": "wave", "count": 100, "gate": "poarta-vest", "spread_s": 60})
        e.run_until(local_to_t("18:30"))
    assert state_digest(dirty) != state_digest(clean)

    before, cap = state_digest(clean), clean.cap
    clean._grow()  # another growth history, the same evening
    assert clean.cap == 2 * cap and state_digest(clean) == before and beyond_live(clean) == []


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
    for t, digest in quiet.state.items():
        assert reference.state[t] == digest, where(reference, quiet, t)
    # Drained every 30 s (twin) and every 3,000 s (chopped): the same stream.
    assert twin.streams[UNTIL] == chopped.streams[UNTIL] == reference.streams[UNTIL]
    assert all(n > 0 for n in reference.streams[UNTIL][1].values()), reference.streams[UNTIL]


# ---------------------------------------------------------------------- case 7

# During the evening, other sensor windows and playback speeds (the server sets both).
OTHER_VIEW = {
    local_to_t("18:05"): lambda e: e.set_sensor_window(10),
    local_to_t("19:20"): lambda e: e.set_playback_speed(1.0),
    local_to_t("20:10"): lambda e: e.set_sensor_window(120),
    local_to_t("21:20"): lambda e: e.set_playback_speed(600.0),
    local_to_t("22:30"): lambda e: e.set_sensor_window(7),
}


def test_sensor_window_and_playback_speed_do_not_steer():
    """Runs of its own, on 600 people: the same script with and without the changes."""

    def view(e: Engine, run: Run) -> None:
        if e.t in OTHER_VIEW:
            OTHER_VIEW[e.t](e)

    plain = play(people=600, checkpoints=())
    other = play(people=600, checkpoints=tuple(OTHER_VIEW), on_stop=view)
    assert other.stream.counts["readings"] > plain.stream.counts["readings"]
    assert other.stream.hexdigest() != plain.stream.hexdigest()
    differ = diff_sections(plain.summaries[UNTIL], other.summaries[UNTIL])
    # The sensor window is state of its own; the playback speed only shapes a real
    # phone's autowalk. Nothing else may move.
    assert differ == ["autowalk", "sensors"]
    other.engine.set_playback_speed(plain.engine.playback_speed)
    assert diff_sections(plain.summary(), other.summary()) == ["sensors"]


# ---------------------------------------------------------------------- case 8


def test_same_evening_in_other_processes(reference, processes):
    """Two other processes, other `PYTHONHASHSEED`s, to 23:30 (past every command)."""
    lines = []
    for p in processes:
        out, err = p.communicate(timeout=600)
        assert p.returncode == 0, err
        lines.append(out.strip())
    assert lines[0] == lines[1]
    got = json.loads(lines[0])
    stream, counts = reference.streams[UNTIL]
    assert got == {"t": UNTIL, "state": reference.state[UNTIL], "stream": stream, "counts": counts}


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
        # The same id twice: refused whole, not applied once and then refused.
        {"cmd": "staff", "action": "remove", "ids": [staff, staff]},
        {"cmd": "staff", "action": "dispatch", "ids": [staff, staff], "gate": "poarta-vest"},
        {"cmd": "staff", "action": "release", "ids": [staff, staff]},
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


def test_refused_commands_change_nothing():
    """Two emitting runs of the script of their own, on 600 people: every refused command
    is checked with a full digest, which a 6,000-person evening would make slow; what a
    refusal may touch does not depend on the size of the crowd."""
    hit, untouched = play(checkpoints=(), people=600), play(checkpoints=(), people=600)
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
    for run in (hit, untouched):
        run.engine.run_until(UNTIL + 600)
        run.stream.drain(run.engine)
    assert hit.stream.hexdigest() == untouched.stream.hexdigest()
    assert hit.stream.counts == untouched.stream.counts
    assert state_digest(e) == state_digest(untouched.engine)


# ---------------------------------------------------------------------- cases 10 and 11


def to_the_end(run: Run, *, walk: bool = False) -> Run:
    """On to `end_t`, with the consistency checks and the fill-value invariant every half
    hour. With `walk`, the state is recorded every half hour too: the digest raises on any
    type it does not know, so this shows that the walk meets none during the whole
    evening. At the end: the state, the stream and what `challenges_status` reports."""
    e = run.engine
    while e.t < e.end_t:
        e.run_until(min(e.end_t, (e.t // HALF_HOUR + 1) * HALF_HOUR))
        if run.stream is not None:
            run.stream.drain(e)
        check_consistency(e, run)
        if walk:
            run.record()
    run.record()
    run.final["challenges"] = e.challenges_status()
    return run


def whole(scenario: str, *, walk: bool = False) -> Run:
    e = make(scenario, emit=False)
    run = Run(e, None)
    for t in HALF_HOURS:  # the same checks before 23:30
        e.run_until(t)
        check_consistency(e, run)
        if walk:
            run.record()
    return to_the_end(run, walk=walk)


def test_a_whole_evening_with_challenges(reference, twin):
    """The fixtures went on to the end of the evening when they were built."""
    end = reference.engine.end_t
    assert reference.engine.t == twin.engine.t == end
    assert reference.state[end] == twin.state[end], where(reference, twin, end)
    assert reference.streams[end] == twin.streams[end]
    assert reference.problems == [] and twin.problems == []
    assert reference.final["challenges"] == twin.final["challenges"]
    assert len(reference.state) == len(WATCHED) + 14  # every half hour to 06:30


def test_a_whole_demo_evening():
    a, b = whole("seara-demo"), whole("seara-demo")
    end = a.engine.end_t
    assert a.state[end] == b.state[end], where(a, b, end)
    assert a.problems == [] and b.problems == []


def test_the_golden_evening_twice():
    a, b = whole("seara-mica", walk=True), whole("seara-mica")
    end = a.engine.end_t
    assert a.state[end] == b.state[end], where(a, b, end)
    assert a.problems == [] and b.problems == []


# ---------------------------------------------------------------------- every field


def varied() -> Engine:
    """A small engine (600 people) with as much as possible going on at once: a challenge
    being worked, staff added, a closed gate, a group held in manual mode, a wave
    announced and still on the road, a real phone walking on its own, a puppet, a closed
    alley and zone, an evacuation, people sent somewhere by hand and a network outage."""
    e = make(emit=False, people=600, staff_medical=6, staff_security=14)
    e.run_until(local_to_t("19:00"))
    e.command({"cmd": "challenge", "kind": "medical", "zone": "beraria", "severity": 3})
    e.command({"cmd": "challenge", "kind": "security", "zone": "scena-centrala", "guards": 3})
    e.command({"cmd": "staff", "action": "add", "role": "securitate", "count": 2, "zone": "arena"})
    aid = e.adopt_puppet("telefon-real-varied", "Telefonul echipei", 300.0, 300.0)
    e.autowalk_favorites(aid, ["nav", "lil-tecca"])
    e.command({"cmd": "puppet", "action": "auto", "id": aid, "on": True})
    e.command({"cmd": "puppet", "action": "add", "at": [277.0, 198.0]})
    e.command({"cmd": "path", "id": "j-rond-vest--j-food-corner", "closed": True})
    e.command({"cmd": "zone", "id": "sala-comedie", "closed": True})
    e.command({"cmd": "incident", "kind": "evacuate", "zone_id": "muzeul-planetelor"})
    e.command({"cmd": "direct", "action": "goto", "zone": "beraria",
               "target": {"region": {"x": 366, "y": 312, "r": 60}}})  # fmt: skip
    e.run_until(local_to_t("19:10"))
    e.command({"cmd": "gate", "id": "poarta-est", "open": False})
    e.command({"cmd": "mode", "mode": "manual"})
    e.command({"cmd": "wave", "count": 60, "gate": "poarta-vest", "spread_s": 60})
    e.command({"cmd": "wave", "count": 80, "gate": "poarta-vest", "lead_s": 1500,
               "spread_s": 300})  # fmt: skip
    e.command({"cmd": "incident", "kind": "network_outage", "duration_s": 900})
    e.run_until(local_to_t("19:15"))
    assert e.held and e.autowalks and any(c.state == "working" for c in e.challenges.values())
    assert any(not g.arrived for g in e._pending_groups) and not e.gates[1].open
    return e


def _is_map(v) -> bool:
    return type(v).__module__.startswith(("festflow_sim.demo_map", "festflow_sim.engine.world"))


def _is_engine_object(v) -> bool:
    return type(v).__module__.startswith("festflow_sim.") and not callable(v) and not _is_map(v)


def _fields(o) -> list[str]:
    if dataclasses.is_dataclass(o):
        return [f.name for f in dataclasses.fields(o)]
    names = own_slots(type(o))
    return names + (sorted(vars(o)) if hasattr(o, "__dict__") else [])


def _samples(e: Engine) -> dict:
    """The first object of each engine class reachable from the hashed attributes."""
    found: dict = {}
    seen: set[int] = set()
    stack = [getattr(e, n) for n in sorted(vars(e), reverse=True) if n not in EXCLUDED]
    while stack:
        v = stack.pop()
        if id(v) in seen:
            continue
        seen.add(id(v))
        if isinstance(v, (list, tuple, deque, set, frozenset)):
            stack.extend(reversed(list(v)))
        elif isinstance(v, dict):
            stack.extend(reversed([*v.keys(), *v.values()]))
        elif _is_engine_object(v):
            found.setdefault(type(v).__name__, v)
            stack.extend(reversed([getattr(v, n, None) for n in _fields(v)]))
    return found


def _change_in_place(v):
    """Change a mutable value in place, by one step of its own kind; returns the undo."""
    t = type(v)
    if t is random.Random:
        state = v.getstate()
        v.random()
        return lambda: v.setstate(state)
    if t is np.random.Generator:
        state = v.bit_generator.state
        v.random()
        return lambda: setattr(v.bit_generator, "state", state)
    if t is np.ndarray:
        old = v.flat[0].copy()
        if v.dtype == bool:
            v.flat[0] = not old
        elif v.dtype.kind == "f":
            v.flat[0] = math.nextafter(float(old), math.inf) if math.isfinite(old) else 0.0
        else:
            v.flat[0] = (int(old) + 1) % (np.iinfo(v.dtype).max + 1)
        return lambda: v.flat.__setitem__(0, old)
    if t is list or (t is deque and v.maxlen is None):
        if v:
            x = v.pop()
            return lambda: v.append(x)
        v.append(0)
        return v.pop
    if t is deque:
        if len(v) == v.maxlen:
            x = v.popleft()
            return lambda: v.appendleft(x)
        v.append(0)
        return v.pop
    if t is dict:
        items = list(v.items())
        if items:
            del v[items[0][0]]
        else:
            v["zz-new"] = 1

        def undo():
            v.clear()
            v.update(items)

        return undo
    if t is set:
        if v:
            x = next(iter(v))
            v.discard(x)
            return lambda: v.add(x)
        v.add(0)
        return lambda: v.discard(0)
    return None


def _changed(v):
    """Another value of an immutable one: one step of its own kind."""
    t = type(v)
    if t is bool or t is np.bool_:
        return not v
    if t is int or isinstance(v, np.integer):
        return v + 1
    if t is float or isinstance(v, np.floating):
        return math.nextafter(float(v), math.inf) if math.isfinite(v) else 0.0
    if t is str:
        return v + "x"
    if v is None:
        return 0
    if t is tuple:
        return v[:-1] if v else (0,)
    if t is datetime:
        return v + timedelta(seconds=1)
    if _is_engine_object(v):
        return None  # a reference to another engine object: dropped
    raise TypeError(f"nicio schimbare generică pentru {t.__module__}.{t.__qualname__}")


def _change(obj, name):
    v = getattr(obj, name)
    undo = _change_in_place(v)
    if undo is not None:
        return undo
    setattr(obj, name, _changed(v))
    return lambda: setattr(obj, name, v)


# The engine classes the digest writes field by field; a new one is a visible change here.
HASHED_CLASSES = {
    "Agent", "AutoWalk", "Challenge", "GateState", "Goal", "Group", "Need", "Performance",
}  # fmt: skip

# Fields a generic change cannot handle, each with the change made instead.
EXPLICIT = {
    # The gate's static map record, written as its id: point it at another gate's.
    "GateState.info": lambda e, o: _swap(o, "info", e.gates[o.info.index - 1].info),
    # The marker an autowalk moves, written by reference: point it at another agent.
    "AutoWalk.agent": lambda e, o: _swap(o, "agent", e.agents[0]),
    # Excluded for a simulated phone (AGENT_EXCLUDED); hashed for a real one.
    "Agent.device_id": lambda e, o: _change(
        next(a for a in e.agents if a.external), "device_id"
    ),
}  # fmt: skip


def _swap(obj, name, value):
    old = getattr(obj, name)
    assert value is not old
    setattr(obj, name, value)
    return lambda: setattr(obj, name, old)


def test_every_field_moves_the_digest():
    """One change of the right kind to every engine attribute that is not excluded and to
    every field of every engine object the digest writes, on a varied engine: each one
    must move the digest. A field the digest forgot fails here."""
    e = varied()
    base = state_summary(e)
    silent: list[str] = []

    def probe(label, apply):
        undo = apply()
        try:
            if state_summary(e) == base:
                silent.append(label)
        finally:
            undo()

    for name in sorted(vars(e)):
        if name not in EXCLUDED:
            probe(f"Engine.{name}", lambda n=name: _change(e, n))
    samples = _samples(e)
    assert set(samples) == HASHED_CLASSES
    for cname, o in sorted(samples.items()):
        for name in _fields(o):
            label = f"{cname}.{name}"
            if label in EXPLICIT:
                probe(label, lambda f=EXPLICIT[label], o=o: f(e, o))
            else:
                probe(label, lambda o=o, n=name: _change(o, n))
    # The pending events, element by element: time, kind, object, argument.
    heap = e._heap
    i = next(i for i, ev in enumerate(heap) if ev[3] is not None and ev[4] is not None)
    for k, part in ((0, "time"), (2, "kind"), (3, "object"), (4, "argument")):

        def apply(k=k):
            old = heap[i]
            heap[i] = (*old[:k], _changed(old[k]), *old[k + 1 :])
            return lambda: heap.__setitem__(i, old)

        probe(f"Engine._heap[{i}].{part}", apply)
    assert silent == []
    assert state_summary(e) == base
    # What must not move it: the sequence numbers renumbered with their order kept.
    old = list(heap)
    heap[:] = [(t, seq + 1000, *rest) for t, seq, *rest in heap]
    try:
        assert state_summary(e) == base
    finally:
        heap[:] = old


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
