"""Declanșatorii agentului (`festflow.services.agent_triggers`): o funcție pură, fără bază.

„Acum” este 21:30 pe ceasul evenimentului; setările sunt cele implicite (prag 0.6, agravare 0.15,
verificare la 600 de secunde, pauză minimă 60 de secunde).
"""

import ast
import os
import re
import socket
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from festflow import schemas
from festflow.services import agent_triggers
from festflow.services.agent_triggers import Trigger, TriggerSettings, pick

BACKEND = Path(__file__).parents[1]
MODULE = BACKEND / "festflow" / "services" / "agent_triggers.py"

NOW = datetime(2025, 7, 12, 21, 30, tzinfo=UTC)
SETTINGS = TriggerSettings()


def ago(seconds):
    return NOW - timedelta(seconds=seconds)


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def problem(id="gate-understaffed:poarta-vest", severity=0.7, seen=600, summary="Lipsă la poartă"):
    kind, _, place = id.partition(":")
    return schemas.Problem.model_validate(
        {
            "id": id,
            "kind": kind.replace("-", "_"),
            "place": {"kind": "gate", "id": place},
            "severity": severity,
            "first_seen_at": stamp(ago(seen)),
            "summary": summary,
            "evidence": [],
        }
    )


def incident(id="incident-1", kind="medical", state="open", opened=300, label="Leșin la Arena"):
    return schemas.Incident.model_validate(
        {
            "id": id,
            "kind": kind,
            "label": label,
            "place": {"kind": "zone", "id": "arena"},
            "state": state,
            "opened_at": stamp(ago(opened)),
            "required": 2,
            "present": 0,
            "responding": 0,
        }
    )


def run(problems=(), handled=None, incidents=(), known=(), last=None, now=NOW, settings=SETTINGS):
    return pick(list(problems), handled or {}, list(incidents), set(known), last, now, settings)


def describe(trigger):
    if trigger is None:
        return None
    if trigger.kind == "problem":
        return ("problem", trigger.problem.id, trigger.worsened)
    if trigger.kind == "incident":
        return ("incident", trigger.incident.id)
    return ("heartbeat",)


VEST = "gate-understaffed:poarta-vest"
EST = "gate-understaffed:poarta-est"

