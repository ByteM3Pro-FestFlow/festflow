import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

EVENT = "beach-please-2025"


@pytest.fixture
def device(api):
    device_id = str(uuid4())
    assert api.put(f"/v1/devices/{device_id}", json={"virtual": False}).status_code == 200
    return device_id


def test_registering_twice_updates_the_same_device(api):
    device_id = str(uuid4())
    first = api.put(f"/v1/devices/{device_id}", json={"virtual": False, "label": "iPhone demo 1"})
    assert first.status_code == 200
    created_at = first.json()["created_at"]
    assert created_at.endswith("Z") and "." not in created_at
    assert first.json() == {
        "device_id": device_id,
        "virtual": False,
        "puppet": False,
        "label": "iPhone demo 1",
        "created_at": created_at,
    }
    # UUID-ul nu ține cont de majuscule, iar un câmp fără valoare lipsește din răspuns.
    second = api.put(f"/v1/devices/{device_id.upper()}", json={"virtual": False})
    assert second.json() == {
        "device_id": device_id,
        "virtual": False,
        "puppet": False,
        "created_at": created_at,
    }


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"virtual": "false"},
        {"virtual": False, "label": None},
        {"virtual": False, "label": "x" * 65},
        {"virtual": False, "label": "a\x00b"},
        {"virtual": False, "label": "\ud800"},
        {"virtual": False, "extra": 1},
    ],
)
def test_invalid_registration(api, body):
    # json.dumps scrie și jumătățile de pereche Unicode, pe care clientul de test le refuză.
    response = api.put(
        f"/v1/devices/{uuid4()}",
        content=json.dumps(body),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid"


def test_device_id_must_be_a_uuid(api):
    assert api.put("/v1/devices/telefon-1", json={"virtual": False}).status_code == 422


def test_a_puppet_declared_real_stays_a_simulated_puppet(api, database, device):
    database.execute("UPDATE devices SET virtual = true, puppet = true, label = 'iPhone 1' WHERE id = %s", [device])
    assert api.put(f"/v1/devices/{device}", json={"virtual": True}).json()["puppet"] is True
    # Aplicația de pe telefon se declară reală; puntea îl mută în continuare.
    body = api.put(f"/v1/devices/{device}", json={"virtual": False}).json()
    assert (body["puppet"], body["virtual"], body["label"]) == (True, True, "iPhone 1")


def test_a_real_phone_can_change_its_registration(api, database, device):
    body = api.put(f"/v1/devices/{device}", json={"virtual": True, "label": "test"}).json()
    assert (body["puppet"], body["virtual"], body["label"]) == (False, True, "test")
    body = api.put(f"/v1/devices/{device}", json={"virtual": False}).json()
    assert (body["puppet"], body["virtual"], body.get("label")) == (False, False, None)


@pytest.mark.parametrize("code", ["FF-DEMO-2026", "FF-DEMO-0001", "FF-DEMO-0100"])
def test_demo_ticket_is_registered_once(api, device, code):
    first = api.post(f"/v1/devices/{device}/tickets", json={"code": code})
    assert first.status_code == 200
    ticket = first.json()
    assert ticket == {
        "code": code,
        "event_id": EVENT,
        "device_id": device,
        "status": "registered",
        "registered_at": ticket["registered_at"],
    }
    assert api.post(f"/v1/devices/{device}/tickets", json={"code": code}).json() == ticket


def test_ticket_taken_by_another_phone(api, device):
    api.post(f"/v1/devices/{device}/tickets", json={"code": "FF-DEMO-2026"})
    other = str(uuid4())
    api.put(f"/v1/devices/{other}", json={"virtual": False})
    response = api.post(f"/v1/devices/{other}/tickets", json={"code": "FF-DEMO-2026"})
    assert response.status_code == 409
    assert response.json()["code"] == "ticket_taken"
    assert device not in response.text


def test_only_one_of_several_phones_gets_the_ticket(api):
    phones = [str(uuid4()) for _ in range(8)]
    for phone in phones:
        api.put(f"/v1/devices/{phone}", json={"virtual": True})
    with ThreadPoolExecutor(len(phones)) as pool:
        statuses = list(
            pool.map(
                lambda phone: api.post(
                    f"/v1/devices/{phone}/tickets", json={"code": "FF-DEMO-0007"}
                ).status_code,
                phones,
            )
        )
    assert sorted(statuses) == [200] + [409] * 7


def test_unknown_ticket_and_unknown_phone(api, device):
    for path, code in [(device, "FF-FALS"), (uuid4(), "FF-DEMO-0001")]:
        response = api.post(f"/v1/devices/{path}/tickets", json={"code": code})
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"


def test_preferences_keep_their_order(api, device):
    path = f"/v1/devices/{device}/events/{EVENT}/preferences"
    assert api.get(path).json() == {
        "device_id": device,
        "event_id": EVENT,
        "favorite_artist_ids": [],
    }
    for favorites in (["nav", "asap-rocky", "lil-baby"], ["lil-baby"], []):
        saved = api.put(path, json={"favorite_artist_ids": favorites})
        assert saved.status_code == 200
        assert saved.json()["favorite_artist_ids"] == favorites
        assert "updated_at" in saved.json()
        assert api.get(path).json() == saved.json()


@pytest.mark.parametrize(
    "favorites", [["nav", "nav"], ["cineva-necunoscut"], ["A$AP Rocky"], None, ["nav"] * 51]
)
def test_invalid_preferences(api, device, favorites):
    path = f"/v1/devices/{device}/events/{EVENT}/preferences"
    assert api.put(path, json={"favorite_artist_ids": favorites}).status_code == 422
    assert api.get(path).json()["favorite_artist_ids"] == []


def test_preferences_for_unknown_phone_or_event(api, device):
    for path in (
        f"/v1/devices/{uuid4()}/events/{EVENT}/preferences",
        f"/v1/devices/{device}/events/alt-festival/preferences",
        f"/v1/devices/{device}/events/Nume_gresit/preferences",
    ):
        assert api.get(path).status_code == 404
    for path in (
        f"/v1/devices/{uuid4()}/events/{EVENT}/preferences",
        f"/v1/devices/{device}/events/alt-festival/preferences",
    ):
        assert api.put(path, json={"favorite_artist_ids": []}).status_code == 404
