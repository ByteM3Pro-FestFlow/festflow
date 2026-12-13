"""Prognoza și sosirile, cu preferințe și evenimente trimise prin API.

Valorile așteptate sunt calculate de mână, în comentarii. Orele sunt cele locale ale serii de
12 iulie 2025 (18:00–06:00). Programul serii, cu ferestrele din preferințe (30 de minute înainte
de primul favorit, 20 după ultimul):

    Badd G       18:00–18:30    fereastră 17:30–18:50
    Killa Fonic  19:05–19:45    fereastră 18:35–20:05
    NAV          21:10–22:25
    Lil Tecca    22:25–00:00
    A$AP Rocky   00:00–01:30    NAV + A$AP: 20:40–01:50
    Lil Baby     01:30–02:45

Un telefon fără niciun semnal se numără cu 0,9.
"""

import random
from bisect import bisect_left
from collections import Counter
from datetime import date, datetime, timedelta
from itertools import zip_longest
from types import SimpleNamespace
from uuid import uuid4

import pytest

from festflow.services import clock, estimates, forecast
from festflow.services.visits import Phone, Visit
from tests.test_sensors import counted, send
from tests.test_figures import EVENT, HIDDEN, PATH, PERIMETER, Night, at, enter, leave, seen, shown, stamp

ZERO = {"hidden": False, "people": 0, "devices": 0}


def some(people, devices):
    return {"hidden": False, "people": people, "devices": devices}


def approach(when, eta=None, distance=15000, **changes):
    event = {"type": "approach", "occurred_at": stamp(when), "distance_m": distance, **changes}
    return event if eta is None else {**event, "eta_seconds": eta}


class Evening(Night):
    def crowd(self, number, *favorites, ticket=True):
        """Telefoane virtuale cu bilet și favoriți, ca ale simulatorului."""
        devices = [str(uuid4()) for _ in range(number)]
        body = {
            "event_id": EVENT,
            "devices": [
                {"device_id": device, "has_ticket": ticket, "favorite_artist_ids": list(favorites)}
                for device in devices
            ],
        }
        assert self.api.post("/v1/simulation/devices", json=body).json() == {"devices": number}
        return devices

    def each(self, devices, *events):
        for device in devices:
            self.send(device, *events)

    def forecast(self, **params):
        return self.get(f"{PATH}/forecast", evening="2025-07-12", **params)

    def arrivals(self):
        return self.get(f"{PATH}/arrivals", evening="2025-07-12")

    def card(self, artist):
        [card] = self.forecast(artist_id=artist)["artists"]
        return {
            name: card.get(name)
            for name in (
                "status", "chosen", "inside", "on_time", "late", "not_departed",
                "expected_at_start", "actual_at_start",
            )  # fmt: skip
        }


@pytest.fixture
def night(api, monkeypatch):
    # Fiecare citire se calculează din nou; în producție, două cereri apropiate împart calculul.
    monkeypatch.setattr(forecast, "SHARED_SECONDS", 0)
    night = Evening(api, monkeypatch)
    night.now("20:50", simulated=True)
    return night


def curve(points, name):
    """Valorile unei curbe, după ora locală la care se termină intervalul."""
    by_end = {point["ends_at"]: point.get(name) for point in points}
    assert len(by_end) == 48

    def value(local):
        return by_end[stamp(local)]

    return value


def spans(value, first, last):
    """Valorile distincte de la sfârșiturile de interval dintre două ore, inclusiv."""
    moment, found = at(first), []
    while moment <= at(last):
        item = value((moment + timedelta(hours=3)).strftime("%H:%M"))
        if item not in found:
            found.append(item)
        moment += timedelta(minutes=15)
    return found


def card(status, chosen, inside=0, on_time=0, late=0, not_departed=0, expected=ZERO, actual=None):
    return {
        "status": status,
        "chosen": shown(chosen),
        "inside": shown(inside),
        "on_time": shown(on_time),
        "late": shown(late),
        "not_departed": shown(not_departed),
        "expected_at_start": expected,
        "actual_at_start": actual,
    }


def people(night):
    """Publicul serii: 97 de bilete și 15 telefoane de promenadă."""
    return {
        "badd": night.crowd(10, "badd-g"),
        "killa": night.crowd(10, "killa-fonic"),
        # Ordinea preferinței nu este ordinea orelor: fereastra pornește de la NAV.
        "inside": night.crowd(25, "asap-rocky", "nav"),
        "on_time": night.crowd(12, "asap-rocky", "nav"),
        "late": night.crowd(11, "asap-rocky", "nav"),
        "silent": night.crowd(12, "asap-rocky", "nav"),
        "no_favorites": night.crowd(5),
        # Favoriți doar din altă seară: fără fereastră pe 12 iulie.
        "other_evening": night.crowd(12, "yeat"),
        "promenade": night.crowd(15, ticket=False),
    }


def signals(groups):
    """Ce a trimis fiecare telefon până la 20:50."""
    return [
        (groups["killa"], [enter(PERIMETER, "18:40"), leave(PERIMETER, "20:20")]),
        (groups["inside"], [enter(PERIMETER, "20:30")]),
        (groups["on_time"], [approach("20:40", 900)]),  # ajunge la 20:55
        # Întâi părea că ajunge la 20:45, apoi traficul l-a mutat la 21:45: contează ultimul semn.
        (groups["late"], [approach("20:35", 600), approach("20:45", 3600, distance=3000)]),
        (groups["no_favorites"], [enter(PERIMETER, "20:00"), seen("20:40")]),
        (groups["promenade"], [enter(PERIMETER, "19:00"), seen("20:40")]),
    ]


def test_before_anyone_arrives_the_curve_comes_from_preferences(night):
    night.now("17:00", simulated=True)
    people(night)
    result = night.forecast()
    assert {key: result[key] for key in ("event_id", "evening", "as_of", "simulated", "interval_minutes")} == {
        "event_id": EVENT,
        "evening": "2025-07-12",
        "as_of": stamp("17:00"),
        "simulated": True,
        "interval_minutes": 15,
    }
    points = result["curve"]
    assert [point["starts_at"] for point in points[:2]] == [stamp("18:00"), stamp("18:15")]
    assert points[-1]["ends_at"] == stamp("06:00")
    predicted = curve(points, "predicted")
    # Badd G: 10 telefoane între 17:30 și 18:50, deci 9 oameni la 18:15 și 18:30.
    assert spans(predicted, "18:15", "18:30") == [some(9, 10)]
    # La 18:45 sunt și cei 10 ai lui Killa Fonic (din 18:35): 20 de telefoane, 18 oameni.
    assert predicted("18:45") == some(18, 20)
    assert spans(predicted, "19:00", "20:00") == [some(9, 10)]
    # Fereastra lui Killa Fonic se termină la 20:05, a celor 60 cu NAV începe la 20:40.
    assert spans(predicted, "20:15", "20:30") == [ZERO]
    assert spans(predicted, "20:45", "01:45") == [some(54, 60)]  # 60 × 0,9
    assert spans(predicted, "02:00", "06:00") == [ZERO]
    # Fără niciun semnal, prognoza corectată este cea din preferințe, iar măsurat nu există.
    assert [point["corrected"] for point in points] == [point["predicted"] for point in points]
    assert all("actual" not in point for point in points)
    peak = {"starts_at": stamp("20:30"), "ends_at": stamp("20:45"), "people": some(54, 60)}
    assert result["peak"] == {"predicted": peak, "corrected": peak}
    assert [item["performance_id"] for item in result["artists"]][:3] == [
        "2025-07-12-badd-g", "2025-07-12-candyboii", "2025-07-12-killa-fonic",
    ]  # fmt: skip
    assert len(result["artists"]) == 12
    assert result["artists"][0]["artist"] == {"artist_id": "badd-g", "name": "Badd G"}
    assert night.card("badd-g") == card("upcoming", 10, not_departed=10, expected=some(9, 10))
    assert night.card("nav") == card("upcoming", 60, not_departed=60, expected=some(54, 60))
    assert night.card("lil-tecca") == card("upcoming", 0)

    arrivals = night.arrivals()
    expected = curve(arrivals["intervals"], "predicted")
    # Începuturile ferestrelor: 17:30 (înaintea serii, deci în niciun interval, #292), 18:35 și
    # 20:40.
    assert expected("18:15") == ZERO
    assert expected("18:45") == some(9, 10)
    assert expected("20:45") == some(54, 60)
    assert sum(point["predicted"]["devices"] for point in arrivals["intervals"]) == 70
    # Cei 10 ai lui Badd G nu au intrat: în seria corectată sosesc cel mai devreme la `starts_at`,
    # deci în primul interval. Restul seriei corectate este cea prezisă.
    [first, *rest] = arrivals["intervals"]
    assert first["corrected"] == some(9, 10)
    assert [point["corrected"] for point in rest] == [point["predicted"] for point in rest]
    # Primii sunt așteptați la 17:30: nu în următoarele 30 de minute, ci în următoarea oră.
    assert (arrivals["next_15m"], arrivals["next_30m"], arrivals["next_60m"]) == (ZERO, ZERO, some(9, 10))


