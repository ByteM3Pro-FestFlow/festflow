"""Detectorul de probleme (`GET /v1/events/{event_id}/situation`).

Primele teste sunt pe regulile pure, fără bază de date: sub, la și peste fiecare prag, cu
gravitatea calculată de mână în comentarii. Restul trec prin API, peste baza demo.
"""

import asyncio
import json
import random
import time
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event as sqlalchemy_event
from sqlalchemy import text

from festflow import config, schemas
from festflow.services import (
    commands,
    estimates,
    evening_lock,
    forecast,
    gate_staffing,
    operations,
    simulation,
    situation,
)  # fmt: skip
from festflow.services.clock import Anchor, Clock
from festflow.services.situation import Inputs
from tests.conftest import REPO
from tests.test_figures import EVENT, PATH, PERIMETER, Night, at, enter, seen, stamp

EXAMPLES = REPO / "contracts/examples/operations"
NOW = datetime(2025, 7, 12, 18, 30, tzinfo=UTC)
OPENS_AT = datetime(2000, 1, 1, tzinfo=UTC)
SITUATION = f"{PATH}/situation"
ZERO = schemas.Estimate(hidden=False, people=0, devices=0)
HIDDEN = schemas.Estimate(hidden=True)


def visible(people, devices=None):
    return schemas.Estimate(
        hidden=False, people=people, devices=people if devices is None else devices
    )


def example():
    return json.loads((EXAMPLES / "evening-peak.json").read_text())


def dump(findings):
    return [
        {"id": finding.id, "kind": finding.kind, "severity": finding.severity}
        for finding in findings
    ]


def evidence(finding):
    return [item.model_dump(mode="json", exclude_none=True) for item in finding.evidence]


# --- Construirea răspunsurilor serviciilor ---


def breakdown(total):
    return schemas.AudienceBreakdown(total=total, ticket=total, promenade=ZERO)


def zone(people, capacity, *, zone_id="arena", name="Nibiru Arena"):
    total = people if isinstance(people, schemas.Estimate) else visible(people)
    return schemas.ZoneOccupancy.of(
        zone_id=zone_id, name=name, zone_type="stage", requires_ticket=True, capacity=capacity,
        people=breakdown(total),
    )  # fmt: skip


def occupancy(*zones):
    return schemas.Occupancy(
        event_id=EVENT, as_of=NOW, simulated=True, inside=breakdown(ZERO),
        departed_last_hour=ZERO, zones=list(zones),
    )  # fmt: skip


def queue(waiting, wait_seconds=None, *, category="food", status="ok", poi_id="mancare-kfc"):
    return schemas.PoiQueue.of(
        poi_id=poi_id, name="KFC", category=category, zone_id="food-corner", waiting=waiting,
        wait_seconds=wait_seconds, level="busy", trend="steady", measured_at=NOW, status=status,
    )  # fmt: skip


def queues(*rows):
    return schemas.Queues(event_id=EVENT, as_of=NOW, simulated=True, queues=list(rows))


def gate(gap, *, open_=True, arriving=None, gate_id="poarta-vest", name="Acces rapid Vest"):
    return schemas.GateStaffingRow.of(
        gate_id=gate_id, name=name, zone_id=PERIMETER, open=open_, arriving_15m=arriving,
        queue=180, wait_seconds=144, lanes=3, base_lanes=2, lanes_needed=12, staff_needed=10,
        staff_present=10 - gap, staff_en_route=0, gap=gap, inputs=["queue", "operations"],
    )  # fmt: skip


def staffing(*rows, status="ok"):
    return schemas.GateStaffing(
        event_id=EVENT, as_of=NOW, simulated=True, horizon_seconds=900,
        arrivals_source="entry_share", operations_status=status, target_wait_seconds=120,
        lane_rate_per_minute=25, min_staff=1, max_staff=12, gates=list(rows),
    )  # fmt: skip


def incident(kind="medical", state="responding", required=2, responding=0, present=0, **more):
    return {
        "id": "incident-5", "kind": kind, "label": "Urgență medicală la Nibiru Arena",
        "state": state, "opened_at": "2025-07-12T18:20:00Z", "required": required,
        "present": present, "responding": responding, **more,
    }  # fmt: skip


def picture(incidents=None, seconds_old=0, body=None):
    body = body or example()
    if incidents is not None:
        body["incidents"] = incidents
    clock = Clock(now=NOW, wall_now=NOW)
    return operations.picture(clock, NOW - timedelta(seconds=seconds_old), body)


