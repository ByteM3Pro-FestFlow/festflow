"""Modelul cu reguli fixe (`festflow.services.agent_scripted`), pentru verificările fără cheie.

Primele teste sunt pure: documentul este cel al serii din exemplu (`tests/test_agent_context.py`,
18:32 pe ceasul evenimentului), scris de `render`, iar propoziția declanșatorului este cea a
buclei sau una care numește problema prin id. Ultimele trec o trecere întreagă a buclei prin baza
demo, pe exact același drum ca modelul adevărat: `decide`, `precheck`, `record`.
"""

import asyncio
import copy
import inspect
import json

import pytest

from festflow import config
from festflow.services import agent, agent_scripted, agent_state, agent_tools, guardrails
from festflow.services.agent_model import AnthropicModel, Reply
from festflow.services.agent_scripted import ScriptedModel
from festflow.services.agent_triggers import Trigger
from tests import test_agent_context as example
from tests.test_agent import (  # noqa: F401 — `available`, `evening` și `real_seconds` sunt fixturi
    EVENT,
    GAP,
    PROBLEM,
    VEST,
    actions_of,
    available,
    evening,
    handled,
    imported,
    picture,
    real_seconds,
    state,
    step,
    stored,
)
from tests.test_decisions import START, after, applied, queued, report, send_picture, set_clock, set_mode

GATE = "gate-understaffed:poarta-vest"
DEADLINE = "incident-deadline:incident-3"
STAND = "stand-queue:cafenea-tanz"
ZONE = "zone-near-capacity:food-corner"
GATE_EVIDENCE = [GAP, "gate.staff_present@gate:poarta-vest", "staff.gate.free"]
INCIDENT_EVIDENCE = [
    "incident.required@incident:incident-3",
    "incident.responding@incident:incident-3",
    "staff.medical.free",
]


# --- Seara din exemplu și ce răspunde modelul ---


def evening_with(*, vest_staff=None, free=None, responding=None, limits=None, **changes):
    """Contextul serii din exemplu, cu tabloul schimbat acolo unde cere testul."""
    body = example.example()
    if vest_staff is not None:
        gate = next(gate for gate in body["gates"] if gate["gate_id"] == "poarta-vest")
        gate["staff"] = vest_staff
    for role, number in (free or {}).items():
        next(row for row in body["staff_pool"] if row["role"] == role)["free"] = number
    if responding is not None:
        incident = next(item for item in body["incidents"] if item["id"] == "incident-3")
        incident.update(responding=responding, state="responding" if responding else "open")
    if limits is not None:
        changes["limits"] = limits
    return example.assemble(example.inputs(picture=example.picture(body), **changes))


def sentences(context, problem_id) -> list[str]:
    """Propoziția buclei pentru problemă și cele care o numesc doar prin id."""
    problem = next(problem for problem in context.problems if problem.id == problem_id)
    written = agent._sentence(Trigger(kind="problem", problem=problem), context)
    return [
        written,
        f"problemă nouă „{problem_id}”.",
        f"problemă agravată, cu id-ul „{problem_id}” din `problems`.",
        f"problemă agravată {problem_id}.",
    ]


def first_message(sentence, context) -> list[dict]:
    text = agent_tools.user_message(sentence, example.render(context))
    return [{"role": "user", "content": text}]


def respond(messages) -> Reply:
    return asyncio.run(ScriptedModel().respond(agent_tools.SYSTEM_PROMPT, agent_tools.TOOLS, messages))


def answer(sentence, context) -> list[tuple[str, dict]]:
    """Apelurile primei runde, după ce fiecare a trecut prin verificările uneltelor."""
    reply = respond(first_message(sentence, context))
    assert reply.model == "scripted" and reply.stop_reason == "tool_use"
    assert [call.id for call in reply.tool_calls] == [
        f"scripted_1_{index}" for index in range(1, len(reply.tool_calls) + 1)
    ]
    for call in reply.tool_calls:
        if call.name in agent_tools.TERMINAL_TOOLS:
            # Texte în limite și doar chei care sunt fapte ale contextului.
            agent_tools.to_terminal(call.name, call.input, context.facts)
        else:
            agent_tools.to_action(call.name, call.input)
    assert sum(call.name in agent_tools.TERMINAL_TOOLS for call in reply.tool_calls) == 1
    return [(call.name, call.input) for call in reply.tool_calls]


