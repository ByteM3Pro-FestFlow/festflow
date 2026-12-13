"""Ceasul, marionetele, telefoanele virtuale, golirea serii și fluxul live."""

import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx2
import pytest
import uvicorn

from festflow import config
from festflow.services import live
from festflow.services.clock import Anchor, Clock
from tests.test_figures import EVENT, PATH, PERIMETER, Night, enter, leave, seen, stamp

ARENA = {"lat": 43.9651, "lon": 28.6421}


def moment(text):
    return datetime.fromisoformat(text)


@pytest.fixture
def night(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("23:00")
    return night


def provision(api, *devices, event_id=EVENT):
    return api.post("/v1/simulation/devices", json={"event_id": event_id, "devices": list(devices)})


def virtual(**changes):
    return {"device_id": str(uuid4()), "has_ticket": False, "favorite_artist_ids": [], **changes}


# --- Ceasul ---


def test_the_clock_is_real_until_a_simulation_starts(api):
    clock = api.get("/v1/clock").json()
    assert (clock["mode"], clock["running"], clock["speed"]) == ("real", True, 1)
    assert clock["now"] == clock["wall_now"] == clock["anchor_wall"] == clock["anchor_event"]


def test_a_running_clock_follows_the_formula_of_the_contract(api):
    start = moment("2025-07-12T15:00:00Z")
    clock = api.put(
        "/v1/simulation/clock", json={"now": "2025-07-12T15:00:00Z", "speed": 72, "running": True}
    ).json()
    assert (clock["mode"], clock["running"], clock["speed"]) == ("simulated", True, 72)
    assert abs(moment(clock["now"]) - start) <= timedelta(seconds=2)
    time.sleep(1.2)
    before = datetime.now(UTC)
    clock = api.get("/v1/clock").json()
    expected = moment(clock["anchor_event"]) + (before - moment(clock["anchor_wall"])) * 72
    # Panoul calculează singur ora, din ancoră; diferența rămâne sub o secundă reală (72 s).
    assert abs(moment(clock["now"]) - expected) < timedelta(seconds=10)
    assert timedelta(seconds=80) < moment(clock["now"]) - start < timedelta(seconds=200)


def test_a_paused_clock_stands_still(api):
    body = {"now": "2025-07-12T20:00:00Z", "speed": 72, "running": False}
    api.put("/v1/simulation/clock", json=body)
    time.sleep(1.1)
    clock = api.get("/v1/clock").json()
    assert (clock["running"], clock["now"], clock["anchor_event"]) == (
        False, "2025-07-12T20:00:00Z", "2025-07-12T20:00:00Z",
    )  # fmt: skip


@pytest.mark.parametrize("now", ["9999-12-31T23:59:57Z", "1999-12-31T23:59:59Z"])
def test_a_clock_at_the_edge_of_the_calendar_is_refused(api, now):
    body = {"now": now, "speed": 3600, "running": True}
    response = api.put("/v1/simulation/clock", json=body)
    assert (response.status_code, response.json()["code"]) == (422, "invalid")
    assert api.get("/v1/clock").json()["mode"] == "real"


@pytest.mark.parametrize("speed", [0, -1, 3601, "72", None])
def test_invalid_clock(api, speed):
    body = {"now": "2025-07-12T20:00:00Z", "speed": speed, "running": True}
    assert api.put("/v1/simulation/clock", json=body).status_code == 422


def test_wall_moments_use_the_anchor_of_their_time():
    noon = moment("2026-12-12T12:00:00Z")
    evening = moment("2025-07-12T15:00:00Z")
    clock = Clock(
        now=evening,
        wall_now=noon,
        simulated=True,
        anchors=(
            Anchor(noon, evening, 10, True),
            # După 6 minute la 10×, pauză la 16:00; apoi, la 12:10, 60×.
            Anchor(noon + timedelta(minutes=6), evening + timedelta(hours=1), 10, False),
            Anchor(noon + timedelta(minutes=10), evening + timedelta(hours=1), 60, True),
        ),
    )

    def event(minutes):
        return clock.to_event(noon + timedelta(minutes=minutes), "wall")

    assert event(-1) == noon - timedelta(minutes=1)  # înainte de simulare, ceasul era cel real
    assert event(0) == evening
    assert event(3) == evening + timedelta(minutes=30)
    assert event(8) == evening + timedelta(hours=1)
    assert event(11) == evening + timedelta(hours=2)
    assert clock.to_event(noon, "event") == noon


def test_a_real_phone_lands_in_the_simulated_evening(api, database):
    night = Night(api, None)
    # Ceasul a pornit acum 10 minute reale de la 18:00, la 10×: acum este 19:40.
    wall = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=10)
    database.execute(
        "INSERT INTO clock_anchors (wall, event, speed, running) VALUES (%s, %s, 10, true)",
        (wall, moment("2025-07-12T15:00:00Z")),
    )

    def real(event, minutes):
        at = (wall + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {**event, "time_basis": "wall", "occurred_at": at}

    device = night.phone(
        real(enter(PERIMETER, "18:00"), 1), real(enter("arena", "18:00"), 2),
        real(leave("arena", "18:00"), 5), real(seen("18:00"), 9.5), virtual=False,
    )  # fmt: skip
    stats = night.stats(device)
    assert (stats["evening"], stats["simulated"], stats["in_venue"]) == ("2025-07-12", True, True)
    # 3 minute reale la 10× sunt 30 de minute în Arena.
    assert [(zone["zone_id"], zone["seconds"]) for zone in stats["zones"]] == [("arena", 1800)]
    assert 5400 <= stats["total_seconds"] < 5460  # de la 18:10 la 19:40


# --- Telefoane virtuale și marionete ---


def test_provisioning_is_idempotent(api, database):
    phone = virtual(has_ticket=True, favorite_artist_ids=["asap-rocky", "nav"], label="iPhone 1", puppet=True)
    other = virtual()
    for _ in range(2):
        response = provision(api, phone, other)
        assert (response.status_code, response.json()) == (200, {"devices": 2})
    rows = database.execute("SELECT virtual, puppet, label FROM devices ORDER BY puppet").fetchall()
    assert rows == [(True, False, None), (True, True, "iPhone 1")]
    [(device, status)] = database.execute(
        "SELECT device_id, status FROM tickets WHERE code LIKE 'FF-SIM-%'"
    ).fetchall()
    assert (str(device), status) == (phone["device_id"], "registered")
    preferences = api.get(f"/v1/devices/{phone['device_id']}/events/{EVENT}/preferences").json()
    assert preferences["favorite_artist_ids"] == ["asap-rocky", "nav"]
    provision(api, {**phone, "has_ticket": False})
    assert database.execute("SELECT count(*) FROM tickets WHERE code LIKE 'FF-SIM-%'").fetchone() == (0,)


def test_provisioning_keeps_the_ticket_of_a_phone_that_has_one(api, database):
    night = Night(api, None)
    device = night.phone(ticket=True, virtual=False)
    provision(api, virtual(device_id=device, has_ticket=True, puppet=True, label="iPhone 1"))
    tickets = database.execute("SELECT code FROM tickets WHERE device_id IS NOT NULL").fetchall()
    assert tickets == [("FF-DEMO-0001",)]


def test_invalid_provisioning_writes_nothing(api, database):
    assert provision(api, virtual(), event_id="alt-festival").status_code == 404
    unknown = provision(api, virtual(favorite_artist_ids=["necunoscut"]))
    assert (unknown.status_code, unknown.json()["code"]) == (422, "unknown_artist")
    assert provision(api).status_code == 422
    assert provision(api, virtual(puppet="da")).status_code == 422
    assert database.execute("SELECT count(*) FROM devices").fetchone() == (0,)


def test_moving_a_puppet(api):
    puppet, phone = virtual(puppet=True, label="iPhone 1"), virtual()
    provision(api, puppet, phone)
    device = puppet["device_id"]
    waiting = {"device_id": device, "label": "iPhone 1", "sequence": 0, "notify_sequence": 0}
    assert api.get("/v1/simulation/puppets").json() == {"puppets": [waiting]}
    moved = api.post(f"/v1/simulation/puppets/{device}/move", json=ARENA)
    assert moved.json() == {**waiting, "target": ARENA, "sequence": 1}
    moved = api.post(f"/v1/simulation/puppets/{device.upper()}/move", json=ARENA)
    assert moved.json()["sequence"] == 2
    assert api.get("/v1/simulation/puppets").json() == {"puppets": [moved.json()]}
    # Doar marionetele se pot muta.
    for other in (phone["device_id"], str(uuid4())):
        assert api.post(f"/v1/simulation/puppets/{other}/move", json=ARENA).status_code == 404
    bad = api.post(f"/v1/simulation/puppets/{device}/move", json={"lat": 91, "lon": 28})
    assert bad.status_code == 422


def test_notifying_a_puppet(api):
    puppet, phone = virtual(puppet=True, label="iPhone 1"), virtual()
    provision(api, puppet, phone)
    device = puppet["device_id"]
    waiting = {"device_id": device, "label": "iPhone 1", "sequence": 0, "notify_sequence": 0}
    assert api.get("/v1/simulation/puppets").json() == {"puppets": [waiting]}
    # O marionetă care nu a fost mutată încă se poate notifica și rămâne fără țintă.
    asked = api.post(f"/v1/simulation/puppets/{device}/notify")
    assert (asked.status_code, asked.json()) == (200, {**waiting, "notify_sequence": 1})
    # O mutare nu atinge contorul de notificări.
    moved = api.post(f"/v1/simulation/puppets/{device}/move", json=ARENA)
    assert moved.json() == {**waiting, "target": ARENA, "sequence": 1, "notify_sequence": 1}
    # O notificare nu atinge nici ținta, nici contorul de mutări.
    asked = api.post(f"/v1/simulation/puppets/{device.upper()}/notify")
    assert asked.json() == {**moved.json(), "notify_sequence": 2}
    assert api.get("/v1/simulation/puppets").json() == {"puppets": [asked.json()]}
    # Înregistrarea repetată a aceleiași marionete nu pierde contorul.
    provision(api, puppet)
    assert api.get("/v1/simulation/puppets").json() == {"puppets": [asked.json()]}


def test_only_puppets_are_notified(api, database):
    phone = virtual()
    provision(api, phone)
    for other in (phone["device_id"], str(uuid4())):
        assert api.post(f"/v1/simulation/puppets/{other}/notify").status_code == 404
    assert api.post("/v1/simulation/puppets/marioneta/notify").status_code == 422
    assert database.execute("SELECT notify_sequence FROM devices").fetchall() == [(0,)]


def test_reset_forgets_the_notifications(api):
    puppet = virtual(puppet=True, label="iPhone 1")
    provision(api, puppet)
    device = puppet["device_id"]
    api.post(f"/v1/simulation/puppets/{device}/move", json=ARENA)
    for _ in range(3):
        api.post(f"/v1/simulation/puppets/{device}/notify")
    assert api.post("/v1/simulation/reset").status_code == 204
    # Golirea șterge marionetele; puntea le înregistrează din nou și pornește de la zero.
    assert api.get("/v1/simulation/puppets").json() == {"puppets": []}
    assert api.post(f"/v1/simulation/puppets/{device}/notify").status_code == 404
    provision(api, puppet)
    waiting = {"device_id": device, "label": "iPhone 1", "sequence": 0, "notify_sequence": 0}
    assert api.get("/v1/simulation/puppets").json() == {"puppets": [waiting]}


def test_notifications_at_the_same_time_are_all_counted(api):
    puppet, other = virtual(puppet=True), virtual(puppet=True)
    provision(api, puppet, other)
    device = puppet["device_id"]

    def press(index):
        if index % 5 == 0:
            return api.post(f"/v1/simulation/puppets/{device}/move", json=ARENA)
        return api.post(f"/v1/simulation/puppets/{device}/notify")

    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(press, range(50)))
    assert all(answer.status_code == 200 for answer in answers)
    # Fiecare răspuns la o notificare poartă alt număr: niciuna nu s-a pierdut.
    asked = [answer.json()["notify_sequence"] for index, answer in enumerate(answers) if index % 5]
    assert sorted(asked) == list(range(1, 41))
    counted = {item["device_id"]: item for item in api.get("/v1/simulation/puppets").json()["puppets"]}
    assert (counted[device]["notify_sequence"], counted[device]["sequence"]) == (40, 10)
    assert counted[other["device_id"]]["notify_sequence"] == 0


