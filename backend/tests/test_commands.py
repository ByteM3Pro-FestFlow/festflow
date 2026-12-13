"""Coada de comenzi pentru simulator: `GET /v1/simulation/commands` și rezultatul unei comenzi.

Comenzile intră în coadă prin `commands.enqueue`, ca din executorul de mai târziu. Timpul se
controlează scriind `created_at` direct în bază sau dând `now` lui `expire_stale`; nimic nu doarme.
"""

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from random import Random
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import text

from festflow import schemas
from festflow.errors import ApiError
from festflow.services import commands, evening_lock, operations, simulation
from tests.conftest import REPO
from tests.test_contract import CONTRACT

EVENT = "beach-please-2025"
POLL = "/v1/simulation/commands"
EXAMPLES = sorted((REPO / "contracts/examples/commands").glob("*.json"))
ACTION = TypeAdapter(schemas.Action)
CONTRACT_COMMAND = CONTRACT["components"]["schemas"]["SimulationCommand"]

LANES = {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 4}
APPLIED = {
    "status": "applied",
    "applied_at": "2025-07-12T18:30:40Z",
    "effect": {"previous_lanes": 2},
}
REFUSED = {
    "status": "refused", "applied_at": "2025-07-12T18:30:40Z",
    "reason": {"code": "no_staff_available", "message": "La Poarta Arenei nu este niciun angajat de poartă liber."},
}  # fmt: skip
RESULT = TypeAdapter(schemas.CommandResult)


def result_path(command_id) -> str:
    return f"{POLL}/{command_id}/result"


def enqueue(api, action=LANES, **values) -> schemas.SimulationCommand:
    """O comandă pusă în coadă într-o tranzacție a ei, ca de executor."""

    async def run():
        async with api.app.state.engine.begin() as connection:
            return await commands.enqueue(
                connection,
                event_id=EVENT,
                issuer="agent",
                action=ACTION.validate_python(action),
                **values,
            )

    return api.portal.call(run)


def call(api, function, *arguments, **values):
    """Rulează o funcție a serviciului care primește o conexiune, într-o tranzacție."""

    async def run():
        async with api.app.state.engine.begin() as connection:
            return await function(connection, *arguments, **values)

    return api.portal.call(run)


def stored(database, command_id) -> dict:
    row = database.execute(
        "SELECT status, result, resolved_at, run_id, issued_at, purpose FROM simulation_commands WHERE id = %s",
        [command_id],
    ).fetchone()
    return dict(
        zip(("status", "result", "resolved_at", "run_id", "issued_at", "purpose"), row, strict=True)
    )


def age(database, command_id, seconds: float) -> None:
    """Mută `created_at` cu `seconds` secunde reale în urmă."""
    database.execute(
        "UPDATE simulation_commands SET created_at = now() - make_interval(secs => %s) WHERE id = %s",
        [seconds, command_id],
    )


def polled(api, **params) -> list[dict]:
    response = api.get(POLL, params=params)
    assert response.status_code == 200
    return response.json()["commands"]


def add_picture(database, run_id: str) -> None:
    picture = {"event_id": EVENT, "run_id": run_id, "as_of": "2025-07-12T19:00:00Z", "gates": []}
    database.execute(
        "INSERT INTO operations_snapshots (event_id, run_id, as_of, picture) VALUES (%s, %s, %s, %s)",
        [EVENT, run_id, datetime(2025, 7, 12, 19, tzinfo=UTC), Jsonb(picture)],
    )


# --- 1. Punerea în coadă și citirea ---


def test_enqueue_stores_a_pending_command_with_a_growing_sequence(api, database):
    first = enqueue(api)
    second = enqueue(api)
    assert first.status == second.status == "pending"
    assert second.sequence > first.sequence >= 1
    assert stored(database, first.id)["status"] == "pending"


def test_every_action_kind_round_trips_exactly_as_the_contract(api):
    examples = [json.loads(path.read_text()) for path in EXAMPLES]
    decision_id = uuid4()
    queued = [enqueue(api, example["action"], decision_id=decision_id) for example in examples]
    assert len({example["action"]["kind"] for example in examples}) == 10

    body = polled(api)
    assert [command["sequence"] for command in body] == [command.sequence for command in queued]
    allowed, required = set(CONTRACT_COMMAND["properties"]), set(CONTRACT_COMMAND["required"])
    for command, example in zip(body, examples, strict=True):
        assert required <= set(command) <= allowed
        assert command["action"] == example["action"]
        assert command["event_id"] == EVENT and command["issuer"] == "agent"
        assert command["decision_id"] == str(decision_id)
        assert command["status"] == "pending"
        assert "result" not in command and "run_id" not in command
        assert schemas.TIMESTAMP_FORM.fullmatch(command["created_at"])
        TypeAdapter(schemas.SimulationCommand).validate_python(command)


def test_the_backend_purpose_never_leaves_the_backend(api, database):
    command = enqueue(api, purpose="undo", action_id=uuid4())
    assert stored(database, command.id)["purpose"] == "undo"
    assert "purpose" not in polled(api)[0]
    response = api.post(result_path(command.id), json=APPLIED)
    assert "purpose" not in response.json() and "action_id" not in response.json()


