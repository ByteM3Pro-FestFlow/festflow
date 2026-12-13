"""Detectorul de probleme (`GET /v1/events/{event_id}/situation`): reguli fixe, din cod.

Fiecare regulă citește răspunsul unui serviciu existent și dă zero sau mai multe probleme. Nicio
cifră nu se calculează a doua oară și niciuna nu vine de la un model. Pragurile sunt setări din
`config.py` (`SITUATION_*`, cu valorile implicite de mai jos); formulele gravității sunt aici.

| Fel | Când apare | Gravitate | Loc | Dovezi (în ordinea aceasta) |
| --- | --- | --- | --- | --- |
| `zone_near_capacity` | zona are capacitate > 0, totalul ocupării se vede și 0,80 ≤ oameni ÷ capacitate < 1,00 | 0,5 + (raport − 0,8): 0,5 la 80 %, 0,7 la 100 % | zona | `zone.occupancy` (estimare, oameni, `occupancy`), `zone.capacity` (oameni), `zone.occupancy_ratio` (raport, două zecimale) |
| `zone_over_capacity` | la fel, cu raport ≥ 1,00 | min(1; 0,8 + (raport − 1)): 0,8 la 100 %, 1,0 de la 120 % | zona | aceleași trei |
| `stand_queue` | coadă cu `status: ok`, categoria `food`, `drink`, `toilet` sau `shop`, și `wait_seconds` ≥ 480; fără `wait_seconds` în citire: `waiting` > 10 | cu așteptare: 0,3 + 0,4 × min(1; (wait_seconds − 480) ÷ 720); fără: 0,3 + 0,4 × min(1; (waiting − 10) ÷ 30) | standul (`poi`) | `stand.wait_seconds` (secunde; doar dacă există), `stand.waiting` (număr), sursa `queues` |
| `gate_understaffed` | `/gate-staffing` are `operations_status: ok`, poarta este deschisă și `gap` ≥ 1 | 0,4 + 0,15 × min(gap; 4): 0,55, 0,70, 0,85, 1,0 | poarta | `gate.gap`, `gate.staff_needed`, `gate.staff_present` (angajați), `gate.arriving_15m` (estimare; doar dacă rândul o are și se vede), `gate.wait_seconds` (secunde), sursa `gate_staffing` |
| `incident_understaffed` | un tablou operațional la zi are un incident `medical` sau `security`, în starea `open`, `responding` sau `working`, cu `responding` < `required` | medical 0,9, securitate 0,8; plus 0,1 când `responding` = 0; cel mult 1 | incidentul (id-ul lui, numele = `label`) | `incident.required`, `incident.responding`, `incident.present` (angajați), sursa `operations` |
| `incident_deadline` | aceleași feluri, starea `open` sau `responding`, `present` = 0, are `deadline_at` și 0 ≤ deadline_at − acum ≤ 120 de secunde, pe ceasul evenimentului | 1,0 | incidentul | `incident.seconds_to_deadline` (secunde), `incident.responding`, sursa `operations` |
| `forecast_peak` | vârful curbei corectate a prognozei începe în următoarele 20 de minute (0 < starts_at − acum ≤ 1200 de secunde), iar cifra lui se vede și are cel puțin 10 oameni | 0,3 | fără | `forecast.peak` (estimare, oameni), `forecast.seconds_to_peak` (secunde), sursa `forecast` |
| `stale_data` | (a) există un tablou operațional, dar nu este la zi: `stale-data:operations`; (b) ceasul merge, există cel puțin un eveniment de locație în seara aceasta și `freshness_seconds` > 300: `stale-data:location`; (c) un senzor de poartă pentru public care a trimis cel puțin o citire în seara aceasta are `status: no_data`: `stale-data:sensors` | (a) 0,6; (b) 0,5; (c) 0,4 | fără | (a) `operations.age_seconds`, sursa `operations`; (b) `location.freshness_seconds`, sursa `data_quality`; (c) `sensors.silent` (număr), sursa `sensors` |

Celelalte reguli:

- Id-ul unei probleme este felul ei cu cratime, două puncte și id-ul locului
  (`zone-near-capacity:arena`); la cele fără loc, felul și sursa (`stale-data:operations`,
  `forecast-peak:forecast`).
- O zonă dă cel mult una dintre cele două probleme de capacitate. O ocupare ascunsă (1–9
  telefoane) nu dă nicio problemă și nu apare în nicio dovadă; o zonă fără capacitate se sare.
  Raportul din dovadă și procentul din text sunt tăiate, nu rotunjite (99,6 % rămâne 99 %), ca o
  zonă „aproape plină” să nu apară la 100 %. Gravitatea folosește raportul netăiat.
- Regulile care citesc tabloul operațional (`gate_understaffed`, `incident_*`) nu dau nimic fără
  un tablou LA ZI (`operations.latest`, `fresh`), orice ar spune unul vechi; atunci vorbește doar
  `stale-data:operations`, dacă există un tablou.
- „Acum” este ora ceasului evenimentului citită o dată la evaluare. Excepție: `forecast_peak`
  măsoară de la `as_of` al prognozei, ca secundele din dovadă să se potrivească cu ea.
- Gravitatea se rotunjește la două zecimale, cu jumătățile în sus. Fiecare dovadă are `label`
  (din `LABELS`, în română), `source`, `as_of` (al serviciului care a dat cifra; pentru o durată
  socotită aici, `operations.age_seconds` și `incident.seconds_to_deadline`, ora evaluării) și
  exact una dintre `value` și `estimate`. Nicio estimare ascunsă nu ajunge dovadă.
- **Nicio cifră de 1–9 oameni.** O estimare despre vizitatori ajunge în dovezi sau în text doar
  dacă se vede și nu are între 1 și 9 oameni (`shown`): o rată de prezență sub 1 poate face din
  10 telefoane 9 oameni. Zero rămâne zero. O zonă sau un vârf cu mai puțin de 10 oameni nu dă
  problemă, iar sosirile unei porți cu 1–9 oameni lipsesc din dovezi. Citirile de coadă
  (`stand.waiting`) sunt numărători într-un punct, fără telefoane, și rămân ca în `/queues`.
- `summary` este o propoziție în română, scrisă de cod după un șablon pe fel, cu numele de afișat
  al locului și cuvintele din `design/tokens.json`. Verbul se acordă cu numărul („este trimis 1”,
  „sunt trimiși 2”). Minutele sunt întregi, cu jumătățile în sus și cel puțin unul (61 s „1
  minut”, 90 s „2 minute”), la cozi și la vârf. Excepție: la `stale-data:location` sunt minutele
  trecute de tot, rotunjite în jos (330 s „De 5 minute”, 450 s „De 7 minute”), iar sub un minut
  „De mai puțin de un minut”. Vârful este al publicului cu bilet: curba prognozei îi numără doar
  pe ei.
- **Văzută prima oară.** Tabelul `situation_problems`. La fiecare evaluare, într-o singură
  tranzacție: o problemă găsită acum și aflată în tabel își păstrează `first_seen_at`, iar
  `last_seen_at`, `severity` și `kind` se actualizează; una găsită acum și absentă se adaugă cu
  `first_seen_at = last_seen_at = acum`; un rând negăsit acum se șterge, deci o problemă care
  dispare și reapare primește un `first_seen_at` nou. `agent_severity` și `agent_decision_id`
  nu se scriu niciodată aici și nu se pierd la actualizare.
- **O evaluare pe eveniment deodată** (`_Gate`, în acest proces). Cât rulează evaluarea unui
  eveniment, orice alt apel pentru el așteaptă fără să țină o conexiune. Toți cei care așteaptă
  când ea se termină împart O SINGURĂ evaluare următoare, pornită abia atunci: cifrele ei sunt
  citite după sosirea fiecăruia, iar nimeni nu primește o evaluare începută înainte să sosească.
  Excepție: prognoza își păstrează propria citire comună timp de o secundă
  (`forecast.SHARED_SECONDS`), deci părțile care vin din ea (`forecast_peak` și `arriving_15m`
  al porților) pot fi cu cel mult aproximativ o secundă plus o încărcare mai vechi decât sosirea
  celui care întreabă; evaluarea de după ea vede datele noi.
  Așa, o evaluare mai veche nu poate scrie după una mai nouă (și șterge o problemă care există),
  iar o evaluare ține cel mult două conexiuni (tranzacția ei și citirea serviciului de acum),
  oricâte panouri ar întreba deodată: 50 de apeluri costă 2–3 evaluări. O eroare ajunge la toți
  cei care împart evaluarea și eliberează poarta; cine renunță nu o oprește pentru ceilalți.
  Regula presupune UN SINGUR proces de backend (ca fluxul live); cu mai multe, poarta ar trebui
  să devină un blocaj în baza de date, luat înaintea citirilor.
- **Blocajele din bază.** Tranzacția ia `evening_lock.writing` ÎNAINTE să citească serviciile și
  îl ține până scrie: o golire a serii care începe între timp așteaptă și apoi șterge și
  rândurile acestea, iar una care rulează deja se termină înainte ca evaluarea să citească ceva.
  Scrierea propriu-zisă ia apoi blocajul evenimentului (`SITUATION_KEY` și
  `hashtext(event_id)`, două chei de 32 de biți, deci alt spațiu decât cheia golirii), ca
  scrierile să meargă pe rând și dacă poarta din proces ar fi ocolită.
- Ordinea: gravitatea descrescător, apoi `first_seen_at` crescător, apoi `id`.
- `as_of` este „acum” pe ceasul evenimentului. `simulated` este adevărat când ceasul este simulat,
  când oricare dintre serviciile citite spune `simulated` sau când există un tablou operațional
  (vine mereu de la simulator).
"""

