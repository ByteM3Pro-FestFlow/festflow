"""Bucla agentului de operațiuni: o trecere, o decizie, sarcina de fundal și rezultatul deciziilor.

Codul calculează fiecare cifră și decide ce este permis; modelul doar alege dintre unelte și
explică. Modulul acesta nu pune nicio comandă în coadă și nu scrie starea niciunei acțiuni: cheamă
doar `decisions.precheck` (ce ar spune limitele) și `decisions.record` (care verifică din nou
fiecare acțiune, pe tabloul cel mai nou, înainte să plece ceva). Tot ce citește modelul este
`agent_context.render(context)`, propoziția declanșatorului scrisă de cod, rândul ceasului
(`local_time.clock_line`: ora locală de acum, în fusul `Event.timezone`, lângă `context.as_of` în
UTC) și rezultatele uneltelor; dovezile unei decizii vin doar din `context.facts`.

**Declanșatorii** (`agent_triggers.pick`, în ordine, primul câștigă):

1. Incident: unul `medical` sau `security`, încă deschis, pentru care nu există o decizie în
   rularea de acum. Pauza minimă dintre apeluri nu îl oprește.
2. Problemă: una cu gravitatea de cel puțin `AGENT_TRIGGER_SEVERITY`, nouă pentru agent sau
   agravată cu `AGENT_WORSENED_BY` față de când s-a ocupat de ea. Oprită cât de la ultimul apel
   au trecut mai puțin de `AGENT_MIN_GAP_SECONDS` pe ceasul evenimentului.
3. Verificarea periodică: la `AGENT_HEARTBEAT_SECONDS` de la ultimul apel, sau când rularea de
   acum nu a avut încă niciun apel.

După o decizie păstrată, fiecare problemă din context cu gravitatea peste prag este socotită
văzută la gravitatea de atunci (`situation.mark_handled`), orice ar fi declanșat apelul: o
situație dă o singură decizie. „Ultimul apel” este `agent_state.last_heartbeat_at`, pus la fiecare
decizie păstrată și la fiecare apel eșuat. Rularea pentru care a fost pus se ține minte în proces:
într-o rulare nouă, apelul rulării vechi nu mai contează.

**Rundele** (`decide`): cel mult `AGENT_MAX_ROUNDS` răspunsuri ale modelului pentru o decizie.

- Fiecare apel al unei unelte de acțiune: `agent_tools.to_action`, apoi cel mult
  `AGENT_MAX_ACTIONS` pe decizie, apoi `decisions.precheck`, cu acțiunile deja acceptate ale
  aceleiași decizii în `pending`. Acceptată: `{"status": "accepted", "autonomy", "will"}`, unde
  `will` este `execute` sau `wait_for_human`. Refuzată: un rezultat cu `is_error` și
  `{"refused": cod, "message": mesaj}`. O unealtă necunoscută și o intrare greșită sunt tot erori.
- O unealtă de încheiere (`finish_decision`, `no_action`, `ask_human`) închide lanțul doar dacă
  este singura de încheiere din răspuns, textele și cheile ei din `evidence` sunt bune
  (`agent_tools.to_terminal`, cu `context.facts`), `finish_decision` are cel puțin o acțiune
  acceptată și niciun apel de acțiune din același răspuns nu a eșuat; altfel primește o eroare și
  lanțul merge mai departe.
- `no_action` și `ask_human` după acțiuni acceptate renunță la ele: decizia păstrată nu are
  acțiuni, deci nimic nu pleacă fără un `finish_decision`.
- Fiecare bloc `tool_use` primește exact un `tool_result`, toate într-un singur mesaj al
  utilizatorului, în aceeași ordine; conținutul asistentului se pune înapoi neschimbat.
- Un răspuns fără nicio unealtă primește o singură frază de reamintire și se numără ca rundă.
- Un răspuns cu conținutul gol nu se pune niciodată înapoi ca mesaj al asistentului (API-ul
  refuză un mesaj gol al asistentului): rundele se opresc acolo, cu o decizie `no_action` și
  textul fix `EMPTY_REPLY`, fără acțiuni, chiar dacă unele fuseseră acceptate.
- La sfârșitul rundelor: cu acțiuni acceptate, decizia le păstrează, cu rândul scris de cod al
  primei acțiuni ca `summary`; fără, o decizie `no_action`. Textele sunt în `agent_tools`.
- Dovezile deciziei: faptele citate de model, în ordinea lui; dacă nu a citat niciunul și
  declanșatorul este o problemă, dovezile problemei care sunt în `context.facts`.
- Înaintea rezultatelor unei runde se citesc modul și tabloul: cu modul `off`, fără tablou
  (golirea serii) sau cu altă rulare decât a contextului, lanțul se oprește fără decizie și
  modelul nu mai este chemat.

**O trecere** (`step`):

1. Agentul indisponibil sau în modul `off`: nimic.
2. Fără tablou operațional la zi: pauză `no_operations_data`, fără model. Tablou la zi din nou:
   pauza aceasta se ridică.
3. `decisions.tick`, apoi rezultatul deciziilor ajunse la termen (`measure_outcomes`).
4. `situation.evaluate` și `pick`; fără declanșator, gata.
5. Un singur apel deodată pe eveniment: un `asyncio.Lock` al evenimentului în proces și
   `pg_try_advisory_lock` pe o conexiune a lui, ținută cât durează apelul (pentru două procese).
   Cine nu le ia pe amândouă pleacă fără să aștepte.
6. Sub ele: contextul (`agent_context.build`), apoi `pick` încă o dată, pe problemele și
   incidentele contextului și pe ce s-a păstrat între timp. Așa, o trecere care a ales un
   declanșator înainte ca alta să-și păstreze decizia nu mai cheamă modelul a doua oară.
7. După răspunsul modelului se citesc din nou modul, ceasul și tabloul. Modul `off`, altă
   rulare sau niciun tablou (golirea serii): totul se aruncă, fără decizie. Ceasul evenimentului
   mutat cu mai mult de `AGENT_STALE_EVENT_SECONDS` față de context: situația se evaluează din
   nou, modul și tabloul se citesc încă o dată după evaluare (aceleași motive aruncă tot), iar
   dacă problema sau incidentul declanșatorului a dispărut se păstrează o decizie `no_action`
   cu dovezile citate de model. `decisions.record` verifică oricum fiecare acțiune pe tabloul
   cel mai nou.
8. `decisions.record(..., expect_run_id=context.run_id)`: sub blocările lui (`evening_lock`,
   `order_lock`, rândul tabloului) citește încă o dată rularea și modul și nu scrie nimic dacă
   tabloul lipsește, este al altei rulări sau modul este `off`. Așa nici o golire a serii, nici
   un tablou nou, nici modul `off` venite după pasul 7 nu lasă o decizie. Atunci trecerea se
   oprește ca la pasul 7: fără problemele văzute, fără momentul apelului și fără așteptare.
   Altfel urmează problemele văzute și momentul apelului, într-o tranzacție care ia
   `evening_lock.writing` și scrie doar dacă rularea este tot cea a contextului.

Cât se gândește modelul, trecerea nu ține nicio conexiune și niciun blocaj în afară de cele de
la pasul 5. O trecere ține cel mult trei conexiuni deodată: cea de la pasul 5 și cele două ale
unei evaluări a situației.

**Eșecul.** `ModelUnavailable` (o eroare a SDK-ului sau un răspuns nefolosibil) pune momentul
apelului și pauza `model_unavailable`, cu un mesaj fix (în afară de cazul în care rularea s-a
schimbat între timp); nu se păstrează nicio decizie, iar jurnalul primește doar codul. După un
asemenea eșec, pentru acel eveniment nu mai pleacă NICIUN apel la model, orice l-ar declanșa (și
un incident nou, pe care pauza minimă nu îl oprește), până trec `AGENT_RETRY_SECONDS` secunde
reale; momentul se ține în proces, pe un ceas monoton (`monotonic`, pe care testele îl
înlocuiesc). Următorul apel reușit ridică pauza și șterge momentul. Orice altă excepție din
rundele unei decizii pornește aceeași așteptare de secunde reale (o greșeală de program nu
cheamă modelul la fiecare trecere), fără pauză și fără momentul apelului, și iese din `step`;
sarcina de fundal (`run`) o scrie în jurnal și merge mai departe. La fel orice excepție de după
răspunsul modelului: în citirile pasului 7, în `decisions.record`, în problemele văzute și în
momentul apelului (`_note`). Dacă `_note` cade după ce decizia s-a păstrat, se încearcă încă o
dată, imediat; dacă pică și a doua oară, se aplică așteptarea, iar după ea modelul poate fi
chemat din nou pentru aceeași situație: o decizie dublată mai târziu este acceptată.

**Rezultatul unei decizii** (`measure_outcomes`), la 10 minute pe ceasul evenimentului: o decizie
fără nicio acțiune aplicată (`applied`, `undoing` sau `undone`) nu se măsoară
(`decisions.skip_outcome`); altfel fiecare dovadă a ei se pune lângă cifra cu aceeași cheie din
contextul de acum (`agent_context.outcome_figures`, cu cifrele ascunse acum păstrate ascunse).
Fără nicio cifră, tot `skip_outcome`. Rulează o singură dată deodată pe eveniment, în proces.
Un rezultat se păstrează doar dacă rularea contextului pe care s-a măsurat este rularea deciziei;
altfel nu se păstrează nimic pentru ea, nici acum, nici mai târziu (`due_outcomes` dă doar
deciziile rulării de acum). Scrierea (`decisions.set_outcome(..., run_id=...)`) mai verifică o
dată, sub blocările ei, că tabloul păstrat acum este al rulării date (contextul citește tabloul
de mai multe ori, deci o rulare nouă venită în timpul lui nu trece), că decizia nu are încă un
rezultat și că este a aceleiași rulări.

**Sarcina de fundal** (`start`, `run`): `main.py` cheamă `start` doar cu `AGENT_ENABLED`. Întâi
`start` verifică setările buclei (`settings`): `AGENT_POLL_SECONDS` între 0,1 și 60,
`AGENT_RETRY_SECONDS` între 1 și 3600 și `AGENT_STALE_EVENT_SECONDS` cel puțin 1, toate numere
finite. Altceva (zero, negativ, NaN, infinit, text) oprește pornirea aplicației cu un `ValueError`
care numește setarea și intervalul, ca o limită greșită. Apoi, doar dacă agentul este disponibil,
la fiecare `AGENT_POLL_SECONDS` secunde reale, o trecere pentru fiecare eveniment cu modul altul
decât `off`. Modelul este `ScriptedModel` cu `AGENT_SCRIPTED`, altfel `AnthropicModel`, și se
construiește o singură dată, la pornirea aplicației: o setare greșită oprește pornirea, nu pune
agentul în pauză mai târziu. Cheia o citește doar SDK-ul. Sarcina nu se oprește pe tăcute: dacă
`run` se încheie altfel decât prin anularea de la oprirea aplicației (o excepție care nu este
`Exception`, de pildă), jurnalul primește un singur rând ERROR cu felul excepției, fără textul ei.

**Ce nu verifică nimeni.** Textul liber al modelului (`summary`, `reasoning`, o întrebare) se
păstrează așa cum l-a scris, limitat doar ca lungime (`agent_tools`). Promptul de sistem îi
interzice să numească sau să descrie o persoană și să inventeze cifre, dar niciun cod nu citește
textul ca să verifice asta. Textul liber din tabloul simulatorului (`label` și `text` ale unui
incident) ajunge la model așa cum a fost trimis.

Conținutul unui răspuns (`Reply.content`) sunt blocurile SDK-ului: bucla le pune înapoi ca atare
și nu citește din ele (vede doar dacă lista este goală); apelurile de unelte se citesc doar din
`Reply.tool_calls`.
"""

