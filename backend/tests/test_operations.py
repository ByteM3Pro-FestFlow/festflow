"""Tabloul operațional: primirea lui de la simulator, citirea cu vârsta lui și fluxul live.

Primele teste sunt pe funcții pure, fără bază de date; restul trec prin API, peste baza demo.
"""

import dataclasses
import inspect
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from festflow import schemas
from festflow.services import clock as event_clock
from festflow.services import operations, queues
from festflow.services.clock import Anchor, Clock
from tests.conftest import REPO
from tests.test_figures import EVENT, PATH, Night
from tests.test_live import Stream, moment

EXAMPLES = REPO / "contracts/examples"
VALID = sorted((EXAMPLES / "operations").glob("*.json"))
INVALID = sorted((EXAMPLES / "invalid/operations").glob("*.json"))
TOPICS = ["operations", "gate_staffing", "situation"]
SET = "/v1/simulation/operations"
# Câmpurile adăugate de server; restul sunt ale tabloului, neschimbate.
ADDED = {"received_at", "age_seconds", "status", "simulated"}


def example(name):
    return json.loads((EXAMPLES / "operations" / f"{name}.json").read_text())


def peak(**changes):
    return {**example("evening-peak"), **changes}


def empty(**changes):
    return {**example("empty-start"), **changes}


NOON = moment("2026-12-12T12:00:00Z")


def wall_clock(wall_now, *anchors):
    return Clock(now=wall_now, wall_now=wall_now, simulated=bool(anchors), anchors=anchors)


# --- Funcții pure ---


def test_picture_and_latest_have_the_agreed_shape():
    fields = {field.name: field.type for field in dataclasses.fields(operations.Picture)}
    assert list(fields) == ["run_id", "as_of", "received_at", "age_seconds", "fresh", "body"]
    assert operations.Picture.__dataclass_params__.frozen
    assert operations.OPERATIONS_STALE_SECONDS == 60
    parameters = list(inspect.signature(operations.latest).parameters)
    assert parameters == ["connection", "event_id", "clock"]
    assert inspect.iscoroutinefunction(operations.latest)


@pytest.mark.parametrize(
    "seconds, age, fresh",
    [(0, 0, True), (59.9, 59, True), (60, 60, True), (60.9, 60, True), (61, 61, False)],
)
def test_exactly_60_seconds_is_still_fresh_and_61_is_not(seconds, age, fresh):
    clock = wall_clock(NOON)
    shown = operations.picture(clock, NOON - timedelta(seconds=seconds), peak())
    assert (shown.age_seconds, shown.fresh) == (age, fresh)


def test_age_is_never_negative():
    # Un moment de primire după „acum” (ceasuri ușor decalate) dă vârsta zero.
    assert operations.age(wall_clock(NOON), NOON + timedelta(seconds=30)) == 0


def test_paused_time_does_not_count():
    # Primit la 12:00, cu ceasul mergând; oprit la 12:00:10; acum este 12:10:10.
    clock = wall_clock(
        NOON + timedelta(minutes=10, seconds=10),
        Anchor(NOON - timedelta(minutes=5), moment("2025-07-12T15:00:00Z"), 10, True),
        Anchor(NOON + timedelta(seconds=10), moment("2025-07-12T15:05:00Z"), 10, False),
    )
    shown = operations.picture(clock, NOON, peak())
    assert (shown.age_seconds, shown.fresh) == (10, True)


def test_the_answer_carries_the_picture_field_for_field():
    received = NOON - timedelta(seconds=2, microseconds=400_000)
    shown = operations.picture(wall_clock(NOON), received, peak())
    answer = operations.describe(EVENT, shown).model_dump(mode="json", exclude_none=True)
    assert answer == {
        **peak(), "received_at": "2026-12-12T11:59:57Z", "age_seconds": 2, "status": "ok",
        "simulated": True,
    }  # fmt: skip
    stale = dataclasses.replace(shown, fresh=False)
    answer = operations.describe(EVENT, stale).model_dump(mode="json", exclude_none=True)
    assert answer["status"] == "no_data" and answer["gates"] == peak()["gates"]


