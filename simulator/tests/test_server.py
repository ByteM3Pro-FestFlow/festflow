"""The control room's command handling, the publisher's delivery rules and the golden
evening."""

from __future__ import annotations

import json
import math
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from festflow_sim import cli
from festflow_sim.demo_map.projection import to_local, to_wgs84
from festflow_sim.engine import CommandError
from festflow_sim.engine.core import GONE, PUPPET
from festflow_sim.publisher import Publisher
from festflow_sim.server import Client, ControlRoom
from test_engine import WORLD, at, failures, make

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


def test_hello_carries_the_points_of_interest(room):
    world = room.hello()["map"]
    pois, categories = world["pois"], world["poi_categories"]
    assert len(pois) == 177 and len({p["id"] for p in pois}) == 177
    assert [c["id"] for c in categories] == [
        "toilet",
        "food",
        "drink",
        "shop",
        "activation",
        "attraction",
        "service",
        "medical",
    ]
    assert sum(c["count"] for c in categories) == 177
    assert {c["id"]: c["count"] for c in categories}["toilet"] == 3
    assert all(c["label"] and c["count"] > 0 for c in categories)
    known = {c["id"] for c in categories}
    zone_ids = {z["id"] for z in world["zones"]} | {world["perimeter"]["id"]}
    for poi in pois:
        assert {"id", "name", "category", "x", "y", "zone_id"} <= set(poi)
        assert set(poi) <= {
            "id",
            "name",
            "category",
            "x",
            "y",
            "zone_id",
            "brand",
            "legend",
            "legend_section",
        }
        assert None not in poi.values()
        assert poi["category"] in known and poi["zone_id"] in zone_ids
        assert room.world.map.in_perimeter((poi["x"], poi["y"]))
        zone = room.world.map.zone_at((poi["x"], poi["y"]))
        assert poi["zone_id"] == (zone.id if zone else world["perimeter"]["id"])
    red_bull = [p for p in pois if p.get("brand") == "Red Bull"]
    assert len(red_bull) == 3 and all(p["category"] == "activation" for p in red_bull)
    # The detailed map changed nothing the engine walks on.
    assert (len(world["zones"]), len(world["gates"]), len(world["nodes"]), len(world["paths"])) == (
        9,
        3,
        32,
        33,
    )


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
        self.status = 200
        self.delay = 0.0
        self.in_flight = 0
        self.seen: set[str] = set()
        self.missing: set[str] = set()  # paths this API does not have yet: 404
        # Like the API: every puppet registered, its target and `sequence`.
        self.puppets: dict[str, dict] = {}
        self.puppet_reads = 0
        # The artists each phone chose in the app; a phone not here gets a 404.
        self.preferences: dict[str, list[str]] = {}
        self.preference_reads: list[str] = []
        self.preferences_status = 200
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _reply(self, payload: dict) -> None:
                reply = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

            def do_GET(self):  # noqa: N802
                if self.path.endswith("/preferences") and outer.status == 200:
                    device_id, event_id = self.path.split("/")[3], self.path.split("/")[5]
                    outer.preference_reads.append(device_id)
                    if outer.preferences_status != 200 or device_id not in outer.preferences:
                        self.send_response(
                            404 if outer.preferences_status == 200 else outer.preferences_status
                        )
                        self.end_headers()
                        return
                    self._reply(
                        {
                            "device_id": device_id,
                            "event_id": event_id,
                            "favorite_artist_ids": outer.preferences[device_id],
                        }
                    )
                    return
                if self.path != "/v1/simulation/puppets" or outer.status != 200:
                    self.send_response(404 if outer.status == 200 else outer.status)
                    self.end_headers()
                    return
                outer.puppet_reads += 1
                self._reply({"puppets": [dict(p) for p in outer.puppets.values()]})

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                outer.in_flight += 1
                time.sleep(outer.delay)
                outer.in_flight -= 1
                if self.path in outer.missing:
                    outer.missing_calls = getattr(outer, "missing_calls", 0) + 1
                    self.send_response(404)
                    self.end_headers()
                    return
                if outer.fail > 0 or outer.status != 200:
                    outer.fail = max(0, outer.fail - 1)
                    self.send_response(503 if outer.status == 200 else outer.status)
                    self.end_headers()
                    return
                outer.calls.append(
                    (self.command, self.path, body, self.headers.get("Authorization", ""))
                )
                if self.path == "/v1/simulation/reset":
                    outer.puppets.clear()
                if self.path.startswith("/v1/simulation/puppets/") and self.path.endswith("/move"):
                    outer.move(self.path.split("/")[4], body["lon"], body["lat"])
                for device in body.get("devices") or []:
                    if device.get("puppet"):
                        outer.puppets.setdefault(
                            device["device_id"],
                            {"device_id": device["device_id"], "label": "", "sequence": 0},
                        )
                items = body.get("events") or body.get("readings") or []
                ids = [i["reading_id"] if "reading_id" in i else i["id"] for i in items]
                new = [i for i in ids if i not in outer.seen]
                outer.seen.update(new)
                self._reply(
                    {"accepted": len(new), "duplicates": len(items) - len(new), "rejected": []}
                )

            do_POST = do_PUT = _handle  # noqa: N815

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def paths(self) -> list[str]:
        return [path for _, path, _, _ in self.calls]

    def move(self, device_id: str, lon: float, lat: float) -> None:
        """What `POST /v1/simulation/puppets/{device_id}/move` does."""
        puppet = self.puppets.setdefault(device_id, {"device_id": device_id, "sequence": 0})
        puppet["target"] = {"lat": lat, "lon": lon}
        puppet["sequence"] += 1

    def events_of(self, device_id: str) -> list[tuple[str, str]]:
        return [
            (ev["type"], ev["zone_id"])
            for _, p, b, _ in self.calls
            if p == "/v1/location-events"
            for ev in b["events"]
            if ev["device_id"] == device_id and ev["type"] != "location"
        ]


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


