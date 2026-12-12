"""/mcp verificat cu un client MCP real, peste HTTP, pe un uvicorn pornit local."""

import asyncio
import logging
import runpy
import secrets
import socket
import threading
import time
from contextlib import contextmanager

import httpx2
import pytest
import uvicorn
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client

from festflow import config
from festflow.main import create_app
from festflow.services import system

TOKEN = secrets.token_hex(32)

LIST_TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}


async def passes(_):
    return None


async def no_events(_):
    return False


@contextmanager
def serve():
    listener = socket.create_server(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(create_app(), log_config=None))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert thread.is_alive() and time.monotonic() < deadline, "uvicorn nu a pornit"
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture
def base_url(monkeypatch):
    monkeypatch.setattr(config, "MCP_TOKEN", TOKEN)
    with serve() as url:
        yield url


def post(base_url, **headers):
    return httpx2.post(
        f"{base_url}/mcp",
        json=LIST_TOOLS,
        headers={"Accept": "application/json, text/event-stream", **headers},
    )


def with_client(base_url, action, token=TOKEN, mode="auto"):
    async def run():
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=10) as http,
            Client(streamable_http_client(f"{base_url}/mcp", http_client=http), mode=mode) as client,
        ):
            return await action(client)

    return asyncio.run(run())


# „legacy” este protocolul cu initialize, încă folosit de clienții mai vechi.
@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_client_lists_the_read_only_tool(base_url, mode):
    tools = with_client(base_url, lambda client: client.list_tools(), mode=mode).tools
    assert [tool.name for tool in tools] == ["get_data_quality"]
    assert tools[0].annotations.read_only_hint is True
    assert tools[0].input_schema.get("properties", {}) == {}


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_tool_reports_healthy_system_without_visitor_data(base_url, monkeypatch, mode):
    monkeypatch.setattr(system, "check_database", passes)
    monkeypatch.setattr(system, "check_redis", passes)
    monkeypatch.setattr(system, "has_location_events", no_events)
    result = with_client(base_url, lambda client: client.call_tool("get_data_quality"), mode=mode)
    assert not result.is_error
    data = result.structured_content
    assert data["system"] == {"status": "ok", "database": "ok", "redis": "ok"}
    assert data["has_visitor_data"] is False
    assert "Nu există încă date despre vizitatori" in data["message"]
    # Nicio cifră: nu avem din ce calcula una.
    assert not any(isinstance(v, int | float) and not isinstance(v, bool) for v in data.values())


def test_tool_and_health_report_the_same_failure(base_url):
    result = with_client(base_url, lambda client: client.call_tool("get_data_quality"))
    assert not result.is_error
    assert result.structured_content["system"] == httpx2.get(f"{base_url}/health").json()
    assert result.structured_content["system"]["status"] == "error"


@pytest.mark.parametrize(
    "authorization",
    [
        None,
        "",
        "Bearer",
        "Bearer gresit",
        f"Bearer {TOKEN}x",
        f"Bearer {TOKEN[:-1]}",
        TOKEN,
        f"Basic {TOKEN}",
    ],
)
def test_missing_or_wrong_token_is_rejected(base_url, authorization):
    headers = {} if authorization is None else {"Authorization": authorization}
    response = post(base_url, **headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert "get_data_quality" not in response.text


def test_non_ascii_token_is_rejected_not_an_error(base_url):
    response = httpx2.post(
        f"{base_url}/mcp", json=LIST_TOOLS, headers=[(b"Authorization", b"Bearer \xc8\x99")]
    )
    assert response.status_code == 401


def test_client_without_token_cannot_connect(base_url):
    with pytest.RaisesGroup(MCPError, flatten_subgroups=True):
        with_client(base_url, lambda client: client.list_tools(), token=None)


def test_token_stays_out_of_the_logs(base_url, caplog):
    caplog.set_level(logging.DEBUG)
    assert post(base_url, Authorization=f"Bearer {TOKEN}").status_code == 200
    assert post(base_url, Authorization=f"Bearer {TOKEN}x").status_code == 401
    assert TOKEN not in caplog.text


@pytest.mark.parametrize("host", ["api.andreinita.com", "localhost:8000", "127.0.0.1:8000", "api:8000"])
def test_known_hosts_are_accepted(base_url, host):
    assert post(base_url, Authorization=f"Bearer {TOKEN}", Host=host).status_code == 200


def test_unknown_host_is_rejected(base_url):
    assert post(base_url, Authorization=f"Bearer {TOKEN}", Host="evil.example").status_code == 421


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        ("https://api.andreinita.com", 200),
        ("https://claude.ai", 200),
        ("http://localhost:3000", 200),
        ("https://evil.example", 403),
    ],
)
def test_origin_is_checked(base_url, origin, status):
    assert post(base_url, Authorization=f"Bearer {TOKEN}", Origin=origin).status_code == status


def test_public_server_without_token_keeps_mcp_off(monkeypatch):
    monkeypatch.setattr(config, "MCP_TOKEN", "")
    monkeypatch.setattr(config, "IS_LOCAL", False)
    with serve() as url:
        assert post(url).status_code == 404
        assert httpx2.get(f"{url}/health").json()["status"] == "error"


def test_local_server_may_run_without_token(monkeypatch):
    monkeypatch.setattr(config, "MCP_TOKEN", "")
    monkeypatch.setattr(config, "IS_LOCAL", True)
    with serve() as url:
        assert with_client(url, lambda client: client.list_tools(), token=None).tools


def test_tokenless_local_server_refuses_the_public_host(monkeypatch):
    monkeypatch.setattr(config, "MCP_TOKEN", "")
    monkeypatch.setattr(config, "IS_LOCAL", True)
    with serve() as url:
        assert post(url, Host="api.andreinita.com").status_code == 421


@pytest.mark.parametrize(
    ("env", "is_local"),
    [(None, False), ("", False), ("production", False), ("LOCAL", False), ("local", True)],
)
def test_only_an_explicit_setting_counts_as_local(monkeypatch, env, is_local):
    if env is not None:
        monkeypatch.setenv("FESTFLOW_ENV", env)
    assert runpy.run_path(config.__file__)["IS_LOCAL"] is is_local


@pytest.mark.parametrize(("env", "token"), [(None, ""), ("", ""), ("  ", ""), (f"{TOKEN}\n", TOKEN)])
def test_blank_token_counts_as_missing(monkeypatch, env, token):
    if env is not None:
        monkeypatch.setenv("MCP_TOKEN", env)
    assert runpy.run_path(config.__file__)["MCP_TOKEN"] == token


def test_trailing_slash_does_not_redirect(base_url):
    response = httpx2.post(f"{base_url}/mcp/", json=LIST_TOOLS, headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 404
    assert "location" not in response.headers


def test_endless_subscription_streams_are_off(base_url):
    async def listen(client):
        async with client.listen(tools_list_changed=True):
            pass

    with pytest.RaisesGroup(pytest.RaisesExc(MCPError, match="Method not found"), flatten_subgroups=True):
        with_client(base_url, listen)
