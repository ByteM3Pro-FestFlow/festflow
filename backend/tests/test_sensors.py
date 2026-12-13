"""Contoarele senzorilor, mesajul lor din fluxul live și factorul de scalare.

Valorile așteptate sunt calculate de mână, în comentarii. Orele sunt cele locale ale serii de
12 iulie 2025, ca în `test_figures.py`.
"""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from festflow.services import estimates, figures
from tests.conftest import REPO, run_command
from tests.test_figures import EVENT, HIDDEN, PATH, PERIMETER, Night, enter, leave, seen, shown, stamp
from tests.test_live import Stream, moment

VEST, EST, ARENA, STAFF = (
    f"senzor-poarta-{gate}" for gate in ("vest", "est", "arena", "personal")
)


def counted(sensor, count, when, direction="in", **changes):
    """O citire de 5 minute care se încheie la ora dată, pe ceasul evenimentului."""
    return {
        "id": str(uuid4()), "sensor_id": sensor, "measured_at": stamp(when), "time_basis": "event",
        "window_seconds": 300, "count": count, "direction": direction, "virtual": True,
        **changes,
    }  # fmt: skip


def send(api, *readings):
    result = api.post("/v1/sensor-readings", json={"readings": list(readings)}).json()
    assert result == {"accepted": len(readings), "duplicates": 0, "rejected": []}


def sensors(api, **params):
    response = api.get(f"{PATH}/sensors", params=params)
    assert response.status_code == 200, response.text
    return {sensor["sensor_id"]: sensor for sensor in response.json()["sensors"]}


def figures_of(sensor):
    names = ("status", "total", "total_in", "total_out", "last_5m")
    return {name: sensor[name] for name in names if name in sensor}


