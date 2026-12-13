"""Numărătoarea de la poartă: laserul vede că trece cineva, radarul spune câți și încotro.

Unitatea stă pe marginea trecerii și privește de-a curmezișul ei. Cine trece
întrerupe raza laserului și se mișcă pe axa x a radarului. O întrerupere este
cel puțin o trecere; dacă în timpul ei două sau trei urme de radar traversează
raza, sunt tot atâtea treceri, fiecare cu sensul ei (doi oameni alăturați, sau
unul care intră când altul iese). Radarul vede cel mult trei ținte: cu trei în
trecere, cifra este un minim.

Fără laser, radarul numără singur: o trecere când o țintă ajunge de pe o parte
a liniei din fața unității pe cealaltă, departe de linie de ambele părți și
repede, ca un om care merge, nu ca unul care stă lângă unitate. Fiecare om are
urma lui, deci doi sau trei care trec împreună, în același sens sau în sensuri
opuse, sunt tot atâtea treceri.

Urmele țin minte și viteza, nu doar locul: ținta nouă se potrivește cu locul în
care ar fi ajuns urma, nu cu cel în care a fost văzută ultima dată. Altfel doi
oameni care se încrucișează își schimbă urmele între ei și niciunul nu mai
ajunge pe partea cealaltă, iar un cadru pierdut de radar rupe urma în două.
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
MATCH_MM = 700        # o țintă mai departe de atât de locul așteptat al unei urme nu este niciodată același om
MATCH_NEAR_MM = 450   # ...iar pentru o urmă văzută chiar acum, marginea e atât; crește cu timpul de când lipsește,
MATCH_GROW_MM_S = 700 # cu atât pe secundă: altfel omul din spate ar lua urma celui din față la un cadru pierdut
TRACK_DROP_S = 0.8    # urmă nevăzută atât timp = dispărută
TRACK_ALPHA = 0.5     # cât din abaterea față de locul așteptat intră în locul urmei
TRACK_BETA = 0.2      # ...și cât în viteza ei
TRACK_YOUNG = 4       # o urmă văzută de mai puține ori încă își caută viteza: o învață mai repede și se potrivește mai larg
TRACK_BETA_YOUNG = 0.5
TRACK_V_MAX = 3000    # mm/s; peste atât nu merge nimeni printr-o poartă
SURE_GAP_S = 0.25     # doar radar: o trecere e sigură dacă urma n-a lipsit mai mult de atât cât a traversat
EXIT_MIN_MM_S = 300   # doar radar: o urmă pierdută după ce a trecut de linie mergând cel puțin atât de repede a trecut
GROUP_S = 0.6         # doar radar: treceri la cel mult atât una de alta sunt oameni care trec împreună
TWIN_S = 0.15         # doar radar: două treceri în același sens, în același loc și la cel mult atât una de alta sunt una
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
        self.inferred = 0                            # treceri deduse: văzute de un singur senzor din doi, sau cu urma ruptă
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
            self.radar_passes: list[tuple] = []      # doar radar: ultimele treceri (moment, sens, distanță), pentru grupuri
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
    @staticmethod
    def _distinct(targets: list[dict]) -> list[dict]:
        """Radarul vede uneori un om de două ori: două ținte lipite sunt una, la mijloc."""
        people: list[dict] = []
        for c in targets:
            twin = next((p for p in people if math.hypot(p["x"] - c["x"], p["y"] - c["y"]) < PAIR_MIN_MM), None)
            if twin:
                twin["x"], twin["y"] = (twin["x"] + c["x"]) / 2, (twin["y"] + c["y"]) / 2
            else:
                people.append({"x": c["x"], "y": c["y"]})
        return people

    def _expected(self, track, now):
        """Unde ar fi urma acum, dacă omul a mers mai departe la fel."""
        dt = now - track["ft"]
        return track["fx"] + track["vx"] * dt, track["fy"] + track["vy"] * dt

    def _match(self, targets: list[dict], now) -> list:
        """Pentru fiecare țintă, urma ei sau None. Alege potrivirea cu suma cea mai mică a
        distanțelor până la locurile așteptate, pe toate țintele deodată: luate pe rând,
        doi oameni apropiați și-ar lua urmele unul altuia."""
        spots = [self._expected(t, now) for t in self.tracks]
        reach = [MATCH_MM if t["seen"] < TRACK_YOUNG else
                 min(MATCH_MM, MATCH_NEAR_MM + MATCH_GROW_MM_S * (now - t["t"])) for t in self.tracks]
        best: list = [float("inf"), [None] * len(targets)]

        def place(j, used, cost, chosen):
            if cost >= best[0]:
                return
            if j == len(targets):
                best[0], best[1] = cost, chosen[:]
                return
            for i, (x, y) in enumerate(spots):
                d = math.hypot(x - targets[j]["x"], y - targets[j]["y"])
                if i not in used and d <= reach[i]:
                    place(j + 1, used | {i}, cost + d, chosen + [i])
            place(j + 1, used, cost + MATCH_MM, chosen + [None])   # o urmă nouă costă cât marginea potrivirii

        place(0, frozenset(), 0.0, [])
        return best[1]

    def on_radar(self, targets: list[dict]) -> None:
        with self.lock:
            now = self.now()
            for t in self.tracks:
                if now - t["t"] > TRACK_DROP_S:
                    self._lost(t, now)
            self.tracks = [t for t in self.tracks if now - t["t"] <= TRACK_DROP_S]
            people = self._distinct(targets)
            matched = self._match(people, now)
            tracks = list(self.tracks)
            for c, i in zip(people, matched):
                if i is None:
                    self.track_id += 1
                    track = {"id": self.track_id, "x": c["x"], "y": c["y"], "t": now, "side": 0,
                             "side_t": -1e9, "beam": 0, "hist": deque(), "gap": 0.0, "seen": 1,
                             "fx": c["x"], "fy": c["y"], "ft": now, "vx": 0.0, "vy": 0.0}
                    self.tracks.append(track)
                else:
                    track = tracks[i]
                    self._follow(track, c, now)
                self._advance(track, c, now)
            if sum(self._in_passage(c["y"]) for c in targets) >= MAX_GROUP:
                self.saturated_t = now

    def _follow(self, track, target, now):
        """Mută locul și viteza urmei spre ținta nouă (filtru alfa-beta)."""
        dt = max(now - track["ft"], 1e-3)
        x, y = self._expected(track, now)
        rx, ry = target["x"] - x, target["y"] - y
        beta = TRACK_BETA_YOUNG if track["seen"] < TRACK_YOUNG else TRACK_BETA
        track["seen"] += 1
        track["fx"], track["fy"], track["ft"] = x + TRACK_ALPHA * rx, y + TRACK_ALPHA * ry, now
        track["vx"] = max(-TRACK_V_MAX, min(TRACK_V_MAX, track["vx"] + beta * rx / dt))
        track["vy"] = max(-TRACK_V_MAX, min(TRACK_V_MAX, track["vy"] + beta * ry / dt))

    def _advance(self, track, target, now):
        track["gap"] = max(track["gap"], now - track["t"])   # cât a lipsit cel mai mult de când a plecat de pe o parte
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
        # Partea liniei se judecă după locul netezit al urmei, nu după ținta de acum: ținta tremură cu
        # câțiva centimetri, iar cineva care se leagănă lângă linie ar trece astfel pragul din când în când.
        # O urmă tânără nu are încă un loc netezit de încredere; pentru ea rămâne ținta.
        x = track["fx"] if track["seen"] >= TRACK_YOUNG else target["x"]
        side = 1 if x > RADAR_SIDE_MM else -1 if x < -RADAR_SIDE_MM else 0
        if not side:
            return
        crossed = track["side"] and track["side"] != side and now - track["side_t"] <= RADAR_CROSS_S
        clean = track["gap"] <= SURE_GAP_S
        track["side"], track["side_t"], track["gap"] = side, now, 0.0
        if crossed and self._in_passage(track["y"]) and not self._laser_fresh(now):
            self._count_radar(self._sense(side), now, clean, track["fy"])   # doar radar: linia din față

    def _lost(self, track, now):
        """Doar radar: urma a dispărut. Dacă venea de pe o parte, trecuse deja de linie și mergea
        spre cealaltă, omul a ieșit din raza radarului înainte să ajungă destul de departe: a trecut.
        Se întâmplă lângă unitate, unde radarul vede o fâșie îngustă."""
        side = track["side"]
        if not side or self._laser_fresh(now) or not self._in_passage(track["y"]):
            return
        beyond = -side * track["fx"] >= BEAM_SIDE_MM and -side * track["vx"] >= EXIT_MIN_MM_S
        if beyond and track["t"] - track["side_t"] <= RADAR_CROSS_S:
            self._count_radar(self._sense(-side), now, False, track["fy"])

    def _count_radar(self, direction, now, clean, at_y):
        """O trecere văzută doar de radar. Cu laserul montat, e una pe care laserul a pierdut-o, deci
        dedusă. Fără laser, radarul este numărătoarea: dedusă e doar cea la care urma a lipsit o vreme."""
        self.radar_passes = [p for p in self.radar_passes if now - p[0] <= GROUP_S]
        if any(now - t < TWIN_S and d == direction and abs(y - at_y) < PAIR_MIN_MM for t, d, y in self.radar_passes):
            return                                   # același om, văzut de radar ca două ținte
        self.radar_passes.append((now, direction, at_y))
        together = len(self.radar_passes)
        if together == 2:
            self.groups += 1
        self._count(direction, group=together, sure=clean and not self.laser_present)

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
                "inferred": self.inferred,           # treceri deduse (vezi `_count_radar` și `_decide`)
                "groups": self.groups,               # dăți în care au trecut împreună doi sau trei oameni
                "saturated": now - self.saturated_t < SATURATED_S,   # trei ținte: cifra e un minim
            }
