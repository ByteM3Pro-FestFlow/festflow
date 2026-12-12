"""Numărătoarea de la poartă: laserul numără trecerile, radarul dă sensul.

Unitatea stă pe marginea trecerii și privește de-a curmezișul ei. Un om care
trece întrerupe raza laserului (o trecere) și se mișcă pe axa x a radarului
(sensul). Fără laser, radarul numără singur: o trecere când o țintă ajunge de
pe o parte a liniei din fața unității pe cealaltă, departe de linie de ambele
părți și repede, ca un om care merge, nu ca unul care stă lângă unitate.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque

from drivers import NO_TARGET_MM, log

BREAK_MIN_S = 0.06    # raza trebuie întreruptă cel puțin atât (o singură citire e zgomot)
BREAK_OFF_S = 0.2     # ...și liberă atât ca trecerea să se încheie
DECIDE_S = 0.3        # cât mai așteptăm radarul înainte să hotărâm sensul
RADAR_SIDE_MM = 400   # doar radar: cât de departe de linie trebuie să ajungă omul, de fiecare parte,
RADAR_CROSS_S = 3.0   # ...și în cât timp; cine stă lângă unitate și se mișcă puțin nu e numărat
MATCH_MM = 700        # o țintă atât de aproape de o urmă este același om
TRACK_DROP_S = 0.8    # urmă nevăzută atât timp = dispărută
DIR_WINDOW_S = 1.5    # din câtă mișcare deducem sensul
DIR_MIN_MM = 250      # sub atât, sensul rămâne necunoscut
EDGE_MM = 200         # marja peste lățimea trecerii pentru țintele radar


class GateCounter:
    def __init__(self, cfg: dict, clock=time.monotonic, wall=time.time, on_pass=None):
        self.cfg = cfg
        self.now = clock
        self.wall = wall
        self.on_pass = on_pass or (lambda direction: None)
        self.lock = threading.RLock()
        self.laser_present = False
        self.tof_mm = NO_TARGET_MM
        self.tof_t = -1e9
        self.tracks: list[dict] = []
        self.counts = {"in": 0, "out": 0, "unknown": 0}
        self.events: deque = deque(maxlen=2000)      # (timp real, sens)
        self.seq = 0
        self.clear_live()

    def clear_live(self) -> None:
        """Uită ce e în desfășurare; totalurile rămân."""
        with self.lock:
            self.tracks = []
            self.broken_since = None
            self.last_broken = 0.0
            self.broken_mm = NO_TARGET_MM
            self.pending: list[dict] = []            # treceri care își așteaptă sensul

    def reset(self) -> None:
        with self.lock:
            self.counts = {"in": 0, "out": 0, "unknown": 0}
            self.events.clear()
            self.seq = 0
            self.clear_live()

    def _laser_fresh(self, now):
        return self.laser_present and now - self.tof_t < 0.5

    def _in_passage(self, y):
        return 0 < y <= self.cfg["gate_w"] + EDGE_MM

    def _sense(self, dx):
        """Sensul unei mișcări pe x; `gate_swap` îl inversează."""
        return "in" if (dx > 0) != bool(self.cfg["gate_swap"]) else "out"

    def _count(self, direction):
        self.counts[direction] += 1
        self.seq += 1
        self.events.append((self.wall(), direction))
        log(f"Trecere #{self.seq}: {direction}")
        self.on_pass(direction)

    # ---- radar: urme proprii, pentru că sloturile LD2450 nu sunt identități ----
    def on_radar(self, targets: list[dict]) -> None:
        with self.lock:
            now = self.now()
            self.tracks = [t for t in self.tracks if now - t["t"] <= TRACK_DROP_S]
            pairs = sorted(
                (math.hypot(tr["x"] - c["x"], tr["y"] - c["y"]), i, j)
                for i, tr in enumerate(self.tracks) for j, c in enumerate(targets))
            used_tracks, used_targets = set(), set()
            for d, i, j in pairs:
                if d > MATCH_MM or i in used_tracks or j in used_targets:
                    continue
                used_tracks.add(i)
                used_targets.add(j)
                self._advance(self.tracks[i], targets[j], now)
            for j, c in enumerate(targets):
                if j not in used_targets:
                    track = {"x": c["x"], "y": c["y"], "t": now, "side": 0, "side_t": -1e9, "hist": deque()}
                    self.tracks.append(track)
                    self._advance(track, c, now)

    def _advance(self, track, target, now):
        track["x"], track["y"], track["t"] = target["x"], target["y"], now
        track["hist"].append((now, target["x"]))
        while now - track["hist"][0][0] > DIR_WINDOW_S + 1.0:
            track["hist"].popleft()
        side = 1 if target["x"] > RADAR_SIDE_MM else -1 if target["x"] < -RADAR_SIDE_MM else 0
        if not side:
            return
        crossed = track["side"] and track["side"] != side and now - track["side_t"] <= RADAR_CROSS_S
        track["side"], track["side_t"] = side, now
        if crossed and self._in_passage(track["y"]) and not self._laser_fresh(now):
            self._count(self._sense(side))           # doar radar: linia din față

    # ---- laser: fiecare întrerupere a razei este o trecere ----
    def on_laser(self, mm: int) -> None:
        with self.lock:
            now = self.now()
            self.tof_mm, self.tof_t = mm, now
            self._update_beam(now)

    def _update_beam(self, now):
        if self._laser_fresh(now) and self.tof_mm <= self.cfg["gate_w"]:
            if self.broken_since is None:
                self.broken_since, self.broken_mm = now, self.tof_mm
            self.last_broken = now
            self.broken_mm = min(self.broken_mm, self.tof_mm)
        elif self.broken_since is not None and now - self.last_broken >= BREAK_OFF_S:
            if self.last_broken - self.broken_since >= BREAK_MIN_S - 1e-9:
                self.pending.append({"start": self.broken_since, "end": now, "mm": self.broken_mm})
            self.broken_since = None

    def _direction_for(self, p, now):
        best = None
        for t in self.tracks:
            if t["t"] < p["start"] - 0.5 or not self._in_passage(t["y"]):
                continue
            xs = [x for ts, x in t["hist"] if ts >= p["start"] - DIR_WINDOW_S]
            if len(xs) < 2 or abs(xs[-1] - xs[0]) < DIR_MIN_MM:
                continue
            off = abs(t["y"] - p["mm"])
            if best is None or off < best[0]:
                best = (off, self._sense(xs[-1] - xs[0]))
        return best[1] if best else "unknown"

    def tick(self) -> None:
        with self.lock:
            now = self.now()
            self._update_beam(now)
            while self.pending and now - self.pending[0]["end"] >= DECIDE_S:
                self._count(self._direction_for(self.pending.pop(0), now))

    # ---- ce vede aplicația ----
    def snapshot(self) -> dict:
        with self.lock:
            now, wall = self.now(), self.wall()
            minutes = [0] * 10
            for ts, _ in self.events:
                age = int((wall - ts) // 60)
                if 0 <= age < 10:
                    minutes[9 - age] += 1
            return {
                **self.counts,
                "total": sum(self.counts.values()),
                "seq": self.seq,
                "broken": self._laser_fresh(now) and self.tof_mm <= self.cfg["gate_w"],
                "minutes": minutes,
                "last": [{"at": time.strftime("%H:%M:%S", time.localtime(ts)), "dir": d}
                         for ts, d in list(self.events)[-4:]][::-1],
                "targets": [{"x": t["x"], "y": t["y"]} for t in self.tracks if now - t["t"] < 0.3],
            }