def test_the_answer_before_any_picture():
    answer = operations.describe(EVENT, None).model_dump(mode="json", exclude_none=True)
    assert answer == {
        "event_id": EVENT, "status": "no_data", "simulated": True,
        "gates": [], "posts": [], "incidents": [], "staff_pool": [],
    }  # fmt: skip


@pytest.mark.parametrize("path", VALID, ids=lambda path: path.stem)
def test_every_valid_example_survives_storage_unchanged(path):
    sent = json.loads(path.read_text())
    stored = schemas.OperationsUpdate.model_validate(sent).model_dump(
        mode="json", by_alias=True, exclude_none=True
    )
    assert stored == sent
    assert operations.picture(wall_clock(NOON), NOON, stored).body.model_dump(
        mode="json", by_alias=True, exclude_none=True
    ) == sent


# --- Locurile numite trebuie să existe ---


def map_places():
    """Porțile, zonele, standurile și aleile evenimentului demo, din harta din `seed_data`."""
    demo_map = json.loads((REPO / "backend/festflow/seed_data/demo-map.geojson").read_text())
    features = [feature["properties"] for feature in demo_map["features"]]
    gate_ids = {item["id"] for item in features if item["kind"] == "gate"}
    zone_ids = {item["id"] for item in features if item["kind"] in ("perimeter", "zone")}
    poi_ids = {key for key, point in queues.points().items() if point["zone_id"] in zone_ids}
    return gate_ids, zone_ids, poi_ids, operations.map_path_ids()


def unknown(body):
    picture = schemas.OperationsUpdate.model_validate(body)
    return [
        (place.where, place.kind, place.id)
        for place in operations.unknown_places(picture, *map_places())
    ]


def with_post_at(kind, place_id):
    body = peak()
    body["posts"][1]["place"] = {"kind": kind, "id": place_id}
    return body


def test_the_evening_peak_example_names_only_places_of_the_map():
    assert map_places()[3] and unknown(peak()) == [] and unknown(empty()) == []


def test_an_unknown_gate_is_found():
    body = peak()
    body["gates"][2]["gate_id"] = "poarta-nord"
    assert unknown(body) == [("gates[2].gate_id", "gate", "poarta-nord")]
    assert unknown(with_post_at("gate", "poarta-nord")) == [
        ("posts[1].place", "gate", "poarta-nord")
    ]


def test_an_unknown_zone_is_found():
    assert unknown(peak(closed_zone_ids=["arena", "scena-noua"])) == [
        ("closed_zone_ids[1]", "zone", "scena-noua")
    ]
    assert unknown(with_post_at("zone", "scena-noua")) == [("posts[1].place", "zone", "scena-noua")]
    # O poartă nu este o zonă, chiar dacă este în hartă.
    assert unknown(with_post_at("zone", "poarta-vest")) == [
        ("posts[1].place", "zone", "poarta-vest")
    ]


def test_an_unknown_stand_is_found():
    body = peak()
    body["stands"][0]["poi_id"] = "stand-inexistent"
    assert unknown(body) == [("stands[0].poi_id", "poi", "stand-inexistent")]
    assert unknown(with_post_at("poi", "stand-inexistent")) == [
        ("posts[1].place", "poi", "stand-inexistent")
    ]


def test_an_unknown_alley_is_found():
    assert unknown(peak(closed_path_ids=["j-sud--j-nicaieri"])) == [
        ("closed_path_ids[0]", "path", "j-sud--j-nicaieri")
    ]
    assert unknown(with_post_at("path", "j-sud--j-nicaieri")) == [
        ("posts[1].place", "path", "j-sud--j-nicaieri")
    ]