def test_restart_during_a_send_does_not_eat_the_new_run():
    """A batch of the old run is on the wire when the new run begins."""
    api = FakeApi()
    api.delay = 0.4
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=5.0)
    old = [{"id": f"old-{k}"} for k in range(1500)]
    publisher.offer([], old, [])
    assert wait_for(lambda: api.in_flight > 0)
    publisher.reset()
    new_devices = [{"device_id": f"dev-{k}"} for k in range(30)]
    new = [{"id": f"new-{k}"} for k in range(600)]
    publisher.offer(new_devices, new, [])
    api.delay = 0.0
    assert wait_for(lambda: publisher.stats()["queued"] == 0)
    publisher.close()
    delivered = [
        ev["id"] for _, p, b, _ in api.calls if p == "/v1/location-events" for ev in b["events"]
    ]
    assert [i for i in delivered if i.startswith("new-")] == [ev["id"] for ev in new]
    assert len([i for i in delivered if i.startswith("old-")]) <= 1000  # only what had left
    devices = [d for _, p, b, _ in api.calls if p == "/v1/simulation/devices" for d in b["devices"]]
    assert devices == new_devices
    assert "pop from an empty deque" not in publisher.stats()["last_error"]


@pytest.mark.parametrize("reset_remote", [False, True])
def test_a_new_run_always_starts_with_its_phones(reset_remote):
    """Whatever was on the wire at restart, the new run's events never go out before
    its devices (or before the remote reset, when that is on)."""
    api = FakeApi()
    api.delay = 0.3
    publisher = Publisher(
        api.url, "tok", "beach-please-2025", timeout=5.0, reset_remote=reset_remote
    )
    publisher.offer([{"device_id": "old-d"}], [{"id": "old-e"}], [])
    assert wait_for(lambda: api.in_flight > 0)  # the old run's devices are being sent
    publisher.reset()
    publisher.set_clock("2025-07-12T14:00:00Z", 72, True)
    publisher.offer([{"device_id": "new-d"}], [{"id": "new-e"}], [{"id": "new-r"}])
    api.delay = 0.0
    assert wait_for(lambda: publisher.stats()["queued"] == 0)
    publisher.close()

    def first(path, key, value):
        return next(
            k
            for k, (_, p, b, _) in enumerate(api.calls)
            if p == path and any(value in str(item) for item in b.get(key, []))
        )

    devices = first("/v1/simulation/devices", "devices", "new-d")
    assert devices < first("/v1/location-events", "events", "new-e")
    assert devices < first("/v1/sensor-readings", "readings", "new-r")
    assert not any("old-e" in str(b) for _, _, b, _ in api.calls)  # dropped with the old run
    paths = api.paths()
    if reset_remote:
        assert paths.index("/v1/simulation/reset") < paths.index("/v1/simulation/clock") < devices
    else:
        assert "/v1/simulation/reset" not in paths


def test_only_an_unreadable_batch_is_dropped():
    api = FakeApi()
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0)
    events = [{"id": f"e-{k}"} for k in range(5)]
    api.status = 404  # a wrong address: keep everything and keep trying
    publisher.offer([], events, [])
    assert wait_for(lambda: not publisher.stats()["online"])
    assert publisher.stats()["queued_events"] == 5 and publisher.stats()["rejected"] == 0
    api.status = 422  # the server cannot read the batch: it would never pass
    assert wait_for(lambda: publisher.stats()["queued_events"] == 0)
    assert publisher.stats()["rejected"] == 5 and api.calls == []
    publisher.close()


def test_reset_api_is_called_before_the_new_run_is_sent():
    api = FakeApi()
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0, reset_remote=True)
    publisher.reset()
    publisher.set_clock("2025-07-12T14:00:00Z", 72, False)
    publisher.offer([{"device_id": "d"}], [{"id": "e"}], [])
    assert wait_for(lambda: publisher.stats()["queued"] == 0)
    publisher.close()
    assert api.paths() == [
        "/v1/simulation/reset",
        "/v1/simulation/clock",
        "/v1/simulation/devices",
        "/v1/location-events",
    ]
    quiet = FakeApi()
    plain = Publisher(quiet.url, "tok", "beach-please-2025", timeout=2.0)
    plain.reset()
    plain.offer([], [{"id": "e"}], [])
    assert wait_for(lambda: plain.stats()["queued"] == 0)
    plain.close()
    assert "/v1/simulation/reset" not in quiet.paths()


@pytest.mark.parametrize(
    "command",
    [
        {"cmd": "clock", "running": True},
        {"cmd": "step", "seconds": 60},
        {"cmd": "restart", "scenario": "seara-mica"},
    ],
)
def test_wait_for_start_leaves_the_api_alone_until_a_run_begins(command):
    """A container that restarts by itself must not empty the evening or move its clock."""
    api = FakeApi()
    publisher = Publisher(
        api.url,
        "tok",
        "beach-please-2025",
        timeout=2.0,
        reset_remote=True,
        wait_for_start=True,
    )
    room = ControlRoom("seara-mica", publisher)
    client = object()
    room.handle(client, {"cmd": "clock", "speed": 144})
    room.handle(client, {"cmd": "clock", "running": False})
    time.sleep(1.2)  # longer than the publisher's own wake-up
    assert api.calls == []
    room.handle(client, command)
    assert wait_for(lambda: "/v1/simulation/clock" in api.paths())
    publisher.close()
    assert api.paths()[:2] == ["/v1/simulation/reset", "/v1/simulation/clock"]


