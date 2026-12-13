"""The backend's command queue (task S2, queue half, „coada de comenzi”): how one
`SimulationCommand` becomes an engine command and a `CommandResult` (`inbox.py`), and how
the publisher and the control room read the queue and answer each command exactly once.

Results are validated against `contracts/schemas/command-result.schema.json`, the
standalone `CommandResult` that `contracts/scripts/build.py` generates from
`contracts/openapi.yaml`, so its `$ref`s are already resolved.

Three engine pieces are not merged yet: the journal (`Engine.command(c, issuer=…,
decision_id=…)`), the staff orders (`staff_send`, `staff_free`, `CommandError.code`) and
the notifications (`notify`). `StubEngine` below adds them to a real engine exactly as
their task cards specify, so the mapping of `move_staff`, `release_staff` and
`notify_visitors` is tested now; the same tests on the real engine are written too and
skip while `inbox.engine_supports` says the engine does not have them.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import os
import re
import shlex
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import jsonschema
import pytest

from festflow_sim import inbox
from festflow_sim import publisher as publisher_mod
from festflow_sim.engine import CommandError, notify
from festflow_sim.engine.core import STAFF
from festflow_sim.operations import build_picture
from festflow_sim.publisher import COMMANDS_PATH, OPERATIONS_PATH, Publisher
from festflow_sim.server import ControlRoom
from test_engine import LINEUP, digest, make
from test_server import wait_for

ROOT = Path(__file__).resolve().parents[2]
RESULT_SCHEMA = json.loads(
    (ROOT / "contracts" / "schemas" / "command-result.schema.json").read_text("utf-8")
)
RESULT_VALIDATOR = jsonschema.Draft202012Validator(
    RESULT_SCHEMA, format_checker=jsonschema.FormatChecker()
)
COMMAND_SCHEMA = json.loads(
    (ROOT / "contracts" / "schemas" / "simulation-command.schema.json").read_text("utf-8")
)
COMMAND_VALIDATOR = jsonschema.Draft202012Validator(
    COMMAND_SCHEMA, format_checker=jsonschema.FormatChecker()
)
EXAMPLES = ROOT / "contracts" / "examples" / "commands"
EVENT = LINEUP.event_id
RUN = "run-inbox-test"
# Every simulator code in the contract's `Refusal` description.
SIMULATOR_CODES = {
    "stale_run",
    "unknown_place",
    "unsupported_place",
    "no_staff_available",
    "unreachable",
    "post_locked",
    "nothing_to_release",
    "out_of_range",
    "finished",
    "unsupported_action",
    "conflict",
    "invalid_command",
}
KINDS = {
    "move_staff",
    "release_staff",
    "set_gate_lanes",
    "set_gate_open",
    "set_stand_servers",
    "set_stand_open",
    "set_zone_closed",
    "set_path_closed",
    "notify_visitors",
    "set_dispatcher",
}


def example(name: str) -> dict:
    return json.loads((EXAMPLES / f"{name}.json").read_text("utf-8"))


def command(action: dict, run_id: str | None = RUN, issuer: str = "agent", **extra) -> dict:
    """A `SimulationCommand` as the backend lists it, valid against the contract."""
    c = {
        "id": str(uuid.uuid4()),
        "sequence": extra.pop("sequence", 1),
        "event_id": EVENT,
        "issuer": issuer,
        "decision_id": extra.pop("decision_id", str(uuid.uuid4())),
        "action": action,
        "status": "pending",
        "created_at": "2026-12-13T09:14:07Z",
    }
    if run_id is not None:
        c["run_id"] = run_id
    c.update(extra)
    return c


def invalid(result: dict) -> list[str]:
    return [error.message[:160] for error in RESULT_VALIDATOR.iter_errors(result)]


def staff_labels(e) -> list[str]:
    return sorted({a.label for a in e.agents if a.kind == STAFF})


def names_staff(text: str, labels: list[str]) -> bool:
    return any(re.search(rf"(?<!\w){re.escape(label)}(?!\w)", text) for label in labels)


def state(e) -> tuple:
    """Everything a refused command must leave alone: the world (frame, totals, counts)
    and the operations picture (gates, stands, closures, dispatcher, staff)."""
    p = build_picture(e, event_id=EVENT, run_id="x")
    p.pop("as_of")
    return digest(e), json.dumps(p, sort_keys=True)


def controls(e) -> dict:
    """The part of the operations picture an action and its inverse change."""
    p = build_picture(e, event_id=EVENT, run_id="x")
    return {
        "gates": [(g["gate_id"], g["open"], g["base_lanes"]) for g in p["gates"]],
        "stands": p["stands"],
        "closed_zone_ids": p["closed_zone_ids"],
        "closed_path_ids": p["closed_path_ids"],
        "dispatcher": p["dispatcher"]["enabled"],
    }


def inverse(action: dict, result: dict, command_id: str) -> dict | None:
    """The inverse action built from `previous_*`, as the backend builds it."""
    effect = result.get("effect", {})
    kind = action["kind"]
    if kind == "move_staff":
        return {"kind": "release_staff", "command_id": command_id}
    if kind == "set_gate_lanes":
        return {**action, "lanes": effect["previous_lanes"]}
    if kind == "set_stand_servers":
        return {**action, "servers": effect["previous_servers"]}
    if kind in ("set_gate_open", "set_stand_open"):
        return {**action, "open": effect["previous_open"]}
    if kind in ("set_zone_closed", "set_path_closed"):
        return {**action, "closed": effect["previous_closed"]}
    if kind == "set_dispatcher":
        return {**action, "enabled": effect["previous_enabled"]}
    return None


# ---------------------------------------------------------------------- the stub engine


class CodedError(CommandError):
    """`CommandError` with the `code` keyword the staff-orders task adds (S2e)."""

    def __init__(self, text: str, code: str = "invalid_command"):
        super().__init__(text)
        self.code = code


class StubEngine:
    """A real engine plus the three pieces still in other hands, as their cards specify:
    `command(c, issuer=, decision_id=)` (the journal), `staff_send`/`staff_free` with
    `CommandError.code` (S2e) and `notify` (S3a). Who is free, which places are locked or
    unreachable and how many phones an audience has are set by the test, so every code
    can be produced on purpose. Everything else goes to the real engine."""

    def __init__(self, engine, free: dict | None = None):
        self._e = engine
        self.free = dict(free or {"poarta": 3, "securitate": 3, "medical": 2})
        self.orders: dict[str, dict] = {}
        self.calls: list[tuple[dict, str, str | None]] = []
        self.locked: set[str] = set()  # gate ids whose wait is over the target
        self.unreachable: set[str] = set()  # destinations behind a closed alley
        # incident id -> {"roles": (...), "missing": n}: active incidents answered by people
        self.incidents: dict[str, dict] = {}
        self.phones: dict[str, int] = {}  # audience key -> phones reached
        self.leak_label = ""  # a staff label this stub wrongly puts in one refusal

    def __getattr__(self, name):
        return getattr(self._e, name)

    def command(self, c: dict, issuer: str = "human", decision_id: str | None = None) -> dict:
        self.calls.append((dict(c), issuer, decision_id))
        name = c.get("cmd")
        if name in ("staff_send", "staff_free", "notify"):
            if self._e.t >= self._e.end_t:
                raise CodedError("Seara s-a încheiat.", "finished")
            return getattr(self, f"_cmd_{name}")(c)
        return self._e.command(c)

    def _known(self, place: dict) -> bool:
        w = self._e.world
        kind, pid = place.get("kind"), place.get("id")
        return {
            "gate": pid in w.gate_index,
            "zone": pid in w.zone_index,
            "path": pid in w.edge_index,
            "incident": pid in self.incidents,
            "poi": pid in self._e.stand_index,
        }.get(kind, False)

    def _cmd_staff_send(self, c: dict) -> dict:
        role, count, to, origin = c.get("role"), c.get("count"), c.get("to"), c.get("from")
        order = c.get("order")
        if role not in self.free:
            raise CodedError(f"rol necunoscut: {role}")
        if not isinstance(order, str) or not order or order in self.orders:
            raise CodedError("ordinul are deja un id folosit")
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 20:
            raise CodedError("count: între 1 și 20", "out_of_range")
        if not isinstance(to, dict) or not self._known(to):
            raise CodedError("locul nu există", "unknown_place")
        if to["kind"] == "poi":
            raise CodedError("un stand nu este o destinație pentru personal", "unsupported_place")
        if origin is not None:
            if origin.get("kind") == "incident":
                raise CodedError("un incident nu este un loc de plecare", "unsupported_place")
            if not self._known(origin):
                raise CodedError("locul de plecare nu există", "unknown_place")
            if origin == to:
                raise CodedError("plecarea și destinația sunt același loc")
            if origin["id"] in self.locked:
                raise CodedError("de la această poartă nu pleacă nimeni acum", "post_locked")
        if to["kind"] == "incident":
            incident = self.incidents[to["id"]]
            if role not in incident["roles"]:
                raise CodedError("incidentul nu primește acest rol", "unsupported_place")
            if count > incident["missing"]:
                raise CodedError("incidentul are deja destui oameni pe drum", "conflict")
        if count > self.free[role]:
            text = f"Sunt liberi doar {self.free[role]} oameni cu acest rol."
            if self.leak_label:
                text = f"{self.leak_label} nu poate pleca. {text}"
            raise CodedError(text, "no_staff_available")
        if to["id"] in self.unreachable:
            raise CodedError("locul nu poate fi atins: aleea este închisă", "unreachable")
        self.free[role] -= count
        self.orders[order] = {"role": role, "pinned": count, "to": dict(to)}
        return {"moved": count, "order": order}

    def _cmd_staff_free(self, c: dict) -> dict:
        order = self.orders.get(c.get("order"))
        if order is None or order["pinned"] == 0:
            raise CodedError("comanda nu mai are oameni fixați", "nothing_to_release")
        released, order["pinned"] = order["pinned"], 0
        self.free[order["role"]] += released
        return {"released": released}

    def _cmd_notify(self, c: dict) -> dict:
        audience = c.get("audience")
        if not isinstance(audience, dict) or len(audience) != 1:
            raise CommandError("audience: exact una dintre zone, stand, gate, region, all")
        key = json.dumps(audience, sort_keys=True)
        return {"notification_id": 1, "notified": self.phones.get(key, 0), "groups": 0}

    def snapshot(self) -> tuple:
        return (
            state(self._e),
            json.dumps(self.free, sort_keys=True),
            json.dumps(self.orders, sort_keys=True),
        )


def stub(**kwargs) -> StubEngine:
    return StubEngine(make("seara-provocari"), **kwargs)


# ---------------------------------------------------------------------- staging


def test_engine_supports_reads_what_the_engine_has():
    real = inbox.engine_supports(make("teren-gol"))
    assert set(real) == {"issuer", "staff_orders", "notify"}
    assert all(isinstance(v, bool) for v in real.values())
    assert inbox.engine_supports(stub()) == {
        "issuer": True,
        "staff_orders": True,
        "notify": True,
    }


def test_without_the_journal_the_engine_is_called_plainly():
    e = make("teren-gol")
    calls = []
    original = e.command

    @functools.wraps(original)
    def plain(c):
        calls.append(c)
        return original(c)

    e.command = plain
    result = inbox.apply(e, command({"kind": "set_dispatcher", "enabled": False}), RUN)
    assert result["status"] == "applied" and calls == [
        {"cmd": "set", "key": "dispatcher", "value": False}
    ]


def test_with_the_journal_the_issuer_and_the_decision_reach_the_engine():
    e = stub()
    c = command({"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 3}, issuer="human")
    assert inbox.apply(e, c, RUN)["status"] == "applied"
    assert e.calls == [
        ({"cmd": "gate", "id": "poarta-vest", "lanes": 3}, "human", c["decision_id"])
    ]


# ---------------------------------------------------------------------- 1. every kind, applied


def _real_cases() -> list[tuple[str, dict, callable]]:
    """(name, action, read the engine's value of what the action sets)."""

    def gate(gid):
        return lambda e: e.gates[e.world.gate_index[gid]]

    def stand(pid):
        return lambda e: e.stand_index[pid]

    return [
        (
            "set_gate_lanes",
            example("set-gate-lanes")["action"],
            lambda e: gate("poarta-vest")(e).lanes,
        ),
        (
            "set_gate_open",
            example("set-gate-open")["action"],
            lambda e: gate("poarta-est")(e).open,
        ),
        (
            "set_stand_servers",
            example("set-stand-servers")["action"],
            lambda e: int(e.q_servers[stand("cafenea-tanz")(e)]),
        ),
        (
            "set_stand_open",
            {"kind": "set_stand_open", "poi_id": "mancare-famous-waffles-2", "open": False},
            lambda e: bool(e.q_open[stand("mancare-famous-waffles-2")(e)]),
        ),
        (
            "set_zone_closed",
            example("set-zone-closed")["action"],
            lambda e: bool(e.zone_closed[e.world.zone_index["arena"]]),
        ),
        (
            "set_path_closed",
            example("set-path-closed")["action"],
            lambda e: bool(e.edge_closed[e.world.edge_index["j-sud--j-arena"]]),
        ),
        (
            "set_dispatcher",
            example("set-dispatcher")["action"],
            lambda e: bool(e.s["dispatcher"]),
        ),
    ]


PREVIOUS = {
    "set_gate_lanes": ("previous_lanes", "lanes"),
    "set_gate_open": ("previous_open", "open"),
    "set_stand_servers": ("previous_servers", "servers"),
    "set_stand_open": ("previous_open", "open"),
    "set_zone_closed": ("previous_closed", "closed"),
    "set_path_closed": ("previous_closed", "closed"),
    "set_dispatcher": ("previous_enabled", "enabled"),
}


@pytest.mark.parametrize("name,action,read", _real_cases(), ids=[c[0] for c in _real_cases()])
def test_every_kind_the_engine_has_is_applied_with_its_previous_value(name, action, read):
    e = make("seara-provocari")
    e.run_until(1800)
    c = command(action)
    assert not list(COMMAND_VALIDATOR.iter_errors(c))
    before = read(e)
    result = inbox.apply(e, c, RUN)
    assert invalid(result) == [] and result["status"] == "applied", result
    assert result["applied_at"] == e.iso()
    field, asked = PREVIOUS[name]
    assert result["effect"] == {field: before}
    assert read(e) == action[asked]


def test_move_and_release_on_the_stub_engine():
    e = stub()
    c = command(example("move-staff")["action"])
    result = inbox.apply(e, c, RUN)
    assert invalid(result) == [] and result == {
        "status": "applied",
        "applied_at": e.iso(),
        "effect": {"staff_moved": 2},
    }
    sent = e.calls[-1][0]
    assert sent == {
        "cmd": "staff_send",
        "role": "poarta",
        "count": 2,
        "to": {"kind": "gate", "id": "poarta-vest"},
        "from": {"kind": "gate", "id": "poarta-arena"},
        "order": c["id"],
    }
    assert e.calls[-1][1:] == ("agent", c["decision_id"])
    released = inbox.apply(e, command({"kind": "release_staff", "command_id": c["id"]}), RUN)
    assert invalid(released) == [] and released["effect"] == {"staff_moved": 2}
    assert e.calls[-1][0] == {"cmd": "staff_free", "order": c["id"]}


@pytest.mark.parametrize(
    "role,engine_role", [("gate", "poarta"), ("security", "securitate"), ("medical", "medical")]
)
def test_roles_are_translated(role, engine_role):
    e = stub()
    action = {"kind": "move_staff", "role": role, "count": 1, "to": {"kind": "zone", "id": "arena"}}
    assert inbox.apply(e, command(action), RUN)["status"] == "applied"
    assert e.calls[-1][0]["role"] == engine_role and "from" not in e.calls[-1][0]


def test_notify_on_the_stub_engine():
    e = stub()
    e.phones[json.dumps({"zone": "beraria"})] = 214
    c = command(example("notify-visitors")["action"])
    result = inbox.apply(e, c, RUN)
    assert invalid(result) == [] and result["effect"] == {
        "notified": {"hidden": False, "value": 214}
    }
    sent = e.calls[-1][0]
    assert sent["cmd"] == "notify"
    assert sent["audience"] == {"zone": "beraria"} and sent["suggest"] == {"zone": "food-corner"}
    assert sent["text"] == c["action"]["message"]


@pytest.mark.parametrize(
    "target,audience",
    [
        ({"kind": "zone", "id": "arena"}, {"zone": "arena"}),
        ({"kind": "gate", "id": "poarta-vest"}, {"gate": "poarta-vest"}),
        ({"kind": "poi", "id": "cafenea-tanz"}, {"stand": "senzor-cafenea-tanz"}),
        ({"kind": "zone", "id": "perimetru"}, {"all": True}),
    ],
)
def test_notify_audiences(target, audience):
    e = stub()
    action = {"kind": "notify_visitors", "target": target, "message": "Test"}
    result = inbox.apply(e, command(action), RUN)
    assert result["status"] == "applied", result
    assert e.calls[-1][0]["audience"] == audience and "suggest" not in e.calls[-1][0]


def test_notify_text_is_cut_to_what_the_engine_takes():
    e = stub()
    text = "Ă" * 200  # the contract and the engine's `notify` both stop at 180
    action = {"kind": "notify_visitors", "target": {"kind": "zone", "id": "arena"}, "message": text}
    assert inbox.apply(e, command(action), RUN)["status"] == "applied"
    assert len(e.calls[-1][0]["text"]) == inbox.NOTIFY_TEXT_MAX == notify.TEXT_MAX == 180


@pytest.mark.skipif(
    not inbox.engine_supports(make("teren-gol"))["staff_orders"],
    reason="motorul nu are încă staff_send și staff_free (S2e)",
)
def test_move_and_release_on_the_real_engine():
    e = make("seara-provocari")
    e.run_until(3600)
    free_before = e.staffing_status()["free"]["poarta"]
    c = command(
        {
            "kind": "move_staff",
            "role": "gate",
            "count": 1,
            "to": {"kind": "gate", "id": "poarta-vest"},
        }
    )
    result = inbox.apply(e, c, RUN)
    assert invalid(result) == [] and result["effect"] == {"staff_moved": 1}, result
    assert e.staffing_status()["free"]["poarta"] == free_before - 1
    released = inbox.apply(e, command({"kind": "release_staff", "command_id": c["id"]}), RUN)
    assert released["effect"] == {"staff_moved": 1}, released


@pytest.mark.skipif(
    not inbox.engine_supports(make("teren-gol"))["notify"],
    reason="motorul nu are încă notify (S3a)",
)
def test_notify_on_the_real_engine():
    e = make("seara-provocari")
    e.run_until(4 * 3600)
    result = inbox.apply(e, command(example("notify-visitors")["action"]), RUN)
    assert invalid(result) == [] and result["status"] == "applied", result
    assert "notified" in result["effect"]


def test_without_the_pieces_staff_and_notify_are_unsupported_for_now():
    e = make("teren-gol")
    supports = inbox.engine_supports(e)
    for action, piece in (
        (example("move-staff")["action"], "staff_orders"),
        ({"kind": "release_staff", "command_id": str(uuid.uuid4())}, "staff_orders"),
        (example("notify-visitors")["action"], "notify"),
    ):
        if supports[piece]:
            continue
        before = state(e)
        result = inbox.apply(e, command(action), RUN)
        assert invalid(result) == [] and result["reason"]["code"] == "unsupported_action"
        assert state(e) == before
        if action["kind"] != "notify_visitors":
            assert "personal" in result["reason"]["message"]


def test_describing_a_malformed_action_never_raises():
    """The log line and the page describe whatever the queue holds: fields of a type the
    contract does not allow get a neutral text, and the command itself is refused."""
    e = make("teren-gol")
    broken = [
        {"kind": "move_staff", "role": ["gate"], "count": 1, "to": {"kind": "gate", "id": "x"}},
        {"kind": "move_staff", "role": "gate", "count": 1, "to": {"kind": [], "id": {}}},
        {"kind": "move_staff", "role": {"a": 1}, "count": [], "to": [], "from": {"kind": {}}},
        {"kind": "set_gate_lanes", "gate_id": ["poarta-est"], "lanes": 3},
        {"kind": "set_zone_closed", "zone_id": {"x": 1}, "closed": True},
        {"kind": "notify_visitors", "target": {"kind": [1], "id": [2]}, "message": 5},
        {"kind": ["x"]},
        [],
        None,
    ]
    for action in broken:
        text = inbox.describe(e, action)
        assert isinstance(text, str) and text
        c = command(action) if isinstance(action, dict) else {"id": "x", "action": action}
        before = state(e)
        result = inbox.apply(e, c, RUN)
        assert result["status"] == "refused" and state(e) == before
        level, kind, line = inbox.log_entry(e, c, result)
        assert level == "warn" and isinstance(line, str) and line


# ---------------------------------------------------------------------- 2. undo round trip


def test_every_action_and_its_inverse_bring_the_world_back():
    e = make("seara-provocari")
    e.run_until(1800)
    for name, action, _ in _real_cases():
        before = controls(e)
        c = command(action)
        result = inbox.apply(e, c, RUN)
        assert result["status"] == "applied", (name, result)
        assert controls(e) != before, name
        undo = inbox.apply(e, command(inverse(action, result, c["id"])), RUN)
        assert undo["status"] == "applied" and controls(e) == before, name


def test_move_and_its_release_bring_the_stub_back():
    e = stub()
    before = e.snapshot()[1:]
    c = command(example("move-staff")["action"])
    result = inbox.apply(e, c, RUN)
    assert e.snapshot()[1:] != before
    inbox.apply(e, command(inverse(c["action"], result, c["id"])), RUN)
    assert json.loads(e.snapshot()[1]) == json.loads(before[0])  # everyone free again


# ---------------------------------------------------------------------- 3. already in force


def test_asking_for_the_state_already_in_force_is_applied():
    e = make("seara-provocari")
    action = {"kind": "set_gate_open", "gate_id": "poarta-vest", "open": True}
    result = inbox.apply(e, command(action), RUN)
    assert invalid(result) == []
    assert result == {"status": "applied", "applied_at": e.iso(), "effect": {"previous_open": True}}
    lanes = e.gates[e.world.gate_index["poarta-vest"]].lanes
    action = {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": lanes}
    assert inbox.apply(e, command(action), RUN)["effect"] == {"previous_lanes": lanes}


# ---------------------------------------------------------------------- 4. every refusal code


def _ended(e):
    e.run_until(e.end_t)
    return e


def _gate_failure(e):
    e.command({"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-est", "duration_s": 900})
    return e


def _no_one_free(e):
    e.free["poarta"] = 1
    return e


def _locked(e):
    e.locked.add("poarta-arena")
    return e


def _behind_closure(e):
    e.unreachable.add("poarta-vest")
    return e


def _incident(e):
    e.incidents["incident-3"] = {"roles": ("medical",), "missing": 1}
    return e


GATE = {"kind": "gate", "id": "poarta-vest"}
REFUSALS = [
    # (code, how the engine is prepared, the action, the command's run_id)
    ("stale_run", None, {"kind": "set_dispatcher", "enabled": False}, "another-run"),
    ("unknown_place", None, {"kind": "set_gate_lanes", "gate_id": "poarta-x", "lanes": 3}, RUN),
    (
        "unknown_place",
        None,
        {"kind": "set_gate_open", "gate_id": "poarta-personal", "open": False},
        RUN,
    ),
    (
        "unknown_place",
        None,
        {"kind": "set_stand_servers", "poi_id": "nu-exista", "servers": 3},
        RUN,
    ),
    ("unknown_place", None, {"kind": "set_stand_open", "poi_id": "nu-exista", "open": False}, RUN),
    (
        "unknown_place",
        None,
        {"kind": "set_zone_closed", "zone_id": "nu-exista", "closed": True},
        RUN,
    ),
    ("unknown_place", None, {"kind": "set_path_closed", "path_id": "a--b", "closed": True}, RUN),
    (
        "unsupported_place",
        None,
        {"kind": "set_zone_closed", "zone_id": "perimetru", "closed": True},
        RUN,
    ),
    ("out_of_range", None, {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 41}, RUN),
    ("out_of_range", None, {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 0}, RUN),
    (
        "out_of_range",
        None,
        {"kind": "set_stand_servers", "poi_id": "cafenea-tanz", "servers": 0},
        RUN,
    ),
    (
        "out_of_range",
        None,
        {"kind": "set_stand_servers", "poi_id": "cafenea-tanz", "servers": 41},
        RUN,
    ),
    ("finished", _ended, {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 3}, RUN),
    ("unsupported_action", None, {"kind": "teleport_staff", "count": 1}, RUN),
    (
        "conflict",
        _gate_failure,
        {"kind": "set_gate_open", "gate_id": "poarta-est", "open": True},
        RUN,
    ),
    (
        "invalid_command",
        None,
        {"kind": "set_gate_open", "gate_id": "poarta-vest", "open": "da"},
        RUN,
    ),
    (
        "invalid_command",
        None,
        {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 2.5},
        RUN,
    ),
    ("invalid_command", None, {"kind": "set_dispatcher"}, RUN),
]
STUB_REFUSALS = [
    (
        "no_staff_available",
        _no_one_free,
        {"kind": "move_staff", "role": "gate", "count": 2, "to": GATE},
    ),
    (
        "unreachable",
        _behind_closure,
        {"kind": "move_staff", "role": "gate", "count": 1, "to": GATE},
    ),
    (
        "post_locked",
        _locked,
        {
            "kind": "move_staff",
            "role": "gate",
            "count": 1,
            "from": {"kind": "gate", "id": "poarta-arena"},
            "to": GATE,
        },
    ),
    ("nothing_to_release", None, {"kind": "release_staff", "command_id": str(uuid.uuid4())}),
    (
        "unsupported_place",
        None,
        {
            "kind": "move_staff",
            "role": "gate",
            "count": 1,
            "to": {"kind": "poi", "id": "cafenea-tanz"},
        },
    ),
    (
        "unsupported_place",
        _incident,
        {
            "kind": "move_staff",
            "role": "gate",
            "count": 1,
            "to": {"kind": "incident", "id": "incident-3"},
        },
    ),
    (
        "conflict",
        _incident,
        {
            "kind": "move_staff",
            "role": "medical",
            "count": 2,
            "to": {"kind": "incident", "id": "incident-3"},
        },
    ),
    (
        "unknown_place",
        None,
        {
            "kind": "move_staff",
            "role": "gate",
            "count": 1,
            "to": {"kind": "incident", "id": "incident-9"},
        },
    ),
    ("out_of_range", None, {"kind": "move_staff", "role": "gate", "count": 21, "to": GATE}),
    ("finished", _ended, {"kind": "move_staff", "role": "gate", "count": 1, "to": GATE}),
    (
        "invalid_command",
        None,
        {"kind": "move_staff", "role": "gate", "count": 1, "from": GATE, "to": GATE},
    ),
    (
        "unknown_place",
        None,
        {"kind": "notify_visitors", "target": {"kind": "zone", "id": "nu-exista"}, "message": "x"},
    ),
    (
        "unsupported_place",
        None,
        {
            "kind": "notify_visitors",
            "target": {"kind": "path", "id": "j-sud--j-arena"},
            "message": "x",
        },
    ),
    (
        "unsupported_place",
        None,
        {
            "kind": "notify_visitors",
            "target": {"kind": "zone", "id": "arena"},
            "suggest": {"kind": "gate", "id": "poarta-vest"},
            "message": "x",
        },
    ),
    (
        "conflict",
        lambda e: e._e.command({"cmd": "zone", "id": "beraria", "closed": True}) and e,
        {
            "kind": "notify_visitors",
            "target": {"kind": "zone", "id": "arena"},
            "suggest": {"kind": "zone", "id": "beraria"},
            "message": "x",
        },
    ),
]


@pytest.mark.parametrize(
    "code,prepare,action,run_id", REFUSALS, ids=[f"{r[0]}-{r[2]['kind']}" for r in REFUSALS]
)
def test_each_refusal_on_the_real_engine_changes_nothing(code, prepare, action, run_id):
    e = make("seara-provocari")
    e.run_until(1800)
    if prepare:
        e = prepare(e)
    before = state(e)
    result = inbox.apply(e, command(action, run_id=run_id), RUN)
    assert invalid(result) == [], result
    assert result["status"] == "refused" and result["reason"]["code"] == code, result
    assert result["applied_at"] == e.iso()
    assert 0 < len(result["reason"]["message"]) <= inbox.MESSAGE_MAX
    assert state(e) == before


@pytest.mark.parametrize(
    "code,prepare,action", STUB_REFUSALS, ids=[f"{r[0]}-{r[2]['kind']}" for r in STUB_REFUSALS]
)
def test_each_refusal_of_the_staged_pieces_changes_nothing(code, prepare, action):
    e = stub()
    e.run_until(1800)
    if prepare:
        e = prepare(e)
    before = e.snapshot()
    result = inbox.apply(e, command(action), RUN)
    assert invalid(result) == [], result
    assert result["status"] == "refused" and result["reason"]["code"] == code, result
    assert e.snapshot() == before


def test_every_simulator_code_of_the_contract_is_produced():
    produced = {r[0] for r in REFUSALS} | {r[0] for r in STUB_REFUSALS}
    assert produced == SIMULATOR_CODES
    # The contract's own list, read from `Refusal`, is the one this test names.
    text = RESULT_SCHEMA["$defs"]["Refusal"]["description"]
    simulator_part = text.split("Coduri ale limitelor")[0]
    named = set(re.findall(r"`([a-z_]+)`", simulator_part)) - {"code", "message", "kind"}
    assert named == SIMULATOR_CODES


def test_a_second_release_finds_nothing():
    e = stub()
    c = command(example("move-staff")["action"])
    inbox.apply(e, c, RUN)
    release = {"kind": "release_staff", "command_id": c["id"]}
    assert inbox.apply(e, command(release), RUN)["status"] == "applied"
    assert inbox.apply(e, command(release), RUN)["reason"]["code"] == "nothing_to_release"


def test_a_command_without_run_id_is_applied():
    e = make("teren-gol")
    result = inbox.apply(e, command({"kind": "set_dispatcher", "enabled": False}, run_id=None), RUN)
    assert result["status"] == "applied"


def test_an_engine_defect_is_refused_logged_and_survived(capsys):
    e = make("teren-gol")

    def broken(c):
        raise ZeroDivisionError("boom")

    e.command = broken
    result = inbox.apply(e, command({"kind": "set_dispatcher", "enabled": False}), RUN)
    assert invalid(result) == [] and result["reason"]["code"] == "invalid_command"
    assert "boom" not in result["reason"]["message"]
    entry = e.log_entries[-1]
    assert entry["level"] == "error" and "ZeroDivisionError" in entry["text"]


def test_an_unknown_code_from_the_engine_is_not_passed_on():
    e = stub()

    def odd(c, issuer="human", decision_id=None):
        raise CodedError("ceva", "Nu E Un Cod")

    e.command = odd
    result = inbox.apply(e, command({"kind": "set_dispatcher", "enabled": False}), RUN)
    assert invalid(result) == [] and result["reason"]["code"] == "invalid_command"


# ---------------------------------------------------------------------- 5. hidden counts


@pytest.mark.parametrize(
    "n,expected",
    [
        (0, {"hidden": False, "value": 0}),
        (1, {"hidden": True}),
        (5, {"hidden": True}),
        (9, {"hidden": True}),
        (10, {"hidden": False, "value": 10}),
        (214, {"hidden": False, "value": 214}),
    ],
)
def test_counts_of_one_to_nine_are_hidden(n, expected):
    assert inbox.notified_count(n) == expected
    e = stub()
    e.phones[json.dumps({"zone": "arena"})] = n
    action = {"kind": "notify_visitors", "target": {"kind": "zone", "id": "arena"}, "message": "x"}
    result = inbox.apply(e, command(action), RUN)
    assert invalid(result) == [] and result["effect"] == {"notified": expected}


# ---------------------------------------------------------------------- 6. messages


def test_a_message_that_names_a_staff_member_is_replaced():
    e = stub()
    label = staff_labels(e)[0]
    e.leak_label = label
    e.free["poarta"] = 0
    action = {"kind": "move_staff", "role": "gate", "count": 1, "to": GATE}
    result = inbox.apply(e, command(action), RUN)
    assert result["reason"]["code"] == "no_staff_available"
    assert not names_staff(result["reason"]["message"], staff_labels(e))


def test_messages_are_cut_to_300_characters():
    e = stub()

    def wordy(c, issuer="human", decision_id=None):
        raise CodedError("ă" * 1000, "conflict")

    e.command = wordy
    result = inbox.apply(e, command({"kind": "set_dispatcher", "enabled": False}), RUN)
    assert len(result["reason"]["message"]) == inbox.MESSAGE_MAX and invalid(result) == []


def _mixed_actions(k: int) -> dict:
    gates = ["poarta-vest", "poarta-est", "poarta-arena", "poarta-x"]
    choices = [
        {"kind": "set_gate_lanes", "gate_id": gates[k % 4], "lanes": [1, 3, 41, 5][k % 4]},
        {"kind": "set_gate_open", "gate_id": gates[k % 3], "open": k % 2 == 0},
        {"kind": "set_stand_servers", "poi_id": "cafenea-tanz", "servers": k % 6},
        {"kind": "set_stand_open", "poi_id": ["cafenea-tanz", "x"][k % 2], "open": k % 3 == 0},
        {
            "kind": "set_zone_closed",
            "zone_id": ["beraria", "perimetru"][k % 2],
            "closed": k % 4 < 2,
        },
        {"kind": "set_path_closed", "path_id": "j-sud--j-arena", "closed": k % 2 == 1},
        {"kind": "set_dispatcher", "enabled": k % 3 != 0},
        {
            "kind": "move_staff",
            "role": ["gate", "security", "medical"][k % 3],
            "count": 1 + k % 4,
            "to": GATE,
        },
        {"kind": "release_staff", "command_id": str(uuid.uuid4())},
        {
            "kind": "notify_visitors",
            "target": {"kind": "zone", "id": "arena"},
            "suggest": {"kind": "zone", "id": "beraria"},
            "message": "Berăria are locuri",
        },
    ]
    return choices[k % len(choices)]


@pytest.mark.parametrize("staged", [False, True], ids=["real", "stub"])
def test_no_staff_member_in_any_result_or_log_line_over_60_commands(staged):
    e = stub() if staged else make("seara-provocari")
    labels = staff_labels(e)
    start = len(e.log_entries)
    results = []
    codes = set()
    sent = []
    for k in range(60):
        e.run_until(min(e.end_t, e.t + 600))
        action = _mixed_actions(k)
        if action["kind"] == "release_staff" and sent:
            action = {"kind": "release_staff", "command_id": sent[k % len(sent)]}
        c = command(action, run_id=RUN if k % 17 else "old-run")
        result = inbox.apply(e, c, RUN)
        if action["kind"] == "move_staff":
            sent.append(c["id"])
        level, kind, text = inbox.log_entry(e, c, result)
        e.log(level, kind, text)
        assert invalid(result) == [], (k, result)
        results.append(result)
        codes.add(result.get("reason", {}).get("code", "applied"))
    assert len(codes) >= 5  # a real mix
    for result in results:
        assert len(result.get("reason", {}).get("message", "")) <= inbox.MESSAGE_MAX
        assert not names_staff(json.dumps(result, ensure_ascii=False), labels), result
    # The queue's own log lines. (The dispatcher's lines name the people it sends: they
    # stay in the control room, which shows individuals by design.)
    mine = [x for x in e.log_entries[start:] if x["kind"] in ("agent", "human")]
    assert len(mine) == 60 and {x["level"] for x in mine} <= {"info", "warn"}
    for entry in mine:
        assert not names_staff(entry["text"], labels), entry


def test_log_entries_name_their_issuer():
    e = make("teren-gol")
    applied = command({"kind": "set_dispatcher", "enabled": False}, issuer="human")
    refused = command({"kind": "set_gate_lanes", "gate_id": "poarta-x", "lanes": 2})
    assert inbox.log_entry(e, applied, inbox.apply(e, applied, RUN))[:2] == ("info", "human")
    level, kind, text = inbox.log_entry(e, refused, inbox.apply(e, refused, RUN))
    assert (level, kind) == ("warn", "agent") and "unknown_place" in text


# ---------------------------------------------------------------------- the fake queue


class CommandApi:
    """A fake API with the command queue as the backend's authors describe it: pending
    commands listed in `sequence` order after `after`; a result answered 200 (or the
    statuses planned for that command, in turn); an unknown command 404. Pictures get 204
    and everything else 200."""

    def __init__(self):
        self.lock = threading.Lock()
        self.commands: dict[str, dict] = {}  # id -> command, listed while pending
        self.sequence = 0
        self.gets: list[int] = []  # `after` of each list request
        self.results: list[tuple[float, str, dict, int]] = []  # (when, id, body, answer)
        self.plan: dict[str, list[int]] = {}  # command id -> statuses to answer, in turn
        self.keep_listed: set[str] = set()  # listed again after a 200, whatever `after`
        self.list_status = 200
        self.list_status_after: dict[int, int] = {}  # an `after` answered with this status
        self.shuffle = False
        self.pictures: list[tuple[float, dict]] = []
        self.paths: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, status: int, payload: dict | None) -> None:
                body = json.dumps(payload).encode() if payload is not None else b""
                self.send_response(status)
                if body:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_GET(self):  # noqa: N802
                url = urllib.parse.urlsplit(self.path)
                outer.paths.append(url.path)
                if url.path != COMMANDS_PATH:
                    self._send(200, {"puppets": []})
                    return
                after = int(urllib.parse.parse_qs(url.query).get("after", ["0"])[0])
                with outer.lock:
                    outer.gets.append(after)
                    status = outer.list_status_after.get(after, outer.list_status)
                    listed = sorted(
                        (
                            c
                            for c in outer.commands.values()
                            if c["sequence"] > after or c["id"] in outer.keep_listed
                        ),
                        key=lambda c: c["sequence"],
                    )[:100]
                if status != 200:
                    self._send(status, {"code": "x", "message": "nu"})
                    return
                if outer.shuffle:
                    listed = listed[1::2] + listed[0::2]
                self._send(200, {"commands": listed})

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                path = urllib.parse.urlsplit(self.path).path
                outer.paths.append(path)
                if path == OPERATIONS_PATH:
                    outer.pictures.append((time.monotonic(), body))
                    self._send(204, None)
                    return
                if path.startswith(COMMANDS_PATH + "/") and path.endswith("/result"):
                    command_id = path.split("/")[-2]
                    with outer.lock:
                        known = command_id in outer.commands or any(
                            r[1] == command_id for r in outer.results
                        )
                        planned = outer.plan.get(command_id)
                        status = planned.pop(0) if planned else (200 if known else 404)
                        outer.results.append((time.monotonic(), command_id, body, status))
                        if status == 200 and command_id not in outer.keep_listed:
                            outer.commands.pop(command_id, None)
                    if status == 200:
                        self._send(200, {"id": command_id, "status": body.get("status")})
                    else:
                        self._send(status, {"code": "x", "message": f"răspuns {status}"})
                    return
                self._send(200, {"accepted": 0, "duplicates": 0, "rejected": []})

            do_POST = do_PUT = _handle  # noqa: N815

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, action: dict, run_id: str | None, **extra) -> dict:
        with self.lock:
            self.sequence += 1
            c = command(action, run_id=run_id, sequence=self.sequence, **extra)
            c["queued_at"] = time.monotonic()  # for the test only; removed below
            stored = {k: v for k, v in c.items() if k != "queued_at"}
            self.commands[c["id"]] = stored
        return c

    def answered(self, command_id: str, status: int = 200) -> list[dict]:
        return [r[2] for r in list(self.results) if r[1] == command_id and r[3] == status]

    def posts(self, command_id: str) -> list[tuple[float, dict, int]]:
        return [(r[0], r[2], r[3]) for r in list(self.results) if r[1] == command_id]

    def close(self):
        self.server.shutdown()


