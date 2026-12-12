import pytest
from fastapi.testclient import TestClient

from festflow.main import app
from festflow.services import system


async def passes(_):
    return None


@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


def test_healthy_when_both_services_answer(client, monkeypatch):
    monkeypatch.setattr(system, "check_database", passes)
    monkeypatch.setattr(system, "check_redis", passes)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "redis": "ok"}


def test_reports_which_service_is_down(client, monkeypatch):
    monkeypatch.setattr(system, "check_redis", passes)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "error", "redis": "ok"}


def test_failure_details_stay_out_of_the_response(client):
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "error", "redis": "error"}


def test_root_answers(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["health"] == "/health"


def test_operational_endpoints_are_not_part_of_the_contract():
    assert not {"/", "/health"} & app.openapi()["paths"].keys()