def test_an_incident_place_must_be_an_incident_of_the_same_picture():
    assert unknown(with_post_at("incident", "incident-9")) == [
        ("posts[1].place", "incident", "incident-9")
    ]
    # Locul unui incident poate fi tot un incident, dacă este în tablou.
    body = peak()
    body["incidents"][0]["place"] = {"kind": "incident", "id": "incident-3"}
    assert unknown(body) == []


def test_every_unknown_place_is_listed_in_the_order_of_the_body():
    body = with_post_at("gate", "poarta-nord")
    body["gates"][0]["gate_id"] = "poarta-sud"
    body["closed_path_ids"] = ["j-sud--j-nicaieri"]
    assert [where for where, _, _ in unknown(body)] == [
        "gates[0].gate_id", "posts[1].place", "closed_path_ids[0]",
    ]  # fmt: skip


def test_the_error_names_only_the_first_unknown_place():
    first = operations.UnknownPlace("posts[1].place", "gate", "poarta-nord")
    error = operations.unknown_place_error(first)
    assert (error.status, error.code) == (422, "invalid")
    assert error.message == "posts[1].place: poarta poarta-nord nu există în harta evenimentului."


# --- Numere care nu încap în calcul (`out_of_range`) și intrarea personalului ---

MAX = operations.MAX_COUNT
RATE = "dispatcher.gate_lane_rate_per_minute"
# Câte un întreg din fiecare parte a tabloului: porți, posturi, incidente, angajați, setări, scor.
COUNTS = [
    "gates[0].queue", "gates[1].entries_5m", "gates[2].staff", "gates[0].wait_seconds",
    "posts[0].required", "posts[0].staff[0].present", "incidents[0].responding",
    "staff_pool[0].total", "dispatcher.gate_max_staff", "dispatcher.gate_target_wait_seconds",
    "score.live.entered", "score.baselines.no_dispatcher.moves",
]  # fmt: skip


def with_value(where, value, body=None):
    """O copie a corpului cu `value` la locul `where` (de exemplu `posts[0].staff[0].present`)."""
    body = json.loads(json.dumps(body or peak()))
    *path, last = where.replace("[", ".").replace("]", "").split(".")
    place = body
    for step in path:
        place = place[int(step)] if step.isdigit() else place[step]
    place[int(last) if last.isdigit() else last] = value
    return body


def out_of_range(body):
    picture = schemas.OperationsUpdate.model_validate(body)
    return [place.where for place in operations.out_of_range(picture)]


def test_the_limit_is_one_million():
    assert MAX == 1_000_000
    assert out_of_range(peak()) == [] and out_of_range(empty()) == []


@pytest.mark.parametrize("where", COUNTS)
def test_a_count_above_the_limit_is_out_of_range(where):
    assert out_of_range(with_value(where, MAX)) == []
    assert out_of_range(with_value(where, MAX + 1)) == [where]
    assert out_of_range(with_value(where, 10**400)) == [where]


@pytest.mark.parametrize(
    "rate, wrong",
    [(1 / MAX, False), (0.99 / MAX, True), (5e-324, True), (MAX, False), (MAX + 0.5, True)],
)
def test_the_lane_rate_must_stay_between_one_millionth_and_one_million(rate, wrong):
    assert out_of_range(with_value(RATE, rate)) == ([RATE] if wrong else [])


def test_ratios_and_score_totals_are_not_counts():
    body = with_value("score.live.gate_queue_person_minutes", 5_000_000.5)
    assert out_of_range(with_value("score.live.uncovered_staff_minutes", 2e6, body)) == []


def test_every_number_out_of_range_is_listed_in_the_order_of_the_body():
    body = with_value("score.live.moves", MAX + 1, with_value("gates[2].queue", MAX + 1))
    body = with_value(RATE, 0.0000001, body)
    assert out_of_range(body) == [RATE, "gates[2].queue", "score.live.moves"]


