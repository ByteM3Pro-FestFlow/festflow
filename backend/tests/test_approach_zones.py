"""Cifrele pe intrări din zonele de apropiere (#103): regulile N1–N6.

N1 (păstrarea zonei) se verifică prin bază și API; N2–N6 pe funcțiile pure din `forecast.py` și
`gate_staffing.py`, cu tabele și cu un test pe mii de seri la întâmplare; apoi o seară întreagă
prin API, cu `APPROACH_ZONES_ENABLED` pornit.
"""

import json
import random
from datetime import timedelta
from uuid import UUID, uuid4

import psycopg
import pytest

from festflow import config, schemas
from festflow.services import content, estimates, forecast, gate_staffing
from festflow.services.clock import Clock
from festflow.services.forecast import GateApproach, GateTally, Ring, Tally
from festflow.services.visits import Visit
from tests.conftest import BACKEND, run_command
from tests.test_figures import EVENT, PATH, PERIMETER, at, enter, leave
from tests.test_forecast import approach, night  # noqa: F401  (fixture-ul `night`)
from tests.test_gate_staffing import GATES, NOON, example, picture

ZONES = {
    "apropiere-vest-alee": "poarta-vest",
    "apropiere-vest-gara": "poarta-vest",
    "apropiere-est-faleza": "poarta-est",
    "apropiere-est-statiune": "poarta-est",
}
ENTRANCES = ["poarta-vest", "poarta-est"]
VEST, VEST_2, EST, EST_2 = ZONES
# O zonă care ar duce spre Poarta Arenei, o poartă din interior: nu dă nicio intrare.
ARENA = "apropiere-arena"
THRESHOLDS = (5000, 4000, 3000, 2000, 1000)
NOW = at("20:50")
SINCE = at("18:00") - forecast.SIGNALS_FROM
SMALL = (0, 1, 9, 10)


def is_small(number):
    return 1 <= number <= 9


def phone(*signals, stays=()):
    """Un telefon cu semnalele `(trimis, minute până la sosire, distanță, zonă)`; `trimis` este
    o oră locală sau un moment."""
    guest = forecast.Guest(virtual=True)
    guest.stays = [Visit(PERIMETER, at(start), at(end) if end else None) for start, end in stays]
    guest.stay_starts = [visit.start for visit in guest.stays]
    items = []
    for sent, minutes, distance, zone in signals:
        moment = at(sent) if isinstance(sent, str) else sent
        items.append((moment, moment + timedelta(minutes=minutes), distance, zone))
    forecast._place(guest, items, SINCE, NOW)
    return guest


# --- Criteriul 4: N2, intrarea unui telefon ---


@pytest.mark.parametrize(
    ("signals", "stays", "expected"),
    [
        # Niciun `approach` cu zonă.
        ([("20:40", 20, 3000, None)], (), None),
        # O zonă.
        ([("20:40", 20, 3000, VEST)], (), "poarta-vest"),
        # Două zone, în ordine: contează ultima.
        ([("20:30", 20, 4000, VEST), ("20:40", 20, 3000, EST)], (), "poarta-est"),
        # Zonă, apoi un `approach` fără zonă: inelul se schimbă, intrarea rămâne.
        ([("20:30", 20, 4000, VEST_2), ("20:40", 20, 3000, None)], (), "poarta-vest"),
        # Zonă, ieșire, `approach` fără zonă: zona a fost înaintea ultimei ieșiri.
        ([("20:00", 5, 1000, VEST), ("20:40", 20, 3000, None)], (("20:05", "20:20"),), None),
        # Zonă după ieșire: contează.
        ([("20:30", 5, 1000, EST_2), ("20:40", 20, 3000, None)], (("20:05", "20:20"),), "poarta-est"),
        # Zona serii trecute nu este printre semnalele serii.
        ([(at("20:30") - timedelta(days=1), 20, 3000, VEST), ("20:40", 20, 3000, None)], (), None),
        # Ultima zonă duce spre o poartă care nu este intrare în complex: nicio intrare.
        ([("20:30", 20, 4000, VEST), ("20:40", 20, 3000, ARENA)], (), None),
        # Un semnal sosit târziu se așază după momentul lui: EST, trimis ultimul, decide.
        ([("20:40", 20, 3000, EST), ("20:30", 20, 4000, VEST)], (), "poarta-est"),
        # Un semnal de după `now` nu se citește încă.
        ([("20:40", 20, 3000, VEST), ("20:55", 20, 2000, EST)], (), "poarta-vest"),
    ],
)
def test_the_gate_of_a_phone(signals, stays, expected):
    guest = phone(*signals, stays=stays)
    assert guest.state(NOW)[0] == forecast.ON_THE_WAY
    assert guest.gate(NOW, ZONES) == expected


# --- Criteriul 5: N3 și N4, `gates` pe inele ---