# ---------------------------------------------------------------------- puppets from the panel


def seen_twice(api: FakeApi) -> bool:
    """Two reads of the puppets after now: the first one's answer has been handled."""
    reads = api.puppet_reads
    return wait_for(lambda: api.puppet_reads >= reads + 2, seconds=5.0)


def test_a_target_set_in_the_panel_moves_the_puppet_from_the_beer_garden_to_the_arena():
    api = FakeApi()
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0)
    room = ControlRoom("seara-demo", publisher, {"people": 200, "gps_noise": 0})
    client = Client(None)
    e = room.engine
    puppet = next(a for a in e.agents if a.kind == PUPPET and a.ticket)
    room.handle(client, {"cmd": "step", "seconds": 300})
    assert wait_for(lambda: ("zone_enter", "beraria") in api.events_of(puppet.device_id))
    assert seen_twice(api)
    assert room.pull_puppets() == 0  # registering it is not a move

    arena = WORLD.zone_polys[WORLD.zone_index["arena"]].centroid
    lon, lat = to_wgs84(WORLD.map.anchor, (arena.x, arena.y))
    api.move(puppet.device_id, lon, lat)  # dragged in the panel
    started = time.monotonic()
    assert wait_for(lambda: room.pull_puppets() == 1, seconds=1.0)
    assert time.monotonic() - started <= 1.0  # within a second of real time
    assert WORLD.zones[e.ZONE[puppet.id]].id == "arena"
    x, y = e.pos(puppet)
    assert math.hypot(x - arena.x, y - arena.y) < 0.01  # lat/lon back to metres

    room.handle(client, {"cmd": "step", "seconds": 300})
    assert wait_for(lambda: publisher.stats()["queued"] == 0)
    assert publisher.stats()["puppet_moves"] == 1
    publisher.close()
    assert api.events_of(puppet.device_id) == [
        ("zone_enter", "perimetru"),
        ("zone_enter", "beraria"),
        ("zone_exit", "beraria"),
        ("zone_enter", "arena"),
    ]
    assert failures(e) == []


def test_only_this_runs_puppets_move_and_a_lower_sequence_is_not_a_move():
    api = FakeApi()
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0)
    api.move("iphone-1", 28.64, 43.96)  # an iPhone driven by the Mac bridge
    api.move("p-1", 28.60, 43.90)  # an old target, left by an earlier run of this seed
    phone = {"has_ticket": True, "favorite_artist_ids": []}
    publisher.offer(
        [{"device_id": "p-1", "puppet": True, **phone}, {"device_id": "v-1", **phone}], [], []
    )
    assert wait_for(lambda: "/v1/simulation/devices" in api.paths())
    assert seen_twice(api)
    assert publisher.take_puppet_moves() == []  # the old target is only the reference

    api.move("iphone-1", 28.65, 43.97)  # not ours: ignored
    api.move("p-1", 28.64, 43.96)
    moves: list[dict] = []
    assert wait_for(lambda: moves.extend(publisher.take_puppet_moves()) or moves)
    assert moves == [{"device_id": "p-1", "lat": 43.96, "lon": 28.64, "sequence": 2}]

    # The API's evening was emptied (`/v1/simulation/reset`) and the panel moved it once.
    api.puppets["p-1"] = {"device_id": "p-1", "target": {"lat": 43.0, "lon": 28.0}, "sequence": 1}
    assert seen_twice(api)
    assert publisher.take_puppet_moves() == []
    api.move("p-1", 28.641, 43.961)  # the next drag counts again
    moves.clear()
    assert wait_for(lambda: moves.extend(publisher.take_puppet_moves()) or moves)
    assert [m["sequence"] for m in moves] == [2]

    publisher.reset()  # a new run: the old run's puppets are no longer ours
    api.move("p-1", 28.0, 43.0)
    time.sleep(0.6)
    publisher.close()
    assert publisher.take_puppet_moves() == []


