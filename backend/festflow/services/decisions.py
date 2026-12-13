"""Deciziile agentului: păstrarea, citirea, acceptul, respingerea, anularea și trecerea periodică.

Singurul loc din backend care face dintr-o acțiune a agentului o comandă pentru simulator este
`_send`, care cheamă `guardrails.check` chiar înainte de `commands.enqueue`, în aceeași tranzacție
și cu tabloul cel mai nou. Comenzile inverse (`purpose="undo"`) le pun în coadă doar `undo` (le-a
cerut un om) și eliberarea automată de la `undo_until` (`_release`); ele nu trec prin `check`.
Regulile limitelor stau toate în `guardrails`: aici doar se cheamă.

Regulile (numerotate ca în testele din `tests/test_decisions.py`):

- D1 `record`: o singură tranzacție. `decided_at` este „acum” pe ceasul evenimentului, `run_id`
  al tabloului de acum (lipsește fără tablou), `mode` al agentului acum, `simulated` dacă ceasul
  este simulat sau există un tablou. Fiecare acțiune, în ordine: rândul de afișat
  (`guardrails.summary`), autonomia, apoi `guardrails.check`. Un refuz o păstrează `refused`, cu
  `by: guardrail`; altfel `guardrails.route` hotărăște: `propose` o lasă `proposed` cu
  `expires_at`, `execute` o trimite prin `_send`. Acțiunile de dinainte ale aceleiași decizii care
  nu au fost refuzate intră în `past` ca `executing`, trimise sau doar propuse, ca două acțiuni
  ale unei decizii să nu treacă împreună de o limită. `outcome_due_at` este la 10 minute după
  decizie, doar pentru `action`. O decizie `action` fără acțiuni, una `no_action` sau `question`
  cu acțiuni, o `question` fără întrebare ori o acțiune `release_staff` (agentul nu o propune
  niciodată: există doar ca inversă a unei mutări) sunt greșeli de program (`ValueError`).
  Cu `expect_run_id` (bucla agentului), după blocări se citesc rularea tabloului și modul: fără
  tablou, cu altă rulare sau cu modul `off`, `record` nu scrie nimic (nicio decizie, nicio
  acțiune, nicio comandă, niciun `revision`, niciun mesaj live) și întoarce `None`. Fără el,
  `record` păstrează decizia ca mai sus.
- D2 `_send`: citește tabloul (`operations.latest`) și `past`, cheamă `check`; un refuz trece
  acțiunea în `refused` (`guardrail_refused`) fără nicio comandă; altfel o pune în coadă
  (`purpose="apply"`), păstrează `command_id` și o trece în `executing` (`sent`). `issuer` este
  `agent` când acțiunea pleacă singură și `human` când a acceptat-o un om.
- D3 `past`: toate acțiunile deciziilor evenimentului din rularea tabloului de acum, de la
  începutul ei, cu toate stările și cu `effect` pentru cele aplicate, fără acțiunea verificată;
  plus comenzile inverse ale rulării, ca `Past(undo=True)`. `at` este `applied_at`, altfel
  `accepted_at`, altfel `decided_at` (toate pe ceasul evenimentului). `shown` este adevărat doar
  când tabloul a fost primit după rezultatul comenzii (`received_at > resolved_at`) și `as_of`
  este strict după `applied_at`: un tablou cu `as_of == applied_at` poate fi de dinaintea
  comenzii. Pentru o acțiune `undone`, `shown` înseamnă că eliberarea se vede: tabloul a fost
  primit după ce s-a păstrat rezultatul aplicat al inversei (cel mai târziu, dacă sunt mai
  multe) și `as_of` este strict după `undone_at`. `undone_at` este `issued_at` al ultimei
  comenzi inverse.
  `released` (Z10) este adevărat doar pentru un `move_staff` care are o eliberare (rând din
  `simulation_commands` cu `action_id` al lui, `purpose="undo"` și acțiunea `release_staff`) cu
  rezultatul `applied` (a unui om sau automată) sau, doar pentru cea automată (`issuer` `agent`),
  refuzată cu `nothing_to_release`, păstrată pentru rularea tabloului, iar tabloul a fost primit
  după ce s-a păstrat acel rezultat (`received_at > resolved_at`) și are `as_of` strict după
  `applied_at` al rezultatului. La egalitate, fără rezultat (expirată), cu alt refuz, refuzul
  `nothing_to_release` al unui om sau altă rulare: `False`. Un rezultat sosit târziu își mută
  `resolved_at`, deci contează de la următorul tablou primit după el. Se hotărăște în aceeași
  interogare și cu același tablou ca `shown`, cel dat lui `check`.
  Fără tablou, `past` este gol: `check` refuză oricum cu `stale_picture`.
- D4 `accept`: blochează decizia; expiră întâi propunerile trecute de `expires_at` sau ale altei
  rulări; fiecare acțiune `proposed` primește `accepted_at` și pleacă prin `_send` cu `issuer`
  `human`. Fără nicio acțiune `proposed`, dar cu una acceptată vreodată: decizia neschimbată.
  Altfel 409. Merge în orice mod al agentului, și în `off`.
- D5 `reject`: fiecare acțiune `proposed` devine `rejected`. Idempotent; 409 fără nicio acțiune
  propusă sau respinsă.
- D6 `undo`: pentru fiecare acțiune `applied` pe care `guardrails.undoable` o permite, în
  `guardrails.undo_order`, comanda inversă (`guardrails.inverse`) pleacă cu `issuer` `human`, fără
  `check`; acțiunea devine `undoing`, cu `undo_command_id` nou și fără `undo_refusal`. Idempotent
  cât o acțiune este `undoing` sau `undone`. Altfel 409; dacă singurul motiv este o schimbare mai
  nouă a aceluiași lucru, acțiunile acelea primesc întâi `undo_refusal` `superseded`, păstrat.
- D7 `undoable` se calculează la fiecare citire; `undo_until` se păstrează la aplicare.
- D8 `tick`: expiră comenzile vechi (`commands.expire_stale`), apoi trece acțiunile după
  rezultatele comenzilor lor, expiră propunerile, apoi eliberează singur angajații mutați
  (`_release`, mai jos). Fiecare decizie schimbată primește un `revision` nou și un singur
  mesaj live `decision`, după commit.
- D8.4 eliberarea automată: nicio fixare nu rămâne fără capăt (contractul). Pentru fiecare
  `move_staff` `applied` din rularea de acum, trimis la altceva decât un incident, cu
  `undo_until <= now`, în orice mod al agentului: dacă are o comandă inversă `pending` sau una
  cu rezultatul `applied`, nimic; dacă nu are niciuna, agentul trimite `release_staff`; dacă
  ULTIMA lui inversă (a unui om sau o eliberare de dinainte) a expirat fără rezultat sau a fost
  refuzată cu alt cod decât `nothing_to_release`, agentul trimite una nouă după ce acea inversă
  are cel puțin `AGENT_RELEASE_RETRY_SECONDS` (implicit 60) secunde reale de la `created_at`.
  `nothing_to_release` încheie eliberarea. Cel mult o inversă `pending` pe acțiune. Acțiunea
  rămâne `applied`; prima eliberare automată îi dă deciziei un `revision` nou și un mesaj
  `decision` (`undoable` devine fals), reîncercările nu. Panoul trebuie să recitească și o
  decizie al cărei `undo_until` a trecut: `undoable` se schimbă atunci fără niciun mesaj.
- D9 `tick` rulează la sfârșitul `reportCommandResult` și `setSimulationOperations` și la începutul
  celor cinci rute ale deciziilor; o eroare a lui se scrie în jurnal și nu schimbă răspunsul.
- D10 `list_`: fără `after_revision`, cele mai noi după `decided_at`; cu el, cele cu `revision` mai
  mare, crescător. `revision` din răspuns este ca în contract (`DecisionList`).
- D11 golirea serii o anunță o singură dată `live.announce_reset` (din `simulation.reset`), cu
  subiectele din `operations.RESET_TOPICS`, printre care `decisions`; de aici nu se anunță nimic.
- D12 `set_outcome` păstrează rezultatul și anunță decizia, doar dacă tabloul păstrat acum (citit
  sub blocări) este al rulării pe care s-a măsurat (`run_id`, dat de apelant), iar decizia nu are
  încă un rezultat și este a aceleiași rulări; altfel întoarce `None` fără nicio schimbare. O
  rulare schimbată oricând înainte de scriere refuză rezultatul, iar o rulare nu revine. `due_outcomes` dă doar deciziile rulării de acum.
- D13 textele de aici sunt în română și spun „decizie”.

Rezultatele comenzilor (`_result_step`, funcție pură): `result_*` și `no_result` doar pentru
comanda acțiunii (`command_id`); `undo_*` doar pentru comenzile ei inverse emise de om. Cât
acțiunea este `undoing` sau înapoi în `applied`, `undo_applied` vine de la oricare inversă a
unui om (și una mai veche, aplicată târziu după ce una mai nouă a fost refuzată sau a expirat),
cu `undone_at` din rezultatul ei. `undo_refused` și `undo_no_result` vin doar de la ultima
(`undo_command_id`); refuzată târziu după `no_result`, motivul ia locul lui `no_result`.
Rezultatul unei eliberări automate nu schimbă acțiunea. Un rezultat deja folosit nu ajunge a
doua oară la `guardrails.next_status`, fiindcă starea acțiunii s-a schimbat; o trecere pe care
`next_status` nu o cunoaște lasă starea neschimbată și se scrie în jurnal.

Blocările: orice tranzacție de aici care scrie o decizie sau o acțiune ia întâi
`evening_lock.writing`, apoi `commands.order_lock`, apoi rândul tabloului evenimentului cu
`FOR SHARE` (fără tablou, nimic de blocat), și abia apoi citește și scrie alte rânduri (în
`tick`, înainte de `commands.expire_stale`). Așa un tablou nou nu se poate păstra între
`guardrails.check` și `commands.enqueue`, iar `run_id` al comenzii este rularea pe care a
văzut-o `check`; `operations.store` așteaptă sfârșitul tranzacției.
`order_lock` este unul singur pentru toate comenzile și deciziile, deci aceste tranzacții trec pe
rând: două acceptări, două anulări sau două treceri deodată nu trimit nimic de două ori, iar
`revision` devine vizibil în ordinea în care a fost tras. Cititorii nu iau nicio blocare.
Tranzacțiile sunt scurte: fără model și fără rețea în ele. Mesajele live pleacă după commit.

Momentele: `decided_at`, `expires_at`, `accepted_at`, `applied_at`, `undo_until`, `undone_at`,
`outcome_due_at` sunt pe ceasul evenimentului (`clock.py`); `created_at`, `updated_at` și
termenul comenzilor sunt pe ceasul real. Nimic de aici nu compară un moment al unei rulări vechi
cu ceasul celei noi: propunerile ei expiră, iar fereastra de anulare se închide.
"""

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import DateTime, Row, and_, false, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine
from sqlalchemy.orm import aliased

