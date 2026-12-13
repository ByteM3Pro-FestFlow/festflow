import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest

from tests.conftest import REPO

EXAMPLES = REPO / "contracts/examples"
DEVICE = "3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10"


def event(**changes):
    return {
        "id": str(uuid4()),
        "device_id": DEVICE,
        "type": "zone_enter",
        "occurred_at": "2025-07-12T18:12:00Z",
        "time_basis": "event",
        "zone_id": "arena",
        **changes,
    }


def point(**changes):
    values = event(type="location", position={"lat": 43.9651, "lon": 28.6421, "accuracy_m": 9})
    del values["zone_id"]
    return {**values, **changes}


def approach(**changes):
    values = event(type="approach", distance_m=15000, eta_seconds=1200)
    del values["zone_id"]
    return {**values, **changes}


@pytest.fixture
def send(api):
    api.put(f"/v1/devices/{DEVICE}", json={"virtual": True})

    def send(*events):
        response = api.post("/v1/location-events", json={"events": list(events)})
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["accepted"] + result["duplicates"] + len(result["rejected"]) == len(events)
        return result

    return send


def count(database):
    return database.execute("SELECT count(*) FROM location_events").fetchone()[0]


def test_every_kind_of_event_is_stored_as_sent(send, database):
    enter, location = event(position={"lat": 43.9, "lon": 28.6, "accuracy_m": 70}), point()
    on_the_way = approach(time_basis="wall")
    result = send(enter, location, on_the_way, event(type="zone_exit", zone_id="perimetru"))
    assert result == {"accepted": 4, "duplicates": 0, "rejected": []}
    rows = database.execute(
        "SELECT id::text, type, to_char(occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS'), "
        "time_basis, zone_id, ST_Y(position), ST_X(position), accuracy_m, distance_m, eta_seconds "
        "FROM location_events"
    ).fetchall()
    stored = {row[0]: row[1:] for row in rows}
    moment = "2025-07-12 18:12:00"
    assert stored[enter["id"]] == (
        "zone_enter", moment, "event", "arena", 43.9, 28.6, 70, None, None,
    )  # fmt: skip
    assert stored[location["id"]] == (
        "location", moment, "event", None, 43.9651, 28.6421, 9, None, None,
    )  # fmt: skip
    assert stored[on_the_way["id"]] == (
        "approach", moment, "wall", None, None, None, None, 15000, 1200,
    )  # fmt: skip


def test_the_same_batch_twice_is_written_once(send, database):
    batch = [event(), point(), approach()]
    assert send(*batch) == {"accepted": 3, "duplicates": 0, "rejected": []}
    assert send(*batch) == {"accepted": 0, "duplicates": 3, "rejected": []}
    extra = point()
    assert send(*batch, extra) == {"accepted": 1, "duplicates": 3, "rejected": []}
    assert count(database) == 4


def test_duplicate_inside_one_batch_ignores_letter_case(send, database):
    first = event()
    result = send(first, {**first, "id": first["id"].upper()})
    assert result == {"accepted": 1, "duplicates": 1, "rejected": []}
    assert count(database) == 1


def test_simultaneous_retries_do_not_block_each_other(send, database):
    # Un blocaj reciproc depinde de noroc, deci se încearcă de mai multe ori.
    for _ in range(10):
        database.execute("DELETE FROM location_events")
        batch = [point() for _ in range(1000)]
        batches = [batch, batch[::-1]] * 3
        with ThreadPoolExecutor(len(batches)) as pool:
            results = list(pool.map(lambda events: send(*events), batches))
        assert sum(result["accepted"] for result in results) == 1000
        assert sum(result["duplicates"] for result in results) == 5000
        assert count(database) == 1000


@pytest.mark.parametrize(
    "path", sorted((EXAMPLES / "invalid/location-events").iterdir()), ids=lambda path: path.stem
)
def test_invalid_contract_example_does_not_break_the_batch(send, database, path):
    invalid, good = json.loads(path.read_text()), event()
    assert send(invalid, good) == {
        "accepted": 1,
        "duplicates": 0,
        "rejected": [{"id": invalid["id"], "reason": "invalid"}],
    }
    assert count(database) == 1


