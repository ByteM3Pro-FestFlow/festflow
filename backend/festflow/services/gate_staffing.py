"""Necesarul de angajați pe porți: câți oameni ajung la fiecare poartă pentru public în următoarele
15 minute, câte culoare și câți angajați îi trebuie, câți are și cât lipsește.

Regula este a dispecerului din simulator (`_compute_needs`, partea porților), cu aceleași setări,
dar privește 15 minute înainte. Toate regulile sunt aici; nimic altceva nu schimbă o cifră.

Setările, în ordinea preferinței: blocul `dispatcher` al unui tablou operațional LA ZI; altfel
cele ale serverului din `config.py` (`GATE_TARGET_WAIT_SECONDS`=120, `GATE_LANE_RATE_PER_MINUTE`=25,
`GATE_MIN_STAFF`=1, `GATE_MAX_STAFF`=12). Valorile folosite apar în răspuns. Setările serverului
se verifică la pornirea aplicației (`server_settings`): așteptarea-țintă cel puțin 1, debitul unui
culoar mai mare decât 0, minimul și maximul de angajați cel puțin 0; altfel `ValueError`.

R1. **Porțile.** Fiecare poartă a evenimentului care nu este intrarea personalului (același test
    ca în `sensors.py`, `Gate.access`), în ordinea `gate_id`. `zone_id` este zona porții, ca în
    `/sensors`. O poartă este *intrare în complex* când `zone_id` este perimetrul; altfel este o
    *poartă din interior*. Numele vine din harta din `seed_data`.
R2. **Tabloul operațional.** `operations_status` este `ok` când `operations.latest` dă un tablou
    la zi, altfel `no_data`. `operations_as_of` este `as_of` al tabloului, dacă există unul, la zi
    sau nu. Doar un tablou la zi intră în cifre. Din el, pe poartă (după `gates[].gate_id`):
    `open`, `lanes`, `base_lanes`, `queue`, `wait_seconds`, `entries_5m`, `staff_present` =
    `gates[].staff`; `staff_en_route` = `en_route` al rândului din `posts[]` cu
    `place.kind == "gate"` și `place.id == gate_id`, sau 0 fără un asemenea rând (dacă ar fi mai
    multe, se adună). O poartă care lipsește dintr-un tablou la zi este necunoscută (R8).
R3. **Sosirile incintei.** `A` = `next_15m` din sosirile serii în curs (`forecast.get_arrivals`):
    cei cu bilet așteptați să intre în perimetru în următoarele 15 minute, ca `Estimate`.
R4. **Împărțirea între intrările în complex (`arrivals_source: entry_share`).** Ponderea fiecărei
    intrări DESCHISE este `entries_5m` din tabloul la zi; una închisă are ponderea 0. Dacă toate
    ponderile sunt 0 (sau nu există un tablou la zi), intrările deschise primesc părți egale;
    dacă nicio intrare nu e deschisă, nimeni nu primește sosiri. `arrival_share` = pondere ÷ suma
    ponderilor, arătată rotunjită la două zecimale (în calcul intră cea nerotunjită); lipsește
    oricând `arriving_15m` este ascuns (R5). Pentru intrarea g: `devices_g = rounded(A.devices ×
    share_g)`, `people_g = rounded(A.people × share_g)`, cu `estimates.rounded`. Oameni fără
    telefoane nu există: unde `devices_g` iese 0, `people_g` este și el 0. Suma pe intrări poate
    ieși atunci mai mică decât `A.people`, cu cel mult oamenii puși pe zero. Cu un tablou la zi,
    se împart doar intrările pe care le numește (R8).
R5. **Cifre ascunse.** Dacă `A` este ascuns, `arriving_15m` este `{"hidden": true}` la toate
    intrările în complex. Dacă, după împărțire, ORICARE intrare cu parte nenulă are `devices_g`
    între 1 și 9, `arriving_15m` se ascunde la TOATE (altfel cea ascunsă s-ar afla prin scădere
    din `/arrivals`). Atunci `arrival_share` lipsește peste tot, partea de prognoză din R6 este 0,
    iar `inputs` nu are nici `arrivals`, nici `entry_share`. O intrare cu partea 0 arată
    `{"hidden": false, "people": 0, "devices": 0}` și `arrival_share: 0`, dacă rândurile nu sunt
    ascunse toate. O poartă din interior nu are niciodată `arriving_15m` sau `arrival_share`.
R6. **Sosiri pe minut la o poartă.** `măsurat = entries_5m ÷ 5` (0 fără tablou la zi).
    `prognozat = people_g ÷ 15` când `arriving_15m` există și se vede, altfel 0.
    `arrivals_per_minute = max(măsurat, prognozat)`.
R7. **Necesarul**, pentru o poartă DESCHISĂ (`need`):

        debit necesar = max(arrivals_per_minute × 1,1, queue × 60 ÷ target_wait_seconds)
        lanes_needed  = ceil(debit necesar ÷ lane_rate_per_minute − 1e-9), niciodată sub 0
        staff_needed  = min(max_staff, max(min_staff, lanes_needed − base_lanes))
        gap           = staff_needed − staff_present − staff_en_route        (poate fi negativ)

    Toleranța de 1e-9 ține 25 ÷ 1,1 × 1,1 ÷ 25 = 1,0000000000000002 la un culoar, nu la două.
    Pentru o poartă ÎNCHISĂ: `lanes_needed = 0`, `staff_needed = 0`,
    `gap = −staff_present − staff_en_route`.
R8. **Fără un tablou la zi** (niciunul, unul vechi sau poarta lipsește dintr-unul la zi; atunci
    doar pentru ea). Nu se știe nimic despre poartă și nimic nu se citește ca zero: `open`,
    `queue`, `wait_seconds`, `lanes`, `base_lanes`, `entries_5m`, `staff_needed`,
    `staff_present`, `staff_en_route` și `gap` LIPSESC. `lanes_needed` apare DOAR unde
    `arriving_15m` se vede, din sosirile așteptate singure, fără coadă:
    `ceil(people_g ÷ 15 × 1,1 ÷ lane_rate_per_minute − 1e-9)`; altfel lipsește și el. La
    împărțire (R4), fără tablou la zi, toate intrările în complex se socotesc deschise, cu părți
    egale. `inputs` este atunci `[arrivals, entry_share]` la o intrare cu `arriving_15m` vizibil
    și `[]` în rest.
    O poartă a hărții pe care un tablou la zi nu o numește nu intră în împărțire: sosirile se
    împart între intrările numite de tablou (R4), iar R5 se aplică doar acestora. Rândul ei are
    numai ce se știe fără tablou, ca rândul unei porți din interior fără tablou: `gate_id`,
    `name`, `zone_id` și `inputs: []`, fără `arriving_15m`, `arrival_share` sau `lanes_needed`.
R9. **`inputs`**, în această ordine, fiecare doar dacă a intrat în rând: `arrivals` (R6 a folosit
    un `arriving_15m` vizibil, chiar dacă a câștigat măsurătoarea), `entry_share` (poarta este
    intrare în complex și `arriving_15m` se vede), `entries` (un tablou la zi a dat `entries_5m`),
    `queue` (un tablou la zi a dat `queue`), `operations` (un tablou la zi a dat culoarele și
    angajații). Cu `arrivals_source: approach_zones` (N5), în locul lui `entry_share` stă
    `approach_zones`, în aceleași condiții.
R10. `as_of` este „acum” pe ceasul evenimentului; `horizon_seconds` este 900. `simulated` este
    adevărat când ceasul este simulat, când sosirile sunt simulate sau când s-a folosit un tablou
    (unul la zi: doar el intră în cifre).

Zonele de apropiere (#103), doar cu `APPROACH_ZONES_ENABLED` și cu cel puțin o zonă de apropiere
în hartă; altfel răspunsul este cel de mai sus, cu `entry_share`. Intrarea fiecărui telefon pe drum
o hotărăște `forecast.py` (regulile N2–N4); aici nu se numără niciun telefon.

N5. **Sosirile din zonele de apropiere (`arrivals_source: approach_zones`).** Pentru fiecare
    intrare în complex care ia parte la împărțire (aceleași ca la R4 și R8), `arriving_15m` =
    telefoanele pe drum aflate pe un inel, a căror intrare este aceasta și care ajung înainte de
    `as_of` plus 15 minute (aceeași regulă ca `arriving_15m` al inelelor și `next_15m`), prin
    `forecast._estimate`, cu aceiași factori. O intrare spre care nu duce nicio zonă are zero
    (arătat). `arrival_share` lipsește peste tot. O intrare închisă își păstrează cifra: oamenii
    tot vin spre ea; `lanes_needed` și `staff_needed` rămân 0 (R7). Restul rândului (R1–R10) se
    calculează ca mai sus din acest `arriving_15m`.
N6. **Cifre ascunse cu `approach_zones`.** `arriving_15m` se ascunde la TOATE intrările, iar
    rândurile cad pe intrările măsurate ca la R5 (`inputs` fără `arrivals`), când:
    - `next_15m` al incintei este ascuns;
    - o intrare are 1–9 telefoane care ajung în 15 minute;
    - telefoanele așteptate de incintă în 15 minute fără intrare (`next_15m` al incintei minus
      suma intrărilor) sunt 1–9. `next_15m` numără un set mai larg decât intrările: și pe cei pe
      drum dincolo de ultimul inel și pe neplecații așteptați în fereastră. Telefoanele intrărilor
      sunt o parte din el, deci diferența este exact cea care s-ar afla prin scădere;
    - la o intrare, telefoanele pe drum spre ea care NU ajung în 15 minute (`on_the_way` din N3
      minus cele care ajung) sunt 1–9, cât `gates[].on_the_way` se vede (N4 hotărăște întâi,
      apoi N6 îi citește rezultatul);
    - (N6-e) telefoanele de pe inele care ajung în 15 minute fără intrare (suma `arriving_15m` a
      inelelor minus suma intrărilor care iau parte) sunt 1–9: altfel s-ar afla scăzând
      `/gate-staffing` din `/approach-rings`;
    - (N6-f) un inel are `arriving_15m` ascuns pe `/approach-rings` (după numărul lui sau după
      regula complementului), iar intrările au împreună cel puțin un telefon care ajunge:
      inelul ascuns s-ar afla din intrări, ca la a patra condiție din N4;
    - (N6-g) `gates[].on_the_way` se vede (N4 hotărăște întâi) și telefoanele de pe inele fără
      intrare care NU ajung în 15 minute sunt 1–9: altfel s-ar afla ca Σ inele (`on_the_way` −
      `arriving_15m`) − Σ intrări (`gates[].on_the_way` − `arriving_15m` de aici).
    Faptele inelelor vin din același calcul `_rings` (`GateApproach`), iar `next_15m` și
    intrările se citesc dintr-un singur calcul (`forecast.get_arrivals_and_gates`), deci de la
    același moment.

Cifrele de aici despre poartă (culoare, coadă, angajați) sunt operaționale și nu se ascund;
doar `arriving_15m` este despre vizitatori și trece prin `estimates`.
"""

