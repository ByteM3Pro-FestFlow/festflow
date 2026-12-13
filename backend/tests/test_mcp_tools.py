"""Uneltele MCP de citire: aceleași scheme ca în contract și aceleași cifre ca REST."""

import json

import pytest

from festflow import config
from festflow.mcp_server import CONTRACT
from tests.conftest import REPO
from tests.test_figures import EVENT, PATH, PERIMETER, Night, enter, leave, stamp
from tests.test_mcp import TOKEN, serve, with_client

# Uneltele din contract care nu au încă un serviciu în spate (vezi docs/13-mcp.md).
# Uneltele agentului de operațiuni sunt în contract, dar serviciile lor intră pe rând.
WITHOUT_SERVICE = {
    "get_operations",
    "get_gate_staffing",
    "get_situation",
    "list_decisions",
    "get_decision",
    "get_agent_state",
    "list_policies",
}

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