def for_problem(context, problem_id) -> list[tuple[str, dict]]:
    """Același răspuns, oricum ar numi propoziția problema."""
    first, *others = [answer(sentence, context) for sentence in sentences(context, problem_id)]
    assert all(other == first for other in others)
    return first


def move_to(role, count, kind, place_id) -> tuple[str, dict]:
    return "move_staff", {
        "role": role, "count": count, "to_kind": kind, "to_id": place_id,
        "from_kind": None, "from_id": None,
    }  # fmt: skip


# --- Regula 1: lipsă de angajați la o poartă ---


def test_rule_1_on_the_example_evening_sends_the_missing_gate_staff():
    """La Acces rapid Vest lipsește 1 angajat, iar 3 angajați de poartă sunt liberi."""
    action, closing = for_problem(evening_with(), GATE)
    assert action == move_to("gate", 1, "gate", "poarta-vest")
    assert closing == (
        "finish_decision",
        {
            "summary": "Trimit 1 angajat de poartă liber la Acces rapid Vest.",
            "reasoning": "La Acces rapid Vest lipsește 1 angajat de poartă, iar liberi sunt 3.",
            "evidence": GATE_EVIDENCE,
        },
    )


@pytest.mark.parametrize(
    ("free", "limit", "count"),
    [(3, 4, 2), (1, 4, 1), (3, 1, 1), (2, 2, 2)],
    ids=["the gap", "the free staff", "the limit per move", "all equal"],
)
def test_rule_1_moves_the_smallest_of_the_gap_the_limit_and_the_free_staff(free, limit, count):
    # Fără niciun angajat la poartă lipsesc 2.
    context = evening_with(
        vest_staff=0, free={"gate": free}, limits=guardrails.Limits(max_staff_per_move=limit)
    )
    assert context.document["gates"][-1]["gap"] == {"v": 2, "k": GAP}
    action, closing = for_problem(context, GATE)
    assert action == move_to("gate", count, "gate", "poarta-vest")
    assert closing[0] == "finish_decision" and closing[1]["evidence"] == GATE_EVIDENCE


def test_rule_1_without_free_gate_staff_asks_the_human():
    [(name, arguments)] = for_problem(evening_with(free={"gate": 0}), GATE)
    assert name == "ask_human"
    assert arguments == {
        "question": (
            "La Acces rapid Vest lipsește 1 angajat de poartă și niciunul nu este liber. "
            "De unde îi luăm?"
        ),
        "reasoning": (
            "La Acces rapid Vest lipsește 1 angajat de poartă, iar printre angajații de poartă "
            "nu este niciunul liber."
        ),
        "evidence": GATE_EVIDENCE,
    }


# --- Regula 2: incident medical sau de securitate ---


def test_rule_2_on_the_example_evening_has_nobody_left_to_send():
    """Incidentul medical din exemplu are deja cei 2 medici ceruți pe drum."""
    [(name, arguments)] = for_problem(evening_with(), DEADLINE)
    assert name == "no_action"
    assert arguments == {
        "reasoning": (
            "Pentru incidentul „Urgență medicală la Nibiru Arena” sunt deja trimiși toți "
            "angajații ceruți."
        ),
        "evidence": INCIDENT_EVIDENCE,
    }