from festflow import config, schemas
from festflow.errors import ApiError
from festflow.models import (
    DECISION_REVISION,
    AgentDecision,
    AgentDecisionAction,
    OperationsSnapshot,
    SimulationCommand,
    Zone,
)
from festflow.services import agent_state, commands, evening_lock, guardrails, live, operations
from festflow.services import clock as event_clock
from festflow.services.clock import Clock
from festflow.services.figures import require_event

log = logging.getLogger(__name__)

ACTION = TypeAdapter(schemas.Action)
RESULT = TypeAdapter(schemas.CommandResult)
# Rezultatul unei decizii cu acțiuni se măsoară la atâta timp pe ceasul evenimentului.
OUTCOME_AFTER = timedelta(minutes=10)
DEFAULT_LIMIT = 50
# Starea unei comenzi inverse, scrisă ca starea unei acțiuni din `past` (`Past(undo=True)`).
COMMAND_STATUS_OF_PAST = {
    "pending": "executing", "applied": "applied", "refused": "refused", "expired": "failed",
}  # fmt: skip


class NotFound(ApiError):
    """Decizia nu există pentru acest eveniment: 404."""

    def __init__(self) -> None:
        super().__init__(404, "not_found", "Decizia nu există.")


class Conflict(ApiError):
    """Decizia nu permite cererea în starea ei de acum: 409, cu un mesaj în română."""

    def __init__(self, message: str) -> None:
        super().__init__(409, "conflict", message)


NOT_ACCEPTABLE = (
    "Decizia nu mai are nicio acțiune propusă și nu a fost acceptată: a fost respinsă, "
    "a expirat sau nu are acțiuni."
)
NOT_REJECTABLE = (
    "Decizia nu mai are nicio acțiune propusă și nu a fost respinsă: a fost acceptată, "
    "s-a executat singură, a expirat sau nu are acțiuni."
)
NOT_UNDOABLE = "Decizia nu are nicio acțiune care se mai poate anula."


def no_result_refusal() -> schemas.Refusal:
    """Motivul păstrat când comanda inversă a unei decizii nu primește rezultat la timp."""
    return schemas.Refusal(
        code="no_result",
        message="Simulatorul nu a răspuns la timp la anularea acestei decizii.",
    )


@dataclass(frozen=True)
class Draft:
    kind: str  # DecisionKind
    trigger: schemas.DecisionTrigger
    summary: str
    reasoning: str
    evidence: list[schemas.Evidence]
    actions: list[schemas.Action]  # goală pentru no_action și question
    question: str | None = None
    model: str | None = None


# --- Funcții pure ---