def check_evening_at_2050(night):
    result = night.forecast()
    points = result["curve"]
    actual = curve(points, "actual")
    assert spans(actual, "18:15", "18:30") == [ZERO]
    assert spans(actual, "18:45", "19:45") == [shown(10)]  # Killa Fonic, din 18:40
    assert spans(actual, "20:00", "20:15") == [shown(15)]  # și cei 5 fără favoriți, din 20:00
    # Cei 10 au plecat la 20:20; la 20:30 au intrat 25: 5 + 25.
    assert spans(actual, "20:30", "20:45") == [shown(30)]
    assert actual("21:00") == shown(30)  # intervalul în curs, la 20:50
    assert actual("21:15") is None

    corrected = curve(points, "corrected")
    # Intervalele trecute: ce se credea la sfârșitul fiecăruia. La 18:15 Badd G începuse, deci cei
    # 10 fără semnal nu mai erau așteptați; ai lui Killa Fonic erau așteptați abia la 18:35.
    assert spans(corrected, "18:15", "18:30") == [ZERO]
    assert spans(corrected, "18:45", "19:45") == [shown(10)]  # înăuntru din 18:40
    assert spans(corrected, "20:00", "20:15") == [shown(15)]  # 10 + 5 înăuntru
    # La 20:30: 5 + 25 înăuntru; cei 35 fără semnal erau așteptați abia la 20:40.
    assert corrected("20:30") == shown(30)
    # La 20:45: 30 înăuntru; 12 cu ETA 20:55 și 11 cu ETA 21:45 nu ajunseseră; cei 12 fără
    # semnal erau deja în fereastră: 30 + 12 × 0,9 = 40,8.
    assert corrected("20:45") == some(41, 42)
    # Acum, pentru 21:00: 5 + 25 înăuntru, 12 ajung la 20:55, 12 neplecați: 42 + 10,8.
    assert corrected("21:00") == some(53, 54)
    # Cei 5 fără favoriți mai sunt numărați 30 de minute, deci și la 21:15: 47,8 + 5.
    assert corrected("21:15") == some(53, 54)
    assert corrected("21:30") == some(48, 49)  # 25 + 12 + 10,8
    # De la 21:45 și cei 11 întârziați: 48 + 10,8.
    assert spans(corrected, "21:45", "01:45") == [some(59, 60)]
    assert spans(corrected, "02:00", "06:00") == [ZERO]
    assert curve(points, "predicted")("20:45") == some(54, 60)
    assert result["peak"] == {
        "predicted": {"starts_at": stamp("20:30"), "ends_at": stamp("20:45"), "people": some(54, 60)},
        "corrected": {"starts_at": stamp("21:30"), "ends_at": stamp("21:45"), "people": some(59, 60)},
        "actual": {"starts_at": stamp("20:15"), "ends_at": stamp("20:30"), "people": shown(30)},
    }

    # Concertele începute rămân la starea de la ora lor de start.
    assert night.card("badd-g") == card("ended", 10, not_departed=10, expected=some(9, 10), actual=ZERO)
    assert night.card("killa-fonic") == card("ended", 10, inside=10, expected=shown(10), actual=shown(10))
    assert night.card("oscar") == card("ended", 0, actual=ZERO)
    # NAV, la 21:10: 25 înăuntru, 12 ajung la 20:55, 11 la 21:45, 12 neplecați: 37 + 10,8.
    assert night.card("nav") == card(
        "upcoming", 60, inside=25, on_time=12, late=11, not_departed=12, expected=some(48, 49)
    )
    # A$AP Rocky, la 00:00: toți cei de pe drum ajung la timp: 48 + 10,8.
    assert night.card("asap-rocky") == card(
        "upcoming", 60, inside=25, on_time=23, not_departed=12, expected=some(59, 60)
    )

    arrivals = night.arrivals()
    assert arrivals["as_of"] == stamp("20:50")
    measured = curve(arrivals["intervals"], "actual")
    assert measured("18:45") == shown(10)
    assert measured("20:15") == HIDDEN  # cei 5 fără favoriți
    assert measured("20:45") == shown(25)
    assert measured("21:00") == ZERO
    assert measured("21:15") is None
    assert sum(point["actual"].get("devices", 0) for point in arrivals["intervals"][:12]) == 35
    expected = curve(arrivals["intervals"], "corrected")
    # Fiecare telefon o singură dată: unde a intrat sau unde este așteptat acum.
    assert spans(expected, "18:15", "18:30") == [ZERO]
    assert expected("18:45") == shown(10)  # intrați la 18:40
    assert expected("20:15") == HIDDEN  # cei 5 fără favoriți
    assert expected("20:45") == shown(25)  # intrați la 20:30
    assert expected("21:00") == some(23, 24)  # 12 la 20:55 și 12 neplecați: 12 + 10,8
    assert spans(expected, "21:15", "21:45") == [ZERO]
    assert expected("22:00") == shown(11)  # întârziații, la 21:45
    assert spans(expected, "22:15", "06:00") == [ZERO]
    # 10 + 5 + 25 sosiți și 12 + 12 + 11 așteptați; cei 10 ai lui Badd G nu mai vin.
    assert sum(point["corrected"].get("devices", 5) for point in arrivals["intervals"]) == 75
    assert (arrivals["next_15m"], arrivals["next_30m"]) == (some(23, 24), some(23, 24))
    assert arrivals["next_60m"] == some(34, 35)  # și cei 11 de la 21:45: 23 + 10,8


def test_eta_corrects_the_forecast(night):
    for devices, events in signals(people(night)):
        night.each(devices, *events)
    check_evening_at_2050(night)
    # Cu zece minute mai devreme, al doilea semn al întârziaților nu exista: păreau la timp.
    night.now("20:38", simulated=True)
    # 25 înăuntru, 11 pe drum (20:45), 24 fără semnal: 36 + 21,6.
    assert night.card("nav") == card(
        "upcoming", 60, inside=25, on_time=11, not_departed=24, expected=some(58, 60)
    )


def test_order_of_arrival_and_retries_do_not_matter(night):
    random.seed(14)
    batch = [
        {"id": str(uuid4()), "device_id": device, "time_basis": "event", **event}
        for devices, events in signals(people(night))
        for device in devices
        for event in events
    ]
    random.shuffle(batch)
    for start in range(0, len(batch), 40):
        night.api.post("/v1/location-events", json={"events": batch[start : start + 40]}).raise_for_status()
    again = night.api.post("/v1/location-events", json={"events": batch[:50]}).json()
    assert again == {"accepted": 0, "duplicates": 50, "rejected": []}
    check_evening_at_2050(night)


def test_a_late_event_corrects_the_forecast(night):
    groups = people(night)
    for devices, events in signals(groups):
        night.each(devices, *events)
    # Cei 12 de pe drum intraseră de fapt la 20:48, dar evenimentul a stat în coada offline.
    night.each(groups["on_time"], enter(PERIMETER, "20:48"))
    assert night.card("nav") == card(
        "upcoming", 60, inside=37, late=11, not_departed=12, expected=some(48, 49)
    )
    points = night.forecast()["curve"]
    assert curve(points, "actual")("21:00") == shown(42)
    assert curve(points, "corrected")("21:00") == some(53, 54)  # aceiași oameni, acum înăuntru
    arrivals = night.arrivals()
    # În intervalul în curs: 12 intrați și 12 neplecați încă așteptați.
    assert curve(arrivals["intervals"], "actual")("21:00") == shown(12)
    assert curve(arrivals["intervals"], "corrected")("21:00") == some(23, 24)
    assert arrivals["next_15m"] == some(11, 12)  # doar neplecații: 10,8


def test_an_evening_crossing_midnight(night):
    # Lil Tecca (22:25) și A$AP Rocky (00:00): fereastră 21:55–01:50.
    stayed = night.crowd(12, "lil-tecca", "asap-rocky")
    left = night.crowd(10, "lil-tecca", "asap-rocky")
    late = night.crowd(10, "lil-tecca", "asap-rocky")
    lost = night.crowd(11, "asap-rocky")  # fereastră 23:30–01:50
    silent = night.crowd(10, "asap-rocky", "lil-baby")  # fereastră 23:30–03:05
    night.each(stayed, enter(PERIMETER, "22:00"), seen("00:10"))
    night.each(left, enter(PERIMETER, "22:00"), leave(PERIMETER, "23:30"))
    night.each(late, approach("23:40", 1800), enter(PERIMETER, "00:12"))  # ETA 00:10
    night.each(lost, approach("23:00", 900))  # ETA 23:15, dar nu au mai intrat
    night.now("00:20", simulated=True)

    result = night.forecast()
    assert (result["evening"], result["as_of"]) == ("2025-07-12", "2025-07-12T21:20:00Z")
    # Lil Tecca, la 22:25: 22 înăuntru, 10 încă fără semnal.
    assert night.card("lil-tecca") == card(
        "ended", 32, inside=22, not_departed=10, expected=some(31, 32), actual=shown(22)
    )
    # A$AP Rocky, la 00:00: 12 înăuntru; 10 au plecat la 23:30; 10 au ETA 00:10; 11 nu au mai
    # apărut la 30 de minute după ETA; 10 fără semnal.
    assert night.card("asap-rocky") == card(
        "live", 53, inside=12, late=10, not_departed=10, expected=some(21, 22), actual=shown(12)
    )
    assert night.card("lil-baby") == card("upcoming", 10, not_departed=10, expected=some(9, 10))

    predicted = curve(result["curve"], "predicted")
    corrected = curve(result["curve"], "corrected")
    actual = curve(result["curve"], "actual")
    assert predicted("00:00") == some(48, 53)  # 53 × 0,9 = 47,7
    # La 23:45: 12 înăuntru; cei 11 cu ETA 23:15 mai erau crezuți (până la 23:45); 10 neplecați.
    assert corrected("23:45") == some(32, 33)  # 12 + 11 + 9
    # La 00:00: 12 înăuntru; cei 10 cu ETA 00:10 nu ajunseseră; neplecații au ratat începutul și
    # sunt așteptați abia la 01:00, pentru Lil Baby.
    assert corrected("00:00") == shown(12)
    assert actual("00:00") == shown(12)
    assert corrected("00:15") == shown(22)  # au intrat la 00:12
    assert actual("00:15") == shown(22)
    assert spans(corrected, "00:30", "00:45") == [shown(22)]
    assert spans(corrected, "01:00", "01:45") == [some(31, 32)]  # 22 + 9
    assert spans(corrected, "02:00", "03:00") == [some(9, 10)]
    assert spans(corrected, "03:15", "06:00") == [ZERO]
    assert actual("00:30") == shown(22)  # la 00:20
    assert actual("00:45") is None

    arrivals = night.arrivals()
    assert curve(arrivals["intervals"], "predicted")("23:45") == some(19, 21)  # 21 × 0,9 = 18,9
    assert curve(arrivals["intervals"], "actual")("00:15") == shown(10)
    assert curve(arrivals["intervals"], "corrected")("00:15") == shown(10)
    assert (arrivals["next_15m"], arrivals["next_30m"], arrivals["next_60m"]) == (ZERO, ZERO, some(9, 10))

    # Cine a plecat nu mai este așteptat, până nu pornește din nou spre locație.
    night.each(left, approach("00:15", 1200))  # ETA 00:35
    arrivals = night.arrivals()
    assert (arrivals["next_15m"], arrivals["next_30m"]) == (ZERO, shown(10))
    assert curve(night.forecast()["curve"], "corrected")("00:45") == shown(32)
    assert night.card("asap-rocky")["late"] == shown(10)  # cardul a rămas la 00:00