import asyncio
import logging
import math
import time
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime
from typing import Any

from sqlalchemy import Integer, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import config, schemas
from festflow.models import AgentDecision, AgentState, OperationsSnapshot
from festflow.services import (
    agent_context,
    agent_model,
    agent_state,
    agent_tools,
    agent_triggers,
    decisions,
    evening_lock,
    guardrails,
    local_time,
    operations,
    situation,
)
from festflow.services import clock as event_clock
from festflow.services.agent_context import Context
from festflow.services.agent_model import Model, ModelUnavailable, ToolCall
from festflow.services.agent_triggers import Trigger

log = logging.getLogger(__name__)

# Cheia blocajului unui apel la model, cu `hashtext(event_id)` ca a doua cheie.
AGENT_KEY = 2025_07_15

NO_OPERATIONS_DATA = ("no_operations_data", "Tabloul operațional lipsește sau este vechi.")
MODEL_UNAVAILABLE = (
    "model_unavailable",
    "Modelul nu răspunde; agentul reîncearcă la următorul declanșator.",
)
# Textele scrise de cod ale deciziilor fără `summary` de la model.
NO_ACTION_SUMMARY = "Nicio acțiune de făcut acum."
QUESTION_SUMMARY = "Agentul are o întrebare pentru centrul de operațiuni."
CHANGED_SUMMARY = "Nicio acțiune: situația s-a schimbat."
CHANGED = "Situația s-a schimbat cât a durat analiza; nu mai este nevoie de acțiune."
EMPTY_REPLY = "Modelul nu a dat niciun răspuns."
# Erorile de unealtă pe care le scrie bucla (celelalte vin din `agent_tools`).
UNKNOWN_TOOL = "Unealta aceasta nu există. Folosește doar uneltele date."
TOO_MANY_ACTIONS = (
    f"O decizie are cel mult {agent_tools.AGENT_MAX_ACTIONS} acțiuni, iar acestea sunt deja "
    "acceptate. Încheie cu finish_decision."
)
NOTHING_ACCEPTED = (
    "Nicio acțiune nu a fost acceptată, deci finish_decision nu are ce încheia. Alege o acțiune "
    "sau încheie cu no_action."
)
ONE_TERMINAL = "Cheamă o singură unealtă de încheiere într-un răspuns."
# Stările unei acțiuni care a fost aplicată de simulator.
APPLIED = frozenset({"applied", "undoing", "undone"})
# Cea mai scurtă pauză dintre două treceri, oricât de mică ar fi setarea.
SHORTEST_POLL_SECONDS = 0.01
LOGGED_MESSAGE_LENGTH = 300