def ring_view(*groups):
    """Telefoane pe drum, câte un grup `(câte, distanță, zonă, minute până la sosire)`, toate
    trimise la 20:45. Verifică întâi că inelele sunt cele fără zone."""
    guests = {
        uuid4(): phone(("20:45", minutes, distance, zone))
        for number, distance, zone, minutes in groups
        for _ in range(number)
    }
    rings, puppets, approach = forecast._rings(guests, THRESHOLDS, NOW, False, ENTRANCES, ZONES)
    plain, _, _ = forecast._rings(guests, THRESHOLDS, NOW, False)
    assert rings == plain and puppets == []
    return rings, approach


def gate_devices(approach):
    return {gate.gate_id: gate.on_the_way.devices for gate in approach.gates}


@pytest.mark.parametrize("number", SMALL)
def test_n4_a_gate_with_few_phones_hides_all_gates(number):
    rings, approach = ring_view((number, 3000, VEST, 5), (10, 3000, EST, 5))
    assert gate_devices(approach) == {"poarta-vest": number, "poarta-est": 10}
    assert approach.zoned == ENTRANCES
    assert approach.hidden is is_small(number)


@pytest.mark.parametrize("number", SMALL)
def test_n4_few_phones_without_a_gate_in_total_hide_all_gates(number):
    # Toate pe un singur inel, deci și inelul are tot atâtea fără intrare: condiția a doua nu
    # se poate separa de a treia (un total de 1–9 înseamnă cel puțin un inel cu 1–9).
    _, approach = ring_view((10, 3000, VEST, 5), (10, 3000, EST, 5), (number, 3000, None, 5))
    assert approach.hidden is is_small(number)
    # O zonă spre o poartă din interior este ca lipsa zonei.
    _, approach = ring_view((10, 3000, VEST, 5), (10, 3000, EST, 5), (number, 3000, ARENA, 5))
    assert approach.hidden is is_small(number)


@pytest.mark.parametrize("number", SMALL)
def test_n4_few_phones_without_a_gate_on_one_ring_hide_all_gates(number):
    # Pe inelul de 5 km sunt `number` fără intrare, dar inelul are cel puțin 20 și totalul celor
    # fără intrare cel puțin 10: doar condiția a treia.
    rings, approach = ring_view(
        (number, 5000, None, 5), (10, 5000, VEST, 5), (10, 5000, EST, 5), (10, 3000, None, 5)
    )
    assert not any(ring.hidden for ring in rings)
    assert approach.hidden is is_small(number)


@pytest.mark.parametrize("number", SMALL)
def test_n4_a_hidden_ring_hides_all_gates_when_phones_have_a_gate(number):
    # Inelul de 1 km are `number` telefoane, toate spre Vest; Vest are 10 + `number`.
    rings, approach = ring_view((10, 3000, VEST, 5), (number, 1000, VEST, 5), (10, 3000, EST, 5))
    assert any(ring.hidden for ring in rings) is is_small(number)
    assert gate_devices(approach) == {"poarta-vest": 10 + number, "poarta-est": 10}
    assert approach.hidden is is_small(number)


@pytest.mark.parametrize("number", SMALL)
def test_n4_a_hidden_ring_with_no_phone_at_a_gate_hides_nothing(number):
    ring = Ring(1000, Tally(3), Tally(), hidden=True)
    assert forecast._gates_hidden([ring], [0], [0, 0]) is False
    assert forecast._gates_hidden([ring], [0], [0, number]) is (number > 0)


def test_n3_a_phone_beyond_the_last_ring_is_at_no_gate():
    rings, approach = ring_view((10, 3000, VEST, 5), (5, 5200, VEST, 5), (10, 3000, EST, 25))
    assert gate_devices(approach) == {"poarta-vest": 10, "poarta-est": 10}
    assert {gate.gate_id: gate.arriving.devices for gate in approach.gates} == {
        "poarta-vest": 10, "poarta-est": 0,
    }  # fmt: skip
    assert approach.hidden is False


def test_n3_only_gates_some_zone_leads_to_are_listed():
    guests = {uuid4(): phone(("20:45", 5, 3000, VEST)) for _ in range(10)}
    only_vest = {VEST: "poarta-vest"}
    _, _, approach = forecast._rings(guests, THRESHOLDS, NOW, False, ENTRANCES, only_vest)
    assert [gate.gate_id for gate in approach.gates] == ENTRANCES
    assert approach.zoned == ["poarta-vest"]


def test_n3_after_the_evening_nobody_is_at_a_gate():
    guests = {uuid4(): phone(("20:45", 5, 3000, VEST)) for _ in range(10)}
    _, _, approach = forecast._rings(guests, THRESHOLDS, NOW, True, ENTRANCES, ZONES)
    assert gate_devices(approach) == {"poarta-vest": 0, "poarta-est": 0}


# --- Criteriul 6: N5 și N6, `/gate-staffing` ---


def visible(devices):
    return schemas.Estimate(hidden=False, people=devices, devices=devices)


HIDDEN_ESTIMATE = schemas.Estimate(hidden=True)


