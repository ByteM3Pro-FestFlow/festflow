"""Tabloul operațional: ultimul trimis de simulator pentru fiecare eveniment, cu vârsta lui.

Regulile (contracts/openapi.yaml, `setSimulationOperations` și `getOperations`):

- Un tablou nou îl înlocuiește întreg pe cel dinainte, deci nu rămâne niciun câmp vechi, nici
  unul opțional pe care tabloul nou nu îl mai are. Același tablou trimis de două ori lasă aceeași
  stare și un singur rând.
- Din aceeași rulare (`run_id`), un tablou cu `as_of` strict mai vechi decât cel păstrat se
  ignoră; unul cu același `as_of` sau mai nou îl înlocuiește. Un tablou cu alt `run_id` este o
  rulare nouă și înlocuiește oricum, orice `as_of` ar avea. Răspunsul este 204 în toate cazurile.
- Regula de mai sus stă într-o singură instrucțiune `INSERT ... ON CONFLICT DO UPDATE ... WHERE`,
  deci două tablouri trimise deodată lasă un singur rând, fără eroare, iar baza hotărăște care
  rămâne.
- `received_at` este ora reală a serverului la primire. `age_seconds` sunt secundele reale întregi
  de atunci, fără timpul cât simularea a stat (`sensors.silence`), niciodată negative.
- Tabloul este la zi (`status: ok`) cât `age_seconds` este cel mult `OPERATIONS_STALE_SECONDS`
  (la exact 60 de secunde este încă `ok`, la 61 `no_data`). Un tablou vechi nu se arată ca zero:
  cu `no_data`, câmpurile rămân ultimele cunoscute.
- Locurile numite în tablou trebuie să existe, altfel tot tabloul este respins cu 422: porțile
  (`gates[].gate_id` și locurile `gate`) și zonele (`closed_zone_ids` și locurile `zone`) sunt ale
  evenimentului din bază (porțile, după senzorii lui; zonele, inclusiv perimetrul); standurile
  (`stands[].poi_id` și locurile `poi`) sunt punctele de interes din harta din `seed_data` aflate
  în zonele evenimentului, ca la cozi; aleile (`closed_path_ids` și locurile `path`) sunt
  elementele `path` ale hărții. Un loc `incident` trebuie să fie printre `incidents` din același
  tablou. Mesajul numește doar primul loc necunoscut: unde stă în corp, felul și id-ul lui.
  Verificarea este `unknown_places` (funcție pură); lângă ea, `duplicate_places` respinge la fel
  un tablou în care aceeași poartă, același post, stand, `id` de incident sau rol din `staff_pool`
  apare de două ori în lista lui, numind a doua apariție. Intrarea personalului (`access: staff`, după hartă sau după senzor) nu are flux simulat, deci
  în `gates` este respinsă la fel; ca loc al unui post rămâne permisă.
- Niciun întreg din tablou (cozi, intrări, angajați, secunde, culoare, scor) nu trece de
  `MAX_COUNT` (1.000.000), iar debitul unui culoar (`dispatcher.gate_lane_rate_per_minute`) stă
  între 1 ÷ `MAX_COUNT` și `MAX_COUNT`; altfel tot tabloul este respins cu 422 (`out_of_range`,
  funcție pură), ca necesarul pe porți să rămână un calcul cu numere finite. Schema din contract
  nu se schimbă: limita este a serverului.
- Datele sunt operaționale (angajați pe posturi, porți, incidente, standuri), nu despre
  vizitatori, deci nu trec prin pragul de 10. Vin mereu de la simulator: `simulated` este `true`.
"""

import json
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import config, schemas
from festflow.errors import ApiError
from festflow.models import OperationsSnapshot, Sensor, Zone
from festflow.services import clock as event_clock
from festflow.services import commands, evening_lock, figures, queues, sensors
from festflow.services.clock import Clock

OPERATIONS_STALE_SECONDS = config.OPERATIONS_STALE_SECONDS  # setare, din config
# Cel mai mare număr dintr-un tablou păstrat; peste el, tabloul este respins (`out_of_range`).
MAX_COUNT = 1_000_000
# Debitul unui culoar: singurul număr cu virgulă din tablou care împarte în necesarul pe porți.
RATE_FIELD = "dispatcher.gate_lane_rate_per_minute"

# Ce recitește panoul când se schimbă tabloul (`OperationsUpdated.topics`).
TOPICS = ("operations", "gate_staffing", "situation")
# Ce recitește panoul după golirea serii: toate subiectele din contract. `decisions` apare doar
# aici, fiindcă altfel lista deciziilor se schimbă numai prin mesaje `decision`.
RESET_TOPICS = (*TOPICS, "decisions")


