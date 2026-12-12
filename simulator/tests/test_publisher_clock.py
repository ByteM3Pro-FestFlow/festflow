"""A pause or a speed change reaches the API before the next batch, even when the API is
slow and the engine keeps the queues from ever emptying."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from festflow_sim.publisher import BATCH, Publisher
from test_server import wait_for

BATCH_SECONDS = 0.3  # the slow API takes this long over every call, batches included
SLACK = 0.2  # thread scheduling and the HTTP round trip on a busy machine
CLOCK = "/v1/simulation/clock"
BATCHES = ("/v1/sensor-readings", "/v1/location-events")


class SlowApi:
    """Answers every call after `BATCH_SECONDS` and notes when each one arrived."""

    def __init__(self):
        self.arrivals: list[tuple[float, str, dict]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                outer.arrivals.append((time.monotonic(), self.path, body))
                time.sleep(BATCH_SECONDS)
                reply = b'{"accepted": 0, "duplicates": 0, "rejected": []}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

            do_POST = do_PUT = _handle  # noqa: N815

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def first_clock_after(self, moment: float, **fields) -> float | None:
        return next(
            (
                t
                for t, path, body in list(self.arrivals)
                if path == CLOCK and t >= moment and fields.items() <= body.items()
            ),
            None,
        )

    def batches_between(self, start: float, end: float) -> int:
        return sum(1 for t, path, _ in list(self.arrivals) if path in BATCHES and start < t < end)


def test_pause_and_speed_change_overtake_queues_that_never_empty():
    api = SlowApi()
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=5.0)
    publisher.set_clock("2025-07-12T18:00:00Z", 72, True)
    publisher.offer([{"device_id": "d-0"}], [], [])
    stop = threading.Event()

    def engine():  # far more than the slow API can take: the queues only grow
        n = 0
        while not stop.is_set():
            events = [{"id": f"e-{n + k}"} for k in range(200)]
            publisher.offer([], events, [{"id": f"r-{n}"}])
            n += 200
            time.sleep(0.05)

    feeder = threading.Thread(target=engine, daemon=True)
    feeder.start()
    try:
        assert wait_for(
            lambda: sum(1 for _, path, _ in list(api.arrivals) if path == BATCHES[1]) >= 2
        )
        for change in ({"running": False, "speed": 72.0}, {"running": True, "speed": 10.0}):
            assert publisher.stats()["queued_events"] > BATCH  # the queue is far from empty
            moment = time.monotonic()
            publisher.set_clock("2025-07-12T19:00:00Z", change["speed"], change["running"])

            def reached(moment=moment, change=change):
                return api.first_clock_after(moment, **change)

            assert wait_for(reached, seconds=5.0), (
                f"{change} never reached the API while the queues kept filling"
            )
            arrived = reached()
            assert arrived - moment <= BATCH_SECONDS + SLACK  # at most the batch on the wire
            assert api.batches_between(moment, arrived) <= 1  # only one already leaving
            assert publisher.stats()["queued_events"] > BATCH  # and it did not wait for them
    finally:
        stop.set()
        feeder.join()
        publisher.close()
        api.server.shutdown()

    paths = [path for _, path, _ in api.arrivals]
    assert paths[:2] == [CLOCK, "/v1/simulation/devices"]  # a fresh run keeps its order
