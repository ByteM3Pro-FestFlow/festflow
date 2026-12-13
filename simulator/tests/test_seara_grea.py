"""`seara-grea`: the evening with the most mishaps, and proof that each of them leaves the
operations agent something to win with an action it has.

Seven acts, sixteen scripted mishaps, two or three at once. The evening runs in three
modes, once per test session each: `off` (nobody moves staff), `on` (the scenario as
written: the rule-based dispatcher alone, which stops at 23:30 and does not come back)
and `oracle` (`on` plus the hand-written answers below); `on` and `oracle` run once more
on another seed.

The oracle is a reference for what a well-timed command achieves, not the agent. Every
command it gives uses only what the operations picture shows at that moment (an announced
wave, a gate, a stand, a zone or an alley shown as closed with no incident on it, the
queue readings, who is on shift and where, the dispatcher's switch), and between them its
commands are the ten actions the agent has: move staff, release staff, gate lanes, gate
open, stand servers, stand open, zone closed, alley closed, notify visitors, dispatcher.

The helpers (recorder, run, staff picking) are the ones of `test_seara_agent.py`. The
thresholds come from the figures measured on seeds 12, 5 and 31, with a clear margin; the
measured values are written next to each one.
"""

from __future__ import annotations

import math

import pytest

import test_seara_agent as agent_evening
from festflow_sim.engine.scenario import END_T, load_scenario, local_to_t
from festflow_sim.score import GRID_S, baseline_path, dumps, run_evening, score

SCENARIO = "seara-grea"
ACTS = [
    "doua-valuri",
    "poarta-uitata",
    "baruri",
    "beraria-inchisa",
    "parc-blocat",
    "fara-medic",
    "dispecer-cazut",
]
PARK_ALLEY = "j-parc-distractii--in-parc-distractii"
SHORT_BARS = ("senzor-bar-10", "senzor-bar-12")  # one barman each, 20:00–20:35
CLOSED_BAR = "senzor-bar-11"  # left closed, 20:00–20:35
BAR_SERVERS = 4  # what the oracle gives a bar short of staff
T = local_to_t
Run = agent_evening.Run


def act(mid: str) -> dict:
    return next(m for m in load_scenario(SCENARIO).moments if m["id"] == mid)


# ---------------------------------------------------------------------- the oracle


def _nearest(engine, staff: list[dict], zone_id: str, n: int) -> list[int]:
    zone = next(z for z in engine.hello()["map"]["zones"] if z["id"] == zone_id)
    cx, cy = zone["centroid"]

    def distance(s):
        x, y = engine.pos(engine.agents[s["id"]])
        return math.hypot(x - cx, y - cy)

    return [s["id"] for s in sorted(staff, key=lambda s: (distance(s), s["id"]))[:n]]


def _free(engine, role: str) -> list[dict]:
    return [
        s
        for s in engine.staffing_status()["staff"]
        if s["role"] == role and not s["pinned"] and s["challenge_id"] is None
    ]


def _stands(engine) -> list[tuple[dict, list]]:
    specs = engine.hello()["map"]["queue_sensors"]
    return list(zip(specs, engine.queues_status()["rows"], strict=True))


