"""The publisher against a real FestFlow API, not the fake one from `test_server.py`.

Runs only when `FESTFLOW_API_URL` is set, and only against a backend on this machine:
it empties the evening on that API (`POST /v1/simulation/reset`) and publishes the small
evening in its place, so it must never reach the shared server. Never run it on the Mac
mini, where 127.0.0.1:8000 is the demo's own API. Without the variable it is skipped.

    FESTFLOW_API_URL=http://127.0.0.1:8000 FESTFLOW_API_TOKEN=… \\
        uv run pytest tests/test_api_integration.py -v
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime

import pytest

from festflow_sim.publisher import Publisher
from test_engine import LINEUP, at, make
from test_server import wait_for

URL = os.environ.get("FESTFLOW_API_URL", "").rstrip("/")
TOKEN = os.environ.get("FESTFLOW_API_TOKEN", "")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
STOPS = ("21:00", "23:00", "02:00")
SPEED = 72.0

pytestmark = [
    pytest.mark.skipif(not URL, reason="FESTFLOW_API_URL nu este setat: testul cere un backend"),
    pytest.mark.skipif(
        bool(URL) and urllib.parse.urlsplit(URL).hostname not in LOCAL_HOSTS,
        reason="testul golește seara de pe API, deci rulează doar pe un backend local",
    ),
]


def get(path: str) -> dict:
    request = urllib.request.Request(URL + path, headers={"Authorization": f"Bearer {TOKEN}"})
    with urllib.request.urlopen(request, timeout=10.0) as response:
        return json.loads(response.read())


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def test_a_small_evening_reaches_the_api_without_rejections():
    assert TOKEN, "FESTFLOW_API_TOKEN lipsește: API-ul cere tokenul"
    e = make("seara-mica", emit=True)
    publisher = Publisher(URL, TOKEN, LINEUP.event_id, timeout=10.0, reset_remote=True)
    offered = {"devices": 0, "events": 0, "readings": 0}
    try:
        publisher.reset()  # like a fresh run in the control room: reset, clock, devices, ...
        publisher.set_clock(e.iso(), SPEED, True)
        for stop in STOPS:
            e.run_until(at(stop))
            publisher.set_clock(e.iso(), SPEED, False)  # paused here, as an operator would
            devices = e.device_manifest(e.new_devices)
            publisher.offer(devices, e.outbox, e.readings_outbox)
            offered["devices"] += len(devices)
            offered["events"] += len(e.outbox)
            offered["readings"] += len(e.readings_outbox)
            e.new_devices, e.outbox, e.readings_outbox = [], [], []
        assert wait_for(
            lambda: publisher.stats()["queued"] == 0 and publisher.clock is None, seconds=300.0
        ), f"coada nu s-a golit: {publisher.stats()}"
    finally:
        publisher.close()

    stats = publisher.stats()
    assert stats["rejected"] == 0, stats
    assert stats["errors"] == 0 and stats["last_error"] == "", stats
    assert (stats["sent_devices"], stats["sent_events"], stats["sent_readings"]) == (
        offered["devices"],
        offered["events"],
        offered["readings"],
    )
    assert offered["devices"] > 0 and offered["events"] > 0 and offered["readings"] > 0

    clock = get("/v1/clock")  # the last clock set, paused at the last stop
    assert clock["mode"] == "simulated" and clock["running"] is False, clock
    assert clock["speed"] == SPEED, clock
    assert moment(clock["now"]) == moment(e.iso()), clock

    occupancy = get(f"/v1/events/{LINEUP.event_id}/occupancy")
    assert occupancy["simulated"] is True
    assert moment(occupancy["as_of"]) == moment(e.iso())  # the figures follow that clock
    assert occupancy["zones"], "nicio zonă în ocupare"