def test_reset_keeps_only_the_real_phones(api, database):
    night = Night(api, None)
    api.put("/v1/simulation/clock", json={"now": "2025-07-12T15:00:00Z", "speed": 1, "running": True})
    real = night.phone(enter(PERIMETER, "19:00"), ticket=True, virtual=False)
    api.put(f"/v1/devices/{real}/events/{EVENT}/preferences", json={"favorite_artist_ids": ["nav"]})
    night.phone(enter(PERIMETER, "19:00"), ticket=True)  # virtual, cu un bilet demo
    puppet = virtual(puppet=True, has_ticket=True)
    provision(api, puppet)
    api.post(f"/v1/simulation/puppets/{puppet['device_id']}/move", json=ARENA)
    api.post("/v1/sensor-readings", json={"readings": [reading()]})

    response = api.post("/v1/simulation/reset")
    assert (response.status_code, response.content) == (204, b"")
    for table in ("location_events", "sensor_readings", "puppet_targets", "clock_anchors"):
        assert database.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,), table
    assert database.execute("SELECT id::text FROM devices").fetchall() == [(real,)]
    assert database.execute("SELECT code FROM tickets WHERE status <> 'issued'").fetchall() == [("FF-DEMO-0001",)]
    assert database.execute("SELECT count(*) FROM tickets WHERE code LIKE 'FF-SIM-%'").fetchone() == (0,)
    assert database.execute("SELECT favorite_artist_ids FROM preferences").fetchall() == [(["nav"],)]
    assert api.get("/v1/clock").json()["mode"] == "real"