def test_a_real_iphone_is_shown_and_moved_like_a_puppet_but_never_simulated():
    api = FakeApi()
    # Registered by the Mac bridge, not by the simulator.
    api.puppets["iphone-1"] = {"device_id": "iphone-1", "label": "iPhone 1", "sequence": 0}
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0)
    settings = {"people": 200, "gps_noise": 0}
    room = ControlRoom("seara-demo", publisher, settings)
    client = Client(None)
    e = room.engine
    people = room.status()["totals"]["people"]
    devices_before = int(e.APP.sum())

    def adopted() -> bool:
        room.sync_real_phones()
        return "iphone-1" in room.real_phones

    def markers() -> list:
        return [a for a in room.engine.agents if a.external and a.state != GONE]

    # adoption: the API lists it, so it is on the map, as a puppet without a simulated phone
    assert wait_for(adopted)
    room.sync_real_phones()
    marker = e.agents[room.real_phones["iphone-1"]]
    assert markers() == [marker]
    assert (marker.kind, marker.app, marker.label, marker.device_id) == (
        PUPPET,
        False,
        "iPhone 1",
        "iphone-1",
    )
    assert not e.APP[marker.id] and e.ONMAP[marker.id]
    assert e.inspect({"agent": marker.id})["role"] == "puppet"

    # dragged in the web panel: the API's target moves it here
    arena = WORLD.zone_polys[WORLD.zone_index["arena"]].centroid
    lon, lat = to_wgs84(WORLD.map.anchor, (arena.x, arena.y))
    api.move("iphone-1", lon, lat)
    assert wait_for(lambda: room.pull_puppets() == 1, seconds=2.0)
    x, y = e.pos(marker)
    assert math.hypot(x - arena.x, y - arena.y) < 0.01

    # moved in the control room: the API gets the target, for the bridge to follow
    room.handle(client, {"cmd": "puppet", "action": "move", "id": marker.id, "at": [300.0, 200.0]})
    path = "/v1/simulation/puppets/iphone-1/move"
    assert wait_for(lambda: path in api.paths())
    body = next(b for _, p, b, _ in api.calls if p == path)
    x, y = to_local(WORLD.map.anchor, body["lon"], body["lat"])
    assert math.hypot(x - 300.0, y - 200.0) < 0.01
    assert seen_twice(api)
    assert room.pull_puppets() == 0  # its own target, read back, is not a move
    assert e.pos(marker) == (300.0, 200.0)

    # only with control, and only the bridge takes it off the map
    with pytest.raises(CommandError):
        room.handle(
            Client(None, view_only=True),
            {"cmd": "puppet", "action": "move", "id": marker.id, "at": [10.0, 10.0]},
        )
    with pytest.raises(CommandError):
        room.handle(client, {"cmd": "puppet", "action": "remove", "id": marker.id})
    assert api.paths().count(path) == 1

    # the evening goes on: the simulator never registers it and sends nothing for it
    room.handle(client, {"cmd": "step", "seconds": 900})
    assert wait_for(lambda: publisher.stats()["queued"] == 0)
    registered = [
        d["device_id"]
        for _, p, b, _ in api.calls
        if p == "/v1/simulation/devices"
        for d in b["devices"]
    ]
    sent = [
        ev
        for _, p, b, _ in api.calls
        if p == "/v1/location-events"
        for ev in b["events"]
        if ev["device_id"] == "iphone-1"
    ]
    assert registered and "iphone-1" not in registered
    assert sent == []
    assert room.status()["totals"]["people"] == people
    assert int(e.APP.sum()) >= devices_before and not e.APP[marker.id]
    assert failures(e) == []

    # a new run shows it once
    room.handle(client, {"cmd": "restart", "settings": settings})
    assert wait_for(adopted)
    assert len(markers()) == 1

    # the API no longer lists it (the bridge stopped, or the evening was emptied): it goes;
    # registered again, it is back, once
    del api.puppets["iphone-1"]
    assert wait_for(lambda: not adopted())
    assert markers() == []
    api.puppets["iphone-1"] = {"device_id": "iphone-1", "label": "iPhone 1", "sequence": 0}
    assert wait_for(adopted)
    room.sync_real_phones()
    assert len(markers()) == 1
    publisher.close()


# ---------------------------------------------------------------------- a real phone on its own


def real_phone_room(api: FakeApi, **settings) -> tuple[ControlRoom, Publisher, int]:
    """A control room on the fake API, with the bridge's iPhone adopted as a marker."""
    api.puppets["iphone-1"] = {"device_id": "iphone-1", "label": "iPhone 1", "sequence": 0}
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0)
    room = ControlRoom("seara-demo", publisher, {"people": 300, "gps_noise": 0, **settings})

    def adopted() -> bool:
        room.sync_real_phones()
        return "iphone-1" in room.real_phones

    assert wait_for(adopted)
    return room, publisher, room.real_phones["iphone-1"]


def test_an_activation_notification_is_asked_of_the_api_for_a_real_phone_only():
    api = FakeApi()
    room, publisher, marker = real_phone_room(api)
    e = room.engine
    client = Client(None)
    path = "/v1/simulation/puppets/iphone-1/notify"
    notify = {"cmd": "puppet", "action": "notify", "id": marker}

    def logged() -> list[dict]:
        room.pull_notifications()
        return [entry for entry in e.log_entries if entry["kind"] == "notify"]

    # the API is asked on the publisher's thread, with the token and without a body
    replies = room.handle(client, notify)
    assert replies[0]["type"] == "ok" and replies[0]["result"] == {"id": marker}
    assert wait_for(lambda: path in api.paths())
    assert next(c for c in api.calls if c[1] == path) == ("POST", path, {}, "Bearer tok")
    assert wait_for(lambda: len(logged()) == 1)
    assert logged()[0]["level"] == "info"
    assert logged()[0]["text"] == "iPhone 1: am cerut o notificare de activare"

    # only real phones, and only with control
    puppet = room.handle(client, {"cmd": "puppet", "action": "add", "at": [300.0, 200.0]})
    visitor = next(a.id for a in e.agents if a.kind != PUPPET)
    for other in (puppet[0]["result"]["id"], visitor):
        with pytest.raises(CommandError, match="Doar telefoanele reale primesc notificări"):
            room.handle(client, {**notify, "id": other})
    with pytest.raises(CommandError, match="Doar vizualizare"):
        room.handle(Client(None, view_only=True), notify)
    time.sleep(0.5)
    assert api.paths().count(path) == 1

    # an API without the endpoint (or a phone no longer a puppet): an error in the log,
    # and the next command works
    api.missing.add(path)
    assert room.handle(client, notify)[0]["type"] == "ok"
    assert wait_for(lambda: len(logged()) == 2)
    assert logged()[1]["level"] == "error" and "404" in logged()[1]["text"]
    assert logged()[1]["text"].startswith("iPhone 1: notificarea de activare nu a plecat")
    assert "notificarea de activare" in publisher.stats()["last_error"]
    api.missing.clear()
    room.handle(client, {"cmd": "puppet", "action": "move", "id": marker, "at": [310.0, 200.0]})
    assert room.handle(client, notify)[0]["type"] == "ok"
    assert wait_for(lambda: len(logged()) == 3)
    assert logged()[2]["level"] == "info" and api.paths().count(path) == 2
    assert failures(e) == []
    publisher.close()


