"""Uneltele agentului (`festflow.services.agent_tools`): schemele, `to_action`, `to_terminal`, promptul.

Totul este pur: nicio bază, niciun model.
"""

import hashlib
import json
import re
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from festflow import schemas
from festflow.services import agent_tools
from festflow.services.agent_tools import TOOLS, ToolError, to_action, to_terminal
from test_agent_triggers import assert_pure

MODULE = Path(__file__).parents[1] / "festflow" / "services" / "agent_tools.py"
ACTION = TypeAdapter(schemas.Action)

# Amprenta textului din secțiunea 9 a proiectului (A8-design), luat octet cu octet: rândurile
# blocului de cod fără cele patru spații de la început, unite cu „\n”, fără „\n” la sfârșit.
PROMPT_SHA256 = "7032b1374dd809fa27d3f6b9d3b0c6452db425a172a2154da7381214e6a291d4"
PROMPT_LENGTH = 3006

FORBIDDEN_KEYWORDS = {
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength",
    "maxLength", "pattern", "minItems", "maxItems", "uniqueItems", "format",
}  # fmt: skip


def walk(schema, path="$"):
    yield path, schema
    if isinstance(schema, dict):
        for key, value in schema.items():
            yield from walk(value, f"{path}.{key}")
    elif isinstance(schema, list):
        for index, value in enumerate(schema):
            yield from walk(value, f"{path}[{index}]")


# --- Schemele ---


def test_twelve_tools_with_the_designs_names():
    assert [tool["name"] for tool in TOOLS] == [
        "move_staff", "set_gate_lanes", "set_gate_open", "set_stand_servers", "set_stand_open",
        "set_zone_closed", "set_path_closed", "notify_visitors", "set_dispatcher",
        "finish_decision", "no_action", "ask_human",
    ]  # fmt: skip
    assert agent_tools.TERMINAL_TOOLS == {"finish_decision", "no_action", "ask_human"}
    assert len(agent_tools.ACTION_TOOLS) == 9


def test_release_staff_is_not_a_tool():
    assert "release_staff" not in agent_tools.TOOL_NAMES
    with pytest.raises(ToolError):
        to_action("release_staff", {"command_id": "0b9d7a3e-4c1f-4e2a-9f3b-2d5e6a7b8c9d"})


@pytest.mark.parametrize("tool", TOOLS, ids=[tool["name"] for tool in TOOLS])
def test_every_schema_is_strict_compatible(tool):
    assert set(tool) == {"name", "description", "strict", "input_schema"}
    assert tool["strict"] is True
    assert tool["description"].strip()
    for path, node in walk(tool["input_schema"]):
        if not isinstance(node, dict):
            continue
        assert not FORBIDDEN_KEYWORDS & set(node), path
        if node.get("type") == "object":
            assert node["additionalProperties"] is False, path
            assert sorted(node["required"]) == sorted(node["properties"]), path
        if path.endswith(".properties"):
            for name, field in node.items():
                assert field.get("description", "").strip(), f"{path}.{name}"


def test_optional_values_are_unions_with_null():
    properties = {tool["name"]: tool["input_schema"]["properties"] for tool in TOOLS}
    for tool, name in [
        ("move_staff", "from_kind"), ("move_staff", "from_id"),
        ("notify_visitors", "suggest_kind"), ("notify_visitors", "suggest_id"),
    ]:  # fmt: skip
        assert {"type": "null"} in properties[tool][name]["anyOf"]
    assert properties["move_staff"]["role"]["enum"] == ["gate", "security", "medical"]
    assert properties["move_staff"]["to_kind"]["enum"] == ["gate", "zone", "path", "incident"]
    assert properties["move_staff"]["from_kind"]["anyOf"][0]["enum"] == ["gate", "zone", "path"]
    assert properties["notify_visitors"]["target_kind"]["enum"] == ["zone", "gate", "poi"]


def test_tools_are_byte_stable_and_serialisable():
    first = json.dumps(TOOLS, ensure_ascii=False, sort_keys=True)
    assert json.dumps(agent_tools.TOOLS, ensure_ascii=False, sort_keys=True) == first


# --- to_action: fiecare dintre cele nouă feluri ---

MOVE = {
    "role": "gate", "count": 2, "to_kind": "gate", "to_id": "poarta-vest", "from_kind": None,
    "from_id": None,
}  # fmt: skip
NOTIFY = {
    "target_kind": "gate", "target_id": "poarta-vest", "suggest_kind": "gate",
    "suggest_id": "poarta-est", "message": "Poarta Est are coadă mai mică. Vă rugăm folosiți-o.",
}  # fmt: skip