def test_the_out_of_range_error_names_only_the_place_and_the_limit():
    error = operations.out_of_range_error(operations.OutOfRange("gates[0].queue"))
    assert (error.status, error.code) == (422, "invalid")
    assert error.message == "gates[0].queue: valoarea este peste 1.000.000."
    error = operations.out_of_range_error(operations.OutOfRange(RATE))
    assert error.message == f"{RATE}: valoarea trebuie să fie între 0,000001 și 1.000.000."


def test_the_staff_gate_is_not_a_gate_of_the_picture():
    body = peak()
    body["gates"].append({**body["gates"][0], "gate_id": "poarta-personal"})
    picture = schemas.OperationsUpdate.model_validate(body)
    staff = {"poarta-personal"}
    assert operations.unknown_places(picture, *map_places(), staff) == [
        operations.UnknownPlace("gates[3].gate_id", "gate", "poarta-personal", staff=True)
    ]
    # Ca loc al unui post rămâne permisă: angajații pot sta la ea.
    picture = schemas.OperationsUpdate.model_validate(with_post_at("gate", "poarta-personal"))
    assert operations.unknown_places(picture, *map_places(), staff) == []
    error = operations.unknown_place_error(
        operations.UnknownPlace("gates[3].gate_id", "gate", "poarta-personal", staff=True)
    )
    assert (error.status, error.message) == (
        422,
        "gates[3].gate_id: poarta poarta-personal este intrarea personalului, fără flux simulat.",
    )


# --- Prin API ---


def put(api, body, status=204):
    response = api.put("/v1/simulation/operations", json=body)
    assert response.status_code == status, response.text
    return response


def get(api, event=EVENT):
    response = api.get(f"/v1/events/{event}/operations")
    assert response.status_code == 200, response.text
    return response.json()


def picture_of(answer):
    """Doar câmpurile tabloului, fără cele adăugate de server."""
    return {key: value for key, value in answer.items() if key not in ADDED}


def received(database, seconds_ago):
    database.execute(
        "UPDATE operations_snapshots SET received_at = %s",
        (datetime.now(UTC) - timedelta(seconds=seconds_ago),),
    )


NO_DATA = {
    "event_id": EVENT, "status": "no_data", "simulated": True,
    "gates": [], "posts": [], "incidents": [], "staff_pool": [],
}  # fmt: skip


def latest(api):
    async def read():
        async with api.app.state.engine.connect() as connection:
            return await operations.latest(connection, EVENT, await event_clock.current(connection))

    return api.portal.call(read)


def test_a_picture_is_stored_and_read_back_field_for_field(api, database):
    assert put(api, peak()).content == b""
    answer = get(api)
    assert picture_of(answer) == peak()
    assert (answer["status"], answer["simulated"]) == ("ok", True)
    assert 0 <= answer["age_seconds"] <= 2
    received_at = moment(answer["received_at"])
    assert answer["received_at"].endswith("Z") and "." not in answer["received_at"]
    assert abs(datetime.now(UTC) - received_at) < timedelta(seconds=5)
    rows = database.execute("SELECT event_id, run_id, as_of FROM operations_snapshots").fetchall()
    assert rows == [(EVENT, "seara-agent-7f3a", moment("2025-07-12T18:30:00Z"))]


def test_before_any_picture_there_is_no_data_and_an_unknown_event_is_404(api):
    assert get(api) == NO_DATA
    assert latest(api) is None
    for event in ("alt-festival", "Nu-Este-Slug"):
        response = api.get(f"/v1/events/{event}/operations")
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_the_same_picture_twice_leaves_one_row_and_the_same_answer(api, database):
    put(api, peak())
    first = get(api)
    put(api, peak())
    assert database.execute("SELECT count(*) FROM operations_snapshots").fetchone() == (1,)
    assert picture_of(get(api)) == picture_of(first)