def test_an_activation_notification_needs_publishing():
    room = ControlRoom("seara-demo", Publisher(""), {"people": 300})
    marker = room.engine.adopt_puppet("iphone-1", "iPhone 1", 300.0, 200.0)
    with pytest.raises(CommandError, match="--publish"):
        room.handle(Client(None), {"cmd": "puppet", "action": "notify", "id": marker})
    assert room.pull_notifications() == 0


def test_a_walking_iphone_reaches_the_bridge_as_targets_and_never_as_events():
    api = FakeApi()
    room, publisher, marker = real_phone_room(api)
    e = room.engine
    room.handle(Client(None), {"cmd": "step", "seconds": 3600})
    e.autowalk(marker, True)
    handed = []
    send = publisher.move_real_phone
    publisher.move_real_phone = lambda *target: handed.append(target) or send(*target)

    # Ten minutes on the real clock at 72x, thirty looks a second like the server's loop.
    wall, tick = 0.0, 1 / 30
    while wall < 600.0:
        e.advance(72 * tick)
        room.push_autowalk(now=wall)
        wall += tick
    assert 30 < len(handed) <= 300
    # A phone standing still is not sent again: each target is a new place.
    assert all(before[1:] != after[1:] for before, after in zip(handed, handed[1:], strict=False))
    assert len(e.agents[marker].visits) >= 3  # twelve simulated hours of festival

    # Each target is where the marker was, in the API's coordinates, for the bridge.
    path = "/v1/simulation/puppets/iphone-1/move"
    assert wait_for(lambda: path in api.paths())
    assert wait_for(lambda: publisher.stats()["queued"] == 0)
    posted = [b for _, p, b, _ in api.calls if p == path]
    assert 0 < len(posted) <= len(handed)
    assert all((b["lat"], b["lon"]) in {t[1:] for t in handed} for b in posted)
    # The simulator sends the crowd's events and none for the phone, which it never registers.
    events = [ev for _, p, b, _ in api.calls if p == "/v1/location-events" for ev in b["events"]]
    devices = [d for _, p, b, _ in api.calls if p == "/v1/simulation/devices" for d in b["devices"]]
    assert events and devices
    assert not any(ev["device_id"] == "iphone-1" for ev in events)
    assert not any(d["device_id"] == "iphone-1" for d in devices)
    assert failures(e) == []
    publisher.close()


def test_its_own_target_read_back_does_not_move_the_marker_again():
    api = FakeApi()
    room, publisher, marker = real_phone_room(api)
    e = room.engine
    room.handle(Client(None), {"cmd": "step", "seconds": 3600})
    e.autowalk(marker, True)
    e.advance(120)
    assert room.push_autowalk(now=0.0) == 1
    assert room.push_autowalk(now=1.0) == 0  # not yet two real seconds
    path = "/v1/simulation/puppets/iphone-1/move"
    assert wait_for(lambda: path in api.paths())
    assert seen_twice(api)
    assert room.pull_puppets() == 0
    assert e.autowalk_info(e.agents[marker])["on"]

    # A hand in the web panel does move it, and ends the walk; that target is not sent again.
    arena = WORLD.zone_polys[WORLD.zone_index["arena"]].centroid
    lon, lat = to_wgs84(WORLD.map.anchor, (arena.x, arena.y))
    api.move("iphone-1", lon, lat)
    assert wait_for(lambda: room.pull_puppets() == 1, seconds=2.0)
    assert not e.autowalk_info(e.agents[marker])["on"]
    assert room.push_autowalk(now=10.0) == 0
    assert api.paths().count(path) == 1
    publisher.close()


def test_the_favourites_chosen_in_the_app_shape_the_walk(monkeypatch):
    monkeypatch.setattr("festflow_sim.publisher.FAVORITES_EVERY_S", 0.3)
    api = FakeApi()
    api.preferences["iphone-1"] = ["nav", "lil-tecca"]
    room, publisher, marker = real_phone_room(api)
    e = room.engine
    a = e.agents[marker]

    def favourites() -> list[str]:
        room.sync_favorites()
        return [f["artist_id"] for f in e.autowalk_info(a)["favorites"]]

    assert wait_for(lambda: favourites() == ["nav", "lil-tecca"])
    assert e.autowalk_info(a)["ticket"]
    assert set(api.preference_reads) == {"iphone-1"}
    # Changed in the app during the evening: read again, without anyone asking.
    api.preferences["iphone-1"] = ["asap-rocky"]
    assert wait_for(lambda: favourites() == ["asap-rocky"])
    # The network fails: what was known stays.
    api.preferences_status = 500
    reads = len(api.preference_reads)
    assert wait_for(lambda: len(api.preference_reads) > reads + 1)
    assert favourites() == ["asap-rocky"]
    # The API has no choices for this phone: back to the free zones.
    api.preferences_status = 200
    del api.preferences["iphone-1"]
    assert wait_for(lambda: favourites() == [])
    assert not e.autowalk_info(a)["ticket"]
    publisher.close()


