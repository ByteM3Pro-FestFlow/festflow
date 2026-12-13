"""Un model cu reguli fixe, pentru verificările fără cheie: fără rețea și fără nimic la întâmplare.

`ScriptedModel` ține locul modelului adevărat (`AGENT_SCRIPTED`). Are aceeași formă ca
`AnthropicModel` (`respond(system, tools, messages) -> Reply`) și trece prin exact același drum:
apelurile lui de unelte sunt verificate de `decisions.precheck` și păstrate de `decisions.record`,
ca ale oricărui model. Nu citește nimic în afară de mesajele primite: primul mesaj al trecerii
(propoziția declanșatorului și documentul scris de `agent_context.render`) și rezultatele
uneltelor. Aceleași mesaje dau același răspuns. Fiecare decizie a lui are `model = "scripted"`.

Regulile primei runde, după problema din propoziția declanșatorului: cea din `problems` al cărei
text sau id stă între ghilimele ori, altfel, cea cu cel mai lung id care apare în propoziție. Un
incident nou, căutat la fel în `incidents` după etichetă sau id, se tratează ca problema lui de
la regula 2:

1. `gate_understaffed` la poarta P, cu lipsa `gap`: `move_staff` cu `min(gap, limita pe mutare,
   angajații de poartă liberi)` angajați de poartă liberi, spre P (dovezi: `gate.gap@gate:P`,
   `gate.staff_present@gate:P`, `staff.gate.free`). Fără niciun angajat de poartă liber: o
   întrebare pentru organizator (`ask_human`).
2. `incident_understaffed` sau `incident_deadline` la incidentul I, medical sau de securitate:
   `move_staff` cu câți lipsesc (`required − responding`), cel mult limita pe mutare și cei
   liberi ai rolului (`medical`, respectiv `security`), spre incident (dovezi:
   `incident.required@incident:I`, `incident.responding@incident:I`, `staff.<rol>.free`). Nu
   lipsește nimeni: `no_action`. Lipsesc, dar nu este nimeni liber: `ask_human`.
3. `stand_queue` la standul S: dacă documentul arată standul deschis (`open`) și cu `servers`
   sub `MAX_SERVERS` (40, maximul din contract), `set_stand_servers` pentru S cu `servers` de
   acum + 1 (dovezi: `stand.wait_seconds@poi:S`, `stand.servers@poi:S`). Altfel (standul închis,
   ajuns la 40 sau fără cifra `servers`), regula de dinainte: `notify_visitors` pentru zona
   standului, cu un mesaj fix care numește zona (dovezi: `stand.wait_seconds@poi:S`,
   `stand.waiting@poi:S`). Un stand care nu este în lista `stands` nu are nici zonă: `no_action`.
   Dacă acțiunea pleacă singură sau devine o propunere decid limitele (`guardrails.autonomy` și
   modul agentului), nu acest model.
4. `zone_near_capacity` sau `zone_over_capacity`: `no_action`, cu o propoziție; acest model nu
   închide zone.
5. Verificarea periodică și orice alt declanșator: `no_action`.

O acțiune pleacă în același răspuns cu `finish_decision`. Sunt citate doar cheile care există în
document. Rundele următoare, după rezultatele uneltelor: dacă o acțiune a fost refuzată, modelul
nu o repetă și nu încearcă alta, ci încheie cu `no_action`, care spune că a fost refuzată (iar
după anularea unui om, că un om a anulat-o); dacă acțiunea a fost acceptată și doar încheierea a
fost refuzată, încheie cu `finish_decision` fără dovezi; altfel, cu `no_action` fără dovezi.
"""

import json
from collections.abc import Iterator
from typing import Any

from festflow.services.agent_model import Reply, ToolCall

MODEL = "scripted"
ROLE_OF_INCIDENT = {"medical": "medical", "security": "security"}
ROLE_WORDS = {"gate": "de poartă", "security": "de pază", "medical": "medicali"}
INCIDENT_PROBLEMS = frozenset({"incident_understaffed", "incident_deadline"})
ZONE_PROBLEMS = frozenset({"zone_near_capacity", "zone_over_capacity"})
# Textul cu care limitele spun că un om a anulat de curând aceeași schimbare (`guardrails`).
UNDONE_BY_A_PERSON = "Un om a anulat"
MESSAGE_LENGTH = 180
# Cele mai multe locuri de servire pe care le acceptă contractul (`SetStandServersAction`).
MAX_SERVERS = 40

