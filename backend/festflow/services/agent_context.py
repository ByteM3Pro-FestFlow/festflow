"""Contextul agentului de operațiuni: tot ce citește modelul despre festival, construit de cod.

**Regula de confidențialitate, înaintea oricărei alte reguli.** Modelul nu primește niciodată o
cifră despre vizitatori dintr-un grup de 1–9 telefoane, nimic despre o persoană, niciun id de
telefon și nicio coordonată. Aici se aplică încă o dată, chiar dacă un serviciu ar greși: o
`Estimate` cu `hidden: false`, dar cu `devices` între 1 și 9 sau cu `people` între 1 și 9, și un
`Count` cu `value` între 1 și 9 se arată ca `{"hidden": true}`, fără cheie, fără număr și fără
`Fact`. Zero rămâne zero. O cifră în oameni venită greșit ca `value` (unitatea `people`, nu
`estimate`) se ascunde la fel, în secțiuni, în dovezi, în `recent_decisions[].outcome` și în
`outcome_figures`; capacitatea unei zone (`zone.capacity`) este o setare, nu un grup. Când o
cifră despre vizitatori a unui loc este ascunsă, gradul de ocupare al aceluiași loc
(`zone.occupancy_ratio`) se ascunde și el, peste tot: raportul înmulțit cu capacitatea ar da
oamenii înapoi. Cifrele despre angajați (culoare, oameni la un post, angajați la un incident),
cozile măsurate la porți și la standuri și celelalte cifre ale tabloului operațional sunt date
operaționale, nu grupuri de vizitatori, și pot fi mici.

Regulile (proiectul buclei, secțiunea 3):

- Modulul nu cheamă niciun model și nu calculează nicio cifră nouă: doar așază ce dau serviciile
  (`clock`, `operations.latest`, `gate_staffing`, ocuparea din `figures`, cozile, programul din
  `content`, sosirile și prognoza din `forecast`, `data_quality`, `situation.evaluate`,
  `agent_state.policy_texts`, `guardrails.limits()` și `decisions.recent`). Singurele socoteli
  sunt durate față de ceasul evenimentului (secunde până la termen, de la deschiderea unui
  incident, până la vârf, minute de la o problemă sau o decizie), ca în `situation.py`.
- Documentul (`Context.document`) are chei în engleză și textele în română, așa cum le dau
  serviciile. Secțiunile: `clock`, `programme`, `gates`, `zones`, `problems`, `incidents`,
  `stands`, `forecast`, `staff`, `limits`, `policies`, `recent_decisions`, `data` și, doar când
  lipsește ceva, `truncated`.
- Fiecare cifră apare ca `{"v": <număr>, "k": "<cheie>"}`, iar cheia este în `Context.facts`, cu
  dovada ei (`schemas.Evidence`: metrica, eticheta, unitatea, locul, valoarea sau estimarea,
  sursa, momentul). O cifră ascunsă apare ca `{"hidden": true}`; cheia ei stă doar în
  `Context.hidden`, ca rezultatul unei decizii să o poată păstra ascunsă. O cifră care lipsește
  (de exemplu un rând de la `gate_staffing` fără tablou la zi) lipsește și aici: nu devine 0.
- Excepțiile, numere care nu sunt cifre de citat: ceasul (`clock.speed`), limitele (`limits`),
  capacitățile (`zones[].capacity`), setările dispecerului (`staff.dispatcher`) și, fiindcă
  contractul nu are o sursă (`EvidenceSource`) pentru ele, gravitatea și vechimea unei probleme
  (`problems[].severity`, `problems[].minutes`), vechimea unei decizii
  (`recent_decisions[].minutes_ago`), cifrele de dinainte și de după din rezultatul unei decizii
  (`recent_decisions[].outcome[].before`, `recent_decisions[].outcome[].after`: istorie, nu
  starea de acum) și câte au rămas pe dinafară (`truncated`).
- Cheia unei cifre este `<metrică>@<fel>:<id>` (`gate.gap@gate:poarta-vest`) sau doar
  `<metrică>` când cifra nu are loc (`arrivals.next_15m`). O face o singură funcție,
  `fact_key(metric, place)`, folosită și la construire, și la rezultatul unei decizii. Un rol
  de angajat nu este un loc (`Place`), deci rolul intră în metrică: `staff.medical.free`,
  `post.gate.present@gate:poarta-vest`.
- Etichetele sunt în `LABELS`, care le ia pe cele din `situation.LABELS` pentru metricile comune.
- Nimic pe telefon, pe persoană sau pe angajat: fără id-uri de oameni, fără poziții, fără
  evenimente brute. Un loc apare ca `<fel>:<id>` (`zone:arena`), fără coordonate.
- Scorul simulatorului (`score`) nu intră niciodată în document. Textele libere ale tabloului
  (`label`, incidentul `text`) intră așa cum sunt: sunt date, iar promptul de sistem o spune.
- Dovezile unei probleme primesc locul problemei (`situation` nu îl pune pe fiecare dovadă), ca
  cheia lor să fie aceeași cu a cifrei din secțiunea ei. O dovadă care are deja cifra într-o
  secțiune nu se repetă; una care nu are (capacitatea zonei, senzorii tăcuți, coada unui stand
  din afara listei) apare în `problems[].evidence` ca cifră și devine `Fact`. Aceeași cheie are
  o singură valoare în document: dacă două citiri dau valori
  diferite, câștigă secțiunea, citită direct din serviciul ei. Secțiunile și problemele se citesc
  în momente puțin diferite, pe un ceas care merge (`situation.evaluate` citește din nou
  serviciile), deci o astfel de ciocnire se poate întâmpla; atunci câștigă secțiunea. Două
  posturi în același loc nu pot exista: tabloul care le are este respins (`duplicate_places`).
  O problemă cu o cifră despre vizitatori care ar trebui ascunsă își pierde și textul
  (`summary`) și toate cifrele în oameni sau rapoarte.
- Dacă vreo poartă ar avea `arriving_15m` ascuns, se ascunde la toate porțile, ca în
  `gate_staffing` (R5): altfel cea ascunsă s-ar afla prin scădere.
- Ordinea este fixă: porțile după id, zonele în ordinea hărții, problemele ca la `situation`,
  incidentele după `opened_at` și id, standurile după așteptare (cele fără cifre la urmă),
  posturile după gravitate, deciziile cele mai noi primele. `render` sortează cheile, deci
  aceleași intrări dau aceiași octeți.
- Mărimea: ținta este sub 6 kB pentru seara demo, plafonul este 12 kB. Se arată cel mult 15
  posturi, 5 standuri și 5 decizii; peste plafon se scot, pe rând, posturile cu gravitatea cea
  mai mică, apoi standurile cu așteptarea cea mai mică, apoi deciziile cele mai vechi, până
  încape. `truncated` spune câte au rămas pe dinafară din fiecare. Problemele și incidentele nu
  se scot niciodată: dacă după toate tăieturile documentul tot trece de plafon, `truncated` are
  `"over_cap": true` și jurnalul primește un singur WARNING, doar cu numărul de octeți.
- `BETTER` spune în ce direcție este mai bine pentru metricile pe care rezultatul unei decizii
  le compară; o metrică din afara tabelului nu are `better`.
"""