# Ceasul monoton al pauzei de după un apel eșuat; testele îl înlocuiesc.
monotonic: Callable[[], float] = time.monotonic

# Starea din proces: blocajul fiecărui eveniment, evenimentele al căror rezultat se măsoară acum,
# rularea în care a fost pus ultima oară momentul apelului și momentul ultimului apel eșuat.
_flights: dict[str, asyncio.Lock] = {}
_measuring: set[str] = set()
_runs: dict[str, str] = {}
_failed_at: dict[str, float] = {}


# --- O decizie: rundele ---


def _error(call: ToolCall, message: str) -> dict:
    return agent_tools.tool_result(call.id, message, is_error=True)


def _sentence(trigger: Trigger, context: Context) -> str:
    """Propoziția declanșatorului, cu textul problemei așa cum îl arată documentul.

    Contextul ascunde textul unei probleme cu o cifră de vizitatori care nu se poate arăta;
    propoziția nu are voie să-l aducă înapoi.
    """
    if trigger.problem is None:
        return trigger.sentence()
    shown = next(
        (row["summary"] for row in context.document["problems"] if row["id"] == trigger.problem.id),
        agent_context.HIDDEN_SUMMARY,
    )
    return replace(trigger, problem=trigger.problem.model_copy(update={"summary": shown})).sentence()


