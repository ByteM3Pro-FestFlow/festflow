"""Ce declanșează acum un apel la model: o funcție pură, fără bază, fără ceas și fără model.

`pick` primește tot ce îi trebuie ca argumente: problemele de acum (`situation.evaluate`), cât de
gravă era fiecare problemă când a văzut-o agentul ultima oară (`handled`, din
`situation_problems.agent_severity`), incidentele din tablou, incidentele pentru care există deja
o decizie în rularea de acum (`known_incidents`), momentul ultimului apel la model
(`agent_state.last_heartbeat_at`) și „acum”. Toate momentele sunt pe ceasul evenimentului. Doar
`settings()` citește setările din `config`.

Regulile, în ordine; prima care se potrivește câștigă:

1. **Incident.** Un incident `medical` sau `security`, în starea `open`, `responding` sau
   `working`, al cărui id nu este în `known_incidents`. Cel mai vechi întâi (`opened_at`, apoi
   numărul din id). Pauza minimă dintre apeluri nu îl oprește.
2. **Problemă.** O problemă cu `severity >= AGENT_TRIGGER_SEVERITY` pe care agentul nu a văzut-o
   (`handled` nu are id-ul ei) sau care s-a agravat (`severity >= handled[id] +
   AGENT_WORSENED_BY`). Cea mai gravă întâi; la egalitate, cea văzută prima, apoi după id. Este
   oprită cât de la ultimul apel au trecut mai puțin de `AGENT_MIN_GAP_SECONDS`.
3. **Verificarea periodică.** De la ultimul apel au trecut cel puțin `AGENT_HEARTBEAT_SECONDS`,
   sau nu a existat încă niciun apel în rulare (`last_call_at` lipsește). Că tabloul este la zi
   verifică apelantul înainte de `pick` (pasul 2 al buclei); fără tablou la zi, `pick` nu se
   cheamă.

Propoziția declanșatorului (`Trigger.sentence`) numește o problemă doar prin id, cu „nouă” sau
„agravată”, și un incident doar prin fel și id: descrierea problemei, eticheta incidentului și
orice cifră despre vizitatori stau în document, sub același id, nu în propoziție.

Ce nu spune proiectul și s-a hotărât aici:

- Pragurile se compară cu o toleranță de 1e-9, ca `0.67 + 0.15` (în virgulă mobilă `0.8200000000000001`) să ajungă la `0.82`: o problemă
  exact la prag sau agravată exact cu `AGENT_WORSENED_BY` declanșează.
- Un `last_call_at` după „acum” înseamnă că ceasul evenimentului a fost dat înapoi: apelul acela
  nu mai este pe aceeași linie a timpului, deci se socotește ca și cum nu ar fi existat (altfel
  agentul ar tăcea până când ceasul îl ajunge din urmă).
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from festflow import config, schemas

# Incidentele care pornesc singure un apel (regula 1) și stările în care încă se lucrează la ele.
URGENT_INCIDENTS = frozenset({"medical", "security"})
ACTIVE_STATES = frozenset({"open", "responding", "working"})
# Felul unui incident, în propoziția declanșatorului.
INCIDENT_WORDS = {"medical": "medical", "security": "de securitate"}
# Toleranța la compararea gravităților, care sunt numere cu virgulă.
EPSILON = 1e-9


@dataclass(frozen=True)
class TriggerSettings:
    severity: float = 0.6
    worsened_by: float = 0.15
    # Secunde pe ceasul evenimentului.
    heartbeat_seconds: int = 600
    min_gap_seconds: int = 60


def settings() -> TriggerSettings:
    """Setările din `config`."""
    return TriggerSettings(
        severity=config.AGENT_TRIGGER_SEVERITY,
        worsened_by=config.AGENT_WORSENED_BY,
        heartbeat_seconds=config.AGENT_HEARTBEAT_SECONDS,
        min_gap_seconds=config.AGENT_MIN_GAP_SECONDS,
    )


@dataclass(frozen=True)
class Trigger:
    kind: Literal["incident", "problem", "heartbeat"]
    problem: schemas.Problem | None = None
    incident: schemas.Incident | None = None
    # Pentru o problemă: adevărat dacă agentul o mai văzuse, mai puțin gravă.
    worsened: bool = False

    def decision_trigger(self) -> schemas.DecisionTrigger:
        """Declanșatorul așa cum îl păstrează decizia (`DecisionTrigger` din contract)."""
        if self.problem is not None:
            return schemas.DecisionTrigger.of(
                kind="problem",
                problem_id=self.problem.id,
                problem_kind=self.problem.kind,
                place=self.problem.place,
            )
        if self.incident is not None:
            return schemas.DecisionTrigger.of(
                kind="incident",
                incident_id=self.incident.id,
                place=self.incident.place,
            )
        return schemas.DecisionTrigger(kind="heartbeat")

    def sentence(self) -> str:
        """Propoziția, scrisă de cod, care spune modelului de ce este chemat.

        Numește problema sau incidentul doar prin id (și felul incidentului), fără descriere,
        etichetă sau cifre: modelul le citește în document, sub același id.
        """
        if self.problem is not None:
            state = "agravată" if self.worsened else "nouă"
            return f"problemă {state}, cu id-ul „{self.problem.id}” din `problems`."
        if self.incident is not None:
            kind = INCIDENT_WORDS.get(self.incident.kind, self.incident.kind)
            return f"incident {kind} nou, cu id-ul „{self.incident.id}” din `incidents`."
        return "verificarea periodică."


def _seconds_since(last_call_at: datetime | None, now: datetime) -> float | None:
    # `None`: nu a existat niciun apel pe linia de timp de acum.
    if last_call_at is None or last_call_at > now:
        return None
    return (now - last_call_at).total_seconds()


def _incident_order(incident: schemas.Incident) -> tuple:
    # „incident-9” înaintea lui „incident-10”: numărul din id, nu textul.
    return (incident.opened_at, len(incident.id), incident.id)


def _new_incident(
    incidents: Iterable[schemas.Incident], known_incidents: Collection[str]
) -> schemas.Incident | None:
    urgent = [
        incident
        for incident in incidents
        if incident.kind in URGENT_INCIDENTS
        and incident.state in ACTIVE_STATES
        and incident.id not in known_incidents
    ]
    return min(urgent, key=_incident_order, default=None)


def _problem(
    problems: Iterable[schemas.Problem], handled: Mapping[str, float], settings: TriggerSettings
) -> tuple[schemas.Problem, bool] | None:
    candidates = []
    for problem in problems:
        if problem.severity < settings.severity - EPSILON:
            continue
        seen = handled.get(problem.id)
        if seen is None:
            candidates.append((problem, False))
        elif problem.severity >= seen + settings.worsened_by - EPSILON:
            candidates.append((problem, True))
    return min(
        candidates,
        key=lambda pair: (-pair[0].severity, pair[0].first_seen_at, pair[0].id),
        default=None,
    )


def pick(
    problems: Iterable[schemas.Problem],
    handled: Mapping[str, float],
    incidents: Iterable[schemas.Incident],
    known_incidents: Collection[str],
    last_call_at: datetime | None,
    now: datetime,
    settings: TriggerSettings,
) -> Trigger | None:
    """Declanșatorul de acum, după regulile de la începutul fișierului, sau `None`."""
    if incident := _new_incident(incidents, known_incidents):
        return Trigger(kind="incident", incident=incident)
    elapsed = _seconds_since(last_call_at, now)
    if elapsed is not None and elapsed < settings.min_gap_seconds:
        return None
    if found := _problem(problems, handled, settings):
        problem, worsened = found
        return Trigger(kind="problem", problem=problem, worsened=worsened)
    if elapsed is None or elapsed >= settings.heartbeat_seconds:
        return Trigger(kind="heartbeat")
    return None
