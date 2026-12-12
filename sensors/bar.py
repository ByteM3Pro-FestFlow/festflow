"""Logica cozii de la bar: radarul urmărește coada, laserul vede tejgheaua."""
from __future__ import annotations

import math
import threading
import time

from drivers import NO_TARGET_MM, log

STILL_CMS = 10        # radar speed at or below this (cm/s) = standing still
SEEN_MM = 400         # radar target this close to a person's spot = the same person
FOLLOW_MM = 900       # a moving target this close, just ahead of a remembered spot = they stepped up
FRONT_ON_S = 0.4      # laser must see someone this long -> "at the counter"
FRONT_OFF_S = 1.2     # ...and see nobody this long -> they left (served)
MIN_SERVICE_S = 3.0   # shorter stops at the counter don't count as served


def dist(a: dict, b: dict) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


# =============================================================================
# Queue logic (a port of the Arduino version)
# =============================================================================
class QueueTracker:
    def __init__(self, cfg: dict, clock=time.monotonic):
        self.cfg = cfg
        self.now = clock
        self.lock = threading.RLock()
        self.cur: list[dict] = []                # radar targets in the latest frame
        self.prev: list[dict] = []
        self.held: list[dict] = []               # remembered still people
        self.held_seq = 0
        self.frames = 0
        self.last_frame = -1e9
        self.fps = 0.0
        self._fps_t, self._fps_n = clock(), 0
        self.fw = ""
        self.url = ""
        self.laser_present = False
        self.tof_mm = NO_TARGET_MM
        self.tof_t = -1e9
        self.front_busy = False
        self.front_since = 0.0
        self.raw_on_since = None
        self.last_raw_on = 0.0
        self.served = 0
        self.avg = 0.0

    # ---- helpers ----
    def _in_zone(self, x, y):
        return 0 < y <= self.cfg["len"] and abs(x) <= self.cfg["hw"]

    def _at_counter(self, y):
        return y < self.cfg["spot"] + 250

    def _tof_fresh(self, now):
        return self.laser_present and now - self.tof_t < 0.5

    def _radar_fresh(self, now):
        return self.frames > 0 and now - self.last_frame < 1.0

    # ---- sensor input ----
    def on_radar(self, targets: list[dict]) -> None:
        with self.lock:
            now = self.now()
            self.cur = targets
            self.frames += 1
            self.last_frame = now
            self._update_queue(now)
            self.prev = targets

    def on_laser(self, mm: int) -> None:
        with self.lock:
            now = self.now()
            self.tof_mm, self.tof_t = mm, now
            self._update_front(now)

    def tick(self) -> None:
        with self.lock:
            now = self.now()
            self._update_front(now)
            self._expire(now)
            if now - self._fps_t >= 1.0:
                self.fps = (self.frames - self._fps_n) / (now - self._fps_t)
                self._fps_t, self._fps_n = now, self.frames

    # ---- the counter spot (laser) ----
    def _update_front(self, now):
        raw = self._tof_fresh(now) and self.tof_mm < self.cfg["spot"]
        if raw:
            self.last_raw_on = now
            if not self.front_busy:
                if self.raw_on_since is None:
                    self.raw_on_since = now
                if now - self.raw_on_since >= FRONT_ON_S:
                    self.front_busy, self.front_since = True, self.raw_on_since
        else:
            self.raw_on_since = None
            if self.front_busy and now - self.last_raw_on >= FRONT_OFF_S:
                self.front_busy = False
                dur = self.last_raw_on - self.front_since
                if dur >= MIN_SERVICE_S:
                    self.served += 1
                    self.avg = dur if self.served == 1 else self.avg * 0.7 + dur * 0.3
                    log(f"Served #{self.served} after {dur:.1f} s at the counter")

    # ---- remembering people who stand still ----
    def _update_queue(self, now):
        cfg = self.cfg
        # 1. people the radar just lost while standing still -> remember them
        for p in self.prev:
            if not self._in_zone(p["x"], p["y"]):
                continue
            if any(dist(p, c) < SEEN_MM for c in self.cur):
                continue                                     # still seen
            still = abs(p["s"]) <= STILL_CMS
            at_edge = p["y"] > cfg["len"] - 400 or abs(p["x"]) > cfg["hw"] - 150   # walked out
            laser_covers = self.laser_present and self._at_counter(p["y"])
            if still and not at_edge and not laser_covers:
                self._add_held(p, now)
        # 2. the radar sees a remembered person again: at the spot, or moving just ahead of it
        keep = []
        for h in self.held:
            seen_again = False
            for c in self.cur:
                d = dist(h, c)
                if d < SEEN_MM or (d < FOLLOW_MM and abs(c["s"]) > STILL_CMS and c["y"] < h["y"] + 100):
                    seen_again = True
                    break
            if not seen_again:
                keep.append(h)
        self.held = keep

    def _add_held(self, p, now):
        if any(dist(h, p) < SEEN_MM for h in self.held) or len(self.held) >= 8:
            return
        self.held_seq += 1
        self.held.append({"id": f"h{self.held_seq}", "x": p["x"], "y": p["y"], "since": now})

    def _expire(self, now):
        self.held = [h for h in self.held if now - h["since"] <= self.cfg["hold"]]

    # ---- output ----
    def _people(self, now):
        out = []
        if self.front_busy:
            out.append({"id": "c", "x": 0, "y": min(self.tof_mm, self.cfg["spot"]), "st": "c"})
        if self._radar_fresh(now):
            for t in self.cur:
                if not self._in_zone(t["x"], t["y"]):
                    continue
                if self.front_busy and self._at_counter(t["y"]):
                    continue                                 # that's the person the laser sees
                out.append({"id": f"r{t['i']}", "x": t["x"], "y": t["y"],
                            "st": "m" if abs(t["s"]) > STILL_CMS else "s"})
        for h in self.held:
            if self.front_busy and self._at_counter(h["y"]):
                continue
            out.append({"id": h["id"], "x": h["x"], "y": h["y"], "st": "h"})
        return out

    def _wait(self, q, now):
        svc = self.avg if self.served else self.cfg["svc"]
        behind = q - (1 if self.front_busy else 0)
        left = svc - (now - self.front_since) if self.front_busy else 0.0
        return behind * svc + max(0.0, left)

    def snapshot(self) -> dict:
        with self.lock:
            now = self.now()
            self._update_front(now)
            self._expire(now)
            ppl = self._people(now)
            q = len(ppl)
            return {"ok": self._radar_fresh(now), "fps": round(self.fps, 1), "fw": self.fw, "ip": self.url,
                    "tof": {"ok": self._tof_fresh(now), "mm": self.tof_mm},
                    "q": q, "front": self.front_busy, "served": self.served, "avg": round(self.avg, 1),
                    "wait": round(self._wait(q, now)), "cfg": dict(self.cfg), "p": ppl}

    def set_cfg(self, updates: dict) -> None:
        with self.lock:
            for k, (lo, hi) in CFG_LIMITS.items():
                if k in updates:
                    try:
                        self.cfg[k] = max(lo, min(hi, int(float(updates[k]))))
                    except ValueError:
                        pass

    def reset(self) -> None:
        with self.lock:
            self.served, self.avg, self.held = 0, 0.0, []