def gates_of(*rows, shown=True, ring_arriving=None, ring_arriving_hidden=False, loose_late=0):
    """`GateApproach` din `(gate_id, pe drum, sosesc în 15 minute)`. Fără altă valoare, pe
    inele sosesc exact cei cu intrare."""
    return GateApproach(
        gates=[GateTally(gate, Tally(on), Tally(soon)) for gate, on, soon in rows],
        shown=shown,
        factors=estimates.NO_REFERENCE,
        ring_arriving=sum(soon for _, _, soon in rows) if ring_arriving is None else ring_arriving,
        ring_arriving_hidden=ring_arriving_hidden,
        loose_late=loose_late,
    )


def split(total, approach):
    return {
        gate: arriving.model_dump(exclude_none=True)
        for gate, (share, arriving) in gate_staffing.approach_split(total, ENTRANCES, approach).items()
        if share is None
    }


ALL_HIDDEN = {"poarta-vest": {"hidden": True}, "poarta-est": {"hidden": True}}


def shown_split(vest, est):
    return {
        "poarta-vest": {"hidden": False, "people": vest, "devices": vest},
        "poarta-est": {"hidden": False, "people": est, "devices": est},
    }


def test_n6_hidden_venue_arrivals_hide_every_gate():
    approach = gates_of(("poarta-vest", 20, 20), ("poarta-est", 20, 20))
    assert split(HIDDEN_ESTIMATE, approach) == ALL_HIDDEN
    assert split(visible(40), approach) == shown_split(20, 20)


@pytest.mark.parametrize("number", SMALL)
def test_n6_a_gate_with_few_arriving_phones_hides_every_gate(number):
    approach = gates_of(("poarta-vest", number, number), ("poarta-est", 10, 10))
    expected = ALL_HIDDEN if is_small(number) else shown_split(number, 10)
    assert split(visible(number + 20), approach) == expected


@pytest.mark.parametrize("number", SMALL)
def test_n6_few_expected_phones_without_a_gate_hide_every_gate(number):
    approach = gates_of(("poarta-vest", 10, 10), ("poarta-est", 10, 10))
    expected = ALL_HIDDEN if is_small(number) else shown_split(10, 10)
    assert split(visible(20 + number), approach) == expected


@pytest.mark.parametrize("number", SMALL)
def test_n6_few_phones_on_the_way_not_arriving_hide_every_gate_while_gates_are_shown(number):
    rows = (("poarta-vest", 10 + number, 10), ("poarta-est", 10, 10))
    expected = ALL_HIDDEN if is_small(number) else shown_split(10, 10)
    assert split(visible(30), gates_of(*rows)) == expected
    # Cu `gates[].on_the_way` ascuns, scăderea nu se poate face.
    assert split(visible(30), gates_of(*rows, shown=False)) == shown_split(10, 10)


@pytest.mark.parametrize("number", SMALL)
def test_n6e_few_ring_phones_arriving_without_a_gate_hide_every_gate(number):
    # Pe inele sosesc 20 cu intrare și `number` fără; incinta are încă 10 (dincolo de inele sau
    # neplecați), deci a treia condiție vede `number` + 10.
    approach = gates_of(("poarta-vest", 10, 10), ("poarta-est", 10, 10), ring_arriving=20 + number)
    expected = ALL_HIDDEN if is_small(number) else shown_split(10, 10)
    assert split(visible(30 + number), approach) == expected


@pytest.mark.parametrize("number", SMALL)
def test_n6f_a_hidden_ring_arriving_figure_hides_every_gate_when_phones_arrive_at_gates(number):
    rows = (("poarta-vest", number, number), ("poarta-est", 0, 0))
    approach = gates_of(*rows, ring_arriving=number + 10, ring_arriving_hidden=True)
    # Alți 10 sosesc pe inele fără intrare, deci N6-e nu se aplică; Est are zero.
    if number == 0:
        assert split(visible(10), approach) == shown_split(0, 0)
    else:
        assert split(visible(number + 10), approach) == ALL_HIDDEN
    # Cu 10 la Vest, inelul ascuns este singurul motiv; fără inel ascuns, se văd.
    rows = (("poarta-vest", 10, 10), ("poarta-est", number, number))
    hidden_ring = gates_of(*rows, ring_arriving=20 + number, ring_arriving_hidden=True)
    shown_ring = gates_of(*rows, ring_arriving=20 + number)
    assert split(visible(30 + number), hidden_ring) == ALL_HIDDEN
    expected = ALL_HIDDEN if is_small(number) else shown_split(10, number)
    assert split(visible(30 + number), shown_ring) == expected


@pytest.mark.parametrize("number", SMALL)
def test_n6g_few_ring_phones_without_a_gate_not_arriving_hide_every_gate_while_gates_are_shown(
    number,
):
    rows = (("poarta-vest", 10, 10), ("poarta-est", 10, 10))
    expected = ALL_HIDDEN if is_small(number) else shown_split(10, 10)
    assert split(visible(20), gates_of(*rows, loose_late=number)) == expected
    # Cu `gates[].on_the_way` ascuns, scăderea nu se poate face.
    assert split(visible(20), gates_of(*rows, loose_late=number, shown=False)) == shown_split(10, 10)


