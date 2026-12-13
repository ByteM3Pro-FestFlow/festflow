"""Deciziile agentului: păstrarea, acceptul, respingerea, anularea și trecerea periodică (D1–D13).

Ceasul evenimentului stă (`running: false`) la START, deci tabloul trimis după aceea rămâne la zi
și momentele nu se mișcă singure; un test mută ceasul cu un nou `PUT /v1/simulation/clock`.
Termenul comenzilor (secunde reale) se mută scriind `created_at` direct în bază: nimic nu doarme.
Deciziile intră prin `decisions.record`, ca din bucla agentului de mai târziu.
"""

import ast
import asyncio
import copy
import functools
import json
import os
import random
import threading
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from pydantic import TypeAdapter

from festflow import config, schemas
from festflow.services import clock as event_clock
from festflow.services import commands, decisions, evening_lock, guardrails, live, operations
from tests.conftest import BACKEND, TOKEN
from tests.test_contract import CONTRACT
from tests.test_operations import peak

EVENT = "beach-please-2025"
OTHER = "alt-festival"
START = "2025-07-12T18:30:00Z"
DECISIONS = f"/v1/events/{EVENT}/agent/decisions"
ACTION = TypeAdapter(schemas.Action)

MOVE = {
    "kind": "move_staff", "role": "gate", "count": 2,
    "from": {"kind": "gate", "id": "poarta-arena"}, "to": {"kind": "gate", "id": "poarta-vest"},
}  # fmt: skip
NOTIFY = {
    "kind": "notify_visitors",
    "target": {"kind": "gate", "id": "poarta-vest"},
    "suggest": {"kind": "gate", "id": "poarta-est"},
    "message": "La Acces rapid Est se intră mai repede acum.",
}
LANES = {"kind": "set_gate_lanes", "gate_id": "poarta-est", "lanes": 3}
EVIDENCE = [
    {
        "metric": "gate.arriving_15m", "label": "Sosiri în 15 minute", "unit": "people",
        "place": {"kind": "gate", "id": "poarta-vest", "name": "Acces rapid Vest"},
        "estimate": {"hidden": False, "people": 1612, "devices": 322},
        "source": "gate_staffing", "as_of": "2025-07-12T18:30:00Z",
    },
    {
        "metric": "gate.gap", "label": "Angajați lipsă", "unit": "staff",
        "place": {"kind": "gate", "id": "poarta-vest", "name": "Acces rapid Vest"},
        "value": 2, "source": "gate_staffing", "as_of": "2025-07-12T18:30:00Z",
    },
]  # fmt: skip


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def text(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def after(seconds: float, base: str = START) -> str:
    return text(moment(base) + timedelta(seconds=seconds))


def pool_move(count: int, to: dict, role: str = "gate") -> dict:
    return {"kind": "move_staff", "role": role, "count": count, "to": to}


def draft(*actions: dict, kind: str = "action", question: str | None = None) -> decisions.Draft:
    return decisions.Draft(
        kind=kind,
        trigger=schemas.DecisionTrigger(kind="heartbeat"),
        summary="Coada de la Acces rapid Vest crește.",
        reasoning="Sosesc mulți oameni, iar poarta are un singur angajat.",
        evidence=[schemas.Evidence.model_validate(item) for item in EVIDENCE],
        actions=[ACTION.validate_python(action) for action in actions],
        question=question,
        model="claude-opus-5-5",
    )


def dumped(decision: schemas.Decision) -> dict:
    return decision.model_dump(mode="json", exclude_none=True)


# --- Pregătirea ---


def set_clock(api, now: str = START) -> None:
    response = api.put("/v1/simulation/clock", json={"now": now, "speed": 1, "running": False})
    assert response.status_code == 200, response.text


def set_mode(api, mode: str) -> None:
    assert api.put(f"/v1/events/{EVENT}/agent/mode", json={"mode": mode}).status_code == 200


def send_picture(api, picture: dict | None = None, **changes) -> None:
    response = api.put("/v1/simulation/operations", json=picture or peak(**changes))
    assert response.status_code == 204, response.text


def arena_with(present: int, **changes) -> dict:
    """Tabloul de vârf, cu atâția angajați de poartă la Poarta Arenei."""
    picture = copy.deepcopy(peak(**changes))
    post = next(post for post in picture["posts"] if post["place"]["id"] == "poarta-arena")
    post["present"] = present
    post["staff"][0]["present"] = present
    return picture


@pytest.fixture
def world(api, database):
    """Ceasul oprit la START și tabloul de vârf, la zi; modul agentului `off`."""
    set_clock(api)
    send_picture(api)
    return api


@pytest.fixture
def heard(monkeypatch):
    """Mesajele live trimise de servicii, în ordine: `(event_id, nume, date)`."""
    messages = []
    monkeypatch.setattr(live, "publish", lambda *message: messages.append(message))
    return messages


def decision_messages(heard) -> list[schemas.Decision]:
    return [data for _, name, data in heard if name == "decision"]


def record(api, *actions: dict, **values) -> dict:
    engine = api.app.state.engine
    return dumped(api.portal.call(decisions.record, engine, EVENT, draft(*actions, **values)))


def tick(api) -> None:
    api.portal.call(decisions.tick, api.app.state.engine, EVENT)


def fetch(api, decision_id) -> dict:
    response = api.get(f"{DECISIONS}/{decision_id}")
    assert response.status_code == 200, response.text
    return response.json()


def post(api, decision_id, verb: str):
    return api.post(f"{DECISIONS}/{decision_id}/{verb}")


def queued(database, decision_id=None) -> list[dict]:
    """Comenzile, în ordinea `sequence`; doar ale deciziei, dacă este dată."""
    where, values = ("WHERE decision_id = %s", [decision_id]) if decision_id else ("", [])
    rows = database.execute(
        "SELECT id, sequence, issuer, purpose, action, status, action_id, issued_at"
        f" FROM simulation_commands {where} ORDER BY sequence",
        values,
    ).fetchall()
    names = ("id", "sequence", "issuer", "purpose", "action", "status", "action_id", "issued_at")
    return [dict(zip(names, row, strict=True)) for row in rows]


def applied(at: str = "2025-07-12T18:30:40Z", **effect) -> dict:
    body = {"status": "applied", "applied_at": at}
    if effect:
        body["effect"] = effect
    return body


def refused(code: str = "no_staff_available", at: str = "2025-07-12T18:30:40Z") -> dict:
    return {
        "status": "refused", "applied_at": at,
        "reason": {"code": code, "message": "La Poarta Arenei nu este niciun angajat liber."},
    }  # fmt: skip


def report(api, command_id, body: dict) -> None:
    response = api.post(f"/v1/simulation/commands/{command_id}/result", json=body)
    assert response.status_code == 200, response.text


def expire(database, command_id, seconds: float = 31) -> None:
    """Comanda a fost pusă în coadă acum `seconds` secunde reale."""
    database.execute(
        "UPDATE simulation_commands SET created_at = now() - make_interval(secs => %s)"
        " WHERE id = %s",
        [seconds, command_id],
    )


def stale_picture(database, seconds: float = 300) -> None:
    database.execute(
        "UPDATE operations_snapshots SET received_at = received_at - make_interval(secs => %s)",
        [seconds],
    )


def applied_move(api, database, action=MOVE, at="2025-07-12T18:30:40Z") -> tuple[dict, dict]:
    """O mutare executată singură și aplicată de simulator; întoarce decizia și comanda ei."""
    set_mode(api, "autonomous")
    decision = record(api, action)
    (command,) = queued(database, decision["id"])
    report(api, command["id"], applied(at, staff_moved=action["count"]))
    return fetch(api, decision["id"]), command


# --- 1. Rutele, contractul, 404 și 401 ---


ROUTES = [
    ("/v1/events/{event_id}/agent/decisions", "get", "listDecisions"),
    ("/v1/events/{event_id}/agent/decisions/{decision_id}", "get", "getDecision"),
    ("/v1/events/{event_id}/agent/decisions/{decision_id}/accept", "post", "acceptDecision"),
    ("/v1/events/{event_id}/agent/decisions/{decision_id}/reject", "post", "rejectDecision"),
    ("/v1/events/{event_id}/agent/decisions/{decision_id}/undo", "post", "undoDecision"),
]


@pytest.mark.parametrize("path, method, operation_id", ROUTES)
def test_1_the_five_routes_are_exported_as_in_the_contract(path, method, operation_id):
    from tests.test_contract import EXPORTED, operation

    assert EXPORTED["paths"][path][method]["operationId"] == operation_id
    assert operation(EXPORTED, path, method) == operation(CONTRACT, path, method)


def test_1_unknown_event_or_decision_is_404(world, database, other_event):
    decision = record(world, MOVE)
    missing = uuid4()
    assert world.get("/v1/events/nu-exista/agent/decisions").status_code == 404
    assert world.get(f"/v1/events/nu-exista/agent/decisions/{decision['id']}").status_code == 404
    assert world.get(f"{DECISIONS}/{missing}").status_code == 404
    for verb in ("accept", "reject", "undo"):
        assert post(world, missing, verb).status_code == 404
        response = world.post(f"/v1/events/{other_event}/agent/decisions/{decision['id']}/{verb}")
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"
    # O decizie a altui eveniment nu există pentru acesta.
    elsewhere = f"/v1/events/{other_event}/agent/decisions/{decision['id']}"
    assert world.get(elsewhere).status_code == 404
    listed = world.get(f"/v1/events/{other_event}/agent/decisions").json()
    assert listed["decisions"] == [] and listed["revision"] == 0
    # Un id care nu este UUID: 404 la citire, 422 la scriere (contractul are 422 doar acolo).
    assert world.get(f"{DECISIONS}/nu-e-uuid").status_code == 404
    assert post(world, "nu-e-uuid", "accept").status_code == 422


def test_1_without_a_token_every_route_is_401(world):
    decision = record(world, MOVE)

    def every_route() -> list[int]:
        codes = [
            world.get(DECISIONS).status_code,
            world.get(f"{DECISIONS}/{decision['id']}").status_code,
        ]
        verbs = ("accept", "reject", "undo")
        codes += [post(world, decision["id"], verb).status_code for verb in verbs]
        return codes

    token = world.headers["Authorization"]
    try:
        # Z7: fără niciun antet `Authorization`, apoi cu un token greșit.
        del world.headers["Authorization"]
        assert "Authorization" not in world.headers
        assert every_route() == [401] * 5
        world.headers["Authorization"] = "Bearer gresit"
        assert every_route() == [401] * 5
    finally:
        world.headers["Authorization"] = token
    assert fetch(world, decision["id"])["actions"][0]["status"] == "proposed"


@pytest.fixture
def other_event(database):
    columns = (
        "name, timezone, starts_at, ends_at, venue_name, venue_location, approach_thresholds_m,"
        " simulated"
    )
    database.execute(
        f"INSERT INTO events (id, {columns}) SELECT %s, {columns} FROM events WHERE id = %s",
        [OTHER, EVENT],
    )
    try:
        yield OTHER
    finally:
        database.execute("DELETE FROM events WHERE id = %s", [OTHER])


# --- 2. D1: record ---


def test_d1_autonomous_move_executes_and_notification_is_proposed(world, database):
    set_mode(world, "autonomous")
    decision = record(world, MOVE, NOTIFY)
    move, notify = decision["actions"]
    assert decision["status"] == "proposed" and decision["mode"] == "autonomous"
    assert move["status"] == "executing" and move["autonomy"] == "automatic"
    assert "expires_at" not in move
    (command,) = queued(database, decision["id"])
    assert command["status"] == "pending" and command["issuer"] == "agent"
    assert command["purpose"] == "apply" and str(command["id"]) == move["command_id"]
    assert command["action"] == MOVE and str(command["action_id"]) == move["id"]
    assert notify["status"] == "proposed" and notify["autonomy"] == "needs_acceptance"
    assert notify["expires_at"] == after(600) and "command_id" not in notify


def test_d1_supervised_proposes_everything(world, database):
    set_mode(world, "supervised")
    decision = record(world, MOVE, NOTIFY)
    assert [action["status"] for action in decision["actions"]] == ["proposed", "proposed"]
    assert all(action["expires_at"] == after(600) for action in decision["actions"])
    assert queued(database, decision["id"]) == []


def test_d1_off_proposes_everything(world, database):
    decision = record(world, MOVE)
    assert decision["mode"] == "off" and decision["actions"][0]["status"] == "proposed"
    assert queued(database) == []


def test_d1_a_refused_action_has_no_command(world, database):
    set_mode(world, "autonomous")
    decision = record(world, {**MOVE, "count": 5})
    (action,) = decision["actions"]
    assert action["status"] == "refused" and decision["status"] == "refused"
    assert action["refusal"]["by"] == "guardrail"
    assert action["refusal"]["code"] == "max_staff_per_move"
    assert "command_id" not in action and queued(database) == []


def test_d1_no_action_and_question_are_noted(world):
    noted = record(world, kind="no_action")
    assert noted["status"] == "noted" and noted["actions"] == []
    assert "outcome_due_at" not in noted
    question = record(world, kind="question", question="Deschidem Poarta Arenei mai devreme?")
    assert question["status"] == "noted" and question["question"].startswith("Deschidem")


def test_d1_fields_of_a_recorded_decision(world, database):
    decision = record(world, MOVE)
    assert decision["decided_at"] == START and decision["run_id"] == "seara-agent-7f3a"
    assert decision["simulated"] is True and decision["model"] == "claude-opus-5-5"
    assert decision["trigger"] == {"kind": "heartbeat"}
    assert decision["actions"][0]["summary"] == (
        "Mută 2 angajați de poartă de la Poarta Arenei la Acces rapid Vest"
    )
    due = database.execute(
        "SELECT outcome_due_at FROM agent_decisions WHERE id = %s", [decision["id"]]
    ).fetchone()[0]
    assert due == moment(START) + timedelta(minutes=10)
    last = database.execute(
        "SELECT last_decision_at, paused_code, paused_message FROM agent_state WHERE event_id = %s",
        [EVENT],
    ).fetchone()
    # Pauza rămâne goală în ambele câmpuri (CHECK în bază).
    assert last == (moment(START), None, None)


def test_d1_without_a_picture_there_is_no_run_and_actions_are_refused(api, database):
    set_clock(api)
    set_mode(api, "autonomous")
    decision = record(api, MOVE)
    assert "run_id" not in decision and decision["simulated"] is True
    assert decision["actions"][0]["refusal"]["code"] == "stale_picture"


@pytest.mark.parametrize(
    "kind, actions, question",
    [("action", [], None), ("no_action", [MOVE], None), ("question", [MOVE], "?"),
     ("question", [], None), ("ceva", [], None)],
)  # fmt: skip
def test_d1_a_draft_of_the_wrong_shape_is_a_programming_error(kind, actions, question):
    with pytest.raises(ValueError):
        decisions.validate_draft(draft(*actions, kind=kind, question=question))


def test_d1_earlier_actions_of_the_same_decision_count_as_executing(world, database):
    """Două mutări din rezervă care împreună cer mai mult decât este liber: a doua este refuzată,
    deși prima este doar propusă."""
    set_mode(world, "supervised")
    first = pool_move(2, {"kind": "gate", "id": "poarta-vest"})
    second = pool_move(2, {"kind": "zone", "id": "arena"})
    decision = record(world, first, second)
    statuses = [
        (action["status"], action.get("refusal", {}).get("code")) for action in decision["actions"]
    ]
    assert statuses == [("proposed", None), ("refused", "no_staff_available")]


# --- 3. D4: accept ---


def test_d4_accept_sends_with_issuer_human(world, database, heard):
    set_mode(world, "supervised")
    decision = record(world, MOVE)
    response = post(world, decision["id"], "accept")
    assert response.status_code == 200
    action = response.json()["actions"][0]
    assert action["status"] == "executing" and action["accepted_at"] == START
    (command,) = queued(database, decision["id"])
    assert command["issuer"] == "human" and command["purpose"] == "apply"
    assert str(command["id"]) == action["command_id"]


def test_d4_accept_twice_sends_one_command(world, database, heard):
    set_mode(world, "supervised")
    decision = record(world, MOVE, LANES)
    first = post(world, decision["id"], "accept")
    before = len(decision_messages(heard))
    second = post(world, decision["id"], "accept")
    assert first.status_code == second.status_code == 200
    assert second.json() == first.json()
    assert len(queued(database, decision["id"])) == 2
    assert len(decision_messages(heard)) == before


def test_d4_two_concurrent_accepts_send_one_command_per_action(world, database):
    set_mode(world, "supervised")
    decision = record(world, MOVE, LANES)
    engine = world.app.state.engine
    decision_id = UUID(decision["id"])

    async def both():
        return await asyncio.gather(
            decisions.accept(engine, EVENT, decision_id),
            decisions.accept(engine, EVENT, decision_id),
        )

    one, two = world.portal.call(both)
    assert one.revision == two.revision
    sent = queued(database, decision["id"])
    assert len(sent) == 2 and {str(command["action_id"]) for command in sent} == {
        action["id"] for action in decision["actions"]
    }


def test_d4_accept_after_reject_is_409(world, database):
    set_mode(world, "supervised")
    decision = record(world, MOVE)
    assert post(world, decision["id"], "reject").status_code == 200
    response = post(world, decision["id"], "accept")
    assert response.status_code == 409 and response.json()["code"] == "conflict"
    assert "decizi" in response.json()["message"].lower()
    assert queued(database) == []


def test_d4_accept_after_expiry_is_409_and_the_action_is_expired(world, database):
    decision = record(world, MOVE)
    set_clock(world, after(600))
    assert post(world, decision["id"], "accept").status_code == 409
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "expired" and "expires_at" not in action
    assert queued(database) == []


def test_d4_accept_when_a_guardrail_now_refuses_is_200_and_refused(world, database):
    decision = record(world, MOVE)
    # Acum la Poarta Arenei este un singur angajat de poartă: nu mai poate pleca nimeni.
    send_picture(world, arena_with(1, as_of=after(10)))
    response = post(world, decision["id"], "accept")
    assert response.status_code == 200
    action = response.json()["actions"][0]
    assert action["status"] == "refused" and action["accepted_at"] == START
    assert action["refusal"]["by"] == "guardrail"
    assert action["refusal"]["code"] == "min_staff_at_post"
    assert queued(database) == []
    # Acceptată o dată: un al doilea accept este idempotent, nu 409.
    assert post(world, decision["id"], "accept").status_code == 200


def test_d4_accept_works_with_mode_off(world, database):
    decision = record(world, MOVE)
    assert decision["mode"] == "off"
    assert post(world, decision["id"], "accept").json()["actions"][0]["status"] == "executing"


def test_d4_a_decision_without_actions_cannot_be_accepted(world):
    noted = record(world, kind="no_action")
    assert post(world, noted["id"], "accept").status_code == 409
    assert post(world, noted["id"], "reject").status_code == 409
    assert post(world, noted["id"], "undo").status_code == 409


# --- 4. D5: reject ---


def test_d5_reject_never_sends(world, database):
    decision = record(world, MOVE, NOTIFY)
    response = post(world, decision["id"], "reject")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "rejected"
    assert [action["status"] for action in body["actions"]] == ["rejected", "rejected"]
    assert post(world, decision["id"], "reject").json() == body
    tick(world)
    assert queued(database) == []


def test_d5_reject_after_accept_is_409(world):
    decision = record(world, MOVE)
    post(world, decision["id"], "accept")
    response = post(world, decision["id"], "reject")
    assert response.status_code == 409 and "decizi" in response.json()["message"].lower()


def test_d5_an_executed_decision_cannot_be_rejected(world):
    set_mode(world, "autonomous")
    decision = record(world, MOVE)
    assert post(world, decision["id"], "reject").status_code == 409


# --- 5. D8.2: rezultatele comenzilor ---


def test_d8_2_applied_result(world, database):
    decision, command = applied_move(world, database)
    action = decision["actions"][0]
    assert action["status"] == "applied" and decision["status"] == "applied"
    assert action["applied_at"] == "2025-07-12T18:30:40Z"
    assert action["effect"] == {"staff_moved": 2}
    assert action["undo_until"] == "2025-07-12T19:00:40Z"
    assert action["undoable"] is True


def test_d8_2_undo_until_holds_two_real_minutes_at_high_speed(world, database):
    """La 60 de secunde de eveniment pe secundă reală, 120 de secunde reale sunt 2 ore."""
    world.put("/v1/simulation/clock", json={"now": START, "speed": 60, "running": True})
    send_picture(world)
    decision, _ = applied_move(world, database)
    assert decision["actions"][0]["undo_until"] == "2025-07-12T20:30:40Z"


def test_d8_2_refused_result(world, database):
    set_mode(world, "autonomous")
    decision = record(world, MOVE)
    (command,) = queued(database, decision["id"])
    report(world, command["id"], refused())
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "refused"
    assert action["refusal"] == {
        "by": "simulator", "code": "no_staff_available",
        "message": "La Poarta Arenei nu este niciun angajat liber.",
    }  # fmt: skip


def test_d8_2_no_result_for_31_real_seconds_fails_and_a_late_result_still_counts(world, database):
    set_mode(world, "autonomous")
    decision = record(world, MOVE)
    (command,) = queued(database, decision["id"])
    expire(database, command["id"], 29)
    tick(world)
    assert fetch(world, decision["id"])["actions"][0]["status"] == "executing"
    expire(database, command["id"], 31)
    assert fetch(world, decision["id"])["actions"][0]["status"] == "failed"
    report(world, command["id"], applied(staff_moved=2))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "applied" and action["applied_at"] == "2025-07-12T18:30:40Z"


def test_d8_2_a_late_refusal_after_failure(world, database):
    set_mode(world, "autonomous")
    decision = record(world, MOVE)
    (command,) = queued(database, decision["id"])
    expire(database, command["id"])
    tick(world)
    report(world, command["id"], refused())
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "refused" and action["refusal"]["by"] == "simulator"


def test_d8_2_a_repeated_result_changes_nothing(world, database, heard):
    set_mode(world, "autonomous")
    decision = record(world, MOVE)
    (command,) = queued(database, decision["id"])
    report(world, command["id"], applied(staff_moved=2))
    revision = fetch(world, decision["id"])["revision"]
    count = len(decision_messages(heard))
    report(world, command["id"], applied(staff_moved=2))
    tick(world)
    assert fetch(world, decision["id"])["revision"] == revision
    assert len(decision_messages(heard)) == count


# --- 6. D6: undo ---


def test_d6_undo_of_a_move_releases_its_command(world, database):
    decision, command = applied_move(world, database)
    response = post(world, decision["id"], "undo")
    assert response.status_code == 200
    action = response.json()["actions"][0]
    assert action["status"] == "undoing" and action["undoable"] is False
    inverse = queued(database, decision["id"])[-1]
    assert inverse["issuer"] == "human" and inverse["purpose"] == "undo"
    assert inverse["action"] == {"kind": "release_staff", "command_id": str(command["id"])}
    assert action["undo_command_id"] == str(inverse["id"])
    report(world, inverse["id"], applied("2025-07-12T18:31:00Z", staff_moved=2))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "undone" and action["undone_at"] == "2025-07-12T18:31:00Z"
    assert fetch(world, decision["id"])["status"] == "undone"


def test_d6_a_refused_undo_returns_to_applied_and_a_second_undo_sends_a_new_one(world, database):
    decision, _ = applied_move(world, database)
    post(world, decision["id"], "undo")
    first = queued(database, decision["id"])[-1]
    report(world, first["id"], refused("nothing_to_release"))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "applied" and action["undo_refusal"]["code"] == "nothing_to_release"
    assert action["undoable"] is True
    response = post(world, decision["id"], "undo")
    assert response.status_code == 200
    second = queued(database, decision["id"])[-1]
    assert second["id"] != first["id"] and second["purpose"] == "undo"
    action = response.json()["actions"][0]
    assert action["status"] == "undoing" and "undo_refusal" not in action
    assert action["undo_command_id"] == str(second["id"])


def test_d6_an_undo_without_result_returns_to_applied_with_no_result(world, database):
    decision, _ = applied_move(world, database)
    post(world, decision["id"], "undo")
    inverse = queued(database, decision["id"])[-1]
    expire(database, inverse["id"])
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "applied"
    assert action["undo_refusal"]["code"] == "no_result"
    assert "decizi" in action["undo_refusal"]["message"]


def test_d6_undo_twice_while_undoing_sends_one_command(world, database):
    decision, _ = applied_move(world, database)
    first = post(world, decision["id"], "undo")
    second = post(world, decision["id"], "undo")
    assert first.status_code == second.status_code == 200
    assert second.json() == first.json()
    assert [command["purpose"] for command in queued(database, decision["id"])] == ["apply", "undo"]


def test_d6_two_concurrent_undos_send_one_command(world, database):
    decision, _ = applied_move(world, database)
    engine = world.app.state.engine
    decision_id = UUID(decision["id"])

    async def both():
        return await asyncio.gather(
            decisions.undo(engine, EVENT, decision_id),
            decisions.undo(engine, EVENT, decision_id),
        )

    one, two = world.portal.call(both)
    assert one.actions[0].status == two.actions[0].status == "undoing"
    assert [command["purpose"] for command in queued(database, decision["id"])] == ["apply", "undo"]


def test_d6_two_actions_are_undone_in_reverse_order(world, database):
    set_mode(world, "autonomous")
    decision = record(world, {**MOVE, "count": 1}, LANES)
    move, lanes = queued(database, decision["id"])
    report(world, move["id"], applied(staff_moved=1))
    report(world, lanes["id"], applied(previous_lanes=2))
    assert post(world, decision["id"], "undo").status_code == 200
    inverses = [row for row in queued(database, decision["id"]) if row["purpose"] == "undo"]
    assert [command["action"] for command in inverses] == [
        {"kind": "set_gate_lanes", "gate_id": "poarta-est", "lanes": 2},
        {"kind": "release_staff", "command_id": str(move["id"])},
    ]
    assert inverses[0]["sequence"] < inverses[1]["sequence"]


def test_d6_a_notification_cannot_be_undone(world, database):
    decision = record(world, NOTIFY)
    post(world, decision["id"], "accept")
    (command,) = queued(database, decision["id"])
    report(world, command["id"], applied(notified={"hidden": False, "value": 40}))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "applied" and action["undoable"] is False
    response = post(world, decision["id"], "undo")
    assert response.status_code == 409 and "decizi" in response.json()["message"].lower()
    assert len(queued(database, decision["id"])) == 1


def test_d6_undo_after_undo_until_is_409(world, database):
    set_mode(world, "autonomous")
    decision = record(world, LANES)
    (command,) = queued(database, decision["id"])
    report(world, command["id"], applied(previous_lanes=2))
    set_clock(world, "2025-07-12T19:00:40Z")
    action = fetch(world, decision["id"])["actions"][0]
    assert action["undo_until"] == "2025-07-12T19:00:40Z" and action["undoable"] is False
    assert post(world, decision["id"], "undo").status_code == 409
    assert len(queued(database, decision["id"])) == 1


def test_d6_a_superseded_setting_cannot_be_undone(world, database):
    set_mode(world, "autonomous")
    older = record(world, LANES)
    (command,) = queued(database, older["id"])
    report(world, command["id"], applied("2025-07-12T18:30:10Z", previous_lanes=2))
    set_clock(world, "2025-07-12T18:36:00Z")
    newer = record(world, {**LANES, "lanes": 4})
    (command,) = queued(database, newer["id"])
    report(world, command["id"], applied("2025-07-12T18:36:10Z", previous_lanes=3))
    assert fetch(world, older["id"])["actions"][0]["undoable"] is False
    response = post(world, older["id"], "undo")
    assert response.status_code == 409
    action = fetch(world, older["id"])["actions"][0]
    assert action["undo_refusal"]["code"] == "superseded" and action["status"] == "applied"
    # Cea nouă se poate anula; după ce este anulată, cea veche se poate anula din nou.
    assert post(world, newer["id"], "undo").status_code == 200
    inverse = queued(database, newer["id"])[-1]
    report(world, inverse["id"], applied("2025-07-12T18:36:20Z", previous_lanes=4))
    assert fetch(world, older["id"])["actions"][0]["undoable"] is True
    assert post(world, older["id"], "undo").status_code == 200


def test_d6_undo_of_a_previous_run_is_409(world, database):
    decision, _ = applied_move(world, database)
    send_picture(world, run_id="seara-noua")
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "applied" and action["undoable"] is False
    assert post(world, decision["id"], "undo").status_code == 409
    assert [command["purpose"] for command in queued(database, decision["id"])] == ["apply"]


def test_d6_the_inverse_does_not_pass_the_guardrails(world, database):
    decision, _ = applied_move(world, database)
    stale_picture(database)
    response = post(world, decision["id"], "undo")
    assert response.status_code == 200 and response.json()["actions"][0]["status"] == "undoing"


def test_d6_a_late_refusal_after_no_result_replaces_the_reason(world, database):
    decision, _ = applied_move(world, database)
    post(world, decision["id"], "undo")
    inverse = queued(database, decision["id"])[-1]
    expire(database, inverse["id"])
    tick(world)
    report(world, inverse["id"], refused("nothing_to_release"))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "applied" and action["undo_refusal"]["code"] == "nothing_to_release"


def test_d6_a_late_applied_inverse_after_no_result_undoes(world, database):
    decision, _ = applied_move(world, database)
    post(world, decision["id"], "undo")
    inverse = queued(database, decision["id"])[-1]
    expire(database, inverse["id"])
    tick(world)
    report(world, inverse["id"], applied("2025-07-12T18:31:00Z"))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "undone" and action["undone_at"] == "2025-07-12T18:31:00Z"


# --- 7. D8.4: eliberarea automată ---


def test_d8_4_a_move_is_released_once_at_undo_until(world, database):
    decision, command = applied_move(world, database)
    set_mode(world, "off")
    set_clock(world, "2025-07-12T19:00:39Z")
    tick(world)
    assert len(queued(database, decision["id"])) == 1
    set_clock(world, "2025-07-12T19:00:40Z")
    for _ in range(3):
        tick(world)
    fetch(world, decision["id"])
    inverses = [row for row in queued(database, decision["id"]) if row["purpose"] == "undo"]
    assert len(inverses) == 1
    assert inverses[0]["issuer"] == "agent"
    assert inverses[0]["action"] == {"kind": "release_staff", "command_id": str(command["id"])}
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "applied" and action["undoable"] is False
    # Rezultatul eliberării nu schimbă acțiunea, nici un refuz `nothing_to_release`.
    report(world, inverses[0]["id"], refused("nothing_to_release"))
    after_result = fetch(world, decision["id"])
    assert after_result["actions"][0]["status"] == "applied"
    assert "undo_refusal" not in after_result["actions"][0]


def test_d8_4_people_sent_to_an_incident_are_not_released(world, database):
    to_incident = pool_move(1, {"kind": "incident", "id": "incident-4"}, role="security")
    decision, _ = applied_move(world, database, to_incident)
    assert decision["actions"][0]["status"] == "applied"
    set_clock(world, "2025-07-12T19:30:00Z")
    tick(world)
    assert [row["purpose"] for row in queued(database, decision["id"])] == ["apply"]


def test_d8_4_a_move_of_an_older_run_is_not_released(world, database):
    decision, _ = applied_move(world, database)
    send_picture(world, run_id="seara-noua")
    set_clock(world, "2025-07-12T19:30:00Z")
    tick(world)
    assert [row["purpose"] for row in queued(database, decision["id"])] == ["apply"]


# --- 8. D8.3: expirarea propunerilor ---


def test_d8_3_proposals_expire_at_expires_at(world):
    decision = record(world, NOTIFY)
    set_clock(world, after(599))
    assert fetch(world, decision["id"])["actions"][0]["status"] == "proposed"
    set_clock(world, after(600))
    expired = fetch(world, decision["id"])
    assert expired["actions"][0]["status"] == "expired" and expired["status"] == "expired"


def test_d8_3_a_new_run_expires_old_proposals(world):
    decision = record(world, MOVE)
    send_picture(world, run_id="seara-noua")
    # Fără nicio cerere la decizii: tabloul nou a trecut singur deciziile la zi.
    stored = world.portal.call(_read, world, decision["id"])
    assert stored.actions[0].status == "expired"
    assert post(world, decision["id"], "accept").status_code == 409


async def _read(api, decision_id):
    async with api.app.state.engine.connect() as connection:
        return await decisions.get(connection, EVENT, UUID(decision_id))


# --- 9. Fluxul live și lista ---


def test_9_every_change_is_one_message_with_a_greater_revision(world, database, heard):
    decision = record(world, MOVE)
    post(world, decision["id"], "accept")
    (command,) = queued(database, decision["id"])
    report(world, command["id"], applied(staff_moved=2))
    post(world, decision["id"], "undo")
    messages = decision_messages(heard)
    assert [message.actions[0].status for message in messages] == [
        "proposed", "executing", "applied", "undoing",
    ]  # fmt: skip
    revisions = [message.revision for message in messages]
    assert revisions == sorted(revisions) and len(set(revisions)) == 4
    assert all(event_id == EVENT for event_id, name, _ in heard if name == "decision")
    assert dumped(messages[-1]) == fetch(world, decision["id"])


def test_9_after_revision_drains_in_order(world):
    first = record(world, MOVE)
    second = record(world, NOTIFY)
    third = record(world, kind="no_action")
    start = world.get(DECISIONS).json()
    assert [item["id"] for item in start["decisions"]] == [third["id"], second["id"], first["id"]]
    assert start["revision"] == third["revision"]
    post(world, first["id"], "reject")
    changed = world.get(DECISIONS, params={"after_revision": start["revision"]}).json()
    assert [item["id"] for item in changed["decisions"]] == [first["id"]]
    assert changed["decisions"][0]["status"] == "rejected"
    drained = world.get(DECISIONS, params={"after_revision": changed["revision"]}).json()
    assert drained["decisions"] == [] and drained["revision"] == changed["revision"]
    # Paginile mici: tot ce s-a schimbat, crescător, apoi gol.
    seen, cursor = [], 0
    while page := world.get(DECISIONS, params={"after_revision": cursor, "limit": 1}).json()[
        "decisions"
    ]:
        seen += [item["revision"] for item in page]
        cursor = page[-1]["revision"]
    assert seen == sorted(seen) and len(seen) == 3


def test_9_status_and_limit_filter(world):
    first = record(world, MOVE)
    record(world, NOTIFY)
    post(world, first["id"], "reject")
    rejected = world.get(DECISIONS, params={"status": "rejected"}).json()["decisions"]
    assert [item["id"] for item in rejected] == [first["id"]]
    assert len(world.get(DECISIONS, params={"limit": 1}).json()["decisions"]) == 1
    body = world.get(DECISIONS).json()
    assert body["event_id"] == EVENT and body["simulated"] is True and body["as_of"] == START


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 201}, {"status": "ceva"}, {"after_revision": -1}, {"limit": "x"}],
)
def test_9_an_invalid_read_is_404(world, params):
    response = world.get(DECISIONS, params=params)
    assert response.status_code == 404 and response.json()["code"] == "not_found"