BUILDS = [
    ("move_staff", MOVE,
     {"kind": "move_staff", "role": "gate", "count": 2, "to": {"kind": "gate", "id": "poarta-vest"}}),
    ("move_staff", {**MOVE, "role": "medical", "to_kind": "incident", "to_id": "incident-3",
                    "from_kind": "path", "from_id": "j-sud--j-arena"},
     {"kind": "move_staff", "role": "medical", "count": 2,
      "to": {"kind": "incident", "id": "incident-3"},
      "from": {"kind": "path", "id": "j-sud--j-arena"}}),
    ("set_gate_lanes", {"gate_id": "poarta-vest", "lanes": 6},
     {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 6}),
    ("set_gate_open", {"gate_id": "poarta-est", "open": False},
     {"kind": "set_gate_open", "gate_id": "poarta-est", "open": False}),
    ("set_stand_servers", {"poi_id": "cafenea-tanz", "servers": 3},
     {"kind": "set_stand_servers", "poi_id": "cafenea-tanz", "servers": 3}),
    ("set_stand_open", {"poi_id": "cafenea-tanz", "open": True},
     {"kind": "set_stand_open", "poi_id": "cafenea-tanz", "open": True}),
    ("set_zone_closed", {"zone_id": "arena", "closed": True},
     {"kind": "set_zone_closed", "zone_id": "arena", "closed": True}),
    ("set_path_closed", {"path_id": "j-sud--j-arena", "closed": False},
     {"kind": "set_path_closed", "path_id": "j-sud--j-arena", "closed": False}),
    ("notify_visitors", NOTIFY,
     {"kind": "notify_visitors", "target": {"kind": "gate", "id": "poarta-vest"},
      "suggest": {"kind": "gate", "id": "poarta-est"}, "message": NOTIFY["message"]}),
    ("notify_visitors", {**NOTIFY, "suggest_kind": None, "suggest_id": None},
     {"kind": "notify_visitors", "target": {"kind": "gate", "id": "poarta-vest"},
      "message": NOTIFY["message"]}),
    ("set_dispatcher", {"enabled": False}, {"kind": "set_dispatcher", "enabled": False}),
]


@pytest.mark.parametrize(("name", "arguments", "expected"), BUILDS,
                         ids=[f"{case[0]}-{index}" for index, case in enumerate(BUILDS)])
def test_to_action_builds_the_contract_action(name, arguments, expected):
    action = to_action(name, arguments)
    assert action.kind == name
    assert action.model_dump(mode="json", by_alias=True, exclude_none=True) == expected
    # Aceeași acțiune trece și prin uniunea din contract.
    assert ACTION.validate_python(expected) == action