@pytest.mark.parametrize(
    ("responding", "free", "limit", "count"),
    [(0, 2, 4, 2), (1, 2, 4, 1), (0, 1, 4, 1), (0, 2, 1, 1)],
    ids=["both missing", "one missing", "one free", "the limit per move"],
)
def test_rule_2_sends_the_missing_staff_of_the_incidents_role(responding, free, limit, count):
    context = evening_with(
        responding=responding, free={"medical": free},
        limits=guardrails.Limits(max_staff_per_move=limit),
    )  # fmt: skip
    kinds = {problem.id: problem.kind for problem in context.problems}
    assert kinds["incident-understaffed:incident-3"] == "incident_understaffed"
    for problem_id in ("incident-understaffed:incident-3", DEADLINE):
        action, closing = for_problem(context, problem_id)
        assert action == move_to("medical", count, "incident", "incident-3")
        assert closing[0] == "finish_decision" and closing[1]["evidence"] == INCIDENT_EVIDENCE
        assert "Urgență medicală la Nibiru Arena" in closing[1]["summary"]


def test_rule_2_for_a_new_incident_named_by_its_label_or_its_id():
    context = evening_with(responding=0)
    by_label = answer("incident nou „Urgență medicală la Nibiru Arena”.", context)
    assert by_label[0] == move_to("medical", 2, "incident", "incident-3")
    assert answer("incident nou „incident-3”.", context) == by_label
    assert answer("incident medical nou, cu id-ul „incident-3” din `incidents`.", context) == by_label
    assert answer("incident nou incident-3.", context) == by_label
    # Și propoziția scrisă de cod, oricare ar fi forma ei.
    [incident] = [item for item in context.incidents if item.id == "incident-3"]
    assert answer(Trigger(kind="incident", incident=incident).sentence(), context) == by_label


def test_rule_2_without_free_staff_of_the_role_asks_the_human():
    [(name, arguments)] = for_problem(evening_with(responding=0, free={"medical": 0}), DEADLINE)
    assert name == "ask_human" and arguments["evidence"] == INCIDENT_EVIDENCE
    assert "niciunul nu este liber" in arguments["question"]


def test_an_incident_that_is_neither_medical_nor_security_is_left_to_the_human():
    """`incident-4` este o lipsă de personal: modelul nu are regulă pentru ea."""
    assert answer("incident nou „Personal redus: securitate”.", evening_with()) == [
        ("no_action", {"reasoning": agent_scripted.NOT_HANDLED, "evidence": []})
    ]


# --- Regula 3: coadă la un stand ---


TANZ_NOTICE = (
    "notify_visitors",
    {
        "target_kind": "zone", "target_id": "food-corner", "suggest_kind": None,
        "suggest_id": None,
        "message": (
            "Este coadă la standurile din Food Corner. Încercați, vă rugăm, un stand din altă "
            "zonă sau reveniți puțin mai târziu."
        ),
    },
)  # fmt: skip
TANZ_NOTICE_CLOSING = (
    "finish_decision",
    {
        "summary": "Anunț vizitatorii din Food Corner despre coada de la Tanz.",
        "reasoning": (
            "La Tanz coada a trecut de pragul de așteptare, deci cei din Food Corner sunt "
            "îndrumați spre alte standuri."
        ),
        "evidence": ["stand.wait_seconds@poi:cafenea-tanz", "stand.waiting@poi:cafenea-tanz"],
    },
)


def with_tanz(context, **changes) -> dict:
    """Documentul serii, cu rândul standului Tanz schimbat (sau scos, cu `None`)."""
    document = copy.deepcopy(context.document)
    if changes.get("missing"):
        document["stands"] = [row for row in document["stands"] if row["id"] != "cafenea-tanz"]
        return document
    row = next(row for row in document["stands"] if row["id"] == "cafenea-tanz")
    if "servers" in changes:
        row["servers"]["v"] = changes["servers"]
    if "open" in changes:
        row["open"] = changes["open"]
    return document


def answer_to(context, document) -> list[tuple[str, dict]]:
    text = agent_tools.user_message(sentences(context, STAND)[0], json.dumps(document))
    reply = respond([{"role": "user", "content": text}])
    return [(call.name, call.input) for call in reply.tool_calls]