def test_n6g_the_late_phones_without_a_gate_come_from_rings():
    # Pe inele: 10 spre Vest care nu sosesc, 10 fără zonă care sosesc, 5 fără zonă și 3 spre
    # Poarta Arenei care nu sosesc: 8 fără intrare care nu sosesc.
    _, approach = ring_view(
        (10, 3000, VEST, 30), (10, 3000, None, 5), (5, 3000, None, 30), (3, 3000, ARENA, 30)
    )
    assert approach.loose_late == 8


def test_n6ef_the_ring_facts_come_from_rings():
    # 10 la Vest, 10 la Est, 3 fără zonă, toți la 3 km și sosesc: inelul de 3 km are 23 care
    # sosesc, deci 3 fără intrare; un inel de 1 km cu 3 spre Vest are `arriving_15m` ascuns.
    _, approach = ring_view((10, 3000, VEST, 5), (10, 3000, EST, 5), (3, 3000, None, 5))
    assert (approach.ring_arriving, approach.ring_arriving_hidden) == (23, False)
    _, approach = ring_view((10, 3000, VEST, 5), (3, 1000, VEST, 5), (10, 3000, EST, 5))
    assert (approach.ring_arriving, approach.ring_arriving_hidden) == (23, True)


def staffing_rows(approach, total, shown=None):
    clock = Clock(now=NOON, wall_now=NOON)
    answer = gate_staffing.staffing(
        EVENT, clock, PERIMETER, GATES, shown, total, False, approach
    ).model_dump(mode="json", exclude_none=True)
    return answer, {row["gate_id"]: row for row in answer["gates"]}


def test_n5_rows_with_approach_zones():
    answer, rows = staffing_rows(
        gates_of(("poarta-vest", 30, 30), ("poarta-est", 30, 20)), visible(65), picture()
    )
    assert answer["arrivals_source"] == "approach_zones"
    assert rows["poarta-vest"]["arriving_15m"] == {"hidden": False, "people": 30, "devices": 30}
    assert rows["poarta-est"]["arriving_15m"] == {"hidden": False, "people": 20, "devices": 20}
    for gate in ENTRANCES:
        assert "arrival_share" not in rows[gate]
        assert rows[gate]["inputs"] == ["arrivals", "approach_zones", "entries", "queue", "operations"]
    assert "arriving_15m" not in rows["poarta-arena"]


def test_n5_a_closed_gate_keeps_its_count_and_needs_nobody():
    body = example()
    for gate in body["gates"]:
        if gate["gate_id"] == "poarta-est":
            gate["open"] = False
    _, rows = staffing_rows(
        gates_of(("poarta-vest", 30, 30), ("poarta-est", 20, 20)), visible(60), picture(body)
    )
    est = rows["poarta-est"]
    assert est["arriving_15m"] == {"hidden": False, "people": 20, "devices": 20}
    assert (est["open"], est["lanes_needed"], est["staff_needed"]) == (False, 0, 0)


def test_n5_a_gate_no_zone_leads_to_has_zero():
    # Doar Vest are zone: Est arată zero, iar ascunderea privește tot ce nu are intrare.
    answer, rows = staffing_rows(gates_of(("poarta-vest", 30, 30)), visible(40))
    assert rows["poarta-est"]["arriving_15m"] == {"hidden": False, "people": 0, "devices": 0}
    assert rows["poarta-vest"]["arriving_15m"] == {"hidden": False, "people": 30, "devices": 30}
    assert rows["poarta-est"]["inputs"] == ["arrivals", "approach_zones"]
    # 30 la Vest și 5 fără intrare: se ascund toate.
    answer, rows = staffing_rows(gates_of(("poarta-vest", 30, 30)), visible(35))
    for gate in ENTRANCES:
        assert rows[gate]["arriving_15m"] == {"hidden": True} and rows[gate]["inputs"] == []
        assert "lanes_needed" not in rows[gate]


def test_n6_hidden_rows_fall_back_to_measured_entries():
    _, rows = staffing_rows(
        gates_of(("poarta-vest", 3, 3), ("poarta-est", 30, 30)), visible(40), picture()
    )
    vest = rows["poarta-vest"]
    assert vest["arriving_15m"] == {"hidden": True} and "arrival_share" not in vest
    assert vest["inputs"] == ["entries", "queue", "operations"]
    # R7 doar din intrările măsurate (310 în 5 minute) și din coadă (180): 90/min, 4 culoare.
    assert (vest["lanes_needed"], vest["staff_needed"]) == (4, 2)


def test_without_approach_the_rows_are_those_of_entry_share():
    answer, _ = staffing_rows(None, visible(364), picture())
    assert answer["arrivals_source"] == "entry_share"


# --- Criteriul 7: mii de seri la întâmplare ---


def published(estimate):
    return None if estimate.hidden else estimate.devices