# (nume, argumente, rezultat). `last` este în secunde în urmă; None înseamnă niciun apel.
CASES = [
    # Regula 1: incidentul.
    ("incident medical nou", dict(incidents=[incident()], last=1000), ("incident", "incident-1")),
    ("incident de securitate nou", dict(incidents=[incident(kind="security")], last=1000),
     ("incident", "incident-1")),
    ("incident în lucru", dict(incidents=[incident(state="working")], last=1000),
     ("incident", "incident-1")),
    ("incident cu oameni pe drum", dict(incidents=[incident(state="responding")], last=1000),
     ("incident", "incident-1")),
    ("incident cunoscut nu", dict(incidents=[incident()], known=["incident-1"], last=100), None),
    ("incident rezolvat nu", dict(incidents=[incident(state="resolved")], last=100), None),
    ("incident eșuat nu", dict(incidents=[incident(state="failed")], last=100), None),
    ("gate_surge nu declanșează regula 1",
     dict(incidents=[incident(kind="gate_surge")], last=100), None),
    ("crowd nu declanșează regula 1", dict(incidents=[incident(kind="crowd")], last=100), None),
    ("incidentul ignoră pauza minimă", dict(incidents=[incident()], last=1), ("incident", "incident-1")),
    ("incidentul ignoră pauza chiar la 0 secunde", dict(incidents=[incident()], last=0),
     ("incident", "incident-1")),
    ("cel mai vechi incident întâi",
     dict(incidents=[incident("incident-2", opened=100), incident("incident-3", opened=500)], last=1),
     ("incident", "incident-3")),
    ("la aceeași oră, numărul mai mic întâi",
     dict(incidents=[incident("incident-10"), incident("incident-9")], last=1),
     ("incident", "incident-9")),
    ("incidentul cunoscut lasă loc următorului",
     dict(incidents=[incident("incident-1", opened=500), incident("incident-2")],
          known=["incident-1"], last=1), ("incident", "incident-2")),
    # Regula 2: problema.
    ("problemă nouă", dict(problems=[problem()], last=1000), ("problem", VEST, False)),
    ("problemă exact la prag", dict(problems=[problem(severity=0.6)], last=1000),
     ("problem", VEST, False)),
    ("problemă sub prag nu", dict(problems=[problem(severity=0.59)], last=100), None),
    ("problemă văzută, la fel de gravă, nu", dict(problems=[problem()], handled={VEST: 0.7}, last=100),
     None),
    ("problemă agravată exact cu 0.15", dict(problems=[problem(severity=0.75)],
                                             handled={VEST: 0.6}, last=100), ("problem", VEST, True)),
    # 0.67 + 0.15 este 0.8200000000000001 în virgulă mobilă: fără toleranță, nu ar declanșa.
    ("0.67 + 0.15 ajunge la 0.82", dict(problems=[problem(severity=0.82)],
                                        handled={VEST: 0.67}, last=100), ("problem", VEST, True)),
    ("agravată cu mai puțin de 0.15 nu", dict(problems=[problem(severity=0.749)],
                                              handled={VEST: 0.6}, last=100), None),
    ("problemă mai ușoară decât atunci nu", dict(problems=[problem(severity=0.6)],
                                                 handled={VEST: 0.9}, last=100), None),
    ("agravată, dar sub prag, nu", dict(problems=[problem(severity=0.55)],
                                        handled={VEST: 0.3}, last=100), None),
    ("cea mai gravă întâi",
     dict(problems=[problem(VEST, 0.7), problem(EST, 0.9)], last=1000), ("problem", EST, False)),
    ("la egalitate, cea văzută prima",
     dict(problems=[problem(VEST, 0.7, seen=100), problem(EST, 0.7, seen=900)], last=1000),
     ("problem", EST, False)),
    ("la egalitate și aceeași oră, după id",
     dict(problems=[problem(VEST, 0.7), problem(EST, 0.7)], last=1000), ("problem", EST, False)),
    ("o problemă văzută nu ascunde una nouă",
     dict(problems=[problem(VEST, 0.9), problem(EST, 0.65)], handled={VEST: 0.9}, last=1000),
     ("problem", EST, False)),
    ("pauza minimă: la 59 de secunde nu", dict(problems=[problem()], last=59), None),
    ("pauza minimă: la 60 de secunde da", dict(problems=[problem()], last=60), ("problem", VEST, False)),
    ("problema fără niciun apel înainte", dict(problems=[problem()]), ("problem", VEST, False)),
    # Regula 3: verificarea periodică.
    ("verificare la 599 de secunde nu", dict(last=599), None),
    ("verificare la 600 de secunde da", dict(last=600), ("heartbeat",)),
    ("verificare fără niciun apel în rulare", dict(), ("heartbeat",)),
    ("ceasul dat înapoi: apelul de după „acum” nu contează", dict(last=-300), ("heartbeat",)),
    ("problemă văzută, dar verificarea a venit",
     dict(problems=[problem()], handled={VEST: 0.7}, last=600), ("heartbeat",)),
    # Ordinea regulilor.
    ("incidentul înaintea problemei",
     dict(problems=[problem(severity=1.0)], incidents=[incident()], last=1000),
     ("incident", "incident-1")),
    ("problema înaintea verificării", dict(problems=[problem()], last=5000), ("problem", VEST, False)),
    ("pauza minimă oprește și problema, și verificarea", dict(problems=[problem()], last=30), None),
]


@pytest.mark.parametrize(("arguments", "expected"), [case[1:] for case in CASES],
                         ids=[case[0] for case in CASES])
def test_pick(arguments, expected):
    if "last" in arguments:
        arguments = {**arguments, "last": ago(arguments["last"])}
    assert describe(run(**arguments)) == expected


def test_settings_change_the_thresholds():
    settings = TriggerSettings(severity=0.8, worsened_by=0.3, heartbeat_seconds=120,
                               min_gap_seconds=10)
    assert run([problem(severity=0.7)], last=ago(50), settings=settings) is None
    assert describe(run([problem(severity=0.8)], last=ago(10), settings=settings)) == (
        "problem", VEST, False)
    assert run([problem(severity=0.89)], {VEST: 0.6}, last=ago(10), settings=settings) is None
    assert describe(run([problem(severity=0.9)], {VEST: 0.6}, last=ago(10), settings=settings)) == (
        "problem", VEST, True)
    assert run([problem()], last=ago(9), settings=settings) is None
    assert describe(run(last=ago(120), settings=settings)) == ("heartbeat",)