REJECTS = [
    # Valori în afara limitelor contractului.
    ("count zero", "move_staff", {**MOVE, "count": 0}, "`count` trebuie să fie cel puțin 1"),
    ("count peste 20", "move_staff", {**MOVE, "count": 21}, "`count` trebuie să fie cel mult 20"),
    ("count ca text", "move_staff", {**MOVE, "count": "2"}, "`count` trebuie să fie un număr întreg"),
    ("count ca logic", "move_staff", {**MOVE, "count": True}, "`count` trebuie să fie un număr întreg"),
    ("count fals", "move_staff", {**MOVE, "count": False}, "`count` trebuie să fie un număr întreg"),
    ("count null", "move_staff", {**MOVE, "count": None}, "`count` trebuie să fie un număr întreg"),
    ("count cu zecimale", "move_staff", {**MOVE, "count": 1.5},
     "`count` trebuie să fie un număr întreg"),
    ("count uriaș", "move_staff", {**MOVE, "count": 1e30}, "`count` trebuie să fie un număr întreg"),
    ("count nan", "move_staff", {**MOVE, "count": float("nan")},
     "`count` trebuie să fie un număr întreg"),
    ("count 21.0", "move_staff", {**MOVE, "count": 21.0}, "`count` trebuie să fie cel mult 20"),
    ("lanes ca text", "set_gate_lanes", {"gate_id": "poarta-vest", "lanes": "6"},
     "`lanes` trebuie să fie un număr întreg"),
    ("servers cu zecimale", "set_stand_servers", {"poi_id": "cafenea-tanz", "servers": 2.5},
     "`servers` trebuie să fie un număr întreg"),
    ("rol necunoscut", "move_staff", {**MOVE, "role": "bar"},
     "`role` trebuie să fie una dintre: 'gate', 'security' sau 'medical'"),
    ("lanes zero", "set_gate_lanes", {"gate_id": "poarta-vest", "lanes": 0}, "cel puțin 1"),
    ("lanes peste 40", "set_gate_lanes", {"gate_id": "poarta-vest", "lanes": 41}, "cel mult 40"),
    ("servers zero", "set_stand_servers", {"poi_id": "cafenea-tanz", "servers": 0}, "cel puțin 1"),
    ("servers peste 40", "set_stand_servers", {"poi_id": "cafenea-tanz", "servers": 41}, "cel mult 40"),
    ("open ca text", "set_gate_open", {"gate_id": "poarta-vest", "open": "false"}, "true sau false"),
    ("closed ca număr", "set_zone_closed", {"zone_id": "arena", "closed": 1}, "true sau false"),
    ("enabled lipsă", "set_dispatcher", {}, "lipsesc `enabled`"),
    # Id-uri care nu au forma din contract.
    ("id cu majuscule", "move_staff", {**MOVE, "to_id": "Poarta-Vest"}, "`to_id` nu are forma"),
    ("id cu spațiu", "set_gate_lanes", {"gate_id": "poarta vest", "lanes": 3}, "`gate_id` nu are forma"),
    ("id gol", "set_stand_open", {"poi_id": "", "open": True}, "`poi_id` nu are forma"),
    ("id prea lung", "set_zone_closed", {"zone_id": "a" * 65, "closed": True}, "`zone_id`"),
    ("alee fără --", "set_path_closed", {"path_id": "j-sud", "closed": True}, "`path_id` nu are forma"),
    ("from cu formă greșită", "move_staff",
     {**MOVE, "from_kind": "zone", "from_id": "Arena!"}, "`from_id` nu are forma"),
    ("sugestie cu formă greșită", "notify_visitors", {**NOTIFY, "suggest_id": "x y"},
     "`suggest_id` nu are forma"),
    # Locuri pe care unealta nu le primește.
    ("mutare spre un stand", "move_staff", {**MOVE, "to_kind": "poi"}, "`to_kind`"),
    ("mutare de la un incident", "move_staff",
     {**MOVE, "from_kind": "incident", "from_id": "incident-3"}, "`from_kind`"),
    ("doar from_kind", "move_staff", {**MOVE, "from_kind": "gate"}, "amândouă"),
    ("doar from_id", "move_staff", {**MOVE, "from_id": "poarta-est"}, "amândouă"),
    ("notificare spre o alee", "notify_visitors",
     {**NOTIFY, "target_kind": "path", "target_id": "j-sud--j-arena"}, "`target_kind`"),
    ("doar suggest_kind", "notify_visitors", {**NOTIFY, "suggest_id": None}, "amândouă"),
    # Textul notificării.
    ("mesaj de 181 de caractere", "notify_visitors", {**NOTIFY, "message": "a" * 181},
     "are 181 de caractere, iar limita este 180"),
    ("mesaj gol", "notify_visitors", {**NOTIFY, "message": "  "}, "nu poate fi gol"),
    ("mesaj cu caracter nul", "notify_visitors", {**NOTIFY, "message": "a\x00b"},
     "`message` conține un caracter nepermis"),
    # Forma intrării.
    ("câmp în plus", "set_dispatcher", {"enabled": True, "force": True}, "`force`"),
    ("intrare care nu este obiect", "set_dispatcher", ["enabled"], "obiect"),
    ("unealtă necunoscută", "delete_everything", {}, "nu este o acțiune"),
    ("unealtă care încheie", "no_action", {"reasoning": "x", "evidence": []}, "nu este o acțiune"),
]


@pytest.mark.parametrize(("name", "arguments", "fragment"), [case[1:] for case in REJECTS],
                         ids=[case[0] for case in REJECTS])
def test_to_action_rejects_with_a_tool_error(name, arguments, fragment):
    with pytest.raises(ToolError) as caught:
        to_action(name, arguments)
    assert fragment in caught.value.message
    assert str(caught.value) == caught.value.message
    # Orice refuz începe la fel, o singură dată.
    assert caught.value.message.startswith("Unealta a fost refuzată: ")
    assert caught.value.message.count("refuzată") == 1


@pytest.mark.parametrize(
    ("name", "arguments", "field", "value"),
    [
        ("move_staff", {**MOVE, "count": 2.0}, "count", 2),
        ("move_staff", {**MOVE, "count": 20.0}, "count", 20),
        ("set_gate_lanes", {"gate_id": "poarta-vest", "lanes": 6.0}, "lanes", 6),
        ("set_stand_servers", {"poi_id": "cafenea-tanz", "servers": 3.0}, "servers", 3),
    ],
)
def test_an_integer_valued_float_is_the_integer(name, arguments, field, value):
    # În JSON Schema, 2.0 este un întreg; contractul îl primește la fel, deci și unealta.
    action = to_action(name, arguments)
    assert getattr(action, field) == value and type(getattr(action, field)) is int
    assert action.model_dump(mode="json")[field] == value