import asyncio
import math
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Integer, cast, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import config, schemas
from festflow.models import SituationProblem
from festflow.services import clock as event_clock
from festflow.services import (
    data_quality,
    estimates,
    evening_lock,
    figures,
    forecast,
    gate_staffing,
    operations,
)
from festflow.services.clock import Clock
from festflow.services.operations import Picture

# Cheia blocajului de scriere al unui eveniment, cu `hashtext(event_id)` ca a doua cheie.
SITUATION_KEY = 2025_07_14

# Cât crește gravitatea de la prag până la plafon, la cozi: secunde de așteptare și oameni.
STAND_WAIT_SPAN_SECONDS = 720
STAND_WAITING_SPAN = 30
STAND_CATEGORIES = frozenset({"food", "drink", "toilet", "shop"})
URGENT_INCIDENTS = {"medical": 0.9, "security": 0.8}
ACTIVE_STATES = frozenset({"open", "responding", "working"})
WAITING_STATES = frozenset({"open", "responding"})
PLACE_NAME_LENGTH = 80

# Numele de afișat și unitatea fiecărei cifre.
LABELS: dict[str, tuple[str, schemas.MetricUnit]] = {
    "zone.occupancy": ("Oameni în zonă", "people"),
    "zone.capacity": ("Capacitate", "people"),
    "zone.occupancy_ratio": ("Grad de ocupare", "ratio"),
    "stand.wait_seconds": ("Așteptare la coadă", "seconds"),
    "stand.waiting": ("Oameni la coadă", "count"),
    "gate.gap": ("Angajați lipsă", "staff"),
    "gate.staff_needed": ("Angajați necesari", "staff"),
    "gate.staff_present": ("Angajați la poartă", "staff"),
    "gate.arriving_15m": ("Sosiri în 15 minute", "people"),
    "gate.wait_seconds": ("Așteptare la poartă", "seconds"),
    "incident.required": ("Angajați ceruți", "staff"),
    "incident.responding": ("Angajați trimiși", "staff"),
    "incident.present": ("Angajați la fața locului", "staff"),
    "incident.seconds_to_deadline": ("Timp până la termen", "seconds"),
    "forecast.peak": ("Vârf prognozat", "people"),
    "forecast.seconds_to_peak": ("Timp până la vârf", "seconds"),
    "operations.age_seconds": ("Vechimea tabloului operațional", "seconds"),
    "location.freshness_seconds": ("Timp de la ultima locație", "seconds"),
    "sensors.silent": ("Senzori fără date", "count"),
}
INCIDENT_WORDS = {"medical": "medical", "security": "de securitate"}