def test_reset_while_everyone_writes(api, database):
    phones = [virtual(has_ticket=True, favorite_artist_ids=["nav"]) for _ in range(200)]

    def write(index):
        if index % 4 == 0:
            return api.post("/v1/simulation/reset").status_code == 204
        if index % 4 == 1:
            return provision(api, *phones[index:], *phones[:index]).status_code == 200
        events = [
            {"id": str(uuid4()), "device_id": phone["device_id"], "time_basis": "event", **enter("arena", "22:00")}
            for phone in phones
        ]
        # Telefoanele șterse între timp se refuză; lotul nu eșuează.
        return api.post("/v1/location-events", json={"events": events}).status_code == 200

    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(write, range(60)))


# --- Citirile senzorilor ---


def reading(**changes):
    return {
        "id": str(uuid4()), "sensor_id": "senzor-poarta-vest", "measured_at": "2025-07-12T18:15:00Z",
        "time_basis": "event", "window_seconds": 300, "count": 42, "direction": "in", "virtual": True,
        **changes,
    }  # fmt: skip


def test_sensor_readings(api, database):
    good = reading()
    stranger = reading(sensor_id="senzor-necunoscut")
    bad = [reading(count=-1), reading(window_seconds=0), reading(direction="sus"), reading(extra=1)]
    batch = {"readings": [good, good, stranger, *bad]}
    result = api.post("/v1/sensor-readings", json=batch).json()
    assert (result["accepted"], result["duplicates"]) == (1, 1)
    assert result["rejected"] == [
        *({"id": item["id"], "reason": "invalid"} for item in bad),
        {"id": stranger["id"], "reason": "unknown_sensor"},
    ]
    assert api.post("/v1/sensor-readings", json={"readings": [good]}).json()["duplicates"] == 1
    assert database.execute("SELECT sensor_id, count, direction FROM sensor_readings").fetchall() == [
        ("senzor-poarta-vest", 42, "in")
    ]


