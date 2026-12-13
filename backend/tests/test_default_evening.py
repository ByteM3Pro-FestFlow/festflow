"""Seara implicită și fereastra citirilor (contracts/README.md, „Seara implicită”).

Serile evenimentului demo: 2025-07-10 … 2025-07-13, fiecare de la 18:00 la 06:00, ora
`Europe/Bucharest` (UTC+3 în iulie). Între seri, seara abia încheiată rămâne până la 12:00 ora
locală, adică 09:00 UTC; de atunci, următoarea. Coloana așteptată este calculată separat, cu
zoneinfo, după textul regulii, nu după cod.
"""

from datetime import date, datetime

import pytest
from psycopg.rows import namedtuple_row

from festflow.services import clock, figures
from tests.test_figures import EVENT, PATH, PERIMETER, Night, enter
from tests.test_queues import COOLER, TOILET, queued
from tests.test_queues import send as send_queues
from tests.test_sensors import ARENA, EST, VEST, counted, send

MOMENTS = [
    ("2025-07-09T12:00:00Z", "2025-07-10"),  # înainte de prima seară
    ("2025-07-12T08:59:59Z", "2025-07-11"),  # 11:59:59 pe 12 iulie: încă seara de 11
    ("2025-07-12T09:00:00Z", "2025-07-12"),  # 12:00 pe 12 iulie: următoarea
    ("2025-07-12T14:30:00Z", "2025-07-12"),
    ("2025-07-12T14:59:59Z", "2025-07-12"),  # o secundă înainte de `starts_at`
    ("2025-07-12T15:00:00Z", "2025-07-12"),  # exact `starts_at`
    ("2025-07-12T21:00:00Z", "2025-07-12"),  # în curs, la miezul nopții
    ("2025-07-13T02:59:59Z", "2025-07-12"),
    ("2025-07-13T03:00:00Z", "2025-07-12"),  # exact `ends_at`: rămâne până la 12:00
    ("2025-07-13T03:15:00Z", "2025-07-12"),
    ("2025-07-13T08:59:59Z", "2025-07-12"),
    ("2025-07-13T09:00:00Z", "2025-07-13"),  # 12:00 pe 13 iulie
    ("2025-07-14T09:00:00Z", "2025-07-13"),  # după ultima seară rămâne ultima
    ("2026-12-13T10:00:00Z", "2025-07-13"),  # ceasul în modul `real`
]
LATE = "2025-07-13T03:15:00Z"  # 06:15 pe 13 iulie, cât simularea mai rulează


def utc(text):
    return datetime.fromisoformat(text)


def clock_at(monkeypatch, moment):
    """Ceasul simulat oprit la un moment UTC."""
    now = utc(moment)

    async def current(_):
        return clock.Clock(now=now, wall_now=now, simulated=True)

    monkeypatch.setattr(clock, "current", current)


def get(api, path, **params):
    response = api.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def demo_nights(database):
    timezone = database.execute("SELECT timezone FROM events WHERE id = %s", (EVENT,)).fetchone()
    with database.cursor(row_factory=namedtuple_row) as cursor:
        rows = cursor.execute(
            "SELECT evening, starts_at, ends_at FROM evenings WHERE event_id = %s"
            " ORDER BY starts_at",
            (EVENT,),
        ).fetchall()
    return figures.windows(rows, timezone[0])


# --- Regula, direct ---


@pytest.mark.parametrize("moment, evening", MOMENTS)
def test_the_rule_on_the_demo_evenings(database, moment, evening):
    night = figures.choose(demo_nights(database), None, utc(moment))
    assert night.evening == date.fromisoformat(evening)


def test_an_explicit_evening_always_wins(database):
    nights = demo_nights(database)
    night = figures.choose(nights, date(2025, 7, 11), utc(LATE))
    assert night.evening == date(2025, 7, 11)
    assert figures.choose(nights, date(2025, 7, 20), utc(LATE)) is None


def test_the_windows_of_the_demo_evenings(database):
    noon = [utc(f"2025-07-{day}T09:00:00Z") for day in (11, 12, 13)]
    assert [(night.opens_at, night.closes_at) for night in demo_nights(database)] == [
        (figures.FIRST_OPENING, noon[0]),
        (noon[0], noon[1]),
        (noon[1], noon[2]),
        (noon[2], figures.LAST_CLOSING),
    ]


def row(evening, starts_at, ends_at):
    return figures.Night(date.fromisoformat(evening), utc(starts_at), utc(ends_at), None, None)