def _dump(model: Any) -> Any:
    """Corpul păstrat în JSONB: modelul validat, ca pe rețea, fără câmpurile lipsă."""
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def validate_draft(draft: Draft) -> None:
    """O decizie care nu are forma cerută de felul ei este o greșeală de program."""
    if draft.kind not in ("action", "no_action", "question"):
        raise ValueError(f"fel de decizie necunoscut: {draft.kind!r}")
    if draft.kind == "action" and not draft.actions:
        raise ValueError("o decizie `action` are cel puțin o acțiune")
    if draft.kind != "action" and draft.actions:
        raise ValueError(f"o decizie `{draft.kind}` nu are acțiuni")
    if draft.kind == "question" and not draft.question:
        raise ValueError("o decizie `question` are nevoie de întrebare")
    if any(getattr(action, "kind", None) == "release_staff" for action in draft.actions):
        raise ValueError("`release_staff` nu este o acțiune a agentului, doar inversa unei mutări")


def pace(clock: Clock) -> tuple[float, bool]:
    """Viteza și mersul ceasului de acum; pe ceasul real, 1 și pornit."""
    if not clock.anchors:
        return 1.0, True
    anchor = clock.anchors[-1]
    return anchor.speed, anchor.running


def by_guardrail(refusal: schemas.Refusal) -> dict[str, Any]:
    return _dump(schemas.RefusalBy(by="guardrail", code=refusal.code, message=refusal.message))


def by_simulator(refusal: schemas.Refusal) -> dict[str, Any]:
    return _dump(schemas.RefusalBy(by="simulator", code=refusal.code, message=refusal.message))


@dataclass(frozen=True)
class Sent:
    """O comandă așa cum o vede trecerea: starea ei și rezultatul, dacă are unul."""

    id: UUID
    status: str
    result: schemas.AppliedResult | schemas.RefusedResult | None


def _result_step(
    status: str,
    undo_refusal: Mapping[str, Any] | None,
    own: Sent | None,
    last_inverse: Sent | None,
    inverses: Sequence[Sent],
) -> tuple[str, dict[str, Any]] | None:
    """Evenimentul de dat lui `next_status` și ce se păstrează odată cu el, sau `None`.

    `own` este comanda acțiunii (`command_id`), `last_inverse` ultima ei comandă inversă
    (`undo_command_id`), `inverses` toate comenzile ei inverse emise de om.
    """
    if status in ("executing", "failed"):
        if own is None:
            return None
        if own.result is not None and own.result.status == "applied":
            return "result_applied", {"result": own.result}
        if own.result is not None and own.result.status == "refused":
            return "result_refused", {"refusal": by_simulator(own.result.reason)}
        if status == "executing" and own.status == "expired":
            return "no_result", {}
        return None
    if status not in ("undoing", "applied"):
        return None
    applied = [
        inverse
        for inverse in [*inverses, *([last_inverse] if last_inverse else [])]
        if inverse.result is not None and inverse.result.status == "applied"
    ]
    if applied:
        # Oricare inversă aplicată anulează acțiunea; ultima are întâietate dacă a reușit și ea.
        last = [one for one in applied if last_inverse and one.id == last_inverse.id]
        chosen = (last or applied)[0]
        return "undo_applied", {"undone_at": chosen.result.applied_at, "undo_refusal": None}
    if status == "undoing":
        if last_inverse is None:
            return None
        if last_inverse.result is not None and last_inverse.result.status == "refused":
            return "undo_refused", {"undo_refusal": _dump(last_inverse.result.reason)}
        if last_inverse.status == "expired" and last_inverse.result is None:
            return "undo_no_result", {"undo_refusal": _dump(no_result_refusal())}
        return None
    if last_inverse is not None and last_inverse.result is not None:
        reason = _dump(last_inverse.result.reason)
        # Doar refuzul sosit după ce se renunțase (`no_result`) schimbă ceva, o singură dată.
        if (undo_refusal or {}).get("code") == "no_result" and reason != undo_refusal:
            return "undo_refused", {"undo_refusal": reason}
    return None


# --- Citirea ---


@dataclass(frozen=True)
class World:
    """Ceasul, tabloul și limitele, citite o dată pe tranzacție."""

    clock: Clock
    picture: operations.Picture | None
    limits: guardrails.Limits

    @property
    def run_id(self) -> str | None:
        return None if self.picture is None else self.picture.run_id

    @property
    def simulated(self) -> bool:
        return self.clock.simulated or self.picture is not None

    def same_run(self, run_id: str | None) -> bool:
        return self.picture is not None and run_id == self.picture.run_id


async def _world(connection: AsyncConnection, event_id: str, clock: Clock | None = None) -> World:
    clock = clock or await event_clock.current(connection)
    picture = await operations.latest(connection, event_id, clock)
    # Limitele se citesc la fiecare folosire, niciodată la import.
    return World(clock=clock, picture=picture, limits=guardrails.limits())


Past = list[tuple[UUID | None, guardrails.Past]]

_SENT = aliased(SimulationCommand)
_INVERSE = aliased(SimulationCommand)


def _parse_result(stored: dict[str, Any] | None):
    return None if stored is None else RESULT.validate_python(stored)


def _parse_effect(stored: dict[str, Any] | None) -> schemas.CommandEffect | None:
    return None if stored is None else schemas.CommandEffect.model_validate(stored)


