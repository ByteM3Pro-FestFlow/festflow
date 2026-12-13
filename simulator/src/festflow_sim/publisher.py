"""Sends what the virtual phones and sensors produce to the FestFlow API, in the same
way real phones do: batches of at most 1,000, idempotent by id, kept in a queue until
the server confirms them (`contracts/README.md`, „Ingestie”).

Network I/O runs in a worker thread, so a slow or dead API never stalls the simulation.
A simulated network outage is the phones' own: the engine keeps their events in an
offline queue and hands them over when the network is back, so nothing here waits.

The queue sensors' readings (`POST /v1/queue-readings`) go the same way, with two
differences. They leave at most once a real second, and when more wait than one request
takes, only the newest of each sensor is kept: what matters is the queue now. And an
API that does not have the endpoint yet (404) is left alone for a while, without
stopping anything else.

With `operations`, the operations picture (`operations.py`) goes to
`PUT /v1/simulation/operations` the same way: only the newest picture not yet sent waits,
at most two leave in a real second, a 404 is said once and asked again every 30 real
seconds, and a picture the API refuses (422) is dropped and reported, never resent. A
picture is whole, so dropping an older unsent one loses nothing.

With `operations` the publisher also reads the backend's command queue
(`GET /v1/simulation/commands`) on a third thread, once a real second and at once after a
result was posted, also while the clock stands. Commands go to the control room in
`sequence` order (`take_commands`); the control room applies each once (`inbox.py`) and
hands its result back (`offer_command_result`), which is posted to
`POST /v1/simulation/commands/{id}/result` until the API answers. The cursor (`after`) moves
past a command only once its result got a final answer, so a result is never lost while the
process lives: a network failure keeps it and tries again on the next poll.

With `operations` a fourth thread asks the backend for its agent's state
(`GET /v1/events/{event_id}/agent/mode`) every three real seconds, for the control room's
Agent tab: a backend without the agent (404) is asked again every 30 real seconds and is
no error, and the call never waits in front of a picture or a command. `link()` says how
the road to the backend is doing: pictures, commands and the problems that last.

A second thread reads the puppets' targets (`GET /v1/simulation/puppets`) a few times a
second, so that a puppet dragged in the FestFlow panel moves in the engine too. The same
thread reads, once a minute, the favourite artists each real phone chose in the app: a
phone that walks on its own (`engine/autowalk.py`) goes to see them.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path

BATCH = 1000
DEVICE_BATCH = 5000
QUEUE_BATCH = 500  # the contract's limit for one request of queue readings
QUEUE_PERIOD_S = 1.0  # at most one request of queue readings in a real second
QUEUE_MISSING_RETRY_S = 30.0  # an API without the endpoint is asked again this often
QUEUE_PATH = "/v1/queue-readings"
OPERATIONS_PATH = "/v1/simulation/operations"
OPERATIONS_PERIOD_S = 0.5  # at most two pictures in a real second
OPERATIONS_MISSING_RETRY_S = 30.0  # an API without the endpoint is asked again this often
COMMANDS_PATH = "/v1/simulation/commands"
COMMANDS_POLL_S = 1.0  # the queue is read once a real second, and at once after a result
COMMANDS_MIN_GAP_S = 0.1  # never two reads closer than this, even after results
COMMANDS_MISSING_RETRY_S = 30.0  # an API without the queue is asked again this often
COMMANDS_TIMEOUT_S = 3.0
AGENT_MODE_PATH = "/v1/events/{event_id}/agent/mode"
MODE_POLL_S = 3.0  # the agent's state on the backend is asked for this often
MODE_MISSING_RETRY_S = 30.0  # a backend without the agent is asked again this often
MODE_TIMEOUT_S = 2.0
LINK_STALE_S = 30.0  # with no picture accepted for this long the link is not ok
DROP_STATUSES = {422}  # the contract: only an unreadable batch is thrown away
PUPPET_POLL_S = 0.2  # a drag in the panel reaches the engine well within a second
PUPPET_TIMEOUT_S = 2.0
# The team's real iPhones are puppets too, registered by the Mac bridge under these labels.
REAL_PHONE_LABEL = "iPhone"
FAVORITES_EVERY_S = 60.0  # a favourite chosen in the app shows in the walk within a minute


class _NewRun(Exception):
    """A new run began while this pass was sending: start the pass again from the top."""


class Publisher:
    def __init__(
        self,
        base_url: str = "",
        token: str = "",
        event_id: str = "",
        events_out: Path | None = None,
        timeout: float = 10.0,
        reset_remote: bool = False,
        wait_for_start: bool = False,
        operations: bool = False,
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.event_id = event_id
        self.timeout = timeout
        self.enabled = bool(self.base_url)
        self.events: deque[dict] = deque()
        self.readings: deque[dict] = deque()
        self.devices: deque[dict] = deque()
        self.queue_readings: deque[dict] = deque()
        self._queue_next = 0.0  # no request of queue readings before this moment
        self._queue_missing = False  # the API answered 404: said once, retried rarely
        self.sent_queue_readings = 0
        # The operations picture: off unless asked for, and only with an API to send to.
        self.operations_enabled = bool(operations and self.enabled)
        self._picture: dict | None = None  # the newest picture not yet sent
        self._picture_next = 0.0  # no picture leaves before this moment
        self._picture_missing = False  # the API answered 404: said once, retried rarely
        self._picture_errors: list[str] = []  # refused pictures, for the control room's log
        self.sent_operations = 0
        # The command queue: read with the operations picture, never without it.
        self.commands_enabled = self.operations_enabled
        self._commands_inbox: list[dict] = []  # read, not yet taken by the control room
        self._results_out: dict[str, dict] = {}  # command id -> result, not yet answered
        self._unanswered: dict[str, int] = {}  # command id -> sequence, no final answer yet
        self._seq_seen = 0  # the highest `sequence` read
        self._from_zero = False  # the API refused the cursor: read from 0 once
        self._commands_next = 0.0  # no read of the queue before this moment
        self._commands_last = 0.0  # when the queue was last read
        self._commands_missing = False  # the API answered 404 at 0: said once, retried rarely
        self._commands_failing = False  # the queue's last call failed: counted once
        self._result_gone_said = False  # a result for a command the API no longer has
        self._command_notes: list[tuple[str, str]] = []  # (level, text) for the log
        self._commands_wake = threading.Event()
        self.commands_applied = 0
        self.commands_refused = 0
        # The Agent tab: when the API last accepted a picture, the problems that last on
        # each road to it (road -> text, newest last) and the agent's state there.
        self._picture_ok_at: float | None = None
        self._link_errors: dict[str, str] = {}
        self._agent_mode: dict | None = None  # None: never answered, or no agent there (404)
        self.clock: dict | None = None
        self.reset_remote = reset_remote
        self._reset_due = False
        self.waiting = wait_for_start  # nothing is sent until release()
        self._generation = 0  # bumped by reset(): batches in flight belong to an old run
        self.sent_events = 0
        self.sent_readings = 0
        self.sent_devices = 0
        self.rejected = 0
        self.errors = 0
        self.last_error = ""
        self.online = True
        self.puppet_moves = 0
        self._puppets: set[str] = set()  # device ids of this run's puppets
        self._puppet_seq: dict[str, int] = {}  # the last `sequence` seen of each
        self._moves: list[dict] = []  # new targets, not yet taken by the engine
        self._ever: set[str] = set()  # every puppet this process registered, in any run
        # The real phones the API lists now, device_id -> {"label", "lat", "lon"}; None
        # until the first answer.
        self._real: dict[str, dict] | None = None
        self._real_out: dict[str, tuple[float, float]] = {}  # targets to post, newest only
        self._real_posted: dict[str, deque] = {}  # targets we posted: not moves when read
        self._notify_out: list[str] = []  # real phones asked to show an activation notification
        self._notify_done: list[tuple[str, str]] = []  # (device_id, error or ""), not yet taken
        self._real_favs: dict[str, list[str]] = {}  # the artists each real phone chose
        self._real_favs_at: dict[str, float] = {}  # when each was last asked for
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False
        self._out = open(events_out, "a", encoding="utf-8") if events_out else None  # noqa: SIM115
        self._thread = None
        if self.enabled:
            self._thread = threading.Thread(target=self._run, name="publisher", daemon=True)
            self._thread.start()
            threading.Thread(target=self._poll_puppets, name="puppets", daemon=True).start()
            if self.commands_enabled:
                threading.Thread(target=self._poll_commands, name="commands", daemon=True).start()
            if self.operations_enabled:
                threading.Thread(target=self._poll_mode, name="agent-mode", daemon=True).start()

    @property
    def wants_events(self) -> bool:
        return self.enabled or self._out is not None

    # ------------------------------------------------------------------ feeding

    def offer(
        self,
        devices: list[dict],
        events: list[dict],
        readings: list[dict],
        queue_readings: list[dict] | tuple = (),
    ) -> None:
        """`queue_readings` are not written to the events file: the golden stream is
        what the phones and the gate sensors produce."""
        if self._out is not None:
            # In the order a delivery pass sends them: phones, readings, events.
            for item in devices:
                self._out.write(json.dumps({"device": item}, ensure_ascii=False) + "\n")
            for item in readings:
                self._out.write(json.dumps({"reading": item}, ensure_ascii=False) + "\n")
            for item in events:
                self._out.write(json.dumps(item, ensure_ascii=False) + "\n")
            if devices or events or readings:
                self._out.flush()
        if not self.enabled:
            return
        with self._lock:
            self.devices.extend(devices)
            self.events.extend(events)
            self.readings.extend(readings)
            self.queue_readings.extend(queue_readings)
            self._thin_queue_readings()
            self._puppets.update(d["device_id"] for d in devices if d.get("puppet"))
            self._ever.update(self._puppets)
        if devices or events or readings or queue_readings:
            self._wake.set()

    def _thin_queue_readings(self) -> None:
        """Called with the lock held. Past the first request's worth, which may be on
        the wire, keep only the newest reading of each sensor: at a high speed, or with
        the API away, the queue stays small and what leaves next is the present."""
        if len(self.queue_readings) <= QUEUE_BATCH:
            return
        tail = [self.queue_readings.pop() for _ in range(len(self.queue_readings) - QUEUE_BATCH)]
        newest: dict[str, dict] = {}
        for reading in tail:  # newest first
            newest.setdefault(reading["poi_id"], reading)
        self.queue_readings.extend(reversed(newest.values()))

    def offer_operations(self, picture: dict) -> None:
        """The newest operations picture. It replaces any older one not yet sent: each
        picture is whole, so the older one has nothing the newer lacks."""
        if not self.operations_enabled:
            return
        with self._lock:
            self._picture = picture
        self._wake.set()

    def take_operations_errors(self) -> list[str]:
        """The API's messages for refused pictures since the last call, oldest first."""
        with self._lock:
            errors, self._picture_errors = self._picture_errors, []
        return errors

    def set_clock(self, now_iso: str, speed: float, running: bool) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.clock = {
                "now": now_iso,
                "speed": min(3600.0, max(0.001, speed)),
                "running": running,
            }
        self._wake.set()

    def reset(self) -> None:
        """A new run started: forget everything queued for the old one. With
        `reset_remote`, the API is also asked to empty the evening before anything of
        the new run is sent."""
        with self._lock:
            self._generation += 1
            self.devices.clear()
            self.events.clear()
            self.readings.clear()
            self.queue_readings.clear()
            self._picture = None
            self.clock = None
            self._reset_due = self.reset_remote
            self._puppets.clear()
            self._puppet_seq.clear()
            self._moves.clear()
            # The old run's commands not answered yet are read again: the control room,
            # emptied too, refuses them with `stale_run`.
            self._commands_inbox.clear()
            self._results_out.clear()
            self._result_gone_said = False
        self._wake.set()

    def release(self) -> None:
        """The operator started a run: from here on everything is sent. Until then, with
        `wait_for_start`, the API keeps whatever it had before this process began."""
        self.waiting = False
        self._wake.set()

    def close(self) -> None:
        self._stop = True
        self._wake.set()
        self._commands_wake.set()
        if self._out is not None:
            self._out.close()

    def stats(self) -> dict:
        return {
            "enabled": self.enabled,
            "online": self.online,
            "queued": len(self.events)
            + len(self.readings)
            + len(self.devices)
            + len(self.queue_readings),
            "queued_events": len(self.events),
            "sent_events": self.sent_events,
            "sent_readings": self.sent_readings,
            "sent_queue_readings": self.sent_queue_readings,
            "sent_devices": self.sent_devices,
            "rejected": self.rejected,
            "errors": self.errors,
            "last_error": self.last_error,
            "target": self.base_url,
            "puppet_moves": self.puppet_moves,
            "operations_enabled": self.operations_enabled,
            "sent_operations": self.sent_operations,
            "commands_applied": self.commands_applied,
            "commands_refused": self.commands_refused,
        }

    # ------------------------------------------------------------------ commands

    def take_commands(self) -> list[dict]:
        """The commands read from the queue since the last call, in `sequence` order. A
        command may come again (it stays listed until its result is stored): the control
        room applies it once and answers with the result it kept."""
        with self._lock:
            commands, self._commands_inbox = self._commands_inbox, []
        return commands

    def offer_command_result(self, command_id: str, result: dict, fresh: bool = True) -> None:
        """The result of one command, to post until the API answers. `fresh` is false for a
        result sent again for a command read again: it is not counted twice."""
        if not self.commands_enabled:
            return
        with self._lock:
            self._results_out[command_id] = result
            if fresh:
                if result.get("status") == "applied":
                    self.commands_applied += 1
                else:
                    self.commands_refused += 1
        self._commands_wake.set()

    def take_command_notes(self) -> list[tuple[str, str]]:
        """What went wrong with posting results since the last call, `(level, text)`."""
        with self._lock:
            notes, self._command_notes = self._command_notes, []
        return notes

    def pending_results(self) -> int:
        with self._lock:
            return len(self._results_out)

    def _cursor(self) -> int:
        """Called with the lock held. Past every command read, except one still waiting
        for a final answer to its result: the read starts just before the oldest such."""
        if self._unanswered:
            return min(self._unanswered.values()) - 1
        return self._seq_seen

    def _commands_in(self, listed: list) -> None:
        """A page of the queue, as the API listed it: into the inbox in `sequence` order.
        A command already waiting in the inbox is not added twice."""
        commands = [
            c
            for c in listed
            if isinstance(c, dict)
            and isinstance(c.get("id"), str)
            and isinstance(c.get("sequence"), int)
            and not isinstance(c.get("sequence"), bool)
        ]
        commands.sort(key=lambda c: c["sequence"])
        listed_ids = {c["id"] for c in commands}
        with self._lock:
            waiting = {c["id"] for c in self._commands_inbox}
            for c in commands:
                self._seq_seen = max(self._seq_seen, c["sequence"])
                # Listed means pending on the API: the cursor stays before it until our
                # result for it gets a final answer.
                self._unanswered.setdefault(c["id"], c["sequence"])
                if c["id"] not in waiting:
                    self._commands_inbox.append(c)
                    waiting.add(c["id"])
            # Not listed any more (answered, or expired on the API) and no result of ours
            # waiting: nothing to keep the cursor for.
            for gone in [
                i
                for i in self._unanswered
                if i not in listed_ids and i not in self._results_out and i not in waiting
            ]:
                del self._unanswered[gone]

    def _read_commands(self, generation: int) -> None:
        with self._lock:
            after = 0 if self._from_zero else self._cursor()
        try:
            answer = self._call(
                "GET", f"{COMMANDS_PATH}?after={after}", None, timeout=COMMANDS_TIMEOUT_S
            )
        except urllib.error.HTTPError as error:
            if error.code in (404, 422) and after > 0:
                # The API does not know this cursor (its evening was emptied): from 0.
                with self._lock:
                    self._from_zero = True
                self._commands_next = 0.0
                return
            if error.code == 404:
                self._commands_next = time.monotonic() + COMMANDS_MISSING_RETRY_S
                self._link("commands", f"{COMMANDS_PATH}: HTTP 404, API-ul nu are coada de comenzi")
                if not self._commands_missing:
                    self._commands_missing = True
                    self.errors += 1
                    self.last_error = (
                        f"{COMMANDS_PATH}: HTTP 404, API-ul nu are încă coada de comenzi; "
                        f"reîncerc la {COMMANDS_MISSING_RETRY_S:g} s, restul pleacă normal"
                    )
                    print(self.last_error, flush=True)
                return
            self._commands_fail(f"{COMMANDS_PATH}: HTTP {error.code}")
            return
        except Exception as error:  # the network: read again in a second
            self._commands_fail(f"{COMMANDS_PATH}: {str(error)[:150]}")
            return
        self._commands_failing = False
        self._link("commands", None)
        if self._commands_missing:
            self._commands_missing = False
            print(f"{COMMANDS_PATH}: API-ul are acum coada de comenzi", flush=True)
        with self._lock:
            if generation != self._generation:
                return  # read for the old run: the next read is for the new one
            self._from_zero = False
        listed = answer.get("commands") if isinstance(answer, dict) else None
        self._commands_in(listed if isinstance(listed, list) else [])

    def _commands_fail(self, text: str) -> None:
        """A failed call to the queue: said in `last_error`, counted in `errors` once per
        spell of failures, not once a second while the API is away."""
        self._link("commands", text)
        if not self._commands_failing:
            self._commands_failing = True
            self.errors += 1
        self.last_error = text

    def _post_results(self) -> bool:
        """Post every result that waits. A result leaves only on a final answer: 200
        (stored), 404 (the API's evening was emptied: dropped, said once), 409 (the API
        holds another status: a defect somewhere) or 422 (never accepted). Anything else is
        tried again on the next poll. Returns whether any was stored."""
        with self._lock:
            waiting = list(self._results_out.items())
        stored = False
        for command_id, result in waiting:
            note = None
            try:
                self._call(
                    "POST",
                    f"{COMMANDS_PATH}/{urllib.parse.quote(command_id, safe='')}/result",
                    result,
                    timeout=COMMANDS_TIMEOUT_S,
                )
                stored = True
                self._commands_failing = False
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    if not self._result_gone_said:
                        self._result_gone_said = True
                        note = (
                            "warn",
                            "Backend-ul nu mai are comanda la care răspund (seara lui a fost "
                            "golită, HTTP 404); rezultatul nu se mai trimite",
                        )
                elif error.code in (409, 422):
                    message = _server_message(error)
                    note = (
                        "error",
                        f"Rezultatul unei comenzi a fost respins (HTTP {error.code}): {message}",
                    )
                    self.errors += 1
                    self.last_error = f"{COMMANDS_PATH}: HTTP {error.code}: {message}"
                    if error.code == 422:
                        self.rejected += 1
                else:  # 5xx, 401: this one waits for the next poll, the others go
                    self._commands_fail(f"{COMMANDS_PATH}: rezultat, HTTP {error.code}")
                    continue
            except Exception as error:  # the network: every result waits for the next poll
                self._commands_fail(f"{COMMANDS_PATH}: rezultat: {str(error)[:150]}")
                break
            with self._lock:
                if self._results_out.get(command_id) is result:
                    del self._results_out[command_id]
                self._unanswered.pop(command_id, None)
                if note is not None:
                    self._command_notes.append(note)
        return stored

    def _poll_commands(self) -> None:
        """Post the results that wait, then read the queue: once a real second, at once
        after a result was stored (never two reads closer than COMMANDS_MIN_GAP_S), and
        every 30 real seconds only while the API has no queue."""
        while not self._stop:
            pause = min(COMMANDS_POLL_S, self._commands_next - time.monotonic())
            self._commands_wake.wait(timeout=max(0.01, pause))
            self._commands_wake.clear()
            if self._stop:
                return
            if self.waiting:
                continue
            with self._lock:
                generation = self._generation
            if self._post_results() and not self._commands_missing:
                self._commands_next = self._commands_last + COMMANDS_MIN_GAP_S
            now = time.monotonic()
            if now < self._commands_next:
                continue
            self._commands_last = now
            self._commands_next = now + COMMANDS_POLL_S
            self._read_commands(generation)

    # ------------------------------------------------------------------ the agent tab

    def _link(self, road: str, error: str | None) -> None:
        """A problem on one road to the backend (`operations`, `commands`, `delivery`,
        `mode`), or None when its last call went well. `link` says the newest one."""
        with self._lock:
            self._link_errors.pop(road, None)
            if error:
                self._link_errors[road] = error

    def link(self, now: float | None = None) -> dict:
        """`status.agent.link` (PROTOCOL.md): pictures and commands, and whether the road to
        the backend works now."""
        now = time.monotonic() if now is None else now
        with self._lock:
            errors = list(self._link_errors.values())
            at = self._picture_ok_at
        age = None if at is None else round(max(0.0, now - at), 1)
        return {
            "pictures_sent": self.sent_operations,
            "last_picture_age_s": age,
            "commands_applied": self.commands_applied,
            "commands_refused": self.commands_refused,
            "ok": not errors and age is not None and age <= LINK_STALE_S,
            "error": errors[-1] if errors else None,
        }

    def agent_mode(self) -> dict | None:
        """The agent's state on the backend, as it last answered: `mode`, `status`,
        `available`, `paused_reason`. None while it never answered or has no agent."""
        with self._lock:
            return None if self._agent_mode is None else dict(self._agent_mode)

    def _read_mode(self) -> float:
        """Ask the backend for its agent once. Returns how long to wait before the next
        question: 404 is a backend without the agent, no error, asked again rarely; any
        other failure keeps the last known state and is said in `link`."""
        path = AGENT_MODE_PATH.format(event_id=urllib.parse.quote(self.event_id, safe=""))
        try:
            answer = self._call("GET", path, None, timeout=MODE_TIMEOUT_S)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                with self._lock:
                    self._agent_mode = None
                self._link("mode", None)
                return MODE_MISSING_RETRY_S
            self._link("mode", f"Starea agentului de pe backend: HTTP {error.code}")
            return MODE_POLL_S
        except Exception as error:  # the network: the last known state stays
            self._link("mode", f"Starea agentului de pe backend: {str(error)[:150]}")
            return MODE_POLL_S
        state = _agent_state(answer)
        if state is None:
            self._link("mode", "Starea agentului de pe backend: un răspuns fără mod și stare")
            return MODE_POLL_S
        with self._lock:
            self._agent_mode = state
        self._link("mode", None)
        return MODE_POLL_S

    def _poll_mode(self) -> None:
        """On a thread of its own, so a slow backend never holds a picture or a command.
        Like the other roads, it waits for the start when the API keeps its data."""
        while not self._stop:
            pause = 0.1 if self.waiting else self._read_mode()
            deadline = time.monotonic() + pause
            while not self._stop and time.monotonic() < deadline:
                time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))

    # ------------------------------------------------------------------ puppets

    def take_puppet_moves(self) -> list[dict]:
        """The targets set in the panel since the last call, oldest first:
        `{"device_id", "lat", "lon", "sequence"}`. Only this run's puppets."""
        with self._lock:
            moves, self._moves = self._moves, []
        return moves

    def real_phones(self) -> dict[str, dict] | None:
        """The real phones the API lists now: `{device_id: {"label", "lat", "lon"}}`, with
        `lat` and `lon` None until one was moved. None before the API's first answer."""
        with self._lock:
            return None if self._real is None else {k: dict(v) for k, v in self._real.items()}

    def real_favorites(self) -> dict[str, list[str]]:
        """The favourite artists read from the API so far, `{device_id: [artist_id]}`.
        A phone is missing until its first answer; an empty list means it chose none."""
        with self._lock:
            return {k: list(v) for k, v in self._real_favs.items()}

    def _read_favorites(self) -> None:
        """Ask the API for the favourites of one real phone, the one asked longest ago,
        if a minute has passed. A 404 means the phone chose nothing; with any other
        failure what was known stays, and the simulation never waits for the answer."""
        now = time.monotonic()
        with self._lock:
            listed = list(self._real or ())
            for gone in [d for d in self._real_favs_at if d not in listed]:
                self._real_favs_at.pop(gone)
                self._real_favs.pop(gone, None)
            due = [d for d in listed if now - self._real_favs_at.get(d, -1e18) >= FAVORITES_EVERY_S]
            device_id = min(due, key=lambda d: self._real_favs_at.get(d, -1e18)) if due else None
        if device_id is None:
            return
        favorites = None
        try:
            answer = self._call(
                "GET",
                f"/v1/devices/{urllib.parse.quote(device_id, safe='')}"
                f"/events/{urllib.parse.quote(self.event_id, safe='')}/preferences",
                None,
                timeout=PUPPET_TIMEOUT_S,
            )
            chosen = answer.get("favorite_artist_ids") if isinstance(answer, dict) else None
            favorites = [str(a) for a in chosen] if isinstance(chosen, list) else []
        except urllib.error.HTTPError as error:
            if error.code == 404:
                favorites = []
        except Exception:  # noqa: S110  the network: asked again in a minute
            pass
        with self._lock:
            self._real_favs_at[device_id] = now
            if favorites is not None:
                self._real_favs[device_id] = favorites

    def move_real_phone(self, device_id: str, lat: float, lon: float) -> None:
        """A real phone moved in the control room, by the operator's hand or walking on
        its own: tell the API, which the bridge follows. Only the newest target of each
        phone is sent, so nothing piles up while the API does not answer."""
        if not self.enabled or self.waiting:
            return
        with self._lock:
            self._real_out[device_id] = (lat, lon)
            self._real_posted.setdefault(device_id, deque(maxlen=64)).append((lat, lon))

    def _post_real_moves(self) -> None:
        with self._lock:
            out, self._real_out = self._real_out, {}
        for device_id, (lat, lon) in out.items():
            try:
                self._call(
                    "POST",
                    f"/v1/simulation/puppets/{device_id}/move",
                    {"lat": lat, "lon": lon},
                    timeout=PUPPET_TIMEOUT_S,
                )
            except Exception as error:  # the next drag sends a newer target anyway
                self.errors += 1
                self.last_error = f"mutarea telefonului real: {str(error)[:150]}"

    def notify_real_phone(self, device_id: str) -> None:
        """Ask the API for an activation notification on a real phone: the bridge sees its
        `notify_sequence` grow and makes the phone show the activation nearest to where it
        is. Posted by the puppets' thread; how it went comes back in take_notifications()."""
        with self._lock:
            if device_id not in self._notify_out:  # one press waiting is enough
                self._notify_out.append(device_id)

    def take_notifications(self) -> list[tuple[str, str]]:
        """How the notifications asked for since the last call went, oldest first:
        `(device_id, error)`, with an empty error when the API took it."""
        with self._lock:
            done, self._notify_done = self._notify_done, []
        return done

    def _post_notifications(self) -> None:
        with self._lock:
            out, self._notify_out = self._notify_out, []
        for device_id in out:
            error = ""
            try:
                self._call(
                    "POST",
                    f"/v1/simulation/puppets/{urllib.parse.quote(device_id, safe='')}/notify",
                    None,
                    timeout=PUPPET_TIMEOUT_S,
                )
            except urllib.error.HTTPError as failed:
                if failed.code == 404:
                    error = "API-ul nu o are încă sau telefonul nu mai este marionetă (404)"
                else:
                    error = f"API-ul a răspuns {failed.code}"
            except Exception as failed:
                error = f"API-ul nu răspunde ({str(failed)[:120]})"
            if error:
                self.errors += 1
                self.last_error = f"notificarea de activare: {error}"
            with self._lock:
                self._notify_done.append((device_id, error))

    def _poll_puppets(self) -> None:
        while not self._stop:
            time.sleep(PUPPET_POLL_S)
            with self._lock:
                generation = self._generation
            if self.waiting:
                continue
            self._post_real_moves()
            self._post_notifications()
            try:
                listed = self._call("GET", "/v1/simulation/puppets", None, timeout=PUPPET_TIMEOUT_S)
            except Exception:  # the delivery thread reports the API's state
                time.sleep(1.0)
                continue
            self._see_puppets(listed.get("puppets") or [], generation)
            self._read_favorites()

    def _see_puppets(self, puppets: list, generation: int) -> None:
        """A puppet moves when its `sequence` grows. Puppets of other runs and the
        iPhones the Mac bridge drives are not ours and are left alone. The first sight
        of a puppet, and a `sequence` that went down (the API's evening was emptied),
        only set the reference: neither is a move."""
        with self._lock:
            if generation != self._generation:
                return
            real: dict[str, dict] = {}
            for puppet in puppets:
                device_id = puppet.get("device_id") if isinstance(puppet, dict) else None
                sequence = puppet.get("sequence") if device_id else None
                if not isinstance(device_id, str) or not isinstance(sequence, int):
                    continue
                target = puppet.get("target") or {}
                has_target = "lat" in target and "lon" in target
                ours = device_id in self._puppets
                if not ours:
                    # A real phone: never one this process registered, in any of its runs.
                    label = str(puppet.get("label") or "")
                    if device_id in self._ever or not label.startswith(REAL_PHONE_LABEL):
                        continue
                    real[device_id] = {
                        "label": label,
                        "lat": float(target["lat"]) if has_target else None,
                        "lon": float(target["lon"]) if has_target else None,
                    }
                last = self._puppet_seq.get(device_id)
                self._puppet_seq[device_id] = sequence
                if last is None or sequence <= last or not has_target:
                    continue
                if not ours and any(
                    abs(float(target["lat"]) - lat) < 1e-6
                    and abs(float(target["lon"]) - lon) < 1e-6
                    for lat, lon in self._real_posted.get(device_id, ())
                ):
                    continue  # the target the control room itself sent, read back
                self._moves.append(
                    {
                        "device_id": device_id,
                        "lat": float(target["lat"]),
                        "lon": float(target["lon"]),
                        "sequence": sequence,
                    }
                )
                self.puppet_moves += 1
            self._real = real

    # ------------------------------------------------------------------ sending

    def _call(self, method: str, path: str, body: dict | None, timeout: float = 0.0) -> dict:
        headers = {"Authorization": f"Bearer {self.token}"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path, data=data, method=method, headers=headers
        )
        with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
            raw = response.read()
        return json.loads(raw) if raw else {}

    def _send_clock(self, generation: int) -> None:
        """Send the newest clock set with `set_clock`, if one is waiting. If the call
        fails, the clock waits for the next try, unless a newer one came meanwhile."""
        with self._lock:
            if generation != self._generation:
                raise _NewRun
            clock, self.clock = self.clock, None
        if clock is None:
            return
        try:
            self._call("PUT", "/v1/simulation/clock", clock)
        except Exception:
            with self._lock:
                if generation == self._generation:
                    self.clock = self.clock or clock
            raise

    def _send(self, queue: deque, size: int, path: str, wrap, generation: int) -> int:
        """Send one batch from the head of `queue`. The batch leaves the queue only on
        a 200, or on a 422, which says it will never be accepted. Raises `_NewRun` if
        the run changed before or during the call, so that a new run always starts with
        its reset, clock and devices and never with events of phones not yet registered.

        A waiting clock goes out first: the engine adds events all the time, so with a
        slow API the queues may never empty, and a pause or a speed change must not
        wait behind them."""
        self._send_clock(generation)
        with self._lock:
            if generation != self._generation:
                raise _NewRun
            batch = [queue[i] for i in range(min(size, len(queue)))]
        if not batch:
            return 0
        try:
            result = self._call("POST", path, wrap(batch))
        except urllib.error.HTTPError as error:
            if error.code not in DROP_STATUSES:
                raise
            self.errors += 1
            self.last_error = f"{path}: HTTP {error.code}, lot aruncat"
            result = {"rejected": batch}
        with self._lock:
            if generation != self._generation:
                raise _NewRun  # the queue now holds the new run's items: leave them
            for _ in batch:
                queue.popleft()
        self.rejected += len(result.get("rejected", []))
        return len(batch)

    def _pass(self) -> None:
        """One delivery pass, always in the order: remote reset, clock, devices,
        sensor readings, phone events, queue readings. A clock set later in the pass
        goes out before the next batch."""
        if self.waiting:
            return
        with self._lock:
            generation = self._generation
            reset_due = self._reset_due
        if reset_due:
            self._call("POST", "/v1/simulation/reset", None)
            with self._lock:
                if generation != self._generation:
                    raise _NewRun
                self._reset_due = False
        self._send_clock(generation)
        while not self._stop:
            sent = self._send(
                self.devices,
                DEVICE_BATCH,
                "/v1/simulation/devices",
                lambda b: {"event_id": self.event_id, "devices": b},
                generation,
            )
            self.sent_devices += sent
            if sent:
                continue  # every phone is registered before anything else goes out
            done = self._send(
                self.readings, BATCH, "/v1/sensor-readings", lambda b: {"readings": b}, generation
            )
            self.sent_readings += done
            sent += done
            done = self._send(
                self.events, BATCH, "/v1/location-events", lambda b: {"events": b}, generation
            )
            self.sent_events += done
            sent += done
            self._send_queue_readings(generation)
            self._send_operations(generation)
            if not sent:
                break

    def _send_queue_readings(self, generation: int) -> None:
        """One request of queue readings, if a real second passed since the last one.
        An API without the endpoint (404) is not an API that is down: it is said once,
        the readings wait, thinned to the newest, and the endpoint is tried again
        rarely. Any other failure is the publisher's usual one: keep and retry."""
        if not self.queue_readings or time.monotonic() < self._queue_next:
            return
        self._queue_next = time.monotonic() + QUEUE_PERIOD_S
        try:
            done = self._send(
                self.queue_readings,
                QUEUE_BATCH,
                QUEUE_PATH,
                lambda b: {"readings": b},
                generation,
            )
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            self._queue_next = time.monotonic() + QUEUE_MISSING_RETRY_S
            if not self._queue_missing:
                self._queue_missing = True
                self.errors += 1
                self.last_error = (
                    f"{QUEUE_PATH}: HTTP 404, API-ul nu primește încă citirile de coadă; "
                    f"reîncerc la {QUEUE_MISSING_RETRY_S:g} s, restul pleacă normal"
                )
                print(self.last_error, flush=True)
            return
        if self._queue_missing:
            self._queue_missing = False
            print(f"{QUEUE_PATH}: API-ul primește acum citirile de coadă", flush=True)
        self.sent_queue_readings += done

    def _send_operations(self, generation: int) -> None:
        """The newest operations picture, if one waits and half a real second passed since
        the last one. A 404 is an API without the endpoint: said once, the picture waits
        (replaced by newer ones) and the endpoint is asked again rarely. A 422 means this
        picture will never be accepted: it is dropped, counted and reported. Anything else
        is the publisher's usual failure: the newest picture is kept and sent again."""
        if not self.operations_enabled:
            return
        now = time.monotonic()
        with self._lock:
            if generation != self._generation:
                raise _NewRun
            picture = self._picture
        if picture is None or now < self._picture_next:
            return
        self._picture_next = now + OPERATIONS_PERIOD_S
        self._send_clock(generation)
        try:
            self._call("PUT", OPERATIONS_PATH, picture)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                self._picture_next = time.monotonic() + OPERATIONS_MISSING_RETRY_S
                self._link("operations", f"{OPERATIONS_PATH}: HTTP 404, API-ul nu primește tabloul")
                if not self._picture_missing:
                    self._picture_missing = True
                    self.errors += 1
                    self.last_error = (
                        f"{OPERATIONS_PATH}: HTTP 404, API-ul nu primește încă tabloul "
                        f"operațional; reîncerc la {OPERATIONS_MISSING_RETRY_S:g} s, "
                        "restul pleacă normal"
                    )
                    print(self.last_error, flush=True)
                return
            if error.code not in DROP_STATUSES:
                raise
            message = _server_message(error)
            self._link("operations", f"Tablou refuzat (HTTP {error.code}): {message}")
            with self._lock:
                if self._picture is picture:
                    self._picture = None
                self._picture_errors.append(
                    f"Tabloul operațional de la {picture.get('as_of', '?')} a fost refuzat "
                    f"(HTTP {error.code}): {message}"
                )
            self.rejected += 1
            self.errors += 1
            self.last_error = f"{OPERATIONS_PATH}: HTTP {error.code}, tablou aruncat: {message}"
            return
        with self._lock:
            if generation != self._generation:
                raise _NewRun
            if self._picture is picture:
                self._picture = None
            self._picture_ok_at = time.monotonic()
        self._link("operations", None)
        if self._picture_missing:
            self._picture_missing = False
            print(f"{OPERATIONS_PATH}: API-ul primește acum tabloul operațional", flush=True)
        self.sent_operations += 1

    def _run(self) -> None:
        backoff = 0.5
        while not self._stop:
            timeout = 1.0
            if self._picture is not None:  # a picture waits for its half second only
                timeout = min(timeout, max(0.01, self._picture_next - time.monotonic()))
            self._wake.wait(timeout=timeout)
            self._wake.clear()
            try:
                self._pass()
                self.online = True
                backoff = 0.5
                self._link("delivery", None)
            except _NewRun:
                self._wake.set()
            except Exception as error:  # network down, 401, 404, 5xx: keep the queue, retry
                if self.online:
                    self.errors += 1
                self.last_error = str(error)[:200]
                self.online = False
                self._link("delivery", f"Livrarea spre API: {str(error)[:150]}")
                time.sleep(backoff)
                backoff = min(10.0, backoff * 2)
                self._wake.set()


def _agent_state(answer) -> dict | None:
    """The four fields of `AgentState` the Agent tab shows, passed on as the backend sends
    them; `paused_reason` is the message of the backend's `Refusal`. None for an answer
    without a mode and a status."""
    if not isinstance(answer, dict):
        return None
    mode, status = answer.get("mode"), answer.get("status")
    if not isinstance(mode, str) or not isinstance(status, str):
        return None
    reason = answer.get("paused_reason")
    if isinstance(reason, dict):
        reason = reason.get("message")
    return {
        "mode": mode[:40],
        "status": status[:40],
        "available": bool(answer.get("available", False)),
        "paused_reason": reason[:300] if isinstance(reason, str) and reason else None,
    }


def _server_message(error: urllib.error.HTTPError) -> str:
    """The `message` of the contract's `Error` body, or the start of whatever came."""
    try:
        raw = error.read()
    except Exception:  # noqa: BLE001  the answer may already be gone
        raw = b""
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        body = {}
    if isinstance(body, dict) and isinstance(body.get("message"), str):
        return body["message"][:300]
    if isinstance(body, dict) and isinstance(body.get("detail"), str):
        return body["detail"][:300]
    text = raw.decode("utf-8", "replace").strip()
    return text[:300] or "fără mesaj"