def test_decision_trigger_and_sentence():
    found = run([problem(summary="Poarta Vest are nevoie de 2 angajați")], last=ago(1000))
    assert found.decision_trigger().model_dump(exclude_none=True) == {
        "kind": "problem",
        "problem_id": VEST,
        "problem_kind": "gate_understaffed",
        "place": {"kind": "gate", "id": "poarta-vest"},
    }
    assert found.sentence() == (
        "problemă nouă, cu id-ul „gate-understaffed:poarta-vest” din `problems`.")
    worse = run([problem(severity=0.9, summary="Lipsă")], {VEST: 0.7}, last=ago(1000))
    assert worse.sentence() == (
        "problemă agravată, cu id-ul „gate-understaffed:poarta-vest” din `problems`.")

    urgent = run(incidents=[incident(label="Leșin la Arena")], last=ago(1))
    assert urgent.decision_trigger().model_dump(exclude_none=True) == {
        "kind": "incident",
        "incident_id": "incident-1",
        "place": {"kind": "zone", "id": "arena"},
    }
    assert urgent.sentence() == "incident medical nou, cu id-ul „incident-1” din `incidents`."
    security = run(incidents=[incident(id="incident-12", kind="security", label="Ceartă")],
                   last=ago(1))
    assert security.sentence() == (
        "incident de securitate nou, cu id-ul „incident-12” din `incidents`.")

    heartbeat = Trigger(kind="heartbeat")
    assert heartbeat.decision_trigger().model_dump(exclude_none=True) == {"kind": "heartbeat"}
    assert heartbeat.sentence() == "verificarea periodică."


def test_the_sentence_carries_no_summary_label_or_figure():
    # Descrierea și eticheta pot purta cifre despre vizitatori; propoziția nu le citează.
    summary = "Zona Arena are 4.812 oameni, 97% din capacitate"
    found = run([problem(summary=summary, severity=0.8)], last=ago(1000))
    worse = run([problem(summary=summary, severity=0.9)], {VEST: 0.7}, last=ago(1000))
    urgent = run(incidents=[incident(label="Leșin la Arena, 312 oameni în jur")], last=ago(1))
    for trigger, text in ((found, summary), (worse, summary),
                          (urgent, "Leșin la Arena, 312 oameni în jur")):
        sentence = trigger.sentence()
        assert text not in sentence
        for figure in ("4.812", "4812", "97", "312", "0.8", "0.9"):
            assert figure not in sentence
        # Singurele cifre sunt cele din id.
        assert not re.search(r"\d", re.sub(r"„[^”]*”", "", sentence))


def test_settings_come_from_the_environment():
    # Configurarea se citește la import, deci într-un proces nou.
    script = "from festflow.services import agent_triggers as t; print(repr(t.settings()))"
    environment = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://x:x@127.0.0.1:1/x",
        "REDIS_URL": "redis://127.0.0.1:1/0",
        "AGENT_TRIGGER_SEVERITY": "0.5",
        "AGENT_WORSENED_BY": "0.2",
        "AGENT_HEARTBEAT_SECONDS": "300",
        "AGENT_MIN_GAP_SECONDS": "30",
    }
    result = subprocess.run([sys.executable, "-c", script], cwd=BACKEND, env=environment,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == repr(TriggerSettings(0.5, 0.2, 300, 30))


def test_default_settings_match_the_design():
    assert agent_triggers.settings() == TriggerSettings(0.6, 0.15, 600, 60)


# --- fără I/O, fără ceas, fără mediu ---

FORBIDDEN_MODULES = {
    "os", "time", "random", "socket", "asyncio", "subprocess", "httpx", "redis", "sqlalchemy",
    "psycopg", "pathlib", "anthropic", "festflow.db", "festflow.models", "festflow.services.clock",
    "festflow.services.agent_model",
}  # fmt: skip
FORBIDDEN_CALLS = {"open", "print", "input", "now", "utcnow", "today", "getenv", "sleep", "time",
                   "monotonic"}


def assert_pure(module: Path, readers: set[str]) -> None:
    tree = ast.parse(module.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert not {alias.name for alias in node.names} & FORBIDDEN_MODULES
        if isinstance(node, ast.ImportFrom):
            assert node.module not in FORBIDDEN_MODULES
            assert node.module is None or not node.module.startswith("festflow.services.")
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            assert name not in FORBIDDEN_CALLS, name
        if isinstance(node, ast.Name | ast.Attribute):
            assert "environ" not in {getattr(node, "id", ""), getattr(node, "attr", "")}
    found = {
        function.name
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef)
        for node in ast.walk(function)
        if isinstance(node, ast.Name) and node.id == "config"
    }
    assert found == readers


def test_the_module_reads_no_clock_environment_or_files():
    # Setările se citesc doar în `settings()`; `pick` le primește.
    assert_pure(MODULE, {"settings"})


def test_pick_runs_without_io(monkeypatch):
    def blocked(*arguments, **keywords):
        raise AssertionError("I/O în declanșatori")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr("builtins.open", blocked)
    monkeypatch.setattr(subprocess, "Popen", blocked)
    run([problem()], {VEST: 0.1}, [incident()], last=ago(10)).decision_trigger()
    run(last=ago(1000)).sentence()
