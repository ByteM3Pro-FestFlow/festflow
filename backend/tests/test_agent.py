"""Bucla agentului (`festflow.services.agent`): o trecere, rundele, sarcina de fundal, rezultatul.

Niciun test nu atinge rețeaua: modelul este cel înregistrat din `tests/fakes.py`, cu o întârziere
și cu ceva de făcut „cât se gândește” (`Model`). Ceasul evenimentului stă la START, ca în
`test_decisions.py`, deci tabloul rămâne la zi și momentele nu se mișcă singure. Tabloul este cel
din exemplu, cu Acces rapid Vest fără niciun angajat (lipsesc 2, gravitate 0,7) și, dacă testul nu
cere altfel, fără incidentul medical deschis.
"""

import ast
import asyncio
import copy
import json
import logging
import math
import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event as sqlalchemy_event

from festflow import config, schemas
from festflow.services import (
    agent,
    agent_context,
    agent_model,
    agent_state,
    agent_tools,
    agent_triggers,
    decisions,
    figures,
    forecast,
    gate_staffing,
    live,
    operations,
    simulation,
    situation,
)
from festflow.services import clock as event_clock
from festflow.services.agent_model import AnthropicModel, ModelUnavailable
from tests.conftest import BACKEND, TOKEN
from tests.fakes import FakeModel, Request, call, reply
from tests.test_agent_context import COORDINATE_PAIR, UUID_TEXT
from tests.test_agent_model import SECRET, StubClient, message, status_error
from tests.test_decisions import (
    EVENT,
    START,
    after,
    applied,
    moment,
    queued,
    report,
    send_picture,
    set_clock,
    set_mode,
    stale_picture,
)
from tests.test_figures import PERIMETER, Night, enter, seen
from tests.test_operations import peak

MODULE = BACKEND / "festflow" / "services" / "agent.py"
OTHER = "alt-festival"
VEST = {"kind": "gate", "id": "poarta-vest"}
PROBLEM = "gate-understaffed:poarta-vest"
GAP = "gate.gap@gate:poarta-vest"
FREE = "staff.gate.free"
GATE_SUMMARY = "La Acces rapid Vest lipsesc 2 angajați pentru sosirile din următoarele 15 minute."
SUMMARY = "Trimit 2 angajați de poartă liberi la Acces rapid Vest."
REASONING = "La Acces rapid Vest lipsesc 2 angajați, iar 3 angajați de poartă sunt liberi."
# Un text care nu are voie să ajungă nicăieri: stă într-o excepție a modelului.
MARKER = "detaliu-secret-al-cererii-4f7a"
AGENT_LOCK = "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND classid = 20250715"


# --- Tabloul, uneltele și modelul testelor ---


def picture(*, incident=False, vest_staff=0, queue=180, run_id=None, as_of=None) -> dict:
    """Tabloul din exemplu, cu atâția angajați și atâta coadă la Acces rapid Vest."""
    body = copy.deepcopy(peak())
    gate = next(gate for gate in body["gates"] if gate["gate_id"] == "poarta-vest")
    gate.update(staff=vest_staff, queue=queue)
    post = next(post for post in body["posts"] if post["place"]["id"] == "poarta-vest")
    post["present"] = vest_staff
    post["staff"][0]["present"] = vest_staff
    if not incident:
        body["posts"] = [post for post in body["posts"] if post["place"]["kind"] != "incident"]
        urgent = next(item for item in body["incidents"] if item["id"] == "incident-3")
        urgent.update(state="resolved", resolved_at="2025-07-12T18:29:00Z")
    if run_id is not None:
        body["run_id"] = run_id
    if as_of is not None:
        body["as_of"] = as_of
    return body


def move(count=2, role="gate", to=("gate", "poarta-vest"), source=(None, None), id=None):
    arguments = {
        "role": role, "count": count, "to_kind": to[0], "to_id": to[1],
        "from_kind": source[0], "from_id": source[1],
    }  # fmt: skip
    return call("move_staff", arguments, id=id)


def finish(summary=SUMMARY, reasoning=REASONING, evidence=(GAP,), id=None):
    arguments = {"summary": summary, "reasoning": reasoning, "evidence": list(evidence)}
    return call("finish_decision", arguments, id=id)


def nothing(reasoning="Porțile sunt acoperite, nu este nimic de făcut.", evidence=(), id=None):
    return call("no_action", {"reasoning": reasoning, "evidence": list(evidence)}, id=id)


def ask(question="Deschidem Poarta Arenei mai devreme?", evidence=()):
    arguments = {
        "question": question,
        "reasoning": "Decizia depinde de programul porții, care nu este în document.",
        "evidence": list(evidence),
    }
    return call("ask_human", arguments)


class Model(FakeModel):
    """Modelul înregistrat, care poate întârzia, poate face ceva cât „se gândește” și poate
    răspunde după mesaje (`answer`) în loc de scenariu."""

    def __init__(self, *script, delay=0.0, during=None, during_call=1, answer=None):
        super().__init__(*script)
        self.delay = delay
        # `during` rulează o singură dată, în timpul apelului cu numărul `during_call`.
        self.during = during
        self.during_call = during_call
        self.answer = answer
        self.active = 0
        self.most = 0

    async def respond(self, system, tools, messages):
        self.requests.append(Request(system, copy.deepcopy(tools), copy.deepcopy(messages)))
        self.active += 1
        self.most = max(self.most, self.active)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            if self.during is not None and len(self.requests) == self.during_call:
                during, self.during = self.during, None
                await during()
            if self.answer is not None:
                return self.answer(messages)
            if not self.script:
                raise AssertionError("Modelul a fost chemat de mai multe ori decât în scenariu")
            item = self.script.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item
        finally:
            self.active -= 1


def results(request: Request) -> list[dict]:
    """Rezultatele uneltelor din ultimul mesaj al unei cereri."""
    last = request.messages[-1]
    assert last["role"] == "user" and isinstance(last["content"], list)
    return last["content"]


def payload(block: dict) -> dict:
    return json.loads(block["content"])


def opening(request: Request) -> str:
    """Prima linie a primului mesaj: propoziția declanșatorului."""
    return request.messages[0]["content"].split("\n")[0]


def document_of(request: Request) -> dict:
    """Documentul din primul mesaj, așa cum l-a primit modelul."""
    return json.loads(request.messages[0]["content"].partition("Starea de acum:\n")[2])


def quoted(sentence: str) -> str:
    """Textul dintre ghilimelele propoziției declanșatorului."""
    return sentence[sentence.find("„") + 1 : sentence.rfind("”")]


def names_problem(sentence: str, state: str, *either: str) -> bool:
    """Propoziția numește problema prin textul ei din document sau prin id-ul ei, nimic altceva."""
    return sentence.startswith(f"Declanșator: problemă {state}") and quoted(sentence) in either


def raw(*calls) -> agent_model.Reply:
    """Un răspuns scris de mână, cu apeluri pe care SDK-ul nu le-ar lăsa să existe (un nume care
    nu este text, o intrare care nu este obiect): bucla citește doar `tool_calls`."""
    return agent_model.Reply(
        stop_reason="tool_use", content=[Block() for _ in calls], tool_calls=list(calls),
        model=agent_model.MODEL,
    )  # fmt: skip


class Block:
    """Un bloc al SDK-ului, opac pentru buclă: nu se poate indexa și nu se poate scrie ca JSON."""

    def __deepcopy__(self, memo):
        return self