def test_eta_is_on_the_clock_of_the_phone(night, monkeypatch):
    # O secundă reală ține un minut din seară: 20:00 la ancoră, 20:50 după 50 de secunde.
    wall = at("12:00") + timedelta(days=518)
    anchor = clock.Anchor(wall=wall, event=at("20:00"), speed=60, running=True)

    async def current(_):
        return clock.Clock(
            now=at("20:50"), wall_now=wall + timedelta(seconds=50), simulated=True, anchors=(anchor,)
        )

    monkeypatch.setattr(clock, "current", current)

    def phones(number, *events):
        devices = night.phones(number, ticket=True, virtual=False)
        for device in devices:
            body = {"favorite_artist_ids": ["nav"]}
            night.api.put(f"/v1/devices/{device}/events/{EVENT}/preferences", json=body).raise_for_status()
            night.send(device, *events)

    sent = (wall + timedelta(seconds=40)).strftime("%Y-%m-%dT%H:%M:%SZ")  # 20:40 în seară
    # 35 de secunde reale de drum sunt 35 de minute din seară: ajunge la 21:15, după NAV (21:10).
    phones(10, approach("20:40", 35, occurred_at=sent, time_basis="wall"))
    # Fără ETA: 15 km la 10 m/s sunt 1.500 de secunde, deci ajunge la 21:05.
    phones(10, approach("20:40"))
    # Un semnal din viitorul telefonului nu spune nimic.
    phones(10, approach("20:55", 60))
    assert night.card("nav") == card(
        "upcoming", 30, on_time=10, late=10, not_departed=10, expected=some(19, 20)
    )


def test_small_groups_are_hidden(night):
    night.each(night.crowd(12, "nav"), enter(PERIMETER, "20:30"))
    night.each(night.crowd(3, "nav"), approach("20:40", 600))
    night.crowd(4, "ian")
    assert night.card("nav") == {
        **card("upcoming", 15, inside=12, expected=shown(15)),
        "on_time": HIDDEN,
    }
    assert night.card("ian") == {
        **card("upcoming", 4), "chosen": HIDDEN, "not_departed": HIDDEN, "expected_at_start": HIDDEN,
    }  # fmt: skip
    assert curve(night.forecast()["curve"], "actual")("21:00") == shown(12)
    assert night.arrivals()["next_15m"] == HIDDEN
    # Cu 3 telefoane de promenadă înăuntru, `visitor-split` ascunde ambele părți; la fel și aici,
    # altfel promenada s-ar afla scăzând din total.
    night.each(night.crowd(3, ticket=False), enter(PERIMETER, "20:46"))
    assert night.get(f"{PATH}/visitor-split", evening="2025-07-12")["now"]["ticket"] == HIDDEN
    result = night.forecast()
    assert curve(result["curve"], "actual")("21:00") == HIDDEN
    assert curve(result["curve"], "actual")("20:45") == shown(12)
    assert result["peak"]["actual"]["people"] == shown(12)


def test_people_are_phones_times_the_scaling_factor(night):
    inside = [enter(PERIMETER, "20:30"), enter("arena", "20:35")]
    night.each(night.crowd(20, "nav"), *inside)
    night.crowd(10, "nav")
    assert night.card("nav")["inside"] == shown(20)  # fără reper, un telefon este un om
    # Poarta Arenei a numărat 100 de intrări, față de 20 de telefoane cu bilet: factorul 5.
    send(night.api, counted("senzor-poarta-arena", 100, "20:40"))
    assert night.card("nav") == {
        "status": "upcoming",
        "chosen": some(150, 30),
        "inside": some(100, 20),
        "on_time": ZERO,
        "late": ZERO,
        "not_departed": some(50, 10),
        "expected_at_start": some(145, 30),  # (20 + 10 × 0,9) × 5
        "actual_at_start": None,
    }
    result = night.forecast()
    # Fereastra NAV: 20:40–22:45. Prezis: 30 × 0,9 × 5; corectat: (20 + 9) × 5.
    assert curve(result["curve"], "predicted")("21:15") == some(135, 30)
    assert curve(result["curve"], "corrected")("21:15") == some(145, 30)
    assert curve(result["curve"], "actual")("21:00") == some(100, 20)
    assert curve(result["curve"], "actual")("20:45") == some(100, 20)  # și intervalele trecute
    assert result["peak"]["actual"]["people"] == some(100, 20)
    assert night.arrivals()["next_15m"] == some(45, 10)  # 10 × 0,9 × 5


def test_a_small_group_cannot_be_found_from_the_curve(night):
    night.now("17:00", simulated=True)
    night.crowd(12, "asap-rocky")  # fereastră 23:30–01:50
    few = night.crowd(5, "lil-baby")  # fereastră 01:00–03:05
    assert night.card("lil-baby")["chosen"] == HIDDEN
    result, arrivals = night.forecast(), night.arrivals()
    for name in ("predicted", "corrected"):
        value = curve(result["curve"], name)
        # Cei 5 nu fac o treaptă de la 12 la 17 la 01:00 și nici una de 5 după 01:50.
        assert spans(value, "23:30", "01:45") == [some(11, 12)]  # 12 × 0,9 = 10,8
        assert spans(value, "02:00", "06:00") == [ZERO]
        assert sum(point[name]["devices"] for point in arrivals["intervals"]) == 12
    assert arrivals["next_60m"] == ZERO
    # Odată intrați, sunt măsurați: cifra lor se ascunde ca orice grup sub 10.
    night.now("01:10", simulated=True)
    night.each(few, enter(PERIMETER, "01:05"))
    assert curve(night.forecast()["curve"], "actual")("01:15") == HIDDEN
    assert curve(night.arrivals()["intervals"], "corrected")("01:15") == HIDDEN


def test_corrected_arrivals_count_each_phone_once(night):
    # ETA 21:35, apoi 22:30; nu au mai intrat. Lil Tecca a început la 22:25.
    night.each(night.crowd(10, "lil-tecca"), approach("21:30", 300), approach("22:20", 600))
    # ETA 18:50, intrați la 18:55.
    night.each(night.crowd(11, "killa-fonic"), approach("18:40", 600), enter(PERIMETER, "18:55"))
    # Intrați chiar la începutul unui interval.
    night.each(night.crowd(10, "oscar"), enter(PERIMETER, "19:45"))
    night.crowd(12, "asap-rocky")  # fără semnal: așteptați la 23:30
    night.now("22:40", simulated=True)
    arrivals = night.arrivals()
    expected = curve(arrivals["intervals"], "corrected")
    measured = curve(arrivals["intervals"], "actual")
    assert (expected("19:00"), measured("19:00")) == (shown(11), shown(11))
    assert (expected("20:00"), measured("20:00")) == (shown(10), shown(10))
    assert expected("22:45") == shown(10)  # ETA 22:30 a trecut de 10 minute: sosesc acum
    assert expected("23:45") == some(11, 12)  # 12 × 0,9 = 10,8
    # Nimeni nu apare de două ori: 11 + 10 sosiți, 10 pe drum, 12 neplecați.
    assert sum(point["corrected"]["devices"] for point in arrivals["intervals"]) == 43
    assert [arrivals[name] for name in ("next_15m", "next_30m", "next_60m")] == [
        shown(10), shown(10), some(21, 22),
    ]  # fmt: skip


def local(moment):
    """Ora locală a unui moment din răspuns, `"18:15"`."""
    return (datetime.fromisoformat(moment) + timedelta(hours=3)).strftime("%H:%M")


def arrived(intervals, name):
    """Valorile diferite de zero ale unei serii de sosiri, după ora locală a începutului."""
    return {
        local(point["starts_at"]): point[name]
        for point in intervals
        if point.get(name) not in (None, ZERO)
    }


def present(points, name):
    """Valorile diferite de zero ale unei curbe de prezență, după ora locală a sfârșitului."""
    return {
        local(point["ends_at"]): (point[name]["people"], point[name]["devices"])
        for point in points
        if point.get(name) not in (None, ZERO)
    }


def fill(first, last, people, devices):
    """Aceeași valoare la sfârșiturile de interval dintre două ore, inclusiv."""
    moment, values = at(first), {}
    while moment <= at(last):
        values[(moment + timedelta(hours=3)).strftime("%H:%M")] = (people, devices)
        moment += timedelta(minutes=15)
    return values


# Curba prezisă din ferestrele de mai jos, aceeași la orice oră: prezența nu se schimbă cu #292.
# Badd G (21, 17:30–18:50), Candyboii (12, 18:00–19:25), Killa Fonic (13, 18:35–20:05), IAN (29,
# 04:30–06:20, tăiat la 06:00), fiecare cu 0,9.
WINDOWS_PRESENT = {
    **fill("18:15", "18:30", 30, 33),  # 33 × 0,9 = 29,7
    "18:45": (41, 46),  # 46 × 0,9 = 41,4
    **fill("19:00", "19:15", 23, 25),  # Badd G a plecat: 25 × 0,9 = 22,5
    **fill("19:30", "20:00", 12, 13),
    **fill("04:30", "06:00", 26, 29),
}