def test_no_small_group_can_be_found_by_subtraction_on_random_evenings():
    chance = random.Random(103)
    zones = [*ZONES, ARENA, None, None]
    counts = {"gates shown": 0, "arrivals shown": 0}
    for _ in range(5000):
        guests = {}
        for _ in range(chance.randrange(0, 7)):
            size = chance.choice((1, 2, 5, 9, 10, 11, 15, 20))
            distance = chance.choice((500, 1000, 2950, 3000, 4500, 5000, 5200))
            zone = chance.choice(zones)
            minutes = chance.choice((0, 5, 19, 20, 25, 60))
            later = chance.random() < 0.3
            for _ in range(size):
                signals = [("20:40", minutes, distance, zone)]
                if later:
                    signals.append(("20:46", minutes, chance.choice((1000, 3000)), None))
                guests[uuid4()] = phone(*signals)
        rings, _, approach = forecast._rings(guests, THRESHOLDS, NOW, False, ENTRANCES, ZONES)
        plain, _, _ = forecast._rings(guests, THRESHOLDS, NOW, False)
        assert rings == plain

        # Ce se publică: inelele, `gates`, `next_15m` al incintei și `arriving_15m` pe intrări.
        factors = estimates.NO_REFERENCE
        ring_on = [published(forecast._estimate(r.on_the_way, factors, r.hidden)) for r in rings]
        gate_on = {
            gate.gate_id: published(forecast._estimate(gate.on_the_way, factors, approach.hidden))
            for gate in approach.gates
        }
        # `next_15m`: toți cei pe drum care sosesc în 15 minute, și cei de dincolo de inele, plus
        # neplecații așteptați (câțiva la întâmplare).
        expected = chance.choice((0, 0, 3, 10, 12))
        for guest in guests.values():
            state, arrival = guest.state(NOW)
            expected += state == forecast.ON_THE_WAY and arrival < NOW + forecast.RING_AHEAD
        venue = forecast._estimate(Tally(expected), factors)
        shown = GateApproach(
            approach.gates, not approach.hidden, factors,
            approach.ring_arriving, approach.ring_arriving_hidden, approach.loose_late,
        )  # fmt: skip
        ring_soon = [published(forecast._estimate(r.arriving, factors, r.arriving_hidden)) for r in rings]
        arriving = {
            gate: published(estimate)
            for gate, (_, estimate) in gate_staffing.approach_split(venue, ENTRANCES, shown).items()
        }

        for value in [*ring_on, *gate_on.values(), *arriving.values(), published(venue)]:
            assert value is None or not is_small(value)
        # Adevărul, numărat aici independent: intrarea fiecărui telefon de pe un inel.
        loose = dict.fromkeys(THRESHOLDS, 0)
        for guest in guests.values():
            state, _ = guest.state(NOW)
            distance = guest.last_distance(NOW) if state == forecast.ON_THE_WAY else None
            if distance is None or distance > THRESHOLDS[0]:
                continue
            ring = min(threshold for threshold in THRESHOLDS if threshold >= distance)
            zone = next((zone for zone in reversed(guest.zones) if zone), None)
            loose[ring] += ZONES.get(zone) is None
        if all(value is not None for value in gate_on.values()):
            counts["gates shown"] += 1
            # N4: din inele minus intrări, în total și pe fiecare inel.
            if all(value is not None for value in ring_on):
                assert not is_small(sum(ring_on) - sum(gate_on.values()))
            assert not is_small(sum(loose.values()))
            assert not any(is_small(number) for number in loose.values())
            # Un inel ascuns s-ar afla din intrări: atunci intrările sunt toate zero.
            if None in ring_on:
                assert sum(gate_on.values()) == 0
        if all(value is not None for value in arriving.values()):
            counts["arrivals shown"] += 1
            # N6: incinta minus intrările, apoi pe drum minus cei care sosesc.
            assert not is_small(published(venue) - sum(arriving.values()))
            if all(value is not None for value in gate_on.values()):
                for gate in ENTRANCES:
                    assert not is_small(gate_on[gate] - arriving[gate])
            # N6-e: inelele minus intrările; N6-f: un `arriving_15m` ascuns pe un inel s-ar afla
            # din intrări, deci atunci intrările sunt zero.
            if None in ring_soon:
                assert sum(arriving.values()) == 0
            else:
                assert not is_small(sum(ring_soon) - sum(arriving.values()))
            # N6-g: Σ inele (pe drum − sosesc) − Σ intrări (pe drum − sosesc).
            figures = [*ring_on, *ring_soon, *gate_on.values()]
            if all(value is not None for value in figures):
                late_on_rings = sum(ring_on) - sum(ring_soon)
                late_at_gates = sum(gate_on[gate] - arriving[gate] for gate in ENTRANCES)
                assert not is_small(late_on_rings - late_at_gates)
    # Altfel testul ar verifica doar cifre ascunse.
    assert counts["gates shown"] > 500 and counts["arrivals shown"] > 500, counts