def test_9_an_empty_list(world):
    body = world.get(DECISIONS).json()
    assert body["decisions"] == [] and body["revision"] == 0
    assert world.get(DECISIONS, params={"after_revision": 7}).json()["revision"] == 7


# --- 10. D11: golirea serii ---


def test_d11_reset_empties_the_list_and_revision_keeps_growing(world, heard):
    before = record(world, MOVE)
    assert world.post("/v1/simulation/reset").status_code == 204
    body = world.get(DECISIONS).json()
    assert body["decisions"] == [] and body["revision"] == 0
    # Fără nicio conexiune deschisă, golirea nu are cui să se anunțe (Z11, mai jos, cu una).
    assert [name for _, name, _ in heard if name == "operations_updated"] == []
    assert operations.RESET_TOPICS == ("operations", "gate_staffing", "situation", "decisions")
    set_clock(world)
    send_picture(world)
    assert record(world, MOVE)["revision"] > before["revision"]


# --- 11. THE ONE RULE ---


def _calls(tree: ast.AST, name: str):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function = node.func
            if (isinstance(function, ast.Attribute) and function.attr == name) or (
                isinstance(function, ast.Name) and function.id == name
            ):
                yield node


def _functions(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node


def test_11_only_send_enqueues_an_applying_command_and_only_after_check():
    package = BACKEND / "festflow"
    for path in package.rglob("*.py"):
        source = path.read_text()
        tree = ast.parse(source)
        relative = path.relative_to(package).as_posix()
        if relative != "services/decisions.py":
            assert list(_calls(tree, "enqueue")) == [], f"{relative} pune comenzi în coadă"
        if relative != "services/commands.py":
            assert "insert(SimulationCommand)" not in source, relative
    tree = ast.parse((package / "services/decisions.py").read_text())
    owners = {}
    for function in _functions(tree):
        for call in _calls(function, "enqueue"):
            owners.setdefault(call, function)
    calls = list(_calls(tree, "enqueue"))
    assert calls and all(call in owners for call in calls)
    purposes = {}
    for call in calls:
        (purpose,) = [keyword.value for keyword in call.keywords if keyword.arg == "purpose"]
        assert isinstance(purpose, ast.Constant), "purpose trebuie scris direct"
        purposes.setdefault(purpose.value, set()).add(owners[call].name)
        if purpose.value == "apply":
            send = owners[call]
            assert send.name == "_send"
            checks = [
                check.lineno
                for check in _calls(send, "check")
                if isinstance(check.func, ast.Attribute)
                and isinstance(check.func.value, ast.Name)
                and check.func.value.id == "guardrails"
            ]
            assert checks and max(checks) < call.lineno
    assert purposes == {"apply": {"_send"}, "undo": {"undo", "_release"}}


def test_11_limits_are_never_read_at_import_time():
    tree = ast.parse((BACKEND / "festflow/services/decisions.py").read_text())
    inside = {call for function in _functions(tree) for call in _calls(function, "limits")}
    assert all(call in inside for call in _calls(tree, "limits"))


# --- 12. Dovezile și persoanele ---


def test_12_evidence_is_returned_exactly_as_given(world, database):
    decision = record(world, MOVE)
    assert decision["evidence"] == EVIDENCE
    assert fetch(world, decision["id"])["evidence"] == EVIDENCE


def test_12_a_decision_has_only_contract_fields(world, database):
    set_mode(world, "autonomous")
    decision = record(world, MOVE, NOTIFY)
    schemas_ = CONTRACT["components"]["schemas"]
    assert set(decision) <= set(schemas_["Decision"]["properties"])
    for action in decision["actions"]:
        assert set(action) <= set(schemas_["DecisionAction"]["properties"])
    stored = database.execute(
        "SELECT action FROM agent_decision_actions WHERE decision_id = %s ORDER BY position",
        [decision["id"]],
    ).fetchall()
    # Corpul păstrat este modelul validat, ca pe rețea: `from`, nu `from_`.
    assert [row[0] for row in stored] == [MOVE, NOTIFY]


# --- D12: rezultatul măsurat ---


OUTCOME = {
    "measured_at": "2025-07-12T18:40:00Z",
    "figures": [
        {
            "metric": "gate.wait_seconds", "label": "Așteptare la poartă", "unit": "seconds",
            "source": "operations", "before": 144, "after": 95, "better": "lower",
        }
    ],
}  # fmt: skip


def _due(api, now: str):
    async def run():
        async with api.app.state.engine.connect() as connection:
            return await decisions.due_outcomes(connection, EVENT, moment(now))

    return [decision.id for decision in api.portal.call(run)]


def test_d12_outcomes_are_due_after_ten_minutes_and_stored_once(world, heard):
    decision = record(world, MOVE)
    record(world, kind="no_action")
    assert _due(world, after(599)) == []
    assert [str(found) for found in _due(world, after(600))] == [decision["id"]]
    engine = world.app.state.engine
    outcome = schemas.DecisionOutcome.model_validate(OUTCOME)
    changed = set_outcome(world, decision["id"], outcome, decision["run_id"])
    assert changed.revision > decision["revision"]
    assert dumped(changed)["outcome"] == OUTCOME
    assert decision_messages(heard)[-1] == changed
    assert _due(world, after(900)) == []


def set_outcome(api, decision_id, outcome, run_id):
    call = functools.partial(
        decisions.set_outcome, api.app.state.engine, EVENT, UUID(str(decision_id)), outcome,
        run_id=run_id,
    )  # fmt: skip
    return api.portal.call(call)


def stored_outcome(database, decision_id):
    return database.execute(
        "SELECT outcome, revision FROM agent_decisions WHERE id = %s", [decision_id]
    ).fetchone()


def test_d12_an_outcome_is_never_overwritten(world, database, heard):
    decision = record(world, MOVE)
    first = schemas.DecisionOutcome.model_validate(OUTCOME)
    other = schemas.DecisionOutcome.model_validate({**OUTCOME, "measured_at": after(900)})
    assert set_outcome(world, decision["id"], first, decision["run_id"]) is not None
    before = stored_outcome(database, decision["id"])
    count = len(decision_messages(heard))
    assert set_outcome(world, decision["id"], other, decision["run_id"]) is None
    assert stored_outcome(database, decision["id"]) == before
    assert before[0]["measured_at"] == OUTCOME["measured_at"]
    assert len(decision_messages(heard)) == count


@pytest.mark.parametrize("run_id", ["alta-rulare", ""])
def test_d12_an_outcome_of_another_run_is_not_written(world, database, heard, run_id):
    decision = record(world, MOVE)
    count = len(decision_messages(heard))
    outcome = schemas.DecisionOutcome.model_validate(OUTCOME)
    assert set_outcome(world, decision["id"], outcome, run_id) is None
    assert stored_outcome(database, decision["id"]) == (None, decision["revision"])
    assert len(decision_messages(heard)) == count
    # Rămâne de măsurat în rularea ei.
    assert [str(found) for found in _due(world, after(600))] == [decision["id"]]


def test_d12_an_outcome_is_not_written_once_the_stored_picture_is_of_another_run(
    world, database, heard
):
    """Decizia și `run_id` dat sunt ale rulării A, dar tabloul păstrat acum este al rulării B."""
    decision = record(world, MOVE)
    send_picture(world, run_id="alta-rulare")
    # Tabloul noii rulări poate expira propunerea: starea de după el este reperul.
    before = tuple(stored_outcome(database, decision["id"]))
    assert before[0] is None
    count = len(decision_messages(heard))
    outcome = schemas.DecisionOutcome.model_validate(OUTCOME)
    assert set_outcome(world, decision["id"], outcome, decision["run_id"]) is None
    assert tuple(stored_outcome(database, decision["id"])) == before
    assert len(decision_messages(heard)) == count
    # Fără niciun tablou, la fel.
    database.execute("DELETE FROM operations_snapshots")
    assert set_outcome(world, decision["id"], outcome, decision["run_id"]) is None
    assert tuple(stored_outcome(database, decision["id"])) == before


def test_d12_skip_outcome_keeps_the_revision(world, heard):
    decision = record(world, MOVE)
    count = len(decision_messages(heard))
    world.portal.call(decisions.skip_outcome, world.app.state.engine, EVENT, UUID(decision["id"]))
    assert _due(world, after(900)) == []
    assert fetch(world, decision["id"])["revision"] == decision["revision"]
    assert len(decision_messages(heard)) == count


def test_d12_only_the_current_run_is_due(world):
    record(world, MOVE)
    send_picture(world, run_id="seara-noua")
    assert _due(world, after(900)) == []


def test_d12_unknown_decision_is_not_found(world):
    with pytest.raises(decisions.NotFound):
        world.portal.call(decisions.skip_outcome, world.app.state.engine, EVENT, uuid4())


def test_recent_is_newest_first(world):
    first = record(world, MOVE)
    second = record(world, kind="no_action")

    async def run():
        async with world.app.state.engine.connect() as connection:
            return await decisions.recent(connection, EVENT, 5)

    assert [str(item.id) for item in world.portal.call(run)] == [second["id"], first["id"]]


# --- D3: ce este `past` ---


def _precheck(api, action: dict, pending=()):
    async def run():
        async with api.app.state.engine.connect() as connection:
            clock = await event_clock.current(connection)
            return await decisions.precheck(
                connection, EVENT, ACTION.validate_python(action), clock,
                [ACTION.validate_python(item) for item in pending],
            )  # fmt: skip

    return api.portal.call(run)


def test_d3_past_spans_every_decision_of_the_run(world, database):
    set_mode(world, "autonomous")
    record(world, pool_move(2, {"kind": "gate", "id": "poarta-vest"}))
    second = record(world, pool_move(2, {"kind": "zone", "id": "arena"}))
    assert second["actions"][0]["refusal"]["code"] == "no_staff_available"


def test_d3_precheck_counts_pending_actions(world):
    move = pool_move(2, {"kind": "zone", "id": "arena"})
    assert _precheck(world, move) is None
    pending = [pool_move(2, {"kind": "gate", "id": "poarta-vest"})]
    assert _precheck(world, move, pending).code == "no_staff_available"


def test_d3_the_picture_freshness_reaches_the_guardrails(world, database):
    set_mode(world, "autonomous")
    stale_picture(database)
    decision = record(world, MOVE)
    assert decision["actions"][0]["refusal"]["code"] == "stale_picture"


def test_d3_shown_only_after_a_picture_received_after_the_result(world, database):
    applied_move(world, database, at="2025-07-12T18:30:40Z")
    one_more = {**MOVE, "count": 1, "to": {"kind": "gate", "id": "poarta-est"}}
    # Tabloul de acum nu arată mutarea: din 3 au plecat 2, deci 1 nu mai poate pleca.
    assert _precheck(world, one_more).code == "min_staff_at_post"
    # Un tablou de dinainte de aplicare nu o arată nici el.
    send_picture(world, as_of="2025-07-12T18:30:20Z")
    assert _precheck(world, one_more).code == "min_staff_at_post"
    # Unul primit după rezultat, cu `as_of` după aplicare, o arată: rămâne doar pauza locului.
    send_picture(world, as_of="2025-07-12T18:31:00Z")
    assert _precheck(world, one_more).code == "post_cooldown"


def test_d3_an_undo_holds_the_place_even_at_the_second_check(world, database):
    """Ținerea de după anularea unui om refuză și o propunere acceptată mai târziu."""
    decision, _ = applied_move(world, database, at="2025-07-12T18:30:00Z")
    set_mode(world, "supervised")
    set_clock(world, "2025-07-12T18:36:00Z")
    proposal = record(world, pool_move(1, {"kind": "gate", "id": "poarta-vest"}))
    assert proposal["actions"][0]["status"] == "proposed"
    assert post(world, decision["id"], "undo").json()["actions"][0]["status"] == "undoing"
    response = post(world, proposal["id"], "accept")
    assert response.status_code == 200
    action = response.json()["actions"][0]
    assert action["status"] == "refused" and action["refusal"]["by"] == "guardrail"
    assert action["refusal"]["code"] == "post_cooldown"


def test_d3_the_hold_counts_from_when_the_person_asked_for_the_undo(world, database):
    """Aplicată la 18:30, anulată la 18:59: la 19:10 locul este încă ținut, de la 18:59."""
    decision, _ = applied_move(world, database, at="2025-07-12T18:30:00Z")
    set_clock(world, "2025-07-12T18:59:00Z")
    post(world, decision["id"], "undo")
    inverse = queued(database, decision["id"])[-1]
    assert inverse["issued_at"] == moment("2025-07-12T18:59:00Z")
    report(world, inverse["id"], applied("2025-07-12T18:59:10Z"))
    assert fetch(world, decision["id"])["actions"][0]["status"] == "undone"
    set_clock(world, "2025-07-12T19:10:00Z")
    to_vest = pool_move(1, {"kind": "gate", "id": "poarta-vest"})
    assert _precheck(world, to_vest).code == "post_cooldown"
    set_clock(world, "2025-07-12T19:29:00Z")
    assert _precheck(world, to_vest) is None


def test_d3_while_undoing_a_late_refusal_of_an_older_inverse_changes_nothing(world, database):
    decision, _ = applied_move(world, database)
    post(world, decision["id"], "undo")
    first = queued(database, decision["id"])[-1]
    expire(database, first["id"])
    tick(world)
    post(world, decision["id"], "undo")
    second = queued(database, decision["id"])[-1]
    report(world, first["id"], refused("nothing_to_release"))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "undoing" and action["undo_command_id"] == str(second["id"])


def test_d3_while_undoing_a_late_applied_older_inverse_undoes(world, database):
    decision, _ = applied_move(world, database)
    post(world, decision["id"], "undo")
    first = queued(database, decision["id"])[-1]
    expire(database, first["id"])
    tick(world)
    post(world, decision["id"], "undo")
    report(world, first["id"], applied("2025-07-12T18:31:00Z"))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "undone" and action["undone_at"] == "2025-07-12T18:31:00Z"


# --- Funcția pură a rezultatelor ---


APPLIED_RESULT = schemas.AppliedResult(status="applied", applied_at=moment(START))
REFUSED_RESULT = schemas.RefusedResult(
    status="refused", applied_at=moment(START), reason=schemas.Refusal(code="conflict", message="x")
)


def sent(status="pending", result=None):
    return decisions.Sent(uuid4(), status, result)


@pytest.mark.parametrize(
    "status, own, event",
    [
        ("executing", sent(), None),
        ("executing", sent("applied", APPLIED_RESULT), "result_applied"),
        ("executing", sent("refused", REFUSED_RESULT), "result_refused"),
        ("executing", sent("expired"), "no_result"),
        ("failed", sent("expired"), None),
        ("failed", sent("applied", APPLIED_RESULT), "result_applied"),
        ("failed", sent("refused", REFUSED_RESULT), "result_refused"),
        ("applied", sent("applied", APPLIED_RESULT), None),
    ],
)
def test_d8_2_result_step_for_the_own_command(status, own, event):
    step = decisions._result_step(status, None, own, None, [])
    assert (step and step[0]) == event
    if event is not None:
        guardrails.next_status(status, event)


def test_d8_2_result_step_for_inverses():
    pending, expired = sent(), sent("expired")
    ok, no = sent("applied", APPLIED_RESULT), sent("refused", REFUSED_RESULT)
    no_result = decisions._dump(decisions.no_result_refusal())
    step = decisions._result_step
    assert step("undoing", None, None, pending, [pending]) is None
    assert step("undoing", None, None, expired, [expired])[0] == "undo_no_result"
    assert step("undoing", None, None, no, [no])[0] == "undo_refused"
    assert step("undoing", None, None, pending, [ok, pending])[0] == "undo_applied"
    assert step("undoing", None, None, pending, [no, pending]) is None
    assert step("applied", no_result, None, ok, [])[0] == "undo_applied"
    assert step("applied", no_result, None, no, [])[0] == "undo_refused"
    # Un refuz deja păstrat nu mai ajunge a doua oară la `next_status`.
    kept = decisions._dump(REFUSED_RESULT.reason)
    assert step("applied", kept, None, no, []) is None
    assert step("undone", None, None, ok, [ok]) is None


# --- Adăugat după verificarea stocării: blocarea de ordine ---


def test_order_lock_a_later_writer_waits_and_a_reader_misses_nothing(world, database):
    first = record(world, MOVE)
    second = record(world, NOTIFY)
    engine = world.app.state.engine
    seen = world.get(DECISIONS).json()["revision"]

    async def scenario():
        async with engine.connect() as writer:
            transaction = await writer.begin()
            await evening_lock.writing(writer)
            await commands.order_lock(writer)
            await decisions._bump(writer, UUID(first["id"]))
            task = asyncio.ensure_future(decisions.reject(engine, EVENT, UUID(second["id"])))
            done, _ = await asyncio.wait({task}, timeout=0.5)
            async with engine.connect() as reader:
                during = await decisions.list_(reader, EVENT, after_revision=seen)
            await transaction.commit()
            rejected = await asyncio.wait_for(task, timeout=10)
        async with engine.connect() as reader:
            afterwards = await decisions.list_(reader, EVENT, after_revision=seen)
        return bool(done), during, rejected, afterwards

    finished_early, during, rejected, afterwards = world.portal.call(scenario)
    assert not finished_early
    assert during.decisions == [] and during.revision == seen
    assert [str(item.id) for item in afterwards.decisions] == [first["id"], second["id"]]
    assert afterwards.decisions[1].revision == rejected.revision
    assert afterwards.decisions[0].revision < rejected.revision


# --- FIX ROUND 1 ---


def inverses_of(database, decision_id) -> list[dict]:
    return [row for row in queued(database, decision_id) if row["purpose"] == "undo"]


def age_all_inverses(database, decision_id, seconds: float) -> None:
    for row in inverses_of(database, decision_id):
        expire(database, row["id"], seconds)


def _past_of(api) -> list:
    async def run():
        async with api.app.state.engine.connect() as connection:
            world = await decisions._world(connection, EVENT)
            return await decisions._past(connection, EVENT, world)

    return api.portal.call(run)


def shown_of(api, action_id) -> bool:
    (earlier,) = [past for owner, past in _past_of(api) if str(owner) == str(action_id)]
    return earlier.shown


# Z1: eliberarea automată nu lasă nicio fixare fără capăt.


def test_z1_a_refused_person_undo_is_released_at_undo_until(world, database):
    decision, command = applied_move(world, database)
    post(world, decision["id"], "undo")
    (person,) = inverses_of(database, decision["id"])
    report(world, person["id"], refused("simulator_busy"))
    assert fetch(world, decision["id"])["actions"][0]["status"] == "applied"
    # Anularea omului a fost cerută cu mult înainte de `undo_until`.
    expire(database, person["id"], 61)
    set_clock(world, "2025-07-12T19:00:39Z")
    tick(world)
    assert len(inverses_of(database, decision["id"])) == 1
    set_clock(world, "2025-07-12T19:00:40Z")
    tick(world)
    person, release = inverses_of(database, decision["id"])
    assert (release["issuer"], release["status"]) == ("agent", "pending")
    assert release["action"] == {"kind": "release_staff", "command_id": str(command["id"])}


def test_z1_an_expired_person_undo_is_released_at_undo_until(world, database):
    decision, _ = applied_move(world, database)
    post(world, decision["id"], "undo")
    (person,) = inverses_of(database, decision["id"])
    expire(database, person["id"], 61)
    tick(world)
    assert fetch(world, decision["id"])["actions"][0]["undo_refusal"]["code"] == "no_result"
    set_clock(world, "2025-07-12T19:00:40Z")
    tick(world)
    issuers = [(row["issuer"], row["status"]) for row in inverses_of(database, decision["id"])]
    assert issuers == [("human", "expired"), ("agent", "pending")]


def test_z1_an_expired_release_is_sent_again_after_60_real_seconds_never_two_pending(
    world, database
):
    decision, _ = applied_move(world, database)
    set_clock(world, "2025-07-12T19:00:40Z")
    tick(world)
    (first,) = inverses_of(database, decision["id"])
    expire(database, first["id"], 59)
    tick(world)
    assert [row["status"] for row in inverses_of(database, decision["id"])] == ["expired"]
    expire(database, first["id"], 60)
    engine = world.app.state.engine

    async def twenty():
        await asyncio.gather(*(decisions.tick(engine, EVENT) for _ in range(20)))

    world.portal.call(twenty)
    statuses = [row["status"] for row in inverses_of(database, decision["id"])]
    assert statuses == ["expired", "pending"]
    age_all_inverses(database, decision["id"], 60)
    world.portal.call(twenty)
    statuses = [row["status"] for row in inverses_of(database, decision["id"])]
    assert statuses == ["expired", "expired", "pending"]
    assert all(row["issuer"] == "agent" for row in inverses_of(database, decision["id"]))
    assert fetch(world, decision["id"])["actions"][0]["status"] == "applied"


def test_z1_a_refused_release_other_than_nothing_to_release_is_retried(world, database):
    decision, _ = applied_move(world, database)
    set_clock(world, "2025-07-12T19:00:40Z")
    tick(world)
    (first,) = inverses_of(database, decision["id"])
    report(world, first["id"], refused("simulator_busy"))
    tick(world)
    assert len(inverses_of(database, decision["id"])) == 1
    expire(database, first["id"], 60)
    tick(world)
    statuses = [row["status"] for row in inverses_of(database, decision["id"])]
    assert statuses == ["refused", "pending"]


@pytest.mark.parametrize("who", ["agent", "human"])
def test_z1_nothing_to_release_ends_it(world, database, who):
    decision, _ = applied_move(world, database)
    if who == "human":
        post(world, decision["id"], "undo")
    else:
        set_clock(world, "2025-07-12T19:00:40Z")
        tick(world)
    (last,) = inverses_of(database, decision["id"])
    report(world, last["id"], refused("nothing_to_release"))
    set_clock(world, "2025-07-12T19:30:00Z")
    age_all_inverses(database, decision["id"], 600)
    for _ in range(3):
        tick(world)
    assert len(inverses_of(database, decision["id"])) == 1


def test_z1_an_applied_release_ends_it(world, database):
    decision, _ = applied_move(world, database)
    set_clock(world, "2025-07-12T19:00:40Z")
    tick(world)
    (release,) = inverses_of(database, decision["id"])
    report(world, release["id"], applied("2025-07-12T19:00:41Z", staff_moved=2))
    age_all_inverses(database, decision["id"], 600)
    tick(world)
    assert len(inverses_of(database, decision["id"])) == 1
    assert fetch(world, decision["id"])["actions"][0]["status"] == "applied"


def test_z1_the_retry_setting_is_read_when_used(world, database, monkeypatch):
    assert config.AGENT_RELEASE_RETRY_SECONDS == 60
    monkeypatch.setattr(config, "AGENT_RELEASE_RETRY_SECONDS", 10)
    decision, _ = applied_move(world, database)
    set_clock(world, "2025-07-12T19:00:40Z")
    tick(world)
    (first,) = inverses_of(database, decision["id"])
    expire(database, first["id"], 31)
    tick(world)
    assert len(inverses_of(database, decision["id"])) == 2


# Z2: un tablou nu se poate păstra între `check` și trimitere.


def test_z2_a_picture_waits_while_accept_is_inside_check(world, database, monkeypatch):
    decision = record(world, MOVE)
    real_check = guardrails.check
    seen = {}

    def store_new_run():
        async def run():
            from sqlalchemy.ext.asyncio import create_async_engine

            own = create_async_engine(config.DATABASE_URL)
            try:
                update = schemas.OperationsUpdate.model_validate(peak(run_id="seara-noua"))
                await operations.store(own, update)
            finally:
                await own.dispose()

        asyncio.run(run())
        seen["stored"] = True

    def check(*arguments, **values):
        if "thread" not in seen:
            seen["thread"] = threading.Thread(target=store_new_run)
            seen["thread"].start()
            # Cât `accept` este în `check`, tabloul nou nu se poate păstra.
            seen["thread"].join(timeout=1.0)
            seen["blocked"] = seen["thread"].is_alive()
        return real_check(*arguments, **values)

    monkeypatch.setattr(guardrails, "check", check)
    response = post(world, decision["id"], "accept")
    monkeypatch.setattr(guardrails, "check", real_check)
    seen["thread"].join(timeout=30)
    assert response.status_code == 200
    assert seen["blocked"] is True and seen.get("stored") is True
    (row,) = database.execute(
        "SELECT c.run_id, d.run_id, c.status FROM simulation_commands c"
        " JOIN agent_decisions d ON d.id = c.decision_id"
    ).fetchall()
    # Comanda poartă rularea pe care a văzut-o `check`, iar tabloul nou a expirat-o.
    assert row == ("seara-agent-7f3a", "seara-agent-7f3a", "expired")


def test_z2_every_writer_locks_the_picture_row_after_the_order_lock():
    source = (BACKEND / "festflow/services/decisions.py").read_text()
    tree = ast.parse(source)
    (writing,) = [function for function in _functions(tree) if function.name == "_writing"]
    calls = [ast.unparse(call.func) for call in ast.walk(writing) if isinstance(call, ast.Call)]
    order = [name for name in calls if name in {
        "evening_lock.writing", "commands.order_lock", "_lock_picture"}]  # fmt: skip
    assert order == ["evening_lock.writing", "commands.order_lock", "_lock_picture"]
    writers = {"record", "accept", "reject", "undo", "tick", "set_outcome", "skip_outcome"}
    for function in _functions(tree):
        if function.name in writers:
            first = next(
                call for call in ast.walk(function)
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id == "_writing"
            )  # fmt: skip
            others = [
                call.lineno for call in ast.walk(function)
                if isinstance(call, ast.Call) and ast.unparse(call.func).startswith(
                    ("connection.execute", "commands.", "_world", "_past", "_lock(")
                )
            ]  # fmt: skip
            assert all(first.lineno < line for line in others), function.name


SEARCH_OPERATIONS = int(os.environ.get("DECISIONS_SEARCH_OPERATIONS", "1000"))


def test_z2_deadlock_search_with_concurrent_pictures(world, database):
    """Tablouri păstrate deodată cu record, accept, undo, tick, rezultate și goliri: niciun impas,
    niciun 500. Numărul de operații: `DECISIONS_SEARCH_OPERATIONS` (implicit 1000)."""
    import httpx

    set_mode(world, "autonomous")
    engine = world.app.state.engine
    rng = random.Random(11)
    counts: dict = {}
    problems: list = []

    async def scenario():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=world.app), base_url="http://t",
            headers={"Authorization": f"Bearer {TOKEN}"}, timeout=120,
        ) as client:  # fmt: skip

            async def one(index):
                kind = rng.choice(
                    ["record", "record", "accept", "reject", "undo", "tick", "result",
                     "picture", "picture", "list"]
                )  # fmt: skip
                response = None
                try:
                    if index % 97 == 96:
                        kind = "reset"
                        response = await client.post("/v1/simulation/reset")
                        await client.put(
                            "/v1/simulation/clock",
                            json={"now": START, "speed": 1, "running": False},
                        )
                        await client.put("/v1/simulation/operations", json=peak())
                    elif kind == "record":
                        actions = rng.choice(
                            [[MOVE], [NOTIFY], [LANES], [{**MOVE, "count": 1}, LANES],
                             [pool_move(1, {"kind": "gate", "id": "poarta-vest"})]]
                        )  # fmt: skip
                        await decisions.record(engine, EVENT, draft(*actions))
                    elif kind in ("accept", "reject", "undo"):
                        listing = (await client.get(DECISIONS)).json().get("decisions", [])
                        if listing:
                            chosen = rng.choice(listing)["id"]
                            response = await client.post(f"{DECISIONS}/{chosen}/{kind}")
                    elif kind == "tick":
                        await decisions.tick(engine, EVENT)
                    elif kind == "result":
                        pending = (await client.get("/v1/simulation/commands")).json()["commands"]
                        if pending:
                            command = rng.choice(pending)
                            body = rng.choice(
                                [applied(staff_moved=1, previous_lanes=2), refused()]
                                if command["action"]["kind"] == "set_gate_lanes"
                                else [applied(staff_moved=1), refused()]
                            )
                            response = await client.post(
                                f"/v1/simulation/commands/{command['id']}/result", json=body
                            )
                    elif kind == "picture":
                        run_id = rng.choice(["seara-agent-7f3a"] * 3 + ["rulare-b"])
                        response = await client.put(
                            "/v1/simulation/operations", json=peak(run_id=run_id)
                        )
                    else:
                        response = await client.get(
                            DECISIONS, params={"after_revision": rng.randint(0, 50)}
                        )
                    code = None if response is None else response.status_code
                    counts[(kind, code)] = counts.get((kind, code), 0) + 1
                    if code is not None and code >= 500:
                        problems.append((kind, code, response.text[:200]))
                except Exception as error:  # noqa: BLE001 — orice eroare este o problemă
                    problems.append((kind, type(error).__name__, str(error)[:300]))

            gate = asyncio.Semaphore(8)

            async def guarded(index):
                async with gate:
                    await one(index)

            await asyncio.gather(*(guarded(index) for index in range(SEARCH_OPERATIONS)))

    world.portal.call(scenario)
    deadlocks = [problem for problem in problems if "deadlock" in str(problem).lower()]
    pictures = sum(value for (kind, _), value in counts.items() if kind == "picture")
    print(
        "Z2 search: operations", SEARCH_OPERATIONS, "deadlocks", len(deadlocks),
        "problems", len(problems), "pictures", pictures, "counts", sorted(counts.items(), key=str),
    )  # fmt: skip
    assert deadlocks == [] and problems == []
    mismatched = 0
    for decision_id, status in database.execute("SELECT id, status FROM agent_decisions"):
        statuses = [
            row[0]
            for row in database.execute(
                "SELECT status FROM agent_decision_actions WHERE decision_id = %s", [decision_id]
            )
        ]
        mismatched += status != guardrails.decision_status(statuses)
    assert mismatched == 0