def test_rule_3_on_the_example_evening_adds_a_server_at_the_stand():
    """Tanz este deschis, cu 2 locuri de servire: încă unul, 3."""
    action, closing = for_problem(evening_with(), STAND)
    assert action == ("set_stand_servers", {"poi_id": "cafenea-tanz", "servers": 3})
    assert closing == (
        "finish_decision",
        {
            "summary": "Deschid încă un loc de servire la Tanz: 3 locuri.",
            "reasoning": (
                "La Tanz coada a trecut de pragul de așteptare, iar standul are 2 locuri de "
                "servire deschise; încă unul scurtează așteptarea."
            ),
            "evidence": ["stand.wait_seconds@poi:cafenea-tanz", "stand.servers@poi:cafenea-tanz"],
        },
    )


@pytest.mark.parametrize(("servers", "then"), [(1, 2), (19, 20), (39, 40)])
def test_rule_3_adds_one_server_up_to_the_contracts_maximum(servers, then):
    context = evening_with()
    action, closing = answer_to(context, with_tanz(context, servers=servers))
    assert action == ("set_stand_servers", {"poi_id": "cafenea-tanz", "servers": then})
    agent_tools.to_action(*action)
    assert closing[0] == "finish_decision"


@pytest.mark.parametrize("change", [{"servers": 40}, {"open": False}])
def test_rule_3_at_forty_servers_or_closed_notifies_the_stands_zone(change):
    context = evening_with()
    assert answer_to(context, with_tanz(context, **change)) == [TANZ_NOTICE, TANZ_NOTICE_CLOSING]
    assert len(TANZ_NOTICE[1]["message"]) <= 180


def test_rule_3_for_a_stand_missing_from_the_document_keeps_the_old_rule():
    """Fără rândul standului nu se știe nici zona lui: regula de dinainte dă `no_action`."""
    context = evening_with()
    [(name, arguments)] = answer_to(context, with_tanz(context, missing=True))
    assert name == "no_action" and arguments["evidence"] == []


def test_rule_3_for_a_stand_outside_the_list_does_nothing():
    context = evening_with()
    document = copy.deepcopy(context.document)
    document["stands"] = []
    text = agent_tools.user_message(sentences(context, STAND)[0], json.dumps(document))
    reply = respond([{"role": "user", "content": text}])
    [call] = reply.tool_calls
    assert call.name == "no_action" and call.input["evidence"] == []


# --- Regula 4: o zonă aproape plină sau peste capacitate ---


def test_rule_4_on_the_example_evening_leaves_a_full_zone_to_the_human():
    [(name, arguments)] = for_problem(evening_with(), ZONE)
    assert name == "no_action"
    assert arguments == {
        "reasoning": (
            "Zona Food Corner se apropie de capacitate sau a depășit-o. Modelul cu reguli fixe "
            "nu închide zone: decizia rămâne la om."
        ),
        "evidence": ["zone.occupancy_ratio@zone:food-corner", "zone.occupancy@zone:food-corner"],
    }


def test_rule_4_never_cites_or_writes_a_hidden_figure():
    """O zonă cu cifra ascunsă: nicio cheie citată și niciun număr în text."""
    context = evening_with()
    document = copy.deepcopy(context.document)
    row = next(row for row in document["zones"] if row["id"] == "food-corner")
    row["people"] = {"hidden": True}
    row.pop("ratio")
    text = agent_tools.user_message(sentences(context, ZONE)[1], json.dumps(document))
    [call] = respond([{"role": "user", "content": text}]).tool_calls
    assert call.name == "no_action" and call.input["evidence"] == []
    assert not any(character.isdigit() for character in call.input["reasoning"])


# --- Regula 5: verificarea periodică și orice altceva ---


def test_rule_5_the_periodic_check_does_nothing():
    context = evening_with()
    assert answer(Trigger(kind="heartbeat").sentence(), context) == [
        ("no_action", {"reasoning": agent_scripted.NOTHING_TO_DO, "evidence": []})
    ]