class Seconds:
    """Ceasul monoton al buclei, pe care îl mișcă testul."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# --- Pregătirea și citirea ---


@pytest.fixture(autouse=True)
def real_seconds(monkeypatch):
    """Memoria din proces a buclei, goală, și secundele reale ale pauzei de după un eșec, oprite."""
    agent._runs.clear()
    agent._flights.clear()
    agent._measuring.clear()
    agent._failed_at.clear()
    seconds = Seconds()
    monkeypatch.setattr(agent, "monotonic", seconds)
    return seconds


@pytest.fixture
def available(api, monkeypatch):
    """Agentul este disponibil; `api` pornește înainte, deci fără sarcina de fundal."""
    monkeypatch.setattr(config, "AGENT_ENABLED", True)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", True)
    return api


@pytest.fixture
def evening(available, database):
    """Ceasul oprit la START, tabloul la zi cu o poartă fără angajați, modul `autonomous`."""
    set_clock(available)
    send_picture(available, picture())
    set_mode(available, "autonomous")
    return available


def engine_of(api):
    return api.app.state.engine


def step(api, model, event_id=EVENT):
    return api.portal.call(agent.step, engine_of(api), event_id, model)


def stored(database) -> list[dict]:
    """Deciziile păstrate, cea mai veche prima."""
    names = (
        "id", "kind", "status", "mode", "trigger", "summary", "reasoning", "question",
        "evidence", "model", "run_id", "outcome", "outcome_due_at", "revision",
    )  # fmt: skip
    rows = database.execute(
        f"SELECT {', '.join(names)} FROM agent_decisions ORDER BY revision"
    ).fetchall()
    return [dict(zip(names, row, strict=True)) for row in rows]


def actions_of(database, decision_id) -> list[dict]:
    rows = database.execute(
        "SELECT action, status, autonomy, refusal, command_id FROM agent_decision_actions"
        " WHERE decision_id = %s ORDER BY position",
        [decision_id],
    ).fetchall()
    names = ("action", "status", "autonomy", "refusal", "command_id")
    return [dict(zip(names, row, strict=True)) for row in rows]


def state(database) -> dict:
    row = database.execute(
        "SELECT mode, paused_code, paused_message, last_heartbeat_at FROM agent_state"
        " WHERE event_id = %s",
        [EVENT],
    ).fetchone()
    return dict(zip(("mode", "paused_code", "paused_message", "last_heartbeat_at"), row, strict=True))


def handled(database) -> dict:
    rows = database.execute(
        "SELECT problem_id, agent_severity, agent_decision_id FROM situation_problems"
        " WHERE agent_severity IS NOT NULL ORDER BY problem_id"
    ).fetchall()
    return {row[0]: (row[1], row[2]) for row in rows}


def everything(database) -> str:
    """Tot ce a scris agentul în bază, ca text."""
    tables = (
        "agent_state", "agent_decisions", "agent_decision_actions", "situation_problems",
        "simulation_commands",
    )  # fmt: skip
    return repr([database.execute(f"SELECT * FROM {table}").fetchall() for table in tables])


def clock_at(engine, now: str):
    return event_clock.set_clock(
        engine, schemas.ClockUpdate(now=moment(now), speed=1, running=False)
    )


def store(engine, body: dict):
    return operations.store(engine, schemas.OperationsUpdate.model_validate(body))


def wait_for(condition, seconds=15.0):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "condiția nu s-a îndeplinit la timp"
        time.sleep(0.02)


# --- 1. O decizie obișnuită ---


def test_a_normal_decision_executes_in_autonomous_mode(evening, database):
    model = Model(reply(move(), finish()))
    decision = step(evening, model)
    assert (decision.kind, decision.status, decision.mode) == ("action", "executing", "autonomous")
    assert (decision.summary, decision.reasoning) == (SUMMARY, REASONING)
    assert decision.model == "claude-opus-5-5" and decision.run_id == "seara-agent-7f3a"
    [action] = decision.actions
    assert (action.status, action.autonomy) == ("executing", "automatic")
    [command] = queued(database)
    assert (command["status"], command["issuer"], command["purpose"]) == ("pending", "agent", "apply")
    assert command["action"] == {"kind": "move_staff", "role": "gate", "count": 2, "to": VEST}
    assert str(command["id"]) == str(action.command_id)
    # Declanșatorul și dovada citată, din faptele contextului.
    trigger = decision.trigger.model_dump(exclude_none=True)
    assert trigger == {
        "kind": "problem", "problem_id": PROBLEM, "problem_kind": "gate_understaffed",
        "place": {"kind": "gate", "id": "poarta-vest", "name": "Acces rapid Vest"},
    }  # fmt: skip
    [evidence] = decision.evidence
    assert (evidence.metric, evidence.value, evidence.source) == ("gate.gap", 2, "gate_staffing")
    assert evidence.place.id == "poarta-vest"
    # O singură decizie în bază, cu aceleași texte.
    [row] = stored(database)
    assert str(row["id"]) == str(decision.id) and row["model"] == "claude-opus-5-5"


def test_the_model_reads_the_prompt_the_tools_the_trigger_and_the_rendered_context(evening):
    model = Model(reply(nothing()))
    step(evening, model)
    [request] = model.requests
    assert request.system == agent_tools.SYSTEM_PROMPT
    assert request.tools == agent_tools.TOOLS
    [first] = request.messages
    assert first["role"] == "user"
    sentence, line, heading, document = first["content"].split("\n", 3)
    # Ora de acum, în ora locală a evenimentului (iulie, UTC+03:00) lângă același moment în UTC.
    assert line == (
        "Ceasul evenimentului: acum este 21:30, ora locală (Europe/Bucharest, UTC+03:00); "
        f"același moment în UTC este {START}."
    )
    assert heading == "Starea de acum:"
    # Documentul este cel scris de `render`: JSON cu cheile sortate, fără nimic după el.
    parsed = json.loads(document)
    assert document == json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert parsed["clock"]["now"] == START
    assert [row["id"] for row in parsed["problems"]] == [PROBLEM]
    # Propoziția numește problema cu textul din document (sau cu id-ul ei), nu cu altceva.
    assert parsed["problems"][0]["summary"] == GATE_SUMMARY
    assert names_problem(sentence, "nouă", GATE_SUMMARY, PROBLEM)


def test_the_cached_prefix_stays_the_same_and_only_the_clock_line_moves(evening):
    first = Model(reply(nothing()))
    step(evening, first)
    set_clock(evening, after(600))
    second = Model(reply(nothing("Nimic nou.")))
    step(evening, second)
    [one], [two] = first.requests, second.requests
    # Promptul de sistem și uneltele (prefixul păstrat în cache) sunt aceiași octeți.
    assert (one.system, one.tools) == (two.system, two.tools)
    assert (one.system, one.tools) == (agent_tools.SYSTEM_PROMPT, agent_tools.TOOLS)
    lines = [request.messages[0]["content"].split("\n")[1] for request in (one, two)]
    assert lines == [
        (
            "Ceasul evenimentului: acum este 21:30, ora locală (Europe/Bucharest, UTC+03:00); "
            "același moment în UTC este 2025-07-12T18:30:00Z."
        ),
        (
            "Ceasul evenimentului: acum este 21:40, ora locală (Europe/Bucharest, UTC+03:00); "
            "același moment în UTC este 2025-07-12T18:40:00Z."
        ),
    ]


def test_the_same_decision_is_only_proposed_in_supervised_mode(evening, database):
    set_mode(evening, "supervised")
    model = Model(reply(move(), finish()))
    decision = step(evening, model)
    assert (decision.status, decision.mode) == ("proposed", "supervised")
    assert decision.actions[0].status == "proposed"
    assert queued(database) == []
    # Modelului i s-a spus că acțiunea așteaptă omul.
    assert model.calls == 1


@pytest.mark.parametrize(("mode", "will"), [("autonomous", "execute"), ("supervised", "wait_for_human")])
def test_an_accepted_action_says_what_will_happen(evening, mode, will):
    set_mode(evening, mode)
    model = Model(reply(move()), reply(finish()))
    step(evening, model)
    [result] = results(model.requests[1])
    assert "is_error" not in result
    assert payload(result) == {"status": "accepted", "autonomy": "automatic", "will": will}


def test_a_move_to_a_medical_incident_always_waits_for_the_human(evening, database):
    send_picture(evening, picture(incident=True))
    to_incident = move(1, "medical", ("incident", "incident-3"))
    model = Model(reply(to_incident), reply(finish("Trimit un medic.", "Lipsește un medic.", ())))
    decision = step(evening, model)
    assert payload(results(model.requests[1])[0]) == {
        "status": "accepted", "autonomy": "needs_acceptance", "will": "wait_for_human",
    }  # fmt: skip
    assert decision.trigger.kind == "incident" and decision.trigger.incident_id == "incident-3"
    assert decision.status == "proposed" and queued(database) == []


# --- 2. Refuzuri și runde ---


def test_a_refused_action_then_a_valid_one(evening, database):
    first = reply(move(5, id="toolu_1"), finish(id="toolu_2"))
    second = reply(move(2, id="toolu_3"), finish(id="toolu_4"))
    model = Model(first, second)
    decision = step(evening, model)
    # Runda a doua: conținutul asistentului neschimbat, apoi un singur mesaj cu două rezultate.
    messages = model.requests[1].messages
    assert [item["role"] for item in messages] == ["user", "assistant", "user"]
    assert messages[1]["content"] == first.content
    refused, closing = results(model.requests[1])
    assert (refused["type"], refused["tool_use_id"]) == ("tool_result", "toolu_1")
    assert refused["is_error"] is True
    assert payload(refused)["refused"] == "max_staff_per_move"
    assert "cel mult 4 angajați" in payload(refused)["message"]
    assert (closing["tool_use_id"], closing["is_error"]) == ("toolu_2", True)
    assert closing["content"] == agent_tools.REFUSED_BEFORE_TERMINAL
    # Decizia are doar a doua acțiune, iar coada doar comanda ei.
    [action] = decision.actions
    assert action.action.count == 2 and action.status == "executing"
    [command] = queued(database)
    assert command["action"]["count"] == 2
    assert [row["action"]["count"] for row in actions_of(database, decision.id)] == [2]


def test_one_result_per_tool_use_in_the_same_order(evening):
    """Criteriul 5: un răspuns cu patru apeluri primește un mesaj cu patru rezultate."""
    calls = [
        move(1, id="a"),
        call("deschide_tot", {"zone": "arena"}, id="b"),
        call("set_gate_lanes", {"gate_id": "poarta-est", "lanes": "trei"}, id="c"),
        finish(id="d"),
    ]
    first = reply(*calls, text="Încerc mai multe lucruri.")
    model = Model(first, reply(nothing()))
    decision = step(evening, model)
    assert model.requests[1].messages[1] == {"role": "assistant", "content": first.content}
    blocks = results(model.requests[1])
    assert [block["tool_use_id"] for block in blocks] == ["a", "b", "c", "d"]
    assert all(block["type"] == "tool_result" for block in blocks)
    assert [block.get("is_error", False) for block in blocks] == [False, True, True, True]
    assert blocks[1]["content"] == agent.UNKNOWN_TOOL
    assert "`lanes` trebuie să fie un număr întreg" in blocks[2]["content"]
    assert blocks[3]["content"] == agent_tools.REFUSED_BEFORE_TERMINAL
    # `no_action` după o acțiune acceptată renunță la ea.
    assert decision.kind == "no_action" and decision.actions == []


def test_the_reply_content_goes_back_untouched_and_only_tool_calls_are_read(evening, database):
    """Conținutul unui răspuns adevărat sunt obiecte ale SDK-ului, nu dicționare."""
    first = agent_model.Reply(
        stop_reason="tool_use", content=[Block(), Block()], tool_calls=[move(5, id="m1")],
        model=agent_model.MODEL,
    )  # fmt: skip
    second = agent_model.Reply(
        stop_reason="tool_use", content=[Block(), Block(), Block()],
        tool_calls=[move(2, id="m2"), finish(id="f2")], model=agent_model.MODEL,
    )  # fmt: skip
    silent = agent_model.Reply(
        stop_reason="end_turn", content=[Block()], tool_calls=[], model=agent_model.MODEL
    )
    model = Model(silent, first, second)
    decision = step(evening, model)
    assert decision.status == "executing" and decision.actions[0].action.count == 2
    sent_back = [item for item in model.requests[2].messages if item["role"] == "assistant"]
    assert len(sent_back) == 2
    for message, reply_ in zip(sent_back, (silent, first), strict=True):
        assert len(message["content"]) == len(reply_.content)
        assert all(a is b for a, b in zip(message["content"], reply_.content, strict=True))
    assert [block["tool_use_id"] for block in results(model.requests[2])] == ["m1"]


def test_no_action_is_noted_with_the_problems_own_evidence(evening, database):
    decision = step(evening, Model(reply(nothing())))
    assert (decision.kind, decision.status, decision.actions) == ("no_action", "noted", [])
    assert decision.summary == agent.NO_ACTION_SUMMARY
    assert decision.reasoning == "Porțile sunt acoperite, nu este nimic de făcut."
    # Modelul nu a citat nimic: dovezile sunt ale problemei, cu locul ei, din faptele contextului.
    assert [item.metric for item in decision.evidence] == [
        "gate.gap", "gate.staff_needed", "gate.staff_present", "gate.arriving_15m",
        "gate.wait_seconds",
    ]  # fmt: skip
    assert {item.place.id for item in decision.evidence} == {"poarta-vest"}
    assert queued(database) == []


def test_ask_human_is_a_question(evening, database):
    decision = step(evening, Model(reply(ask(evidence=(GAP, FREE)))))
    assert (decision.kind, decision.status) == ("question", "noted")
    assert decision.question == "Deschidem Poarta Arenei mai devreme?"
    assert decision.summary == agent.QUESTION_SUMMARY
    assert [item.metric for item in decision.evidence] == ["gate.gap", "staff.gate.free"]
    assert queued(database) == []


def test_a_question_after_an_accepted_action_drops_the_action(evening, database):
    decision = step(evening, Model(reply(move()), reply(ask())))
    assert decision.kind == "question" and decision.actions == []
    assert queued(database) == []


def test_text_only_gets_one_reminder_per_round_then_no_action(evening, database):
    model = Model(*(reply(text="Mă gândesc.") for _ in range(4)))
    decision = step(evening, model)
    assert model.calls == agent_tools.AGENT_MAX_ROUNDS == 4
    last = model.requests[-1].messages
    assert [item["role"] for item in last] == ["user"] + ["assistant", "user"] * 3
    assert [item["content"] for item in last if item["role"] == "user"][1:] == [
        agent_tools.REMINDER
    ] * 3
    assert (decision.kind, decision.reasoning) == ("no_action", agent_tools.NO_DECISION)
    assert decision.summary == agent.NO_ACTION_SUMMARY
    assert queued(database) == []


def empty_reply() -> agent_model.Reply:
    """Un răspuns fără niciun bloc: fără gândire, fără text, fără unelte."""
    answer = reply(thinking=False)
    assert isinstance(answer, agent_model.Reply) and answer.content == []
    return answer


def no_empty_assistant_turn(model: Model) -> bool:
    return all(
        item["content"]
        for request in model.requests
        for item in request.messages
        if item["role"] == "assistant"
    )


def test_an_empty_reply_is_never_sent_back_and_ends_with_no_action(evening, database):
    model = Model(empty_reply())
    decision = step(evening, model)
    # API-ul refuză un mesaj gol al asistentului: modelul nu mai este chemat.
    assert model.calls == 1 and no_empty_assistant_turn(model)
    assert (decision.kind, decision.reasoning) == ("no_action", "Modelul nu a dat niciun răspuns.")
    assert decision.reasoning == agent.EMPTY_REPLY and decision.summary == agent.NO_ACTION_SUMMARY
    assert decision.actions == [] and queued(database) == []
    # Fără dovezi citate: cele ale problemei care a declanșat apelul.
    assert [(item.metric, item.value) for item in decision.evidence][0] == ("gate.gap", 2)


def test_an_empty_reply_after_an_accepted_action_drops_the_action(evening, database):
    model = Model(reply(move()), empty_reply())
    decision = step(evening, model)
    assert model.calls == 2 and no_empty_assistant_turn(model)
    assert (decision.kind, decision.reasoning) == ("no_action", agent.EMPTY_REPLY)
    assert decision.actions == [] and queued(database) == []


def test_rounds_run_out_with_an_accepted_action(evening, database):
    model = Model(reply(move()), *(reply(text="Încă mă gândesc.") for _ in range(3)))
    decision = step(evening, model)
    assert model.calls == 4
    assert decision.kind == "action" and decision.reasoning == agent_tools.NO_EXPLANATION
    # Rândul scris de cod al primei acțiuni.
    assert decision.summary == "Trimite 2 angajați de poartă din rezervă la Acces rapid Vest"
    assert decision.summary == decision.actions[0].summary
    assert decision.actions[0].status == "executing" and len(queued(database)) == 1


def test_more_rounds_than_allowed_are_never_asked_for(evening, database):
    refused = [reply(move(9, id=f"m{index}"), finish(id=f"f{index}")) for index in range(6)]
    model = Model(*refused)
    decision = step(evening, model)
    assert model.calls == 4 and len(model.script) == 2
    assert (decision.kind, decision.reasoning) == ("no_action", agent_tools.NO_DECISION)
    assert queued(database) == []


def test_finish_without_an_accepted_action_is_a_tool_error(evening, database):
    model = Model(reply(finish()), reply(nothing()))
    decision = step(evening, model)
    [result] = results(model.requests[1])
    assert result["is_error"] is True and result["content"] == agent.NOTHING_ACCEPTED
    assert decision.kind == "no_action" and queued(database) == []


def test_two_terminal_tools_in_one_response_are_both_refused(evening):
    model = Model(reply(nothing(id="x"), ask()), reply(nothing()))
    step(evening, model)
    assert [block["content"] for block in results(model.requests[1])] == [agent.ONE_TERMINAL] * 2


@pytest.mark.parametrize(
    "bad",
    [
        call("move_staff", "nu este un obiect"),
        call("move_staff", {"role": "gate"}),
        call("move_staff", {**move().input, "in_plus": 1}),
        call("move_staff", {**move().input, "count": 0}),
        call("move_staff", {**move().input, "to_id": "Poarta Vest!"}),
        call("release_staff", {"command_id": "0b9d7a3e-4c1f-4e2a-9f3b-2d5e6a7b8c9d"}),
        call("enqueue", {}),
        call(None, {}),
        call("set_zone_closed", None),
        call("notify_visitors", {
            "target_kind": "zone", "target_id": "arena", "suggest_kind": None,
            "suggest_id": None, "message": "x" * 181,
        }),
    ],
    ids=lambda bad: f"{bad.name}-{str(bad.input)[:18]}",
)  # fmt: skip
def test_a_malformed_or_unknown_tool_call_executes_nothing(evening, database, bad):
    bad = call(bad.name, bad.input, id="toolu_bad")
    model = Model(raw(bad, finish()), reply(nothing()))
    decision = step(evening, model)
    wrong, closing = results(model.requests[1])
    assert wrong["is_error"] is True and closing["is_error"] is True
    assert decision.kind == "no_action"
    assert queued(database) == [] and actions_of(database, decision.id) == []


def test_at_most_three_actions_in_a_decision(evening, database):
    four = [
        move(1, id="m1"),
        call("set_gate_lanes", {"gate_id": "poarta-est", "lanes": 3}, id="m2"),
        call("set_stand_servers", {"poi_id": "cafenea-tanz", "servers": 3}, id="m3"),
        call("set_gate_lanes", {"gate_id": "poarta-arena", "lanes": 4}, id="m4"),
    ]
    model = Model(reply(*four), reply(finish(evidence=())))
    decision = step(evening, model)
    blocks = results(model.requests[1])
    assert [block.get("is_error", False) for block in blocks] == [False, False, False, True]
    assert blocks[3]["content"] == agent.TOO_MANY_ACTIONS
    assert [item.action.kind for item in decision.actions] == [
        "move_staff", "set_gate_lanes", "set_stand_servers",
    ]  # fmt: skip
    assert len(queued(database)) == 3


def test_the_second_action_of_a_decision_is_checked_against_the_first(evening, database):
    """Două mutări a câte 2 din rezerva de 3: a doua este refuzată, cu prima în `pending`."""
    model = Model(
        reply(move(2, id="m1"), move(2, to=("gate", "poarta-est"), id="m2")),
        reply(finish()),
    )
    decision = step(evening, model)
    first, second = results(model.requests[1])
    assert "is_error" not in first
    assert second["is_error"] is True and payload(second)["refused"] == "no_staff_available"
    assert len(decision.actions) == 1 and len(queued(database)) == 1


def test_decide_returns_a_draft_and_writes_nothing(evening, database):
    engine = engine_of(evening)

    async def run(model):
        context = await agent_context.build(engine, EVENT)
        [problem] = context.problems
        trigger = agent_triggers.Trigger(kind="problem", problem=problem)
        return await agent.decide(engine, EVENT, model, context, trigger)

    draft = evening.portal.call(run, Model(reply(move()), reply(finish())))
    assert isinstance(draft, decisions.Draft)
    assert (draft.kind, draft.summary, draft.model) == ("action", SUMMARY, "claude-opus-5-5")
    assert [action.count for action in draft.actions] == [2]
    assert nothing_left(database) and state(database)["last_heartbeat_at"] is None
    # Modul `off` între runde: nicio decizie.
    set_mode(evening, "off")
    assert evening.portal.call(run, Model(reply(move()))) is None


# --- 3. Textele deciziei (criteriul 8) ---


def test_an_overlong_text_comes_back_as_a_tool_error_and_is_never_cut(evening, database):
    long = reply(move(id="m"), finish(summary="s" * 201, id="f1"))
    longer = reply(finish(reasoning="r" * 1001, id="f2"))
    model = Model(long, longer, reply(finish(summary="s" * 200, reasoning="r" * 1000, id="f3")))
    decision = step(evening, model)
    first = results(model.requests[1])[1]
    assert first["is_error"] is True
    assert "`summary` are 201" in first["content"] and "limita este 200" in first["content"]
    second = results(model.requests[2])[0]
    assert second["is_error"] is True
    assert "`reasoning` are 1001" in second["content"] and "limita este 1000" in second["content"]
    assert (len(decision.summary), len(decision.reasoning)) == (200, 1000)
    [row] = stored(database)
    assert (len(row["summary"]), len(row["reasoning"])) == (200, 1000)


def test_an_overlong_question_and_message_are_refused(evening, database):
    notify = {
        "target_kind": "gate", "target_id": "poarta-vest", "suggest_kind": "gate",
        "suggest_id": "poarta-est", "message": "m" * 180,
    }  # fmt: skip
    model = Model(
        reply(ask(question="î" * 301)),
        reply(call("notify_visitors", {**notify, "message": "m" * 181}, id="n1")),
        reply(call("notify_visitors", notify, id="n2"), finish(evidence=())),
    )
    decision = step(evening, model)
    assert "`question` are 301" in results(model.requests[1])[0]["content"]
    too_long = results(model.requests[2])[0]
    assert too_long["is_error"] is True and "message" in too_long["content"]
    [action] = decision.actions
    assert len(action.action.message) == 180 and action.status == "proposed"
    assert queued(database) == []


# --- 4. Eșecul modelului ---


def unavailable(code):
    error = ModelUnavailable(code)
    # Nimic din ce ține excepția nu are voie să ajungă undeva.
    error.__cause__ = RuntimeError(MARKER)
    error.detail = MARKER
    return error


@pytest.mark.parametrize("code", sorted(agent_model.CODES))
def test_a_model_failure_pauses_without_a_decision_and_the_next_call_resumes(
    evening, database, caplog, real_seconds, code
):
    caplog.set_level(logging.DEBUG)
    assert step(evening, Model(unavailable(code))) is None
    paused = state(database)
    assert paused["paused_code"] == "model_unavailable"
    assert paused["paused_message"] == (
        "Modelul nu răspunde; agentul reîncearcă la următorul declanșator."
    )
    assert paused["last_heartbeat_at"] == moment(START)
    assert stored(database) == [] and queued(database) == [] and handled(database) == {}
    shown = evening.get(f"/v1/events/{EVENT}/agent/mode").json()
    assert shown["status"] == "paused" and shown["paused_reason"]["code"] == "model_unavailable"
    # Textul excepției nu ajunge nicăieri; jurnalul are doar codul.
    assert MARKER not in everything(database)
    assert MARKER not in caplog.text and all(record.exc_info is None for record in caplog.records)
    assert code in caplog.text
    # Imediat după, modelul nu este chemat din nou: pauza minimă dintre apeluri ține.
    healthy = Model(reply(move(), finish()))
    assert step(evening, healthy) is None and healthy.calls == 0
    # Pauza minimă a trecut pe ceasul evenimentului, dar nu și cele 15 secunde reale.
    set_clock(evening, after(60))
    assert step(evening, healthy) is None and healthy.calls == 0
    real_seconds.advance(config.AGENT_RETRY_SECONDS)
    decision = step(evening, healthy)
    assert decision.status == "executing" and healthy.calls == 1
    resumed = state(database)
    assert resumed["paused_code"] is None and resumed["paused_message"] is None
    assert evening.get(f"/v1/events/{EVENT}/agent/mode").json()["status"] == "running"


def test_an_unknown_failure_code_is_not_logged_as_text(evening, database, caplog):
    caplog.set_level(logging.DEBUG)
    assert step(evening, Model(ModelUnavailable(MARKER))) is None
    assert state(database)["paused_code"] == "model_unavailable"
    assert MARKER not in caplog.text and MARKER not in everything(database)
    assert "model_error" in caplog.text


@pytest.mark.parametrize(
    "outcome",
    [
        message(stop_reason="refusal"),
        message(stop_reason="max_tokens"),
        message(stop_reason="pause_turn"),
        status_error(__import__("anthropic").AuthenticationError, 401),
        status_error(__import__("anthropic").RateLimitError, 429),
        status_error(__import__("anthropic").InternalServerError, 529),
        __import__("anthropic").APITimeoutError(__import__("httpx2").Request("POST", "https://x")),
        __import__("anthropic").APIConnectionError(
            message=f"Conexiune: {SECRET}", request=__import__("httpx2").Request("POST", "https://x")
        ),
    ],
    ids=["refusal", "max_tokens", "pause_turn", "auth", "rate_limit", "server", "timeout", "connection"],
)  # fmt: skip
def test_the_real_model_class_failing_pauses_the_loop(evening, database, caplog, outcome):
    """Prin `AnthropicModel`, cu un client fără rețea: fiecare clasă de eroare și fiecare
    `stop_reason` nefolosibil."""
    caplog.set_level(logging.DEBUG)
    client = StubClient(outcome)
    assert step(evening, AnthropicModel(client)) is None
    assert len(client.beta.messages.requests) == 1
    assert state(database)["paused_code"] == "model_unavailable"
    assert stored(database) == [] and queued(database) == []
    assert SECRET not in caplog.text and SECRET not in everything(database)


def always_failing(code="model_timeout") -> Model:
    def answer(messages):
        raise unavailable(code)

    return Model(answer=answer)


def test_after_a_failure_no_call_leaves_for_fifteen_real_seconds_whatever_the_trigger(
    evening, database, real_seconds
):
    """Un incident medical nou nu ține cont de pauza minimă dintre apeluri; după un apel eșuat
    așteaptă totuși `AGENT_RETRY_SECONDS` secunde reale, ca orice alt declanșator."""
    assert config.AGENT_RETRY_SECONDS == 15
    send_picture(evening, picture(incident=True))
    failing = always_failing()
    assert step(evening, failing) is None and failing.calls == 1
    # Oricâte treceri și oricât ar merge ceasul evenimentului: niciun apel sub 15 secunde reale.
    for seconds in (0, 5, 9.9):
        real_seconds.advance(seconds)
        set_clock(evening, after(600 + int(seconds) * 100))
        send_picture(evening, picture(incident=True, queue=400))
        assert step(evening, failing) is None
        assert step(evening, failing) is None
    assert failing.calls == 1
    real_seconds.advance(0.1)
    assert step(evening, failing) is None and failing.calls == 2
    # Al doilea eșec pornește pauza de la capăt.
    real_seconds.advance(14.9)
    assert step(evening, failing) is None and failing.calls == 2
    assert stored(database) == [] and state(database)["paused_code"] == "model_unavailable"
    real_seconds.advance(0.1)
    healthy = Model(reply(nothing("Medicii sunt pe drum.")), reply(nothing("Nimic nou.")))
    decision = step(evening, healthy)
    assert healthy.calls == 1 and decision.trigger.incident_id == "incident-3"
    assert state(database)["paused_code"] is None
    # Un apel reușit șterge pauza: următorul declanșator nu mai așteaptă nicio secundă reală.
    assert agent._failed_at == {}
    set_clock(evening, after(3000))
    assert step(evening, healthy).trigger.kind == "heartbeat" and healthy.calls == 2


def test_the_pause_after_a_failure_is_kept_per_event(evening, database, other_event):
    send_picture(evening, empty_picture(OTHER))
    response = evening.put(f"/v1/events/{OTHER}/agent/mode", json={"mode": "supervised"})
    assert response.status_code == 200, response.text
    failing = always_failing("model_overloaded")
    assert step(evening, failing) is None and failing.calls == 1
    assert set(agent._failed_at) == {EVENT}
    healthy = Model(reply(nothing()))
    assert step(evening, healthy, OTHER).trigger.kind == "heartbeat"
    assert step(evening, failing) is None and failing.calls == 1


def test_a_failure_in_a_later_round_drops_the_accepted_action(evening, database):
    assert step(evening, Model(reply(move()), unavailable("model_timeout"))) is None
    assert stored(database) == [] and queued(database) == []
    assert state(database)["paused_code"] == "model_unavailable"


def test_another_exception_of_the_model_leaves_step_and_records_nothing(
    evening, database, real_seconds
):
    with pytest.raises(RuntimeError):
        step(evening, Model(RuntimeError("greșeală de program")))
    assert stored(database) == [] and queued(database) == []
    paused = state(database)
    assert paused["paused_code"] is None and paused["last_heartbeat_at"] is None
    # Blocajul apelului a fost eliberat.
    assert database.execute(AGENT_LOCK).fetchone()[0] == 0
    # O greșeală de program nu cheamă modelul la fiecare trecere: aceleași 15 secunde reale.
    healthy = Model(reply(nothing()))
    real_seconds.advance(14.9)
    assert step(evening, healthy) is None and healthy.calls == 0
    real_seconds.advance(0.1)
    assert step(evening, healthy).kind == "no_action"


def test_an_exception_after_the_models_reply_also_waits(evening, database, monkeypatch, real_seconds):
    """Verificarea unei unelte cade (baza, o greșeală): tot o singură chemare în 15 secunde."""

    async def broken(*arguments, **keywords):
        raise RuntimeError("verificarea a căzut")

    model = Model(answer=lambda messages: reply(move(), finish()))
    with monkeypatch.context() as patched:
        patched.setattr(decisions, "precheck", broken)
        with pytest.raises(RuntimeError):
            step(evening, model)
        assert step(evening, model) is None and model.calls == 1
    real_seconds.advance(15)
    assert step(evening, model).status == "executing" and model.calls == 2


def test_problems_that_cannot_be_marked_after_the_decision_wait_like_a_model_failure(
    evening, database, monkeypatch, real_seconds
):
    """`_note` cade după ce decizia s-a păstrat: încă o încercare imediat, apoi aceeași
    așteptare de secunde reale ca după un eșec al modelului, fără pauză."""
    tries = []

    async def broken(*arguments, **keywords):
        tries.append(arguments)
        raise RuntimeError("problemele văzute nu s-au scris")

    monkeypatch.setattr(situation, "mark_handled", broken)
    model = Model(answer=lambda messages: reply(nothing()))
    with pytest.raises(RuntimeError):
        step(evening, model)
    assert len(tries) == 2
    # Încă două treceri, fără nicio secundă reală: modelul nu mai este chemat.
    assert step(evening, model) is None
    assert step(evening, model) is None
    assert model.calls == 1 and len(stored(database)) == 1
    left = state(database)
    assert left["paused_code"] is None and left["last_heartbeat_at"] is None
    # După așteptare, încă un apel; o decizie dublată este acceptată.
    real_seconds.advance(config.AGENT_RETRY_SECONDS)
    with pytest.raises(RuntimeError):
        step(evening, model)
    assert model.calls == 2 and len(stored(database)) == 2


@pytest.mark.parametrize("broken_name", ["record", "resume", "evaluate"])
def test_any_exception_after_the_models_reply_waits(
    evening, database, monkeypatch, real_seconds, broken_name
):
    """O excepție în `decisions.record` sau în pașii de după răspuns (ridicarea pauzei, a doua
    evaluare a situației): o singură chemare în `AGENT_RETRY_SECONDS` secunde reale, fără pauză."""
    during = None
    if broken_name == "resume":
        # Pauza unui eșec de dinainte se ridică după răspuns; ridicarea cade.
        evening.portal.call(
            agent_state.pause, engine_of(evening), EVENT, "model_unavailable", "Modelul nu răspunde."
        )
        target = agent_state
    elif broken_name == "evaluate":
        # A doua evaluare a situației, după un ceas mutat cât s-a gândit modelul.
        engine = engine_of(evening)

        async def during():
            await clock_at(engine, after(600))
            await store(engine, picture(as_of=after(600)))

        target = situation
    else:
        target = decisions
    name = broken_name
    model = Model(answer=lambda messages: reply(nothing()), during=during)
    real = getattr(target, name)
    raised = []

    async def broken(*arguments, **keywords):
        # O singură dată, după răspunsul modelului.
        if model.calls >= 1 and not raised:
            raised.append(name)
            raise RuntimeError("după răspunsul modelului")
        return await real(*arguments, **keywords)

    monkeypatch.setattr(target, name, broken)
    with pytest.raises(RuntimeError):
        step(evening, model)
    assert raised == [name] and model.calls == 1
    for _ in range(3):
        assert step(evening, model) is None
    assert model.calls == 1 and stored(database) == [] and queued(database) == []
    real_seconds.advance(config.AGENT_RETRY_SECONDS)
    assert step(evening, model).kind == "no_action" and model.calls == 2


# --- 5. Fără tablou, modul `off`, agentul oprit ---


def test_without_a_picture_the_agent_pauses_and_the_model_is_never_called(available, database):
    set_clock(available)
    set_mode(available, "autonomous")
    model = Model()
    assert step(available, model) is None
    paused = state(database)
    assert paused["paused_code"] == "no_operations_data"
    assert paused["paused_message"] == "Tabloul operațional lipsește sau este vechi."
    assert model.calls == 0 and stored(database) == []
    # Tabloul sosește: pauza se ridică, iar modelul este chemat.
    send_picture(available, picture())
    decision = step(available, Model(reply(nothing())))
    assert decision.kind == "no_action" and state(database)["paused_code"] is None


def test_a_stale_picture_pauses_and_a_fresh_one_resumes(evening, database):
    stale_picture(database)
    model = Model()
    assert step(evening, model) is None and model.calls == 0
    assert state(database)["paused_code"] == "no_operations_data"
    send_picture(evening, picture())
    assert step(evening, Model(reply(nothing()))).kind == "no_action"
    assert state(database)["paused_code"] is None


def test_a_fresh_picture_does_not_lift_a_model_pause(evening, database):
    step(evening, Model(unavailable("model_auth")))
    # Altă trecere, cu tabloul la zi: pauza modelului rămâne până la un apel reușit.
    send_picture(evening, picture())
    assert step(evening, Model()) is None
    assert state(database)["paused_code"] == "model_unavailable"


def test_mode_off_never_calls_the_model(evening, database):
    set_mode(evening, "off")
    model = Model()
    assert step(evening, model) is None and model.calls == 0
    assert stored(database) == [] and state(database)["paused_code"] is None


def test_an_event_without_a_state_row_is_off(available, database):
    set_clock(available)
    send_picture(available, picture())
    model = Model()
    assert step(available, model) is None and model.calls == 0


@pytest.mark.parametrize(("enabled", "key"), [(False, "cheie"), (True, ""), (False, "")])
def test_an_unavailable_agent_never_calls_the_model(evening, database, monkeypatch, enabled, key):
    monkeypatch.setattr(config, "AGENT_ENABLED", enabled)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", bool(key))
    model = Model()
    assert step(evening, model) is None and model.calls == 0
    assert stored(database) == [] and state(database)["last_heartbeat_at"] is None


# --- 6. Declanșatorii prin buclă ---


def test_the_same_problem_at_the_same_severity_does_not_trigger_twice(evening, database):
    decision = step(evening, Model(reply(nothing())))
    assert handled(database) == {PROBLEM: (0.7, decision.id)}
    assert state(database)["last_heartbeat_at"] == moment(START)
    idle = Model()
    for seconds in (0, 60, 300, 599):
        set_clock(evening, after(seconds))
        send_picture(evening, picture(as_of=after(seconds)))
        assert step(evening, idle) is None
    assert idle.calls == 0 and len(stored(database)) == 1


def test_a_problem_worsened_by_015_triggers_again_after_the_minimum_gap(evening, database):
    step(evening, Model(reply(nothing())))
    # Coada crește: lipsesc mai mulți, gravitate 1,0 (≥ 0,7 + 0,15).
    send_picture(evening, picture(queue=400))
    model = Model(reply(nothing("Aștept efectul primei mutări.")))
    set_clock(evening, after(59))
    assert step(evening, model) is None and model.calls == 0
    set_clock(evening, after(60))
    decision = step(evening, model)
    worse = document_of(model.requests[0])["problems"][0]["summary"]
    assert worse.startswith("La Acces rapid Vest lipsesc ") and worse != GATE_SUMMARY
    assert names_problem(opening(model.requests[0]), "agravată", worse, PROBLEM)
    assert decision.trigger.problem_id == PROBLEM
    assert handled(database) == {PROBLEM: (1.0, decision.id)}


def test_a_problem_below_the_threshold_does_not_trigger(evening, database):
    # Cu un angajat la poartă lipsește unul singur: gravitate 0,55, sub prag.
    send_picture(evening, picture(vest_staff=1))
    first = step(evening, Model(reply(nothing())))
    # Prima trecere a rulării este verificarea periodică, nu problema.
    assert first.trigger.kind == "heartbeat"
    assert handled(database) == {}
    set_clock(evening, after(120))
    assert step(evening, Model()) is None


def test_every_problem_over_the_threshold_is_handled_whatever_triggered(evening, database):
    """Un incident declanșează apelul; problema porții din același context nu mai declanșează."""
    send_picture(evening, picture(incident=True))
    model = Model(reply(nothing()))
    decision = step(evening, model)
    sentence = opening(model.requests[0])
    assert sentence.startswith("Declanșator: incident") and " nou" in sentence
    assert quoted(sentence) in ("Urgență medicală la Nibiru Arena", "incident-3")
    assert decision.trigger.kind == "incident"
    assert handled(database) == {PROBLEM: (0.7, decision.id)}
    # Incidentul se încheie; problema porții, deja văzută, nu cheamă modelul.
    set_clock(evening, after(120))
    send_picture(evening, picture(as_of=after(120)))
    assert step(evening, Model()) is None


def test_a_new_medical_incident_triggers_once_and_ignores_the_minimum_gap(evening, database):
    step(evening, Model(reply(nothing())))
    send_picture(evening, picture(incident=True))
    model = Model(reply(nothing("Medicii sunt pe drum.")))
    decision = step(evening, model)
    assert model.calls == 1 and decision.trigger.incident_id == "incident-3"
    assert decision.trigger.place.model_dump(exclude_none=True) == {
        "kind": "zone", "id": "arena", "name": "Nibiru Arena",
    }  # fmt: skip
    for _ in range(3):
        assert step(evening, Model()) is None
    assert len(stored(database)) == 2


def test_the_heartbeat_fires_after_600_event_seconds(evening, database):
    step(evening, Model(reply(nothing())))
    set_clock(evening, after(599))
    assert step(evening, Model()) is None
    set_clock(evening, after(600))
    model = Model(reply(nothing("Nimic nou.")))
    decision = step(evening, model)
    assert model.requests[0].messages[0]["content"].startswith(
        "Declanșator: verificarea periodică.\nCeasul evenimentului: acum este "
    ) and "\nStarea de acum:\n" in model.requests[0].messages[0]["content"]
    assert decision.trigger.model_dump(exclude_none=True) == {"kind": "heartbeat"}
    # Fără problemă declanșatoare și fără dovezi citate: nicio dovadă.
    assert decision.evidence == []
    assert state(database)["last_heartbeat_at"] == moment(after(600))


def test_a_new_run_has_had_no_call_yet(evening, database):
    """Ultimul apel al rulării vechi nu ține pe loc verificarea periodică a celei noi."""
    step(evening, Model(reply(nothing())))
    send_picture(evening, picture(vest_staff=1, run_id="alta-rulare"))
    decision = step(evening, Model(reply(nothing())))
    assert decision.trigger.kind == "heartbeat" and decision.run_id == "alta-rulare"


# --- 7. Ce se schimbă cât se gândește modelul ---


def test_the_clock_jumps_ten_minutes_and_the_problem_is_gone(evening, database):
    engine = engine_of(evening)

    async def during():
        await clock_at(engine, after(600))
        await store(engine, picture(vest_staff=3, as_of=after(600)))

    decision = step(evening, Model(reply(move(), finish()), during=during))
    assert (decision.kind, decision.status) == ("no_action", "noted")
    assert decision.reasoning == (
        "Situația s-a schimbat cât a durat analiza; nu mai este nevoie de acțiune."
    )
    assert decision.summary == agent.CHANGED_SUMMARY
    # Dovezile citate de model, așa cum erau când s-a uitat.
    assert [(item.metric, item.value) for item in decision.evidence] == [("gate.gap", 2)]
    assert decision.actions == [] and queued(database) == []
    assert decision.trigger.problem_id == PROBLEM
    assert state(database)["last_heartbeat_at"] == moment(after(600))


def test_the_clock_jumps_but_the_problem_is_still_there(evening, database):
    engine = engine_of(evening)

    async def during():
        await clock_at(engine, after(600))
        await store(engine, picture(as_of=after(600)))

    decision = step(evening, Model(reply(move(), finish()), during=during))
    assert decision.kind == "action" and decision.actions[0].status == "executing"
    assert len(queued(database)) == 1
    assert handled(database) == {PROBLEM: (0.7, decision.id)}


@pytest.mark.parametrize(("seconds", "kind"), [(180, "action"), (181, "no_action")])
def test_the_situation_is_checked_again_only_past_180_event_seconds(evening, seconds, kind):
    engine = engine_of(evening)

    async def during():
        await clock_at(engine, after(seconds))
        await store(engine, picture(vest_staff=3, as_of=after(seconds)))

    decision = step(evening, Model(reply(move(), finish()), during=during))
    assert decision.kind == kind


def test_an_incident_resolved_during_the_call_needs_no_action(evening, database):
    send_picture(evening, picture(incident=True))
    engine = engine_of(evening)

    async def during():
        await clock_at(engine, after(600))
        await store(engine, picture(as_of=after(600)))

    to_incident = move(1, "medical", ("incident", "incident-3"))
    model = Model(
        reply(to_incident, finish(evidence=())),
        reply(nothing("Incidentul s-a încheiat.")),
        during=during,
    )
    decision = step(evening, model)
    # Mutarea la un incident încheiat este refuzată de limite, pe tabloul cel mai nou.
    assert results(model.requests[1])[0]["is_error"] is True
    assert (decision.kind, decision.reasoning) == ("no_action", agent.CHANGED)
    assert decision.trigger.incident_id == "incident-3" and decision.evidence == []
    # Concluzia modelului s-a aruncat: problema porții rămâne nevăzută și declanșează din nou.
    assert handled(database) == {}


def nothing_left(database) -> bool:
    return stored(database) == [] and queued(database) == [] and handled(database) == {}


def test_a_new_run_during_the_call_records_nothing(evening, database):
    engine = engine_of(evening)

    async def during():
        await store(engine, picture(run_id="alta-rulare"))

    model = Model(reply(move(), finish()), during=during)
    assert step(evening, model) is None and model.calls == 1
    assert nothing_left(database) and state(database)["last_heartbeat_at"] is None


def test_a_reset_during_the_call_records_nothing(evening, database):
    engine = engine_of(evening)

    async def during():
        await simulation.reset(engine)

    model = Model(reply(move(), finish()), during=during)
    assert step(evening, model) is None and model.calls == 1
    assert nothing_left(database)
    assert database.execute("SELECT count(*) FROM situation_problems").fetchone()[0] == 0
    after_reset = state(database)
    assert after_reset["last_heartbeat_at"] is None and after_reset["paused_code"] is None
    assert after_reset["mode"] == "autonomous"


def test_mode_off_during_the_call_records_nothing(evening, database):
    engine = engine_of(evening)

    async def during():
        await agent_state.set_mode(engine, EVENT, "off")

    model = Model(reply(move(), finish()), during=during)
    assert step(evening, model) is None and model.calls == 1
    assert nothing_left(database) and state(database)["last_heartbeat_at"] is None


def test_the_agent_disabled_during_the_call_records_nothing(evening, database, monkeypatch):
    async def during():
        monkeypatch.setattr(config, "AGENT_ENABLED", False)

    model = Model(reply(move(), finish()), during=during)
    assert step(evening, model) is None and nothing_left(database)


@pytest.mark.parametrize("change", ["reset", "run"])
def test_a_failed_call_after_a_reset_or_a_new_run_leaves_no_trace(evening, database, change):
    engine = engine_of(evening)

    async def during():
        if change == "reset":
            await simulation.reset(engine)
        else:
            await store(engine, picture(run_id="alta-rulare"))

    model = Model(unavailable("model_timeout"), during=during)
    assert step(evening, model) is None
    left = state(database)
    assert left["last_heartbeat_at"] is None and left["paused_code"] is None


def test_mode_off_in_a_later_round_stops_before_recording(evening, database):
    """Modul se schimbă în runda a doua, după ce prima acțiune a fost deja acceptată."""
    engine = engine_of(evening)

    async def during():
        await agent_state.set_mode(engine, EVENT, "off")

    model = Model(reply(move()), reply(finish()), during=during, during_call=2)
    assert step(evening, model) is None and model.calls == 2
    assert payload(results(model.requests[1])[0])["status"] == "accepted"
    assert nothing_left(database)


# Schimbările care sosesc după ce pasul 7 a citit modul și tabloul: după a doua evaluare a
# situației sau chiar în `decisions.record`, înaintea blocărilor lui.


def change_of(engine, change: str):
    async def new_run():
        await store(engine, picture(run_id="alta-rulare", as_of=after(600)))

    async def reset():
        await simulation.reset(engine)

    async def off():
        await agent_state.set_mode(engine, EVENT, "off")

    return {"run": new_run, "reset": reset, "off": off}[change]


@pytest.fixture
def decision_messages(monkeypatch):
    """Mesajele live `decision` trimise de servicii."""
    sent = []
    real = live.publish

    def publish(event_id, name, data):
        if name == "decision":
            sent.append(data)
        return real(event_id, name, data)

    monkeypatch.setattr(live, "publish", publish)
    return sent


def nothing_recorded(database, decision_messages) -> bool:
    """Nicio decizie, nicio acțiune, nicio comandă `apply`, niciun mesaj `decision`."""
    count = database.execute(
        "SELECT (SELECT count(*) FROM agent_decisions), (SELECT count(*) FROM"
        " agent_decision_actions), (SELECT count(*) FROM simulation_commands"
        " WHERE purpose = 'apply')"
    ).fetchone()
    return tuple(count) == (0, 0, 0) and decision_messages == []


@pytest.mark.parametrize("change", ["run", "reset", "off"])
def test_a_change_right_after_the_second_evaluation_records_nothing(
    evening, database, monkeypatch, decision_messages, change
):
    """Ceasul mutat cu 10 minute cere o evaluare nouă; o rulare nouă, o golire a serii sau
    modul `off` sosesc imediat după ea, înainte de `decisions.record`."""
    engine = engine_of(evening)

    async def during():
        await clock_at(engine, after(600))
        await store(engine, picture(as_of=after(600)))

    model = Model(reply(move(), finish()), during=during)
    real = situation.evaluate
    injected = []

    async def evaluate(*arguments, **keywords):
        found = await real(*arguments, **keywords)
        if model.calls == 1 and not injected:
            injected.append(change)
            await change_of(engine, change)()
        return found

    monkeypatch.setattr(situation, "evaluate", evaluate)
    assert step(evening, model) is None and model.calls == 1 and injected == [change]
    assert nothing_recorded(database, decision_messages)
    # Aruncată ca la pasul 7: fără problemele văzute, fără momentul apelului, fără așteptare.
    assert handled(database) == {} and agent._failed_at == {}
    assert state(database)["last_heartbeat_at"] is None


@pytest.mark.parametrize("change", ["run", "reset", "off"])
def test_a_change_inside_record_before_its_locks_records_nothing(
    evening, database, monkeypatch, decision_messages, change
):
    """Aceleași schimbări, după toate citirile buclei, chiar în `decisions.record`, înainte ca
    el să ia `evening_lock.writing`: verificarea de sub blocări le prinde."""
    engine = engine_of(evening)
    model = Model(reply(move(), finish()))
    real = decisions._writing
    injected = []

    async def writing(*arguments, **keywords):
        if model.calls == 1 and not injected:
            injected.append(change)
            await change_of(engine, change)()
        return await real(*arguments, **keywords)

    monkeypatch.setattr(decisions, "_writing", writing)
    assert step(evening, model) is None and model.calls == 1 and injected == [change]
    assert nothing_recorded(database, decision_messages)
    assert handled(database) == {} and agent._failed_at == {}
    assert state(database)["last_heartbeat_at"] is None
    # Nimic rămas fără rulare după o golire a serii.
    assert database.execute(
        "SELECT count(*) FROM agent_decisions WHERE run_id IS NULL"
    ).fetchone()[0] == 0


def test_the_loop_records_with_the_run_of_its_context(evening, database, monkeypatch):
    """`record` primește rularea tabloului din care s-a făcut contextul."""
    seen = []
    real = decisions.record

    async def record(*arguments, **keywords):
        seen.append(keywords.get("expect_run_id"))
        return await real(*arguments, **keywords)

    monkeypatch.setattr(decisions, "record", record)
    decision = step(evening, Model(reply(move(), finish())))
    assert seen == ["seara-agent-7f3a"] and decision.run_id == "seara-agent-7f3a"
    assert decision.actions[0].status == "executing" and len(queued(database)) == 1


# --- 8. Un singur apel deodată ---


def together(api, *steps):
    async def run():
        return await asyncio.gather(*steps)

    return api.portal.call(run)


def test_twenty_concurrent_steps_make_one_model_call_and_one_decision(evening, database):
    model = Model(reply(move(), finish()), delay=0.2)
    engine = engine_of(evening)
    found = together(evening, *(agent.step(engine, EVENT, model) for _ in range(20)))
    assert model.calls == 1 and model.most == 1
    assert sum(item is not None for item in found) == 1
    assert len(stored(database)) == 1 and len(queued(database)) == 1
    assert database.execute(AGENT_LOCK).fetchone()[0] == 0


def test_steps_that_arrive_in_waves_still_make_one_call(evening, database):
    """Treceri pornite cât modelul se gândește și imediat după: tot un singur apel."""
    model = Model(reply(move(), finish()), delay=0.15)
    engine = engine_of(evening)

    async def late(delay):
        await asyncio.sleep(delay)
        return await agent.step(engine, EVENT, model)

    found = together(evening, *(late(index * 0.03) for index in range(15)))
    assert model.calls == 1 and sum(item is not None for item in found) == 1
    assert len(stored(database)) == 1 and len(queued(database)) == 1


def test_a_trigger_picked_before_another_pass_recorded_does_not_call_again(evening, database):
    """A doua trecere și-a ales declanșatorul înainte ca prima să păstreze decizia și ia blocajul
    abia după ce prima l-a eliberat: sub blocaj, `pick` nu mai găsește nimic."""
    engine = engine_of(evening)
    model = Model(reply(nothing()))
    original = agent._flight
    gate = {}

    def held_back(engine_, event_id):
        if "second" in gate:
            return original(engine_, event_id)
        gate["second"] = True
        return _late(original, gate, engine_, event_id)

    async def run():
        gate["released"] = asyncio.Event()
        agent._flight = held_back
        try:
            second = asyncio.create_task(agent.step(engine, EVENT, model))
            # A doua ajunge la blocaj (și-a ales declanșatorul), apoi rulează prima, întreagă.
            while "arrived" not in gate:
                await asyncio.sleep(0.01)
            first = await agent.step(engine, EVENT, model)
            gate["released"].set()
            return first, await second
        finally:
            agent._flight = original

    first, second = evening.portal.call(run)
    assert first is not None and second is None
    assert model.calls == 1 and len(stored(database)) == 1


class _late:
    """Blocajul apelului, luat abia după ce testul dă drumul."""

    def __init__(self, original, gate, engine, event_id):
        self.original, self.gate, self.engine, self.event_id = original, gate, engine, event_id

    async def __aenter__(self):
        self.gate["arrived"] = True
        await self.gate["released"].wait()
        self.inner = self.original(self.engine, self.event_id)
        return await self.inner.__aenter__()

    async def __aexit__(self, *error):
        return await self.inner.__aexit__(*error)


def test_another_process_holding_the_lock_means_no_call(evening, database):
    key = "SELECT {}(20250715, hashtext(%s))"
    assert database.execute(key.format("pg_try_advisory_lock"), [EVENT]).fetchone()[0] is True
    try:
        model = Model()
        assert step(evening, model) is None and model.calls == 0
    finally:
        database.execute(key.format("pg_advisory_unlock"), [EVENT])
    assert step(evening, Model(reply(nothing()))).kind == "no_action"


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
    database.execute(
        "INSERT INTO evenings (event_id, evening, starts_at, ends_at)"
        " SELECT %s, evening, starts_at, ends_at FROM evenings WHERE event_id = %s",
        [OTHER, EVENT],
    )
    owned = (
        "situation_problems", "agent_decisions", "agent_state", "operations_snapshots", "evenings",
    )  # fmt: skip
    try:
        yield OTHER
    finally:
        for table in owned:
            database.execute(f"DELETE FROM {table} WHERE event_id = %s", [OTHER])
        database.execute("DELETE FROM events WHERE id = %s", [OTHER])


def empty_picture(event_id: str) -> dict:
    """Tabloul altui eveniment: fără porți, posturi, incidente sau standuri."""
    empty = dict.fromkeys(("gates", "posts", "incidents", "staff_pool", "stands"), [])
    closed = {"closed_zone_ids": [], "closed_path_ids": []}
    return {**peak(), **empty, **closed, "event_id": event_id, "run_id": "rularea-celuilalt"}


def test_two_events_at_once_get_one_call_each(evening, database, other_event):
    send_picture(evening, empty_picture(OTHER))
    response = evening.put(f"/v1/events/{OTHER}/agent/mode", json={"mode": "supervised"})
    assert response.status_code == 200, response.text
    model = Model(answer=lambda messages: reply(nothing()), delay=0.2)
    engine = engine_of(evening)
    first, second = together(
        evening, agent.step(engine, EVENT, model), agent.step(engine, OTHER, model)
    )
    # Câte un apel, în același timp: blocajul este pe eveniment.
    assert model.calls == 2 and model.most == 2
    assert (first.event_id, second.event_id) == (EVENT, OTHER)
    assert first.trigger.kind == "problem" and second.trigger.kind == "heartbeat"
    problem, periodic = sorted(opening(request) for request in model.requests)
    assert periodic == "Declanșator: verificarea periodică."
    assert names_problem(problem, "nouă", GATE_SUMMARY, PROBLEM)
    counts = database.execute(
        "SELECT event_id, count(*) FROM agent_decisions GROUP BY event_id ORDER BY event_id"
    ).fetchall()
    assert counts == [(OTHER, 1), (EVENT, 1)]


# --- 9. Conexiunile și blocajele unei treceri ---


def test_one_pass_holds_one_connection_while_the_model_thinks_and_three_at_most(evening, database):
    engine = engine_of(evening)
    pool = engine.sync_engine
    held = {"now": 0, "most": 0}
    seen_during = {}

    def checkout(*_):
        held["now"] += 1
        held["most"] = max(held["most"], held["now"])

    def checkin(*_):
        held["now"] -= 1

    async def during():
        seen_during["connections"] = held["now"]
        async with engine.connect() as connection:
            locks = await connection.exec_driver_sql(AGENT_LOCK)
            seen_during["locks"] = locks.scalar()
            idle = await connection.exec_driver_sql(
                "SELECT count(*) FROM pg_stat_activity WHERE state = 'idle in transaction'"
                " AND datname = current_database()"
            )
            seen_during["idle_in_transaction"] = idle.scalar()

    sqlalchemy_event.listen(pool, "checkout", checkout)
    sqlalchemy_event.listen(pool, "checkin", checkin)
    try:
        decision = step(evening, Model(reply(move(), finish()), during=during))
    finally:
        sqlalchemy_event.remove(pool, "checkout", checkout)
        sqlalchemy_event.remove(pool, "checkin", checkin)
    assert decision is not None
    # Cât se gândește modelul: doar conexiunea blocajului, fără tranzacție deschisă.
    assert seen_during == {"connections": 1, "locks": 1, "idle_in_transaction": 0}
    assert held["now"] == 0 and held["most"] <= 3
    assert database.execute(AGENT_LOCK).fetchone()[0] == 0


# --- 10. Confidențialitate ---


def test_five_phones_and_a_peak_of_nine_never_reach_the_model_or_the_decision(
    evening, database, monkeypatch
):
    """O zonă cu 5 telefoane (ascunsă de serviciu) și un vârf de 9 oameni din 10 telefoane
    (arătat din greșeală de un serviciu): nimic din ele în ce primește modelul, în nicio rundă."""
    night = Night(evening, monkeypatch)
    inside = [enter(PERIMETER, "21:00"), enter("beraria", "21:10"), seen("21:25")]
    phones = night.phones(5, *inside)
    real_forecast = forecast.get_forecast

    async def wrong_forecast(engine, event_id, *arguments, **keywords):
        answer = await real_forecast(engine, event_id, *arguments, **keywords)
        people = schemas.Estimate(hidden=False, people=9, devices=10)
        peak_ = schemas.PeakInterval(
            starts_at=answer.as_of + timedelta(minutes=10),
            ends_at=answer.as_of + timedelta(minutes=25),
            people=people,
        )
        peaks = schemas.ForecastPeaks(predicted=peak_, corrected=peak_)
        return answer.model_copy(update={"peak": peaks})

    monkeypatch.setattr(forecast, "get_forecast", wrong_forecast)
    hidden_key = "zone.occupancy@zone:beraria"
    model = Model(
        reply(nothing(evidence=(hidden_key, "forecast.peak", GAP), id="n1")),
        reply(nothing("În Berăria Nibiru sunt 47 de oameni.", evidence=("zone.people.beraria",), id="n2")),
        reply(nothing("Nimic de făcut.", id="n3")),
    )  # fmt: skip
    decision = step(evening, model)
    assert model.calls == 3
    # Fiecare octet trimis modelului, în toate rundele: promptul, uneltele, mesajele.
    for request in model.requests:
        document = json.loads(request.messages[0]["content"].partition("Starea de acum:\n")[2])
        [beraria] = [row for row in document["zones"] if row["id"] == "beraria"]
        assert beraria["people"] == {"hidden": True} and "ratio" not in beraria
        assert document["forecast"]["peak"]["people"] == {"hidden": True}
        assert "forecast-peak:forecast" not in [row["id"] for row in document["problems"]]
    sent = model.received()
    for device in phones:
        assert device not in sent and device.replace("-", "") not in sent
    assert "43.9651" not in sent and "28.6421" not in sent
    assert not UUID_TEXT.search(sent) and not COORDINATE_PAIR.search(sent)
    assert '"k":"forecast.peak"' not in sent.replace(" ", "").replace("\\", "")
    for forbidden in ("device_id", "accuracy_m", '\\"lat\\"', '\\"lon\\"', '\\"score\\"', "coverage"):
        assert forbidden not in sent, forbidden
    # O cheie ascunsă sau inventată nu poate fi citată: eroare de unealtă, doar cu cheile greșite.
    first = results(model.requests[1])[0]
    assert first["is_error"] is True
    assert hidden_key in first["content"] and "forecast.peak" in first["content"]
    assert GAP not in first["content"]
    second = results(model.requests[2])[0]
    assert second["is_error"] is True and "zone.people.beraria" in second["content"]
    # Decizia păstrată: fără nicio dovadă despre zonă sau despre vârf.
    assert decision.reasoning == "Nimic de făcut."
    [row] = stored(database)
    written = json.dumps(row, ensure_ascii=False, default=str)
    assert "beraria" not in written and "forecast.peak" not in written
    assert all(item["metric"].startswith("gate.") for item in row["evidence"])
    for device in phones:
        assert device not in written


def test_a_small_group_shown_by_a_service_stays_out_of_the_trigger_sentence_and_the_evidence(
    evening, database, monkeypatch
):
    """Un serviciu greșit arată 4747 de oameni din 5 telefoane. Detectorul face din ei o
    problemă, care declanșează apelul; textul și dovezile ei nu ajung la model sau în decizie."""
    real_occupancy = figures.get_occupancy

    async def wrong_occupancy(engine, event_id, *arguments, **keywords):
        answer = await real_occupancy(engine, event_id, *arguments, **keywords)
        zones = []
        for zone in answer.zones:
            if zone.zone_id == "beraria":
                total = schemas.Estimate(hidden=False, people=4747, devices=5)
                people = zone.people.model_copy(update={"total": total, "ticket": total})
                zone = zone.model_copy(update={"people": people, "load": 4.747})
            zones.append(zone)
        return answer.model_copy(update={"zones": zones})

    monkeypatch.setattr(figures, "get_occupancy", wrong_occupancy)
    model = Model(reply(nothing()))
    decision = step(evening, model)
    assert decision.trigger.problem_id == "zone-over-capacity:beraria"
    sent = model.received()
    assert "4747" not in sent and "4.74" not in sent and "474" not in sent
    hidden = agent_context.HIDDEN_SUMMARY
    assert names_problem(opening(model.requests[0]), "nouă", hidden, "zone-over-capacity:beraria")
    # Dovezile problemei nu sunt fapte ale contextului: decizia nu păstrează niciuna.
    assert decision.evidence == []
    assert "4747" not in everything(database).replace("4747-", "")


def test_the_model_cannot_cite_a_figure_that_is_not_a_fact(evening):
    model = Model(
        reply(move(id="m"), finish(evidence=(GAP, "gate.queue@gate:poarta-nord", "42"), id="f")),
        reply(finish(evidence=(GAP, FREE))),
    )
    decision = step(evening, model)
    refused = results(model.requests[1])[1]
    assert refused["is_error"] is True
    assert refused["content"].endswith(
        "heile acestea nu sunt în document: gate.queue@gate:poarta-nord, 42. "
        "Citează doar chei „k” din document."
    )
    assert [item.metric for item in decision.evidence] == ["gate.gap", "staff.gate.free"]


# --- 11. Rezultatul deciziilor ---


def applied_decision(api, database, *evidence_keys):
    """O mutare executată singură și aplicată de simulator, cu dovezile cerute."""
    keys = evidence_keys or (GAP, "gate.staff_present@gate:poarta-vest")
    decision = step(api, Model(reply(move(), finish(evidence=keys))))
    [command] = queued(database, decision.id)
    report(api, command["id"], applied("2025-07-12T18:30:40Z", staff_moved=2))
    return decision


def later(api, seconds=600, **changes):
    """Ceasul mai târziu, cu un tablou nou al aceleiași rulări."""
    set_clock(api, after(seconds))
    send_picture(api, picture(as_of=after(seconds), **changes))


def measure(api):
    return api.portal.call(agent.measure_outcomes, engine_of(api), EVENT)


def test_the_outcome_is_measured_once_after_ten_event_minutes(evening, database, monkeypatch):
    decision = applied_decision(evening, database)
    later(evening, 599, vest_staff=2)
    measure(evening)
    assert stored(database)[0]["outcome"] is None
    later(evening, 600, vest_staff=2)
    heard = []
    monkeypatch.setattr(live, "publish", lambda *sent: heard.append(sent))
    measure(evening)
    [row] = stored(database)
    assert row["outcome"]["measured_at"] == after(600)
    assert row["outcome"]["figures"] == [
        {
            "metric": "gate.gap", "label": "Angajați lipsă", "unit": "staff",
            "place": {"kind": "gate", "id": "poarta-vest", "name": "Acces rapid Vest"},
            "source": "gate_staffing", "before": 2, "after": 0, "better": "lower",
        },
        {
            "metric": "gate.staff_present", "label": "Angajați la poartă", "unit": "staff",
            "place": {"kind": "gate", "id": "poarta-vest", "name": "Acces rapid Vest"},
            "source": "gate_staffing", "before": 0, "after": 2, "better": "higher",
        },
    ]  # fmt: skip
    assert [name for _, name, _ in heard] == ["decision"]
    revision = row["revision"]
    # A doua oară nu mai este nimic de măsurat.
    measure(evening)
    measure(evening)
    assert stored(database)[0]["revision"] == revision and len(heard) == 1
    assert str(row["id"]) == str(decision.id)


def test_concurrent_measurements_store_one_outcome(evening, database, monkeypatch):
    applied_decision(evening, database)
    later(evening, 600, vest_staff=2)
    heard = []
    monkeypatch.setattr(live, "publish", lambda *sent: heard.append(sent))
    engine = engine_of(evening)
    together(evening, *(agent.measure_outcomes(engine, EVENT) for _ in range(8)))
    assert [name for _, name, _ in heard] == ["decision"]
    assert stored(database)[0]["outcome"] is not None


def test_an_outcome_is_never_measured_on_another_runs_figures(evening, database, monkeypatch):
    """Un tablou al rulării B sosește între `due_outcomes` și context: rezultatul deciziei din
    rularea A nu primește cifrele lui B, nici acum, nici la o trecere următoare."""
    decision = applied_decision(evening, database)
    later(evening, 600)
    engine = engine_of(evening)
    real = agent_context.build
    injected = []

    async def build(*arguments, **keywords):
        if not injected:
            injected.append(True)
            await store(engine, picture(run_id="alta-rulare", vest_staff=3, as_of=after(600)))
        return await real(*arguments, **keywords)

    monkeypatch.setattr(agent_context, "build", build)
    measure(evening)
    assert injected == [True]
    [row] = stored(database)
    assert str(row["id"]) == str(decision.id) and row["run_id"] == "seara-agent-7f3a"
    assert row["outcome"] is None
    measure(evening)
    assert stored(database)[0]["outcome"] is None


def test_a_run_changed_while_the_context_is_built_stores_no_outcome(
    evening, database, monkeypatch
):
    """`build` citește tabloul de mai multe ori: un tablou al rulării B păstrat după prima citire
    (aici chiar înainte de necesarul pe porți) dă un context cu `run_id` A și cifre din B.
    Scrierea vede rularea B păstrată acum și nu păstrează nimic, nici la trecerea următoare."""
    decision = applied_decision(evening, database)
    later(evening, 600)
    engine = engine_of(evening)
    real = gate_staffing.get_gate_staffing
    injected = []

    async def get_gate_staffing(*arguments, **keywords):
        if not injected:
            injected.append(True)
            await store(engine, picture(run_id="alta-rulare", vest_staff=3, as_of=after(600)))
        return await real(*arguments, **keywords)

    monkeypatch.setattr(gate_staffing, "get_gate_staffing", get_gate_staffing)
    measure(evening)
    assert injected == [True]
    [row] = stored(database)
    assert str(row["id"]) == str(decision.id) and row["outcome"] is None
    measure(evening)
    assert stored(database)[0]["outcome"] is None


def test_a_run_change_between_the_build_and_the_write_is_now_refused_too(
    evening, database, monkeypatch
):
    """Contextul a fost întreg al rulării A, dar până la scriere a sosit rularea B. Înainte se
    păstrau cifrele lui A (corecte); acum rezultatul se refuză și el, de partea sigură."""
    applied_decision(evening, database)
    later(evening, 600, vest_staff=2)
    engine = engine_of(evening)
    real = agent_context.build
    built = []

    async def build(*arguments, **keywords):
        context = await real(*arguments, **keywords)
        if not built:
            built.append(context.run_id)
            await store(engine, picture(run_id="alta-rulare", vest_staff=3, as_of=after(600)))
        return context

    monkeypatch.setattr(agent_context, "build", build)
    measure(evening)
    assert built == ["seara-agent-7f3a"]
    assert stored(database)[0]["outcome"] is None
    measure(evening)
    assert stored(database)[0]["outcome"] is None


def test_a_second_measurement_of_the_same_decision_does_not_overwrite_the_first(
    evening, database, monkeypatch
):
    """Două măsurători care au citit aceeași listă de decizii la termen: doar prima scrie."""
    decision = applied_decision(evening, database)
    later(evening, 600, vest_staff=2)
    real = decisions.due_outcomes
    seen = []

    async def due_outcomes(*arguments, **keywords):
        # A doua măsurătoare primește lista citită de prima, dinainte de scriere.
        if not seen:
            seen.append(await real(*arguments, **keywords))
        return seen[0]

    monkeypatch.setattr(decisions, "due_outcomes", due_outcomes)
    measure(evening)
    [first] = stored(database)
    assert first["outcome"]["measured_at"] == after(600)
    later(evening, 900, vest_staff=3)
    heard = []
    monkeypatch.setattr(live, "publish", lambda *sent: heard.append(sent))
    measure(evening)
    [row] = stored(database)
    assert str(row["id"]) == str(decision.id)
    assert row["outcome"] == first["outcome"] and row["revision"] == first["revision"]
    assert heard == []


def test_a_decision_without_an_applied_action_is_never_measured(evening, database):
    set_mode(evening, "supervised")
    proposed = step(evening, Model(reply(move(), finish())))
    assert proposed.status == "proposed"
    later(evening, 600)
    measure(evening)
    [row] = stored(database)
    # Nu se măsoară și nu mai vine la rând.
    assert row["outcome"] is None and row["outcome_due_at"] is None
    measure(evening)
    assert stored(database)[0]["outcome"] is None


def test_a_refused_or_unanswered_action_is_not_measured(evening, database):
    decision = step(evening, Model(reply(move(), finish())))
    [command] = queued(database, decision.id)
    database.execute(
        "UPDATE simulation_commands SET created_at = now() - interval '31 seconds' WHERE id = %s",
        [command["id"]],
    )
    later(evening, 600)
    measure(evening)
    [row] = stored(database)
    assert row["status"] == "failed" and row["outcome"] is None and row["outcome_due_at"] is None


def test_no_action_and_question_have_no_outcome(evening, database):
    step(evening, Model(reply(nothing())))
    [row] = stored(database)
    assert row["outcome_due_at"] is None
    later(evening, 600)
    measure(evening)
    assert stored(database)[0]["outcome"] is None


def test_the_outcome_keeps_a_figure_hidden_now_and_leaves_out_a_missing_one(
    evening, database, monkeypatch
):
    """Dovezile: lipsa porții, ocuparea unei zone (acum 5 telefoane: ascunsă) și un incident care
    s-a încheiat (fără nicio cifră acum)."""
    send_picture(evening, picture(incident=True))
    engine = engine_of(evening)
    place = schemas.Place(kind="zone", id="beraria", name="Berăria Nibiru")
    incident = schemas.Place(kind="incident", id="incident-3", name="Urgență medicală")
    as_of = moment(START)
    draft = decisions.Draft(
        kind="action",
        trigger=schemas.DecisionTrigger(kind="heartbeat"),
        summary=SUMMARY,
        reasoning=REASONING,
        evidence=[
            schemas.Evidence.of(
                metric="incident.responding", label="Angajați trimiși", unit="staff",
                place=incident, value=2, source="operations", as_of=as_of,
            ),
            schemas.Evidence.of(
                metric="zone.occupancy", label="Oameni în zonă", unit="people", place=place,
                estimate=schemas.Estimate(hidden=False, people=640, devices=64),
                source="occupancy", as_of=as_of,
            ),
            schemas.Evidence.of(
                metric="gate.gap", label="Angajați lipsă", unit="staff",
                place=schemas.Place(kind="gate", id="poarta-vest", name="Acces rapid Vest"),
                value=2, source="gate_staffing", as_of=as_of,
            ),
        ],  # fmt: skip
        actions=[schemas.MoveStaffAction.model_validate(
            {"kind": "move_staff", "role": "gate", "count": 2, "to": VEST}
        )],
        model="claude-opus-5-5",
    )  # fmt: skip
    decision = evening.portal.call(decisions.record, engine, EVENT, draft)
    [command] = queued(database, decision.id)
    report(evening, command["id"], applied("2025-07-12T18:30:40Z", staff_moved=2))
    night = Night(evening, monkeypatch)
    phones = night.phones(
        5, enter(PERIMETER, "21:00"), enter("beraria", "21:10"), seen("21:35")
    )
    # Incidentul s-a încheiat, iar poarta a primit oamenii.
    later(evening, 600, vest_staff=2)
    measure(evening)
    [row] = stored(database)
    figures_ = row["outcome"]["figures"]
    assert [figure["metric"] for figure in figures_] == ["zone.occupancy", "gate.gap"]
    zone, gap = figures_
    assert zone["before_estimate"] == {"hidden": False, "people": 640, "devices": 64}
    assert zone["after_estimate"] == {"hidden": True}
    assert "after" not in zone and "before" not in zone
    assert (gap["before"], gap["after"]) == (2, 0)
    written = json.dumps(row["outcome"])
    for device in phones:
        assert device not in written


def test_an_outcome_with_no_figure_left_is_skipped(evening, database):
    applied_decision(evening, database, "incident.seconds_open@incident:incident-4")
    # Incidentul nu mai apare în tablou: singura dovadă nu mai are cifră.
    body = picture(as_of=after(600))
    body["incidents"] = [item for item in body["incidents"] if item["id"] != "incident-4"]
    set_clock(evening, after(600))
    send_picture(evening, body)
    measure(evening)
    [row] = stored(database)
    assert row["outcome"] is None and row["outcome_due_at"] is None


def test_a_step_measures_due_outcomes_and_survives_a_failing_measurement(
    evening, database, monkeypatch, caplog
):
    applied_decision(evening, database)
    later(evening, 600, vest_staff=2)
    real = agent.measure_outcomes

    async def broken(engine, event_id):
        raise RuntimeError("rezultatul nu se poate măsura")

    monkeypatch.setattr(agent, "measure_outcomes", broken)
    # Verificarea periodică are loc oricum.
    assert step(evening, Model(reply(nothing()))).trigger.kind == "heartbeat"
    assert "Rezultatul deciziilor nu s-a putut măsura" in caplog.text
    monkeypatch.setattr(agent, "measure_outcomes", real)
    assert step(evening, Model()) is None
    [measured] = [row for row in stored(database) if row["kind"] == "action"]
    assert measured["outcome"]["figures"][0]["after"] == 0


def test_the_outcome_job_stops_at_another_run(evening, database):
    applied_decision(evening, database)
    set_clock(evening, after(600))
    send_picture(evening, picture(run_id="alta-rulare", as_of=after(600)))
    measure(evening)
    assert stored(database)[0]["outcome"] is None


# --- 12. `situation.handled` și `mark_handled` ---


def test_mark_handled_writes_only_existing_problems_and_handled_reads_them(evening, database):
    engine = engine_of(evening)
    decision = step(evening, Model(reply(nothing())))
    database.execute("UPDATE situation_problems SET agent_severity = NULL, agent_decision_id = NULL")

    async def mark():
        async with engine.begin() as connection:
            assert await situation.handled(connection, EVENT) == {}
            await situation.mark_handled(
                connection, EVENT, {PROBLEM: 0.7, "stand-queue:nu-exista": 0.9}, decision.id
            )
            return await situation.handled(connection, EVENT)

    assert evening.portal.call(mark) == {PROBLEM: 0.7}
    assert handled(database) == {PROBLEM: (0.7, decision.id)}
    # O evaluare nouă păstrează ce a scris agentul.
    evening.portal.call(situation.evaluate, engine, EVENT)
    assert handled(database) == {PROBLEM: (0.7, decision.id)}


def test_a_problem_that_disappears_and_returns_is_new_for_the_agent(evening, database):
    step(evening, Model(reply(nothing())))
    send_picture(evening, picture(vest_staff=3))
    set_clock(evening, after(120))
    assert step(evening, Model()) is None and handled(database) == {}
    send_picture(evening, picture())
    model = Model(reply(nothing()))
    assert step(evening, model).trigger.problem_id == PROBLEM
    assert model.requests[0].messages[0]["content"].startswith("Declanșator: problemă nouă")


# --- 13. Sarcina de fundal ---


@pytest.fixture
def background(database, seeded_database, monkeypatch):
    """Aplicația cu sarcina de fundal pornită, cu modelul testului în locul celui adevărat."""
    from festflow.main import app

    monkeypatch.setattr(config, "DATABASE_URL", seeded_database)
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    monkeypatch.setattr(config, "AGENT_ENABLED", True)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", True)
    # Cea mai scurtă pauză pe care o primesc setările buclei.
    monkeypatch.setattr(config, "AGENT_POLL_SECONDS", 0.1)

    built = []

    def start(model=None):
        if model is not None:
            monkeypatch.setattr(agent, "build_model", lambda: built.append(model) or model)
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    start.built = built
    return start


def prepare(api, mode="autonomous"):
    set_clock(api)
    send_picture(api, picture())
    set_mode(api, mode)


def test_the_task_survives_exceptions_then_records_and_stops_cleanly(
    background, database, caplog, real_seconds
):
    model = Model(RuntimeError("prima"), RuntimeError("a doua"), reply(move(), finish()))
    with background(model) as api:
        task = api.app.state.agent_task
        assert task is not None and not task.done()
        prepare(api)
        # După fiecare excepție, sarcina merge mai departe și așteaptă secundele reale.
        for calls in (1, 2):
            wait_for(lambda: model.calls == calls and model.active == 0)
            time.sleep(0.15)
            assert model.calls == calls and not task.done()
            real_seconds.advance(15)
        wait_for(lambda: len(stored(database)) == 1)
        # Treceri în plus nu mai cheamă modelul: problema este văzută.
        time.sleep(0.3)
        assert model.calls == 3 and not task.done()
        # Modelul s-a construit o singură dată, la pornire.
        assert background.built == [model]
        [row] = stored(database)
        assert row["status"] == "executing" and len(queued(database)) == 1
    assert task.cancelled()
    failures = [record for record in caplog.records if "Trecerea agentului a eșuat" in record.message]
    assert len(failures) == 2 and "RuntimeError: prima" in failures[0].getMessage()


def test_requests_are_served_while_the_model_thinks_and_the_task_stops_mid_call(
    background, database
):
    model = Model(reply(move(), finish()), delay=30)
    started = time.monotonic()
    with background(model) as api:
        task = api.app.state.agent_task
        prepare(api)
        wait_for(lambda: model.active == 1)
        assert database.execute(AGENT_LOCK).fetchone()[0] == 1
        before = time.monotonic()
        assert api.get(f"/v1/events/{EVENT}/agent/mode").json()["status"] == "running"
        assert api.get(f"/v1/events/{EVENT}/situation").status_code == 200
        assert api.get(f"/v1/events/{EVENT}/agent/decisions").json()["decisions"] == []
        send_picture(api, picture())
        set_mode(api, "supervised")
        assert time.monotonic() - before < 5
        # Modelul încă „se gândește”: cererile nu l-au așteptat.
        assert model.active == 1 and model.calls == 1
    # Oprirea nu așteaptă modelul și nu lasă nimic în urmă.
    assert time.monotonic() - started < 20
    assert task.cancelled() and model.active == 0
    assert stored(database) == [] and queued(database) == []
    assert database.execute(AGENT_LOCK).fetchone()[0] == 0


def test_the_task_runs_a_pass_for_every_event_that_is_not_off(background, database, other_event):
    model = Model(answer=lambda messages: reply(nothing()))
    with background(model) as api:
        prepare(api)
        assert api.put(f"/v1/events/{OTHER}/agent/mode", json={"mode": "off"}).status_code == 200
        wait_for(lambda: len(stored(database)) == 1)
        time.sleep(0.2)
    assert model.calls == 1
    assert [row["trigger"]["kind"] for row in stored(database)] == ["problem"]


def test_an_unavailable_agent_starts_no_task_and_builds_no_model(background, database, monkeypatch):
    """`AGENT_ENABLED` fără cheie și fără modelul cu scenariu: nici sarcină, nici model."""
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", False)
    with background(Model()) as api:
        assert api.app.state.agent_task is None
        prepare(api)
        time.sleep(0.2)
    assert background.built == [] and stored(database) == []


def test_a_model_that_cannot_be_built_stops_the_start(background, monkeypatch):
    """Modelul se construiește la pornirea aplicației: o setare greșită o oprește, cu zgomot."""

    def broken():
        raise ValueError("AGENT_EFFORT trebuie să fie low, medium sau high")

    monkeypatch.setattr(agent_model, "AnthropicModel", broken)
    with pytest.raises(ValueError, match="AGENT_EFFORT"):
        with background():
            pytest.fail("aplicația a pornit cu un model care nu se poate construi")


BAD_LOOP_SETTINGS = [
    ("AGENT_POLL_SECONDS", value, "între 0.1 și 60")
    for value in (0, -1, 0.05, 61, math.nan, math.inf, -math.inf, "abc", True)
] + [
    ("AGENT_RETRY_SECONDS", value, "între 1 și 3600")
    for value in (0, -15, 0.5, 3601, math.nan, math.inf, "cincisprezece")
] + [
    ("AGENT_STALE_EVENT_SECONDS", value, "cel puțin 1")
    for value in (0, -180, 0.5, math.nan, math.inf, "trei minute")
]  # fmt: skip


@pytest.mark.parametrize(("name", "value", "allowed"), BAD_LOOP_SETTINGS)
def test_a_bad_loop_setting_stops_the_start(background, database, monkeypatch, name, value, allowed):
    """Ca o limită greșită: aplicația nu pornește, iar eroarea numește setarea și intervalul."""
    monkeypatch.setattr(config, name, value)
    model = Model()
    with pytest.raises(ValueError, match=name) as refused:
        with background(model):
            pytest.fail("aplicația a pornit cu o setare greșită a buclei")
    assert allowed in str(refused.value)
    assert background.built == [] and model.calls == 0


@pytest.mark.parametrize(
    ("name", "value"),
    [("AGENT_POLL_SECONDS", 0.1), ("AGENT_POLL_SECONDS", 60), ("AGENT_RETRY_SECONDS", 1),
     ("AGENT_RETRY_SECONDS", 3600), ("AGENT_STALE_EVENT_SECONDS", 1)],
)  # fmt: skip
def test_loop_settings_at_their_bounds_start(background, monkeypatch, name, value):
    monkeypatch.setattr(config, name, value)
    with background(Model()) as api:
        assert api.app.state.agent_task is not None


def test_the_default_loop_settings_start():
    assert (config.AGENT_POLL_SECONDS, config.AGENT_RETRY_SECONDS) == (2, 15)
    assert config.AGENT_STALE_EVENT_SECONDS == 180
    agent.settings()


def starting(**environment) -> subprocess.CompletedProcess:
    """Pornește aplicația într-un proces separat, cu modelul cu reguli fixe și setările date."""
    script = (
        "import asyncio, festflow.main as main\n"
        "async def go():\n"
        "    async with main.lifespan(main.app):\n"
        "        assert main.app.state.agent_task is not None\n"
        "asyncio.run(go())\n"
    )
    base = {
        name: value for name, value in os.environ.items()
        if not name.startswith(("AGENT_", "ANTHROPIC_"))
    }  # fmt: skip
    base.update(
        DATABASE_URL="postgresql+psycopg://x:x@127.0.0.1:1/x", REDIS_URL="redis://127.0.0.1:1/0",
        AGENT_ENABLED="1", AGENT_SCRIPTED="1", **environment,
    )  # fmt: skip
    return subprocess.run(
        [sys.executable, "-c", script], cwd=BACKEND, env=base, capture_output=True, text=True,
        check=False,
    )  # fmt: skip


def test_settings_from_the_environment_stop_the_start_with_their_name():
    """Din mediu, ca pe server: textul nu oprește importul lui `config`, ci pornirea buclei."""
    assert starting().returncode == 0
    for name, text in (
        ("AGENT_POLL_SECONDS", "abc"), ("AGENT_RETRY_SECONDS", "nan"),
        ("AGENT_STALE_EVENT_SECONDS", "0"), ("AGENT_POLL_SECONDS", "inf"),
    ):  # fmt: skip
        result = starting(**{name: text})
        assert result.returncode != 0
        assert "ValueError" in result.stderr and name in result.stderr


def test_with_the_agent_off_a_bad_loop_setting_is_not_checked():
    script = (
        "import sys, asyncio, festflow.main as main\n"
        "async def go():\n"
        "    async with main.lifespan(main.app):\n"
        "        assert main.app.state.agent_task is None\n"
        "asyncio.run(go())"
    )
    assert imported(script, AGENT_POLL_SECONDS="abc", AGENT_RETRY_SECONDS="-1") == []


class Stopped(BaseException):
    """O excepție care nu este `Exception`: `run` nu o prinde."""


def task_endings(caplog) -> list[str]:
    return [
        record.getMessage() for record in caplog.records
        if record.levelno == logging.ERROR and "Sarcina de fundal a agentului" in record.getMessage()
    ]  # fmt: skip


def run_task(monkeypatch, run, *, cancel=False):
    """`agent.start` cu `run` înlocuit, într-o buclă nouă; întoarce sarcina după sfârșit."""
    monkeypatch.setattr(config, "AGENT_ENABLED", True)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", True)
    monkeypatch.setattr(agent, "build_model", lambda: Model())
    monkeypatch.setattr(agent, "run", run)

    async def go():
        task = agent.start(object())
        await asyncio.sleep(0)
        if cancel:
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.sleep(0)
        return task

    return asyncio.run(go())


@pytest.mark.parametrize("ending", ["base_exception", "exception", "return"])
def test_the_task_never_ends_silently(monkeypatch, caplog, ending):
    caplog.set_level(logging.DEBUG)

    async def run(app, model):
        if ending == "base_exception":
            raise Stopped(MARKER)
        if ending == "exception":
            raise RuntimeError(MARKER)

    task = run_task(monkeypatch, run)
    assert task.done() and not task.cancelled()
    expected = {"base_exception": "Stopped", "exception": "RuntimeError", "return": "fără excepție"}
    assert task_endings(caplog) == [f"Sarcina de fundal a agentului s-a oprit: {expected[ending]}"]
    # Doar felul excepției: textul ei nu ajunge în jurnal.
    assert MARKER not in caplog.text


def test_a_cancelled_task_at_shutdown_logs_nothing(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)

    async def run(app, model):
        await asyncio.Event().wait()

    assert run_task(monkeypatch, run, cancel=True).cancelled()
    assert task_endings(caplog) == []


def test_a_normal_shutdown_of_the_application_logs_no_ending(background, database, caplog):
    caplog.set_level(logging.DEBUG)
    with background(Model(answer=lambda messages: reply(nothing()))) as api:
        task = api.app.state.agent_task
        prepare(api)
        wait_for(lambda: len(stored(database)) == 1)
    assert task.cancelled() and task_endings(caplog) == []


def test_the_scripted_model_starts_the_task_without_a_key(background, database, monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", False)
    monkeypatch.setattr(config, "AGENT_SCRIPTED", True)
    with background() as api:
        assert api.app.state.agent_task is not None
        prepare(api)
        wait_for(lambda: len(stored(database)) == 1)
    [row] = stored(database)
    assert row["model"] == "scripted" and row["status"] == "executing"


def test_the_lifespan_starts_no_task_when_the_agent_is_disabled(api):
    assert api.app.state.agent_task is None

    def tasks():
        return [task.get_coro().__qualname__ for task in asyncio.all_tasks()]

    assert not [name for name in api.portal.call(tasks) if name == "run"]


def test_the_model_is_scripted_or_real_by_the_setting(monkeypatch):
    built = []
    monkeypatch.setattr(agent_model, "AnthropicModel", lambda: built.append("real") or "real")
    monkeypatch.setattr(config, "AGENT_SCRIPTED", False)
    assert agent.build_model() == "real"
    monkeypatch.setattr(config, "AGENT_SCRIPTED", True)
    assert type(agent.build_model()).__name__ == "ScriptedModel"
    assert built == ["real"]


# --- 14. Cu agentul oprit, nimic nu se importă (criteriul 6) ---


def imported(script: str, **environment) -> list[str]:
    script += (
        "\nprint(sorted(m for m in sys.modules if m == 'anthropic' or m.startswith('anthropic.')"
        " or m in ('festflow.services.agent', 'festflow.services.agent_model',"
        " 'festflow.services.agent_scripted')))"
    )
    base = {
        name: value for name, value in os.environ.items()
        if not name.startswith(("AGENT_", "ANTHROPIC_"))
    }  # fmt: skip
    base.update(
        DATABASE_URL="postgresql+psycopg://x:x@127.0.0.1:1/x", REDIS_URL="redis://127.0.0.1:1/0",
        **environment,
    )  # fmt: skip
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=BACKEND, env=base, capture_output=True, text=True,
        check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    return ast.literal_eval(result.stdout.strip().splitlines()[-1])


def test_with_the_agent_off_main_imports_nothing_of_the_loop():
    assert imported("import sys, festflow.main") == []
    # Nici când pornește aplicația: ciclul ei de viață nu atinge bucla.
    script = (
        "import sys, asyncio, festflow.main as main\n"
        "from festflow import mcp_server\n"
        "async def go():\n"
        "    async with main.lifespan(main.app):\n"
        "        assert main.app.state.agent_task is None\n"
        "asyncio.run(go())"
    )
    assert imported(script) == []


def test_with_the_agent_on_only_the_lifespan_imports_the_loop():
    assert imported("import sys, festflow.main", AGENT_ENABLED="1") == []


# --- 15. Regulile din capul fișierului și ce nu are voie să facă modulul ---


def test_the_rules_are_at_the_top_of_the_module_in_romanian():
    rules = agent.__doc__
    for phrase in (
        "Declanșatorii", "Rundele", "O trecere", "Eșecul", "Rezultatul unei decizii",
        "Sarcina de fundal", "AGENT_MAX_ROUNDS", "AGENT_MAX_ACTIONS", "AGENT_STALE_EVENT_SECONDS",
        "pg_try_advisory_lock", "model_unavailable", "no_operations_data", "decisions.precheck",
        "decisions.record", "context.facts",
    ):  # fmt: skip
        assert phrase in rules, phrase
    assert MODULE.read_text().startswith('"""Bucla agentului de operațiuni')


