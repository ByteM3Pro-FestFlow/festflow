"""Uneltele MCP de citire: aceleași scheme ca în contract și aceleași cifre ca REST."""

import ast
import inspect
import json
import re
from uuid import uuid4

import jsonschema
import pytest

from festflow import config, mcp_server, schemas
from festflow.mcp_server import CONTRACT
from festflow.services import decisions, forecast
from tests.conftest import BACKEND, REPO
from tests.test_decisions import MOVE, NOTIFY, record, send_picture, set_clock
from tests.test_figures import EVENT, PATH, PERIMETER, Night, enter, leave, stamp
from tests.test_mcp import TOKEN, serve, with_client

# Uneltele din contract care nu au încă un serviciu în spate (vezi docs/13-mcp.md).
WITHOUT_SERVICE: set[str] = set()

# Unealta, argumentele ei și ruta REST cu parametrii care trebuie să dea același răspuns.
CASES = [
    ("get_live_occupancy", {}, "occupancy", {}),
    ("get_live_occupancy", {"event_id": EVENT, "zone_id": "arena"}, "occupancy", {"zone_id": "arena"}),
    ("get_dwell_stats", {"event_id": EVENT}, "dwell", {}),
    (
        "get_dwell_stats",
        {"evening": "2025-07-12", "zone_id": "beraria", "audience": "ticket"},
        "dwell",
        {"evening": "2025-07-12", "zone_id": "beraria", "audience": "ticket"},
    ),
    ("get_visitor_split", {}, "visitor-split", {}),
    ("get_visitor_split", {"evening": "2025-07-12"}, "visitor-split", {"evening": "2025-07-12"}),
    ("get_arrival_forecast", {}, "arrivals", {}),
    ("get_artist_forecast", {}, "forecast", {}),
    ("get_artist_forecast", {"artist_id": "nav"}, "forecast", {"artist_id": "nav"}),
    ("get_data_quality", {}, "data-quality", {}),
    ("get_data_quality", {"event_id": EVENT}, "data-quality", {}),
]


@pytest.fixture
def evening(api, monkeypatch):
    """O seară mică: 12 cu bilet în arenă, 4 pe promenadă, câțiva la berărie."""
    night = Night(api, monkeypatch)
    night.now("23:00")
    for device in night.phones(12, ticket=True):
        body = {"favorite_artist_ids": ["nav"]}
        api.put(f"/v1/devices/{device}/events/{EVENT}/preferences", json=body).raise_for_status()
        night.send(device, enter(PERIMETER, "20:00"), enter("arena", "20:15"))
    night.phones(11, enter(PERIMETER, "19:30"), enter("beraria", "19:40"), leave("beraria", "21:10"))
    night.phones(4, enter(PERIMETER, "21:00"))
    monkeypatch.setattr(config, "MCP_TOKEN", TOKEN)
    with serve() as url:
        yield night, url


def call(url, name, arguments):
    return with_client(url, lambda client: client.call_tool(name, arguments))


@pytest.mark.parametrize(("name", "arguments", "route", "params"), CASES)
def test_tool_returns_what_rest_returns(evening, name, arguments, route, params):
    night, url = evening
    result = call(url, name, arguments)
    assert not result.is_error, result.content
    assert result.structured_content == night.get(f"{PATH}/{route}", **params)


def test_the_evening_has_visible_figures(evening):
    # Altfel egalitatea de mai sus ar compara doar cifre ascunse.
    _, url = evening
    data = call(url, "get_live_occupancy", {}).structured_content
    assert data["inside"]["total"]["hidden"] is False


def test_data_quality_is_not_empty(evening):
    # Altfel egalitatea de mai sus ar compara doar un răspuns fără evenimente.
    _, url = evening
    data = call(url, "get_data_quality", {}).structured_content
    # Ultimul eveniment al serii este ieșirea din berărie de la 21:10: 1 h 50 min până la 23:00.
    assert (data["last_event_at"], data["freshness_seconds"]) == (stamp("21:10"), 6600)
    # Toți au tăcut de mai mult de 30 de minute, deci nimeni nu mai este socotit înăuntru.
    assert data["sample"] == {
        "active_devices": {"hidden": False, "value": 0},
        "devices_inside": {"hidden": False, "value": 0},
    }
    assert data["min_group_size"] == 10
    assert "device_id" not in json.dumps(data)