def test_an_evening_ending_at_noon_or_later_gives_way_at_once():
    nights = figures.windows(
        [
            # Se încheie la 12:00 ora locală, apoi la 13:00.
            row("2025-07-10", "2025-07-10T15:00:00Z", "2025-07-11T09:00:00Z"),
            row("2025-07-11", "2025-07-11T15:00:00Z", "2025-07-12T10:00:00Z"),
            row("2025-07-12", "2025-07-12T15:00:00Z", "2025-07-13T03:00:00Z"),
        ],
        "Europe/Bucharest",
    )
    assert [night.closes_at for night in nights[:2]] == [
        utc("2025-07-11T09:00:00Z"),
        utc("2025-07-12T10:00:00Z"),
    ]


def test_an_evening_starting_before_noon_takes_over_at_its_start():
    # Contractul nu spune; seara în curs are întâietate, deci trecerea vine la 10:00 ora locală.
    nights = figures.windows(
        [
            row("2025-07-10", "2025-07-10T15:00:00Z", "2025-07-11T03:00:00Z"),
            row("2025-07-11", "2025-07-11T07:00:00Z", "2025-07-12T03:00:00Z"),
        ],
        "Europe/Bucharest",
    )
    assert nights[0].closes_at == utc("2025-07-11T07:00:00Z")
    assert figures.choose(nights, None, utc("2025-07-11T07:00:00Z")).evening == date(2025, 7, 11)


# --- Regula, prin API ---


@pytest.mark.parametrize("moment, evening", MOMENTS[:-1])
def test_the_routes_follow_the_rule(api, monkeypatch, moment, evening):
    clock_at(monkeypatch, moment)
    assert get(api, f"{PATH}/dwell")["evening"] == evening
    assert get(api, f"{PATH}/sensors")["evening"] == evening


def test_with_the_real_clock_the_last_evening(api):
    # Fără ancore, ceasul este cel real: decembrie 2026, deci evenimentul demo este în trecut.
    assert get(api, f"{PATH}/dwell")["evening"] == "2025-07-13"
    assert get(api, f"{PATH}/sensors")["evening"] == "2025-07-13"


def test_an_explicit_evening_through_the_routes(api, monkeypatch):
    clock_at(monkeypatch, LATE)
    assert get(api, f"{PATH}/dwell", evening="2025-07-11")["evening"] == "2025-07-11"
    assert get(api, f"{PATH}/sensors", evening="2025-07-11")["evening"] == "2025-07-11"
    assert api.get(f"{PATH}/sensors", params={"evening": "2025-07-20"}).status_code == 404


# --- Fusul orar ---


@pytest.fixture
def winter_event(database):
    """Un eveniment iarna (București, UTC+2), cu serile până la 05:00 ora locală.

    12:00 ora locală este 10:00 UTC. Un decalaj fix de +3, ca vara, ar da 09:00, iar
    `ends_at + 6h` tot 09:00: ambele greșite.
    """
    event = "test-fus-orar"
    database.execute(
        "INSERT INTO events (id, name, timezone, starts_at, ends_at, venue_name, venue_location,"
        " approach_thresholds_m, simulated) VALUES (%s, 'Test', 'Europe/Bucharest', %s, %s,"
        " 'Test', ST_SetSRID(ST_MakePoint(28.64, 43.96), 4326), '{}', true)",
        (event, utc("2026-01-10T16:00:00Z"), utc("2026-01-12T03:00:00Z")),
    )
    database.execute(
        "INSERT INTO evenings (event_id, evening, starts_at, ends_at) VALUES"
        " (%s, '2026-01-10', '2026-01-10T16:00:00Z', '2026-01-11T03:00:00Z'),"
        " (%s, '2026-01-11', '2026-01-11T16:00:00Z', '2026-01-12T03:00:00Z')",
        (event, event),
    )
    try:
        yield event
    finally:
        database.execute("DELETE FROM evenings WHERE event_id = %s", (event,))
        database.execute("DELETE FROM events WHERE id = %s", (event,))


@pytest.mark.parametrize(
    "moment, evening",
    [
        ("2026-01-11T03:00:00Z", "2026-01-10"),  # 05:00, exact `ends_at`
        ("2026-01-11T09:00:00Z", "2026-01-10"),  # 11:00: aici greșesc și +3, și `ends_at + 6h`
        ("2026-01-11T09:59:59Z", "2026-01-10"),
        ("2026-01-11T10:00:00Z", "2026-01-11"),  # 12:00 ora locală
    ],
)
def test_noon_comes_from_the_timezone(api, monkeypatch, winter_event, moment, evening):
    clock_at(monkeypatch, moment)
    assert get(api, f"/v1/events/{winter_event}/dwell")["evening"] == evening
    assert get(api, f"/v1/events/{winter_event}/sensors")["evening"] == evening


