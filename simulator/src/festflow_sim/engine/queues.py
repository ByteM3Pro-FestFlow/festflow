"""Queue sensors: what a sensor unit in bar mode would count at every stand of the site.

The real unit (`sensors/`) has two modes. In gate mode it counts crossings with their
direction; the engine already does that at every gate (`core.py`, `EV_SENSOR`). In bar
mode it looks along a queue and reports how many people wait, how many were served and
the estimated wait. This module is that second mode, at scale: one virtual sensor at
every point of interest where people queue or stop (bars, food stands, toilets, shops,
partner activations, attractions), a hundred and fifty on the demo map.

How it works, in short:

- **Demand comes from the simulated crowd.** Every 30 simulated seconds, each visitor
  inside the site counts for the nearest stand of each kind, if one is within reach. A
  stand's arrivals are a Poisson draw from the people around it, the appetite of its
  kind at that hour, its own appeal and the `queue_demand` setting.
- **A stand serves at a fixed pace**: `servers` people at a time, `service_s` each. Who
  finds a wait longer than their patience mostly walks away (`abandoned`).
- **The people on the map do not walk to the stand.** The queues are a layer over the
  evening, not part of it: they draw from their own generator and change nobody's
  route, so the same seed gives the same evening with or without them.
- **Everything is on the 30-second grid of simulated time**, so the figures do not
  depend on the playback speed.

With `emit`, every sensor also reports to the API (`POST /v1/queue-readings`, sent by
`publisher.py`): how many wait now and, for a line that is served, the estimated wait.
A sensor reports about every 30 simulated seconds, at once when its queue moved by three
people or more since its last report, and only every two simulated minutes while its
queue stays empty. Like the gate sensors, they are not phones: a simulated network
outage does not hold their readings.
"""

from __future__ import annotations

import math
import random
import uuid
import zlib

import numpy as np

QUEUE_INTERVAL_S = 30.0
CELL_M = 4.0  # the raster that answers "which stand is nearest to this person"
RECENT_TICKS = 60  # 30 minutes of 30-second ticks
REPORT_INTERVAL_S = 30.0  # a sensor reports its queue this often
REPORT_IDLE_S = 120.0  # with an empty, unchanged queue: just often enough to be seen alive
REPORT_CHANGE = 3  # a queue that moved by this many people is reported at once

# Local hour -> how much of its usual appetite a kind of stand has at that hour.
_EVENING = (17, 18, 19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5)


def _by_hour(*values: float) -> dict[int, float]:
    return dict(zip(_EVENING, values, strict=True))