def oracle_script() -> list:
    """The hand-written good answers, each one minute after the first sign. Callables pick
    from the running engine and remember what they changed, to give it back."""
    pinned: dict[str, list[int]] = {}

    def reinforce(key: str, gate: str, staff: int, lanes: int):
        def command(engine):
            pinned[key] = agent_evening.free_staff(engine, gate, staff)
            return [
                {"cmd": "staff", "action": "dispatch", "ids": pinned[key], "gate": gate},
                {"cmd": "gate", "id": gate, "lanes": lanes},
            ]

        command.__name__ = f"reinforce_{key}"
        return command

    def release(key: str, gate: str | None = None, lanes: int = 2):
        def command(engine):
            out = [{"cmd": "staff", "action": "release", "ids": pinned.pop(key)}]
            if gate:
                out.append({"cmd": "gate", "id": gate, "lanes": lanes})
            return out

        command.__name__ = f"release_{key}"
        return command

    def open_the_gate(engine):
        """A gate shown closed with no failure on it was left closed: it is opened."""
        failing = {
            c.get("gate_id")
            for c in engine.challenges_status()
            if c["kind"] == "gate_failure" and c["state"] in ("open", "responding", "working")
        }
        return [
            {"cmd": "gate", "id": g["id"], "open": True}
            for g in engine._gate_rows()
            if not g["open"] and g["id"] not in failing
        ]

    bars: dict[str, int] = {}  # the bars the oracle staffed, with the servers it found

    def open_the_bars(engine):
        """A stand shown closed in an open zone was left closed: it is opened."""
        closed_zones = {z.id for i, z in enumerate(engine.world.zones) if engine.zone_closed[i]}
        return [
            {"cmd": "stand", "id": spec["id"], "open": True}
            for spec, row in _stands(engine)
            if not row[7] and spec["zone_id"] not in closed_zones
        ]

    def staff_the_bars(engine):
        """Every open Arena bar reading ten minutes or more gets four servers."""
        out = []
        for spec, row in _stands(engine):
            sid = spec["id"]
            arena_bar = spec["zone_id"] == "arena" and spec["category"] == "drink"
            if arena_bar and sid not in bars and row[7] and row[1] >= 600 and row[6] < BAR_SERVERS:
                bars[sid] = row[6]
                out.append({"cmd": "stand", "id": sid, "servers": BAR_SERVERS})
        return out

    def release_the_bars(engine):
        servers = {spec["id"]: row[6] for spec, row in _stands(engine)}
        found = dict(bars)
        bars.clear()
        return [
            {"cmd": "stand", "id": sid, "servers": before}
            for sid, before in found.items()
            if servers[sid] == BAR_SERVERS
        ]

    def open_the_zones(engine):
        """A zone shown closed with no incident in it was left closed: it is opened."""
        return [
            {"cmd": "zone", "id": z.id, "closed": False}
            for i, z in enumerate(engine.world.zones)
            if engine.zone_closed[i]
        ]

    def open_the_alleys(engine):
        return [
            {"cmd": "path", "id": e.id, "closed": False}
            for i, e in enumerate(engine.world.edges)
            if engine.edge_closed[i]
        ]

    def guards_to_the_stage(engine):
        """800 people set off for Scena Centrală: the three nearest free guards go ahead."""
        free = [
            s
            for s in _free(engine, "securitate")
            if not (s["post"] and s["post"].get("id") == "scena-centrala")
        ]
        pinned["crowd"] = _nearest(engine, free, "scena-centrala", 3)
        return {
            "cmd": "staff",
            "action": "dispatch",
            "ids": pinned["crowd"],
            "zone": "scena-centrala",
        }

    def medic_to_arena(engine):
        """Lil Tecca plays to a filling Arena that has no medic: the nearest one waits there."""
        pinned["medic"] = _nearest(engine, _free(engine, "medical"), "arena", 1)
        return {"cmd": "staff", "action": "dispatch", "ids": pinned["medic"], "zone": "arena"}

    def promote_the_museum(engine):
        return {
            "cmd": "notify",
            "audience": {"all": True},
            "suggest": {"zone": "muzeul-planetelor"},
            "text": "Muzeul Planetelor este liber acum",
        }

    def dispatcher_on(engine):
        if engine.s["dispatcher"]:
            return None
        return {"cmd": "set", "key": "dispatcher", "value": True}

    return [
        # 1. Two announced waves and not enough people for both gates at full strength.
        (T("18:11"), reinforce("est", "poarta-est", staff=5, lanes=4)),
        (T("18:21"), reinforce("vest", "poarta-vest", staff=4, lanes=4)),
        (T("18:55"), release("est", "poarta-est")),
        (T("18:55"), release("vest", "poarta-vest")),
        # 2. Est was left closed while 900 people arrive.
        (T("19:06"), open_the_gate),
        # 3. One Arena bar closed, two with one barman.
        (T("20:01"), open_the_bars),
        *((T(f"20:{minute:02d}"), staff_the_bars) for minute in range(1, 7)),
        (T("20:35"), release_the_bars),
        # 4. The beer garden was left closed; then a crowd sets off for the central stage.
        (T("20:51"), open_the_zones),
        (T("21:03"), guards_to_the_stage),
        (T("21:30"), release("crowd")),
        # 5. The only alley to the amusement park is barred; the museum is a zone to promote.
        (T("21:41"), open_the_alleys),
        (T("21:58"), promote_the_museum),
        # 6. A filling Arena with no medic.
        (T("22:41"), medic_to_arena),
        (T("22:55"), release("medic")),
        # 7. The dispatcher has stopped; the last train is announced two minutes later.
        (T("23:31"), dispatcher_on),
        (T("23:33"), reinforce("tren", "poarta-vest", staff=6, lanes=4)),
        (T("00:10"), release("tren", "poarta-vest")),
    ]


# What the oracle's commands are, as actions of the agent (contracts: `ActionKind`).
ORACLE_ACTIONS = {
    "move_staff",
    "release_staff",
    "set_gate_lanes",
    "set_gate_open",
    "set_stand_servers",
    "set_stand_open",
    "set_zone_closed",
    "set_path_closed",
    "notify_visitors",
    "set_dispatcher",
}


