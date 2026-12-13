"""`seara-agent`: the evening the operations agent is shown on, and proof that it leaves
the agent something to win.

The evening runs in three modes, once per test session each: `off` (nobody moves staff),
`on` (the scenario as written: the rule-based dispatcher alone) and `oracle` (`on` plus
the hand-written good answers below, given as a `run_evening` script); `on` and `oracle`
run once more on another seed, to check that no moment hangs on the default one.

The oracle is a reference for what a well-timed command achieves, not the agent: every
command it gives uses only what an operations centre knows at that moment (an announced
train, a gate that has failed, the queue readings, who is on shift and where), and it
releases every person it pins, and gives back every bar server it adds, once the moment
is over.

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


def evening(mode: str, seed: int | None = None, script: list | None = None) -> Run:
    """One whole evening: `off`, `on` or `oracle` (the oracle script, or `script`)."""
    rec = Recorder()
    items = [(float(t), rec) for t in range(GRID_S, int(END_T) + 1, GRID_S)]
    if script is None:
        script = oracle_script() if mode == "oracle" else []
    # At the same instant a command goes before the reading, so the reading sees it; the
    # script keeps its own order (the sort is stable).
    items = sorted(items + script, key=lambda item: (item[0], item[1] is rec))
    overrides = {"dispatcher": mode != "off"}
    if seed is not None:
        overrides["seed"] = seed
    engine, samples = run_evening(SCENARIO, overrides, script=items)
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


FAULTY_BARS = ("senzor-bar-10", "senzor-bar-12")  # one barman each, 20:40–21:15
LONG_WAIT_S, SHORT_WAIT_S = 600, 300  # a bar in trouble; a bar that is fine


def arena_bar_waits(run: Run, a: float, b: float) -> list[float]:
    """Every per-minute wait (s) of the Arena's drink stands between `a` and `b`."""
    index = stand_index(run, "arena")
    return [x.stands[i][1] for x in run.rec.between(a, b) for i in index]


def first_long_wait(run: Run, mid: str) -> float | None:
    """The first minute of the moment at which an Arena bar reads ten minutes or more."""
    m, index = moment(mid), stand_index(run, "arena")
    return next(
        (
            x.t
            for x in run.rec.between(m["start_t"], m["end_t"])
            if any(x.stands[i][1] >= LONG_WAIT_S for i in index)
        ),
        None,
    )


def wait_outside(run: Run, mid: str, settle_s: float = 15 * 60) -> float:
    """The longest Arena bar wait of the whole evening outside the moment and the
    `settle_s` after it."""
    m = moment(mid)
    index = stand_index(run, "arena")
    return max(
        x.stands[i][1]
        for x in run.rec.minutes
        if not m["start_t"] <= x.t < m["end_t"] + settle_s
        for i in index
    )


@dataclass
class Probe:
    """Reads who is posted where, and how many staff each gate has, just before and just
    after the commands it is put around, at the same instant; it changes nothing."""

    seen: dict = field(default_factory=dict)

    def around(self, script: list, names: set[str]) -> list:
        out = []
        for t, command in script:
            name = getattr(command, "__name__", "")
            if name in names:
                out += [(t, self.read(f"before {name}")), (t, command)]
                out.append((t, self.read(f"after {name}")))
            else:
                out.append((t, command))
        return out

    def read(self, label: str):
        def probe(engine) -> None:
            posts = {
                s["id"]: (s["role"], s["post"] and (s["post"]["kind"], s["post"]["id"]))
                for s in engine.staffing_status()["staff"]
            }
            gates = {g["id"]: g["staff"] for g in engine._gate_rows()}
            self.seen[label] = (posts, gates)

        probe.__name__ = "probe"
        return probe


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