def test_a_new_picture_replaces_the_old_one_entirely(api):
    put(api, peak())
    # Tabloul nou nu are `stands`, `closed_zone_ids` și `closed_path_ids`: nu rămân de la cel vechi.
    newer = empty(as_of="2025-07-12T18:31:00Z")
    put(api, newer)
    assert picture_of(get(api)) == newer
    assert not {"stands", "closed_zone_ids", "closed_path_ids"} & get(api).keys()


def test_within_one_run_an_older_picture_is_ignored_and_an_equal_or_newer_one_replaces(api):
    put(api, peak())
    before = get(api)
    # Strict mai vechi: ignorat, tot 204.
    put(api, empty(as_of="2025-07-12T18:29:59Z"))
    assert picture_of(get(api)) == picture_of(before)
    # Același `as_of`: îl înlocuiește.
    same = empty(as_of="2025-07-12T18:30:00Z")
    put(api, same)
    assert picture_of(get(api)) == same
    # Mai nou: îl înlocuiește.
    put(api, peak(as_of="2025-07-12T18:30:01Z"))
    assert picture_of(get(api)) == peak(as_of="2025-07-12T18:30:01Z")


def test_a_new_run_always_replaces_even_with_an_older_moment(api):
    put(api, peak())
    restarted = empty(run_id="seara-agent-9b1c", as_of="2025-07-12T14:00:00Z")
    put(api, restarted)
    assert picture_of(get(api)) == restarted


def test_an_unknown_event_is_404_and_stores_nothing(api, database):
    response = put(api, peak(event_id="alt-festival"), status=404)
    assert response.json() == {"code": "not_found", "message": "Evenimentul nu există."}
    assert database.execute("SELECT count(*) FROM operations_snapshots").fetchone() == (0,)


@pytest.mark.parametrize("path", INVALID, ids=lambda path: path.stem)
def test_every_invalid_example_is_rejected(api, database, path):
    response = put(api, json.loads(path.read_text()), status=422)
    assert response.json()["code"] == "invalid"
    assert database.execute("SELECT count(*) FROM operations_snapshots").fetchone() == (0,)


@pytest.mark.parametrize("path", VALID, ids=lambda path: path.stem)
def test_every_valid_example_is_accepted(api, path):
    body = json.loads(path.read_text())
    put(api, body)
    assert picture_of(get(api)) == body


def test_a_picture_naming_an_unknown_place_is_rejected_whole(api, database):
    put(api, peak())
    before = get(api)
    body = peak(as_of="2025-07-12T19:00:00Z", closed_zone_ids=["scena-noua"])
    response = put(api, body, status=422)
    assert response.json() == {
        "code": "invalid",
        "message": "closed_zone_ids[0]: zona scena-noua nu există în harta evenimentului.",
    }
    # Nimic din tablou nu a fost păstrat.
    assert picture_of(get(api)) == picture_of(before)
    response = put(api, with_post_at("incident", "incident-8"), status=422)
    assert response.json()["message"] == (
        "posts[1].place: incidentul incident-8 nu există printre incidentele tabloului."
    )


@pytest.mark.parametrize("where", ["gates[0].queue", "gates[1].entries_5m", "staff_pool[0].free"])
def test_a_picture_with_a_number_out_of_range_is_rejected_whole(api, database, where):
    response = put(api, with_value(where, 10**400), status=422)
    assert response.json() == {"code": "invalid", "message": f"{where}: valoarea este peste 1.000.000."}
    assert database.execute("SELECT count(*) FROM operations_snapshots").fetchone() == (0,)
    # La limită, tabloul se păstrează.
    put(api, with_value(where, MAX))
    assert get(api)["status"] == "ok"


