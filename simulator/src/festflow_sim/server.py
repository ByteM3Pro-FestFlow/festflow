"""The control room server: one port for the page and for the WebSocket (PROTOCOL.md).

The engine is single-threaded and owned by the asyncio loop: commands from the page and
clock ticks never run at the same time, so a command always sees a consistent world.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import http
import json
import mimetypes
import os
import sys
import time
import traceback
import uuid
from collections import deque
from pathlib import Path

from websockets.asyncio.server import ServerConnection, serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

from .cli_paths import MAP_DIR, SOURCE_NAME
from .demo_map import load_source
from .demo_map.projection import to_local, to_wgs84
from .engine import CommandError, Engine, World, list_scenarios, load_lineup, load_scenario
from .engine.autowalk import STOPPED_BY_DRAG
from .engine.core import GONE, PUPPET
from .inbox import apply as apply_command
from .inbox import clip, describe, log_entry
from .operations import build_picture, load_baselines
from .publisher import Publisher

UI_DIR = Path(__file__).resolve().parent / "ui"
TICK_S = 1 / 30
STEP_BUDGET_S = 0.025  # how long one tick may compute before yielding to the page
SLICE_S = 30.0  # simulated seconds per uninterrupted engine call
SENSOR_WINDOWS = (300, 150, 60, 30, 15, 10, 5, 2, 1)
# A real phone that walks on its own: one target at most in this many real seconds, as
# often as the Mac bridge reads them (`POINT_EVERY_WALL` in `ios/scripts/iphone-bridge.py`).
AUTOWALK_SEND_S = 2.0
# What a view-only connection may send: these read the simulation or change only what
# that one page receives. Anything else, also a command added later, is refused.
READ_ONLY_COMMANDS = frozenset({"inspect", "watch", "series", "subscribe"})
# The operations picture: one every 30 simulated seconds, and at least one every 20 real
# seconds, also while the clock stands (README, „Tabloul operațional”).
OPERATIONS_GRID_S = 30.0
OPERATIONS_EVERY_WALL_S = 20.0
VIEW_ONLY_MESSAGE = "Doar vizualizare. Introdu PIN-ul operatorului pentru control."
# The Agent tab (`status.agent`): the newest commands from the backend's queue it lists,
# and the score's figures that count visitors, hidden from 1 to 9 like everywhere else.
AGENT_COMMANDS_MAX = 30
VISITOR_COUNTS = ("stand_served", "stand_abandoned", "entered")


class Client:
    def __init__(self, ws: ServerConnection, view_only: bool = False, public: bool = False):
        self.ws = ws
        self.view_only = view_only  # from the internet, without the operator's PIN
        self.public = public
        self.fps = 10.0
        self.reported = False
        self.next_frame = 0.0
        self.log_sent = 0
        self.watch: dict | None = None


class ControlRoom:
    def __init__(self, scenario_id: str, publisher: Publisher, overrides: dict | None = None):
        self.world = World(load_source(MAP_DIR / SOURCE_NAME))
        self.lineup = load_lineup()
        self.publisher = publisher
        self.clients: set[Client] = set()
        self.run_id = 0
        self.running = False
        self.speed = 72.0
        self.effective_speed = 0.0
        self.scenario_id = scenario_id
        self.engine: Engine
        self._status_due = 0.0
        self._clock_due = 0.0
        self._operations_wall = 0.0  # when the last operations picture was handed over
        self._operations_next_t = 0.0  # the next multiple of 30 simulated seconds
        self._settings_due = False  # a command from the queue changed a setting
        self._new_run(scenario_id, overrides)
        if publisher.enabled and publisher.waiting:
            text = "API-ul păstrează datele pe care le are până la „Pornește”"
            if publisher.reset_remote:
                text += "; atunci seara de pe API se golește și începe cea de aici"
            self.engine.log("warn", "publisher", text)
            print(text, flush=True)

    # ------------------------------------------------------------------ runs

    def _new_run(self, scenario_id: str, overrides: dict | None) -> None:
        scenario = load_scenario(scenario_id)
        self.engine = Engine(
            self.world, self.lineup, scenario, overrides, emit=self.publisher.wants_events
        )
        self.scenario_id = scenario_id
        self.run_id += 1
        # The run's name for the API: new for every run, also after a restart of the
        # process. Random on purpose, from the wall, never from an engine generator.
        self.run_uid = uuid.uuid4().hex
        self.running = False
        self.real_phones: dict[str, int] = {}  # device_id -> its marker in this engine
        self._favs_given: dict[str, list[str]] = {}  # the favourites the engine has of each
        self._walk_sent: dict[str, tuple[float, tuple[float, float]]] = {}  # when, where
        # The backend's commands answered in this run: id -> result. One read again is
        # answered with its result, never applied twice.
        self._command_results: dict[str, dict] = {}
        # What the Agent tab lists of them, newest last, and the newest picture's score.
        self._agent_commands: deque[dict] = deque(maxlen=AGENT_COMMANDS_MAX)
        self._agent_seq = 0
        self._agent_score: dict | None = None
        self.publisher.reset()
        self._speed_plan = list(scenario.speeds)
        self._follow_speed_plan()
        self._sync_sensor_window()
        self._push_clock()
        self._baselines = load_baselines(scenario_id) if self.publisher.operations_enabled else None
        self.offer_operations()

    def offer_operations(self, now: float | None = None) -> bool:
        """Build the operations picture now and hand it to the publisher, which keeps only
        the newest. Outside the engine's event loop, between two calls that advance it.
        Nothing happens without `--operations`. Returns whether a picture was built."""
        if not self.publisher.operations_enabled:
            return False
        e = self.engine
        picture = build_picture(
            e, event_id=self.publisher.event_id, run_id=self.run_uid, baselines=self._baselines
        )
        self.publisher.offer_operations(picture)
        self._agent_score = picture.get("score")
        self._operations_wall = time.monotonic() if now is None else now
        self._operations_next_t = (e.t // OPERATIONS_GRID_S + 1) * OPERATIONS_GRID_S
        return True

    def operations_due(self, now: float | None = None) -> bool:
        """One picture when the engine crossed a multiple of 30 simulated seconds (one
        only, at the engine's time, however many it crossed), or when 20 real seconds went
        by without one. Returns whether a picture was built."""
        if not self.publisher.operations_enabled:
            return False
        now = time.monotonic() if now is None else now
        if (
            self.engine.t >= self._operations_next_t
            or now - self._operations_wall >= OPERATIONS_EVERY_WALL_S
        ):
            return self.offer_operations(now)
        return False

    def pull_operations_errors(self) -> int:
        """Pictures the API refused (422): each one is an error in the log, with the
        server's message. Returns how many were written."""
        errors = self.publisher.take_operations_errors()
        for text in errors:
            self.engine.log("error", "operations", text)
        return len(errors)

    def pull_commands(self) -> int:
        """The commands the publisher read from the backend's queue, in `sequence` order:
        each is applied once, on this thread, which owns the engine (`inbox.apply`), and
        its result goes back to the publisher to be posted. One read again gets the result
        it already had. Also while the clock stands: applied at the simulated time of now.
        After an applied command a fresh operations picture goes out. Returns how many
        commands were taken."""
        e = self.engine
        for level, text in self.publisher.take_command_notes():
            e.log(level, "publisher", text)
        commands = self.publisher.take_commands()
        changed = False
        for command in commands:
            command_id = command["id"]
            result = self._command_results.get(command_id)
            if result is not None:
                self.publisher.offer_command_result(command_id, result, fresh=False)
                continue
            result = apply_command(e, command, self.run_uid)
            self._command_results[command_id] = result
            e.log(*log_entry(e, command, result))
            self._note_command(command, result)
            self.publisher.offer_command_result(command_id, result)
            if result["status"] == "applied":
                changed = True
                if command["action"]["kind"] == "set_dispatcher":
                    self._settings_due = True
        if changed:
            self.offer_operations()
        return len(commands)

    def _note_command(self, command: dict, result: dict) -> None:
        """One answered command, as the Agent tab lists it: who, what, when, how it went.
        The line names places only, never a staff member (`inbox.describe`, and refusal
        messages that `inbox` already cleaned)."""
        e = self.engine
        action = command.get("action") if isinstance(command, dict) else None
        kind = action.get("kind") if isinstance(action, dict) else None
        text = describe(e, action)
        code = None
        if result["status"] != "applied":
            reason = result.get("reason") or {}
            code = reason.get("code")
            if reason.get("message"):
                text = f"{text}: {reason['message']}"
        decision = command.get("decision_id") if isinstance(command, dict) else None
        self._agent_seq += 1
        self._agent_commands.append(
            {
                "seq": self._agent_seq,
                "t": round(float(e.t), 1),
                "issuer": "human" if command.get("issuer") == "human" else "agent",
                "kind": clip(kind, 40) if isinstance(kind, str) else None,
                "text": clip(text[:1].upper() + text[1:]),
                "status": "applied" if result["status"] == "applied" else "refused",
                "code": code,
                "decision": decision[:8] if isinstance(decision, str) and decision else None,
            }
        )

    def agent_status(self) -> dict:
        """`status.agent` (PROTOCOL.md, „Agentul de operațiuni”): only read, never built
        anew; the score is the newest picture's."""
        if not self.publisher.operations_enabled:
            return {"enabled": False}
        out: dict = {
            "enabled": True,
            "run_uid": self.run_uid,
            "link": self.publisher.link(),
        }
        backend = self.publisher.agent_mode()
        if backend is not None:
            out["backend"] = backend
        out["commands"] = [dict(c) for c in reversed(self._agent_commands)]
        if self._agent_score is not None:
            out["score"] = _hide_small_counts(self._agent_score)
        return out

    def autostart(self, speed: float | None = None, start: bool = False) -> None:
        """`festflow-sim run --speed N --start`: what the operator would otherwise do in
        the page. Raises CommandError for a speed out of range."""
        command: dict = {"cmd": "clock"}
        if speed is not None:
            command["speed"] = speed
        if start:
            command["running"] = True
        if len(command) > 1:
            self.handle(None, command)
        if start:
            self.engine.log("info", "clock", f"Seara pornește singură, la {self.speed:g}×")

    def _follow_speed_plan(self) -> None:
        """The scenario's speed changes (`[[clock]]`), at their simulated hour. The API
        gets the new speed with the clock, like a change made in the page."""
        e = self.engine
        changed = False
        while self._speed_plan and self._speed_plan[0][0] <= e.t:
            _, self.speed = self._speed_plan.pop(0)
            e.log("info", "clock", f"Viteza {self.speed:g}×, din scenariu")
            changed = True
        if changed:
            self._sync_sensor_window()
            self._push_clock()

    def _sync_sensor_window(self) -> None:
        """A sensor must report at least every 20 real seconds, whatever the speed."""
        limit = max(1.0, 10.0 * self.speed)
        self.engine.set_sensor_window(next(w for w in SENSOR_WINDOWS if w <= limit))
        # A real phone that walks on its own stops for a few real seconds at least.
        self.engine.set_playback_speed(self.speed)

    def _push_clock(self) -> None:
        self.publisher.set_clock(self.engine.iso(), self.speed, self.running)

    def hello(self, client: Client | None = None) -> dict:
        message = self.engine.hello()
        message["view_only"] = bool(client and client.view_only)
        message["pin_control"] = bool(client and client.public and not client.view_only)
        message["run_id"] = self.run_id
        message["run_uid"] = self.run_uid
        message["scenario"] = self.scenario_id
        message["scenarios"] = [
            {"id": s.id, "name": s.name, "description": s.description} for s in list_scenarios()
        ]
        message["moments"] = [dict(m) for m in self.engine.scenario.moments]
        return message

    def status(self, client: Client | None = None) -> dict:
        e = self.engine
        message = e.status()
        message["run_id"] = self.run_id
        message["clock"] = {
            "running": self.running,
            "speed": self.speed,
            "effective_speed": round(self.effective_speed, 1) if self.running else 0.0,
            "iso": e.iso(),
            "local": e.local(),
            "finished": e.t >= e.end_t,
        }
        publisher = self.publisher.stats()
        # During a simulated outage the phones' events wait in the engine's offline queue.
        publisher["phones_offline"] = e.network_down
        publisher["queued_events"] += len(e.offline_queue)
        message["publisher"] = publisher
        message["agent"] = self.agent_status()
        message["watch"] = None
        if client is not None and client.watch is not None:
            try:
                message["watch"] = e.inspect(client.watch)
            except CommandError:
                client.watch = None
        return message

    # ------------------------------------------------------------------ commands

    def handle(self, client: Client, c: dict) -> list[dict]:
        """Apply one command and return the messages for the client that sent it."""
        e = self.engine
        name = c.get("cmd")
        req = c.get("req")
        if getattr(client, "view_only", False) and name not in READ_ONLY_COMMANDS:
            raise CommandError(VIEW_ONLY_MESSAGE)
        if name == "clock":
            # Validate everything first: a refused command changes nothing.
            speed = c.get("speed")
            if "speed" in c and (
                isinstance(speed, bool)
                or not isinstance(speed, (int, float))
                or not 0.1 <= speed <= 3600
            ):
                raise CommandError("viteza: între 0.1 și 3600")
            if "running" in c and not isinstance(c["running"], bool):
                raise CommandError("running trebuie true sau false")
            if "speed" in c:
                self.speed = float(speed)
                self._sync_sensor_window()
            if "running" in c:
                self.running = c["running"] and e.t < e.end_t
                if self.running:
                    self.publisher.release()
            self._push_clock()
            return [
                {"type": "ok", "req": req, "result": {"running": self.running, "speed": self.speed}}
            ]
        if name == "step":
            seconds = c.get("seconds")
            if (
                isinstance(seconds, bool)
                or not isinstance(seconds, (int, float))
                or not 0 < seconds <= 7200
            ):
                raise CommandError("seconds: între 0 și 7200")
            if self.running:
                raise CommandError("oprește simularea înainte de a avansa pas cu pas")
            e.run_until(min(e.end_t, e.t + seconds))
            self.publisher.release()
            self._drain()
            self._follow_speed_plan()
            self._push_clock()
            self.offer_operations()
            return [{"type": "ok", "req": req, "result": {"t": e.t}}]
        if name == "restart":
            scenario_id = c.get("scenario") or self.scenario_id
            overrides = c.get("settings") or {}
            if not isinstance(overrides, dict):
                raise CommandError("settings trebuie să fie un obiect")
            try:
                self._new_run(scenario_id, overrides)
            except ValueError as error:
                raise CommandError(str(error)) from error
            self.publisher.release()
            for other in self.clients:
                other.watch = None
                other.log_sent = 0
            return [
                {"type": "ok", "req": req, "result": {"run_id": self.run_id}},
                {"_broadcast": self.hello()},
            ]
        if name == "inspect":
            return [
                {
                    "type": "inspect",
                    "req": req,
                    "target": c.get("target"),
                    "data": e.inspect(c.get("target")),
                }
            ]
        if name == "watch":
            target = c.get("target")
            if target is not None:
                e.inspect(target)  # validates
            client.watch = target
            return [{"type": "ok", "req": req, "result": {}}]
        if name == "series":
            message = e.series(c.get("keys"))
            message["req"] = req
            return [message]
        if name == "subscribe":
            if "fps" in c:
                fps = c["fps"]
                if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not 1 <= fps <= 30:
                    raise CommandError("fps: între 1 și 30")
                client.fps = float(fps)
            if "reported" in c:
                client.reported = bool(c["reported"])
            return [
                {
                    "type": "ok",
                    "req": req,
                    "result": {"fps": client.fps, "reported": client.reported},
                }
            ]
        result = e.command(c)
        if name == "puppet" and c.get("action") == "notify":
            # a real phone: the API is asked on the publisher's thread, the answer comes
            # back in the log (pull_notifications)
            if not self.publisher.enabled:
                raise CommandError(
                    "Notificarea pleacă prin API: pornește simulatorul cu --publish."
                )
            if self.publisher.waiting:
                raise CommandError("Simulatorul nu trimite încă nimic în API: pornește rularea.")
            self.publisher.notify_real_phone(e.agents[result["id"]].device_id)
        if name == "puppet" and c.get("action") == "move":
            moved = e.agents[result["id"]]
            if moved.external:  # a real phone: the API gets the target, the bridge follows
                lon, lat = to_wgs84(self.world.map.anchor, e.pos(moved))
                self.publisher.move_real_phone(moved.device_id, lat, lon)
        if name != "puppet":  # a puppet is a phone: nothing of it is in the picture
            self.offer_operations()  # the backend sees a change made by hand at once
        out = [{"type": "ok", "req": req, "result": result}]
        if name == "set":
            out.append({"_broadcast": {"type": "settings", "values": dict(e.s)}})
        return out

    # ------------------------------------------------------------------ loop

    def sync_real_phones(self) -> None:
        """The team's real iPhones, which the Mac bridge registers in the API as puppets:
        each one the API lists has a marker here, drawn and dragged like a puppet. The
        simulator never registers it and sends no events for it. It appears when the API
        lists it and goes when the API no longer does; one marker per device id, so an
        emptied API or a new run never doubles it."""
        listed = self.publisher.real_phones()
        if listed is None:
            return
        e = self.engine
        for device_id in [d for d in self.real_phones if d not in listed]:
            e.drop_puppet(self.real_phones.pop(device_id))
            self._favs_given.pop(device_id, None)
            self._walk_sent.pop(device_id, None)
        for device_id, phone in listed.items():
            if device_id in self.real_phones:
                continue
            if phone["lat"] is None:  # not moved yet: inside the site, side by side
                start = self.world.perimeter_poly.representative_point()
                x, y = start.x + 8.0 * len(self.real_phones), start.y
            else:
                x, y = to_local(self.world.map.anchor, phone["lon"], phone["lat"])
            self.real_phones[device_id] = e.adopt_puppet(device_id, phone["label"], x, y)

    def sync_favorites(self) -> None:
        """The artists each real phone chose in the app, as the API has them: a phone
        that walks on its own goes to see them, and with at least one it is treated as
        a ticket holder. Until the API answers, the phone has none."""
        chosen = self.publisher.real_favorites()
        for device_id, agent_id in self.real_phones.items():
            favorites = chosen.get(device_id)
            if favorites is None or favorites == self._favs_given.get(device_id):
                continue
            self._favs_given[device_id] = favorites
            self.engine.autowalk_favorites(agent_id, favorites)

    def push_autowalk(self, now: float | None = None) -> int:
        """Where each real phone that walks on its own is now goes to the API, on the
        same road as a move made with the mouse: the bridge follows the target and the
        phone reports for itself. At most one target every two real seconds for each
        phone, as often as the bridge reads, and only where it is now. Returns how many
        targets were handed over."""
        now = time.monotonic() if now is None else now
        e = self.engine
        handed = 0
        for device_id, agent_id in self.real_phones.items():
            walk = e.autowalks.get(agent_id)
            last = self._walk_sent.get(device_id)
            if walk is None or not (walk.on or last is not None):
                continue
            if not walk.on and walk.why == STOPPED_BY_DRAG:
                self._walk_sent.pop(device_id, None)  # the hand's own target is the last word
                continue
            if last is not None and now - last[0] < AUTOWALK_SEND_S:
                continue
            place = e.pos(walk.agent)
            if last is not None and place == last[1]:
                if not walk.on:  # stopped, and the place it stopped at was sent
                    self._walk_sent.pop(device_id)
                continue
            lon, lat = to_wgs84(self.world.map.anchor, place)
            self.publisher.move_real_phone(device_id, lat, lon)
            self._walk_sent[device_id] = (now, place)
            handed += 1
        return handed

    def pull_puppets(self) -> int:
        """Puppets dragged in the FestFlow panel: the publisher reads their targets from
        the API, and each new one moves the puppet here, in metres on the demo map."""
        moves = self.publisher.take_puppet_moves()
        if not moves:
            return 0
        e = self.engine
        ours = {a.device_id: a.id for a in e.agents if a.kind == PUPPET and a.state != GONE}
        moved = 0
        for move in moves:
            agent_id = ours.get(move["device_id"])
            if agent_id is None:
                continue
            x, y = to_local(self.world.map.anchor, move["lon"], move["lat"])
            try:
                e.command({"cmd": "puppet", "action": "move", "id": agent_id, "at": [x, y]})
            except CommandError:  # removed from the control room meanwhile
                continue
            moved += 1
        return moved

    def pull_notifications(self) -> int:
        """How the activation notifications asked for real phones went, as the publisher's
        thread heard from the API: each one is a line in the log, an error when the API
        refused or did not answer. Returns how many were written."""
        done = self.publisher.take_notifications()
        e = self.engine
        for device_id, error in done:
            agent_id = self.real_phones.get(device_id)
            label = e.agents[agent_id].label if agent_id is not None else "Telefonul real"
            if error:
                e.log("error", "notify", f"{label}: notificarea de activare nu a plecat. {error}")
            else:
                e.log("info", "notify", f"{label}: am cerut o notificare de activare")
        return len(done)

    def _drain(self) -> None:
        e = self.engine
        if not (e.new_devices or e.outbox or e.readings_outbox or e.queue_readings_outbox):
            return
        devices = e.device_manifest(e.new_devices) if self.publisher.wants_events else []
        self.publisher.offer(devices, e.outbox, e.readings_outbox, e.queue_readings_outbox)
        e.new_devices = []
        e.outbox = []
        e.readings_outbox = []
        e.queue_readings_outbox = []

    def advance(self, wall_dt: float) -> None:
        e = self.engine
        if not self.running:
            return
        target = min(e.end_t, e.t + wall_dt * self.speed)
        if self._speed_plan:  # stop exactly at the next scheduled speed change
            target = min(target, self._speed_plan[0][0])
        started = time.perf_counter()
        before = e.t
        while e.t < target:
            e.run_until(min(target, e.t + SLICE_S))
            if time.perf_counter() - started > STEP_BUDGET_S:
                break
        achieved = (e.t - before) / wall_dt if wall_dt > 0 else 0.0
        self.effective_speed += 0.2 * (achieved - self.effective_speed)
        self._drain()
        self._follow_speed_plan()
        self.operations_due()
        if e.t >= e.end_t:
            self.running = False
            e.log("info", "clock", "Seara s-a încheiat")
            self._push_clock()

    async def _send(self, client: Client, message) -> None:
        try:
            await client.ws.send(
                message if isinstance(message, bytes) else json.dumps(message, ensure_ascii=False)
            )
        except ConnectionClosed:
            self.clients.discard(client)

    async def broadcast(self, message: dict) -> None:
        for client in list(self.clients):
            if message.get("type") == "hello":  # says what this one connection may do
                message = self.hello(client)
            await self._send(client, message)

    async def send_status(self) -> None:
        for client in list(self.clients):
            await self._send(client, self.status(client))
            await self._send_log(client)

    async def _send_log(self, client: Client) -> None:
        entries = self.engine.log_entries
        if client.log_sent < len(entries):
            start = (
                max(client.log_sent, len(entries) - 200)
                if client.log_sent == 0
                else client.log_sent
            )
            client.log_sent = len(entries)
            await self._send(client, {"type": "log", "entries": entries[start:]})

    async def loop(self) -> None:
        last = time.perf_counter()
        while True:
            await asyncio.sleep(TICK_S)
            now = time.perf_counter()
            wall_dt, last = min(now - last, 0.25), now
            try:
                self.sync_real_phones()
                self.sync_favorites()
                self.pull_puppets()
                self.pull_notifications()
                self.pull_operations_errors()
                self.pull_commands()  # also while the clock stands
                self.advance(wall_dt)
                self.operations_due()  # also while the clock stands
                self.push_autowalk()
            except Exception:  # an engine bug must be visible, not fatal
                traceback.print_exc()
                self.running = False
                self.engine.log(
                    "error",
                    "consistency",
                    "Eroare internă în motor; simularea s-a oprit (vezi consola)",
                )
            if self._settings_due:  # as after a `set` from the page
                self._settings_due = False
                await self.broadcast({"type": "settings", "values": dict(self.engine.s)})
            frames: dict[bool, bytes] = {}
            for client in list(self.clients):
                if now >= client.next_frame:
                    client.next_frame = now + 1.0 / client.fps
                    if client.reported not in frames:
                        frames[client.reported] = self.engine.frame(client.reported)
                    await self._send(client, frames[client.reported])
            if now >= self._status_due:
                self._status_due = now + 1.0
                await self.send_status()
            if self.running and now >= self._clock_due:
                # Keep the API's event clock anchored to ours, also when the engine
                # cannot keep up with the requested speed.
                self._clock_due = now + 10.0
                self._push_clock()

    # ------------------------------------------------------------------ sockets

    async def connection(self, ws: ServerConnection) -> None:
        request = ws.request
        _, access = route(
            request.path, request.headers.get("Cookie"), os.environ.get("CONTROL_PIN", "")
        )
        client = Client(ws, view_only=access == "view", public=access != "local")
        self.clients.add(client)
        try:
            await self._send(client, self.hello(client))
            await self._send(client, self.status(client))
            await self._send_log(client)
            async for raw in ws:
                if isinstance(raw, bytes):
                    continue
                req = None
                c: dict = {}
                try:
                    c = json.loads(raw)
                    if not isinstance(c, dict):
                        c = {}
                        raise CommandError("comanda trebuie să fie un obiect JSON")
                    req = c.get("req")
                    replies = self.handle(client, c)
                except CommandError as error:
                    replies = [{"type": "error", "req": req, "message": str(error)}]
                except json.JSONDecodeError:
                    replies = [{"type": "error", "req": None, "message": "JSON nevalid"}]
                except Exception as error:
                    traceback.print_exc()
                    replies = [
                        {
                            "type": "error",
                            "req": req,
                            "message": f"eroare internă: {type(error).__name__}",
                        }
                    ]
                for reply in replies:
                    if "_broadcast" in reply:
                        await self.broadcast(reply["_broadcast"])
                    else:
                        await self._send(client, reply)
                if (
                    c.get("cmd") not in ("subscribe", "series", "inspect")
                    or replies[0]["type"] == "error"
                ):
                    if c.get("cmd") == "puppet" and c.get("action") == "move":
                        continue  # sent many times a second while dragging
                    await self.send_status()
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(client)


def _small(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 9


def _hide_small_counts(value):
    """A copy of the score in which a count of visitors from 1 to 9 is None."""
    if isinstance(value, dict):
        return {
            k: None if k in VISITOR_COUNTS and _small(v) else _hide_small_counts(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_hide_small_counts(v) for v in value]
    return value


PUBLIC_PREFIX = "/public/"
PIN_COOKIE = "festflow_pin"
PIN_PAGE = """<!doctype html>
<html lang="ro"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Camera de control | FestFlow</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: #0b0b10; color: #f4f4f6; font: 16px/1.5 system-ui, sans-serif; }
  form { display: grid; gap: 12px; width: min(320px, 90vw); }
  h1 { font-size: 20px; margin: 0; }
  p { margin: 0; color: #a0a0ad; }
  input, button { font: inherit; padding: 12px 14px; border-radius: 10px;
                  border: 1px solid #33333f; }
  input { background: #15151c; color: inherit; }
  button { background: #f4f4f6; color: #0b0b10; font-weight: 600; cursor: pointer; }
  a { color: #a0a0ad; font-size: 14px; }
</style>
<form id="f">
  <h1>Camera de control</h1>
  <p>__MESSAGE__</p>
  <input id="pin" type="password" inputmode="numeric" autocomplete="off"
         aria-label="PIN-ul operatorului" autofocus required>
  <button>Intră</button>
  <a href="./">Înapoi la hartă, doar vizualizare</a>
</form>
<script>
  document.getElementById("f").addEventListener("submit", (event) => {
    event.preventDefault();
    const base = location.pathname.replace(/[^/]*$/, "");
    const secure = location.protocol === "https:" ? "; Secure" : "";
    document.cookie = "festflow_pin=" + encodeURIComponent(document.getElementById("pin").value) +
      "; Path=" + base + "; SameSite=Strict; Max-Age=43200" + secure;
    location.reload();
  });
</script>
</html>
"""


# With the right PIN in the cookie, /public/pin sends the browser back to the page. A page,
# not a redirect: the panel's proxy may follow redirects itself.
BACK_PAGE = """<!doctype html>
<html lang="ro"><meta charset="utf-8">
<title>Camera de control | FestFlow</title>
<script>location.replace("./");</script>
<a href="./">Înapoi la camera de control</a>
</html>
"""


def _pin_from(cookies: str | None) -> str | None:
    for part in (cookies or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == PIN_COOKIE:
            return value
    return None


def route(path: str, cookies: str | None, pin: str) -> tuple[str, str]:
    """Where a request goes: ("ws", access), ("file", relative), ("pin", message) or
    ("back", "").

    Requests under /public/ come from the internet, through the panel's proxy. They always
    get the page and a socket, but the socket only controls the simulation with the
    operator's PIN in a cookie: its access is "control" with the PIN and "view" without,
    and a view-only socket can only read (READ_ONLY_COMMANDS). /public/pin is the form that
    asks for the PIN; with the right one it sends the browser back to the page. Everything
    else is local, with access "local": the panel's own connection, or a laptop on an SSH
    tunnel. Without a configured PIN nothing public ever gets control.
    """
    path = path.split("?", 1)[0]
    if not path.startswith(PUBLIC_PREFIX):
        if path == "/ws":
            return ("ws", "local")
        return ("file", "index.html" if path in ("", "/") else path.lstrip("/"))
    path = path[len(PUBLIC_PREFIX) - 1 :]
    given = _pin_from(cookies)
    allowed = bool(pin) and given is not None and hmac.compare_digest(given.encode(), pin.encode())
    if path == "/ws":
        return ("ws", "control" if allowed else "view")
    if path == "/pin":
        if allowed:
            return ("back", "")
        if not pin:
            return ("pin", "Controlul din afară este oprit: serverul nu are CONTROL_PIN.")
        wrong = "PIN greșit. Încearcă din nou." if given is not None else ""
        return ("pin", wrong or "Introdu PIN-ul operatorului.")
    return ("file", "index.html" if path in ("", "/") else path.lstrip("/"))


def _static(connection: ServerConnection, request):
    """Serve the page; anything under /ws continues as a WebSocket.

    The socket closes after each page, and every answer says so (`Connection: close`):
    a proxy that keeps connections alive would otherwise reuse a dead one and answer 500.
    """
    kind, value = route(
        request.path, request.headers.get("Cookie"), os.environ.get("CONTROL_PIN", "")
    )
    if kind == "ws":
        return None
    if kind in ("pin", "back"):
        page = BACK_PAGE if kind == "back" else PIN_PAGE.replace("__MESSAGE__", value)
        body = page.encode()
        headers = Headers(
            {
                "Content-Type": "text/html; charset=utf-8",
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "Connection": "close",
            }
        )
        if kind == "back":
            return Response(200, "OK", headers, body)
        return Response(401, "Unauthorized", headers, body)
    relative = value
    target = (UI_DIR / relative).resolve()
    if UI_DIR not in target.parents or not target.is_file():
        return connection.respond(http.HTTPStatus.NOT_FOUND, "nu există\n")
    body = target.read_bytes()
    content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if content_type.startswith("text/") or content_type.endswith(("javascript", "json")):
        content_type += "; charset=utf-8"
    headers = Headers(
        {
            "Content-Type": content_type,
            "Content-Length": str(len(body)),
            "Cache-Control": "no-store",
            "Connection": "close",
        }
    )
    return Response(200, "OK", headers, body)


async def _serve(room: ControlRoom, host: str, port: int) -> None:
    async with serve(
        room.connection, host, port, process_request=_static, max_size=1 << 20, compression=None
    ):
        print(f"camera de control: http://{host}:{port}", flush=True)
        await room.loop()


def run(
    host: str,
    port: int,
    scenario: str,
    publisher: Publisher,
    overrides: dict | None = None,
    speed: float | None = None,
    start: bool = False,
) -> int:
    try:
        room = ControlRoom(scenario, publisher, overrides)
        room.autostart(speed, start)
    except ValueError as error:  # CommandError is one too
        print(f"error: {error}", file=sys.stderr)
        return 2
    if start:
        print(f"seara „{room.scenario_id}” a pornit, la {room.speed:g}×", flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_serve(room, host, port))
    publisher.close()
    return 0
