"""Where staff are needed, the dispatcher that moves them there, and the challenges
the operator throws at it.

Three layers, all on a fixed grid of simulated time (every 30 s), so the result does
not depend on the playback speed:

- **Needs.** Every cycle the engine works out where staff are needed right now: lanes
  at a gate so the wait stays under the target, guards in a zone in proportion to the
  crowd, a steward on an alley that is jammed, medics or guards at an incident. Needs
  are computed whether the dispatcher is on or not, so the operator always sees what
  is missing.
- **Dispatcher.** When on, it covers the needs in order of severity with the best
  person available: the right role first, then the shortest walk. It never takes a
  post below what that post itself needs, keeps people at a post for a minimum time so
  nobody ping-pongs, leaves alone whoever the operator pinned by hand, and sends
  people back home (or back on patrol) when the need is gone.
- **Challenges.** Situations started by the operator or by the scenario: a medical
  emergency, a security incident, a surge at a gate, a crowd heading for a zone, staff
  going off shift, a gate that fails. Each has a clear outcome: resolved or failed.
"""

from __future__ import annotations

import math
from collections import deque

INF = float("inf")
STAFF, GONE = 1, 6
DISPATCH_INTERVAL_S = 30.0
RATE_WINDOW = 10  # cycles: arrival rates are averaged over five minutes
FORECAST_S = 300.0  # how far ahead the dispatcher looks at who is on the way
KEEP_ENDED_S = 600.0
MAX_GATE_STAFF = 12
ROLE_NAMES = {"poarta": "poartă", "securitate": "securitate", "medical": "medical"}
ACTIVE = ("open", "responding", "working")
STAFFED = ("medical", "security")  # challenges answered by people on the spot

CHALLENGE_SPECS = [
    {
        "kind": "medical",
        "label": "Urgență medicală",
        "description": "Cineva are nevoie de medici. Dacă nu ajunge niciunul la timp, "
        "provocarea este pierdută.",
        "fields": [
            {"key": "place", "label": "Unde", "type": "place", "required": True},
            {
                "key": "severity",
                "label": "Gravitate (câți medici)",
                "type": "number",
                "min": 1,
                "max": 3,
                "step": 1,
                "default": 1,
            },
        ],
    },
    {
        "kind": "security",
        "label": "Incident de securitate",
        "description": "Un conflict care cere oameni de securitate la fața locului.",
        "fields": [
            {"key": "place", "label": "Unde", "type": "place", "required": True},
            {
                "key": "guards",
                "label": "Oameni de securitate necesari",
                "type": "number",
                "min": 1,
                "max": 6,
                "step": 1,
                "default": 2,
            },
        ],
    },
    {
        "kind": "gate_surge",
        "label": "Val la o poartă",
        "description": "Mulți oameni sosesc deodată la o intrare. Reușită: toți intră "
        "fără ca așteptarea să treacă de limită.",
        "fields": [
            {
                "key": "gate",
                "label": "Poarta (intrare în complex)",
                "type": "gate",
                "required": True,
                "site_only": True,
            },
            {
                "key": "count",
                "label": "Oameni",
                "type": "number",
                "min": 50,
                "max": 5000,
                "step": 50,
                "default": 600,
            },
            {
                "key": "spread_s",
                "label": "Pe cât timp sosesc",
                "type": "number",
                "min": 0,
                "max": 3600,
                "step": 30,
                "default": 300,
                "unit": "s",
            },
            {
                "key": "lead_s",
                "label": "Anunțat cu",
                "type": "number",
                "min": 0,
                "max": 3600,
                "step": 60,
                "default": 0,
                "unit": "s",
            },
        ],
    },
    {
        "kind": "crowd",
        "label": "Mulțime spre o zonă",
        "description": "Un grup mare pornește spre o zonă, care are nevoie de mai multă "
        "securitate.",
        "fields": [
            {"key": "zone", "label": "Zona", "type": "zone", "required": True},
            {
                "key": "count",
                "label": "Oameni",
                "type": "number",
                "min": 50,
                "max": 5000,
                "step": 50,
                "default": 800,
            },
        ],
    },
    {
        "kind": "staff_shortage",
        "label": "Personal redus",
        "description": "O parte din personal iese din tură. Reușită: nevoile rămân "
        "acoperite cu cei rămași.",
        "fields": [
            {
                "key": "share",
                "label": "Cât pleacă",
                "type": "number",
                "min": 0.05,
                "max": 1,
                "step": 0.05,
                "default": 0.3,
            },
            {
                "key": "role",
                "label": "Rol",
                "type": "select",
                "default": "any",
                "options": [
                    {"value": "any", "label": "Orice rol"},
                    {"value": "poarta", "label": "Poartă"},
                    {"value": "securitate", "label": "Securitate"},
                    {"value": "medical", "label": "Medical"},
                ],
            },
        ],
    },
    {
        "kind": "gate_failure",
        "label": "Poartă blocată",
        "description": "O poartă se închide un timp. Reușită: celelalte intrări fac față.",
        "fields": [
            {
                "key": "gate",
                "label": "Poarta (intrare în complex)",
                "type": "gate",
                "required": True,
                "site_only": True,
            },
            {
                "key": "duration_s",
                "label": "Durata",
                "type": "number",
                "min": 60,
                "max": 7200,
                "step": 60,
                "default": 900,
                "unit": "s",
            },
        ],
    },
]


def _num(value: float, digits: int = 1) -> str:
    """A number written into a Romanian text (a log line, a need's detail, a challenge's
    text): decimal comma, as in „1,3 min”. Numbers in JSON fields stay numbers."""
    return f"{value:.{digits}f}".replace(".", ",")


class Need:
    __slots__ = (
        "id",
        "kind",
        "ref",
        "label",
        "post",
        "roles",
        "required",
        "hold",
        "severity",
        "since_t",
        "detail",
        "present",
        "en_route",
        "challenge",
        "locked",
        "aim",
    )

    def __init__(
        self,
        need_id,
        kind,
        ref,
        label,
        post,
        roles,
        required,
        hold,
        severity,
        detail,
        challenge=None,
    ):
        self.id = need_id
        self.kind = kind
        self.ref = ref
        self.label = label
        self.post = post
        self.roles = roles
        self.required = required
        self.hold = hold  # how many to keep before anyone is released (hysteresis)
        self.severity = severity
        self.detail = detail
        self.challenge = challenge
        self.since_t = 0.0
        self.present = 0
        self.en_route = 0
        self.locked = False  # a gate over its target wait: nobody may be taken from it
        # How many the dispatcher works towards. The same as `required` everywhere but at a
        # closed gate, where the score keeps the full need and the dispatcher sends or
        # keeps only the minimum: nobody is served there until it reopens.
        self.aim = required


class Challenge:
    __slots__ = (
        "id",
        "kind",
        "label",
        "state",
        "post",
        "x",
        "y",
        "zone",
        "gate",
        "started_t",
        "deadline_t",
        "required",
        "present",
        "roles",
        "work_s",
        "work_done",
        "sync_t",
        "epoch",
        "responders",
        "response_s",
        "resolved_t",
        "progress",
        "text",
        "extra",
        "dl_epoch",
    )

    def __init__(self, cid: int, kind: str, label: str, t: float):
        self.id = cid
        self.kind = kind
        self.label = label
        self.state = "open"
        self.post = None
        self.x = self.y = 0.0
        self.zone = -1
        self.gate = -1
        self.started_t = t
        self.deadline_t = t
        self.required = 0
        self.present = 0
        self.roles: tuple = ()
        self.work_s = 0.0
        self.work_done = 0.0
        self.sync_t = t
        self.epoch = 0
        self.responders: set[int] = set()
        self.response_s = None
        self.resolved_t = None
        self.progress = 0.0
        self.text = ""
        self.extra: dict = {}
        self.dl_epoch = 0  # bumped whenever the deadline that counts changes


