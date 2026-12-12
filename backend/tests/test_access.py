import pytest

from festflow import config
from festflow.main import app

OPERATIONS = [
    (method.upper(), path.format(device_id="3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10", event_id="beach-please-2025"))
    for path, methods in app.openapi()["paths"].items()
    for method in methods
]


def test_every_v1_operation_is_covered():
    assert len(OPERATIONS) == 9
    assert all(path.startswith("/v1/") for _, path in OPERATIONS)


@pytest.mark.parametrize("method, path", OPERATIONS)
@pytest.mark.parametrize("authorization", [None, "Bearer", "Bearer gresit", "Basic token-de-test"])
def test_missing_or_wrong_token(api, method, path, authorization):
    del api.headers["Authorization"]
    headers = {} if authorization is None else {"Authorization": authorization}
    response = api.request(method, path, headers=headers, json={"events": []} if method != "GET" else None)
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("authorization", ["Bearer", "Bearer ", "Bearer x"])
def test_server_without_a_token_lets_nobody_in(api, monkeypatch, authorization):
    monkeypatch.setattr(config, "API_TOKEN", "")
    response = api.get("/v1/events", headers={"Authorization": authorization})
    assert response.status_code == 401


def test_laptop_without_a_token_is_open(api, monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", "")
    monkeypatch.setattr(config, "IS_LOCAL", True)
    del api.headers["Authorization"]
    assert api.get("/v1/events").status_code == 200