# --- Criteriul 1: migrarea ---


def test_the_migration_goes_up_down_and_up_on_an_empty_database(postgres_dsn):
    name = f"approach_{uuid4().hex[:8]}"
    with psycopg.connect(postgres_dsn, autocommit=True) as connection:
        connection.execute(f"CREATE DATABASE {name}")
    url = postgres_dsn.rsplit("/", 1)[0].replace("postgresql://", "postgresql+psycopg://", 1)
    url = f"{url}/{name}"
    plain = url.replace("postgresql+psycopg://", "postgresql://", 1)

    def has_column():
        with psycopg.connect(plain) as connection:
            return bool(
                connection.execute(
                    "SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = 'location_events' AND column_name = 'approach_zone_id'"
                ).fetchall()
            )

    try:
        run_command(url, "alembic", "upgrade", "head")
        assert has_column()
        run_command(url, "alembic", "downgrade", "-1")
        assert not has_column()
        run_command(url, "alembic", "upgrade", "head")
        assert has_column()
        assert "No new upgrade operations" in run_command(url, "alembic", "check")
    finally:
        with psycopg.connect(postgres_dsn, autocommit=True) as connection:
            connection.execute(f"DROP DATABASE {name} WITH (FORCE)")


# --- Criteriul 2: ingestia ---


def zone_ids(database):
    return dict(
        database.execute(
            "SELECT id, approach_zone_id FROM location_events WHERE type = 'approach'"
        ).fetchall()
    )


def test_ingestion_stores_a_known_zone_and_null_for_an_unknown_one(night, database):  # noqa: F811
    [device] = night.crowd(1)
    known, unknown, plain = (str(uuid4()) for _ in range(3))
    batch = [
        {"id": known, "device_id": device, "time_basis": "event", **approach("20:40", 600, approach_zone_id=VEST)},
        {"id": unknown, "device_id": device, "time_basis": "event", **approach("20:41", 600, approach_zone_id="nu-exista")},
        {"id": plain, "device_id": device, "time_basis": "event", **approach("20:42", 600)},
    ]  # fmt: skip
    result = night.api.post("/v1/location-events", json={"events": batch}).json()
    assert result == {"accepted": 3, "duplicates": 0, "rejected": []}
    assert zone_ids(database) == {UUID(known): VEST, UUID(unknown): None, UUID(plain): None}
    # Nicio coordonată pentru un `approach`.
    assert database.execute(
        "SELECT count(*) FROM location_events WHERE type = 'approach' AND position IS NOT NULL"
    ).fetchone() == (0,)

    # Același eveniment a doua oară, cu altă zonă: rămâne primul.
    again = [{**batch[0], "approach_zone_id": EST}]
    result = night.api.post("/v1/location-events", json={"events": again}).json()
    assert result == {"accepted": 0, "duplicates": 1, "rejected": []}
    assert zone_ids(database)[UUID(known)] == VEST


@pytest.mark.parametrize("zone", ["Nu-Este-Slug", "", 7, "a b"])
def test_ingestion_rejects_a_malformed_zone_as_before(night, database, zone):  # noqa: F811
    [device] = night.crowd(1)
    event = {"id": str(uuid4()), "device_id": device, "time_basis": "event"}
    event |= approach("20:40", 600, approach_zone_id=zone)
    result = night.api.post("/v1/location-events", json={"events": [event]}).json()
    assert result == {
        "accepted": 0, "duplicates": 0, "rejected": [{"id": event["id"], "reason": "invalid"}],
    }  # fmt: skip
    assert zone_ids(database) == {}


def zoned_evening(night):  # noqa: F811
    """60 de telefoane pe drum prin zonele ambelor intrări și 15 fără zonă, la 20:50.

    - Vest: 20 prin Alee și 10 prin Gară, la 3 km, cu ETA 20:55 (sosesc în 15 minute);
    - Est: 20 prin Faleză la 2 km, cu ETA 20:55, și 10 prin Drumul dinspre stațiune la 4 km,
      cu ETA 21:15 (nu sosesc în 15 minute);
    - 15 fără zonă, la 3 km, cu ETA 20:55.
    """
    groups = [
        (20, approach("20:45", 600, distance=3000, approach_zone_id=VEST)),
        (10, approach("20:45", 600, distance=3000, approach_zone_id=VEST_2)),
        (20, approach("20:45", 600, distance=2000, approach_zone_id=EST)),
        (10, approach("20:45", 1800, distance=4000, approach_zone_id=EST_2)),
        (15, approach("20:45", 600, distance=3000)),
    ]
    devices = []
    for number, event in groups:
        crowd = night.crowd(number)
        night.each(crowd, event)
        devices += crowd
    return devices


