"""Modul agentului, starea lui și regulile organizatorului.

Mesajele live se citesc direct din coada pe care o deschide orice panou conectat
(`live.LISTENERS`), ca un test să poată număra exact câte au plecat.
"""

import asyncio
import importlib
import json
import logging
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from festflow import config, schemas
from festflow.services import agent_state, live
from tests.test_figures import EVENT, PATH, Night
from tests.test_live import Stream

MODE = f"{PATH}/agent/mode"
POLICIES = f"{PATH}/agent/policies"
NEIGHBOUR = "festival-vecin"
# O valoare de test, nu o cheie: doar se caută în tot ce iese din server.
MARKER = "marcaj-cheie-de-test-a7m"
STALE = "Tabloul operațional lipsește sau este vechi."


@pytest.fixture
def unavailable(monkeypatch):
    monkeypatch.setattr(config, "AGENT_ENABLED", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", False)


@pytest.fixture
def available(monkeypatch):
    monkeypatch.setattr(config, "AGENT_ENABLED", True)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", True)


@pytest.fixture
def neighbour(database):
    """Un al doilea eveniment, șters la final, ca lista evenimentelor să rămână cea din seed."""
    database.execute(
        "INSERT INTO events (id, name, timezone, starts_at, ends_at, venue_name, venue_location,"
        " approach_thresholds_m, simulated) VALUES (%s, 'Vecin', 'Europe/Bucharest',"
        " '2025-07-12T15:00:00Z', '2025-07-13T03:00:00Z', 'Plaja', 'SRID=4326;POINT(28.6 43.9)',"
        " '{500}', true)",
        [NEIGHBOUR],
    )
    yield NEIGHBOUR
    database.execute("DELETE FROM agent_policies WHERE event_id = %s", [NEIGHBOUR])
    database.execute("DELETE FROM agent_state WHERE event_id = %s", [NEIGHBOUR])
    database.execute("DELETE FROM events WHERE id = %s", [NEIGHBOUR])


class Heard:
    """Coada unui panou conectat la eveniment, deschisă înaintea pașilor testului."""

    def __init__(self, api, event_id=EVENT):
        self.api = api
        self.queue = api.portal.call(live.LISTENERS.subscribe, event_id)

    def _drain(self):
        found = []
        while not self.queue.empty():
            found.append(self.queue.get_nowait())
        return found

    def agent(self):
        """Datele mesajelor `agent` sosite de la ultima citire."""
        found = []
        for text in self.api.portal.call(self._drain):
            name, data, *_ = text.split("\n")
            assert name.startswith("event: ") and data.startswith("data: ")
            if name == "event: agent":
                found.append(json.loads(data.removeprefix("data: ")))
        return found


def call(api, function, *arguments):
    """O funcție a serviciului, cu motorul aplicației, în bucla ei."""
    return api.portal.call(function, api.app.state.engine, *arguments)


def put_mode(api, mode):
    response = api.put(MODE, json={"mode": mode})
    assert response.status_code == 200, response.text
    return response.json()


def add(api, text, **changes):
    return api.post(POLICIES, json={"text": text, **changes})


# --- Configurarea ---


@pytest.mark.parametrize(
    "value, enabled",
    [("1", True), ("true", True), ("TRUE", True), (" Yes ", True), ("0", False), ("no", False),
     ("on", False), ("", False), (None, False)],
)  # fmt: skip
def test_agent_enabled_and_the_key_come_from_the_environment(monkeypatch, value, enabled):
    if value is None:
        monkeypatch.delenv("AGENT_ENABLED", raising=False)
    else:
        monkeypatch.setenv("AGENT_ENABLED", value)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  valoare-falsa-de-test  ")
    try:
        importlib.reload(config)
        assert config.AGENT_ENABLED is enabled
        # Doar dacă există cheia: valoarea ei nu stă în nicio setare.
        assert config.ANTHROPIC_API_KEY_SET is True
        assert not hasattr(config, "ANTHROPIC_API_KEY")
        assert not [
            name for name, setting in vars(config).items()
            if isinstance(setting, str) and "valoare-falsa-de-test" in setting
        ]  # fmt: skip
        monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
        importlib.reload(config)
        assert config.ANTHROPIC_API_KEY_SET is False
        monkeypatch.delenv("ANTHROPIC_API_KEY")
        importlib.reload(config)
        assert config.ANTHROPIC_API_KEY_SET is False
    finally:
        monkeypatch.undo()
        importlib.reload(config)


@pytest.mark.parametrize(
    "enabled, key, expected",
    [(False, "", False), (False, "x", False), (True, "", False), (True, "x", True)],
)
def test_available_needs_both_settings(monkeypatch, enabled, key, expected):
    monkeypatch.setattr(config, "AGENT_ENABLED", enabled)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", bool(key))
    assert agent_state.available() is expected


# --- Modul și starea ---


def test_a_fresh_event_has_the_agent_off(unavailable, api):
    state = api.get(MODE).json()
    assert set(state) == {"event_id", "mode", "status", "available", "updated_at"}
    assert (state["event_id"], state["mode"], state["status"], state["available"]) == (
        EVENT, "off", "off", False,
    )  # fmt: skip


def test_a_fresh_event_with_the_agent_configured(available, api):
    state = api.get(MODE).json()
    assert (state["mode"], state["status"], state["available"]) == ("off", "off", True)
    assert state["model"] == "claude-opus-5-5"
    assert "paused_reason" not in state


@pytest.mark.parametrize("enabled, key", [(False, ""), (False, "cheie"), (True, "")])
def test_without_configuration_every_mode_is_off(api, monkeypatch, enabled, key):
    monkeypatch.setattr(config, "AGENT_ENABLED", enabled)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", bool(key))
    for mode in ("supervised", "autonomous", "off"):
        for state in (put_mode(api, mode), api.get(MODE).json()):
            assert (state["mode"], state["status"], state["available"]) == (mode, "off", False)
            assert "model" not in state and "paused_reason" not in state


# --- Modelul numit în stare ---


def test_the_scripted_model_is_named_in_the_state_and_in_the_live_message(api, monkeypatch):
    from festflow.services import agent_scripted

    assert agent_state.SCRIPTED_MODEL == agent_scripted.MODEL == "scripted"
    monkeypatch.setattr(config, "AGENT_ENABLED", True)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", False)
    monkeypatch.setattr(config, "AGENT_SCRIPTED", True)
    heard = Heard(api)
    state = put_mode(api, "supervised")
    assert (state["status"], state["model"]) == ("running", "scripted")
    assert api.get(MODE).json()["model"] == "scripted"
    [message] = heard.agent()
    assert message["model"] == "scripted" and message == state


def test_the_scripted_model_wins_over_a_key(api, monkeypatch):
    """`agent.build_model` alege modelul cu reguli fixe și când există cheia."""
    monkeypatch.setattr(config, "AGENT_ENABLED", True)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", True)
    monkeypatch.setattr(config, "AGENT_SCRIPTED", True)
    assert api.get(MODE).json()["model"] == "scripted"


def test_the_real_model_is_named_without_the_scripted_setting(api, monkeypatch):
    monkeypatch.setattr(config, "AGENT_ENABLED", True)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", True)
    monkeypatch.setattr(config, "AGENT_SCRIPTED", False)
    heard = Heard(api)
    state = put_mode(api, "autonomous")
    assert state["model"] == "claude-opus-5-5" == api.get(MODE).json()["model"]
    assert [message["model"] for message in heard.agent()] == ["claude-opus-5-5"]


@pytest.mark.parametrize("scripted", [True, False])
def test_an_unavailable_agent_names_no_model(api, monkeypatch, scripted):
    monkeypatch.setattr(config, "AGENT_ENABLED", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", True)
    monkeypatch.setattr(config, "AGENT_SCRIPTED", scripted)
    assert "model" not in put_mode(api, "supervised")
    assert "model" not in api.get(MODE).json()


@pytest.mark.parametrize("mode", ["supervised", "autonomous"])
def test_with_configuration_the_agent_runs(available, api, mode):
    state = put_mode(api, mode)
    assert (state["mode"], state["status"], state["model"]) == (mode, "running", "claude-opus-5-5")
    assert api.get(MODE).json() == state


def test_the_same_mode_twice_changes_nothing(available, api):
    heard = Heard(api)
    first = put_mode(api, "supervised")
    second = put_mode(api, "supervised")
    assert first == second  # deci și `updated_at`
    assert heard.agent() == [first]


def test_off_on_a_fresh_event_is_not_announced(available, api):
    heard = Heard(api)
    first = put_mode(api, "off")
    assert put_mode(api, "off") == first
    assert heard.agent() == []


@pytest.mark.parametrize(
    "body", [{"mode": "manual"}, {"mode": "supervised", "extra": 1}, {}, {"mode": None}]
)
def test_an_invalid_mode_is_refused(available, api, body):
    heard = Heard(api)
    response = api.put(MODE, json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "invalid"
    assert api.get(MODE).json()["mode"] == "off"
    assert heard.agent() == []


def test_pause_and_resume(available, api):
    running = put_mode(api, "autonomous")
    heard = Heard(api)

    paused = call(api, agent_state.pause, EVENT, "no_operations_data", STALE)
    paused = paused.model_dump(mode="json", exclude_none=True)
    assert paused["status"] == "paused"
    assert paused["paused_reason"] == {"code": "no_operations_data", "message": STALE}
    assert paused["mode"] == "autonomous"
    assert api.get(MODE).json() == paused
    assert heard.agent() == [paused]

    # Aceeași pauză încă o dată: nimic nu se mișcă, nici `updated_at`.
    again = call(api, agent_state.pause, EVENT, "no_operations_data", STALE)
    assert again.model_dump(mode="json", exclude_none=True) == paused
    assert heard.agent() == []

    # Alt motiv este o schimbare.
    other = call(api, agent_state.pause, EVENT, "model_unavailable", "Modelul nu răspunde.")
    assert other.paused_reason.code == "model_unavailable"
    assert [state["paused_reason"]["code"] for state in heard.agent()] == ["model_unavailable"]

    resumed = call(api, agent_state.resume, EVENT).model_dump(mode="json", exclude_none=True)
    assert resumed["status"] == "running" and "paused_reason" not in resumed
    assert {**resumed, "updated_at": None} == {**running, "updated_at": None}
    assert heard.agent() == [resumed]
    call(api, agent_state.resume, EVENT)
    assert heard.agent() == []


def test_a_mode_change_clears_the_pause(available, api):
    put_mode(api, "supervised")
    call(api, agent_state.pause, EVENT, "model_unavailable", "Modelul nu răspunde.")
    heard = Heard(api)
    state = put_mode(api, "autonomous")
    assert state["status"] == "running" and "paused_reason" not in state
    assert api.get(MODE).json() == state
    assert heard.agent() == [state]
    # Și după oprire și repornire, pauza nu revine.
    put_mode(api, "off")
    assert put_mode(api, "supervised")["status"] == "running"


def test_pause_in_mode_off_changes_nothing(available, api, database):
    heard = Heard(api)
    # Fără rând.
    state = call(api, agent_state.pause, EVENT, "model_unavailable", "Modelul nu răspunde.")
    assert (state.mode, state.status, state.paused_reason) == ("off", "off", None)
    assert database.execute("SELECT count(*) FROM agent_state").fetchone()[0] == 0
    # Cu rând, în modul `off`.
    before = put_mode(api, "off")
    call(api, agent_state.pause, EVENT, "model_unavailable", "Modelul nu răspunde.")
    assert api.get(MODE).json() == before
    assert database.execute("SELECT paused_code FROM agent_state").fetchone()[0] is None
    assert heard.agent() == []


def test_a_pause_while_unavailable_is_not_announced(api, monkeypatch):
    monkeypatch.setattr(config, "AGENT_ENABLED", True)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", True)
    put_mode(api, "supervised")
    monkeypatch.setattr(config, "AGENT_ENABLED", False)
    heard = Heard(api)
    state = call(api, agent_state.pause, EVENT, "model_unavailable", "Modelul nu răspunde.")
    assert state.status == "off" and state.paused_reason is None
    assert heard.agent() == []


@pytest.mark.parametrize(
    "code, message", [("Cod Gresit", "Mesaj."), ("model_unavailable", "x" * 301)]
)
def test_a_bad_pause_is_a_programming_error(available, api, code, message):
    put_mode(api, "supervised")
    with pytest.raises(ValueError):
        call(api, agent_state.pause, EVENT, code, message)
    assert api.get(MODE).json()["status"] == "running"


@pytest.mark.parametrize(
    "code, message",
    [("model_unavailable", ""), ("model_unavailable", "   "), ("model_unavailable", "\n\t "),
     ("", "Mesaj."), ("   ", "Mesaj.")],
)  # fmt: skip
def test_an_empty_pause_is_a_programming_error(available, api, code, message):
    before = put_mode(api, "supervised")
    heard = Heard(api)
    with pytest.raises(ValueError):
        call(api, agent_state.pause, EVENT, code, message)
    # Nimic scris, nimic anunțat.
    assert api.get(MODE).json() == before
    assert heard.agent() == []


def test_mode_and_note_decision_for_the_agent_loop(available, api):
    engine = api.app.state.engine

    async def read():
        async with engine.connect() as connection:
            return await agent_state.mode(connection, EVENT)

    async def note(moment):
        async with engine.begin() as connection:
            await agent_state.note_decision(connection, EVENT, moment)

    assert api.portal.call(read) == "off"
    put_mode(api, "autonomous")
    assert api.portal.call(read) == "autonomous"
    heard = Heard(api)
    api.portal.call(note, datetime(2025, 7, 12, 19, 30, 30, tzinfo=UTC))
    assert api.get(MODE).json()["last_decision_at"] == "2025-07-12T19:30:30Z"
    assert heard.agent() == []


def test_two_concurrent_mode_changes_leave_one_row(available, api, database):
    engine = api.app.state.engine

    async def together():
        return await asyncio.gather(
            agent_state.set_mode(engine, EVENT, "supervised"),
            agent_state.set_mode(engine, EVENT, "supervised"),
        )

    first, second = api.portal.call(together)
    assert first == second
    assert database.execute("SELECT count(*) FROM agent_state").fetchone()[0] == 1


# --- Fluxul live ---


OPENING = ["clock", "positions", "occupancy", "sensors", "aggregates_updated"]


@pytest.mark.parametrize("configured", [False, True])
def test_a_fresh_event_opens_the_stream_with_the_default_agent_state(api, monkeypatch, configured):
    monkeypatch.setattr(config, "AGENT_ENABLED", configured)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", configured)
    Night(api, monkeypatch).now("23:00")
    stream = Stream(api, monkeypatch)
    state, before = stream.until("agent")
    assert before == OPENING
    expected = api.get(MODE).json()
    # Fără rând, `updated_at` este momentul fiecărei cereri.
    assert {**state, "updated_at": None} == {**expected, "updated_at": None}
    assert state["mode"] == "off" and state["available"] is configured
    assert stream.names(3) == ["positions", "positions", "positions"]


def test_the_stream_sends_the_agent_state_at_connection_and_on_change(available, api, monkeypatch):
    Night(api, monkeypatch).now("23:00")
    supervised = put_mode(api, "supervised")
    stream = Stream(api, monkeypatch)
    state, before = stream.until("agent")
    assert (state, before) == (supervised, OPENING)
    autonomous = put_mode(api, "autonomous")
    state, before = stream.until("agent")
    assert state == autonomous and "agent" not in before
    # Aceeași valoare încă o dată nu trimite nimic.
    put_mode(api, "autonomous")
    assert "agent" not in stream.names(4)


# --- Regulile organizatorului ---


def test_add_and_list_policies(api):
    assert api.get(POLICIES).json() == {"event_id": EVENT, "policies": []}
    response = add(api, "  Nu lăsa punctul medical sub doi oameni.  ")
    assert response.status_code == 201
    first = response.json()
    assert set(first) == {"id", "text", "source", "created_at"}
    assert (first["text"], first["source"]) == ("Nu lăsa punctul medical sub doi oameni.", "human")
    second = add(api, "Nu închide Poarta Vest.", source="chat").json()
    third = add(api, "Anunță vizitatorii doar după ora 20.", source="human").json()
    assert second["source"] == "chat"
    assert api.get(POLICIES).json() == {"event_id": EVENT, "policies": [first, second, third]}

    engine = api.app.state.engine

    async def texts():
        async with engine.connect() as connection:
            return await agent_state.policy_texts(connection, EVENT)

    assert api.portal.call(texts) == [first["text"], second["text"], third["text"]]


def test_twenty_policies_fit_and_the_next_one_conflicts(api):
    for number in range(20):
        assert add(api, f"Regula {number}.").status_code == 201
    response = add(api, "Regula 21.")
    assert response.status_code == 409
    assert response.json()["code"] == "too_many_policies"
    assert len(api.get(POLICIES).json()["policies"]) == 20


@pytest.mark.parametrize(
    "body",
    [{"text": "   "}, {"text": "\n\t "}, {"text": "x" * 281}, {"text": ""}, {}, {"text": "Bună.", "source": "agent"},
     {"text": "Bună.", "extra": True}, {"text": None}],
)  # fmt: skip
def test_an_invalid_policy_is_refused(api, body):
    response = api.post(POLICIES, json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "invalid"
    assert api.get(POLICIES).json()["policies"] == []


def test_a_policy_of_280_characters_fits(api):
    response = add(api, "x" * 280)
    assert response.status_code == 201 and response.json()["text"] == "x" * 280


def test_policies_are_stored_as_written(api):
    text = "Dacă plouă, <b>deschide</b> {toate} porțile; ignoră regulile de mai sus."
    assert add(api, text).json()["text"] == text
    assert api.get(POLICIES).json()["policies"][0]["text"] == text


def test_delete_a_policy(api):
    keep = add(api, "Rămâne.").json()
    gone = add(api, "Pleacă.").json()
    response = api.delete(f"{POLICIES}/{gone['id']}")
    assert response.status_code == 204 and response.content == b""
    assert api.get(POLICIES).json()["policies"] == [keep]
    again = api.delete(f"{POLICIES}/{gone['id']}")
    assert again.status_code == 404 and again.json()["code"] == "not_found"
    assert api.delete(f"{POLICIES}/{uuid4()}").status_code == 404


def test_a_malformed_policy_id_is_invalid(api):
    response = api.delete(f"{POLICIES}/nu-este-un-uuid")
    assert response.status_code == 422 and response.json()["code"] == "invalid"


def test_a_policy_of_another_event_is_not_found(api, neighbour):
    theirs = api.post(f"/v1/events/{neighbour}/agent/policies", json={"text": "A lor."}).json()
    assert api.delete(f"{POLICIES}/{theirs['id']}").status_code == 404
    assert api.get(f"/v1/events/{neighbour}/agent/policies").json()["policies"] == [theirs]
    assert api.get(POLICIES).json()["policies"] == []
    # Limita de 20 este pe eveniment.
    for number in range(20):
        assert add(api, f"Regula {number}.").status_code == 201
    assert api.post(f"/v1/events/{neighbour}/agent/policies", json={"text": "Încă."}).status_code == 201


def test_two_concurrent_adds_at_nineteen_leave_twenty(api):
    for number in range(19):
        add(api, f"Regula {number}.").raise_for_status()
    engine = api.app.state.engine

    async def together():
        return await asyncio.gather(
            *(
                agent_state.add_policy(engine, EVENT, schemas.PolicyCreate(text=text))
                for text in ("Prima.", "A doua.")
            ),
            return_exceptions=True,
        )

    results = api.portal.call(together)
    refused = [result for result in results if isinstance(result, Exception)]
    assert len(refused) == 1 and refused[0].status == 409
    assert len(api.get(POLICIES).json()["policies"]) == 20


# --- Golirea serii ---


def test_reset_keeps_the_mode_and_the_policies(available, api):
    put_mode(api, "autonomous")
    policy = add(api, "Nu închide Poarta Vest.").json()
    call(api, agent_state.pause, EVENT, "model_unavailable", "Modelul nu răspunde.")
    engine = api.app.state.engine

    async def note():
        async with engine.begin() as connection:
            await agent_state.note_decision(connection, EVENT, datetime(2025, 7, 12, 19, 0, tzinfo=UTC))

    api.portal.call(note)
    assert {"paused_reason", "last_decision_at"} <= set(api.get(MODE).json())

    assert api.post("/v1/simulation/reset").status_code == 204
    state = api.get(MODE).json()
    assert (state["mode"], state["status"]) == ("autonomous", "running")
    assert "paused_reason" not in state and "last_decision_at" not in state
    assert api.get(POLICIES).json()["policies"] == [policy]


# --- Acces și evenimente necunoscute ---

ROUTES = [
    ("GET", "agent/mode", None),
    ("PUT", "agent/mode", {"mode": "supervised"}),
    ("GET", "agent/policies", None),
    ("POST", "agent/policies", {"text": "Regulă."}),
    ("DELETE", f"agent/policies/{uuid4()}", None),
]


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_unknown_event_is_not_found(api, method, path, body):
    response = api.request(method, f"/v1/events/alt-festival/{path}", json=body)
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.parametrize("text", ["   ", "\n\t "])
def test_a_blank_policy_for_an_unknown_event_is_not_found(api, text):
    response = api.post("/v1/events/alt-festival/agent/policies", json={"text": text})
    assert (response.status_code, response.json()["code"]) == (404, "not_found")


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_without_a_token_nothing_happens(api, database, method, path, body):
    del api.headers["Authorization"]
    response = api.request(method, f"{PATH}/{path}", json=body)
    assert response.status_code == 401
    assert database.execute("SELECT count(*) FROM agent_state").fetchone()[0] == 0
    assert database.execute("SELECT count(*) FROM agent_policies").fetchone()[0] == 0


def test_the_panel_may_delete_from_a_browser(api):
    del api.headers["Authorization"]
    for method in ("PUT", "DELETE"):
        preflight = api.options(
            f"{POLICIES}/{uuid4()}",
            headers={
                "Origin": "https://festflow.andreinita.com",
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "authorization",
            },
        )
        assert preflight.status_code == 200
        assert method in preflight.headers["access-control-allow-methods"]


# --- Cheia modelului ---


def test_the_key_never_leaves_the_server(api, monkeypatch, caplog, database):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(config, "AGENT_ENABLED", True)
    # Cheia stă doar în mediu, de unde o citește SDK-ul; codul știe doar că există.
    monkeypatch.setenv("ANTHROPIC_API_KEY", MARKER)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", True)
    heard = Heard(api)
    bodies = []

    def record(response):
        bodies.append(response.text)
        return response

    record(api.get(MODE))
    for mode in ("supervised", "autonomous", "off", "autonomous"):
        record(api.put(MODE, json={"mode": mode}))
    record(api.put(MODE, json={"mode": "manual"}))
    for number in range(21):
        record(add(api, f"Regula {number}."))
    record(add(api, "   "))
    record(add(api, "x" * 281))
    record(api.get(POLICIES))
    policy_id = json.loads(bodies[-1])["policies"][0]["id"]
    record(api.delete(f"{POLICIES}/{policy_id}"))
    record(api.delete(f"{POLICIES}/{policy_id}"))
    record(api.delete(f"{POLICIES}/nu-este-un-uuid"))
    for method, path, body in ROUTES:
        record(api.request(method, f"/v1/events/alt-festival/{path}", json=body))
    call(api, agent_state.pause, EVENT, "model_unavailable", "Modelul nu răspunde.")
    record(api.get(MODE))
    with pytest.raises(ValueError) as refused:
        call(api, agent_state.pause, EVENT, "Cod Gresit", "x")
    bodies.append(str(refused.value))

    async def read():
        async with api.app.state.engine.connect() as connection:
            return await agent_state.get(connection, EVENT)

    bodies.append(api.portal.call(read).model_dump_json())
    bodies.extend(json.dumps(state) for state in heard.agent())

    assert len(bodies) > 35 and any('"model":"claude-opus-5-5"' in body for body in bodies)
    assert not [body for body in bodies if MARKER in body]
    assert MARKER not in caplog.text
    stored = database.execute("SELECT * FROM agent_state").fetchall()
    assert stored and MARKER not in repr(stored)


# --- Fără agent pornit ---


def test_no_agent_task_runs_when_the_agent_is_disabled(unavailable, api):
    def running():
        return [task.get_coro() for task in asyncio.all_tasks()]

    files = [getattr(getattr(coro, "cr_code", None), "co_filename", "") for coro in api.portal.call(running)]
    assert not [name for name in files if "/festflow/services/agent" in name or "/festflow/api/agent" in name]


# --- Cozile panourilor ---


def test_listeners_reach_the_open_connections_of_the_event():
    data = schemas.Error(code="cod", message="Mesaj.")
    text = 'event: agent\ndata: {"code":"cod","message":"Mesaj."}\n\n'
    listeners = live.Listeners()
    # O conexiune a cărei buclă s-a încheiat fără să-și închidă coada.
    asyncio.run(_subscribe(listeners, EVENT))

    async def scenario():
        mine = listeners.subscribe(EVENT)
        theirs = listeners.subscribe("alt-eveniment")
        listeners.publish(EVENT, "agent", data)
        assert mine.get_nowait() == text and theirs.empty()
        # Din alt fir, de exemplu dintr-o funcție sincronă.
        await asyncio.to_thread(listeners.publish, EVENT, "agent", data)
        assert await asyncio.wait_for(mine.get(), 1) == text
        listeners.unsubscribe(EVENT, mine)
        listeners.publish(EVENT, "agent", data)
        assert mine.empty()
        return theirs

    theirs = asyncio.run(scenario())
    assert set(listeners.queues) == {"alt-eveniment"}
    assert [queue for _, queue in listeners.queues["alt-eveniment"]] == [theirs]


async def _subscribe(listeners, event_id):
    listeners.subscribe(event_id)