@pytest.mark.parametrize("status", [404, 500])
def test_without_an_answer_about_favourites_the_phone_walks_the_promenade(status):
    api = FakeApi()
    api.preferences_status = status
    room, publisher, marker = real_phone_room(api)
    e = room.engine
    assert wait_for(lambda: api.preference_reads)
    room.handle(Client(None), {"cmd": "step", "seconds": 7200})
    room.sync_favorites()
    info = e.autowalk(marker, True)
    assert info["on"] and not info["ticket"] and info["favorites"] == []
    for _ in range(3):
        room.handle(Client(None), {"cmd": "step", "seconds": 7200})
    visited = {v[0] for v in e.agents[marker].visits}
    assert visited and not any(WORLD.zones[zi].requires_ticket for zi in visited)
    assert failures(e) == []
    publisher.close()


def test_the_control_room_starts_and_stops_a_real_phones_walk():
    room = ControlRoom("seara-demo", Publisher(), {"people": 200})
    client = Client(None)
    e = room.engine
    marker = e.adopt_puppet("iphone-1", "iPhone 1", 300.0, 200.0)
    room.real_phones["iphone-1"] = marker
    room.handle(client, {"cmd": "step", "seconds": 3600})

    # off until asked for; the inspector says so and the frame carries no flag
    seen = e.inspect({"agent": marker})
    assert seen["external"] and seen["autowalk"]["on"] is False
    assert seen["autowalk"]["stopped"] is None
    assert not e.FLAGS[marker] & 64

    reply = room.handle(client, {"cmd": "puppet", "action": "auto", "id": marker, "on": True})
    assert reply[0]["type"] == "ok" and reply[0]["result"]["id"] == marker
    assert reply[0]["result"]["autowalk"]["on"] is True
    assert e.FLAGS[marker] & 64 and e.FLAGS[marker] & 8
    room.handle(client, {"cmd": "step", "seconds": 5400})
    seen = e.inspect({"agent": marker})
    walk = seen["autowalk"]
    assert walk["on"] and walk["stops"] >= 1 and walk["activity"]
    assert seen["activity"] == walk["activity"]
    assert seen["dest"] in {walk["zone_id"], "promenade"}
    assert seen["role"] == "puppet" and seen["visits"]

    # a hand on the marker: it stays where it was put, and the inspector says why it stopped
    room.handle(client, {"cmd": "puppet", "action": "move", "id": marker, "at": [300.0, 200.0]})
    walk = e.inspect({"agent": marker})["autowalk"]
    assert walk["on"] is False and walk["stopped"] == "tras cu mouse-ul"
    assert not e.FLAGS[marker] & 64
    room.handle(client, {"cmd": "step", "seconds": 1800})
    assert e.pos(e.agents[marker]) == (300.0, 200.0)

    # on again only when asked, and off from the control room
    room.handle(client, {"cmd": "puppet", "action": "auto", "id": marker, "on": True})
    room.handle(client, {"cmd": "step", "seconds": 1800})
    assert e.pos(e.agents[marker]) != (300.0, 200.0)
    reply = room.handle(client, {"cmd": "puppet", "action": "auto", "id": marker, "on": False})
    assert reply[0]["result"]["autowalk"]["stopped"] == "oprit din camera de control"
    assert failures(e) == []


def test_the_walk_is_refused_for_anything_but_a_real_phone(room):
    client = Client(None)
    e = room.engine
    puppet = room.handle(client, {"cmd": "puppet", "action": "add", "at": [200.0, 200.0]})
    puppet_id = puppet[0]["result"]["id"]
    before = bytes(e.FLAGS)
    for command in (
        {"cmd": "puppet", "action": "auto", "id": puppet_id, "on": True},  # an ordinary puppet
        {"cmd": "puppet", "action": "auto", "id": 0, "on": True},  # a visitor
        {"cmd": "puppet", "action": "auto", "id": 10**9, "on": True},
        {"cmd": "puppet", "action": "auto", "on": True},
    ):
        with pytest.raises(CommandError):
            room.handle(client, command)
    marker = e.adopt_puppet("iphone-1", "iPhone 1", 300.0, 200.0)
    before = bytes(e.FLAGS)
    for command in (
        {"cmd": "puppet", "action": "auto", "id": marker},  # no `on`
        {"cmd": "puppet", "action": "auto", "id": marker, "on": "da"},
        {"cmd": "puppet", "action": "auto", "id": marker, "on": 1},
    ):
        with pytest.raises(CommandError):
            room.handle(client, command)
    with pytest.raises(CommandError):  # viewing only
        room.handle(
            Client(None, view_only=True),
            {"cmd": "puppet", "action": "auto", "id": marker, "on": True},
        )
    assert bytes(e.FLAGS) == before and not e.autowalk_info(e.agents[marker])["on"]
    # an ordinary puppet and a visitor carry nothing of it in the inspector
    assert e.inspect({"agent": puppet_id})["autowalk"] is None
    assert e.inspect({"agent": puppet_id})["external"] is False
    assert e.inspect({"agent": 0})["autowalk"] is None


def test_the_minimum_stop_is_a_setting_the_page_can_change(room):
    client = Client(None)
    spec = next(s for s in room.hello()["settings"] if s["key"] == "autowalk_stop_wall_s")
    assert spec["value"] == 20 and spec["live"]
    room.handle(client, {"cmd": "clock", "speed": 72})
    assert room.engine._aw_min_stop() == 20 * 72
    room.handle(client, {"cmd": "set", "key": "autowalk_stop_wall_s", "value": 30})
    assert room.engine._aw_min_stop() == 30 * 72


