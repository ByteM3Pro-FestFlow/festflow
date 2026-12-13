"""Vizitele și cifrele din ele, cu evenimente trimise prin ingestie.

Valorile așteptate sunt calculate de mână, în comentarii. Orele sunt cele locale ale serii de
12 iulie 2025 (18:00–06:00), cu trei ore înaintea orei UTC din evenimente.
"""

import random
from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

import pytest

from festflow.services import clock

EVENT = "beach-please-2025"
PATH = f"/v1/events/{EVENT}"
NIGHT = date(2025, 7, 12)
PERIMETER = "perimetru"


def at(local):
    """`"00:30"` din seara de 12 iulie, în UTC."""
    moment = time.fromisoformat(local)
    day = NIGHT + timedelta(days=moment.hour < 12)
    return datetime.combine(day, moment, UTC) - timedelta(hours=3)


def stamp(local):
    return at(local).strftime("%Y-%m-%dT%H:%M:%SZ")


def enter(zone, when, **changes):
    return {"type": "zone_enter", "zone_id": zone, "occurred_at": stamp(when), **changes}


def leave(zone, when, **changes):
    return {"type": "zone_exit", "zone_id": zone, "occurred_at": stamp(when), **changes}


def seen(when, **changes):
    position = {"lat": 43.9651, "lon": 28.6421, "accuracy_m": 9}
    return {"type": "location", "position": position, "occurred_at": stamp(when), **changes}