def room_with(api: CommandApi, scenario: str = "seara-mica", **kwargs) -> ControlRoom:
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0, operations=True, **kwargs)
    return ControlRoom(scenario, publisher)


def pump(room: ControlRoom, condition, seconds: float = 5.0) -> bool:
    """The control room's loop, as far as the queue goes: drain the inbox at every turn."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        room.pull_commands()
        if condition():
            return True
        time.sleep(1 / 30)
    return False


def spy_on_engine(room: ControlRoom) -> list[dict]:
    """Every command the engine is asked to apply, from now on."""
    calls: list[dict] = []
    original = room.engine.command

    @functools.wraps(original)
    def spy(c, *args, **kwargs):
        calls.append(c)
        return original(c, *args, **kwargs)

    room.engine.command = spy
    return calls


# ---------------------------------------------------------------------- 7. exactly once


def test_the_same_command_read_three_times_is_applied_once():
    api = CommandApi()
    room = room_with(api)
    calls = spy_on_engine(room)
    c = api.add({"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 5}, room.run_uid)
    api.keep_listed.add(c["id"])  # the backend lists it again, as if its result were lost
    assert pump(room, lambda: len(api.answered(c["id"])) >= 3, seconds=8.0)
    room.publisher.close()
    answers = api.answered(c["id"])
    assert len(calls) == 1 and all(a == answers[0] for a in answers)
    assert answers[0]["effect"] == {"previous_lanes": 2}
    stats = room.status()["publisher"]
    assert stats["commands_applied"] == 1 and stats["commands_refused"] == 0
    assert len([x for x in room.engine.log_entries if x["kind"] == "agent"]) == 1


def test_a_failed_post_is_retried_and_the_command_not_applied_again():
    api = CommandApi()
    room = room_with(api)
    calls = spy_on_engine(room)
    c = api.add({"kind": "set_gate_open", "gate_id": "poarta-est", "open": False}, room.run_uid)
    api.plan[c["id"]] = [503, 503]
    assert pump(room, lambda: api.answered(c["id"]), seconds=10.0)
    room.publisher.close()
    posts = api.posts(c["id"])
    assert [p[2] for p in posts] == [503, 503, 200]
    assert all(p[1] == posts[0][1] for p in posts)  # the same result each time
    assert len(calls) == 1
    # The cursor stayed before the command until its result got a 200.
    with api.lock:
        gets = list(api.gets)
    assert c["sequence"] - 1 in gets and max(gets) <= c["sequence"]
    assert room.publisher.stats()["errors"] >= 1


def test_the_cursor_moves_only_after_a_200():
    api = CommandApi()
    room = room_with(api)
    first = api.add({"kind": "set_dispatcher", "enabled": False}, room.run_uid)
    second = api.add({"kind": "set_dispatcher", "enabled": True}, room.run_uid)
    api.plan[first["id"]] = [503] * 3
    assert pump(room, lambda: api.answered(second["id"]), seconds=8.0)
    with api.lock:
        before = list(api.gets)
    assert all(after < first["sequence"] for after in before)  # never past the unanswered one
    assert pump(room, lambda: api.answered(first["id"]), seconds=10.0)
    assert wait_for(lambda: api.gets and api.gets[-1] == second["sequence"], seconds=5.0)
    room.publisher.close()


def test_a_404_on_a_result_is_dropped_and_said_once():
    api = CommandApi()
    room = room_with(api)
    a = api.add({"kind": "set_dispatcher", "enabled": False}, room.run_uid)
    b = api.add({"kind": "set_dispatcher", "enabled": True}, room.run_uid)
    api.plan[a["id"]] = [404]
    api.plan[b["id"]] = [404]
    assert pump(room, lambda: len(api.results) >= 2, seconds=5.0)
    time.sleep(2.5)
    room.pull_commands()
    room.publisher.close()
    assert [p[2] for p in api.posts(a["id"])] == [404] and [p[2] for p in api.posts(b["id"])] == [
        404
    ]
    said = [x for x in room.engine.log_entries if x["kind"] == "publisher" and "404" in x["text"]]
    assert len(said) == 1 and said[0]["level"] == "warn"


@pytest.mark.parametrize("status,level", [(409, "error"), (422, "error")])
def test_a_409_or_422_on_a_result_is_logged_and_dropped(status, level):
    api = CommandApi()
    room = room_with(api)
    c = api.add({"kind": "set_dispatcher", "enabled": False}, room.run_uid)
    api.plan[c["id"]] = [status]
    assert pump(room, lambda: api.posts(c["id"]), seconds=5.0)
    time.sleep(1.5)
    assert pump(
        room,
        lambda: any(
            x["kind"] == "publisher" and str(status) in x["text"] for x in room.engine.log_entries
        ),
        seconds=3.0,
    )
    room.publisher.close()
    assert [p[2] for p in api.posts(c["id"])] == [status]  # never sent again
    entry = next(
        x for x in room.engine.log_entries if x["kind"] == "publisher" and str(status) in x["text"]
    )
    assert entry["level"] == level and f"răspuns {status}" in entry["text"]
    if status == 422:
        assert room.publisher.stats()["rejected"] == 1


def test_results_survive_an_api_that_is_away():
    api = CommandApi()
    room = room_with(api)
    c = api.add({"kind": "set_gate_lanes", "gate_id": "poarta-est", "lanes": 4}, room.run_uid)
    api.plan[c["id"]] = [503] * 4
    assert pump(room, lambda: api.answered(c["id"]), seconds=20.0)
    room.publisher.close()
    assert len(api.posts(c["id"])) == 5 and api.answered(c["id"])[0]["effect"] == {
        "previous_lanes": 2
    }


def test_an_invalid_cursor_starts_again_from_zero(monkeypatch):
    api = CommandApi()
    room = room_with(api)
    a = api.add({"kind": "set_dispatcher", "enabled": False}, room.run_uid)
    assert pump(room, lambda: api.answered(a["id"]), seconds=5.0)
    assert wait_for(lambda: api.gets and api.gets[-1] == a["sequence"], seconds=3.0)
    api.list_status_after[a["sequence"]] = 422  # the backend forgot that cursor
    b = api.add({"kind": "set_dispatcher", "enabled": True}, room.run_uid)
    assert pump(room, lambda: api.answered(b["id"]), seconds=5.0)
    room.publisher.close()
    assert 0 in api.gets[api.gets.index(a["sequence"]) :]


def test_a_backend_without_the_queue_is_said_once_and_asked_rarely(monkeypatch, capsys):
    monkeypatch.setattr(publisher_mod, "COMMANDS_MISSING_RETRY_S", 2.0)
    api = CommandApi()
    api.list_status = 404
    room = room_with(api)
    assert wait_for(lambda: api.gets, seconds=3.0)
    time.sleep(1.5)
    assert len(api.gets) == 1
    stats = room.publisher.stats()
    assert COMMANDS_PATH in stats["last_error"] and "404" in stats["last_error"]
    api.list_status = 200
    c = api.add({"kind": "set_dispatcher", "enabled": False}, room.run_uid)
    assert pump(room, lambda: api.answered(c["id"]), seconds=5.0)
    assert any(p == OPERATIONS_PATH for p in api.paths)  # the picture never stopped
    room.publisher.close()
    said = [line for line in capsys.readouterr().out.splitlines() if COMMANDS_PATH in line]
    assert len(said) == 2 and "404" in said[0]  # once missing, once back


# ---------------------------------------------------------------------- 8. while paused


@contextlib.contextmanager
def running_loop(room: ControlRoom):
    """The control room's real loop (`ControlRoom.loop`), on a thread of its own."""
    loop = asyncio.new_event_loop()
    task = loop.create_task(room.loop())

    def run() -> None:
        with contextlib.suppress(asyncio.CancelledError):
            loop.run_until_complete(task)
        loop.close()

    runner = threading.Thread(target=run, daemon=True)
    runner.start()
    try:
        yield
    finally:
        loop.call_soon_threadsafe(task.cancel)
        runner.join(timeout=5)
        room.publisher.close()


