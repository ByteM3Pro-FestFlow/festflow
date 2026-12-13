"""Seara de aur a simulatorului, rejucată prin API și comparată cu cifrele calculate independent.

„Seară mică”, sămânța 12 (issue #67): toate telefoanele, evenimentele de locație și citirile de
la porți din `simulator/tests/golden/` intră pe rutele publice, în ordinea din fișier. Cifrele
backend-ului se compară, fără toleranță, cu `seara-mica-expected.json`, calculat de
`simulator/src/festflow_sim/expected.py` doar din același flux, și cu `phone_devices` din
`seara-mica.json`, adevărul motorului la fiecare moment.

Fișierele se citesc din `simulator/`, nu se copiază aici. După o schimbare intenționată a
motorului, a programului sau a hărții, se regenerează, din `simulator/`, cu:

    uv run festflow-sim golden

Numele fiecărui test spune ce regulă dovedește (R0–R10). Fiecare comparație rulează de două
ori peste aceeași bază: `contract`, cu pragul de 10 telefoane așa cum este livrat, și `exact`,
cu `estimates.MIN_GROUP` coborât la 1, ca fiecare celulă să-și arate telefoanele. O diferență
cunoscută între backend și cifrele așteptate stă în `KNOWN` și are testul ei, marcat
`xfail(strict=True)`: restul celulelor rămân verificate strict, iar testul se înroșește când
backend-ul se repară.
"""

import hashlib
import json
import lzma
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path
from typing import NoReturn

import psycopg
import pytest
from fastapi.testclient import TestClient

from festflow import config, schemas
from festflow.services import estimates, forecast
from tests.conftest import TOKEN
from tests.test_figures import EVENT, PATH, PERIMETER

GOLDEN = Path(__file__).parents[2] / "simulator" / "tests" / "golden"
STREAM = GOLDEN / "seara-mica-stream.jsonl.xz"
EXPECTED = GOLDEN / "seara-mica-expected.json"
ENGINE = GOLDEN / "seara-mica.json"
REGENERATE = (
    "Fluxul de aur nu mai este cel din care s-au calculat cifrele așteptate: rulează "
    "`uv run festflow-sim golden` în simulator/ și verifică diferența înainte de commit."
)

EVENING = "2025-07-12"
# Seara pe care o dă contractul de acum fără `evening`, la sfârșitul fluxului (06:30): între
# seri, următoarea. #69 propune seara abia încheiată.
NEXT_EVENING = "2025-07-13"
# Rutele care primesc `evening`.
EVENING_FIGURES = ("dwell", "visitor-split", "arrivals", "sensors")
# Pragul din contract (schema `Estimate`): 1–9 telefoane se ascund, zero se arată ca zero.
SMALL = range(1, 10)
PASSES = ("contract", "exact")
SCOPES = ("all", "ticket", "promenade")
PARTNER = {"ticket": "promenade", "promenade": "ticket"}
DIRECTIONS = ("in", "out")
# Issue #67: tot modulul, cu ingestia, în mai puțin de un minut.
BUDGET_SECONDS = 60


@dataclass(frozen=True)
class Known:
    answered: object
    """Ce răspunde backend-ul acum, întocmai."""
    reason: str


# Diferențele deschise, pe (trecere, celulă). Fiecare are două teste: unul obișnuit, care cere
# ca backend-ul să răspundă exact `answered`, deci o a treia valoare pică, și unul
# `xfail(strict=True)`, care cere cifra așteptată de simulator. Când una dintre părți se
# schimbă și cifrele ajung să se potrivească, primul pică și al doilea trece (XPASS, deci tot
# roșu): atunci se șterge intrarea de aici, cu ambele teste ei.
KNOWN = {
    ("exact", "arrivals 2025-07-12T15:00:00Z ticket"): Known(
        {"hidden": False, "people": 25, "devices": 9},
        "dezacord #292: backend-ul numără în primul interval și intrările de dinainte de 18:00 "
        "(8 cu bilet), referința simulatorului le ține în `outside_evening`; textul `CurvePoint` "
        "din contract („starts_at este inclus, ends_at nu”) este de partea simulatorului",
    ),
    **{
        (threshold, f"sensors senzor-poarta-{gate} out"): Known(
            answered,
            "dezacord #293: backend-ul taie seara senzorilor la 06:00, cum spune contractul, iar "
            "referința simulatorului adună tot fluxul; nu s-a hotărât care parte se schimbă",
        )
        for threshold in PASSES
        for gate, answered in (("arena", 1027), ("est", 298), ("vest", 399))
    },
}