# Z3: regula unică nu se poate ocoli.


def bypasses(source: str) -> list[str]:
    """Căile prin care un fișier din afara `services/commands.py` ar ajunge la coadă."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and any(
            alias.name == "enqueue" for alias in node.names
        ):
            found.append("import enqueue")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and node.args
            and ast.unparse(node.args[0]).split(".")[-1] == "commands"
        ):
            found.append("getattr(commands)")
        if (
            isinstance(node, ast.Call)
            and ast.unparse(node.func).split(".")[-1] == "text"
            and "simulation_commands" in ast.unparse(node)
        ):
            found.append("text(simulation_commands)")
        if (
            isinstance(node, ast.Attribute)
            and node.attr == "__table__"
            and ast.unparse(node.value).split(".")[-1] == "SimulationCommand"
        ):
            found.append("SimulationCommand.__table__")
    return found


RAW = "text(simulation_commands)"


@pytest.mark.parametrize(
    "source, found",
    [
        ("from festflow.services.commands import enqueue as put", ["import enqueue"]),
        ("from festflow.services.commands import enqueue", ["import enqueue"]),
        ("send = getattr(commands, 'enq' + 'ueue')", ["getattr(commands)"]),
        ("send = getattr(festflow.services.commands, name)", ["getattr(commands)"]),
        ("c.execute(text('INSERT INTO simulation_commands VALUES (1)'))", [RAW]),
        ("c.execute(sa.text(f'INSERT INTO {x} simulation_commands'))", [RAW]),
        ("insert(SimulationCommand.__table__)", ["SimulationCommand.__table__"]),
        ("insert(models.SimulationCommand.__table__)", ["SimulationCommand.__table__"]),
        ("commands.pending(engine)", []),
    ],
)
def test_z3_the_scan_catches_every_bypass(source, found):
    assert bypasses(source) == found


def test_z3_no_file_outside_commands_bypasses_the_queue():
    package = BACKEND / "festflow"
    for path in package.rglob("*.py"):
        relative = path.relative_to(package).as_posix()
        if relative != "services/commands.py":
            assert bypasses(path.read_text()) == [], relative


def _applying(database) -> int:
    return database.execute(
        "SELECT count(*) FROM simulation_commands WHERE purpose = 'apply'"
    ).fetchone()[0]


def test_z3_with_check_refusing_everything_nothing_is_applied(world, database, monkeypatch):
    refusal = schemas.Refusal(code="stale_picture", message="Refuzat în test.")
    monkeypatch.setattr(guardrails, "check", lambda *arguments, **values: refusal)
    proposals = []
    for mode in ("off", "supervised", "autonomous"):
        set_mode(world, mode)
        for actions in ([MOVE], [LANES], [NOTIFY], [{**MOVE, "count": 1}, LANES]):
            decision = record(world, *actions)
            assert all(action["status"] == "refused" for action in decision["actions"])
            proposals.append(decision["id"])
    for decision_id in proposals:
        post(world, decision_id, "accept")
    tick(world)
    assert _applying(database) == 0


def test_z3_with_check_raising_nothing_is_applied_and_it_rolls_back(world, database, monkeypatch):
    set_mode(world, "supervised")
    proposal = record(world, MOVE, LANES)
    revisions = database.execute("SELECT count(*), max(revision) FROM agent_decisions").fetchone()

    def broken(*arguments, **values):
        raise RuntimeError("limitele nu răspund")

    monkeypatch.setattr(guardrails, "check", broken)
    for mode in ("off", "supervised", "autonomous"):
        set_mode(world, mode)
        with pytest.raises(RuntimeError):
            world.portal.call(decisions.record, world.app.state.engine, EVENT, draft(MOVE, LANES))
    with pytest.raises(RuntimeError):
        world.portal.call(decisions.accept, world.app.state.engine, EVENT, UUID(proposal["id"]))
    tick(world)
    assert _applying(database) == 0
    assert database.execute(
        "SELECT count(*), max(revision) FROM agent_decisions"
    ).fetchone() == revisions
    monkeypatch.undo()
    action_rows = database.execute(
        "SELECT status, accepted_at FROM agent_decision_actions WHERE decision_id = %s",
        [proposal["id"]],
    ).fetchall()
    assert action_rows == [("proposed", None), ("proposed", None)]


# Z4: o inversă mai veche aplicată târziu.


def test_z4_an_older_inverse_applied_late_undoes_after_a_newer_was_refused(world, database):
    decision, _ = applied_move(world, database)
    post(world, decision["id"], "undo")
    (first,) = inverses_of(database, decision["id"])
    expire(database, first["id"])
    tick(world)
    assert fetch(world, decision["id"])["actions"][0]["undo_refusal"]["code"] == "no_result"
    post(world, decision["id"], "undo")
    second = inverses_of(database, decision["id"])[-1]
    report(world, second["id"], refused("simulator_busy"))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "applied" and action["undo_refusal"]["code"] == "simulator_busy"
    report(world, first["id"], applied("2025-07-12T18:31:30Z", staff_moved=2))
    action = fetch(world, decision["id"])["actions"][0]
    assert action["status"] == "undone" and action["undone_at"] == "2025-07-12T18:31:30Z"
    assert "undo_refusal" not in action


# Z5: prima eliberare automată se anunță.


def test_z5_the_first_auto_release_is_one_decision_message(world, database, heard):
    decision, _ = applied_move(world, database)
    set_clock(world, "2025-07-12T19:00:40Z")
    count = len(decision_messages(heard))
    tick(world)
    messages = decision_messages(heard)[count:]
    assert len(messages) == 1
    assert messages[0].revision > decision["revision"]
    assert messages[0].actions[0].status == "applied" and messages[0].actions[0].undoable is False
    tick(world)
    (release,) = inverses_of(database, decision["id"])
    expire(database, release["id"], 60)
    tick(world)
    assert len(inverses_of(database, decision["id"])) == 2
    # Reîncercarea nu schimbă nimic din ce vede panoul.
    assert len(decision_messages(heard)[count:]) == 1


# Z6: o eliberare nu este o acțiune a agentului.


def test_z6_a_release_in_a_draft_is_a_programming_error(world, database):
    release = {"kind": "release_staff", "command_id": str(uuid4())}
    with pytest.raises(ValueError):
        decisions.validate_draft(draft(release))
    with pytest.raises(ValueError):
        world.portal.call(decisions.record, world.app.state.engine, EVENT, draft(MOVE, release))
    assert database.execute("SELECT count(*) FROM agent_decisions").fetchone()[0] == 0


# Z8: `shown` este strict la egalitate.


def test_z8_shown_is_strict_at_the_tie(world, database):
    decision, _ = applied_move(world, database, at="2025-07-12T18:31:00Z")
    action_id = decision["actions"][0]["id"]
    send_picture(world, as_of="2025-07-12T18:31:00Z")
    assert shown_of(world, action_id) is False
    one_more = {**MOVE, "count": 1, "to": {"kind": "gate", "id": "poarta-est"}}
    assert _precheck(world, one_more).code == "min_staff_at_post"
    send_picture(world, as_of="2025-07-12T18:31:01Z")
    assert shown_of(world, action_id) is True


# Z9: o mutare anulată se arată doar după ce eliberarea se vede în tablou.


def test_z9_an_undone_move_is_shown_only_after_the_release_is_visible(world, database):
    decision, _ = applied_move(world, database, at="2025-07-12T18:30:40Z")
    action_id = decision["actions"][0]["id"]
    send_picture(world, as_of="2025-07-12T18:31:00Z")
    assert shown_of(world, action_id) is True
    post(world, decision["id"], "undo")
    (inverse,) = inverses_of(database, decision["id"])
    # Un tablou primit înainte de rezultatul inversei nu o arată, oricare ar fi `as_of`.
    send_picture(world, as_of="2025-07-12T18:33:00Z")
    report(world, inverse["id"], applied("2025-07-12T18:32:00Z", staff_moved=2))
    assert fetch(world, decision["id"])["actions"][0]["undone_at"] == "2025-07-12T18:32:00Z"
    assert shown_of(world, action_id) is False
    # Primit după rezultat: la egalitate cu `undone_at` nu, strict după da.
    send_picture(world, run_id="seara-agent-7f3a", as_of="2025-07-12T18:33:00Z")
    assert shown_of(world, action_id) is True
    database.execute(
        "UPDATE operations_snapshots SET picture = jsonb_set(picture, '{as_of}',"
        " '\"2025-07-12T18:32:00Z\"'), as_of = '2025-07-12T18:32:00Z'"
    )
    assert shown_of(world, action_id) is False


# `record(..., expect_run_id=...)`: bucla agentului cere rularea contextului ei.


def record_expecting(api, run_id, *actions: dict):
    engine = api.app.state.engine
    return api.portal.call(
        functools.partial(decisions.record, engine, EVENT, draft(*actions), expect_run_id=run_id)
    )


def revision_drawn(database) -> tuple:
    return tuple(
        database.execute("SELECT last_value, is_called FROM agent_decision_revision_seq").fetchone()
    )


def test_expect_run_id_equal_to_the_current_run_records_as_without_it(world, database, heard):
    set_mode(world, "autonomous")
    decision = record_expecting(world, "seara-agent-7f3a", MOVE)
    assert decision is not None and decision.run_id == "seara-agent-7f3a"
    assert [action.status for action in decision.actions] == ["executing"]
    (command,) = queued(database, decision.id)
    assert command["purpose"] == "apply" and command["issuer"] == "agent"
    assert [item.id for item in decision_messages(heard)] == [decision.id]


@pytest.mark.parametrize("change", ["other_run", "no_picture", "off"])
def test_expect_run_id_writes_nothing_for_another_run_no_picture_or_mode_off(
    world, database, heard, change
):
    set_mode(world, "autonomous")
    if change == "other_run":
        send_picture(world, run_id="alta-rulare")
    elif change == "no_picture":
        database.execute("DELETE FROM operations_snapshots")
    else:
        set_mode(world, "off")
    before = revision_drawn(database)
    heard.clear()
    assert record_expecting(world, "seara-agent-7f3a", MOVE, NOTIFY) is None
    counts = database.execute(
        "SELECT (SELECT count(*) FROM agent_decisions), (SELECT count(*) FROM"
        " agent_decision_actions), (SELECT count(*) FROM simulation_commands)"
    ).fetchone()
    assert tuple(counts) == (0, 0, 0)
    assert revision_drawn(database) == before and decision_messages(heard) == []
    last = database.execute(
        "SELECT last_decision_at FROM agent_state WHERE event_id = %s", [EVENT]
    ).fetchone()[0]
    assert last is None


def test_without_expect_run_id_mode_off_and_another_run_still_record(world, database):
    """Ceilalți apelanți nu dau argumentul: `record` se poartă ca înainte."""
    send_picture(world, run_id="alta-rulare")
    decision = record(world, MOVE)
    assert decision["mode"] == "off" and decision["run_id"] == "alta-rulare"
    assert decision["actions"][0]["status"] == "proposed"


def test_expect_run_id_is_checked_under_the_locks(world, database):
    """O rulare nouă care sosește cât `record` așteaptă blocările nu lasă nicio decizie: rularea
    se citește după `evening_lock.writing`, `order_lock` și rândul tabloului."""
    set_mode(world, "autonomous")
    engine = world.app.state.engine
    real = decisions._writing
    done = []

    async def writing(connection, event_id):
        if not done:
            done.append(True)
            await operations.store(
                engine, schemas.OperationsUpdate.model_validate(peak(run_id="alta-rulare"))
            )
        await real(connection, event_id)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(decisions, "_writing", writing)
        assert record_expecting(world, "seara-agent-7f3a", MOVE) is None
    assert done == [True]
    assert database.execute("SELECT count(*) FROM agent_decisions").fetchone()[0] == 0
    assert queued(database) == []


# --- FIX ROUND 2: Z10, `Past.released` ---
#
# Poarta Arenei are 2 angajați de poartă ai ei, iar dispecerul cere minimum 2. Agentul aduce încă
# 2 din rezervă (`TO_ARENA`), deci tabloul arată 4. Mutarea verificată (`MOVE`) ia 2 de la Poarta
# Arenei: cât cei aduși sunt fixați, din 4 rămân 2 de socotit, deci 0 după mutare: refuz. Cu 4
# oameni ai postului (după eliberare), ar rămâne 2: trece, dar doar dacă `released` este adevărat.

TO_ARENA = pool_move(2, {"kind": "gate", "id": "poarta-arena"})
REINFORCED_AT = "2025-07-12T18:30:40Z"
UNDO_UNTIL = "2025-07-12T19:00:40Z"
RELEASED_AT = "2025-07-12T19:00:41Z"


def arena(present: int, as_of: str, **changes) -> dict:
    """Tabloul de vârf cu atâția angajați de poartă la Poarta Arenei și minimul 2 la porți."""
    dispatcher = {**peak()["dispatcher"], "gate_min_staff": 2}
    return arena_with(present, as_of=as_of, dispatcher=dispatcher, **changes)


def released_of(api, action_id) -> bool:
    (earlier,) = [past for owner, past in _past_of(api) if str(owner) == str(action_id)]
    return earlier.released


def refusal_of(api, action: dict = MOVE) -> str | None:
    refusal = _precheck(api, action)
    return None if refusal is None else refusal.code


def reinforced(api, database) -> tuple[str, str]:
    """Agentul a adus 2 angajați la Poarta Arenei, aplicat și arătat de tablou.

    Întoarce id-ul deciziei și al acțiunii."""
    send_picture(api, arena(2, START))
    decision, _ = applied_move(api, database, TO_ARENA, at=REINFORCED_AT)
    send_picture(api, arena(4, "2025-07-12T18:31:00Z"))
    action_id = decision["actions"][0]["id"]
    assert shown_of(api, action_id) is True and released_of(api, action_id) is False
    return decision["id"], action_id


def automatic_release(api, database, action_id) -> dict:
    """La `undo_until`, eliberarea automată pleacă; întoarce comanda ei."""
    set_clock(api, UNDO_UNTIL)
    tick(api)
    (release,) = [row for row in queued(database) if row["purpose"] == "undo"]
    assert (release["issuer"], str(release["action_id"])) == ("agent", action_id)
    assert release["action"]["kind"] == "release_staff"
    return release


def test_z10_the_verifiers_case_refused_until_the_release_shows_then_allowed(world, database):
    _, action_id = reinforced(world, database)
    set_clock(world, "2025-07-12T18:36:00Z")
    # (a) la propunere: cei 2 aduși de agent nu țin minimul postului.
    refused_now = record(world, MOVE)["actions"][0]
    assert refused_now["status"] == "refused"
    assert refused_now["refusal"]["code"] == "min_staff_at_post"
    # (a) la trimitere: propusă cât postul avea 6, acceptată de un om după ce are 4.
    set_mode(world, "supervised")
    send_picture(world, arena(6, "2025-07-12T18:36:00Z"))
    proposal = record(world, MOVE)
    assert proposal["actions"][0]["status"] == "proposed"
    send_picture(world, arena(4, "2025-07-12T18:36:10Z"))
    response = post(world, proposal["id"], "accept")
    assert response.status_code == 200
    accepted = response.json()["actions"][0]
    assert (accepted["status"], accepted["refusal"]["by"]) == ("refused", "guardrail")
    assert accepted["refusal"]["code"] == "min_staff_at_post"
    assert [row["purpose"] for row in queued(database, proposal["id"])] == []
    # (b) eliberarea automată este aplicată; tabloul de dinainte de rezultat nu o arată.
    release = automatic_release(world, database, action_id)
    report(world, release["id"], applied(RELEASED_AT, staff_moved=2))
    assert released_of(world, action_id) is False
    assert refusal_of(world) == "min_staff_at_post"
    # Tabloul strict de după eliberare: cei 2 aduși au plecat. Mutarea respectă minimul pe el.
    send_picture(world, arena(2, "2025-07-12T19:00:42Z"))
    assert released_of(world, action_id) is True
    assert refusal_of(world) == "min_staff_at_post"
    # Postul are din nou 4 oameni ai lui: aceeași mutare trece (fără `released`, încă un refuz).
    send_picture(world, arena(4, "2025-07-12T19:00:43Z"))
    assert released_of(world, action_id) is True
    assert refusal_of(world) is None
    proposal = record(world, MOVE)
    assert proposal["actions"][0]["status"] == "proposed"
    accepted = post(world, proposal["id"], "accept").json()["actions"][0]
    assert accepted["status"] == "executing"
    (command,) = queued(database, proposal["id"])
    assert (command["issuer"], command["purpose"]) == ("human", "apply")


def test_z10_a_picture_at_the_same_moment_as_the_release_does_not_show_it(world, database):
    _, action_id = reinforced(world, database)
    release = automatic_release(world, database, action_id)
    report(world, release["id"], applied(RELEASED_AT, staff_moved=2))
    send_picture(world, arena(4, RELEASED_AT))
    assert released_of(world, action_id) is False
    assert refusal_of(world) == "min_staff_at_post"
    send_picture(world, arena(4, "2025-07-12T19:00:42Z"))
    assert released_of(world, action_id) is True
    assert refusal_of(world) is None


def test_z10_a_picture_received_before_the_result_does_not_show_the_release(world, database):
    _, action_id = reinforced(world, database)
    release = automatic_release(world, database, action_id)
    # `as_of` este după aplicare, dar tabloul a sosit înainte ca rezultatul să fie păstrat.
    send_picture(world, arena(4, "2025-07-12T19:00:50Z"))
    report(world, release["id"], applied(RELEASED_AT, staff_moved=2))
    assert released_of(world, action_id) is False
    assert refusal_of(world) == "min_staff_at_post"
    send_picture(world, arena(4, "2025-07-12T19:00:51Z"))
    assert released_of(world, action_id) is True


def test_z10_a_lost_release_never_counts(world, database):
    decision_id, action_id = reinforced(world, database)
    release = automatic_release(world, database, action_id)
    expire(database, release["id"], 31)
    tick(world)
    assert [row["status"] for row in inverses_of(database, decision_id)] == ["expired"]
    send_picture(world, arena(4, "2025-07-12T19:01:00Z"))
    assert released_of(world, action_id) is False
    assert refusal_of(world) == "min_staff_at_post"


def test_z10_an_automatic_nothing_to_release_counts_after_a_later_picture(world, database):
    _, action_id = reinforced(world, database)
    release = automatic_release(world, database, action_id)
    report(world, release["id"], refused("nothing_to_release", at=RELEASED_AT))
    assert released_of(world, action_id) is False
    send_picture(world, arena(4, "2025-07-12T19:00:42Z"))
    assert released_of(world, action_id) is True
    assert refusal_of(world) is None


def test_z10_a_persons_undo_refused_with_nothing_to_release_does_not_count(world, database):
    decision_id, action_id = reinforced(world, database)
    set_clock(world, "2025-07-12T18:36:00Z")
    assert post(world, decision_id, "undo").status_code == 200
    (person,) = inverses_of(database, decision_id)
    assert person["issuer"] == "human"
    report(world, person["id"], refused("nothing_to_release", at="2025-07-12T18:36:01Z"))
    assert fetch(world, decision_id)["actions"][0]["status"] == "applied"
    send_picture(world, arena(4, "2025-07-12T18:37:00Z"))
    assert released_of(world, action_id) is False
    assert refusal_of(world) == "min_staff_at_post"
    # `nothing_to_release` încheie și eliberarea automată: postul rămâne fără cei 2 până la
    # sfârșitul rulării, pe partea sigură.
    set_clock(world, "2025-07-12T19:01:00Z")
    tick(world)
    send_picture(world, arena(4, "2025-07-12T19:01:00Z"))
    assert len(inverses_of(database, decision_id)) == 1
    assert released_of(world, action_id) is False


def test_z10_a_release_of_another_run_does_not_count(world, database):
    _, action_id = reinforced(world, database)
    release = automatic_release(world, database, action_id)
    report(world, release["id"], applied(RELEASED_AT, staff_moved=2))
    # Inversa păstrată pentru altă rulare decât tabloul nu arată nimic pentru acesta.
    database.execute(
        "UPDATE simulation_commands SET run_id = 'seara-veche' WHERE id = %s", [release["id"]]
    )
    send_picture(world, arena(4, "2025-07-12T19:00:42Z"))
    assert released_of(world, action_id) is False
    assert refusal_of(world) == "min_staff_at_post"
    # Într-o rulare nouă, acțiunile celei vechi nu mai sunt deloc în `past`.
    send_picture(world, arena(4, "2025-07-12T19:00:43Z", run_id="seara-noua"))
    assert [owner for owner, _ in _past_of(world) if owner is not None] == []
    assert refusal_of(world) is None


def test_z10_a_late_result_on_the_release_counts_with_the_next_later_picture(world, database):
    decision_id, action_id = reinforced(world, database)
    release = automatic_release(world, database, action_id)
    expire(database, release["id"], 31)
    tick(world)
    send_picture(world, arena(4, "2025-07-12T19:01:00Z"))
    assert released_of(world, action_id) is False
    # Rezultatul sosit după expirare se păstrează; tabloul de dinaintea lui nu îl arată.
    report(world, release["id"], applied(RELEASED_AT, staff_moved=2))
    assert queued(database, decision_id)[-1]["status"] == "applied"
    assert released_of(world, action_id) is False
    assert refusal_of(world) == "min_staff_at_post"
    send_picture(world, arena(4, "2025-07-12T19:01:10Z"))
    assert released_of(world, action_id) is True
    assert refusal_of(world) is None


def test_z10_only_a_move_is_released_and_a_persons_applied_undo_counts(world, database):
    decision_id, action_id = reinforced(world, database)
    lanes = record(world, LANES)
    (command,) = queued(database, lanes["id"])
    report(world, command["id"], applied(REINFORCED_AT, previous_lanes=4))
    lanes_id = lanes["actions"][0]["id"]
    set_clock(world, "2025-07-12T18:36:00Z")
    for undone in (decision_id, lanes["id"]):
        assert post(world, undone, "undo").status_code == 200
        inverse = inverses_of(database, undone)[-1]
        report(world, inverse["id"], applied("2025-07-12T18:36:01Z"))
    send_picture(world, arena(4, "2025-07-12T18:37:00Z"))
    assert released_of(world, action_id) is True
    assert released_of(world, lanes_id) is False


def test_z10_an_automatic_release_refused_with_another_code_does_not_count(world, database):
    _, action_id = reinforced(world, database)
    release = automatic_release(world, database, action_id)
    report(world, release["id"], refused("simulator_busy", at=RELEASED_AT))
    send_picture(world, arena(4, "2025-07-12T19:00:42Z"))
    assert released_of(world, action_id) is False
    assert refusal_of(world) == "min_staff_at_post"


# --- Z11: golirea serii se anunță o singură dată, cu `decisions` ---


def test_z11_a_reset_is_one_operations_updated_with_decisions_and_no_decision(api, monkeypatch):
    from tests.test_live import Stream

    set_clock(api)
    stream = Stream(api, monkeypatch)
    stream.until("agent")
    send_picture(api)
    stream.until("operations_updated")
    record(api, MOVE)
    stream.until("decision")
    assert api.post("/v1/simulation/reset").status_code == 204
    after_reset = []
    for _ in range(10):
        event, data, *_ = api.portal.call(stream.messages.__anext__).split("\n")
        after_reset.append((event.removeprefix("event: "), data.removeprefix("data: ")))
    names = [name for name, _ in after_reset]
    assert names.count("operations_updated") == 1
    assert "decision" not in names
    (body,) = [data for name, data in after_reset if name == "operations_updated"]
    topics = json.loads(body)["topics"]
    assert "decisions" in topics
    assert topics == ["operations", "gate_staffing", "situation", "decisions"]
    assert api.get(DECISIONS).json()["decisions"] == []


# --- Z12: ordinea blocărilor pe arborele unit, sub încărcare ---

LOCK_SEARCH_OPERATIONS = int(os.environ.get("DECISIONS_LOCK_SEARCH_OPERATIONS", "400"))
RUNS = ("seara-agent-7f3a", "rulare-b")


def _deadlocks(database) -> int:
    """Impasurile găsite de bază. Conexiunile își trimit numărătorile cel mult o dată pe secundă,
    deci se citește după o pauză și fără instantaneul păstrat de conexiunea de test."""
    time.sleep(1.5)
    database.execute("SELECT pg_stat_clear_snapshot()")
    return database.execute(
        "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()"
    ).fetchone()[0]


def test_z12_mixed_writers_never_deadlock_and_leave_no_old_run_pollable(
    world, database, monkeypatch, caplog
):
    """Trecerile, deciziile (cu și fără acțiuni), acceptările, anulările, tablourile a două rulări
    care alternează, citirile cozii, rezultatele și golirile, deodată, pe conexiuni separate, cu
    `COMMAND_EXPIRY_SECONDS` mic, ca `expire_stale` să concureze cu restul. Numărul de operații:
    `DECISIONS_LOCK_SEARCH_OPERATIONS` (implicit 400)."""
    import httpx

    from sqlalchemy import text as text_sql

    monkeypatch.setattr(commands, "COMMAND_EXPIRY_SECONDS", 1)
    set_mode(world, "autonomous")
    engine = world.app.state.engine
    rng = random.Random(12)
    counts: dict = {}
    problems: list = []
    before = _deadlocks(database)
    turn = {"run": 0}

    async def scenario():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=world.app), base_url="http://t",
            headers={"Authorization": f"Bearer {TOKEN}"}, timeout=120,
        ) as client:  # fmt: skip

            async def picture():
                turn["run"] += 1
                run_id = RUNS[turn["run"] // 5 % 2]
                as_of = after(turn["run"])
                return await client.put(
                    "/v1/simulation/operations", json=peak(run_id=run_id, as_of=as_of)
                )

            async def one(index):
                kind = rng.choice(
                    ["record", "record", "no_action", "accept", "reject", "undo", "undo",
                     "tick", "result", "result", "result", "poll", "picture", "picture"]
                )  # fmt: skip
                response = None
                if index % 211 == 210:
                    kind = "reset"
                    response = await client.post("/v1/simulation/reset")
                    await client.put(
                        "/v1/simulation/clock", json={"now": START, "speed": 1, "running": False}
                    )
                    turn["run"] = 0
                    await picture()
                elif kind == "record":
                    actions = rng.choice(
                        [[MOVE], [NOTIFY], [LANES], [{**MOVE, "count": 1}, LANES],
                         [pool_move(1, {"kind": "gate", "id": "poarta-vest"})]]
                    )  # fmt: skip
                    await decisions.record(engine, EVENT, draft(*actions))
                elif kind == "no_action":
                    await decisions.record(engine, EVENT, draft(kind="no_action"))
                elif kind in ("accept", "reject", "undo"):
                    listing = (await client.get(DECISIONS)).json().get("decisions", [])
                    if listing:
                        chosen = rng.choice(listing)["id"]
                        response = await client.post(f"{DECISIONS}/{chosen}/{kind}")
                elif kind == "tick":
                    await decisions.tick(engine, EVENT)
                elif kind == "poll":
                    response = await client.get("/v1/simulation/commands")
                elif kind == "result":
                    pending = (await client.get("/v1/simulation/commands")).json()["commands"]
                    if not pending:
                        # Un rezultat târziu, pentru o comandă deja expirată.
                        async with engine.connect() as connection:
                            rows = await connection.execute(
                                text_sql(
                                    "SELECT id, action FROM simulation_commands"
                                    " WHERE result IS NULL ORDER BY sequence DESC LIMIT 5"
                                )
                            )
                            pending = [{"id": str(row.id), "action": row.action} for row in rows]
                    if pending:
                        command = rng.choice(pending)
                        body = rng.choice(
                            [applied(staff_moved=1, previous_lanes=2), refused()]
                            if command["action"]["kind"] == "set_gate_lanes"
                            else [applied(staff_moved=1), applied(staff_moved=1), refused(),
                                  refused("nothing_to_release")]
                        )  # fmt: skip
                        response = await client.post(
                            f"/v1/simulation/commands/{command['id']}/result", json=body
                        )
                else:
                    response = await picture()
                return kind, None if response is None else response.status_code, response

            async def guarded(index, gate):
                async with gate:
                    kind = "?"
                    try:
                        kind, code, response = await asyncio.wait_for(one(index), 60)
                        counts[(kind, code)] = counts.get((kind, code), 0) + 1
                        if code is not None and code >= 500:
                            problems.append((kind, code, response.text[:200]))
                    except TimeoutError:
                        problems.append((kind, "lock_timeout", index))
                    except Exception as error:  # noqa: BLE001 — orice eroare este o problemă
                        problems.append((kind, type(error).__name__, str(error)[:300]))

            gate = asyncio.Semaphore(12)
            await asyncio.gather(*(guarded(index, gate) for index in range(LOCK_SEARCH_OPERATIONS)))
            # Ultima citire a cozii expiră ce a rămas fără rezultat; apoi nicio comandă `pending`
            # nu poate fi a altei rulări decât tabloul păstrat.
            await client.get("/v1/simulation/commands")

    with caplog.at_level("ERROR", logger="festflow.services.decisions"):
        world.portal.call(scenario)
    deadlocks = _deadlocks(database) - before
    tick_errors = [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
    old_run = database.execute(
        "SELECT count(*) FROM simulation_commands c LEFT JOIN operations_snapshots s"
        " ON s.event_id = c.event_id WHERE c.status = 'pending'"
        " AND (s.run_id IS NULL OR c.run_id IS DISTINCT FROM s.run_id)"
    ).fetchone()[0]
    operations_run = sum(counts.values())
    print(
        "Z12 search: operations", operations_run, "deadlocks", deadlocks, "problems",
        len(problems), "tick errors", len(tick_errors), "old-run pollable", old_run,
        "counts", sorted(counts.items(), key=str),
    )  # fmt: skip
    assert operations_run == LOCK_SEARCH_OPERATIONS
    assert (deadlocks, problems, tick_errors, old_run) == (0, [], [], 0)
    assert any(kind == "poll" for kind, _ in counts) and any(kind == "reset" for kind, _ in counts)