# --- Fluxul live ---


class Stream:
    """Citește fluxul mesaj cu mesaj, fără să aștepte secunda reală dintre ele."""

    def __init__(self, api, monkeypatch):
        monkeypatch.setattr(live, "TICK_SECONDS", 0.0)
        self.api = api
        self.messages = live.messages(api.app.state.live, EVENT)

    def until(self, name, limit=30):
        """Primul mesaj cu numele dat și numele celor de dinaintea lui."""
        passed = []
        for _ in range(limit):
            event, data, *_ = self.api.portal.call(self.messages.__anext__).split("\n")
            found = event.removeprefix("event: ")
            if found == name:
                return json.loads(data.removeprefix("data: ")), passed
            passed.append(found)
        raise AssertionError(f"{name} nu a venit; au trecut {passed}")

    def names(self, number):
        return [
            self.api.portal.call(self.messages.__anext__).split("\n")[0].removeprefix("event: ")
            for _ in range(number)
        ]


def inside(zone, **options):
    return [enter(PERIMETER, "22:00"), enter(zone, "22:10"), seen("22:55")]


def test_stream_starts_with_the_full_state(night, monkeypatch):
    night.phones(12, *inside("arena"), ticket=True)
    night.phones(11, *inside("beraria"))
    stream = Stream(night.api, monkeypatch)
    clock, before = stream.until("clock")
    assert (before, clock["mode"]) == ([], "real")
    positions, _ = stream.until("positions")
    assert positions["as_of"] == stamp("23:00")
    assert len(positions["dots"]) == 23
    dot = positions["dots"][0]
    assert set(dot) == {"dot_id", "lat", "lon", "audience", "virtual"}
    assert (dot["lat"], dot["lon"]) == (43.9651, 28.6421)
    occupancy, _ = stream.until("occupancy")
    assert occupancy == night.get(f"{PATH}/occupancy")
    sensors, _ = stream.until("sensors")
    assert sensors == night.get(f"{PATH}/sensors")
    # Cât nu se schimbă nimic, vin doar pozițiile, după prima anunțare a agregatelor.
    assert stream.names(4) == ["aggregates_updated", "positions", "positions", "positions"]