class Unreachable(Exception):
    """Un răspuns care nu este 200. Nu este `AssertionError`, ca un `xfail` care așteaptă o
    cifră greșită să nu înghită o eroare a serverului."""


def broken(text: str) -> NoReturn:
    """O greșeală a rejucării, nu o cifră: `pytest.fail` nu este `AssertionError`, deci niciun
    `xfail(raises=AssertionError)` nu o poate înghiți, nici la pregătire, nici la închidere."""
    pytest.fail(text, pytrace=False)


# --- Fluxul de aur ---


@dataclass(frozen=True)
class Golden:
    text: str
    lines: list[dict]
    expected: dict
    engine: dict

    @property
    def as_of(self) -> str:
        return self.expected["as_of"]

    @property
    def moments(self) -> dict[str, dict]:
        """Momentele serii (`"19:00"` …), cu ora lor UTC și telefoanele din fiecare zonă."""
        return self.expected["phones"]


def check_stream(golden: Golden) -> None:
    """Sumele de control, calculate ca în `expected.py`: din textul decomprimat."""
    digest = hashlib.sha256(golden.text.encode("utf-8")).hexdigest()
    if digest != golden.expected["stream"]["sha256"]:
        broken(REGENERATE)


@pytest.fixture(scope="module")
def golden() -> Golden:
    text = lzma.decompress(STREAM.read_bytes()).decode("utf-8")
    return Golden(
        text=text,
        lines=[json.loads(line) for line in text.splitlines()],
        expected=json.loads(EXPECTED.read_text(encoding="utf-8")),
        engine=json.loads(ENGINE.read_text(encoding="utf-8")),
    )


def kind(line: dict) -> str:
    if "device" in line:
        return "device"
    return "reading" if "reading" in line else "event"


def _max_length(model: type, name: str) -> int:
    """Limita unui lot, din schema contractului."""
    return next(
        rule.max_length for rule in model.model_fields[name].metadata if hasattr(rule, "max_length")
    )


# Ruta, lotul cel mai mare primit și corpul cererii, pentru fiecare fel de linie din flux.
ROUTES: dict[str, tuple[str, int, Callable[[list[dict]], dict]]] = {
    "device": (
        "/v1/simulation/devices",
        _max_length(schemas.VirtualDeviceBatch, "devices"),
        lambda batch: {"event_id": EVENT, "devices": batch},
    ),
    "reading": (
        "/v1/sensor-readings",
        _max_length(schemas.SensorReadingBatch, "readings"),
        lambda batch: {"readings": batch},
    ),
    "event": (
        "/v1/location-events",
        _max_length(schemas.LocationEventBatch, "events"),
        lambda batch: {"events": batch},
    ),
}


def sent_by(lines: list[dict], moment: str) -> int:
    """Câte linii din flux plecaseră la `moment`, ca în `simulator/tests/test_golden_export.py`,
    unde motorul rulează până la moment și se ia tot ce a trimis.

    Fișierul nu marchează livrările. Punctele, apropierile și citirile pleacă însă la ora lor, deci
    tot ce a plecat până la moment se termină cu ultima dintre ele datată cel mult atunci. O
    trecere aflată după ea este datată la primul punct, dar a fost confirmată și trimisă la un
    punct de după moment. `phone_devices` din `seara-mica.json` verifică tăietura (R6).
    """
    last = 0
    for number, line in enumerate(lines, 1):
        if "reading" in line:
            stamp = line["reading"]["measured_at"]
        elif "device" in line or line["type"] not in ("location", "approach"):
            continue
        else:
            stamp = line["occurred_at"]
        if stamp <= moment:
            last = number
    return last


# --- Rejucarea prin API ---


@dataclass(frozen=True)
class Delivery:
    """Un apel de ingestie: felul liniilor, câte erau, răspunsul."""

    kind: str
    size: int
    status: int
    body: dict


def deliver(client: TestClient, lines: list[dict]) -> list[Delivery]:
    """Trimite liniile în ordinea din fișier: liniile vecine de același fel pleacă împreună, în
    loturi cât permite contractul."""
    out = []
    for name, group in groupby(lines, key=kind):
        items = [line[name] if name != "event" else line for line in group]
        path, size, wrap = ROUTES[name]
        for start in range(0, len(items), size):
            batch = items[start : start + size]
            response = client.post(path, json=wrap(batch))
            out.append(Delivery(name, len(batch), response.status_code, response.json()))
    return out