@dataclass(frozen=True)
class Finding:
    """O problemă găsită acum, înainte să i se știe `first_seen_at`."""

    id: str
    kind: schemas.ProblemKind
    severity: float
    summary: str
    evidence: list[schemas.Evidence]
    place: schemas.Place | None = None

    def problem(self, first_seen_at: datetime) -> schemas.Problem:
        return schemas.Problem.of(
            id=self.id, kind=self.kind, place=self.place, severity=self.severity,
            first_seen_at=first_seen_at, summary=self.summary, evidence=self.evidence,
        )  # fmt: skip


@dataclass(frozen=True)
class Inputs:
    """Ce citește detectorul, o dată pe evaluare; regulile primesc doar de aici."""

    clock: Clock
    opens_at: datetime
    """Începutul serii în curs pentru porți și locații (sfârșitul serii dinainte)."""
    occupancy: schemas.Occupancy
    queues: schemas.Queues
    forecast: schemas.Forecast
    gate_staffing: schemas.GateStaffing
    picture: Picture | None
    data_quality: schemas.DataQuality
    sensors: schemas.SensorCounts


# --- Cifre și texte ---


def severity(value: float) -> float:
    """Între 0 și 1, cu două zecimale, jumătățile în sus (toleranța ține 0,545 la 0,55)."""
    return estimates.rounded(min(1.0, max(0.0, value)) * 100 + 1e-6) / 100


