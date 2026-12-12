import json

import pytest

from tests.conftest import REPO, run_command

EVENT = "beach-please-2025"
PATH = f"/v1/events/{EVENT}"


def test_event(api):
    event = api.get(PATH).json()
    assert api.get("/v1/events").json() == {"events": [event]}
    assert event["name"] == "Beach, Please! 2025"
    assert event["timezone"] == "Europe/Bucharest"
    # 18:00–06:00, ora României, sunt 15:00–03:00 UTC.
    assert event["evenings"] == [
        {
            "evening": f"2025-07-{day}",
            "starts_at": f"2025-07-{day}T15:00:00Z",
            "ends_at": f"2025-07-{day + 1}T03:00:00Z",
        }
        for day in (10, 11, 12, 13)
    ]
    assert (event["starts_at"], event["ends_at"]) == ("2025-07-10T15:00:00Z", "2025-07-14T03:00:00Z")
    assert event["venue"] == {
        "name": "Costinești",
        "location": {"lat": 43.9643267, "lon": 28.643635},
    }
    assert event["approach_thresholds_m"] == [5000, 4000, 3000, 2000, 1000]
    assert event["simulated"] is True


def test_lineup_of_one_evening(api):
    lineup = api.get(f"{PATH}/lineup", params={"evening": "2025-07-12"}).json()
    performances = lineup["performances"]
    assert lineup["event_id"] == EVENT
    assert len(performances) == 12
    by_id = {performance["performance_id"]: performance for performance in performances}
    # Concertul de la miezul nopții ține de seara care a început pe 12 iulie.
    assert by_id["2025-07-12-asap-rocky"] == {
        "performance_id": "2025-07-12-asap-rocky",
        "artist": {"artist_id": "asap-rocky", "name": "A$AP Rocky"},
        "stage_zone_id": "arena",
        "stage_name": "Main Stage",
        "evening": "2025-07-12",
        "starts_at": "2025-07-12T21:00:00Z",
        "ends_at": "2025-07-12T22:30:00Z",
    }
    # Momentul nepublicat de la 19:45 nu apare, dar încheie concertul dinainte.
    assert by_id["2025-07-12-killa-fonic"]["ends_at"] == "2025-07-12T16:45:00Z"
    # Ultimul concert ține până la sfârșitul serii.
    assert performances[-1]["ends_at"] == "2025-07-13T03:00:00Z"


def test_whole_lineup_is_in_order(api):
    performances = api.get(f"{PATH}/lineup").json()["performances"]
    starts = [performance["starts_at"] for performance in performances]
    assert len(performances) == 44
    assert starts == sorted(starts)
    assert {performance["evening"] for performance in performances} == {
        "2025-07-10", "2025-07-11", "2025-07-12", "2025-07-13",
    }  # fmt: skip


def test_zones_are_the_demo_map_unchanged(api):
    demo_map = json.loads((REPO / "map/demo-map.geojson").read_text())
    expected = [
        feature
        for feature in demo_map["features"]
        if feature["properties"]["kind"] in ("perimeter", "zone")
    ]
    assert api.get(f"{PATH}/zones").json() == {"type": "FeatureCollection", "features": expected}


@pytest.mark.parametrize(
    "path",
    [
        "/v1/events/alt-festival",
        "/v1/events/alt-festival/lineup",
        "/v1/events/alt-festival/zones",
        "/v1/events/Nume_gresit",
        f"{PATH}/lineup?evening=2025-07-20",
        f"{PATH}/lineup?evening=ieri",
        "/v1/nimic",
    ],
)
def test_not_found(api, path):
    response = api.get(path)
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.parametrize(
    "copy, original",
    [
        ("demo-map.geojson", "map/demo-map.geojson"),
        ("beach-please-2025.json", "ios/FestFlow/Resources/beach-please-2025.json"),
    ],
)
def test_seed_files_match_their_originals(copy, original):
    copied = REPO / "backend/festflow/seed_data" / copy
    assert copied.read_bytes() == (REPO / original).read_bytes(), (
        f"{original} s-a schimbat: copiază-l peste {copied}"
    )


def test_seeding_again_keeps_visitor_data(api, seeded_database, database):
    device = "3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10"
    api.put(f"/v1/devices/{device}", json={"virtual": False})
    ticket = api.post(f"/v1/devices/{device}/tickets", json={"code": "FF-DEMO-2026"}).json()
    before = api.get(f"{PATH}/lineup").json()
    # Ce nu mai este în fișiere trebuie să dispară la o nouă încărcare.
    database.execute(
        "INSERT INTO zones (id, event_id, map_order, kind, name, geometry) "
        "SELECT 'zona-veche', event_id, 99, kind, name, geometry FROM zones WHERE id = 'arena'"
    )
    run_command(seeded_database, "festflow.seed")
    assert api.get(f"{PATH}/lineup").json() == before
    assert len(api.get(f"{PATH}/zones").json()["features"]) == 10
    again = api.post(f"/v1/devices/{device}/tickets", json={"code": "FF-DEMO-2026"}).json()
    assert again == ticket


def test_migrations_match_the_models(seeded_database):
    assert "No new upgrade operations" in run_command(seeded_database, "alembic", "check")