def test_a_poll_returns_at_most_100_commands_in_order(api):
    queued = [enqueue(api) for _ in range(101)]
    page = polled(api)
    assert [command["id"] for command in page] == [str(command.id) for command in queued[:100]]
    rest = polled(api, after=page[-1]["sequence"])
    assert [command["id"] for command in rest] == [str(queued[100].id)]


# --- 2. Citirea nu consumă; `after` ---


def test_polling_does_not_consume(api):
    enqueue(api)
    enqueue(api)
    assert polled(api) == polled(api)
    assert len(polled(api)) == 2


def test_after_returns_only_later_commands(api):
    first, second, third = enqueue(api), enqueue(api), enqueue(api)
    assert [command["id"] for command in polled(api, after=first.sequence)] == [
        str(second.id),
        str(third.id),
    ]
    assert polled(api, after=third.sequence) == []
    assert polled(api, after=0) == polled(api)
    assert polled(api, after=2**63) == []


@pytest.mark.parametrize("after", ["-1", "abc", "1.5", ""])
def test_an_invalid_after_is_not_found(api, after):
    response = api.get(POLL, params={"after": after})
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


# --- 3. și 4. Rezultatul ---


@pytest.mark.parametrize("result", [APPLIED, REFUSED], ids=["applied", "refused"])
def test_a_result_is_stored_and_the_command_leaves_the_poll(api, database, result):
    command = enqueue(api)
    response = api.post(result_path(command.id), json=result)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == result["status"] and body["result"] == result
    assert body["id"] == str(command.id) and body["sequence"] == command.sequence
    row = stored(database, command.id)
    assert (row["status"], row["result"]) == (result["status"], result)
    assert row["resolved_at"] is not None
    assert polled(api) == []


def test_every_example_result_is_accepted(api):
    for path in sorted((REPO / "contracts/examples/command-results").glob("*.json")):
        result = json.loads(path.read_text())
        response = api.post(result_path(enqueue(api).id), json=result)
        assert response.status_code == 200, path.name
        assert response.json()["result"] == result


def test_a_small_notified_count_is_stored_hidden(api, database):
    command = enqueue(
        api,
        {
            "kind": "notify_visitors",
            "target": {"kind": "zone", "id": "beraria"},
            "message": "Coadă scurtă la Food Corner.",
        },
    )
    sent = {
        "status": "applied",
        "applied_at": "2025-07-12T21:42:00Z",
        "effect": {"notified": {"hidden": False, "value": 4}},
    }
    response = api.post(result_path(command.id), json=sent)
    assert response.status_code == 200
    hidden = {**sent, "effect": {"notified": {"hidden": True}}}
    assert response.json()["result"] == hidden
    assert stored(database, command.id)["result"] == hidden
    assert polled(api) == []


