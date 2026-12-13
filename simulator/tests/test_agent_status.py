"""`status.agent` (PROTOCOL.md, „Agentul de operațiuni”): what the control room's Agent tab
shows. The link with the backend, the agent's state on the backend, the queue's commands
applied in this run and the score of the newest operations picture. View-only: nothing
here changes the simulation.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from festflow_sim import publisher as publisher_mod
from festflow_sim import server as server_mod
from festflow_sim.engine.core import STAFF
from festflow_sim.publisher import COMMANDS_PATH, OPERATIONS_PATH, Publisher
from festflow_sim.server import Client, ControlRoom
from test_engine import LINEUP
from test_server import wait_for

EVENT = LINEUP.event_id
MODE_PATH = f"/v1/events/{EVENT}/agent/mode"
VISITOR_COUNTS = ("stand_served", "stand_abandoned", "entered")
AGENT_STATE = {
    "event_id": EVENT,
    "mode": "autonomous",
    "status": "paused",
    "available": True,
    "paused_reason": {"code": "model_unavailable", "message": "Modelul nu răspunde."},
    "model": "x",
    "updated_at": "2026-12-13T09:14:05Z",
}


def command(action: dict, run_id: str | None, sequence: int, issuer: str = "agent") -> dict:
    """A `SimulationCommand` as the backend lists it."""
    c = {
        "id": str(uuid.uuid4()),
        "sequence": sequence,
        "event_id": EVENT,
        "issuer": issuer,
        "decision_id": str(uuid.uuid4()),
        "action": action,
        "status": "pending",
        "created_at": "2026-12-13T09:14:07Z",
    }
    if run_id is not None:
        c["run_id"] = run_id
    return c


def quiet_room(scenario: str = "seara-mica", overrides: dict | None = None) -> ControlRoom:
    """Operations on, but nothing ever leaves: the publisher waits for a start that never
    comes. Commands are handed over as a poll would (`_commands_in`)."""
    publisher = Publisher("http://127.0.0.1:9", "tok", EVENT, wait_for_start=True, operations=True)
    return ControlRoom(scenario, publisher, overrides)


def hand(room: ControlRoom, actions: list[dict], issuer: str = "agent") -> list[dict]:
    """Queue these actions for the run, as one page of the backend's queue, and apply."""
    start = room.publisher._seq_seen
    commands = [
        command(a, room.run_uid, start + k + 1, issuer=issuer) for k, a in enumerate(actions)
    ]
    room.publisher._commands_in(commands)
    room.pull_commands()
    return commands


def staff_labels(room: ControlRoom) -> list[str]:
    return sorted({a.label for a in room.engine.agents if a.kind == STAFF and a.label})


# ---------------------------------------------------------------------- the fake backend


class AgentApi:
    """A fake API with the command queue, the operations picture and the agent's mode.
    `mode_status` answers `GET …/agent/mode` (200 with `mode_body`, 404, 500…), after
    `mode_delay` seconds. Everything else as the backend answers it."""

    def __init__(self):
        self.lock = threading.Lock()
        self.commands: dict[str, dict] = {}
        self.sequence = 0
        self.results: list[tuple[float, str, dict]] = []
        self.pictures: list[tuple[float, dict]] = []
        self.mode_status = 200
        self.mode_body: dict = dict(AGENT_STATE)
        self.mode_delay = 0.0
        self.mode_gets: list[float] = []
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
                if url.path == MODE_PATH:
                    outer.mode_gets.append(time.monotonic())
                    if outer.mode_delay:
                        time.sleep(outer.mode_delay)
                    status = outer.mode_status
                    if status == 200:
                        self._send(200, outer.mode_body)
                    else:
                        self._send(status, {"code": "x", "message": f"răspuns {status}"})
                    return
                if url.path != COMMANDS_PATH:
                    self._send(200, {"puppets": []})
                    return
                after = int(urllib.parse.parse_qs(url.query).get("after", ["0"])[0])
                with outer.lock:
                    listed = sorted(
                        (c for c in outer.commands.values() if c["sequence"] > after),
                        key=lambda c: c["sequence"],
                    )
                self._send(200, {"commands": listed})

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                path = urllib.parse.urlsplit(self.path).path
                if path == OPERATIONS_PATH:
                    outer.pictures.append((time.monotonic(), body))
                    self._send(204, None)
                    return
                if path.startswith(COMMANDS_PATH + "/") and path.endswith("/result"):
                    command_id = path.split("/")[-2]
                    with outer.lock:
                        outer.results.append((time.monotonic(), command_id, body))
                        outer.commands.pop(command_id, None)
                    self._send(200, {"id": command_id, "status": body.get("status")})
                    return
                self._send(200, {"accepted": 0, "duplicates": 0, "rejected": []})

            do_POST = do_PUT = _handle  # noqa: N815

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, action: dict, run_id: str | None) -> dict:
        with self.lock:
            self.sequence += 1
            c = command(action, run_id, self.sequence)
            self.commands[c["id"]] = c
        return c

    def answered(self, command_id: str) -> list[tuple[float, dict]]:
        return [(r[0], r[2]) for r in list(self.results) if r[1] == command_id]

    def close(self):
        self.server.shutdown()