@pytest.fixture
def night(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("23:00")
    return night


def anchor(database, wall, event, speed, running):
    database.execute(
        "INSERT INTO clock_anchors (wall, event, speed, running) VALUES (%s, %s, %s, %s)",
        (wall, moment(event), speed, running),
    )


# --- Contoarele ---


def test_sensor_counts(night):
    send(
        night.api,
        counted(VEST, 40, "22:50"), counted(VEST, 5, "22:50", "out"), counted(VEST, 30, "22:55"),
        counted(VEST, 12, "23:00"), counted(VEST, 3, "23:00", "out"),
        # Încă nu s-a întâmplat.
        counted(VEST, 99, "23:05"),
        counted(EST, 20, "22:40", "unknown"), counted(EST, 7, "22:58", "unknown"),
        # Un semnal de viață fără sens nu ascunde sensul citirilor de dinainte.
        counted(ARENA, 100, "21:00"),
        counted(ARENA, 0, "22:59", "unknown", window_seconds=20),
    )  # fmt: skip
    counts = night.get(f"{PATH}/sensors")
    assert counts == {
        "event_id": EVENT,
        "evening": "2025-07-12",
        "as_of": stamp("23:00"),
        "simulated": True,
        "sensors": [
            {
                "sensor_id": VEST, "name": "Senzor Acces rapid Vest", "gate_id": "poarta-vest",
                "zone_id": PERIMETER, "access": "public",
                "location": {"lat": 43.96691, "lon": 28.641131}, "virtual": True, "status": "ok",
                "last_reading_at": stamp("23:00"),
                # 40 + 30 + 12 intrări și 5 + 3 ieșiri; după 22:55 s-au încheiat 12 și 3.
                "total": 90, "total_in": 82, "total_out": 8, "last_5m": 15,
            },
            {
                "sensor_id": EST, "name": "Senzor Acces rapid Est", "gate_id": "poarta-est",
                "zone_id": PERIMETER, "access": "public",
                "location": {"lat": 43.9621063, "lon": 28.6457782}, "virtual": True, "status": "ok",
                "last_reading_at": stamp("22:58"),
                # Doar citiri fără sens: 20 + 7, fără intrări și ieșiri separate.
                "total": 27, "last_5m": 7,
            },
            {
                "sensor_id": ARENA, "name": "Senzor Poarta Arenei", "gate_id": "poarta-arena",
                "zone_id": "arena", "access": "public",
                "location": {"lat": 43.9637215, "lon": 28.6435687}, "virtual": True, "status": "ok",
                "last_reading_at": stamp("22:59"),
                "total": 100, "total_in": 100, "total_out": 0, "last_5m": 0,
            },
            {
                # Senzorul real al echipei nu a trimis nimic: fără date, nu zero treceri.
                "sensor_id": STAFF, "name": "Senzor Intrare personal", "gate_id": "poarta-personal",
                "zone_id": PERIMETER, "access": "staff",
                "location": {"lat": 43.9624652, "lon": 28.6431743}, "virtual": False,
                "status": "no_data",
            },
        ],
    }  # fmt: skip


def test_the_time_before_the_first_concert_belongs_to_the_evening(night):
    send(
        night.api,
        # Porțile se deschid înainte de 18:00. Seara dinainte s-a încheiat la 06:00, dar
        # citirile ei se adună până la 12:00 ora locală (09:00 UTC), ca seara implicită.
        counted(VEST, 9, "17:30"),
        counted(VEST, 4, "17:30", measured_at="2025-07-12T02:00:00Z"),
        counted(VEST, 2, "17:30", measured_at="2025-07-12T03:00:00Z"),
        counted(VEST, 1, "17:30", measured_at="2025-07-12T03:00:01Z"),
    )
    assert figures_of(sensors(night.api)[VEST]) == {
        "status": "ok", "total": 9, "total_in": 9, "total_out": 0, "last_5m": 0,
    }  # fmt: skip
    # 05:00, 06:00 și 06:00:01 ora locală: 4 + 2 + 1.
    assert sensors(night.api, evening="2025-07-11")[VEST]["total"] == 7
    assert figures_of(sensors(night.api, evening="2025-07-13")[VEST]) == {"status": "ok"}
    assert night.api.get(f"{PATH}/sensors", params={"evening": "2025-07-20"}).status_code == 404
    assert night.api.get("/v1/events/alt/sensors").status_code == 404


def test_a_silent_sensor_has_no_data_and_a_pause_changes_nothing(api, database):
    now = datetime.now(UTC).replace(microsecond=0)

    def received(sensor, seconds_ago):
        database.execute(
            "UPDATE sensor_readings SET received_at = %s WHERE sensor_id = %s",
            (now - timedelta(seconds=seconds_ago), sensor),
        )

    def statuses():
        found = sensors(api)
        return [found[sensor]["status"] for sensor in (VEST, EST, ARENA)]

    # Ceasul merge de 10 minute reale, de la 18:00, la 10×.
    anchor(database, now - timedelta(minutes=10), "2025-07-12T15:00:00Z", 10, True)
    send(api, counted(VEST, 8, "18:30"), counted(EST, 8, "18:30"))
    received(VEST, 90)
    received(EST, 30)
    assert statuses() == ["no_data", "ok", "no_data"]
    # Trecerile serii rămân; ultimele 5 minute ale unui senzor care tace nu se cunosc.
    assert figures_of(sensors(api)[VEST]) == {
        "status": "no_data", "total": 8, "total_in": 8, "total_out": 0,
    }  # fmt: skip

    # Simularea stă de 5 minute. Vest trimisese cu 30 s înainte de oprire, Est cu 90 s.
    anchor(database, now - timedelta(minutes=5), "2025-07-12T15:50:00Z", 10, False)
    received(VEST, 5 * 60 + 30)
    received(EST, 5 * 60 + 90)
    assert statuses() == ["ok", "no_data", "no_data"]
    # O viteză schimbată în timpul pauzei nu o reîncepe.
    anchor(database, now - timedelta(minutes=1), "2025-07-12T15:50:00Z", 72, False)
    assert statuses() == ["ok", "no_data", "no_data"]
    # Senzorul real trimite și în pauză.
    send(api, counted(ARENA, 0, "18:40", "unknown"))
    assert statuses() == ["ok", "no_data", "ok"]
    # Simularea a pornit din nou acum 20 s. Timpul cât a stat nu este tăcere: Vest a tăcut
    # 30 + 20 = 50 s, Est 90 + 20 = 110 s.
    anchor(database, now - timedelta(seconds=20), "2025-07-12T15:50:00Z", 72, True)
    assert statuses() == ["ok", "no_data", "ok"]
    # Cu 45 s înainte de oprire ar fi fost 45 + 20 = 65 s.
    received(VEST, 5 * 60 + 45)
    assert statuses() == ["no_data", "no_data", "ok"]


def test_the_real_sensor_lands_in_the_simulated_evening(api, database):
    # Ceasul a pornit acum 10 minute reale de la 18:00, la 10×: acum este 19:40.
    wall = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=10)
    anchor(database, wall, "2025-07-12T15:00:00Z", 10, True)

    def real(count, direction, seconds, sensor=STAFF):
        at = (wall + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return counted(
            sensor, count, "18:00", direction,
            measured_at=at, time_basis="wall", window_seconds=20, virtual=False,
        )  # fmt: skip

    passed = {180: real(3, "in", 180), 480: real(4, "in", 480), 590: real(2, "out", 590)}
    send(api, *passed.values(), real(0, "unknown", 595))
    for seconds, item in passed.items():
        # Serverul le-a primit când au fost măsurate.
        database.execute(
            "UPDATE sensor_readings SET received_at = %s WHERE id = %s",
            (wall + timedelta(seconds=seconds), item["id"]),
        )
    send(api, real(1, "in", 595, VEST))
    found = sensors(api)
    staff = found[STAFF]
    assert (staff["virtual"], staff["access"]) == (False, "staff")
    # 595 s reale la 10× sunt 5950 s: 18:00 + 1 h 39 min 10 s.
    assert staff["last_reading_at"] == "2025-07-12T16:39:10Z"
    # Ultimele 5 minute ale senzorului real sunt reale: cei 4 de acum 2 minute și cei 2 de acum
    # 10 s, nu și cei 3 de acum 7 minute. Pe ceasul evenimentului, 2 minute reale sunt 20, deci
    # cei 4 ar fi dispărut deja.
    assert figures_of(staff) == {
        "status": "ok", "total": 9, "total_in": 7, "total_out": 2, "last_5m": 6,
    }  # fmt: skip
    # Un senzor virtual pe hartă devine real odată cu prima citire reală.
    assert (found[VEST]["virtual"], found[EST]["virtual"]) == (False, True)
    assert api.get(f"{PATH}/sensors").json()["simulated"] is True


def test_the_staff_entrance_comes_from_the_map(database):
    rows = database.execute("SELECT id, access, virtual FROM sensors ORDER BY map_order").fetchall()
    assert rows == [
        (VEST, "public", True), (EST, "public", True), (ARENA, "public", True),
        (STAFF, "staff", False),
    ]  # fmt: skip


def test_the_migration_marks_the_staff_entrance_without_the_seed(database, seeded_database):
    # O bază adusă la zi fără să se reîncarce datele demo: coloana apare cu `public` peste tot.
    run_command(seeded_database, "alembic", "downgrade", "650ea005f75b")
    run_command(seeded_database, "alembic", "upgrade", "head")
    rows = database.execute("SELECT id, access FROM sensors ORDER BY map_order").fetchall()
    assert rows == [(VEST, "public"), (EST, "public"), (ARENA, "public"), (STAFF, "staff")]


# --- Câmpurile de siguranță ale numărătorii (#402), primite și încă nepăstrate ---

SURE = {"people_now": 2, "inferred_count": 1, "saturated": False}
READING_COLUMNS = "id, sensor_id, measured_at, time_basis, window_seconds, count, direction, virtual"


def ingest(api, *readings):
    response = api.post("/v1/sensor-readings", json={"readings": list(readings)})
    assert response.status_code == 200, response.text
    return response.json()


def test_the_new_fields_change_no_row_and_no_response(night, database):
    plain = [counted(VEST, 40, "22:50"), counted(VEST, 3, "22:58", "out"), counted(EST, 7, "22:59")]
    reads = (f"{PATH}/sensors", f"{PATH}/data-quality", f"{PATH}/occupancy")

    def snapshot():
        rows = database.execute(f"SELECT {READING_COLUMNS} FROM sensor_readings ORDER BY id").fetchall()
        return rows, [night.api.get(path).content for path in reads]

    send(night.api, *plain)
    before = snapshot()
    database.execute("DELETE FROM sensor_readings")
    send(night.api, *({**reading, **SURE} for reading in plain))
    # Aceleași rânduri și aceiași octeți: nicio cheie nouă, niciun `null`.
    assert snapshot() == before
    sensor_keys = set().union(*(sensor.keys() for sensor in sensors(night.api).values()))
    assert sensor_keys.isdisjoint({"people_now", "inferred_total", "saturated", "calibration"})


@pytest.mark.parametrize(
    "changes",
    [
        {"people_now": 4},
        {"people_now": -1},
        {"people_now": "2"},
        {"people_now": None},
        {"saturated": "true"},
        {"saturated": 1},
        {"inferred_count": 5},
        {"inferred_count": -1},
    ],
    ids=lambda changes: None,
)
def test_a_bad_new_field_rejects_only_its_reading(night, database, changes):
    bad, good = counted(VEST, 4, "22:50", **changes), counted(VEST, 4, "22:55")
    assert ingest(night.api, bad, good) == {
        "accepted": 1, "duplicates": 0, "rejected": [{"id": bad["id"], "reason": "invalid"}],
    }  # fmt: skip
    assert database.execute("SELECT count(*) FROM sensor_readings").fetchone() == (1,)


def test_inferred_count_may_equal_count(night):
    send(night.api, counted(VEST, 4, "22:50", inferred_count=4, people_now=0, saturated=True))


@pytest.mark.parametrize(
    "path", sorted((REPO / "contracts/examples/sensor-readings").glob("*.json")), ids=lambda p: p.stem
)
def test_valid_contract_examples_are_not_invalid(night, path):
    content = json.loads(path.read_text())
    readings = content.get("readings", [content])
    assert ingest(night.api, *readings)["rejected"] == []


@pytest.mark.parametrize(
    "path",
    sorted((REPO / "contracts/examples/invalid/sensor-readings").glob("*.json")),
    ids=lambda p: p.stem,
)
def test_invalid_contract_examples_are_rejected(night, path):
    invalid = json.loads(path.read_text())
    assert ingest(night.api, invalid)["rejected"] == [{"id": invalid["id"], "reason": "invalid"}]


# --- Fluxul live ---


def test_the_stream_sends_sensors_at_start_and_at_every_reading(night, monkeypatch, database):
    send(night.api, counted(VEST, 40, "22:50"))
    stream = Stream(night.api, monkeypatch)
    first, passed = stream.until("sensors")
    assert "aggregates_updated" not in passed
    assert first == night.get(f"{PATH}/sensors")
    assert set(stream.names(4)) <= {"positions", "aggregates_updated", "agent"}

    send(night.api, counted(STAFF, 1, "22:59", window_seconds=20, virtual=False))
    update, passed = stream.until("sensors")
    assert set(passed) == {"positions"}
    assert figures_of(update["sensors"][3]) == {
        "status": "ok", "total": 1, "total_in": 1, "total_out": 0, "last_5m": 1,
    }  # fmt: skip
    # Un semnal de viață nu schimbă nicio cifră, dar este o citire nouă.
    send(night.api, counted(STAFF, 0, "22:59", "unknown", window_seconds=20, virtual=False))
    again, _ = stream.until("sensors")
    assert again == update
    assert set(stream.names(3)) == {"positions"}

    # Vest a trimis ultima oară la 23:00:30, ora reală: la 23:02 a tăcut de peste un minut.
    database.execute(
        "UPDATE sensor_readings SET received_at = %s WHERE sensor_id = %s",
        (moment("2025-07-12T20:00:30Z"), VEST),
    )
    stream.until("sensors")
    night.now("23:02")
    silent, _ = stream.until("sensors")
    assert figures_of(silent["sensors"][0]) == {
        "status": "no_data", "total": 40, "total_in": 40, "total_out": 0,
    }  # fmt: skip


# --- Factorul de scalare ---


def scaling(night):
    async def load():
        async with night.api.app.state.engine.connect() as connection:
            return (await figures.load_snapshot(connection, EVENT)).scaling

    return {
        scale.audience: scale.model_dump(exclude_none=True) for scale in night.api.portal.call(load)
    }


def factor(value, reference, sample):
    return {
        "factor": value, "basis": "sensors", "reference_count": reference,
        "sample_entries": {"hidden": False, "value": sample},
    }  # fmt: skip


def no_factor(audience, sample):
    return {"audience": audience, "factor": 1.0, "basis": "none", "sample_entries": sample}


NOBODY = {"hidden": False, "value": 0}


def evening_with_sensors(night):
    """20 de telefoane cu bilet în Arenă și 10 fără bilet pe promenadă, cu porțile numărate."""
    night.phones(20, enter(PERIMETER, "22:00"), enter("arena", "22:10"), seen("22:55"), ticket=True)
    night.phones(10, enter(PERIMETER, "22:00"), seen("22:55"))
    send(
        night.api,
        counted(ARENA, 100, "22:15"), counted(ARENA, 40, "22:15", "out"),
        counted(VEST, 150, "22:05"), counted(VEST, 30, "22:05", "out"),
        # O citire fără sens este jumătate intrări.
        counted(EST, 100, "22:05", "unknown"),
        # Pe la intrarea personalului nu trec vizitatori.
        counted(STAFF, 500, "22:05", window_seconds=20, virtual=False),
    )  # fmt: skip


def test_scaling_follows_the_gates(night):
    assert scaling(night) == {
        "ticket": no_factor("ticket", NOBODY), "promenade": no_factor("promenade", NOBODY)
    }
    evening_with_sensors(night)
    assert scaling(night) == {
        # 100 de intrări la Poarta Arenei, 20 de intrări ale telefoanelor cu bilet.
        "ticket": {"audience": "ticket", **factor(5.0, 100, 20)},
        # 150 + 100 / 2 = 200 la intrările în complex, din care 20 × 5 = 100 au bilet.
        "promenade": {"audience": "promenade", **factor(10.0, 100, 10)},
    }
    occupancy = night.get(f"{PATH}/occupancy")
    people = {"hidden": False, "people": 100, "devices": 20}
    assert occupancy["inside"] == {
        "total": {"hidden": False, "people": 200, "devices": 30},
        "ticket": people,
        "promenade": {"hidden": False, "people": 100, "devices": 10},
    }
    arena = occupancy["zones"][0]
    assert arena["people"] == {"total": people, "ticket": people, "promenade": shown(0)}
    assert (arena["load"], arena["trend"]) == (0.0033, "flat")  # 100 / 30.000
    split = night.get(f"{PATH}/visitor-split")
    assert split["now"] == occupancy["inside"]
    # Factorii serii se aplică și intervalelor ei de dinainte: la 22:15 erau aceleași telefoane.
    assert split["series"][16]["people"] == occupancy["inside"]
    # O seară fără citiri rămâne un indice relativ, dar `now` este cifra din ocupare.
    earlier = night.get(f"{PATH}/visitor-split", evening="2025-07-11")
    assert earlier["now"] == occupancy["inside"]
    assert night.get(f"{PATH}/sensors")["sensors"][3]["total"] == 500


def test_without_a_ticket_factor_both_audiences_share_the_gates(night):
    with_ticket = night.phones(40, enter(PERIMETER, "22:00"), seen("22:55"), ticket=True)
    night.phones(10, enter(PERIMETER, "22:00"), seen("22:55"))
    send(night.api, counted(VEST, 300, "22:05"), counted(EST, 200, "22:05"))
    # Poarta Arenei nu a trimis nimic. Dacă s-ar scădea 40 × 1, promenada ar ieși 460 / 10 = 46
    # și ar primi toți oamenii cu bilet fără aplicație. Împreună: 500 / (40 + 10) = 10.
    shared = factor(10.0, 500, 50)
    assert scaling(night) == {
        "ticket": {"audience": "ticket", **shared},
        "promenade": {"audience": "promenade", **shared},
    }
    assert night.get(f"{PATH}/occupancy")["inside"] == {
        "total": {"hidden": False, "people": 500, "devices": 50},
        "ticket": {"hidden": False, "people": 400, "devices": 40},
        "promenade": {"hidden": False, "people": 100, "devices": 10},
    }
    # Odată cu Poarta Arenei, împărțirea este cea din contract: 160 / 20 = 8 cu bilet, iar pe
    # promenadă (500 − 40 × 8) / 10 = 18. Totalul rămâne 40 × 8 + 10 × 18 = 500.
    for device in with_ticket[:20]:
        night.send(device, enter("arena", "22:10"))
    send(night.api, counted(ARENA, 160, "22:15"))
    assert scaling(night) == {
        "ticket": {"audience": "ticket", **factor(8.0, 160, 20)},
        "promenade": {"audience": "promenade", **factor(18.0, 180, 10)},
    }
    assert night.get(f"{PATH}/occupancy")["inside"]["total"]["people"] == 500


def test_a_gate_that_sent_nothing_tonight_leaves_no_reference(night):
    night.phones(22, enter(PERIMETER, "22:00"), seen("22:55"))
    send(night.api, counted(VEST, 330, "22:05"))
    # Estul nu a trimis nimic: 330 / 22 = 15 ar socoti și telefoanele intrate pe acolo, fără
    # oamenii de acolo. Fără reper întreg nu se dă factor.
    quiet = {"hidden": False, "value": 22}
    assert scaling(night)["promenade"] == no_factor("promenade", quiet)
    assert night.get(f"{PATH}/occupancy")["inside"]["total"] == shown(22)
    # Cu amândouă porțile: (330 + 110) / 22 = 20.
    send(night.api, counted(EST, 110, "22:05"))
    assert scaling(night)["promenade"] == {"audience": "promenade", **factor(20.0, 440, 22)}
    # Estul tace apoi, iar Vestul numără mai departe. Amândouă părțile se opresc la 22:05, deci
    # factorul rămâne cel de atunci, nu (330 + 110 + 500) / 33.
    send(night.api, counted(VEST, 500, "22:30"))
    night.phones(11, enter(PERIMETER, "22:20"), seen("22:55"))
    assert scaling(night)["promenade"] == {"audience": "promenade", **factor(20.0, 440, 22)}


def test_a_staff_gate_stays_out_even_if_the_column_is_wrong(night, database):
    evening_with_sensors(night)
    expected = scaling(night)
    database.execute("UPDATE sensors SET access = 'public' WHERE id = %s", (STAFF,))
    try:
        # Cele 500 de treceri de la intrarea personalului nu ajung în reperul promenadei.
        assert scaling(night) == expected
        assert expected["promenade"]["reference_count"] == 100
        assert sensors(night.api)[STAFF]["access"] == "staff"
    finally:
        database.execute("UPDATE sensors SET access = 'staff' WHERE id = %s", (STAFF,))


def test_both_sides_are_counted_up_to_the_same_moment(night):
    evening_with_sensors(night)
    # Zece oameni au intrat acum un minut: senzorul i-a numărat, telefoanele încă nu confirmă.
    night.phones(10, enter(PERIMETER, "22:59"), enter("arena", "22:59"), ticket=True)
    send(night.api, counted(ARENA, 60, "23:00"))
    # Până la 22:58 intră 3 din cele 5 minute ale ultimei citiri: 100 + 60 × 3 / 5 = 136,
    # față de cele 20 de telefoane intrate până atunci. Nealiniat ar fi ieșit 160 / 30.
    assert scaling(night)["ticket"] == {"audience": "ticket", **factor(6.8, 136, 20)}
    # Poarta de Est tace de la 22:05, deci nici Vestul nu se numără mai departe de atunci:
    # 200 − 20 × 6,8 = 64.
    send(night.api, counted(VEST, 90, "22:30"))
    night.phones(5, enter(PERIMETER, "22:20"), seen("22:55"))
    assert scaling(night)["promenade"] == {"audience": "promenade", **factor(6.4, 64, 10)}


def test_a_small_sample_gives_no_factor(night):
    night.phones(9, enter(PERIMETER, "22:00"), enter("arena", "22:10"), seen("22:55"), ticket=True)
    send(night.api, counted(ARENA, 300, "22:15"), counted(VEST, 300, "22:05"))
    # Nouă telefoane la 300 de treceri: nici factor, nici ceva din care să se afle eșantionul.
    # Eșantionul promenadei se ascunde odată cu el (regula perechii), chiar dacă este zero.
    assert scaling(night) == {
        "ticket": no_factor("ticket", HIDDEN), "promenade": no_factor("promenade", HIDDEN)
    }
    assert night.zone("occupancy", "arena")["people"]["total"] == HIDDEN
    night.phone(enter(PERIMETER, "22:00"), enter("arena", "22:10"), seen("22:55"), ticket=True)
    assert scaling(night)["ticket"] == {"audience": "ticket", **factor(30.0, 300, 10)}


def test_a_factor_is_never_under_one(night):
    night.phones(20, enter(PERIMETER, "22:00"), enter("arena", "22:10"), seen("22:55"), ticket=True)
    send(night.api, counted(ARENA, 10, "22:15"))
    assert scaling(night)["ticket"] == {"audience": "ticket", **factor(1.0, 10, 20)}
    assert night.zone("occupancy", "arena")["people"]["total"] == shown(20)


def test_a_phone_flickering_at_the_edge_is_one_entry(night):
    stay = [enter(PERIMETER, "22:00"), enter("arena", "22:10"), seen("22:55")]
    night.phones(19, *stay, ticket=True)
    # După GPS, telefonul iese 3 minute, fără să treacă prin poartă; apoi iese cu adevărat un
    # sfert de oră și se întoarce. Senzorul l-a numărat de două ori, nu de trei.
    night.phone(
        *stay, leave("arena", "22:20"), enter("arena", "22:23"),
        leave("arena", "22:30"), enter("arena", "22:45"), ticket=True,
    )  # fmt: skip
    send(night.api, counted(ARENA, 105, "22:50"))
    assert scaling(night)["ticket"] == {"audience": "ticket", **factor(5.0, 105, 21)}


# --- Ascundere ---


def test_a_hidden_part_cannot_be_computed_from_the_total():
    factors = {"ticket": 5.0, "promenade": 10.0}

    def total(ticket, promenade):
        people = estimates.breakdown({"ticket": ticket, "promenade": promenade}, factors)
        assert people.ticket.hidden == people.promenade.hidden
        return people.total.people, people.ticket.hidden

    # Nimic ascuns: 12 × 5 + 10 × 10.
    assert total(12, 10) == (160, False)
    assert total(0, 10) == (100, False)
    # Cu 12 × 5 + 3 × 10 = 90, din 90 de oameni și 15 telefoane ar ieși cele 3. Toate cele 15
    # se socotesc cu factorul părții mari, oricâte ar fi în partea mică.
    assert total(12, 3) == total(14, 1) == total(10, 5) == (75, True)
    assert total(3, 40) == (430, True)
    # Două părți mici: media factorilor, 12 × 7,5, oricum s-ar împărți cele 12.
    assert total(6, 6) == total(3, 9) == total(9, 3) == (90, True)
    # La fel pentru o cifră fără părți, cum este „au plecat în ultima oră”.
    assert estimates.estimate({"ticket": 12, "promenade": 3}, factors).people == 75