@contextmanager
def threshold_of(threshold: str) -> Iterator[None]:
    """Trecerea `exact` coboară pragul la 1: nicio cifră nu se mai ascunde."""
    with pytest.MonkeyPatch.context() as patch:
        if threshold == "exact":
            patch.setattr(estimates, "MIN_GROUP", 1)
        yield


Params = tuple[tuple[str, str], ...]


class Api:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.clock: str | None = None
        self.kept: dict[tuple, dict] = {}

    def stop_clock(self, moment: str) -> None:
        """Ceasul evenimentului, oprit la `moment`, prin ruta pe care o folosește simulatorul."""
        if moment == self.clock:
            return
        response = self.client.put(
            "/v1/simulation/clock", json={"now": moment, "speed": 1, "running": False}
        )
        if response.status_code != 200:
            raise Unreachable(f"PUT /v1/simulation/clock: {response.status_code} {response.text}")
        if (response.json()["now"], response.json()["running"]) != (moment, False):
            broken(f"ceasul nu s-a oprit la {moment}: {response.json()}")
        self.clock = moment

    def read(
        self, figure: str, at: str, threshold: str, params: Params = (), fresh: bool = False
    ) -> dict:
        """O cifră la ora `at`; citită o singură dată pe modul, în afară de `fresh`."""
        key = (figure, at, threshold, params)
        if fresh or key not in self.kept:
            self.stop_clock(at)
            # Prognoza ține un calcul o secundă; aici fiecare citire trebuie să fie din bază.
            forecast._shared.kept.clear()
            with threshold_of(threshold):
                response = self.client.get(f"{PATH}/{figure}", params=dict(params))
            if response.status_code != 200:
                raise Unreachable(f"{figure} {params}: {response.status_code} {response.text}")
            if fresh:
                return response.json()
            self.kept[key] = response.json()
        return self.kept[key]


@dataclass
class Replay:
    api: Api
    deliveries: list[Delivery] = field(default_factory=list)
    live: dict[tuple[str, str], dict] = field(default_factory=dict)
    """Ocuparea citită în timpul rejucării, pe (moment, trecere)."""
    live_sensors: dict[tuple[str, str], dict] = field(default_factory=dict)
    """Contoarele porților citite în timpul rejucării, pe (moment, trecere)."""
    seconds: float = 0.0
    """Cât au durat ingestia și citirile din timpul ei."""


def _empty(dsn: str) -> None:
    """Baza demo adusă la starea de după încărcare, ca în fixture-ul `database` din conftest."""
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(
            "UPDATE tickets SET device_id = NULL, status = 'issued', registered_at = NULL"
        )
        for table in (
            "location_events",
            "sensor_readings",
            "queue_readings",
            "puppet_targets",
            "clock_anchors",
        ):
            connection.execute(f"DELETE FROM {table}")
        connection.execute("DELETE FROM tickets WHERE code NOT LIKE 'FF-DEMO-%'")
        connection.execute("DELETE FROM preferences")
        connection.execute("DELETE FROM devices")


@pytest.fixture(scope="module", autouse=True)
def stopwatch(request) -> Iterator[None]:
    """R10 pentru tot modulul: de la pregătirea primului test al modulului până la închiderea
    lui, deci cu toate testele care au rulat, în orice ordine. Depășirea pică la închidere."""
    started = time.monotonic()
    yield
    elapsed = time.monotonic() - started
    note(request, f"R10: modulul seratei de aur a durat {elapsed:.1f} s")
    if elapsed >= BUDGET_SECONDS:
        broken(f"R10: modulul a durat {elapsed:.1f} s, peste {BUDGET_SECONDS} s")


@pytest.fixture(scope="module")
def replay(golden, postgres_dsn, seeded_database) -> Iterator[Replay]:
    """Seara rejucată „live”, de la o bază goală: fluxul intră până la fiecare moment, ceasul se
    oprește acolo și se citește ocuparea, în ambele treceri. După ultimul moment toată seara
    este în bază, iar celelalte teste citesc din ea."""
    from festflow.main import app

    check_stream(golden)
    _empty(postgres_dsn)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(config, "DATABASE_URL", seeded_database)
        patch.setattr(config, "API_TOKEN", TOKEN)
        with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as client:
            started = time.monotonic()
            replay = Replay(Api(client))
            sent = 0
            for label, moment in golden.moments.items():
                replay.api.stop_clock(moment["at"])
                until = sent_by(golden.lines, moment["at"])
                replay.deliveries += deliver(client, golden.lines[sent:until])
                sent = until
                for threshold in PASSES:
                    replay.live[label, threshold] = replay.api.read(
                        "occupancy", moment["at"], threshold, fresh=True
                    )
                    replay.live_sensors[label, threshold] = replay.api.read(
                        "sensors", moment["at"], threshold, (("evening", EVENING),), fresh=True
                    )
            if sent != len(golden.lines):
                broken("ultimul moment trebuie să fie sfârșitul fluxului")
            replay.seconds = time.monotonic() - started
            yield replay
    _empty(postgres_dsn)