def problem_id(kind: str, place_id: str) -> str:
    return f"{kind.replace('_', '-')}:{place_id}"


def number(value: int) -> str:
    """`2400` ca „2.400”."""
    return f"{value:,}".replace(",", ".")


def count(value: int, one: str, many: str) -> str:
    """Un număr cu substantivul lui: „1 angajat”, „2 angajați”, „20 de angajați”."""
    if value == 1:
        return f"1 {one}"
    of = value % 100 >= 20 or (value >= 100 and value % 100 == 0)
    return f"{number(value)} {'de ' if of else ''}{many}"


def minutes(seconds: float) -> str:
    """Minute întregi, jumătățile în sus, cel puțin unul: 61 s „1 minut”, 90 s „2 minute”."""
    return count(max(1, estimates.rounded(seconds / 60)), "minut", "minute")


def minutes_passed(seconds: float) -> str:
    """Minutele trecute de tot, rotunjite în jos: 330 s „5 minute”, 450 s „7 minute”; sub un
    minut, „mai puțin de un minut”."""
    whole = math.floor(seconds / 60)
    return "mai puțin de un minut" if whole < 1 else count(whole, "minut", "minute")


def shown(figure: schemas.Estimate | None) -> bool:
    """O cifră despre vizitatori care se poate arăta: se vede și nu are 1–9 oameni.

    Pragul de 10 telefoane îl aplică `estimates`; aici se adaugă cel pe oameni, fiindcă o rată
    de prezență sub 1 poate face din 10 telefoane 9 oameni. Zero rămâne zero.
    """
    if figure is None or figure.hidden or figure.people is None:
        return False
    return not 0 < figure.people < estimates.MIN_GROUP


def _evidence(
    metric: str, source: schemas.EvidenceSource, as_of: datetime, **figure: Any
) -> schemas.Evidence:
    label, unit = LABELS[metric]
    return schemas.Evidence.of(
        metric=metric, label=label, unit=unit, source=source, as_of=as_of, **figure
    )


def value(
    metric: str, amount: float, source: schemas.EvidenceSource, as_of: datetime
) -> schemas.Evidence:
    return _evidence(metric, source, as_of, value=amount)


def estimate(
    metric: str, figure: schemas.Estimate, source: schemas.EvidenceSource, as_of: datetime
) -> schemas.Evidence:
    if not shown(figure):
        # O cifră ascunsă sau de 1–9 oameni nu ajunge niciodată dovadă; regulile o ocolesc.
        raise ValueError(f"{metric} nu se poate arăta")
    return _evidence(metric, source, as_of, estimate=figure)


def _place_name(name: str | None) -> str | None:
    if name is None or len(name) <= PLACE_NAME_LENGTH:
        return name
    return name[: PLACE_NAME_LENGTH - 1] + "…"


# --- Regulile, câte o funcție pură ---


def zone_capacity(occupancy: schemas.Occupancy) -> list[Finding]:
    found = []
    near, over = config.SITUATION_ZONE_NEAR_RATIO, config.SITUATION_ZONE_OVER_RATIO
    for zone in occupancy.zones:
        total = zone.people.total
        if not zone.capacity or not shown(total):
            continue
        ratio = total.people / zone.capacity
        if ratio < near:
            continue
        # Tăiat, din numere întregi: fără erori de virgulă și fără 100 % sub capacitate.
        percent = total.people * 100 // zone.capacity
        if ratio >= over:
            kind, grade = "zone_over_capacity", severity(0.8 + (ratio - over))
            summary = f"Zona {zone.name} este peste capacitate: {percent} % din capacitate."
        else:
            kind, grade = "zone_near_capacity", severity(0.5 + (ratio - near))
            summary = f"Zona {zone.name} este aproape plină: {percent} % din capacitate."
        as_of = occupancy.as_of
        found.append(
            Finding(
                id=problem_id(kind, zone.zone_id),
                kind=kind,
                place=schemas.Place(kind="zone", id=zone.zone_id, name=_place_name(zone.name)),
                severity=grade,
                summary=summary,
                evidence=[
                    estimate("zone.occupancy", total, "occupancy", as_of),
                    value("zone.capacity", zone.capacity, "occupancy", as_of),
                    value("zone.occupancy_ratio", percent / 100, "occupancy", as_of),
                ],
            )
        )
    return found