def test_dots_have_no_identity_and_puppets_do(night, monkeypatch):
    device = night.phone(*inside("arena"))
    puppet = virtual(puppet=True, label="iPhone 1")
    provision(night.api, puppet)
    night.send(puppet["device_id"], *inside("arena"))
    streams = [Stream(night.api, monkeypatch).until("positions")[0] for _ in range(2)]
    ids = [{dot["dot_id"] for dot in positions["dots"]} for positions in streams]
    assert len(ids[0]) == 2 and not ids[0] & ids[1]
    assert device not in json.dumps(streams)
    named = [dot["puppet_device_id"] for dot in streams[0]["dots"] if "puppet_device_id" in dot]
    assert named == [puppet["device_id"]]


def test_positions_skip_imprecise_points_and_people_outside(night, monkeypatch):
    blurry = seen("22:58")
    blurry["position"] = {"lat": 43.0, "lon": 28.0, "accuracy_m": 51}
    night.phone(*inside("arena"), blurry)
    night.phone(*inside("arena"), leave("arena", "22:57"), leave(PERIMETER, "22:57"))
    positions, _ = Stream(night.api, monkeypatch).until("positions")
    assert [(dot["lat"], dot["lon"]) for dot in positions["dots"]] == [(43.9651, 28.6421)]