import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine

from festflow import config, schemas
from festflow.services import clock as event_clock
from festflow.services import estimates, figures, forecast, operations, sensors
from festflow.services.clock import Clock
from festflow.services.operations import Picture
from festflow.services.sensors import Gate

HORIZON_SECONDS = 900
# Cât se adaugă peste sosirile pe minut, ca la dispecer.
HEADROOM = 1.1
# Toleranța la rotunjirea în sus a culoarelor (R7).
TOLERANCE = 1e-9


@dataclass(frozen=True)
class Settings:
    target_wait_seconds: int
    lane_rate_per_minute: float
    min_staff: int
    max_staff: int


@dataclass(frozen=True)
class PublicGate:
    gate_id: str
    zone_id: str
    name: str | None


def server_settings() -> Settings:
    """Setările serverului din `config.py`; o valoare greșită dă `ValueError`.

    Se cheamă o dată la pornirea aplicației (`main.py`), ca o setare greșită să oprească serverul
    cu un mesaj clar, nu să dea 500 la fiecare cerere. Limitele sunt ale lui `DispatcherSettings`.
    """
    chosen = Settings(
        config.GATE_TARGET_WAIT_SECONDS, config.GATE_LANE_RATE_PER_MINUTE,
        config.GATE_MIN_STAFF, config.GATE_MAX_STAFF,
    )  # fmt: skip
    if chosen.target_wait_seconds < 1:
        raise ValueError("GATE_TARGET_WAIT_SECONDS trebuie să fie cel puțin 1.")
    if not (math.isfinite(chosen.lane_rate_per_minute) and chosen.lane_rate_per_minute > 0):
        raise ValueError("GATE_LANE_RATE_PER_MINUTE trebuie să fie un număr mai mare decât 0.")
    if chosen.min_staff < 0:
        raise ValueError("GATE_MIN_STAFF trebuie să fie cel puțin 0.")
    if chosen.max_staff < 0:
        raise ValueError("GATE_MAX_STAFF trebuie să fie cel puțin 0.")
    return chosen


