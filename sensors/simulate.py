"""Radar și laser simulate (--simulate), trecute prin aceeași logică ca cele reale."""
from __future__ import annotations

import random
import time

from drivers import NO_TARGET_MM

DT = 0.05


class GateCrowd:
    """Oameni care traversează poarta în ambele sensuri."""

    def __init__(self, cfg: dict, now: float | None = None):
        self.cfg = cfg
        self.walkers: list[dict] = []
        self.next_arrive = 0.0

    def step(self, now):
        if now >= self.next_arrive:
            to_right = random.random() < 0.65
            walker = {"x": -1700.0 if to_right else 1700.0,
                      "v": random.uniform(800, 1200) * (1 if to_right else -1),
                      "y": random.uniform(450, max(500, self.cfg["gate_w"] - 150))}
            self.walkers.append(walker)
            if self.cfg["gate_w"] >= 1000 and random.random() < 0.25:   # câte doi, umăr la umăr
                walker["y"] = random.uniform(400, 500)
                self.walkers.append({**walker, "x": walker["x"] - random.uniform(0, 250) * (1 if to_right else -1),
                                     "y": walker["y"] + random.uniform(450, 550)})
            self.next_arrive = now + random.uniform(1.8, 4.5)
        for w in self.walkers:
            w["x"] += w["v"] * DT
        self.walkers = [w for w in self.walkers if abs(w["x"]) <= 1800]
        seen = [w for w in self.walkers if abs(w["x"]) <= 1.7 * w["y"] + 200][:3]   # ±60°
        targets = [{"i": i + 1, "x": int(w["x"]), "y": int(w["y"]), "s": int(w["v"] / 10), "r": 360}
                   for i, w in enumerate(seen)]
        beam = min((w["y"] for w in self.walkers if abs(w["x"]) < 180), default=NO_TARGET_MM)
        return targets, int(beam)


class BarQueue:
    """O coadă care se formează, avansează și e servită; radarul îi mai pierde pe cei opriți."""

    GAP = 650                                   # mm between people in the queue

    def __init__(self, cfg: dict, now: float | None = None):
        self.cfg = cfg
        self.people: list[dict] = []
        now = time.monotonic() if now is None else now
        for k in range(4):
            y = cfg["spot"] * 0.6 if k == 0 else cfg["spot"] + 250 + (k - 1) * self.GAP
            self.people.append(self._new_person(y, now, standing=True))
        self.front_since, self.serve_after = now, random.uniform(8, 14)
        self.next_arrive = now + 4

    def _new_person(self, y, now, standing=False):
        return {"x": random.uniform(-250, 250), "y": y, "v": 0.0,
                "still_since": now - random.uniform(0, 4) if standing else None, "lose_after": None}

    def step(self, now):
        cfg = self.cfg
        if now > self.next_arrive and len(self.people) < 6:
            self.people.append(self._new_person(cfg["len"] - 200, now))
            self.next_arrive = now + random.uniform(6, 11)
        if self.people and now - self.front_since > self.serve_after and self.people[0]["y"] < cfg["spot"]:
            self.people.pop(0)                               # served, walks away
            self.front_since, self.serve_after = now, random.uniform(8, 14)
        for k, p in enumerate(self.people):
            target = cfg["spot"] * 0.6 if k == 0 else cfg["spot"] + 250 + (k - 1) * self.GAP
            d = target - p["y"]
            if abs(d) > 15:
                step = max(-1000 * DT, min(1000 * DT, d))   # walk at ~1 m/s
                p["y"] += step
                p["v"] = step / DT / 10                     # cm/s, negative = approaching
                p["still_since"], p["lose_after"] = None, None
            else:
                p["v"] = 0.0
                if p["still_since"] is None:
                    p["still_since"] = now
                if p["lose_after"] is None:                 # the radar loses some still people
                    p["lose_after"] = random.uniform(3, 6) if random.random() < 0.6 else 1e9
        visible = [p for p in self.people
                   if p["still_since"] is None or now - p["still_since"] < p["lose_after"]]
        targets = [{"i": i + 1, "x": int(p["x"]), "y": int(p["y"]), "s": int(round(p["v"])), "r": 360}
                   for i, p in enumerate(visible[:3])]
        nearest = min((p["y"] for p in self.people), default=NO_TARGET_MM)
        return targets, int(nearest) if nearest < 1300 else NO_TARGET_MM


def run(unit) -> None:
    """Alimentează unitatea cu scena potrivită modului ales."""
    mode, scene = None, None
    while True:
        if unit.cfg["mode"] != mode:
            mode = unit.cfg["mode"]
            scene = (GateCrowd if mode == "gate" else BarQueue)(unit.cfg)
        targets, mm = scene.step(time.monotonic())
        unit.on_radar(targets)
        unit.on_laser(mm)
        time.sleep(DT)