def test_zone_activity(night, monkeypatch):
    movers = night.phones(12, *inside("beraria"))
    late = night.phones(3, enter(PERIMETER, "22:00"), seen("22:55"))
    puppet = virtual(puppet=True, label="iPhone 1")
    provision(night.api, puppet)
    night.send(puppet["device_id"], *inside("beraria"))
    stream = Stream(night.api, monkeypatch)
    stream.until("aggregates_updated")

    # 12 telefoane trec din Berărie în Arena, odată cu marioneta; 3 intră în Berărie.
    for device in [*movers, puppet["device_id"]]:
        night.send(device, leave("beraria", "22:56"), enter("arena", "22:56"))
    for device in late:
        night.send(device, enter("beraria", "22:57"))
    activity, _ = stream.until("zone_activity")
    assert activity["as_of"] == stamp("23:00")
    assert activity["zones"] == [
        {"zone_id": "arena", "entered": {"hidden": False, "value": 13}, "left": {"hidden": False, "value": 0}},
        {"zone_id": "beraria", "entered": {"hidden": True}, "left": {"hidden": False, "value": 13}},
    ]
    assert activity["puppets"] == [
        {"device_id": puppet["device_id"], "label": "iPhone 1", "from_zone_id": "beraria", "to_zone_id": "arena"}
    ]
    # Nimic din mesaj nu arată care vizitator s-a mutat.
    assert not any(device in json.dumps(activity) for device in [*movers, *late])
    # Marioneta iese pe promenadă.
    night.send(puppet["device_id"], leave("arena", "22:58"))
    activity, _ = stream.until("zone_activity")
    assert activity["puppets"] == [
        {"device_id": puppet["device_id"], "label": "iPhone 1", "from_zone_id": "arena"}
    ]
    assert activity["zones"] == [
        {"zone_id": "arena", "entered": {"hidden": False, "value": 0}, "left": {"hidden": True}}
    ]


def test_several_panels_share_one_reading(night, monkeypatch):
    hub = night.api.app.state.live
    loads = 0
    original = live.figures.load_snapshot

    async def counted(*arguments):
        nonlocal loads
        loads += 1
        return await original(*arguments)

    monkeypatch.setattr(live.figures, "load_snapshot", counted)

    async def together():
        return await asyncio.gather(*(hub.frame(EVENT) for _ in range(5)))

    frames = night.api.portal.call(together)
    assert loads == 1 and all(frame is frames[0] for frame in frames)


def test_a_slow_reading_is_still_shared(night, monkeypatch):
    hub = night.api.app.state.live
    original, loads = live.figures.load_snapshot, 0

    async def slow(*arguments):
        nonlocal loads
        loads += 1
        await asyncio.sleep(0.3)
        return await original(*arguments)

    monkeypatch.setattr(live.figures, "load_snapshot", slow)
    monkeypatch.setattr(live, "TICK_SECONDS", 0.25)

    async def together():
        await asyncio.gather(*(hub.frame(EVENT) for _ in range(6)))

    night.api.portal.call(together)
    assert loads == 1


def test_aggregates_are_announced_while_the_clock_is_paused(night, monkeypatch):
    monkeypatch.setattr(live, "AGGREGATES_SECONDS", 0.0)
    night.phone(*inside("beraria"))
    stream = Stream(night.api, monkeypatch)
    stream.until("aggregates_updated")
    assert set(stream.names(4)) == {"positions"}
    # O vizită încheiată demult nu schimbă ocuparea, dar schimbă timpul petrecut.
    night.phone(enter(PERIMETER, "19:00"), enter("arena", "19:00"), leave("arena", "20:00"), leave(PERIMETER, "20:00"))
    updated, passed = stream.until("aggregates_updated")
    assert updated["topics"] == ["dwell", "arrivals", "visitor_split", "forecast", "data_quality"]
    assert "occupancy" not in passed


def test_stream_over_http(night, seeded_database):
    """Pe un server adevărat: antetele, 404 înainte de flux și închiderea de către client."""
    app = night.api.app
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_config=None, lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    # Motorul bazei de date aparține buclei clientului de test, deci serverul primește unul al lui.
    from sqlalchemy.ext.asyncio import create_async_engine

    previous = app.state.engine, app.state.live
    app.state.engine = create_async_engine(seeded_database)
    app.state.live = live.LiveHub(app.state.engine)
    try:
        thread.start()
        while not server.started:
            time.sleep(0.01)
        base = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
        headers = {"Authorization": f"Bearer {config.API_TOKEN}"}
        assert httpx2.get(f"{base}{PATH}/live").status_code == 401
        assert httpx2.get(f"{base}/v1/events/alt/live", headers=headers).status_code == 404
        with httpx2.stream("GET", f"{base}{PATH}/live", headers=headers) as response:
            assert response.headers["content-type"].startswith("text/event-stream")
            assert response.headers["x-accel-buffering"] == "no"
            lines = response.iter_lines()
            assert next(lines) == "event: clock"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        app.state.engine, app.state.live = previous
    assert not thread.is_alive()