def settings(fresh: Picture | None) -> Settings:
    """Setările dispecerului din tabloul la zi; altfel cele ale serverului."""
    if fresh is not None:
        dispatcher = fresh.body.dispatcher
        return Settings(
            dispatcher.gate_target_wait_seconds, dispatcher.gate_lane_rate_per_minute,
            dispatcher.gate_min_staff, dispatcher.gate_max_staff,
        )  # fmt: skip
    return server_settings()


def need(
    arrivals_per_minute: float,
    queue: int,
    base_lanes: int,
    is_open: bool,
    target_wait_seconds: int,
    lane_rate_per_minute: float,
    min_staff: int,
    max_staff: int,
) -> tuple[int, int]:
    """R7: `(lanes_needed, staff_needed)` pentru o poartă."""
    if not is_open:
        return 0, 0
    needed_rate = max(arrivals_per_minute * HEADROOM, queue * 60 / target_wait_seconds)
    lanes_needed = max(0, math.ceil(needed_rate / lane_rate_per_minute - TOLERANCE))
    staff_needed = min(max_staff, max(min_staff, lanes_needed - base_lanes))
    return lanes_needed, staff_needed


def split(
    total: schemas.Estimate, weights: Mapping[str, int], open: Mapping[str, bool]
) -> dict[str, tuple[float | None, schemas.Estimate]]:
    """R4 și R5: sosirile incintei împărțite între intrările în complex.

    Pentru fiecare intrare, `(partea nerotunjită, arriving_15m)`; partea este `None` când
    `arriving_15m` este ascuns, și atunci este ascuns la toate.
    """
    if total.hidden:
        return {gate_id: (None, schemas.Estimate(hidden=True)) for gate_id in weights}
    live = {gate_id: weight if open[gate_id] else 0 for gate_id, weight in weights.items()}
    if sum(live.values()) == 0:
        live = {gate_id: 1 if open[gate_id] else 0 for gate_id in weights}
    whole = sum(live.values())
    shares = {gate_id: weight / whole if whole else 0.0 for gate_id, weight in live.items()}
    parts = {}
    for gate_id, share in shares.items():
        devices = estimates.rounded(total.devices * share)
        # Oameni fără telefoane nu există: fără telefoane, nici oameni.
        people = estimates.rounded(total.people * share) if devices else 0
        parts[gate_id] = (share, people, devices)
    if any(estimates.is_hidden(devices) for share, _, devices in parts.values() if share):
        return {gate_id: (None, schemas.Estimate(hidden=True)) for gate_id in weights}
    return {
        gate_id: (share, schemas.Estimate(hidden=False, people=people, devices=devices))
        for gate_id, (share, people, devices) in parts.items()
    }