def test_arrivals_count_only_what_happened_inside_the_evening(night):
    """#292: un interval `[starts_at, ends_at)` numără doar ce s-a întâmplat în el. Cine intră
    înaintea serii este înăuntru, dar nu este sosirea niciunui interval; la fel cine intră exact la
    `ends_at` sau după. Prezența, cifrele care privesc înainte și cardurile rămân cum erau."""
    groups = {
        "early": night.crowd(10, "badd-g"),  # fereastră 17:30–18:50
        "last_second": night.crowd(11, "badd-g"),
        "on_time": night.crowd(12, "candyboii"),  # fereastră 18:00–19:25
        "inside": night.crowd(13, "killa-fonic"),  # fereastră 18:35–20:05
        "last": night.crowd(14, "ian"),  # fereastră 04:30–06:20
        "after": night.crowd(15, "ian"),
    }
    night.each(groups["early"], enter(PERIMETER, "17:40"), leave(PERIMETER, "19:00"))
    night.each(groups["last_second"], enter(PERIMETER, "17:59:59"), leave(PERIMETER, "18:20"))
    night.each(groups["on_time"], enter(PERIMETER, "18:00"), leave(PERIMETER, "18:40"))
    night.each(groups["inside"], enter(PERIMETER, "18:07"), leave(PERIMETER, "18:31"))
    night.each(groups["last"], enter(PERIMETER, "05:59:59"), leave(PERIMETER, "06:20"))
    night.each(groups["after"], enter(PERIMETER, "06:00"), leave(PERIMETER, "06:20"))
    # Începuturile ferestrelor: 17:30 (înaintea serii, deci în niciun interval), 18:00 (exact
    # `starts_at`, deci în primul), 18:35 și 04:30.
    windows = {"18:00": some(11, 12), "18:30": some(12, 13), "04:30": some(26, 29)}

    # 17:00: nimeni nu a intrat; cei fără semnal sunt așteptați la începutul ferestrei.
    night.now("17:00", simulated=True)
    arrivals = night.arrivals()
    assert arrived(arrivals["intervals"], "predicted") == windows
    # Cei 21 ai lui Badd G sunt așteptați la 17:30 și nu au intrat: în seria corectată sosesc cel
    # mai devreme la `starts_at`, deci în primul interval, cu cei 12 de la 18:00 (33 × 0,9 = 29,7).
    assert arrived(arrivals["intervals"], "corrected") == {**windows, "18:00": some(30, 33)}
    assert all("actual" not in point for point in arrivals["intervals"])
    # Fereastra lor nu începe în niciun interval, dar sunt în următoarea oră.
    assert (arrivals["next_15m"], arrivals["next_30m"], arrivals["next_60m"]) == (ZERO, ZERO, some(19, 21))
    result = night.forecast()
    assert present(result["curve"], "predicted") == WINDOWS_PRESENT
    assert present(result["curve"], "corrected") == WINDOWS_PRESENT
    assert result["peak"]["predicted"]["people"] == some(41, 46)
    assert night.card("badd-g") == card("upcoming", 21, not_departed=21, expected=some(19, 21))

    # 18:10: cei 21 intrați înaintea serii sunt înăuntru, dar nu au sosit în primul interval.
    night.now("18:10", simulated=True)
    arrivals = night.arrivals()
    assert arrived(arrivals["intervals"], "predicted") == windows
    assert arrived(arrivals["intervals"], "actual") == {"18:00": shown(25)}  # 12 + 13
    # Cei 13 ai lui Killa Fonic au sosit deja: nu mai sunt așteptați la 18:35.
    assert arrived(arrivals["intervals"], "corrected") == {"18:00": shown(25), "04:30": some(26, 29)}
    assert (arrivals["next_15m"], arrivals["next_30m"], arrivals["next_60m"]) == (ZERO, ZERO, ZERO)
    result = night.forecast()
    assert present(result["curve"], "actual") == {"18:15": (46, 46)}  # 10 + 11 + 12 + 13
    assert present(result["curve"], "predicted") == WINDOWS_PRESENT
    # Cei dinăuntru rămân până la sfârșitul ferestrei lor; IAN, neplecați, cu 0,9.
    assert present(result["curve"], "corrected") == {
        **fill("18:15", "18:45", 46, 46),
        **fill("19:00", "19:15", 25, 25),
        **fill("19:30", "20:00", 13, 13),
        **fill("04:30", "06:00", 26, 29),
    }
    assert result["peak"]["actual"]["people"] == shown(46)
    assert night.card("badd-g") == card("live", 21, inside=21, expected=shown(21), actual=shown(21))
    occupancy = night.get(f"{PATH}/occupancy")
    assert occupancy["inside"]["ticket"] == shown(46)

    # 06:30: seara s-a încheiat. Intrarea de la 05:59:59 ține de ultimul interval, cea de la
    # 06:00 de niciunul.
    night.now("06:30", simulated=True)
    arrivals = night.arrivals()
    measured = {"18:00": shown(25), "05:45": shown(14)}
    assert arrived(arrivals["intervals"], "actual") == measured
    assert arrived(arrivals["intervals"], "corrected") == measured
    assert arrived(arrivals["intervals"], "predicted") == windows
    # Telefoanele intrate prima oară în seară: 12 + 13 + 14, fiecare o dată.
    assert sum(point["actual"]["devices"] for point in arrivals["intervals"]) == 39
    assert (arrivals["next_15m"], arrivals["next_30m"], arrivals["next_60m"]) == (ZERO, ZERO, ZERO)
    result = night.forecast()
    assert present(result["curve"], "actual") == {
        "18:15": (46, 46),
        "18:30": (35, 35),  # cei 11 au plecat la 18:20
        "18:45": (10, 10),  # au rămas cei 10 intrați la 17:40
        "06:00": (29, 29),  # la 06:00: 14 + 15
    }
    assert present(result["curve"], "corrected") == {
        "18:15": (46, 46),
        "18:30": (35, 35),
        "18:45": (10, 10),
        # La 04:30 și 04:45 cei 29 erau în fereastră fără semnal; la 05:00 IAN începuse.
        **fill("04:30", "04:45", 26, 29),
        "06:00": (29, 29),
    }
    assert present(result["curve"], "predicted") == WINDOWS_PRESENT


def test_a_first_interval_left_with_few_phones_is_hidden(night):
    # 20 intrați înaintea serii și 4 în primul interval: sosirile primului interval sunt 4.
    night.each(night.crowd(20), enter(PERIMETER, "17:50"))
    night.each(night.crowd(4), enter(PERIMETER, "18:05"))
    night.now("18:10", simulated=True)
    [first, *rest] = night.arrivals()["intervals"]
    assert (first["actual"], first["corrected"], first["predicted"]) == (HIDDEN, HIDDEN, ZERO)
    assert all(point["corrected"] == ZERO for point in rest)
    # Înăuntru sunt toți 24.
    assert curve(night.forecast()["curve"], "actual")("18:15") == shown(24)


def test_corrected_arrivals_are_the_measured_ones_plus_those_still_expected(night):
    # 12 au fost înăuntru între 17:40 și 17:50 și reintră la 18:20; 12 au intrat la 17:45, au
    # ieșit la 18:05 și sunt din nou pe drum, cu ETA 18:25.
    night.each(
        night.crowd(12), enter(PERIMETER, "17:40"), leave(PERIMETER, "17:50"), enter(PERIMETER, "18:20")
    )
    night.each(
        night.crowd(12), enter(PERIMETER, "17:45"), leave(PERIMETER, "18:05"), approach("18:10", 900)
    )
    night.now("18:20", simulated=True)
    arrivals = night.arrivals()
    first, second = arrivals["intervals"][:2]
    # Reintrarea este sosirea intervalului ei, ca vizitele din referința simulatorului; în seria
    # corectată se adaugă cei încă așteptați în interval.
    assert (first["actual"], second["actual"]) == (ZERO, shown(12))
    assert (first["corrected"], second["corrected"]) == (ZERO, shown(24))
    assert arrivals["next_15m"] == shown(12)


def test_a_re_entry_from_before_the_evening_is_in_both_arrivals_series(night):
    # L1: 12 intră la 18:05; 3 au fost înăuntru între 17:40 și 17:50 și reintră la 18:10.
    # Corectatul 12 lângă măsuratul 15 ar da cei 3.
    night.each(night.crowd(12), enter(PERIMETER, "18:05"))
    night.each(
        night.crowd(3), enter(PERIMETER, "17:40"), leave(PERIMETER, "17:50"), enter(PERIMETER, "18:10")
    )
    night.now("18:14", simulated=True)
    first = night.arrivals()["intervals"][0]
    assert (first["actual"], first["corrected"]) == (shown(15), shown(15))


def test_a_re_entry_during_the_evening_is_in_both_arrivals_series(night):
    # L2: 10 intră la 18:00, 12 la 18:35; 3 intră la 18:20, ies la 18:25 și reintră la 18:40.
    night.each(night.crowd(10), enter(PERIMETER, "18:00"))
    night.each(night.crowd(12), enter(PERIMETER, "18:35"))
    night.each(
        night.crowd(3), enter(PERIMETER, "18:20"), leave(PERIMETER, "18:25"), enter(PERIMETER, "18:40")
    )
    night.now("18:44", simulated=True)
    first, second, third = night.arrivals()["intervals"][:3]
    assert (first["actual"], first["corrected"]) == (shown(10), shown(10))
    assert (second["actual"], second["corrected"]) == (HIDDEN, HIDDEN)
    assert (third["actual"], third["corrected"]) == (shown(15), shown(15))


def test_few_phones_still_expected_hide_the_corrected_arrivals_of_the_interval_in_progress(night):
    # 12 intrați la 18:05 și 3 pe drum, cu ETA 18:12: corectatul 15 minus măsuratul 12 ar da 3.
    night.each(night.crowd(12), enter(PERIMETER, "18:05"))
    night.each(night.crowd(3), approach("18:06", 360, distance=1000))
    night.now("18:08", simulated=True)
    arrivals = night.arrivals()
    first = arrivals["intervals"][0]
    assert (first["actual"], first["corrected"]) == (shown(12), HIDDEN)
    assert arrivals["next_15m"] == HIDDEN
    # Cu 10 pe drum se văd amândouă.
    night.each(night.crowd(7), approach("18:06", 360, distance=1000))
    first = night.arrivals()["intervals"][0]
    assert (first["actual"], first["corrected"]) == (shown(12), shown(22))


def test_a_small_group_of_early_windows_cannot_be_found_from_the_first_interval(night):
    # Fereastra Badd G + Candyboii: 17:30–19:25; a lui Candyboii singur: 18:00–19:25. Ferestrele
    # dinaintea serii sunt un grup al lor: cele 3 nu au 10 telefoane, deci nu intră în curba
    # prezisă. Altfel prezența de la 18:15 (15) minus sosirile primului interval (12) ar da 3.
    night.now("17:00", simulated=True)
    night.crowd(3, "badd-g", "candyboii")
    night.crowd(12, "candyboii")
    first = night.arrivals()["intervals"][0]
    assert (first["predicted"], first["corrected"]) == (some(11, 12), some(11, 12))  # 12 × 0,9
    assert curve(night.forecast()["curve"], "predicted")("18:15") == some(11, 12)
    # Cu 12 ferestre devreme, ambele grupuri se văd: prezența 24, sosirile primului interval 12.
    night.crowd(9, "badd-g", "candyboii")
    first = night.arrivals()["intervals"][0]
    assert first["predicted"] == some(11, 12)
    assert curve(night.forecast()["curve"], "predicted")("18:15") == some(22, 24)  # 21,6
    # Cei 12 așteptați la 17:30 nu au intrat: în seria corectată sosesc în primul interval.
    assert first["corrected"] == some(22, 24)
    assert curve(night.forecast()["curve"], "corrected")("18:15") == some(22, 24)


