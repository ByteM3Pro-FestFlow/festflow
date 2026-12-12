"""Apelul la model (`festflow.services.agent_model`), cu un client fals: nicio rețea, nicio cheie."""

import ast
import asyncio
import inspect
import logging
import os
import subprocess
import sys
from pathlib import Path

import anthropic
import httpx2
import pytest
from anthropic.types.beta import BetaMessage, BetaTextBlock, BetaThinkingBlock, BetaToolUseBlock

from fakes import FakeModel, call, reply
from festflow import config
from festflow.services import agent_model
from festflow.services.agent_model import AnthropicModel, ModelUnavailable, Reply, ToolCall

BACKEND = Path(__file__).parents[1]
MODULE = BACKEND / "festflow" / "services" / "agent_model.py"
# Clasa adevărată, luată la import, înainte ca paza din `conftest.py` să o înlocuiască.
REAL_CLIENT = anthropic.AsyncAnthropic

SYSTEM = "Promptul de sistem."
TOOLS = [{"name": "no_action", "description": "d", "strict": True, "input_schema": {}}]
MESSAGES = [{"role": "user", "content": "Declanșator: verificarea periodică."}]
# Un text care nu are voie să ajungă nicăieri: stă în mesajul unei excepții a SDK-ului.
SECRET = "sk-ant-detaliu-secret-din-cerere"

BETA_KEYWORDS = {
    "model", "max_tokens", "system", "tools", "messages", "output_config", "betas", "fallbacks",
}  # fmt: skip
PLAIN_KEYWORDS = BETA_KEYWORDS - {"betas", "fallbacks"}
FORBIDDEN_KEYWORDS = {"temperature", "top_p", "top_k", "thinking", "tool_choice"}


def message(stop_reason="tool_use", content=None, model="claude-opus-5-5"):
    if content is None:
        content = [
            BetaThinkingBlock(type="thinking", thinking="", signature="sig"),
            BetaTextBlock(type="text", text="Mut doi angajați."),
            BetaToolUseBlock(type="tool_use", id="toolu_1", name="move_staff",
                             input={"role": "gate", "count": 2}),
            BetaToolUseBlock(type="tool_use", id="toolu_2", name="finish_decision",
                             input={"summary": "s", "reasoning": "r", "evidence": []}),
        ]
    return BetaMessage.model_construct(
        id="msg_1", type="message", role="assistant", content=content, model=model,
        stop_reason=stop_reason,
    )


class Endpoint:
    def __init__(self, outcome):
        self.outcome = outcome
        self.requests = []

    async def create(self, **keywords):
        self.requests.append(keywords)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


class StubClient:
    """Are doar cele două metode pe care le folosește modelul; nu are rețea."""

    def __init__(self, outcome):
        self.beta = type("Beta", (), {})()
        self.beta.messages = Endpoint(outcome)
        self.messages = Endpoint(outcome)


def respond(client):
    return asyncio.run(AnthropicModel(client).respond(SYSTEM, TOOLS, MESSAGES))


# --- Cererea ---