# --- Celulele comparate ---


@dataclass(frozen=True)
class Cell:
    """O cifră a backend-ului, exact cum a răspuns, și ce nu se potrivește cu cifra așteptată."""

    shown: object
    problems: list[str]


def _same(got, want) -> Cell:
    return Cell(got, [] if got == want else [f"așteptat {want!r}, primit {got!r}"])


def _estimate(shown: dict | None, want: int, threshold: str, partner: int | None = None) -> Cell:
    """Un `Estimate` față de `want` telefoane. Cu pragul din contract, 1–9 se ascund, iar o
    parte `ticket`/`promenade` se ascunde și când cealaltă are 1–9 (`partner`)."""
    if shown is None:
        return Cell(None, [f"lipsește (așteptat {want})"])
    if threshold == "contract" and (want in SMALL or partner in SMALL):
        return _same(shown, {"hidden": True})
    problems = _same(
        {key: shown.get(key) for key in ("hidden", "devices")}, {"hidden": False, "devices": want}
    ).problems
    people = shown.get("people")
    if type(people) is not int or people < 0:
        problems.append(f"`people` trebuie să fie un întreg >= 0 lângă `devices`: {shown!r}")
    return Cell(shown, problems)


def _breakdown(name: str, shown: dict | None, want: dict, threshold: str) -> dict[str, Cell]:
    shown = shown or {}
    return {
        f"{name} total": _estimate(shown.get("total"), want["total"], threshold),
        **{
            f"{name} {audience}": _estimate(
                shown.get(audience), want[audience], threshold, want[PARTNER[audience]]
            )
            for audience in PARTNER
        },
    }


def _occupancy(response: dict, zones: dict[str, dict], label: str, threshold: str) -> dict:
    shown = {zone["zone_id"]: zone["people"] for zone in response["zones"]}
    cells = {f"occupancy {label} zones": _same(sorted(shown), sorted(set(zones) - {PERIMETER}))}
    for zone, want in zones.items():
        people = response["inside"] if zone == PERIMETER else shown.get(zone)
        cells.update(_breakdown(f"occupancy {label} {zone}", people, want, threshold))
    return cells


def occupancy_cells(replay: Replay, golden: Golden, threshold: str, past: bool) -> dict:
    """R5 (`past=False`): după toată seara. R6 (`past=True`): ceasul mutat înapoi la celelalte
    momente, cu toată seara în bază."""
    cells = {}
    for label, moment in golden.moments.items():
        if (moment["at"] != golden.as_of) == past:
            response = replay.api.read("occupancy", moment["at"], threshold)
            cells.update(_occupancy(response, moment["zones"], label, threshold))
    return cells


def live_cells(replay: Replay, golden: Golden, threshold: str) -> dict:
    """Zonele și porțile, din `seara-mica.json`. Pe zone, telefoanele confirmate
    (`phone_devices`); la porți, intrările numărate (`gates_in`), egale cu suma citirilor `in`
    trimise până la moment. Perimetrul nu: fișierul are pentru el doar oamenii (`inside`, cu cei
    fără aplicație), nu telefoanele."""
    cells = {}
    for label, moment in golden.moments.items():
        response = replay.live[label, threshold]
        want = golden.engine["moments"][label]["phone_devices"]
        shown = {zone["zone_id"]: zone["people"]["total"] for zone in response["zones"]}
        cells[f"live {label} zones"] = _same(sorted(shown), sorted(want))
        cells[f"live {label} as_of"] = _same(response["as_of"], moment["at"])
        for zone, phones in want.items():
            cells[f"live {label} {zone}"] = _estimate(shown.get(zone), phones, threshold)
        # Intrările numărate la fiecare poartă până la moment, din citirile trimise până atunci.
        gates = {
            sensor["gate_id"]: sensor.get("total_in")
            for sensor in replay.live_sensors[label, threshold]["sensors"]
        }
        entered = golden.engine["moments"][label]["gates_in"]
        for gate, number in entered.items():
            cells[f"live {label} {gate} in"] = _same(gates.get(gate), number)
    return cells