def test_a_small_group_inside_before_the_evening_hides_the_first_interval(night):
    # 3 intrați la 17:45 și încă înăuntru la 18:00, 12 intrați la 18:05. Prezența de la 18:15
    # (15) minus sosirile primului interval (12) ar fi cei 3: se ascund sosirile primului interval.
    night.each(night.crowd(3), enter(PERIMETER, "17:45"))
    night.each(night.crowd(12), enter(PERIMETER, "18:05"))
    night.now("18:10", simulated=True)
    first, second = night.arrivals()["intervals"][:2]
    assert (first["actual"], first["corrected"]) == (HIDDEN, HIDDEN)
    assert (second["corrected"], "actual" in second) == (ZERO, False)
    assert curve(night.forecast()["curve"], "actual")("18:15") == shown(15)
    # Cu 10 intrați devreme, grupul se vede și sosirile primului interval la fel.
    night.each(night.crowd(7), enter(PERIMETER, "17:45"))
    first = night.arrivals()["intervals"][0]
    assert (first["actual"], first["corrected"]) == (shown(12), shown(12))


def test_the_early_group_is_counted_at_the_first_presence_point(night):
    # L4: 12 intră la 17:40, 9 dintre ei ies la 18:10; 12 intră la 18:05. La 18:15 mai sunt
    # înăuntru 3 dintre cei devreme: prezența 15 minus sosirile 12 i-ar da.
    early = night.crowd(12)
    night.each(early[:3], enter(PERIMETER, "17:40"), seen("18:05"), seen("18:15"))
    night.each(early[3:], enter(PERIMETER, "17:40"), leave(PERIMETER, "18:10"))
    night.each(night.crowd(12), enter(PERIMETER, "18:05"))
    night.now("18:20", simulated=True)
    assert curve(night.forecast()["curve"], "actual")("18:15") == shown(15)
    first = night.arrivals()["intervals"][0]
    assert (first["actual"], first["corrected"]) == (HIDDEN, HIDDEN)


def test_a_phone_expected_before_the_evening_arrives_in_the_first_interval(night):
    # La 17:40: 12 pe drum cu ETA 18:05 și 3 cu ETA 17:55. Cei 3 nu au intrat, deci sosesc cel
    # mai devreme la `starts_at`: altfel prezența de la 18:15 (15) minus sosirile primului
    # interval (12) i-ar da.
    soon = night.crowd(3)
    night.each(night.crowd(12), approach("17:35", 1800, distance=3000))
    night.each(soon, approach("17:35", 1200, distance=3000))
    night.now("17:40", simulated=True)
    first = night.arrivals()["intervals"][0]
    assert (first["corrected"], "actual" in first) == (shown(15), False)
    assert curve(night.forecast()["curve"], "corrected")("18:15") == shown(15)
    # Cei 3 intră la 17:56: sunt înăuntru, nu mai sunt sosirea niciunui interval, iar grupul lor
    # ascunde sosirile corectate ale primului interval, înaintea serii și după începutul ei.
    night.each(soon, enter(PERIMETER, "17:56"))
    night.now("17:58", simulated=True)
    first = night.arrivals()["intervals"][0]
    assert (first["corrected"], "actual" in first) == (HIDDEN, False)
    assert curve(night.forecast()["curve"], "corrected")("18:15") == shown(15)
    night.now("18:02", simulated=True)
    first = night.arrivals()["intervals"][0]
    assert (first["actual"], first["corrected"]) == (HIDDEN, HIDDEN)


def test_an_eta_one_second_before_the_evening_arrives_in_the_first_interval(night):
    # 3 cu ETA 17:59:59 și 12 cu ETA 18:00:00, toți pe drum la 17:40.
    night.each(night.crowd(3), approach("17:35", 1499, distance=3000))
    night.each(night.crowd(12), approach("17:35", 1500, distance=3000))
    night.now("17:40", simulated=True)
    assert night.arrivals()["intervals"][0]["corrected"] == shown(15)
    assert curve(night.forecast()["curve"], "corrected")("18:15") == shown(15)


def test_few_phones_expected_before_the_evening_and_gone_by_the_first_point_hide_it(night):
    # La 17:30: 12 cu ETA 18:05 și 3 cu ETA 17:40, fără favoriți, numărați 30 de minute de la
    # sosire, deci până la 18:10. Sosesc în primul interval, dar nu sunt în prezența de la 18:15:
    # sosirile 15 minus prezența 12 i-ar da.
    night.each(night.crowd(12), approach("17:25", 2400, distance=3000))
    few = night.crowd(3)
    night.each(few, approach("17:25", 900, distance=3000))
    night.now("17:30", simulated=True)
    assert curve(night.forecast()["curve"], "corrected")("18:15") == shown(12)
    assert night.arrivals()["intervals"][0]["corrected"] == HIDDEN
    # Cu 10 astfel de telefoane, grupul se vede.
    night.each(night.crowd(7), approach("17:25", 900, distance=3000))
    assert night.arrivals()["intervals"][0]["corrected"] == shown(22)
    assert curve(night.forecast()["curve"], "corrected")("18:15") == shown(12)


def test_few_phones_expected_exactly_at_the_end_of_the_first_interval_hide_it(night):
    # La 17:40: 12 cu ETA 18:05 și 3 cu ETA exact 18:15. Cei 3 sunt în prezența de la 18:15, dar
    # sosesc în intervalul următor: prezența 15 minus sosirile primului interval 12 i-ar da.
    night.each(night.crowd(12), approach("17:35", 1800, distance=3000))
    night.each(night.crowd(3), approach("17:35", 2400, distance=3000))
    night.now("17:40", simulated=True)
    first, second = night.arrivals()["intervals"][:2]
    assert (first["corrected"], second["corrected"]) == (HIDDEN, HIDDEN)
    assert curve(night.forecast()["curve"], "corrected")("18:15") == shown(15)
    # Cu 10 la 18:15, ambele grupuri se văd.
    night.each(night.crowd(7), approach("17:35", 2400, distance=3000))
    first, second = night.arrivals()["intervals"][:2]
    assert (first["corrected"], second["corrected"]) == (shown(12), shown(10))
    assert curve(night.forecast()["curve"], "corrected")("18:15") == shown(22)


def test_few_phones_inside_before_the_evening_and_counted_at_the_first_point_hide_it(night):
    # La 17:40 sunt înăuntru 15: 12 fără favoriți, numărați până la 18:10, și 3 cu fereastra lui
    # Badd G, până la 18:50. Alți 12 sunt pe drum, cu ETA 18:05. Prezența de la 18:15 (3 + 12)
    # minus sosirile primului interval (12) i-ar da pe cei 3, deși cei intrați devreme sunt 15.
    night.each(night.crowd(12), enter(PERIMETER, "17:20"))
    night.each(night.crowd(3, "badd-g"), enter(PERIMETER, "17:20"))
    night.each(night.crowd(12), approach("17:35", 1800, distance=3000))
    night.now("17:40", simulated=True)
    assert curve(night.forecast()["curve"], "corrected")("18:15") == shown(15)
    assert night.arrivals()["intervals"][0]["corrected"] == HIDDEN
    # După începutul serii, cei intrați devreme și aflați înăuntru sunt 15: sosirile se văd.
    night.now("18:02", simulated=True)
    first = night.arrivals()["intervals"][0]
    assert (first["actual"], first["corrected"]) == (ZERO, shown(12))


def test_corrected_arrivals_are_hidden_where_the_measured_ones_are(night):
    # Primul interval: 20 intrați la 17:50 (un grup vizibil), 4 la 18:05 și 12 pe drum, cu ETA
    # 18:12. Corectat 16 minus `next_15m` 12 ar da cei 4 ascunși din seria măsurată.
    night.each(night.crowd(20), enter(PERIMETER, "17:50"))
    night.each(night.crowd(4), enter(PERIMETER, "18:05"))
    night.each(night.crowd(12), approach("18:06", 360, distance=1000))
    night.now("18:07", simulated=True)
    arrivals = night.arrivals()
    first = arrivals["intervals"][0]
    assert (first["actual"], first["corrected"]) == (HIDDEN, HIDDEN)
    assert arrivals["next_15m"] == shown(12)


def test_corrected_arrivals_are_hidden_where_the_measured_ones_are_in_any_interval(night):
    # La 18:22, în intervalul de la 18:15: 20 intrați la 18:00, 4 la 18:20 și 12 cu ETA 18:27.
    night.each(night.crowd(20), enter(PERIMETER, "18:00"))
    night.each(night.crowd(4), enter(PERIMETER, "18:20"))
    night.each(night.crowd(12), approach("18:21", 360, distance=1000))
    night.now("18:22", simulated=True)
    arrivals = night.arrivals()
    second = arrivals["intervals"][1]
    assert (second["actual"], second["corrected"]) == (HIDDEN, HIDDEN)
    assert arrivals["next_15m"] == shown(12)


# --- Sosirile pe intervale, fără bază de date ---

STARTS_AT, ENDS_AT = at("18:00"), at("06:00")
# Marginile serii și ale intervalelor, ca să cadă des exact pe ele.
EDGES = [STARTS_AT + timedelta(minutes=15 * index) for index in range(49)]


def moment(chance):
    """Un moment între 14:00 și 07:00, des pe o margine sau la o secundă de ea."""
    if chance.random() < 0.4:
        return chance.choice(EDGES) + timedelta(seconds=chance.choice((-1, 0, 0, 1)))
    return at("14:00") + timedelta(seconds=chance.randrange(17 * 3600))