@pytest.mark.parametrize(
    "bad",
    [
        event(occurred_at="2025-07-12T18:12:00.5Z"),
        event(occurred_at="2025-13-12T18:12:00Z"),
        event(occurred_at=1752343920),
        event(type="altceva"),
        event(time_basis="local"),
        event(zone_id=None),
        event(zone_id="Arena"),
        event(device_id="telefon"),
        event(position=None),
        event(extra=1),
        point(position={"lat": 91, "lon": 28.6, "accuracy_m": 9}),
        point(position={"lat": "43.9", "lon": 28.6, "accuracy_m": 9}),
        point(position={"lat": 43.9, "lon": 28.6, "accuracy_m": -1}),
        point(position={"lat": 43.9, "lon": 28.6}),
        approach(distance_m=-1),
        approach(distance_m=1.5),
        approach(distance_m="15000"),
        approach(distance_m=True),
        # Fără limită, valoarea nu ar încăpea în bază și lotul s-ar retrimite la nesfârșit.
        approach(eta_seconds=10**30),
        approach(approach_zone_id="Not A Slug"),
        approach(approach_zone_id="apropiere-vest", lat=43.9),
    ],
    ids=lambda bad: None,
)
def test_invalid_event(send, database, bad):
    assert send(bad)["rejected"] == [{"id": bad["id"], "reason": "invalid"}]
    assert count(database) == 0


def test_an_approach_with_a_zone_is_accepted_like_one_without(send, database):
    plain, in_zone = approach(), approach(approach_zone_id="apropiere-vest")
    assert send(in_zone) == send(plain) == {"accepted": 1, "duplicates": 0, "rejected": []}
    assert send(in_zone) == {"accepted": 0, "duplicates": 1, "rejected": []}
    assert count(database) == 2


def test_an_approach_zone_unknown_to_the_map_does_not_reject_the_event(send, database):
    unknown = approach(approach_zone_id="zona-de-apropiere-necunoscuta")
    assert send(unknown) == {"accepted": 1, "duplicates": 0, "rejected": []}
    assert count(database) == 1


def test_not_a_number_is_rejected_without_an_error(send, api):
    body = json.dumps({"events": [point(position={"lat": 43.9, "lon": 28.6, "accuracy_m": float("nan")})]})
    assert "NaN" in body
    response = api.post(
        "/v1/location-events", content=body, headers={"Content-Type": "application/json"}
    )
    assert response.json()["rejected"][0]["reason"] == "invalid"


@pytest.mark.parametrize("element", [None, 7, "text", [], {}, {"id": "nu-este-uuid"}])
def test_element_without_a_usable_id_still_counts(send, element):
    nil = "00000000-0000-0000-0000-000000000000"
    result = send(element, event())
    assert result["accepted"] == 1
    assert result["rejected"] == [{"id": nil, "reason": "invalid"}]


def test_unknown_device_and_unknown_zone(send, database):
    from_stranger, nowhere = event(device_id=str(uuid4())), event(zone_id="zona-inexistenta")
    result = send(from_stranger, nowhere, event())
    assert result["accepted"] == 1
    assert result["rejected"] == [
        {"id": from_stranger["id"], "reason": "unknown_device"},
        {"id": nowhere["id"], "reason": "unknown_zone"},
    ]
    assert count(database) == 1


@pytest.mark.parametrize("path", sorted((EXAMPLES / "location-events").glob("*.json")), ids=lambda p: p.stem)
def test_valid_contract_examples_follow_the_schema(send, path):
    content = json.loads(path.read_text())
    events = content.get("events", [content])
    # Exemplele pot cita telefoane sau zone pe care harta demo nu le are, dar schema este bună.
    assert "invalid" not in {rejection["reason"] for rejection in send(*events)["rejected"]}


@pytest.mark.parametrize(
    "body",
    [
        b"nu este json",
        b"\xff\xfe",
        b"",
        b"[]",
        b"{}",
        b'{"events": []}',
        b'{"events": {}}',
        b'{"events": null}',
        b'{"events": [1], "extra": 1}',
        json.dumps({"events": [{}] * 1001}).encode(),
    ],
    ids=lambda body: None,
)
def test_unreadable_batch(api, body):
    response = api.post(
        "/v1/location-events", content=body, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid"


def test_events_cannot_be_changed(send, database):
    send(event())
    with pytest.raises(psycopg.errors.RaiseException, match="doar adăugat"):
        database.execute("UPDATE location_events SET zone_id = 'beraria'")


def test_database_errors_hide_the_sent_values(api):
    assert api.app.state.engine.sync_engine.hide_parameters


def test_data_quality_notices_the_first_event(api, send):
    def quality():
        response = api.get("/v1/events/beach-please-2025/data-quality")
        assert response.status_code == 200, response.text
        return response.json()

    assert "last_event_at" not in quality()
    send(event())
    assert quality()["last_event_at"] == "2025-07-12T18:12:00Z"