def every_get(night, device):  # noqa: F811
    """JSON-ul fiecărui GET din contract, în afară de fluxul live."""
    paths = [
        f"/v1/devices/{device}/events/{EVENT}/preferences",
        f"/v1/devices/{device}/events/{EVENT}/stats",
        "/v1/events",
        PATH,
        *(
            f"{PATH}/{name}"
            for name in (
                "lineup", "zones", "pois", "occupancy", "dwell", "arrivals", "approach-rings",
                "visitor-split", "forecast", "data-quality", "sensors", "queues", "operations",
                "gate-staffing", "situation", "agent/mode", "agent/decisions", "agent/policies",
            )
        ),
        f"{PATH}/agent/decisions/{uuid4()}",
        "/v1/clock",
        "/v1/simulation/puppets",
        "/v1/simulation/commands",
    ]  # fmt: skip
    return {path: night.api.get(path).text for path in paths}


@pytest.mark.parametrize("enabled", [False, True])
def test_no_response_shows_a_zone(night, monkeypatch, enabled):  # noqa: F811
    monkeypatch.setattr(config, "APPROACH_ZONES_ENABLED", enabled)
    devices = zoned_evening(night)
    forbidden = ["approach_zone_id", *(zone for zone, _ in content.map_approach_zones())]
    answers = every_get(night, devices[0])
    assert json.loads(answers[f"{PATH}/approach-rings"])["rings"]
    for path, text in answers.items():
        for word in forbidden:
            assert word not in text, (path, word)


def test_no_mcp_tool_shows_a_zone(night, monkeypatch):  # noqa: F811
    from tests.test_mcp import TOKEN, serve, with_client

    monkeypatch.setattr(config, "APPROACH_ZONES_ENABLED", True)
    monkeypatch.setattr(config, "MCP_TOKEN", TOKEN)
    zoned_evening(night)
    forbidden = ["approach_zone_id", *(zone for zone, _ in content.map_approach_zones())]
    tools = json.loads((BACKEND / "festflow/mcp_tools.json").read_text())
    with serve() as url:
        for tool in tools["tools"]:
            arguments = {"decision_id": str(uuid4())} if tool["name"] == "get_decision" else {}
            result = with_client(url, lambda client, tool=tool, arguments=arguments: client.call_tool(tool["name"], arguments))
            text = json.dumps(result.structured_content) + " ".join(
                getattr(item, "text", "") for item in result.content
            )
            for word in forbidden:
                assert word not in text, (tool["name"], word)


# --- Criteriul 3: cu steagul oprit, nimic nu se schimbă ---


def test_with_the_flag_off_zones_change_no_answer(night, database, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "APPROACH_ZONES_ENABLED", False)
    groups = [
        (20, 3000, 600, VEST), (10, 3000, 600, VEST_2), (20, 2000, 600, EST),
        (10, 4000, 1800, EST_2), (3, 1000, 300, VEST), (15, 3000, 600, None),
    ]  # fmt: skip
    crowds = [(night.crowd(number), distance, eta, zone) for number, distance, eta, zone in groups]
    night.api.put("/v1/simulation/operations", json=example()).raise_for_status()

    def answers(with_zones):
        database.execute("DELETE FROM location_events")
        for devices, distance, eta, zone in crowds:
            extra = {"approach_zone_id": zone} if with_zones and zone else {}
            night.each(devices, approach("20:45", eta, distance=distance, **extra))
        return [night.api.get(f"{PATH}/{name}").content for name in ("approach-rings", "gate-staffing")]

    without, with_zones = answers(False), answers(True)
    assert database.execute(
        "SELECT count(*) FROM location_events WHERE approach_zone_id IS NOT NULL"
    ).fetchone() == (63,)
    assert with_zones == without
    rings, staffing = (json.loads(body) for body in with_zones)
    assert "gates" not in rings
    assert staffing["arrivals_source"] == "entry_share"


# --- Criteriul 8: o seară prin bază și API, cu steagul pornit ---


def test_n6g_through_the_api(night, monkeypatch):  # noqa: F811
    # 20:50, toți la 3 km, trimiși la 20:45: 10 prin Aleea Vest cu ETA 21:15, 10 fără zonă cu
    # ETA 20:50 și 5 fără zonă cu ETA 21:15.
    monkeypatch.setattr(config, "APPROACH_ZONES_ENABLED", True)
    night.each(night.crowd(10), approach("20:45", 1800, distance=3000, approach_zone_id=VEST))
    night.each(night.crowd(10), approach("20:45", 300, distance=3000))
    night.each(night.crowd(5), approach("20:45", 1800, distance=3000))
    rings = night.get(f"{PATH}/approach-rings", evening="2025-07-12")
    [ring] = [ring for ring in rings["rings"] if ring["distance_m"] == 3000]
    assert (ring["on_the_way"]["devices"], ring["arriving_15m"]["devices"]) == (25, 10)
    assert [gate["on_the_way"] for gate in rings["gates"]] == [
        {"hidden": False, "people": 10, "devices": 10},
        {"hidden": False, "people": 0, "devices": 0},
    ]
    assert night.arrivals()["next_15m"] == {"hidden": False, "people": 10, "devices": 10}
    # Fără N6-g, Vest 0 și Est 0 ar da (25 − 10) − (10 − 0) = 5 telefoane.
    answer = night.get(f"{PATH}/gate-staffing")
    assert answer["arrivals_source"] == "approach_zones"
    for row in answer["gates"]:
        if row["gate_id"] in ENTRANCES:
            assert row["arriving_15m"] == {"hidden": True} and row["inputs"] == []


