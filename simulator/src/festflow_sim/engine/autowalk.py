"""A real phone that walks the festival on its own.

A real iPhone the API lists is only a marker here (`adopt_puppet`): not a person, with no
simulated phone. With its autowalk on, the engine drags that marker the way a hand would
with the mouse: it picks the next place like a visitor does (favourite artists, the hour,
the pull of each zone), walks there on the alleys at a pedestrian's pace and stops well
inside the zone. The server passes each position on to the API, the Mac bridge moves the
iPhone, and every event still comes from the phone itself.

The crowd must not notice:

- the marker is counted nowhere: no zone or alley counter, no gate queue, no sensor;
- every random draw comes from a generator of its own, seeded from the device id. The
  visitors' own decision code (`_choose`, `_plan`) is reused with that generator swapped
  in for the length of the call, on a private group that no list of groups holds.

So the evening of the crowd is the same, event for event, with the phone walking or not.
"""

from __future__ import annotations

import math
import random
from contextlib import contextmanager

INF = float("inf")
WALK, DWELL, LINGER, LEAVE, GONE = 2, 3, 4, 5, 6
STAFF, PUPPET = 1, 2
F_TICKET, F_AUTO = 1, 64
NO_ZONE = 255

MIN_STOP_S = 120.0  # the phone confirms a visit after two minutes on the event clock
POINT_STOP_S = 20.0  # a pause on the promenade is not a visit: no minimum to respect
AVOID_S = 600.0
MAX_GATE_WAIT_S = 300.0
DEEP_SHARE = 3  # stop among the third of the standing places farthest from the zone edge

STOPPED_BY_OPERATOR = "oprit din camera de control"
STOPPED_BY_DRAG = "tras cu mouse-ul"
STOPPED_AT_EXIT = "seara s-a încheiat: a ajuns la ieșire"


class AutoWalk:
    """The walk of one real phone. `shadow` holds where it is on the walk graph (zone,
    alley, node), in the shape the visitors' planning code reads; the marker itself stays
    a plain puppet, so nothing else in the engine takes it for a walker."""

    __slots__ = (
        "agent",
        "shadow",
        "group",
        "rng",
        "on",
        "why",
        "epoch",
        "steps",
        "leg",
        "goal",
        "until",
        "arrived_t",
        "stops",
    )

    def __init__(self, agent, shadow, group, rng):
        self.agent = agent
        self.shadow = shadow
        self.group = group
        self.rng = rng
        self.on = False
        self.why: str | None = None  # why it stopped, when it did
        self.epoch = 0
        self.steps: list = []
        self.leg: tuple | None = None
        self.goal = None
        self.until: float | None = None  # when the current stop ends
        self.arrived_t: float | None = None
        self.stops = 0  # zone stops made so far