async def _past(
    connection: AsyncConnection,
    event_id: str,
    world: World,
    *,
    as_executing: Iterable[UUID] = (),
) -> Past:
    """Toate acțiunile agentului din rularea de acum, cu id-ul lor (D3); inversele au id `None`.

    `as_executing` sunt acțiunile alese înainte în aceeași decizie: contează ca `executing`,
    trimise sau doar propuse.
    """
    picture = world.picture
    if picture is None:
        return []
    chosen = set(as_executing)
    # Când s-a păstrat rezultatul aplicat al inversei unui om; cel mai târziu, dacă sunt mai multe.
    released = aliased(SimulationCommand)
    released_at = (
        select(func.max(released.resolved_at))
        .where(
            released.action_id == AgentDecisionAction.id,
            released.purpose == "undo",
            released.issuer == "human",
            released.status == "applied",
        )
        .scalar_subquery()
    )
    # Z10: o eliberare a acestei acțiuni pe care tabloul o arată deja (`Past.released`).
    release = aliased(SimulationCommand)
    release_applied_at = release.result["applied_at"].astext.cast(DateTime(timezone=True))
    shows_release = (
        select(release.id)
        .where(
            release.action_id == AgentDecisionAction.id,
            release.purpose == "undo",
            release.action["kind"].astext == "release_staff",
            release.run_id == picture.run_id,
            or_(
                release.result["status"].astext == "applied",
                and_(
                    release.issuer == "agent",
                    release.result["status"].astext == "refused",
                    release.result["reason"]["code"].astext == "nothing_to_release",
                ),
            ),
            release.resolved_at < picture.received_at,
            release_applied_at < picture.as_of,
        )
        .exists()
    )
    rows = await connection.execute(
        select(
            AgentDecisionAction.id,
            AgentDecisionAction.action,
            AgentDecisionAction.status,
            AgentDecisionAction.effect,
            AgentDecisionAction.applied_at,
            AgentDecisionAction.accepted_at,
            AgentDecisionAction.undone_at,
            AgentDecision.decided_at,
            _SENT.resolved_at,
            _INVERSE.issued_at.label("undo_issued_at"),
            released_at.label("released_at"),
            shows_release.label("shows_release"),
        )
        .join(AgentDecision, AgentDecision.id == AgentDecisionAction.decision_id)
        .outerjoin(_SENT, _SENT.id == AgentDecisionAction.command_id)
        .outerjoin(_INVERSE, _INVERSE.id == AgentDecisionAction.undo_command_id)
        .where(AgentDecision.event_id == event_id, AgentDecision.run_id == picture.run_id)
        .order_by(AgentDecision.decided_at, AgentDecision.id, AgentDecisionAction.position)
    )
    past: Past = []
    for row in rows:
        shown = shown_in(
            picture, row.status, row.resolved_at, row.applied_at, row.released_at, row.undone_at
        )
        action = ACTION.validate_python(row.action)
        past.append(
            (
                row.id,
                guardrails.Past(
                    action=action,
                    status="executing" if row.id in chosen else row.status,
                    at=row.applied_at or row.accepted_at or row.decided_at,
                    effect=_parse_effect(row.effect),
                    shown=shown,
                    # Momentul în care omul a cerut anularea: altfel `check` blochează locul.
                    undone_at=row.undo_issued_at or row.undone_at,
                    # Doar o mutare are oameni de eliberat; la îndoială, `False`.
                    released=action.kind == "move_staff" and row.shows_release is True,
                ),
            )
        )
    inverses = await connection.execute(
        select(
            SimulationCommand.action,
            SimulationCommand.status,
            SimulationCommand.result,
            SimulationCommand.issued_at,
            SimulationCommand.created_at,
        )
        .where(
            SimulationCommand.event_id == event_id,
            SimulationCommand.purpose == "undo",
            SimulationCommand.run_id == picture.run_id,
        )
        .order_by(SimulationCommand.sequence)
    )
    for row in inverses:
        result = _parse_result(row.result)
        applied = result is not None and result.status == "applied"
        past.append(
            (
                None,
                guardrails.Past(
                    action=ACTION.validate_python(row.action),
                    status=COMMAND_STATUS_OF_PAST[row.status],
                    at=result.applied_at if applied else (row.issued_at or world.clock.now),
                    undo=True,
                    effect=result.effect if applied else None,
                ),
            )
        )
    return past


def shown_in(
    picture: operations.Picture,
    status: str,
    resolved_at: datetime | None,
    applied_at: datetime | None,
    released_at: datetime | None,
    undone_at: datetime | None,
) -> bool:
    """`Past.shown`: tabloul arată deja rezultatul comenzii (D3).

    Primit după ce s-a păstrat rezultatul și cu `as_of` STRICT după momentul aplicării: la
    egalitate, tabloul poate fi de dinaintea comenzii. Pentru o acțiune `undone`, rezultatul care
    contează este al inversei aplicate (`released_at`, `undone_at`): eliberarea se vede.
    """
    if status == "undone":
        resolved_at, applied_at = released_at, undone_at
    return (
        resolved_at is not None
        and applied_at is not None
        and picture.received_at > resolved_at
        and picture.as_of > applied_at
    )


def _without(past: Past, action_id: UUID | None) -> list[guardrails.Past]:
    return [earlier for owner, earlier in past if owner is None or owner != action_id]


async def _names(
    connection: AsyncConnection, event_id: str, picture: operations.Picture | None
) -> dict[tuple[str, str], str]:
    """Numele locurilor pentru rândul de afișat: din hartă (zone) și din tablou."""
    rows = await connection.execute(select(Zone.id, Zone.name).where(Zone.event_id == event_id))
    names = {("zone", row.id): row.name for row in rows}
    if picture is not None:
        body = picture.body
        for post in body.posts:
            if post.place.name:
                names[(post.place.kind, post.place.id)] = post.place.name
        for gate in body.gates:
            if gate.name:
                names[("gate", gate.gate_id)] = gate.name
        for incident in body.incidents:
            names[("incident", incident.id)] = incident.label
    return names


_DECISION = (
    AgentDecision.id,
    AgentDecision.event_id,
    AgentDecision.run_id,
    AgentDecision.revision,
    AgentDecision.kind,
    AgentDecision.status,
    AgentDecision.mode,
    AgentDecision.trigger,
    AgentDecision.summary,
    AgentDecision.reasoning,
    AgentDecision.question,
    AgentDecision.evidence,
    AgentDecision.outcome,
    AgentDecision.model,
    AgentDecision.decided_at,
    AgentDecision.created_at,
    AgentDecision.updated_at,
    AgentDecision.simulated,
)


async def _actions(connection: AsyncConnection, decision_ids: Sequence[UUID]) -> list[Row]:
    if not decision_ids:
        return []
    return list(
        await connection.execute(
            select(AgentDecisionAction)
            .where(AgentDecisionAction.decision_id.in_(decision_ids))
            .order_by(AgentDecisionAction.decision_id, AgentDecisionAction.position)
        )
    )


def _action(row: Row, decision_run: str | None, world: World, past: Past) -> schemas.DecisionAction:
    action = ACTION.validate_python(row.action)
    effect = _parse_effect(row.effect)
    undoable = guardrails.undoable(
        action, row.status, row.command_id, effect, row.applied_at, row.undo_until,
        _without(past, row.id), world.clock.now, world.same_run(decision_run),
    )  # fmt: skip
    return schemas.DecisionAction.of(
        id=row.id,
        action=action,
        summary=row.summary,
        autonomy=row.autonomy,
        status=row.status,
        refusal=row.refusal if row.status == "refused" else None,
        command_id=row.command_id,
        # Contractul: prezent cât acțiunea este `proposed`.
        expires_at=row.expires_at if row.status == "proposed" else None,
        accepted_at=row.accepted_at,
        applied_at=row.applied_at,
        effect=effect,
        undoable=undoable,
        undo_until=row.undo_until,
        undo_command_id=row.undo_command_id,
        undone_at=row.undone_at,
        undo_refusal=row.undo_refusal,
    )


async def _build(
    connection: AsyncConnection, rows: Sequence[Row], world: World, past: Past | None = None
) -> list[schemas.Decision]:
    if not rows:
        return []
    if past is None:
        past = await _past(connection, rows[0].event_id, world)
    by_decision: dict[UUID, list[Row]] = {}
    for action in await _actions(connection, [row.id for row in rows]):
        by_decision.setdefault(action.decision_id, []).append(action)
    return [
        schemas.Decision.of(
            id=row.id,
            event_id=row.event_id,
            run_id=row.run_id,
            revision=row.revision,
            kind=row.kind,
            status=row.status,
            mode=row.mode,
            trigger=row.trigger,
            summary=row.summary,
            reasoning=row.reasoning,
            question=row.question,
            evidence=row.evidence,
            actions=[
                _action(action, row.run_id, world, past) for action in by_decision.get(row.id, [])
            ],
            outcome=row.outcome,
            model=row.model,
            decided_at=row.decided_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
            simulated=row.simulated,
        )
        for row in rows
    ]


