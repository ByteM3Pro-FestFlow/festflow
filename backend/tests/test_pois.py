"""Punctele de interes (`GET /pois` și unealta MCP `get_pois`): elementele `poi` din hartă, neschimbate.

Testele fără `api` nu ating baza de date; celelalte cer PostgreSQL, ca restul suitei.
"""

import json

import pytest
from fastapi.testclient import TestClient

from festflow import config
from festflow.mcp_server import CONTRACT
from festflow.services import content
from tests.conftest import REPO, TOKEN
from tests.test_mcp import serve, with_client
from tests.test_mcp import TOKEN as MCP_TOKEN

EVENT = "beach-please-2025"
PATH = f"/v1/events/{EVENT}/pois"
PERIMETER = "perimetru"
# O zonă cu puncte, dar fără toalete: `category=toilet` împreună cu ea nu găsește nimic.
NO_MATCH_ZONE = "beraria"
EMPTY ={"type": "FeatureCollection", "features": []}


def map_pois():
    """Elementele `poi` din harta originală, în ordinea ei."""
    demo_map = json.loads((REPO / "map/demo-map.geojson").read_text())
    return [feature for feature in demo_map["features"] if feature["properties"]["kind"] == "poi"]


def map_zone_ids():
    demo_map = json.loads((REPO / "map/demo-map.geojson").read_text())
    kinds = ("perimeter", "zone")
    return {feature["properties"]["id"] for feature in demo_map["features"] if feature["properties"]["kind"] in kinds}


def collection(features):
    return {"type": "FeatureCollection", "features": features}


def chosen(category=None, zone_id=None):
    """Ce trebuie să întoarcă filtrele, calculat direct din hartă."""
    return [
        feature
        for feature in map_pois()
        if (category is None or feature["properties"]["category"] == category)
        and (zone_id is None or feature["properties"]["zone_id"] == zone_id)
    ]


def dumped(features):
    return [feature.model_dump(mode="json", exclude_none=True) for feature in features]


# --- Fără bază de date ---


def test_the_map_has_points_to_filter():
    # Altfel filtrele de mai jos ar compara doar liste goale.
    points = map_pois()
    assert len(points) > 10
    assert chosen(category="toilet")
    assert chosen(zone_id=PERIMETER)
    assert chosen(category="toilet", zone_id=PERIMETER)
    assert len(chosen(category="food")) > len(chosen(category="food", zone_id=PERIMETER)) > 0
    assert chosen(zone_id=NO_MATCH_ZONE) and not chosen(category="toilet", zone_id=NO_MATCH_ZONE)


def test_loaded_points_are_the_map_features_unchanged():
    assert dumped(content.map_pois()) == map_pois()


@pytest.mark.parametrize(
    ("category", "zone_id"),
    [
        (None, None),
        ("toilet", None),
        ("activation", None),
        (None, PERIMETER),
        (None, "food-corner"),
        ("food", PERIMETER),
        ("food", "food-corner"),
        ("toilet", "arena"),
        (None, "zona-inexistenta"),
    ],
)
def test_filters_keep_the_map_order(category, zone_id):
    features = content.select_pois(content.map_pois(), map_zone_ids(), category, zone_id)
    assert dumped(features) == chosen(category, zone_id)


def test_category_keeps_only_that_category():
    features = content.select_pois(content.map_pois(), map_zone_ids(), "toilet")
    assert features
    assert {feature.properties.category for feature in features} == {"toilet"}


def test_perimeter_returns_the_promenade_points():
    features = content.select_pois(content.map_pois(), map_zone_ids(), zone_id=PERIMETER)
    assert features
    assert {feature.properties.zone_id for feature in features} == {PERIMETER}


def test_filter_without_a_match_is_empty():
    assert content.select_pois(content.map_pois(), map_zone_ids(), "toilet", NO_MATCH_ZONE) == []


def test_points_of_zones_outside_the_event_are_left_out():
    # Punctele unui eveniment sunt cele ale căror zone sunt ale lui, ca la cozi.
    assert content.select_pois(content.map_pois(), set()) == []
    only_arena = content.select_pois(content.map_pois(), {"arena"})
    assert dumped(only_arena) == chosen(zone_id="arena")


@pytest.fixture
def offline_api(monkeypatch):
    """Ruta reală, cu zonele evenimentului luate din hartă în loc de bază."""
    from festflow.main import app

    async def zone_ids(engine, event_id):
        if event_id != EVENT:
            raise content.not_found("Evenimentul")
        return map_zone_ids()

    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    monkeypatch.setattr(content, "_event_zone_ids", zone_ids)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        yield client


def test_route_serves_the_map_without_nulls(offline_api):
    response = offline_api.get(PATH)
    assert response.status_code == 200
    assert response.json() == collection(map_pois())
    assert "null" not in response.text
    assert "simulated" not in response.text


@pytest.mark.parametrize(
    ("params", "category", "zone_id"),
    [
        ({"category": "toilet"}, "toilet", None),
        ({"zone_id": PERIMETER}, None, PERIMETER),
        ({"category": "food", "zone_id": "food-corner"}, "food", "food-corner"),
    ],
)
def test_route_filters(offline_api, params, category, zone_id):
    assert offline_api.get(PATH, params=params).json() == collection(chosen(category, zone_id))