def _dwell(shown: dict | None, want: dict, threshold: str, partner: int | None) -> Cell:
    if shown is None:
        return Cell(None, [f"lipsește (așteptat {want})"])
    keys = ("hidden", "visits", "devices", "avg_seconds", "median_seconds")
    got = {key: shown[key] for key in keys if key in shown}
    if threshold == "contract" and (want["devices"] in SMALL or partner in SMALL):
        return _same(got, {"hidden": True})
    return _same(got, {"hidden": False, **want})


def dwell_cells(replay: Replay, golden: Golden, threshold: str) -> dict:
    cells = {}
    expected = golden.expected["dwell"]
    for scope in SCOPES:
        params = (("audience", scope), ("evening", EVENING))
        response = replay.api.read("dwell", golden.as_of, threshold, params)
        shown = {zone["zone_id"]: zone for zone in response["zones"]}
        cells[f"dwell {scope} zones"] = _same(sorted(shown), sorted(set(expected) - {PERIMETER}))
        cells[f"dwell {scope} audience"] = _same(response["audience"], scope)
        for zone in sorted(set(expected) - {PERIMETER}):
            partner = expected[zone][PARTNER[scope]]["devices"] if scope in PARTNER else None
            cells[f"dwell {zone} {scope}"] = _dwell(
                shown.get(zone), expected[zone][scope], threshold, partner
            )
    return cells


def split_cells(replay: Replay, golden: Golden, threshold: str) -> dict:
    expected = golden.expected["visitor_split"]
    response = replay.api.read("visitor-split", golden.as_of, threshold, (("evening", EVENING),))
    series = response["series"]
    cells = {
        "split intervals": _same(
            [point["ends_at"] for point in series], [point["ends_at"] for point in expected]
        ),
        **_breakdown(
            "split now", response["now"], golden.moments["06:30"]["zones"][PERIMETER], threshold
        ),
    }
    for index, want in enumerate(expected):
        shown = series[index]["people"] if index < len(series) else None
        cells.update(_breakdown(f"split {want['ends_at']}", shown, want, threshold))
    return cells


def arrivals_cells(replay: Replay, golden: Golden, threshold: str) -> dict:
    """Sosirile măsurate (`actual`) sunt doar ale telefoanelor cu bilet; vezi `forecast.py`."""
    expected = golden.expected["arrivals"]["intervals"]
    response = replay.api.read("arrivals", golden.as_of, threshold, (("evening", EVENING),))
    points = response["intervals"]
    cells = {
        "arrivals intervals": _same(
            [point["starts_at"] for point in points], [point["starts_at"] for point in expected]
        ),
        "arrivals interval_minutes": _same(
            response["interval_minutes"], golden.expected["arrivals"]["interval_minutes"]
        ),
    }
    for index, want in enumerate(expected):
        shown = points[index].get("actual") if index < len(points) else None
        cells[f"arrivals {want['starts_at']} ticket"] = _estimate(shown, want["ticket"], threshold)
    return cells


# Câmpurile cu treceri numărate ale unui senzor; un senzor fără citiri în seară nu le are.
COUNTED = ("total", "total_in", "total_out", "last_5m")


def sensor_cells(replay: Replay, golden: Golden, threshold: str) -> dict:
    """Numărători la poartă, fără prag: aceleași în ambele treceri.

    Răspunsul are toți senzorii evenimentului. Cei pe care fluxul nu îi hrănește trebuie să
    fie fără treceri: în harta demo, `senzor-poarta-personal`, senzorul real de la intrarea
    personalului, pe care simulatorul nu îl joacă. Unul cu treceri ar fi o cifră fără sursă.
    """
    expected = golden.expected["sensors"]
    response = replay.api.read("sensors", golden.as_of, threshold, (("evening", EVENING),))
    shown = {sensor["sensor_id"]: sensor for sensor in response["sensors"]}
    counted = sorted(
        sensor_id for sensor_id, sensor in shown.items() if any(key in sensor for key in COUNTED)
    )
    cells = {
        "sensors listed": _same(sorted(set(expected) - set(shown)), []),
        "sensors with counts": _same(counted, sorted(expected)),
    }
    for sensor_id in sorted(set(shown) - set(expected)):
        unfed = {key: shown[sensor_id][key] for key in COUNTED if key in shown[sensor_id]}
        cells[f"sensors {sensor_id} unfed"] = _same(unfed, {})
    for sensor_id, want in expected.items():
        for direction in DIRECTIONS:
            cells[f"sensors {sensor_id} {direction}"] = _same(
                shown.get(sensor_id, {}).get(f"total_{direction}"), want[direction]
            )
    # Fluxul nu are citiri `unknown`, deci totalul unui senzor este suma celor două sensuri.
    for sensor_id in counted:
        sensor = shown[sensor_id]
        cells[f"sensors {sensor_id} total"] = _same(
            sensor.get("total"), sensor.get("total_in", 0) + sensor.get("total_out", 0)
        )
    return cells


