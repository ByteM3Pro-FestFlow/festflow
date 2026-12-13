"""The engine: one evening, event by event.

Model, in short:

- **Discrete events.** Nothing is stepped. A walker's position is a straight segment in
  time (`A → B` between `T0` and `T1`); the engine only wakes when a leg ends, a stay
  ends, a gate admits someone, a phone takes a fix. The same seed and the same commands
  at the same simulated times give the same evening, whatever the playback speed.
- **People walk only on the alleys.** A route is a list of legs along graph edges; each
  walker keeps a personal sideways offset inside the alley width. Zones are entered and
  left only through their entry nodes; inside, people stand at spots and mill around.
- **Groups decide, members walk.** Every visitor belongs to a group (often of one). The
  group picks the next goal from its favourites and the pull of each zone; each member
  routes there on its own.
- **Truth and measurement are separate.** The engine knows where everyone is. What the
  phones would report (GPS error, visit rules) lives in `phones.py`, and what the
  sensors count comes from gate crossings.
"""

from __future__ import annotations

import heapq
import math
import random
import uuid
from collections import deque
from datetime import UTC, datetime, timedelta

import numpy as np

from . import settings as settings_mod
from .autowalk import AutoWalkMixin
from .dispatch import DispatchMixin
from .notify import NotifyMixin
from .observe import ObserveMixin
from .orders import OrdersMixin
from .phones import PhoneMixin
from .queues import QueueMixin
from .scenario import (
    CLOSING_LOCAL_HOUR,
    END_T,
    SCRIPTED_COMMANDS,
    START_LOCAL_HOUR,
    Lineup,
    Scenario,
)
from .world import INF, World

# Agent states (PROTOCOL.md). APPROACH and GONE never appear in frames.
APPROACH, QUEUE, WALK, DWELL, LINGER, LEAVE, GONE = 0, 1, 2, 3, 4, 5, 6
VISITOR, STAFF, PUPPET = 0, 1, 2
F_TICKET, F_APP, F_STAFF, F_PUPPET, F_MISMATCH, F_MANUAL = 1, 2, 4, 8, 16, 32
F_AUTO = 64  # a real phone's marker walking on its own (autowalk.py)
NO_ZONE, DEST_EXIT, DEST_POINT, DEST_NONE = 255, 254, 253, 255

(
    EV_ARRIVE,
    EV_APPROACH,
    EV_LEG,
    EV_DECIDE,
    EV_MILL,
    EV_ADMIT,
    EV_MINUTE,
    EV_SENSOR,
    EV_INCIDENT_END,
    EV_SCRIPT,
    EV_STAFF,
    EV_RETRY,
    EV_REFRESH,
    EV_END,
    EV_DISPATCH,
    EV_CHALLENGE,
    EV_QUEUES,
    EV_AUTOWALK,
) = range(18)

CLOSING_T = float(((CLOSING_LOCAL_HOUR + 24) - START_LOCAL_HOUR) * 3600)
GROUP_SIZES = (1, 2, 3, 4, 5, 6)
GROUP_WEIGHTS = (20, 35, 20, 15, 6, 4)
FAV_COUNTS = (1, 2, 3, 4, 5)
FAV_WEIGHTS = (15, 30, 28, 17, 10)
DWELL_MEDIAN_S = {"bar": 1500, "stand": 1200, "attraction": 1800, "stage": 2100}
STAFF_ROLES = {"poarta": "Poartă", "securitate": "Securitate", "medical": "Medical"}
PROFILES = ("punctual", "late", "night_owl", "early_leaver", "no_show")
MAX_QUEUE_SLOT_M = 7.0
HURRY = 1.8  # how much faster than their walk staff move towards an incident


class CommandError(ValueError):
    """A command that cannot be applied; the message is shown to the operator. `code` is
    a stable name of the reason, for whoever reads the refusal by program (the command
    queue of the API): `invalid_command` unless the command says something more exact."""

    def __init__(self, message: str = "", *, code: str = "invalid_command"):
        super().__init__(message)
        self.code = code


class Goal:
    __slots__ = ("kind", "zone", "edge", "s", "gate", "until", "text")

    def __init__(self, kind, *, zone=-1, edge=-1, s=0.0, gate=-1, until=INF, text=""):
        self.kind = kind  # "zone" | "point" | "exit"
        self.zone = zone
        self.edge = edge
        self.s = s
        self.gate = gate
        self.until = until
        self.text = text


class Agent:
    __slots__ = (
        "id",
        "kind",
        "ticket",
        "app",
        "group",
        "wave",
        "speed",
        "ox",
        "oy",
        "state",
        "epoch",
        "node",
        "edge",
        "s",
        "zone",
        "entry",
        "queue",
        "q_t",
        "steps",
        "leg",
        "goal",
        "manual",
        "arrived_t",
        "gone_t",
        "history",
        "visits",
        "role",
        "post",
        "label",
        "device_id",
        "external",
        "at_post",
        "pinned",
        "home",
        "need",
        "challenge",
        "shift",
        "moved_t",
        "lane",
    )

    def __init__(self, aid: int, kind: int):
        self.id = aid
        self.kind = kind
        self.ticket = False
        self.app = False
        self.group = None
        self.wave = None
        self.speed = 1.0
        self.ox = 0.0
        self.oy = 0.0
        self.state = APPROACH
        self.epoch = 0
        self.node = -1
        self.edge = -1
        self.s = 0.0
        self.zone = -1
        self.entry = -1
        self.queue = -1
        self.q_t = 0.0
        self.steps: list = []
        self.leg = None
        self.goal: Goal | None = None
        self.manual: Goal | None = None
        self.arrived_t = None
        self.gone_t = None
        self.history: list = []
        self.visits: list = []
        self.role = None
        self.post = None
        self.label = None
        self.device_id = None
        self.external = False  # a real phone from the API, shown as a puppet
        self.at_post = False
        # Staff only: fixed by the operator, where they belong, what they cover now.
        self.pinned = False
        self.home = None
        self.need = None
        self.challenge = None
        self.shift: list = []
        self.moved_t = -INF
        self.lane = False  # counted right now as an extra lane of a gate


class Group:
    __slots__ = (
        "id",
        "members",
        "ticket",
        "favs",
        "profile",
        "arrive_t",
        "gate",
        "leave_t",
        "wave",
        "goal",
        "seq",
        "lead",
        "origin_m",
        "scripted",
        "avoid",
        "first_goal",
        "arrived",
        "stay_s",
    )

    def __init__(self, gid: int):
        self.id = gid
        self.members: list[Agent] = []
        self.ticket = False
        self.favs: list[int] = []
        self.profile = "punctual"
        self.arrive_t = 0.0
        self.gate = 0
        self.leave_t = None
        self.wave = None
        self.goal: Goal | None = None
        self.seq = 0
        self.lead = 900.0
        self.origin_m = 0.0
        self.scripted = True
        self.avoid: dict[int, float] = {}
        self.first_goal = None
        self.arrived = False
        self.stay_s = None


class GateState:
    __slots__ = (
        "info",
        "open",
        "lanes",
        "staff",
        "queue",
        "in_total",
        "out_total",
        "win_in",
        "win_out",
        "busy",
        "epoch",
        "wait_s",
        "joined",
        "closed_t",
        "queued_t",
        "closed_rate",
        "closed_lanes",
    )

    def __init__(self, info, lanes: int):
        self.info = info
        self.open = True
        self.lanes = lanes
        self.staff = 0
        self.queue: deque[Agent] = deque()
        self.in_total = 0
        self.out_total = 0
        self.win_in = 0
        self.win_out = 0
        self.busy = False
        self.epoch = 0
        self.wait_s = 0.0
        self.joined = 0  # everyone who ever joined this queue
        self.closed_t = 0.0  # when the gate last closed
        self.queued_t = 0.0  # when its queue last went from empty to non-empty
        self.closed_rate = 0.0  # people per minute it served when it last closed
        self.closed_lanes = lanes  # its base lanes when it last closed


def travel_seconds(distance_m: float) -> float:
    """Door-to-gate time from a straight-line distance: parking and the last walk,
    then town roads, then the open road."""
    near = min(distance_m, 3000.0)
    mid = min(max(distance_m - 3000.0, 0.0), 12000.0)
    far = max(distance_m - 15000.0, 0.0)
    return 300.0 + near / 5.5 + mid / 12.5 + far / 19.5