# `per_hour`: how often one person nearby goes to a stand of this kind, per hour, before
# the hour profile. `mode`: "queue" for a line that is served, "interest" for a stand
# people stop at (the figure that matters there is how many stopped, not the wait).
KINDS: dict[str, dict] = {
    "drink": {
        "label": "Băuturi",
        "mode": "queue",
        "servers": 3,
        "service_s": 40.0,
        "per_hour": 0.9,
        "reach_m": 45.0,
        "patience_s": 600.0,
        "hours": _by_hour(0.6, 0.8, 1.0, 1.1, 1.2, 1.3, 1.4, 1.4, 1.3, 1.1, 0.9, 0.7, 0.4),
    },
    "food": {
        "label": "Mâncare",
        "mode": "queue",
        "servers": 2,
        "service_s": 75.0,
        "per_hour": 0.45,
        "reach_m": 45.0,
        "patience_s": 720.0,
        "hours": _by_hour(1.0, 1.2, 1.5, 1.5, 1.2, 0.9, 0.8, 0.9, 0.9, 0.7, 0.6, 0.5, 0.3),
    },
    "toilet": {
        "label": "Toalete",
        "mode": "queue",
        "servers": 14,
        "service_s": 100.0,
        "per_hour": 0.35,
        "reach_m": 120.0,
        "patience_s": 480.0,
        "hours": _by_hour(0.6, 0.8, 1.0, 1.1, 1.2, 1.3, 1.4, 1.4, 1.3, 1.1, 0.9, 0.7, 0.5),
    },
    # A festival shop (merchandise, tobacco, small goods). People buy there far less often
    # than they drink: one visit in four hours, about half of the meals. Two sellers; a
    # sale takes a minute (choosing, paying), longer than a drink and shorter than a meal,
    # and the patience sits between the two as well. The shops are busiest before the
    # headliner (22:00-23:00, the Arena's headliner starts at midnight), lose half of it
    # while he plays and fade through the night.
    "shop": {
        "label": "Magazine",
        "mode": "queue",
        "servers": 2,
        "service_s": 60.0,
        "per_hour": 0.25,
        "reach_m": 40.0,
        "patience_s": 660.0,
        "hours": _by_hour(0.7, 0.9, 1.1, 1.3, 1.4, 1.5, 1.5, 0.7, 0.6, 0.5, 0.3, 0.2, 0.1),
    },
    "activation": {
        "label": "Activări parteneri",
        "mode": "interest",
        "servers": 5,
        "service_s": 150.0,
        "per_hour": 0.5,
        "reach_m": 40.0,
        "patience_s": 300.0,
        "hours": _by_hour(1.3, 1.4, 1.3, 1.1, 0.9, 0.7, 0.6, 0.4, 0.4, 0.3, 0.2, 0.2, 0.1),
    },
    "attraction": {
        "label": "Atracții",
        "mode": "interest",
        "servers": 6,
        "service_s": 240.0,
        "per_hour": 0.3,
        "reach_m": 50.0,
        "patience_s": 600.0,
        "hours": _by_hour(1.0, 1.1, 1.2, 1.2, 1.2, 1.2, 1.0, 0.9, 0.8, 0.6, 0.5, 0.4, 0.2),
    },
}
APPEAL_RANGE = {"queue": (0.6, 1.5), "interest": (0.4, 2.0)}
MAX_SERVERS = 40


def _events():
    from . import core

    return core.EV_QUEUES


def _appeal(poi_id: str, mode: str) -> float:
    """A stand's own pull, fixed by its id: the same on every run and every machine."""
    lo, hi = APPEAL_RANGE[mode]
    return round(lo + (hi - lo) * (zlib.crc32(poi_id.encode()) % 1000) / 999.0, 3)


def report_due(waiting: int, reported: int | None, since_s: float) -> bool:
    """Whether a sensor with `waiting` people in line reports now, when its last report
    said `reported` (None: it never reported) and was `since_s` simulated seconds ago."""
    if reported is None or abs(waiting - reported) >= REPORT_CHANGE:
        return True
    if waiting == 0 and reported == 0:
        return since_s >= REPORT_IDLE_S
    return since_s >= REPORT_INTERVAL_S