def _cited(context: Context, keys: Sequence[str]) -> list[schemas.Evidence]:
    return [context.facts[key].evidence for key in keys]


def _problem_evidence(context: Context, trigger: Trigger) -> list[schemas.Evidence]:
    """Dovezile problemei care a declanșat apelul, doar cele care sunt fapte ale contextului."""
    if trigger.problem is None:
        return []
    keys = [
        agent_context.fact_key(item.metric, item.place)
        for item in agent_context.problem_evidence(trigger.problem)
    ]
    return _cited(context, [key for key in dict.fromkeys(keys) if key in context.facts])


def _names(context: Context) -> dict[tuple[str, str], str]:
    """Numele locurilor, din faptele contextului, pentru rândul scris de cod al unei acțiuni."""
    names = {}
    for fact in context.facts.values():
        place = fact.evidence.place
        if place is not None and place.name:
            names.setdefault((place.kind, place.id), place.name)
    return names


class _Dropped(Exception):
    """Între două runde modul a devenit `off`, seara s-a golit sau a început altă rulare."""


async def _answer(
    engine: AsyncEngine,
    event_id: str,
    context: Context,
    calls: Sequence[ToolCall],
    accepted: list[schemas.Action],
) -> tuple[list[dict], agent_tools.Terminal | None]:
    """Rezultatul fiecărui apel de unealtă dintr-un răspuns, în ordinea lor, și încheierea, dacă
    răspunsul are una bună. Acțiunile acceptate se adaugă în `accepted`.

    Ridică `_Dropped` dacă decizia nu mai are rost: modelul nu mai este chemat încă o dată
    pentru o rulare care nu mai există.
    """
    results: dict[int, dict] = {}
    failed = False
    terminals = [
        (index, call)
        for index, call in enumerate(calls)
        if isinstance(call.name, str) and call.name in agent_tools.TERMINAL_TOOLS
    ]
    closing = {index for index, _ in terminals}
    async with engine.connect() as connection:
        clock = await event_clock.current(connection)
        picture = await operations.latest(connection, event_id, clock)
        mode = await agent_state.mode(connection, event_id)
        if mode == "off" or picture is None or picture.run_id != context.run_id:
            raise _Dropped
        body = picture.body
        for index, call in enumerate(calls):
            if index in closing:
                continue
            if not isinstance(call.name, str) or call.name not in agent_tools.ACTION_TOOLS:
                results[index] = _error(call, UNKNOWN_TOOL)
                failed = True
                continue
            try:
                action = agent_tools.to_action(call.name, call.input)
            except agent_tools.ToolError as error:
                results[index] = _error(call, error.message)
                failed = True
                continue
            if len(accepted) >= agent_tools.AGENT_MAX_ACTIONS:
                results[index] = _error(call, TOO_MANY_ACTIONS)
                failed = True
                continue
            refusal = await decisions.precheck(connection, event_id, action, clock, pending=accepted)
            if refusal is not None:
                results[index] = agent_tools.tool_result(
                    call.id, {"refused": refusal.code, "message": refusal.message}, is_error=True
                )
                failed = True
                continue
            accepted.append(action)
            autonomy = guardrails.autonomy(action, body)
            will = "execute" if guardrails.route(autonomy, mode) == "execute" else "wait_for_human"
            results[index] = agent_tools.tool_result(
                call.id, {"status": "accepted", "autonomy": autonomy, "will": will}
            )
    terminal = None
    for index, call in terminals:
        if len(terminals) > 1:
            results[index] = _error(call, ONE_TERMINAL)
        elif failed:
            results[index] = _error(call, agent_tools.REFUSED_BEFORE_TERMINAL)
        else:
            try:
                found = agent_tools.to_terminal(call.name, call.input, context.facts)
            except agent_tools.ToolError as error:
                results[index] = _error(call, error.message)
                continue
            if found.kind == "finish_decision" and not accepted:
                results[index] = _error(call, NOTHING_ACCEPTED)
                continue
            terminal = found
            results[index] = agent_tools.tool_result(call.id, {"status": "recorded"})
    return [results[index] for index in range(len(calls))], terminal