def test_refused_without_reason_is_invalid_and_nothing_is_stored(api, database):
    command = enqueue(api)
    response = api.post(
        result_path(command.id), json={"status": "refused", "applied_at": "2025-07-12T18:30:40Z"}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid"
    row = stored(database, command.id)
    assert (row["status"], row["result"], row["resolved_at"]) == ("pending", None, None)
    assert len(polled(api)) == 1


# --- 5. Același rezultat de două ori; un rezultat diferit ---


def test_the_same_result_twice_is_stored_once(api, database):
    command = enqueue(api)
    first = api.post(result_path(command.id), json=APPLIED)
    before = stored(database, command.id)
    # Contractul: „același” înseamnă același `status`; restul celui de-al doilea se ignoră.
    again = {**APPLIED, "applied_at": "2025-07-12T18:31:00Z"}
    second = api.post(result_path(command.id), json=again)
    assert first.status_code == second.status_code == 200
    assert second.json() == first.json()
    assert stored(database, command.id) == before


def test_record_reports_a_change_only_once(api):
    command = enqueue(api)
    result = RESULT.validate_python(APPLIED)
    first, changed = call(api, commands.record, command.id, result)
    again, changed_again = call(api, commands.record, command.id, result)
    assert (changed, changed_again) == (True, False)
    assert first == again and first.status == "applied"


@pytest.mark.parametrize("first, second", [(APPLIED, REFUSED), (REFUSED, APPLIED)])
def test_a_different_result_is_a_conflict(api, database, first, second):
    command = enqueue(api)
    assert api.post(result_path(command.id), json=first).status_code == 200
    before = stored(database, command.id)
    response = api.post(result_path(command.id), json=second)
    assert response.status_code == 409
    assert set(response.json()) == {"code", "message"}
    assert stored(database, command.id) == before


# --- 6. Comandă necunoscută și token ---


def test_an_unknown_command_is_not_found(api):
    response = api.post(result_path(uuid4()), json=APPLIED)
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.parametrize("authorization", [None, "Bearer gresit"])
def test_both_routes_need_the_token(api, authorization):
    command = enqueue(api)
    del api.headers["Authorization"]
    headers = {} if authorization is None else {"Authorization": authorization}
    for response in (
        api.get(POLL, headers=headers),
        api.post(result_path(command.id), json=APPLIED, headers=headers),
    ):
        assert response.status_code == 401
        assert response.json()["code"] == "unauthorized"
        assert str(command.id) not in response.text


# --- 7. Expirarea ---


def test_a_command_expires_after_30_real_seconds(api, database):
    young, old = enqueue(api), enqueue(api)
    age(database, young.id, 29)
    age(database, old.id, 31)
    assert [command["id"] for command in polled(api)] == [str(young.id)]
    assert stored(database, old.id)["status"] == "expired"
    assert stored(database, old.id)["resolved_at"] is not None
    assert stored(database, young.id)["status"] == "pending"


def test_exactly_30_seconds_is_still_pending(api, database):
    command = enqueue(api)
    created_at = database.execute(
        "SELECT created_at FROM simulation_commands WHERE id = %s", [command.id]
    ).fetchone()[0]
    assert call(api, commands.expire_stale, now=created_at + timedelta(seconds=30)) == []
    assert stored(database, command.id)["status"] == "pending"
    assert call(api, commands.expire_stale, now=created_at + timedelta(seconds=31)) == [command.id]
    assert stored(database, command.id)["status"] == "expired"
    # Una deja expirată nu se mai numără a doua oară.
    assert call(api, commands.expire_stale, now=created_at + timedelta(seconds=60)) == []


def test_a_paused_simulation_does_not_stop_the_expiry(api, database):
    paused = {"now": "2025-07-12T19:00:00Z", "speed": 1, "running": False}
    assert api.put("/v1/simulation/clock", json=paused).status_code == 200
    command = enqueue(api)
    age(database, command.id, 31)
    assert polled(api) == []
    assert stored(database, command.id)["status"] == "expired"


# --- 8. Un rezultat întârziat ---


@pytest.mark.parametrize("result", [APPLIED, REFUSED], ids=["applied", "refused"])
def test_a_late_result_for_an_expired_command_is_kept(api, database, result):
    command = enqueue(api)
    age(database, command.id, 31)
    assert polled(api) == []
    response = api.post(result_path(command.id), json=result)
    assert response.status_code == 200
    assert response.json()["status"] == result["status"]
    row = stored(database, command.id)
    assert (row["status"], row["result"]) == (result["status"], result)
    assert polled(api) == []


# --- 9. Golirea serii ---


def test_the_sequence_goes_on_after_a_reset(api, database):
    before = enqueue(api)
    assert api.post("/v1/simulation/reset").status_code == 204
    assert polled(api) == []
    assert database.execute("SELECT count(*) FROM simulation_commands").fetchone()[0] == 0
    after = enqueue(api)
    assert after.sequence > before.sequence
    response = api.post(result_path(before.id), json=APPLIED)
    assert response.status_code == 404


# --- 10. Alte rulări ---


@pytest.fixture
def other_event(database):
    """Un al doilea eveniment, copiat după cel demo, șters la sfârșit cu tot cu comenzile lui."""
    columns = "name, timezone, starts_at, ends_at, venue_name, venue_location, approach_thresholds_m, simulated"
    database.execute(
        f"INSERT INTO events (id, {columns}) SELECT 'alt-festival', {columns} FROM events WHERE id = %s",
        [EVENT],
    )
    try:
        yield "alt-festival"
    finally:
        database.execute("DELETE FROM simulation_commands WHERE event_id = 'alt-festival'")
        database.execute("DELETE FROM events WHERE id = 'alt-festival'")


def test_commands_of_other_runs_expire(api, database, other_event):
    add_picture(database, "run-a")
    run_a = enqueue(api)
    database.execute("DELETE FROM operations_snapshots")
    no_run = enqueue(api)
    add_picture(database, "run-b")
    run_b = enqueue(api)
    database.execute("DELETE FROM operations_snapshots")
    add_picture(database, "run-a")
    answered = enqueue(api)
    api.post(result_path(answered.id), json=APPLIED)
    # Aceeași rulare, alt eveniment: nu se atinge.
    elsewhere = uuid4()
    database.execute(
        "INSERT INTO simulation_commands (id, event_id, run_id, issuer, action) VALUES (%s, %s, 'run-a', 'agent', %s)",
        [elsewhere, other_event, Jsonb(LANES)],
    )

    expired = call(api, commands.expire_other_runs, EVENT, "run-b")
    assert set(expired) == {run_a.id, no_run.id}
    assert {name: stored(database, command.id)["status"] for name, command in (
        ("run_a", run_a), ("no_run", no_run), ("run_b", run_b), ("answered", answered),
    )} == {"run_a": "expired", "no_run": "expired", "run_b": "pending", "answered": "applied"}  # fmt: skip
    assert stored(database, elsewhere)["status"] == "pending"
    assert [command["id"] for command in polled(api)] == [str(run_b.id), str(elsewhere)]


def test_a_late_result_for_a_command_of_another_run_is_kept(api, database):
    add_picture(database, "run-a")
    command = enqueue(api)
    assert call(api, commands.expire_other_runs, EVENT, "run-b") == [command.id]
    response = api.post(result_path(command.id), json=REFUSED)
    assert response.status_code == 200
    assert stored(database, command.id)["status"] == "refused"


# --- 11. `run_id` și `issued_at` ---


def test_enqueue_stamps_the_run_and_the_event_clock(api, database):
    paused = {"now": "2025-07-12T19:00:00Z", "speed": 1, "running": False}
    assert api.put("/v1/simulation/clock", json=paused).status_code == 200
    add_picture(database, "seara-agent-7f3a")
    command = enqueue(api)
    assert command.run_id == "seara-agent-7f3a"
    row = stored(database, command.id)
    assert row["run_id"] == "seara-agent-7f3a"
    assert row["issued_at"] == datetime(2025, 7, 12, 19, tzinfo=UTC)
    assert polled(api)[0]["run_id"] == "seara-agent-7f3a"


def test_without_a_picture_the_run_is_absent(api, database):
    command = enqueue(api)
    assert command.run_id is None and stored(database, command.id)["run_id"] is None
    assert stored(database, command.id)["issued_at"] is not None
    assert "run_id" not in polled(api)[0]
    assert "null" not in api.get(POLL).text


# --- 12. Concurență ---


def race(api, command_id, *bodies):
    engine = api.app.state.engine

    async def together():
        return await asyncio.gather(
            *(commands.report(engine, command_id, RESULT.validate_python(body)) for body in bodies),
            return_exceptions=True,
        )

    return api.portal.call(together)


def test_the_same_result_racing_is_stored_once(api, database):
    command = enqueue(api)
    answers = race(api, command.id, APPLIED, APPLIED)
    assert all(isinstance(answer, schemas.SimulationCommand) for answer in answers)
    assert answers[0] == answers[1]
    assert stored(database, command.id)["result"] == APPLIED


def test_different_results_racing_keep_exactly_one(api, database):
    command = enqueue(api)
    answers = race(api, command.id, APPLIED, REFUSED)
    kept = [answer for answer in answers if isinstance(answer, schemas.SimulationCommand)]
    refused = [answer for answer in answers if isinstance(answer, ApiError)]
    assert len(kept) == 1 and len(refused) == 1
    assert refused[0].status == 409
    row = stored(database, command.id)
    assert row["status"] == kept[0].status
    assert row["result"] == (APPLIED if kept[0].status == "applied" else REFUSED)


def test_a_poller_following_after_misses_no_command_while_many_are_enqueued(api):
    """Zece tranzacții pun comenzi în coadă deodată și se încheie în altă ordine decât au început.

    Un cititor care cere mereu `after` = ultimul `sequence` văzut le primește pe toate: fără
    `order_lock`, o tranzacție care a luat un număr mai mic și s-a încheiat mai târziu ar fi sărită.
    """
    engine = api.app.state.engine
    action = ACTION.validate_python(LANES)
    delays = [0.09, 0.0, 0.07, 0.01, 0.05, 0.03, 0.08, 0.02, 0.06, 0.04]

    async def one(delay):
        async with engine.begin() as connection:
            command = await commands.enqueue(
                connection, event_id=EVENT, issuer="agent", action=action
            )
            # Tranzacția rămâne deschisă după ce a luat numărul.
            await asyncio.sleep(delay)
        return command.sequence

    async def poller(done):
        seen, cursor = [], 0
        while not (done.is_set() and len(seen) == len(delays)):
            page = await commands.pending(engine, cursor)
            seen += [command.sequence for command in page.commands]
            cursor = max([cursor, *seen])
            await asyncio.sleep(0.005)
        return seen

    async def together():
        done = asyncio.Event()
        watching = asyncio.ensure_future(poller(done))
        sequences = await asyncio.gather(*(one(delay) for delay in delays))
        done.set()
        return sequences, await asyncio.wait_for(watching, timeout=10)

    sequences, seen = api.portal.call(together)
    assert len(set(sequences)) == len(delays)
    assert sorted(seen) == sorted(sequences)


def test_a_later_enqueue_waits_until_an_open_one_commits(api):
    """Numerele devin vizibile în ordinea în care au fost luate: nimic nu se sare la `after`."""
    engine = api.app.state.engine
    action = ACTION.validate_python(LANES)

    async def scenario():
        async with engine.connect() as connection_a:
            transaction = await connection_a.begin()
            first = await commands.enqueue(
                connection_a, event_id=EVENT, issuer="agent", action=action
            )

            async def enqueue_b():
                async with engine.begin() as connection_b:
                    return await commands.enqueue(
                        connection_b, event_id=EVENT, issuer="agent", action=action
                    )

            task = asyncio.ensure_future(enqueue_b())
            # Cât A este deschisă, B stă la `order_lock` și coada nu arată nimic. Fără blocare,
            # B s-ar încheia întâi: se vede imediat, fără să depindă de vreo durată.
            waiting = asyncio.ensure_future(waiting_at_a_lock(engine))
            await asyncio.wait({task, waiting}, return_when=asyncio.FIRST_COMPLETED)
            finished_early = task.done()
            waiting.cancel()
            during = await commands.pending(engine)
            await transaction.commit()
            second = await asyncio.wait_for(task, timeout=10)
        return first, second, finished_early, during

    first, second, finished_early, during = api.portal.call(scenario)
    assert not finished_early
    assert during.commands == []
    assert second.sequence > first.sequence
    assert [command["id"] for command in polled(api, after=first.sequence)] == [str(second.id)]
    assert [command["id"] for command in polled(api)] == [str(first.id), str(second.id)]


def test_the_order_lock_has_its_own_key():
    assert commands.ORDER_KEY != evening_lock.KEY


# --- 13. Nimic nu numește o persoană ---


@pytest.mark.parametrize(
    "body",
    [
        {**APPLIED, "staff_ids": ["a1"]},
        {**APPLIED, "effect": {"staff_moved": 1, "staff_ids": ["a1"]}},
        {**REFUSED, "staff_ids": ["a1"]},
        {**REFUSED, "reason": {**REFUSED["reason"], "staff_ids": ["a1"]}},
    ],
    ids=["applied", "effect", "refused", "reason"],
)
def test_a_result_naming_staff_is_rejected(api, database, body):
    command = enqueue(api)
    response = api.post(result_path(command.id), json=body)
    assert response.status_code == 422
    assert stored(database, command.id)["result"] is None


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_an_action_naming_staff_is_rejected(path):
    action = json.loads(path.read_text())["action"]
    with pytest.raises(ValidationError):
        ACTION.validate_python({**action, "staff_ids": ["a1"]})


# --- Funcții pure ---


def test_the_verdict_follows_the_stored_status():
    applied, refused = RESULT.validate_python(APPLIED), RESULT.validate_python(REFUSED)
    assert commands.verdict(None, applied) == "store"
    assert commands.verdict(APPLIED, applied) == "repeat"
    assert commands.verdict({**APPLIED, "applied_at": "2025-07-12T20:00:00Z"}, applied) == "repeat"
    assert commands.verdict(APPLIED, refused) == "conflict"
    assert commands.verdict(REFUSED, applied) == "conflict"


@pytest.mark.parametrize(
    "notified, kept",
    [
        ({"hidden": False, "value": 0}, {"hidden": False, "value": 0}),
        ({"hidden": False, "value": 3}, {"hidden": True}),
        ({"hidden": False, "value": 9}, {"hidden": True}),
        ({"hidden": False, "value": 10}, {"hidden": False, "value": 10}),
        ({"hidden": True, "value": 40}, {"hidden": True}),
        ({"hidden": False}, {"hidden": True}),
    ],
    ids=["zero", "three", "nine", "ten", "hidden-with-value", "shown-without-value"],
)
def test_the_notified_count_follows_the_threshold(notified, kept):
    assert commands.normalise_notified(notified) == kept


def test_the_expiry_is_a_setting_of_30_seconds():
    assert commands.COMMAND_EXPIRY_SECONDS == 30


# --- Un tablou al altei rulări (`operations.store`) ---

OPERATIONS = "/v1/simulation/operations"


def put_picture(api, run_id: str, as_of: str = "2025-07-12T18:00:00Z") -> None:
    """Un tablou fără locuri numite, deci valid oricând, al rulării `run_id`."""
    body = json.loads((REPO / "contracts/examples/operations/empty-start.json").read_text())
    response = api.put(OPERATIONS, json={**body, "run_id": run_id, "as_of": as_of})
    assert response.status_code == 204


def statuses(database, *queued) -> list[str]:
    return [stored(database, command.id)["status"] for command in queued]


def straggler(database, run_id: str, event_id: str = EVENT):
    """O comandă `pending` a altei rulări, scrisă direct în bază."""
    command_id = uuid4()
    database.execute(
        "INSERT INTO simulation_commands (id, event_id, run_id, issuer, action) "
        "VALUES (%s, %s, %s, 'agent', %s)",
        [command_id, event_id, run_id, Jsonb(LANES)],
    )
    return command_id


def test_a_picture_of_a_new_run_expires_the_old_runs_commands(api, database):
    put_picture(api, "run-a")
    first, second = enqueue(api), enqueue(api)
    assert first.run_id == second.run_id == "run-a"
    put_picture(api, "run-b")
    assert polled(api) == []
    assert statuses(database, first, second) == ["expired", "expired"]
    # Un rezultat întârziat se păstrează.
    response = api.post(result_path(first.id), json=APPLIED)
    assert response.status_code == 200
    assert statuses(database, first) == ["applied"]
    # O comandă pusă în coadă după tablou este a rulării noi și așteaptă.
    fresh = enqueue(api)
    assert fresh.run_id == "run-b"
    assert [command["id"] for command in polled(api)] == [str(fresh.id)]
    assert polled(api)[0]["run_id"] == "run-b"


def test_a_second_picture_of_the_new_run_expires_nothing_new(api, database):
    put_picture(api, "run-a")
    old = enqueue(api)
    put_picture(api, "run-b")
    new = enqueue(api)
    put_picture(api, "run-b", as_of="2025-07-12T18:00:05Z")
    assert statuses(database, old, new) == ["expired", "pending"]
    assert [command["id"] for command in polled(api)] == [str(new.id)]


def test_a_picture_of_the_same_run_expires_nothing(api, database):
    put_picture(api, "run-a")
    queued = enqueue(api)
    put_picture(api, "run-a", as_of="2025-07-12T18:00:05Z")
    assert statuses(database, queued) == ["pending"]
    assert [command["id"] for command in polled(api)] == [str(queued.id)]


def test_an_ignored_picture_expires_nothing(api, database):
    put_picture(api, "run-a")
    queued = enqueue(api)
    other_run = straggler(database, "run-z")
    # Mai vechi, din aceeași rulare: ignorat, deci nicio comandă nu expiră, nici cea a altei rulări.
    put_picture(api, "run-a", as_of="2025-07-12T17:59:59Z")
    assert statuses(database, queued) == ["pending"]
    assert stored(database, other_run)["status"] == "pending"
    # Același tablou, păstrat de data aceasta: comanda altei rulări expiră.
    put_picture(api, "run-a", as_of="2025-07-12T18:00:01Z")
    assert stored(database, other_run)["status"] == "expired"
    assert statuses(database, queued) == ["pending"]


def test_a_new_run_leaves_another_events_commands_alone(api, database, other_event):
    elsewhere = straggler(database, "run-a", other_event)
    put_picture(api, "run-a")
    queued = enqueue(api)
    put_picture(api, "run-b")
    assert statuses(database, queued) == ["expired"]
    assert stored(database, elsewhere)["status"] == "pending"
    assert [command["id"] for command in polled(api)] == [str(elsewhere)]


# --- Golirea serii și citirea cozii (blocarea serii înaintea oricărui rând) ---

RESET = "/v1/simulation/reset"


def fill_applied(database, count: int) -> None:
    """Comenzi cu rezultat, ca planul citirii să folosească indexul `(status, sequence)`."""
    database.execute(
        "INSERT INTO simulation_commands (id, event_id, run_id, issuer, action, status, result) "
        "SELECT gen_random_uuid(), %s, 'run-a', 'agent', %s, 'applied', %s "
        "FROM generate_series(1, %s)",
        [EVENT, Jsonb(LANES), Jsonb(APPLIED), count],
    )


def stale(database):
    """O comandă `pending` care a trecut de termen."""
    command_id = uuid4()
    database.execute(
        "INSERT INTO simulation_commands (id, event_id, run_id, issuer, action, created_at) "
        "VALUES (%s, %s, 'run-a', 'agent', %s, now() - interval '5 minutes')",
        [command_id, EVENT, Jsonb(LANES)],
    )
    return command_id


def shuffled_stale(database, count: int) -> list:
    """Comenzi expirate a căror ordine în tabel este inversa ordinii din index.

    Fiecare UPDATE mută rândul la capătul tabelului, deci golirea (care șterge în ordinea din
    tabel) și citirea cozii (care merge pe index, după `sequence`) le iau în ordini opuse.
    """
    created = [stale(database) for _ in range(count)]
    for command_id in reversed(created):
        database.execute(
            "UPDATE simulation_commands SET created_at = created_at - interval '1 second' "
            "WHERE id = %s",
            [command_id],
        )
    database.execute("ANALYZE simulation_commands")
    return created


def answer(api, method: str, path: str):
    """Codul răspunsului sau excepția ridicată de server, ca text."""
    try:
        return getattr(api, method)(path).status_code
    except Exception as error:  # noqa: BLE001 — testul vrea să vadă orice eroare
        return f"{type(error).__name__}: {str(error)[:200]}"


def waits(postgres_dsn, wait_event: str, timeout: float = 10.0) -> None:
    """Așteaptă până când o tranzacție stă la o blocare de felul dat (`pg_stat_activity`).

    `advisory` este blocarea serii; `transactionid` este un rând ținut de altă tranzacție.
    Fiecare întrebare este o tranzacție nouă, deci vede starea de acum.
    """
    deadline = time.monotonic() + timeout
    with psycopg.connect(postgres_dsn, autocommit=True) as watcher:
        while not watcher.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
            "AND wait_event_type = 'Lock' AND wait_event = %s",
            [wait_event],
        ).fetchone()[0]:
            assert time.monotonic() < deadline, f"nicio tranzacție nu stă la {wait_event}"
            time.sleep(0.01)


