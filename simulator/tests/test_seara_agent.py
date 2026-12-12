"""`seara-agent`: the evening the operations agent is shown on, and proof that it leaves
the agent something to win.

The evening runs three times, once per test session each: `off` (nobody moves staff),
`on` (the scenario as written: the rule-based dispatcher alone) and `oracle` (`on` plus
the hand-written good answers below, given as a `run_evening` script). The oracle is a
reference for what a well-timed command achieves, not the agent: every command it gives
uses only what an operations centre knows at that moment (an announced train, a gate
that has failed, the queue readings, who is on shift and where), and it releases every
person it pins once the moment is over.

Per-moment figures are computed here from the engine's per-minute series, from a
per-minute recorder (gate waits and staff, stand rows, phones) and from the sampled
challenges. The recorder only reads the engine, on the score's own 60-second grid, so
the evening and its score are the same with or without it.

The thresholds come from the measured figures, with a clear margin; the measured values
are written next to each one.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pytest

from festflow_sim.engine import scenario as scenario_mod
from festflow_sim.engine.scenario import END_T, load_scenario, local_to_t
from festflow_sim.publisher import Publisher
from festflow_sim.score import GRID_S, baseline_path, dumps, run_evening, score
from festflow_sim.server import ControlRoom

SCENARIO = "seara-agent"
MOMENT_IDS = ["tren", "poarta", "baruri", "zona", "medical", "intarziere"]
AGENT_MOMENTS = ["tren", "poarta", "baruri", "medical"]  # where the agent has to act
SLOW = 24.0  # the fastest speed at which the agent still has time to act
MIN_GAP_S = 20 * 60  # between the end of one moment and the start of the next
T = local_to_t


# ---------------------------------------------------------------------- helpers


def moment(mid: str) -> dict:
    return next(m for m in load_scenario(SCENARIO).moments if m["id"] == mid)


def speed_at(speeds: list[tuple[float, float]], t: float) -> float:
    return next((v for when, v in reversed(speeds) if when <= t), 72.0)


def real_seconds(speeds: list[tuple[float, float]], a: float, b: float, slow_only=False) -> float:
    """Real seconds the scenario's own clock takes from simulated `a` to `b`; with
    `slow_only`, only the part played at SLOW× or slower."""
    cuts = sorted({a, b, *(t for t, _ in speeds if a < t < b)})
    total = 0.0
    for x, y in zip(cuts, cuts[1:], strict=False):
        v = speed_at(speeds, x)
        if not slow_only or v <= SLOW:
            total += (y - x) / v
    return total


def slow_from(speeds: list[tuple[float, float]], t: float) -> float:
    """Real seconds of the unbroken stretch at SLOW× or slower that starts at `t`."""
    if speed_at(speeds, t) > SLOW:
        return 0.0
    end = next((when for when, v in speeds if when > t and v > SLOW), END_T)
    return real_seconds(speeds, t, end)


@dataclass
class Minute:
    t: float
    gates: dict  # id -> (open, queue, wait_s, staff)
    stands: list  # per queue sensor: (queue, wait_s, served, abandoned, servers)
    phone: list  # per zone: phones with a confirmed visit there
    phones_inside: int  # phones truly inside the site
    pinned: int  # staff pinned by hand


@dataclass
class Recorder:
    """A script item called at every grid point; it only reads the engine."""

    minutes: list[Minute] = field(default_factory=list)
    specs: list = field(default_factory=list)
    zones: list = field(default_factory=list)

    def __call__(self, engine) -> None:
        if not self.specs:
            hello = engine.hello()
            self.specs = hello["map"]["queue_sensors"]
            self.zones = hello["map"]["zones"]
        # `_gate_rows` and `_phone_counts` are the read-only helpers behind `status`;
        # the whole status would run the consistency checks at every minute.
        gates = {
            g["id"]: (g["open"], g["queue"], g["wait_s"], g["staff"]) for g in engine._gate_rows()
        }
        rows = engine.queues_status()["rows"]
        _, phone, _, phones_inside = engine._phone_counts()
        pinned = sum(1 for s in engine.staffing_status()["staff"] if s["pinned"])
        self.minutes.append(
            Minute(
                engine.t,
                gates,
                [(r[0], r[1], r[2], r[4], r[6]) for r in rows],
                [int(v) for v in phone],
                int(phones_inside),
                pinned,
            )
        )

    def between(self, a: float, b: float) -> list[Minute]:
        return [m for m in self.minutes if a <= m.t <= b]

    def at(self, t: float) -> Minute:
        return next(m for m in self.minutes if m.t >= t)


@dataclass
class Run:
    engine: object
    rec: Recorder
    score: dict
    series: dict
    script: list


def evening(mode: str) -> Run:
    rec = Recorder()
    items = [(float(t), rec) for t in range(GRID_S, int(END_T) + 1, GRID_S)]
    script = oracle_script() if mode == "oracle" else []
    # At the same instant a command goes before the reading, so the reading sees it.
    items = sorted(items + script, key=lambda item: (item[0], item[1] is rec))
    engine, samples = run_evening(SCENARIO, {"dispatcher": mode != "off"}, script=items)
    return Run(engine, rec, score(engine, samples), engine.series(None)["data"], script)


def gate_figures(run: Run, gate: str, mid: str) -> tuple[float, float]:
    """The longest wait (s) at `gate` during the moment, and its queue's person-minutes
    there (the `queue:<gate>` series, as the score counts them)."""
    m = moment(mid)
    wait = max(x.gates[gate][2] for x in run.rec.between(m["start_t"], m["end_t"]))
    queue = run.series[f"queue:{gate}"]
    minutes = sum(v for i, v in enumerate(queue) if m["start_t"] <= GRID_S * (i + 1) <= m["end_t"])
    return wait, minutes


def stand_index(run: Run, zone: str, category: str = "drink") -> list[int]:
    return [
        i for i, s in enumerate(run.rec.specs) if s["zone_id"] == zone and s["category"] == category
    ]


def bar_figures(run: Run, zone: str, mid: str) -> dict:
    """Per drink stand of `zone` during the moment: the longest wait (s), the minutes with
    a wait of ten minutes or more, and how many people abandoned it."""
    m = moment(mid)
    window = run.rec.between(m["start_t"], m["end_t"])
    out = {}
    for i in stand_index(run, zone):
        waits = [x.stands[i][1] for x in window]
        out[run.rec.specs[i]["id"]] = {
            "max_wait_s": max(waits),
            "minutes_over_10": sum(1 for w in waits if w >= 600),
            "abandoned": window[-1].stands[i][3] - window[0].stands[i][3],
        }
    return out


# The panel's rule (docs/02-indicatori-si-prognoza.md, „Engagement-ul unei zone”, and
# web/src/lib/engagement-server.ts): the zone's share of the phones in the free-access
# places (the site minus the ticketed zones) over the last 30 minutes, against the hour
# before them; „de promovat” when it drops by at least 35 %, the zone held on average at
# least 15 phones in that hour, and it is under half its capacity.
WINDOW_S, REFERENCE_S = 30 * 60, 60 * 60
DROP, MIN_PHONES, FREE_LOAD = 0.35, 15, 0.5


def engagement(run: Run, zone_id: str, t: float) -> tuple[float, float] | None:
    """(change of the zone's share, its mean phones in the reference hour), or None."""
    zones = run.rec.zones
    zi = next(i for i, z in enumerate(zones) if z["id"] == zone_id)
    ticketed = [i for i, z in enumerate(zones) if z["requires_ticket"]]
    by_t = {round(m.t): m for m in run.rec.minutes}

    def mean(a: float, b: float):
        points = [by_t.get(round(x)) for x in range(int(a), int(b), GRID_S)]
        if not points or any(p is None for p in points):
            return None
        zone = sum(p.phone[zi] for p in points) / len(points)
        free = sum(p.phones_inside - sum(p.phone[i] for i in ticketed) for p in points)
        return zone, free / len(points)

    now = mean(t - WINDOW_S, t)
    before = mean(t - WINDOW_S - REFERENCE_S, t - WINDOW_S)
    if not now or not before or not now[1] or not before[1]:
        return None
    expected = before[0] / before[1] * now[1]
    return (now[0] / expected - 1 if expected else 0.0), before[0]


def to_promote(run: Run, zone_id: str, t: float) -> bool:
    found = engagement(run, zone_id, t)
    if found is None:
        return False
    change, phones_before = found
    zi = next(i for i, z in enumerate(run.rec.zones) if z["id"] == zone_id)
    people = run.series[f"zone:{zone_id}"][int(t // GRID_S) - 1]
    return (
        change <= -DROP + 1e-9
        and phones_before >= MIN_PHONES
        and people < FREE_LOAD * run.rec.zones[zi]["capacity"]
    )


def challenge(run: Run, kind: str) -> dict:
    return next(c for c in run.score["incidents"]["list"] if c["kind"] == kind)


def lowest_gate_staff(run: Run, mid: str) -> int:
    """The fewest staff any open gate had at a sampled minute of the moment."""
    m = moment(mid)
    return min(
        min(staff for is_open, _, _, staff in x.gates.values() if is_open)
        for x in run.rec.between(m["start_t"], m["end_t"])
    )


# ---------------------------------------------------------------------- the oracle


def free_staff(engine, gate: str, n: int) -> list[int]:
    """The `n` gate or security staff nearest to `gate` who can be taken: not pinned, not
    on an incident, not already there, and never someone an open gate needs to keep its
    minimum (`disp_gate_min`). Only what the staffing panel shows, plus positions."""
    floor = int(engine.s["disp_gate_min"])
    gx, gy = next((g["x"], g["y"]) for g in engine.hello()["map"]["gates"] if g["id"] == gate)
    is_open = {g["id"]: g["open"] for g in engine._gate_rows()}
    staff = engine.staffing_status()["staff"]
    at_gate: dict[str, int] = {}
    for s in staff:
        if s["post"] and s["post"]["kind"] == "gate":
            at_gate[s["post"]["id"]] = at_gate.get(s["post"]["id"], 0) + 1
    near = []
    for s in staff:
        post = s["post"]
        if s["role"] not in ("poarta", "securitate") or s["pinned"] or s["challenge_id"]:
            continue
        if post and post["kind"] == "gate" and post["id"] == gate:
            continue
        x, y = engine.pos(engine.agents[s["id"]])
        near.append((math.hypot(x - gx, y - gy), s["id"], post))
    chosen = []
    for _, sid, post in sorted(near):
        if len(chosen) == n:
            break
        if post and post["kind"] == "gate":
            if is_open[post["id"]] and at_gate[post["id"]] <= floor:
                continue
            at_gate[post["id"]] -= 1
        chosen.append(sid)
    return chosen


def oracle_script() -> list:
    """The hand-written good answers, one per moment where the agent has to act, each at
    or after the moment's first sign. Callables pick the people from the running engine
    and remember them, so the same people are released afterwards."""
    pinned: dict[str, list[int]] = {}

    def reinforce(key: str, gate: str, staff: int, lanes: int):
        def command(engine):
            pinned[key] = free_staff(engine, gate, staff)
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

    def more_bar_staff(engine):
        """Every Arena bar whose queue reading is ten minutes or more gets five servers
        instead of three (two more bar staff with mobile taps)."""
        specs = engine.hello()["map"]["queue_sensors"]
        rows = engine.queues_status()["rows"]
        return [
            {"cmd": "stand", "id": s["id"], "servers": 5}
            for s, r in zip(specs, rows, strict=True)
            if s["zone_id"] == "arena" and s["category"] == "drink" and r[1] >= 600
        ]

    def medic_to_arena(engine):
        """After the staff shortage, before the peak of Lil Tecca: the medic nearest to
        the Arena, of those still on shift, waits in the Arena."""
        medics = [
            s
            for s in engine.staffing_status()["staff"]
            if s["role"] == "medical" and not s["pinned"] and s["challenge_id"] is None
        ]
        if not medics:
            return None
        zone = next(z for z in engine.hello()["map"]["zones"] if z["id"] == "arena")
        cx, cy = zone["centroid"]

        def distance(s):
            x, y = engine.pos(engine.agents[s["id"]])
            return math.hypot(x - cx, y - cy)

        pinned["medic"] = [min(medics, key=lambda s: (distance(s), s["id"]))["id"]]
        return {"cmd": "staff", "action": "dispatch", "ids": pinned["medic"], "zone": "arena"}

    # One minute after the first sign: the time to read it and decide.
    return [
        # 1. The train is announced: 1,200 people in seven minutes need about 16 lanes.
        (T("18:41"), reinforce("tren", "poarta-est", staff=8, lanes=4)),
        (T("19:25"), release("tren", "poarta-est")),
        # 2. Vest has failed while people arrive for Oscar: they will all come to Est.
        (T("19:46"), reinforce("poarta", "poarta-est", staff=8, lanes=4)),
        (T("20:20"), release("poarta", "poarta-est")),
        # 3. Two Arena bars read ten minutes or more.
        (T("20:41"), more_bar_staff),
        # 5. A third of the staff has gone home and the Arena is filling for Lil Tecca.
        (T("22:46"), medic_to_arena),
        # Released once there, so the dispatcher can send them when something happens.
        (T("22:55"), release("medic")),
    ]


# ---------------------------------------------------------------------- the runs


@pytest.fixture(scope="module")
def off() -> Run:
    return evening("off")


@pytest.fixture(scope="module")
def on() -> Run:
    return evening("on")


@pytest.fixture(scope="module")
def oracle() -> Run:
    return evening("oracle")


# ---------------------------------------------------------------------- 1. structure


def test_the_scenario_loads_with_six_moments_in_order_and_apart():
    sc = load_scenario(SCENARIO)
    assert sc.settings["people"] == 6000 and sc.settings["dispatcher"] is True
    assert [m["id"] for m in sc.moments] == MOMENT_IDS
    for a, b in zip(sc.moments, sc.moments[1:], strict=False):
        assert b["start_t"] - a["end_t"] >= MIN_GAP_S, (a["id"], b["id"])
    for m in sc.moments:
        assert m["title"] and m["text"] and m["start_t"] < m["end_t"]
        hour = int(m["start_t"] // 3600 + 17) % 24
        assert f"{hour:02d}:{int(m['start_t'] % 3600 // 60):02d}" in sc.description


def test_the_moments_reach_the_page_in_hello():
    room = ControlRoom(SCENARIO, Publisher())
    moments = room.hello()["moments"]
    assert [m["id"] for m in moments] == MOMENT_IDS
    assert set(moments[0]) == {"id", "title", "text", "start_t", "end_t"}
    assert moments[0]["start_t"] == T("18:40") and moments[-1]["end_t"] == T("00:30")
    assert ControlRoom("seara-mica", Publisher()).hello()["moments"] == []


def test_the_clock_fits_twelve_real_minutes_and_slows_down_where_the_agent_acts():
    speeds = load_scenario(SCENARIO).speeds
    assert speeds[0][0] == 0.0  # the scenario sets its own starting speed
    total = real_seconds(speeds, 0.0, END_T)
    assert total <= 12 * 60  # measured: 649 s, 10 min 49 s
    for mid in AGENT_MOMENTS:
        # A model call takes about ten real seconds: 45 s at 24× or less from the first
        # sign leave room for it and for the commands to work. Measured: 80, 67.5, 50, 75.
        assert slow_from(speeds, moment(mid)["start_t"]) >= 45, mid
    # The zone's drop becomes visible to the panel around 22:05: that part is slow too.
    assert speed_at(speeds, T("22:05")) <= SLOW and speed_at(speeds, T("22:15")) <= SLOW
    # Fast before the evening and while the site empties.
    assert speed_at(speeds, T("17:30")) > 72 and speed_at(speeds, T("01:00")) > 72


def _write(tmp_path, text: str) -> None:
    (tmp_path / "x.toml").write_text('name = "x"\n' + text, encoding="utf-8")


MOMENT = '[[moments]]\nid = "{id}"\ntitle = "t"\ntext = "t"\nat = "{at}"\nuntil = "{until}"\n'


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (MOMENT.format(id="a", at="19:00", until="18:00"), "se termină înainte să înceapă"),
        (MOMENT.format(id="a", at="19:00", until="19:00"), "se termină înainte să înceapă"),
        (
            MOMENT.format(id="a", at="19:00", until="20:00")
            + MOMENT.format(id="a", at="21:00", until="22:00"),
            "apare de două ori",
        ),
        (
            MOMENT.format(id="a", at="21:00", until="22:00")
            + MOMENT.format(id="b", at="19:00", until="20:00"),
            "în ordinea orelor",
        ),
        (MOMENT.format(id="a", at="7pm", until="20:00"), "este o oră"),
        ('[[moments]]\ntitle = "t"\ntext = "t"\nat = "19:00"\nuntil = "20:00"\n', "`id`"),
        ('[[moments]]\nid = "a"\ntext = "t"\nat = "19:00"\nuntil = "20:00"\n', "`title`"),
    ],
)
def test_bad_moments_stop_the_scenario_from_loading(tmp_path, monkeypatch, text, message):
    monkeypatch.setattr(scenario_mod, "SCENARIO_DIR", tmp_path)
    _write(tmp_path, text)
    with pytest.raises(ValueError, match=message):
        load_scenario("x")


def test_moments_are_read_with_hours_after_midnight_and_default_to_none(tmp_path, monkeypatch):
    monkeypatch.setattr(scenario_mod, "SCENARIO_DIR", tmp_path)
    _write(tmp_path, MOMENT.format(id="a", at="23:40", until="00:30"))
    assert load_scenario("x").moments == [
        {"id": "a", "title": "t", "text": "t", "start_t": T("23:40"), "end_t": T("00:30")}
    ]
    _write(tmp_path, "")
    assert load_scenario("x").moments == []
    for other in ("seara-demo", "seara-mica", "seara-provocari", "teren-gol"):
        monkeypatch.undo()
        assert load_scenario(other).moments == []


def test_the_oracle_acts_only_inside_its_moments():
    """Never before the first sign: the oracle does not know the future beyond the
    scenario's own announcements."""
    windows = [moment(mid) for mid in AGENT_MOMENTS]
    for t, command in oracle_script():
        assert any(m["start_t"] < t <= m["end_t"] for m in windows), (t, command.__name__)


# ---------------------------------------------------------------------- 2. the train


def test_tren_the_dispatcher_alone_lets_the_queue_grow_and_the_oracle_does_not(on, oracle):
    target = load_scenario(SCENARIO).settings.get("disp_gate_wait_s", 120)
    wait_on, minutes_on = gate_figures(on, "poarta-est", "tren")
    wait_or, minutes_or = gate_figures(oracle, "poarta-est", "tren")
    assert wait_on >= target + 40  # measured: 177 s against a target of 120 s
    assert minutes_on >= 1500  # measured: 2,278 person-minutes
    assert wait_or <= wait_on / 3  # measured: 22 s
    assert minutes_or <= minutes_on / 3  # measured: 261


# ---------------------------------------------------------------------- 3. the gate


def test_poarta_the_walk_round_queue_at_est_is_absorbed_only_with_the_oracle(on, oracle):
    target = load_scenario(SCENARIO).settings.get("disp_gate_wait_s", 120)
    wait_on, minutes_on = gate_figures(on, "poarta-est", "poarta")
    wait_or, minutes_or = gate_figures(oracle, "poarta-est", "poarta")
    assert wait_on >= target + 60  # measured: 316 s
    assert minutes_on >= 1500  # measured: 3,339 person-minutes
    assert wait_or <= wait_on / 3  # measured: 16 s
    assert minutes_or <= minutes_on / 3  # measured: 85


# ---------------------------------------------------------------------- 4. the bars


def test_baruri_arena_bars_overflow_while_the_beer_hall_is_free(on, oracle):
    arena = bar_figures(on, "arena", "baruri")
    beer_hall = bar_figures(on, "beraria", "baruri")
    overloaded = [sid for sid, f in arena.items() if f["minutes_over_10"] >= 10]
    assert len(overloaded) >= 2  # measured: bar-10 27 min, bar-12 24 min
    assert sum(arena[sid]["abandoned"] for sid in overloaded) >= 60  # measured: 173
    assert all(f["max_wait_s"] < 180 for f in beer_hall.values())  # measured: 40 s
    after = bar_figures(oracle, "arena", "baruri")
    gave_up_on = sum(f["abandoned"] for f in arena.values())
    gave_up_oracle = sum(f["abandoned"] for f in after.values())
    assert gave_up_oracle <= gave_up_on / 3  # measured: 173 against 14


# ---------------------------------------------------------------------- 5. the zone


def test_zona_the_museum_becomes_a_zone_to_promote_by_the_panels_rule(on):
    m = moment("zona")
    zone = "muzeul-planetelor"
    inside = [t for t in range(int(m["start_t"]), int(m["end_t"]) + 1, GRID_S)]
    before = [t for t in range(int(m["start_t"]) - 3600, int(m["start_t"]), GRID_S)]
    assert any(to_promote(on, zone, t) for t in inside)  # first at about 22:05
    assert not any(to_promote(on, zone, t) for t in before)
    # Well over the groups of under 10 that are hidden everywhere: the mean of the hour
    # before the drop. Measured: 154 phones.
    assert engagement(on, zone, m["start_t"])[1] >= 30
    assert (
        on.rec.at(m["start_t"]).phone[
            next(i for i, z in enumerate(on.rec.zones) if z["id"] == zone)
        ]
        >= 30
    )


@pytest.mark.skip(
    reason="răspunsul este o notificare către vizitatori: comanda vine într-un task ulterior"
)
def test_zona_the_oracle_brings_the_public_back():
    """Placeholder: the good answer to moment 4 is a notification promoting the zone,
    which the simulator cannot send yet."""


# ---------------------------------------------------------------------- 6. the emergency


def test_medical_the_prepositioned_medic_answers_at_once(on, oracle):
    on_case, oracle_case = challenge(on, "medical"), challenge(oracle, "medical")
    # The dispatcher alone: resolved, the first medic there after 162 s (deadline 360 s).
    assert on_case["state"] == "resolved"
    assert on_case["response_s"] >= 90
    # The oracle: the medic was already in the Arena. Measured: 0 s.
    assert oracle_case["state"] == "resolved"
    assert oracle_case["response_s"] <= on_case["response_s"] / 3
    # Covering the Arena did not strip a gate below its minimum. Measured: 1.
    floor = int(load_scenario(SCENARIO).settings.get("disp_gate_min", 1))
    assert lowest_gate_staff(oracle, "medical") >= floor


# ---------------------------------------------------------------------- 7. the delay


def test_intarziere_moves_asap_rocky_and_the_rest_of_the_night(on):
    perfs = {p.performance_id: p for p in on.engine.perfs}
    assert perfs["asap-rocky"].start_t == T("00:15")
    assert max(p.end_t for p in on.engine.perfs) <= T("06:00")


# ---------------------------------------------------------------------- 8. the three modes


def test_the_three_modes_are_ordered(off, on, oracle):
    a, b, c = off.score, on.score, oracle.score
    staff_minutes = [s["staff"]["uncovered_staff_minutes"] for s in (a, b, c)]
    lost = [s["incidents"]["failed"] for s in (a, b, c)]
    queues = [s["gates"]["queue_person_minutes"] for s in (a, b, c)]
    # Measured: off 4,194 / on 500.5 / oracle 436.5 uncovered staff-minutes; lost 3 / 1 / 1;
    # gate queues 29,323 / 7,103 / 1,694 person-minutes.
    assert staff_minutes[0] > staff_minutes[1] >= staff_minutes[2]
    assert lost[0] >= lost[1] >= lost[2]
    assert queues[1] >= queues[2]


# ---------------------------------------------------------------------- 9. health


def test_the_three_runs_stay_consistent_and_the_oracle_is_never_refused(off, on, oracle):
    for run in (off, on, oracle):
        assert run.score["consistency"]["ok"], run.score["consistency"]["failed"]
        assert run.score["refused"] == []


def test_the_oracle_releases_everyone_it_pins(oracle):
    for mid in AGENT_MOMENTS:
        assert oracle.rec.at(moment(mid)["end_t"]).pinned == 0, mid
    assert not any(s["pinned"] for s in oracle.engine.staffing_status()["staff"])


def test_the_evening_is_deterministic(on, off, oracle):
    """The stored baselines were written by another process; the oracle runs again."""
    for run, dispatcher in ((on, True), (off, False)):
        text = baseline_path(SCENARIO, dispatcher).read_text(encoding="utf-8")
        assert dumps(run.score) == text
    assert dumps(evening("oracle").score) == dumps(oracle.score)