def stand_queues(queues: schemas.Queues) -> list[Finding]:
    found = []
    wait_limit, waiting_limit = config.SITUATION_STAND_WAIT_SECONDS, config.SITUATION_STAND_WAITING
    for queue in queues.queues:
        if queue.status != "ok" or queue.category not in STAND_CATEGORIES:
            continue
        evidence = []
        if queue.wait_seconds is not None:
            if queue.wait_seconds < wait_limit:
                continue
            excess = (queue.wait_seconds - wait_limit) / STAND_WAIT_SPAN_SECONDS
            summary = f"La {queue.name} se așteaptă {minutes(queue.wait_seconds)} la coadă."
            evidence.append(value("stand.wait_seconds", queue.wait_seconds, "queues", queues.as_of))
        else:
            if queue.waiting <= waiting_limit:
                continue
            excess = (queue.waiting - waiting_limit) / STAND_WAITING_SPAN
            summary = f"La {queue.name} stau {count(queue.waiting, 'om', 'oameni')} la coadă."
        evidence.append(value("stand.waiting", queue.waiting, "queues", queues.as_of))
        found.append(
            Finding(
                id=problem_id("stand_queue", queue.poi_id),
                kind="stand_queue",
                place=schemas.Place(kind="poi", id=queue.poi_id, name=_place_name(queue.name)),
                severity=severity(0.3 + 0.4 * min(1.0, excess)),
                summary=summary,
                evidence=evidence,
            )
        )
    return found


def gates_understaffed(staffing: schemas.GateStaffing) -> list[Finding]:
    if staffing.operations_status != "ok":
        return []
    found = []
    as_of = staffing.as_of
    for row in staffing.gates:
        if row.open is not True or row.gap is None or row.gap < 1:
            continue
        name = row.name or row.gate_id
        missing = (
            "lipsește 1 angajat" if row.gap == 1
            else f"lipsesc {count(row.gap, 'angajat', 'angajați')}"
        )  # fmt: skip
        evidence = [
            value("gate.gap", row.gap, "gate_staffing", as_of),
            value("gate.staff_needed", row.staff_needed, "gate_staffing", as_of),
            value("gate.staff_present", row.staff_present, "gate_staffing", as_of),
        ]
        if shown(row.arriving_15m):
            evidence.append(estimate("gate.arriving_15m", row.arriving_15m, "gate_staffing", as_of))
        if row.wait_seconds is not None:
            evidence.append(value("gate.wait_seconds", row.wait_seconds, "gate_staffing", as_of))
        found.append(
            Finding(
                id=problem_id("gate_understaffed", row.gate_id),
                kind="gate_understaffed",
                place=schemas.Place.of(kind="gate", id=row.gate_id, name=_place_name(row.name)),
                severity=severity(0.4 + 0.15 * min(row.gap, 4)),
                summary=f"La {name} {missing} pentru sosirile din următoarele 15 minute.",
                evidence=evidence,
            )
        )
    return found


def _incident_place(incident: schemas.Incident) -> schemas.Place:
    return schemas.Place(kind="incident", id=incident.id, name=_place_name(incident.label))


def incidents_understaffed(picture: Picture | None) -> list[Finding]:
    if picture is None or not picture.fresh:
        return []
    found = []
    as_of = picture.as_of
    for incident in picture.body.incidents:
        base = URGENT_INCIDENTS.get(incident.kind)
        if base is None or incident.state not in ACTIVE_STATES:
            continue
        if incident.responding >= incident.required:
            continue
        grade = severity(base + (0.1 if incident.responding == 0 else 0.0))
        asked = count(incident.required, "angajat cerut", "angajați ceruți")
        sent = "este trimis" if incident.responding == 1 else "sunt trimiși"
        found.append(
            Finding(
                id=problem_id("incident_understaffed", incident.id),
                kind="incident_understaffed",
                place=_incident_place(incident),
                severity=grade,
                summary=(
                    f"Pentru incidentul {INCIDENT_WORDS[incident.kind]} „{incident.label}” "
                    f"{sent} {incident.responding} din {asked}."
                ),
                evidence=[
                    value("incident.required", incident.required, "operations", as_of),
                    value("incident.responding", incident.responding, "operations", as_of),
                    value("incident.present", incident.present, "operations", as_of),
                ],
            )
        )
    return found