def attribute_calls(path: Path, owner: str) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == owner:
                found.add(node.attr)
    return found


@pytest.mark.parametrize("name", ["agent.py", "agent_scripted.py"])
def test_the_loop_never_sends_a_command_or_writes_an_action(name):
    path = MODULE.with_name(name)
    source = path.read_text()
    tree = ast.parse(source)
    imports = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }
    assert not imports & {"commands", "AgentDecisionAction", "SimulationCommand", "anthropic"}
    # Din `decisions`, doar citiri, `precheck`, `record` și cele trei ale rezultatului.
    assert attribute_calls(path, "decisions") <= {
        "Draft", "precheck", "record", "tick", "due_outcomes", "skip_outcome", "set_outcome",
    }  # fmt: skip
    assert attribute_calls(path, "guardrails") <= {"autonomy", "route", "summary"}
    for forbidden in ("enqueue", "_send", "_set_action", "insert(", "delete(", "os.environ", "getenv"):
        assert forbidden not in source, forbidden
    writes = [
        node.args[0].id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "update"
    ]
    # Singura scriere directă: momentul ultimului apel, în `agent_state`.
    assert writes == (["AgentState"] if name == "agent.py" else [])


def test_the_loop_never_reads_inside_a_reply_and_never_writes_one_as_json():
    tree = ast.parse(MODULE.read_text())
    imports = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }
    assert "json" not in imports
    # `reply.content` apare o singură dată: pus înapoi, întreg, în mesajul asistentului.
    uses = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr == "content"
    ]
    assert len(uses) == 1
    subscripted = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Attribute)
        and node.value.attr == "content"
    ]
    assert subscripted == []


def test_the_loop_never_reads_the_key():
    source = MODULE.read_text()
    assert "ANTHROPIC_API_KEY" not in source and "api_key" not in source


def test_trigger_settings_come_from_the_configuration(evening, database, monkeypatch):
    monkeypatch.setattr(config, "AGENT_TRIGGER_SEVERITY", 0.9)
    decision = step(evening, Model(reply(nothing())))
    # Problema de 0,7 nu mai trece pragul: prima trecere este verificarea periodică.
    assert decision.trigger.kind == "heartbeat" and handled(database) == {}
    assert agent_triggers.settings().severity == 0.9