def test_rule_5_a_problem_without_a_rule_or_an_unknown_one_does_nothing():
    context = evening_with()
    assert for_problem(context, "forecast-peak:forecast") == [
        ("no_action", {"reasoning": agent_scripted.NOT_HANDLED, "evidence": []})
    ]
    assert answer("problemă nouă „o problemă care nu este în document”.", context) == [
        ("no_action", {"reasoning": agent_scripted.NOTHING_TO_DO, "evidence": []})
    ]


# --- Rundele următoare ---


def second_round(context, *results) -> list[tuple[str, dict]]:
    """Răspunsul la rezultatele uneltelor primei runde (unul pentru fiecare apel, în ordine)."""
    messages = first_message(sentences(context, GATE)[0], context)
    first = respond(messages)
    assert len(results) == len(first.tool_calls)
    blocks = [
        agent_tools.tool_result(call.id, payload, is_error=is_error)
        for call, (payload, is_error) in zip(first.tool_calls, results, strict=True)
    ]
    messages += [{"role": "assistant", "content": first.content}, {"role": "user", "content": blocks}]
    reply = respond(messages)
    assert [call.id for call in reply.tool_calls] == ["scripted_2_1"]
    return [(call.name, call.input) for call in reply.tool_calls]


def test_a_refused_action_is_not_tried_again():
    refusal = {"refused": "max_staff_per_move", "message": "O mutare are cel mult 4 angajați."}
    closing = (agent_tools.REFUSED_BEFORE_TERMINAL, True)
    assert second_round(evening_with(), (refusal, True), closing) == [
        ("no_action", {"reasoning": agent_scripted.REFUSED, "evidence": []})
    ]


def test_after_a_persons_undo_the_reasoning_says_a_person_undid_it():
    refusal = {
        "refused": "post_cooldown",
        "message": (
            "Un om a anulat acum 3 minute o schimbare a aceluiași loc, iar agentul nu îl atinge "
            "din nou timp de 30 de minute de la anulare."
        ),
    }
    closing = (agent_tools.REFUSED_BEFORE_TERMINAL, True)
    [(name, arguments)] = second_round(evening_with(), (refusal, True), closing)
    assert name == "no_action" and arguments["evidence"] == []
    assert arguments["reasoning"] == agent_scripted.UNDONE
    assert arguments["reasoning"].startswith("Un om a anulat de curând aceeași schimbare")


def test_an_accepted_action_with_a_refused_ending_is_closed_without_evidence():
    accepted = {"status": "accepted", "autonomy": "automatic", "will": "execute"}
    refused_ending = ("Cheile acestea nu sunt în document: x. Citează doar chei „k” din document.", True)
    assert second_round(evening_with(), (accepted, False), refused_ending) == [
        (
            "finish_decision",
            {
                "summary": "Trimit 1 angajat de poartă liber la Acces rapid Vest.",
                "reasoning": agent_scripted.CLOSED_WITHOUT_EVIDENCE,
                "evidence": [],
            },
        )
    ]


def test_a_reminder_after_the_first_round_ends_with_no_action():
    context = evening_with()
    messages = first_message(Trigger(kind="heartbeat").sentence(), context)
    first = respond(messages)
    messages += [
        {"role": "assistant", "content": first.content},
        {"role": "user", "content": agent_tools.REMINDER},
    ]
    [call] = respond(messages).tool_calls
    assert (call.name, call.input["reasoning"]) == ("no_action", agent_scripted.NOTHING_TO_DO)


# --- Forma și determinismul ---


def test_the_same_messages_give_the_same_reply():
    context = evening_with()
    for sentence in (*sentences(context, GATE), *sentences(context, STAND), "verificarea periodică."):
        messages = first_message(sentence, context)
        assert respond(messages) == respond(copy.deepcopy(messages))