async def _decide(
    engine: AsyncEngine, event_id: str, model: Model, context: Context, trigger: Trigger
) -> tuple[decisions.Draft, list[schemas.Evidence]]:
    """Decizia de păstrat și dovezile citate de model (goale dacă nu a citat niciuna).

    Ridică `ModelUnavailable` (modelul nu a dat un răspuns folosibil) sau `_Dropped`.
    """
    async with engine.connect() as connection:
        timezone = await local_time.event_timezone(connection, event_id)
    line = local_time.clock_line(context.as_of, timezone) if timezone else None
    first = agent_tools.user_message(
        _sentence(trigger, context), agent_context.render(context), line
    )
    messages: list[dict[str, Any]] = [{"role": "user", "content": first}]
    accepted: list[schemas.Action] = []
    answered_by = None
    cause = trigger.decision_trigger()
    for _ in range(agent_tools.AGENT_MAX_ROUNDS):
        # Fără conexiune și fără tranzacție: doar blocajul apelului, luat de `step`.
        reply = await model.respond(agent_tools.SYSTEM_PROMPT, agent_tools.TOOLS, messages)
        answered_by = reply.model
        # Conținutul se pune înapoi întreg; din el se vede doar dacă este gol.
        content = reply.content
        if not content:
            # Un mesaj gol al asistentului nu se trimite înapoi: rundele se opresc aici.
            draft = decisions.Draft(
                kind="no_action", trigger=cause, summary=NO_ACTION_SUMMARY, reasoning=EMPTY_REPLY,
                evidence=_problem_evidence(context, trigger), actions=[], model=answered_by,
            )  # fmt: skip
            return draft, []
        messages.append({"role": "assistant", "content": content})
        if not reply.tool_calls:
            messages.append({"role": "user", "content": agent_tools.REMINDER})
            continue
        results, terminal = await _answer(engine, event_id, context, reply.tool_calls, accepted)
        if terminal is None:
            messages.append({"role": "user", "content": results})
            continue
        cited = _cited(context, terminal.evidence)
        evidence = cited or _problem_evidence(context, trigger)
        if terminal.kind == "finish_decision":
            draft = decisions.Draft(
                kind="action", trigger=cause, summary=terminal.summary,
                reasoning=terminal.reasoning, evidence=evidence, actions=list(accepted),
                model=answered_by,
            )  # fmt: skip
        elif terminal.kind == "ask_human":
            draft = decisions.Draft(
                kind="question", trigger=cause, summary=QUESTION_SUMMARY,
                reasoning=terminal.reasoning, evidence=evidence, actions=[],
                question=terminal.question, model=answered_by,
            )  # fmt: skip
        else:
            draft = decisions.Draft(
                kind="no_action", trigger=cause, summary=NO_ACTION_SUMMARY,
                reasoning=terminal.reasoning, evidence=evidence, actions=[], model=answered_by,
            )  # fmt: skip
        return draft, cited
    evidence = _problem_evidence(context, trigger)
    if accepted:
        draft = decisions.Draft(
            kind="action", trigger=cause,
            summary=guardrails.summary(accepted[0], _names(context)),
            reasoning=agent_tools.NO_EXPLANATION, evidence=evidence, actions=list(accepted),
            model=answered_by,
        )  # fmt: skip
    else:
        draft = decisions.Draft(
            kind="no_action", trigger=cause, summary=NO_ACTION_SUMMARY,
            reasoning=agent_tools.NO_DECISION, evidence=evidence, actions=[], model=answered_by,
        )  # fmt: skip
    return draft, []


async def decide(
    engine: AsyncEngine, event_id: str, model: Model, context: Context, trigger: Trigger
) -> decisions.Draft | None:
    """O decizie: rundele cu modelul, după regulile de la începutul fișierului.

    Nu păstrează nimic și nu trimite nimic. Întoarce `None` dacă între runde modul a devenit
    `off`, seara s-a golit sau a început altă rulare. Ridică `ModelUnavailable` dacă modelul nu
    dă un răspuns folosibil.
    """
    try:
        draft, _ = await _decide(engine, event_id, model, context, trigger)
    except _Dropped:
        return None
    return draft


# --- O trecere ---


async def _known_incidents(connection: AsyncConnection, event_id: str, run_id: str) -> set[str]:
    """Incidentele pentru care există deja o decizie în rularea de acum."""
    incident_id = AgentDecision.trigger["incident_id"].astext
    rows = await connection.scalars(
        select(incident_id).where(
            AgentDecision.event_id == event_id,
            AgentDecision.run_id == run_id,
            AgentDecision.trigger["kind"].astext == "incident",
            incident_id.is_not(None),
        )
    )
    return set(rows)