class Engine(
    PhoneMixin, ObserveMixin, DispatchMixin, OrdersMixin, QueueMixin, NotifyMixin, AutoWalkMixin
):
    _ev_autowalk = EV_AUTOWALK

    # The last five kilometres, one ring per kilometre (docs/05-localizare-geofencing.md).
    APPROACH_THRESHOLDS_M = (5000, 4000, 3000, 2000, 1000)
    # Approach zones (`approach_zones` on): the share of groups that come by a road with
    # zones on it, and how far inside a zone a phone is when it matches it.
    APPROACH_ZONE_SHARE = 0.8
    APPROACH_ZONE_FIX_M = 20.0

    def __init__(
        self,
        world: World,
        lineup: Lineup,
        scenario: Scenario | None = None,
        overrides: dict | None = None,
        emit: bool = False,
    ):
        self.world = world
        self.lineup = lineup
        self.scenario = scenario
        self.s = settings_mod.defaults()
        if scenario:
            self.s.update(scenario.settings)
        for key, value in (overrides or {}).items():
            self.s[key] = settings_mod.coerce(key, value)
        self.emit = emit
        self.t = 0.0
        self.end_t = END_T
        self.closing_t = CLOSING_T
        self.mode = "auto"
        self.rng = random.Random(int(self.s["seed"]))
        self.nprng = np.random.default_rng(int(self.s["seed"]))
        # Ids never draw from the generators that drive behaviour: whether events are
        # emitted, and how many, must not change the evening.
        self.id_rng = random.Random(int(self.s["seed"]) * 1_000_003 + 0x5EED)
        self.start_dt = datetime.strptime(lineup.start_iso, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=UTC
        )
        # A private copy of the programme: delays change it during the run.
        self.perfs = [
            type(p)(**{f: getattr(p, f) for f in p.__dataclass_fields__})
            for p in lineup.performances
        ]
        self.arena = world.zone_index[self.perfs[0].zone_id] if self.perfs else -1

        self._heap: list = []
        self._seq = 0
        self.agents: list[Agent] = []
        self.groups: dict[int, Group] = {}
        self.waves: dict[int, dict] = {}
        self.held: list[Group] = []
        self._alloc(int(self.s["people"]) + 2048)

        nz, ne = world.nz, world.ne
        self.zone_people = [0] * nz
        self.zone_staff = [0] * nz
        self.zone_closed = [False] * nz
        self.zone_capacity = [z.capacity for z in world.zones]
        self.zone_pull = [1.0] * nz
        self.zone_in = [0] * nz
        self.zone_out = [0] * nz
        self.dwell_sum = [0.0] * nz
        self.dwell_n = [0] * nz
        self.zone_gate = [-1] * nz
        for g in world.gates:
            if g.zone >= 0:
                self.zone_gate[g.zone] = g.index
        self.edge_n = [0] * ne
        self.edge_closed = [False] * ne
        self.gates = [GateState(g, 8 if g.zone >= 0 else 2) for g in world.gates]

        self.n_people = 0
        self.approaching = 0
        self.queued = 0
        self.inside = 0
        self.departed = 0
        self.no_show = 0
        self.spawned_inside = 0
        self.ticketless_entries = 0
        self.arrivals = 0  # cumulative site entries (gates and direct spawns)
        self.incidents: dict[int, dict] = {}
        self._incident_seq = 0
        self.network_down = False
        self.log_entries: list[dict] = []
        self.command_log: list[dict] = []
        self.outbox: list[dict] = []
        self.offline_queue: list[dict] = []  # phone events held during a network outage
        self.readings_outbox: list[dict] = []
        self.ev_counts = {
            "zone_enter": 0,
            "zone_exit": 0,
            "location": 0,
            "approach": 0,
            "sensor_readings": 0,
        }
        self._init_phones()
        self._init_observe()
        self._init_dispatch()
        self._init_orders()
        self._init_queues()
        self._init_notify()
        self._init_autowalk()
        # Its own generator: naming the approach zones must never change the evening itself.
        self.approach_rng = random.Random(int(self.s["seed"]) * 1_000_003 + 0xA20E)
        self.approach_zone_phones: dict[str, int] = {}  # zone id → phones that named it

        self._refresh_routes()
        self._push(30.0, EV_REFRESH, None, 0)
        self._push(self.end_t, EV_END, None, 0)
        self._push(60.0, EV_MINUTE, None, 0)
        self.sensor_window_s = 300
        self._sensor_start = 0.0
        self._sensor_epoch = 0
        self._push(float(self.sensor_window_s), EV_SENSOR, None, 0)
        self.next_fix_t = float(self.s["fix_interval"])

        self._populate()
        self._initial_staff()
        if scenario:
            for item in scenario.incidents:
                self._push(item["t"], EV_SCRIPT, item, 0)
            for item in scenario.puppets:
                self._scenario_puppet(item)
        self.log("info", "clock", f"Rulare nouă: {self.n_people} oameni, sămânța {self.s['seed']}")

    # ================================================================== storage

    def _alloc(self, cap: int) -> None:
        self.cap = cap
        f8 = lambda: np.zeros(cap, dtype=np.float64)  # noqa: E731
        self.AX, self.AY, self.BX, self.BY, self.T0, self.T1 = f8(), f8(), f8(), f8(), f8(), f8()
        self.NEXT_T = np.full(cap, INF)
        self.STATE = np.zeros(cap, dtype=np.uint8)
        self.FLAGS = np.zeros(cap, dtype=np.uint8)
        self.ZONE = np.full(cap, NO_ZONE, dtype=np.uint8)
        self.DEST = np.full(cap, DEST_NONE, dtype=np.uint8)
        self.EDGE = np.full(cap, -1, dtype=np.int16)
        self.ONMAP = np.zeros(cap, dtype=bool)
        self.KIND = np.zeros(cap, dtype=np.uint8)
        self._alloc_phones(cap)

    def _grow(self) -> None:
        old = self.cap
        new = old * 2
        for name, value in list(vars(self).items()):
            if isinstance(value, np.ndarray) and value.ndim == 1 and len(value) == old:
                grown = np.empty(new, dtype=value.dtype)
                grown[:old] = value
                grown[old:] = self._fill_value(name)
                setattr(self, name, grown)
        self.cap = new

    @staticmethod
    def _fill_value(name: str):
        return {
            "NEXT_T": INF,
            "ZONE": NO_ZONE,
            "DEST": DEST_NONE,
            "EDGE": -1,
            "CONF": -1,
            "CAND": -1,
        }.get(name, 0)

    def _new_agent(self, kind: int) -> Agent:
        if len(self.agents) >= self.cap:
            self._grow()
        a = Agent(len(self.agents), kind)
        angle = self.rng.uniform(0, 2 * math.pi)
        radius = math.sqrt(self.rng.random())
        a.ox, a.oy = radius * math.cos(angle), radius * math.sin(angle)
        self.agents.append(a)
        self.KIND[a.id] = kind
        return a

    # ================================================================== time

    def _push(self, t: float, kind: int, obj, arg) -> None:
        self._seq += 1
        heapq.heappush(self._heap, (t, self._seq, kind, obj, arg))

    def run_until(self, t_end: float) -> None:
        """Advance the simulated clock to `t_end`, handling everything due on the way."""
        heap = self._heap
        handlers = self._handlers
        while True:
            t_event = heap[0][0] if heap else INF
            if self.next_fix_t <= t_event:
                if self.next_fix_t > t_end:
                    break
                self.t = self.next_fix_t
                self._fix_tick()
                self.next_fix_t += float(self.s["fix_interval"])
                continue
            if t_event > t_end:
                break
            t, _, kind, obj, arg = heapq.heappop(heap)
            self.t = t
            handlers[kind](self, obj, arg)
        self.t = t_end

    def advance(self, seconds: float) -> None:
        self.run_until(self.t + seconds)

    def iso(self, t: float | None = None) -> str:
        moment = self.start_dt + timedelta(seconds=int(self.t if t is None else t))
        return moment.strftime("%Y-%m-%dT%H:%M:%SZ")

    def local(self, t: float | None = None) -> str:
        total = int(self.t if t is None else t) + START_LOCAL_HOUR * 3600
        return f"{(total // 3600) % 24:02d}:{(total % 3600) // 60:02d}"

    def log(self, level: str, kind: str, text: str) -> None:
        self.log_entries.append(
            {
                "seq": len(self.log_entries) + 1,
                "t": round(self.t, 1),
                "level": level,
                "kind": kind,
                "text": text,
            }
        )

    def _note(self, a: Agent, text: str) -> None:
        a.history.append((self.t, text))
        if len(a.history) > 80:
            del a.history[:30]

    # ================================================================== kinematics

    def pos(self, a: Agent) -> tuple[float, float]:
        i = a.id
        t0, t1 = self.T0[i], self.T1[i]
        if t1 <= t0 or self.t >= t1:
            return float(self.BX[i]), float(self.BY[i])
        f = (self.t - t0) / (t1 - t0)
        ax, ay = self.AX[i], self.AY[i]
        return float(ax + (self.BX[i] - ax) * f), float(ay + (self.BY[i] - ay) * f)

    def positions(self, idx: np.ndarray, t: float | None = None):
        t = self.t if t is None else t
        t0, t1 = self.T0[idx], self.T1[idx]
        span = t1 - t0
        moving = span > 0
        f = np.where(moving, np.clip((t - t0) / np.where(moving, span, 1.0), 0.0, 1.0), 1.0)
        ax, ay = self.AX[idx], self.AY[idx]
        return ax + (self.BX[idx] - ax) * f, ay + (self.BY[idx] - ay) * f

    def _stand(self, a: Agent, x: float, y: float) -> None:
        i = a.id
        self.AX[i] = self.BX[i] = x
        self.AY[i] = self.BY[i] = y
        self.T0[i] = self.T1[i] = self.t

    def _move(self, a: Agent, x: float, y: float, seconds: float) -> None:
        i = a.id
        px, py = self.pos(a)
        self.AX[i], self.AY[i], self.BX[i], self.BY[i] = px, py, x, y
        self.T0[i], self.T1[i] = self.t, self.t + seconds
        self.NEXT_T[i] = self.t + seconds
        self._push(self.t + seconds, EV_LEG, a, a.epoch)

    def _set_state(self, a: Agent, state: int) -> None:
        a.state = state
        self.STATE[a.id] = state

    def _speed(self, a: Agent) -> float:
        speed = a.speed * self.s["walk_speed"]
        if a.challenge is not None:  # staff answering an incident hurry
            speed *= HURRY
        return max(0.2, speed)

    def _edge_factor(self, e: int) -> float:
        """Walking speed on an edge relative to free walking (Weidmann's curve)."""
        if not self.s["congestion"]:
            return 1.0
        density = self.edge_n[e] / (self.world.edge_len[e] * self.world.edge_width[e])
        if density <= 0.3:
            return 1.0
        if density >= 5.0:
            return 0.1
        factor = max(0.1, min(1.0, 1.0 - math.exp(-1.913 * (1.0 / density - 1.0 / 5.4))))
        stewards = self.edge_stewards[e]
        if stewards:  # someone directing the flow: up to half as fast again
            factor = min(1.0, factor * (1.0 + 0.25 * min(stewards, 2)))
        return factor

    def _refresh_routes(self) -> None:
        w = self.world
        weights = [
            INF if self.edge_closed[e] else w.edge_len[e] / self._edge_factor(e)
            for e in range(w.ne)
        ]
        self._dist, self._next = w.shortest(weights)

    # ================================================================== population

    def _populate(self) -> None:
        total = int(self.s["people"])
        made = 0
        while made < total:
            size = min(self.rng.choices(GROUP_SIZES, GROUP_WEIGHTS)[0], total - made)
            self._new_group(size, self.rng.random() < self.s["ticket_share"])
            made += size

    def _pick_favs(self, after_t: float) -> list[int]:
        pool = [p for p in self.perfs if p.end_t > after_t + 600]
        count = min(len(pool), self.rng.choices(FAV_COUNTS, FAV_WEIGHTS)[0])
        chosen: list[int] = []
        while len(chosen) < count:
            pick = self.rng.choices(pool, [p.popularity for p in pool])[0]
            pool.remove(pick)
            chosen.append(pick.index)
        return chosen

    def _new_group(
        self,
        size: int,
        ticket: bool,
        *,
        arrive_t: float | None = None,
        gate: int | None = None,
        app_share: float | None = None,
        wave=None,
        stay_s: float | None = None,
        first_goal=None,
        through_gate: bool = True,
        announced: bool = False,
    ) -> Group:
        rng = self.rng
        g = Group(len(self.groups) + 1)
        self.groups[g.id] = g
        g.ticket = ticket
        g.wave = wave
        g.scripted = arrive_t is None
        g.first_goal = first_goal
        g.lead = rng.uniform(0.6, 1.5)
        roll = rng.random()
        s = self.s
        if not g.scripted:
            g.profile = "punctual"
        elif roll < s["no_show_share"]:
            g.profile = "no_show"
        elif roll < s["no_show_share"] + s["late_share"]:
            g.profile = "late"
        elif roll < s["no_show_share"] + s["late_share"] + s["night_owl_share"]:
            g.profile = "night_owl"
        elif roll < (
            s["no_show_share"] + s["late_share"] + s["night_owl_share"] + s["early_leaver_share"]
        ):
            g.profile = "early_leaver"
        if ticket:
            favs = self._pick_favs(arrive_t or 0.0)
            if g.profile == "early_leaver" and favs:
                favs = [max(favs, key=lambda i: self.perfs[i].popularity)]
            g.favs = sorted(favs, key=lambda i: self.perfs[i].start_t)
        if arrive_t is None:
            if ticket and g.favs:
                arrive_t = self.perfs[g.favs[0]].start_t - rng.uniform(900, 3000)
                if g.profile == "late":
                    arrive_t += rng.uniform(600, 3600)
            else:
                arrive_t = rng.triangular(0.0, 8.5 * 3600, 4.0 * 3600)
            arrive_t = max(arrive_t, rng.uniform(0, 600))
        g.arrive_t = arrive_t
        if stay_s is not None:
            g.stay_s = stay_s
        elif not (ticket and g.favs):
            g.stay_s = max(1200.0, rng.lognormvariate(math.log(6600), 0.5))
            if g.profile == "night_owl":
                g.stay_s *= 2
        if gate is None:
            sites = self.world.site_gates
            gate = sites[0] if rng.random() < s["west_gate_share"] or len(sites) < 2 else sites[1]
        g.gate = gate
        g.origin_m = rng.choices(
            (
                rng.uniform(800, 3000),
                rng.uniform(3000, 15000),
                rng.uniform(15000, 50000),
                rng.uniform(50000, 250000),
            ),
            (25, 25, 30, 20),
        )[0]
        share = s["app_share"] if app_share is None else app_share
        base_speed = rng.gauss(1.0, 0.12)
        for _ in range(size):
            a = self._new_agent(VISITOR)
            a.group = g
            a.wave = wave
            a.ticket = ticket
            a.app = rng.random() < share
            a.speed = min(1.5, max(0.6, base_speed * rng.gauss(1.0, 0.05)))
            self.FLAGS[a.id] = (F_TICKET if ticket else 0) | (F_APP if a.app else 0)
            if a.app:
                self._register_phone(a)
            g.members.append(a)
        self.n_people += size
        self.approaching += size
        if through_gate:
            self._push(arrive_t, EV_ARRIVE, g, 0)
            self._pending_groups.append(g)
        # Phones on the way report the last rings: the scenario's own population, and a
        # wave announced ahead (`lead_s`), whose people are still far from the gate.
        if ticket and (g.scripted or announced) and g.profile != "no_show":
            for a in g.members:
                if not a.app:
                    continue
                for d in self.APPROACH_THRESHOLDS_M:
                    when = arrive_t - travel_seconds(d)
                    if d < g.origin_m and when >= self.t:
                        self._push(when, EV_APPROACH, a, (d, arrive_t))
            self._plan_approach_zones(g, arrive_t)
        return g

    def _plan_approach_zones(self, g: Group, arrive_t: float) -> None:
        """Phones of a group that comes by a road with approach zones name each zone once,
        a few metres inside it (or where the trip starts, if that is already inside)."""
        bands = self.world.approach_bands.get(g.gate)
        if not self.s["approach_zones"] or not bands:
            return
        if self.approach_rng.random() >= self.APPROACH_ZONE_SHARE:
            return  # a road with no zone on it: these phones stay on the rings only
        for zone_id, near, far in bands:
            d = min(far - self.APPROACH_ZONE_FIX_M, g.origin_m)
            when = arrive_t - travel_seconds(d)
            if d <= near or when < self.t:
                continue
            for a in g.members:
                if a.app:
                    self._push(when, EV_APPROACH, a, (d, arrive_t, zone_id))

    def _initial_staff(self) -> None:
        w = self.world
        for gate in self.gates:
            for _ in range(int(self.s["staff_gate"])):
                self._add_staff("poarta", ("gate", gate.info.index), place=True)
        junctions = [i for i, k in enumerate(w.node_kind) if k == "junction"]
        for _ in range(int(self.s["staff_security"])):
            a = self._add_staff("securitate", None, place=False)
            self._spawn_at_node(a, self.rng.choice(junctions))
            self._staff_patrol(a)
        medical_posts = [zi for zi, z in enumerate(w.zones) if z.type == "stage"]
        for k in range(int(self.s["staff_medical"])):
            post = ("zone", medical_posts[k % len(medical_posts)]) if medical_posts else None
            self._add_staff("medical", post, place=True)

    # ================================================================== arrivals

    def _on_arrive(self, g: Group, _arg) -> None:
        if g.arrived:
            return
        if g.arrive_t > self.t + 0.5:  # delayed on the way
            self._push(g.arrive_t, EV_ARRIVE, g, 0)
            return
        size = len(g.members)
        if g.profile == "no_show":
            g.arrived = True
            self.approaching -= size
            self.no_show += size
            for a in g.members:
                self._set_state(a, GONE)
            return
        if g.scripted and self.t >= self.closing_t:  # too late: the site has closed
            g.arrived = True
            g.profile = "no_show"
            self.approaching -= size
            self.no_show += size
            for a in g.members:
                self._set_state(a, GONE)
            return
        if self.mode == "manual" and g.scripted:
            self.held.append(g)
            return
        gate = self.gates[g.gate]
        if not gate.open:
            others = [self.gates[i] for i in self.world.site_gates if self.gates[i].open]
            if others:  # walk around to the other entrance
                g.gate = others[0].info.index
                g.arrive_t = self.t + self.rng.uniform(480, 840)
                self._push(g.arrive_t, EV_ARRIVE, g, 0)
                self.dispatch_score["gate_diverted_person_minutes"] += (
                    size * (g.arrive_t - self.t) / 60.0
                )
                return
        g.arrived = True
        self.approaching -= size
        self.queued += size
        for a in g.members:
            self._join_site_queue(a, gate)
        self._kick(gate)

    def _join_site_queue(self, a: Agent, gate: GateState) -> None:
        info = gate.info
        depth = self.rng.uniform(2.0, 4.0 + min(40.0, 1.5 * math.sqrt(len(gate.queue))))
        side = self.rng.uniform(-6.0, 6.0)
        x = info.x + info.out_x * depth - info.out_y * side
        y = info.y + info.out_y * depth + info.out_x * side
        self._stand(a, x, y)
        self.ONMAP[a.id] = True
        self._set_state(a, QUEUE)
        self.NEXT_T[a.id] = INF
        a.queue = info.index
        a.q_t = self.t
        if not gate.queue:
            gate.queued_t = self.t
        gate.queue.append(a)
        gate.joined += 1

    def _rate_per_min(self, gate: GateState) -> float:
        return (gate.lanes + gate.staff) * self.s["gate_rate"]

    def _kick(self, gate: GateState) -> None:
        if gate.busy or not gate.queue or not gate.open:
            return
        gate.busy = True
        self._push(self.t + 60.0 / self._rate_per_min(gate), EV_ADMIT, gate, gate.epoch)

    def _on_admit(self, gate: GateState, epoch: int) -> None:
        if epoch != gate.epoch:
            return
        gate.busy = False
        if not gate.open or not gate.queue:
            return
        zi = gate.info.zone
        if zi >= 0 and self.zone_people[zi] >= self.zone_capacity[zi]:
            self._turn_queue_away(gate, "este plină")
            return
        a = gate.queue.popleft()
        a.queue = -1
        wait = self.t - a.q_t
        gate.wait_s += 0.1 * (wait - gate.wait_s)
        w = self.world
        if zi < 0:  # from outside to the gate itself
            a.leg = ("gate", gate.info.index)
            self._set_state(a, WALK)
            x, y = self.pos(a)
            dist = math.hypot(gate.info.x - x, gate.info.y - y)
            self._move(a, gate.info.x, gate.info.y, dist / self._speed(a))
        else:  # the last metres of the path, then across the zone edge
            e = gate.info.edge
            end = 0.0 if w.edge_u[e] == gate.info.node else w.edge_len[e]
            a.steps = [("cross", zi)]
            self._set_state(a, WALK)
            if a.edge == e and abs(a.s - end) > 1e-6:
                self._start_edge(a, e, a.s, end)
            else:
                self._next_step(a)
        self._kick(gate)

    def _enter_site(self, a: Agent, gate: GateState) -> None:
        gate.in_total += 1
        gate.win_in += 1
        self.queued -= 1
        self.inside += 1
        self.arrivals += 1
        self.INS[a.id] = True
        a.arrived_t = self.t
        a.node = gate.info.node
        a.leg = None
        self._note(a, f"A intrat pe la {gate.info.name}")
        self._after_entry(a)

    def _after_entry(self, a: Agent) -> None:
        g = a.group
        if a.manual is not None:
            self._pursue(a, a.manual)
        elif g.goal is None:
            self._group_decide(g)
        else:
            self._pursue(a, g.goal)

    def _on_approach(self, a: Agent, arg) -> None:
        distance, planned, *zone = arg
        g = a.group
        if g.arrive_t - planned > 0.5:  # the trip got longer since this was scheduled
            self._push(
                self.t + (g.arrive_t - planned), EV_APPROACH, a, (distance, g.arrive_t, *zone)
            )
            return
        # A zone event draws from its own generator, so the evening is the same with and without.
        rng = self.approach_rng if zone else self.rng
        eta = max(0.0, (g.arrive_t - self.t) * (1.0 + rng.gauss(0.0, 0.08)))
        self._emit_approach(a, distance, int(round(eta)), *zone)

    # ================================================================== walking

    def _start_edge(self, a: Agent, e: int, s0: float, s1: float) -> None:
        if a.edge != e:
            if a.edge >= 0:
                self.edge_n[a.edge] -= 1
            self.edge_n[e] += 1
            a.edge = e
            self.EDGE[a.id] = e
        a.node = -1
        a.leg = ("edge", e, s0, s1)
        x, y = self.world.edge_point(e, s1, a.ox, a.oy)
        px, py = self.pos(a)
        # Timed on the ground actually covered, so the sideways offset costs no speed.
        self._move(a, x, y, math.hypot(x - px, y - py) / (self._speed(a) * self._edge_factor(e)))

    def _leave_edge(self, a: Agent) -> None:
        if a.edge >= 0:
            self.edge_n[a.edge] -= 1
            a.edge = -1
            self.EDGE[a.id] = -1

    def _on_leg(self, a: Agent, epoch: int) -> None:
        if epoch != a.epoch:
            return
        leg = a.leg
        a.leg = None
        kind = leg[0]
        w = self.world
        if kind == "edge":
            e, s1 = leg[1], leg[3]
            a.s = s1
            if s1 <= 1e-6:
                self._leave_edge(a)
                a.node = w.edge_u[e]
            elif s1 >= w.edge_len[e] - 1e-6:
                self._leave_edge(a)
                a.node = w.edge_v[e]
            self._next_step(a)
        elif kind == "gate":
            self._enter_site(a, self.gates[leg[1]])
        elif kind == "in":
            self._settled_in_zone(a)
        elif kind == "mill":
            self._schedule_mill(a)
        elif kind == "out":
            self._left_zone(a)
            self._next_step(a)

    def _next_step(self, a: Agent) -> None:
        if not a.steps:
            self._arrived(a)
            return
        step = a.steps[0]
        kind = step[0]
        if kind == "edge":
            e = step[1]
            if self.edge_closed[e] and a.edge != e:
                self._replan(a)
                return
            a.steps.pop(0)
            self._start_edge(a, e, step[2], step[3])
        elif kind == "in":
            self._try_enter(a, step[1])
        elif kind == "cross":
            zi = step[1]
            if a.kind != STAFF and (
                self.zone_closed[zi] or self.zone_people[zi] >= self.zone_capacity[zi]
            ):  # it closed or filled up during the last steps to the edge
                self._bounce(a, zi, "este închisă" if self.zone_closed[zi] else "este plină")
                return
            a.steps.pop(0)
            self._cross(a, zi)
        elif kind == "out":
            a.steps.pop(0)
            a.leg = ("out",)
            ex, ey = self.world.node_xy[a.entry]
            x, y = self.pos(a)
            self._set_state(a, LEAVE if a.goal and a.goal.kind == "exit" else WALK)
            self._move(a, float(ex), float(ey), math.hypot(ex - x, ey - y) / self._speed(a))
        elif kind == "exit":
            self._exit_site(a, self.gates[step[1]])

    def _replan(self, a: Agent) -> None:
        goal = a.manual or a.goal
        if goal is not None:
            self._pursue(a, goal)

    def _arrived(self, a: Agent) -> None:
        """End of a route that does not end in a zone: a point on the promenade."""
        self.NEXT_T[a.id] = INF
        if a.kind == STAFF:
            self._staff_arrived(a)
            return
        self._set_state(a, LINGER)
        goal = a.goal
        if a.manual is None and goal is not None:
            when = max(goal.until, self.t + 20.0) + self.rng.uniform(0, 15)
            self.NEXT_T[a.id] = when
            self._push(when, EV_DECIDE, a.group, a.group.seq)

    # ================================================================== zones

    def _try_enter(self, a: Agent, zi: int) -> None:
        if a.kind == STAFF:
            a.steps[0] = ("cross", zi)
            self._next_step(a)
            return
        if self.zone_closed[zi]:
            self._bounce(a, zi, "este închisă")
            return
        if self.zone_people[zi] >= self.zone_capacity[zi]:
            self._bounce(a, zi, "este plină")
            return
        gi = self.zone_gate[zi]
        if gi >= 0:
            gate = self.gates[gi]
            if not gate.open:
                self._bounce(a, zi, "are poarta închisă")
                return
            a.steps.pop(0)
            a.queue = gi
            a.q_t = self.t
            self._set_state(a, QUEUE)
            self.NEXT_T[a.id] = INF
            if not gate.queue:
                gate.queued_t = self.t
            gate.queue.append(a)
            gate.joined += 1
            self._kick(gate)
            return
        a.steps[0] = ("cross", zi)
        self._next_step(a)

    def _bounce(self, a: Agent, zi: int, why: str) -> None:
        self._note(a, f"{self.world.zones[zi].name} {why}; își schimbă planul")
        a.steps = []
        if a.manual is not None:
            self._hold(a, 60.0)
            return
        g = a.group
        g.avoid[zi] = self.t + 600.0
        self._group_decide(g)

    def _hold(self, a: Agent, seconds: float) -> None:
        """Stand where you are and look again later."""
        self._set_state(a, LINGER)
        when = self.t + seconds
        self.NEXT_T[a.id] = when
        self._push(when, EV_RETRY, a, a.epoch)

    def _on_retry(self, a: Agent, epoch: int) -> None:
        if epoch != a.epoch or a.state == GONE:
            return
        if a.kind == STAFF:
            self._staff_go(a)
        elif a.manual is not None:
            self._pursue(a, a.manual)
        else:
            self._group_decide(a.group)

    def _cross(self, a: Agent, zi: int) -> None:
        """Step over the zone edge at an entry node: from here on the agent is in the zone."""
        w = self.world
        a.zone = zi
        a.entry = a.node
        self.ZONE[a.id] = zi
        gi = w.gate_of_node.get(a.node)
        if gi is not None:  # the sensor at a zone gate counts whoever passes, staff too
            self.gates[gi].in_total += 1
            self.gates[gi].win_in += 1
        if a.kind == STAFF:
            self.zone_staff[zi] += 1
        else:
            self.zone_people[zi] += 1
            self.zone_in[zi] += 1
            a.visits.append([zi, self.t, None])
            self._note(a, f"A intrat în {w.zones[zi].name}")
            if not a.ticket and w.zones[zi].requires_ticket:
                self.ticketless_entries += 1
        seen = w.entry_spots[a.entry]
        sx, sy = w.spots[zi][seen[self.rng.randrange(len(seen))]]
        x, y = self.pos(a)
        a.leg = ("in",)
        self._set_state(a, DWELL)
        self._move(a, float(sx), float(sy), math.hypot(sx - x, sy - y) / (0.8 * self._speed(a)))

    def _settled_in_zone(self, a: Agent) -> None:
        if a.kind == STAFF:
            self._staff_arrived(a)
            return
        goal = a.goal
        if a.manual is None and goal is not None:
            when = max(goal.until, self.t + 60.0) + self.rng.uniform(0, 15)
            self._push(when, EV_DECIDE, a.group, a.group.seq)
        self._schedule_mill(a)

    def _schedule_mill(self, a: Agent) -> None:
        when = self.t + self.rng.uniform(120, 420)
        self.NEXT_T[a.id] = when
        self._push(when, EV_MILL, a, a.epoch)

    def _on_mill(self, a: Agent, epoch: int) -> None:
        if epoch != a.epoch or a.zone < 0:
            return
        w = self.world
        seen = w.entry_spots[a.entry]
        sx, sy = w.spots[a.zone][seen[self.rng.randrange(len(seen))]]
        x, y = self.pos(a)
        dist = math.hypot(sx - x, sy - y)
        if dist > 60.0 or not w.segment_in_zone(a.zone, x, y, float(sx), float(sy)):
            self._schedule_mill(a)
            return
        a.leg = ("mill",)
        self._move(a, float(sx), float(sy), dist / (0.6 * self._speed(a)))

    def _left_zone(self, a: Agent) -> None:
        zi = a.zone
        a.zone = -1
        a.node = a.entry
        self.ZONE[a.id] = NO_ZONE
        gi = self.world.gate_of_node.get(a.entry)
        if gi is not None:
            self.gates[gi].out_total += 1
            self.gates[gi].win_out += 1
        if a.kind == STAFF:
            self.zone_staff[zi] -= 1
            return
        self.zone_people[zi] -= 1
        self.zone_out[zi] += 1
        visit = a.visits[-1]
        visit[2] = self.t
        self.dwell_sum[zi] += self.t - visit[1]
        self.dwell_n[zi] += 1

    def _exit_site(self, a: Agent, gate: GateState) -> None:
        if not gate.open and a.kind != STAFF:
            a.steps = []
            self._note(a, f"{gate.info.name} este închisă")
            if a.manual is None:
                self._group_decide(a.group)
                return
            other = self._exit_goal(a.group)  # told to leave: try another open gate
            if other.kind == "exit" and other.gate != gate.info.index:
                a.manual = other
                self._pursue(a, other)
            else:
                self._hold(a, 60.0)
            return
        gate.out_total += 1
        gate.win_out += 1
        self.inside -= 1
        self.departed += 1
        self._note(a, f"A ieșit pe la {gate.info.name}")
        self._remove(a)

    def _remove(self, a: Agent) -> None:
        """Take an agent off the map for good."""
        a.epoch += 1
        self._leave_edge(a)
        if a.app:
            self._phone_depart(a)
        self.ONMAP[a.id] = False
        self.INS[a.id] = False
        self.MAN[a.id] = False
        self.ZONE[a.id] = NO_ZONE
        self._set_state(a, GONE)
        self.NEXT_T[a.id] = INF
        self.DEST[a.id] = DEST_NONE
        a.gone_t = self.t
        a.steps = []
        a.leg = None

    # ================================================================== planning

    def _interrupt(self, a: Agent) -> None:
        """Stop the current leg where the agent is now."""
        a.epoch += 1
        leg = a.leg
        if a.queue >= 0:  # only zone-gate queues reach here
            self.gates[a.queue].queue.remove(a)
            a.queue = -1
        if leg is None:
            return
        x, y = self.pos(a)
        if leg[0] == "edge":
            i = a.id
            span = self.T1[i] - self.T0[i]
            f = 1.0 if span <= 0 else min(1.0, max(0.0, (self.t - self.T0[i]) / span))
            a.s = leg[2] + (leg[3] - leg[2]) * f
            length = self.world.edge_len[leg[1]]
            if a.s <= 1e-6:
                self._leave_edge(a)
                a.node = self.world.edge_u[leg[1]]
            elif a.s >= length - 1e-6:
                self._leave_edge(a)
                a.node = self.world.edge_v[leg[1]]
        self._stand(a, x, y)
        a.leg = None

    def _pursue(self, a: Agent, goal: Goal) -> None:
        """Send an agent that is inside the site towards a goal, from wherever it is."""
        if a.state in (APPROACH, GONE) or a.kind == PUPPET:
            return
        if a.arrived_t is None and a.kind == VISITOR:
            return  # still outside, in the entrance queue: the goal applies once inside
        a.goal = goal
        self._interrupt(a)
        self.DEST[a.id] = (
            goal.zone if goal.kind == "zone" else DEST_EXIT if goal.kind == "exit" else DEST_POINT
        )
        steps = self._plan(a, goal)
        if steps is None:
            self._note(a, "Nu găsește drum; așteaptă")
            a.steps = []
            self._hold(a, self.rng.uniform(60, 120))
            return
        if steps and steps[0] == ("stay",):
            a.steps = []
            if a.zone >= 0:
                self._set_state(a, DWELL)
                self._settled_in_zone(a)
            else:
                self._arrived(a)
            return
        a.steps = steps
        if a.zone < 0:
            self._set_state(a, LEAVE if goal.kind == "exit" else WALK)
        self._next_step(a)

    def _plan(self, a: Agent, goal: Goal) -> list | None:
        w = self.world
        steps: list = []
        if a.zone >= 0:
            if goal.kind == "zone" and goal.zone == a.zone:
                return [("stay",)]
            steps.append(("out",))
            origin_node, origin_edge = a.entry, -1
        elif a.edge >= 0:
            origin_node, origin_edge = -1, a.edge
        else:
            origin_node, origin_edge = a.node, -1

        if goal.kind == "zone":
            targets = w.zone_entries[goal.zone]
        elif goal.kind == "exit":
            targets = [self.gates[goal.gate].info.node]
        else:
            targets = None

        dist = self._dist
        if targets is not None:
            if origin_edge >= 0:
                e, s = origin_edge, a.s
                u, v, length = w.edge_u[e], w.edge_v[e], w.edge_len[e]
                best = min(
                    ((s + dist[u, n], u, n) for n in targets),
                    default=(INF, -1, -1),
                )
                via_v = min(((length - s) + dist[v, n], v, n) for n in targets)
                if via_v[0] < best[0]:
                    best = via_v
                if best[0] == INF:
                    return None
                first, target = best[1], best[2]
                steps.append(("edge", e, s, 0.0 if first == u else length))
                steps.extend(self._node_steps(first, target))
            else:
                cost, target = min((dist[origin_node, n], n) for n in targets)
                if cost == INF:
                    return None
                steps.extend(self._node_steps(origin_node, target))
            if goal.kind == "exit":
                steps.append(("exit", goal.gate))
            else:
                gi = self.zone_gate[goal.zone]
                if gi >= 0 and a.kind != STAFF and steps and steps[-1][0] == "edge":
                    # Stop a few metres short of the gate and queue on the path.
                    _, e, s0, s1 = steps[-1]
                    back = min(MAX_QUEUE_SLOT_M, abs(s1 - s0) - 0.5) * self.rng.uniform(0.3, 1.0)
                    if back > 0.5:
                        steps[-1] = ("edge", e, s0, s1 + back if s1 == 0.0 else s1 - back)
                steps.append(("in", goal.zone))
            return steps

        # A point on an alley.
        e2, s2 = goal.edge, goal.s
        u2, v2, len2 = w.edge_u[e2], w.edge_v[e2], w.edge_len[e2]
        if origin_edge == e2:
            if abs(a.s - s2) < 0.5:
                return [("stay",)]
            return [("edge", e2, a.s, s2)]
        if self.edge_closed[e2]:
            return None
        starts = (
            [(a.s, w.edge_u[origin_edge]), (w.edge_len[origin_edge] - a.s, w.edge_v[origin_edge])]
            if origin_edge >= 0
            else [(0.0, origin_node)]
        )
        best = (INF, -1, -1)
        for cost0, n0 in starts:
            for cost1, n1 in ((s2, u2), (len2 - s2, v2)):
                total = cost0 + dist[n0, n1] + cost1
                if total < best[0]:
                    best = (total, n0, n1)
        if best[0] == INF:
            return None
        _, n0, n1 = best
        if origin_edge >= 0:
            end = 0.0 if n0 == w.edge_u[origin_edge] else w.edge_len[origin_edge]
            steps.append(("edge", origin_edge, a.s, end))
        steps.extend(self._node_steps(n0, n1))
        start = 0.0 if n1 == u2 else len2
        if abs(start - s2) > 1e-6:
            steps.append(("edge", e2, start, s2))
        return steps or [("stay",)]

    def _node_steps(self, origin: int, target: int) -> list:
        w = self.world
        steps = []
        node = origin
        while node != target:
            nxt = int(self._next[node, target])
            e = w.edge_between[(node, nxt)]
            length = w.edge_len[e]
            steps.append(
                ("edge", e, 0.0, length) if w.edge_u[e] == node else ("edge", e, length, 0.0)
            )
            node = nxt
        return steps

    # ================================================================== decisions

    def _on_decide(self, g: Group, seq: int) -> None:
        if seq == g.seq:
            self._group_decide(g)

    def _group_decide(self, g: Group) -> None:
        g.seq += 1
        seq = g.seq
        goal = self._choose(g)
        g.goal = goal
        for a in g.members:
            if a.manual is None and a.arrived_t is not None and a.state != GONE:
                if goal.text and (not a.history or a.history[-1][1] != goal.text):
                    self._note(a, goal.text)
                self._pursue(a, goal)
                if g.seq != seq:  # a member was turned away and the group decided again
                    return

    def _ref_node(self, g: Group) -> int:
        """A graph node near where the group is, for distance estimates."""
        w = self.world
        for a in g.members:
            if a.arrived_t is None or a.state == GONE:
                continue
            if a.zone >= 0:
                return a.entry
            if a.edge >= 0:
                return w.edge_u[a.edge]
            if a.node >= 0:
                return a.node
        return self.gates[g.gate].info.node

    def _zone_usable(self, g: Group, zi: int) -> bool:
        gi = self.zone_gate[zi]
        return (
            not self.zone_closed[zi]
            and (gi < 0 or self.gates[gi].open)
            and g.avoid.get(zi, 0.0) <= self.t
            and self.zone_people[zi] < self.zone_capacity[zi]
        )

    def _next_fav(self, g: Group):
        for index in g.favs:
            p = self.perfs[index]
            if p.end_t > self.t + 300:
                return p
        return None

    def _exit_goal(self, g: Group) -> Goal:
        ref = self._ref_node(g)
        sites = [self.gates[i] for i in self.world.site_gates]
        open_gates = [x for x in sites if x.open and self._dist[ref, x.info.node] < INF]
        if not open_gates:
            return self._stroll_goal(g, 120.0, "Așteaptă deschiderea unei porți")
        own = self.gates[g.gate]
        if own in open_gates and self.rng.random() < 0.75:
            gate = own
        else:
            gate = min(open_gates, key=lambda x: self._dist[ref, x.info.node])
        return Goal("exit", gate=gate.info.index, text=f"Pleacă spre {gate.info.name}")

    def _stroll_goal(self, g: Group, seconds: float, text: str = "") -> Goal:
        w = self.world
        ref = self._ref_node(g)
        options, weights = [], []
        for e in range(w.ne):
            if self.edge_closed[e] or w.edges[e].type != "promenade":
                continue
            d = min(self._dist[ref, w.edge_u[e]], self._dist[ref, w.edge_v[e]])
            if d == INF:
                continue
            options.append(e)
            weights.append(w.edge_len[e] / (1.0 + d / 120.0) ** 2)
        if not options:
            edge = w.adj[ref][0][0]
            return Goal(
                "point",
                edge=edge,
                s=w.edge_len[edge] / 2,
                until=self.t + seconds,
                text=text or "Zăbovește",
            )
        e = self.rng.choices(options, weights)[0]
        s = self.rng.uniform(0.1, 0.9) * w.edge_len[e]
        return Goal(
            "point", edge=e, s=s, until=self.t + seconds, text=text or "Se plimbă pe promenadă"
        )

    def _choose(self, g: Group) -> Goal:
        t = self.t
        rng = self.rng
        if t >= self.closing_t or (g.leave_t is not None and t >= g.leave_t):
            return self._exit_goal(g)
        if g.first_goal is not None:
            zi, g.first_goal = g.first_goal, None
            if self._zone_usable(g, zi) and (g.ticket or not self.world.zones[zi].requires_ticket):
                dwell = self._dwell_seconds(self.world.zones[zi].type)
                ref = self._ref_node(g)
                walk = min(self._dist[ref, n] for n in self.world.zone_entries[zi])
                walk = 600.0 if walk == INF else walk / max(0.3, self.s["walk_speed"])
                return Goal(
                    "zone",
                    zone=zi,
                    until=t + walk + dwell,
                    text=f"Merge la {self.world.zones[zi].name}",
                )
        if g.leave_t is None and g.stay_s is not None:
            g.leave_t = t + g.stay_s
        budget = INF
        if g.ticket and g.favs:
            p = self._next_fav(g)
            if p is not None:
                go_at = p.start_t - (self.s["lead_min"] * 60 * g.lead + 240)
                in_arena = any(a.zone == self.arena for a in g.members)
                if t >= go_at or (in_arena and p.start_t - t < 1500):
                    if self._zone_usable(g, self.arena):
                        until = p.end_t + rng.uniform(-240, 120)
                        return Goal(
                            "zone",
                            zone=self.arena,
                            until=until,
                            text=f"La {self.world.zones[self.arena].name} pentru "
                            f"{p.name}, până la {self.local(p.end_t)}",
                        )
                    budget = 600.0
                else:
                    budget = go_at - t
            else:
                if g.leave_t is None:
                    g.leave_t = (
                        self.closing_t - rng.uniform(0, 1800)
                        if g.profile == "night_owl"
                        else t + rng.uniform(0, 1200)
                    )
                if t >= g.leave_t:
                    return self._exit_goal(g)
        if g.leave_t is not None:
            budget = min(budget, g.leave_t - t)
        budget = min(budget, self.closing_t - t)
        return self._free_activity(g, max(budget, 20.0))

    def _dwell_seconds(self, zone_type: str) -> float:
        median = DWELL_MEDIAN_S[zone_type] * self.s["dwell_mult"]
        return max(180.0, self.rng.lognormvariate(math.log(median), 0.5))

    def _free_activity(self, g: Group, budget: float) -> Goal:
        t = self.t
        w = self.world
        s = self.s
        if budget < 300.0:
            return self._stroll_goal(g, budget)
        ref = self._ref_node(g)
        current = {a.zone for a in g.members if a.zone >= 0}
        options: list = [None]
        weights = [s["pull_stroll"] * 1.5]
        playing = next((p for p in self.perfs if p.start_t - 900 <= t < p.end_t - 300), None)
        for zi, zone in enumerate(w.zones):
            if not self._zone_usable(g, zi):
                continue
            if zone.requires_ticket and not g.ticket:
                continue
            if zi == self.arena:
                if playing is None:
                    continue
                pull = s["pull_arena_idle"] * (0.5 + playing.popularity)
            else:
                pull = s[f"pull_{zone.type}"]
            d = min(self._dist[ref, n] for n in w.zone_entries[zi])
            if d == INF:
                continue
            weight = pull * self.zone_pull[zi] / (1.0 + d / 300.0)
            if zi in current:
                weight *= 0.3
            if weight > 0:
                options.append((zi, d))
                weights.append(weight)
        if sum(weights) <= 0:
            return self._stroll_goal(g, min(budget, 300.0))
        pick = self.rng.choices(options, weights)[0]
        if pick is None:
            return self._stroll_goal(g, min(budget, self.rng.uniform(180, 600)))
        zi, d = pick
        zone = w.zones[zi]
        walk = d / max(0.3, s["walk_speed"])
        if zi == self.arena and playing is not None:
            until = min(t + budget, playing.end_t + self.rng.uniform(-300, 60))
            return Goal("zone", zone=zi, until=until, text=f"Ascultă {playing.name} în Arena")
        until = min(t + budget, t + walk + self._dwell_seconds(zone.type))
        return Goal("zone", zone=zi, until=until, text=f"Merge la {zone.name}")

    # ================================================================== staff, puppets

    def _add_staff(self, role: str, post, place: bool) -> Agent:
        a = self._new_agent(STAFF)
        a.role = role
        a.post = post
        a.home = post
        a.need = self._post_need(a, post)
        self.staff_list.append(a)
        a.speed = min(1.5, max(0.8, self.rng.gauss(1.1, 0.08)))
        a.label = f"{STAFF_ROLES[role]} {sum(1 for x in self.agents if x.role == role)}"
        a.arrived_t = self.t
        self.FLAGS[a.id] = F_STAFF
        if place and post is not None:
            if post[0] == "gate":
                e, s = self._gate_post(post[1])
                self._spawn_on_edge(a, e, s)
            elif post[0] == "zone":
                self._spawn_in_zone(a, post[1])
            else:
                self._spawn_on_edge(a, post[1], post[2])
            self._staff_arrived(a)
        return a

    def _gate_post(self, gi: int) -> tuple[int, float]:
        """Where the staff of a gate stand: on its path, a few metres inside."""
        info = self.gates[gi].info
        w = self.world
        e = info.edge
        back = self.rng.uniform(2.0, min(6.0, w.edge_len[e] - 1.0))
        return e, back if w.edge_u[e] == info.node else w.edge_len[e] - back

    def _spawn_at_node(self, a: Agent, node: int) -> None:
        x, y = self.world.node_point(node, a.ox, a.oy)
        a.node = node
        self._stand(a, x, y)
        self.ONMAP[a.id] = True
        self._set_state(a, LINGER)

    def _spawn_on_edge(self, a: Agent, e: int, s: float) -> None:
        x, y = self.world.edge_point(e, s, a.ox, a.oy)
        a.edge, a.s, a.node = e, s, -1
        self.EDGE[a.id] = e
        self.edge_n[e] += 1
        self._stand(a, x, y)
        self.ONMAP[a.id] = True
        self._set_state(a, LINGER)

    def _spawn_in_zone(self, a: Agent, zi: int) -> None:
        w = self.world
        entry = self.rng.choice(w.zone_entries[zi])
        seen = w.entry_spots[entry]
        x, y = w.spots[zi][seen[self.rng.randrange(len(seen))]]
        a.zone, a.entry, a.node = zi, entry, -1
        self.ZONE[a.id] = zi
        if a.kind == STAFF:
            self.zone_staff[zi] += 1
        else:
            self.zone_people[zi] += 1
            self.zone_in[zi] += 1
            a.visits.append([zi, self.t, None])
        self._stand(a, float(x), float(y))
        self.ONMAP[a.id] = True
        self._set_state(a, DWELL)

    def _leave_post(self, a: Agent) -> None:
        """Call before changing `a.post`: a gate loses the lane this person was giving it,
        an alley its steward, a challenge one pair of hands."""
        if a.at_post:
            self._staff_leaving(a)
            if a.lane:
                self.gates[a.post[1]].staff -= 1
                a.lane = False
            a.at_post = False
            self._staff_left(a)
        a.at_post = False

    def _staff_go(self, a: Agent) -> None:
        self._leave_post(a)
        post = a.post
        if post is None:
            self._staff_patrol(a)
            return
        if post[0] == "gate":
            e, s = self._gate_post(post[1])
            goal = Goal("point", edge=e, s=s, text=f"La post: {self.gates[post[1]].info.name}")
        elif post[0] == "zone":
            goal = Goal("zone", zone=post[1], text=f"La post: {self.world.zones[post[1]].name}")
        else:
            goal = Goal("point", edge=post[1], s=post[2], text="La post pe promenadă")
        task = self._staff_task(a)
        if task:
            goal.text = task
        self._note(a, goal.text)
        self._pursue(a, goal)

    def _staff_patrol(self, a: Agent) -> None:
        w = self.world
        ref = a.entry if a.zone >= 0 else (w.edge_u[a.edge] if a.edge >= 0 else a.node)
        nodes = [
            i
            for i, k in enumerate(w.node_kind)
            if k == "junction" and i != ref and self._dist[ref, i] < INF
        ]
        if not nodes:
            self._hold(a, 120.0)
            return
        target = self.rng.choice(nodes)
        e = w.adj[target][0][0]
        s = 0.0 if w.edge_u[e] == target else w.edge_len[e]
        self._pursue(a, Goal("point", edge=e, s=s, text="Patrulează"))

    def _staff_arrived(self, a: Agent) -> None:
        self.NEXT_T[a.id] = INF
        if a.post is None:
            self._set_state(a, LINGER)
            when = self.t + self.rng.uniform(40, 200)
            self.NEXT_T[a.id] = when
            self._push(when, EV_STAFF, a, a.epoch)
            return
        if a.zone < 0:
            self._set_state(a, LINGER)
        if not a.at_post:
            self._staff_arriving(a)
            a.at_post = True
            self._lane_on(a)
            self._staff_at_post(a)

    def _lane_on(self, a: Agent) -> None:
        """Someone standing at a gate post gives the gate a lane, unless they are there
        to answer an incident: one person covers one thing."""
        if a.at_post and a.post and a.post[0] == "gate" and a.challenge is None and not a.lane:
            gate = self.gates[a.post[1]]
            gate.staff += 1
            a.lane = True
            self._kick(gate)

    def _on_staff(self, a: Agent, epoch: int) -> None:
        if epoch == a.epoch and a.state != GONE:
            self._staff_go(a)

    # ================================================================== housekeeping

    def _on_refresh(self, _obj, _arg) -> None:
        self._refresh_routes()
        self._push(self.t + 30.0, EV_REFRESH, None, 0)

    def _on_end(self, _obj, _arg) -> None:
        """The evening is over: an outage still running ends, so nothing stays unsent."""
        for incident_id in [i for i, x in self.incidents.items() if x["kind"] == "network_outage"]:
            self._clear_incident(incident_id)
        self._challenges_end()
        self._orders_end()

    def _on_minute(self, _obj, _arg) -> None:
        self._record_minute()
        if self.t >= self.closing_t and self.t < self.closing_t + 60.0:
            self._close_site()
        self._push(self.t + 60.0, EV_MINUTE, None, 0)

    def _close_site(self) -> None:
        self.log("info", "clock", "Complexul se închide; toată lumea pleacă")
        for a in self.agents:
            if a.kind == VISITOR and a.manual is not None and a.state != GONE:
                self._release(a)
        for g in self.groups.values():
            if g.arrived and any(a.state not in (GONE, APPROACH) for a in g.members):
                self._push(self.t + self.rng.uniform(0, 900), EV_DECIDE, g, g.seq)

    def _on_sensor(self, _obj, epoch: int) -> None:
        if epoch != self._sensor_epoch:
            return
        self._close_sensor_window()
        self._push(self._sensor_start + self.sensor_window_s, EV_SENSOR, None, epoch)

    def _close_sensor_window(self) -> None:
        seconds = int(round(self.t - self._sensor_start))
        if seconds < 1:
            return
        for gate in self.gates:
            for direction, count in (("in", gate.win_in), ("out", gate.win_out)):
                self.ev_counts["sensor_readings"] += 1
                self.sensor_sent[gate.info.index][direction] += count
                if self.emit:
                    self.readings_outbox.append(
                        {
                            "id": self._uuid(),
                            "sensor_id": gate.info.sensor_id,
                            "measured_at": self.iso(),
                            "time_basis": "event",
                            "window_seconds": seconds,
                            "count": count,
                            "direction": direction,
                            "virtual": True,
                        }
                    )
            gate.win_in = gate.win_out = 0
        self._sensor_start = self.t

    def set_sensor_window(self, seconds: int) -> None:
        """Change how often sensor readings are sent. Takes effect at the next whole second."""
        seconds = int(max(1, min(300, seconds)))
        if seconds == self.sensor_window_s:
            return
        self.sensor_window_s = seconds
        self._sensor_epoch += 1
        self._push(float(math.ceil(self.t + 1e-9)), EV_SENSOR, None, self._sensor_epoch)

    def _sink(self) -> list[dict]:
        """Where a phone's event goes now: out, or into the offline queue."""
        return self.offline_queue if self.network_down else self.outbox

    def _uuid(self) -> str:
        return str(uuid.UUID(int=self.id_rng.getrandbits(128), version=4))

    # ================================================================== incidents

    def _start_incident(self, kind: str, label: str, until_t: float | None = None, **extra) -> dict:
        self._incident_seq += 1
        incident = {"id": self._incident_seq, "kind": kind, "label": label, **extra}
        if until_t is not None:
            incident["until_t"] = until_t
            self._push(until_t, EV_INCIDENT_END, incident["id"], 0)
        self.incidents[incident["id"]] = incident
        self.log("warn", "incident", label)
        return incident

    def _on_incident_end(self, incident_id: int, _arg) -> None:
        self._clear_incident(incident_id)

    def _clear_incident(self, incident_id: int) -> None:
        incident = self.incidents.pop(incident_id, None)
        if incident is None:
            return
        if incident["kind"] == "network_outage":
            self.network_down = any(i["kind"] == "network_outage" for i in self.incidents.values())
            if not self.network_down:
                held = len(self.offline_queue)
                self.outbox.extend(self.offline_queue)
                self.offline_queue = []
                self.log(
                    "info",
                    "incident",
                    f"Rețeaua a revenit; {held} evenimente pleacă din cozile offline",
                )
        elif incident["kind"] == "evacuate":
            zi = incident["zone"]
            self.zone_closed[zi] = False
            self.log("info", "incident", f"{self.world.zones[zi].name} s-a redeschis")
        else:
            self.log("info", "incident", f"Încheiat: {incident['label']}")

    def _on_script(self, item: dict, _arg) -> None:
        if self.mode != "auto":
            return
        try:
            self.incident({k: v for k, v in item.items() if k != "t"})
        except CommandError as error:
            self.log("error", "incident", f"Incident din scenariu respins: {error}")

    def incident(self, c: dict) -> dict:
        kind = c.get("kind")
        w = self.world
        if kind == "network_outage":
            seconds = _number(c, "duration_s", 1, 86400)
            self.network_down = True
            return self._start_incident(
                kind, f"Rețea căzută {int(seconds // 60)} min", self.t + seconds
            )
        if kind == "artist_delay":
            wanted = c.get("performance_id")
            p = next((x for x in self.perfs if x.performance_id == wanted), None)
            if p is None:
                raise CommandError("concert necunoscut")
            if p.end_t <= self.t:
                raise CommandError(f"{p.name} a terminat deja")
            delay = _number(c, "delay_s", 60, 7200)
            # The whole new programme first: a refused delay changes nothing. Later sets
            # move only as far as the one before pushes them (a gap absorbs the delay) and
            # none runs past closing.
            moved, end = [], None
            for q in self.perfs[p.index :]:
                length = q.end_t - q.start_t
                start = q.start_t + (delay if q is p else max(0.0, end - q.start_t))
                end = min(start + length, self.closing_t)
                if end - start < min(length, 600.0):
                    raise CommandError(f"întârzierea ar lăsa {q.name} fără timp până la închidere")
                moved.append((q, start, end))
            for q, start, end in moved:
                q.start_t, q.end_t = start, end
            self.log(
                "warn",
                "lineup",
                f"{p.name} întârzie {int(delay // 60)} min: începe la {self.local(p.start_t)}",
            )
            return {"kind": kind, "performance_id": p.performance_id, "start_t": p.start_t}
        if kind == "evacuate":
            zi = self._zone(c.get("zone_id"))
            self.zone_closed[zi] = True
            self._flush_zone_gate(zi)
            groups = {
                a.group.id: a.group
                for a in self.agents
                if a.zone == zi and a.kind == VISITOR and a.state != GONE
            }
            for a in self.agents:
                if a.zone == zi and a.kind == VISITOR and a.manual is not None:
                    self._release(a)
            for g in groups.values():
                self._group_decide(g)
            return self._start_incident(kind, f"Evacuare: {w.zones[zi].name}", None, zone=zi)
        if kind == "arrival_delay":
            delay = _number(c, "delay_s", 60, 7200)
            hit = 0
            for g in self.groups.values():
                if (
                    not g.arrived
                    and g.profile != "no_show"
                    and g.arrive_t - travel_seconds(g.origin_m) <= self.t < g.arrive_t
                ):
                    g.arrive_t += delay
                    hit += len(g.members)
            self.log(
                "warn",
                "incident",
                f"Trafic: {hit} oameni aflați pe drum întârzie {int(delay // 60)} min",
            )
            return {"kind": kind, "affected": hit}
        if kind == "challenge":  # a scenario line: kind = "challenge", challenge = "medical", …
            scripted = {k: v for k, v in c.items() if k not in ("kind", "challenge")}
            scripted["kind"] = c.get("challenge")
            if "point" in scripted:  # `at` is the hour in a scenario file
                scripted["at"] = scripted.pop("point")
            return self._cmd_challenge(scripted)
        if kind == "command":  # a scenario line: kind = "command", cmd = "zone", …
            scripted = {k: v for k, v in c.items() if k != "kind"}
            if scripted.get("cmd") not in SCRIPTED_COMMANDS:
                raise CommandError(
                    f"comanda {scripted.get('cmd')} nu se poate programa într-un scenariu"
                )
            if "point" in scripted:  # `at` is the hour in a scenario file
                scripted["at"] = scripted.pop("point")
            return self._apply_command(scripted)  # the scenario's own: not in command_log
        if kind == "clear":
            incident_id = c.get("id")
            if not isinstance(incident_id, int) or incident_id not in self.incidents:
                raise CommandError("incident necunoscut")
            self._clear_incident(incident_id)
            return {"cleared": incident_id}
        raise CommandError(f"fel de incident necunoscut: {kind}")

    def _flush_zone_gate(self, zi: int) -> None:
        gi = self.zone_gate[zi]
        if gi >= 0:
            self._turn_queue_away(self.gates[gi], "este închisă")

    def _turn_queue_away(self, gate: GateState, why: str) -> None:
        """Everyone queuing at a zone gate gives up and decides again."""
        waiting = list(gate.queue)
        gate.queue.clear()
        for a in waiting:
            a.queue = -1
        for a in waiting:
            if a.queue == -1 and a.state == QUEUE:
                self._bounce(a, gate.info.zone, why)

    # ================================================================== commands

    def command(self, c: dict) -> dict:
        """Apply one operator command (PROTOCOL.md). Raises CommandError if refused."""
        result = self._apply_command(c)
        self.command_log.append({"t": self.t, **c})
        return result

    def _apply_command(self, c: dict) -> dict:
        """What a command does, whoever gives it: the operator, or a scenario line."""
        name = c.get("cmd")
        handler = getattr(self, f"_cmd_{name}", None)
        if handler is None:
            raise CommandError(f"comandă necunoscută: {name}")
        return handler(c) or {}

    def _zone(self, zone_id) -> int:
        zi = self.world.zone_index.get(zone_id) if isinstance(zone_id, str) else None
        if zi is None:
            raise CommandError(f"zonă necunoscută: {zone_id}")
        return zi

    def _gate(self, gate_id) -> GateState:
        gi = self.world.gate_index.get(gate_id) if isinstance(gate_id, str) else None
        if gi is None:
            raise CommandError(f"poartă necunoscută: {gate_id}")
        return self.gates[gi]

    def _agent(self, agent_id) -> Agent:
        if (
            isinstance(agent_id, bool)
            or not isinstance(agent_id, int)
            or not 0 <= agent_id < len(self.agents)
        ):
            raise CommandError(f"om necunoscut: {agent_id}")
        return self.agents[agent_id]

    def _place(self, c: dict):
        """Resolve `gate` / `zone` / `at` into ("gate", i) | ("zone", i) | ("point", e, s)."""
        if c.get("gate") is not None:
            return ("gate", self._gate(c["gate"]).info.index)
        if c.get("zone") is not None:
            return ("zone", self._zone(c["zone"]))
        if c.get("at") is not None:
            x, y = _point(c["at"])
            zi = self.world.zone_at(x, y)
            if zi >= 0:
                return ("zone", zi)
            e, s, d = self.world.snap_to_path(x, y)
            if d > 60.0:
                raise CommandError("punctul este prea departe de alei")
            return ("point", e, s)
        return None

    def _cmd_set(self, c: dict) -> dict:
        key = c.get("key")
        spec = settings_mod.BY_KEY.get(key) if isinstance(key, str) else None
        if spec is None or not spec["live"]:
            raise CommandError(f"setarea {key} nu se poate schimba în timpul rulării")
        try:
            self.s[key] = settings_mod.coerce(key, c.get("value"))
        except ValueError as error:
            raise CommandError(str(error)) from error
        if key == "congestion":
            self._refresh_routes()
        if key.startswith("disp"):
            self._react()
        self.log("info", "settings", f"{spec['label']}: {self.s[key]}")
        return {"key": key, "value": self.s[key]}

    def _cmd_mode(self, c: dict) -> dict:
        mode = c.get("mode")
        if mode not in ("auto", "manual"):
            raise CommandError("mod necunoscut")
        if mode != self.mode:
            self.mode = mode
            if mode == "auto":
                held, self.held = self.held, []
                for g in held:
                    g.arrive_t = self.t + self.rng.uniform(0, 600)
                    self._push(g.arrive_t, EV_ARRIVE, g, 0)
                self.log(
                    "info", "manual", f"Mod automat: {len(held)} grupuri reținute își reiau sosirea"
                )
            else:
                self.log(
                    "warn", "manual", "Mod manual: sosirile și incidentele din scenariu sunt oprite"
                )
        return {"mode": self.mode}

    def _cmd_wave(self, c: dict) -> dict:
        count = int(_number(c, "count", 1, 5000))
        ticket_share = _number(c, "ticket_share", 0, 1, self.s["ticket_share"])
        app_share = _number(c, "app_share", 0, 1, self.s["app_share"])
        spread = _number(c, "spread_s", 0, 7200, 120)
        lead = _number(c, "lead_s", 0, 7200, 0)
        stay = c.get("stay_min")
        stay_s = None if stay is None else _number(c, "stay_min", 1, 1440) * 60
        dest = None if c.get("dest") is None else self._zone(c["dest"])
        place = self._place(c)
        if place is None:
            place = ("gate", self.world.site_gates[0])
        if place[0] == "gate" and self.gates[place[1]].info.zone >= 0:
            raise CommandError("valurile intră pe la porțile complexului, nu pe la Arena")
        if lead > 0 and place[0] != "gate":
            raise CommandError("lead_s se folosește doar cu o poartă")
        label = str(c.get("label") or f"Val manual {len(self.waves) + 1}")[:64]
        wave_id = self._wave(
            count, place, ticket_share, app_share, spread, stay_s, dest, label, lead
        )
        return {"wave_id": wave_id}

    def _wave(
        self,
        count: int,
        place,
        ticket_share: float,
        app_share: float,
        spread: float,
        stay_s: float | None,
        dest: int | None,
        label: str,
        lead: float = 0.0,
    ) -> int:
        """Add `count` people at a site gate (through its queue) or straight inside. With
        a `lead`, the people at a gate are still on the way: they arrive between `lead` and
        `lead + spread` seconds from now, and their phones report the approach."""
        wave_id = len(self.waves) + 1
        wave = {"id": wave_id, "label": label, "created_t": self.t, "count": count, "groups": []}
        self.waves[wave_id] = wave
        made = 0
        while made < count:
            size = min(self.rng.choices(GROUP_SIZES, GROUP_WEIGHTS)[0], count - made)
            ticket = self.rng.random() < ticket_share
            if place[0] == "gate":
                g = self._new_group(
                    size,
                    ticket,
                    arrive_t=self.t + lead + self.rng.uniform(0, spread),
                    gate=place[1],
                    app_share=app_share,
                    wave=wave_id,
                    stay_s=stay_s,
                    first_goal=dest,
                    announced=lead > 0,
                )
            else:
                g = self._new_group(
                    size,
                    ticket,
                    arrive_t=self.t,
                    app_share=app_share,
                    wave=wave_id,
                    stay_s=stay_s,
                    first_goal=dest,
                    through_gate=False,
                )
                self._spawn_group_inside(g, place)
            wave["groups"].append(g.id)
            made += size
        where = (
            self.gates[place[1]].info.name
            if place[0] == "gate"
            else self.world.zones[place[1]].name
            if place[0] == "zone"
            else "promenadă"
        )
        self.log("info", "wave", f"{label}: {count} oameni la {where}")
        return wave_id

    def _spawn_group_inside(self, g: Group, place) -> None:
        """Put a group straight inside the site, bypassing the gates (manual waves)."""
        w = self.world
        size = len(g.members)
        g.arrived = True
        g.arrive_t = self.t
        ref = w.zone_entries[place[1]][0] if place[0] == "zone" else w.edge_u[place[1]]
        sites = [i for i in w.site_gates]
        g.gate = min(sites, key=lambda i: self._dist[ref, self.gates[i].info.node])
        self.approaching -= size
        self.inside += size
        self.arrivals += size
        self.spawned_inside += size
        for a in g.members:
            a.arrived_t = self.t
            self.INS[a.id] = True
            if place[0] == "zone":
                self._spawn_in_zone(a, place[1])
            else:
                s = min(w.edge_len[place[1]], max(0.0, place[2] + self.rng.uniform(-8, 8)))
                self._spawn_on_edge(a, place[1], s)
                if s <= 1e-6 or s >= w.edge_len[place[1]] - 1e-6:
                    self._leave_edge(a)
                    a.node = w.edge_u[place[1]] if s <= 1e-6 else w.edge_v[place[1]]
            self._note(a, "A apărut în incintă (val manual)")
        self._group_decide(g)

    def _cmd_gate(self, c: dict) -> dict:
        gate = self._gate(c.get("id"))
        # Validate everything first: a refused command changes nothing.
        lanes = int(_number(c, "lanes", 1, 40)) if "lanes" in c else None
        if "open" in c and not isinstance(c["open"], bool):
            raise CommandError("open trebuie true sau false")
        if lanes is not None:
            gate.lanes = lanes
            self.log("info", "gate", f"{gate.info.name}: {gate.lanes} culoare")
        if "open" in c:
            self._gate_set_open(gate, c["open"])
        self._kick(gate)
        return {"id": gate.info.id, "open": gate.open, "lanes": gate.lanes}

    def _gate_set_open(self, gate: GateState, is_open: bool) -> None:
        if is_open == gate.open:
            return
        gate.open = is_open
        gate.epoch += 1
        gate.busy = False
        if not is_open:
            gate.closed_t = self.t
            gate.closed_rate = self._rate_per_min(gate)
            gate.closed_lanes = gate.lanes
        self.log(
            "warn" if not gate.open else "info",
            "gate",
            f"{gate.info.name} s-a {'deschis' if gate.open else 'închis'}",
        )
        if not gate.open and gate.info.zone < 0:
            self._divert_queue(gate)
        elif not gate.open:
            self._turn_queue_away(gate, "are poarta închisă")
        self._kick(gate)

    def _divert_queue(self, gate: GateState) -> None:
        """A site gate closed: whoever queues outside walks round to another open one. The
        minutes each of them loses on the way are added to the dispatcher's score."""
        others = [
            self.gates[i]
            for i in self.world.site_gates
            if self.gates[i].open and i != gate.info.index
        ]
        if not others:
            return
        waiting = list(gate.queue)
        gate.queue.clear()
        groups: dict[int, Group] = {}
        for a in waiting:
            a.queue = -1
            if a.app:  # the phone walks away from this gate: close what it had open
                self._phone_depart(a)
            self.ONMAP[a.id] = False
            self._set_state(a, APPROACH)
            groups[a.group.id] = a.group
        # A group that arrived since the forecast last pruned the list is still in it.
        pending = {p.id for p in self._pending_groups}
        for g in groups.values():
            members = [a for a in g.members if a.state == APPROACH and a.arrived_t is None]
            self.queued -= len(members)
            self.approaching += len(members)
            if len(members) == len(g.members):
                g.arrived = False
                g.gate = others[0].info.index
                g.arrive_t = self.t + self.rng.uniform(480, 840)
                self._push(g.arrive_t, EV_ARRIVE, g, 0)
                if g.id not in pending:
                    self._pending_groups.append(g)
                self.dispatch_score["gate_diverted_person_minutes"] += (
                    len(members) * (g.arrive_t - self.t) / 60.0
                )
            else:  # part of the group is already inside: the rest queue at the other gate
                self.approaching -= len(members)
                self.queued += len(members)
                for a in members:
                    self._join_site_queue(a, others[0])
                self._kick(others[0])

    def _cmd_zone(self, c: dict) -> dict:
        zi = self._zone(c.get("id"))
        name = self.world.zones[zi].name
        # Validate everything first: a refused command changes nothing.
        capacity = int(_number(c, "capacity", 0, 200000)) if "capacity" in c else None
        pull = _number(c, "pull", 0, 5) if "pull" in c else None
        if "closed" in c and not isinstance(c["closed"], bool):
            raise CommandError("closed trebuie true sau false")
        if capacity is not None:
            self.zone_capacity[zi] = capacity
            self.log("info", "zone", f"{name}: capacitate {capacity}")
        if pull is not None:
            self.zone_pull[zi] = pull
            self.log("info", "zone", f"{name}: atracție ×{pull:g}")
        if "closed" in c:
            self.zone_closed[zi] = c["closed"]
            self.log(
                "warn" if c["closed"] else "info",
                "zone",
                f"{name} s-a {'închis' if c['closed'] else 'redeschis'}",
            )
            if c["closed"]:
                self._flush_zone_gate(zi)
        return {
            "id": c["id"],
            "closed": self.zone_closed[zi],
            "capacity": self.zone_capacity[zi],
            "pull": self.zone_pull[zi],
        }

    def _cmd_path(self, c: dict) -> dict:
        e = self.world.edge_index.get(c.get("id")) if isinstance(c.get("id"), str) else None
        if e is None:
            raise CommandError(f"alee necunoscută: {c.get('id')}")
        if not isinstance(c.get("closed"), bool):
            raise CommandError("closed trebuie true sau false")
        self.edge_closed[e] = c["closed"]
        self._refresh_routes()
        self.log(
            "warn" if c["closed"] else "info",
            "path",
            f"Aleea {c['id']} s-a {'închis' if c['closed'] else 'redeschis'}",
        )
        return {"id": c["id"], "closed": c["closed"]}

    def _cmd_incident(self, c: dict) -> dict:
        return self.incident(c)

    def _targets(self, target) -> list[Agent]:
        if not isinstance(target, dict):
            raise CommandError("țintă lipsă")
        if "agents" in target:
            if not isinstance(target["agents"], list):
                raise CommandError("agents trebuie să fie o listă de id-uri")
            return [self._agent(i) for i in target["agents"]]
        if "group" in target:
            g = self.groups.get(target["group"]) if isinstance(target["group"], int) else None
            if g is None:
                raise CommandError("grup necunoscut")
            return list(g.members)
        if "wave" in target:
            wave = self.waves.get(target["wave"]) if isinstance(target["wave"], int) else None
            if wave is None:
                raise CommandError("val necunoscut")
            return [a for gid in wave["groups"] for a in self.groups[gid].members]
        if "zone" in target:
            zi = self._zone(target["zone"])
            return [a for a in self.agents if a.zone == zi and a.state != GONE]
        if "region" in target:
            return [self.agents[i] for i in self._region_ids(target["region"])]
        if target.get("all"):
            return [a for a in self.agents if self.ONMAP[a.id]]
        raise CommandError("țintă necunoscută")

    def _region_ids(self, region) -> np.ndarray:
        try:
            x, y, r = float(region["x"]), float(region["y"]), float(region["r"])
        except (KeyError, TypeError, ValueError) as error:
            raise CommandError("regiunea are nevoie de x, y și r") from error
        idx = np.flatnonzero(self.ONMAP[: len(self.agents)])
        px, py = self.positions(idx)
        return idx[(px - x) ** 2 + (py - y) ** 2 <= r * r]

    def _cmd_direct(self, c: dict) -> dict:
        action = c.get("action")
        agents = [
            a
            for a in self._targets(c.get("target"))
            if a.kind == VISITOR and a.state not in (APPROACH, GONE)
        ]
        if action == "release":
            for a in agents:
                self._release(a)
            self.log("info", "manual", f"{len(agents)} oameni decid din nou singuri")
            return {"affected": len(agents)}
        if action == "leave":
            text = "trimiși spre ieșire"

            def make(a):
                goal = self._exit_goal(a.group)
                if goal.kind != "exit":  # every gate is closed: wait at their own one
                    goal = Goal("exit", gate=a.group.gate, text="Așteaptă deschiderea unei porți")
                return goal

        elif action == "goto":
            place = self._place(c)
            if place is None or place[0] == "gate":
                raise CommandError("goto are nevoie de o zonă sau de un punct")
            if place[0] == "zone":
                name = self.world.zones[place[1]].name
                if self.world.zones[place[1]].requires_ticket:
                    without = sum(1 for a in agents if not a.ticket)
                    if without:
                        self.log(
                            "warn",
                            "manual",
                            f"{without} oameni fără bilet trimiși la {name} (caz de test)",
                        )
                text = f"trimiși la {name}"

                def make(a):
                    return Goal("zone", zone=place[1], text=f"Trimis la {name}")

            else:
                text = "trimiși într-un punct de pe promenadă"

                def make(a):
                    return Goal(
                        "point",
                        edge=place[1],
                        s=place[2],
                        text="Trimis într-un punct de pe promenadă",
                    )

        else:
            raise CommandError("acțiune necunoscută")
        for a in agents:
            goal = make(a)
            a.manual = goal
            self.MAN[a.id] = True
            self._note(a, f"Dirijat manual: {goal.text}")
            self._pursue(a, goal)
        self.log("info", "manual", f"{len(agents)} oameni {text}")
        return {"affected": len(agents)}

    def _release(self, a: Agent) -> None:
        if a.manual is None:
            return
        a.manual = None
        self.MAN[a.id] = False
        self._note(a, "Decide din nou singur")
        if a.arrived_t is None or a.state == GONE:
            return
        g = a.group
        others = any(
            m is not a and m.manual is None and m.arrived_t is not None and m.state != GONE
            for m in g.members
        )
        if others and g.goal is not None:
            self._pursue(a, g.goal)
        else:
            self._group_decide(g)

    def _cmd_puppet(self, c: dict) -> dict:
        action = c.get("action")
        if action == "add":
            x, y = _point(c.get("at"))
            a = self._new_agent(PUPPET)
            a.ticket = bool(c.get("ticket", True))
            a.app = True
            a.label = str(
                c.get("label") or f"Marioneta {sum(1 for p in self.agents if p.kind == PUPPET)}"
            )[:64]
            a.arrived_t = self.t
            self.FLAGS[a.id] = F_PUPPET | F_APP | (F_TICKET if a.ticket else 0)
            self._register_phone(a)
            self._place_puppet(a, x, y)
            self.ONMAP[a.id] = True
            self._set_state(a, LINGER)
            self._note(a, "Marionetă adăugată")
            self.log("info", "manual", f"{a.label} adăugată")
            return {"id": a.id}
        a = self._agent(c.get("id"))
        if action == "notify":  # the server asks the API; here only who may be asked for
            if a.kind != PUPPET or a.state == GONE or not a.external:
                raise CommandError("Doar telefoanele reale primesc notificări.")
            return {"id": a.id}
        if a.kind != PUPPET or a.state == GONE:
            raise CommandError("nu este o marionetă")
        if action == "move":
            x, y = _point(c.get("at"))
            self.autowalk_dragged(a)  # a hand on the marker ends its walk
            self._place_puppet(a, x, y)
            return {"id": a.id}
        if action == "auto":
            on = c.get("on")
            if not isinstance(on, bool):
                raise CommandError("on: trebuie true sau false")
            return {"id": a.id, "autowalk": self.autowalk(a.id, on)}
        if action == "remove":
            if a.external:
                raise CommandError("un telefon real dispare când puntea lui îl scoate din API")
            self._remove(a)
            self.log("info", "manual", f"{a.label} scoasă")
            return {"id": a.id}
        raise CommandError("acțiune necunoscută")

    def adopt_puppet(self, device_id: str, label: str, x: float, y: float) -> int:
        """A real phone the API lists as a puppet: on the map and movable like a puppet,
        but only a marker. It has no simulated phone (no device to register, no fixes, no
        events: the real phone reports for itself) and it is not a person. Like a scenario
        puppet, it draws nothing from the generator that drives the crowd."""
        state = self.rng.getstate()
        a = self._new_agent(PUPPET)
        a.external = True
        a.app = False
        a.device_id = device_id
        a.label = (label or "Telefon real")[:64]
        a.arrived_t = self.t
        self.FLAGS[a.id] = F_PUPPET
        self._place_puppet(a, x, y)
        self.ONMAP[a.id] = True
        self._set_state(a, LINGER)
        self._note(a, "Telefon real, listat de API")
        self.rng.setstate(state)
        self.log("info", "manual", f"{a.label}: telefon real, pe hartă")
        return a.id

    def drop_puppet(self, agent_id: int) -> None:
        """The API no longer lists the real phone."""
        a = self.agents[agent_id]
        if a.external and a.state != GONE:
            self.autowalk_forget(a)
            self._remove(a)
            self.log("info", "manual", f"{a.label}: telefonul real nu mai este în API")

    def _scenario_puppet(self, item: dict) -> None:
        """A puppet the scenario puts on the map from the start, in the middle of a zone
        or at a point. It draws nothing from the generator that drives the crowd, so the
        crowd's evening is the same with or without it."""
        at = item["at"]
        if isinstance(at, str):
            zi = self._zone(at)
            poly = self.world.zone_polys[zi]
            p = poly.centroid
            if self.world.zone_at(p.x, p.y) != zi:
                p = poly.representative_point()
            at = [round(p.x, 1), round(p.y, 1)]
        state = self.rng.getstate()
        self._cmd_puppet(
            {"action": "add", "at": at, "ticket": item["ticket"], "label": item["label"]}
        )
        self.rng.setstate(state)

    def _place_puppet(self, a: Agent, x: float, y: float) -> None:
        """A puppet goes wherever it is dropped; its true zone is plain geometry."""
        self._stand(a, x, y)
        zi = self.world.zone_at(x, y)
        self.ZONE[a.id] = zi if zi >= 0 else NO_ZONE

    def _cmd_staff(self, c: dict) -> dict:
        action = c.get("action")
        if action == "add":
            role = c.get("role")
            if not isinstance(role, str) or role not in STAFF_ROLES:
                raise CommandError("rol necunoscut")
            count = int(_number(c, "count", 1, 200, 1))
            post = self._place(c)
            ids = []
            for _ in range(count):
                a = self._add_staff(role, post, place=post is not None)
                if post is None:
                    junctions = [i for i, k in enumerate(self.world.node_kind) if k == "junction"]
                    self._spawn_at_node(a, self.rng.choice(junctions))
                    self._staff_patrol(a)
                ids.append(a.id)
            self.log("info", "staff", f"Personal adăugat: {count} × {STAFF_ROLES[role]}")
            return {"ids": ids}
        ids = c.get("ids")
        if not isinstance(ids, list) or not ids:
            raise CommandError("lipsesc id-urile")
        staff = [self._agent(i) for i in ids]
        if any(a.kind != STAFF or a.state == GONE for a in staff):
            raise CommandError("nu toți cei aleși sunt personal")
        if len({a.id for a in staff}) != len(staff):  # checked before anything is done
            raise CommandError("id repetat")
        if action == "dispatch":
            post = self._place(c)
            for a in staff:
                # Sent by hand: the dispatcher leaves them alone until released, and an
                # order that held them no longer does.
                self._order_drop(a)
                self._staff_assign(a, post, self._post_need(a, post), pinned=True)
            self.log("info", "staff", f"{len(staff)} oameni din personal trimiși la post nou")
            return {"affected": len(staff)}
        if action == "release":
            for a in staff:
                self._order_drop(a)
                a.pinned = False
            self.log("info", "staff", f"{len(staff)} oameni din personal pot fi mutați de dispecer")
            return {"affected": len(staff)}
        if action == "remove":
            for a in staff:
                self._staff_off(a)
            self.log("info", "staff", f"Personal scos: {len(staff)}")
            return {"affected": len(staff)}
        raise CommandError("acțiune necunoscută")

    _handlers = {
        EV_ARRIVE: _on_arrive,
        EV_APPROACH: _on_approach,
        EV_LEG: _on_leg,
        EV_DECIDE: _on_decide,
        EV_MILL: _on_mill,
        EV_ADMIT: _on_admit,
        EV_MINUTE: _on_minute,
        EV_SENSOR: _on_sensor,
        EV_INCIDENT_END: _on_incident_end,
        EV_SCRIPT: _on_script,
        EV_STAFF: _on_staff,
        EV_RETRY: _on_retry,
        EV_REFRESH: _on_refresh,
        EV_END: _on_end,
        EV_DISPATCH: DispatchMixin._on_dispatch,
        EV_CHALLENGE: DispatchMixin._on_challenge,
        EV_QUEUES: QueueMixin._on_queues,
        EV_AUTOWALK: AutoWalkMixin._on_autowalk,
    }


def _number(c: dict, key: str, lo: float, hi: float, default=None) -> float:
    value = c.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CommandError(f"{key}: trebuie un număr")
    if not lo <= value <= hi:
        raise CommandError(f"{key}: între {lo:g} și {hi:g}")
    return float(value)


def _point(value) -> tuple[float, float]:
    try:
        x, y = value
        x, y = float(x), float(y)
    except (TypeError, ValueError) as error:
        raise CommandError("at: trebuie [x, y]") from error
    if not (math.isfinite(x) and math.isfinite(y)):
        raise CommandError("at: coordonate nevalide")
    return x, y