def test_without_publishing_the_walk_stays_on_the_simulator_map():
    room = ControlRoom("seara-demo", Publisher(), {"people": 200})
    e = room.engine
    marker = e.adopt_puppet("iphone-1", "iPhone 1", 300.0, 200.0)
    room.real_phones["iphone-1"] = marker
    room.handle(Client(None), {"cmd": "step", "seconds": 3600})
    e.autowalk(marker, True)
    there = e.pos(e.agents[marker])
    for second in range(0, 60, 2):
        e.advance(144)
        room.push_autowalk(now=float(second))
    assert e.pos(e.agents[marker]) != there
    assert room.publisher._real_out == {} and room.publisher._real_posted == {}
    room.sync_favorites()


def test_the_playback_speed_reaches_the_engine(room):
    client = Client(None)
    room.handle(client, {"cmd": "clock", "speed": 10})
    assert room.engine.playback_speed == 10
    room.handle(client, {"cmd": "restart"})
    assert room.engine.playback_speed == room.speed


# ---------------------------------------------------------------------- the demo, without clicks


def clock_puts(api: FakeApi) -> list[dict]:
    return [b for _, p, b, _ in api.calls if p == "/v1/simulation/clock"]


def test_start_and_speed_start_the_evening_without_a_click():
    api = FakeApi()
    publisher = Publisher(
        api.url, "tok", "beach-please-2025", timeout=2.0, reset_remote=True, wait_for_start=True
    )
    room = ControlRoom("seara-demo", publisher, {"people": 200})
    room.autostart(speed=36, start=True)
    assert room.running and room.speed == 36
    assert wait_for(lambda: any(b["running"] and b["speed"] == 36 for b in clock_puts(api)))
    assert api.paths()[0] == "/v1/simulation/reset"  # --wait-for-start is released at once
    publisher.close()
    still = ControlRoom("seara-mica", Publisher())
    still.autostart()
    assert not still.running and still.speed == 72
    with pytest.raises(CommandError):
        still.autostart(speed=5000, start=True)
    assert not still.running


def test_the_command_line_passes_start_and_speed(monkeypatch):
    seen = {}

    def fake_run(host, port, scenario, publisher, overrides=None, speed=None, start=False):
        seen.update(scenario=scenario, speed=speed, start=start)
        return 0

    monkeypatch.setattr("festflow_sim.server.run", fake_run)
    assert cli.main(["run", "--scenario", "seara-demo", "--start", "--speed", "10"]) == 0
    assert seen == {"scenario": "seara-demo", "speed": 10.0, "start": True}
    seen.clear()
    assert cli.main(["run", "--speed", "0"]) == 2 and seen == {}
    assert cli.main(["run"]) == 0 and seen == {
        "scenario": "seara-demo",
        "speed": None,
        "start": False,
    }


def test_the_scenario_changes_the_speed_on_the_simulated_clock_and_tells_the_api():
    api = FakeApi()
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0)
    room = ControlRoom("seara-demo", publisher, {"people": 300})
    client = Client(None)
    e = room.engine
    room.handle(client, {"cmd": "step", "seconds": 7200})
    room.handle(client, {"cmd": "step", "seconds": at("19:59") - e.t})
    assert room.speed == 72
    room.handle(client, {"cmd": "clock", "running": True, "speed": 3600})
    while e.t < at("20:00"):
        room.advance(0.25)
    assert e.t == at("20:00")  # it stops exactly at the change, then goes on slower
    assert room.speed == 10 and room.running and e.sensor_window_s == 60
    assert "Viteza 10×, din scenariu" in [x["text"] for x in e.log_entries]
    assert wait_for(lambda: any(b["speed"] == 10 and b["running"] for b in clock_puts(api)))
    room.advance(0.25)
    assert e.t == pytest.approx(at("20:00") + 2.5)

    room.handle(client, {"cmd": "clock", "running": False})
    room.handle(client, {"cmd": "step", "seconds": at("22:00") - e.t})  # over three changes
    assert room.speed == 72
    room.handle(client, {"cmd": "restart"})  # a new run follows its own plan from the start
    assert room._speed_plan[0] == (at("20:00"), 10.0)
    publisher.close()