def _events():
    from . import core

    return core.EV_DISPATCH, core.EV_CHALLENGE


class DispatchMixin:
    def _init_dispatch(self) -> None:
        self.staff_list: list = []
        self.edge_stewards = [0] * self.world.ne
        self.needs: dict[str, Need] = {}
        self._need_since: dict[str, float] = {}
        self.challenges: dict[int, Challenge] = {}
        self._challenge_seq = 0
        self.decisions: list[dict] = []
        self._gate_joined = [deque([0], maxlen=RATE_WINDOW + 1) for _ in self.gates]
        self._pending_groups: list = []  # groups that have not reached their gate yet
        self._zone_centroids = [
            [round(c, 1) for c in poly.centroid.coords[0]] for poly in self.world.zone_polys
        ]
        self.dispatch_score = {
            "coverage": 1.0,
            "needs_open": 0,
            "shortfall": 0,
            "challenges_resolved": 0,
            "challenges_failed": 0,
            "challenges_cleared": 0,
            "response_sum": 0.0,
            "response_n": 0,
            "max_gate_wait_s": 0.0,
            "uncovered_staff_minutes": 0.0,
            "gate_diverted_person_minutes": 0.0,  # lost walking round a closed gate
            "moves": 0,
        }
        self._push(DISPATCH_INTERVAL_S, _events()[0], None, 0)

    # ================================================================== staff plumbing

    def _post_need(self, a, post):
        """The standing need a post belongs to, if any."""
        if post is None:
            return None
        if post[0] == "gate":
            return f"gate:{self.gates[post[1]].info.id}"
        if post[0] == "zone" and a.role != "medical":
            return f"zone:{self.world.zones[post[1]].id}"
        if post[0] == "point":
            # A point on an alley that needs stewards: whoever stands there is one.
            need_id = f"path:{self.world.edges[post[1]].id}"
            need = self.needs.get(need_id)
            if need is not None and a.role in need.roles:
                return need_id
        return None

    def _post_name(self, post) -> str:
        if post is None:
            return "patrulare"
        if post[0] == "gate":
            return self.gates[post[1]].info.name
        if post[0] == "zone":
            return self.world.zones[post[1]].name
        return "promenadă"

    def _staff_task(self, a) -> str:
        if a.challenge is not None and a.challenge in self.challenges:
            return f"Răspunde la: {self.challenges[a.challenge].label}"
        if a.need and a.need.startswith("path:"):
            return f"Dirijează lumea pe aleea {a.need[5:]}"
        return ""

    def _staff_state(self, a) -> str:
        if a.challenge is not None:
            return "working" if a.at_post else "responding"
        if a.post is None:
            return "patrol"
        return "post" if a.at_post else "moving"

    def _staff_assign(
        self, a, post, need_id, *, pinned=None, challenge=None, auto=False, text: str = ""
    ) -> None:
        """Give a staff member a new post. Every change of post goes through here."""
        self._leave_post(a)
        self._staff_unlink(a)
        a.post = post
        a.need = need_id
        if pinned is not None:
            a.pinned = pinned
        if challenge is not None:
            a.challenge = challenge.id
            challenge.responders.add(a.id)
        a.moved_t = self.t if auto else -INF
        a.shift.append((self.t, text or f"Trimis la {self._post_name(post)}"))
        if len(a.shift) > 60:
            del a.shift[:20]
        self._staff_go(a)

    def _staff_unlink(self, a) -> None:
        """Take a staff member off the challenge they were answering."""
        ch = self.challenges.get(a.challenge) if a.challenge is not None else None
        a.challenge = None
        if ch is not None and a.id in ch.responders:
            ch.responders.discard(a.id)
            self._ch_reschedule(ch)
            self._ch_refresh(ch)

    def _staff_off(self, a) -> None:
        """Off shift: the person leaves the map for good."""
        self._order_drop(a)
        self._leave_post(a)
        self._staff_unlink(a)
        if a.zone >= 0:
            self.zone_staff[a.zone] -= 1
            a.zone = -1
            self.ZONE[a.id] = 255
        a.need = None
        self._remove(a)
        self.staff_list.remove(a)

    def _staff_arriving(self, a) -> None:
        """Just before `at_post` turns true."""
        if a.challenge is None:
            ch = self._challenge_at(a)
            # Sent there by hand: it counts as an answer, up to the number asked for. Anyone
            # beyond that stays at the post as ordinary staff.
            if ch is not None and len(ch.responders) < ch.required:
                a.challenge = ch.id
                a.need = f"challenge:{ch.id}"
                ch.responders.add(a.id)
            elif a.need is None:
                # Sent by hand to an alley that has come to need stewards on the way.
                a.need = self._post_need(a, a.post)
        ch = self.challenges.get(a.challenge) if a.challenge is not None else None
        if ch is not None:
            self._ch_sync(ch)

    def _staff_at_post(self, a) -> None:
        """Just after `at_post` turned true."""
        if a.need and a.need.startswith("path:") and a.post and a.post[0] == "point":
            self.edge_stewards[a.post[1]] += 1
        if a.moved_t > -INF:
            a.moved_t = self.t  # the minimum stay counts from the arrival
        ch = self.challenges.get(a.challenge) if a.challenge is not None else None
        if ch is not None and ch.state in ACTIVE:
            if ch.response_s is None:
                ch.response_s = self.t - ch.started_t
                self.log(
                    "info",
                    "challenge",
                    f"{ch.label}: {a.label} a ajuns după {int(ch.response_s)} s",
                )
            ch.state = "working"
            if ch.extra.pop("abandoned", False):
                ch.dl_epoch += 1  # someone is back: the abandonment clock stops
                ch.deadline_t = ch.extra["first_deadline_t"]
            self._ch_reschedule(ch)

    def _back_to_post(self, a) -> None:
        """Someone who stays where they are after an incident there covers what the post
        itself needs again: a lane at a gate, a steward on an alley that needs one."""
        was = bool(a.at_post and a.need and a.need.startswith("path:"))
        a.need = self._post_need(a, a.post)
        now = bool(a.at_post and a.need and a.need.startswith("path:"))
        if was != now and a.post is not None and a.post[0] == "point":
            self.edge_stewards[a.post[1]] += 1 if now else -1
        self._lane_on(a)

    def _staff_leaving(self, a) -> None:
        """Just before `at_post` turns false."""
        if a.need and a.need.startswith("path:") and a.post and a.post[0] == "point":
            self.edge_stewards[a.post[1]] -= 1
        ch = self.challenges.get(a.challenge) if a.challenge is not None else None
        if ch is not None:
            self._ch_sync(ch)

    def _staff_left(self, a) -> None:
        """Just after `at_post` turned false."""
        ch = self.challenges.get(a.challenge) if a.challenge is not None else None
        if ch is not None and ch.state in ACTIVE:
            self._ch_reschedule(ch)
            self._ch_refresh(ch)

    def _staff_ref(self, a) -> int:
        w = self.world
        if a.zone >= 0:
            return a.entry
        if a.edge >= 0:
            return w.edge_u[a.edge] if a.s < w.edge_len[a.edge] / 2 else w.edge_v[a.edge]
        return a.node

    def _post_nodes(self, post) -> list[int]:
        w = self.world
        if post[0] == "gate":
            return [self.gates[post[1]].info.node]
        if post[0] == "zone":
            return w.zone_entries[post[1]]
        return [w.edge_u[post[1]], w.edge_v[post[1]]]

    def _post_edge(self, post) -> int:
        """The alley a post stands on, -1 for a post inside a zone."""
        if post[0] == "gate":
            return self.gates[post[1]].info.edge
        return post[1] if post[0] == "point" else -1

    def _walk_seconds(self, a, post) -> float:
        """Walking time to a post, infinite if there is no way. A post on a closed alley
        can only be reached by someone already on that alley, exactly as in `_plan`."""
        edge = self._post_edge(post)
        if edge >= 0 and self.edge_closed[edge] and a.edge != edge:
            return INF
        ref = self._staff_ref(a)
        metres = min(float(self._dist[ref, n]) for n in self._post_nodes(post))
        return metres / max(0.3, self._speed(a))

    def _staff_eta(self, a):
        if a.at_post or a.post is None or a.state == GONE:
            return None
        i = a.id
        seconds = max(0.0, float(self.T1[i]) - self.t)
        speed = max(0.3, self._speed(a))
        for step in a.steps:
            if step[0] == "edge":
                seconds += abs(step[3] - step[2]) / speed
        return int(round(seconds))

    # ================================================================== needs

    def _arrival_forecast(self) -> list[float]:
        """People per minute expected at each site gate over the next five minutes. In the
        real system this is the ETA forecast; here the engine knows who is on the way, and
        leaves out whoever will not come: a no-show, or someone arriving after closing."""
        until = self.t + FORECAST_S
        manual = self.mode == "manual"
        counts = [0] * len(self.gates)
        pending = []
        for g in self._pending_groups:
            if g.arrived:
                continue
            pending.append(g)
            if (
                g.arrive_t > until
                or g.profile == "no_show"
                or (g.scripted and (manual or g.arrive_t >= self.closing_t))
            ):
                continue
            counts[g.gate] += len(g.members)
        self._pending_groups = pending
        return [count / (FORECAST_S / 60.0) for count in counts]

    def _compute_needs(self) -> dict[str, Need]:
        s = self.s
        w = self.world
        needs: dict[str, Need] = {}
        target = float(s["disp_gate_wait_s"])
        floor = int(s["disp_gate_min"])
        forecast = self._arrival_forecast()
        for gi, gate in enumerate(self.gates):
            history = self._gate_joined[gi]
            minutes = (len(history) - 1) * DISPATCH_INTERVAL_S / 60.0
            seen = (gate.joined - history[0]) / minutes if minutes > 0 else 0.0
            arrivals = max(seen, forecast[gi])
            rate = self._rate_per_min(gate)
            queue = len(gate.queue)
            wait = queue / rate * 60.0
            if not gate.open and not queue:
                continue  # closed, and nobody waits at it: nothing to cover

            # A closed gate is judged with the lanes it had when it closed: lanes added
            # while it is closed serve nobody.
            base = gate.lanes if gate.open else gate.closed_lanes

            def staff_for(limit: float, expected: float, queue=queue, base=base) -> int:
                # Enough lanes to keep up with the arrivals and to serve whoever is
                # queuing now within the target wait: queue / rate <= limit.
                needed = max(expected * 1.1, queue * 60.0 / limit)
                lanes = math.ceil(needed / s["gate_rate"] - 1e-9)
                return min(MAX_GATE_STAFF, max(floor, lanes - base))

            required = staff_for(target, arrivals)
            # Keep people a little longer than strictly needed, so a dip does not send
            # them away just before the next group arrives.
            hold = max(required, staff_for(target / 2.0, arrivals * 1.25))
            if gate.open:
                # How bad it is, or is about to be: the wait now, or the wait in five
                # minutes if the people expected keep coming and nobody is added.
                coming = max(0.0, queue + (arrivals - rate) * FORECAST_S / 60.0) / rate * 60.0
                severity = 0.2 + 0.7 * min(1.0, max(wait, coming) / (3.0 * target))
                label = (
                    f"Coadă la {gate.info.name}"
                    if wait > target / 2
                    else f"Val așteptat la {gate.info.name}"
                    if required > floor
                    else f"Prezență la {gate.info.name}"
                )
                detail = (
                    f"coadă {queue}, așteptare {_num(wait / 60)} min, "
                    f"sosiri {_num(seen, 0)}/min, așteptate {_num(forecast[gi], 0)}/min"
                )
            else:
                # Closed with people queuing: closing it does not make them, or the staff
                # they need, disappear. It keeps the need it would have if it reopened now
                # (at least `disp_gate_min`), as urgent as a queue over the target at least.
                held = self._gate_wait_s(gate)
                severity = 0.2 + 0.7 * min(1.0, max(held, target) / (3.0 * target))
                label = f"Poartă închisă cu coadă la {gate.info.name}"
                detail = f"coadă {queue}, poarta închisă, așteptare {_num(held / 60)} min"
            need = Need(
                f"gate:{gate.info.id}",
                "gate",
                gate.info.id,
                label,
                ("gate", gi),
                ("poarta", "securitate"),
                required,
                hold if gate.open else floor,
                severity,
                detail,
            )
            # Over its target wait nobody may be taken from an open gate. A closed one serves
            # nobody: the dispatcher keeps the minimum there and whoever is beyond it is spare.
            need.locked = gate.open and wait > target
            if not gate.open:
                need.aim = floor
            needs[need.id] = need

        per_guard = float(s["disp_people_per_guard"])
        evacuating = {i["zone"] for i in self.incidents.values() if i["kind"] == "evacuate"}
        for zi, zone in enumerate(w.zones):
            people = self.zone_people[zi]
            required = math.ceil(people / per_guard) if people >= per_guard / 2 else 0
            kept = people * 1.25
            hold = math.ceil(kept / per_guard) if kept >= per_guard / 2 else 0
            severity = 0.3 + 0.2 * min(1.0, people / max(1, self.zone_capacity[zi]))
            detail = f"{people} oameni, un om la {_num(per_guard, 0)}"
            label = f"Acoperire în {zone.name}"
            if zi in evacuating and people > 0:
                required += 2
                hold += 2
                severity = 0.85
                label = f"Evacuare: {zone.name}"
                detail = f"{people} oameni de scos"
            if required or hold:
                needs[f"zone:{zone.id}"] = Need(
                    f"zone:{zone.id}",
                    "zone",
                    zone.id,
                    label,
                    ("zone", zi),
                    ("securitate", "poarta"),
                    required,
                    hold,
                    severity,
                    detail,
                )

        threshold = float(s["disp_path_density"])
        for e in range(w.ne):
            if not self.edge_n[e] or self.edge_closed[e]:
                continue
            density = self.edge_n[e] / (w.edge_len[e] * w.edge_width[e])
            required = 2 if density >= 2 * threshold else 1 if density >= threshold else 0
            hold = max(required, 1 if density >= 0.6 * threshold else 0)
            if required or hold:
                edge_id = w.edges[e].id
                needs[f"path:{edge_id}"] = Need(
                    f"path:{edge_id}",
                    "path",
                    edge_id,
                    f"Aglomerație pe aleea {edge_id}",
                    ("point", e, w.edge_len[e] / 2),
                    ("securitate", "poarta"),
                    required,
                    hold,
                    0.5 + 0.2 * min(1.0, density / (2 * threshold)),
                    f"{_num(density)} oameni pe metru pătrat",
                )

        for cid in sorted(self.challenges):
            ch = self.challenges[cid]
            if ch.kind in STAFFED and ch.state in ACTIVE:
                needs[f"challenge:{cid}"] = Need(
                    f"challenge:{cid}",
                    ch.kind,
                    f"challenge:{cid}",
                    ch.label,
                    ch.post,
                    ch.roles,
                    ch.required,
                    ch.required,
                    1.0 if ch.kind == "medical" else 0.9,
                    ch.text,
                    challenge=ch,
                )

        self._link_hand_stewards(needs)
        for a in self.staff_list:
            need = needs.get(a.need) if a.need else None
            if need is not None:
                if a.at_post:
                    need.present += 1
                else:
                    need.en_route += 1
        for need_id, need in needs.items():
            if need.required > need.present:
                need.since_t = self._need_since.setdefault(need_id, self.t)
                if need.kind in ("gate", "zone", "path"):
                    need.severity = min(
                        1.0,
                        need.severity
                        + 0.1 * min(1.0, (need.required - need.present) / need.required),
                    )
            else:
                self._need_since.pop(need_id, None)
                need.since_t = self.t
        for need_id in [k for k in self._need_since if k not in needs]:
            del self._need_since[need_id]
        self.needs = needs
        return needs

    def _link_hand_stewards(self, needs: dict[str, Need]) -> None:
        """Staff placed by hand at a point of an alley (no need of their own, no incident)
        are its stewards while the alley needs them, and stop being so when it no longer
        does. They stay where they were put: the dispatcher did not send them."""
        w = self.world
        for a in self.staff_list:
            post = a.post
            if post is None or post[0] != "point" or a.challenge is not None or not a.at_post:
                continue
            need_id = f"path:{w.edges[post[1]].id}"
            if a.need is None:
                need = needs.get(need_id)
                if need is not None and a.role in need.roles:
                    a.need = need_id
                    self.edge_stewards[post[1]] += 1
            elif a.need == need_id and need_id not in needs and (a.pinned or post == a.home):
                a.need = None
                self.edge_stewards[post[1]] -= 1

    def _update_score(self, needs: dict[str, Need]) -> None:
        score = self.dispatch_score
        required = sum(n.required for n in needs.values())
        covered = sum(min(n.present, n.required) for n in needs.values())
        shortfall = required - covered
        score["coverage"] = covered / required if required else 1.0
        score["needs_open"] = sum(1 for n in needs.values() if n.required > n.present)
        score["shortfall"] = shortfall
        score["uncovered_staff_minutes"] += shortfall * DISPATCH_INTERVAL_S / 60.0
        for gate in self.gates:
            if gate.queue:
                score["max_gate_wait_s"] = max(score["max_gate_wait_s"], self._gate_wait_s(gate))

    def _gate_wait_s(self, gate) -> float:
        """The wait of whoever queues at a gate. Open: what the queue takes at the gate's
        lanes. Closed: how long people have stood at the closed gate (since the later of
        its closing and its queue forming) plus what the queue would take at the rate the
        gate had when it closed: lanes or staff added while it is closed serve nobody, so
        they change nothing until it reopens. Nobody queuing: nothing."""
        if not gate.queue:
            return 0.0
        rate = self._rate_per_min(gate) if gate.open else gate.closed_rate
        serve = len(gate.queue) / rate * 60.0 if rate > 0 else 0.0
        if gate.open:
            return serve
        return self.t - max(gate.closed_t, gate.queued_t) + serve

    # ================================================================== the dispatcher

    def _on_dispatch(self, _obj, _arg) -> None:
        self._dispatch_cycle()
        self._push(self.t + DISPATCH_INTERVAL_S, _events()[0], None, 0)

    def _dispatch_cycle(self) -> None:
        needs = self._compute_needs()
        self._update_score(needs)
        self._evaluate_challenges(needs)
        if self.s["dispatcher"]:
            self._rebalance(needs)
        for gi, gate in enumerate(self.gates):
            self._gate_joined[gi].append(gate.joined)
        for cid in [
            c
            for c, ch in self.challenges.items()
            if ch.resolved_t is not None and self.t - ch.resolved_t >= KEEP_ENDED_S
        ]:
            del self.challenges[cid]

    def _decide(self, text: str, staff_ids: list[int], need_id) -> None:
        self.decisions.append(
            {
                "seq": len(self.decisions) + 1,
                "t": round(self.t, 1),
                "text": text,
                "staff_ids": staff_ids,
                "need_id": need_id,
            }
        )
        self.dispatch_score["moves"] += len(staff_ids)
        self.log("info", "dispatcher", text)

    def _rebalance(self, needs: dict[str, Need]) -> None:
        t = self.t
        min_stay = float(self.s["disp_min_stay_s"])

        # A responder who can no longer get there (an alley closed on the way) is called back.
        for a in self.staff_list:
            if (
                a.challenge is not None
                and not a.pinned
                and not a.at_post
                and not math.isfinite(self._walk_seconds(a, a.post))
            ):
                ch = self.challenges[a.challenge]
                self._staff_unlink(a)
                self._send_home(a, f"nu mai poate ajunge la „{ch.label}”")

        staff = [a for a in self.staff_list if not a.pinned and a.challenge is None]

        def spare(a) -> bool:
            """Can this person be taken without leaving their own post short?"""
            if a.need is None:
                return True
            own = needs.get(a.need)
            if own is None or own.hold == 0:
                return True
            if own.locked or not a.at_post or t - a.moved_t < min_stay:
                return False
            return own.present + own.en_route > own.hold

        def take(a) -> None:
            own = needs.get(a.need) if a.need else None
            if own is not None:
                if a.at_post:
                    own.present -= 1
                else:
                    own.en_route -= 1

        def send_one(need: Need) -> bool:
            """Send the best available person to this need; False if there is nobody."""
            # Only people who fit the role and can actually walk there.
            fit = [
                a
                for a in staff
                if a.role in need.roles
                and a.challenge is None
                and a.need != need.id
                and math.isfinite(self._walk_seconds(a, need.post))
            ]
            pool = [a for a in fit if spare(a)]
            if not pool and need.challenge is not None:
                # An emergency may borrow from a clearly less pressing cover, but never
                # from a gate whose queue is already over the target wait.
                pool = [
                    a
                    for a in fit
                    if a.need in needs
                    and needs[a.need].challenge is None
                    and not needs[a.need].locked
                    and needs[a.need].severity + 0.3 < need.severity
                ]
            if not pool:
                return False
            best = min(
                pool,
                key=lambda a: (
                    need.roles.index(a.role),
                    self._walk_seconds(a, need.post),
                    a.id,
                ),
            )
            came_from = self._post_name(best.post)
            take(best)
            text = f"Trimit {best.label} ({came_from}) la {need.label}" + (
                f": {need.detail}" if need.detail else ""
            )
            self._decide(text, [best.id], need.id)
            self._staff_assign(
                best, need.post, need.id, challenge=need.challenge, auto=True, text=text
            )
            if need.challenge is not None and need.challenge.state == "open":
                need.challenge.state = "responding"
            need.en_route += 1
            return True

        def short(need: Need) -> int:
            return need.aim - need.present - need.en_route

        def share_one(need: Need) -> bool:
            """An incident with nobody at all takes one person from an incident that has
            two or more, preferring someone still on the way."""
            donors = [
                n
                for n in incidents
                if n is not need and n.present + n.en_route >= 2 and set(n.roles) & set(need.roles)
            ]
            if not donors:
                return False
            donor = max(donors, key=lambda n: (n.present + n.en_route, -n.challenge.id))
            movable = [
                a
                for a in self.staff_list
                if a.challenge == donor.challenge.id
                and not a.pinned
                and a.role in need.roles
                and math.isfinite(self._walk_seconds(a, need.post))
            ]
            if not movable:
                return False
            best = min(movable, key=lambda a: (a.at_post, self._walk_seconds(a, need.post), a.id))
            take(best)
            text = (
                f"Mut {best.label} de la „{donor.label}” la „{need.label}”: "
                "acolo nu răspunde încă nimeni"
            )
            self._decide(text, [best.id], need.id)
            self._staff_assign(
                best, need.post, need.id, challenge=need.challenge, auto=True, text=text
            )
            if need.challenge.state == "open":
                need.challenge.state = "responding"
            need.en_route += 1
            return True

        ordered = sorted(needs.values(), key=lambda n: (-n.severity, n.id))
        # Incidents first, one person each per round: an incident is lost only when nobody
        # comes, so every one gets its first responder before any gets a second.
        incidents = [n for n in ordered if n.challenge is not None]
        progress = True
        while progress:
            progress = False
            for need in incidents:
                if short(need) > 0 and send_one(need):
                    progress = True
        for need in incidents:
            if need.present + need.en_route == 0 and need.aim > 0:
                share_one(need)
        for need in ordered:
            if need.challenge is None:
                while short(need) > 0 and send_one(need):
                    pass

        # Whoever covers a need that is gone, or is clearly in excess, goes back home.
        for a in staff:
            if a.challenge is not None or a.need is None or a.post == a.home:
                continue
            own = needs.get(a.need)
            if own is None or own.hold == 0:
                # Nothing to cover any more. Someone already there waits a little, in
                # case the need comes back; someone still walking turns round at once.
                if a.at_post and t - a.moved_t < min_stay:
                    continue
            elif (
                own.locked
                or not a.at_post
                or t - a.moved_t < min_stay
                or own.present + own.en_route <= own.hold
            ):
                continue
            take(a)
            self._send_home(a, f"nu mai e nevoie la {self._post_name(a.post)}")

    def _send_home(self, a, why: str) -> None:
        home = a.home
        if home == a.post:
            self._back_to_post(a)
            return
        text = (
            f"{a.label} se întoarce la {self._post_name(home)}: {why}"
            if home is not None
            else f"{a.label} revine la patrulare: {why}"
        )
        self._decide(text, [a.id], None)
        self._staff_assign(a, home, self._post_need(a, home), text=text)

    # ================================================================== challenges

    def _challenge_at(self, a):
        """A live incident at the post this staff member is reaching, if they fit it."""
        post = a.post
        for cid in sorted(self.challenges):
            ch = self.challenges[cid]
            if ch.kind not in STAFFED or ch.state not in ACTIVE or a.role not in ch.roles:
                continue
            if post == ch.post:
                return ch
            if post[0] == "gate" and ch.gate == post[1]:
                return ch
            if (
                post[0] == "point"
                and ch.post[0] == "point"
                and post[1] == ch.post[1]
                and abs(post[2] - ch.post[2]) <= 20.0
            ):
                return ch
        return None

    def _ch_present(self, ch: Challenge) -> int:
        return sum(1 for sid in ch.responders if self.agents[sid].at_post)

    def _ch_refresh(self, ch: Challenge) -> None:
        """Set the state of an incident from who is there and who is coming. One that was
        being worked on and is left with nobody on the spot gets a new deadline, counted
        from that moment: it must not stay open for ever."""
        if ch.kind not in STAFFED or ch.state not in ACTIVE:
            return
        if self._ch_present(ch):
            ch.state = "working"
            return
        ch.state = "responding" if ch.responders else "open"
        if ch.response_s is not None and not ch.extra.get("abandoned"):
            ch.extra["abandoned"] = True
            ch.dl_epoch += 1
            ch.deadline_t = self.t + ch.extra["deadline_s"]
            self._push(ch.deadline_t, _events()[1], ch.id, ("deadline", ch.dl_epoch))

    def _ch_work_now(self, ch: Challenge) -> float:
        """The work done up to now, at the rate of whoever was on the spot since the last
        sync. Reads only: a read-out may call it at any instant."""
        rate = min(1.0, self._ch_present(ch) / ch.required) if ch.required else 0.0
        return min(ch.work_s, ch.work_done + (self.t - ch.sync_t) * rate)

    def _ch_sync(self, ch: Challenge) -> None:
        """Bring the work done up to now. Only the engine's own events and the dispatch
        cycle call it: splitting the sum at a read's instant would change the evening."""
        if ch.kind in STAFFED and ch.state in ACTIVE:
            ch.work_done = self._ch_work_now(ch)
            ch.progress = ch.work_done / ch.work_s if ch.work_s else 1.0
        ch.sync_t = self.t

    def _ch_reschedule(self, ch: Challenge) -> None:
        if ch.kind not in STAFFED or ch.state not in ACTIVE:
            return
        self._ch_sync(ch)
        ch.epoch += 1
        present = self._ch_present(ch)
        if present:
            rate = min(1.0, present / ch.required)
            left = (ch.work_s - ch.work_done) / rate
            self._push(self.t + left, _events()[1], ch.id, ("done", ch.epoch))

    def _on_challenge(self, cid: int, arg) -> None:
        what, epoch = arg
        ch = self.challenges.get(cid)
        if ch is None or ch.state not in ACTIVE:
            return
        if what == "deadline":
            if epoch != ch.dl_epoch or self._ch_present(ch):
                return
            if ch.response_s is None:
                self._ch_close(ch, "failed", "nimeni nu a ajuns la timp")
            else:
                minutes = int(round(ch.extra["deadline_s"] / 60))
                self._ch_close(
                    ch, "failed", f"abandonată: {minutes} min fără nimeni la fața locului"
                )
        elif what == "done":
            if epoch != ch.epoch:
                return
            self._ch_sync(ch)
            if ch.work_done >= ch.work_s - 1e-6:
                self._ch_close(ch, "resolved", f"rezolvată în {int(self.t - ch.started_t)} s")
            else:
                self._ch_reschedule(ch)
        elif what == "end":  # a failed gate comes back
            gate = self.gates[ch.gate]
            self._gate_set_open(gate, True)
            self._ch_finish_gate(ch)

    def _ch_close(self, ch: Challenge, state: str, text: str, counted: bool = True) -> None:
        """End a challenge. `counted=False` is the operator closing it by hand: it ends as
        resolved, but is kept out of the score, which only judges real outcomes."""
        self._ch_sync(ch)
        ch.state = state
        ch.resolved_t = self.t
        ch.text = text
        ch.present = self._ch_present(ch) if ch.kind in STAFFED else ch.present
        score = self.dispatch_score
        if not counted:
            score["challenges_cleared"] += 1
        else:
            if state == "resolved":
                ch.progress = 1.0
            score["challenges_resolved" if state == "resolved" else "challenges_failed"] += 1
            if ch.response_s is not None:
                score["response_sum"] += ch.response_s
                score["response_n"] += 1
        self.log(
            "info" if state == "resolved" else "error",
            "challenge",
            f"{ch.label}: {'rezolvată' if state == 'resolved' else 'pierdută'} ({text})"
            if counted
            else f"{ch.label}: {text}",
        )
        ch.extra["responders"] = sorted(ch.responders)
        for sid in sorted(ch.responders):
            a = self.agents[sid]
            a.challenge = None
            self._order_incident_over(a, ch)  # an order that sent them here ends with it
            if a.pinned:
                self._back_to_post(a)
            else:
                self._send_home(a, f"s-a încheiat „{ch.label}”")
        ch.responders = set()

    def _challenges_end(self) -> None:
        """The evening is over. Whatever is still open was not resolved in time: it ends
        as failed, and counts as such. A failed gate reopens and is judged as usual."""
        for cid in sorted(self.challenges):
            ch = self.challenges[cid]
            if ch.state not in ACTIVE:
                continue
            if ch.kind == "gate_failure":
                self._gate_set_open(self.gates[ch.gate], True)
                self._ch_finish_gate(ch)
            else:
                self._ch_close(ch, "failed", "seara s-a încheiat înainte să fie rezolvată")

    def _ch_finish_gate(self, ch: Challenge) -> None:
        limit = float(self.s["disp_fail_wait_s"])
        worst = ch.extra.get("max_wait", 0.0)
        if worst > limit:
            self._ch_close(ch, "failed", f"așteptarea a ajuns la {_num(worst / 60, 0)} min")
        else:
            self._ch_close(ch, "resolved", f"așteptarea cea mai lungă: {_num(worst / 60)} min")

    def _evaluate_challenges(self, needs: dict[str, Need]) -> None:
        """Advance the challenges that are judged by what happens, not by work on site."""
        t = self.t
        for cid in sorted(self.challenges):
            ch = self.challenges[cid]
            if ch.state not in ACTIVE:
                continue
            extra = ch.extra
            if ch.kind in STAFFED:
                self._ch_sync(ch)
                ch.present = self._ch_present(ch)
                on_way = len(ch.responders) - ch.present
                if ch.present:
                    ch.text = f"{ch.present} din {ch.required} la fața locului"
                elif on_way:
                    etas = [self._staff_eta(self.agents[sid]) or 0 for sid in ch.responders]
                    ch.text = f"{on_way} pe drum, primul ajunge în {min(etas)} s"
                else:
                    ch.text = "nimeni trimis încă"
                edge = self._post_edge(ch.post)
                if not ch.present and edge >= 0 and self.edge_closed[edge]:
                    ch.text = "aleea este închisă: nimeni nu poate ajunge"
                elif not ch.present and extra.get("abandoned"):
                    ch.text += (
                        f"; a rămas fără nimeni, pierdută la {self.local(ch.deadline_t)} "
                        "dacă nu vine cineva"
                    )
            elif ch.kind == "gate_surge":
                gate = self.gates[ch.gate]
                need = needs.get(f"gate:{gate.info.id}")
                # The surge is about its people, not about one gate: while its gate is
                # closed they queue elsewhere (or stand at it), so the longest wait at any
                # entrance is theirs.
                wait = (
                    self._gate_wait_s(gate)
                    if gate.open
                    else max(self._gate_wait_s(self.gates[i]) for i in self.world.site_gates)
                )
                coming = t < extra["arrive_t"]  # announced ahead: the wave is still on the way
                if not coming:  # a queue before the wave is not the wave's
                    extra["max_wait"] = max(extra.get("max_wait", 0.0), wait)
                entered = sum(1 for a in extra["members"] if a.arrived_t is not None)
                ch.progress = entered / len(extra["members"])
                ch.required = need.required if need else 0
                ch.present = gate.staff
                self._ch_follow(ch, gate.staff > extra["base"], bool(need and need.en_route))
                ch.text = (
                    f"au intrat {entered} din {len(extra['members'])}, "
                    f"așteptare {_num(wait / 60)} min"
                )
                if coming:
                    ch.text = f"sosesc de la {self.local(extra['arrive_t'])}; {ch.text}"
                if entered == len(extra["members"]):
                    self._ch_finish_gate(ch)
                elif t >= ch.deadline_t:
                    self._ch_close(
                        ch,
                        "failed",
                        f"după {int((t - ch.started_t) / 60)} min au intrat doar {entered}",
                    )
            elif ch.kind == "gate_failure":
                gate = self.gates[ch.gate]
                # Judged by every other entrance, open or closed (closing the remaining one
                # by hand does not hide its queue); only the failed gate's own closure and
                # queue are left out: they are the challenge, not the dispatcher's fault.
                waits = [
                    self._gate_wait_s(self.gates[i]) for i in self.world.site_gates if i != ch.gate
                ]
                extra["max_wait"] = max([extra.get("max_wait", 0.0)] + waits)
                ch.progress = min(1.0, (t - ch.started_t) / extra["duration"])
                others = [n for n in needs.values() if n.kind == "gate" and n.post[1] != ch.gate]
                ch.required = sum(n.required for n in others)
                ch.present = sum(n.present for n in others)
                moved = sum(g.staff for g in self.gates if g is not gate) > extra["base"]
                self._ch_follow(ch, moved, any(n.en_route for n in others))
                ch.state = "working"
                ch.text = (
                    f"închisă încă {max(0, int(ch.deadline_t - t)) // 60} min; "
                    f"așteptarea cea mai lungă {_num(extra['max_wait'] / 60)} min"
                )
                if gate.open:  # reopened by hand before the end
                    self._ch_finish_gate(ch)
            elif ch.kind == "crowd":
                need = needs.get(f"zone:{self.world.zones[ch.zone].id}")
                ch.required = need.required if need else 0
                ch.present = need.present if need else 0
                arrived = sum(1 for a in extra["members"] if a.zone == ch.zone)
                ch.progress = arrived / len(extra["members"])
                self._ch_follow(ch, ch.present > extra["base"], bool(need and need.en_route))
                ch.text = (
                    f"{arrived} din {len(extra['members'])} au ajuns; "
                    f"securitate {ch.present} din {ch.required}"
                )
                if ch.required and ch.present >= ch.required and ch.progress >= 0.5:
                    self._ch_close(
                        ch, "resolved", f"zona este acoperită: {ch.present} oameni de securitate"
                    )
                elif t >= ch.deadline_t:
                    if ch.required > ch.present:
                        self._ch_close(
                            ch, "failed", f"lipsesc {ch.required - ch.present} oameni de securitate"
                        )
                    else:
                        self._ch_close(ch, "resolved", "zona nu a cerut personal în plus")
            elif ch.kind == "staff_shortage":
                ch.required = sum(n.required for n in needs.values())
                ch.present = sum(min(n.present, n.required) for n in needs.values())
                short = ch.required - ch.present
                ch.progress = ch.present / ch.required if ch.required else 1.0
                ch.state = "working" if any(n.en_route for n in needs.values()) else "open"
                ch.text = f"au plecat {extra['left']}; " + (
                    f"lipsesc {short} oameni" if short else "nevoile sunt acoperite"
                )
                if t >= ch.started_t + 120.0 and short == 0:
                    self._ch_close(ch, "resolved", "nevoile sunt acoperite cu cei rămași")
                elif t >= ch.deadline_t:
                    self._ch_close(ch, "failed", f"au rămas {short} locuri descoperite")

    def _ch_follow(self, ch: Challenge, helped: bool, on_way: bool) -> None:
        """State of a challenge that is answered through a standing need."""
        if helped:
            if ch.response_s is None:
                ch.response_s = self.t - ch.started_t
            ch.state = "working"
        else:
            ch.state = "responding" if on_way else "open"

    # ------------------------------------------------------------------ commands

    def _cmd_challenge(self, c: dict) -> dict:
        from .core import CommandError, _number

        kind = c.get("kind")
        t = self.t
        s = self.s
        w = self.world
        if kind in STAFFED:
            place = self._place(c)
            if place is None:
                raise CommandError("alege un loc: o zonă, o poartă sau un punct")
            if kind == "medical":
                required = int(_number(c, "severity", 1, 3, 1))
                roles, work = ("medical",), 240.0 * required
                deadline = float(s["disp_medical_deadline_s"])
                title = "Urgență medicală"
            else:
                required = int(_number(c, "guards", 1, 6, 2))
                roles, work = ("securitate",), 300.0
                deadline = float(s["disp_security_deadline_s"])
                title = "Incident de securitate"
            ch = self._new_challenge(kind, "")
            if place[0] == "gate":  # beside the gate, on its path, not in the gate itself
                info = self.gates[place[1]].info
                ch.gate = place[1]
                e = info.edge
                back = min(4.0, w.edge_len[e] / 2)
                place = ("point", e, back if w.edge_u[e] == info.node else w.edge_len[e] - back)
                where = info.name
            elif place[0] == "zone":
                ch.zone = place[1]
                where = w.zones[place[1]].name
            else:
                where = "promenadă"
            if place[0] == "zone":
                point = w.zone_polys[place[1]].representative_point()
                ch.x, ch.y = point.x, point.y
            else:
                ch.x, ch.y = w.edge_point(place[1], place[2], 0.0, 0.0)
            ch.post = place
            ch.label = f"{title} la {where}" if where != "promenadă" else f"{title} pe promenadă"
            ch.required, ch.roles, ch.work_s = required, roles, work
            ch.deadline_t = t + deadline
            ch.extra.update(deadline_s=deadline, first_deadline_t=ch.deadline_t)
            ch.text = "nimeni trimis încă"
            self._push(ch.deadline_t, _events()[1], ch.id, ("deadline", 0))
        elif kind == "gate_surge":
            gate = self._gate(c.get("gate"))
            if gate.info.zone >= 0:
                raise CommandError("valurile vin la intrările în complex, nu la Arena")
            count = int(_number(c, "count", 50, 5000, 600))
            spread = _number(c, "spread_s", 0, 3600, 300)
            lead = _number(c, "lead_s", 0, 3600, 0)
            ch = self._new_challenge(kind, f"Val la {gate.info.name}: {count} oameni")
            ch.gate = gate.info.index
            ch.x, ch.y = float(gate.info.x), float(gate.info.y)
            wave_id = self._wave(
                count,
                ("gate", gate.info.index),
                s["ticket_share"],
                s["app_share"],
                spread,
                None,
                None,
                ch.label,
                lead,
            )
            ch.extra.update(
                members=[
                    a for gid in self.waves[wave_id]["groups"] for a in self.groups[gid].members
                ],
                base=gate.staff,
                wave_id=wave_id,
                arrive_t=t + lead,  # judged from the first possible arrival
            )
            ch.deadline_t = t + lead + spread + 1800.0
        elif kind == "gate_failure":
            gate = self._gate(c.get("gate"))
            if gate.info.zone >= 0:  # judged by the wait at the other site gates
                raise CommandError("doar o intrare în complex se poate bloca așa, nu Arena")
            if not gate.open:
                raise CommandError(f"{gate.info.name} este deja închisă")
            duration = _number(c, "duration_s", 60, 7200, 900)
            ch = self._new_challenge(
                kind, f"Poartă blocată: {gate.info.name}, {int(duration // 60)} min"
            )
            ch.gate = gate.info.index
            ch.x, ch.y = float(gate.info.x), float(gate.info.y)
            ch.deadline_t = t + duration
            ch.state = "working"
            ch.extra.update(
                duration=duration, base=sum(g.staff for g in self.gates if g is not gate)
            )
            self._gate_set_open(gate, False)
            self._push(ch.deadline_t, _events()[1], ch.id, ("end", 0))
        elif kind == "crowd":
            zi = self._zone(c.get("zone"))
            count = int(_number(c, "count", 50, 5000, 800))
            zone = w.zones[zi]
            if self.zone_closed[zi]:
                raise CommandError(f"{zone.name} este închisă")
            ch = self._new_challenge(kind, f"Mulțime spre {zone.name}: {count} oameni")
            ch.zone = zi
            point = w.zone_polys[zi].representative_point()
            ch.x, ch.y = point.x, point.y
            entry = w.zone_entries[zi][0]
            edge, other = w.adj[entry][0]
            far = 0.0 if w.edge_u[edge] == other else w.edge_len[edge]  # the junction end
            for next_edge, _node in w.adj[other]:  # start one alley further away, if any
                if next_edge != edge:
                    edge, far = (
                        next_edge,
                        (w.edge_len[next_edge] if w.edge_u[next_edge] == other else 0.0),
                    )
                    break
            wave_id = self._wave(
                count,
                ("point", edge, far),
                1.0 if zone.requires_ticket else s["ticket_share"],
                s["app_share"],
                0.0,
                3600.0,
                zi,
                ch.label,
            )
            need = self.needs.get(f"zone:{zone.id}")
            ch.extra.update(
                members=[
                    a for gid in self.waves[wave_id]["groups"] for a in self.groups[gid].members
                ],
                base=need.present if need else 0,
                wave_id=wave_id,
            )
            ch.deadline_t = t + 900.0
        elif kind == "staff_shortage":
            share = _number(c, "share", 0.05, 1, 0.3)
            role = c.get("role", "any")
            if role not in ("any", "poarta", "securitate", "medical"):
                raise CommandError("rol necunoscut")
            eligible = [a for a in self.staff_list if role in ("any", a.role)]
            if not eligible:
                raise CommandError("nu există personal de acest fel")
            leaving = self.rng.sample(eligible, max(1, round(share * len(eligible))))
            who = "" if role == "any" else f" de la {ROLE_NAMES[role]}"
            ch = self._new_challenge(kind, f"Personal redus: pleacă {len(leaving)} oameni{who}")
            ch.x, ch.y = w.map.width_m / 2, w.map.height_m / 2
            ch.deadline_t = t + 900.0
            ch.extra["left"] = len(leaving)
            for a in sorted(leaving, key=lambda x: x.id):
                self._staff_off(a)
        else:
            raise CommandError(f"fel de provocare necunoscut: {kind}")
        self.log("warn", "challenge", f"Provocare: {ch.label}")
        self._react()
        return {"challenge_id": ch.id}

    def _react(self) -> None:
        """Look at the needs right now instead of waiting for the next cycle."""
        needs = self._compute_needs()
        self._evaluate_challenges(needs)
        if self.s["dispatcher"]:
            self._rebalance(needs)

    def _new_challenge(self, kind: str, label: str) -> Challenge:
        self._challenge_seq += 1
        ch = Challenge(self._challenge_seq, kind, label, self.t)
        self.challenges[ch.id] = ch
        return ch

    def _cmd_challenge_clear(self, c: dict) -> dict:
        from .core import CommandError

        cid = c.get("id")
        ch = (
            self.challenges.get(cid) if isinstance(cid, int) and not isinstance(cid, bool) else None
        )
        if ch is None or ch.state not in ACTIVE:
            raise CommandError("provocare necunoscută sau deja încheiată")
        if ch.kind == "gate_failure":
            self._gate_set_open(self.gates[ch.gate], True)
        self._ch_close(ch, "resolved", "închisă de operator", counted=False)
        return {"id": ch.id}

    # ================================================================== reporting

    def _post_xy(self, post) -> list[float]:
        """Where a post is on the map: the gate, the zone's centroid, the point on the alley."""
        if post[0] == "gate":
            info = self.gates[post[1]].info
            return [round(float(info.x), 1), round(float(info.y), 1)]
        if post[0] == "zone":
            return self._zone_centroids[post[1]]
        x, y = self.world.edge_point(post[1], post[2], 0.0, 0.0)
        return [round(float(x), 1), round(float(y), 1)]

    def _post_view(self, post) -> dict:
        if post is None:
            return {"kind": "patrol"}
        at = self._post_xy(post)
        if post[0] == "gate":
            return {"kind": "gate", "id": self.gates[post[1]].info.id, "at": at}
        if post[0] == "zone":
            return {"kind": "zone", "id": self.world.zones[post[1]].id, "at": at}
        return {"kind": "point", "at": at}

    def staffing_status(self) -> dict:
        score = self.dispatch_score
        staff = []
        for a in self.staff_list:
            goal = a.goal
            staff.append(
                {
                    "id": a.id,
                    "role": a.role,
                    "label": a.label,
                    "state": self._staff_state(a),
                    "pinned": a.pinned,
                    "order": self.staff_order.get(a.id),
                    "post": self._post_view(a.post),
                    "task": goal.text
                    if goal is not None and goal.text
                    else "Patrulează"
                    if a.post is None
                    else f"La post: {self._post_name(a.post)}",
                    "need_id": a.need,
                    "challenge_id": a.challenge,
                    "eta_s": self._staff_eta(a),
                }
            )
        # Who is where is counted now, not at the last cycle, so the figures always agree
        # with the rest of the status. Nothing here moves anyone or draws random numbers.
        present: dict[str, int] = {}
        en_route: dict[str, int] = {}
        for a in self.staff_list:
            if a.need:
                counts = present if a.at_post else en_route
                counts[a.need] = counts.get(a.need, 0) + 1
        ordered = sorted(self.needs.values(), key=lambda n: (-n.severity, n.id))
        needs = []
        required_all = covered_all = open_now = 0
        for n in ordered:
            here, coming = present.get(n.id, 0), en_route.get(n.id, 0)
            required_all += n.required
            covered_all += min(here, n.required)
            open_now += n.required > here
            if not n.required:
                continue
            xy = (
                [round(float(n.challenge.x), 1), round(float(n.challenge.y), 1)]
                if n.challenge is not None
                else self._post_xy(n.post)
            )
            needs.append(
                {
                    "id": n.id,
                    "kind": n.kind,
                    "ref": n.ref,
                    "label": n.label,
                    "required": n.required,
                    "present": here,
                    "en_route": coming,
                    "shortfall": max(0, n.required - here - coming),
                    "severity": round(n.severity, 2),
                    "since_t": round(n.since_t, 1),
                    "detail": n.detail,
                    "x": xy[0],
                    "y": xy[1],
                }
            )
        active = sum(1 for ch in self.challenges.values() if ch.state in ACTIVE)
        return {
            "auto": bool(self.s["dispatcher"]),
            "staff": staff,
            "free": {role: len(people) for role, people in self._free_staff().items()},
            "orders": self.orders_status(),
            "needs": needs,
            "decisions": self.decisions[-20:],
            "score": {
                "coverage": round(covered_all / required_all, 3) if required_all else 1.0,
                "needs_open": open_now,
                "staff_shortfall": required_all - covered_all,
                "challenges_open": active,
                "challenges_resolved": score["challenges_resolved"],
                "challenges_failed": score["challenges_failed"],
                "challenges_cleared": score["challenges_cleared"],
                "avg_response_s": (
                    round(score["response_sum"] / score["response_n"])
                    if score["response_n"]
                    else None
                ),
                "max_gate_wait_s": round(score["max_gate_wait_s"]),
                "uncovered_staff_minutes": round(score["uncovered_staff_minutes"], 1),
                "gate_diverted_person_minutes": round(score["gate_diverted_person_minutes"], 1),
                "moves": score["moves"],
            },
        }

    def _ch_responders(self, ch: Challenge) -> list[int]:
        if ch.state not in ACTIVE:
            return ch.extra.get("responders", [])
        if ch.kind in STAFFED:
            return sorted(ch.responders)
        if ch.kind == "gate_surge":
            need_id = f"gate:{self.gates[ch.gate].info.id}"
        elif ch.kind == "crowd":
            need_id = f"zone:{self.world.zones[ch.zone].id}"
        else:
            return []
        return [a.id for a in self.staff_list if a.need == need_id]

    def challenges_status(self) -> list[dict]:
        out = []
        for cid in sorted(self.challenges):
            ch = self.challenges[cid]
            present, progress = ch.present, ch.progress
            if ch.kind in STAFFED and ch.state in ACTIVE:  # as of now, without storing it
                present = self._ch_present(ch)
                work = self._ch_work_now(ch)
                progress = work / ch.work_s if ch.work_s else 1.0
            item = {
                "id": ch.id,
                "kind": ch.kind,
                "label": ch.label,
                "state": ch.state,
                "x": round(float(ch.x), 1),
                "y": round(float(ch.y), 1),
                "started_t": round(ch.started_t, 1),
                "deadline_t": round(ch.deadline_t, 1),
                "required": ch.required,
                "present": present,
                "responders": self._ch_responders(ch),
                "response_s": None if ch.response_s is None else round(ch.response_s),
                "resolved_t": None if ch.resolved_t is None else round(ch.resolved_t, 1),
                "progress": round(progress, 3),
                "text": ch.text,
            }
            if ch.zone >= 0:
                item["zone_id"] = self.world.zones[ch.zone].id
            if ch.gate >= 0:
                item["gate_id"] = self.gates[ch.gate].info.id
            out.append(item)
        return out

    def check_staffing(self) -> tuple[bool, str]:
        """Independent recount of everything the staff ledgers claim."""
        problems = []
        at_gate = [0] * len(self.gates)
        stewards = [0] * self.world.ne
        for a in self.staff_list:
            if a.state == GONE:
                problems.append(f"#{a.id} plecat, dar în evidență")
                continue
            # One person covers one thing: at a gate post they are a lane, unless they
            # are answering an incident there.
            is_lane = bool(a.at_post and a.post and a.post[0] == "gate" and a.challenge is None)
            if is_lane != a.lane:
                problems.append(f"#{a.id}: culoar {a.lane}, la poartă fără incident {is_lane}")
            if a.lane:
                at_gate[a.post[1]] += 1
            if a.at_post and a.need and a.need.startswith("path:") and a.post[0] == "point":
                stewards[a.post[1]] += 1
            if a.challenge is not None:
                ch = self.challenges.get(a.challenge)
                if ch is None or ch.state not in ACTIVE or a.id not in ch.responders:
                    problems.append(f"#{a.id} răspunde la o provocare încheiată")
                elif a.need != f"challenge:{ch.id}":
                    problems.append(f"#{a.id} răspunde la o provocare, dar acoperă {a.need}")
        for gi, gate in enumerate(self.gates):
            if gate.staff != at_gate[gi]:
                problems.append(f"{gate.info.id}: {gate.staff} în evidență, {at_gate[gi]} la post")
        if stewards != self.edge_stewards:
            problems.append("stewarzii de pe alei nu se potrivesc")
        on_map = {a.id for a in self.staff_list}
        for ch in self.challenges.values():
            if ch.kind in STAFFED and len(ch.responders) > ch.required:
                problems.append(f"provocarea {ch.id}: {len(ch.responders)} din {ch.required}")
            for sid in ch.responders:
                if sid not in on_map or self.agents[sid].challenge != ch.id:
                    problems.append(f"provocarea {ch.id}: #{sid} nu mai răspunde")
        for sid, order in self.staff_order.items():
            if sid not in on_map or not self.agents[sid].pinned:
                problems.append(f"ordinul {order}: #{sid} nu mai este fixat pe hartă")
            elif sid not in self.orders[order]["ids"]:
                problems.append(f"ordinul {order}: #{sid} lipsește din evidența lui")
        held = sum(len(record["ids"]) for record in self.orders.values())
        if held != len(self.staff_order):
            problems.append(f"ordine: {held} oameni ținuți, {len(self.staff_order)} în evidență")
        listed = sum(1 for a in self.agents if a.kind == STAFF and a.state != GONE)
        if listed != len(self.staff_list):
            problems.append(f"{listed} pe hartă, {len(self.staff_list)} în evidență")
        return not problems, (
            "; ".join(problems[:3])
            if problems
            else f"{len(self.staff_list)} oameni, posturile se potrivesc"
        )