def outlook_of(now, phones, guests):
    snapshot = SimpleNamespace(
        event_id=EVENT,
        clock=clock.Clock(now=now, wall_now=now, simulated=True),
        perimeter_id="perimetru",
        phones=phones,
    )
    night = SimpleNamespace(evening=date(2025, 7, 12), starts_at=STARTS_AT, ends_at=ENDS_AT)
    return forecast._outlook(snapshot, night, [], guests, estimates.NO_REFERENCE)


def test_windows_starting_on_an_interval_boundary_are_a_group_of_their_arrivals_interval():
    # L5: 12 ferestre încep la 18:05 și 3 exact la 18:15, toate până la 19:20. În curbă cele 3
    # fac treapta de la 18:15 împreună cu cele 12, dar sosesc în intervalul de la 18:15: prezența
    # 15 minus sosirile primului interval 12 le-ar da. Fără 10 în intervalul lor de sosire, nu
    # intră în curbe.
    guests = {}
    for arrives, number in ((at("18:05"), 12), (at("18:15"), 3)):
        for _ in range(number):
            guest = guests[uuid4()] = forecast.Guest(virtual=True)
            guest.arrives_at, guest.leaves_at = arrives, at("19:20")
    outlook = outlook_of(at("17:00"), [], guests)
    assert [tally.devices for tally in outlook.predicted[:2]] == [12, 12]
    assert [tally.devices for tally in outlook.arrivals_predicted[:2]] == [12, 0]


def windows(*groups, leaves="19:30"):
    """Telefoane fără semnale, cu ferestre care încep la orele date: (oră, câte)."""
    guests = {}
    for arrives, number in groups:
        for _ in range(number):
            guest = guests[uuid4()] = forecast.Guest(virtual=True)
            guest.starts = [at(arrives) + forecast.ARRIVE_BEFORE]
            guest.arrives_at, guest.leaves_at = at(arrives), at(leaves)
    return guests


def test_windows_starting_exactly_on_an_interval_boundary_are_a_group_of_their_own():
    # 10 ferestre încep la 18:05, 3 exact la 18:15 și 12 la 18:20. Cele 3 fac treapta de la 18:15
    # cu cele 10 și sosesc în intervalul de la 18:15 cu cele 12, deci au câte 10 în ambele; dar
    # prezența de la 18:15 (13) minus sosirile primului interval (10) le-ar da. Un moment de
    # margine este o celulă a lui: fără 10 ferestre exact acolo, nu intră în curbe.
    groups = (("18:05", 10), ("18:15", 3), ("18:20", 12))
    outlook = outlook_of(at("17:00"), [], windows(*groups))
    assert [tally.devices for tally in outlook.predicted[:2]] == [10, 22]
    assert [tally.devices for tally in outlook.arrivals_predicted[:2]] == [10, 12]
    assert [tally.devices for tally in outlook.arrivals_corrected[:2]] == [10, 12]
    # Cu 10 exact la 18:15, toate cele trei grupuri se văd.
    outlook = outlook_of(at("17:00"), [], windows(*groups, ("18:15", 7)))
    assert [tally.devices for tally in outlook.predicted[:2]] == [20, 32]
    assert [tally.devices for tally in outlook.arrivals_predicted[:2]] == [10, 22]


def test_windows_starting_exactly_at_the_start_of_the_evening_are_a_group_of_their_own():
    # 3 ferestre încep exact la `starts_at`, 12 la 18:05: cele 3 sunt celula marginii de la 18:00.
    outlook = outlook_of(at("17:00"), [], windows(("18:00", 3), ("18:05", 12)))
    assert (outlook.predicted[0].devices, outlook.arrivals_predicted[0].devices) == (12, 12)
    outlook = outlook_of(at("17:00"), [], windows(("18:00", 10), ("18:05", 12)))
    assert (outlook.predicted[0].devices, outlook.arrivals_predicted[0].devices) == (22, 22)


def test_early_windows_gone_by_the_first_point_are_not_in_the_group_of_those_still_there():
    # 10 ferestre 17:00–18:10 și 2 ferestre 17:00–19:30, cu alte 10 care pleacă tot la 19:30.
    # Cele 12 dinaintea serii nu sunt un singur grup: doar 2 mai sunt la 18:15, iar prezența de
    # acolo (12) minus sosirile primului interval (10) le-ar da.
    guests = {**windows(("17:00", 10), leaves="18:10"), **windows(("17:00", 2), ("18:05", 10))}
    outlook = outlook_of(at("16:00"), [], guests)
    assert (outlook.predicted[0].devices, outlook.arrivals_predicted[0].devices) == (10, 10)


def eta_of(chance, sent):
    """Ora de sosire a unui `approach`: la câteva minute de semnal sau lângă începutul serii."""
    if chance.random() < 0.3:
        return chance.choice(EDGES[:3]) + timedelta(seconds=chance.choice((-1, 0, 0, 1)))
    return sent + timedelta(minutes=chance.randrange(0, 120))


def random_evening(chance):
    """Telefoane cu bilet, în cohorte cu aceiași favoriți (ca să existe grupuri de 10), cu vizite
    în perimetru (unele cu reintrări), semnale `approach` cu ETA, și un „acum”."""
    now = moment(chance)
    phones, guests = [], {}
    for _ in range(chance.randrange(0, 8)):
        starts = sorted({moment(chance) for _ in range(chance.randrange(0, 4))})
        stays = timedelta(minutes=chance.randrange(1, 300))
        for _ in range(chance.randrange(1, 16)):
            device = uuid4()
            times = sorted({moment(chance) for _ in range(chance.choice((0, 0, 1, 2, 2, 4, 6)))})
            visits = [
                # Telefonul vede doar vizitele de până acum; cea în curs nu are încă sfârșit.
                Visit("perimetru", start, end if end is not None and end <= now else None)
                for start, end in zip_longest(times[::2], times[1::2])
                if start <= now
            ]
            phones.append(
                Phone(device, "ticket", virtual=True, puppet=False, label=None, visits=visits, departures=[])
            )
            guest = guests[device] = forecast.Guest(virtual=True)
            guest.stays, guest.stay_starts = visits, [visit.start for visit in visits]
            if starts:
                guest.starts = starts
                guest.arrives_at = starts[0] - forecast.ARRIVE_BEFORE
                guest.leaves_at = starts[-1] + stays
            signals = sorted(
                (sent, max(sent, eta_of(chance, sent)))
                for sent in (moment(chance) for _ in range(chance.choice((0, 0, 1, 2))))
                if sent <= now
            )
            guest.sent = [sent for sent, _ in signals]
            guest.eta = [eta for _, eta in signals]
            guest.distance = [1000] * len(signals)
    return outlook_of(now, phones, guests), guests


def expected_at(guest, now):
    """Unde este așteptat acum un telefon care nu este înăuntru, din datele brute: (moment, cu
    rata de bază) sau `None`."""
    started = [visit for visit in guest.stays if visit.start <= now]
    if any(visit.includes(now) for visit in started) or now >= ENDS_AT:
        return None
    left = max((visit.end for visit in started), default=None)
    if guest.sent and (left is None or guest.sent[-1] > left):
        if guest.eta[-1] + forecast.ETA_GRACE < now:
            return None
        return max(guest.eta[-1], now), False
    if left is None and guest.counted and (later := [start for start in guest.starts if start > now]):
        return max(later[0] - forecast.ARRIVE_BEFORE, now), True
    return None