def test_outage_holds_phone_events_exactly_and_releases_them_in_order():
    """The hold happens in simulated time, so it is exact at any playback speed."""
    e = make(people=400, app_share=1.0, emit=True)
    start, seconds = at("19:00"), 900
    e.run_until(start)
    before = len(e.outbox)
    e.command({"cmd": "incident", "kind": "network_outage", "duration_s": seconds})
    e.run_until(start + seconds - 1)
    assert len(e.outbox) == before  # nothing leaves the phones
    held = list(e.offline_queue)
    assert len(held) > 500
    assert len(e.readings_outbox) == 2 * 3 * int(e.t // 300)  # sensors keep reporting
    e.run_until(start + seconds)
    assert e.offline_queue == [] and not e.network_down
    assert e.outbox[before : before + len(held)] == held  # filled in afterwards, in order
    inside_outage = [
        ev for ev in held if e.iso(start) <= ev["occurred_at"] < e.iso(start + seconds)
    ]
    assert len(inside_outage) > 0.9 * len(held)  # the rest are visits dated at their first fix


def test_events_out_file_gets_every_event(tmp_path):
    out = tmp_path / "events.jsonl"
    publisher = Publisher(events_out=out)
    assert publisher.wants_events and not publisher.enabled
    e = make(people=100, app_share=1.0, emit=True)
    e.run_until(at("18:30"))
    devices = e.device_manifest(e.new_devices)
    publisher.offer(devices, e.outbox, e.readings_outbox)
    publisher.close()
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    # In the order a delivery pass sends them: phones, readings, events.
    assert lines == (
        [{"device": d} for d in devices] + [{"reading": r} for r in e.readings_outbox] + e.outbox
    )
    assert devices and e.readings_outbox and e.outbox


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


# ---- the control room behind the panel's proxy (/simulare) ----


def test_local_requests_need_no_pin():
    from festflow_sim.server import route

    assert route("/ws", None, "4242") == ("ws", "local")
    assert route("/ws", None, "") == ("ws", "local")
    assert route("/", None, "4242") == ("file", "index.html")
    assert route("/app.js?v=1", None, "") == ("file", "app.js")


def test_public_requests_see_the_page_and_control_it_only_with_the_operator_pin():
    from festflow_sim.server import route

    good = "altceva=1; festflow_pin=4242"
    assert route("/public/ws", good, "4242") == ("ws", "control")
    assert route("/public/index.html", good, "4242") == ("file", "index.html")
    assert route("/public/ws", None, "4242") == ("ws", "view")
    assert route("/public/ws", "festflow_pin=0000", "4242") == ("ws", "view")
    assert route("/public/", None, "4242") == ("file", "index.html")
    assert route("/public/index.html?doar-harta=1", None, "4242") == ("file", "index.html")
    assert route("/public/style.css", "festflow_pin=424", "4242") == ("file", "style.css")


def test_the_pin_form_asks_until_the_pin_is_right_then_goes_back_to_the_page():
    from festflow_sim.server import route

    assert route("/public/pin", None, "4242") == ("pin", "Introdu PIN-ul operatorului.")
    assert route("/public/pin", "festflow_pin=0000", "4242") == (
        "pin",
        "PIN greșit. Încearcă din nou.",
    )
    assert route("/public/pin", "festflow_pin=4242", "4242") == ("back", "")


def test_without_a_configured_pin_the_public_only_views():
    from festflow_sim.server import route

    assert route("/public/ws", "festflow_pin=", "") == ("ws", "view")
    assert route("/public/ws", None, "") == ("ws", "view")
    assert route("/public/index.html", "festflow_pin=", "") == ("file", "index.html")
    assert route("/public/pin", "festflow_pin=", "")[0] == "pin"


def test_a_public_path_cannot_reach_the_local_socket():
    from festflow_sim.server import route

    # The proxy always adds /public/; whatever follows is a file name, never the open socket.
    assert route("/public/../ws", None, "4242") == ("file", "../ws")
    assert route("/public/..%2Fws", "festflow_pin=4242", "4242") == ("file", "..%2Fws")
    assert route("/public//ws", None, "4242") == ("file", "ws")
    assert route("/public/ws/", None, "4242") == ("file", "ws/")


def test_a_view_only_connection_reads_everything_and_changes_nothing(room):
    from festflow_sim.server import READ_ONLY_COMMANDS, VIEW_ONLY_MESSAGE

    viewer = Client(None, view_only=True, public=True)
    assert room.hello(viewer)["view_only"] is True
    assert room.hello(viewer)["pin_control"] is False
    assert room.hello(Client(None))["view_only"] is False
    assert room.hello(Client(None, public=True))["pin_control"] is True
    assert room.status(viewer)["type"] == "status"

    before = (room.run_id, room.running, room.speed, room.engine.t, dict(room.engine.s))
    people = len(room.engine.agents)
    changing = [
        {"cmd": "clock", "running": True},
        {"cmd": "clock", "speed": 600},
        {"cmd": "step", "seconds": 60},
        {"cmd": "restart"},
        {"cmd": "set", "key": "walk_speed", "value": 2.0},
        {"cmd": "mode", "mode": "manual"},
        {"cmd": "wave", "count": 50, "gate": room.world.map.gates[0].id},
        {"cmd": "gate", "id": room.world.map.gates[0].id, "open": False},
        {"cmd": "zone", "id": "arena", "closed": True},
        {"cmd": "incident", "kind": "network_outage"},
        {"cmd": "direct", "target": {"all": True}, "action": "leave"},
        {"cmd": "puppet", "action": "add", "at": [300, 200]},
        {"cmd": "staff", "action": "add", "role": "securitate", "count": 1, "zone": "arena"},
        {"cmd": "challenge", "kind": "orice"},
        {"cmd": "o-comanda-care-nu-exista-inca"},
        {},
    ]
    for command in changing:
        with pytest.raises(CommandError) as refused:
            room.handle(viewer, command)
        assert str(refused.value) == VIEW_ONLY_MESSAGE, command
    assert (room.run_id, room.running, room.speed, room.engine.t, dict(room.engine.s)) == before
    assert len(room.engine.agents) == people

    # what a page needs to show the evening still answers
    assert {"inspect", "watch", "series", "subscribe"} == READ_ONLY_COMMANDS
    assert room.handle(viewer, {"cmd": "subscribe", "fps": 5})[0]["type"] == "ok"
    assert room.handle(viewer, {"cmd": "series"})[0]["type"] == "series"
    assert room.handle(viewer, {"cmd": "inspect", "target": {"zone": "arena"}})[0]["type"] == (
        "inspect"
    )
    assert room.handle(viewer, {"cmd": "watch", "target": {"zone": "arena"}})[0]["type"] == "ok"
    # the same command from a connection with control is applied
    assert room.handle(Client(None), {"cmd": "clock", "running": True})[0]["type"] == "ok"
    assert room.running