def test_a_command_is_answered_within_two_seconds_while_the_clock_stands():
    api = CommandApi()
    room = room_with(api)
    room.handle(None, {"cmd": "step", "seconds": 600})
    assert not room.running
    with running_loop(room):
        time.sleep(0.5)
        c = api.add({"kind": "set_gate_open", "gate_id": "poarta-est", "open": False}, room.run_uid)
        queued = c["queued_at"]
        assert wait_for(lambda: api.answered(c["id"]), seconds=2.0)
        answered_at = api.posts(c["id"])[0][0]
        result = api.answered(c["id"])[0]
        assert answered_at - queued <= 2.0
        assert result["applied_at"] == room.engine.iso() == "2025-07-12T14:10:00Z"
        # Before the command the gate was open: a picture with it closed came after it.
        assert wait_for(
            lambda: any(
                any(g["gate_id"] == "poarta-est" and not g["open"] for g in p["gates"])
                for _, p in list(api.pictures)
            ),
            seconds=2.0,
        )
    assert not room.running and room.engine.t == 600


def test_a_dispatcher_change_from_the_queue_reaches_the_page():
    api = CommandApi()
    room = room_with(api)
    sent: list[dict] = []

    async def broadcast(message: dict) -> None:
        sent.append(message)

    room.broadcast = broadcast
    with running_loop(room):
        want = not room.engine.s["dispatcher"]
        c = api.add({"kind": "set_dispatcher", "enabled": want}, room.run_uid)
        assert wait_for(lambda: api.answered(c["id"]), seconds=3.0)
        assert wait_for(lambda: any(m.get("type") == "settings" for m in sent), seconds=2.0)
    settings = next(m for m in sent if m.get("type") == "settings")
    assert settings["values"]["dispatcher"] is want