def test_a_reset_racing_a_poll_never_deadlocks(api, database, postgres_dsn):
    """Scenariul verificării: citirea ia rândurile pe index, golirea în ordinea din tabel.

    A treia conexiune ține o comandă din mijloc, ca citirea să rămână la jumătatea rândurilor cât
    pornește golirea. Fără blocarea serii la citire, cele două se blocau reciproc. Nimic nu
    doarme: testul așteaptă până când baza arată fiecare tranzacție la blocarea ei.
    """
    fill_applied(database, 10_000)
    # Ordinea din tabel este C, B, A, iar cea din index A, B, C: rândul ținut este B.
    middle = shuffled_stale(database, 3)[1]
    finished: list[str] = []

    def timed(name, method, path):
        try:
            return answer(api, method, path)
        finally:
            finished.append(name)

    with ThreadPoolExecutor(2) as pool:
        holder = psycopg.connect(postgres_dsn)
        try:
            holder.execute("SELECT 1 FROM simulation_commands WHERE id = %s FOR UPDATE", [middle])
            poll = pool.submit(timed, "poll", "get", POLL)
            # Citirea a luat blocarea serii și stă la rândul B.
            waits(postgres_dsn, "transactionid")
            reset = pool.submit(timed, "reset", "post", RESET)
            # Ordinea în care au luat blocările: citirea ține blocarea serii și stă la rândul B;
            # golirea stă la blocarea serii, deci nu a atins niciun rând. Niciuna nu s-a încheiat.
            waits(postgres_dsn, "advisory")
            assert finished == []
        finally:
            # Eliberează rândul B și când testul pică, altfel firele ar aștepta la nesfârșit.
            holder.close()
        results = (poll.result(timeout=30), reset.result(timeout=30))
    assert results == (200, 204)
    assert database.execute("SELECT count(*) FROM simulation_commands").fetchone() == (0,)


