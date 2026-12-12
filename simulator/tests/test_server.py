"""The control room's command handling, the publisher's delivery rules and the golden
evening."""

from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from festflow_sim.engine import CommandError
from festflow_sim.publisher import Publisher
from festflow_sim.server import Client, ControlRoom
from test_engine import at, failures, make

GOLDEN = Path(__file__).parent / "golden" / "seara-mica.json"


@pytest.fixture
def room() -> ControlRoom:
    return ControlRoom("seara-mica", Publisher())


def test_hello_and_status_have_the_protocol_fields(room):
    hello = room.hello()
    assert hello["protocol"] == 1 and hello["run_id"] == 1 and hello["scenario"] == "seara-mica"
    assert {s["id"] for s in hello["scenarios"]} >= {"seara-demo", "seara-mica", "teren-gol"}
    assert len(hello["map"]["zones"]) == 9 and len(hello["map"]["paths"]) == 33
    assert [z["index"] for z in hello["map"]["zones"]] == list(range(9))
    assert len(hello["lineup"]) == 12 and hello["lineup"][0]["start_t"] == 3600
    assert all(
        {"key", "label", "group", "type", "live", "value"} <= set(s) for s in hello["settings"]
    )
    status = room.status(Client(None))
    assert set(status) >= {
        "type",
        "run_id",
        "t",
        "clock",
        "mode",
        "totals",
        "zones",
        "promenade",
        "gates",
        "paths",
        "now_playing",
        "next_up",
        "incidents",
        "publisher",
        "events",
        "consistency",
        "watch",
    }
    assert status["clock"] == {
        "running": False,
        "speed": 72.0,
        "effective_speed": 0.0,
        "iso": "2025-07-12T14:00:00Z",
        "local": "17:00",
        "finished": False,
    }
    json.dumps(hello), json.dumps(status)  # plain JSON all the way down


def test_clock_step_watch_series_and_subscribe(room):
    client = Client(None)
    assert room.handle(client, {"cmd": "clock", "running": True, "speed": 720, "req": 1}) == [
        {"type": "ok", "req": 1, "result": {"running": True, "speed": 720.0}}
    ]
    room.advance(1.0)  # one real second at 720×, within the per-tick compute budget
    assert 0 < room.engine.t <= 720
    with pytest.raises(CommandError):
        room.handle(client, {"cmd": "step", "seconds": 60})  # only while paused
    room.handle(client, {"cmd": "clock", "running": False})
    t = room.engine.t
    room.handle(client, {"cmd": "step", "seconds": 600})
    assert room.engine.t == t + 600
    room.handle(client, {"cmd": "watch", "target": {"zone": "arena"}})
    assert room.status(client)["watch"]["kind"] == "zone"
    room.handle(client, {"cmd": "watch", "target": None})
    assert room.status(client)["watch"] is None
    series = room.handle(client, {"cmd": "series", "keys": ["inside", "zone:arena"], "req": 5})[0]
    assert series["req"] == 5 and set(series["data"]) == {"inside", "zone:arena"}
    assert len(series["data"]["inside"]) == int(room.engine.t // 60)
    room.handle(client, {"cmd": "subscribe", "fps": 30, "reported": True})
    assert (client.fps, client.reported) == (30.0, True)
    for bad in (
        {"cmd": "clock", "speed": 0},
        {"cmd": "step", "seconds": -1},
        {"cmd": "subscribe", "fps": 500},
        {"cmd": "watch", "target": {"zone": "x"}},
    ):
        with pytest.raises(CommandError):
            room.handle(client, bad)


def test_restart_starts_a_fresh_paused_run_with_new_settings(room):
    client = Client(None)
    room.handle(client, {"cmd": "clock", "running": True})
    room.handle(client, {"cmd": "wave", "count": 50, "gate": "poarta-vest"})
    replies = room.handle(
        client,
        {"cmd": "restart", "scenario": "teren-gol", "settings": {"staff_gate": 4, "seed": 7}},
    )
    hello = replies[1]["_broadcast"]
    assert hello["type"] == "hello" and hello["run_id"] == 2 and hello["scenario"] == "teren-gol"
    assert room.engine.t == 0 and not room.running and room.engine.n_people == 0
    assert room.engine.s["staff_gate"] == 4 and room.engine.s["seed"] == 7
    with pytest.raises(CommandError):
        room.handle(client, {"cmd": "restart", "scenario": "nu-exista"})
    with pytest.raises(CommandError):
        room.handle(client, {"cmd": "restart", "settings": {"people": -5}})
    assert room.run_id == 2  # a refused restart leaves the run alone


def test_sensor_window_follows_the_speed(room):
    client = Client(None)
    for speed, window in ((72, 300), (10, 60), (1, 10), (0.1, 1), (720, 300)):
        room.handle(client, {"cmd": "clock", "speed": speed})
        assert room.engine.sensor_window_s == window
        assert window / speed <= 20 or window == 1  # a reading at least every 20 real seconds


# ---------------------------------------------------------------------- publisher


class FakeApi:
    def __init__(self):
        self.calls: list[tuple[str, str, dict, str]] = []
        self.fail = 0
        self.seen: set[str] = set()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if outer.fail > 0:
                    outer.fail -= 1
                    self.send_response(503)
                    self.end_headers()
                    return
                outer.calls.append(
                    (self.command, self.path, body, self.headers.get("Authorization", ""))
                )
                items = body.get("events") or body.get("readings") or []
                new = [i["id"] for i in items if i["id"] not in outer.seen]
                outer.seen.update(new)
                reply = json.dumps(
                    {"accepted": len(new), "duplicates": len(items) - len(new), "rejected": []}
                ).encode()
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

    def paths(self) -> list[str]:
        return [path for _, path, _, _ in self.calls]


def wait_for(condition, seconds=15.0):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


def test_publisher_delivers_everything_once_in_batches_through_failures():
    api = FakeApi()
    publisher = Publisher(api.url, "tok-test", "beach-please-2025", timeout=2.0)
    e = make(people=400, app_share=1.0, emit=True)
    publisher.set_clock(e.iso(), 72, True)
    e.run_until(at("19:30"))
    devices = e.device_manifest(e.new_devices)
    events, readings = e.outbox, e.readings_outbox
    assert len(events) > 2500 and len(devices) == 400
    api.fail = 3  # the API is down for the first three calls
    publisher.offer(devices, events, readings)
    assert wait_for(lambda: publisher.stats()["queued"] == 0)
    publisher.close()

    assert all(auth == "Bearer tok-test" for _, _, _, auth in api.calls)
    paths = api.paths()
    assert paths[0] == "/v1/simulation/clock" and api.calls[0][0] == "PUT"
    first_events = paths.index("/v1/location-events")
    assert "/v1/simulation/devices" in paths[:first_events]  # phones exist before their events
    sent_devices = [
        d for _, p, b, _ in api.calls if p == "/v1/simulation/devices" for d in b["devices"]
    ]
    assert sent_devices == devices
    assert all(
        b["event_id"] == "beach-please-2025"
        for _, p, b, _ in api.calls
        if p == "/v1/simulation/devices"
    )
    batches = [b["events"] for _, p, b, _ in api.calls if p == "/v1/location-events"]
    assert all(1 <= len(batch) <= 1000 for batch in batches)
    assert [ev for batch in batches for ev in batch] == events  # complete and in order
    sent_readings = [
        r for _, p, b, _ in api.calls if p == "/v1/sensor-readings" for r in b["readings"]
    ]
    assert sent_readings == readings
    stats = publisher.stats()
    assert (stats["sent_events"], stats["sent_readings"], stats["sent_devices"]) == (
        len(events),
        len(readings),
        400,
    )
    assert stats["errors"] >= 1 and stats["online"]


def test_phone_outage_holds_events_but_not_sensor_readings():
    api = FakeApi()
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0)
    e = make(people=300, app_share=1.0, emit=True)
    e.run_until(at("19:00"))
    publisher.phones_offline = True
    publisher.offer(e.device_manifest(e.new_devices), e.outbox, e.readings_outbox)
    assert wait_for(lambda: publisher.stats()["sent_readings"] == len(e.readings_outbox))
    time.sleep(0.3)
    assert "/v1/location-events" not in api.paths()
    assert publisher.stats()["queued_events"] == len(e.outbox)
    assert not publisher.stats()["online"]
    publisher.phones_offline = False
    publisher.offer([], [], [])
    publisher._wake.set()
    assert wait_for(lambda: publisher.stats()["queued_events"] == 0)
    publisher.close()
    delivered = [
        ev["id"] for _, p, b, _ in api.calls if p == "/v1/location-events" for ev in b["events"]
    ]
    assert delivered == [ev["id"] for ev in e.outbox]  # filled in afterwards, nothing lost