def test_a_picture_with_the_staff_gate_among_its_gates_is_rejected_whole(api, database):
    body = peak()
    body["gates"].append({**body["gates"][0], "gate_id": "poarta-personal"})
    response = put(api, body, status=422)
    assert response.json() == {
        "code": "invalid",
        "message": "gates[3].gate_id: poarta poarta-personal este intrarea personalului, fără flux simulat.",
    }
    assert database.execute("SELECT count(*) FROM operations_snapshots").fetchone() == (0,)
    # Un post la intrarea personalului este în regulă.
    put(api, with_post_at("gate", "poarta-personal"))


def test_a_body_that_is_not_json_is_422(api):
    response = api.put(
        "/v1/simulation/operations", content=b"{nu", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422


def test_both_routes_need_the_token(api):
    put(api, peak())
    unauthorized = {"code": "unauthorized", "message": "Tokenul lipsește sau este greșit."}
    for headers in ({"Authorization": ""}, {"Authorization": "Bearer gresit"}):
        for response in (
            api.get(f"{PATH}/operations", headers=headers),
            api.get("/v1/events/alt-festival/operations", headers=headers),
            api.put(SET, json=peak(as_of="2025-07-12T19:00:00Z"), headers=headers),
            api.put(SET, json={"stricat": True}, headers=headers),
        ):
            assert (response.status_code, response.json()) == (401, unauthorized)
    # Niciunul nu a schimbat tabloul.
    assert picture_of(get(api)) == peak()


def test_after_60_real_seconds_the_picture_is_old_but_kept(api, database):
    put(api, peak())
    received(database, 60)
    answer = get(api)
    assert (answer["status"], answer["age_seconds"]) == ("ok", 60)
    received(database, 61)
    answer = get(api)
    assert (answer["status"], answer["age_seconds"]) == ("no_data", 61)
    # Cifrele rămân ultimele cunoscute, nu zero.
    assert picture_of(answer) == peak()
    shown = latest(api)
    assert (shown.fresh, shown.age_seconds, shown.run_id) == (False, 61, "seara-agent-7f3a")


def test_paused_time_does_not_age_the_picture(api, database):
    # Ceasul a pornit acum 15 minute reale și s-a oprit acum 10 minute. Tabloul a sosit cu 10,5
    # secunde înainte de oprire: are 10 secunde, nu 610. Toate momentele pornesc de la același
    # „acum”, deci vârsta nu depinde de cât durează testul: după oprire nu se mai numără nimic.
    now = datetime.now(UTC)
    anchors = [
        (now - timedelta(seconds=900), moment("2025-07-12T15:00:00Z"), True),
        (now - timedelta(seconds=600), moment("2025-07-12T15:50:00Z"), False),
    ]
    for wall, event, running in anchors:
        database.execute(
            "INSERT INTO clock_anchors (wall, event, speed, running) VALUES (%s, %s, 10, %s)",
            (wall, event, running),
        )
    put(api, peak())
    database.execute(
        "UPDATE operations_snapshots SET received_at = %s", (now - timedelta(seconds=610.5),)
    )
    answer = get(api)
    assert (answer["status"], answer["age_seconds"]) == ("ok", 10)


def test_age_is_never_negative_through_the_api(api, database):
    put(api, peak())
    received(database, -30)
    assert get(api)["age_seconds"] == 0


def test_reset_forgets_the_picture(api):
    put(api, peak())
    assert latest(api) is not None
    assert api.post("/v1/simulation/reset").status_code == 204
    assert get(api) == NO_DATA
    assert latest(api) is None
    # După golire, primul tablou este primit orice `as_of` ar avea.
    put(api, empty())
    assert picture_of(get(api)) == empty()


def test_pictures_sent_at_the_same_time_leave_one_row(api, database):
    moments = [f"2025-07-12T17:00:{index:02d}Z" for index in range(40)]

    def send(index):
        body = peak(as_of=moments[index]) if index % 2 else empty(as_of=moments[index])
        return api.put("/v1/simulation/operations", json=body).status_code

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(send, range(40))) == {204}
    assert database.execute("SELECT count(*) FROM operations_snapshots").fetchone() == (1,)
    # Niciun tablou mai vechi nu l-a înlocuit pe cel mai nou.
    assert get(api)["as_of"] == moments[-1]