def test_commands_are_read_during_a_simulated_network_outage():
    api = CommandApi()
    room = room_with(api)
    room.handle(None, {"cmd": "step", "seconds": 3600})
    room.handle(None, {"cmd": "incident", "kind": "network_outage", "duration_s": 900})
    room.handle(None, {"cmd": "step", "seconds": 60})
    assert room.engine.network_down
    c = api.add({"kind": "set_gate_lanes", "gate_id": "poarta-est", "lanes": 4}, room.run_uid)
    assert pump(room, lambda: api.answered(c["id"]), seconds=3.0)
    room.publisher.close()
    assert api.answered(c["id"])[0]["applied_at"] == room.engine.iso()


# ---------------------------------------------------------------------- 9. order


def test_twenty_commands_of_one_poll_are_applied_in_sequence_order():
    api = CommandApi()
    api.shuffle = True
    room = room_with(api)
    sent = [
        api.add({"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": k}, room.run_uid)
        for k in range(1, 21)
    ]
    assert pump(room, lambda: all(api.answered(c["id"]) for c in sent), seconds=8.0)
    room.publisher.close()
    previous = [api.answered(c["id"])[0]["effect"]["previous_lanes"] for c in sent]
    assert previous == [2, *range(1, 20)]
    assert room.engine.gates[room.engine.world.gate_index["poarta-vest"]].lanes == 20


