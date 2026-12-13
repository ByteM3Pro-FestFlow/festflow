"""One command from the backend's queue, applied to the engine: the only place that knows
both vocabularies, the contract's (`SimulationCommand`, `Action`, `CommandResult` in
`contracts/openapi.yaml`) and the engine's (`PROTOCOL.md`).

`apply` takes one command as the backend lists it and returns the body of its result:
`applied`, with what changed and what was there before (so the backend can build the
inverse command), or `refused`, with a stable code from the contract's `Refusal` list and a
Romanian message that never names a staff member. A refused command changes nothing: every
condition this module can check is checked before the engine is called, and the engine's
own commands validate everything before they change anything.

Three engine pieces this module calls are still being built elsewhere: the journal
(`Engine.command(c, issuer=…, decision_id=…)`), the staff orders (`staff_send`,
`staff_free`, `CommandError.code`) and the visitor notifications (`notify`).
`engine_supports` is the one place that asks the engine which of them it has; without
them, the command is called plainly, and `move_staff`, `release_staff` and
`notify_visitors` are refused with `unsupported_action`.
"""

from __future__ import annotations

import inspect
import re
import traceback

from .engine import CommandError
from .engine.core import STAFF
from .engine.dispatch import ACTIVE
from .engine.queues import MAX_SERVERS

KINDS = (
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
)
ROLE = {"gate": "poarta", "security": "securitate", "medical": "medical"}
ROLE_TEXT = {"gate": "de poartă", "security": "de securitate", "medical": "medical"}
MESSAGE_MAX = 300  # the contract's `Refusal.message`
NOTIFY_TEXT_MAX = 180  # the contract's limit, and the engine's (`notify.TEXT_MAX`)
MAX_LANES = 40
MAX_COUNT = 20
CODE = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")
# Said instead of an engine message that would name a staff member.
NEUTRAL = {
    "no_staff_available": "Nu sunt destui angajați care pot pleca acum.",
    "unreachable": "Locul nu poate fi atins acum.",
    "post_locked": "De la acest post nu pleacă nimeni acum.",
    "nothing_to_release": "Comanda numită nu mai are angajați fixați.",
    "conflict": "Lumea simulată nu permite asta acum.",
}
NEUTRAL_DEFAULT = "Simulatorul a refuzat comanda."
DEFECT = "Simulatorul nu a putut aplica această comandă din cauza unei erori interne."