# --- Fluxul live ---


@pytest.fixture
def night(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("23:00")
    return night


def updated(as_of):
    return {"as_of": as_of, "topics": TOPICS}


def test_no_message_at_connect_without_a_picture(night, monkeypatch):
    stream = Stream(night.api, monkeypatch)
    _, passed = stream.until("aggregates_updated")
    assert "operations_updated" not in passed + stream.names(6)


def test_one_message_at_connect_when_a_picture_exists(night, monkeypatch):
    put(night.api, peak())
    stream = Stream(night.api, monkeypatch)
    message, passed = stream.until("operations_updated")
    assert message == updated("2025-07-12T18:30:00Z")
    assert passed.count("positions") == 1
    assert "operations_updated" not in stream.names(6)


def test_a_new_picture_is_announced_once_and_an_ignored_one_not_at_all(night, monkeypatch):
    stream = Stream(night.api, monkeypatch)
    stream.until("aggregates_updated")
    put(night.api, peak())
    assert stream.until("operations_updated")[0] == updated("2025-07-12T18:30:00Z")
    # Trei tablouri între două citiri: un singur mesaj, cu ultimul.
    for second in ("01", "02", "03"):
        put(night.api, peak(as_of=f"2025-07-12T18:30:{second}Z"))
    message, passed = stream.until("operations_updated")
    assert message == updated("2025-07-12T18:30:03Z")
    assert "operations_updated" not in stream.names(6)
    # Un tablou mai vechi este ignorat: niciun mesaj.
    put(night.api, empty(as_of="2025-07-12T18:00:00Z"))
    assert "operations_updated" not in stream.names(6)


def test_at_most_one_message_per_turn_of_the_stream(night, monkeypatch):
    """O tură durează cel puțin o secundă reală (`TICK_SECONDS`): cel mult un mesaj pe secundă."""
    stream = Stream(night.api, monkeypatch)
    stream.until("aggregates_updated")
    names = []
    for index in range(8):
        put(night.api, peak(as_of=f"2025-07-12T18:31:{index:02d}Z"))
        names += stream.names(3)
    turns = " ".join(names).split("positions")
    assert all(turn.count("operations_updated") <= 1 for turn in turns)
    assert names.count("operations_updated") >= 1


def test_existing_messages_do_not_change_with_a_picture(night, monkeypatch):
    put(night.api, peak())
    stream = Stream(night.api, monkeypatch)
    _, passed = stream.until("operations_updated")
    assert passed == ["clock", "positions", "occupancy", "sensors", "aggregates_updated"]
    assert stream.names(4) == ["agent", "positions", "positions", "positions"]


# --- Golirea serii pe fluxul live (#349) ---


def test_reset_is_announced_once_to_every_open_connection(night, monkeypatch):
    put(night.api, peak())
    streams = [Stream(night.api, monkeypatch) for _ in range(2)]
    for stream in streams:
        stream.until("operations_updated")
        stream.until("agent")
    assert night.api.post("/v1/simulation/reset").status_code == 204
    for stream in streams:
        message, _ = stream.until("operations_updated", limit=3)
        # Golirea golește și lista deciziilor: panoul o recitește (contractul).
        assert message["topics"] == [*TOPICS, "decisions"]
        assert message["as_of"].endswith("Z") and "." not in message["as_of"]
        # Un singur mesaj: tura care vede apoi tabloul lipsă nu mai trimite altul.
        assert "operations_updated" not in stream.names(8)
    assert get(night.api) == NO_DATA


def test_reset_is_announced_even_without_a_picture(night, monkeypatch):
    stream = Stream(night.api, monkeypatch)
    stream.until("agent")
    assert night.api.post("/v1/simulation/reset").status_code == 204
    names = stream.names(8)
    assert names.count("operations_updated") == 1