import json
import logging
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import schemas
from festflow.services import agent_state, content, data_quality, estimates, figures, forecast
from festflow.services import clock as event_clock
from festflow.services import gate_staffing, guardrails, operations, queues, situation
from festflow.services.clock import Clock
from festflow.services.operations import Picture

logger = logging.getLogger(__name__)

MIN_GROUP = estimates.MIN_GROUP
MAX_POSTS = 15
MAX_STANDS = 5
MAX_DECISIONS = 5
TARGET_BYTES = 6000
MAX_BYTES = 12000
PLACE_NAME_LENGTH = 80
ENDED_INCIDENTS = frozenset({"resolved", "failed"})
ROLES: tuple[schemas.StaffRole, ...] = ("gate", "security", "medical")
# Într-o problemă cu o estimare ascunsă, cifrele cu aceste unități se ascund și ele.
VISITOR_UNITS = frozenset({"people", "ratio"})
# Cifre cu unitatea `people` care sunt setări, nu grupuri de vizitatori: nu se ascund.
PEOPLE_SETTINGS = frozenset({"zone.capacity"})
HIDDEN = {"hidden": True}
HIDDEN_SUMMARY = "Prea puțini: cifrele de vizitatori ale acestei probleme sunt ascunse."

RecentDecisions = Callable[[AsyncConnection, str, int], Awaitable[list[schemas.Decision]]]


def _role_labels() -> dict[str, tuple[str, schemas.MetricUnit]]:
    labels: dict[str, tuple[str, schemas.MetricUnit]] = {}
    for role in ROLES:
        word = guardrails.ROLE_WORDS[role][1]
        labels[f"staff.{role}.total"] = (f"Angajați {word} în total", "staff")
        labels[f"staff.{role}.free"] = (f"Angajați {word} liberi", "staff")
        labels[f"staff.{role}.pinned"] = (f"Angajați {word} fixați", "staff")
        labels[f"post.{role}.present"] = (f"Angajați {word} la post", "staff")
        labels[f"post.{role}.en_route"] = (f"Angajați {word} pe drum spre post", "staff")
    return labels


# Eticheta și unitatea fiecărei metrici; cele comune vin din `situation.LABELS`.
LABELS: dict[str, tuple[str, schemas.MetricUnit]] = {
    **situation.LABELS,
    "gate.queue": ("Coadă la poartă", "count"),
    "gate.lanes": ("Culoare deschise", "lanes"),
    "gate.base_lanes": ("Culoare de bază", "lanes"),
    "gate.entries_5m": ("Intrări în ultimele 5 minute", "count"),
    "gate.lanes_needed": ("Culoare necesare", "lanes"),
    "gate.staff_en_route": ("Angajați pe drum spre poartă", "staff"),
    "incident.seconds_open": ("Timp de la deschiderea incidentului", "seconds"),
    "stand.servers": ("Puncte de servire", "count"),
    "arrivals.next_15m": ("Sosiri în următoarele 15 minute", "people"),
    "arrivals.next_30m": ("Sosiri în următoarele 30 de minute", "people"),
    "arrivals.next_60m": ("Sosiri în următoarele 60 de minute", "people"),
    "post.required": ("Angajați ceruți la post", "staff"),
    "post.present": ("Angajați la post", "staff"),
    "post.en_route": ("Angajați pe drum spre post", "staff"),
    "post.pinned": ("Angajați fixați la post", "staff"),
    "post.shortfall": ("Angajați lipsă la post", "staff"),
    "sample.active_phones": ("Telefoane active", "count"),
    "sample.phones_inside": ("Telefoane în incintă", "count"),
    **_role_labels(),
}
# Rapoartele unui loc (gradul de ocupare): ascunse odată cu cifrele de vizitatori ale locului.
RATIO_METRICS = tuple(sorted(metric for metric, (_, unit) in LABELS.items() if unit == "ratio"))