def test_polls_and_resets_racing_never_raise(api, database):
    fill_applied(database, 2_000)
    shuffled_stale(database, 10)
    calls = [("get", POLL)] * 20 + [("post", RESET)] * 5
    # Golirile printre citiri, nu toate la sfârșit.
    calls = [calls[index] for index in (0, 20, 1, 2, 3, 21, 4, 5, 6, 7, 22, 8, 9, 10, 11, 23,
                                        12, 13, 14, 15, 24, 16, 17, 18, 19)]  # fmt: skip
    with ThreadPoolExecutor(8) as pool:
        futures = [pool.submit(answer, api, method, path) for method, path in calls]
        results = [future.result(timeout=60) for future in futures]
    assert results == [200 if method == "get" else 204 for method, _ in calls]


def test_a_poll_with_nothing_to_expire_does_not_wait_for_writers(api):
    """Blocarea serii este comună între cei care scriu: o citire nu așteaptă un `enqueue` deschis
    și nici o altă citire deschisă."""
    engine = api.app.state.engine
    action = ACTION.validate_python(LANES)

    async def scenario():
        async with engine.connect() as writer, engine.connect() as other_poll:
            writing = await writer.begin()
            await commands.enqueue(writer, event_id=EVENT, issuer="agent", action=action)
            polling = await other_poll.begin()
            await commands.expire_stale(other_poll)
            # Amândouă țin blocarea serii (și `enqueue` pe cea de ordine) până la commit.
            page = await asyncio.wait_for(commands.pending(engine), timeout=2)
            await polling.commit()
            await writing.commit()
        return page

    assert api.portal.call(scenario).commands == []
    assert len(polled(api)) == 1