CELLS: dict[str, Callable[[Replay, Golden, str], dict[str, Cell]]] = {
    "live": live_cells,
    "occupancy": lambda replay, golden, threshold: {
        **occupancy_cells(replay, golden, threshold, past=False),
        **occupancy_cells(replay, golden, threshold, past=True),
    },
    "dwell": dwell_cells,
    "split": split_cells,
    "arrivals": arrivals_cells,
    "sensors": sensor_cells,
}


def agree(cells: dict[str, Cell], threshold: str) -> None:
    """Toate celulele se potrivesc, în afară de diferențele cunoscute, care au testele lor."""
    problems = [
        f"{name}: {problem}"
        for name, cell in cells.items()
        if (threshold, name) not in KNOWN
        for problem in cell.problems
    ]
    assert not problems, f"{len(problems)} celule diferă:\n" + "\n".join(problems)


def known_cell(replay: Replay, golden: Golden, threshold: str, name: str) -> Cell:
    cells = CELLS[name.split()[0]](replay, golden, threshold)
    if name not in cells:
        raise LookupError(f"celula {name!r} nu există")
    return cells[name]


def compared(golden: Golden) -> list[tuple[str, str, Params]]:
    """Toate citirile comparate cu cifrele de după seară, fără cele din timpul rejucării."""
    evening = (("evening", EVENING),)
    return [
        *(("occupancy", moment["at"], ()) for moment in golden.moments.values()),
        *(("dwell", golden.as_of, (("audience", scope), *evening)) for scope in SCOPES),
        *((figure, golden.as_of, evening) for figure in EVENING_FIGURES),
    ]


def note(request: pytest.FixtureRequest, text: str) -> None:
    """Un rând în ieșirea lui pytest, și pe CI, unde nu se rulează cu `-s`."""
    capture = request.config.pluginmanager.getplugin("capturemanager")
    with capture.global_and_fixture_disabled() if capture else nullcontext():
        print(f"\n{text}")


# --- R0–R10 ---


def test_r0_the_stream_is_the_one_the_expected_figures_come_from(golden):
    assert STREAM.parent == EXPECTED.parent == Path(__file__).parents[2] / "simulator/tests/golden"
    check_stream(golden)


def test_r1_the_whole_stream_goes_in_through_the_public_routes(replay, golden, postgres_dsn):
    stream = golden.expected["stream"]
    wrong = [
        delivery
        for delivery in replay.deliveries
        if delivery.status != 200
        or delivery.body
        != (
            {"devices": delivery.size}
            if delivery.kind == "device"
            else {"accepted": delivery.size, "duplicates": 0, "rejected": []}
        )
    ]
    assert wrong == []
    accepted = Counter()
    for delivery in replay.deliveries:
        accepted[delivery.kind] += delivery.body[
            "devices" if delivery.kind == "device" else "accepted"
        ]
    assert accepted == {
        "device": stream["devices"],
        "event": sum(stream["events"].values()),
        "reading": stream["readings"],
    }
    # Doar citiri: cât a scris ingestia, pe fel de eveniment, și câte bilete au primit telefoanele.
    with psycopg.connect(postgres_dsn) as connection:
        kinds = dict(connection.execute("SELECT type, count(*) FROM location_events GROUP BY type"))
        tickets = connection.execute(
            "SELECT count(*) FROM tickets WHERE event_id = %s AND device_id IS NOT NULL", [EVENT]
        ).fetchone()[0]
        devices = connection.execute("SELECT count(*) FROM devices").fetchone()[0]
    assert kinds == stream["events"]
    assert (devices, tickets) == (stream["devices"], stream["ticket_devices"])