@pytest.mark.parametrize("enabled", [False, True])
def test_gate_staffing_reads_one_outlook(night, monkeypatch, enabled):  # noqa: F811
    # `night` pune `SHARED_SECONDS` la 0: fiecare citire a prognozei ar face un calcul nou.
    monkeypatch.setattr(config, "APPROACH_ZONES_ENABLED", enabled)
    zoned_evening(night)
    real, calls = forecast._load, []

    async def counted(*arguments):
        calls.append(arguments[1:])
        return await real(*arguments)

    monkeypatch.setattr(forecast, "_load", counted)
    answer = night.get(f"{PATH}/gate-staffing")
    assert answer["arrivals_source"] == ("approach_zones" if enabled else "entry_share")
    assert calls == [(EVENT, None)]


def test_a_zoned_evening_through_the_api(night, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "APPROACH_ZONES_ENABLED", True)
    zoned_evening(night)
    # Un tablou la zi în care sosirile câștigă: fără intrări măsurate și fără coadă la intrări,
    # iar un culoar servește 0,5 oameni pe minut.
    body = example()
    body["dispatcher"]["gate_lane_rate_per_minute"] = 0.5
    for gate in body["gates"]:
        if gate["gate_id"] in ENTRANCES:
            gate["entries_5m"], gate["queue"] = 0, 0
    night.api.put("/v1/simulation/operations", json=body).raise_for_status()

    rings = night.get(f"{PATH}/approach-rings", evening="2025-07-12")
    # Inelele: 5 km 0; 4 km cei 10 spre Est care nu sosesc; 3 km cei 30 spre Vest și 15 fără
    # zonă (toți sosesc); 2 km cei 20 spre Est care sosesc; 1 km 0.
    assert [(ring["distance_m"], ring["on_the_way"]["devices"], ring["arriving_15m"]["devices"]) for ring in rings["rings"]] == [
        (5000, 0, 0), (4000, 10, 0), (3000, 45, 45), (2000, 20, 20), (1000, 0, 0),
    ]  # fmt: skip
    # Fără intrare: 15 în total, 15 pe inelul de 3 km; niciun inel ascuns: `gates` se vede.
    assert rings["gates"] == [
        {"gate_id": "poarta-vest", "name": "Acces rapid Vest", "on_the_way": {"hidden": False, "people": 30, "devices": 30}},
        {"gate_id": "poarta-est", "name": "Acces rapid Est", "on_the_way": {"hidden": False, "people": 30, "devices": 30}},
    ]  # fmt: skip
    # Incinta: 30 + 20 + 15 = 65 sosesc în 15 minute.
    assert night.arrivals()["next_15m"] == {"hidden": False, "people": 65, "devices": 65}

    answer = night.get(f"{PATH}/gate-staffing")
    assert answer["arrivals_source"] == "approach_zones"
    assert answer["operations_status"] == "ok"
    rows = {row["gate_id"]: row for row in answer["gates"]}
    # 65 − (30 + 20) = 15 fără intrare; la Est 30 pe drum − 20 sosesc = 10: nimic ascuns.
    # Vest: 30 în 15 minute = 2/min; × 1,1 = 2,2/min; ÷ 0,5 = 4,4 → 5 culoare; 5 − 2 de bază
    #       = 3 angajați; are 1, deci lipsesc 2.
    # Est:  20 în 15 minute = 1,33/min; × 1,1 = 1,47/min; ÷ 0,5 = 2,93 → 3 culoare; 3 − 2 de
    #       bază = 1 angajat; are 2, deci unul în plus.
    expected = {
        "poarta-vest": ({"hidden": False, "people": 30, "devices": 30}, 5, 3, 2),
        "poarta-est": ({"hidden": False, "people": 20, "devices": 20}, 3, 1, -1),
    }
    for gate, (arriving, lanes, staff, gap) in expected.items():
        row = rows[gate]
        assert (row["arriving_15m"], row["lanes_needed"], row["staff_needed"], row["gap"]) == (
            arriving, lanes, staff, gap,
        )  # fmt: skip
        assert "arrival_share" not in row
        assert row["inputs"] == ["arrivals", "approach_zones", "entries", "queue", "operations"]
    assert "arriving_15m" not in rows["poarta-arena"]

    # Același răspuns cu steagul oprit, în afară de sursă: împărțire după intrări (aici zero,
    # deci părți egale).
    monkeypatch.setattr(config, "APPROACH_ZONES_ENABLED", False)
    assert "gates" not in night.get(f"{PATH}/approach-rings", evening="2025-07-12")
    assert night.get(f"{PATH}/gate-staffing")["arrivals_source"] == "entry_share"