def test_expire_stale_can_be_called_alone(api, database):
    command = enqueue(api)
    age(database, command.id, 31)
    assert call(api, commands.expire_stale) == [command.id]
    assert stored(database, command.id)["status"] == "expired"


# --- Un `enqueue` și un tablou al altei rulări deodată (#348) ---
# Nimic nu doarme: testele așteaptă până când baza arată că o tranzacție stă la o blocare.

PICTURE = json.loads((REPO / "contracts/examples/operations/empty-start.json").read_text())


def picture_of(run_id: str, as_of: str = "2025-07-12T18:00:00Z") -> schemas.OperationsUpdate:
    return schemas.OperationsUpdate.model_validate({**PICTURE, "run_id": run_id, "as_of": as_of})


async def waiting_at_a_lock(engine, count: int = 1, timeout: float = 10.0) -> None:
    """Așteaptă până când cel puțin `count` alte tranzacții stau la o blocare (`pg_stat_activity`)."""
    query = text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    deadline = time.monotonic() + timeout
    while True:
        # O tranzacție nouă la fiecare întrebare: într-una singură, `pg_stat_activity` nu se schimbă.
        async with engine.connect() as watcher:
            if await watcher.scalar(query) >= count:
                return
        assert time.monotonic() < deadline, "nicio tranzacție nu așteaptă o blocare"
        await asyncio.sleep(0.01)