class AutoWalkMixin:
    def _init_autowalk(self) -> None:
        self.autowalks: dict[int, AutoWalk] = {}
        # Real seconds become simulated ones through the playback speed; the server
        # keeps it up to date. It only shapes the phone's stops, never the crowd.
        self.playback_speed = 72.0
        self._aw_deep: dict[int, list[int]] = {}

    def set_playback_speed(self, speed: float) -> None:
        self.playback_speed = max(0.0, float(speed))

    # ------------------------------------------------------------------ public

    def autowalk(self, agent_id: int, on: bool) -> dict:
        """Start or stop the walk of a real phone's marker."""
        from .core import CommandError

        a = self._agent(agent_id)
        if a.kind != PUPPET or not a.external or a.state == GONE:
            raise CommandError("doar un telefon real poate merge singur")
        aw = self._aw_state(a)
        if on and not aw.on:
            self._aw_start(aw)
        elif not on and aw.on:
            self._aw_stop(aw, STOPPED_BY_OPERATOR)
        return self.autowalk_info(a)

    def autowalk_favorites(self, agent_id: int, artist_ids) -> list[str]:
        """The artists chosen in the app. With at least one, the phone is treated as a
        ticket holder; with none it keeps to the free zones. Returns the ones on tonight's
        programme, in the order they play."""
        from .core import CommandError

        a = self._agent(agent_id)
        if a.kind != PUPPET or not a.external or a.state == GONE:
            raise CommandError("doar un telefon real are favoriți citiți din API")
        wanted = {str(x) for x in artist_ids or []}
        favs = sorted(
            (p.index for p in self.perfs if p.artist_id in wanted),
            key=lambda k: self.perfs[k].start_t,
        )
        aw = self._aw_state(a)
        g = aw.group
        if favs != g.favs:
            g.favs = favs
            g.ticket = bool(favs)
            g.leave_t = None
            a.ticket = g.ticket
            flags = int(self.FLAGS[a.id]) & ~F_TICKET & 0xFF
            self.FLAGS[a.id] = flags | (F_TICKET if g.ticket else 0)
            if aw.on and aw.leg is not None and aw.leg[0] == "stay":
                # Look again as soon as the stop under way counts as a visit, so a
                # favourite chosen just now is not missed for a long stay elsewhere.
                held = aw.arrived_t + self._aw_min_stop() if aw.arrived_t is not None else self.t
                self._aw_wait(aw, max(self.t, min(aw.until or INF, held)))
        return [self.perfs[k].artist_id for k in favs]

    def autowalk_info(self, a) -> dict | None:
        """What the inspector shows about a real phone's walk; None for anything else."""
        if a.kind != PUPPET or not a.external:
            return None
        aw = self.autowalks.get(a.id)
        if aw is None:
            return {"on": False, "stopped": None, "favorites": [], "ticket": False, "stops": 0}
        g = aw.group
        goal = aw.goal if aw.on else None
        return {
            "on": aw.on,
            "stopped": aw.why,
            "activity": goal.text if goal else None,
            "zone_id": self.world.zones[goal.zone].id if goal and goal.kind == "zone" else None,
            "until_t": round(aw.until, 1) if aw.on and aw.until is not None else None,
            "favorites": self._favorites(g),
            "ticket": bool(g.ticket),
            "stops": aw.stops,
        }

    def autowalk_dragged(self, a) -> None:
        """The operator moved the marker by hand: the walk stops until asked for again."""
        aw = self.autowalks.get(a.id)
        if aw is not None and aw.on:
            self._aw_stop(aw, STOPPED_BY_DRAG)

    def autowalk_forget(self, a) -> None:
        aw = self.autowalks.pop(a.id, None)
        if aw is not None:
            aw.on = False
            aw.epoch += 1
            self.FLAGS[a.id] = int(self.FLAGS[a.id]) & ~F_AUTO & 0xFF

    # ------------------------------------------------------------------ state

    def _aw_state(self, a) -> AutoWalk:
        aw = self.autowalks.get(a.id)
        if aw is None:
            from .core import Agent, Group

            # Planned like staff: straight to the entry of a zone, with no place kept in
            # a gate queue (the marker never stands in one).
            shadow = Agent(a.id, STAFF)
            shadow.arrived_t = self.t
            shadow.state = LINGER
            group = Group(-1)
            group.members = [shadow]
            group.profile = "night_owl"  # stays to the end: the recap wants a whole evening
            group.lead = 1.0
            group.arrived = True
            rng = random.Random(f"autowalk:{a.device_id}")
            aw = self.autowalks[a.id] = AutoWalk(a, shadow, group, rng)
        return aw

    @contextmanager
    def _aw_rng(self, aw: AutoWalk):
        """Run the visitors' code on the phone's own generator."""
        crowd = self.rng
        self.rng = aw.rng
        try:
            yield
        finally:
            self.rng = crowd

    def _aw_min_stop(self) -> float:
        return max(MIN_STOP_S, float(self.s["autowalk_stop_wall_s"]) * self.playback_speed)

    def _aw_start(self, aw: AutoWalk) -> None:
        a, sh, w = aw.agent, aw.shadow, self.world
        aw.on = True
        aw.why = None
        self.FLAGS[a.id] = int(self.FLAGS[a.id]) | F_AUTO
        aw.epoch += 1
        aw.steps = []
        aw.leg = None
        aw.until = None
        x, y = self.pos(a)
        self._stand(a, x, y)
        sh.zone = sh.edge = sh.node = sh.entry = -1
        sh.s = 0.0
        zi = w.zone_at(x, y)
        if zi >= 0:
            sh.zone = zi
            sh.entry = min(
                w.zone_entries[zi],
                key=lambda n: math.hypot(w.node_xy[n][0] - x, w.node_xy[n][1] - y),
            )
            aw.arrived_t = self.t
        else:
            e, s, _ = w.snap_to_path(x, y)
            if s <= 1e-6:
                sh.node = w.edge_u[e]
            elif s >= w.edge_len[e] - 1e-6:
                sh.node = w.edge_v[e]
            else:
                sh.edge, sh.s = e, s
        aw.group.gate = min(
            w.site_gates,
            key=lambda i: math.hypot(
                w.node_xy[self.gates[i].info.node][0] - x, w.node_xy[self.gates[i].info.node][1] - y
            ),
        )
        self._note(a, "Merge singur")
        self.log("info", "manual", f"{a.label}: merge singur prin festival")
        self._aw_decide(aw)

    def _aw_stop(self, aw: AutoWalk, why: str) -> None:
        a = aw.agent
        aw.on = False
        aw.why = why
        self.FLAGS[a.id] = int(self.FLAGS[a.id]) & ~F_AUTO & 0xFF
        aw.epoch += 1
        aw.steps = []
        aw.leg = None
        aw.until = None
        aw.goal = None
        x, y = self.pos(a)
        self._stand(a, x, y)
        self._aw_close_visit(a)
        self._aw_zone(a)
        self._set_state(a, LINGER)
        self.NEXT_T[a.id] = INF
        self._note(a, f"Nu mai merge singur: {why}")
        self.log("info", "manual", f"{a.label}: nu mai merge singur ({why})")

    def _aw_zone(self, a) -> None:
        """A marker's true zone is plain geometry, as for any puppet."""
        x, y = self.pos(a)
        zi = self.world.zone_at(x, y)
        self.ZONE[a.id] = zi if zi >= 0 else NO_ZONE

    def _aw_close_visit(self, a) -> None:
        if a.visits and a.visits[-1][2] is None:
            a.visits[-1][2] = self.t

    # ------------------------------------------------------------------ deciding

    def _aw_decide(self, aw: AutoWalk) -> None:
        g = aw.group
        with self._aw_rng(aw):
            goal = self._aw_fit(aw, self._choose(g))
        if goal.text and (aw.goal is None or aw.goal.text != goal.text):
            self._note(aw.agent, goal.text)
        aw.goal = g.goal = goal
        self._aw_go(aw)

    def _aw_fit(self, aw: AutoWalk, goal):
        """A stop in a zone must last long enough for the real phone to confirm the
        visit. When the next favourite starts sooner than that, stroll instead."""
        g = aw.group
        if goal.kind != "zone" or not (g.ticket and g.favs):
            return goal
        p = self._next_fav(g)
        if p is None:
            return goal
        go_at = p.start_t - (self.s["lead_min"] * 60 * g.lead + 240)
        if goal.zone == self.arena and (self.t >= go_at or goal.until >= p.start_t):
            return goal  # already the favourite's concert
        ref = self._ref_node(g)
        walk = min(self._dist[ref, n] for n in self.world.zone_entries[goal.zone])
        walk = 600.0 if walk == INF else walk / max(0.3, self.s["walk_speed"])
        if self.t + walk + self._aw_min_stop() <= go_at:
            return goal
        return self._stroll_goal(g, max(POINT_STOP_S, go_at - self.t))

    def _aw_go(self, aw: AutoWalk) -> None:
        """Route to the goal from wherever the marker is and take the first step."""
        a = aw.agent
        with self._aw_rng(aw):
            steps = self._plan(aw.shadow, aw.goal)
        if steps is None:
            self._note(a, "Nu găsește drum; așteaptă")
            self._set_state(a, LINGER)
            self._aw_wait(aw, self.t + aw.rng.uniform(60, 120), "retry")
            return
        if steps and steps[0] == ("stay",):
            aw.steps = []
            if aw.shadow.zone >= 0:
                self._aw_settled(aw, fresh=False)
            else:
                self._aw_arrived(aw)
            return
        aw.steps = steps
        self._aw_next(aw)

    def _aw_wait(self, aw: AutoWalk, when: float, what: str = "stay") -> None:
        aw.epoch += 1
        aw.leg = (what,)
        aw.until = when
        self.NEXT_T[aw.agent.id] = when
        self._push(when, self._ev_autowalk, aw, aw.epoch)

    # ------------------------------------------------------------------ walking

    def _aw_move(self, aw: AutoWalk, x: float, y: float, seconds: float) -> None:
        """Like `_move`, but the leg ends in this module: nothing counts the marker."""
        i = aw.agent.id
        px, py = self.pos(aw.agent)
        self.AX[i], self.AY[i], self.BX[i], self.BY[i] = px, py, x, y
        self.T0[i], self.T1[i] = self.t, self.t + seconds
        self.NEXT_T[i] = self.t + seconds
        aw.until = None
        self._push(self.t + seconds, self._ev_autowalk, aw, aw.epoch)

    def _aw_next(self, aw: AutoWalk) -> None:
        a, sh, w = aw.agent, aw.shadow, self.world
        if not aw.steps:
            self._aw_arrived(aw)
            return
        step = aw.steps[0]
        kind = step[0]
        if kind == "edge":
            e, s1 = step[1], step[3]
            if self.edge_closed[e] and sh.edge != e:
                self._note(a, "Aleea s-a închis; caută alt drum")
                self._set_state(a, LINGER)
                self._aw_wait(aw, self.t + 30.0, "retry")
                return
            aw.steps.pop(0)
            sh.edge, sh.node = e, -1
            aw.leg = step
            x, y = w.edge_point(e, s1, a.ox, a.oy)
            px, py = self.pos(a)
            leaving = aw.goal is not None and aw.goal.kind == "exit"
            self._set_state(a, LEAVE if leaving else WALK)
            pace = self._speed(a) * self._edge_factor(e)
            self._aw_move(aw, x, y, math.hypot(x - px, y - py) / pace)
        elif kind == "in":
            zi = step[1]
            gi = self.zone_gate[zi]
            why = None
            if self.zone_closed[zi]:
                why = "este închisă"
            elif gi >= 0 and not self.gates[gi].open:
                why = "are poarta închisă"
            elif self.zone_people[zi] >= self.zone_capacity[zi]:
                why = "este plină"
            if why:
                self._note(a, f"{w.zones[zi].name} {why}; își schimbă planul")
                aw.group.avoid[zi] = self.t + AVOID_S
                aw.steps = []
                self._aw_decide(aw)
                return
            aw.steps.pop(0)
            wait = 0.0
            if gi >= 0:  # as long as the people in front would take, without joining them
                gate = self.gates[gi]
                wait = min(MAX_GATE_WAIT_S, len(gate.queue) * 60.0 / self._rate_per_min(gate))
            if wait >= 1.0:
                self._set_state(a, LINGER)
                self._aw_wait(aw, self.t + wait, "gate")
                aw.leg = ("gate", zi)
            else:
                self._aw_enter(aw, zi)
        elif kind == "out":
            aw.steps.pop(0)
            aw.leg = step
            ex, ey = w.node_xy[sh.entry]
            px, py = self.pos(a)
            leaving = aw.goal is not None and aw.goal.kind == "exit"
            self._set_state(a, LEAVE if leaving else WALK)
            self._aw_move(aw, float(ex), float(ey), math.hypot(ex - px, ey - py) / self._speed(a))
        elif kind == "exit":
            self._aw_stop(aw, STOPPED_AT_EXIT)

    def _aw_enter(self, aw: AutoWalk, zi: int) -> None:
        """Over the zone edge and on to a standing place well inside it."""
        a, sh, w = aw.agent, aw.shadow, self.world
        sh.zone = zi
        sh.entry = sh.node
        self.ZONE[a.id] = zi
        a.visits.append([zi, self.t, None])
        self._note(a, f"A intrat în {w.zones[zi].name}")
        deep = self._aw_deep_spots(sh.entry, zi)
        if deep:
            sx, sy = w.spots[zi][aw.rng.choice(deep)]
        else:
            p = w.zone_polys[zi].representative_point()
            sx, sy = p.x, p.y
        px, py = self.pos(a)
        aw.leg = ("in",)
        self._set_state(a, DWELL)
        pace = 0.8 * self._speed(a)
        self._aw_move(aw, float(sx), float(sy), math.hypot(sx - px, sy - py) / pace)

    def _aw_deep_spots(self, entry: int, zi: int) -> list[int]:
        """The standing places an entry can see, the farthest from the zone edge first,
        cut to the deepest third: the phone must not stop on the margin of the zone."""
        cached = self._aw_deep.get(entry)
        if cached is None:
            w = self.world
            seen = [int(k) for k in w.entry_spots.get(entry, [])]
            seen.sort(
                key=lambda k: (
                    -w.boundary_distance(zi, float(w.spots[zi][k][0]), float(w.spots[zi][k][1]))
                )
            )
            cached = self._aw_deep[entry] = seen[: max(1, len(seen) // DEEP_SHARE)] if seen else []
        return cached

    def _aw_settled(self, aw: AutoWalk, fresh: bool = True) -> None:
        """Standing in the zone. The stop lasts as long as a visitor's would, and at
        least as long as the real phone needs to confirm the visit: two minutes on the
        event clock and a few real seconds, whatever the playback speed."""
        a = aw.agent
        self._set_state(a, DWELL)
        if fresh:
            aw.arrived_t = self.t
            aw.stops += 1
        held = (aw.arrived_t if aw.arrived_t is not None else self.t) + self._aw_min_stop()
        when = max(aw.goal.until, held, self.t + 60.0) + aw.rng.uniform(0, 15)
        self._aw_wait(aw, when)

    def _aw_arrived(self, aw: AutoWalk) -> None:
        """At a point on the promenade."""
        self._set_state(aw.agent, LINGER)
        when = max(aw.goal.until, self.t + POINT_STOP_S) + aw.rng.uniform(0, 15)
        self._aw_wait(aw, when)

    def _on_autowalk(self, aw: AutoWalk, epoch: int) -> None:
        a, sh, w = aw.agent, aw.shadow, self.world
        if epoch != aw.epoch or not aw.on or a.state == GONE:
            return
        leg, aw.leg = aw.leg, None
        kind = leg[0]
        if kind == "edge":
            e, s1 = leg[1], leg[3]
            sh.s = s1
            if s1 <= 1e-6:
                sh.edge, sh.node = -1, w.edge_u[e]
            elif s1 >= w.edge_len[e] - 1e-6:
                sh.edge, sh.node = -1, w.edge_v[e]
            self._aw_zone(a)
            self._aw_next(aw)
        elif kind == "gate":
            self._aw_enter(aw, leg[1])
        elif kind == "in":
            self._aw_settled(aw)
        elif kind == "out":
            sh.zone = -1
            sh.node = sh.entry
            self.ZONE[a.id] = NO_ZONE
            self._aw_close_visit(a)
            self._aw_next(aw)
        elif kind == "stay":
            self._aw_decide(aw)
        else:  # "retry": the same goal, with the routes as they are now
            self._aw_go(aw)