def deadline(seconds):
    return (NOW + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def prognosis(seconds, people=None):
    people = visible(2400, 480) if people is None else people
    starts_at = NOW + timedelta(seconds=seconds)
    peak = schemas.PeakInterval(starts_at=starts_at, ends_at=starts_at + timedelta(minutes=15), people=people)  # fmt: skip
    return schemas.Forecast(
        event_id=EVENT, evening=date(2025, 7, 12), as_of=NOW, simulated=True,
        interval_minutes=15, curve=[], peak=schemas.ForecastPeaks(predicted=peak, corrected=peak),
        artists=[],
    )  # fmt: skip


def quality(freshness=None, *, last_event_at=None):
    if freshness is not None and last_event_at is None:
        last_event_at = NOW - timedelta(seconds=freshness)
    nobody = schemas.Count(hidden=False, value=0)
    return schemas.DataQuality.of(
        event_id=EVENT, as_of=NOW, simulated=True, min_group_size=10,
        last_event_at=last_event_at, freshness_seconds=freshness,
        sample=schemas.SampleSize(active_devices=nobody, devices_inside=nobody), scaling=[],
        sensors=[],
    )  # fmt: skip


def sensor(status, *, total=5, access="public", sensor_id="senzor-vest"):
    return schemas.SensorCount.of(
        sensor_id=sensor_id, name="Senzor", gate_id="poarta-vest", zone_id=PERIMETER,
        access=access, location=schemas.Coordinates(lat=43.96, lon=28.64), virtual=True,
        status=status, total=total,
    )  # fmt: skip


def counts(*sensors):
    return schemas.SensorCounts(
        event_id=EVENT, evening=date(2025, 7, 12), as_of=NOW, simulated=True, sensors=list(sensors)
    )


def inputs(**changes):
    values = {
        "clock": Clock(now=NOW, wall_now=NOW),
        "opens_at": OPENS_AT,
        "occupancy": occupancy(),
        "queues": queues(),
        "forecast": prognosis(-600),
        "gate_staffing": staffing(),
        "picture": None,
        "data_quality": quality(),
        "sensors": counts(),
        **changes,
    }
    return Inputs(**values)


# --- 1. Pragurile, regulă cu regulă ---


@pytest.mark.parametrize(
    "people, kind, grade",
    [
        (79, None, None),
        (80, "zone_near_capacity", 0.5),  # 0,5 + 0
        (99, "zone_near_capacity", 0.69),  # 0,5 + 0,19
        (100, "zone_over_capacity", 0.8),  # 0,8 + 0
        (120, "zone_over_capacity", 1.0),  # 0,8 + 0,2
        (150, "zone_over_capacity", 1.0),  # 0,8 + 0,5, plafonat la 1
    ],
)
def test_zone_capacity_thresholds(people, kind, grade):
    found = situation.zone_capacity(occupancy(zone(people, 100)))
    if kind is None:
        assert found == []
    else:
        assert dump(found) == [
            {"id": f"{kind.replace('_', '-')}:arena", "kind": kind, "severity": grade}
        ]


def test_a_zone_gives_one_capacity_problem_and_zones_without_capacity_are_skipped():
    found = situation.zone_capacity(
        occupancy(
            zone(130, 100),
            zone(500, None, zone_id="beraria", name="Berăria Nibiru"),
            zone(500, 0, zone_id="sala-comedie", name="The Fool"),
        )
    )
    assert [finding.id for finding in found] == ["zone-over-capacity:arena"]


@pytest.mark.parametrize(
    "wait, grade",
    [
        (479, None),
        (480, 0.3),  # 0,3 + 0,4 × 0
        (1200, 0.7),  # 0,3 + 0,4 × 720 ÷ 720
        (2000, 0.7),  # plafonat
    ],
)
def test_stand_wait_thresholds(wait, grade):
    # Cu așteptare, oamenii nu contează: 3 oameni, sub pragul fără așteptare.
    found = situation.stand_queues(queues(queue(3, wait)))
    assert dump(found) == ([] if grade is None else [
        {"id": "stand-queue:mancare-kfc", "kind": "stand_queue", "severity": grade}
    ])  # fmt: skip


@pytest.mark.parametrize(
    "waiting, grade",
    [
        (10, None),
        (11, 0.31),  # 0,3 + 0,4 × 1 ÷ 30 = 0,3133
        (40, 0.7),  # 0,3 + 0,4 × 30 ÷ 30
        (100, 0.7),  # plafonat
    ],
)
def test_stand_waiting_thresholds_without_a_wait(waiting, grade):
    found = situation.stand_queues(queues(queue(waiting)))
    assert dump(found) == ([] if grade is None else [
        {"id": "stand-queue:mancare-kfc", "kind": "stand_queue", "severity": grade}
    ])  # fmt: skip


def test_a_short_wait_wins_over_a_long_line():
    assert situation.stand_queues(queues(queue(100, 479))) == []


@pytest.mark.parametrize("category", ["medical", "service", "activation", "attraction"])
def test_other_categories_never_queue(category):
    assert situation.stand_queues(queues(queue(100, 2000, category=category))) == []


def test_a_queue_without_fresh_data_is_no_problem():
    assert situation.stand_queues(queues(queue(100, 2000, status="no_data"))) == []


@pytest.mark.parametrize(
    "gap, grade",
    [
        (0, None),
        (1, 0.55),  # 0,4 + 0,15
        (4, 1.0),  # 0,4 + 0,6
        (9, 1.0),  # min(9, 4)
    ],
)
def test_gate_gap_thresholds(gap, grade):
    found = situation.gates_understaffed(staffing(gate(gap)))
    assert dump(found) == ([] if grade is None else [
        {"id": "gate-understaffed:poarta-vest", "kind": "gate_understaffed", "severity": grade}
    ])  # fmt: skip


def test_a_closed_gate_or_a_stale_staffing_is_no_problem():
    assert situation.gates_understaffed(staffing(gate(3, open_=False))) == []
    assert situation.gates_understaffed(staffing(gate(3), status="no_data")) == []


@pytest.mark.parametrize(
    "kind, responding, grade",
    [
        ("medical", 0, 1.0),  # 0,9 + 0,1
        ("medical", 1, 0.9),
        ("medical", 2, None),
        ("security", 0, 0.9),  # 0,8 + 0,1
        ("security", 1, 0.8),
        ("security", 2, None),
        ("gate_surge", 0, None),
        ("crowd", 0, None),
        ("staff_shortage", 0, None),
    ],
)
def test_incident_understaffed(kind, responding, grade):
    found = situation.incidents_understaffed(picture([incident(kind, responding=responding)]))
    assert dump(found) == ([] if grade is None else [
        {"id": "incident-understaffed:incident-5", "kind": "incident_understaffed", "severity": grade}
    ])  # fmt: skip


@pytest.mark.parametrize(
    "state, expected",
    [("open", 1), ("responding", 1), ("working", 1), ("resolved", 0), ("failed", 0)],
)
def test_incident_understaffed_only_while_it_is_worked_on(state, expected):
    assert len(situation.incidents_understaffed(picture([incident(state=state)]))) == expected


@pytest.mark.parametrize(
    "seconds, fires",
    [(121, False), (120, True), (0, True), (-1, False)],
)
@pytest.mark.parametrize("kind", ["medical", "security"])
def test_incident_deadline(seconds, fires, kind):
    shown = picture([incident(kind, responding=2, deadline_at=deadline(seconds))])
    found = situation.incident_deadlines(shown, NOW)
    assert dump(found) == ([] if not fires else [
        {"id": "incident-deadline:incident-5", "kind": "incident_deadline", "severity": 1.0}
    ])  # fmt: skip


@pytest.mark.parametrize(
    "changes",
    [
        {"present": 1},
        {"state": "working"},
        {"state": "resolved"},
        {"kind": "gate_surge"},
        {"deadline_at": None},
    ],
)
def test_incident_deadline_needs_nobody_there_and_a_deadline(changes):
    body = incident(responding=2, deadline_at=deadline(60))
    body.update(changes)
    body = {key: item for key, item in body.items() if item is not None}
    assert situation.incident_deadlines(picture([body]), NOW) == []


@pytest.mark.parametrize(
    "seconds, fires",
    [(1201, False), (1200, True), (1, True), (0, False)],
)
def test_forecast_peak(seconds, fires):
    found = situation.forecast_peak(prognosis(seconds))
    assert dump(found) == ([] if not fires else [
        {"id": "forecast-peak:forecast", "kind": "forecast_peak", "severity": 0.3}
    ])  # fmt: skip


def test_a_zero_peak_is_no_problem():
    assert situation.forecast_peak(prognosis(600, ZERO)) == []


@pytest.mark.parametrize("seconds_old, fires", [(60, False), (61, True)])
def test_stale_operations(seconds_old, fires):
    found = situation.stale_operations(picture(seconds_old=seconds_old), NOW)
    assert dump(found) == ([] if not fires else [
        {"id": "stale-data:operations", "kind": "stale_data", "severity": 0.6}
    ])  # fmt: skip
    assert situation.stale_operations(None, NOW) == []


@pytest.mark.parametrize("freshness, fires", [(300, False), (301, True)])
def test_stale_location(freshness, fires):
    found = situation.stale_location(quality(freshness), True, OPENS_AT)
    assert dump(found) == ([] if not fires else [
        {"id": "stale-data:location", "kind": "stale_data", "severity": 0.5}
    ])  # fmt: skip


@pytest.mark.parametrize(
    "seconds, words",
    [
        (0, "mai puțin de un minut"), (59, "mai puțin de un minut"), (60, "1 minut"),
        (119, "1 minut"), (120, "2 minute"), (330, "5 minute"), (450, "7 minute"),
        (1199, "19 minute"), (1200, "20 de minute"),
    ],
)  # fmt: skip
def test_minutes_passed_are_rounded_down(seconds, words):
    assert situation.minutes_passed(seconds) == words


@pytest.mark.parametrize("freshness, words", [(330, "5 minute"), (450, "7 minute"), (3599, "59 de minute")])
def test_the_stale_location_sentence_counts_whole_minutes_passed(freshness, words):
    assert one(situation.stale_location(quality(freshness), True, OPENS_AT)) == (
        f"De {words} nu a mai sosit nicio locație de la telefoane."
    )


def test_the_stale_location_sentence_below_one_minute(monkeypatch):
    # Cu pragul coborât, ca regula să vorbească și sub un minut.
    monkeypatch.setattr(situation.config, "SITUATION_LOCATION_STALE_SECONDS", 0)
    for freshness, words in ((59, "mai puțin de un minut"), (60, "1 minut"), (119, "1 minut")):
        assert one(situation.stale_location(quality(freshness), True, OPENS_AT)) == (
            f"De {words} nu a mai sosit nicio locație de la telefoane."
        )


def test_queue_and_peak_minutes_still_round_half_up():
    assert situation.minutes(450) == "8 minute" and situation.minutes(330) == "6 minute"


def test_stale_location_needs_a_running_clock_and_an_event_this_evening():
    assert situation.stale_location(quality(3600), False, OPENS_AT) == []
    assert situation.stale_location(quality(), True, OPENS_AT) == []
    # Ultimul eveniment este dinaintea serii în curs.
    last = NOW - timedelta(hours=20)
    assert situation.stale_location(quality(72000, last_event_at=last), True, last) == []


def test_running_follows_the_last_anchor():
    stopped = Anchor(wall=NOW, event=NOW, speed=1, running=False)
    going = Anchor(wall=NOW, event=NOW, speed=10, running=True)
    assert situation.running(Clock(now=NOW, wall_now=NOW))
    assert situation.running(Clock(now=NOW, wall_now=NOW, simulated=True, anchors=(going,)))
    paused = Clock(now=NOW, wall_now=NOW, simulated=True, anchors=(going, stopped))
    assert not situation.running(paused)
    assert situation.detect(inputs(clock=paused, data_quality=quality(3600))) == []


@pytest.mark.parametrize(
    "rows, silent",
    [
        ([sensor("ok")], 0),
        ([sensor("no_data")], 1),
        ([sensor("no_data", total=None)], 0),  # nicio citire în seara aceasta
        ([sensor("no_data", access="staff")], 0),
        ([sensor("no_data"), sensor("no_data", sensor_id="senzor-est"), sensor("ok")], 2),
    ],
)
def test_stale_sensors(rows, silent):
    found = situation.stale_sensors(counts(*rows))
    if not silent:
        assert found == []
        return
    assert dump(found) == [{"id": "stale-data:sensors", "kind": "stale_data", "severity": 0.4}]
    assert found[0].evidence[0].value == silent


def test_severity_rounds_halves_up():
    assert situation.severity(0.545) == 0.55
    assert situation.severity(0.5 + (0.845 - 0.8)) == 0.55
    assert situation.severity(1.3) == 1.0


def test_thresholds_have_the_agreed_defaults():
    assert (
        config.SITUATION_ZONE_NEAR_RATIO, config.SITUATION_ZONE_OVER_RATIO,
        config.SITUATION_STAND_WAIT_SECONDS, config.SITUATION_STAND_WAITING,
        config.SITUATION_INCIDENT_DEADLINE_SECONDS, config.SITUATION_PEAK_SECONDS,
        config.SITUATION_LOCATION_STALE_SECONDS,
    ) == (0.8, 1.0, 480, 10, 120, 1200, 300)  # fmt: skip


def test_thresholds_are_read_from_the_settings(monkeypatch):
    monkeypatch.setattr(config, "SITUATION_STAND_WAIT_SECONDS", 300)
    assert len(situation.stand_queues(queues(queue(3, 300)))) == 1


# --- Dovezile ---


def test_zone_evidence():
    [found] = situation.zone_capacity(occupancy(zone(visible(996, 200), 1000)))
    assert found.place == schemas.Place(kind="zone", id="arena", name="Nibiru Arena")
    # 996 ÷ 1000 = 0,996: tăiat la 0,99, nu rotunjit la 1,00.
    assert found.severity == 0.7  # 0,5 + 0,196 = 0,696
    assert evidence(found) == [
        {
            "metric": "zone.occupancy", "label": "Oameni în zonă", "unit": "people",
            "estimate": {"hidden": False, "people": 996, "devices": 200},
            "source": "occupancy", "as_of": "2025-07-12T18:30:00Z",
        },
        {
            "metric": "zone.capacity", "label": "Capacitate", "unit": "people", "value": 1000,
            "source": "occupancy", "as_of": "2025-07-12T18:30:00Z",
        },
        {
            "metric": "zone.occupancy_ratio", "label": "Grad de ocupare", "unit": "ratio",
            "value": 0.99, "source": "occupancy", "as_of": "2025-07-12T18:30:00Z",
        },
    ]  # fmt: skip


def test_stand_evidence():
    [with_wait] = situation.stand_queues(queues(queue(3, 720)))
    assert [item["metric"] for item in evidence(with_wait)] == [
        "stand.wait_seconds",
        "stand.waiting",
    ]
    assert [item["value"] for item in evidence(with_wait)] == [720, 3]
    [without] = situation.stand_queues(queues(queue(25)))
    assert evidence(without) == [
        {
            "metric": "stand.waiting", "label": "Oameni la coadă", "unit": "count", "value": 25,
            "source": "queues", "as_of": "2025-07-12T18:30:00Z",
        }
    ]  # fmt: skip
    assert without.place == schemas.Place(kind="poi", id="mancare-kfc", name="KFC")


def test_gate_evidence_and_the_evening_peak_example():
    answer = gate_staffing.staffing(
        EVENT, Clock(now=NOW, wall_now=NOW), PERIMETER,
        [
            gate_staffing.PublicGate("poarta-arena", "arena", "Poarta Arenei"),
            gate_staffing.PublicGate("poarta-est", PERIMETER, "Acces rapid Est"),
            gate_staffing.PublicGate("poarta-vest", PERIMETER, "Acces rapid Vest"),
        ],
        picture(), visible(1820, 364), False,
    )  # fmt: skip
    [found] = situation.gates_understaffed(answer)
    assert (found.id, found.severity) == ("gate-understaffed:poarta-vest", 0.7)
    assert found.place == schemas.Place(kind="gate", id="poarta-vest", name="Acces rapid Vest")
    assert [
        (item["metric"], item.get("value", item.get("estimate"))) for item in evidence(found)
    ] == [
        ("gate.gap", 2),
        ("gate.staff_needed", 3),
        ("gate.staff_present", 1),
        ("gate.arriving_15m", {"hidden": False, "people": 1612, "devices": 322}),
        ("gate.wait_seconds", 144),
    ]
    assert {item["source"] for item in evidence(found)} == {"gate_staffing"}


def test_a_hidden_arrival_is_left_out_of_gate_evidence():
    for arriving in (HIDDEN, None):
        [found] = situation.gates_understaffed(staffing(gate(2, arriving=arriving)))
        assert "gate.arriving_15m" not in [item.metric for item in found.evidence]
        assert all(item.estimate is None for item in found.evidence)


def test_incident_evidence():
    [found] = situation.incidents_understaffed(picture([incident(responding=1, present=1)]))
    assert found.place == schemas.Place(
        kind="incident", id="incident-5", name="Urgență medicală la Nibiru Arena"
    )
    assert evidence(found) == [
        {
            "metric": f"incident.{name}", "label": label, "unit": "staff", "value": number,
            "source": "operations", "as_of": "2025-07-12T18:30:00Z",
        }
        for name, label, number in (
            ("required", "Angajați ceruți", 2),
            ("responding", "Angajați trimiși", 1),
            ("present", "Angajați la fața locului", 1),
        )
    ]  # fmt: skip
    [late] = situation.incident_deadlines(picture([incident(deadline_at=deadline(90))]), NOW)
    assert [(item.metric, item.value) for item in late.evidence] == [
        ("incident.seconds_to_deadline", 90), ("incident.responding", 0),
    ]  # fmt: skip


def test_a_long_incident_label_is_cut_to_fit_a_place():
    label = "Urgență " * 15
    [found] = situation.incidents_understaffed(picture([incident(label=label.strip())]))
    assert len(found.place.name) == 80 and found.place.name.endswith("…")


def test_forecast_and_stale_evidence():
    [peak] = situation.forecast_peak(prognosis(900))
    assert [(item.metric, item.unit, item.source) for item in peak.evidence] == [
        ("forecast.peak", "people", "forecast"), ("forecast.seconds_to_peak", "seconds", "forecast"),
    ]  # fmt: skip
    assert peak.evidence[0].estimate == visible(2400, 480) and peak.evidence[1].value == 900
    assert peak.place is None
    [stale] = situation.stale_operations(picture(seconds_old=75), NOW)
    assert [(item.metric, item.value, item.source) for item in stale.evidence] == [
        ("operations.age_seconds", 75, "operations")
    ]
    [late] = situation.stale_location(quality(400), True, OPENS_AT)
    assert [(item.metric, item.value, item.source) for item in late.evidence] == [
        ("location.freshness_seconds", 400, "data_quality")
    ]
    [silent] = situation.stale_sensors(counts(sensor("no_data")))
    assert [(item.metric, item.unit, item.source) for item in silent.evidence] == [
        ("sensors.silent", "count", "sensors")
    ]


# --- 2. Cifre ascunse ---


def test_nine_phones_give_nothing_and_ten_phones_in_ten_places_are_over_capacity():
    assert situation.zone_capacity(occupancy(zone(HIDDEN, 10))) == []
    [found] = situation.zone_capacity(occupancy(zone(visible(10, 10), 10)))
    assert (found.kind, found.severity) == ("zone_over_capacity", 0.8)
    assert found.evidence[0].estimate == visible(10, 10)


def test_a_hidden_peak_is_no_problem():
    assert situation.forecast_peak(prognosis(600, HIDDEN)) == []


def test_no_figure_under_ten_people_is_shown():
    # Zece telefoane, dar nouă oameni (rata de prezență): nicio problemă și nicio dovadă.
    nine = visible(9, 10)
    assert situation.forecast_peak(prognosis(600, nine)) == []
    assert len(situation.forecast_peak(prognosis(600, visible(10, 11)))) == 1
    assert situation.zone_capacity(occupancy(zone(nine, 10))) == []
    [found] = situation.gates_understaffed(staffing(gate(2, arriving=nine)))
    assert "gate.arriving_15m" not in [item.metric for item in found.evidence]
    # Zero rămâne zero: se arată.
    [found] = situation.gates_understaffed(staffing(gate(2, arriving=ZERO)))
    assert found.evidence[3].estimate == ZERO


def test_no_problem_ever_rests_on_a_small_group():
    """Ocupări, sosiri și vârfuri la întâmplare: nicio estimare ascunsă sau de 1–9 telefoane."""
    generator = random.Random(20261213)
    for _ in range(2000):

        def figure():
            devices = generator.choice(
                [0, generator.randint(1, 9), generator.randint(10, 12), generator.randint(10, 400)]
            )
            if 0 < devices < 10:
                return HIDDEN
            # Oamenii pot fi și sub telefoane (o rată de prezență sub 1 la prognoză).
            return visible(estimates.rounded(devices * generator.uniform(0.85, 5)), devices)

        found = situation.detect(
            inputs(
                occupancy=occupancy(
                    zone(
                        figure(),
                        generator.choice([generator.randint(1, 15), generator.randint(1, 300)]),
                    )
                ),
                gate_staffing=staffing(gate(generator.randint(0, 5), arriving=figure())),
                forecast=prognosis(generator.randint(-60, 1500), figure()),
                picture=picture([]),
            )
        )
        for finding in found:
            for item in finding.evidence:
                assert (item.value is None) != (item.estimate is None)
                if item.estimate is not None:
                    assert not item.estimate.hidden
                    assert not 0 < item.estimate.devices < 10
                    assert not 0 < item.estimate.people < 10, finding


# --- 5. Fără tablou la zi, porțile și incidentele tac ---


def test_a_stale_picture_only_says_it_is_stale():
    urgent = [incident(responding=0, deadline_at=deadline(60))]
    fresh = picture(urgent)
    assert {finding.kind for finding in situation.detect(
        inputs(picture=fresh, gate_staffing=staffing(gate(3)))
    )} == {"incident_understaffed", "incident_deadline", "gate_understaffed"}  # fmt: skip
    # Același tablou, vechi; chiar și cu un `/gate-staffing` citit cât era încă la zi.
    found = situation.detect(
        inputs(picture=picture(urgent, seconds_old=61), gate_staffing=staffing(gate(3)))
    )
    assert [finding.id for finding in found] == ["stale-data:operations"]
    assert situation.detect(inputs(gate_staffing=staffing(gate(3)))) == []


# --- 4. Ordinea ---


def test_order_is_severity_then_first_seen_then_id():
    def problem(problem_id, grade, minute):
        return schemas.Problem(
            id=problem_id, kind="stale_data", severity=grade,
            first_seen_at=NOW + timedelta(minutes=minute), summary="x", evidence=[],
        )  # fmt: skip

    problems = [
        problem("b", 0.5, 0), problem("a", 0.5, 0), problem("c", 0.9, 5), problem("d", 0.5, -1),
    ]  # fmt: skip
    assert [item.id for item in situation.ordered(problems)] == ["c", "d", "a", "b"]


# --- 7. Textele ---


def one(findings):
    [found] = findings
    return found.summary


def test_the_sentence_of_each_kind():
    assert one(situation.zone_capacity(occupancy(zone(84, 100)))) == (
        "Zona Nibiru Arena este aproape plină: 84 % din capacitate."
    )
    assert one(situation.zone_capacity(occupancy(zone(1125, 1000)))) == (
        "Zona Nibiru Arena este peste capacitate: 112 % din capacitate."
    )
    assert one(situation.stand_queues(queues(queue(3, 720)))) == (
        "La KFC se așteaptă 12 minute la coadă."
    )
    assert one(situation.stand_queues(queues(queue(25)))) == "La KFC stau 25 de oameni la coadă."
    assert one(situation.gates_understaffed(staffing(gate(2)))) == (
        "La Acces rapid Vest lipsesc 2 angajați pentru sosirile din următoarele 15 minute."
    )
    assert one(situation.gates_understaffed(staffing(gate(1)))) == (
        "La Acces rapid Vest lipsește 1 angajat pentru sosirile din următoarele 15 minute."
    )
    assert one(situation.incidents_understaffed(picture([incident(responding=1)]))) == (
        "Pentru incidentul medical „Urgență medicală la Nibiru Arena” este trimis 1 din "
        "2 angajați ceruți."
    )
    assert one(situation.incidents_understaffed(picture([incident(responding=0)]))) == (
        "Pentru incidentul medical „Urgență medicală la Nibiru Arena” sunt trimiși 0 din "
        "2 angajați ceruți."
    )
    assert one(situation.incidents_understaffed(picture([incident(required=3, responding=2)]))) == (
        "Pentru incidentul medical „Urgență medicală la Nibiru Arena” sunt trimiși 2 din "
        "3 angajați ceruți."
    )
    security = incident("security", label="Încăierare la Berăria Nibiru", deadline_at=deadline(90))
    assert one(situation.incident_deadlines(picture([security]), NOW)) == (
        "Incidentul de securitate „Încăierare la Berăria Nibiru” ajunge la termen în 90 de "
        "secunde și niciun angajat nu este la fața locului."
    )
    assert one(situation.forecast_peak(prognosis(900))) == (
        "Vârful prognozat al publicului cu bilet începe în 15 minute: 2.400 de oameni."
    )
    # Minute întregi, jumătățile în sus, cel puțin unul.
    for seconds, minutes in ((1, "1 minut"), (61, "1 minut"), (89, "1 minut"), (90, "2 minute")):
        assert one(situation.forecast_peak(prognosis(seconds, visible(15, 12)))) == (
            f"Vârful prognozat al publicului cu bilet începe în {minutes}: 15 oameni."
        )
    assert one(situation.stale_operations(picture(seconds_old=61), NOW)) == (
        "Tabloul operațional nu s-a mai actualizat de 61 de secunde."
    )
    assert one(situation.stale_location(quality(301), True, OPENS_AT)) == (
        "De 5 minute nu a mai sosit nicio locație de la telefoane."
    )
    assert one(situation.stale_sensors(counts(sensor("no_data")))) == (
        "Un senzor de la porți nu mai trimite date."
    )


def test_texts_use_the_agreed_words():
    found = situation.detect(
        inputs(
            occupancy=occupancy(
                zone(90, 100), zone(130, 100, zone_id="beraria", name="Berăria Nibiru")
            ),
            queues=queues(queue(3, 900)),
            gate_staffing=staffing(gate(3)),
            picture=picture([incident(deadline_at=deadline(30))]),
            forecast=prognosis(300),
            data_quality=quality(900),
            sensors=counts(sensor("no_data"), sensor("no_data", sensor_id="senzor-est")),
        )
    )
    assert {finding.kind for finding in found} == set(schemas.ProblemKind.__args__)
    texts = [finding.summary for finding in found] + [
        item.label for finding in found for item in finding.evidence
    ]
    for sentence in texts:
        lowered = sentence.lower()
        for avoided in ("staff", "voluntar", "hotărâre", "aglomerat", "critic"):
            assert avoided not in lowered, sentence
    summaries = {finding.kind: finding.summary for finding in found}
    assert "aproape plin" in summaries["zone_near_capacity"].lower()
    assert "peste capacitate" in summaries["zone_over_capacity"].lower()
    for kind in ("gate_understaffed", "incident_understaffed"):
        assert "angajați" in summaries[kind]
    for label, _ in situation.LABELS.values():
        assert label and "staff" not in label.lower()


@pytest.mark.parametrize(
    "number, text",
    [(0, "0 angajați"), (1, "1 angajat"), (2, "2 angajați"), (19, "19 angajați"),
     (20, "20 de angajați"), (101, "101 angajați"), (120, "120 de angajați"),
     (200, "200 de angajați"), (2400, "2.400 de angajați")],
)  # fmt: skip
def test_romanian_counts(number, text):
    assert situation.count(number, "angajat", "angajați") == text


# --- 8. Tabelul regulilor ---


def test_the_rule_table_is_at_the_top_of_the_service():
    rules = situation.__doc__
    assert "| Fel | Când apare | Gravitate | Loc | Dovezi" in rules
    for kind in schemas.ProblemKind.__args__:
        assert f"| `{kind}` |" in rules
    for metric in situation.LABELS:
        assert f"`{metric}`" in rules, metric


# --- Prin API ---


def put(api, body):
    response = api.put("/v1/simulation/operations", json=body)
    assert response.status_code == 204, response.text


def get(api):
    response = api.get(SITUATION)
    assert response.status_code == 200, response.text
    assert "null" not in response.text
    return response.json()


def by_id(answer):
    return {problem["id"]: problem for problem in answer["problems"]}


def rows(database):
    return {
        row[0]: row[1:]
        for row in database.execute(
            "SELECT problem_id, first_seen_at, last_seen_at, severity, kind, agent_severity, "
            "agent_decision_id FROM situation_problems ORDER BY problem_id"
        )
    }


def with_incident(**changes):
    body = example()
    body["incidents"] = [incident(responding=0, **changes)]
    # Postul incidentului din exemplu numește un incident care nu mai este în tablou.
    body["posts"] = [post for post in body["posts"] if post["place"]["kind"] != "incident"]
    return body


@pytest.fixture
def night(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("21:30")
    return night


# --- 4. Forma, 404, 401 ---


def test_nothing_fires_on_an_empty_evening(api):
    answer = get(api)
    assert answer["problems"] == [] and answer["event_id"] == EVENT
    assert answer["as_of"].endswith("Z") and "." not in answer["as_of"]
    # Senzorii demo sunt virtuali, deci și o seară goală vorbește despre date simulate.
    assert answer["simulated"] is api.get(f"{PATH}/sensors").json()["simulated"]
    schemas.Situation.model_validate(answer)


def test_an_unknown_event_is_404(api):
    for event in ("alt-festival", "Nu-Este-Slug"):
        response = api.get(f"/v1/events/{event}/situation")
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_the_route_needs_the_token(api):
    unauthorized = {"code": "unauthorized", "message": "Tokenul lipsește sau este greșit."}
    for headers in ({"Authorization": ""}, {"Authorization": "Bearer gresit"}):
        for path in (SITUATION, "/v1/events/alt-festival/situation"):
            response = api.get(path, headers=headers)
            assert (response.status_code, response.json()) == (401, unauthorized)


def test_the_answer_is_sorted_and_matches_the_contract(api, night):
    put(api, with_incident(deadline_at="2025-07-12T18:31:00Z"))
    answer = get(api)
    schemas.Situation.model_validate(answer)
    assert answer["simulated"] is True and answer["as_of"] == stamp("21:30")
    keys = [
        (-problem["severity"], problem["first_seen_at"], problem["id"])
        for problem in answer["problems"]
    ]
    assert keys == sorted(keys)
    # Incidentul: 1,0 de două ori; poarta de vest: gap 1 (4 culoare, 2 angajați, 1 prezent).
    assert [(problem["id"], problem["severity"]) for problem in answer["problems"]] == [
        ("incident-deadline:incident-5", 1.0),
        ("incident-understaffed:incident-5", 1.0),
        ("gate-understaffed:poarta-vest", 0.55),
    ]
    deadline_problem = answer["problems"][0]
    assert deadline_problem["place"] == {
        "kind": "incident", "id": "incident-5", "name": "Urgență medicală la Nibiru Arena",
    }  # fmt: skip
    assert deadline_problem["evidence"][0] == {
        "metric": "incident.seconds_to_deadline", "label": "Timp până la termen",
        "unit": "seconds", "value": 60, "source": "operations", "as_of": stamp("21:30"),
    }  # fmt: skip


# --- 3. Văzută prima oară ---


def test_first_seen_survives_while_the_problem_lasts(api, database, night):
    problem = "incident-understaffed:incident-5"
    put(api, with_incident())
    assert by_id(get(api))[problem]["first_seen_at"] == stamp("21:30")
    night.now("21:35")
    assert by_id(get(api))[problem]["first_seen_at"] == stamp("21:30")
    first, last, grade, kind, _, _ = rows(database)[problem]
    assert (first, last) == (at("21:30"), at("21:35"))
    assert (grade, kind) == (1.0, "incident_understaffed")

    # Ce scrie agentul pe rând rămâne după o evaluare care încă găsește problema.
    decision = uuid4()
    database.execute(
        "UPDATE situation_problems SET agent_severity = 0.4, agent_decision_id = %s "
        "WHERE problem_id = %s",
        (decision, problem),
    )
    body = with_incident()
    body["incidents"][0]["responding"] = 1  # gravitatea scade la 0,9
    put(api, body)
    night.now("21:36")
    assert by_id(get(api))[problem]["severity"] == 0.9
    first, last, grade, _, agent_severity, agent_decision = rows(database)[problem]
    assert (first, grade) == (at("21:30"), 0.9)
    assert (agent_severity, agent_decision) == (0.4, decision)

    # Problema dispare: rândul se șterge.
    body["incidents"][0]["state"] = "resolved"
    put(api, body)
    assert problem not in by_id(get(api))
    assert problem not in rows(database)

    # Reapare: „văzută prima oară” este acum.
    night.now("21:40")
    put(api, with_incident())
    assert by_id(get(api))[problem]["first_seen_at"] == stamp("21:40")
    assert rows(database)[problem][4] is None


# --- 2. Cifre ascunse, prin API ---


@pytest.fixture
def small_beraria(database):
    """Berăria cu capacitatea 10, pusă la loc după test."""
    [(capacity,)] = database.execute("SELECT capacity FROM zones WHERE id = 'beraria'")
    database.execute("UPDATE zones SET capacity = 10 WHERE id = 'beraria'")
    yield
    database.execute("UPDATE zones SET capacity = %s WHERE id = 'beraria'", (capacity,))


def test_nine_phones_are_hidden_and_ten_are_over_capacity(api, night, small_beraria):
    night.now("23:00")
    inside = [enter(PERIMETER, "22:00"), enter("beraria", "22:10"), seen("22:55")]
    night.phones(9, *inside)
    answer = get(api)
    assert answer["problems"] == []
    assert "beraria" not in json.dumps(answer)
    night.phone(*inside)
    [problem] = get(api)["problems"]
    assert (problem["id"], problem["severity"]) == ("zone-over-capacity:beraria", 0.8)
    assert problem["summary"] == "Zona Berăria Nibiru este peste capacitate: 100 % din capacitate."
    assert problem["evidence"][0]["estimate"] == {"hidden": False, "people": 10, "devices": 10}


# --- 6. Golirea serii ---


def test_reset_leaves_no_problem_behind(api, database, night):
    put(api, with_incident())
    assert get(api)["problems"] and rows(database)
    assert api.post("/v1/simulation/reset").status_code == 204
    assert rows(database) == {}
    assert get(api)["problems"] == []
    assert rows(database) == {}


# --- Concurență ---


@pytest.fixture
def slow_forecast(monkeypatch):
    """Prognoza ține evaluarea deschisă un timp, ca alte tranzacții să o prindă la mijloc."""
    real = forecast.get_forecast
    hooks = []

    async def slow(engine, event_id, evening=None, artist_id=None):
        for hook in hooks:
            await hook()
        await asyncio.sleep(0.3)
        return await real(engine, event_id, evening, artist_id)

    monkeypatch.setattr(forecast, "get_forecast", slow)
    return hooks


def test_two_evaluations_at_once_neither_fail_nor_duplicate(api, database, night, slow_forecast):
    put(api, with_incident())
    engine = api.app.state.engine

    async def together():
        return await asyncio.gather(*(situation.evaluate(engine, EVENT) for _ in range(3)))

    answers = api.portal.call(together)
    assert len({tuple((p.id, p.first_seen_at) for p in answer.problems) for answer in answers}) == 1
    assert sorted(rows(database)) == sorted(problem.id for problem in answers[0].problems)
    [(number,)] = database.execute("SELECT count(*) FROM situation_problems")
    assert number == len(answers[0].problems) == 2


def test_a_reset_during_an_evaluation_leaves_no_row(api, database, night, slow_forecast):
    put(api, with_incident())
    engine = api.app.state.engine
    started = []

    async def start_reset():
        # Golirea pornește cât evaluarea a citit deja tabloul și încă nu a scris.
        started.append(asyncio.ensure_future(simulation.reset(engine)))

    slow_forecast.append(start_reset)

    async def scenario():
        answer = await situation.evaluate(engine, EVENT)
        reset = started[0]
        await asyncio.wait_for(reset, timeout=10)
        return answer

    answer = api.portal.call(scenario)
    # Evaluarea a văzut seara veche; golirea a așteptat-o și apoi a șters și rândurile ei.
    assert answer.problems
    assert rows(database) == {}
    assert get(api)["problems"] == []


def test_a_reset_that_holds_the_evening_makes_the_evaluation_wait(api, database, night):
    put(api, with_incident())
    engine = api.app.state.engine

    async def scenario():
        async with engine.connect() as connection:
            transaction = await connection.begin()
            await evening_lock.emptying(connection)
            task = asyncio.ensure_future(situation.evaluate(engine, EVENT))
            done, _ = await asyncio.wait({task}, timeout=0.5)
            await connection.execute(text("DELETE FROM operations_snapshots"))
            await transaction.commit()
        answer = await asyncio.wait_for(task, timeout=10)
        return bool(done), answer

    finished_early, answer = api.portal.call(scenario)
    assert not finished_early
    # Evaluarea a citit după golire: tabloul nu mai există, deci nici problemele lui.
    assert answer.problems == []
    assert rows(database) == {}


def test_the_situation_lock_has_its_own_key():
    assert len({situation.SITUATION_KEY, evening_lock.KEY, commands.ORDER_KEY}) == 3


# --- O singură evaluare pe eveniment, împărțită între cei care așteaptă ---


class Stalled:
    """Prognoza, cu numărătoare: fiecare evaluare o cere o dată. Apelul `stall` (de la 1) se
    oprește până la `release`; apelul `fail` ridică o eroare."""

    def __init__(self, monkeypatch, stall=1, fail=None):
        self.real = forecast.get_forecast
        self.calls = 0
        self.stall, self.fail = stall, fail
        self.reached = self.release = None
        monkeypatch.setattr(forecast, "get_forecast", self.forecast)

    def arm(self):
        """În bucla aplicației: evenimentele se fac acolo."""
        self.reached, self.release = asyncio.Event(), asyncio.Event()

    async def forecast(self, engine, event_id, evening=None, artist_id=None):
        self.calls += 1
        number = self.calls
        if number == self.stall:
            self.reached.set()
            await self.release.wait()
        if number == self.fail:
            raise RuntimeError("prognoza a căzut")
        return await self.real(engine, event_id, evening, artist_id)


def test_an_older_evaluation_never_overwrites_a_newer_one(api, database, night, monkeypatch):
    """Evaluarea 1 citește incidentul rezolvat și stă; un tablou nou îl redeschide; evaluarea 2
    sosește. Problema văzută de 2 nu se pierde când 1 termină: rândul, „văzută prima oară” și ce
    a scris agentul rămân."""
    problem = "incident-understaffed:incident-5"
    put(api, with_incident(state="resolved"))
    opened = schemas.OperationsUpdate.model_validate(with_incident())
    engine = api.app.state.engine
    stalled = Stalled(monkeypatch)

    async def scenario():
        stalled.arm()
        first = asyncio.ensure_future(situation.evaluate(engine, EVENT))
        await stalled.reached.wait()
        await operations.store(engine, opened)
        second = asyncio.ensure_future(situation.evaluate(engine, EVENT))
        await asyncio.sleep(0.3)
        stalled.release.set()
        return await first, await second

    older, newer = api.portal.call(scenario)
    # Cine a sosit cât rula evaluarea 1 primește cifre citite după ce a sosit.
    assert problem not in [item.id for item in older.problems]
    assert problem in [item.id for item in newer.problems]
    decision = uuid4()
    database.execute(
        "UPDATE situation_problems SET agent_severity = 0.4, agent_decision_id = %s "
        "WHERE problem_id = %s",
        (decision, problem),
    )
    night.now("21:35")
    assert by_id(get(api))[problem]["first_seen_at"] == stamp("21:30")
    first, _, _, _, agent_severity, agent_decision = rows(database)[problem]
    assert (first, agent_severity, agent_decision) == (at("21:30"), 0.4, decision)


def test_fifty_callers_share_a_few_evaluations_and_two_connections(api, night, monkeypatch):
    put(api, with_incident())
    night.phones(12, enter(PERIMETER, "21:00"), enter("arena", "21:05"), seen("21:29"))
    engine = api.app.state.engine
    pool = engine.sync_engine.pool
    stalled = Stalled(monkeypatch, stall=None)
    peak = [0]

    def checkout(*_):
        peak[0] = max(peak[0], pool.checkedout())

    async def scenario():
        started = time.monotonic()
        answers = await asyncio.gather(
            *(situation.evaluate(engine, EVENT) for _ in range(50)), return_exceptions=True
        )
        return answers, time.monotonic() - started

    sqlalchemy_event.listen(pool, "checkout", checkout)
    try:
        answers, seconds = api.portal.call(scenario)
    finally:
        sqlalchemy_event.remove(pool, "checkout", checkout)
    print(
        f"\n50 de apeluri: {stalled.calls} evaluări, cel mult {peak[0]} conexiuni, {seconds:.2f} s"
    )
    assert [answer for answer in answers if isinstance(answer, BaseException)] == []
    assert stalled.calls <= 3
    assert peak[0] <= 2
    assert {tuple(item.id for item in answer.problems) for answer in answers} == {
        ("incident-understaffed:incident-5", "gate-understaffed:poarta-vest")
    }


def test_a_failed_shared_evaluation_fails_its_callers_and_frees_the_gate(api, night, monkeypatch):
    engine = api.app.state.engine
    # Prima evaluare stă; cele două care așteaptă o împart pe a doua, care cade.
    stalled = Stalled(monkeypatch, stall=1, fail=2)

    async def scenario():
        stalled.arm()
        first = asyncio.ensure_future(situation.evaluate(engine, EVENT))
        await stalled.reached.wait()
        waiting = [asyncio.ensure_future(situation.evaluate(engine, EVENT)) for _ in range(2)]
        await asyncio.sleep(0.05)
        stalled.release.set()
        answers = await asyncio.gather(first, *waiting, return_exceptions=True)
        return answers, await situation.evaluate(engine, EVENT)

    (first, *waiting), after = api.portal.call(scenario)
    assert isinstance(first, schemas.Situation)
    assert [type(answer) for answer in waiting] == [RuntimeError, RuntimeError]
    assert waiting[0] is waiting[1]
    assert isinstance(after, schemas.Situation)
    assert stalled.calls == 3


def test_a_cancelled_caller_does_not_cancel_the_shared_evaluation(api, night, monkeypatch):
    engine = api.app.state.engine
    stalled = Stalled(monkeypatch, stall=1)

    async def scenario():
        stalled.arm()
        first = asyncio.ensure_future(situation.evaluate(engine, EVENT))
        await stalled.reached.wait()
        leaving, staying = (asyncio.ensure_future(situation.evaluate(engine, EVENT)) for _ in "ab")
        await asyncio.sleep(0.05)
        leaving.cancel()
        stalled.release.set()
        answers = await asyncio.gather(first, leaving, staying, return_exceptions=True)
        return answers

    first, leaving, staying = api.portal.call(scenario)
    assert isinstance(first, schemas.Situation) and isinstance(staying, schemas.Situation)
    assert isinstance(leaving, asyncio.CancelledError)
    assert stalled.calls == 2