async def _pick(
    engine: AsyncEngine,
    event_id: str,
    problems: Sequence[schemas.Problem],
    incidents: Sequence[schemas.Incident],
    now: datetime,
    run_id: str,
) -> Trigger | None:
    async with engine.connect() as connection:
        handled = await situation.handled(connection, event_id)
        known = await _known_incidents(connection, event_id, run_id)
        last_call_at = await connection.scalar(
            select(AgentState.last_heartbeat_at).where(AgentState.event_id == event_id)
        )
    if _runs.get(event_id) not in (None, run_id):
        # Ultimul apel a fost într-o altă rulare: aceasta nu a avut încă niciunul.
        last_call_at = None
    return agent_triggers.pick(
        problems, handled, incidents, known, last_call_at, now, agent_triggers.settings()
    )


def _lock_keys(event_id: str) -> tuple:
    return cast(AGENT_KEY, Integer), func.hashtext(event_id)


@asynccontextmanager
async def _flight(engine: AsyncEngine, event_id: str) -> AsyncIterator[bool]:
    """Un singur apel deodată pe eveniment; dă `False`, fără să aștepte, dacă altul este în curs.

    Blocajul din bază este al sesiunii, pe o conexiune ținută cât durează apelul și pusă pe
    `AUTOCOMMIT`, ca să nu țină o tranzacție deschisă. Dacă eliberarea lui nu reușește,
    conexiunea se aruncă: întoarsă în rezervă cu blocajul luat, ar opri agentul de tot.
    """
    lock = _flights.setdefault(event_id, asyncio.Lock())
    if lock.locked():
        yield False
        return
    # Liber: `acquire` nu așteaptă, deci între verificare și luare nu intră nimeni.
    await lock.acquire()
    try:
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            taken = await connection.scalar(select(func.pg_try_advisory_lock(*_lock_keys(event_id))))
            if not taken:
                yield False
                return
            try:
                yield True
            finally:
                try:
                    await connection.scalar(select(func.pg_advisory_unlock(*_lock_keys(event_id))))
                except BaseException:
                    await connection.invalidate()
                    raise
    finally:
        lock.release()


async def _note(
    engine: AsyncEngine,
    event_id: str,
    run_id: str,
    handled: dict[str, float] | None = None,
    decision_id: Any = None,
) -> bool:
    """Momentul apelului și, după o decizie, problemele văzute; doar în rularea contextului.

    După o golire a serii sau într-o rulare nouă nu scrie nimic și întoarce `False`: momentul
    și problemele erau ale rulării vechi.
    """
    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        stored = await connection.scalar(
            select(OperationsSnapshot.run_id).where(OperationsSnapshot.event_id == event_id)
        )
        if stored != run_id:
            return False
        if handled:
            await situation.mark_handled(connection, event_id, handled, decision_id)
        clock = await event_clock.current(connection)
        await connection.execute(
            update(AgentState)
            .where(AgentState.event_id == event_id)
            .values(last_heartbeat_at=clock.now)
        )
    _runs[event_id] = run_id
    return True


async def _paused_code(engine: AsyncEngine, event_id: str) -> str | None:
    async with engine.connect() as connection:
        reason = (await agent_state.get(connection, event_id)).paused_reason
    return None if reason is None else reason.code


def _gone(
    trigger: Trigger, problems: Sequence[schemas.Problem], picture: operations.Picture
) -> bool:
    """Problema sau incidentul care a declanșat apelul nu mai există."""
    if trigger.problem is not None:
        return all(problem.id != trigger.problem.id for problem in problems)
    if trigger.incident is not None:
        active = agent_context.active_incidents(picture)
        return all(incident.id != trigger.incident.id for incident in active)
    return False


async def _current(
    engine: AsyncEngine, event_id: str, run_id: str
) -> tuple[event_clock.Clock, operations.Picture] | None:
    """Ceasul și tabloul de acum, sau `None` dacă decizia nu mai are rost: agentul indisponibil,
    modul `off`, niciun tablou (golirea serii) sau tabloul altei rulări."""
    async with engine.connect() as connection:
        mode = await agent_state.mode(connection, event_id)
        clock = await event_clock.current(connection)
        picture = await operations.latest(connection, event_id, clock)
    if not agent_state.available() or mode == "off":
        return None
    if picture is None or picture.run_id != run_id:
        return None
    return clock, picture


async def _still_wanted(
    engine: AsyncEngine,
    event_id: str,
    context: Context,
    trigger: Trigger,
    draft: decisions.Draft,
    cited: list[schemas.Evidence],
) -> tuple[decisions.Draft | None, bool]:
    """Pasul 7: decizia de păstrat după ce s-au citit din nou modul, ceasul și tabloul, sau
    `None` dacă totul se aruncă; și dacă problemele contextului se socotesc văzute."""
    now = await _current(engine, event_id, context.run_id)
    if now is None:
        return None, False
    clock, picture = now
    moved = abs((clock.now - context.as_of).total_seconds())
    if moved <= config.AGENT_STALE_EVENT_SECONDS:
        return draft, True
    found = await situation.evaluate(engine, event_id)
    # Evaluarea poate dura: o golire a serii, o rulare nouă sau modul `off` venite între timp
    # aruncă tot înainte de `decisions.record` (care le verifică oricum sub blocările lui).
    now = await _current(engine, event_id, context.run_id)
    if now is None:
        return None, False
    _, picture = now
    if not _gone(trigger, found.problems, picture):
        return draft, True
    changed = decisions.Draft(
        kind="no_action", trigger=draft.trigger, summary=CHANGED_SUMMARY, reasoning=CHANGED,
        evidence=cited, actions=[], model=draft.model,
    )  # fmt: skip
    # Concluzia modelului s-a aruncat: problemele rămase nu sunt socotite văzute.
    return changed, False