def incident_deadlines(picture: Picture | None, now: datetime) -> list[Finding]:
    if picture is None or not picture.fresh:
        return []
    found = []
    for incident in picture.body.incidents:
        if incident.kind not in URGENT_INCIDENTS or incident.state not in WAITING_STATES:
            continue
        if incident.present != 0 or incident.deadline_at is None:
            continue
        seconds = (incident.deadline_at - now).total_seconds()
        if not 0 <= seconds <= config.SITUATION_INCIDENT_DEADLINE_SECONDS:
            continue
        seconds = int(seconds)
        when = "acum" if seconds == 0 else f"în {count(seconds, 'secundă', 'secunde')}"
        found.append(
            Finding(
                id=problem_id("incident_deadline", incident.id),
                kind="incident_deadline",
                place=_incident_place(incident),
                severity=1.0,
                summary=(
                    f"Incidentul {INCIDENT_WORDS[incident.kind]} „{incident.label}” ajunge la "
                    f"termen {when} și niciun angajat nu este la fața locului."
                ),
                evidence=[
                    value("incident.seconds_to_deadline", seconds, "operations", now),
                    value("incident.responding", incident.responding, "operations", picture.as_of),
                ],
            )
        )
    return found


def forecast_peak(prognosis: schemas.Forecast) -> list[Finding]:
    peak = prognosis.peak.corrected
    if not shown(peak.people) or peak.people.people < estimates.MIN_GROUP:
        return []
    seconds = (peak.starts_at - prognosis.as_of).total_seconds()
    if not 0 < seconds <= config.SITUATION_PEAK_SECONDS:
        return []
    seconds = int(seconds)
    people = count(peak.people.people, "om", "oameni")
    return [
        Finding(
            id="forecast-peak:forecast",
            kind="forecast_peak",
            severity=0.3,
            summary=(
                f"Vârful prognozat al publicului cu bilet începe în {minutes(seconds)}: {people}."
            ),
            evidence=[
                estimate("forecast.peak", peak.people, "forecast", prognosis.as_of),
                value("forecast.seconds_to_peak", seconds, "forecast", prognosis.as_of),
            ],
        )
    ]


def stale_operations(picture: Picture | None, now: datetime) -> list[Finding]:
    if picture is None or picture.fresh:
        return []
    age = count(picture.age_seconds, "secundă", "secunde")
    return [
        Finding(
            id="stale-data:operations",
            kind="stale_data",
            severity=0.6,
            summary=f"Tabloul operațional nu s-a mai actualizat de {age}.",
            evidence=[value("operations.age_seconds", picture.age_seconds, "operations", now)],
        )
    ]


def stale_location(
    quality: schemas.DataQuality, running: bool, opens_at: datetime
) -> list[Finding]:
    last, freshness = quality.last_event_at, quality.freshness_seconds
    if not running or last is None or last <= opens_at or freshness is None:
        return []
    if freshness <= config.SITUATION_LOCATION_STALE_SECONDS:
        return []
    return [
        Finding(
            id="stale-data:location",
            kind="stale_data",
            severity=0.5,
            summary=f"De {minutes_passed(freshness)} nu a mai sosit nicio locație de la telefoane.",
            evidence=[
                value("location.freshness_seconds", freshness, "data_quality", quality.as_of)
            ],
        )
    ]


def stale_sensors(counts: schemas.SensorCounts) -> list[Finding]:
    # `total` există doar la un senzor care a trimis cel puțin o citire în seara aceasta.
    silent = sum(
        sensor.access == "public" and sensor.total is not None and sensor.status == "no_data"
        for sensor in counts.sensors
    )
    if not silent:
        return []
    summary = (
        "Un senzor de la porți nu mai trimite date." if silent == 1
        else f"{count(silent, 'senzor', 'senzori')} de la porți nu mai trimit date."
    )  # fmt: skip
    return [
        Finding(
            id="stale-data:sensors",
            kind="stale_data",
            severity=0.4,
            summary=summary,
            evidence=[value("sensors.silent", silent, "sensors", counts.as_of)],
        )
    ]


def running(clock: Clock) -> bool:
    """Ceasul merge: în modul `real` mereu, în cel simulat după ultima ancoră."""
    return not clock.anchors or clock.anchors[-1].running