def test_the_scripted_model_has_the_shape_of_the_real_one():
    real = inspect.signature(AnthropicModel.respond)
    assert inspect.signature(ScriptedModel.respond).parameters.keys() == real.parameters.keys()
    assert inspect.iscoroutinefunction(ScriptedModel.respond)
    # Conținutul răspunsului: câte un bloc `tool_use` pentru fiecare apel, în aceeași ordine.
    reply = respond(first_message(sentences(evening_with(), GATE)[0], evening_with()))
    assert reply.content == [
        {"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}
        for call in reply.tool_calls
    ]


def test_the_rules_are_at_the_top_of_the_module_in_romanian():
    rules = agent_scripted.__doc__
    for phrase in (
        "gate_understaffed", "incident_understaffed", "incident_deadline", "stand_queue",
        "zone_near_capacity", "zone_over_capacity", "Verificarea periodică", "fără rețea",
        'model = "scripted"', "decisions.precheck", "decisions.record",
    ):  # fmt: skip
        assert phrase in rules, phrase


def test_no_text_of_the_loop_says_hotarare():
    """Textele păstrate sau trimise spun „decizie”, niciodată „hotărâre”."""
    for module in (agent_scripted, agent):
        assert "hotărâr" not in inspect.getsource(module).lower(), module.__name__


def test_the_module_uses_no_network_no_randomness_and_no_clock():
    source = inspect.getsource(agent_scripted)
    for forbidden in ("import random", "import time", "datetime", "anthropic", "httpx", "socket",
                      "os.environ", "config", "uuid"):  # fmt: skip
        assert forbidden not in source, forbidden


# --- Disponibilitatea și importurile ---


@pytest.mark.parametrize(
    ("enabled", "key", "scripted", "expected"),
    [
        (True, "", True, True),
        (True, "cheie", False, True),
        (True, "cheie", True, True),
        (True, "", False, False),
        (False, "", True, False),
        (False, "cheie", True, False),
    ],
)
def test_the_agent_is_available_with_the_key_or_the_scripted_model(
    monkeypatch, enabled, key, scripted, expected
):
    monkeypatch.setattr(config, "AGENT_ENABLED", enabled)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", bool(key))
    monkeypatch.setattr(config, "AGENT_SCRIPTED", scripted)
    assert agent_state.available() is expected


@pytest.mark.parametrize("value", ["1", "true", "YES", " yes "])
def test_with_the_scripted_model_anthropic_is_never_imported(value):
    """Aplicația pornește cu sarcina de fundal și modelul cu reguli fixe, fără cheie; face o
    trecere întreagă a rundelor; `anthropic` nu ajunge niciodată în proces."""
    script = (
        "import sys, asyncio, festflow.main as main\n"
        "from festflow import config\n"
        "assert config.AGENT_SCRIPTED and not config.ANTHROPIC_API_KEY_SET\n"
        "async def go():\n"
        "    async with main.lifespan(main.app):\n"
        "        task = main.app.state.agent_task\n"
        "        assert task is not None and not task.done()\n"
        "        from festflow.services import agent, agent_tools\n"
        "        model = agent.build_model()\n"
        "        assert type(model).__name__ == 'ScriptedModel'\n"
        "        text = agent_tools.user_message('verificarea periodică.', '{}')\n"
        "        reply = await model.respond('', [], [{'role': 'user', 'content': text}])\n"
        "        assert reply.model == 'scripted' and reply.tool_calls[0].name == 'no_action'\n"
        "        await asyncio.sleep(0.05)\n"
        "asyncio.run(go())"
    )
    found = imported(script, AGENT_ENABLED="1", AGENT_SCRIPTED=value)
    assert found == [
        "festflow.services.agent", "festflow.services.agent_model",
        "festflow.services.agent_scripted",
    ]  # fmt: skip


@pytest.mark.parametrize("value", ["", "0", "false", "nu", "2"])
def test_the_scripted_setting_is_off_for_anything_else(value):
    script = "import sys\nfrom festflow import config\nassert config.AGENT_SCRIPTED is False"
    assert imported(script, AGENT_SCRIPTED=value) == []


# --- O trecere întreagă, prin baza demo ---


@pytest.fixture
def scripted(evening, monkeypatch):
    """Seara testelor buclei (Acces rapid Vest fără angajați: lipsesc 2), fără cheie."""
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY_SET", False)
    monkeypatch.setattr(config, "AGENT_SCRIPTED", True)
    return evening


def test_a_whole_pass_of_rule_1_executes_in_autonomous_mode(scripted, database):
    decision = step(scripted, agent.build_model())
    assert (decision.kind, decision.status, decision.mode) == ("action", "executing", "autonomous")
    assert decision.model == "scripted"
    assert decision.summary == "Trimit 2 angajați de poartă liberi la Acces rapid Vest."
    assert decision.reasoning == "La Acces rapid Vest lipsesc 2 angajați de poartă, iar liberi sunt 3."
    assert decision.trigger.problem_id == PROBLEM
    assert [(item.metric, item.value) for item in decision.evidence] == [
        ("gate.gap", 2), ("gate.staff_present", 0), ("staff.gate.free", 3),
    ]  # fmt: skip
    [action] = decision.actions
    assert (action.status, action.autonomy) == ("executing", "automatic")
    [command] = queued(database)
    assert (command["status"], command["issuer"], command["purpose"]) == ("pending", "agent", "apply")
    assert command["action"] == {"kind": "move_staff", "role": "gate", "count": 2, "to": VEST}
    [row] = stored(database)
    assert row["model"] == "scripted"
    assert handled(database) == {PROBLEM: (0.7, decision.id)}
    assert state(database)["paused_code"] is None


def test_a_whole_pass_of_rule_1_is_only_proposed_in_supervised_mode(scripted, database):
    set_mode(scripted, "supervised")
    decision = step(scripted, ScriptedModel())
    assert (decision.kind, decision.status, decision.mode) == ("action", "proposed", "supervised")
    assert decision.model == "scripted"
    assert [action.status for action in decision.actions] == ["proposed"]
    assert decision.actions[0].action.count == 2
    assert queued(database) == []


def long_queue(api, servers=None) -> None:
    """La Tanz se așteaptă 21 de minute: gravitate 0,7. Poarta are un om: lipsește unul (0,55)."""
    body = picture(vest_staff=1)
    if servers is not None:
        next(row for row in body["stands"] if row["poi_id"] == "cafenea-tanz")["servers"] = servers
    send_picture(api, body)
    reading = {
        "reading_id": "5a1d7c0e-3b2f-4c6a-9e8d-1f0a2b3c4d5e", "poi_id": "cafenea-tanz",
        "measured_at": START, "time_basis": "event", "waiting": 42, "wait_seconds": 1260,
        "virtual": True,
    }  # fmt: skip
    response = api.post("/v1/queue-readings", json={"readings": [reading]})
    assert response.status_code == 200 and response.json()["accepted"] == 1, response.text


@pytest.mark.parametrize(("mode", "status"), [("autonomous", "executing"), ("supervised", "proposed")])
def test_a_whole_pass_of_rule_3_adds_a_server_as_the_guardrails_route_it(
    scripted, database, mode, status
):
    """`set_stand_servers` este `automatic`: pleacă singur în `autonomous`, se propune în
    `supervised`. Decid limitele, nu modelul."""
    set_mode(scripted, mode)
    long_queue(scripted)
    decision = step(scripted, ScriptedModel())
    assert decision.trigger.problem_id == STAND and decision.trigger.problem_kind == "stand_queue"
    assert (decision.kind, decision.status, decision.mode) == ("action", status, mode)
    assert decision.model == "scripted"
    [action] = decision.actions
    assert (action.status, action.autonomy) == (status, "automatic")
    assert action.action.model_dump(exclude_none=True) == {
        "kind": "set_stand_servers", "poi_id": "cafenea-tanz", "servers": 3,
    }  # fmt: skip
    assert [(item.metric, item.value) for item in decision.evidence] == [
        ("stand.wait_seconds", 1260), ("stand.servers", 2),
    ]  # fmt: skip
    commands = queued(database)
    if mode == "autonomous":
        [command] = commands
        assert (command["purpose"], command["issuer"], command["status"]) == (
            "apply", "agent", "pending",
        )  # fmt: skip
        assert command["action"] == {
            "kind": "set_stand_servers", "poi_id": "cafenea-tanz", "servers": 3,
        }  # fmt: skip
    else:
        assert commands == []
        assert actions_of(database, decision.id)[0]["command_id"] is None


@pytest.mark.parametrize("mode", ["autonomous", "supervised"])
def test_a_whole_pass_of_rule_3_at_forty_servers_notifies_and_is_proposed(scripted, database, mode):
    set_mode(scripted, mode)
    long_queue(scripted, servers=40)
    decision = step(scripted, ScriptedModel())
    assert decision.trigger.problem_id == STAND
    # O notificare așteaptă mereu acceptul omului.
    assert (decision.kind, decision.status, decision.mode) == ("action", "proposed", mode)
    [action] = decision.actions
    assert (action.status, action.autonomy) == ("proposed", "needs_acceptance")
    sent = action.action.model_dump(exclude_none=True)
    assert sent["kind"] == "notify_visitors"
    assert sent["target"] == {"kind": "zone", "id": "food-corner"}
    assert "Food Corner" in sent["message"]
    assert [(item.metric, item.value) for item in decision.evidence] == [
        ("stand.wait_seconds", 1260), ("stand.waiting", 42),
    ]  # fmt: skip
    assert queued(database) == []


def test_after_a_persons_undo_the_scripted_model_ends_with_no_action(scripted, database):
    """Omul anulează mutarea agentului; problema se agravează, dar aceeași mutare este refuzată
    30 de minute pe ceasul evenimentului, iar decizia spune că un om a anulat-o."""
    first = step(scripted, ScriptedModel())
    [command] = queued(database, first.id)
    report(scripted, command["id"], applied("2025-07-12T18:30:40Z", staff_moved=2))
    undo = scripted.post(f"/v1/events/{EVENT}/agent/decisions/{first.id}/undo")
    assert undo.status_code == 200, undo.text
    [_, inverse] = queued(database, first.id)
    report(scripted, inverse["id"], applied("2025-07-12T18:31:00Z", staff_moved=2))
    # Zece minute mai târziu coada a crescut: problema este mai gravă și declanșează din nou.
    set_clock(scripted, after(600))
    send_picture(scripted, picture(queue=400, as_of=after(600)))
    decision = step(scripted, ScriptedModel())
    assert decision.trigger.problem_id == PROBLEM
    assert (decision.kind, decision.status, decision.actions) == ("no_action", "noted", [])
    assert decision.reasoning == agent_scripted.UNDONE and decision.model == "scripted"
    # Nicio comandă nouă: doar mutarea de la început și inversa ei.
    assert len(queued(database)) == 2


def test_a_refused_move_is_not_repeated_and_nothing_is_sent(scripted, database, monkeypatch):
    """Limita pe mutare scade după ce modelul a citit documentul: mutarea de 2 este refuzată,
    iar modelul nu o repetă și nu încearcă alta."""
    model = ScriptedModel()
    answers = []
    real = model.respond

    async def respond_then_tighten(system, tools, messages):
        reply = await real(system, tools, messages)
        answers.append([call.name for call in reply.tool_calls])
        monkeypatch.setattr(config, "AGENT_MAX_STAFF_PER_MOVE", 1)
        return reply

    monkeypatch.setattr(model, "respond", respond_then_tighten)
    decision = step(scripted, model)
    assert answers == [["move_staff", "finish_decision"], ["no_action"]]
    assert (decision.kind, decision.reasoning) == ("no_action", agent_scripted.REFUSED)
    assert decision.actions == [] and queued(database) == []
