"""Cozile de la standuri: primirea citirilor și coada de acum pe fiecare punct de interes.

Valorile așteptate sunt calculate de mână, în comentarii. Orele sunt cele locale ale serii de
12 iulie 2025, ca în `test_figures.py`; „acum” este 23:00.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from tests.test_figures import EVENT, PATH, Night, at, stamp
from tests.test_live import moment

COOLER, TOILET, LIDL = "partener-ursus-cooler", "toaleta-vest", "partener-lidl"


def queued(poi, waiting, when, **changes):
    """O citire de coadă la ora dată, pe ceasul evenimentului."""
    return {
        "reading_id": str(uuid4()), "poi_id": poi, "measured_at": stamp(when),
        "time_basis": "event", "waiting": waiting, "virtual": True, **changes,
    }  # fmt: skip


def post(api, *readings):
    response = api.post("/v1/queue-readings", json={"readings": list(readings)})
    assert response.status_code == 200, response.text
    return response.json()


def send(api, *readings):
    assert post(api, *readings) == {"accepted": len(readings), "duplicates": 0, "rejected": []}


def answer(api, event=EVENT):
    response = api.get(f"/v1/events/{event}/queues")
    assert response.status_code == 200, response.text
    return response.json()


def queues(api):
    return {queue["poi_id"]: queue for queue in answer(api)["queues"]}


@pytest.fixture
def night(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("23:00")
    return night


# --- Răspunsul ---


def test_a_queue_carries_the_point_from_the_map_and_the_latest_reading(api, night):
    send(api, queued(COOLER, 12, "22:58", wait_seconds=540), queued(TOILET, 2, "22:59"))
    assert answer(api) == {
        "event_id": EVENT,
        "as_of": stamp("23:00"),
        "simulated": True,
        "queues": [
            {
                "poi_id": COOLER, "name": "Ursus Cooler", "category": "activation",
                "zone_id": "perimetru", "brand": "Ursus", "waiting": 12, "wait_seconds": 540,
                # 540 s = 9 minute, peste 8: `busy`. Nicio citire mai veche: `steady`.
                "level": "busy", "trend": "steady", "measured_at": stamp("22:58"), "status": "ok",
            },
            {
                # Toaleta nu are partener, iar citirea nu are așteptare: câmpurile lipsesc.
                "poi_id": TOILET, "name": "Toaletă", "category": "toilet", "zone_id": "perimetru",
                "waiting": 2, "level": "free", "trend": "steady", "measured_at": stamp("22:59"),
                "status": "ok",
            },
        ],
    }  # fmt: skip


def test_queues_are_ordered_by_poi_id_and_only_points_that_sent_something_appear(api, night):
    send(api, queued(TOILET, 1, "22:59"), queued(LIDL, 1, "22:59"), queued(COOLER, 1, "22:59"))
    # 177 de puncte în hartă, trei cu citiri; ordinea este a id-ului, nu a sosirii.
    assert [queue["poi_id"] for queue in answer(api)["queues"]] == [LIDL, COOLER, TOILET]
    assert queues(api)[LIDL]["zone_id"] == "muzeul-planetelor"


def test_no_readings_is_an_empty_list_and_an_unknown_event_is_404(api, night):
    assert answer(api) == {
        "event_id": EVENT, "as_of": stamp("23:00"), "simulated": False, "queues": [],
    }  # fmt: skip
    assert api.get("/v1/events/alt-festival/queues").status_code == 404


def test_real_readings_on_a_real_clock_are_not_simulated(api, night):
    send(api, queued(TOILET, 2, "22:59", virtual=False))
    assert answer(api)["simulated"] is False
    night.now("23:00", simulated=True)
    assert answer(api)["simulated"] is True


def test_small_counts_are_never_hidden(api, night):
    # Sub 10 oameni, dar este o numărătoare într-un punct, nu un grup de telefoane.
    send(api, queued(TOILET, 1, "22:59"))
    assert queues(api)[TOILET]["waiting"] == 1


# --- Nivelul ---


@pytest.mark.parametrize(
    "waiting, level",
    # 0–3 `free`, 4–10 `moderate`, de la 11 `busy`.
    [(0, "free"), (3, "free"), (4, "moderate"), (10, "moderate"), (11, "busy")],
)
def test_level_without_an_estimated_wait_comes_from_people(api, night, waiting, level):
    send(api, queued(TOILET, waiting, "22:59"))
    assert queues(api)[TOILET]["level"] == level


@pytest.mark.parametrize(
    "wait_seconds, level",
    # Sub 180 s `free`, sub 480 s `moderate`, de la 480 s `busy`.
    [(0, "free"), (179, "free"), (180, "moderate"), (479, "moderate"), (480, "busy")],
)
def test_level_with_an_estimated_wait_comes_from_the_wait(api, night, wait_seconds, level):
    # 50 de oameni ar fi `busy`, 0 ar fi `free`: așteptarea hotărăște, nu numărul.
    waiting = 50 if level == "free" else 0
    send(api, queued(TOILET, waiting, "22:59", wait_seconds=wait_seconds))
    assert queues(api)[TOILET]["level"] == level
    assert queues(api)[TOILET]["wait_seconds"] == wait_seconds


def test_level_follows_the_latest_reading_only(api, night):
    # Citirea veche avea așteptare; ultima nu are, deci nivelul iese din cei 5 oameni.
    send(api, queued(TOILET, 20, "22:50", wait_seconds=900), queued(TOILET, 5, "22:59"))
    queue = queues(api)[TOILET]
    assert (queue["level"], queue["waiting"]) == ("moderate", 5)
    assert "wait_seconds" not in queue


# --- Tendința ---


@pytest.mark.parametrize(
    "before, now, trend",
    # Diferența față de acum 5 minute: +2 urcă, −2 scade, ±1 și 0 stau pe loc.
    [(6, 8, "rising"), (8, 6, "falling"), (6, 7, "steady"), (7, 6, "steady"), (6, 6, "steady")],
)
def test_trend_compares_with_five_minutes_earlier(api, night, before, now, trend):
    send(api, queued(TOILET, before, "22:54"), queued(TOILET, now, "22:59"))
    assert queues(api)[TOILET]["trend"] == trend


def test_trend_without_an_earlier_reading_is_steady(api, night):
    send(api, queued(TOILET, 30, "22:59"))
    assert queues(api)[TOILET]["trend"] == "steady"


def test_trend_takes_the_reading_closest_to_five_minutes_earlier(api, night):
    # Ultima: 22:59, 10 oameni; ținta este 22:54. Citirile mai vechi: 22:58 (10, la 4 minute de
    # țintă), 22:55 (3, la 1 minut), 22:50 (20, la 4 minute). Se compară cu 22:55: 10 − 3 = +7.
    send(
        api,
        queued(TOILET, 20, "22:50"), queued(TOILET, 3, "22:55"), queued(TOILET, 10, "22:58"),
        queued(TOILET, 10, "22:59"),
    )  # fmt: skip
    assert queues(api)[TOILET]["trend"] == "rising"


def test_trend_at_equal_distance_takes_the_newer_reading(api, night):
    # Ținta 22:54; 22:52 (2 oameni) și 22:56 (9 oameni) sunt amândouă la 2 minute. Se ia 22:56:
    # 10 − 9 = +1, `steady`. Cu 22:52 ar fi ieșit +8, `rising`.
    send(api, queued(TOILET, 2, "22:52"), queued(TOILET, 9, "22:56"), queued(TOILET, 10, "22:59"))
    assert queues(api)[TOILET]["trend"] == "steady"


def test_trend_ignores_readings_more_than_ten_minutes_older(api, night):
    # 22:48 este cu 11 minute înaintea ultimei: prea veche, deci nu există cu ce compara.
    send(api, queued(TOILET, 0, "22:48"), queued(TOILET, 30, "22:59"))
    assert queues(api)[TOILET]["trend"] == "steady"
    # 22:49 este la exact 10 minute: se compară, 30 − 0 = +30.
    send(api, queued(COOLER, 0, "22:49"), queued(COOLER, 30, "22:59"))
    assert queues(api)[COOLER]["trend"] == "rising"


# --- Starea ---


def received(database, when, *readings):
    """Mută ora reală la care serverul a primit citirile."""
    for reading in readings:
        database.execute(
            "UPDATE queue_readings SET received_at = %s WHERE id = %s", (when, reading["reading_id"])
        )


def test_a_queue_silent_for_more_than_five_minutes_has_no_data(api, night, database):
    old, edge = queued(TOILET, 0, "22:54:59"), queued(COOLER, 0, "22:55")
    send(api, old, edge)
    # Primite acum o oră reală: rămâne de judecat doar vârsta de pe ceasul evenimentului.
    received(database, at("22:00"), old, edge)
    answered = queues(api)
    # 5 minute și o secundă de tăcere: fără date, cu ultimele valori cunoscute.
    assert answered[TOILET]["status"] == "no_data"
    assert (answered[TOILET]["waiting"], answered[TOILET]["measured_at"]) == (0, stamp("22:54:59"))
    # Exact 5 minute: încă la zi.
    assert answered[COOLER]["status"] == "ok"


def test_a_reading_from_the_future_is_skipped(api, night):
    send(api, queued(TOILET, 4, "22:59"), queued(TOILET, 40, "23:01"), queued(COOLER, 9, "23:01"))
    answered = queues(api)
    assert answered[TOILET]["waiting"] == 4
    assert COOLER not in answered
    night.now("23:02")
    assert queues(api)[TOILET]["waiting"] == 40
    assert queues(api)[COOLER]["waiting"] == 9


def test_readings_from_the_evening_before_do_not_count(api, night):
    # Seara de 11 iulie; în seara de 12, punctul nu a trimis încă nimic.
    reading = queued(TOILET, 7, "22:59")
    reading["measured_at"] = "2025-07-11T19:59:00Z"
    send(api, reading)
    assert queues(api) == {}


def test_at_the_same_moment_the_reading_received_last_wins(api, night, database):
    first, second = queued(TOILET, 3, "22:59"), queued(TOILET, 12, "22:59")
    send(api, first, second)
    received = datetime.now(UTC)
    for reading, seconds in ((first, 2), (second, 1)):
        database.execute(
            "UPDATE queue_readings SET received_at = %s WHERE id = %s",
            (received + timedelta(seconds=seconds), reading["reading_id"]),
        )
    assert queues(api)[TOILET]["waiting"] == 3


# --- Primirea ---


def test_a_resent_reading_is_a_duplicate_and_is_written_once(api, night, database):
    reading = queued(TOILET, 4, "22:59")
    send(api, reading)
    # Retrimisă, cu altă cifră: rămâne cea dintâi.
    again = post(api, {**reading, "waiting": 9}, {**reading, "waiting": 9})
    assert again == {"accepted": 0, "duplicates": 2, "rejected": []}
    assert database.execute("SELECT count(*) FROM queue_readings").fetchone() == (1,)
    assert queues(api)[TOILET]["waiting"] == 4


def test_the_reading_id_is_compared_without_case(api, night):
    reading = queued(TOILET, 4, "22:59")
    send(api, reading)
    again = post(api, {**reading, "reading_id": reading["reading_id"].upper()})
    assert again == {"accepted": 0, "duplicates": 1, "rejected": []}


def test_an_unknown_point_and_an_invalid_reading_are_rejected_without_the_rest(api, night):
    unknown = queued("stand-inventat", 4, "22:59")
    zone = queued("arena", 4, "22:59")  # o zonă nu este punct de interes
    negative = queued(TOILET, -1, "22:59")
    extra = queued(TOILET, 1, "22:59", count=3)
    good = queued(TOILET, 6, "22:59")
    assert post(api, unknown, zone, negative, extra, good, {"waiting": 2}) == {
        "accepted": 1,
        "duplicates": 0,
        "rejected": [
            {"id": negative["reading_id"], "reason": "invalid"},
            {"id": extra["reading_id"], "reason": "invalid"},
            {"id": "00000000-0000-0000-0000-000000000000", "reason": "invalid"},
            {"id": unknown["reading_id"], "reason": "unknown_poi"},
            {"id": zone["reading_id"], "reason": "unknown_poi"},
        ],
    }
    assert queues(api)[TOILET]["waiting"] == 6


def test_a_batch_has_between_one_and_five_hundred_readings(api, night):
    assert api.post("/v1/queue-readings", json={"readings": []}).status_code == 422
    batch = [queued(TOILET, 1, "22:59") for _ in range(501)]
    assert api.post("/v1/queue-readings", json={"readings": batch}).status_code == 422
    assert post(api, *batch[:500])["accepted"] == 500


def test_readings_need_the_token(api):
    assert api.post("/v1/queue-readings", json={"readings": []}, headers={"Authorization": ""}).status_code == 401
    assert api.get(f"{PATH}/queues", headers={"Authorization": ""}).status_code == 401


# --- Golirea serii ---


def test_the_evening_reset_clears_the_queues(api, night, database):
    send(api, queued(TOILET, 4, "22:59"))
    assert api.post("/v1/simulation/reset").status_code == 204
    assert database.execute("SELECT count(*) FROM queue_readings").fetchone() == (0,)
    assert queues(api) == {}


# --- Ceasul real și ceasul evenimentului ---


def test_wall_readings_are_placed_on_the_event_clock(api, database):
    # Ceasul a pornit acum 10 minute reale la 18:00 (15:00 UTC) și merge de 10 ori mai repede:
    # acum este aproximativ 18:00 + 100 de minute = 19:40.
    wall = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=10)
    database.execute(
        "INSERT INTO clock_anchors (wall, event, speed, running) VALUES (%s, %s, %s, %s)",
        (wall, moment("2025-07-12T15:00:00Z"), 10, True),
    )

    def on_wall(waiting, seconds, **changes):
        at = (wall + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return queued(TOILET, waiting, "18:00", measured_at=at, time_basis="wall", virtual=False, **changes)

    # Citiri reale la 9 minute și la 9 minute și 30 de secunde după pornire: pe ceasul
    # evenimentului, 18:00 + 90 de minute = 19:30 și 18:00 + 95 de minute = 19:35. Așteptarea de
    # 30 de secunde reale face 300 pe ceasul evenimentului: 5 minute, `moderate`.
    send(api, on_wall(2, 540), on_wall(9, 570, wait_seconds=30))
    # Aceeași oră trimisă direct pe ceasul evenimentului cade în același loc.
    send(api, queued(COOLER, 5, "19:35"))
    answered = queues(api)
    assert answered[TOILET] == {
        "poi_id": TOILET, "name": "Toaletă", "category": "toilet", "zone_id": "perimetru",
        "waiting": 9, "wait_seconds": 300, "level": "moderate",
        # Față de 19:30, cu 5 minute înainte: 9 − 2 = +7.
        "trend": "rising", "measured_at": stamp("19:35"),
        # Acum este 19:40 și ceva, peste 5 minute de la ultima citire, dar serverul a primit-o
        # în clipa aceasta, deci coada este la zi.
        "status": "ok",
    }  # fmt: skip
    assert answered[COOLER]["measured_at"] == stamp("19:35")
    assert answer(api)["simulated"] is True


# --- La zi după ora primirii ---


def start(database, seconds_ago, event, speed, running=True):
    """O ancoră a ceasului pusă cu atâtea secunde reale în urmă."""
    database.execute(
        "INSERT INTO clock_anchors (wall, event, speed, running) VALUES (%s, %s, %s, %s)",
        (datetime.now(UTC) - timedelta(seconds=seconds_ago), moment(event), speed, running),
    )


def test_at_speed_720_a_queue_heard_in_the_last_15_real_seconds_is_fresh(api, database):
    # Ceasul a pornit acum 10 secunde reale la 18:00 (15:00 UTC), la viteza 720: acum este
    # 18:00 + 10 × 720 s = 20:00 și un minut de eveniment trece în 83 ms reale.
    start(database, 10, "2025-07-12T15:00:00Z", 720)
    heard, silent = queued(TOILET, 4, "19:00"), queued(COOLER, 4, "19:00")
    send(api, heard, silent)
    # Amândouă au 60 de minute pe ceasul evenimentului, adică 5 secunde reale: mult peste 5
    # minute. Prima a fost primită în clipa aceasta, deci este la zi. A doua, acum 20 de secunde
    # reale, peste 15: fără date.
    received(database, datetime.now(UTC) - timedelta(seconds=20), silent)
    answered = queues(api)
    assert answered[TOILET]["status"] == "ok"
    assert answered[COOLER]["status"] == "no_data"
    assert (answered[COOLER]["waiting"], answered[COOLER]["measured_at"]) == (4, stamp("19:00"))


def test_a_paused_clock_keeps_the_status_of_every_queue(api, database):
    # Pornit acum 120 de secunde reale la 18:00, la viteza 10, și oprit acum 60 de secunde: a
    # mers 60 × 10 = 600 s, deci a rămas la 18:10 (15:10 UTC).
    start(database, 120, "2025-07-12T15:00:00Z", 10)
    start(database, 60, "2025-07-12T15:10:00Z", 10, running=False)
    young, heard, silent = (
        queued(TOILET, 1, "18:08"), queued(COOLER, 2, "17:50"), queued(LIDL, 3, "17:50"),
    )  # fmt: skip
    send(api, young, heard, silent)
    now = datetime.now(UTC)
    # 18:08 este la 2 minute de 18:10: la zi pe ceasul evenimentului, oricând ar fi fost primită.
    received(database, now - timedelta(seconds=110), young)
    # 17:50 este la 20 de minute. Primită acum 65 de secunde reale, dintre care ceasul a mers
    # doar primele 5: 5 < 15, deci la zi, deși au trecut 65 de secunde.
    received(database, now - timedelta(seconds=65), heard)
    # Primită acum 80 de secunde reale, dintre care ceasul a mers 20: 20 ≥ 15, fără date.
    received(database, now - timedelta(seconds=80), silent)
    expected = {TOILET: "ok", COOLER: "ok", LIDL: "no_data"}
    assert {poi: queue["status"] for poi, queue in queues(api).items()} == expected
    assert answer(api)["as_of"] == "2025-07-12T15:10:00Z"
    # Cu încă o oră de pauză (primirea mutată cu o oră în urmă, odată cu ancorele) nu se schimbă
    # nimic: timpul de pauză nu se numără.
    database.execute("UPDATE clock_anchors SET wall = wall - interval '1 hour'")
    database.execute("UPDATE queue_readings SET received_at = received_at - interval '1 hour'")
    assert {poi: queue["status"] for poi, queue in queues(api).items()} == expected