class Night:
    def __init__(self, api, monkeypatch):
        self.api = api
        self.monkeypatch = monkeypatch
        self.tickets = 0

    def now(self, local, simulated=False):
        async def current(_):
            return clock.Clock(now=at(local), wall_now=at(local), simulated=simulated)

        self.monkeypatch.setattr(clock, "current", current)

    def phone(self, *events, ticket=False, virtual=True):
        device = str(uuid4())
        self.api.put(f"/v1/devices/{device}", json={"virtual": virtual}).raise_for_status()
        if ticket:
            self.tickets += 1
            self.api.post(
                f"/v1/devices/{device}/tickets", json={"code": f"FF-DEMO-{self.tickets:04d}"}
            ).raise_for_status()
        if events:
            self.send(device, *events)
        return device

    def phones(self, number, *events, **options):
        return [self.phone(*events, **options) for _ in range(number)]

    def send(self, device, *events):
        batch = [
            {"id": str(uuid4()), "device_id": device, "time_basis": "event", **event}
            for event in events
        ]
        result = self.api.post("/v1/location-events", json={"events": batch}).json()
        assert result == {"accepted": len(events), "duplicates": 0, "rejected": []}

    def get(self, path, **params):
        response = self.api.get(path, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    def stats(self, device, **params):
        return self.get(f"/v1/devices/{device}/events/{EVENT}/stats", **params)

    def zone(self, figure, zone, **params):
        [found] = self.get(f"{PATH}/{figure}", zone_id=zone, **params)["zones"]
        return found


@pytest.fixture
def night(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("23:00")
    return night


def shown(people):
    return {"hidden": False, "people": people, "devices": people}


HIDDEN = {"hidden": True}


def times(stats):
    return {zone["zone_id"]: (zone["seconds"], zone["visits"]) for zone in stats["zones"]}


def in_zone(zone, start, end):
    return {"zone_id": zone, "start": stamp(start), "end": stamp(end)}


def in_venue(arrival, departure):
    return {"arrival": stamp(arrival), "departure": stamp(departure)}


# --- Statisticile unui telefon ---

EVENING_OUT = [
    enter(PERIMETER, "19:00"),
    enter("beraria", "19:10"),
    leave("beraria", "19:40"),
    enter("arena", "19:50"),
    leave("arena", "21:20"),
    enter("beraria", "21:30"),
    leave("beraria", "21:45:30"),
    leave(PERIMETER, "22:00"),
]


def test_stats_of_a_complete_evening(night):
    device = night.phone(*EVENING_OUT, virtual=False)
    assert night.stats(device, evening="2025-07-12") == {
        "device_id": device,
        "event_id": EVENT,
        "evening": "2025-07-12",
        "as_of": stamp("23:00"),
        "simulated": False,
        "in_venue": False,
        "total_seconds": 10800,  # 19:00–22:00
        "zones": [
            # Ordinea din hartă. Arena: 19:50–21:20. Berăria: 30 min + 15 min 30 s.
            {"zone_id": "arena", "name": "Nibiru Arena", "zone_type": "stage", "seconds": 5400, "visits": 1},
            {"zone_id": "beraria", "name": "Berăria Nibiru", "zone_type": "bar", "seconds": 2730, "visits": 2},
        ],
        "by_type": [
            {"zone_type": "stage", "seconds": 5400},
            {"zone_type": "bar", "seconds": 2730},
        ],
        # Una câte una, în ordinea în care au început; perimetrul este doar în `stay`.
        "visits": [
            in_zone("beraria", "19:10", "19:40"),
            in_zone("arena", "19:50", "21:20"),
            in_zone("beraria", "21:30", "21:45:30"),
        ],
        "stay": in_venue("19:00", "22:00"),
    }


def test_order_of_arrival_and_retries_do_not_matter(night):
    expected = None
    shuffler = random.Random(7)
    for _ in range(6):
        events = EVENING_OUT[:]
        shuffler.shuffle(events)
        device = night.phone()
        for event in events:
            night.send(device, event)
        stats = night.stats(device)
        del stats["device_id"]
        expected = expected or stats
        assert stats == expected
    assert expected["total_seconds"] == 10800


def test_open_visits_run_until_now_and_a_late_exit_corrects_them(night):
    device = night.phone(
        enter(PERIMETER, "22:00"), enter("arena", "22:10"), seen("22:20"), seen("22:58")
    )
    stats = night.stats(device)
    assert (stats["in_venue"], stats["current_zone_id"]) == (True, "arena")
    assert stats["total_seconds"] == 3600
    assert times(stats) == {"arena": (3000, 1)}
    # Ieșirea de la 22:40 a stat în coada telefonului.
    night.send(device, leave("arena", "22:40"))
    stats = night.stats(device)
    assert stats["in_venue"] is True
    assert "current_zone_id" not in stats
    assert times(stats) == {"arena": (1800, 1)}


def test_visits_of_an_evening_in_progress_end_now(night):
    device = night.phone(
        enter(PERIMETER, "22:00"), enter("beraria", "22:05"), leave("beraria", "22:25"),
        enter("arena", "22:30"), seen("22:58"),
    )  # fmt: skip
    # Berăria s-a încheiat; arena și șederea sunt deschise, deci țin până la `as_of`.
    stats = night.stats(device)
    assert stats["as_of"] == stamp("23:00")
    assert stats["visits"] == [in_zone("beraria", "22:05", "22:25"), in_zone("arena", "22:30", "23:00")]
    assert stats["stay"] == in_venue("22:00", "23:00")
    assert (stats["total_seconds"], times(stats)) == (3600, {"arena": (1800, 1), "beraria": (1200, 1)})
    # Un sfert de oră mai târziu, aceeași vizită a crescut; cea încheiată nu s-a mișcat.
    night.send(device, seen("23:14"))
    night.now("23:15")
    stats = night.stats(device)
    assert stats["visits"] == [in_zone("beraria", "22:05", "22:25"), in_zone("arena", "22:30", "23:15")]
    assert stats["stay"] == in_venue("22:00", "23:15")
    # După plecare, sfârșitul este ora ieșirii, nu `as_of`.
    night.send(device, leave("arena", "23:20"), leave(PERIMETER, "23:30"))
    night.now("23:45")
    stats = night.stats(device)
    assert stats["in_venue"] is False
    assert stats["visits"] == [in_zone("beraria", "22:05", "22:25"), in_zone("arena", "22:30", "23:20")]
    assert stats["stay"] == in_venue("22:00", "23:30")


def test_a_phone_that_has_just_entered_has_a_visit_of_zero_seconds(night):
    device = night.phone(enter(PERIMETER, "23:00"), enter("arena", "23:00"))
    stats = night.stats(device)
    assert times(stats) == {"arena": (0, 1)}
    assert stats["visits"] == [in_zone("arena", "23:00", "23:00")]
    assert stats["stay"] == in_venue("23:00", "23:00")


def test_a_visit_across_midnight_stays_whole_in_its_evening(night):
    # 23:30–00:30 trece de miezul nopții local, 02:45–03:15 de cel UTC (00:00Z este 03:00 local).
    device = night.phone(
        enter(PERIMETER, "23:00"), enter("arena", "23:30"), leave("arena", "00:30"),
        enter("beraria", "02:45"), leave("beraria", "03:15"), leave(PERIMETER, "03:30"),
    )  # fmt: skip
    night.now("04:00")
    stats = night.stats(device)
    assert stats["evening"] == "2025-07-12"
    assert stats["visits"] == [
        {"zone_id": "arena", "start": "2025-07-12T20:30:00Z", "end": "2025-07-12T21:30:00Z"},
        {"zone_id": "beraria", "start": "2025-07-12T23:45:00Z", "end": "2025-07-13T00:15:00Z"},
    ]
    assert stats["stay"] == {"arrival": "2025-07-12T20:00:00Z", "departure": "2025-07-13T00:30:00Z"}
    assert (stats["total_seconds"], times(stats)) == (16200, {"arena": (3600, 1), "beraria": (1800, 1)})
    # Nimic din ele nu ajunge în seara de 13 iulie.
    following = night.stats(device, evening="2025-07-13")
    assert (following["total_seconds"], following["visits"]) == (0, [])
    assert "stay" not in following


def test_the_stay_spans_from_the_first_arrival_to_the_last_departure(night):
    device = night.phone(
        enter(PERIMETER, "19:00"), enter("arena", "19:10"), leave("arena", "19:50"),
        leave(PERIMETER, "20:00"),
        enter(PERIMETER, "21:00"), enter("arena", "21:30"), leave("arena", "21:50"),
        leave(PERIMETER, "22:00"),
    )  # fmt: skip
    stats = night.stats(device)
    assert stats["visits"] == [in_zone("arena", "19:10", "19:50"), in_zone("arena", "21:30", "21:50")]
    # Un singur interval; ora petrecută afară nu intră în total.
    assert stats["stay"] == in_venue("19:00", "22:00")
    assert (stats["total_seconds"], times(stats)) == (7200, {"arena": (3600, 2)})


def test_phone_without_events_and_unknown_resources(night):
    device = night.phone(virtual=False)
    assert night.stats(device) == {
        "device_id": device, "event_id": EVENT, "evening": "2025-07-12", "as_of": stamp("23:00"),
        "simulated": False, "in_venue": False, "total_seconds": 0, "zones": [], "by_type": [],
        "visits": [],
    }  # fmt: skip
    for path in (
        f"/v1/devices/{uuid4()}/events/{EVENT}/stats",
        f"/v1/devices/{device}/events/alt-festival/stats",
        f"/v1/devices/{device}/events/{EVENT}/stats?evening=2025-07-20",
        f"/v1/devices/{device}/events/{EVENT}/stats?evening=ieri",
        "/v1/events/alt-festival/occupancy",
        "/v1/events/alt-festival/dwell",
        "/v1/events/alt-festival/visitor-split",
        f"{PATH}/occupancy?zone_id=zona-inexistenta",
        f"{PATH}/dwell?zone_id={PERIMETER}",
        f"{PATH}/dwell?audience=vip",
        f"{PATH}/visitor-split?evening=2025-07-20",
    ):
        response = night.api.get(path)
        assert response.status_code == 404, path
        assert response.json()["code"] == "not_found"


def test_without_a_simulation_the_default_evening_is_the_last_one(api, monkeypatch):
    # Ceasul adevărat al serverului: evenimentul demo este în trecut.
    night = Night(api, monkeypatch)
    device = night.phone(*EVENING_OUT)
    assert night.stats(device)["evening"] == "2025-07-13"
    assert night.stats(device)["total_seconds"] == 0
    stats = night.stats(device, evening="2025-07-12")
    assert stats["total_seconds"] == 10800
    assert abs(datetime.now(UTC) - datetime.fromisoformat(stats["as_of"])) < timedelta(minutes=1)


@pytest.mark.parametrize(
    "now, evening",
    [("10:00", "2025-07-12"), ("18:00", "2025-07-12"), ("05:59", "2025-07-12"), ("06:00", "2025-07-12")],
)
def test_default_evening(night, now, evening):
    # „06:00” și „10:00” sunt deja dimineața de 13 iulie: seara abia încheiată rămâne până la
    # 12:00 ora locală. Momentele de trecere sunt în `test_default_evening.py`.
    night.now(now)
    assert night.get(f"{PATH}/dwell")["evening"] == evening


# --- Evenimente lipsă ---


def test_silence_closes_a_visit_at_the_last_signal(night):
    events = [enter(PERIMETER, "21:00"), enter("arena", "21:10"), seen("22:00")]
    device = night.phone(*events)
    night.now("22:30")  # exact 30 de minute de tăcere: încă înăuntru
    stats = night.stats(device)
    assert (stats["in_venue"], stats["total_seconds"], times(stats)) == (True, 5400, {"arena": (4800, 1)})
    night.now("22:31")
    stats = night.stats(device)
    assert stats["in_venue"] is False
    # 21:00–22:00 și 21:10–22:00
    assert (stats["total_seconds"], times(stats)) == (3600, {"arena": (3000, 1)})
    # Telefonul revine fără nicio trecere: a fost tot timpul acolo.
    night.send(device, seen("22:50"))
    night.now("23:00")
    assert night.stats(device)["total_seconds"] == 7200
    # Iar o ieșire explicită se crede oricât ar fi tăcut telefonul.
    other = night.phone(*events, leave("arena", "22:55"), leave(PERIMETER, "22:58"))
    stats = night.stats(other)
    assert (stats["total_seconds"], times(stats)) == (7080, {"arena": (6300, 1)})


def test_a_phone_silent_right_after_entering_was_there_for_the_confirmation(night):
    # Intrarea se trimite abia după 2 minute înăuntru.
    device = night.phone(enter(PERIMETER, "20:00"), enter("beraria", "20:00"))
    stats = night.stats(device)
    assert (stats["total_seconds"], times(stats)) == (120, {"beraria": (120, 1)})


def test_a_phone_on_the_road_is_not_a_sign_of_presence(night):
    approach = {"type": "approach", "distance_m": 15000, "occurred_at": stamp("22:50")}
    device = night.phone(enter(PERIMETER, "20:00"), seen("20:30"), approach)
    stats = night.stats(device)
    assert (stats["in_venue"], stats["total_seconds"]) == (False, 1800)


def test_entering_another_zone_closes_the_one_without_exit(night):
    device = night.phone(
        enter(PERIMETER, "20:00"),
        enter("arena", "20:10"),
        enter("beraria", "20:30"),  # ieșirea din Arena s-a pierdut
        enter("beraria", "20:40"),  # a doua intrare continuă vizita
        leave(PERIMETER, "21:00"),  # nici din Berărie nu a anunțat că iese
    )
    stats = night.stats(device)
    assert stats["total_seconds"] == 3600
    assert times(stats) == {"arena": (1200, 1), "beraria": (1800, 1)}


def test_entering_again_after_a_long_silence_is_a_new_visit(night):
    device = night.phone(
        enter(PERIMETER, "19:00"), enter("arena", "19:00"), seen("19:30"),
        enter(PERIMETER, "21:00"), enter("arena", "21:00"),
        leave("arena", "21:15"), leave(PERIMETER, "21:20"),
    )  # fmt: skip
    stats = night.stats(device)
    # 30 + 20 de minute în incintă; 30 + 15 în Arena.
    assert (stats["total_seconds"], times(stats)) == (3000, {"arena": (2700, 2)})


def test_a_zone_without_the_perimeter_still_means_inside(night):
    device = night.phone(enter("arena", "22:40"))
    stats = night.stats(device)
    assert (stats["in_venue"], stats["total_seconds"], times(stats)) == (True, 1200, {"arena": (1200, 1)})
    night.send(device, enter(PERIMETER, "22:30"))
    assert night.stats(device)["total_seconds"] == 1800


def test_exit_without_entry_and_events_in_the_same_second(night):
    device = night.phone(
        leave("arena", "20:00"), leave(PERIMETER, "20:05"),
        enter(PERIMETER, "21:00"), enter("arena", "21:00"),
        leave("arena", "21:30"), enter("beraria", "21:30"),
        enter("loc-joaca", "21:50"), leave("loc-joaca", "21:50"),
        leave(PERIMETER, "22:00"),
    )  # fmt: skip
    stats = night.stats(device)
    assert stats["total_seconds"] == 3600
    assert times(stats) == {"arena": (1800, 1), "beraria": (1200, 1)}


def test_two_zones_in_the_same_second_do_not_depend_on_arrival(night):
    start = [enter(PERIMETER, "20:00"), seen("20:10")]
    arena, bar = enter("arena", "22:00"), enter("beraria", "22:00")
    for first, second in ((arena, bar), (bar, arena)):
        device = night.phone(*start)
        night.send(device, first)
        night.send(device, second, seen("22:59"))
        # Datele se contrazic, dar omul este într-un singur loc, și mereu în același.
        assert times(night.stats(device)) == {"beraria": (3600, 1)}


def test_entering_and_leaving_the_venue_in_the_same_second(night):
    device = night.phone(
        enter(PERIMETER, "20:00"), seen("20:10"), enter("arena", "22:00"), leave(PERIMETER, "22:00")
    )
    stats = night.stats(device)
    assert (stats["total_seconds"], stats["zones"]) == (7200, [])


@pytest.mark.parametrize("basis", ["event", "wall"])
def test_a_signal_from_the_future_does_not_keep_a_phone_inside(night, basis):
    device = night.phone(
        *(
            {**event, "time_basis": basis}
            for event in (enter(PERIMETER, "20:00"), seen("20:10"), seen("23:30"))
        )
    )
    stats = night.stats(device)
    assert (stats["in_venue"], stats["total_seconds"]) == (False, 600)


def test_signals_on_both_clocks_count_together(night):
    def wall(*moments):
        return [seen(moment, time_basis="wall") for moment in moments]

    device = night.phone(
        enter(PERIMETER, "20:00"), enter("arena", "20:10"),
        *wall("20:20", "20:40", "21:00", "21:20"), leave(PERIMETER, "21:30"),
    )  # fmt: skip
    assert times(night.stats(device)) == {"arena": (4800, 1)}
    device = night.phone(
        enter(PERIMETER, "20:00"), *wall("20:25", "20:50", "21:15"),
        enter(PERIMETER, "21:20"), leave(PERIMETER, "21:40"),
    )  # fmt: skip
    assert night.stats(device)["total_seconds"] == 6000


def test_events_after_now_are_not_known_yet(night):
    device = night.phone(enter(PERIMETER, "22:00"), seen("22:55"), leave(PERIMETER, "23:10"))
    assert night.stats(device)["in_venue"] is True
    night.now("23:10")
    stats = night.stats(device)
    assert (stats["in_venue"], stats["total_seconds"]) == (False, 4200)


def test_a_visit_is_split_between_evenings(night):
    # Intrat la 17:30, înainte de începutul serii, și plecat la 06:20, după sfârșitul ei.
    device = night.phone(
        enter(PERIMETER, "17:30"), enter("arena", "05:50"),
        leave("arena", "06:10"), leave(PERIMETER, "06:20"),
    )  # fmt: skip
    night.now("06:30")
    stats = night.stats(device, evening="2025-07-12")
    assert (stats["total_seconds"], times(stats)) == (12 * 3600, {"arena": (600, 1)})
    # Vizitele și șederea sunt tăiate la fel, la marginile serii.
    assert stats["visits"] == [in_zone("arena", "05:50", "06:00")]
    assert stats["stay"] == in_venue("18:00", "06:00")
    following = night.stats(device, evening="2025-07-13")
    assert (following["total_seconds"], following["visits"]) == (0, [])
    assert "stay" not in following


def test_a_visit_starting_when_the_evening_ends_is_not_part_of_it(night):
    device = night.phone(enter(PERIMETER, "06:00"), enter("arena", "06:00"))
    night.now("06:00")
    stats = night.stats(device, evening="2025-07-12")
    assert (stats["in_venue"], stats["zones"], stats["visits"]) == (True, [], [])
    assert "stay" not in stats


def test_real_phones_stay_on_their_own_clock(night):
    # Fără mapare, un eveniment `wall` din decembrie 2026 nu ajunge în seara din iulie 2025.
    today = {"time_basis": "wall", "occurred_at": "2026-12-12T12:00:00Z"}
    device = night.phone(enter(PERIMETER, "22:30", **today), virtual=False)
    stats = night.stats(device)
    assert (stats["in_venue"], stats["total_seconds"]) == (False, 0)


def test_wall_events_go_through_the_clock(night, monkeypatch):
    class Shifted(clock.Clock):
        def to_event(self, moment, time_basis):
            return moment - timedelta(days=518) if time_basis == "wall" else moment

    async def current(_):
        now = at("23:00")
        return Shifted(now=now, wall_now=now + timedelta(days=518), simulated=True)

    monkeypatch.setattr(clock, "current", current)

    def wall(event):
        moved = datetime.fromisoformat(event["occurred_at"]) + timedelta(days=518)
        return {**event, "time_basis": "wall", "occurred_at": moved.strftime("%Y-%m-%dT%H:%M:%SZ")}

    device = night.phone(*map(wall, EVENING_OUT), virtual=False)
    stats = night.stats(device)
    assert (stats["total_seconds"], times(stats)) == (10800, {"arena": (5400, 1), "beraria": (2730, 2)})
    assert stats["simulated"] is True


# --- Ocupare ---


def test_occupancy(night):
    stay = [enter(PERIMETER, "22:00"), seen("22:55")]
    night.phones(12, *stay, enter("arena", "22:50"), ticket=True)
    night.phones(11, *stay, enter("beraria", "22:20"))
    # Zece au plecat la 22:30; unul, la 21:59, nu mai intră în ultima oră.
    night.phones(10, enter(PERIMETER, "21:00"), enter("beraria", "21:10"), leave(PERIMETER, "22:30"))
    night.phone(enter(PERIMETER, "21:00"), leave(PERIMETER, "21:59"))
    occupancy = night.get(f"{PATH}/occupancy")
    zones = {zone.pop("zone_id"): zone for zone in occupancy.pop("zones")}
    assert occupancy == {
        "event_id": EVENT,
        "as_of": stamp("23:00"),
        "simulated": True,
        "inside": {"total": shown(23), "ticket": shown(12), "promenade": shown(11)},
        "departed_last_hour": shown(10),
    }
    assert list(zones) == [
        "arena", "scena-centrala", "beraria", "sala-comedie", "loc-joaca",
        "parc-distractii", "muzeul-planetelor", "space-theatre", "food-corner",
    ]  # fmt: skip
    assert zones["arena"] == {
        "name": "Nibiru Arena",
        "zone_type": "stage",
        "requires_ticket": True,
        "capacity": 30000,
        "people": {"total": shown(12), "ticket": shown(12), "promenade": shown(0)},
        "load": 0.0004,  # 12 / 30.000
        "trend": "up",  # la 22:45 nu era nimeni
    }
    assert zones["beraria"]["load"] == 0.011  # 11 / 1.000
    assert zones["beraria"]["trend"] == "flat"  # la 22:45 erau tot 11
    assert zones["food-corner"]["people"]["total"] == shown(0)
    assert (zones["food-corner"]["load"], zones["food-corner"]["trend"]) == (0, "flat")
    assert night.zone("occupancy", "arena")["people"] == zones["arena"]["people"]


def test_trend_goes_down_and_is_flat_under_five_percent(night):
    stay = [enter(PERIMETER, "22:00"), seen("22:55")]
    # Arena: 20 la 22:45, 19 acum: 5 %, deci scade. Berăria: 21, apoi 20: 4,8 %, deci la fel.
    night.phones(19, *stay, enter("arena", "22:10"))
    night.phone(*stay, enter("arena", "22:10"), leave("arena", "22:50"))
    night.phones(20, *stay, enter("beraria", "22:10"))
    night.phone(*stay, enter("beraria", "22:10"), leave("beraria", "22:50"))
    assert night.zone("occupancy", "arena")["trend"] == "down"
    assert night.zone("occupancy", "beraria")["trend"] == "flat"


def test_small_groups_are_hidden(night):
    def inside(zone):
        return [enter(PERIMETER, "22:00"), enter(zone, "22:00"), seen("22:55")]

    night.phones(9, *inside("loc-joaca"))
    night.phones(10, *inside("beraria"), ticket=True)
    night.phone(*inside("beraria"))
    night.phone(enter(PERIMETER, "22:00"), leave(PERIMETER, "22:10"))
    occupancy = night.get(f"{PATH}/occupancy")
    zones = {zone["zone_id"]: zone for zone in occupancy["zones"]}
    assert occupancy["departed_last_hour"] == HIDDEN
    # Nouă telefoane: nicio cifră și nimic din care să se afle.
    assert zones["loc-joaca"]["people"] == {"total": HIDDEN, "ticket": HIDDEN, "promenade": HIDDEN}
    assert "load" not in zones["loc-joaca"] and "trend" not in zones["loc-joaca"]
    # Un singur telefon pe promenadă ascunde și partea cu bilet; totalul rămâne.
    assert zones["beraria"]["people"] == {"total": shown(11), "ticket": HIDDEN, "promenade": HIDDEN}
    # 10 cu bilet, 10 fără: nimic de ascuns.
    assert occupancy["inside"] == {"total": shown(20), "ticket": shown(10), "promenade": shown(10)}


# --- Timp petrecut ---


def visit(zone, start, end):
    return [enter(PERIMETER, start), enter(zone, start), leave(zone, end), leave(PERIMETER, end)]


def test_dwell(night):
    # Arena: 10 cu bilet × 60 min, 10 fără × 20 min, plus a doua vizită, de 10 min, a unuia.
    night.phones(9, *visit("arena", "20:00", "21:00"), ticket=True)
    night.phone(
        *visit("arena", "20:00", "21:00"), *visit("arena", "22:00", "22:10"), ticket=True
    )
    night.phones(10, *visit("arena", "20:00", "20:20"))
    dwell = night.get(f"{PATH}/dwell", evening="2025-07-12")
    zones = {zone["zone_id"]: zone for zone in dwell.pop("zones")}
    assert dwell == {
        "event_id": EVENT,
        "evening": "2025-07-12",
        "as_of": stamp("23:00"),
        "simulated": True,
        "audience": "all",
    }
    arena = {"zone_id": "arena", "name": "Nibiru Arena", "zone_type": "stage", "hidden": False}
    # (10 × 3600 + 10 × 1200 + 600) / 21 = 2314,3; a 11-a din 21 de valori este 1200.
    assert zones["arena"] == {**arena, "visits": 21, "devices": 20, "avg_seconds": 2314, "median_seconds": 1200}
    # (10 × 3600 + 600) / 11 = 3327,3
    assert night.zone("dwell", "arena", audience="ticket") == {
        **arena, "visits": 11, "devices": 10, "avg_seconds": 3327, "median_seconds": 3600,
    }  # fmt: skip
    assert night.zone("dwell", "arena", audience="promenade") == {
        **arena, "visits": 10, "devices": 10, "avg_seconds": 1200, "median_seconds": 1200,
    }  # fmt: skip
    # Nicio vizită: zero, fără durate.
    assert zones["beraria"] == {
        "zone_id": "beraria", "name": "Berăria Nibiru", "zone_type": "bar",
        "hidden": False, "visits": 0, "devices": 0,
    }  # fmt: skip


def test_dwell_counts_open_visits_and_hides_small_groups(night):
    open_visit = [enter(PERIMETER, "22:00"), enter("beraria", "22:30"), seen("22:55")]
    night.phones(12, *open_visit, ticket=True)
    beer = {"zone_id": "beraria", "name": "Berăria Nibiru", "zone_type": "bar"}
    assert night.zone("dwell", "beraria")["avg_seconds"] == 1800
    assert night.zone("dwell", "beraria", audience="ticket")["devices"] == 12
    # Trei telefoane fără bilet: se ascund, iar partea cu bilet, din care s-ar afla, la fel.
    night.phones(3, *open_visit)
    assert night.zone("dwell", "beraria")["devices"] == 15
    assert night.zone("dwell", "beraria", audience="promenade") == {**beer, "hidden": True}
    assert night.zone("dwell", "beraria", audience="ticket") == {**beer, "hidden": True}
    # Zece vizite de la același telefon rămân ale unui singur om.
    hour = [visit("loc-joaca", f"21:{minute:02}", f"21:{minute + 3:02}") for minute in range(0, 50, 5)]
    night.phone(*[event for events in hour for event in events])
    assert night.zone("dwell", "loc-joaca")["hidden"] is True


# --- Bilet sau promenadă ---


def test_visitor_split(night):
    night.now("18:50")
    night.phones(10, enter(PERIMETER, "18:05"), leave(PERIMETER, "18:40"), ticket=True)
    night.phones(11, enter(PERIMETER, "18:20"), seen("18:45"))
    night.phones(2, enter(PERIMETER, "18:47"), ticket=True)
    split = night.get(f"{PATH}/visitor-split")
    now = {"total": shown(13), "ticket": HIDDEN, "promenade": HIDDEN}
    assert split == {
        "event_id": EVENT,
        "evening": "2025-07-12",
        "as_of": stamp("18:50"),
        "simulated": True,
        "interval_minutes": 15,
        "now": now,
        "series": [
            {"starts_at": stamp(start), "ends_at": stamp(end), "people": people}
            for start, end, people in [
                ("18:00", "18:15", {"total": shown(10), "ticket": shown(10), "promenade": shown(0)}),
                ("18:15", "18:30", {"total": shown(21), "ticket": shown(10), "promenade": shown(11)}),
                ("18:30", "18:45", {"total": shown(11), "ticket": shown(0), "promenade": shown(11)}),
                ("18:45", "19:00", now),  # în curs, deci la 18:50
            ]
        ],
    }
    assert night.get(f"{PATH}/occupancy")["inside"] == now
    # O seară încheiată are toate cele 48 de intervale, una viitoare, niciunul.
    assert len(night.get(f"{PATH}/visitor-split", evening="2025-07-11")["series"]) == 48
    assert night.get(f"{PATH}/visitor-split", evening="2025-07-13")["series"] == []


def test_a_ticket_registered_later_moves_the_phone_to_the_other_audience(night):
    device, *_ = night.phones(10, enter(PERIMETER, "22:00"), seen("22:55"))
    assert night.get(f"{PATH}/occupancy")["inside"]["promenade"] == shown(10)
    night.api.post(f"/v1/devices/{device}/tickets", json={"code": "FF-DEMO-2026"})
    assert night.get(f"{PATH}/occupancy")["inside"]["promenade"] == HIDDEN


def test_simulated_follows_the_phones_and_the_clock(night):
    inside = [enter(PERIMETER, "22:00"), seen("22:55")]
    night.phone(*inside, virtual=False)
    assert night.get(f"{PATH}/occupancy")["simulated"] is False
    night.now("23:00", simulated=True)
    assert night.get(f"{PATH}/occupancy")["simulated"] is True
    night.now("23:00")
    night.phone(*inside, virtual=True)
    assert night.get(f"{PATH}/occupancy")["simulated"] is True
