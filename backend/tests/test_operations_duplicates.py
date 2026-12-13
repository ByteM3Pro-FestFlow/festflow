"""Un tablou în care același loc apare de două ori în aceeași listă este respins întreg cu 422.

Poarta în `gates`, locul (fel și id) în `posts`, standul în `stands`, `id`-ul în `incidents` și
rolul în `staff_pool` apar o singură dată; altfel cifrele de mai departe ar număra de două ori.
"""

import copy
import json

import pytest

from festflow import schemas
from festflow.services import operations
from tests.conftest import REPO

EVENT = "beach-please-2025"
SET = "/v1/simulation/operations"
PEAK = json.loads((REPO / "contracts/examples/operations/evening-peak.json").read_text())

# Lista, elementul copiat la sfârșitul ei și ce trebuie să numească eroarea.
REPEATS = {
    "gate": ("gates", 0, operations.DuplicatePlace("gates[3].gate_id", "gate", "poarta-arena")),
    "post": ("posts", 1, operations.DuplicatePlace("posts[6].place", "gate", "poarta-vest")),
    "stand": ("stands", 0, operations.DuplicatePlace("stands[2].poi_id", "poi", "cafenea-tanz")),
    "incident": (
        "incidents", 0, operations.DuplicatePlace("incidents[3].id", "incident", "incident-2"),
    ),
    "role": ("staff_pool", 0, operations.DuplicatePlace("staff_pool[3].role", "role", "gate")),
}  # fmt: skip


def repeated(name: str) -> dict:
    field, index, _ = REPEATS[name]
    body = copy.deepcopy(PEAK)
    body[field].append(copy.deepcopy(body[field][index]))
    return body


def test_the_example_has_no_duplicates():
    assert operations.duplicate_places(schemas.OperationsUpdate.model_validate(PEAK)) == []


def test_the_same_place_in_two_lists_is_not_a_duplicate():
    # `poarta-vest` este și în `gates`, și post în `posts`: sunt liste diferite.
    picture = schemas.OperationsUpdate.model_validate(PEAK)
    assert "poarta-vest" in {gate.gate_id for gate in picture.gates}
    assert ("gate", "poarta-vest") in {(post.place.kind, post.place.id) for post in picture.posts}
    assert operations.duplicate_places(picture) == []


def test_the_same_id_with_another_kind_is_not_a_duplicate():
    body = copy.deepcopy(PEAK)
    post = copy.deepcopy(body["posts"][1])
    post["place"] = {"kind": "zone", "id": "poarta-vest"}
    body["posts"].append(post)
    assert operations.duplicate_places(schemas.OperationsUpdate.model_validate(body)) == []


@pytest.mark.parametrize("name", REPEATS)
def test_a_repeated_place_is_found_at_its_second_occurrence(name):
    picture = schemas.OperationsUpdate.model_validate(repeated(name))
    assert operations.duplicate_places(picture) == [REPEATS[name][2]]


def test_every_repeat_is_listed_in_body_order():
    body = repeated("gate")
    body["incidents"].append(copy.deepcopy(body["incidents"][1]))
    found = operations.duplicate_places(schemas.OperationsUpdate.model_validate(body))
    assert [place.where for place in found] == ["gates[3].gate_id", "incidents[3].id"]


def test_the_error_names_only_the_place():
    error = operations.duplicate_place_error(REPEATS["gate"][2])
    assert (error.status, error.code) == (422, "invalid")
    assert error.message == "gates[3].gate_id: poarta poarta-arena apare de două ori în tablou."
    error = operations.duplicate_place_error(REPEATS["role"][2])
    assert error.message == "staff_pool[3].role: rolul gate apare de două ori în tablou."


@pytest.mark.parametrize("name", REPEATS)
def test_a_picture_with_a_repeated_place_is_rejected_whole(api, database, name):
    response = api.put(SET, json=repeated(name))
    assert response.status_code == 422, response.text
    place = REPEATS[name][2]
    assert response.json() == {
        "code": "invalid",
        "message": operations.duplicate_place_error(place).message,
    }
    assert database.execute("SELECT count(*) FROM operations_snapshots").fetchone() == (0,)
    assert api.get(f"/v1/events/{EVENT}/operations").json()["status"] == "no_data"


def test_the_picture_without_the_repeat_is_still_stored(api):
    assert api.put(SET, json=PEAK).status_code == 204
    assert api.get(f"/v1/events/{EVENT}/operations").json()["status"] == "ok"