# --- Celelalte rute, la 06:15 pe 13 iulie ---


@pytest.fixture
def late(api, monkeypatch):
    """Seara de 12 iulie după 06:00: oameni intrați aproape de sfârșit, porți numărate și după."""
    night = Night(api, monkeypatch)
    clock_at(monkeypatch, LATE)
    ticketed = night.phones(20, enter(PERIMETER, "05:50"), enter("arena", "06:02"), ticket=True)
    night.phones(10, enter(PERIMETER, "05:50"))
    send(
        api,
        counted(VEST, 150, "05:55"), counted(EST, 100, "05:55", "unknown"),
        # După 06:00: ține tot de seara de 12 iulie.
        counted(ARENA, 100, "06:05"),
    )  # fmt: skip
    night.ticketed = ticketed
    return night


# 100 / 20 cu bilet; promenada (150 + 100 / 2 − 20 × 5) / 10.
LATE_SCALING = [
    {
        "audience": "ticket", "factor": 5.0, "basis": "sensors", "reference_count": 100,
        "sample_entries": {"hidden": False, "value": 20},
    },
    {
        "audience": "promenade", "factor": 10.0, "basis": "sensors", "reference_count": 100,
        "sample_entries": {"hidden": False, "value": 10},
    },
]  # fmt: skip
LATE_INSIDE = {
    "total": {"hidden": False, "people": 200, "devices": 30},
    "ticket": {"hidden": False, "people": 100, "devices": 20},
    "promenade": {"hidden": False, "people": 100, "devices": 10},
}


def test_after_six_every_route_gives_the_same_evening(late):
    api = late.api
    assert get(api, f"{PATH}/data-quality")["scaling"] == LATE_SCALING
    assert get(api, f"{PATH}/occupancy")["inside"] == LATE_INSIDE
    split = get(api, f"{PATH}/visitor-split")
    assert (split["evening"], split["now"]) == ("2025-07-12", LATE_INSIDE)
    sensors = get(api, f"{PATH}/sensors")
    assert sensors["evening"] == "2025-07-12"
    totals = {sensor["sensor_id"]: sensor.get("total") for sensor in sensors["sensors"]}
    assert (totals[VEST], totals[EST], totals[ARENA]) == (150, 100, 100)
    for route in ("dwell", "arrivals", "approach-rings", "forecast"):
        assert get(api, f"{PATH}/{route}")["evening"] == "2025-07-12", route
    stats = late.stats(late.ticketed[0])
    assert (stats["evening"], stats["in_venue"]) == ("2025-07-12", True)
    # Cu seara cerută, aceleași cifre ca fără ea.
    assert get(api, f"{PATH}/sensors", evening="2025-07-12") == sensors
    assert get(api, f"{PATH}/visitor-split", evening="2025-07-12") == split
    # Seara de 13 iulie nu are încă nicio citire.
    following = get(api, f"{PATH}/sensors", evening="2025-07-13")["sensors"]
    assert all("total" not in sensor for sensor in following)


def test_queues_after_six_keep_the_evening(api, monkeypatch):
    clock_at(monkeypatch, LATE)
    send_queues(
        api,
        queued(TOILET, 4, "22:00"),  # seara de 12 iulie, înainte de 06:00
        queued(COOLER, 6, "06:10"),  # după 06:00
    )
    assert sorted(queue["poi_id"] for queue in get(api, f"{PATH}/queues")["queues"]) == [
        COOLER,
        TOILET,
    ]


# --- Fereastra citirilor ---

# Câte o citire la Vest, cu numărători diferite, ca fiecare sumă să arate ce citiri a adunat.
WINDOW_READINGS = [
    (1, "2025-07-09T12:00:00Z"),  # înainte de 12:00 de după prima seară: prima
    (2, "2025-07-11T08:59:59Z"),  # 11:59:59 pe 11 iulie: tot prima
    (4, "2025-07-11T09:00:00Z"),  # 12:00 pe 11 iulie: a doua
    (8, "2025-07-12T08:59:59Z"),  # 11:59:59 pe 12 iulie: seara de 11
    (16, "2025-07-12T09:00:00Z"),  # 12:00 pe 12 iulie: seara de 12
    (32, "2025-07-13T03:10:00Z"),  # 06:10 pe 13 iulie: seara de 12
    (64, "2025-07-13T09:00:00Z"),  # 12:00 pe 13 iulie: ultima
    (128, "2025-07-21T03:00:00Z"),  # o săptămână după ultima: tot ultima
]