def test_a_picture_of_a_new_run_waits_for_an_open_enqueue_and_expires_its_command(api, database):
    """Reproducerea din #348: comanda este pusă în coadă cu `run-a` și tranzacția rămâne deschisă
    cât sosește tabloul cu `run-b`. Tabloul așteaptă commit-ul și apoi expiră comanda."""
    engine = api.app.state.engine
    put_picture(api, "run-a")

    async def scenario():
        async with engine.connect() as connection:
            transaction = await connection.begin()
            queued = await commands.enqueue(
                connection, event_id=EVENT, issuer="agent", action=ACTION.validate_python(LANES)
            )
            storing = asyncio.ensure_future(operations.store(engine, picture_of("run-b")))
            await waiting_at_a_lock(engine)
            assert not storing.done()
            await transaction.commit()
            return queued, await asyncio.wait_for(storing, timeout=10)

    queued, kept = api.portal.call(scenario)
    assert (queued.run_id, kept) == ("run-a", True)
    assert statuses(database, queued) == ["expired"]
    assert database.execute("SELECT run_id FROM operations_snapshots").fetchone() == ("run-b",)
    assert polled(api) == []


def test_an_enqueue_waits_for_a_picture_being_stored_and_takes_its_run(api, database, postgres_dsn):
    """Ordinea inversă: tabloul cu `run-b` și-a scris rândul și tranzacția lui e încă deschisă.

    Tabloul rămâne deschis fiindcă o altă conexiune ține o comandă veche pe care trebuie să o
    expire. `enqueue` așteaptă tabloul și ia `run-b`; nicio comandă a lui `run-a` nu mai așteaptă.
    """
    engine = api.app.state.engine
    put_picture(api, "run-a")
    old = enqueue(api)
    holder = psycopg.connect(postgres_dsn)
    try:
        holder.execute("SELECT 1 FROM simulation_commands WHERE id = %s FOR UPDATE", [old.id])

        async def scenario():
            storing = asyncio.ensure_future(operations.store(engine, picture_of("run-b")))
            # Tabloul și-a scris rândul și stă la comanda ținută.
            await waiting_at_a_lock(engine)
            queuing = asyncio.ensure_future(_enqueue(engine))
            # Și `enqueue` stă: la rândul tabloului.
            await waiting_at_a_lock(engine, 2)
            assert not queuing.done()
            await asyncio.to_thread(holder.commit)
            return await asyncio.wait_for(storing, 10), await asyncio.wait_for(queuing, 10)

        kept, fresh = api.portal.call(scenario)
    finally:
        holder.close()
    assert kept is True
    assert fresh.run_id == "run-b"
    assert statuses(database, old, fresh) == ["expired", "pending"]
    assert [(command["id"], command["run_id"]) for command in polled(api)] == [
        (str(fresh.id), "run-b")
    ]


