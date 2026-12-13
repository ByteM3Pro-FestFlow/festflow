"""`GET /v1/events/{event_id}/data-quality`: prospețimea, eșantionul, factorii și senzorii.

Orele sunt cele locale ale serii de 12 iulie 2025, ca în `test_figures.py`; ceasul stă la 23:00.
"""

from datetime import UTC, datetime, timedelta

import pytest

from festflow.services import clock
from tests.test_figures import EVENT, HIDDEN, PATH, PERIMETER, Night, at, enter, leave, seen, stamp
from tests.test_sensors import STAFF, counted, evening_with_sensors, scaling, send

ROUTE = f"{PATH}/data-quality"
NOBODY = {"hidden": False, "value": 0}


def visible(value):
    return {"hidden": False, "value": value}


@pytest.fixture
def night(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("23:00")
    return night


def quality(night):
    return night.get(ROUTE)


def sample(night):
    return quality(night)["sample"]


# --- Fără date ---


def test_without_events_there_is_no_freshness_and_no_factor(night):
    assert quality(night) == {
        "event_id": EVENT,
        "as_of": stamp("23:00"),
        # Senzorii porților publice sunt virtuali în harta demo.
        "simulated": True,
        "min_group_size": 10,
        "sample": {"active_devices": NOBODY, "devices_inside": NOBODY},
        "scaling": [
            {"audience": "ticket", "factor": 1.0, "basis": "none", "sample_entries": NOBODY},
            {"audience": "promenade", "factor": 1.0, "basis": "none", "sample_entries": NOBODY},
        ],
        "sensors": [
            {"sensor_id": "senzor-poarta-vest", "status": "no_data", "virtual": True},
            {"sensor_id": "senzor-poarta-est", "status": "no_data", "virtual": True},
            {"sensor_id": "senzor-poarta-arena", "status": "no_data", "virtual": True},
            {"sensor_id": STAFF, "status": "no_data", "virtual": False},
        ],
    }


def test_unknown_event_and_missing_token(night):
    response = night.api.get("/v1/events/alt-festival/data-quality")
    assert response.status_code == 404
    assert response.json() == {"code": "not_found", "message": "Evenimentul nu există."}
    for headers in ({"Authorization": ""}, {"Authorization": "Bearer gresit"}):
        response = night.api.get(ROUTE, headers=headers)
        assert response.status_code == 401
        assert response.json()["code"] == "unauthorized"
        assert "sample" not in response.text


# --- Prospețimea ---


def test_freshness_is_the_age_of_the_last_event(night):
    night.phones(10, enter(PERIMETER, "22:00"), seen("22:40"))
    night.phone(enter(PERIMETER, "22:30"), seen("22:58:30"))
    data = quality(night)
    assert (data["last_event_at"], data["freshness_seconds"]) == (stamp("22:58:30"), 90)
    # Un eveniment din viitorul ceasului nu spune nimic despre acum.
    night.phone(enter(PERIMETER, "23:10"))
    data = quality(night)
    assert (data["last_event_at"], data["freshness_seconds"]) == (stamp("22:58:30"), 90)


def test_freshness_is_measured_on_the_event_clock(night, monkeypatch):
    # Simularea merge la viteza 72 de un minut real, de la 20:00: acum este 21:12.
    wall_now = datetime.now(UTC).replace(microsecond=0)
    anchor = clock.Anchor(wall=wall_now - timedelta(minutes=1), event=at("20:00"), speed=72, running=True)
    simulated = clock.Clock(
        now=anchor.at(wall_now), wall_now=wall_now, simulated=True, anchors=(anchor,)
    )

    async def current(_):
        return simulated

    monkeypatch.setattr(clock, "current", current)
    # Telefonul real a intrat acum 10 secunde reale: 10 × 72 = 720 de secunde pe ceasul serii.
    sent = (wall_now - timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    night.phone(enter(PERIMETER, "20:00", occurred_at=sent, time_basis="wall"), virtual=False)
    data = quality(night)
    assert data["as_of"] == stamp("21:12")
    assert (data["last_event_at"], data["freshness_seconds"]) == (stamp("21:00"), 720)
    # 12 minute de eveniment: telefonul nu mai este activ, dar este încă înăuntru (unul singur).
    # Cât ocuparea ascunde publicurile, telefoanele active se ascund odată cu ele.
    assert data["sample"] == {"active_devices": HIDDEN, "devices_inside": HIDDEN}
    assert data["simulated"] is True


# --- Eșantionul ---


@pytest.mark.parametrize(("phones", "shown"), [(9, HIDDEN), (10, visible(10)), (11, visible(11))])
def test_active_devices_follow_the_threshold(night, phones, shown):
    # Au ieșit din complex, dar au trimis ceva în ultimele 5 minute.
    night.phones(phones, enter(PERIMETER, "22:00"), leave(PERIMETER, "22:57"))
    # Tăcuți de 10 minute: nu sunt activi.
    night.phones(12, enter(PERIMETER, "22:00"), leave(PERIMETER, "22:50"))
    assert sample(night) == {"active_devices": shown, "devices_inside": NOBODY}


@pytest.mark.parametrize(
    ("phones", "shown", "active"),
    [(9, HIDDEN, HIDDEN), (10, visible(10), NOBODY), (11, visible(11), NOBODY)],
)
def test_devices_inside_follow_the_threshold(night, phones, shown, active):
    # Înăuntru de 20 de minute, fără alt semnal: nu sunt activi. Cu nouă, ocuparea ascunde
    # publicurile, iar telefoanele active se ascund odată cu ele.
    night.phones(phones, enter(PERIMETER, "22:40"))
    # Ieșiți: nici înăuntru, nici activi.
    night.phones(12, enter(PERIMETER, "22:00"), leave(PERIMETER, "22:30"))
    assert sample(night) == {"active_devices": active, "devices_inside": shown}
    occupancy = night.get(f"{PATH}/occupancy")["inside"]["total"]
    assert occupancy.get("devices") == shown.get("value")


def test_five_minutes_ago_is_still_active(night):
    # Granița: ultimul semnal acum exact 5 minute este activ; acum 5 minute și o secundă, nu.
    night.phones(10, enter(PERIMETER, "22:00"), leave(PERIMETER, "22:54:59"))
    assert sample(night)["active_devices"] == NOBODY
    night.phones(10, enter(PERIMETER, "22:00"), leave(PERIMETER, "22:55:00"))
    assert sample(night)["active_devices"] == visible(10)


def test_any_kind_of_event_makes_a_phone_active(night):
    phones = night.phones(10, enter(PERIMETER, "22:00"), leave(PERIMETER, "22:30"))
    assert sample(night)["active_devices"] == NOBODY
    for device in phones:
        night.send(device, {"type": "approach", "distance_m": 900, "occurred_at": stamp("22:59")})
    assert sample(night)["active_devices"] == visible(10)


def test_phones_of_no_event_are_not_in_the_sample(night):
    # Telefoane care nu au bilet, preferințe sau vreo trecere printr-o zonă a evenimentului.
    for _ in range(10):
        night.phone(seen("22:59"))
    data = quality(night)
    assert data["sample"]["active_devices"] == NOBODY
    assert "last_event_at" not in data


# --- Factorii și senzorii ---


def health(sensor):
    names = ("sensor_id", "status", "virtual", "last_reading_at")
    return {name: sensor[name] for name in names if name in sensor}


def test_scaling_and_sensors_are_those_of_the_other_figures(night):
    evening_with_sensors(night)
    data = quality(night)
    # Aceiași factori ca ocuparea: 100 / 20 = 5 cu bilet, (200 − 20 × 5) / 10 = 10 pe promenadă.
    assert data["scaling"] == list(scaling(night).values())
    assert [(scale["factor"], scale["basis"]) for scale in data["scaling"]] == [
        (5.0, "sensors"), (10.0, "sensors"),
    ]  # fmt: skip
    inside = night.get(f"{PATH}/occupancy")["inside"]
    for scale in data["scaling"]:
        part = inside[scale["audience"]]
        assert part["people"] == part["devices"] * scale["factor"]
    assert data["sensors"] == [health(sensor) for sensor in night.get(f"{PATH}/sensors")["sensors"]]
    # Ultimul semnal al celor 30 de telefoane este de la 22:55, acum exact 5 minute.
    assert data["sample"] == {"active_devices": visible(30), "devices_inside": visible(30)}
    # Încă o citire la intrarea personalului nu schimbă niciun factor.
    send(night.api, counted(STAFF, 300, "22:40", window_seconds=20, virtual=False))
    again = quality(night)
    assert again["scaling"] == data["scaling"]
    assert again["sensors"] == [health(sensor) for sensor in night.get(f"{PATH}/sensors")["sensors"]]
    assert next(s for s in again["sensors"] if s["sensor_id"] == STAFF)["last_reading_at"] == stamp("22:40")


def test_nothing_about_a_single_phone(night):
    device = night.phone(enter(PERIMETER, "22:58"))
    text = night.api.get(ROUTE).text
    assert device not in text
    assert "device_id" not in text
    assert sample(night) == {"active_devices": HIDDEN, "devices_inside": HIDDEN}


def test_real_phones_on_a_real_clock_are_not_simulated_by_themselves(night, database):
    night.phones(10, enter(PERIMETER, "22:58"), virtual=False)
    assert night.get(f"{PATH}/occupancy")["simulated"] is False
    # Senzorii virtuali din hartă rămân simulați; fără ei, nimic nu este simulat.
    assert quality(night)["simulated"] is True
    database.execute("UPDATE sensors SET virtual = false")
    try:
        assert quality(night)["simulated"] is False
    finally:
        database.execute("UPDATE sensors SET virtual = true WHERE id <> %s", (STAFF,))


def test_a_virtual_phone_makes_the_figures_simulated(night, database):
    database.execute("UPDATE sensors SET virtual = false")
    try:
        night.phones(10, enter(PERIMETER, "22:58"), virtual=False)
        assert quality(night)["simulated"] is False
        night.phone(enter(PERIMETER, "22:58"), virtual=True)
        assert quality(night)["simulated"] is True
    finally:
        database.execute("UPDATE sensors SET virtual = true WHERE id <> %s", (STAFF,))