BAR_SERVERS = 4  # what the oracle gives a bar short of staff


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

    bars: dict[str, int] = {}  # the bars the oracle staffed, with the servers it found

    def staff_the_bars(engine):
        """Every Arena bar reading ten minutes or more gets four servers: the agent sends
        bar staff there. The engine sends nobody to a neighbouring bar (a stand's demand
        is the crowd nearest to it), so the only answer is at the bar itself."""
        specs = engine.hello()["map"]["queue_sensors"]
        rows = engine.queues_status()["rows"]
        out = []
        for spec, row in zip(specs, rows, strict=True):
            sid = spec["id"]
            arena_bar = spec["zone_id"] == "arena" and spec["category"] == "drink"
            if arena_bar and sid not in bars and row[1] >= 600 and row[6] < BAR_SERVERS:
                bars[sid] = row[6]
                out.append({"cmd": "stand", "id": sid, "servers": BAR_SERVERS})
        return out

    def release_the_bars(engine):
        """The extra bar staff leave. A bar the next shift has already restaffed (it no
        longer has the oracle's servers) is left as it is."""
        specs = engine.hello()["map"]["queue_sensors"]
        rows = engine.queues_status()["rows"]
        servers = {spec["id"]: row[6] for spec, row in zip(specs, rows, strict=True)}
        found = dict(bars)
        bars.clear()
        return [
            {"cmd": "stand", "id": sid, "servers": before}
            for sid, before in found.items()
            if servers[sid] == BAR_SERVERS
        ]

    def medic_to_arena(engine):
        """Lil Tecca plays to a filling Arena that has no medic: the medic nearest to it
        waits there. Only medics are moved."""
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

    def promote_the_museum(engine):
        """The panel lists the museum under „Zone de promovat”: a notification to everyone
        on the site proposes it. Whoever follows it goes as a free visitor."""
        return {
            "cmd": "notify",
            "audience": {"all": True},
            "suggest": {"zone": "muzeul-planetelor"},
            "text": "Muzeul Planetelor este liber acum",
        }

    # One minute after the first sign: the time to read it and decide.
    return [
        # 1. The train is announced: 1,200 people in seven minutes need about 16 lanes.
        (T("18:41"), reinforce("tren", "poarta-est", staff=8, lanes=4)),
        (T("19:25"), release("tren", "poarta-est")),
        # 2. Vest has failed while people arrive for Oscar: they will all come to Est.
        (T("19:46"), reinforce("poarta", "poarta-est", staff=8, lanes=4)),
        (T("20:20"), release("poarta", "poarta-est")),
        # 3. Two Arena bars are short of staff: the first reading of ten minutes or more.
        (T("20:41"), staff_the_bars),
        (T("20:42"), staff_the_bars),
        (T("20:43"), staff_the_bars),
        # The second bar can pass ten minutes a little after the first (20:44 on seed 5).
        (T("20:44"), staff_the_bars),
        (T("20:45"), staff_the_bars),
        (T("21:15"), release_the_bars),
        # 4. The panel flags the museum at 22:09–22:10 on seeds 12, 5 and 31.
        (T("22:11"), promote_the_museum),
        # 5. Over 1,600 people in the Arena and no medic there.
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


MEDICAL_COMMANDS = {"medic_to_arena", "release_medic"}
PROBE = Probe()


@pytest.fixture(scope="module")
def oracle() -> Run:
    """The oracle, with a probe around its medical commands (the probe only reads)."""
    return evening("oracle", script=PROBE.around(oracle_script(), MEDICAL_COMMANDS))


# Another seed: the moments must not hang on the default one.
OTHER_SEED = 31


@pytest.fixture(scope="module")
def on_other_seed() -> Run:
    return evening("on", OTHER_SEED)


@pytest.fixture(scope="module")
def oracle_other_seed() -> Run:
    return evening("oracle", OTHER_SEED)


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
        (
            MOMENT.format(id="a", at="19:00", until="20:00")
            + MOMENT.format(id="b", at="19:30", until="21:00"),
            "nu se suprapun",
        ),
        (MOMENT.format(id="a", at="16:00", until="17:30"), "în afara serii"),
        (MOMENT.format(id="a", at="05:00", until="07:00"), "în afara serii"),
        (MOMENT.format(id="a", at="19:00", until="20:00") + 'who = "x"\n', "chei necunoscute"),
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
    windows = [moment(mid) for mid in (*AGENT_MOMENTS, "zona")]
    for t, command in oracle_script():
        assert any(m["start_t"] < t <= m["end_t"] for m in windows), (t, command.__name__)


# ---------------------------------------------------------------------- 2. the train

# Each moment's figures are checked by one function, used for the default seed (12) and
# again for seed 31. The thresholds come from the worst of seeds 12, 5 and 31; the
# comments give the measured values in that order.


def check_tren(on: Run, oracle: Run) -> None:
    target = load_scenario(SCENARIO).settings.get("disp_gate_wait_s", 120)
    wait_on, minutes_on = gate_figures(on, "poarta-est", "tren")
    wait_or, minutes_or = gate_figures(oracle, "poarta-est", "tren")
    assert wait_on >= target + 20  # measured: 177 / 248 / 224 s against a target of 120 s
    assert minutes_on >= 1500  # measured: 2,278 / 2,923 / 2,761 person-minutes
    assert wait_or <= wait_on / 3  # measured: 22 / 30 / 29 s
    assert minutes_or <= minutes_on / 3  # measured: 261 / 253 / 371


def test_tren_the_dispatcher_alone_lets_the_queue_grow_and_the_oracle_does_not(on, oracle):
    check_tren(on, oracle)


# ---------------------------------------------------------------------- 3. the gate


def check_poarta(on: Run, oracle: Run) -> None:
    target = load_scenario(SCENARIO).settings.get("disp_gate_wait_s", 120)
    wait_on, minutes_on = gate_figures(on, "poarta-est", "poarta")
    wait_or, minutes_or = gate_figures(oracle, "poarta-est", "poarta")
    assert wait_on >= target + 60  # measured: 500 / 293 / 267 s
    assert minutes_on >= 1500  # measured: 4,112 / 3,213 / 3,243 person-minutes
    assert wait_or <= wait_on / 3  # measured: 27 / 40 / 22 s
    assert minutes_or <= minutes_on / 3  # measured: 240 / 302 / 189


def test_poarta_the_walk_round_queue_at_est_is_absorbed_only_with_the_oracle(on, oracle):
    check_poarta(on, oracle)


# ---------------------------------------------------------------------- 4. the bars


def gave_up_at_faulty_bars(run: Run) -> int:
    figures = bar_figures(run, "arena", "baruri")
    return sum(figures[sid]["abandoned"] for sid in FAULTY_BARS)


def check_baruri(on: Run, oracle: Run) -> None:
    m = moment("baruri")
    speeds = load_scenario(SCENARIO).speeds
    arena = bar_figures(on, "arena", "baruri")
    # The rest of the evening the Arena bars are fine: none passes five minutes outside
    # the moment and the quarter of an hour after it. Measured: 50 / 44 / 90 s.
    assert wait_outside(on, "baruri") < SHORT_WAIT_S
    # Inside it, the two bars left with one barman each read ten minutes or more for
    # most of it, and people give up. Measured: 33 and 34 / 32 and 31 / 33 and 33 minutes;
    # 389 / 310 / 415 people.
    for sid in FAULTY_BARS:
        assert arena[sid]["minutes_over_10"] >= 20, sid
    assert gave_up_at_faulty_bars(on) >= 200
    # The beer hall's bars stay free. Measured: 48 / 32 / 24 s.
    beer_hall = bar_figures(on, "beraria", "baruri")
    assert all(f["max_wait_s"] < 180 for f in beer_hall.values())
    # The first sign comes after the shift change, while the clock is still slow, so the
    # agent has time to act. Measured: 20:41 / 20:43 / 20:42 (slow until 21:00).
    first = first_long_wait(on, "baruri")
    assert first is not None and m["start_t"] < first
    assert speed_at(speeds, first) <= SLOW and slow_from(speeds, first) >= 30
    # The oracle's gain, counted inside the moment only: people who gave up at the two
    # bars. Measured: 11 / 3 / 21 against 389 / 310 / 415.
    assert gave_up_at_faulty_bars(oracle) <= gave_up_at_faulty_bars(on) / 3
    # Outside the moment the Arena bars stay fine with the oracle too. Measured: 72 / 50 / 45 s.
    assert wait_outside(oracle, "baruri") < SHORT_WAIT_S
    # It gives back what it changed: after the moment every stand has the same servers as
    # without it.
    after = m["end_t"] + GRID_S
    assert oracle.rec.at(after).stands and [s[4] for s in oracle.rec.at(after).stands] == [
        s[4] for s in on.rec.at(after).stands
    ]
    # A quarter of an hour after the next shift arrives, every Arena bar is under five
    # minutes again. Measured: at most 90 s.
    for run in (on, oracle):
        assert max(arena_bar_waits(run, m["end_t"] + 15 * 60, END_T)) < SHORT_WAIT_S


def test_baruri_two_arena_bars_short_of_staff_overflow_only_inside_the_moment(on, oracle):
    check_baruri(on, oracle)


def test_baruri_without_the_dispatcher_the_bars_are_the_same(off):
    """The dispatcher does not staff bars: `off` has the same fault and the same recovery.
    Measured: 34 and 34 minutes of ten minutes or more; 62 s after the moment."""
    m = moment("baruri")
    arena = bar_figures(off, "arena", "baruri")
    assert all(arena[sid]["minutes_over_10"] >= 20 for sid in FAULTY_BARS)
    assert max(arena_bar_waits(off, m["end_t"] + 15 * 60, END_T)) < SHORT_WAIT_S


# ---------------------------------------------------------------------- 5. the zone


def check_zona(on: Run) -> None:
    m = moment("zona")
    zone = "muzeul-planetelor"
    inside = [t for t in range(int(m["start_t"]), int(m["end_t"]) + 1, GRID_S)]
    before = [t for t in range(int(m["start_t"]) - 3600, int(m["start_t"]), GRID_S)]
    assert any(to_promote(on, zone, t) for t in inside)  # first at 22:10 / 22:09 / 22:10
    assert not any(to_promote(on, zone, t) for t in before)
    # Well over the groups of under 10 that are hidden everywhere: the mean of the hour
    # before the drop. Measured: 143 / 152 / 161 phones.
    assert engagement(on, zone, m["start_t"])[1] >= 30
    zi = next(i for i, z in enumerate(on.rec.zones) if z["id"] == zone)
    assert on.rec.at(m["start_t"]).phone[zi] >= 30


def test_zona_the_museum_becomes_a_zone_to_promote_by_the_panels_rule(on):
    check_zona(on)


def museum_people(run: Run, t: float) -> int:
    return run.series["zone:muzeul-planetelor"][int(t // GRID_S) - 1]


def check_zona_answer(on: Run, oracle: Run) -> None:
    m = moment("zona")
    zone = "muzeul-planetelor"
    sent = [n for n in oracle.engine.notifications if n["suggest"] == {"zone": zone}]
    assert len(sent) == 1 and sent[0]["t"] == T("22:11")
    # It reaches phones with the app only, well over the groups of under 10 that are hidden,
    # and a part of the groups follow it. Measured: 1,838 / 1,821 / 1,850 phones, 217 / 215 /
    # 185 groups, 654 / 677 / 560 people.
    assert sent[0]["notified"] >= 1000 and sent[0]["groups"] >= 100
    # The public comes back: at the end of the moment the museum holds several times what
    # it holds with the dispatcher alone. Measured: 747 / 752 / 647 against 99 / 106 / 83.
    assert museum_people(oracle, m["end_t"]) >= 3 * museum_people(on, m["end_t"])
    # And the panel stops listing it, while with the dispatcher alone it is still listed.
    assert to_promote(on, zone, m["end_t"])
    assert not to_promote(oracle, zone, m["end_t"])
    # Nobody was forced: no visitor of the oracle's evening is directed by hand.
    assert not any(a.manual is not None for a in oracle.engine.agents)


def test_zona_the_oracle_brings_the_public_back(on, oracle):
    check_zona_answer(on, oracle)


# ---------------------------------------------------------------------- 6. the emergency


def check_medical(on: Run, oracle: Run) -> None:
    on_case, oracle_case = challenge(on, "medical"), challenge(oracle, "medical")
    # The dispatcher alone: resolved, the first medic there after 155 / 154 / 247 s
    # (deadline 360 s): it sends one only when the emergency starts.
    assert on_case["state"] == "resolved"
    assert on_case["response_s"] >= 90
    # The oracle: the medic was already in the Arena. Measured: 0 s.
    assert oracle_case["state"] == "resolved"
    assert oracle_case["response_s"] <= on_case["response_s"] / 3


def test_medical_the_prepositioned_medic_answers_at_once(on, oracle):
    check_medical(on, oracle)


def test_medical_the_oracle_moves_only_medics_and_takes_nobody_from_a_gate(oracle):
    """Read just before and just after each of the oracle's medical commands, at the same
    instant: only medics change post, and every gate keeps its staff."""
    assert set(PROBE.seen) == {f"{w} {n}" for w in ("before", "after") for n in MEDICAL_COMMANDS}
    for name in MEDICAL_COMMANDS:
        (posts_before, gates_before), (posts_after, gates_after) = (
            PROBE.seen[f"before {name}"],
            PROBE.seen[f"after {name}"],
        )
        assert gates_after == gates_before, name
        moved = [sid for sid in posts_before if posts_after[sid] != posts_before[sid]]
        assert all(posts_before[sid][0] == "medical" for sid in moved), (name, moved)
        if name == "medic_to_arena":
            assert len(moved) == 1 and posts_after[moved[0]][1] == ("zone", "arena")


# ---------------------------------------------------------------------- 7. the delay


def check_intarziere(on: Run) -> None:
    perfs = {p.performance_id: p for p in on.engine.perfs}
    assert perfs["asap-rocky"].start_t == T("00:15")
    assert max(p.end_t for p in on.engine.perfs) <= T("06:00")


def test_intarziere_moves_asap_rocky_and_the_rest_of_the_night(on):
    check_intarziere(on)


# ---------------------------------------------------------------------- another seed


def test_every_moment_holds_on_another_seed(on_other_seed, oracle_other_seed):
    """Seed 31: the same checks, so that no moment hangs on the default seed."""
    on, oracle = on_other_seed, oracle_other_seed
    assert int(on.engine.s["seed"]) == int(oracle.engine.s["seed"]) == OTHER_SEED
    assert int(load_scenario(SCENARIO).settings.get("seed", 12)) != OTHER_SEED
    check_tren(on, oracle)
    check_poarta(on, oracle)
    check_baruri(on, oracle)
    check_zona(on)
    check_zona_answer(on, oracle)
    check_medical(on, oracle)
    check_intarziere(on)
    for run in (on, oracle):
        assert run.score["consistency"]["ok"] and run.score["refused"] == []


# ---------------------------------------------------------------------- 8. the three modes


def test_the_three_modes_are_ordered(off, on, oracle):
    a, b, c = off.score, on.score, oracle.score
    staff_minutes = [s["staff"]["uncovered_staff_minutes"] for s in (a, b, c)]
    lost = [s["incidents"]["failed"] for s in (a, b, c)]
    queues = [s["gates"]["queue_person_minutes"] for s in (a, b, c)]
    # Measured: off 4,174.5 / on 367.5 / oracle 307.5 uncovered staff-minutes; lost 2 / 0 / 0;
    # entrances (queues plus the walk round the closed gate) 45,377.6 / 21,390.1 / 14,662.0
    # person-minutes, of which queues 29,405 / 7,860 / 1,826.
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