@dataclass(frozen=True)
class Picture:
    run_id: str
    as_of: datetime  # ceasul evenimentului
    received_at: datetime  # ceasul real
    age_seconds: int  # secunde reale de la primire, fără timpul de pauză (sensors.silence)
    fresh: bool  # age_seconds <= OPERATIONS_STALE_SECONDS
    body: schemas.OperationsUpdate


# Cum se numește în mesajul de eroare fiecare fel de loc.
PLACE_WORDS = {
    "gate": "poarta", "zone": "zona", "poi": "standul", "path": "aleea", "incident": "incidentul",
    "role": "rolul",
}  # fmt: skip


@dataclass(frozen=True)
class UnknownPlace:
    where: str  # unde stă în corp, de exemplu `posts[1].place`
    kind: str  # felul locului, ca în `Place.kind` (`role` pentru un rând din `staff_pool`)
    id: str
    staff: bool = False  # poarta există, dar este intrarea personalului (doar în `gates`)


@dataclass(frozen=True)
class OutOfRange:
    where: str  # unde stă în corp, de exemplu `gates[0].queue`


def _numbers(value: Any, where: str) -> Iterator[tuple[str, int | float]]:
    """Fiecare număr din corp, ca `(unde, valoare)`, în ordinea din corp; valorile logice nu."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _numbers(item, f"{where}.{key}" if where else key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _numbers(item, f"{where}[{index}]")
    elif isinstance(value, int | float) and not isinstance(value, bool):
        yield where, value


def out_of_range(picture: schemas.OperationsUpdate) -> list[OutOfRange]:
    """Numerele care nu încap în calcul: un întreg peste `MAX_COUNT` sau un debit de culoar în
    afara intervalului [1 ÷ `MAX_COUNT`, `MAX_COUNT`]. Celelalte numere cu virgulă sunt rapoarte
    între 0 și 1 sau totaluri ale scorului, care nu intră în niciun calcul."""
    body = picture.model_dump(mode="python", by_alias=True, exclude_none=True)
    found = []
    for where, number in _numbers(body, ""):
        if where == RATE_FIELD:
            wrong = not 1 / MAX_COUNT <= number <= MAX_COUNT
        else:
            wrong = isinstance(number, int) and number > MAX_COUNT
        if wrong:
            found.append(OutOfRange(where))
    return found


def out_of_range_error(first: OutOfRange) -> ApiError:
    """Doar locul din corp și limita: valoarea poate avea sute de cifre."""
    if first.where == RATE_FIELD:
        message = f"{first.where}: valoarea trebuie să fie între 0,000001 și 1.000.000."
    else:
        message = f"{first.where}: valoarea este peste 1.000.000."
    return ApiError(422, "invalid", message)


def _places(picture: schemas.OperationsUpdate) -> Iterator[tuple[str, str, str]]:
    """Fiecare loc numit în tablou, ca `(unde, fel, id)`, în ordinea din corp."""
    for index, gate in enumerate(picture.gates):
        yield f"gates[{index}].gate_id", "gate", gate.gate_id
    for index, post in enumerate(picture.posts):
        yield f"posts[{index}].place", post.place.kind, post.place.id
    for index, incident in enumerate(picture.incidents):
        if incident.place is not None:
            yield f"incidents[{index}].place", incident.place.kind, incident.place.id
    for index, stand in enumerate(picture.stands or []):
        yield f"stands[{index}].poi_id", "poi", stand.poi_id
    for index, zone_id in enumerate(picture.closed_zone_ids or []):
        yield f"closed_zone_ids[{index}]", "zone", zone_id
    for index, path_id in enumerate(picture.closed_path_ids or []):
        yield f"closed_path_ids[{index}]", "path", path_id


def unknown_places(
    picture: schemas.OperationsUpdate,
    gate_ids: Collection[str],
    zone_ids: Collection[str],
    poi_ids: Collection[str],
    path_ids: Collection[str],
    staff_gate_ids: Collection[str] = (),
) -> list[UnknownPlace]:
    """Locurile din tablou care nu sunt în harta evenimentului și incidentele care nu sunt în el.

    O poartă din `staff_gate_ids` (intrarea personalului) nu poate sta în `gates`: nu are flux
    simulat. Ca loc al unui post sau al unui incident rămâne permisă.
    """
    known = {
        "gate": gate_ids, "zone": zone_ids, "poi": poi_ids, "path": path_ids,
        "incident": {incident.id for incident in picture.incidents},
    }  # fmt: skip
    found = []
    for where, kind, place_id in _places(picture):
        if place_id not in known[kind]:
            found.append(UnknownPlace(where, kind, place_id))
        elif where.startswith("gates[") and place_id in staff_gate_ids:
            found.append(UnknownPlace(where, kind, place_id, staff=True))
    return found


# Un loc care apare a doua oară are aceeași formă: unde stă în corp, felul și id-ul.
DuplicatePlace = UnknownPlace


def _listed(picture: schemas.OperationsUpdate) -> Iterator[tuple[str, str, str]]:
    """Locurile care pot apărea o singură dată în tablou, ca `(unde, fel, id)`.

    O poartă în `gates`, un loc (fel și id) în `posts`, un stand în `stands`, un `id` în
    `incidents` (unic în rulare, după contract) și un rol în `staff_pool` („câte un rând pe rol”).
    """
    for index, gate in enumerate(picture.gates):
        yield f"gates[{index}].gate_id", "gate", gate.gate_id
    for index, post in enumerate(picture.posts):
        yield f"posts[{index}].place", post.place.kind, post.place.id
    for index, stand in enumerate(picture.stands or []):
        yield f"stands[{index}].poi_id", "poi", stand.poi_id
    for index, incident in enumerate(picture.incidents):
        yield f"incidents[{index}].id", "incident", incident.id
    for index, row in enumerate(picture.staff_pool):
        yield f"staff_pool[{index}].role", "role", row.role


def duplicate_places(picture: schemas.OperationsUpdate) -> list[DuplicatePlace]:
    """Locurile care apar a doua oară în aceeași listă; `where` este locul celei de-a doua apariții.

    Altfel aceeași poartă, același post, același incident sau același rol s-ar număra de două ori
    mai departe.
    Fiecare listă se verifică separat: o poartă din `gates` poate fi și post în `posts`.
    """
    seen: set[tuple[str, str, str]] = set()
    repeated = []
    for where, kind, place_id in _listed(picture):
        key = (where.split("[", 1)[0], kind, place_id)
        if key in seen:
            repeated.append(DuplicatePlace(where, kind, place_id))
        seen.add(key)
    return repeated


def duplicate_place_error(second: DuplicatePlace) -> ApiError:
    """Ca la un loc necunoscut: doar locul din corp, felul și id-ul."""
    message = f"{second.where}: {PLACE_WORDS[second.kind]} {second.id} apare de două ori în tablou."
    return ApiError(422, "invalid", message)


@cache
def map_path_ids() -> frozenset[str]:
    """Aleile din harta demo."""
    demo_map = json.loads((Path(__file__).parents[1] / "seed_data/demo-map.geojson").read_text())
    features = (feature["properties"] for feature in demo_map["features"])
    return frozenset(path["id"] for path in features if path["kind"] == "path")


def unknown_place_error(first: UnknownPlace) -> ApiError:
    """Doar locul din corp, felul și id-ul: nimic altceva din tablou nu ajunge în mesaj."""
    if first.staff:
        message = f"{first.where}: poarta {first.id} este intrarea personalului, fără flux simulat."
        return ApiError(422, "invalid", message)
    among = "în harta evenimentului"
    if first.kind == "incident":
        among = "printre incidentele tabloului"
    message = f"{first.where}: {PLACE_WORDS[first.kind]} {first.id} nu există {among}."
    return ApiError(422, "invalid", message)


async def _require_known_places(
    connection: AsyncConnection, picture: schemas.OperationsUpdate
) -> None:
    event_id = picture.event_id
    gates = (await connection.execute(
        select(Sensor.gate_id, Sensor.access).where(Sensor.event_id == event_id)
    )).all()  # fmt: skip
    gate_ids = {gate_id for gate_id, _ in gates}
    # Ca `sensors.Gate.access`: harta are ultimul cuvânt, apoi coloana senzorului.
    staff_gate_ids = {gate_id for gate_id, access in gates if access == "staff"}
    staff_gate_ids |= sensors._staff_gates() & gate_ids
    zone_ids = set(await connection.scalars(select(Zone.id).where(Zone.event_id == event_id)))
    poi_ids = {poi_id for poi_id, point in queues.points().items() if point["zone_id"] in zone_ids}
    paths = map_path_ids()
    if unknown := unknown_places(picture, gate_ids, zone_ids, poi_ids, paths, staff_gate_ids):
        raise unknown_place_error(unknown[0])


def age(clock: Clock, received_at: datetime) -> int:
    """Secundele reale întregi de la primire, fără timpul de pauză; niciodată negative."""
    return max(0, int(sensors.silence(clock, received_at)))


def picture(clock: Clock, received_at: datetime, stored: dict[str, Any]) -> Picture:
    """Tabloul păstrat (`stored`, corpul `OperationsUpdate` din bază), cu vârsta lui de acum."""
    body = schemas.OperationsUpdate.model_validate(stored)
    seconds = age(clock, received_at)
    return Picture(
        run_id=body.run_id,
        as_of=body.as_of,
        received_at=received_at,
        age_seconds=seconds,
        fresh=seconds <= OPERATIONS_STALE_SECONDS,
        body=body,
    )


def describe(event_id: str, shown: Picture | None) -> schemas.Operations:
    """Răspunsul `Operations`: tabloul neschimbat cu vârsta lui, sau „fără date” și liste goale."""
    if shown is None:
        return schemas.Operations(
            event_id=event_id, status="no_data", simulated=True,
            gates=[], posts=[], incidents=[], staff_pool=[],
        )  # fmt: skip
    body = shown.body
    return schemas.Operations.of(
        **{name: getattr(body, name) for name in schemas.OperationsUpdate.model_fields},
        received_at=shown.received_at,
        age_seconds=shown.age_seconds,
        status="ok" if shown.fresh else "no_data",
        simulated=True,
    )


async def latest(connection: AsyncConnection, event_id: str, clock: Clock) -> Picture | None:
    """Ultimul tablou al evenimentului; `None` înainte de primul și după golirea serii."""
    row = (
        await connection.execute(
            select(OperationsSnapshot.received_at, OperationsSnapshot.picture).where(
                OperationsSnapshot.event_id == event_id
            )
        )
    ).first()
    if row is None:
        return None
    return picture(clock, row.received_at, row.picture)


async def get_operations(engine: AsyncEngine, event_id: str) -> schemas.Operations:
    async with engine.connect() as connection:
        await figures.require_event(connection, event_id)
        now = await event_clock.current(connection)
        return describe(event_id, await latest(connection, event_id, now))


async def store(engine: AsyncEngine, update: schemas.OperationsUpdate) -> bool:
    """Păstrează tabloul, dacă nu e mai vechi decât cel păstrat din aceeași rulare.

    Întoarce `True` dacă l-a păstrat și `False` dacă l-a ignorat.
    """
    values = {
        "event_id": update.event_id,
        "run_id": update.run_id,
        "as_of": update.as_of,
        "received_at": datetime.now(UTC),
        # Corpul întreg, fără câmpurile lipsă: un câmp opțional al tabloului vechi nu rămâne.
        "picture": update.model_dump(mode="json", by_alias=True, exclude_none=True),
    }
    statement = insert(OperationsSnapshot).values(values)
    new = statement.excluded
    statement = statement.on_conflict_do_update(
        index_elements=[OperationsSnapshot.event_id],
        set_={name: new[name] for name in ("run_id", "as_of", "received_at", "picture")},
        where=(OperationsSnapshot.run_id != new.run_id) | (OperationsSnapshot.as_of <= new.as_of),
    ).returning(OperationsSnapshot.event_id)
    async with engine.begin() as connection:
        # Un tablou scris în timpul golirii serii ar rămâne după ea.
        await evening_lock.writing(connection)
        await figures.require_event(connection, update.event_id)
        if wrong := out_of_range(update):
            raise out_of_range_error(wrong[0])
        if duplicates := duplicate_places(update):
            raise duplicate_place_error(duplicates[0])
        await _require_known_places(connection, update)
        # Blocările, în ordinea din `commands.py`: seara, ordinea, rândul tabloului, comenzile.
        # `commands.enqueue` ține rândul tabloului `FOR SHARE`, deci scrierea de mai jos așteaptă
        # orice comandă pusă în coadă și încă neîncheiată, iar apoi o vede. Primul tablou al serii
        # nu are încă un rând de blocat: atunci se ia `order_lock`, ca un `enqueue` deschis să se
        # încheie înainte (și comanda lui fără rulare să expire aici) sau să aștepte tabloul.
        # Rândul nu poate dispărea între verificare și scriere: golirea așteaptă blocarea serii.
        if not await _has_picture(connection, update.event_id):
            await commands.order_lock(connection)
        stored = (await connection.execute(statement)).first() is not None
        if stored:
            # La fiecare tablou păstrat, nu doar la o rulare nouă: rândul tabloului rămâne blocat
            # până la sfârșitul tranzacției, iar comenzile puse în coadă înainte sunt deja
            # încheiate, deci cel păstrat ultimul expiră comenzile oricărei alte rulări.
            await commands.expire_other_runs(connection, update.event_id, update.run_id)
        return stored


async def _has_picture(connection: AsyncConnection, event_id: str) -> bool:
    exists = select(OperationsSnapshot.event_id).where(OperationsSnapshot.event_id == event_id)
    return await connection.scalar(exists) is not None