class QueueMixin:
    def _init_queues(self) -> None:
        w = self.world
        pois = [p for p in w.map.pois if p.category in KINDS]
        self.stands = pois
        self.stand_index = {p.id: i for i, p in enumerate(pois)}
        n = len(pois)
        kinds = [KINDS[p.category] for p in pois]
        self.q_len = np.zeros(n, dtype=np.int64)
        self.q_arrivals = np.zeros(n, dtype=np.int64)
        self.q_served = np.zeros(n, dtype=np.int64)
        self.q_abandoned = np.zeros(n, dtype=np.int64)
        self.q_nearby = np.zeros(n, dtype=np.int64)
        self.q_max_wait = np.zeros(n, dtype=np.float64)
        self.q_credit = np.zeros(n, dtype=np.float64)
        self.q_servers = np.array([k["servers"] for k in kinds], dtype=np.int64)
        self.q_service = np.array([k["service_s"] for k in kinds], dtype=np.float64)
        self.q_patience = np.array([k["patience_s"] for k in kinds], dtype=np.float64)
        self.q_per_hour = np.array([k["per_hour"] for k in kinds], dtype=np.float64)
        self.q_appeal = np.array(
            [_appeal(p.id, k["mode"]) for p, k in zip(pois, kinds, strict=True)], dtype=np.float64
        )
        self.q_open = np.ones(n, dtype=bool)  # the operator's switch
        self.q_zone = np.array([w.zone_index.get(p.zone_id, -1) for p in pois], dtype=np.int64)
        self.q_kind = np.array([list(KINDS).index(p.category) for p in pois], dtype=np.int64)
        self._q_recent = np.zeros((RECENT_TICKS, n), dtype=np.int64)
        self._q_tick = 0
        # Its own generator: the queues must never change the evening itself.
        self.queue_rng = np.random.default_rng([int(self.s["seed"]), 0x51E5E])
        # What every sensor last reported to the API, and when. The ids of the readings
        # have their own generator too: sending them changes no other id of the evening.
        self.queue_readings_outbox: list[dict] = []
        self.q_reported: list[int | None] = [None] * n
        self.q_reported_t = np.zeros(n, dtype=np.float64)
        self.queue_id_rng = random.Random(int(self.s["seed"]) * 1_000_003 + 0x51E5E)
        self._build_catchments()
        self._push(QUEUE_INTERVAL_S, _events(), None, 0)

    def _build_catchments(self) -> None:
        """For every kind, a raster of the site: the nearest stand of that kind to each
        cell, or -1 when none is within reach."""
        m = self.world.map
        self._q_w = max(1, math.ceil(m.width_m / CELL_M))
        self._q_h = max(1, math.ceil(m.height_m / CELL_M))
        cx = (np.arange(self._q_w) + 0.5) * CELL_M
        cy = (np.arange(self._q_h) + 0.5) * CELL_M
        gx, gy = np.meshgrid(cx, cy)  # (h, w)
        self._q_nearest: list[np.ndarray] = []
        for ki, (_category, spec) in enumerate(KINDS.items()):
            members = np.flatnonzero(self.q_kind == ki)
            nearest = np.full((self._q_h, self._q_w), -1, dtype=np.int64)
            if len(members):
                px = np.array([self.stands[i].position[0] for i in members])
                py = np.array([self.stands[i].position[1] for i in members])
                d2 = (gx[..., None] - px) ** 2 + (gy[..., None] - py) ** 2  # (h, w, members)
                best = d2.argmin(axis=2)
                near = np.take_along_axis(d2, best[..., None], axis=2)[..., 0]
                nearest = np.where(near <= spec["reach_m"] ** 2, members[best], -1)
            self._q_nearest.append(nearest)

    # ------------------------------------------------------------------ the tick

    def _on_queues(self, _obj, _arg) -> None:
        self._queue_tick()
        self._push(self.t + QUEUE_INTERVAL_S, _events(), None, 0)

    def _stand_closed(self) -> np.ndarray:
        """A stand takes nobody when the operator closed it or its zone is closed."""
        zone_closed = np.array([*self.zone_closed, False], dtype=bool)  # -1 -> the promenade
        return ~self.q_open | zone_closed[self.q_zone]

    def _queue_tick(self) -> None:
        n = len(self.stands)
        if n == 0:
            return
        idx = self._inside_visitors()
        nearby = np.zeros(n, dtype=np.int64)
        if len(idx):
            x, y = self.positions(idx)
            ix = np.clip((x / CELL_M).astype(np.int64), 0, self._q_w - 1)
            iy = np.clip((y / CELL_M).astype(np.int64), 0, self._q_h - 1)
            for nearest in self._q_nearest:
                hit = nearest[iy, ix]
                nearby += np.bincount(hit[hit >= 0], minlength=n)
        self.q_nearby = nearby

        closed = self._stand_closed()
        # Whoever waits at a stand that just closed walks away.
        left = np.where(closed, self.q_len, 0)
        self.q_abandoned += left
        self.q_len -= left

        hour = int((self.lineup.tz_offset_s + self.start_dt.timestamp() + self.t) // 3600) % 24
        appetite = np.array([spec["hours"].get(hour, 0.0) for spec in KINDS.values()])
        rate = (
            nearby
            * self.q_per_hour
            * appetite[self.q_kind]
            * self.q_appeal
            * float(self.s["queue_demand"])
            / 3600.0
        )
        if self.t >= self.closing_t:
            rate[:] = 0.0
        rate[closed] = 0.0
        came = self.queue_rng.poisson(rate * QUEUE_INTERVAL_S)

        # With a wait longer than their patience, people mostly do not join the line:
        # at twice the patience one in four still does.
        wait = self.q_len * self.q_service / self.q_servers
        ratio = self.q_patience / np.maximum(wait, 1.0)
        join = np.where(wait > self.q_patience, ratio * ratio, 1.0)
        joined = self.queue_rng.binomial(came, join)
        self.q_arrivals += came
        self.q_abandoned += came - joined
        self.q_len += joined

        # Service: `servers` people every `service_s`, with the fraction carried over.
        # An idle stand does not save capacity for later.
        self.q_credit += self.q_servers * QUEUE_INTERVAL_S / self.q_service
        served = np.minimum(self.q_len, self.q_credit.astype(np.int64))
        self.q_len -= served
        self.q_served += served
        self.q_credit = np.where(self.q_len > 0, self.q_credit - served, 0.0)

        self.q_max_wait = np.maximum(self.q_max_wait, self.q_len * self.q_service / self.q_servers)
        self._q_recent[self._q_tick % RECENT_TICKS] = served
        self._q_tick += 1
        if self.emit:
            self._report_queues()

    def _report_queues(self) -> None:
        """The readings due now, one per sensor at most (`report_due`). The wait is sent
        only for a line that is served: at a stand people just stop at, it says nothing."""
        wait = self._stand_wait_s()
        now = self.iso()
        for i, poi in enumerate(self.stands):
            waiting = int(self.q_len[i])
            if not report_due(waiting, self.q_reported[i], self.t - self.q_reported_t[i]):
                continue
            reading = {
                "reading_id": str(uuid.UUID(int=self.queue_id_rng.getrandbits(128), version=4)),
                "poi_id": poi.id,
                "measured_at": now,
                "time_basis": "event",
                "waiting": waiting,
                "virtual": True,
            }
            if KINDS[poi.category]["mode"] == "queue":
                reading["wait_seconds"] = int(wait[i])
            self.queue_readings_outbox.append(reading)
            self.q_reported[i] = waiting
            self.q_reported_t[i] = self.t

    # ------------------------------------------------------------------ what the page reads

    def _stand_wait_s(self) -> np.ndarray:
        return np.rint(self.q_len * self.q_service / self.q_servers).astype(np.int64)

    def stands_hello(self) -> list[dict]:
        """The fixed part of every queue sensor, sent once."""
        out = []
        for i, poi in enumerate(self.stands):
            spec = KINDS[poi.category]
            row = {
                "id": f"senzor-{poi.id}",
                "poi_id": poi.id,
                "name": poi.name,
                "category": poi.category,
                "mode": spec["mode"],
                "x": round(float(poi.position[0]), 1),
                "y": round(float(poi.position[1]), 1),
                "zone_id": poi.zone_id,
                "service_s": spec["service_s"],
                "appeal": float(self.q_appeal[i]),
            }
            if poi.brand:
                row["brand"] = poi.brand
            out.append(row)
        return out

    def queues_status(self) -> dict:
        """The moving part: one row per sensor, in the order of `hello.map.queue_sensors`."""
        n = len(self.stands)
        wait = self._stand_wait_s()
        recent = self._q_recent.sum(axis=0)
        closed = self._stand_closed()
        kinds = []
        for ki, (category, spec) in enumerate(KINDS.items()):
            members = self.q_kind == ki
            if not members.any():
                continue
            kinds.append(
                {
                    "id": category,
                    "label": spec["label"],
                    "mode": spec["mode"],
                    "sensors": int(members.sum()),
                    "queue": int(self.q_len[members].sum()),
                    "served": int(self.q_served[members].sum()),
                    "served_30m": int(recent[members].sum()),
                    "abandoned": int(self.q_abandoned[members].sum()),
                    "wait_s": int(wait[members].max()),
                    "max_wait_s": int(round(float(self.q_max_wait[members].max()))),
                }
            )
        longest = int(wait.argmax()) if n else -1
        return {
            "sensors": n + sum(1 for g in self.world.gates if g.sensor_id),
            "queue_sensors": n,
            "gate_sensors": sum(1 for g in self.world.gates if g.sensor_id),
            "queue": int(self.q_len.sum()),
            "served": int(self.q_served.sum()),
            "abandoned": int(self.q_abandoned.sum()),
            "longest": (
                {"id": f"senzor-{self.stands[longest].id}", "wait_s": int(wait[longest])}
                if n and wait[longest] > 0
                else None
            ),
            "kinds": kinds,
            # [queue, wait_s, served, served_30m, abandoned, nearby, servers, open]
            "rows": [
                [
                    int(self.q_len[i]),
                    int(wait[i]),
                    int(self.q_served[i]),
                    int(recent[i]),
                    int(self.q_abandoned[i]),
                    int(self.q_nearby[i]),
                    int(self.q_servers[i]),
                    0 if closed[i] else 1,
                ]
                for i in range(n)
            ],
        }

    def queues_consistent(self) -> tuple[bool, str]:
        """Everyone who came to a stand was served, walked away or is still in line."""
        balance = self.q_arrivals - self.q_served - self.q_abandoned - self.q_len
        bad = np.flatnonzero((balance != 0) | (self.q_len < 0))
        if len(bad):
            names = ", ".join(self.stands[i].id for i in bad[:5])
            return False, f"{len(bad)} senzori cu evidența greșită: {names}"
        return True, (
            f"{len(self.stands)} senzori: {int(self.q_arrivals.sum())} veniți = "
            f"{int(self.q_served.sum())} serviți + {int(self.q_abandoned.sum())} au renunțat + "
            f"{int(self.q_len.sum())} la coadă"
        )

    # ------------------------------------------------------------------ operator command

    def _cmd_stand(self, c: dict) -> dict:
        """Open or close a stand, or change how many people it serves at once."""
        from .core import CommandError

        target = c.get("id")
        key = target[len("senzor-") :] if isinstance(target, str) else None
        i = self.stand_index.get(key) if key else None
        if i is None or not target.startswith("senzor-"):
            raise CommandError(f"senzor de coadă necunoscut: {target}")
        if "open" not in c and "servers" not in c:
            raise CommandError("stand: lipsește open sau servers")
        # Validate everything first: a refused command changes nothing.
        if "open" in c and not isinstance(c["open"], bool):
            raise CommandError("open: trebuie true sau false")
        servers = c.get("servers")
        if "servers" in c and (
            isinstance(servers, bool)
            or not isinstance(servers, int)
            or not 1 <= servers <= MAX_SERVERS
        ):
            raise CommandError(f"servers: între 1 și {MAX_SERVERS}")
        poi = self.stands[i]
        if "open" in c:
            self.q_open[i] = c["open"]
            self.log("info", "stand", f"{poi.name}: {'deschis' if c['open'] else 'închis'}")
        if "servers" in c:
            self.q_servers[i] = servers
            self.log("info", "stand", f"{poi.name}: servește {servers} oameni deodată")
        return {"id": target, "open": bool(self.q_open[i]), "servers": int(self.q_servers[i])}