def test_the_request_has_exactly_the_designs_keywords():
    client = StubClient(message())
    respond(client)
    assert client.messages.requests == []
    [request] = client.beta.messages.requests
    assert set(request) == BETA_KEYWORDS
    assert not FORBIDDEN_KEYWORDS & set(request)
    assert request["model"] == "claude-opus-5-5"
    assert request["max_tokens"] == 16000
    assert request["system"] == [
        {"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}
    ]
    assert request["tools"] is TOOLS
    assert request["messages"] is MESSAGES
    assert request["output_config"] == {"effort": "low"}
    assert request["betas"] == ["server-side-fallback-2026-07-01"]
    assert request["fallbacks"] == "default"


def test_without_fallbacks_the_call_is_the_plain_one(monkeypatch):
    monkeypatch.setattr(config, "AGENT_FALLBACKS", False)
    client = StubClient(message())
    respond(client)
    assert client.beta.messages.requests == []
    [request] = client.messages.requests
    assert set(request) == PLAIN_KEYWORDS
    assert request["output_config"] == {"effort": "low"}


def test_effort_comes_from_the_settings(monkeypatch):
    monkeypatch.setattr(config, "AGENT_EFFORT", "medium")
    client = StubClient(message())
    respond(client)
    assert client.beta.messages.requests[0]["output_config"] == {"effort": "medium"}


def test_the_installed_sdk_accepts_every_keyword():
    # Un client adevărat, cu o cheie falsă: se construiește fără să atingă rețeaua.
    client = REAL_CLIENT(api_key="test", timeout=5, max_retries=1)
    beta = inspect.signature(client.beta.messages.create).parameters
    plain = inspect.signature(client.messages.create).parameters
    assert BETA_KEYWORDS <= set(beta)
    assert PLAIN_KEYWORDS <= set(plain)
    constructor = inspect.signature(REAL_CLIENT).parameters
    assert {"timeout", "max_retries"} <= set(constructor)


def test_the_default_client_gets_no_key_from_the_code(monkeypatch):
    built = []
    monkeypatch.setattr(anthropic, "AsyncAnthropic", lambda **keywords: built.append(keywords))
    AnthropicModel()
    # Fără `api_key`: SDK-ul o citește singur din mediu.
    assert built == [{"timeout": config.AGENT_TIMEOUT_SECONDS, "max_retries": 1}]


def test_the_guard_stops_a_real_client():
    with pytest.raises(pytest.fail.Exception):
        AnthropicModel()
    assert "ANTHROPIC_API_KEY" not in os.environ


# --- Răspunsul ---


def test_reply_carries_the_content_unchanged_and_the_calls_in_order():
    response = message(model="claude-opus-4-8")
    reply_ = respond(StubClient(response))
    assert reply_.stop_reason == "tool_use"
    # Același obiect: bucla îl pune înapoi neschimbat, cu tot cu blocul de gândire.
    assert reply_.content is response.content
    assert [block.type for block in reply_.content] == ["thinking", "text", "tool_use", "tool_use"]
    assert reply_.tool_calls == [
        ToolCall("toolu_1", "move_staff", {"role": "gate", "count": 2}),
        ToolCall("toolu_2", "finish_decision", {"summary": "s", "reasoning": "r", "evidence": []}),
    ]
    assert isinstance(reply_.tool_calls[0].input, dict)
    # Modelul care a răspuns de fapt (aici, cel de rezervă).
    assert reply_.model == "claude-opus-4-8"


def test_end_turn_has_no_tool_calls():
    response = message("end_turn", [BetaTextBlock(type="text", text="Gata.")])
    reply_ = respond(StubClient(response))
    assert (reply_.stop_reason, reply_.tool_calls) == ("end_turn", [])


class Unreadable:
    """Un răspuns al cărui conținut nu are voie să fie citit."""

    model = "claude-opus-5-5"

    def __init__(self, stop_reason):
        self.stop_reason = stop_reason

    @property
    def content(self):
        raise AssertionError("conținutul a fost citit înainte de stop_reason")


@pytest.mark.parametrize(
    ("stop_reason", "code"),
    [
        ("refusal", "model_refused"),
        ("max_tokens", "model_incomplete"),
        ("pause_turn", "model_incomplete"),
        ("stop_sequence", "model_incomplete"),
        ("model_context_window_exceeded", "model_incomplete"),
        ("ceva_nou", "model_incomplete"),
        (None, "model_incomplete"),
    ],
)
def test_stop_reason_is_checked_before_the_content(stop_reason, code):
    with pytest.raises(ModelUnavailable) as caught:
        respond(StubClient(Unreadable(stop_reason)))
    assert caught.value.code == code


# --- Erorile ---

REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(kind, status):
    response = httpx2.Response(status, request=REQUEST, text=SECRET)
    return kind(f"Eroare cu {SECRET}", response=response, body={"error": SECRET})


ERRORS = [
    (status_error(anthropic.AuthenticationError, 401), "model_auth", 401),
    (status_error(anthropic.PermissionDeniedError, 403), "model_forbidden", 403),
    (status_error(anthropic.NotFoundError, 404), "model_not_found", 404),
    (status_error(anthropic.RateLimitError, 429), "model_rate_limited", 429),
    (status_error(anthropic.InternalServerError, 529), "model_error", 529),
    (status_error(anthropic.BadRequestError, 400), "model_error", 400),
    (anthropic.APITimeoutError(REQUEST), "model_timeout", None),
    (anthropic.APIConnectionError(message=f"Conexiune: {SECRET}", request=REQUEST),
     "model_unreachable", None),
    (anthropic.AnthropicError(SECRET), "model_error", None),
]


@pytest.mark.parametrize(("error", "code", "status"), ERRORS,
                         ids=[type(case[0]).__name__ for case in ERRORS])
def test_each_error_becomes_model_unavailable_without_its_text(
    error, code, status, caplog, monkeypatch
):
    caplog.set_level(logging.DEBUG, logger=agent_model.__name__)
    for fallbacks in (True, False):
        monkeypatch.setattr(config, "AGENT_FALLBACKS", fallbacks)
        with pytest.raises(ModelUnavailable) as caught:
            respond(StubClient(error))
        unavailable = caught.value
        assert (unavailable.code, unavailable.status_code) == (code, status)
        assert str(unavailable) == code
        # Nimic din excepția inițială: nici textul, nici excepția legată de ea.
        assert unavailable.__cause__ is None and unavailable.__suppress_context__
        assert SECRET not in repr(unavailable.args)
    assert caplog.records
    for record in caplog.records:
        assert SECRET not in record.getMessage()
        assert record.exc_info is None
        assert type(error).__name__ in record.getMessage()


def test_other_exceptions_are_not_hidden():
    # O greșeală de programare nu este „modelul nu răspunde”.
    with pytest.raises(TypeError):
        respond(StubClient(TypeError("greșeală")))


# --- Modelul înregistrat ---


def test_fake_model_plays_its_script_and_records_copies():
    script = [RuntimeError("cade"), reply(call("no_action", {"reasoning": "x", "evidence": []}))]
    model = FakeModel(*script)
    messages = [{"role": "user", "content": "primul"}]
    with pytest.raises(RuntimeError):
        asyncio.run(model.respond(SYSTEM, TOOLS, messages))
    answer = asyncio.run(model.respond(SYSTEM, TOOLS, messages))
    messages.append({"role": "assistant", "content": answer.content})
    assert model.calls == 2
    # Copia de la momentul apelului: adăugarea de după nu o schimbă.
    assert model.requests[1].messages == [{"role": "user", "content": "primul"}]
    assert answer.tool_calls[0].name == "no_action"
    assert [block["type"] for block in answer.content] == ["thinking", "tool_use"]
    assert "primul" in model.received()
    with pytest.raises(AssertionError):
        asyncio.run(model.respond(SYSTEM, TOOLS, messages))


def test_fake_model_is_a_model():
    def signature(function):
        return list(inspect.signature(function).parameters)

    assert signature(FakeModel.respond) == signature(AnthropicModel.respond)
    assert isinstance(reply(), Reply) and reply().stop_reason == "end_turn"


# --- Importuri și cheia ---


def test_only_this_module_imports_anthropic():
    importers = sorted(
        str(path.relative_to(BACKEND))
        for path in (BACKEND / "festflow").rglob("*.py")
        if "anthropic" in {
            alias.name.split(".")[0]
            for node in ast.walk(ast.parse(path.read_text()))
            if isinstance(node, ast.Import)
            for alias in node.names
        } | {
            (node.module or "").split(".")[0]
            for node in ast.walk(ast.parse(path.read_text()))
            if isinstance(node, ast.ImportFrom)
        }
    )
    assert importers == ["festflow/services/agent_model.py"]


def test_the_code_never_reads_the_key():
    # Codul, fără docstringuri (care spun tocmai că cheia o citește SDK-ul).
    tree = ast.parse(MODULE.read_text())
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and ast.get_docstring(node) is not None
    }
    words = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            words.add(node.id)
        elif isinstance(node, ast.Attribute):
            words.add(node.attr)
        elif isinstance(node, ast.keyword) and node.arg:
            words.add(node.arg)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in docstrings:
                words.add(node.value)
    assert "os" not in words
    assert not any(
        forbidden in found
        for found in words
        for forbidden in ("ANTHROPIC_API_KEY", "api_key", "environ", "getenv")
    )


def test_main_imports_neither_anthropic_nor_the_model_module():
    script = (
        "import sys, festflow.main\n"
        "from festflow.services import agent_triggers, agent_tools\n"
        "print(sorted(m for m in sys.modules if m == 'anthropic' or m.startswith('anthropic.')"
        " or m == 'festflow.services.agent_model'))"
    )
    environment = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://x:x@127.0.0.1:1/x",
        "REDIS_URL": "redis://127.0.0.1:1/0",
    }
    result = subprocess.run([sys.executable, "-c", script], cwd=BACKEND, env=environment,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "[]"