def test_a_message_at_the_limit_passes():
    assert to_action("notify_visitors", {**NOTIFY, "message": "ă" * 180}).message == "ă" * 180


@pytest.mark.parametrize(
    ("number", "text"),
    [(0, "0 chei"), (1, "1 cheie"), (2, "2 chei"), (7, "7 chei"), (19, "19 chei"),
     (20, "20 de chei"), (50, "50 de chei"), (100, "100 de chei"), (101, "101 chei"),
     (119, "119 chei"), (120, "120 de chei"), (200, "200 de chei"), (1001, "1001 chei"),
     (1020, "1020 de chei")],
)
def test_numbers_take_de_where_romanian_needs_it(number, text):
    assert agent_tools.count(number, "cheie", "chei") == text


def test_tool_descriptions_say_decision():
    descriptions = " ".join(tool["description"] for tool in TOOLS)
    assert "hotărâr" not in descriptions
    [ask] = [tool for tool in TOOLS if tool["name"] == "ask_human"]
    assert "doar când decizia depinde" in ask["description"]


def test_tool_errors_are_romanian_and_carry_no_validation_dump():
    with pytest.raises(ToolError) as caught:
        to_action("move_staff", {**MOVE, "count": 0, "to_id": "X"})
    message = caught.value.message
    assert message.startswith("Unealta a fost refuzată: ")
    assert "`count` trebuie să fie cel puțin 1" in message and "`to_id` nu are forma" in message
    assert "pydantic" not in message.lower() and "validation" not in message.lower()


# --- to_terminal ---

FACTS = {"gate.queue@gate:poarta-vest", "gate.gap@gate:poarta-vest", "arrivals.next_15m"}


def test_finish_decision():
    terminal = to_terminal(
        "finish_decision",
        {"summary": "Mut 2 angajați la Poarta Vest", "reasoning": "Coada crește.",
         "evidence": ["gate.gap@gate:poarta-vest", "gate.queue@gate:poarta-vest",
                      "gate.gap@gate:poarta-vest"]},
        FACTS,
    )
    assert terminal.kind == "finish_decision"
    assert terminal.summary == "Mut 2 angajați la Poarta Vest"
    # Ordinea modelului, fără repetări.
    assert terminal.evidence == ("gate.gap@gate:poarta-vest", "gate.queue@gate:poarta-vest")
    assert terminal.question is None


def test_no_action_with_empty_evidence_and_ask_human():
    assert to_terminal("no_action", {"reasoning": "Totul e bine.", "evidence": []}, FACTS).evidence == ()
    asked = to_terminal(
        "ask_human",
        {"question": "Poarta Est se poate redeschide?", "reasoning": "Nu se vede în document.",
         "evidence": ["arrivals.next_15m"]},
        FACTS,
    )
    assert (asked.kind, asked.question, asked.summary) == (
        "ask_human", "Poarta Est se poate redeschide?", None)


@pytest.mark.parametrize(
    ("name", "arguments", "fragment"),
    [
        ("finish_decision", {"summary": "a" * 201, "reasoning": "x", "evidence": []},
         "`summary` are 201 caractere, iar limita este 200"),
        ("finish_decision", {"summary": "x", "reasoning": "a" * 1001, "evidence": []},
         "`reasoning` are 1001 caractere, iar limita este 1000"),
        ("ask_human", {"question": "a" * 301, "reasoning": "x", "evidence": []},
         "`question` are 301 caractere, iar limita este 300"),
        ("no_action", {"reasoning": "", "evidence": []}, "`reasoning` nu poate fi gol"),
        ("finish_decision", {"summary": " ", "reasoning": "x", "evidence": []}, "`summary` nu poate"),
        ("no_action", {"reasoning": "x", "evidence": [f"k{i}" for i in range(7)]},
         "`evidence` are 7 chei, iar limita este 6"),
        ("no_action", {"reasoning": "x", "evidence": [f"k{i}" for i in range(50)]},
         "`evidence` are 50 de chei, iar limita este 6"),
        ("finish_decision", {"summary": "a" * 220, "reasoning": "x", "evidence": []},
         "`summary` are 220 de caractere, iar limita este 200"),
        ("no_action", {"reasoning": "x", "evidence": "gate.queue@gate:poarta-vest"}, "listă"),
        ("no_action", {"reasoning": "x", "evidence": [3]}, "listă"),
        ("no_action", {"reasoning": 3, "evidence": []}, "trebuie să fie un text"),
        ("no_action", {"reasoning": "x"}, "lipsesc `evidence`"),
        ("no_action", {"reasoning": "x", "evidence": [], "summary": "y"}, "`summary`"),
        ("move_staff", MOVE, "nu încheie decizia"),
    ],
)
def test_to_terminal_rejects(name, arguments, fragment):
    with pytest.raises(ToolError) as caught:
        to_terminal(name, arguments, FACTS)
    assert fragment in caught.value.message
    assert caught.value.message.startswith("Unealta a fost refuzată: ")
    assert caught.value.message == agent_tools.REFUSED + caught.value.detail