async def _read(
    connection: AsyncConnection, event_id: str, decision_ids: Iterable[UUID], world: World
) -> list[schemas.Decision]:
    ids = list(decision_ids)
    if not ids:
        return []
    rows = (
        await connection.execute(
            select(*_DECISION)
            .where(AgentDecision.event_id == event_id, AgentDecision.id.in_(ids))
            .order_by(AgentDecision.revision)
        )
    ).all()
    return await _build(connection, rows, world)


async def get(
    connection: AsyncConnection, event_id: str, decision_id: UUID
) -> schemas.Decision | None:
    await require_event(connection, event_id)
    found = await _read(connection, event_id, [decision_id], await _world(connection, event_id))
    return found[0] if found else None


async def list_(
    connection: AsyncConnection,
    event_id: str,
    after_revision: int | None = None,
    status: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> schemas.DecisionList:
    """D10. Fără `after_revision`, cel mai mare `revision` se citește ÎNAINTEA paginii: orice
    decizie schimbată între cele două citiri are un număr mai mare și vine la cererea următoare."""
    await require_event(connection, event_id)
    world = await _world(connection, event_id)
    greatest = None
    query = select(*_DECISION).where(AgentDecision.event_id == event_id)
    if status is not None:
        query = query.where(AgentDecision.status == status)
    if after_revision is None:
        greatest = await connection.scalar(
            select(func.max(AgentDecision.revision)).where(AgentDecision.event_id == event_id)
        )
        query = query.order_by(AgentDecision.decided_at.desc(), AgentDecision.revision.desc())
    else:
        query = query.where(AgentDecision.revision > after_revision)
        query = query.order_by(AgentDecision.revision)
    rows = (await connection.execute(query.limit(limit))).all()
    decisions = await _build(connection, rows, world)
    if after_revision is None:
        revision = greatest or 0
    else:
        revision = max((decision.revision for decision in decisions), default=after_revision)
    return schemas.DecisionList(
        event_id=event_id,
        as_of=world.clock.now,
        simulated=world.simulated,
        revision=revision,
        decisions=decisions,
    )


async def list_decisions(
    engine: AsyncEngine,
    event_id: str,
    after_revision: int | None = None,
    status: str | None = None,
    limit: int | None = None,
) -> schemas.DecisionList:
    """`listDecisions` și unealta MCP `list_decisions`: fără `limit`, `DEFAULT_LIMIT`.

    Nu trece deciziile la zi: ruta cheamă întâi `tick_quietly`, MCP doar citește.
    """
    async with engine.connect() as connection:
        return await list_(connection, event_id, after_revision, status, limit or DEFAULT_LIMIT)


async def get_decision(engine: AsyncEngine, event_id: str, decision_id: UUID) -> schemas.Decision:
    """`getDecision` și unealta MCP `get_decision`: o decizie necunoscută este `NotFound`.

    Nu trece deciziile la zi: ruta cheamă întâi `tick_quietly`, MCP doar citește.
    """
    async with engine.connect() as connection:
        decision = await get(connection, event_id, decision_id)
    if decision is None:
        raise NotFound()
    return decision


async def recent(connection: AsyncConnection, event_id: str, limit: int) -> list[schemas.Decision]:
    """Cele mai noi decizii, primele cele mai noi, pentru contextul agentului."""
    rows = (
        await connection.execute(
            select(*_DECISION)
            .where(AgentDecision.event_id == event_id)
            .order_by(AgentDecision.decided_at.desc(), AgentDecision.revision.desc())
            .limit(limit)
        )
    ).all()
    return await _build(connection, rows, await _world(connection, event_id))


async def due_outcomes(
    connection: AsyncConnection, event_id: str, now: datetime
) -> list[schemas.Decision]:
    """Deciziile rulării de acum al căror rezultat trebuie măsurat (D12)."""
    world = await _world(connection, event_id)
    if world.picture is None:
        return []
    rows = (
        await connection.execute(
            select(*_DECISION)
            .where(
                AgentDecision.event_id == event_id,
                AgentDecision.run_id == world.run_id,
                AgentDecision.outcome_due_at <= now,
                AgentDecision.outcome.is_(None),
            )
            .order_by(AgentDecision.decided_at, AgentDecision.revision)
        )
    ).all()
    return await _build(connection, rows, world)


async def precheck(
    connection: AsyncConnection,
    event_id: str,
    action: schemas.Action,
    clock: Clock,
    pending: Sequence[schemas.Action] = (),
) -> schemas.Refusal | None:
    """Ce ar spune limitele acum, fără să scrie nimic. `pending` sunt acțiunile deja alese pentru
    aceeași decizie: contează ca `executing`."""
    world = await _world(connection, event_id, clock)
    past = [earlier for _, earlier in await _past(connection, event_id, world)]
    past += [guardrails.Past(action=chosen, status="executing", at=clock.now) for chosen in pending]
    picture = world.picture
    return guardrails.check(
        action,
        None if picture is None else picture.body,
        False if picture is None else picture.fresh,
        past,
        clock.now,
        world.limits,
    )


# --- Scrierea ---


async def _lock_picture(connection: AsyncConnection, event_id: str) -> None:
    """Rândul tabloului evenimentului, `FOR SHARE`: un tablou nou așteaptă sfârșitul tranzacției."""
    await connection.execute(
        select(OperationsSnapshot.event_id)
        .where(OperationsSnapshot.event_id == event_id)
        .with_for_update(read=True)
    )


async def _writing(connection: AsyncConnection, event_id: str) -> None:
    """Blocările oricărei scrieri a unei decizii, mereu în această ordine: seara, ordinea, rândul
    tabloului, apoi celelalte rânduri."""
    await evening_lock.writing(connection)
    await commands.order_lock(connection)
    await _lock_picture(connection, event_id)


async def _lock(connection: AsyncConnection, event_id: str, decision_id: UUID) -> Row:
    row = (
        await connection.execute(
            select(*_DECISION)
            .where(AgentDecision.id == decision_id, AgentDecision.event_id == event_id)
            .with_for_update()
        )
    ).first()
    if row is None:
        raise NotFound()
    return row


async def _bump(connection: AsyncConnection, decision_id: UUID) -> None:
    """Starea dedusă din acțiuni, un `revision` nou și `updated_at`; sub blocarea de ordine."""
    statuses = list(
        await connection.scalars(
            select(AgentDecisionAction.status).where(AgentDecisionAction.decision_id == decision_id)
        )
    )
    await connection.execute(
        update(AgentDecision)
        .where(AgentDecision.id == decision_id)
        .values(
            status=guardrails.decision_status(statuses),
            revision=DECISION_REVISION.next_value(),
            updated_at=func.now(),
        )
    )


async def _set_action(connection: AsyncConnection, action_id: UUID, **values: Any) -> None:
    await connection.execute(
        update(AgentDecisionAction).where(AgentDecisionAction.id == action_id).values(**values)
    )


def _next(current: str, event: str, action_id: UUID) -> str | None:
    """`guardrails.next_status`, cu o trecere necunoscută scrisă în jurnal în loc de eroare."""
    try:
        return guardrails.next_status(current, event)
    except ValueError:
        log.warning("Trecere ignorată pentru acțiunea %s: %s + %s", action_id, current, event)
        return None


async def _send(
    connection: AsyncConnection,
    event_id: str,
    decision_id: UUID,
    action_id: UUID,
    action: schemas.Action,
    issuer: schemas.CommandIssuer,
    as_executing: Iterable[UUID] = (),
) -> str:
    """D2: a doua verificare, chiar înainte de coadă, cu tabloul cel mai nou. Întoarce starea nouă.

    Singurul loc din backend care pune în coadă o comandă cu `purpose="apply"`.
    """
    world = await _world(connection, event_id)
    past = await _past(connection, event_id, world, as_executing=as_executing)
    picture = world.picture
    refusal = guardrails.check(
        action,
        None if picture is None else picture.body,
        False if picture is None else picture.fresh,
        _without(past, action_id),
        world.clock.now,
        world.limits,
    )
    if refusal is not None:
        status = _next("proposed", "guardrail_refused", action_id) or "proposed"
        await _set_action(
            connection, action_id, status=status, refusal=by_guardrail(refusal), expires_at=None
        )
        return status
    command = await commands.enqueue(
        connection,
        event_id=event_id,
        issuer=issuer,
        action=action,
        decision_id=decision_id,
        action_id=action_id,
        purpose="apply",
    )
    status = _next("proposed", "sent", action_id) or "proposed"
    await _set_action(connection, action_id, status=status, command_id=command.id, expires_at=None)
    return status


async def record(
    engine: AsyncEngine, event_id: str, draft: Draft, *, expect_run_id: str | None = None
) -> schemas.Decision | None:
    """D1: păstrează decizia și trimite ce poate pleca singur, într-o singură tranzacție.

    Întoarce decizia păstrată. Doar cu `expect_run_id` poate întoarce `None`: tabloul lipsește,
    este al altei rulări sau modul este `off`, citite sub blocări, deci nu s-a scris nimic.
    """
    validate_draft(draft)
    async with engine.begin() as connection:
        await _writing(connection, event_id)
        await require_event(connection, event_id)
        world = await _world(connection, event_id)
        decided_at = world.clock.now
        mode = await agent_state.mode(connection, event_id)
        if expect_run_id is not None and (world.run_id != expect_run_id or mode == "off"):
            # Sub blocări: nici o golire a serii, nici un tablou nou nu mai pot intra până la commit.
            return None
        decision_id = uuid4()
        await connection.execute(
            insert(AgentDecision).values(
                id=decision_id,
                event_id=event_id,
                run_id=world.run_id,
                kind=draft.kind,
                # Starea adevărată se pune după acțiuni; `revision` se trage aici.
                status="noted",
                mode=mode,
                trigger=_dump(draft.trigger),
                summary=draft.summary,
                reasoning=draft.reasoning,
                question=draft.question,
                evidence=[_dump(item) for item in draft.evidence],
                outcome_due_at=decided_at + OUTCOME_AFTER if draft.kind == "action" else None,
                model=draft.model,
                decided_at=decided_at,
                simulated=world.simulated,
            )
        )
        names = await _names(connection, event_id, world.picture)
        speed, running = pace(world.clock)
        body = None if world.picture is None else world.picture.body
        fresh = False if world.picture is None else world.picture.fresh
        chosen: list[UUID] = []
        for position, action in enumerate(draft.actions):
            past = await _past(connection, event_id, world, as_executing=chosen)
            values = {
                "id": uuid4(),
                "decision_id": decision_id,
                "position": position,
                "action": _dump(action),
                "summary": guardrails.summary(action, names),
                "autonomy": guardrails.autonomy(action, body),
            }
            refusal = guardrails.check(
                action, body, fresh, _without(past, None), decided_at, world.limits
            )
            if refusal is not None:
                await connection.execute(
                    insert(AgentDecisionAction).values(
                        **values, status="refused", refusal=by_guardrail(refusal)
                    )
                )
                continue
            expires = guardrails.expires_at(decided_at, speed, running, world.limits)
            await connection.execute(
                insert(AgentDecisionAction).values(**values, status="proposed", expires_at=expires)
            )
            if guardrails.route(values["autonomy"], mode) == "execute":
                await _send(
                    connection, event_id, decision_id, values["id"], action, "agent", chosen
                )
            chosen.append(values["id"])
        statuses = list(
            await connection.scalars(
                select(AgentDecisionAction.status).where(
                    AgentDecisionAction.decision_id == decision_id
                )
            )
        )
        await connection.execute(
            update(AgentDecision)
            .where(AgentDecision.id == decision_id)
            .values(status=guardrails.decision_status(statuses))
        )
        await agent_state.note_decision(connection, event_id, decided_at)
        (decision,) = await _read(connection, event_id, [decision_id], world)
    live.publish(event_id, "decision", decision)
    return decision


async def _expire_proposals(
    connection: AsyncConnection,
    event_id: str,
    world: World,
    decision_ids: Sequence[UUID] | None = None,
) -> set[UUID]:
    """D8.3: propunerile trecute de `expires_at` sau ale altei rulări devin `expired`."""
    other_run = (
        false()
        if world.picture is None
        else or_(AgentDecision.run_id.is_(None), AgentDecision.run_id != world.run_id)
    )
    query = (
        select(AgentDecisionAction.id, AgentDecisionAction.decision_id)
        .join(AgentDecision, AgentDecision.id == AgentDecisionAction.decision_id)
        .where(
            AgentDecision.event_id == event_id,
            AgentDecisionAction.status == "proposed",
            or_(AgentDecisionAction.expires_at <= world.clock.now, other_run),
        )
    )
    if decision_ids is not None:
        query = query.where(AgentDecision.id.in_(decision_ids))
    changed = set()
    for row in await connection.execute(query):
        if (status := _next("proposed", "expired", row.id)) is not None:
            await _set_action(connection, row.id, status=status)
            changed.add(row.decision_id)
    return changed


async def _apply_results(connection: AsyncConnection, event_id: str, world: World) -> set[UUID]:
    """D8.2: acțiunile trec după rezultatul (sau lipsa rezultatului) comenzilor lor."""
    rows = (
        await connection.execute(
            select(
                AgentDecisionAction.id,
                AgentDecisionAction.decision_id,
                AgentDecisionAction.status,
                AgentDecisionAction.undo_refusal,
                AgentDecisionAction.command_id,
                AgentDecisionAction.undo_command_id,
                _SENT.status.label("own_status"),
                _SENT.result.label("own_result"),
                _INVERSE.status.label("inverse_status"),
                _INVERSE.result.label("inverse_result"),
            )
            .join(AgentDecision, AgentDecision.id == AgentDecisionAction.decision_id)
            .outerjoin(_SENT, _SENT.id == AgentDecisionAction.command_id)
            .outerjoin(_INVERSE, _INVERSE.id == AgentDecisionAction.undo_command_id)
            .where(
                AgentDecision.event_id == event_id,
                or_(
                    AgentDecisionAction.status.in_(("executing", "undoing", "failed")),
                    and_(
                        AgentDecisionAction.status == "applied",
                        AgentDecisionAction.undo_command_id.is_not(None),
                    ),
                ),
            )
            .order_by(AgentDecisionAction.decision_id, AgentDecisionAction.position)
        )
    ).all()
    undoing = [row.id for row in rows if row.status in ("undoing", "applied")]
    inverses: dict[UUID, list[Sent]] = {}
    if undoing:
        found = await connection.execute(
            select(
                SimulationCommand.id,
                SimulationCommand.action_id,
                SimulationCommand.status,
                SimulationCommand.result,
            )
            .where(
                SimulationCommand.action_id.in_(undoing),
                SimulationCommand.purpose == "undo",
                SimulationCommand.issuer == "human",
            )
            .order_by(SimulationCommand.sequence)
        )
        for command in found:
            inverses.setdefault(command.action_id, []).append(
                Sent(command.id, command.status, _parse_result(command.result))
            )
    speed, running = pace(world.clock)
    changed = set()
    for row in rows:
        own = None
        if row.command_id is not None and row.own_status is not None:
            own = Sent(row.command_id, row.own_status, _parse_result(row.own_result))
        last = None
        if row.undo_command_id is not None and row.inverse_status is not None:
            last = Sent(row.undo_command_id, row.inverse_status, _parse_result(row.inverse_result))
        step = _result_step(row.status, row.undo_refusal, own, last, inverses.get(row.id, []))
        if step is None:
            continue
        event, values = step
        status = _next(row.status, event, row.id)
        if status is None:
            continue
        if (result := values.pop("result", None)) is not None:
            values["applied_at"] = result.applied_at
            values["effect"] = None if result.effect is None else _dump(result.effect)
            values["undo_until"] = guardrails.undo_until(
                result.applied_at, speed, running, world.limits
            )
        await _set_action(connection, row.id, status=status, **values)
        changed.add(row.decision_id)
    return changed


@dataclass(frozen=True)
class Inverse:
    """O comandă inversă a unei mutări, cum o vede eliberarea automată."""

    status: str  # CommandStatus
    code: str | None  # codul refuzului, dacă a fost refuzată
    created_at: datetime  # ceasul real
    issuer: str


def release_due(inverses: Sequence[Inverse], now: datetime, retry_seconds: int) -> bool:
    """D8.4: dacă agentul trimite acum o eliberare. `inverses` în ordinea `sequence`, `now` real.

    Nimic cât o inversă așteaptă sau după una aplicată; fără niciuna, da; după una expirată fără
    rezultat sau refuzată cu alt cod decât `nothing_to_release`, da, după `retry_seconds`
    secunde reale de la `created_at` al ultimei.
    """
    if any(inverse.status in ("pending", "applied") for inverse in inverses):
        return False
    if not inverses:
        return True
    last = inverses[-1]
    if last.status == "refused" and last.code == "nothing_to_release":
        return False
    return last.created_at <= now - timedelta(seconds=retry_seconds)


async def _release(connection: AsyncConnection, event_id: str, world: World) -> set[UUID]:
    """D8.4: la `undo_until`, agentul eliberează angajații unui `move_staff`, până reușește.

    Doar în rularea de acum și nu pentru cei trimiși la un incident. Acțiunea rămâne `applied`;
    rezultatul eliberării nu o schimbă. Întoarce deciziile care primesc prima lor eliberare
    automată (Z5: `undoable` devine fals și panoul trebuie să afle).
    """
    if world.picture is None:
        return set()
    rows = (
        await connection.execute(
            select(
                AgentDecisionAction.id,
                AgentDecisionAction.decision_id,
                AgentDecisionAction.action,
                AgentDecisionAction.command_id,
                AgentDecisionAction.effect,
            )
            .join(AgentDecision, AgentDecision.id == AgentDecisionAction.decision_id)
            .where(
                AgentDecision.event_id == event_id,
                AgentDecision.run_id == world.run_id,
                AgentDecisionAction.status == "applied",
                AgentDecisionAction.action["kind"].astext == "move_staff",
                AgentDecisionAction.undo_until <= world.clock.now,
            )
            .order_by(AgentDecisionAction.undo_until, AgentDecisionAction.id)
        )
    ).all()
    if not rows:
        return set()
    inverses: dict[UUID, list[Inverse]] = {}
    found = await connection.execute(
        select(
            SimulationCommand.action_id,
            SimulationCommand.status,
            SimulationCommand.result,
            SimulationCommand.created_at,
            SimulationCommand.issuer,
        )
        .where(
            SimulationCommand.action_id.in_([row.id for row in rows]),
            SimulationCommand.purpose == "undo",
        )
        .order_by(SimulationCommand.sequence)
    )
    for command in found:
        code = (command.result or {}).get("reason", {}).get("code")
        inverses.setdefault(command.action_id, []).append(
            Inverse(command.status, code, command.created_at, command.issuer)
        )
    # Ora reală a bazei, aceeași care a dat `created_at`; setarea se citește la folosire.
    now = await connection.scalar(select(func.now()))
    retry = config.AGENT_RELEASE_RETRY_SECONDS
    first: set[UUID] = set()
    for row in rows:
        action = ACTION.validate_python(row.action)
        if action.to.kind == "incident":
            continue
        release = guardrails.inverse(action, row.command_id, _parse_effect(row.effect))
        earlier = inverses.get(row.id, [])
        if release is None or not release_due(earlier, now, retry):
            continue
        await commands.enqueue(
            connection,
            event_id=event_id,
            issuer="agent",
            action=release,
            decision_id=row.decision_id,
            action_id=row.id,
            purpose="undo",
        )
        if not any(inverse.issuer == "agent" for inverse in earlier):
            first.add(row.decision_id)
    return first


async def _finish(
    connection: AsyncConnection, event_id: str, changed: Iterable[UUID]
) -> list[schemas.Decision]:
    """Fiecare decizie schimbată: un `revision` nou, apoi forma ei de trimis după commit."""
    ids = sorted(set(changed), key=str)
    for decision_id in ids:
        await _bump(connection, decision_id)
    return await _read(connection, event_id, ids, await _world(connection, event_id))


def _announce(event_id: str, decisions: Iterable[schemas.Decision]) -> None:
    for decision in sorted(decisions, key=lambda decision: decision.revision):
        live.publish(event_id, "decision", decision)


async def tick(engine: AsyncEngine, event_id: str) -> None:
    """D8: idempotentă; două treceri deodată merg pe rând, sub blocarea de ordine."""
    async with engine.begin() as connection:
        await _writing(connection, event_id)
        await commands.expire_stale(connection)
        world = await _world(connection, event_id)
        changed = await _apply_results(connection, event_id, world)
        changed |= await _expire_proposals(connection, event_id, world)
        changed |= await _release(connection, event_id, world)
        decisions = await _finish(connection, event_id, changed)
    _announce(event_id, decisions)


async def tick_quietly(engine: AsyncEngine, event_id: str) -> None:
    """D9: o trecere care nu schimbă niciodată răspunsul rutei care o cheamă."""
    try:
        await tick(engine, event_id)
    except Exception:
        log.exception("Trecerea deciziilor a eșuat pentru %s", event_id)


async def accept(engine: AsyncEngine, event_id: str, decision_id: UUID) -> schemas.Decision:
    """D4."""
    conflict = None
    async with engine.begin() as connection:
        await _writing(connection, event_id)
        await require_event(connection, event_id)
        await _lock(connection, event_id, decision_id)
        world = await _world(connection, event_id)
        changed = await _expire_proposals(connection, event_id, world, [decision_id])
        actions = await _actions(connection, [decision_id])
        proposed = [action for action in actions if action.status == "proposed"]
        if proposed:
            for row in proposed:
                await _set_action(connection, row.id, accepted_at=world.clock.now)
                action = ACTION.validate_python(row.action)
                await _send(connection, event_id, decision_id, row.id, action, "human")
            changed.add(decision_id)
        elif not any(action.accepted_at is not None for action in actions):
            conflict = Conflict(NOT_ACCEPTABLE)
        decisions = await _finish(connection, event_id, changed)
        if not decisions:
            decisions = await _read(connection, event_id, [decision_id], world)
    if changed:
        _announce(event_id, decisions)
    if conflict is not None:
        raise conflict
    return decisions[0]


async def reject(engine: AsyncEngine, event_id: str, decision_id: UUID) -> schemas.Decision:
    """D5."""
    conflict = None
    async with engine.begin() as connection:
        await _writing(connection, event_id)
        await require_event(connection, event_id)
        await _lock(connection, event_id, decision_id)
        world = await _world(connection, event_id)
        changed = await _expire_proposals(connection, event_id, world, [decision_id])
        actions = await _actions(connection, [decision_id])
        proposed = [action for action in actions if action.status == "proposed"]
        for row in proposed:
            if (status := _next("proposed", "rejected", row.id)) is not None:
                await _set_action(connection, row.id, status=status)
                changed.add(decision_id)
        if not proposed and not any(action.status == "rejected" for action in actions):
            conflict = Conflict(NOT_REJECTABLE)
        decisions = await _finish(connection, event_id, changed)
        if not decisions:
            decisions = await _read(connection, event_id, [decision_id], world)
    if changed:
        _announce(event_id, decisions)
    if conflict is not None:
        raise conflict
    return decisions[0]


async def undo(engine: AsyncEngine, event_id: str, decision_id: UUID) -> schemas.Decision:
    """D6. Inversele nu trec prin `check`: le-a cerut un om, iar simulatorul are ultimul cuvânt."""
    conflict = None
    changed: set[UUID] = set()
    async with engine.begin() as connection:
        await _writing(connection, event_id)
        await require_event(connection, event_id)
        decision = await _lock(connection, event_id, decision_id)
        world = await _world(connection, event_id)
        past = await _past(connection, event_id, world)
        actions = await _actions(connection, [decision_id])
        same_run = world.same_run(decision.run_id)
        now = world.clock.now
        undoable: dict[int, Row] = {}
        superseded: list[Row] = []
        for row in actions:
            if row.status != "applied":
                continue
            action = ACTION.validate_python(row.action)
            effect = _parse_effect(row.effect)
            arguments = (action, row.status, row.command_id, effect, row.applied_at, row.undo_until)
            if guardrails.undoable(*arguments, _without(past, row.id), now, same_run):
                undoable[row.position] = row
            elif guardrails.undoable(*arguments, [], now, same_run):
                # Fără acțiunile de după ea s-ar putea anula: singurul motiv este una mai nouă.
                superseded.append(row)
        if undoable:
            for position in guardrails.undo_order(undoable):
                row = undoable[position]
                action = ACTION.validate_python(row.action)
                inverse = guardrails.inverse(action, row.command_id, _parse_effect(row.effect))
                command = await commands.enqueue(
                    connection,
                    event_id=event_id,
                    issuer="human",
                    action=inverse,
                    decision_id=decision_id,
                    action_id=row.id,
                    purpose="undo",
                )
                status = _next(row.status, "undo_sent", row.id) or row.status
                await _set_action(
                    connection, row.id, status=status, undo_command_id=command.id, undo_refusal=None
                )
            changed.add(decision_id)
        elif not any(row.status in ("undoing", "undone") for row in actions):
            refusal = _dump(guardrails.undo_refusal_superseded())
            for row in superseded:
                if row.undo_refusal != refusal:
                    await _set_action(connection, row.id, undo_refusal=refusal)
                    changed.add(decision_id)
            conflict = Conflict(NOT_UNDOABLE)
        decisions = await _finish(connection, event_id, changed)
        if not decisions:
            decisions = await _read(connection, event_id, [decision_id], world)
    if changed:
        _announce(event_id, decisions)
    if conflict is not None:
        raise conflict
    return decisions[0]


async def set_outcome(
    engine: AsyncEngine,
    event_id: str,
    decision_id: UUID,
    outcome: schemas.DecisionOutcome,
    *,
    run_id: str,
) -> schemas.Decision | None:
    """D12: păstrează rezultatul măsurat și anunță decizia.

    `run_id` este rularea tabloului pe care s-a măsurat. Scrie doar dacă tabloul păstrat acum este
    al acelei rulări, iar decizia nu are încă un rezultat și este a aceleiași rulări; altfel nu
    schimbă nimic, nu anunță nimic și întoarce `None`.
    """
    async with engine.begin() as connection:
        # `_writing` ține deja rândul tabloului `FOR SHARE`: rularea citită aici rămâne până la commit.
        await _writing(connection, event_id)
        await _lock(connection, event_id, decision_id)
        stored_run = await connection.scalar(
            select(OperationsSnapshot.run_id).where(OperationsSnapshot.event_id == event_id)
        )
        if stored_run is None or stored_run != run_id:
            # Rularea s-a schimbat oricând înainte de scriere: cifrele pot fi ale altei rulări.
            return None
        written = await connection.execute(
            update(AgentDecision)
            .where(
                AgentDecision.id == decision_id,
                AgentDecision.outcome.is_(None),
                AgentDecision.run_id == run_id,
            )
            .values(outcome=_dump(outcome))
        )
        if written.rowcount != 1:
            return None
        decisions = await _finish(connection, event_id, [decision_id])
    _announce(event_id, decisions)
    return decisions[0]


async def skip_outcome(engine: AsyncEngine, event_id: str, decision_id: UUID) -> None:
    """Nu se mai măsoară nimic pentru decizie; `revision` rămâne același, fiindcă nu se vede."""
    async with engine.begin() as connection:
        await _writing(connection, event_id)
        await _lock(connection, event_id, decision_id)
        await connection.execute(
            update(AgentDecision)
            .where(AgentDecision.id == decision_id)
            .values(outcome_due_at=None)
        )