def detect(inputs: Inputs) -> list[Finding]:
    """Toate regulile, pe ce s-a citit; fără bază de date."""
    now, picture = inputs.clock.now, inputs.picture
    fresh = picture if picture is not None and picture.fresh else None
    return [
        *zone_capacity(inputs.occupancy),
        *stand_queues(inputs.queues),
        # Fără tablou la zi, porțile și incidentele tac, orice ar spune un tablou vechi.
        *(gates_understaffed(inputs.gate_staffing) if fresh else []),
        *incidents_understaffed(fresh),
        *incident_deadlines(fresh, now),
        *forecast_peak(inputs.forecast),
        *stale_operations(picture, now),
        *stale_location(inputs.data_quality, running(inputs.clock), inputs.opens_at),
        *stale_sensors(inputs.sensors),
    ]


def ordered(problems: Iterable[schemas.Problem]) -> list[schemas.Problem]:
    return sorted(
        problems, key=lambda problem: (-problem.severity, problem.first_seen_at, problem.id)
    )


def simulated(inputs: Inputs) -> bool:
    return (
        inputs.clock.simulated
        or inputs.picture is not None
        or any(
            answer.simulated
            for answer in (
                inputs.occupancy, inputs.queues, inputs.forecast, inputs.gate_staffing,
                inputs.data_quality, inputs.sensors,
            )
        )
    )  # fmt: skip


# --- Citirea și păstrarea ---


async def load(
    engine: AsyncEngine, connection: AsyncConnection, event_id: str, clock: Clock
) -> Inputs:
    """Răspunsurile serviciilor, pe rând, ca o evaluare să țină cel mult două conexiuni."""
    night = await figures._evening(connection, event_id, None, clock.now)
    picture = await operations.latest(connection, event_id, clock)
    return Inputs(
        clock=clock,
        opens_at=night.opens_at,
        occupancy=await figures.get_occupancy(engine, event_id),
        queues=await figures.get_queues(engine, event_id),
        forecast=await forecast.get_forecast(engine, event_id),
        gate_staffing=await gate_staffing.get_gate_staffing(engine, event_id),
        picture=picture,
        data_quality=await data_quality.get_data_quality(engine, event_id),
        sensors=await figures.get_sensor_counts(engine, event_id),
    )


async def remember(
    connection: AsyncConnection, event_id: str, found: list[Finding], now: datetime
) -> dict[str, datetime]:
    """Văzută prima oară: actualizează tabelul și dă `first_seen_at` al fiecărei probleme."""
    await connection.execute(
        select(func.pg_advisory_xact_lock(cast(SITUATION_KEY, Integer), func.hashtext(event_id)))
    )
    ids = [finding.id for finding in found]
    await connection.execute(
        delete(SituationProblem).where(
            SituationProblem.event_id == event_id, SituationProblem.problem_id.not_in(ids)
        )
    )
    if not found:
        return {}
    statement = insert(SituationProblem).values(
        [
            {
                "event_id": event_id,
                "problem_id": finding.id,
                "kind": finding.kind,
                "severity": finding.severity,
                "first_seen_at": now,
                "last_seen_at": now,
            }
            for finding in sorted(found, key=lambda finding: finding.id)
        ]
    )
    new = statement.excluded
    statement = statement.on_conflict_do_update(
        index_elements=[SituationProblem.event_id, SituationProblem.problem_id],
        set_={
            "kind": new.kind,
            "severity": new.severity,
            "last_seen_at": func.greatest(SituationProblem.last_seen_at, new.last_seen_at),
        },
    ).returning(SituationProblem.problem_id, SituationProblem.first_seen_at)
    return {row.problem_id: row.first_seen_at for row in await connection.execute(statement)}


async def handled(connection: AsyncConnection, event_id: str) -> dict[str, float]:
    """Gravitatea la care agentul s-a ocupat ultima oară de fiecare problemă de acum.

    Doar problemele de care s-a ocupat (`agent_severity`); o problemă care a dispărut și a
    reapărut are un rând nou, deci lipsește de aici.
    """
    rows = await connection.execute(
        select(SituationProblem.problem_id, SituationProblem.agent_severity).where(
            SituationProblem.event_id == event_id, SituationProblem.agent_severity.is_not(None)
        )
    )
    return {row.problem_id: row.agent_severity for row in rows}