def api_room(api: AgentApi, scenario: str = "seara-mica") -> ControlRoom:
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0, operations=True)
    return ControlRoom(scenario, publisher)


def pump(room: ControlRoom, condition, seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        room.pull_commands()
        if condition():
            return True
        time.sleep(1 / 30)
    return False


# ---------------------------------------------------------------------- feed off


def test_without_the_operations_feed_the_block_is_only_disabled():
    room = ControlRoom("seara-mica", Publisher())
    assert room.status()["agent"] == {"enabled": False}


def test_publishing_without_operations_never_asks_for_the_agent():
    api = AgentApi()
    publisher = Publisher(api.url, "tok", EVENT, timeout=2.0)  # --publish, no --operations
    room = ControlRoom("seara-mica", publisher)
    time.sleep(0.5)
    assert room.status()["agent"] == {"enabled": False}
    publisher.close()
    api.close()
    assert api.mode_gets == []


# ---------------------------------------------------------------------- feed on


def test_with_the_feed_on_every_part_is_there():
    room = quiet_room()
    agent = room.status()["agent"]
    room.publisher.close()
    assert agent["enabled"] is True
    assert agent["run_uid"] == room.run_uid
    assert agent["link"] == {
        "pictures_sent": 0,
        "last_picture_age_s": None,
        "commands_applied": 0,
        "commands_refused": 0,
        "ok": False,  # nothing has reached the backend yet
        "error": None,
    }
    assert "backend" not in agent  # never answered
    assert agent["commands"] == []
    assert set(agent["score"]) == {"now", "live"}  # seara-mica has no baselines


def test_before_any_picture_the_score_is_absent():
    room = quiet_room()
    room._agent_score = None  # as before the first picture of a run
    agent = room.status()["agent"]
    room.publisher.close()
    assert agent["enabled"] is True and "score" not in agent


def test_link_counts_follow_commands():
    room = quiet_room()
    hand(
        room,
        [
            {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 3},
            {"kind": "set_gate_lanes", "gate_id": "poarta-x", "lanes": 3},
            {"kind": "set_dispatcher", "enabled": False},
        ],
    )
    link = room.status()["agent"]["link"]
    room.publisher.close()
    assert (link["commands_applied"], link["commands_refused"]) == (2, 1)


def test_link_counts_follow_pictures_and_their_age():
    api = AgentApi()
    room = api_room(api)
    assert wait_for(lambda: api.pictures, seconds=5.0)
    link = room.status()["agent"]["link"]
    assert link["pictures_sent"] == room.publisher.sent_operations >= 1
    assert link["last_picture_age_s"] is not None and 0 <= link["last_picture_age_s"] < 3
    assert link["ok"] is True and link["error"] is None
    room.offer_operations()
    n = link["pictures_sent"]
    assert wait_for(lambda: room.status()["agent"]["link"]["pictures_sent"] == n + 1, 5.0)
    room.publisher.close()
    api.close()


def test_commands_newest_first_at_most_thirty_and_emptied_by_a_restart():
    room = quiet_room()
    actions = []
    for k in range(35):
        if k % 5 == 4:
            actions.append({"kind": "set_gate_lanes", "gate_id": "poarta-x", "lanes": 2})
        else:
            actions.append({"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 1 + k})
    sent = hand(room, actions[:20])
    room.handle(None, {"cmd": "step", "seconds": 120})
    sent += hand(room, actions[20:], issuer="human")
    agent = room.status()["agent"]
    listed = agent["commands"]
    assert len(listed) == 30
    assert [c["seq"] for c in listed] == list(range(35, 5, -1))
    newest = listed[0]
    assert newest["issuer"] == "human" and newest["kind"] == "set_gate_lanes"
    assert newest["t"] == room.engine.t == 120
    assert newest["decision"] == sent[-1]["decision_id"][:8]
    refused = [c for c in listed if c["status"] == "refused"]
    applied = [c for c in listed if c["status"] == "applied"]
    assert len(refused) == 6 and len(applied) == 24
    assert all(c["code"] == "unknown_place" and "poarta-x" in c["text"] for c in refused)
    assert all(c["code"] is None for c in applied)
    assert applied[-1]["issuer"] == "agent" and applied[-1]["t"] == 0
    assert all(isinstance(c["text"], str) and c["text"] for c in listed)
    # The same command read again is not listed twice.
    room.publisher._commands_in([sent[-1]])
    room.pull_commands()
    assert len(room.status()["agent"]["commands"]) == 30
    assert room.status()["agent"]["commands"][0]["seq"] == 35
    room.handle(None, {"cmd": "restart"})
    assert room.status()["agent"]["commands"] == []
    room.publisher.close()


def test_the_score_is_the_newest_pictures_block():
    room = quiet_room("seara-provocari")
    pictures: list[dict] = []
    original = room.publisher.offer_operations

    def offer(p):
        pictures.append(p)
        original(p)

    room.publisher.offer_operations = offer
    room.handle(None, {"cmd": "step", "seconds": 3600})
    score = room.status()["agent"]["score"]
    room.publisher.close()
    assert pictures, "no picture was built"
    assert score == pictures[-1]["score"]  # past 1 to 9: the picture's block, as is
    assert set(score["baselines"]) == {"no_dispatcher", "dispatcher_only"}
    assert set(score) == {"now", "live", "baselines"}


def test_a_run_that_is_not_comparable_has_no_baselines():
    room = quiet_room("seara-provocari", overrides={"seed": 13})
    room.handle(None, {"cmd": "step", "seconds": 600})
    score = room.status()["agent"]["score"]
    room.publisher.close()
    assert set(score) == {"now", "live"}


def test_visitor_counts_from_one_to_nine_are_hidden(monkeypatch):
    def picture(*args, **kwargs):
        totals = {"stand_served": 5, "stand_abandoned": 0, "entered": 12, "moves": 3}
        now = {"coverage": 1.0, "needs_open": 2, "staff_shortfall": 3, "incidents_open": 1}
        return {
            "score": {
                "now": now,
                "live": dict(totals),
                "baselines": {
                    "no_dispatcher": {**totals, "stand_abandoned": 9},
                    "dispatcher_only": {**totals, "entered": 1},
                },
            }
        }

    monkeypatch.setattr(server_mod, "build_picture", picture)
    room = quiet_room()
    score = room.status()["agent"]["score"]
    room.publisher.close()
    assert score["live"] == {"stand_served": None, "stand_abandoned": 0, "entered": 12, "moves": 3}
    assert score["baselines"]["no_dispatcher"]["stand_abandoned"] is None
    assert score["baselines"]["dispatcher_only"]["entered"] is None
    assert score["now"]["staff_shortfall"] == 3  # staff, not visitors


def test_view_only_connections_see_the_same_block():
    room = quiet_room()
    hand(room, [{"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 3}])
    local = room.status(Client(None))["agent"]
    viewer = room.status(Client(None, view_only=True, public=True))["agent"]
    room.publisher.close()
    assert viewer == local and viewer["commands"]


# ---------------------------------------------------------------------- the backend's agent


@pytest.fixture
def fast_mode(monkeypatch):
    monkeypatch.setattr(publisher_mod, "MODE_POLL_S", 0.2)


def test_the_backend_agent_appears_as_it_answers(fast_mode):
    api = AgentApi()
    room = api_room(api)
    assert wait_for(lambda: "backend" in room.status()["agent"], seconds=3.0)
    backend = room.status()["agent"]["backend"]
    assert backend == {
        "mode": "autonomous",
        "status": "paused",
        "available": True,
        "paused_reason": "Modelul nu răspunde.",
    }
    api.mode_body = {**AGENT_STATE, "mode": "experimental", "status": "running"}
    api.mode_body.pop("paused_reason")
    assert wait_for(
        lambda: room.status()["agent"]["backend"]["mode"] == "experimental", seconds=3.0
    )
    backend = room.status()["agent"]["backend"]
    assert backend["status"] == "running" and backend["paused_reason"] is None
    room.publisher.close()
    api.close()


def test_a_backend_without_the_agent_is_no_error_and_asked_rarely(fast_mode, capsys):
    api = AgentApi()
    api.mode_status = 404
    room = api_room(api)
    assert wait_for(lambda: api.mode_gets and room.status()["agent"]["link"]["ok"], 5.0)
    time.sleep(1.5)  # seven polls' worth at the fast pace
    agent = room.status()["agent"]
    errors = room.publisher.errors
    room.publisher.close()
    api.close()
    assert "backend" not in agent
    assert agent["link"]["error"] is None and agent["link"]["ok"] is True
    assert len(api.mode_gets) == 1  # asked again only after 30 real seconds
    assert errors == 0
    assert "agent/mode" not in capsys.readouterr().out


def test_a_failing_mode_keeps_the_last_state_and_says_so(fast_mode):
    api = AgentApi()
    room = api_room(api)
    assert wait_for(lambda: "backend" in room.status()["agent"], seconds=3.0)
    api.mode_status = 500
    assert wait_for(lambda: room.status()["agent"]["link"]["error"], seconds=3.0)
    agent = room.status()["agent"]
    assert agent["backend"]["mode"] == "autonomous"  # the last known
    assert "500" in agent["link"]["error"] and "agent" in agent["link"]["error"]
    assert agent["link"]["ok"] is False
    api.mode_status = 200
    assert wait_for(lambda: room.status()["agent"]["link"]["error"] is None, seconds=3.0)
    room.publisher.close()
    api.close()


def test_a_slow_mode_endpoint_delays_neither_pictures_nor_commands(fast_mode):
    api = AgentApi()
    api.mode_delay = 6.0  # longer than the call's own timeout
    room = api_room(api)
    assert wait_for(lambda: api.mode_gets, seconds=3.0)  # a mode call is hanging now
    before = len(api.pictures)
    offered = time.monotonic()
    room.offer_operations()
    assert wait_for(lambda: len(api.pictures) > before, seconds=3.0)
    picture_s = api.pictures[before][0] - offered
    c = api.add({"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 4}, room.run_uid)
    queued = time.monotonic()
    assert pump(room, lambda: api.answered(c["id"]), seconds=4.0)
    result_s = api.answered(c["id"])[0][0] - queued
    room.publisher.close()
    api.close()
    print(f"picture after {picture_s:.3f} s, command result after {result_s:.3f} s")
    assert picture_s < 0.6  # at most two pictures a second: the next one leaves at once
    assert result_s < 1.5  # the queue is read once a real second


# ---------------------------------------------------------------------- privacy


def _small_counts(value, key: str = "") -> list[str]:
    """Visitor counts from 1 to 9 anywhere in the block, with where they are."""
    found = []
    if isinstance(value, dict):
        for k, v in value.items():
            found += _small_counts(v, k)
    elif isinstance(value, list):
        for v in value:
            found += _small_counts(v, key)
    elif key in VISITOR_COUNTS and isinstance(value, int) and 1 <= value <= 9:
        found.append(f"{key}={value}")
    elif isinstance(value, str):
        for m in re.finditer(r"(?<![\d.,])([1-9])\s+(oameni|vizitatori|persoane)", value):
            found.append(m.group())
    return found


def _evening_actions(k: int) -> dict:
    gate = {"kind": "gate", "id": "poarta-vest"}
    choices = [
        {"kind": "set_gate_lanes", "gate_id": ["poarta-vest", "poarta-x"][k % 2], "lanes": 3},
        {"kind": "set_gate_open", "gate_id": "poarta-est", "open": k % 2 == 0},
        {"kind": "set_stand_servers", "poi_id": "cafenea-tanz", "servers": 1 + k % 3},
        {"kind": "set_zone_closed", "zone_id": ["beraria", "perimetru"][k % 2], "closed": False},
        {"kind": "set_path_closed", "path_id": "j-sud--j-arena", "closed": k % 2 == 1},
        {"kind": "set_dispatcher", "enabled": k % 3 != 0},
        {"kind": "move_staff", "role": "security", "count": 1 + k % 3, "to": gate},
        {"kind": "release_staff", "command_id": str(uuid.uuid4())},
        {
            "kind": "notify_visitors",
            "target": {"kind": "zone", "id": "arena"},
            "suggest": {"kind": "zone", "id": "beraria"},
            "message": "Berăria are locuri",
        },
        {"kind": "no_such_kind"},
    ]
    return choices[k % len(choices)]


def test_no_staff_member_and_no_small_visitor_count_over_an_evening_of_40_commands():
    room = quiet_room("seara-provocari")
    blocks = []
    for k in range(40):
        room.handle(None, {"cmd": "step", "seconds": 600 if k % 4 == 0 else 60})
        hand(room, [_evening_actions(k)], issuer="human" if k % 3 == 0 else "agent")
        blocks.append(room.status()["agent"])
    labels = staff_labels(room)
    room.publisher.close()
    assert labels and len(blocks[-1]["commands"]) == 30
    assert {c["status"] for c in blocks[-1]["commands"]} == {"applied", "refused"}
    for block in blocks:
        text = json.dumps(block, ensure_ascii=False)
        named = [label for label in labels if re.search(rf"(?<!\w){re.escape(label)}(?!\w)", text)]
        assert not named, named
        assert not _small_counts(block), _small_counts(block)