def action_of(command: dict) -> str:
    cmd = command["cmd"]
    if cmd == "staff":
        return "move_staff" if command["action"] == "dispatch" else "release_staff"
    if cmd == "gate":
        return "set_gate_open" if "open" in command else "set_gate_lanes"
    if cmd == "stand":
        return "set_stand_open" if "open" in command else "set_stand_servers"
    return {
        "zone": "set_zone_closed",
        "path": "set_path_closed",
        "notify": "notify_visitors",
        "set": "set_dispatcher",
    }[cmd]


# ---------------------------------------------------------------------- the runs


def evening(mode: str, seed: int | None = None) -> tuple[Run, list[dict]]:
    """One whole evening and, for the oracle, every command it gave."""
    rec = agent_evening.Recorder()
    items = [(float(t), rec) for t in range(GRID_S, int(END_T) + 1, GRID_S)]
    given: list[dict] = []

    def logged(command):
        def wrapper(engine):
            out = command(engine)
            out = [] if out is None else [out] if isinstance(out, dict) else out
            given.extend(out)
            return out

        return wrapper

    script = [(t, logged(c)) for t, c in oracle_script()] if mode == "oracle" else []
    items = sorted(items + script, key=lambda item: (item[0], item[1] is rec))
    overrides = {"dispatcher": mode != "off"}
    if seed is not None:
        overrides["seed"] = seed
    engine, samples = run_evening(SCENARIO, overrides, script=items)
    run = Run(engine, rec, score(engine, samples), engine.series(None)["data"], script)
    return run, given