class Refused(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def engine_supports(engine) -> dict[str, bool]:
    """Which of the pieces still being built the engine has: `issuer` (the journal's
    `command(c, issuer=…, decision_id=…)`), `staff_orders` (`staff_send`, `staff_free`)
    and `notify`. Read from the engine itself, never assumed."""
    try:
        params = inspect.signature(engine.command).parameters
    except (TypeError, ValueError):
        params = {}
    return {
        "issuer": "issuer" in params and "decision_id" in params,
        "staff_orders": callable(getattr(engine, "_cmd_staff_send", None))
        and callable(getattr(engine, "_cmd_staff_free", None)),
        "notify": callable(getattr(engine, "_cmd_notify", None)),
    }


def notified_count(n: int) -> dict:
    """`NotifiedCount`: a count of visitors, hidden between 1 and 9."""
    n = max(0, int(n))
    if 1 <= n <= 9:
        return {"hidden": True}
    return {"hidden": False, "value": n}


def clip(text: str, limit: int = MESSAGE_MAX) -> str:
    text = str(text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------------- applying


def apply(engine, command: dict, run_uid: str) -> dict:
    """Apply one `SimulationCommand` and return its `CommandResult`. Never raises: an
    exception that is not a `CommandError` is an engine defect, logged as `error` and
    answered `invalid_command` with a neutral message."""
    applied_at = engine.iso()
    try:
        effect = _apply(engine, command, run_uid)
    except Refused as refusal:
        return _refused(engine, applied_at, refusal.code, refusal.message)
    except CommandError as error:
        code = getattr(error, "code", None)
        if not isinstance(code, str) or not CODE.match(code) or len(code) > 64:
            code = "invalid_command"
        return _refused(engine, applied_at, code, str(error))
    except Exception as error:  # an engine defect: visible, never fatal
        traceback.print_exc()
        engine.log(
            "error",
            _source(command),
            f"Comanda din coadă a dat o eroare internă în motor ({type(error).__name__}); "
            "a fost refuzată (vezi consola)",
        )
        return _refused(engine, applied_at, "invalid_command", DEFECT)
    result = {"status": "applied", "applied_at": applied_at}
    if effect:
        result["effect"] = effect
    return result


def _refused(engine, applied_at: str, code: str, message: str) -> dict:
    return {
        "status": "refused",
        "applied_at": applied_at,
        "reason": {"code": code, "message": _safe(engine, code, message)},
    }


def _safe(engine, code: str, message: str) -> str:
    """At most 300 characters, never a staff member's label: a message that names one
    is replaced with a neutral text for its code."""
    text = clip(message) or NEUTRAL_DEFAULT
    for label in {a.label for a in engine.agents if a.kind == STAFF and a.label}:
        if re.search(rf"(?<!\w){re.escape(label)}(?!\w)", text):
            return NEUTRAL.get(code, NEUTRAL_DEFAULT)
    return text


def _source(command) -> str:
    return "human" if isinstance(command, dict) and command.get("issuer") == "human" else "agent"


def _apply(engine, command: dict, run_uid: str) -> dict:
    if not isinstance(command, dict):
        raise Refused("invalid_command", "Comanda nu este un obiect.")
    run_id = command.get("run_id")
    if run_id is not None and run_id != run_uid:
        raise Refused(
            "stale_run",
            "Comanda a fost emisă pentru o altă rulare a simulatorului; nu se aplică în aceasta.",
        )
    if engine.t >= engine.end_t:
        raise Refused("finished", "Seara simulată s-a încheiat; nu se mai aplică nimic.")
    action = command.get("action")
    if not isinstance(action, dict):
        raise Refused("invalid_command", "Comanda nu are o acțiune.")
    kind = action.get("kind")
    if kind not in KINDS:
        raise Refused("unsupported_action", clip(f"Simulatorul nu cunoaște acțiunea „{kind}”."))
    if command.get("issuer") not in ("agent", "human"):
        raise Refused("invalid_command", "Comanda nu spune cine a emis-o (agent sau om).")
    return HANDLERS[kind](engine, action, command)


def _issue(engine, c: dict, command: dict) -> dict:
    """The engine call, with who asked when the engine can record it."""
    if engine_supports(engine)["issuer"]:
        return (
            engine.command(c, issuer=command["issuer"], decision_id=command.get("decision_id"))
            or {}
        )
    return engine.command(c) or {}


# ---------------------------------------------------------------------- reading fields


def _int(action: dict, key: str) -> int:
    value = action.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise Refused("invalid_command", f"`{key}` trebuie să fie un număr întreg.")
    return value


def _bool(action: dict, key: str) -> bool:
    value = action.get(key)
    if not isinstance(value, bool):
        raise Refused("invalid_command", f"`{key}` trebuie să fie true sau false.")
    return value


def _str(action: dict, key: str) -> str:
    value = action.get(key)
    if not isinstance(value, str) or not value:
        raise Refused("invalid_command", f"`{key}` lipsește.")
    return value


def _place(value, key: str) -> dict:
    if (
        not isinstance(value, dict)
        or not isinstance(value.get("kind"), str)
        or not isinstance(value.get("id"), str)
    ):
        raise Refused("invalid_command", f"`{key}` trebuie să fie un loc, cu `kind` și `id`.")
    return {"kind": value["kind"], "id": value["id"]}


def _gate(engine, gate_id: str):
    gi = engine.world.gate_index.get(gate_id)
    if gi is None:
        raise Refused("unknown_place", clip(f"Poarta „{gate_id}” nu există în simulator."))
    return engine.gates[gi]


def _stand(engine, poi_id: str) -> int:
    i = engine.stand_index.get(poi_id)
    if i is None:
        raise Refused("unknown_place", clip(f"„{poi_id}” nu este un stand cu coadă în simulator."))
    return i


def _zone(engine, zone_id: str) -> int:
    zi = engine.world.zone_index.get(zone_id)
    if zi is None:
        if zone_id == engine.world.map.perimeter_id:
            raise Refused(
                "unsupported_place",
                "Perimetrul nu se poate închide în simulator; se închid doar zonele din incintă.",
            )
        raise Refused("unknown_place", clip(f"Zona „{zone_id}” nu există în simulator."))
    return zi


def _gate_failure(engine, gate) -> bool:
    """A live `gate_failure` incident keeps this gate closed."""
    return any(
        ch.kind == "gate_failure" and ch.state in ACTIVE and ch.gate == gate.info.index
        for ch in engine.challenges.values()
    )


# ---------------------------------------------------------------------- the ten kinds


def _set_gate_lanes(engine, action: dict, command: dict) -> dict:
    gate = _gate(engine, _str(action, "gate_id"))
    lanes = _int(action, "lanes")
    if not 1 <= lanes <= MAX_LANES:
        raise Refused(
            "out_of_range",
            f"{gate.info.name}: culoarele de bază sunt între 1 și {MAX_LANES}, nu {lanes}.",
        )
    previous = int(gate.lanes)
    _issue(engine, {"cmd": "gate", "id": gate.info.id, "lanes": lanes}, command)
    return {"previous_lanes": previous}


def _set_gate_open(engine, action: dict, command: dict) -> dict:
    gate = _gate(engine, _str(action, "gate_id"))
    want = _bool(action, "open")
    if want and _gate_failure(engine, gate):
        raise Refused(
            "conflict",
            f"{gate.info.name} este blocată de o defecțiune și nu poate fi deschisă acum.",
        )
    previous = bool(gate.open)
    _issue(engine, {"cmd": "gate", "id": gate.info.id, "open": want}, command)
    return {"previous_open": previous}


def _set_stand_servers(engine, action: dict, command: dict) -> dict:
    poi_id = _str(action, "poi_id")
    i = _stand(engine, poi_id)
    servers = _int(action, "servers")
    if not 1 <= servers <= MAX_SERVERS:
        raise Refused(
            "out_of_range",
            f"{engine.stands[i].name}: servesc între 1 și {MAX_SERVERS} oameni deodată, "
            f"nu {servers}.",
        )
    previous = int(engine.q_servers[i])
    _issue(engine, {"cmd": "stand", "id": f"senzor-{poi_id}", "servers": servers}, command)
    return {"previous_servers": previous}


def _set_stand_open(engine, action: dict, command: dict) -> dict:
    poi_id = _str(action, "poi_id")
    i = _stand(engine, poi_id)
    want = _bool(action, "open")
    previous = bool(engine.q_open[i])
    _issue(engine, {"cmd": "stand", "id": f"senzor-{poi_id}", "open": want}, command)
    return {"previous_open": previous}


def _set_zone_closed(engine, action: dict, command: dict) -> dict:
    zone_id = _str(action, "zone_id")
    zi = _zone(engine, zone_id)
    want = _bool(action, "closed")
    previous = bool(engine.zone_closed[zi])
    _issue(engine, {"cmd": "zone", "id": zone_id, "closed": want}, command)
    return {"previous_closed": previous}


def _set_path_closed(engine, action: dict, command: dict) -> dict:
    path_id = _str(action, "path_id")
    e = engine.world.edge_index.get(path_id)
    if e is None:
        raise Refused("unknown_place", clip(f"Aleea „{path_id}” nu există în simulator."))
    want = _bool(action, "closed")
    previous = bool(engine.edge_closed[e])
    _issue(engine, {"cmd": "path", "id": path_id, "closed": want}, command)
    return {"previous_closed": previous}


def _set_dispatcher(engine, action: dict, command: dict) -> dict:
    want = _bool(action, "enabled")
    previous = bool(engine.s["dispatcher"])
    _issue(engine, {"cmd": "set", "key": "dispatcher", "value": want}, command)
    return {"previous_enabled": previous}


def _move_staff(engine, action: dict, command: dict) -> dict:
    if not engine_supports(engine)["staff_orders"]:
        raise Refused(
            "unsupported_action",
            "Simulatorul nu poate muta încă personalul după rol și număr; "
            "comanda nu a schimbat nimic.",
        )
    role = action.get("role")
    if role not in ROLE:
        raise Refused("invalid_command", "`role` trebuie să fie gate, security sau medical.")
    count = _int(action, "count")
    if not 1 <= count <= MAX_COUNT:
        raise Refused(
            "out_of_range", f"Se mută între 1 și {MAX_COUNT} angajați deodată, nu {count}."
        )
    c = {
        "cmd": "staff_send",
        "role": ROLE[role],
        "count": count,
        "to": _place(action.get("to"), "to"),
        "order": _str(command, "id"),
    }
    if action.get("from") is not None:
        c["from"] = _place(action["from"], "from")
    result = _issue(engine, c, command)
    return {"staff_moved": int(result["moved"])}


def _release_staff(engine, action: dict, command: dict) -> dict:
    if not engine_supports(engine)["staff_orders"]:
        raise Refused(
            "unsupported_action",
            "Simulatorul nu poate elibera încă personalul mutat după rol; "
            "comanda nu a schimbat nimic.",
        )
    result = _issue(engine, {"cmd": "staff_free", "order": _str(action, "command_id")}, command)
    return {"staff_moved": int(result.get("released", 0))}


def _audience(engine, place: dict, key: str) -> dict:
    """A `PlaceRef` as the engine's `notify` names a place: a zone (the perimeter is the
    whole site, only as a target), a site entrance, or a stand by its queue sensor."""
    kind, pid = place["kind"], place["id"]
    if kind == "zone":
        if pid == engine.world.map.perimeter_id and key == "target":
            return {"all": True}
        zi = _zone(engine, pid)
        if key == "suggest" and engine.zone_closed[zi]:
            raise Refused("conflict", f"{engine.world.zones[zi].name} este închisă acum.")
        return {"zone": pid}
    if kind == "gate":
        gate = _gate(engine, pid)
        if gate.info.zone >= 0:
            raise Refused(
                "unsupported_place",
                f"{gate.info.name} nu este o intrare în complex; notificarea merge doar acolo.",
            )
        if key == "suggest" and not gate.open:
            raise Refused("conflict", f"{gate.info.name} este închisă acum.")
        return {"gate": pid}
    if kind == "poi":
        _stand(engine, pid)
        return {"stand": f"senzor-{pid}"}
    raise Refused(
        "unsupported_place",
        "O notificare merge doar spre o zonă, o poartă sau un stand, și propune doar unul.",
    )


def _notify_visitors(engine, action: dict, command: dict) -> dict:
    if not engine_supports(engine)["notify"]:
        raise Refused(
            "unsupported_action",
            "Simulatorul nu poate trimite încă notificări vizitatorilor; "
            "comanda nu a schimbat nimic.",
        )
    audience = _audience(engine, _place(action.get("target"), "target"), "target")
    c = {"cmd": "notify", "audience": audience}
    if action.get("suggest") is not None:
        suggest = _audience(engine, _place(action["suggest"], "suggest"), "suggest")
        if ("gate" in suggest) != ("gate" in audience):
            raise Refused(
                "unsupported_place",
                "O poartă se propune doar celor de la o poartă, iar lor doar o poartă.",
            )
        c["suggest"] = suggest
    c["text"] = clip(_str(action, "message"), NOTIFY_TEXT_MAX)
    result = _issue(engine, c, command)
    return {"notified": notified_count(result.get("notified", 0))}


HANDLERS = {
    "move_staff": _move_staff,
    "release_staff": _release_staff,
    "set_gate_lanes": _set_gate_lanes,
    "set_gate_open": _set_gate_open,
    "set_stand_servers": _set_stand_servers,
    "set_stand_open": _set_stand_open,
    "set_zone_closed": _set_zone_closed,
    "set_path_closed": _set_path_closed,
    "notify_visitors": _notify_visitors,
    "set_dispatcher": _set_dispatcher,
}


# ---------------------------------------------------------------------- the log line


def _name(engine, kind: str, pid) -> str:
    if not isinstance(pid, str):
        return "?"
    w = engine.world
    if kind == "gate" and pid in w.gate_index:
        return engine.gates[w.gate_index[pid]].info.name
    if kind == "zone" and pid in w.zone_index:
        return w.zones[w.zone_index[pid]].name
    if kind == "poi" and pid in engine.stand_index:
        return engine.stands[engine.stand_index[pid]].name
    if kind == "zone" and pid == w.map.perimeter_id:
        return "toată incinta"
    if kind == "path":
        return f"aleea {pid}"
    return pid


def describe(engine, action) -> str:
    """What the action asks, in Romanian, with the places' names and no person. Never
    raises: it is called for the log and for the page on whatever the queue holds, and a
    field of the wrong type there must not stop the control room."""
    try:
        return _describe(engine, action)
    except Exception:  # a field of a type the contract does not allow
        return "o comandă cu câmpuri greșite"


def _describe(engine, action) -> str:
    if not isinstance(action, dict):
        return "o comandă fără acțiune"
    kind = action.get("kind")
    place = action.get("to") if isinstance(action.get("to"), dict) else {}
    if kind == "move_staff":
        origin = action.get("from") if isinstance(action.get("from"), dict) else None
        text = (
            f"mută {action.get('count')} angajați {ROLE_TEXT.get(action.get('role'), '')} "
            f"spre {_name(engine, place.get('kind'), place.get('id'))}"
        )
        if origin:
            text += f", de la {_name(engine, origin.get('kind'), origin.get('id'))}"
        return text
    if kind == "release_staff":
        return "eliberează angajații fixați de o comandă anterioară"
    if kind == "set_gate_lanes":
        name = _name(engine, "gate", action.get("gate_id"))
        return f"{name}: {action.get('lanes')} culoare de bază"
    if kind == "set_gate_open":
        verb = "deschide" if action.get("open") else "închide"
        return f"{verb} {_name(engine, 'gate', action.get('gate_id'))}"
    if kind == "set_stand_servers":
        name = _name(engine, "poi", action.get("poi_id"))
        return f"{name}: servesc {action.get('servers')} deodată"
    if kind == "set_stand_open":
        verb = "deschide" if action.get("open") else "închide"
        return f"{verb} standul {_name(engine, 'poi', action.get('poi_id'))}"
    if kind == "set_zone_closed":
        verb = "închide" if action.get("closed") else "redeschide"
        return f"{verb} {_name(engine, 'zone', action.get('zone_id'))}"
    if kind == "set_path_closed":
        verb = "închide" if action.get("closed") else "redeschide"
        return f"{verb} {_name(engine, 'path', action.get('path_id'))}"
    if kind == "notify_visitors":
        target = action.get("target") if isinstance(action.get("target"), dict) else {}
        return f"notificare spre {_name(engine, target.get('kind'), target.get('id'))}"
    if kind == "set_dispatcher":
        return "pornește dispecerul" if action.get("enabled") else "oprește dispecerul"
    return f"acțiune necunoscută „{clip(str(kind), 40)}”"


def log_entry(engine, command, result: dict) -> tuple[str, str, str]:
    """The control room's log entry for one answered command: `(level, kind, text)`,
    `info` when applied, `warn` when refused, `kind` the issuer (`agent` or `human`)."""
    source = _source(command)
    who = "Agentul" if source == "agent" else "Operatorul"
    what = describe(engine, command.get("action") if isinstance(command, dict) else None)
    if result["status"] == "applied":
        return "info", source, clip(f"{who}: {what} (aplicată)")
    reason = result["reason"]
    return "warn", source, clip(f"{who}: {what}, refuzată ({reason['code']}): {reason['message']}")