async def mark_handled(
    connection: AsyncConnection, event_id: str, severities: dict[str, float], decision_id: UUID
) -> None:
    """Agentul s-a ocupat de aceste probleme, la aceste gravități, prin decizia dată.

    În tranzacția apelantului. Ia aceleași blocaje ca scrierea unei evaluări, în aceeași ordine
    (`evening_lock.writing`, apoi blocajul evenimentului), deci cele două nu se pot bloca
    reciproc pe rânduri. O problemă care nu mai are rând (a dispărut între timp) nu primește
    unul: dacă reapare, este nouă și pentru agent.
    """
    await evening_lock.writing(connection)
    await connection.execute(
        select(func.pg_advisory_xact_lock(cast(SITUATION_KEY, Integer), func.hashtext(event_id)))
    )
    for problem_id, grade in sorted(severities.items()):
        await connection.execute(
            update(SituationProblem)
            .where(SituationProblem.event_id == event_id, SituationProblem.problem_id == problem_id)
            .values(agent_severity=grade, agent_decision_id=decision_id)
        )


class _Gate:
    """Cel mult o evaluare pe eveniment deodată, în acest proces, împărțită între cei care așteaptă.

    Cine vine cât nu rulează nimic pornește o evaluare. Cine vine cât rulează una așteaptă, fără
    nicio conexiune, următoarea; toți cei care așteaptă când se termină cea de acum o împart pe
    aceeași, pornită abia atunci, deci citită după ce au sosit toți. O eroare ajunge la toți cei
    care împart evaluarea, iar poarta se eliberează oricum. Cine renunță (anulare) nu oprește
    evaluarea pentru ceilalți.
    """

    def __init__(self) -> None:
        self.running: dict[tuple, asyncio.Future] = {}
        self.waiting: dict[tuple, asyncio.Future] = {}

    async def run(
        self, key: tuple, evaluation: Callable[[], Awaitable[schemas.Situation]]
    ) -> schemas.Situation:
        if key not in self.running:
            shared = self._start(key, evaluation)
        elif (shared := self.waiting.get(key)) is None:
            shared = self.waiting[key] = asyncio.get_running_loop().create_future()
        return await asyncio.shield(shared)

    def _start(
        self, key: tuple, evaluation: Callable[[], Awaitable[schemas.Situation]]
    ) -> asyncio.Future:
        task = asyncio.ensure_future(evaluation())
        self.running[key] = task
        task.add_done_callback(lambda done: self._finished(key, done, evaluation))
        return task

    def _finished(
        self, key: tuple, done: asyncio.Future,
        evaluation: Callable[[], Awaitable[schemas.Situation]],
    ) -> None:  # fmt: skip
        del self.running[key]
        if not done.cancelled():
            # Citită aici, ca asyncio să nu o raporteze ca nevăzută când nu mai așteaptă nimeni.
            done.exception()
        waiting = self.waiting.pop(key, None)
        if waiting is not None:
            self._start(key, evaluation).add_done_callback(
                lambda finished: _pass_on(finished, waiting)
            )


def _pass_on(finished: asyncio.Future, waiting: asyncio.Future) -> None:
    if waiting.done():
        return
    if finished.cancelled():
        waiting.cancel()
    elif (error := finished.exception()) is not None:
        waiting.set_exception(error)
    else:
        waiting.set_result(finished.result())


_gate = _Gate()


async def evaluate(engine: AsyncEngine, event_id: str) -> schemas.Situation:
    """Problemele de acum, cu „văzută prima oară”; o cheamă ruta, agentul și MCP.

    Trece prin poarta evenimentului (`_Gate`): o singură evaluare pe eveniment deodată.
    """
    key = (id(engine), id(asyncio.get_running_loop()), event_id)
    return await _gate.run(key, lambda: _evaluate(engine, event_id))


async def _evaluate(engine: AsyncEngine, event_id: str) -> schemas.Situation:
    async with engine.begin() as connection:
        # Înaintea oricărei citiri: o golire a serii nu poate trece printre citire și scriere.
        await evening_lock.writing(connection)
        await figures.require_event(connection, event_id)
        clock = await event_clock.current(connection)
        inputs = await load(engine, connection, event_id, clock)
        found = detect(inputs)
        first_seen = await remember(connection, event_id, found, clock.now)
    return schemas.Situation(
        event_id=event_id,
        as_of=clock.now,
        simulated=simulated(inputs),
        problems=ordered(finding.problem(first_seen[finding.id]) for finding in found),
    )