# În ce direcție este mai bine (proiectul, secțiunea 3.2).
BETTER: dict[str, Literal["lower", "higher"]] = {
    "gate.queue": "lower",
    "gate.wait_seconds": "lower",
    "gate.gap": "lower",
    "stand.waiting": "lower",
    "stand.wait_seconds": "lower",
    "post.shortfall": "lower",
    "zone.occupancy_ratio": "lower",
    "incident.seconds_open": "lower",
    "incident.responding": "higher",
    "incident.present": "higher",
    "gate.staff_present": "higher",
}


@dataclass(frozen=True)
class Fact:
    key: str  # „<metrică>@<fel>:<id>” sau „<metrică>” când cifra nu are loc
    evidence: schemas.Evidence


@dataclass(frozen=True)
class Context:
    as_of: datetime  # ceasul evenimentului
    run_id: str | None
    picture_as_of: datetime | None
    document: dict  # ce citește modelul; se poate scrie ca JSON
    facts: dict[str, Fact]  # fiecare cifră din `document`, după cheie
    problems: list[schemas.Problem]
    incidents: list[schemas.Incident]
    # Cheile cifrelor care există, dar sunt ascunse acum (fără `Fact`).
    hidden: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Inputs:
    """Ce citește `build` din servicii, o dată; restul modulului lucrează doar cu ele."""

    clock: Clock
    picture: Picture | None
    lineup: schemas.Lineup
    gate_staffing: schemas.GateStaffing
    occupancy: schemas.Occupancy
    situation: schemas.Situation
    queues: schemas.Queues
    arrivals: schemas.Arrivals
    forecast: schemas.Forecast
    data_quality: schemas.DataQuality
    limits: guardrails.Limits
    policies: list[str]
    decisions: list[schemas.Decision] = field(default_factory=list)


# --- Chei, cifre, ascundere ---


def fact_key(metric: str, place: schemas.Place | schemas.PlaceRef | None) -> str:
    """Cheia unei cifre: aceeași la construire și la rezultatul unei decizii."""
    return metric if place is None else f"{metric}@{place.kind}:{place.id}"


def place_text(place: schemas.Place | schemas.PlaceRef) -> str:
    return f"{place.kind}:{place.id}"


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clip(name: str | None) -> str | None:
    if name is None or len(name) <= PLACE_NAME_LENGTH:
        return name
    return name[: PLACE_NAME_LENGTH - 1] + "…"


def _place(kind: schemas.PlaceKind, id: str, name: str | None = None) -> schemas.Place:
    return schemas.Place.of(kind=kind, id=id, name=_clip(name))


def _small(number: int) -> bool:
    return 0 < number < MIN_GROUP


def visible_people(figure: schemas.Estimate) -> int | None:
    """Oamenii unei estimări, sau `None` dacă trebuie ascunsă (orice grup de 1–9)."""
    if figure.hidden or figure.people is None:
        return None
    if figure.devices is not None and _small(figure.devices):
        return None
    if _small(figure.people):
        return None
    return figure.people


def visible_count(figure: schemas.Count) -> int | None:
    if figure.hidden or figure.value is None or _small(figure.value):
        return None
    return figure.value


def safe_estimate(figure: schemas.Estimate) -> schemas.Estimate:
    people = visible_people(figure)
    if people is None:
        return schemas.Estimate(hidden=True)
    return schemas.Estimate.of(hidden=False, people=people, devices=figure.devices)


def small_people(metric: str, unit: str | None, value: float) -> bool:
    """O cifră în oameni dată ca `value` (nu ca `estimate`) care trebuie ascunsă: 1–9."""
    return unit == "people" and metric not in PEOPLE_SETTINGS and _small(value)


def hidden_visitors(item: schemas.Evidence) -> bool:
    """Dovada este o cifră despre vizitatori care trebuie ascunsă (estimare sau `value`)."""
    if item.estimate is not None:
        return visible_people(item.estimate) is None
    return item.value is not None and small_people(item.metric, item.unit, item.value)


def is_ratio(metric: str, unit: str | None) -> bool:
    return unit == "ratio" or metric in RATIO_METRICS


def _where(key: str) -> str | None:
    """Locul din cheie (`zone:arena`), sau `None` pentru o cifră fără loc."""
    return key.partition("@")[2] or None