def approach_split(
    total: schemas.Estimate,
    entrances: Iterable[str],
    approach: forecast.GateApproach,
) -> dict[str, tuple[float | None, schemas.Estimate]]:
    """N5 și N6: `arriving_15m` al fiecărei intrări din zonele de apropiere, fără parte."""
    entrances = list(entrances)
    hidden = {gate_id: (None, schemas.Estimate(hidden=True)) for gate_id in entrances}
    if total.hidden:
        return hidden
    tallies = {gate.gate_id: gate for gate in approach.gates}
    zero = forecast.Tally()
    arriving = {
        gate_id: tallies[gate_id].arriving if gate_id in tallies else zero
        for gate_id in entrances
    }
    if any(estimates.is_hidden(tally.devices) for tally in arriving.values()):
        return hidden
    at_gates = sum(tally.devices for tally in arriving.values())
    if estimates.is_hidden(total.devices - at_gates):
        return hidden
    # N6-e și N6-f: scăderea din inele.
    if estimates.is_hidden(approach.ring_arriving - at_gates):
        return hidden
    if approach.ring_arriving_hidden and at_gates > 0:
        return hidden
    # N6-g: pe drum minus cei care sosesc, pe inele și pe intrări.
    if approach.shown and estimates.is_hidden(approach.loose_late):
        return hidden
    if approach.shown and any(
        estimates.is_hidden(gate.on_the_way.devices - gate.arriving.devices)
        for gate in approach.gates
    ):
        return hidden
    return {
        gate_id: (None, forecast._estimate(tally, approach.factors))
        for gate_id, tally in arriving.items()
    }


