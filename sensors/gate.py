"""Numărătoarea de la poartă: laserul vede că trece cineva, radarul spune câți și încotro.

Unitatea stă pe marginea trecerii și privește de-a curmezișul ei. Cine trece
întrerupe raza laserului și se mișcă pe axa x a radarului. O întrerupere este
cel puțin o trecere; dacă în timpul ei două sau trei urme de radar traversează
raza, sunt tot atâtea treceri, fiecare cu sensul ei (doi oameni alăturați, sau
unul care intră când altul iese). Radarul vede cel mult trei ținte: cu trei în
trecere, cifra este un minim.

Fără laser, radarul numără singur: o trecere când o țintă ajunge de pe o parte
a liniei din fața unității pe cealaltă, departe de linie de ambele părți și
repede, ca un om care merge, nu ca unul care stă lângă unitate.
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
BEAM_SIDE_MM = 150    # o urmă a traversat raza când a ajuns atât de departe de ea, pe partea cealaltă
BEAM_AFTER_S = 0.25   # traversările de până la atât după ultima întrerupere țin de aceeași trecere
PAIR_MIN_MM = 250     # două traversări simultane mai apropiate de atât sunt același om văzut de două ori
NEAR_MM = 600         # „în trecere acum”: urmele la cel mult atât de rază
SATURATED_S = 10.0    # cât rămâne semnalat că radarul a fost la limita de trei ținte
MAX_GROUP = 3         # radarul nu urmărește mai mult de trei ținte
# Șir de oameni lipiți, văzuți de radar ca o singură țintă: dacă urma parcurge mai mult de atât
# cât raza e întreruptă, în spatele ei mai trece cineva. Oprit (0) până la calibrarea pe treceri
# reale: lungimea unei treceri singure depinde de lățimea razei și de mers, iar un prag greșit
# ar număra dublu oamenii singuri. `TRAIN_STEP_MM` este lungimea adăugată de fiecare om în plus.
TRAIN_MM = 0
TRAIN_STEP_MM = 500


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
        self.events: deque = deque(maxlen=2000)      # (timp real, sens, câți au trecut împreună)
        self.seq = 0
        self.inferred = 0                            # treceri fără ambii senzori: doar laser, doar radar sau șir
        self.groups = 0                              # întreruperi cu mai mult de un om
        self.track_id = 0
        self.clear_live()

    def clear_live(self) -> None:
        """Uită ce e în desfășurare; totalurile rămân."""
        with self.lock:
            self.tracks = []
            self.crossings: deque = deque(maxlen=64)  # traversări ale razei văzute de radar
            self.broken_since = None
            self.last_broken = 0.0
            self.broken_mm = NO_TARGET_MM
            self.break_x0: dict = {}                 # unde era fiecare urmă când s-a întrerupt raza
            self.break_x1: dict = {}                 # ...și la ultima citire cu raza întreruptă
            self.pending: list[dict] = []            # întreruperi care își așteaptă numărul și sensul
            self.saturated_t = -1e9

    def reset(self) -> None:
        with self.lock:
            self.counts = {"in": 0, "out": 0, "unknown": 0}
            self.events.clear()
            self.seq = 0
            self.inferred = 0
            self.groups = 0
            self.clear_live()

    def _laser_fresh(self, now):
        return self.laser_present and now - self.tof_t < 0.5

    def _in_passage(self, y):
        return 0 < y <= self.cfg["gate_w"] + EDGE_MM

    def _sense(self, dx):
        """Sensul unei mișcări pe x; `gate_swap` îl inversează."""
        return "in" if (dx > 0) != bool(self.cfg["gate_swap"]) else "out"

    def _count(self, direction, group=1, sure=True):
        """`group`: câți au trecut în aceeași întrerupere. `sure`: laserul și radarul au văzut amândoi trecerea."""
        self.counts[direction] += 1
        self.seq += 1
        if not sure:
            self.inferred += 1
        self.events.append((self.wall(), direction, group))
        log(f"Trecere #{self.seq}: {direction}" + (f" ({group} împreună)" if group > 1 else ""))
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
                    self.track_id += 1
                    track = {"id": self.track_id, "x": c["x"], "y": c["y"], "t": now, "side": 0,
                             "side_t": -1e9, "beam": 0, "hist": deque()}
                    self.tracks.append(track)
                    self._advance(track, c, now)
            if sum(self._in_passage(c["y"]) for c in targets) >= MAX_GROUP:
                self.saturated_t = now

    def _advance(self, track, target, now):
        track["x"], track["y"], track["t"] = target["x"], target["y"], now
        track["hist"].append((now, target["x"]))
        while now - track["hist"][0][0] > DIR_WINDOW_S + 1.0:
            track["hist"].popleft()
        if self._in_passage(target["y"]):            # raza: de pe o parte a ei pe cealaltă
            beam = 1 if target["x"] > BEAM_SIDE_MM else -1 if target["x"] < -BEAM_SIDE_MM else 0
            if beam:
                if track["beam"] and track["beam"] != beam:
                    self.crossings.append({"t": now, "id": track["id"], "side": beam, "y": target["y"], "used": False})
                track["beam"] = beam
        side = 1 if target["x"] > RADAR_SIDE_MM else -1 if target["x"] < -RADAR_SIDE_MM else 0
        if not side:
            return
        crossed = track["side"] and track["side"] != side and now - track["side_t"] <= RADAR_CROSS_S
        track["side"], track["side_t"] = side, now
        if crossed and self._in_passage(track["y"]) and not self._laser_fresh(now):
            self._count(self._sense(side), sure=False)   # doar radar: linia din față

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
                self.break_x0, self.break_x1 = {}, {}
            self.last_broken = now
            self.broken_mm = min(self.broken_mm, self.tof_mm)
            for t in self.tracks:
                if self._in_passage(t["y"]):
                    self.break_x0.setdefault(t["id"], t["x"])
                    self.break_x1[t["id"]] = t["x"]
        elif self.broken_since is not None and now - self.last_broken >= BREAK_OFF_S:
            if self.last_broken - self.broken_since >= BREAK_MIN_S - 1e-9:
                travel = max((abs(x - self.break_x0[i]) for i, x in self.break_x1.items()), default=0)
                self.pending.append({"start": self.broken_since, "last": self.last_broken, "end": now,
                                     "mm": self.broken_mm, "travel": travel})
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

    def _crossers(self, p):
        """Urmele care au traversat raza în timpul întreruperii, câte una de om, cu sensul ei,
        și dacă vreo urmă a trecut de rază și s-a întors."""
        by_track: dict = {}
        for c in self.crossings:
            if not c["used"] and p["start"] - 0.1 <= c["t"] <= p["last"] + BEAM_AFTER_S:
                c["used"] = True
                by_track.setdefault(c["id"], []).append(c)
        people, turned_back = [], False
        for cs in by_track.values():
            if len(cs) % 2 == 0:                     # a trecut raza și s-a întors: nu a traversat
                turned_back = True
                continue
            c = cs[-1]
            if any(abs(c["y"] - o["y"]) < PAIR_MIN_MM and abs(c["t"] - o["t"]) < 0.15 and c["side"] == o["side"]
                   for o in people):
                continue                             # aceeași persoană, văzută ca două ținte
            people.append(c)
        return people[:MAX_GROUP], turned_back

    def _decide(self, p, now):
        people, turned_back = self._crossers(p)
        if not people and turned_back:               # radarul l-a văzut intrând în rază și întorcându-se
            log("Rază întreruptă de cineva care s-a întors: nicio trecere")
            return
        if not people:                               # radarul nu a văzut traversarea: o trecere, cu sensul cât se știe
            direction = self._direction_for(p, now)
            passes = [(direction, direction != "unknown")]
        else:
            passes = [(self._sense(c["side"]), True) for c in people]
        if TRAIN_MM and len(passes) == 1 and p["travel"] > TRAIN_MM:
            extra = min(MAX_GROUP - 1, 1 + int((p["travel"] - TRAIN_MM) // TRAIN_STEP_MM))
            passes += [(passes[0][0], False)] * extra    # șir lipit: același sens, dedus
        if len(passes) > 1:
            self.groups += 1
        for direction, sure in passes:
            self._count(direction, group=len(passes), sure=sure)

    def tick(self) -> None:
        with self.lock:
            now = self.now()
            self._update_beam(now)
            while self.pending and now - self.pending[0]["end"] >= DECIDE_S:
                self._decide(self.pending.pop(0), now)

    # ---- ce vede aplicația ----
    def snapshot(self) -> dict:
        with self.lock:
            now, wall = self.now(), self.wall()
            minutes = [0] * 10
            for ts, _, _ in self.events:
                age = int((wall - ts) // 60)
                if 0 <= age < 10:
                    minutes[9 - age] += 1
            return {
                **self.counts,
                "total": sum(self.counts.values()),
                "seq": self.seq,
                "broken": self._laser_fresh(now) and self.tof_mm <= self.cfg["gate_w"],
                "minutes": minutes,
                "last": [{"at": time.strftime("%H:%M:%S", time.localtime(ts)), "dir": d, "n": n}
                         for ts, d, n in list(self.events)[-4:]][::-1],
                "targets": [{"x": t["x"], "y": t["y"]} for t in self.tracks if now - t["t"] < 0.3],
                # câți oameni vede radarul chiar acum în dreptul razei
                "now": sum(1 for t in self.tracks
                           if now - t["t"] < 0.3 and self._in_passage(t["y"]) and abs(t["x"]) <= NEAR_MM),
                "inferred": self.inferred,           # treceri numărate fără ambii senzori
                "groups": self.groups,               # întreruperi cu doi sau trei oameni
                "saturated": now - self.saturated_t < SATURATED_S,   # trei ținte: cifra e un minim
            }