def _backing_off(event_id: str) -> bool:
    """După un apel eșuat, niciun alt apel până trec `AGENT_RETRY_SECONDS` secunde reale."""
    failed_at = _failed_at.get(event_id)
    return failed_at is not None and monotonic() - failed_at < config.AGENT_RETRY_SECONDS


def _code(error: ModelUnavailable) -> str:
    """Codul unui eșec al modelului, doar dintre cele cunoscute: altceva nu ajunge în jurnal."""
    return error.code if error.code in agent_model.CODES else "model_error"


async def _call(engine: AsyncEngine, event_id: str, model: Model) -> schemas.Decision | None:
    """Pașii 6–8, sub blocajul apelului."""
    context = await agent_context.build(engine, event_id)
    if context.run_id is None or not context.document["data"]["operations_fresh"]:
        return None
    trigger = await _pick(
        engine, event_id, context.problems, context.incidents, context.as_of, context.run_id
    )
    if trigger is None or _backing_off(event_id):
        return None
    try:
        draft, cited = await _decide(engine, event_id, model, context, trigger)
    except _Dropped:
        return None
    except ModelUnavailable as error:
        _failed_at[event_id] = monotonic()
        # Doar codul: nici textul, nici excepția de la care a pornit.
        log.warning("Modelul nu a dat un răspuns folosibil pentru %s: %s", event_id, _code(error))
        if await _note(engine, event_id, context.run_id):
            await agent_state.pause(engine, event_id, *MODEL_UNAVAILABLE)
        return None
    except Exception:
        _failed_at[event_id] = monotonic()
        raise
    _failed_at.pop(event_id, None)
    try:
        return await _keep(engine, event_id, context, trigger, draft, cited)
    except Exception:
        # După răspunsul modelului, orice eroare oprește apelurile ca un eșec al modelului.
        _failed_at[event_id] = monotonic()
        raise


async def _keep(
    engine: AsyncEngine,
    event_id: str,
    context: Context,
    trigger: Trigger,
    draft: decisions.Draft,
    cited: list[schemas.Evidence],
) -> schemas.Decision | None:
    """Pașii 7 și 8, după răspunsul modelului; `None` dacă decizia s-a aruncat."""
    if await _paused_code(engine, event_id) == MODEL_UNAVAILABLE[0]:
        await agent_state.resume(engine, event_id)
    draft, seen = await _still_wanted(engine, event_id, context, trigger, draft, cited)
    if draft is None:
        return None
    decision = await decisions.record(engine, event_id, draft, expect_run_id=context.run_id)
    if decision is None:
        # Aruncată sub blocările lui `record`: nimic de notat, fără așteptare.
        return None
    threshold = agent_triggers.settings().severity - agent_triggers.EPSILON
    handled = {
        problem.id: problem.severity for problem in context.problems if problem.severity >= threshold
    }
    seen_now = handled if seen else None
    try:
        await _note(engine, event_id, context.run_id, seen_now, decision.id)
    except Exception as error:
        # Decizia s-a păstrat deja: încă o încercare, imediat; a doua eroare iese din `step`.
        log.warning("Momentul apelului nu s-a putut scrie pentru %s: %s", event_id, _brief(error))
        await _note(engine, event_id, context.run_id, seen_now, decision.id)
    return decision


async def step(engine: AsyncEngine, event_id: str, model: Model) -> schemas.Decision | None:
    """O trecere a buclei pentru un eveniment; întoarce decizia păstrată, dacă a fost una."""
    if not agent_state.available():
        return None
    async with engine.connect() as connection:
        state = await agent_state.get(connection, event_id)
        clock = await event_clock.current(connection)
        picture = await operations.latest(connection, event_id, clock)
    if state.mode == "off":
        return None
    if picture is None or not picture.fresh:
        await agent_state.pause(engine, event_id, *NO_OPERATIONS_DATA)
        return None
    if state.paused_reason is not None and state.paused_reason.code == NO_OPERATIONS_DATA[0]:
        await agent_state.resume(engine, event_id)
    await decisions.tick(engine, event_id)
    try:
        await measure_outcomes(engine, event_id)
    except Exception as error:
        # Rezultatul unei decizii vechi nu oprește decizia de acum.
        log.error("Rezultatul deciziilor nu s-a putut măsura pentru %s: %s", event_id, _brief(error))
    found = await situation.evaluate(engine, event_id)
    incidents = agent_context.active_incidents(picture)
    trigger = await _pick(engine, event_id, found.problems, incidents, found.as_of, picture.run_id)
    if trigger is None or _backing_off(event_id):
        return None
    async with _flight(engine, event_id) as alone:
        if not alone:
            return None
        return await _call(engine, event_id, model)