# ---------------------------------------------------------------------- 10. new run


def test_after_a_restart_the_old_runs_commands_are_stale():
    api = CommandApi()
    room = room_with(api)
    old = room.run_uid
    a = api.add({"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 6}, old)
    assert pump(room, lambda: api.answered(a["id"]), seconds=5.0)
    room.handle(None, {"cmd": "restart"})
    assert room.run_uid != old
    stale = api.add({"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 7}, old)
    bare = api.add({"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 8}, None)
    assert pump(room, lambda: api.answered(stale["id"]) and api.answered(bare["id"]), seconds=5.0)
    room.publisher.close()
    assert api.answered(stale["id"])[0]["reason"]["code"] == "stale_run"
    assert api.answered(bare["id"])[0]["effect"] == {"previous_lanes": 2}
    assert room.engine.gates[room.engine.world.gate_index["poarta-vest"]].lanes == 8


def test_a_restart_empties_the_inbox_the_outbox_and_the_applied_map():
    publisher = Publisher("http://127.0.0.1:9", "tok", EVENT, wait_for_start=True, operations=True)
    room = ControlRoom("seara-mica", publisher)
    c = command({"kind": "set_dispatcher", "enabled": False}, run_id=room.run_uid, sequence=4)
    publisher._commands_in([c])  # as a poll would hand it over
    assert room.pull_commands() == 1
    assert publisher.pending_results() == 1
    publisher._commands_in([command({"kind": "set_dispatcher", "enabled": True}, sequence=5)])
    room.handle(None, {"cmd": "restart"})
    assert publisher.take_commands() == [] and publisher.pending_results() == 0
    publisher._commands_in([c])  # read again after the restart: the old run's command
    room.pull_commands()
    assert publisher.pending_results() == 1
    publisher.close()
    assert publisher._results_out[c["id"]]["reason"]["code"] == "stale_run"


# ---------------------------------------------------------------------- 11. journal


@pytest.mark.skipif(
    not inbox.engine_supports(make("teren-gol"))["issuer"],
    reason="motorul nu are încă jurnalul (S0b)",
)
def test_applied_commands_are_journaled_and_replay():
    from festflow_sim import journal  # noqa: PLC0415  only with the journal

    e = make("seara-provocari")
    decisions = []
    for k, (_, action, _) in enumerate(_real_cases()):
        e.run_until(1800 * (k + 1))
        c = command(action, issuer=["agent", "human"][k % 2])
        decisions.append((c["issuer"], c["decision_id"]))
        assert inbox.apply(e, c, RUN)["status"] == "applied"
    entries = e.journal[-len(decisions) :]
    assert [(x["issuer"], x.get("decision_id")) for x in entries] == decisions
    again = journal.replay(e.journal_header(), e.journal, until_t=e.t)
    from festflow_sim.engine.digest import state_digest  # noqa: PLC0415

    assert state_digest(again) == state_digest(e)


# ---------------------------------------------------------------------- 12. flag off


def test_without_the_flag_the_queue_is_never_read():
    api = CommandApi()
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0)
    room = ControlRoom("seara-mica", publisher)
    dispatcher = room.engine.s["dispatcher"]
    api.add({"kind": "set_dispatcher", "enabled": not dispatcher}, room.run_uid)
    room.handle(None, {"cmd": "step", "seconds": 600})
    time.sleep(2.5)
    assert room.pull_commands() == 0
    publisher.close()
    assert COMMANDS_PATH not in api.paths and not api.results
    stats = room.status()["publisher"]
    assert stats["commands_applied"] == 0 and stats["commands_refused"] == 0
    assert room.engine.s["dispatcher"] is dispatcher


# ---------------------------------------------------------------------- 13. a real backend

URL = os.environ.get("FESTFLOW_API_URL", "").rstrip("/")
TOKEN = os.environ.get("FESTFLOW_API_TOKEN", "")
# How to queue a command on that backend: a shell command that takes the action JSON and the
# issuer as its two last arguments and prints the queued `SimulationCommand` (or, with
# `get <id>` instead, the stored one). The backend has no HTTP route that queues one.
QUEUE = os.environ.get("FESTFLOW_QUEUE_COMMAND", "")


def _queue(*args: str) -> dict:
    out = subprocess.run(
        [*shlex.split(QUEUE), *args], capture_output=True, text=True, timeout=60, check=True
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(
    not (URL and QUEUE),
    reason="cere FESTFLOW_API_URL și FESTFLOW_QUEUE_COMMAND (cum se pune o comandă în coadă)",
)
@pytest.mark.skipif(
    bool(URL) and urllib.parse.urlsplit(URL).hostname not in {"127.0.0.1", "localhost", "::1"},
    reason="trimite un tablou și rezultate pe API, deci rulează doar pe un backend local",
)
def test_a_command_from_a_real_backend_comes_back_applied():
    publisher = Publisher(URL, TOKEN or "local", EVENT, timeout=10.0, operations=True)
    room = ControlRoom("seara-provocari", publisher)

    def stored() -> dict:
        request = urllib.request.Request(
            f"{URL}/v1/events/{EVENT}/operations",
            headers={"Authorization": f"Bearer {TOKEN or 'local'}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5.0) as response:
                return json.loads(response.read())
        except Exception:  # noqa: BLE001  not stored yet
            return {}

    try:
        assert pump(room, lambda: stored().get("run_id") == room.run_uid, seconds=20.0)
        lanes = room.engine.gates[room.engine.world.gate_index["poarta-vest"]].lanes
        queued = _queue(
            "put",
            json.dumps({"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": lanes + 1}),
            "agent",
        )
        assert queued["run_id"] == room.run_uid
        assert pump(room, lambda: _queue("get", queued["id"])["status"] != "pending", seconds=30.0)
        back = _queue("get", queued["id"])
        assert back["status"] == "applied" and back["result"]["effect"] == {"previous_lanes": lanes}
    finally:
        publisher.close()