def test_r2_a_repeated_delivery_is_all_duplicates_and_changes_no_figure(replay, golden):
    api = replay.api
    before = {
        (key, threshold): api.read(*key[:2], threshold, key[2])
        for key in compared(golden)
        for threshold in PASSES
    }
    events = [line for line in golden.lines if kind(line) == "event"][:2000]
    readings = [line for line in golden.lines if kind(line) == "reading"]
    again = deliver(api.client, events + readings)
    assert [(delivery.status, delivery.body) for delivery in again] == [
        (200, {"accepted": 0, "duplicates": delivery.size, "rejected": []}) for delivery in again
    ]
    assert len(events) == 2000
    assert len(readings) == golden.expected["stream"]["readings"]
    assert sum(delivery.size for delivery in again) == len(events) + len(readings)
    after = {
        (key, threshold): api.read(*key[:2], threshold, key[2], fresh=True)
        for key, threshold in before
    }
    assert after == before


def test_r3_figures_are_read_at_the_end_of_the_stream_for_the_evening_asked(replay, golden):
    api = replay.api
    for figure, at, params in compared(golden):
        for threshold in PASSES:
            response = api.read(figure, at, threshold, params)
            assert response["as_of"] == at, (figure, threshold)
            if params:
                assert response["evening"] == EVENING, (figure, threshold)
    assert golden.as_of == golden.moments["06:30"]["at"] == "2025-07-13T03:30:00Z"
    api.stop_clock(golden.as_of)
    clock = api.client.get("/v1/clock").json()
    assert (clock["mode"], clock["running"], clock["now"]) == ("simulated", False, golden.as_of)


def _without_evening(params: Params) -> Params:
    return tuple(param for param in params if param[0] != "evening")


def _evening_reads(golden: Golden, figure: str) -> list[tuple[str, Params]]:
    """Citirile unei figuri care primesc `evening`: `dwell` pe fiecare public."""
    return [(at, params) for name, at, params in compared(golden) if name == figure]


@pytest.mark.parametrize("figure", EVENING_FIGURES)
def test_r3_without_evening_the_backend_reads_the_next_evening_as_the_contract_says(
    replay, golden, figure
):
    """Contractul de acum (parametrul `evening`): între seri, implicit este următoarea."""
    for at, params in _evening_reads(golden, figure):
        for threshold in PASSES:
            assert replay.api.read(figure, at, threshold, _without_evening(params))["evening"] == (
                NEXT_EVENING
            )


@pytest.mark.parametrize(
    "figure",
    [
        pytest.param(
            figure,
            marks=pytest.mark.xfail(
                strict=True,
                raises=AssertionError,
                reason=(
                    "#69: backend-ul urmează contractul de acum (între seri, seara următoare); "
                    "testul așteaptă schimbarea de contract din #69 (implicit seara abia "
                    "încheiată, până la 12:00 local), nu un defect al backend-ului"
                ),
            ),
        )
        for figure in EVENING_FIGURES
    ],
)
def test_r3_without_evening_the_figures_are_those_of_the_evening_just_ended(replay, golden, figure):
    for at, params in _evening_reads(golden, figure):
        for threshold in PASSES:
            asked = replay.api.read(figure, at, threshold, params)
            default = replay.api.read(figure, at, threshold, _without_evening(params))
            assert default == asked, (figure, params, threshold)


def test_r4_the_threshold_edges_are_among_the_compared_cells(replay, golden):
    """Valorile 9, 10 și 11 apar printre celulele comparate, iar trecerea `exact` ajunge în
    aplicație: o zonă cu 1–9 telefoane este ascunsă într-o trecere și arătată în cealaltă."""
    counts = Counter()
    for moment in golden.moments.values():
        counts.update(number for zone in moment["zones"].values() for number in zone.values())
    for moment in golden.engine["moments"].values():
        counts.update(moment["phone_devices"].values())
    counts.update(
        scopes[scope]["devices"]
        for zone, scopes in golden.expected["dwell"].items()
        if zone != PERIMETER
        for scope in SCOPES
    )
    counts.update(point[part] for point in golden.expected["visitor_split"] for part in PARTNER)
    counts.update(point["total"] for point in golden.expected["visitor_split"])
    counts.update(point["ticket"] for point in golden.expected["arrivals"]["intervals"])
    assert all(counts[edge] for edge in (9, 10, 11)), {edge: counts[edge] for edge in (9, 10, 11)}

    label, zone, number = next(
        (label, zone, phones)
        for label, moment in golden.engine["moments"].items()
        for zone, phones in moment["phone_devices"].items()
        if phones in SMALL
    )
    shown = {
        threshold: next(
            item["people"]["total"]
            for item in replay.live[label, threshold]["zones"]
            if item["zone_id"] == zone
        )
        for threshold in PASSES
    }
    assert shown["contract"] == {"hidden": True}
    assert (shown["exact"]["hidden"], shown["exact"]["devices"]) == (False, number)