def reported_share(share: float) -> float:
    """Partea arătată: două zecimale, jumătățile urcă, ca `estimates.rounded`."""
    return estimates.rounded(share * 100) / 100


def _inputs(*present: tuple[str, bool]) -> list[str]:
    return [name for name, used in present if used]


def _row(
    gate: PublicGate,
    known: schemas.GateOperations | None,
    en_route: int,
    arrival: tuple[float | None, schemas.Estimate] | None,
    chosen: Settings,
    source: str = "entry_share",
) -> schemas.GateStaffingRow:
    share, arriving = arrival if arrival is not None else (None, None)
    shows_arrivals = arriving is not None and not arriving.hidden
    forecast_per_minute = arriving.people / 15 if shows_arrivals else 0.0
    used = {
        "arrivals": shows_arrivals,
        "approach_zones": shows_arrivals and source == "approach_zones",
        "entry_share": shows_arrivals and source == "entry_share",
        "entries": known is not None,
        "queue": known is not None,
        "operations": known is not None,
    }
    values = {
        "gate_id": gate.gate_id,
        "name": gate.name,
        "zone_id": gate.zone_id,
        "arriving_15m": arriving,
        "arrival_share": reported_share(share) if shows_arrivals and share is not None else None,
        "inputs": _inputs(*used.items()),
    }
    if known is None:
        # R8: doar sosirile așteptate, fără coadă, și numai unde se văd.
        if shows_arrivals:
            values["lanes_needed"], _ = need(
                forecast_per_minute, 0, 0, True, chosen.target_wait_seconds,
                chosen.lane_rate_per_minute, chosen.min_staff, chosen.max_staff,
            )  # fmt: skip
        return schemas.GateStaffingRow.of(**values)
    arrivals_per_minute = max(known.entries_5m / 5, forecast_per_minute)
    lanes_needed, staff_needed = need(
        arrivals_per_minute, known.queue, known.base_lanes, known.open,
        chosen.target_wait_seconds, chosen.lane_rate_per_minute, chosen.min_staff,
        chosen.max_staff,
    )  # fmt: skip
    return schemas.GateStaffingRow.of(
        **values,
        open=known.open,
        entries_5m=known.entries_5m,
        queue=known.queue,
        wait_seconds=known.wait_seconds,
        lanes=known.lanes,
        base_lanes=known.base_lanes,
        lanes_needed=lanes_needed,
        staff_needed=staff_needed,
        staff_present=known.staff,
        staff_en_route=en_route,
        gap=staff_needed - known.staff - en_route,
    )


