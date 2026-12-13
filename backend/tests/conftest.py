import os
import subprocess
import sys
import time
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

# Adrese pe care nu răspunde nimic: testele nu ating servicii reale.
os.environ["DATABASE_URL"] = "postgresql+psycopg://test:test@127.0.0.1:1/test"
os.environ["REDIS_URL"] = "redis://127.0.0.1:1/0"

# Testele pornesc de la configurația unui server public, oricare ar fi mediul dezvoltatorului.
for name in ("MCP_TOKEN", "FESTFLOW_ENV", "API_PUBLIC_HOST"):
    os.environ.pop(name, None)

from festflow import config  # noqa: E402 — citește variabilele de mai sus

BACKEND = Path(__file__).parents[1]
REPO = BACKEND.parent
# Aceeași imagine ca în infra/compose.yaml.
POSTGRES_IMAGE = "imresamu/postgis:17-3.6.1-alpine3.22"
TOKEN = "token-de-test"


def _wait_until_ready(dsn: str) -> None:
    deadline = time.monotonic() + 60
    while True:
        try:
            psycopg.connect(dsn, connect_timeout=2).close()
            return
        except psycopg.OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.3)


@pytest.fixture(scope="session")
def postgres_dsn():
    """Un PostgreSQL cu PostGIS, gol: cel din `TEST_POSTGRES_DSN` sau un container temporar.

    Baza primită prin variabilă trebuie să fie una de test: testele îi șterg datele.
    """
    if dsn := os.environ.get("TEST_POSTGRES_DSN"):
        yield dsn
        return
    started = subprocess.run(
        ["docker", "run", "--detach", "--rm", "--publish", "127.0.0.1::5432"]
        + ["--env", "POSTGRES_PASSWORD=test", POSTGRES_IMAGE],
        capture_output=True,
        text=True,
    )
    if started.returncode != 0:
        pytest.fail(
            "Testele cer Docker pornit sau TEST_POSTGRES_DSN: " + started.stderr.strip(),
            pytrace=False,
        )
    container = started.stdout.strip()
    try:
        address = subprocess.run(
            ["docker", "port", container, "5432/tcp"], capture_output=True, text=True, check=True
        ).stdout.split()[0]
        dsn = f"postgresql://postgres:test@{address}/postgres"
        _wait_until_ready(dsn)
        yield dsn
    finally:
        subprocess.run(["docker", "stop", "--time", "0", container], capture_output=True)


def run_command(database_url: str, *arguments: str) -> str:
    """Rulează o comandă exact cum o rulează un om pe server."""
    result = subprocess.run(
        [sys.executable, "-m", *arguments],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": database_url},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.fixture(scope="session")
def seeded_database(postgres_dsn):
    """Adresa, în forma din DATABASE_URL, a unei baze migrate și cu datele demo."""
    url = postgres_dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    run_command(url, "alembic", "upgrade", "head")
    run_command(url, "festflow.seed")
    return url


@pytest.fixture
def database(postgres_dsn, seeded_database):
    """O conexiune directă la baza demo, adusă la starea de după încărcare."""
    with psycopg.connect(postgres_dsn, autocommit=True) as connection:
        connection.execute("UPDATE tickets SET device_id = NULL, status = 'issued', registered_at = NULL")
        for table in (
            "location_events", "sensor_readings", "queue_readings", "puppet_targets", "clock_anchors",
            "operations_snapshots", "simulation_commands", "agent_decision_actions",
            "agent_decisions", "agent_policies", "agent_state", "situation_problems",
        ):
            connection.execute(f"DELETE FROM {table}")
        connection.execute("DELETE FROM tickets WHERE code NOT LIKE 'FF-DEMO-%'")
        connection.execute("DELETE FROM preferences")
        connection.execute("DELETE FROM devices")
        yield connection


@pytest.fixture
def api(database, seeded_database, monkeypatch):
    """Un client cu tokenul bun, peste baza demo."""
    from festflow.main import app

    monkeypatch.setattr(config, "DATABASE_URL", seeded_database)
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    # Sarcina de fundal a agentului nu pornește în aplicația aceasta, nici când un test pune
    # `AGENT_ENABLED` înainte: testele buclei cheamă `agent.step` sau pornesc aplicația lor.
    monkeypatch.setattr("festflow.services.agent.start", lambda app: None)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        yield client


@pytest.fixture(autouse=True)
def no_model_network(monkeypatch):
    """Niciun test nu ajunge la API-ul modelului și niciunul nu are o cheie.

    Paza înlocuiește constructorul (`__init__`) claselor de client ale SDK-ului, nu doar numele
    din modulul `anthropic`: oricum ar fi scrisă clasa (`anthropic.AsyncAnthropic`,
    `anthropic.AsyncClient`, `anthropic.Client`, `from anthropic import ...` sau prin
    `anthropic._client`), construirea ei pică testul. Un test care vrea alt client îl dă
    modelului (`AnthropicModel(client)`) sau înlocuiește el numele din modul. `anthropic` se
    importă aici, în timpul testelor; că `festflow.main` nu îl importă se verifică într-un proces
    separat.
    """
    import anthropic

    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)

    def forbidden(*arguments, **keywords):
        pytest.fail("Un test a construit clientul adevărat al modelului", pytrace=False)

    clients = {
        getattr(anthropic, name)
        for name in ("AsyncAnthropic", "Anthropic", "AsyncClient", "Client")
    }
    for client in clients:
        monkeypatch.setattr(client, "__init__", forbidden)