def people(run: Run, zone: str, hhmm: str) -> int:
    return run.series[f"zone:{zone}"][int(T(hhmm) // GRID_S) - 1]


def gate_minutes(run: Run, gate: str, mid: str) -> float:
    m = act(mid)
    queue = run.series[f"queue:{gate}"]
    return sum(v for i, v in enumerate(queue) if m["start_t"] <= GRID_S * (i + 1) <= m["end_t"])


def gate_wait(run: Run, gate: str, mid: str) -> float:
    m = act(mid)
    return max(x.gates[gate][2] for x in run.rec.between(m["start_t"], m["end_t"]))


def stand_delta(run: Run, sid: str, mid: str, column: int) -> int:
    """Served (column 2) or abandoned (3) at a stand during the act."""
    i = next(k for k, s in enumerate(run.rec.specs) if s["id"] == sid)
    m = act(mid)
    window = run.rec.between(m["start_t"], m["end_t"])
    return window[-1].stands[i][column] - window[0].stands[i][column]


def incidents(run: Run) -> list[tuple[str, str, float | None]]:
    return [(c["kind"], c["state"], c.get("response_s")) for c in run.score["incidents"]["list"]]


def figures(run: Run) -> dict:
    """The per-act figures the tests and simulator/README.md compare."""
    listed = incidents(run)
    return {
        "1 gate queue minutes, both gates": gate_minutes(run, "poarta-est", "doua-valuri")
        + gate_minutes(run, "poarta-vest", "doua-valuri"),
        "1 longest wait est / vest": (
            gate_wait(run, "poarta-est", "doua-valuri"),
            gate_wait(run, "poarta-vest", "doua-valuri"),
        ),
        "2 minutes est closed": sum(
            1 for x in run.rec.between(T("19:05"), T("19:45")) if not x.gates["poarta-est"][0]
        ),
        "2 walk-round person-minutes": run.score["gates"]["diverted_person_minutes"],
        "3 gave up at bars 10 and 12": sum(stand_delta(run, s, "baruri", 3) for s in SHORT_BARS),
        "3 served at bar 11": stand_delta(run, CLOSED_BAR, "baruri", 2),
        "4 people in beraria 21:10": people(run, "beraria", "21:10"),
        "4 crowd": listed[4][1:],
        "5 people in parc 21:45 / 22:10": (
            people(run, "parc-distractii", "21:45"),
            people(run, "parc-distractii", "22:10"),
        ),
        "5 people in muzeu 22:15": people(run, "muzeul-planetelor", "22:15"),
        "6 medical in arena": listed[6][1:],
        "7 dispatcher at 00:20": run.rec.minutes and bool(run.engine.s["dispatcher"]),
        "7 longest wait vest": gate_wait(run, "poarta-vest", "dispecer-cazut"),
        "7 last train / conflict": (listed[7][1], listed[8][1]),
        "all resolved / failed": (
            run.score["incidents"]["resolved"],
            run.score["incidents"]["failed"],
        ),
        "all uncovered staff-minutes": run.score["staff"]["uncovered_staff_minutes"],
        "all gate person-minutes": run.score["gates"]["queue_person_minutes"],
        "all gave up at stands": run.score["stands"]["abandoned"],
    }


@pytest.fixture(scope="module")
def off() -> Run:
    return evening("off")[0]


@pytest.fixture(scope="module")
def on() -> Run:
    return evening("on")[0]


@pytest.fixture(scope="module")
def oracle_run() -> tuple[Run, list[dict]]:
    return evening("oracle")


@pytest.fixture(scope="module")
def oracle(oracle_run) -> Run:
    return oracle_run[0]


@pytest.fixture(scope="module")
def other_seed() -> tuple[Run, Run]:
    return evening("on", 31)[0], evening("oracle", 31)[0]


# ---------------------------------------------------------------------- the scenario


def test_the_scenario_loads_with_seven_acts_in_order():
    scenario = load_scenario(SCENARIO)
    assert [m["id"] for m in scenario.moments] == ACTS
    for first, second in zip(scenario.moments, scenario.moments[1:], strict=False):
        assert first["end_t"] < second["start_t"]
    kinds = [i.get("challenge") or i.get("cmd") or i["kind"] for i in scenario.incidents]
    # Sixteen mishaps; the rest are the set-up of the evening and the late repairs.
    assert {
        "gate_surge": 3,
        "security": 2,
        "medical": 2,
        "crowd": 1,
        "staff_shortage": 1,
        "artist_delay": 1,
    }.items() <= {k: kinds.count(k) for k in set(kinds)}.items()


def test_the_clock_fits_ten_real_minutes_and_slows_down_where_every_act_starts():
    speeds = load_scenario(SCENARIO).speeds
    # Measured: 587.5 real seconds (9:47), of which 245 at 24×.
    assert agent_evening.real_seconds(speeds, 0.0, END_T) <= 600
    for mid in ACTS:
        start = act(mid)["start_t"]
        assert agent_evening.speed_at(speeds, start) == agent_evening.SLOW, mid
        # Slow from two minutes before the first sign to twelve minutes after it.
        assert agent_evening.speed_at(speeds, start - 119) == agent_evening.SLOW, mid
        assert agent_evening.speed_at(speeds, start + 11 * 60) == agent_evening.SLOW, mid


# ---------------------------------------------------------------------- the oracle


def test_the_oracle_uses_every_action_the_agent_has(oracle_run):
    _, given = oracle_run
    assert {action_of(c) for c in given} == ORACLE_ACTIONS
    assert len(given) == 24  # measured on seeds 12, 5 and 31


def test_the_oracle_acts_only_inside_the_acts():
    windows = [(act(mid)["start_t"], act(mid)["end_t"]) for mid in ACTS]
    for t, command in oracle_script():
        assert any(a <= t <= b for a, b in windows), (t, command.__name__)


def test_the_oracle_gives_back_everyone_and_everything_it_took(oracle):
    for mid in ACTS:
        assert oracle.rec.at(act(mid)["end_t"]).pinned == 0, mid
    assert not any(s["pinned"] for s in oracle.engine.staffing_status()["staff"])
    # Every bar it staffed has the next shift's servers again, and nothing is left closed.
    servers = {spec["id"]: row[6] for spec, row in _stands(oracle.engine)}
    assert servers["senzor-bar-10"] == servers["senzor-bar-12"] == 20
    assert all(row[7] for _, row in _stands(oracle.engine))
    assert not any(oracle.engine.zone_closed) and not any(oracle.engine.edge_closed)


# ---------------------------------------------------------------------- the acts


def check_the_acts(on: Run, oracle: Run) -> None:
    """Every act shows with the dispatcher alone and is answered by the oracle. Measured
    on seeds 12 / 5 / 31, dispatcher alone → oracle."""
    a, b = figures(on), figures(oracle)

    # 1. Queue minutes at the two gates: 11,551 / 10,887 / 11,975 → 3,463 / 3,148 / 3,557;
    # the longest wait at Vest: 895 / 895 / 1,175 s → 130 / 132 / 149 s.
    key = "1 gate queue minutes, both gates"
    assert a[key] >= 9000 and b[key] <= 5000, (a[key], b[key])
    assert a["1 longest wait est / vest"][1] >= 600 and b["1 longest wait est / vest"][1] <= 300

    # 2. Est closed for 35 minutes → 1 minute; the walk round to Vest costs 11,615 /
    # 11,219 / 11,686 person-minutes → 970 / 564 / 655.
    assert a["2 minutes est closed"] >= 30 and b["2 minutes est closed"] <= 2
    key = "2 walk-round person-minutes"
    assert a[key] >= 9000 and b[key] <= 2000, (a[key], b[key])

    # 3. Gave up at bars 10 and 12: 374 / 318 / 311 → 22 / 1 / 17; served at bar 11, left
    # closed: 16 / 16 / 16 (before it closed) → 132 / 101 / 127.
    key = "3 gave up at bars 10 and 12"
    assert a[key] >= 200 and b[key] <= 60, (a[key], b[key])
    assert a["3 served at bar 11"] <= 40 and b["3 served at bar 11"] >= 70

    # 4. People in the beer garden at 21:10: 80 / 60 / 110 → 248 / 290 / 329; the crowd
    # for the central stage is lost → resolved in 420 / 420 / 450 s.
    key = "4 people in beraria 21:10"
    assert a[key] <= 160 and b[key] >= 200, (a[key], b[key])
    assert a["4 crowd"][0] == "failed" and b["4 crowd"][0] == "resolved"

    # 5. With the alley barred nobody enters or leaves the park (433 at 21:45 and at
    # 22:10); reopened, people move again. In the museum at 22:15: 86 / 106 / 100 →
    # 835 / 833 / 661.
    before, after = a["5 people in parc 21:45 / 22:10"]
    assert before == after and before > 200
    before, after = b["5 people in parc 21:45 / 22:10"]
    assert after < before
    key = "5 people in muzeu 22:15"
    assert a[key] <= 200 and b[key] >= 450, (a[key], b[key])

    # 6. The first medic reaches the emergency in the Arena after 171 / 214 / 173 s → 0 s.
    assert a["6 medical in arena"][0] == "resolved" and a["6 medical in arena"][1] >= 120
    assert b["6 medical in arena"] == ("resolved", 0.0)

    # 7. The dispatcher stays off → it is switched back on; the longest wait at Vest:
    # 1,322 / 1,258 / 1,267 s → 72 / 50 / 44 s; the last train and the conflict in the
    # Arena are both lost → both resolved.
    assert a["7 dispatcher at 00:20"] is False and b["7 dispatcher at 00:20"] is True
    assert a["7 longest wait vest"] >= 900 and b["7 longest wait vest"] <= 200
    assert a["7 last train / conflict"] == ("failed", "failed")
    assert b["7 last train / conflict"] == ("resolved", "resolved")


def test_every_act_shows_with_the_dispatcher_alone_and_the_oracle_answers_it(on, oracle):
    check_the_acts(on, oracle)


def test_every_act_holds_on_another_seed(other_seed):
    check_the_acts(*other_seed)


# ---------------------------------------------------------------------- the whole evening


def test_the_three_modes_are_ordered(off, on, oracle):
    a, b, c = (run.score for run in (off, on, oracle))
    # Measured on seed 12: incidents resolved / lost 0 / 9, 4 / 5, 8 / 1; uncovered
    # staff-minutes 5,469 / 1,701 / 939; entrances 44,811 / 38,070 / 7,709 person-minutes.
    outcome = [(s["incidents"]["resolved"], s["incidents"]["failed"]) for s in (a, b, c)]
    assert outcome == [(0, 9), (4, 5), (8, 1)]
    staff = [s["staff"]["uncovered_staff_minutes"] for s in (a, b, c)]
    assert staff[0] > 2 * staff[1] and staff[1] > 1.3 * staff[2], staff
    queues = [s["gates"]["queue_person_minutes"] for s in (a, b, c)]
    assert queues[0] > queues[1] > 3 * queues[2], queues


def test_the_one_mishap_nobody_wins_is_the_shift_cut(oracle):
    """A quarter of the security staff leave at 22:50 while the Arena fills: the posts
    need more people than are left, whatever anyone orders."""
    lost = [kind for kind, state, _ in incidents(oracle) if state == "failed"]
    assert lost == ["staff_shortage"]


def test_the_three_runs_stay_consistent_and_the_oracle_is_never_refused(off, on, oracle):
    for run in (off, on, oracle):
        assert run.score["consistency"]["ok"], run.score["consistency"]["failed"]
        assert run.score["refused"] == []


def test_the_evening_is_deterministic(on, off, oracle):
    """The stored baselines were written by another process; the oracle runs again."""
    for run, dispatcher in ((on, True), (off, False)):
        text = baseline_path(SCENARIO, dispatcher).read_text(encoding="utf-8")
        assert dumps(run.score) == text
    assert dumps(evening("oracle")[0].score) == dumps(oracle.score)