def test_route_filter_without_a_match_is_empty(offline_api):
    response = offline_api.get(PATH, params={"category": "toilet", "zone_id": NO_MATCH_ZONE})
    assert response.status_code == 200
    assert response.json() == EMPTY


@pytest.mark.parametrize("params", [{"category": "nonsense"}, {"zone_id": "Zona_Gresita"}])
def test_route_refuses_values_outside_the_contract(offline_api, params):
    # La citiri, contractul nu are 422: o valoare din afara schemei primește 404, ca la `/dwell`.
    response = offline_api.get(PATH, params=params)
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.parametrize("authorization", [None, "Bearer", "Bearer gresit", f"Basic {TOKEN}"])
def test_route_needs_the_token(offline_api, authorization):
    del offline_api.headers["Authorization"]
    headers = {} if authorization is None else {"Authorization": authorization}
    response = offline_api.get(PATH, headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_tool_is_listed_with_the_contract_schemas(monkeypatch):
    monkeypatch.setattr(config, "MCP_TOKEN", MCP_TOKEN)
    with serve() as url:
        tools = {tool.name: tool for tool in with_client(url, lambda client: client.list_tools()).tools}
    tool, spec = tools["get_pois"], CONTRACT["get_pois"]
    assert tool.title == spec["title"]
    assert tool.description == spec["description"]
    assert tool.input_schema == spec["inputSchema"]
    assert tool.output_schema == spec["outputSchema"]
    assert tool.annotations.model_dump(by_alias=True, exclude_none=True) == spec["annotations"]


@pytest.mark.parametrize(
    "filters", [{}, {"category": "toilet"}, {"zone_id": PERIMETER}, {"category": "food", "zone_id": "food-corner"}]
)
def test_tool_calls_the_same_service_as_the_route(offline_api, monkeypatch, filters):
    monkeypatch.setattr(config, "MCP_TOKEN", MCP_TOKEN)
    with serve() as url:
        result = call(url, {"event_id": EVENT, **filters})
    assert not result.is_error, result.content
    assert result.structured_content == offline_api.get(PATH, params=filters).json()
    assert result.structured_content["features"]


# --- Cu baza demo ---


def test_pois_are_the_demo_map_unchanged(api):
    response = api.get(PATH)
    assert response.status_code == 200
    assert response.json() == collection(map_pois())
    assert "null" not in response.text


@pytest.mark.parametrize(
    ("params", "category", "zone_id"),
    [
        ({"category": "toilet"}, "toilet", None),
        ({"zone_id": PERIMETER}, None, PERIMETER),
        ({"category": "food", "zone_id": PERIMETER}, "food", PERIMETER),
        ({"category": "toilet", "zone_id": "arena"}, "toilet", "arena"),
        ({"zone_id": "zona-inexistenta"}, None, "zona-inexistenta"),
    ],
)
def test_filters(api, params, category, zone_id):
    response = api.get(PATH, params=params)
    assert response.status_code == 200
    assert response.json() == collection(chosen(category, zone_id))


def test_filter_without_a_match_is_an_empty_list(api):
    assert api.get(PATH, params={"category": "toilet", "zone_id": NO_MATCH_ZONE}).json() == EMPTY


@pytest.mark.parametrize(
    "path", ["/v1/events/alt-festival/pois", f"{PATH}?category=nonsense", "/v1/events/Nume_gresit/pois"]
)
def test_not_found(api, path):
    response = api.get(path)
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.fixture
def mcp_url(api, monkeypatch):
    monkeypatch.setattr(config, "MCP_TOKEN", MCP_TOKEN)
    with serve() as url:
        yield url


def call(url, arguments):
    return with_client(url, lambda client: client.call_tool("get_pois", arguments))


@pytest.mark.parametrize(
    ("arguments", "params"),
    [
        ({}, {}),
        ({"event_id": EVENT}, {}),
        ({"category": "toilet"}, {"category": "toilet"}),
        ({"zone_id": PERIMETER}, {"zone_id": PERIMETER}),
        ({"category": "food", "zone_id": "food-corner"}, {"category": "food", "zone_id": "food-corner"}),
        ({"category": "toilet", "zone_id": "arena"}, {"category": "toilet", "zone_id": "arena"}),
    ],
)
def test_tool_returns_what_rest_returns(api, mcp_url, arguments, params):
    result = call(mcp_url, arguments)
    assert not result.is_error, result.content
    assert result.structured_content == api.get(PATH, params=params).json()


def test_tool_without_filters_is_not_empty(mcp_url):
    # Altfel egalitatea de mai sus ar compara doar liste goale.
    assert call(mcp_url, {}).structured_content == collection(map_pois())


def test_tool_with_an_unknown_event_is_an_error(mcp_url):
    result = call(mcp_url, {"event_id": "nu-exista"})
    assert result.is_error
    assert "Evenimentul nu există." in result.content[0].text


def test_tool_refuses_a_category_outside_the_contract(mcp_url):
    assert call(mcp_url, {"category": "nonsense"}).is_error