NOTHING_TO_DO = "Verificarea periodică nu a găsit nimic care să ceară o acțiune acum."
NOT_HANDLED = "Modelul cu reguli fixe nu are o regulă pentru această situație; rămâne la om."
REFUSED = "Acțiunea aleasă a fost refuzată de limite, deci nu o repet și nu fac nimic acum."
UNDONE = (
    "Un om a anulat de curând aceeași schimbare, deci nu o repet. Aștept decizia omului."
)
CLOSED_WITHOUT_EVIDENCE = "Închei decizia cu acțiunea deja acceptată."


def _walk(value: Any) -> Iterator[Any]:
    yield value
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def _figure(value: Any) -> int | float | None:
    """Numărul unei cifre `{"v": ..., "k": ...}`; `None` pentru una ascunsă sau lipsă."""
    return value.get("v") if isinstance(value, dict) else None


def _row(rows: Any, id: str) -> dict | None:
    return next((row for row in rows or [] if row.get("id") == id), None)


def _quoted(sentence: str) -> str | None:
    start, end = sentence.find("„"), sentence.rfind("”")
    return sentence[start + 1 : end] if 0 <= start < end else None


def _count(number: int, one: str, many: str) -> str:
    return f"1 {one}" if number == 1 else f"{number} {many}"


class _Plan:
    """Ce răspunde modelul la prima rundă: cel mult o acțiune și o încheiere."""

    def __init__(self, document: dict) -> None:
        self.document = document
        self.keys = {
            item["k"] for item in _walk(document) if isinstance(item, dict) and "v" in item and "k" in item
        }
        self.calls: list[tuple[str, dict]] = []

    def cite(self, *keys: str) -> list[str]:
        return [key for key in keys if key in self.keys]

    def act(self, name: str, arguments: dict, summary: str, reasoning: str, evidence: list[str]):
        self.calls.append((name, arguments))
        self.calls.append(
            ("finish_decision", {"summary": summary, "reasoning": reasoning, "evidence": evidence})
        )

    def nothing(self, reasoning: str, evidence: list[str] | None = None) -> None:
        self.calls.append(("no_action", {"reasoning": reasoning, "evidence": evidence or []}))

    def ask(self, question: str, reasoning: str, evidence: list[str]) -> None:
        self.calls.append(
            ("ask_human", {"question": question, "reasoning": reasoning, "evidence": evidence})
        )

    def free(self, role: str) -> int:
        pool = self.document.get("staff", {}).get("pool", {})
        return int(_figure(pool.get(role, {}).get("free")) or 0)

    def limit(self) -> int:
        return int(self.document.get("limits", {}).get("max_staff_per_move", 1))


def _gate(plan: _Plan, gate_id: str) -> None:
    gate = _row(plan.document.get("gates"), gate_id) or {}
    name = gate.get("name") or gate_id
    gap = int(_figure(gate.get("gap")) or 0)
    evidence = plan.cite(
        f"gate.gap@gate:{gate_id}", f"gate.staff_present@gate:{gate_id}", "staff.gate.free"
    )
    if gap < 1:
        plan.nothing(f"La {name} nu mai lipsește niciun angajat de poartă.", evidence)
        return
    free = plan.free("gate")
    missing = _count(gap, "angajat de poartă", "angajați de poartă")
    lacks = "lipsește" if gap == 1 else "lipsesc"
    if free < 1:
        plan.ask(
            f"La {name} {lacks} {missing} și niciunul nu este liber. De unde îi luăm?",
            f"La {name} {lacks} {missing}, iar printre angajații de poartă nu este niciunul liber.",
            evidence,
        )
        return
    count = min(gap, plan.limit(), free)
    sent = _count(count, "angajat de poartă liber", "angajați de poartă liberi")
    plan.act(
        "move_staff",
        {
            "role": "gate", "count": count, "to_kind": "gate", "to_id": gate_id,
            "from_kind": None, "from_id": None,
        },  # fmt: skip
        f"Trimit {sent} la {name}.",
        f"La {name} {lacks} {missing}, iar liberi sunt {free}.",
        evidence,
    )