def test_arrivals_are_exactly_the_entries_inside_the_evening_on_random_data():
    """Pe 200 de seri la întâmplare, cu identitățile care țin exact, fiecare față de o numărătoare
    făcută aici, din datele brute:

    - `actual` al intervalului i = telefoanele distincte cu o intrare în `[starts_i, ends_i)`,
      până acum; deci Σ `actual` = Σ, pe telefoane, câte intervale diferite au o intrare a lui,
      care este numărul de telefoane cu prima intrare a serii în `[starts_at, ends_at)` când
      nimeni nu reintră într-un alt interval, și mai mare altfel;
    - `corrected` al intervalului i = telefoanele intrate în el (cele din `actual`) reunite cu
      cele așteptate acum în el: cine nu este înăuntru și seara nu s-a încheiat, după ultimul
      `approach` de după ultima ieșire (ETA, cel puțin acum; nimic după `ETA_GRACE`), altfel,
      dacă nu a intrat deloc și fereastra lui este numărată, la `ARRIVE_BEFORE` înaintea
      următorului favorit neînceput, cu rata de bază. Cel așteptat înaintea serii ține de primul
      interval: momentul lui este cel mai devreme `starts_at`. Un telefon o dată pe interval; în
      orice interval încheiat, `corrected` = `actual`;
    - `predicted` = ferestrele numărate care încep în `[starts_i, ends_i)`, cu rata de bază, iar
      curba prezisă, cele numărate care cuprind sfârșitul intervalului. Ferestrele numărate sunt
      cea mai mare mulțime în care fiecare are cel puțin 10 în aceeași celulă de sosire și cel
      puțin 10 care pleacă în același interval. Celula este interiorul unui interval, un moment
      de margine (`starts_at` sau sfârșitul unui interval), „înaintea serii și încă acolo la
      primul punct”, „înaintea serii și plecată până atunci” sau „după seară”;
    - `actual` și `corrected` sunt ascunse când `actual` are 1–9 telefoane, iar ale primului
      interval și când cei intrați înaintea serii și înăuntru la min(sfârșitul primului
      interval, acum) sunt 1–9; `corrected` al intervalului în curs se ascunde și când cei
      așteptați în el și neintrați în el sunt 1–9; înaintea serii, `corrected` al primului
      interval se ascunde și când unul dintre grupurile prin care diferă de primul punct al
      curbei corectate are 1–9: cei dinăuntru numărați acolo, cei așteptați numărați acolo fără
      să sosească în primul interval, cei care sosesc în el fără să fie numărați acolo.
    """
    chance = random.Random(292)
    seen = Counter()
    for _ in range(200):
        outlook, guests = random_evening(chance)
        now = outlook.now
        intervals = outlook.intervals
        ends = [end for _, end in intervals]
        assert len(intervals) == 48

        def slot(when):
            return next(
                (index for index, (start, end) in enumerate(intervals) if start <= when < end), None
            )

        entries = {
            device: {
                slot(visit.start)
                for visit in guest.stays
                if visit.start <= now and slot(visit.start) is not None
            }
            for device, guest in guests.items()
        }
        actual = [sum(index in slots for slots in entries.values()) for index in range(48)]
        predicted = [0] * 48
        for guest in guests.values():
            if guest.counted and (index := slot(guest.arrives_at)) is not None:
                predicted[index] += 1
        corrected = [set() for _ in range(48)]
        weighted = [set() for _ in range(48)]
        apart = Counter()
        for device, guest in guests.items():
            for index in entries[device]:
                corrected[index].add(device)
            expected = expected_at(guest, now)
            if expected and (index := slot(max(expected[0], STARTS_AT))) is not None:
                if device not in corrected[index] and expected[1]:
                    weighted[index].add(device)
                corrected[index].add(device)
            # Până când este numărat în curba corectată cel dinăuntru sau cel așteptat.
            since = now if any(visit.includes(now) for visit in guest.stays) else None
            if since is None and expected:
                since = expected[0]
            if since is not None and now < STARTS_AT:
                stays = guest.leaves_at is not None and since < guest.leaves_at
                until = guest.leaves_at if stays else since + forecast.LINGER
                there = since <= ends[0] < until
                arrives = bool(expected) and max(expected[0], STARTS_AT) < ends[0]
                if there and not expected:
                    apart["înăuntru"] += 1
                elif there != arrives:
                    apart["doar în curbă" if there else "doar în sosiri"] += 1
        current = slot(now)
        waiting = 0 if current is None else len(corrected[current]) - actual[current]
        first_point = min(ends[0], now)
        early = sum(
            1
            for guest in guests.values()
            if any(visit.start < STARTS_AT and visit.includes(first_point) for visit in guest.stays)
        )

        assert [tally.devices for tally in outlook.arrivals_actual] == actual
        assert all(tally.partial == 0 for tally in outlook.arrivals_actual)
        assert sum(actual) == sum(len(slots) for slots in entries.values())
        if all(len(slots) <= 1 for slots in entries.values()):
            assert sum(actual) == sum(1 for slots in entries.values() if slots)
        assert [tally.devices for tally in outlook.arrivals_corrected] == [len(found) for found in corrected]
        assert [tally.partial for tally in outlook.arrivals_corrected] == [len(found) for found in weighted]
        over = [index for index, end in enumerate(ends) if end <= now]
        assert [outlook.arrivals_corrected[index].devices for index in over] == [actual[index] for index in over]
        assert [tally.devices for tally in outlook.arrivals_predicted] == predicted
        assert all(tally.partial == tally.devices for tally in outlook.arrivals_predicted)
        present = [
            sum(
                1
                for guest in guests.values()
                if guest.counted and guest.arrives_at <= end < guest.leaves_at
            )
            for end in ends
        ]
        assert [tally.devices for tally in outlook.predicted] == present

        def cell(guest):
            if guest.arrives_at < STARTS_AT:
                return "înainte", guest.leaves_at > ends[0]
            if guest.arrives_at in EDGES:
                return "margine", guest.arrives_at
            return "interior", bisect_left(ends, guest.arrives_at)

        def leaves(guest):
            return bisect_left(ends, guest.leaves_at)

        largest = [guest for guest in guests.values() if guest.leaves_at is not None]
        while True:
            arriving = Counter(cell(guest) for guest in largest)
            leaving = Counter(leaves(guest) for guest in largest)
            kept = [
                guest
                for guest in largest
                if arriving[cell(guest)] >= 10 and leaving[leaves(guest)] >= 10
            ]
            if len(kept) == len(largest):
                break
            largest = kept
        kept = {id(guest) for guest in largest}
        assert all(guest.counted == (id(guest) in kept) for guest in guests.values())
        hidden = [
            estimates.is_hidden(number) or (index == 0 and estimates.is_hidden(early))
            for index, number in enumerate(actual)
        ]
        assert outlook.arrivals_actual_hidden == hidden
        few_apart = any(estimates.is_hidden(number) for number in apart.values())
        assert outlook.arrivals_corrected_hidden == [
            hidden[index]
            or (index == current and estimates.is_hidden(waiting))
            or (index == 0 and few_apart)
            for index in range(48)
        ]
        seen.update(name for name, number in apart.items() if estimates.is_hidden(number))
        seen.update(name for name, _ in arriving)
    # Datele la întâmplare ating fiecare grup al regulii dinaintea serii și fiecare fel de celulă.
    assert set(seen) == {
        "înăuntru", "doar în curbă", "doar în sosiri", "înainte", "margine", "interior"
    }  # fmt: skip


def test_filters_and_unknown_resources(night):
    night.crowd(10, "nav")
    assert [item["artist"]["artist_id"] for item in night.forecast(artist_id="nav")["artists"]] == ["nav"]
    # Un artist din altă seară nu are card în seara cerută; curbele rămân întregi.
    other = night.forecast(artist_id="yeat")
    assert (other["artists"], len(other["curve"])) == ([], 48)
    for path, params in [
        (f"{PATH}/forecast", {"artist_id": "nimeni"}),
        (f"{PATH}/forecast", {"evening": "2025-07-20"}),
        (f"{PATH}/arrivals", {"evening": "2025-07-20"}),
        ("/v1/events/alt-festival/forecast", {}),
        ("/v1/events/alt-festival/arrivals", {}),
    ]:
        response = night.api.get(path, params=params)
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), path


def test_without_a_simulation_the_default_evening_is_the_last_one(night, monkeypatch):
    async def current(_):
        # Ceasul real: evenimentul demo este în trecut.
        now = at("12:00") + timedelta(days=518)
        return clock.Clock(now=now, wall_now=now)

    monkeypatch.setattr(clock, "current", current)
    night.crowd(10, "nav")
    result = night.get(f"{PATH}/forecast")
    assert result["evening"] == "2025-07-13"
    assert all(item["status"] == "ended" for item in result["artists"])
    past = night.forecast()
    assert all(point["actual"] == ZERO for point in past["curve"])
    # NAV a început fără niciun semnal de la cei 10.
    assert night.card("nav") == card("ended", 10, not_departed=10, expected=some(9, 10), actual=ZERO)
    arrivals = night.arrivals()
    assert (arrivals["next_15m"], arrivals["next_60m"]) == (ZERO, ZERO)


# --- Inelele de distanță ---


def rings(night, **params):
    """Inelele, după prag: (în inel acum, dintre ei sosesc în 15 minute)."""
    result = night.get(f"{PATH}/approach-rings", **{"evening": "2025-07-12", **params})
    assert [ring["distance_m"] for ring in result["rings"]] == [5000, 4000, 3000, 2000, 1000]
    return {ring["distance_m"]: (ring["on_the_way"], ring["arriving_15m"]) for ring in result["rings"]}


def test_phones_are_counted_in_the_ring_of_their_last_approach(night):
    # Acum este 20:50; „în 15 minute” înseamnă înainte de 21:05.
    # 12 telefoane la 5 km, ajung la 20:55.
    night.each(night.crowd(12), approach("20:30", 1500, distance=5000))
    # 11 au trecut de 5 km și apoi de 3 km (2.950 m ține de inelul de 3.000); ajung la 21:10.
    night.each(
        night.crowd(11),
        approach("20:35", 1200, distance=5000),
        approach("20:45", 1500, distance=2950),
    )
    # 3 telefoane la 1 km: prea puține.
    night.each(night.crowd(3), approach("20:48", 300, distance=1000))
    # 10 au trecut de 2 km și au intrat: nu mai sunt pe niciun inel.
    night.each(night.crowd(10), approach("20:40", 600, distance=2000), enter(PERIMETER, "20:49"))
    # 10 au fost înăuntru, au plecat și vin din nou: la 4 km, ajung la 20:59.
    night.each(
        night.crowd(10),
        enter(PERIMETER, "19:00"),
        leave(PERIMETER, "20:00"),
        approach("20:44", 900, distance=4000),
    )
    # 10 trebuiau să ajungă la 20:10 și nu au intrat: după 30 de minute nu mai sunt pe drum.
    night.each(night.crowd(10), approach("20:00", 600, distance=2000))
    # 10 trebuiau să ajungă la 20:25, acum 25 de minute: încă pe drum, „sosesc acum”.
    night.each(night.crowd(10), approach("20:15", 600, distance=2000))
    # 10 sunt la 5,2 km, dincolo de ultimul inel: pe drum în sosiri, dar pe niciun inel.
    night.each(night.crowd(10), approach("20:45", 600, distance=5200))
    result = night.get(f"{PATH}/approach-rings", evening="2025-07-12")
    assert {name: result[name] for name in ("event_id", "evening", "as_of", "simulated", "puppets")} == {
        "event_id": EVENT, "evening": "2025-07-12", "as_of": stamp("20:50"), "simulated": True, "puppets": [],
    }  # fmt: skip
    # Un singur inel are sub 10 telefoane (1 km), deci se ascunde și cel mai mic inel vizibil:
    # 4 km și 2 km au câte 10, rămâne ascuns cel mai depărtat dintre ele.
    assert rings(night) == {
        5000: (shown(12), shown(12)),
        4000: (HIDDEN, HIDDEN),
        3000: (shown(11), ZERO),
        2000: (shown(10), shown(10)),
        1000: (HIDDEN, HIDDEN),
    }
    # Aceleași telefoane ca în sosiri: 12 + 3 + 10 + 10 de pe inele și cele 10 de la 5,2 km.
    assert night.arrivals()["next_15m"] == shown(45)


