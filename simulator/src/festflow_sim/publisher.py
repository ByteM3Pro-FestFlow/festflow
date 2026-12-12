"""Sends what the virtual phones and sensors produce to the FestFlow API, in the same
way real phones do: batches of at most 1,000, idempotent by id, kept in a queue until
the server confirms them (`contracts/README.md`, „Ingestie”).

Network I/O runs in a worker thread, so a slow or dead API never stalls the simulation.
During a simulated network outage the phones' events stay in the queue and are sent
when the outage ends; sensor readings keep flowing, because the outage is the phones'.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path

BATCH = 1000
DEVICE_BATCH = 5000
DROP_STATUSES = {400, 404, 409, 413, 422}  # the server will never accept this batch


class Publisher:
    def __init__(
        self,
        base_url: str = "",
        token: str = "",
        event_id: str = "",
        events_out: Path | None = None,
        timeout: float = 10.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.event_id = event_id
        self.timeout = timeout
        self.enabled = bool(self.base_url)
        self.events: deque[dict] = deque()
        self.readings: deque[dict] = deque()
        self.devices: deque[dict] = deque()
        self.clock: dict | None = None
        self.phones_offline = False
        self.sent_events = 0
        self.sent_readings = 0
        self.sent_devices = 0
        self.rejected = 0
        self.errors = 0
        self.last_error = ""
        self.online = True
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False
        self._out = open(events_out, "a", encoding="utf-8") if events_out else None  # noqa: SIM115
        self._thread = None
        if self.enabled:
            self._thread = threading.Thread(target=self._run, name="publisher", daemon=True)
            self._thread.start()

    @property
    def wants_events(self) -> bool:
        return self.enabled or self._out is not None

    # ------------------------------------------------------------------ feeding

    def offer(self, devices: list[dict], events: list[dict], readings: list[dict]) -> None:
        if self._out is not None:
            for item in events:
                self._out.write(json.dumps(item, ensure_ascii=False) + "\n")
            for item in readings:
                self._out.write(json.dumps({"reading": item}, ensure_ascii=False) + "\n")
            if events or readings:
                self._out.flush()
        if not self.enabled:
            return
        with self._lock:
            self.devices.extend(devices)
            self.events.extend(events)
            self.readings.extend(readings)
        if devices or events or readings:
            self._wake.set()

    def set_clock(self, now_iso: str, speed: float, running: bool) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.clock = {
                "now": now_iso,
                "speed": min(3600.0, max(0.001, speed)),
                "running": running,
            }
        self._wake.set()

    def reset(self) -> None:
        """Forget everything queued (a new run started)."""
        with self._lock:
            self.devices.clear()
            self.events.clear()
            self.readings.clear()
            self.clock = None

    def close(self) -> None:
        self._stop = True
        self._wake.set()
        if self._out is not None:
            self._out.close()

    def stats(self) -> dict:
        return {
            "enabled": self.enabled,
            "online": self.online and not self.phones_offline,
            "phones_offline": self.phones_offline,
            "queued": len(self.events) + len(self.readings) + len(self.devices),
            "queued_events": len(self.events),
            "sent_events": self.sent_events,
            "sent_readings": self.sent_readings,
            "sent_devices": self.sent_devices,
            "rejected": self.rejected,
            "errors": self.errors,
            "last_error": self.last_error,
            "target": self.base_url,
        }

    # ------------------------------------------------------------------ sending

    def _call(self, method: str, path: str, body: dict) -> dict:
        request = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(body).encode("utf-8"),
            method=method,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"},
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            raw = response.read()
        return json.loads(raw) if raw else {}

    def _send(self, queue: deque, size: int, method: str, path: str, wrap) -> int:
        """Send one batch from the head of `queue`. The batch leaves the queue only on
        a 200, or on a status that says it will never be accepted."""
        with self._lock:
            batch = [queue[i] for i in range(min(size, len(queue)))]
        if not batch:
            return 0
        try:
            result = self._call(method, path, wrap(batch))
        except urllib.error.HTTPError as error:
            if error.code not in DROP_STATUSES:
                raise
            self.errors += 1
            self.last_error = f"{path}: HTTP {error.code}, lot aruncat"
            result = {"rejected": batch}
        with self._lock:
            for _ in batch:
                queue.popleft()
        self.rejected += len(result.get("rejected", []))
        return len(batch)

    def _run(self) -> None:
        backoff = 0.5
        while not self._stop:
            self._wake.wait(timeout=1.0)
            self._wake.clear()
            try:
                with self._lock:
                    clock, self.clock = self.clock, None
                if clock is not None:
                    try:
                        self._call("PUT", "/v1/simulation/clock", clock)
                    except Exception:
                        with self._lock:
                            self.clock = self.clock or clock
                        raise
                while not self._stop:
                    sent = self._send(
                        self.devices,
                        DEVICE_BATCH,
                        "POST",
                        "/v1/simulation/devices",
                        lambda b: {"event_id": self.event_id, "devices": b},
                    )
                    self.sent_devices += sent
                    done = self._send(
                        self.readings,
                        BATCH,
                        "POST",
                        "/v1/sensor-readings",
                        lambda b: {"readings": b},
                    )
                    self.sent_readings += done
                    sent += done
                    if not self.phones_offline:
                        done = self._send(
                            self.events,
                            BATCH,
                            "POST",
                            "/v1/location-events",
                            lambda b: {"events": b},
                        )
                        self.sent_events += done
                        sent += done
                    if not sent:
                        break
                self.online = True
                backoff = 0.5
            except Exception as error:  # network down, 401, 5xx: keep the queue, retry
                if self.online:
                    self.errors += 1
                self.last_error = str(error)[:200]
                self.online = False
                time.sleep(backoff)
                backoff = min(10.0, backoff * 2)
                self._wake.set()