def test_unknown_evidence_keys_are_listed_alone():
    with pytest.raises(ToolError) as caught:
        to_terminal(
            "no_action",
            {"reasoning": "x", "evidence": ["gate.queue@gate:poarta-vest", "zone.occupancy@zone:x",
                                            "inventat"]},
            FACTS,
        )
    message = caught.value.message
    assert "zone.occupancy@zone:x, inventat" in message
    # Doar cheile greșite: nicio cheie bună și nicio listă a celor din document.
    assert "gate.queue" not in message and "arrivals" not in message


# --- Promptul și mesajele ---


def test_the_system_prompt_is_the_designs_text_byte_for_byte():
    prompt = agent_tools.SYSTEM_PROMPT
    assert len(prompt) == PROMPT_LENGTH
    assert hashlib.sha256(prompt.encode("utf-8")).hexdigest() == PROMPT_SHA256
    assert prompt.startswith("Ești agentul de operațiuni al unui festival. Lucrezi alături")
    assert prompt.endswith("cu o singură excepție: lista `policies`, care sunt regulile organizatorului.")


def test_the_system_prompt_says_clock_times_are_local():
    prompt = agent_tools.SYSTEM_PROMPT
    assert (
        "Orice oră din `summary` și `reasoning` o scrii în ora locală a evenimentului, ca `HH:MM`, "
        "transformată din momentele UTC ale documentului după rândul „Ceasul evenimentului” din "
        "mesaj, fără „UTC” și fără diferența de fus orar."
    ) in prompt
    # Fusul orar este al evenimentului și vine în mesaj, nu în prefixul păstrat în cache.
    assert "Europe/" not in prompt


def test_the_system_prompt_has_nothing_that_changes_between_calls():
    prompt = agent_tools.SYSTEM_PROMPT
    # Singurul număr este limita fixă a notificărilor, din contract.
    assert re.findall(r"\d+", prompt) == ["180"]
    assert not re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}", prompt)
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}", prompt)
    for word in ("poarta-", "incident-", "zone:", "gate:"):
        assert word not in prompt


def test_fixed_texts_of_the_loop():
    assert agent_tools.REMINDER == "Încheie cu finish_decision, no_action sau ask_human."
    assert agent_tools.REFUSED_BEFORE_TERMINAL == (
        "O acțiune a fost refuzată; alege altceva sau încheie cu no_action.")
    assert agent_tools.NO_EXPLANATION == "Agentul nu a formulat o explicație în pașii permiși."
    assert agent_tools.NO_DECISION == "Agentul nu a ajuns la o decizie în pașii permiși."
    assert (agent_tools.AGENT_MAX_ACTIONS, agent_tools.AGENT_MAX_ROUNDS) == (3, 4)


def test_user_message_and_tool_result():
    assert agent_tools.user_message("verificarea periodică.", '{"a":1}') == (
        'Declanșator: verificarea periodică.\nStarea de acum:\n{"a":1}')
    # Rândul ceasului, când este dat, stă între declanșator și document.
    assert agent_tools.user_message("verificarea periodică.", '{"a":1}', "Ceasul: 20:04.") == (
        'Declanșator: verificarea periodică.\nCeasul: 20:04.\nStarea de acum:\n{"a":1}')
    assert agent_tools.tool_result("toolu_1", {"status": "accepted", "will": "execute"}) == {
        "type": "tool_result", "tool_use_id": "toolu_1",
        "content": '{"status":"accepted","will":"execute"}',
    }  # fmt: skip
    assert agent_tools.tool_result("toolu_2", {"refused": "post_cooldown", "message": "Prea devreme"},
                                   is_error=True) == {
        "type": "tool_result", "tool_use_id": "toolu_2",
        "content": '{"message":"Prea devreme","refused":"post_cooldown"}', "is_error": True,
    }  # fmt: skip


def test_the_module_is_pure():
    assert_pure(MODULE, set())