def _incident(plan: _Plan, incident_id: str) -> None:
    incident = _row(plan.document.get("incidents"), incident_id) or {}
    label = incident.get("label") or incident_id
    role = ROLE_OF_INCIDENT.get(incident.get("kind"))
    if role is None:
        plan.nothing(NOT_HANDLED)
        return
    required = int(_figure(incident.get("required")) or 0)
    responding = int(_figure(incident.get("responding")) or 0)
    evidence = plan.cite(
        f"incident.required@incident:{incident_id}",
        f"incident.responding@incident:{incident_id}",
        f"staff.{role}.free",
    )
    missing = required - responding
    if missing < 1:
        plan.nothing(
            f"Pentru incidentul „{label}” sunt deja trimiși toți angajații ceruți.", evidence
        )
        return
    free = plan.free(role)
    words = ROLE_WORDS[role]
    lacks = "lipsește 1 angajat" if missing == 1 else f"lipsesc {missing} angajați"
    if free < 1:
        plan.ask(
            f"Pentru incidentul „{label}” {lacks} și niciunul nu este liber. De unde îi luăm?"[:300],
            f"Pentru incident {lacks} {words}, iar printre ei nu este niciunul liber.",
            evidence,
        )
        return
    count = min(missing, plan.limit(), free)
    sent = "1 angajat liber" if count == 1 else f"{count} angajați liberi"
    plan.act(
        "move_staff",
        {
            "role": role, "count": count, "to_kind": "incident", "to_id": incident_id,
            "from_kind": None, "from_id": None,
        },  # fmt: skip
        f"Trimit {sent} la incidentul „{label}”."[:200],
        f"Pentru incident {lacks} {words}, iar liberi sunt {free}.",
        evidence,
    )


def _places(number: int) -> str:
    """„1 loc”, „3 locuri”, „20 de locuri”: de la 20 în sus româna cere „de”."""
    if number == 1:
        return "1 loc"
    rest = number % 100
    return f"{number} de locuri" if rest == 0 or rest >= 20 else f"{number} locuri"


def _stand(plan: _Plan, poi_id: str) -> None:
    stand = _row(plan.document.get("stands"), poi_id)
    servers = None if stand is None else _figure(stand.get("servers"))
    if (
        stand is not None
        and stand.get("open") is True
        and isinstance(servers, int)
        and not isinstance(servers, bool)
        and 1 <= servers < MAX_SERVERS
    ):
        name = stand.get("name") or poi_id
        plan.act(
            "set_stand_servers",
            {"poi_id": poi_id, "servers": servers + 1},
            f"Deschid încă un loc de servire la {name}: {_places(servers + 1)}."[:200],
            f"La {name} coada a trecut de pragul de așteptare, iar standul are "
            f"{_places(servers)} de servire {'deschis' if servers == 1 else 'deschise'}; încă "
            "unul scurtează așteptarea.",
            plan.cite(f"stand.wait_seconds@poi:{poi_id}", f"stand.servers@poi:{poi_id}"),
        )
        return
    zone_id = None if stand is None else stand.get("zone")
    if zone_id is None:
        plan.nothing("Standul cu coadă nu este în lista de standuri, deci nu îi știu zona.")
        return
    zone = _row(plan.document.get("zones"), zone_id) or {}
    zone_name = zone.get("name") or zone_id
    stand_name = stand.get("name") or poi_id
    message = (
        f"Este coadă la standurile din {zone_name}. Încercați, vă rugăm, un stand din altă zonă "
        "sau reveniți puțin mai târziu."
    )
    if len(message) > MESSAGE_LENGTH:
        message = f"Este coadă la standurile din {zone_name}. Încercați, vă rugăm, altă zonă."
    plan.act(
        "notify_visitors",
        {
            "target_kind": "zone", "target_id": zone_id, "suggest_kind": None,
            "suggest_id": None, "message": message,
        },  # fmt: skip
        f"Anunț vizitatorii din {zone_name} despre coada de la {stand_name}."[:200],
        f"La {stand_name} coada a trecut de pragul de așteptare, deci cei din {zone_name} "
        "sunt îndrumați spre alte standuri.",
        plan.cite(f"stand.wait_seconds@poi:{poi_id}", f"stand.waiting@poi:{poi_id}"),
    )


def _zone(plan: _Plan, zone_id: str) -> None:
    zone = _row(plan.document.get("zones"), zone_id) or {}
    name = zone.get("name") or zone_id
    plan.nothing(
        f"Zona {name} se apropie de capacitate sau a depășit-o. Modelul cu reguli fixe nu "
        "închide zone: decizia rămâne la om.",
        plan.cite(f"zone.occupancy_ratio@zone:{zone_id}", f"zone.occupancy@zone:{zone_id}"),
    )