async def _enqueue(engine) -> schemas.SimulationCommand:
    async with engine.begin() as connection:
        return await commands.enqueue(
            connection, event_id=EVENT, issuer="agent", action=ACTION.validate_python(LANES)
        )


def test_the_first_picture_of_the_evening_waits_for_an_open_enqueue(api, database):
    """Fără tablou nu există rând de blocat: primul tablou ia `order_lock`, deci așteaptă și el
    comanda deschisă (fără rulare) și o expiră."""
    engine = api.app.state.engine

    async def scenario():
        async with engine.connect() as connection:
            transaction = await connection.begin()
            queued = await commands.enqueue(
                connection, event_id=EVENT, issuer="agent", action=ACTION.validate_python(LANES)
            )
            storing = asyncio.ensure_future(operations.store(engine, picture_of("run-b")))
            await waiting_at_a_lock(engine)
            assert not storing.done()
            await transaction.commit()
            return queued, await asyncio.wait_for(storing, timeout=10)

    queued, kept = api.portal.call(scenario)
    assert (queued.run_id, kept) == (None, True)
    assert statuses(database, queued) == ["expired"]
    assert polled(api) == []


def test_mixed_writers_never_deadlock_and_never_leave_a_command_of_a_replaced_run(api, database):
    """O căutare: peste 1.000 de operații amestecate, câte 24 deodată, cu sămânță fixă.

    Puneri în coadă, tablouri a două rulări (și unele mai vechi, ignorate), citiri ale cozii,
    expirări forțate, rezultate și goliri. Nicio eroare de server și niciun impas; după fiecare
    lot, nicio comandă `pending` nu este a altei rulări decât tabloul păstrat.
    """
    engine = api.app.state.engine
    random = Random(348)
    action = ACTION.validate_python(LANES)
    seen: list = []
    clock = iter(range(1_000_000))

    async def poll():
        await commands.pending(engine)

    async def force_expiry():
        async with engine.begin() as connection:
            await commands.expire_stale(connection, datetime.now(UTC) + timedelta(minutes=5))

    async def put():
        second = next(clock) - random.randint(0, 3)  # uneori mai vechi: ignorat
        moment = (datetime(2025, 7, 12, 18, tzinfo=UTC) + timedelta(seconds=second)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        await operations.store(engine, picture_of(random.choice(("run-a", "run-b")), moment))

    async def queue():
        async with engine.begin() as connection:
            command = await commands.enqueue(connection, event_id=EVENT, issuer="agent", action=action)
        seen.append(command.id)

    async def result():
        if seen:
            body = random.choice((APPLIED, REFUSED))
            await commands.report(engine, random.choice(seen), RESULT.validate_python(body))

    async def reset():
        await simulation.reset(engine)

    kinds = [queue] * 6 + [put] * 6 + [poll] * 4 + [force_expiry] * 2 + [result] * 4 + [reset]
    failures: list[str] = []

    async def one(kind):
        try:
            await kind()
        except ApiError as error:
            if error.status >= 500:
                failures.append(f"{kind.__name__}: {error.status}")
        except Exception as error:  # noqa: BLE001 — orice altă eroare ar fi un 500
            failures.append(f"{kind.__name__}: {type(error).__name__}: {str(error)[:120]}")

    async def search():
        done = 0
        while done < 1_008:
            batch = [random.choice(kinds) for _ in range(24)]
            await asyncio.gather(*(one(kind) for kind in batch))
            done += len(batch)
            async with engine.connect() as connection:
                stray = await connection.scalar(text(
                    "SELECT count(*) FROM simulation_commands c JOIN operations_snapshots s "
                    "ON s.event_id = c.event_id "
                    "WHERE c.status = 'pending' AND c.run_id IS DISTINCT FROM s.run_id"
                ))  # fmt: skip
            assert stray == 0, f"după {done} operații: {stray} comenzi ale altei rulări"
        return done

    done = api.portal.call(search)
    assert done >= 1_000
    assert failures == []