def test_a_hidden_ring_cannot_be_found_from_the_totals(night):
    # Toți ajung la 20:55. Sosirile arată 15 telefoane; cu inelul de 5 km vizibil (12), cel de
    # 1 km ar fi 15 − 12 = 3. Se ascund amândouă.
    night.each(night.crowd(12), approach("20:45", 600, distance=5000))
    night.each(night.crowd(3), approach("20:45", 600, distance=1000))
    nobody = dict.fromkeys((4000, 3000, 2000), (ZERO, ZERO))
    assert rings(night) == {5000: (HIDDEN, HIDDEN), **nobody, 1000: (HIDDEN, HIDDEN)}
    assert night.arrivals()["next_15m"] == shown(15)
    # Cu 20 la 3 km, se ascunde tot cel mai mic inel vizibil (5 km); din 35 − 20 = 15 nu iese
    # niciunul dintre cele două.
    night.each(night.crowd(20), approach("20:45", 600, distance=3000))
    assert rings(night) == {
        5000: (HIDDEN, HIDDEN),
        4000: (ZERO, ZERO),
        3000: (shown(20), shown(20)),
        2000: (ZERO, ZERO),
        1000: (HIDDEN, HIDDEN),
    }
    assert night.arrivals()["next_15m"] == shown(35)
    # Cu două inele sub 10 (3 și 4 telefoane), suma lor nu spune nimic despre unul: 5 km se vede.
    night.each(night.crowd(4), approach("20:45", 600, distance=2000))
    assert rings(night) == {
        5000: (shown(12), shown(12)),
        4000: (ZERO, ZERO),
        3000: (shown(20), shown(20)),
        2000: (HIDDEN, HIDDEN),
        1000: (HIDDEN, HIDDEN),
    }


def test_a_hidden_ring_cannot_be_found_from_the_totals_with_a_scaling_factor(night):
    night.each(night.crowd(20, "nav"), enter(PERIMETER, "20:30"), enter("arena", "20:35"))
    night.each(night.crowd(13), approach("20:45", 600, distance=5000))
    night.each(night.crowd(4), approach("20:45", 600, distance=1000))
    # Poarta Arenei a numărat 50 de intrări, față de 20 de telefoane cu bilet: factorul 2,5.
    send(night.api, counted("senzor-poarta-arena", 50, "20:40"))
    assert night.arrivals()["next_15m"] == some(43, 17)  # 17 × 2,5 = 42,5
    nobody = dict.fromkeys((4000, 3000, 2000), (ZERO, ZERO))
    assert rings(night) == {5000: (HIDDEN, HIDDEN), **nobody, 1000: (HIDDEN, HIDDEN)}


def test_the_rest_of_a_ring_cannot_be_found_from_those_arriving(night):
    # 10 ajung la 20:55 și 2 la 21:45: cu 12 și 10 vizibile, cei 2 ar ieși prin scădere.
    night.each(night.crowd(10), approach("20:45", 600, distance=3000))
    night.each(night.crowd(2), approach("20:45", 3600, distance=3000))
    assert rings(night)[3000] == (shown(12), HIDDEN)
    # Cu încă 8 la 21:45, restul inelului are 10 telefoane: se văd și 20, și 10.
    night.each(night.crowd(8), approach("20:45", 3600, distance=3000))
    assert rings(night)[3000] == (shown(20), shown(10))


def test_a_hidden_arriving_figure_cannot_be_found_from_the_arrivals(night):
    # 4 km: 11 ajung la 20:55 și 11 la 21:45. 3 km: 3 la 20:55 și 12 la 21:45. 2 km: 14 la 20:55.
    night.each(night.crowd(11), approach("20:45", 600, distance=4000))
    night.each(night.crowd(11), approach("20:45", 3600, distance=4000))
    night.each(night.crowd(3), approach("20:45", 600, distance=3000))
    night.each(night.crowd(12), approach("20:45", 3600, distance=3000))
    night.each(night.crowd(14), approach("20:45", 600, distance=2000))
    # Sosirile arată 11 + 3 + 14 = 28. Doar cei 3 de la 3 km sunt sub 10, deci s-ar afla din
    # 28 − 11 − 14; se ascunde și cea mai mică cifră vizibilă, 11 de la 4 km.
    assert night.arrivals()["next_15m"] == shown(28)
    assert rings(night) == {
        5000: (ZERO, ZERO),
        4000: (shown(22), HIDDEN),
        3000: (shown(15), HIDDEN),
        2000: (shown(14), shown(14)),
        1000: (ZERO, ZERO),
    }


def test_arriving_in_exactly_15_minutes_is_not_within_15_minutes(night):
    night.each(night.crowd(10), approach("20:45", 1200, distance=1000))  # 21:05:00
    night.each(night.crowd(10), approach("20:45", 1199, distance=2000))  # 21:04:59
    assert rings(night) == {
        5000: (ZERO, ZERO),
        4000: (ZERO, ZERO),
        3000: (ZERO, ZERO),
        2000: (shown(10), shown(10)),
        1000: (shown(10), ZERO),
    }
    assert night.arrivals()["next_15m"] == shown(10)


def test_rings_are_scaled_like_the_other_figures(night):
    night.each(night.crowd(20, "nav"), enter(PERIMETER, "20:30"), enter("arena", "20:35"))
    night.each(night.crowd(12), approach("20:45", 600, distance=3000))
    assert rings(night)[3000] == (shown(12), shown(12))  # fără reper, un telefon este un om
    # Poarta Arenei a numărat 100 de intrări, față de 20 de telefoane cu bilet: factorul 5.
    send(night.api, counted("senzor-poarta-arena", 100, "20:40"))
    assert rings(night)[3000] == (some(60, 12), some(60, 12))
    assert rings(night)[1000] == (ZERO, ZERO)


@pytest.mark.parametrize("zone", [None, "apropiere-vest"])
def test_approach_zones_change_no_ring_and_add_no_gates(night, zone):
    # Numărătoarea pe porți din zonele de apropiere nu există încă: inelele rămân aceleași.
    with_zone = {} if zone is None else {"approach_zone_id": zone}
    night.each(night.crowd(6), approach("20:45", 600, distance=3000, **with_zone))
    night.each(night.crowd(6), approach("20:45", 600, distance=3000))
    night.each(night.crowd(10), approach("20:40", 1800, distance=5000, **with_zone))
    assert rings(night) == {
        5000: (shown(10), ZERO),
        4000: (ZERO, ZERO),
        3000: (shown(12), shown(12)),
        2000: (ZERO, ZERO),
        1000: (ZERO, ZERO),
    }
    assert "gates" not in night.get(f"{PATH}/approach-rings", evening="2025-07-12")


def test_a_puppet_on_the_way_is_named_with_its_ring_and_eta(night):
    puppet = str(uuid4())
    body = {
        "event_id": EVENT,
        "devices": [
            {"device_id": puppet, "label": "iPhone 1", "puppet": True, "has_ticket": True, "favorite_artist_ids": []}
        ],
    }  # fmt: skip
    night.api.post("/v1/simulation/devices", json=body).raise_for_status()

    def puppets():
        return night.get(f"{PATH}/approach-rings", evening="2025-07-12")["puppets"]

    assert puppets() == []
    # La 2.987 m, cu 12 minute de drum de la 20:44: ajunge la 20:56, peste 6 minute.
    night.send(puppet, approach("20:44", 720, distance=2987))
    named = {"device_id": puppet, "label": "iPhone 1", "distance_m": 3000, "eta_seconds": 360}
    assert puppets() == [named]
    # Singură în inel: cifra este ascunsă, numele nu.
    assert rings(night)[3000] == (HIDDEN, HIDDEN)
    # Cu încă 9 telefoane sunt 10: marioneta se numără ca oricare.
    night.each(night.crowd(9), approach("20:44", 720, distance=3000))
    assert rings(night)[3000] == (shown(10), shown(10))
    # Mai aproape, cu ora sosirii trecută: „sosește acum”.
    night.send(puppet, approach("20:46", 60, distance=900))
    assert puppets() == [{**named, "distance_m": 1000, "eta_seconds": 0}]
    night.send(puppet, enter(PERIMETER, "20:49"))
    assert puppets() == []
    assert rings(night)[3000] == (HIDDEN, HIDDEN)


def test_rings_use_the_clock_of_the_phone(night, monkeypatch):
    # O secundă reală ține un minut din seară: 20:00 la ancoră, 20:50 după 50 de secunde.
    wall = at("12:00") + timedelta(days=518)
    anchor = clock.Anchor(wall=wall, event=at("20:00"), speed=60, running=True)

    async def current(_):
        return clock.Clock(
            now=at("20:50"), wall_now=wall + timedelta(seconds=50), simulated=True, anchors=(anchor,)
        )

    monkeypatch.setattr(clock, "current", current)
    sent = (wall + timedelta(seconds=40)).strftime("%Y-%m-%dT%H:%M:%SZ")  # 20:40 în seară
    # 20 de secunde reale de drum sunt 20 de minute din seară: ajung la 21:00.
    night.phones(10, approach("20:40", 20, distance=4000, occurred_at=sent, time_basis="wall"), ticket=True, virtual=False)  # fmt: skip
    # 35 de secunde reale: ajung la 21:15, după cele 15 minute.
    night.phones(10, approach("20:40", 35, distance=5000, occurred_at=sent, time_basis="wall"), ticket=True, virtual=False)  # fmt: skip
    # Pe ceasul evenimentului, 20 de minute sunt 1.200 de secunde: ajung tot la 21:00.
    night.phones(10, approach("20:40", 1200, distance=3000), ticket=True, virtual=False)
    # Trimis la 20:10 pe ceasul real (secunda 10), cu 5 secunde de drum: 20:15, acum 35 de minute.
    old = (wall + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    night.phones(10, approach("20:10", 5, distance=1000, occurred_at=old, time_basis="wall"), ticket=True, virtual=False)  # fmt: skip
    assert rings(night) == {
        5000: (shown(10), ZERO),
        4000: (shown(10), shown(10)),
        3000: (shown(10), shown(10)),
        2000: (ZERO, ZERO),
        1000: (ZERO, ZERO),
    }


def test_rings_of_other_evenings_and_unknown_resources(night):
    night.each(night.crowd(10), approach("20:45", 600, distance=3000))
    # Spre o seară care nu a început și nu este în fereastra semnalelor nu este nimeni pe drum.
    assert all(ring == (ZERO, ZERO) for ring in rings(night, evening="2025-07-13").values())
    # Seara de 11 iulie s-a încheiat: cine este acum pe drum nu merge spre ea.
    assert all(ring == (ZERO, ZERO) for ring in rings(night, evening="2025-07-11").values())
    assert rings(night)[3000] == (shown(10), shown(10))
    for path, params in [
        (f"{PATH}/approach-rings", {"evening": "2025-07-20"}),
        ("/v1/events/alt-festival/approach-rings", {}),
    ]:
        response = night.api.get(path, params=params)
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), path