def test_events_out_file_gets_every_event(tmp_path):
    out = tmp_path / "events.jsonl"
    publisher = Publisher(events_out=out)
    assert publisher.wants_events and not publisher.enabled
    e = make(people=100, app_share=1.0, emit=True)
    e.run_until(at("18:30"))
    publisher.offer([], e.outbox, e.readings_outbox)
    publisher.close()
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == len(e.outbox) + len(e.readings_outbox)
    assert lines[0] == e.outbox[0]


# ---------------------------------------------------------------------- golden evening


def golden_figures() -> dict:
    """The fixed small evening, reduced to figures a person can read in a diff."""
    e = make("seara-mica")
    figures: dict = {"scenario": "seara-mica", "seed": e.s["seed"], "moments": {}}
    for moment in ("19:00", "21:00", "23:00", "00:30", "02:00", "04:00", "06:30"):
        e.run_until(at(moment))
        assert failures(e) == []
        status = e.status()
        totals = status["totals"]
        figures["moments"][moment] = {
            "approaching": totals["approaching"],
            "inside": totals["inside"],
            "ticket_inside": totals["ticket_inside"],
            "departed": totals["departed"],
            "zones": {z["id"]: z["people"] for z in status["zones"]},
            "phone_devices": {z["id"]: z["phone_devices"] for z in status["zones"]},
            "gates_in": {g["id"]: g["in_total"] for g in status["gates"]},
        }
    figures["events"] = dict(e.ev_counts)
    figures["no_show"] = e.no_show
    return figures


def test_golden_evening():
    """The fixed evening gives the same figures run after run. If the engine's behaviour
    changes on purpose, regenerate with FESTFLOW_UPDATE_GOLDEN=1 and review the diff."""
    figures = golden_figures()
    if os.environ.get("FESTFLOW_UPDATE_GOLDEN"):
        GOLDEN.write_text(
            json.dumps(figures, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    assert figures == json.loads(GOLDEN.read_text(encoding="utf-8"))
