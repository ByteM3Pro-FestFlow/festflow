"""Trimite trecerile de la poartă la API-ul FestFlow (`POST /v1/sensor-readings`).

Formatul și regulile sunt în contracts/: o citire cel puțin la 20 de secunde,
chiar și cu zero treceri, dar nimic când senzorul nu mai răspunde. Citirile
stau în coadă până când serverul le confirmă.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque

from drivers import log

WINDOW_S = 5          # trecerile se adună pe ferestre de atâtea secunde
HEARTBEAT_S = 14      # sub limita de 20 s din contract, cu tot cu fereastra de 5 s
BATCH_MAX = 1000


class Uplink:
    def __init__(self, url: str, token: str, sensor_id: str, virtual: bool, healthy,
                 clock=time.monotonic, wall=time.time):
        self.url = url.rstrip("/") + "/v1/sensor-readings"
        self.token = token
        self.sensor_id = sensor_id
        self.virtual = virtual
        self.healthy = healthy           # funcție: senzorul chiar numără acum?
        self.now = clock
        self.wall = wall
        self.lock = threading.Lock()
        self.counts = {"in": 0, "out": 0, "unknown": 0}
        self.queue: deque = deque(maxlen=5000)
        self.window_start = clock()
        self.last_reading = -1e9
        self.ok = None                   # None = încă nimic trimis
        self.error = ""
        self.sent = 0

    def record(self, direction: str) -> None:
        with self.lock:
            self.counts[direction] += 1

    def _reading(self, direction, count, window):
        return {
            "id": str(uuid.uuid4()),
            "sensor_id": self.sensor_id,
            "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.wall())),
            "time_basis": "wall",
            "window_seconds": max(1, round(window)),
            "count": count,
            "direction": direction,
            "virtual": self.virtual,
        }

    def flush(self) -> None:
        """Închide fereastra curentă și pune citirile în coadă."""
        healthy = self.healthy()
        with self.lock:
            now = self.now()
            window = now - self.window_start
            passed = {d: n for d, n in self.counts.items() if n}
            if passed:
                for direction, n in passed.items():
                    self.queue.append(self._reading(direction, n, window))
                self.counts = dict.fromkeys(self.counts, 0)
                self.last_reading = self.window_start = now
            elif not healthy:
                self.window_start = now          # un senzor mort nu raportează zerouri
            elif now - self.last_reading >= HEARTBEAT_S:
                self.queue.append(self._reading("unknown", 0, window))
                self.last_reading = self.window_start = now

    def send(self) -> None:
        with self.lock:
            batch = list(self.queue)[:BATCH_MAX]
        if not batch:
            return
        request = urllib.request.Request(
            self.url, data=json.dumps({"readings": batch}).encode(), method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.token}",
                     "User-Agent": "festflow-sensor/1"})
        done, error = False, ""
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                done = response.status == 200
        except urllib.error.HTTPError as e:
            done = e.code == 422                 # lotul nu poate fi citit: se aruncă
            error = f"HTTP {e.code}"
        except OSError as e:
            error = str(getattr(e, "reason", e))
        with self.lock:
            if done:
                ids = {r["id"] for r in batch}
                while self.queue and self.queue[0]["id"] in ids:
                    self.queue.popleft()
                self.sent += len(batch)
            if error and error != self.error:
                log(f"Trimitere eșuată: {error}")
            self.ok, self.error = done and not error, error

    def run(self) -> None:
        next_flush = self.now() + WINDOW_S
        while True:
            if self.now() >= next_flush:
                self.flush()
                next_flush = self.now() + WINDOW_S
            self.send()
            time.sleep(1)

    def status(self) -> dict:
        with self.lock:
            return {"ok": self.ok, "queued": len(self.queue), "sent": self.sent,
                    "error": self.error, "sensor_id": self.sensor_id}