def _named(sentence: str, rows: Any, text: str) -> dict | None:
    """Rândul numit de propoziție: după textul dintre ghilimele (`text` este cheia textului
    rândului) sau după id; altfel rândul cu cel mai lung id care apare în propoziție."""
    rows = [row for row in rows or [] if isinstance(row.get("id"), str)]
    quoted = _quoted(sentence)
    for row in rows:
        if quoted is not None and quoted in (row.get(text), row["id"]):
            return row
    inside = [row for row in rows if row["id"] in sentence]
    return max(inside, key=lambda row: len(row["id"]), default=None)


def plan(sentence: str, document: dict) -> list[tuple[str, dict]]:
    """Apelurile de unelte ale primei runde, după regulile de la începutul fișierului."""
    made = _Plan(document)
    problem = None
    if sentence.startswith("problemă"):
        problem = _named(sentence, document.get("problems"), "summary")
    elif sentence.startswith("incident"):
        found = _named(sentence, document.get("incidents"), "label")
        if found is not None:
            problem = {"kind": "incident_understaffed", "place": f"incident:{found['id']}"}
    if problem is None:
        made.nothing(NOTHING_TO_DO)
        return made.calls
    kind = problem.get("kind")
    place_kind, _, place_id = (problem.get("place") or "").partition(":")
    if kind == "gate_understaffed" and place_kind == "gate":
        _gate(made, place_id)
    elif kind in INCIDENT_PROBLEMS and place_kind == "incident":
        _incident(made, place_id)
    elif kind == "stand_queue" and place_kind == "poi":
        _stand(made, place_id)
    elif kind in ZONE_PROBLEMS and place_kind == "zone":
        _zone(made, place_id)
    else:
        made.nothing(NOT_HANDLED)
    return made.calls


def _first(messages: list[dict]) -> tuple[str, dict]:
    """Propoziția declanșatorului și documentul din primul mesaj al trecerii."""
    text = messages[0]["content"]
    head, _, rest = text.partition("\n")
    # Între declanșator și document poate sta rândul ceasului; documentul vine după titlu.
    _, _, document = rest.partition("Starea de acum:\n")
    return head.removeprefix("Declanșator: "), json.loads(document)


def _results(messages: list[dict]) -> Iterator[tuple[dict, dict]]:
    """Fiecare rezultat de unealtă primit, cu apelul lui."""
    calls = {}
    for message in messages:
        content = message["content"]
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                calls[block["id"]] = block
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in calls:
                yield calls[block["tool_use_id"]], block


def follow_up(messages: list[dict]) -> tuple[str, dict]:
    """Încheierea dintr-o rundă de după prima, din rezultatele uneltelor primite până acum."""
    accepted = False
    refused = None
    for call, result in _results(messages):
        if call["name"] in ("finish_decision", "no_action", "ask_human"):
            continue
        if result.get("is_error"):
            refused = str(result.get("content", ""))
        else:
            accepted = True
    if refused is not None:
        reasoning = UNDONE if UNDONE_BY_A_PERSON in refused else REFUSED
        return "no_action", {"reasoning": reasoning, "evidence": []}
    if accepted:
        first = next(call for call, _ in _results(messages) if call["name"] == "finish_decision")
        return "finish_decision", {
            "summary": first["input"]["summary"],
            "reasoning": CLOSED_WITHOUT_EVIDENCE,
            "evidence": [],
        }
    return "no_action", {"reasoning": NOTHING_TO_DO, "evidence": []}


class ScriptedModel:
    """Modelul cu reguli fixe. Nu ține nimic între apeluri: răspunsul depinde doar de mesaje."""

    async def respond(self, system: str, tools: list[dict], messages: list[dict]) -> Reply:
        round_number = sum(1 for message in messages if message["role"] == "assistant") + 1
        if round_number == 1:
            calls = plan(*_first(messages))
        else:
            calls = [follow_up(messages)]
        tool_calls = [
            ToolCall(id=f"scripted_{round_number}_{index}", name=name, input=arguments)
            for index, (name, arguments) in enumerate(calls, start=1)
        ]
        content = [
            {"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}
            for call in tool_calls
        ]
        return Reply(stop_reason="tool_use", content=content, tool_calls=tool_calls, model=MODEL)