@pytest.mark.parametrize("threshold", PASSES)
def test_r5_occupancy_after_the_evening(replay, golden, threshold):
    agree(occupancy_cells(replay, golden, threshold, past=False), threshold)


@pytest.mark.parametrize("threshold", PASSES)
def test_r6_live_occupancy_equals_the_phones_the_engine_confirmed(replay, golden, threshold):
    """Fluxul tăiat la fiecare moment cu `sent_by`, ca în `test_golden_export.py`."""
    agree(live_cells(replay, golden, threshold), threshold)


@pytest.mark.parametrize("threshold", PASSES)
def test_r6_occupancy_at_a_past_moment_with_the_clock_moved_back(replay, golden, threshold):
    """API-ul nu are un parametru `at`; ceasul oprit se mută înapoi, cu toată seara în bază."""
    agree(occupancy_cells(replay, golden, threshold, past=True), threshold)


@pytest.mark.parametrize("threshold", PASSES)
def test_r7_dwell_per_zone_and_audience(replay, golden, threshold):
    """`/dwell` nu are perimetrul: îl refuză ca zonă și nu îl pune în listă."""
    agree(dwell_cells(replay, golden, threshold), threshold)


@pytest.mark.parametrize("threshold", PASSES)
def test_r8_arrivals_per_interval(replay, golden, threshold):
    """API-ul dă sosirile măsurate doar pentru telefoanele cu bilet; `total`, `promenade` și
    `outside_evening` nu au corespondent."""
    agree(arrivals_cells(replay, golden, threshold), threshold)


@pytest.mark.parametrize("threshold", PASSES)
def test_r8_visitor_split_at_the_end_of_each_interval(replay, golden, threshold):
    agree(split_cells(replay, golden, threshold), threshold)


@pytest.mark.parametrize("threshold", PASSES)
def test_r8_sensor_totals_per_gate_and_direction(replay, golden, threshold):
    agree(sensor_cells(replay, golden, threshold), threshold)


def known_params(expected: bool) -> list:
    """Câte un caz pe diferență deschisă; cel `expected` așteaptă cifra simulatorului, deci
    pică până se rezolvă diferența. Fără nicio diferență rămâne un singur caz, `niciuna`, fără
    marcaj, care trece: o listă goală ar face din test un „skipped” care nu verifică nimic."""
    if not KNOWN:
        return [pytest.param(None, None, id="niciuna")]
    return [
        pytest.param(
            pass_,
            name,
            id=f"{pass_}-{name}",
            marks=(
                [pytest.mark.xfail(strict=True, raises=AssertionError, reason=known.reason)]
                if expected
                else []
            ),
        )
        for (pass_, name), known in KNOWN.items()
    ]


@pytest.mark.parametrize("threshold, name", known_params(expected=False))
def test_r8_known_disagreement_keeps_the_backend_answer(replay, golden, threshold, name):
    """Cât diferența este deschisă, backend-ul dă exact cifra observată, nu alta."""
    if name is None:
        return
    assert known_cell(replay, golden, threshold, name).shown == KNOWN[threshold, name].answered


@pytest.mark.parametrize("threshold, name", known_params(expected=True))
def test_r8_known_disagreement_against_the_expected_figure(replay, golden, threshold, name):
    if name is None:
        return
    assert known_cell(replay, golden, threshold, name).problems == []


def test_r9_every_compared_figure_is_marked_simulated(replay, golden):
    responses = [
        replay.api.read(figure, at, threshold, params)
        for figure, at, params in compared(golden)
        for threshold in PASSES
    ]
    responses += [*replay.live.values(), *replay.live_sensors.values()]
    assert [response["simulated"] for response in responses] == [True] * len(responses)


def test_r10_the_replay_fits_in_the_budget(replay):
    """Ingestia și citirile din timpul ei; modulul întreg se verifică la închiderea lui, în
    `stopwatch`."""
    assert replay.seconds < BUDGET_SECONDS