def _number(value: float) -> int | float:
    """O valoare întreagă păstrată ca `float` (`3.0`) se arată ca întreg."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _seconds(later: datetime, earlier: datetime) -> int:
    return int((later - earlier).total_seconds())


def _minutes(now: datetime, since: datetime) -> int:
    return max(0, _seconds(now, since) // 60)


class Sheet:
    """Strânge cifrele documentului: fiecare cheie o singură dată, cu o singură valoare."""

    def __init__(self) -> None:
        self.facts: dict[str, Fact] = {}
        self.shown: dict[str, int | float] = {}
        self.hidden: set[str] = set()
        # Locurile (`zone:arena`) cu o cifră despre vizitatori ascunsă.
        self.tainted: set[str] = set()

    def _register(self, key: str, evidence: schemas.Evidence, shown: int | float) -> dict:
        if key not in self.shown:
            self.facts[key] = Fact(key, evidence)
            self.shown[key] = shown
        return {"v": self.shown[key], "k": key}

    def _hide(self, key: str, *, visitors: bool = False) -> dict:
        """Ascunde cheia; pentru o cifră despre vizitatori, și rapoartele locului ei."""
        if key not in self.facts:
            self.hidden.add(key)
            if visitors and (where := _where(key)) is not None:
                self.tainted.add(where)
                kind = where.partition(":")[0]
                for metric in RATIO_METRICS:
                    ratio = f"{metric}@{where}"
                    if metric.partition(".")[0] == kind and ratio not in self.facts:
                        self.hidden.add(ratio)
        return dict(HIDDEN)

    def masked(self, metric: str, unit: str | None, place: schemas.Place | None) -> bool:
        """Cheia este ascunsă, sau este un raport al unui loc cu cifrele de vizitatori ascunse.

        O cifră deja arătată rămâne cum este: aceeași cheie are o singură valoare în document.
        """
        key = fact_key(metric, place)
        if key in self.facts:
            return False
        if key in self.hidden:
            return True
        return place is not None and is_ratio(metric, unit) and place_text(place) in self.tainted

    def value(
        self,
        metric: str,
        place: schemas.Place | None,
        amount: int | float,
        source: schemas.EvidenceSource,
        as_of: datetime,
    ) -> dict:
        """O cifră operațională (angajați, culoare, cozi, secunde)."""
        key = fact_key(metric, place)
        label, unit = LABELS[metric]
        if self.masked(metric, unit, place):
            return self._hide(key)
        if small_people(metric, unit, amount):
            return self._hide(key, visitors=True)
        evidence = schemas.Evidence.of(
            metric=metric, label=label, unit=unit, place=place, value=amount, source=source,
            as_of=as_of,
        )  # fmt: skip
        return self._register(key, evidence, _number(amount))

    def estimate(
        self,
        metric: str,
        place: schemas.Place | None,
        figure: schemas.Estimate,
        source: schemas.EvidenceSource,
        as_of: datetime,
    ) -> dict:
        """O cifră despre vizitatori: oamenii, sau `{"hidden": true}` fără cheie și fără `Fact`."""
        key = fact_key(metric, place)
        people = visible_people(figure)
        if people is None or key in self.hidden:
            return self._hide(key, visitors=True)
        label, unit = LABELS[metric]
        evidence = schemas.Evidence.of(
            metric=metric, label=label, unit=unit, place=place, estimate=safe_estimate(figure),
            source=source, as_of=as_of,
        )  # fmt: skip
        return self._register(key, evidence, people)

    def count(
        self, metric: str, figure: schemas.Count, source: schemas.EvidenceSource, as_of: datetime
    ) -> dict:
        """Un număr de telefoane: ca o estimare, ascuns sub 10."""
        key = fact_key(metric, None)
        amount = visible_count(figure)
        if amount is None or key in self.hidden:
            return self._hide(key)
        return self.value(metric, None, amount, source, as_of)

    def reference(self, item: schemas.Evidence, hide_visitors: bool) -> dict | str:
        """O dovadă a unei probleme: cheia, dacă o secțiune are cifra, altfel cifra însăși."""
        key = fact_key(item.metric, item.place)
        masked = self.masked(item.metric, item.unit, item.place)
        if masked or (hide_visitors and item.unit in VISITOR_UNITS):
            return self._hide(key)
        if key in self.shown:
            return key
        if hidden_visitors(item):
            return self._hide(key, visitors=True)
        if item.estimate is not None:
            safe = item.model_copy(update={"estimate": safe_estimate(item.estimate)})
            return self._register(key, safe, visible_people(item.estimate))
        if item.value is None:
            return self._hide(key)
        return self._register(key, item, _number(item.value))


# --- Secțiunile, câte o funcție pură ---


def clock_section(clock: Clock) -> dict:
    described = event_clock.describe(clock)
    return {
        "now": stamp(clock.now),
        "simulated": clock.simulated,
        "speed": _number(described.speed),
        "running": described.running,
    }


def programme_section(lineup: schemas.Lineup, now: datetime) -> dict:
    """Pe fiecare scenă: ce cântă acum și ce urmează; cel mult două intrări pe scenă."""
    stages: dict[str, dict] = {}
    ordered = sorted(
        lineup.performances, key=lambda show: (show.starts_at, show.performance_id)
    )
    for show in ordered:
        stage = stages.setdefault(show.stage_zone_id, {})
        if show.stage_name and "name" not in stage:
            stage["name"] = show.stage_name
        if show.starts_at <= now < show.ends_at and "now" not in stage:
            stage["now"] = {"artist": show.artist.name, "ends_at": stamp(show.ends_at)}
        elif show.starts_at > now and "next" not in stage:
            stage["next"] = {"artist": show.artist.name, "starts_at": stamp(show.starts_at)}
    return {
        stage_id: stage for stage_id, stage in stages.items() if "now" in stage or "next" in stage
    }


GATE_VALUES = ("queue", "wait_seconds", "lanes", "base_lanes", "entries_5m")
GATE_NEEDS = ("lanes_needed", "staff_needed", "staff_present", "staff_en_route", "gap")


def gates_section(sheet: Sheet, staffing: schemas.GateStaffing) -> list[dict]:
    """Un rând pe poartă, din `gate_staffing`; ce lipsește din rând lipsește și aici."""
    as_of = staffing.as_of
    # Ca R5 din `gate_staffing`: una ascunsă le ascunde pe toate.
    arrivals_shown = all(
        row.arriving_15m is None or visible_people(row.arriving_15m) is not None
        for row in staffing.gates
    )
    rows = []
    for row in sorted(staffing.gates, key=lambda row: row.gate_id):
        place = _place("gate", row.gate_id, row.name)
        entry: dict[str, Any] = {"id": row.gate_id}
        if row.name is not None:
            entry["name"] = row.name
        if row.open is not None:
            entry["open"] = row.open
        for name in GATE_VALUES:
            if (amount := getattr(row, name)) is not None:
                entry[name] = sheet.value(f"gate.{name}", place, amount, "gate_staffing", as_of)
        if row.arriving_15m is not None:
            arriving = row.arriving_15m if arrivals_shown else schemas.Estimate(hidden=True)
            entry["arriving_15m"] = sheet.estimate(
                "gate.arriving_15m", place, arriving, "gate_staffing", as_of
            )
        for name in GATE_NEEDS:
            if (amount := getattr(row, name)) is not None:
                entry[name] = sheet.value(f"gate.{name}", place, amount, "gate_staffing", as_of)
        rows.append(entry)
    return rows


def zones_section(
    sheet: Sheet, occupancy: schemas.Occupancy, picture: Picture | None
) -> list[dict]:
    """Zonele în ordinea hărții: oamenii (estimare), capacitatea, gradul de ocupare, închiderea."""
    closed = set(picture.body.closed_zone_ids or []) if picture is not None else None
    rows = []
    for zone in occupancy.zones:
        place = _place("zone", zone.zone_id, zone.name)
        people = sheet.estimate(
            "zone.occupancy", place, zone.people.total, "occupancy", occupancy.as_of
        )
        entry: dict[str, Any] = {"id": zone.zone_id, "name": zone.name, "people": people}
        if zone.capacity is not None:
            entry["capacity"] = zone.capacity
        # Gradul de ocupare spune oamenii (raport × capacitate): doar lângă o cifră care se vede.
        if zone.load is not None and "v" in people:
            entry["ratio"] = sheet.value(
                "zone.occupancy_ratio", place, zone.load, "occupancy", occupancy.as_of
            )
        if closed is not None:
            entry["closed"] = zone.zone_id in closed
        rows.append(entry)
    return rows


def problem_evidence(problem: schemas.Problem) -> list[schemas.Evidence]:
    """Dovezile problemei, cu locul problemei pe fiecare (ca la cifrele din secțiuni)."""
    if problem.place is None:
        return list(problem.evidence)
    return [
        item if item.place is not None else item.model_copy(update={"place": problem.place})
        for item in problem.evidence
    ]


def problems_section(
    sheet: Sheet, problems: Sequence[schemas.Problem], now: datetime
) -> list[dict]:
    """Problemele de la `situation.evaluate`, în ordinea lor; după celelalte secțiuni."""
    # Întâi tot ce trebuie ascuns, din toate problemele: o problemă care vine mai devreme în
    # listă nu poate arăta raportul unui loc ale cărui cifre de vizitatori le ascunde una de după.
    for problem in problems:
        for item in problem_evidence(problem):
            if hidden_visitors(item):
                sheet._hide(fact_key(item.metric, item.place), visitors=True)
    rows = []
    for problem in problems:
        evidence = problem_evidence(problem)
        tainted = any(
            hidden_visitors(item) or sheet.masked(item.metric, item.unit, item.place)
            for item in evidence
        )
        entry: dict[str, Any] = {
            "id": problem.id,
            "kind": problem.kind,
            "severity": problem.severity,
            "minutes": _minutes(now, problem.first_seen_at),
            "summary": HIDDEN_SUMMARY if tainted else problem.summary,
        }
        if problem.place is not None:
            entry["place"] = place_text(problem.place)
        # Doar dovezile fără cifră într-o secțiune; celelalte sunt deja acolo, cu cheia lor.
        own = [sheet.reference(item, tainted) for item in evidence]
        if own := [item for item in own if isinstance(item, dict) and "k" in item]:
            entry["evidence"] = own
        rows.append(entry)
    return rows


def active_incidents(picture: Picture | None) -> list[schemas.Incident]:
    """Incidentele care nu s-au încheiat, după `opened_at` și numărul din id."""
    if picture is None:
        return []
    return sorted(
        (incident for incident in picture.body.incidents if incident.state not in ENDED_INCIDENTS),
        key=lambda incident: (incident.opened_at, int(incident.id.removeprefix("incident-"))),
    )


def incidents_section(sheet: Sheet, picture: Picture | None, now: datetime) -> list[dict]:
    rows = []
    for incident in active_incidents(picture):
        place = _place("incident", incident.id, incident.label)
        as_of = picture.as_of
        entry: dict[str, Any] = {
            "id": incident.id,
            "kind": incident.kind,
            "state": incident.state,
            "label": incident.label,
        }
        if incident.place is not None:
            entry["place"] = place_text(incident.place)
        if incident.text is not None:
            entry["text"] = incident.text
        for name in ("required", "responding", "present"):
            amount = getattr(incident, name)
            entry[name] = sheet.value(f"incident.{name}", place, amount, "operations", as_of)
        entry["seconds_open"] = sheet.value(
            "incident.seconds_open", place, max(0, _seconds(now, incident.opened_at)),
            "operations", now,
        )  # fmt: skip
        if incident.deadline_at is not None:
            entry["seconds_to_deadline"] = sheet.value(
                "incident.seconds_to_deadline", place, _seconds(incident.deadline_at, now),
                "operations", now,
            )  # fmt: skip
        rows.append(entry)
    return rows


def ranked_stands(
    picture: Picture | None, answer: schemas.Queues
) -> list[tuple[schemas.StandOperations, schemas.PoiQueue | None]]:
    """Standurile tabloului cu coada lor, cea mai lungă așteptare prima."""
    if picture is None:
        return []
    by_poi = {queue.poi_id: queue for queue in answer.queues}

    def order(pair: tuple[schemas.StandOperations, schemas.PoiQueue | None]) -> tuple:
        stand, queue = pair
        fresh = queue is not None and queue.status == "ok"
        wait = queue.wait_seconds if fresh and queue.wait_seconds is not None else -1
        return (-wait, -(queue.waiting if fresh else -1), stand.poi_id)

    pairs = [(stand, by_poi.get(stand.poi_id)) for stand in picture.body.stands or []]
    return sorted(pairs, key=order)


def stands_section(
    sheet: Sheet,
    picture: Picture | None,
    answer: schemas.Queues,
    limit: int = MAX_STANDS,
) -> list[dict]:
    rows = []
    points = queues.points()
    for stand, queue in ranked_stands(picture, answer)[:limit]:
        point = points.get(stand.poi_id, {})
        name = queue.name if queue is not None else point.get("name")
        zone_id = queue.zone_id if queue is not None else point.get("zone_id")
        place = _place("poi", stand.poi_id, name)
        entry: dict[str, Any] = {"id": stand.poi_id, "open": stand.open}
        if name is not None:
            entry["name"] = name
        if zone_id is not None:
            entry["zone"] = zone_id
        entry["servers"] = sheet.value(
            "stand.servers", place, stand.servers, "operations", picture.as_of
        )
        if queue is not None and queue.status == "ok":
            entry["waiting"] = sheet.value(
                "stand.waiting", place, queue.waiting, "queues", answer.as_of
            )
            if queue.wait_seconds is not None:
                entry["wait_seconds"] = sheet.value(
                    "stand.wait_seconds", place, queue.wait_seconds, "queues", answer.as_of
                )
        elif queue is not None:
            # Ultima citire este veche: cifrele ei nu spun nimic despre acum.
            entry["queue_stale"] = True
        rows.append(entry)
    return rows


def forecast_section(
    sheet: Sheet, arrivals: schemas.Arrivals, prognosis: schemas.Forecast
) -> dict:
    """Sosirile incintei în 15, 30 și 60 de minute și vârful următor al curbei corectate."""
    section: dict[str, Any] = {
        f"next_{minutes}m": sheet.estimate(
            f"arrivals.next_{minutes}m", None, getattr(arrivals, f"next_{minutes}m"),
            "arrivals", arrivals.as_of,
        )  # fmt: skip
        for minutes in (15, 30, 60)
    }
    peak = prognosis.peak.corrected
    if peak.ends_at > prognosis.as_of:
        entry: dict[str, Any] = {
            "people": sheet.estimate(
                "forecast.peak", None, peak.people, "forecast", prognosis.as_of
            )
        }
        seconds = _seconds(peak.starts_at, prognosis.as_of)
        if seconds > 0:
            entry["seconds_to_peak"] = sheet.value(
                "forecast.seconds_to_peak", None, seconds, "forecast", prognosis.as_of
            )
        else:
            entry["ongoing"] = True
        section["peak"] = entry
    return section


def ranked_posts(picture: Picture | None) -> list[schemas.PostStaffing]:
    if picture is None:
        return []
    return sorted(
        picture.body.posts,
        key=lambda post: (-post.severity, post.place.kind, post.place.id),
    )


def _post(sheet: Sheet, post: schemas.PostStaffing, as_of: datetime) -> dict:
    place = post.place
    entry: dict[str, Any] = {"place": place_text(place)}
    if post.label is not None:
        entry["label"] = post.label
    elif place.name is not None:
        entry["name"] = place.name
    for name in ("required", "present", "en_route", "pinned", "shortfall"):
        entry[name] = sheet.value(f"post.{name}", place, getattr(post, name), "operations", as_of)
    roles = {}
    for item in post.staff:
        roles.setdefault(item.role, item)
    if len(roles) == 1 and all(
        (item.present, item.en_route) == (post.present, post.en_route) for item in roles.values()
    ):
        entry["roles"] = list(roles)
    elif roles:
        entry["by_role"] = {
            role: {
                "present": sheet.value(f"post.{role}.present", place, item.present, "operations", as_of),
                "en_route": sheet.value(f"post.{role}.en_route", place, item.en_route, "operations", as_of),
            }  # fmt: skip
            for role, item in sorted(roles.items())
        }
    return entry


def staff_section(sheet: Sheet, picture: Picture | None, limit: int = MAX_POSTS) -> dict:
    """Angajații pe roluri, posturile după gravitate, setările dispecerului, aleile închise."""
    if picture is None:
        return {}
    body, as_of = picture.body, picture.as_of
    pool = {}
    for item in sorted(body.staff_pool, key=lambda item: ROLES.index(item.role)):
        pool[item.role] = {
            name: sheet.value(f"staff.{item.role}.{name}", None, getattr(item, name), "operations", as_of)
            for name in ("total", "free", "pinned")
        }  # fmt: skip
    return {
        "pool": pool,
        "posts": [_post(sheet, post, as_of) for post in ranked_posts(picture)[:limit]],
        # Fără `null`: un câmp lipsă lipsește și aici.
        "dispatcher": body.dispatcher.model_dump(mode="json", exclude_none=True),
        "closed_path_ids": sorted(body.closed_path_ids or []),
    }


def limits_section(limits: guardrails.Limits) -> dict:
    """Limitele din cod, ca numere simple."""
    section: dict[str, Any] = {}
    for item in fields(limits):
        value = getattr(limits, item.name)
        section[item.name] = dict(sorted(value.items())) if isinstance(value, Mapping) else value
    return section


def policies_section(policies: Sequence[str]) -> list[str]:
    return list(policies)


def _outcome_value(
    figure: schemas.OutcomeFigure, side: Literal["before", "after"], tainted: Collection[str]
) -> Any:
    """O parte a cifrei din rezultat: numărul, `{"hidden": true}` sau `None` dacă lipsește.

    `tainted` sunt locurile care au, de aceeași parte, o cifră despre vizitatori ascunsă.
    """
    value, estimate = getattr(figure, side), getattr(figure, f"{side}_estimate")
    if value is not None:
        if small_people(figure.metric, figure.unit, value):
            return dict(HIDDEN)
        if (
            figure.place is not None
            and is_ratio(figure.metric, figure.unit)
            and place_text(figure.place) in tainted
        ):
            return dict(HIDDEN)
        return _number(value)
    if estimate is not None:
        people = visible_people(estimate)
        return dict(HIDDEN) if people is None else people
    return None


def _outcome_tainted(
    figures: Sequence[schemas.OutcomeFigure], side: Literal["before", "after"]
) -> set[str]:
    """Locurile cu o cifră despre vizitatori ascunsă de o parte a rezultatului."""
    return {
        place_text(figure.place)
        for figure in figures
        if figure.place is not None
        and not is_ratio(figure.metric, figure.unit)
        and _outcome_value(figure, side, ()) == HIDDEN
    }


def decisions_section(
    decisions: Sequence[schemas.Decision], now: datetime, limit: int = MAX_DECISIONS
) -> list[dict]:
    """Ultimele decizii, cele mai noi primele: ce au făcut și ce a ieșit."""
    rows = []
    for decision in list(decisions)[:limit]:
        entry: dict[str, Any] = {
            "minutes_ago": _minutes(now, decision.decided_at),
            "kind": decision.kind,
            "summary": decision.summary,
        }
        if decision.actions:
            entry["actions"] = [
                {"summary": item.summary, "status": item.status}
                | ({"refusal": item.refusal.code} if item.refusal is not None else {})
                for item in decision.actions
            ]
        if decision.outcome is not None and decision.outcome.figures:
            outcome = []
            figures = decision.outcome.figures
            before_tainted = _outcome_tainted(figures, "before")
            after_tainted = _outcome_tainted(figures, "after")
            for figure in figures:
                row: dict[str, Any] = {"label": figure.label}
                if figure.place is not None:
                    row["place"] = place_text(figure.place)
                before = _outcome_value(figure, "before", before_tainted)
                after = _outcome_value(figure, "after", after_tainted)
                if before is not None:
                    row["before"] = before
                if after is not None:
                    row["after"] = after
                outcome.append(row)
            entry["outcome"] = outcome
        rows.append(entry)
    return rows


def data_section(
    sheet: Sheet, picture: Picture | None, quality: schemas.DataQuality, now: datetime
) -> dict:
    """Cât de proaspete sunt datele și dacă cifrele de vizitatori au reper de la senzori."""
    section: dict[str, Any] = {"operations_fresh": picture is not None and picture.fresh}
    if picture is not None:
        section["operations_age_seconds"] = sheet.value(
            "operations.age_seconds", None, picture.age_seconds, "operations", now
        )
    if quality.freshness_seconds is not None:
        section["location_freshness_seconds"] = sheet.value(
            "location.freshness_seconds", None, quality.freshness_seconds, "data_quality",
            quality.as_of,
        )  # fmt: skip
    section["active_phones"] = sheet.count(
        "sample.active_phones", quality.sample.active_devices, "data_quality", quality.as_of
    )
    section["phones_inside"] = sheet.count(
        "sample.phones_inside", quality.sample.devices_inside, "data_quality", quality.as_of
    )
    section["scaling"] = {factor.audience: factor.basis for factor in quality.scaling}
    return section


# --- Documentul întreg ---


def _document(inputs: Inputs, posts: int, stands: int, decisions: int) -> tuple[dict, Sheet]:
    sheet = Sheet()
    now, picture = inputs.clock.now, inputs.picture
    # Secțiunile întâi, problemele la urmă: o dovadă a unei probleme trimite la cifra secțiunii.
    document: dict[str, Any] = {
        "clock": clock_section(inputs.clock),
        "programme": programme_section(inputs.lineup, now),
        "gates": gates_section(sheet, inputs.gate_staffing),
        "zones": zones_section(sheet, inputs.occupancy, picture),
        "incidents": incidents_section(sheet, picture, now),
        "stands": stands_section(sheet, picture, inputs.queues, stands),
        "forecast": forecast_section(sheet, inputs.arrivals, inputs.forecast),
        "staff": staff_section(sheet, picture, posts),
        "data": data_section(sheet, picture, inputs.data_quality, now),
    }
    document["problems"] = problems_section(sheet, inputs.situation.problems, now)
    document["limits"] = limits_section(inputs.limits)
    document["policies"] = policies_section(inputs.policies)
    document["recent_decisions"] = decisions_section(inputs.decisions, now, decisions)
    return document, sheet


def _dump(document: dict) -> str:
    return json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def assemble(inputs: Inputs, max_bytes: int = MAX_BYTES) -> Context:
    """Contextul din ce au dat serviciile, fără bază de date; taie până încape în `max_bytes`."""
    posts_total = len(ranked_posts(inputs.picture))
    stands_total = len(ranked_stands(inputs.picture, inputs.queues))
    decisions_total = len(inputs.decisions)
    keep = [
        min(MAX_POSTS, posts_total), min(MAX_STANDS, stands_total),
        min(MAX_DECISIONS, decisions_total),
    ]  # fmt: skip
    while True:
        document, sheet = _document(inputs, *keep)
        dropped = {
            "posts": posts_total - keep[0],
            "stands": stands_total - keep[1],
            "recent_decisions": decisions_total - keep[2],
        }
        if any(dropped.values()):
            document["truncated"] = {name: number for name, number in dropped.items() if number}
        if len(_dump(document).encode()) <= max_bytes or not any(keep):
            break
        # Întâi posturile cu gravitatea cea mai mică, apoi standurile, apoi deciziile vechi.
        keep[next(index for index, number in enumerate(keep) if number)] -= 1
    if len(_dump(document).encode()) > max_bytes:
        # Nu mai are ce scoate: problemele și incidentele rămân, iar documentul o spune.
        document["truncated"] = {**document.get("truncated", {}), "over_cap": True}
        logger.warning(
            "Contextul agentului trece de plafon: %d octeți", len(_dump(document).encode())
        )
    picture = inputs.picture
    return Context(
        as_of=inputs.clock.now,
        run_id=picture.run_id if picture is not None else None,
        picture_as_of=picture.as_of if picture is not None else None,
        document=document,
        facts=sheet.facts,
        problems=list(inputs.situation.problems),
        incidents=active_incidents(picture),
        hidden=frozenset(sheet.hidden),
    )


def render(context: Context) -> str:
    """Documentul ca text, octet cu octet același pentru aceleași intrări."""
    return _dump(context.document)


async def build(
    engine: AsyncEngine, event_id: str, *, recent_decisions: RecentDecisions | None = None
) -> Context:
    """Citește serviciile, o dată fiecare, și face contextul.

    `recent_decisions` este pentru teste; fără el, ultimele decizii vin din `decisions.recent`.
    """
    if recent_decisions is None:
        from festflow.services import decisions

        recent_decisions = decisions.recent
    async with engine.connect() as connection:
        await figures.require_event(connection, event_id)
        clock = await event_clock.current(connection)
        picture = await operations.latest(connection, event_id, clock)
        policies = await agent_state.policy_texts(connection, event_id)
        recent = await recent_decisions(connection, event_id, MAX_DECISIONS)
    found = await situation.evaluate(engine, event_id)
    inputs = Inputs(
        clock=clock,
        picture=picture,
        lineup=await content.get_lineup(engine, event_id),
        gate_staffing=await gate_staffing.get_gate_staffing(engine, event_id),
        occupancy=await figures.get_occupancy(engine, event_id),
        situation=found,
        queues=await figures.get_queues(engine, event_id),
        arrivals=await forecast.get_arrivals(engine, event_id),
        forecast=await forecast.get_forecast(engine, event_id),
        data_quality=await data_quality.get_data_quality(engine, event_id),
        limits=guardrails.limits(),
        policies=policies,
        decisions=list(recent),
    )
    return assemble(inputs)


# --- Rezultatul unei decizii (proiectul, secțiunea 8) ---


def outcome_figures(
    evidence: Sequence[schemas.Evidence],
    facts_now: Mapping[str, Fact],
    *,
    hidden_now: Collection[str],
) -> list[schemas.OutcomeFigure]:
    """Fiecare dovadă a deciziei lângă cifra cu aceeași cheie de acum, în ordinea dovezilor.

    O cifră care nu mai există se lasă deoparte; una care există, dar acum este ascunsă
    (`hidden_now`, obligatoriu, de obicei `Context.hidden`), rămâne cu
    `after_estimate: {"hidden": true}`. Aceeași regulă ca în document, de ambele părți: o cifră
    în oameni de 1–9 (estimare sau `value`) se ascunde, iar raportul unui loc cu o cifră despre
    vizitatori ascunsă se ascunde odată cu ea.
    """
    tainted_before = {
        place_text(item.place)
        for item in evidence
        if item.place is not None and hidden_visitors(item)
    }
    tainted_now = {where for key in hidden_now if (where := _where(key)) is not None}
    tainted_now |= {
        where
        for key, fact in facts_now.items()
        if (where := _where(key)) is not None and hidden_visitors(fact.evidence)
    }
    result = []
    for item in evidence:
        key = fact_key(item.metric, item.place)
        fact = facts_now.get(key)
        where = place_text(item.place) if item.place is not None else None
        ratio = is_ratio(item.metric, item.unit)
        hidden = (
            key in hidden_now
            or (fact is not None and hidden_visitors(fact.evidence))
            or (ratio and where in tainted_now)
        )
        if fact is None and not hidden:
            continue
        values: dict[str, Any] = {
            "metric": item.metric,
            "label": item.label,
            "unit": item.unit,
            "place": item.place,
            "source": item.source,
            "better": BETTER.get(item.metric),
        }
        if item.estimate is not None:
            values["before_estimate"] = safe_estimate(item.estimate)
        elif hidden_visitors(item) or (ratio and where in tainted_before):
            values["before_estimate"] = schemas.Estimate(hidden=True)
        else:
            values["before"] = item.value
        if hidden or fact is None:  # `fact is None` ajunge aici doar ascunsă
            values["after_estimate"] = schemas.Estimate(hidden=True)
        elif fact.evidence.estimate is not None:
            values["after_estimate"] = safe_estimate(fact.evidence.estimate)
        else:
            values["after"] = fact.evidence.value
        result.append(schemas.OutcomeFigure.of(**values))
    return result