@pytest.mark.parametrize(
    "now, evening, total",
    [
        ("2025-07-21T12:00:00Z", "2025-07-10", 1 + 2),
        ("2025-07-21T12:00:00Z", "2025-07-11", 4 + 8),
        ("2025-07-21T12:00:00Z", "2025-07-12", 16 + 32),
        ("2025-07-21T12:00:00Z", "2025-07-13", 64 + 128),
        # Seara implicită are aceleași citiri; cele de după acum nu se știu încă.
        ("2025-07-21T12:00:00Z", None, 64 + 128),
        ("2025-07-13T03:15:00Z", None, 16 + 32),
        ("2025-07-13T03:15:00Z", "2025-07-13", None),
    ],
)
def test_a_gate_reading_belongs_to_the_evening_of_its_moment(api, monkeypatch, now, evening, total):
    clock_at(monkeypatch, now)
    send(api, *(counted(VEST, count, "23:00", measured_at=at) for count, at in WINDOW_READINGS))
    params = {"evening": evening} if evening else {}
    found = {
        sensor["sensor_id"]: sensor for sensor in get(api, f"{PATH}/sensors", **params)["sensors"]
    }
    assert found[VEST].get("total") == total


@pytest.mark.parametrize(
    "now, measured_at, present",
    [
        # Prima seară adună de la început.
        ("2025-07-10T20:00:00Z", "2025-07-09T12:00:00Z", True),
        ("2025-07-12T08:59:59Z", "2025-07-12T08:59:59Z", True),
        ("2025-07-13T03:15:00Z", "2025-07-12T08:59:59Z", False),  # a serii de 11
        ("2025-07-13T03:15:00Z", "2025-07-12T09:00:00Z", True),  # exact la trecere
        ("2025-07-13T03:15:00Z", "2025-07-13T03:10:00Z", True),  # după 06:00
        ("2025-07-13T09:00:00Z", "2025-07-13T03:10:00Z", False),  # de la 12:00, seara de 13
        ("2025-07-13T09:00:00Z", "2025-07-13T09:00:00Z", True),
        # O săptămână după ultima seară, tot ultima.
        ("2025-07-21T12:00:00Z", "2025-07-21T03:00:00Z", True),
        ("2025-07-21T12:00:00Z", "2025-07-13T08:59:59Z", False),
    ],
)
def test_a_queue_reading_belongs_to_the_evening_of_its_moment(
    api, monkeypatch, now, measured_at, present
):
    clock_at(monkeypatch, now)
    send_queues(api, queued(TOILET, 4, "23:00", measured_at=measured_at))
    found = [queue["measured_at"] for queue in get(api, f"{PATH}/queues")["queues"]]
    assert found == ([measured_at] if present else [])


# --- Factorul de scalare ---


def test_scaling_counts_both_sides_on_the_same_window(api, monkeypatch):
    """„Factorul de scalare se numără pe aceeași fereastră”: la 23:00 pe 12 iulie, fereastra
    serii începe la 12:00. O intrare la poartă și una din telefon la 17:30, înainte de
    `starts_at`, se numără amândouă; cele de la 11:30, din fereastra serii de 11, niciuna.
    """
    night = Night(api, monkeypatch)
    night.now("23:00")
    morning = "2025-07-12T08:30:00Z"  # 11:30 pe 12 iulie
    night.phones(20, enter(PERIMETER, "17:25"), enter("arena", "17:30"), ticket=True)
    night.phones(
        10,
        enter(PERIMETER, "17:25", occurred_at="2025-07-12T08:25:00Z"),
        enter("arena", "17:30", occurred_at=morning),
        ticket=True,
    )
    send(api, counted(ARENA, 100, "17:30"), counted(ARENA, 60, "17:30", measured_at=morning))
    [ticket, _] = get(api, f"{PATH}/data-quality")["scaling"]
    # Amândouă: 100 / 20 = 5. Doar poarta de la 11:30 ar fi dat 160 / 20 = 8, doar telefoanele
    # 100 / 30, amândouă 160 / 30.
    assert ticket == LATE_SCALING[0]