def staffing(
    event_id: str,
    clock: Clock,
    perimeter_id: str | None,
    gates: Iterable[PublicGate],
    shown: Picture | None,
    total: schemas.Estimate,
    arrivals_simulated: bool,
    approach: forecast.GateApproach | None = None,
) -> schemas.GateStaffing:
    """Răspunsul întreg, fără bază de date: porțile pentru public, tabloul și sosirile incintei;
    cu `approach` (N5–N6), sosirile pe intrări vin din zonele de apropiere."""
    fresh = shown if shown is not None and shown.fresh else None
    chosen = settings(fresh)
    known = {gate.gate_id: gate for gate in fresh.body.gates} if fresh else {}
    en_route: dict[str, int] = {}
    for post in fresh.body.posts if fresh else []:
        if post.place.kind == "gate":
            en_route[post.place.id] = en_route.get(post.place.id, 0) + post.en_route
    gates = sorted(gates, key=lambda gate: gate.gate_id)
    # Cu un tablou la zi, doar intrările pe care le numește iau parte la împărțire (R8); fără
    # tablou la zi, toate sunt deschise și cu ponderea 0, deci părți egale.
    entrances = [
        gate.gate_id
        for gate in gates
        if gate.zone_id == perimeter_id and (fresh is None or gate.gate_id in known)
    ]
    source = "entry_share" if approach is None else "approach_zones"
    if approach is None:
        arrivals = split(
            total,
            {gate_id: known[gate_id].entries_5m if gate_id in known else 0 for gate_id in entrances},
            {gate_id: known[gate_id].open if gate_id in known else True for gate_id in entrances},
        )
    else:
        arrivals = approach_split(total, entrances, approach)
    return schemas.GateStaffing.of(
        event_id=event_id,
        as_of=clock.now,
        simulated=clock.simulated or arrivals_simulated or fresh is not None,
        horizon_seconds=HORIZON_SECONDS,
        arrivals_source=source,
        operations_status="ok" if fresh else "no_data",
        operations_as_of=shown.as_of if shown is not None else None,
        target_wait_seconds=chosen.target_wait_seconds,
        lane_rate_per_minute=chosen.lane_rate_per_minute,
        min_staff=chosen.min_staff,
        max_staff=chosen.max_staff,
        gates=[
            _row(
                gate,
                known.get(gate.gate_id),
                en_route.get(gate.gate_id, 0),
                arrivals.get(gate.gate_id),
                chosen,
                source,
            )
            for gate in gates
        ],
    )


@cache
def _gate_names() -> dict[str, str]:
    """Numele porților din harta demo."""
    demo_map = json.loads((Path(__file__).parents[1] / "seed_data/demo-map.geojson").read_text())
    features = (feature["properties"] for feature in demo_map["features"])
    return {gate["id"]: gate["name"] for gate in features if gate["kind"] == "gate"}


def public_gates(gates: Iterable[Gate]) -> list[PublicGate]:
    """R1: porțile pentru public, o dată fiecare, în ordinea `gate_id`."""
    found = {
        gate.sensor.gate_id: PublicGate(
            gate.sensor.gate_id, gate.sensor.zone_id, _gate_names().get(gate.sensor.gate_id)
        )
        for gate in gates
        if gate.access != "staff"
    }
    return sorted(found.values(), key=lambda gate: gate.gate_id)


async def get_gate_staffing(engine: AsyncEngine, event_id: str) -> schemas.GateStaffing:
    async with engine.connect() as connection:
        await figures.require_event(connection, event_id)
        now = await event_clock.current(connection)
        perimeter_id, _ = await figures._zones(connection, event_id)
        gates = public_gates(await sensors.load_gates(connection, event_id, now))
        shown = await operations.latest(connection, event_id, now)
    # Cu zonele de apropiere, `next_15m` și intrările vin din același calcul (N7).
    approach = None
    if forecast.approach_zones_on():
        arrivals, approach = await forecast.get_arrivals_and_gates(engine, event_id)
    else:
        arrivals = await forecast.get_arrivals(engine, event_id)
    return staffing(
        event_id, now, perimeter_id, gates, shown, arrivals.next_15m, arrivals.simulated, approach
    )