def test_data_quality_without_events(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("23:00")
    monkeypatch.setattr(config, "MCP_TOKEN", TOKEN)
    with serve() as url:
        result = call(url, "get_data_quality", {})
    assert not result.is_error, result.content
    data = result.structured_content
    assert data == night.get(f"{PATH}/data-quality")
    assert "last_event_at" not in data and "freshness_seconds" not in data
    assert {scale["basis"] for scale in data["scaling"]} == {"none"}


@pytest.mark.parametrize("name", ["get_live_occupancy", "get_data_quality"])
def test_unknown_event_is_a_tool_error(evening, name):
    _, url = evening
    result = call(url, name, {"event_id": "nu-exista"})
    assert result.is_error
    assert "Evenimentul nu există." in result.content[0].text


def test_arguments_outside_the_contract_are_refused(evening):
    _, url = evening
    assert call(url, "get_dwell_stats", {"audience": "toti"}).is_error


def test_registered_tools_are_the_contract(api, monkeypatch):
    monkeypatch.setattr(config, "MCP_TOKEN", TOKEN)
    with serve() as url:
        tools = with_client(url, lambda client: client.list_tools()).tools
    registered = {tool.name: tool for tool in tools if tool.name not in WITHOUT_SERVICE}
    assert set(registered) == set(CONTRACT) - WITHOUT_SERVICE
    for name, tool in registered.items():
        spec = CONTRACT[name]
        assert tool.title == spec["title"]
        assert tool.description == spec["description"]
        assert tool.input_schema == spec["inputSchema"]
        assert tool.output_schema == spec["outputSchema"]
        assert tool.annotations.model_dump(by_alias=True, exclude_none=True) == spec["annotations"]


def test_the_copy_of_the_contract_is_current():
    original = json.loads((REPO / "contracts/mcp/tools.json").read_text())
    assert {tool["name"]: tool for tool in original["tools"]} == CONTRACT


# --- Agentul de operațiuni: cele șapte citiri ale paginii de supraveghere ---

AGENT_TOOLS = [
    "get_operations",
    "get_gate_staffing",
    "get_situation",
    "list_decisions",
    "get_decision",
    "get_agent_state",
    "list_policies",
]
# Funcțiile de serviciu care scriu sau trimit ceva: niciuna nu are voie să apară în MCP.
WRITES = {
    "accept", "reject", "undo", "record", "set_mode", "add_policy", "delete_policy", "enqueue",
    "pause", "resume", "tick", "tick_quietly", "store", "report", "reset", "note_decision",
}  # fmt: skip
# Chei care ar numi sau ar deosebi o persoană: vizitator, telefon sau angajat.
PERSONAL = re.compile(
    r"(staff|device|person|visitor|user|employee|member|phone|ticket)_?ids?$"
    r"|^(first|last|full|given|family)_?name$|^(email|phone|msisdn|token)$"
)


@pytest.fixture
def supervised(api, monkeypatch):
    """Ceasul oprit la START, tabloul de vârf, două decizii, o regulă și modul `supervised`."""
    set_clock(api)
    send_picture(api)
    first = record(api, MOVE)
    record(api, NOTIFY)
    assert api.post(f"/v1/events/{EVENT}/agent/decisions/{first['id']}/reject").status_code == 200
    rule = {"text": "Nu muta angajați de la Poarta Arenei."}
    assert api.post(f"{PATH}/agent/policies", json=rule).status_code == 201
    assert api.put(f"{PATH}/agent/mode", json={"mode": "supervised"}).status_code == 200
    monkeypatch.setattr(config, "MCP_TOKEN", TOKEN)
    with serve() as url:
        yield api, url, first["id"]


def rest(api, path, **params):
    response = api.get(f"{PATH}/{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def agent_cases(decision_id):
    """Unealta, argumentele ei și ruta REST cu parametrii care trebuie să dea același răspuns."""
    return [
        ("get_operations", {}, "operations", {}),
        ("get_operations", {"event_id": EVENT}, "operations", {}),
        ("get_gate_staffing", {}, "gate-staffing", {}),
        ("get_situation", {}, "situation", {}),
        ("list_decisions", {}, "agent/decisions", {}),
        ("list_decisions", {"status": "rejected"}, "agent/decisions", {"status": "rejected"}),
        ("list_decisions", {"status": "proposed", "limit": 1}, "agent/decisions",
         {"status": "proposed", "limit": 1}),
        ("list_decisions", {"limit": 200}, "agent/decisions", {"limit": 200}),
        ("get_decision", {"decision_id": decision_id}, f"agent/decisions/{decision_id}", {}),
        ("get_decision", {"decision_id": decision_id.upper(), "event_id": EVENT},
         f"agent/decisions/{decision_id}", {}),
        ("get_agent_state", {}, "agent/mode", {}),
        ("list_policies", {"event_id": EVENT}, "agent/policies", {}),
    ]  # fmt: skip


def output_validator(name):
    return jsonschema.Draft202012Validator(CONTRACT[name]["outputSchema"])


def keys(value, found=None):
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, item in value.items():
            found.add(key)
            keys(item, found)
    elif isinstance(value, list):
        for item in value:
            keys(item, found)
    return found


def test_agent_tools_return_what_rest_returns(supervised):
    api, url, decision_id = supervised
    for name, arguments, route, params in agent_cases(decision_id):
        result = call(url, name, arguments)
        assert not result.is_error, (name, result.content)
        assert result.structured_content == rest(api, route, **params), (name, arguments)
        assert not list(output_validator(name).iter_errors(result.structured_content)), name


def test_the_seeded_state_is_not_empty(supervised):
    # Altfel egalitatea de mai sus ar compara doar răspunsuri goale.
    _, url, decision_id = supervised
    content = {
        name: call(url, name, {}).structured_content
        for name in AGENT_TOOLS
        if name != "get_decision"
    }
    assert content["get_operations"]["status"] == "ok" and content["get_operations"]["gates"]
    assert content["get_gate_staffing"]["operations_status"] == "ok"
    assert content["get_situation"]["problems"]
    listed = content["list_decisions"]["decisions"]
    assert len(listed) == 2 and {item["status"] for item in listed} == {"rejected", "proposed"}
    assert content["get_agent_state"]["mode"] == "supervised"
    [policy] = content["list_policies"]["policies"]
    assert policy["text"] == "Nu muta angajați de la Poarta Arenei."
    decision = call(url, "get_decision", {"decision_id": decision_id}).structured_content
    assert decision["id"] == decision_id and decision["evidence"] and decision["actions"]


def test_list_decisions_has_the_rest_default_limit(supervised, monkeypatch):
    _, url, _ = supervised
    monkeypatch.setattr(decisions, "DEFAULT_LIMIT", 1)
    assert len(call(url, "list_decisions", {}).structured_content["decisions"]) == 1


def test_nothing_in_the_agent_tools_names_a_person(supervised):
    _, url, decision_id = supervised
    for name in AGENT_TOOLS:
        arguments = {"decision_id": decision_id} if name == "get_decision" else {}
        found = keys(call(url, name, arguments).structured_content)
        assert not {key for key in found if PERSONAL.search(key)}, name


def test_a_hidden_arrival_figure_stays_hidden(supervised, monkeypatch):
    # 12 telefoane pe drum, împărțite între cele două intrări în complex: sub 10 la fiecare.
    api, url, _ = supervised
    real = forecast.get_arrivals

    async def few(engine, event_id, evening=None):
        answer = await real(engine, event_id, evening)
        estimate = schemas.Estimate(hidden=False, people=60, devices=12)
        return answer.model_copy(update={"next_15m": estimate})

    monkeypatch.setattr(forecast, "get_arrivals", few)
    data = call(url, "get_gate_staffing", {}).structured_content
    assert data == rest(api, "gate-staffing")
    arriving = [gate["arriving_15m"] for gate in data["gates"] if "arriving_15m" in gate]
    assert arriving and all(figure == {"hidden": True} for figure in arriving)


@pytest.mark.parametrize("name", AGENT_TOOLS)
def test_an_unknown_event_is_a_tool_error_for_the_agent_tools(supervised, name):
    _, url, decision_id = supervised
    arguments = {"event_id": "nu-exista"}
    if name == "get_decision":
        arguments["decision_id"] = decision_id
    result = call(url, name, arguments)
    assert result.is_error and result.structured_content is None
    assert "Evenimentul nu există." in result.content[0].text
    assert "Traceback" not in result.content[0].text


def test_an_unknown_decision_is_a_tool_error_with_the_rest_message(supervised):
    api, url, _ = supervised
    missing = str(uuid4())
    expected = api.get(f"{PATH}/agent/decisions/{missing}").json()["message"]
    result = call(url, "get_decision", {"decision_id": missing})
    assert result.is_error and expected == "Decizia nu există."
    assert expected in result.content[0].text


@pytest.mark.parametrize(
    ("name", "arguments", "route"),
    [
        ("list_decisions", {"status": "ceva"}, f"{PATH}/agent/decisions?status=ceva"),
        ("list_decisions", {"limit": 0}, f"{PATH}/agent/decisions?limit=0"),
        ("list_decisions", {"limit": 201}, f"{PATH}/agent/decisions?limit=201"),
        ("list_decisions", {"limit": "x"}, f"{PATH}/agent/decisions?limit=x"),
        ("get_decision", {"decision_id": "nu-e-uuid"}, f"{PATH}/agent/decisions/nu-e-uuid"),
        ("get_operations", {"event_id": "Nu-Este-Slug"}, "/v1/events/Nu-Este-Slug/operations"),
    ],
)
def test_a_bad_argument_is_a_tool_error_with_the_rest_message(supervised, name, arguments, route):
    api, url, _ = supervised
    response = api.get(route)
    assert response.status_code == 404
    result = call(url, name, arguments)
    assert result.is_error and result.structured_content is None
    assert response.json()["message"] in result.content[0].text


def test_all_fourteen_contract_tools_are_registered_and_read_only(api, monkeypatch):
    monkeypatch.setattr(config, "MCP_TOKEN", TOKEN)
    with serve() as url:
        tools = with_client(url, lambda client: client.list_tools()).tools
    assert len(CONTRACT) == 14
    assert sorted(tool.name for tool in tools) == sorted(CONTRACT)
    assert set(AGENT_TOOLS) <= set(CONTRACT)
    assert all(tool.annotations.read_only_hint is True for tool in tools)


def test_the_copy_of_the_contract_is_byte_identical():
    original = (REPO / "contracts/mcp/tools.json").read_bytes()
    assert (BACKEND / "festflow/mcp_tools.json").read_bytes() == original


def service_calls():
    """Ce funcții de serviciu numește `mcp_server.py`: `modul.funcție`, din arborele lui."""
    tree = ast.parse(inspect.getsource(mcp_server))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("festflow.services"):
            modules |= {alias.asname or alias.name for alias in node.names}
        if isinstance(node, ast.Import):
            modules |= {
                alias.asname or alias.name for alias in node.names
                if alias.name.startswith("festflow.services")
            }  # fmt: skip
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id in modules:
                found.add((node.value.id, node.attr))
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    return modules, found, names


def test_no_write_path_is_reachable_from_mcp():
    modules, found, names = service_calls()
    assert {"decisions", "agent_state", "operations", "situation", "gate_staffing"} <= modules
    assert not {function for _, function in found} & WRITES, found
    # Nici prin alt nume: niciun identificator din fișier nu este o funcție care scrie.
    assert not names & WRITES
    assert "getattr" not in names
    # Cele șapte unelte noi cheamă exact funcțiile rutelor REST.
    assert {
        ("operations", "get_operations"), ("gate_staffing", "get_gate_staffing"),
        ("situation", "evaluate"), ("decisions", "list_decisions"),
        ("decisions", "get_decision"), ("agent_state", "get"), ("agent_state", "list_policies"),
    } <= found  # fmt: skip


def test_rest_and_mcp_call_the_same_decision_readers():
    from festflow.api import agent as agent_routes

    source = inspect.getsource(agent_routes)
    assert "decisions.list_decisions(" in source and "decisions.get_decision(" in source