# --- Rezultatul unei decizii ---


async def measure_outcomes(engine: AsyncEngine, event_id: str) -> None:
    """Măsoară rezultatul deciziilor ajunse la termen, după regulile de la începutul fișierului."""
    if event_id in _measuring:
        return
    _measuring.add(event_id)
    try:
        async with engine.connect() as connection:
            clock = await event_clock.current(connection)
            due = await decisions.due_outcomes(connection, event_id, clock.now)
        context = None
        for decision in due:
            if not any(action.status in APPLIED for action in decision.actions):
                await decisions.skip_outcome(engine, event_id, decision.id)
                continue
            if context is None:
                context = await agent_context.build(engine, event_id)
            if context.run_id is None or context.run_id != decision.run_id:
                # Cifrele altei rulări (sau ale niciuneia) nu sunt rezultatul acestei decizii.
                continue
            figures = agent_context.outcome_figures(
                decision.evidence, context.facts, hidden_now=context.hidden
            )
            if not figures:
                await decisions.skip_outcome(engine, event_id, decision.id)
                continue
            outcome = schemas.DecisionOutcome(measured_at=context.as_of, figures=figures)
            await decisions.set_outcome(
                engine, event_id, decision.id, outcome, run_id=context.run_id
            )
    finally:
        _measuring.discard(event_id)


# --- Sarcina de fundal ---


def build_model() -> Model:
    """Modelul buclei: cel cu reguli fixe cu `AGENT_SCRIPTED`, altfel cel din API."""
    if config.AGENT_SCRIPTED:
        from festflow.services.agent_scripted import ScriptedModel

        return ScriptedModel()
    return agent_model.AnthropicModel()


def _brief(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"[:LOGGED_MESSAGE_LENGTH]


async def _active_events(engine: AsyncEngine) -> list[str]:
    async with engine.connect() as connection:
        rows = await connection.scalars(
            select(AgentState.event_id).where(AgentState.mode != "off").order_by(AgentState.event_id)
        )
        return list(rows)


async def run(app: Any, model: Model) -> None:
    """Sarcina de fundal: o trecere pentru fiecare eveniment pornit, apoi o pauză, la nesfârșit.

    O eroare a unei treceri se scrie în jurnal și nu oprește nimic. Sarcina nu atinge cererile
    API-ului: un model lent sau care cade nu le blochează și nu le strică.
    """
    engine = app.state.engine
    while True:
        try:
            if agent_state.available():
                for event_id in await _active_events(engine):
                    try:
                        await step(engine, event_id, model)
                    except Exception as error:
                        log.error("Trecerea agentului a eșuat pentru %s: %s", event_id, _brief(error))
        except Exception as error:
            log.error("Bucla agentului a eșuat: %s", _brief(error))
        await asyncio.sleep(max(SHORTEST_POLL_SECONDS, config.AGENT_POLL_SECONDS))


# Intervalele setărilor buclei: (minim, maxim), cu `None` pentru „fără maxim”.
LOOP_SETTINGS = {
    "AGENT_POLL_SECONDS": (0.1, 60),
    "AGENT_RETRY_SECONDS": (1, 3600),
    "AGENT_STALE_EVENT_SECONDS": (1, None),
}


def settings() -> None:
    """Verifică setările buclei; o valoare greșită ridică `ValueError` cu numele și intervalul.

    Fiecare trebuie să fie un număr finit (nu text, nu `bool`, nu NaN, nu infinit) în interval.
    """
    for name, (low, high) in LOOP_SETTINGS.items():
        value = getattr(config, name)
        allowed = f"între {low} și {high}" if high is not None else f"cel puțin {low}"
        number = isinstance(value, int | float) and not isinstance(value, bool)
        if (
            not number
            or not math.isfinite(value)
            or value < low
            or (high is not None and value > high)
        ):
            raise ValueError(f"{name} trebuie să fie un număr finit {allowed}, nu {value!r}")


def start(app: Any) -> asyncio.Task | None:
    """Pornește sarcina de fundal, dacă agentul este disponibil; o cheamă `main.py` la pornire.

    Întâi verifică setările buclei (`settings`), apoi construiește modelul, o singură dată: o
    setare greșită sau un model care nu se poate construi opresc pornirea aplicației.
    """
    settings()
    if not agent_state.available():
        return None
    task = asyncio.create_task(run(app, build_model()))
    task.add_done_callback(_ended)
    return task


def _ended(task: asyncio.Task) -> None:
    """Sarcina de fundal nu se oprește pe tăcute: în afară de anularea de la oprirea aplicației,
    orice sfârșit lasă un singur rând ERROR, cu felul excepției și fără textul ei."""
    if task.cancelled():
        return
    error = task.exception()
    ending = "fără excepție" if error is None else type(error).__name__
    log.error("Sarcina de fundal a agentului s-a oprit: %s", ending)
