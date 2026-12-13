"""Contextul agentului (`festflow.services.agent_context`).

Primele teste sunt pe funcțiile pure, cu răspunsuri de servicii făcute de mână: seara din
`contracts/examples/operations/evening-peak.json`, la 18:32 pe ceasul evenimentului. Ultimele trec
prin baza demo (`build`).
"""

import dataclasses
import functools
import inspect
import json
import logging
import random
import re
import sys
import types
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import yaml

from festflow import schemas
from festflow.services import agent_context, gate_staffing, guardrails, situation
from festflow.services.agent_context import (
    BETTER, Context, Fact, Inputs, Sheet, assemble, fact_key, outcome_figures, render,
)  # fmt: skip
from festflow.services.clock import Anchor, Clock
from festflow.services.gate_staffing import PublicGate
from festflow.services.operations import Picture
from tests.conftest import REPO
from tests.test_figures import EVENT, PERIMETER, Night, enter, seen

EXAMPLES = REPO / "contracts/examples/operations"
MODULE = REPO / "backend/festflow/services/agent_context.py"
NOW = datetime(2025, 7, 12, 18, 32, tzinfo=UTC)
PICTURE_AS_OF = datetime(2025, 7, 12, 18, 30, tzinfo=UTC)
CLOCK = Clock(
    now=NOW, wall_now=NOW, simulated=True,
    anchors=(Anchor(wall=NOW, event=NOW, speed=60.0, running=True),),
)  # fmt: skip
HIDDEN = {"hidden": True}
UUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
COORDINATE_PAIR = re.compile(r"-?\d{1,3}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,}")
FORBIDDEN_KEYS = {
    "score", "lat", "lon", "coordinates", "position", "device_id", "devices", "dot_id",
    "puppet_device_id", "location",
}  # fmt: skip


def at(hour, minute=0):
    return datetime(2025, 7, 12, hour, minute, tzinfo=UTC)


def visible(people, devices=None):
    return schemas.Estimate(
        hidden=False, people=people, devices=people // 10 if devices is None else devices
    )


def F(key, value):
    return {"v": value, "k": key}


def example():
    return json.loads((EXAMPLES / "evening-peak.json").read_text())


# --- Răspunsurile serviciilor, făcute de mână ---


def picture(body=None, *, age_seconds=3, fresh=True):
    body = schemas.OperationsUpdate.model_validate(body or example())
    return Picture(
        run_id=body.run_id, as_of=body.as_of, received_at=NOW, age_seconds=age_seconds,
        fresh=fresh, body=body,
    )  # fmt: skip


GATES = [
    PublicGate("poarta-arena", "arena", "Poarta Arenei"),
    PublicGate("poarta-est", PERIMETER, "Acces rapid Est"),
    PublicGate("poarta-vest", PERIMETER, "Acces rapid Vest"),
]


def staffing(shown=None, arriving=None):
    """Rândurile adevărate ale lui `gate_staffing`, din tablou și 900 de sosiri în 15 minute."""
    total = arriving if arriving is not None else visible(900, 300)
    return gate_staffing.staffing(
        EVENT, CLOCK, PERIMETER, GATES, shown or picture(), total, True
    )


def zone(zone_id, name, total, capacity, load=None, zone_type="stage"):
    return schemas.ZoneOccupancy.of(
        zone_id=zone_id, name=name, zone_type=zone_type, requires_ticket=True,
        capacity=capacity,
        people=schemas.AudienceBreakdown(
            total=total, ticket=total, promenade=schemas.Estimate(hidden=False, people=0, devices=0)
        ),
        load=load,
    )  # fmt: skip


def occupancy(*zones):
    zones = zones or (
        zone("arena", "Nibiru Arena", visible(27000), 30000, 0.9),
        # Cinci telefoane: serviciul o ascunde.
        zone("beraria", "Berăria Nibiru", schemas.Estimate(hidden=True), 1000, zone_type="bar"),
        zone("scena-centrala", "Scena centrală", visible(0, 0), 5000, 0.0),
        zone("food-corner", "Food Corner", visible(2950), 3000, 0.9833, zone_type="stand"),
    )
    return schemas.Occupancy(
        event_id=EVENT, as_of=NOW, simulated=True, inside=schemas.AudienceBreakdown(
            total=visible(32000), ticket=visible(30000), promenade=visible(2000)
        ),
        departed_last_hour=visible(0, 0), zones=list(zones),
    )  # fmt: skip


def poi_queue(poi_id, name, waiting, wait_seconds, status="ok", category="drink"):
    return schemas.PoiQueue.of(
        poi_id=poi_id, name=name, category=category, zone_id="food-corner", waiting=waiting,
        wait_seconds=wait_seconds, level="busy", trend="rising", measured_at=at(18, 31),
        status=status,
    )  # fmt: skip


def queues(*rows):
    rows = rows or (
        poi_queue("cafenea-tanz", "Tanz", 14, 540),
        poi_queue("mancare-famous-waffles-2", "Famous Waffles", 3, 60, "no_data", "food"),
    )
    return schemas.Queues(event_id=EVENT, as_of=NOW, simulated=True, queues=list(rows))


def arrivals(next_15m=None):
    return schemas.Arrivals(
        event_id=EVENT, evening=date(2025, 7, 12), as_of=NOW, simulated=True,
        interval_minutes=15, next_15m=next_15m or visible(900, 300),
        next_30m=visible(1650, 550), next_60m=visible(2700, 900), intervals=[],
    )  # fmt: skip


def prognosis(peak_people=None, starts_at=at(18, 45), ends_at=at(19, 0)):
    peak = schemas.PeakInterval(
        starts_at=starts_at, ends_at=ends_at, people=peak_people or visible(31000)
    )
    return schemas.Forecast(
        event_id=EVENT, evening=date(2025, 7, 12), as_of=NOW, simulated=True,
        interval_minutes=15, curve=[], peak=schemas.ForecastPeaks(predicted=peak, corrected=peak),
        artists=[],
    )  # fmt: skip


def count(value):
    return schemas.Count(hidden=False, value=value)


def quality(active=None, inside=None):
    return schemas.DataQuality.of(
        event_id=EVENT, as_of=NOW, simulated=True, min_group_size=10,
        last_event_at=NOW - timedelta(seconds=12), freshness_seconds=12,
        sample=schemas.SampleSize(
            active_devices=active or count(412), devices_inside=inside or count(380)
        ),
        scaling=[
            schemas.ScalingFactor(
                audience="ticket", factor=10, basis="sensors", reference_count=3000,
                sample_entries=count(300),
            ),
            schemas.ScalingFactor(
                audience="promenade", factor=10, basis="none", sample_entries=count(20),
            ),
        ],
        sensors=[],
    )  # fmt: skip


def show(slug, artist, stage, stage_name, starts_at, ends_at):
    return schemas.Performance(
        performance_id=slug, artist=schemas.Artist(artist_id=slug, name=artist),
        stage_zone_id=stage, stage_name=stage_name, evening=date(2025, 7, 12),
        starts_at=starts_at, ends_at=ends_at,
    )  # fmt: skip


def lineup():
    return schemas.Lineup(
        event_id=EVENT,
        performances=[
            show("golan", "Golan", "arena", "Nibiru Arena", at(19, 15), at(20, 30)),
            show("subcarpati", "Subcarpați", "arena", "Nibiru Arena", at(18), at(19)),
            show("vama", "Vama", "arena", "Nibiru Arena", at(21), at(22)),
            show("irina", "Irina Rimes", "scena-centrala", "Scena centrală", at(19), at(20)),
            show("stand-up", "Stand-up", "sala-comedie", "The Fool", at(17), at(18)),
        ],
    )


FIRST_SEEN = {
    "incident-deadline:incident-3": NOW - timedelta(minutes=1),
    "zone-near-capacity:food-corner": NOW - timedelta(minutes=12),
    "zone-near-capacity:arena": NOW - timedelta(minutes=12, seconds=59),
    "gate-understaffed:poarta-vest": NOW - timedelta(minutes=5),
    "stand-queue:cafenea-tanz": NOW - timedelta(seconds=30),
    "forecast-peak:forecast": NOW,
}


def problems(shown=None, rows=None, zones=None, waits=None, peak=None):
    """Problemele adevărate ale detectorului, din aceleași răspunsuri."""
    shown = shown or picture()
    found = [
        *situation.zone_capacity(zones or occupancy()),
        *situation.stand_queues(waits or queues()),
        *situation.gates_understaffed(rows or staffing(shown)),
        *situation.incidents_understaffed(shown),
        *situation.incident_deadlines(shown, NOW),
        *situation.forecast_peak(peak or prognosis()),
    ]
    return situation.ordered(
        finding.problem(FIRST_SEEN.get(finding.id, NOW)) for finding in found
    )


def mistaken_peak(prognosis):
    """Problema de vârf a unui detector greșit: cea a lui `situation.forecast_peak`, fără paza
    de 10 oameni, cu cifra mică în text și în dovezi.

    Detectorul adevărat nu mai dă problema sub 10 oameni, iar `situation.estimate` refuză cifra,
    deci dovada se scrie aici, cu eticheta și unitatea detectorului.
    """
    peak = prognosis.peak.corrected
    seconds = int((peak.starts_at - prognosis.as_of).total_seconds())
    people = situation.count(peak.people.people, "om", "oameni")
    label, unit = situation.LABELS["forecast.peak"]
    return situation.Finding(
        id="forecast-peak:forecast", kind="forecast_peak", severity=0.3,
        summary=(
            "Vârful prognozat al publicului cu bilet începe în "
            f"{situation.minutes(seconds)}: {people}."
        ),
        evidence=[
            schemas.Evidence.of(
                metric="forecast.peak", label=label, unit=unit, source="forecast",
                as_of=prognosis.as_of, estimate=peak.people,
            ),
            situation.value("forecast.seconds_to_peak", seconds, "forecast", prognosis.as_of),
        ],
    ).problem(FIRST_SEEN["forecast-peak:forecast"])  # fmt: skip


def move(count=2):
    return schemas.MoveStaffAction.of(
        kind="move_staff", role="gate", count=count,
        to=schemas.PlaceRef(kind="gate", id="poarta-vest"),
    )  # fmt: skip


def decision(minutes_ago, kind, summary, actions=(), outcome=None):
    decided_at = NOW - timedelta(minutes=minutes_ago)
    return schemas.Decision.of(
        id=uuid4(), event_id=EVENT, run_id="seara-agent-7f3a", revision=1, kind=kind,
        status="applied" if actions else "noted", mode="autonomous",
        trigger=schemas.DecisionTrigger(kind="heartbeat"), summary=summary,
        reasoning="Coada de la vest crește.", evidence=[], actions=list(actions),
        outcome=outcome, model="claude-opus-5-5", decided_at=decided_at,
        created_at=decided_at, updated_at=decided_at, simulated=True,
    )  # fmt: skip


def action(summary, status, refusal=None, kind=None):
    return schemas.DecisionAction.of(
        id=uuid4(),
        action=kind or move(),
        summary=summary,
        autonomy="automatic",
        status=status,
        refusal=refusal,
        command_id=uuid4(),
        undoable=status == "applied",
    )


GAP_VEST = schemas.Place(kind="gate", id="poarta-vest", name="Acces rapid Vest")


def decisions():
    return [
        decision(
            10, "action", "Trimit 2 angajați de poartă la Acces rapid Vest.",
            [action("Trimit 2 angajați de poartă la Acces rapid Vest.", "applied")],
            schemas.DecisionOutcome(
                measured_at=NOW,
                figures=[
                    schemas.OutcomeFigure(
                        metric="gate.gap", label="Angajați lipsă", unit="staff", place=GAP_VEST,
                        source="gate_staffing", before=2, after=1, better="lower",
                    ),
                    schemas.OutcomeFigure(
                        metric="gate.arriving_15m", label="Sosiri în 15 minute", unit="people",
                        place=GAP_VEST, source="gate_staffing",
                        before_estimate=visible(820), after_estimate=schemas.Estimate(hidden=True),
                    ),
                ],
            ),
        ),
        decision(25, "no_action", "Nimic de făcut: porțile sunt acoperite."),
        decision(
            40, "action", "Deschid încă un culoar la Acces rapid Vest.",
            [
                action(
                    "Deschid încă un culoar la Acces rapid Vest.", "refused",
                    schemas.RefusalBy(by="guardrail", code="lanes_limit", message="Prea multe."),
                    schemas.SetGateLanesAction(kind="set_gate_lanes", gate_id="poarta-vest", lanes=5),
                )
            ],
        ),
    ]  # fmt: skip


POLICIES = ["Poarta Arenei rămâne deschisă până la 23:00."]


def inputs(**changes):
    shown = changes.pop("picture", None) or picture()
    values = {
        "clock": CLOCK,
        "picture": shown,
        "lineup": lineup(),
        "gate_staffing": staffing(shown),
        "occupancy": occupancy(),
        "situation": schemas.Situation(
            event_id=EVENT, as_of=NOW, simulated=True, problems=problems(shown)
        ),
        "queues": queues(),
        "arrivals": arrivals(),
        "forecast": prognosis(),
        "data_quality": quality(),
        "limits": guardrails.Limits(),
        "policies": POLICIES,
        "decisions": decisions(),
    }
    values.update(changes)
    return Inputs(**values)


def walk(value, path=()):
    """Fiecare valoare din document, cu drumul ei (indicii listelor devin `*`)."""
    yield path, value
    if isinstance(value, dict):
        for key, item in value.items():
            yield from walk(item, (*path, key))
    elif isinstance(value, list):
        for item in value:
            yield from walk(item, (*path, "*"))


# Numerele care nu sunt cifre de citat (docstringul modulului le numește).
EXCEPTIONS = (
    ("clock", "speed"),
    ("limits",),
    ("zones", "*", "capacity"),
    ("staff", "dispatcher"),
    ("problems", "*", "severity"),
    ("problems", "*", "minutes"),
    ("recent_decisions", "*", "minutes_ago"),
    ("recent_decisions", "*", "outcome", "*", "before"),
    ("recent_decisions", "*", "outcome", "*", "after"),
    ("truncated",),
)


def is_number(value):
    return isinstance(value, int | float) and not isinstance(value, bool)


def assert_every_number_is_a_fact(context):
    figures = set()
    for path, value in walk(context.document):
        if isinstance(value, dict) and "k" in value:
            assert set(value) == {"v", "k"}, path
            fact = context.facts[value["k"]]
            evidence = fact.evidence
            shown = evidence.value if evidence.value is not None else evidence.estimate.people
            assert value["v"] == shown, path
            figures.add(value["k"])
        if path and path[-1] == "evidence":
            figures.update(item for item in value if isinstance(item, str))
            assert all(item in context.facts for item in value if isinstance(item, str))
        if is_number(value):
            if path[-1] == "v":
                continue
            assert any(path[: len(prefix)] == prefix for prefix in EXCEPTIONS), path
    # Fiecare `Fact` este o cifră din document, și invers.
    assert figures == set(context.facts)


# --- 1. Fiecare secțiune, pe seara din exemplu ---


def test_clock_section():
    assert agent_context.clock_section(CLOCK) == {
        "now": "2025-07-12T18:32:00Z", "simulated": True, "speed": 60, "running": True,
    }  # fmt: skip
    real = Clock(now=NOW, wall_now=NOW)
    assert agent_context.clock_section(real) == {
        "now": "2025-07-12T18:32:00Z", "simulated": False, "speed": 1, "running": True,
    }  # fmt: skip


def test_programme_section():
    assert agent_context.programme_section(lineup(), NOW) == {
        "arena": {
            "name": "Nibiru Arena",
            "now": {"artist": "Subcarpați", "ends_at": "2025-07-12T19:00:00Z"},
            "next": {"artist": "Golan", "starts_at": "2025-07-12T19:15:00Z"},
        },
        "scena-centrala": {
            "name": "Scena centrală",
            "next": {"artist": "Irina Rimes", "starts_at": "2025-07-12T19:00:00Z"},
        },
    }


def gate(gate_id, name, value):
    return F(f"gate.{name}@gate:{gate_id}", value)


def test_gates_section():
    sheet = Sheet()
    rows = agent_context.gates_section(sheet, staffing())
    arena, est, vest = "poarta-arena", "poarta-est", "poarta-vest"
    assert rows == [
        {
            "id": arena, "name": "Poarta Arenei", "open": True,
            "queue": gate(arena, "queue", 0), "wait_seconds": gate(arena, "wait_seconds", 0),
            "lanes": gate(arena, "lanes", 6), "base_lanes": gate(arena, "base_lanes", 3),
            "entries_5m": gate(arena, "entries_5m", 55),
            "lanes_needed": gate(arena, "lanes_needed", 1),
            "staff_needed": gate(arena, "staff_needed", 1),
            "staff_present": gate(arena, "staff_present", 3),
            "staff_en_route": gate(arena, "staff_en_route", 0), "gap": gate(arena, "gap", -2),
        },
        {
            # 900 de sosiri împărțite 40 : 310 după intrările din ultimele 5 minute.
            "id": est, "name": "Acces rapid Est", "open": True,
            "queue": gate(est, "queue", 12), "wait_seconds": gate(est, "wait_seconds", 7),
            "lanes": gate(est, "lanes", 4), "base_lanes": gate(est, "base_lanes", 2),
            "entries_5m": gate(est, "entries_5m", 40),
            "arriving_15m": gate(est, "arriving_15m", 103),
            "lanes_needed": gate(est, "lanes_needed", 1),
            "staff_needed": gate(est, "staff_needed", 1),
            "staff_present": gate(est, "staff_present", 2),
            "staff_en_route": gate(est, "staff_en_route", 0), "gap": gate(est, "gap", -1),
        },
        {
            "id": vest, "name": "Acces rapid Vest", "open": True,
            "queue": gate(vest, "queue", 180), "wait_seconds": gate(vest, "wait_seconds", 144),
            "lanes": gate(vest, "lanes", 3), "base_lanes": gate(vest, "base_lanes", 2),
            "entries_5m": gate(vest, "entries_5m", 310),
            "arriving_15m": gate(vest, "arriving_15m", 797),
            "lanes_needed": gate(vest, "lanes_needed", 4),
            "staff_needed": gate(vest, "staff_needed", 2),
            "staff_present": gate(vest, "staff_present", 1),
            "staff_en_route": gate(vest, "staff_en_route", 0), "gap": gate(vest, "gap", 1),
        },
    ]  # fmt: skip
    gap = sheet.facts["gate.gap@gate:poarta-vest"].evidence
    assert gap.model_dump(mode="json", exclude_none=True) == {
        "metric": "gate.gap", "label": "Angajați lipsă", "unit": "staff",
        "place": {"kind": "gate", "id": "poarta-vest", "name": "Acces rapid Vest"},
        "value": 1.0, "source": "gate_staffing", "as_of": "2025-07-12T18:32:00Z",
    }  # fmt: skip
    arriving = sheet.facts["gate.arriving_15m@gate:poarta-vest"].evidence
    assert arriving.estimate == visible(797, 266) and arriving.value is None


def test_a_gate_without_a_fresh_picture_has_no_invented_zero():
    rows = agent_context.gates_section(Sheet(), staffing(picture(fresh=False, age_seconds=90)))
    # R8: fără tablou la zi, doar sosirile și culoarele lor; nimic nu devine 0.
    assert rows[0] == {"id": "poarta-arena", "name": "Poarta Arenei"}
    assert set(rows[2]) == {"id", "name", "arriving_15m", "lanes_needed"}


def zone_figure(zone_id, metric, value):
    return F(f"zone.{metric}@zone:{zone_id}", value)


def test_zones_section():
    sheet = Sheet()
    rows = agent_context.zones_section(sheet, occupancy(), picture())
    assert rows == [
        {
            "id": "arena", "name": "Nibiru Arena", "capacity": 30000, "closed": False,
            "people": zone_figure("arena", "occupancy", 27000),
            "ratio": zone_figure("arena", "occupancy_ratio", 0.9),
        },
        {
            "id": "beraria", "name": "Berăria Nibiru", "capacity": 1000, "closed": False,
            "people": HIDDEN,
        },
        {
            "id": "scena-centrala", "name": "Scena centrală", "capacity": 5000, "closed": False,
            "people": zone_figure("scena-centrala", "occupancy", 0),
            "ratio": zone_figure("scena-centrala", "occupancy_ratio", 0),
        },
        {
            "id": "food-corner", "name": "Food Corner", "capacity": 3000, "closed": False,
            "people": zone_figure("food-corner", "occupancy", 2950),
            "ratio": zone_figure("food-corner", "occupancy_ratio", 0.9833),
        },
    ]  # fmt: skip
    # Gradul de ocupare se ascunde odată cu oamenii zonei.
    assert sheet.hidden == {"zone.occupancy@zone:beraria", "zone.occupancy_ratio@zone:beraria"}
    body = example()
    body["closed_zone_ids"] = ["beraria"]
    closed = agent_context.zones_section(Sheet(), occupancy(), picture(body))
    assert [row["closed"] for row in closed] == [False, True, False, False]
    assert all("closed" not in row for row in agent_context.zones_section(Sheet(), occupancy(), None))


def incident(number, name, value):
    return F(f"incident.{name}@incident:incident-{number}", value)


def test_incidents_section():
    sheet = Sheet()
    assert agent_context.incidents_section(sheet, picture(), NOW) == [
        {
            "id": "incident-3", "kind": "medical", "state": "responding",
            "label": "Urgență medicală la Nibiru Arena", "place": "zone:arena",
            "text": "2 medici pe drum, primul ajunge în 70 s",
            "required": incident(3, "required", 2), "responding": incident(3, "responding", 2),
            "present": incident(3, "present", 0),
            "seconds_open": incident(3, "seconds_open", 360),
            "seconds_to_deadline": incident(3, "seconds_to_deadline", 120),
        },
        {
            "id": "incident-4", "kind": "staff_shortage", "state": "open",
            "label": "Personal redus: securitate",
            "required": incident(4, "required", 3), "responding": incident(4, "responding", 0),
            "present": incident(4, "present", 0),
            "seconds_open": incident(4, "seconds_open", 240),
        },
    ]  # fmt: skip
    # Incidentul încheiat (`incident-2`, `resolved`) nu apare.
    assert not any("incident-2" in key for key in sheet.facts)
    assert agent_context.incidents_section(Sheet(), None, NOW) == []


def test_stands_section():
    sheet = Sheet()
    tanz, waffles = "poi:cafenea-tanz", "poi:mancare-famous-waffles-2"
    assert agent_context.stands_section(sheet, picture(), queues()) == [
        {
            "id": "cafenea-tanz", "name": "Tanz", "zone": "food-corner", "open": True,
            "servers": F(f"stand.servers@{tanz}", 2), "waiting": F(f"stand.waiting@{tanz}", 14),
            "wait_seconds": F(f"stand.wait_seconds@{tanz}", 540),
        },
        {
            # Citirea este veche: nicio cifră de coadă, doar că este veche.
            "id": "mancare-famous-waffles-2", "name": "Famous Waffles", "zone": "food-corner",
            "open": False, "servers": F(f"stand.servers@{waffles}", 1), "queue_stale": True,
        },
    ]  # fmt: skip
    # Fără nicio citire, numele și zona vin din hartă.
    [lonely] = agent_context.stands_section(Sheet(), picture(), queues(), limit=5)[1:]
    assert lonely["name"] == "Famous Waffles"
    [first] = agent_context.stands_section(Sheet(), picture(), queues(), limit=1)
    assert first["id"] == "cafenea-tanz"


def test_forecast_section():
    sheet = Sheet()
    assert agent_context.forecast_section(sheet, arrivals(), prognosis()) == {
        "next_15m": F("arrivals.next_15m", 900),
        "next_30m": F("arrivals.next_30m", 1650),
        "next_60m": F("arrivals.next_60m", 2700),
        "peak": {
            "people": F("forecast.peak", 31000),
            "seconds_to_peak": F("forecast.seconds_to_peak", 780),
        },
    }
    assert sheet.facts["arrivals.next_15m"].evidence.place is None
    now = agent_context.forecast_section(Sheet(), arrivals(), prognosis(starts_at=at(18, 30)))
    assert now["peak"] == {"people": F("forecast.peak", 31000), "ongoing": True}
    over = agent_context.forecast_section(
        Sheet(), arrivals(), prognosis(starts_at=at(17), ends_at=at(18))
    )
    assert "peak" not in over


def post(place, name, value):
    return F(f"post.{name}@{place}", value)


def figures(place, required, present, en_route, pinned, shortfall):
    return {
        name: post(place, name, value)
        for name, value in zip(
            ("required", "present", "en_route", "pinned", "shortfall"),
            (required, present, en_route, pinned, shortfall),
            strict=True,
        )
    }


def test_staff_section():
    sheet = Sheet()
    medical, vest = "incident:incident-3", "gate:poarta-vest"
    path, arena = "path:j-sud--j-arena", "zone:arena"
    gate_arena, est = "gate:poarta-arena", "gate:poarta-est"
    section = agent_context.staff_section(sheet, picture())
    assert section == {
        "pool": {
            role: {name: F(f"staff.{role}.{name}", value) for name, value in numbers.items()}
            for role, numbers in {
                "gate": {"total": 8, "free": 3, "pinned": 2},
                "security": {"total": 6, "free": 4, "pinned": 0},
                "medical": {"total": 4, "free": 2, "pinned": 0},
            }.items()
        },
        "posts": [
            # După gravitate: 0,9, 0,7, 0,5, 0,35, apoi cele două de 0,2 după id.
            {"place": medical, "label": "Urgență medicală la Nibiru Arena",
             **figures(medical, 2, 0, 2, 0, 0), "roles": ["medical"]},
            {"place": vest, "label": "Coadă la Acces rapid Vest",
             **figures(vest, 3, 1, 0, 0, 2), "roles": ["gate"]},
            {"place": path, "label": "Aglomerație pe alee", **figures(path, 1, 0, 0, 0, 1)},
            {"place": arena, "name": "Nibiru Arena", **figures(arena, 2, 2, 0, 0, 0),
             "roles": ["security"]},
            {"place": gate_arena, "name": "Poarta Arenei", **figures(gate_arena, 1, 3, 0, 2, 0),
             "roles": ["gate"]},
            {"place": est, "name": "Acces rapid Est", **figures(est, 1, 2, 0, 0, 0),
             "roles": ["gate"]},
        ],
        "dispatcher": {
            "enabled": True, "gate_target_wait_seconds": 120, "gate_lane_rate_per_minute": 25,
            "gate_min_staff": 1, "gate_max_staff": 12,
        },
        "closed_path_ids": ["j-nord-vest--j-nord-1"],
    }  # fmt: skip
    assert sheet.facts["staff.medical.free"].evidence.place is None
    assert agent_context.staff_section(Sheet(), None) == {}


def test_a_post_with_two_roles_shows_each_role():
    body = example()
    body["posts"][3]["staff"] = [
        {"role": "security", "present": 1, "en_route": 0},
        {"role": "medical", "present": 1, "en_route": 0},
    ]
    sheet = Sheet()
    arena = agent_context.staff_section(sheet, picture(body))["posts"][3]
    assert arena["by_role"] == {
        "medical": {
            "present": F("post.medical.present@zone:arena", 1),
            "en_route": F("post.medical.en_route@zone:arena", 0),
        },
        "security": {
            "present": F("post.security.present@zone:arena", 1),
            "en_route": F("post.security.en_route@zone:arena", 0),
        },
    }
    assert "roles" not in arena


def test_problems_section():
    sheet = Sheet()
    shown = inputs()
    # Secțiunile întâi, ca în document: dovezile trimit la cifrele lor.
    agent_context.gates_section(sheet, shown.gate_staffing)
    agent_context.zones_section(sheet, shown.occupancy, shown.picture)
    agent_context.incidents_section(sheet, shown.picture, NOW)
    agent_context.stands_section(sheet, shown.picture, shown.queues)
    agent_context.forecast_section(sheet, shown.arrivals, shown.forecast)
    found = shown.situation.problems
    summaries = {problem.id: problem.summary for problem in found}
    rows = agent_context.problems_section(sheet, found, NOW)
    # Dovezile cu cifra într-o secțiune nu se repetă; capacitatea nu are cifră acolo.
    assert rows == [
        {
            "id": "incident-deadline:incident-3", "kind": "incident_deadline", "severity": 1.0,
            "minutes": 1, "summary": summaries["incident-deadline:incident-3"],
            "place": "incident:incident-3",
        },
        {
            "id": "zone-near-capacity:food-corner", "kind": "zone_near_capacity",
            "severity": 0.68, "minutes": 12,
            "summary": "Zona Food Corner este aproape plină: 98 % din capacitate.",
            "place": "zone:food-corner",
            "evidence": [F("zone.capacity@zone:food-corner", 3000)],
        },
        {
            "id": "zone-near-capacity:arena", "kind": "zone_near_capacity", "severity": 0.6,
            "minutes": 12, "summary": summaries["zone-near-capacity:arena"],
            "place": "zone:arena", "evidence": [F("zone.capacity@zone:arena", 30000)],
        },
        {
            "id": "gate-understaffed:poarta-vest", "kind": "gate_understaffed", "severity": 0.55,
            "minutes": 5, "summary": summaries["gate-understaffed:poarta-vest"],
            "place": "gate:poarta-vest",
        },
        {
            "id": "stand-queue:cafenea-tanz", "kind": "stand_queue", "severity": 0.33,
            "minutes": 0, "summary": "La Tanz se așteaptă 9 minute la coadă.",
            "place": "poi:cafenea-tanz",
        },
        {
            "id": "forecast-peak:forecast", "kind": "forecast_peak", "severity": 0.3,
            "minutes": 0, "summary": summaries["forecast-peak:forecast"],
        },
    ]  # fmt: skip
    # Cheile dovezilor, cu locul problemei, sunt cifre din secțiuni.
    for problem in found:
        for item in agent_context.problem_evidence(problem):
            assert fact_key(item.metric, item.place) in sheet.facts, item.metric
    capacity = sheet.facts["zone.capacity@zone:arena"].evidence
    assert capacity.place.id == "arena" and capacity.source == "occupancy"


def test_a_problem_alone_brings_its_own_figures():
    """Fără secțiunile lor, dovezile problemei devin cifre, cu locul problemei."""
    sheet = Sheet()
    [vest] = [p for p in problems() if p.id == "gate-understaffed:poarta-vest"]
    [row] = agent_context.problems_section(sheet, [vest], NOW)
    assert row["evidence"] == [
        gate("poarta-vest", "gap", 1), gate("poarta-vest", "staff_needed", 2),
        gate("poarta-vest", "staff_present", 1), gate("poarta-vest", "arriving_15m", 797),
        gate("poarta-vest", "wait_seconds", 144),
    ]  # fmt: skip
    assert sheet.facts["gate.gap@gate:poarta-vest"].evidence.place == vest.place


def test_limits_policies_and_data_sections():
    assert agent_context.limits_section(guardrails.Limits()) == {
        "max_staff_per_move": 4,
        "min_staff_at_post": {"gate": 1, "medical": 1, "security": 1},
        "post_cooldown_seconds": 300,
        "notification_target_seconds": 900,
        "notification_window_seconds": 3600,
        "notifications_per_window": 6,
        "max_gate_lanes_increase": 2,
        "proposal_event_seconds": 600,
        "proposal_real_seconds": 60,
        "undo_event_seconds": 1800,
        "undo_real_seconds": 120,
        "undo_hold_seconds": 1800,
    }
    assert agent_context.policies_section(POLICIES) == POLICIES
    sheet = Sheet()
    assert agent_context.data_section(sheet, picture(), quality(), NOW) == {
        "operations_fresh": True,
        "operations_age_seconds": F("operations.age_seconds", 3),
        "location_freshness_seconds": F("location.freshness_seconds", 12),
        "active_phones": F("sample.active_phones", 412),
        "phones_inside": F("sample.phones_inside", 380),
        "scaling": {"ticket": "sensors", "promenade": "none"},
    }
    alone = agent_context.data_section(Sheet(), None, quality(), NOW)
    assert alone["operations_fresh"] is False and "operations_age_seconds" not in alone


def test_decisions_section():
    assert agent_context.decisions_section(decisions(), NOW) == [
        {
            "minutes_ago": 10, "kind": "action",
            "summary": "Trimit 2 angajați de poartă la Acces rapid Vest.",
            "actions": [
                {"summary": "Trimit 2 angajați de poartă la Acces rapid Vest.", "status": "applied"}
            ],
            "outcome": [
                {"label": "Angajați lipsă", "place": "gate:poarta-vest", "before": 2, "after": 1},
                {"label": "Sosiri în 15 minute", "place": "gate:poarta-vest", "before": 820,
                 "after": HIDDEN},
            ],
        },
        {"minutes_ago": 25, "kind": "no_action", "summary": "Nimic de făcut: porțile sunt acoperite."},
        {
            "minutes_ago": 40, "kind": "action",
            "summary": "Deschid încă un culoar la Acces rapid Vest.",
            "actions": [
                {"summary": "Deschid încă un culoar la Acces rapid Vest.", "status": "refused",
                 "refusal": "lanes_limit"}
            ],
        },
    ]  # fmt: skip
    assert len(agent_context.decisions_section(decisions(), NOW, limit=1)) == 1


def test_the_whole_document_has_every_section():
    context = assemble(inputs())
    assert set(context.document) == {
        "clock", "programme", "gates", "zones", "problems", "incidents", "stands", "forecast",
        "staff", "limits", "policies", "recent_decisions", "data",
    }  # fmt: skip
    assert context.run_id == "seara-agent-7f3a" and context.picture_as_of == PICTURE_AS_OF
    assert context.as_of == NOW
    assert [problem.id for problem in context.problems] == [
        problem.id for problem in inputs().situation.problems
    ]
    assert [item.id for item in context.incidents] == ["incident-3", "incident-4"]
    assert context.document["staff"] == agent_context.staff_section(Sheet(), picture())


# --- 2. Fiecare număr este o cifră cu cheie ---


def test_every_number_is_a_fact_or_a_listed_exception():
    context = assemble(inputs())
    assert_every_number_is_a_fact(context)
    for prefix in EXCEPTIONS:
        path = ".".join(prefix).replace(".*", "[]")
        assert f"`{path}`" in agent_context.__doc__, path


def test_the_check_catches_a_bare_number():
    context = assemble(inputs())
    context.document["gates"][0]["queue"] = 0
    with pytest.raises(AssertionError):
        assert_every_number_is_a_fact(context)


# --- 3. Cifre ascunse, inclusiv dacă un serviciu ar greși ---


def test_a_hidden_zone_has_no_number_and_no_fact():
    context = assemble(inputs())
    [beraria] = [row for row in context.document["zones"] if row["id"] == "beraria"]
    assert beraria == {"id": "beraria", "name": "Berăria Nibiru", "capacity": 1000,
                       "closed": False, "people": HIDDEN}  # fmt: skip
    assert not any("beraria" in key for key in context.facts)
    assert "zone.occupancy@zone:beraria" in context.hidden


def test_a_small_group_shown_by_mistake_is_hidden_here():
    """Un serviciu greșit: 5 telefoane arătate, 4747 de oameni; 9 oameni din 10 telefoane."""
    wrong = zone("beraria", "Berăria Nibiru", visible(4747, 5), 1000, 4.747, zone_type="bar")
    peak = visible(9, 10)
    # Detectorul adevărat nu dă vârful de 9 oameni: problema greșită se dă direct.
    found = [
        item for item in problems(zones=occupancy(wrong), peak=prognosis(peak))
        if item.id != "forecast-peak:forecast"
    ]  # fmt: skip
    wrong_peak = mistaken_peak(prognosis(peak))
    assert "9 oameni" in wrong_peak.summary
    assert wrong_peak.evidence[0].estimate == peak
    shown = inputs(
        occupancy=occupancy(wrong),
        forecast=prognosis(peak),
        situation=schemas.Situation(
            event_id=EVENT, as_of=NOW, simulated=True,
            problems=situation.ordered([*found, wrong_peak]),
        ),
        data_quality=quality(active=count(7)),
    )  # fmt: skip
    context = assemble(shown)
    text = render(context)
    assert "4747" not in text and "4.747" not in text
    [beraria] = context.document["zones"]
    assert beraria["people"] == HIDDEN and "ratio" not in beraria
    assert context.document["forecast"]["peak"]["people"] == HIDDEN
    assert context.document["data"]["active_phones"] == HIDDEN
    for key in ("zone.occupancy@zone:beraria", "zone.occupancy_ratio@zone:beraria",
                "forecast.peak", "sample.active_phones"):  # fmt: skip
        assert key not in context.facts, key
    # Problemele care se sprijină pe ele își pierd textul și cifrele despre vizitatori.
    rows = {row["id"]: row for row in context.document["problems"]}
    over = rows["zone-over-capacity:beraria"]
    assert over["summary"] == agent_context.HIDDEN_SUMMARY
    assert "evidence" not in over
    peak_row = rows["forecast-peak:forecast"]
    assert peak_row["summary"] == agent_context.HIDDEN_SUMMARY
    assert "evidence" not in peak_row
    assert "9 oameni" not in text
    assert_every_number_is_a_fact(context)


def test_one_hidden_gate_arrival_hides_them_all():
    rows = staffing()
    wrong = rows.model_copy(
        update={
            "gates": [
                row.model_copy(update={"arriving_15m": visible(48, 5)})
                if row.gate_id == "poarta-est" else row
                for row in rows.gates
            ]
        }
    )  # fmt: skip
    sheet = Sheet()
    found = agent_context.gates_section(sheet, wrong)
    assert [row.get("arriving_15m") for row in found] == [None, HIDDEN, HIDDEN]
    assert not any(key.startswith("gate.arriving_15m") for key in sheet.facts)


def test_hidden_service_figures_stay_hidden():
    hidden = schemas.Estimate(hidden=True)
    hidden_count = schemas.Count(hidden=True)
    context = assemble(
        inputs(
            arrivals=arrivals(hidden),
            gate_staffing=staffing(arriving=hidden),
            data_quality=quality(inside=hidden_count),
        )
    )
    document = context.document
    assert document["forecast"]["next_15m"] == HIDDEN
    assert [row.get("arriving_15m") for row in document["gates"]] == [None, HIDDEN, HIDDEN]
    assert document["data"]["phones_inside"] == HIDDEN
    assert {"arrivals.next_15m", "sample.phones_inside"} <= context.hidden
    assert not context.hidden & set(context.facts)


@pytest.mark.parametrize(
    ("figure", "shown"),
    [
        (visible(0, 0), 0),
        (visible(10, 10), 10),
        (visible(12, 10), 12),
        (visible(9, 10), None),
        (visible(30, 9), None),
        (visible(30, 1), None),
        (schemas.Estimate(hidden=True), None),
        (schemas.Estimate(hidden=False), None),
        (schemas.Estimate(hidden=False, people=25), 25),
    ],
)
def test_visible_people(figure, shown):
    assert agent_context.visible_people(figure) == shown


# --- 4. Nicio persoană, niciun telefon, nicio coordonată, niciun scor ---


def test_no_device_coordinate_or_score():
    shown = inputs()
    text = render(assemble(shown))
    assert not UUID_TEXT.search(text)
    assert not COORDINATE_PAIR.search(text)
    for path, _ in walk(json.loads(text)):
        assert not (set(path) & FORBIDDEN_KEYS), path
    for word in ("coverage", "baselines", "uncovered", "needs_open", "310.5", "2210", "905"):
        assert word not in text
    # Un alt scor nu schimbă niciun octet.
    body = example()
    body["score"]["now"]["coverage"] = 0.12345
    body["score"]["live"]["moves"] = 987654
    assert render(assemble(inputs(picture=picture(body)))) == text


# --- 5. Aceleași intrări, aceiași octeți ---


def test_the_same_inputs_give_the_same_bytes():
    first = render(assemble(inputs()))
    assert render(assemble(inputs())) == first
    body = example()
    shuffle = random.Random(7).shuffle
    for name in ("gates", "posts", "incidents", "staff_pool", "stands"):
        shuffle(body[name])
    rows = staffing()
    shuffle(rows.gates)
    stands = list(queues().queues)
    shuffle(stands)
    again = inputs(picture=picture(body), gate_staffing=rows, queues=queues(*stands))
    assert render(assemble(again)) == first
    assert first == json.dumps(
        json.loads(first), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


# --- 6. Mărimea ---


def test_the_evening_peak_is_whole_and_under_the_cap():
    context = assemble(inputs())
    size = len(render(context).encode())
    assert size < agent_context.MAX_BYTES, size
    assert "truncated" not in context.document
    print(f"mărimea serii din exemplu: {size} octeți")


def large_inputs():
    body = example()
    body["posts"] += [
        {
            "place": {"kind": "path", "id": f"alee-{index}--nod-{index}"},
            "label": f"Aglomerație pe aleea {index} de lângă scena centrală",
            "required": 2, "present": 1, "en_route": 0, "pinned": 0, "shortfall": 1,
            "severity": round(0.1 + index / 100, 2),
            "staff": [
                {"role": "security", "present": 1, "en_route": 0},
                {"role": "gate", "present": 0, "en_route": 0},
            ],
        }
        for index in range(54)
    ]  # fmt: skip
    body["stands"] = [
        {"poi_id": f"stand-{index}", "open": True, "servers": 2} for index in range(40)
    ]
    rows = [
        poi_queue(f"stand-{index}", f"Standul numărul {index}", 5 + index, 60 * index)
        for index in range(40)
    ]
    many = [
        decision(
            index + 1, "action", f"Decizia {index}: " + "mut angajați spre poarta de vest. " * 4,
            [action(f"Mut 2 angajați de poartă, pasul {index}, spre Acces rapid Vest.", "applied")]
            * 3,
        )
        for index in range(30)
    ]  # fmt: skip
    shown = picture(body)
    assert len(shown.body.posts) == 60
    return inputs(picture=shown, queues=queues(*rows), decisions=many)


def test_a_large_evening_fits_the_cap_and_says_what_it_left_out():
    large = large_inputs()
    context = assemble(large)
    size = len(render(context).encode())
    assert size < agent_context.MAX_BYTES, size
    truncated = context.document["truncated"]
    posts = len(context.document["staff"]["posts"])
    stands = len(context.document["stands"])
    recent = len(context.document["recent_decisions"])
    assert posts <= 15 and stands <= 5 and recent <= 5
    assert truncated == {
        name: number
        for name, number in {
            "posts": 60 - posts, "stands": 40 - stands, "recent_decisions": 30 - recent,
        }.items()
        if number
    }  # fmt: skip
    # Problemele și incidentele nu se scot niciodată.
    assert len(context.document["problems"]) == len(large.situation.problems)
    assert [row["id"] for row in context.document["incidents"]] == ["incident-3", "incident-4"]
    assert_every_number_is_a_fact(context)
    print(f"mărimea cazului mare: {size} octeți, tăiat: {truncated}")


def test_cutting_drops_posts_then_stands_then_old_decisions():
    large = large_inputs()
    full = assemble(large, max_bytes=10**9)
    assert len(full.document["staff"]["posts"]) == 15
    assert len(full.document["stands"]) == 5
    assert len(full.document["recent_decisions"]) == 5
    sizes = []
    for limit in (9000, 7000, 5000, 1000):
        context = assemble(large, max_bytes=limit)
        sizes.append(
            (len(context.document["staff"]["posts"]), len(context.document["stands"]),
             len(context.document["recent_decisions"]))
        )  # fmt: skip
        # Problemele și incidentele rămân oricât de mic ar fi plafonul.
        assert len(context.document["problems"]) == len(large.situation.problems)
        assert len(context.document["incidents"]) == 2
        assert_every_number_is_a_fact(context)
        kept = [row["place"] for row in context.document["staff"]["posts"]]
        ranked = [place for place in (row["place"] for row in full.document["staff"]["posts"])]
        assert kept == ranked[: len(kept)]
        if context.document["recent_decisions"]:
            first = context.document["recent_decisions"][0]["minutes_ago"]
            assert first == full.document["recent_decisions"][0]["minutes_ago"]
    # Ordinea tăierii: un fel se atinge doar după ce cel dinainte s-a golit.
    for posts, stands, recent in sizes:
        assert stands == 5 or posts == 0
        assert recent == 5 or stands == 0
    assert sizes[-1][:2] == (0, 0)


# --- 7. Cheile ---


def contract_metric_pattern():
    contract = yaml.safe_load((REPO / "contracts/openapi.yaml").read_text())
    return contract["components"]["schemas"]["Evidence"]["properties"]["metric"]["pattern"]


def test_fact_keys_round_trip_and_match_the_contract():
    pattern = re.compile(contract_metric_pattern())
    for context in (assemble(inputs()), assemble(large_inputs())):
        assert context.facts
        for key, fact in context.facts.items():
            assert fact.key == key
            assert fact_key(fact.evidence.metric, fact.evidence.place) == key
            assert pattern.fullmatch(fact.evidence.metric), fact.evidence.metric
            assert fact.evidence.label and fact.evidence.unit


def test_fact_key_forms():
    assert fact_key("gate.gap", GAP_VEST) == "gate.gap@gate:poarta-vest"
    assert fact_key("arrivals.next_15m", None) == "arrivals.next_15m"
    context = assemble(inputs())
    for key in (
        "gate.queue@gate:poarta-vest", "gate.gap@gate:poarta-vest", "zone.occupancy@zone:arena",
        "stand.wait_seconds@poi:cafenea-tanz", "incident.responding@incident:incident-3",
        "post.shortfall@path:j-sud--j-arena", "arrivals.next_15m", "staff.medical.free",
    ):  # fmt: skip
        assert key in context.facts, key


def test_labels_reuse_the_detector():
    for metric, label in situation.LABELS.items():
        assert agent_context.LABELS[metric] == label
    context = assemble(inputs())
    for fact in context.facts.values():
        metric = fact.evidence.metric
        assert (fact.evidence.label, fact.evidence.unit) == agent_context.LABELS[metric], metric


# --- 8. Rezultatul unei decizii ---


def test_outcome_figures():
    before = assemble(inputs())
    # O secțiune și problema lui: decizia citează patru cifre.
    cited = [
        before.facts[key].evidence
        for key in (
            "gate.gap@gate:poarta-vest", "zone.occupancy@zone:arena",
            "incident.present@incident:incident-3", "forecast.seconds_to_peak",
        )
    ]  # fmt: skip
    body = example()
    body["incidents"][1]["state"] = "resolved"  # incident-3 s-a încheiat
    body["gates"][2]["staff"] = 3  # vest: 3 angajați, deci gap −1
    shown = picture(body)
    hidden_arena = zone("arena", "Nibiru Arena", schemas.Estimate(hidden=True), 30000)
    now = assemble(inputs(picture=shown, occupancy=occupancy(hidden_arena)))
    found = outcome_figures(cited, now.facts, hidden_now=now.hidden)
    assert [item.model_dump(mode="json", exclude_none=True) for item in found] == [
        {
            "metric": "gate.gap", "label": "Angajați lipsă", "unit": "staff",
            "place": {"kind": "gate", "id": "poarta-vest", "name": "Acces rapid Vest"},
            "source": "gate_staffing", "before": 1.0, "after": -1.0, "better": "lower",
        },
        {
            # Ascunsă acum: rămâne, ascunsă.
            "metric": "zone.occupancy", "label": "Oameni în zonă", "unit": "people",
            "place": {"kind": "zone", "id": "arena", "name": "Nibiru Arena"},
            "source": "occupancy",
            "before_estimate": {"hidden": False, "people": 27000, "devices": 2700},
            "after_estimate": {"hidden": True},
        },
        # Incidentul s-a încheiat: cifra lui lipsește.
        {
            # O metrică din afara tabelului nu are `better`.
            "metric": "forecast.seconds_to_peak", "label": "Timp până la vârf", "unit": "seconds",
            "source": "forecast", "before": 780.0, "after": 780.0,
        },
    ]  # fmt: skip
    # Fără cheia ei în `hidden_now`, cifra ascunsă acum se lasă deoparte.
    assert [item.metric for item in outcome_figures(cited, now.facts, hidden_now=())] == [
        "gate.gap", "forecast.seconds_to_peak",
    ]  # fmt: skip


def test_outcome_estimates_before_and_after():
    before = assemble(inputs())
    cited = [before.facts["arrivals.next_15m"].evidence]
    now = assemble(inputs(arrivals=arrivals(visible(1200, 400))))
    [figure] = outcome_figures(cited, now.facts, hidden_now=now.hidden)
    assert figure.before_estimate == visible(900, 300)
    assert figure.after_estimate == visible(1200, 400)
    assert figure.before is None and figure.after is None and figure.better is None


def test_outcome_better_comes_from_the_table():
    assert BETTER == {
        "gate.queue": "lower", "gate.wait_seconds": "lower", "gate.gap": "lower",
        "stand.waiting": "lower", "stand.wait_seconds": "lower", "post.shortfall": "lower",
        "zone.occupancy_ratio": "lower", "incident.seconds_open": "lower",
        "incident.responding": "higher", "incident.present": "higher",
        "gate.staff_present": "higher",
    }  # fmt: skip
    context = assemble(inputs())
    cited = [fact.evidence for fact in context.facts.values()]
    for figure in outcome_figures(cited, context.facts, hidden_now=context.hidden):
        assert figure.better == BETTER.get(figure.metric)


def test_a_problem_evidence_without_place_finds_its_fact():
    """Dovezile de la `situation` nu au loc; cu locul problemei, cheia lor există."""
    context = assemble(inputs())
    [vest] = [p for p in context.problems if p.id == "gate-understaffed:poarta-vest"]
    assert all(item.place is None for item in vest.evidence)
    cited = agent_context.problem_evidence(vest)
    found = outcome_figures(cited, context.facts, hidden_now=context.hidden)
    assert [figure.metric for figure in found] == [item.metric for item in vest.evidence]


# --- Plasa de siguranță: ce nu dă niciun serviciu adevărat, dar s-ar putea întâmpla ---

BERARIA = schemas.Place(kind="zone", id="beraria", name="Berăria Nibiru")
COMEDY = schemas.Place(kind="zone", id="sala-comedie", name="The Fool")
NORTH = schemas.Place(kind="gate", id="poarta-nord", name="Poarta de nord")
SOUTH = schemas.Place(kind="gate", id="poarta-sud", name="Poarta de sud")


def problem(problem_id, kind, summary, evidence, place=None, grade=0.9):
    return situation.Finding(problem_id, kind, grade, summary, evidence, place).problem(NOW)


def ratio_evidence(value, place=None):
    item = situation.value("zone.occupancy_ratio", value, "occupancy", NOW)
    return item if place is None else item.model_copy(update={"place": place})


def people_value(metric, value, place=None):
    """O cifră în oameni dată greșit ca `value`, nu ca `estimate`."""
    item = situation.value(metric, value, "gate_staffing", NOW)
    return item if place is None else item.model_copy(update={"place": place})


def outcome_decision(*figures):
    return decision(
        10, "action", "Trimit 2 angajați de poartă la Acces rapid Vest.",
        [action("Trimit 2 angajați de poartă la Acces rapid Vest.", "applied")],
        schemas.DecisionOutcome(measured_at=NOW, figures=list(figures)),
    )  # fmt: skip


def test_a_hidden_visitor_figure_hides_the_ratio_of_its_place():
    """Q1: raportul × capacitatea dă înapoi oamenii, deci se ascunde odată cu ei."""
    capacity = situation.value("zone.capacity", 1000, "occupancy", NOW)
    over = "Zona {} este peste capacitate: 95 % din capacitate."
    found = [
        # Berăria: ascunsă la ocupare, dar o problemă citită altă dată are doar raportul.
        problem("zone-over-capacity:beraria", "zone_over_capacity", over.format("Berăria Nibiru"),
                [capacity, ratio_evidence(0.95)], BERARIA),
        # Sala de comedie nu are rând la ocupare: o problemă doar cu raportul vine înaintea
        # celei care arată 5 telefoane.
        problem("zone-over-capacity:sala-comedie", "zone_over_capacity", over.format("The Fool"),
                [capacity, ratio_evidence(0.95)], COMEDY),
        problem("zone-near-capacity:sala-comedie", "zone_near_capacity", over.format("The Fool"),
                [situation.estimate("zone.occupancy", visible(950, 5), "occupancy", NOW),
                 capacity, ratio_evidence(0.95)], COMEDY, 0.7),
    ]  # fmt: skip
    hidden_zone = zone("beraria", "Berăria Nibiru", schemas.Estimate(hidden=True), 1000, 0.95)
    outcome = outcome_decision(
        schemas.OutcomeFigure(
            metric="zone.occupancy", label="Oameni în zonă", unit="people", place=BERARIA,
            source="occupancy", before_estimate=visible(900),
            after_estimate=schemas.Estimate(hidden=True),
        ),
        schemas.OutcomeFigure(
            metric="zone.occupancy_ratio", label="Grad de ocupare", unit="ratio", place=BERARIA,
            source="occupancy", before=0.9, after=0.95, better="lower",
        ),
    )  # fmt: skip
    context = assemble(
        inputs(
            occupancy=occupancy(hidden_zone),
            situation=schemas.Situation(event_id=EVENT, as_of=NOW, simulated=True, problems=found),
            decisions=[outcome],
        )
    )
    text = render(context)
    for place in ("zone:beraria", "zone:sala-comedie"):
        assert f"zone.occupancy_ratio@{place}" not in context.facts, place
        assert f"zone.occupancy_ratio@{place}" in context.hidden, place
    rows = {row["id"]: row for row in context.document["problems"]}
    for row in rows.values():
        assert row["summary"] == agent_context.HIDDEN_SUMMARY, row["id"]
        assert "evidence" not in row, row["id"]
    assert "ratio" not in context.document["zones"][0]
    assert "0.95" not in text and "95 %" not in text and "950" not in text
    # Rezultatul unei decizii: raportul de după se ascunde lângă oamenii ascunși de după.
    [row] = context.document["recent_decisions"]
    assert row["outcome"][1] == {
        "label": "Grad de ocupare", "place": "zone:beraria", "before": 0.9, "after": HIDDEN,
    }  # fmt: skip
    # Și la rezultatul calculat acum: raportul rămâne, ascuns.
    [figure] = outcome_figures(
        [ratio_evidence(0.9, BERARIA)], context.facts, hidden_now=context.hidden
    )
    assert figure.before == 0.9 and figure.after is None
    assert figure.after_estimate == schemas.Estimate(hidden=True)
    # Ascunși înainte: raportul de dinainte se ascunde și el.
    before = [
        situation.estimate("zone.occupancy", visible(40, 4), "occupancy", NOW).model_copy(
            update={"place": BERARIA}
        ),
        ratio_evidence(0.04, BERARIA),
    ]
    facts_now = {
        "zone.occupancy_ratio@zone:beraria": Fact(
            "zone.occupancy_ratio@zone:beraria", ratio_evidence(0.5, BERARIA)
        )
    }
    [ratio] = outcome_figures(before, facts_now, hidden_now=())
    assert ratio.before is None and ratio.before_estimate == schemas.Estimate(hidden=True)
    assert ratio.after == 0.5
    assert_every_number_is_a_fact(context)


def test_people_given_as_a_plain_value_are_hidden_like_an_estimate():
    """Q2: o cifră în oameni venită ca `value` se ascunde la 1–9, ca o estimare."""
    found = [
        problem("gate-understaffed:poarta-nord", "gate_understaffed",
                "La Poarta de nord sosesc 4 oameni în 15 minute.",
                [people_value("gate.arriving_15m", 4),
                 situation.value("gate.gap", 2, "gate_staffing", NOW)], NORTH),
        problem("gate-understaffed:poarta-sud", "gate_understaffed",
                "La Poarta de sud sosesc 12 oameni în 15 minute.",
                [people_value("gate.arriving_15m", 12)], SOUTH, 0.6),
        problem("forecast-peak:forecast", "forecast_peak", "Vârful are 7 oameni.",
                [people_value("forecast.peak", 7)], grade=0.3),
    ]  # fmt: skip
    outcome = outcome_decision(
        schemas.OutcomeFigure(
            metric="gate.arriving_15m", label="Sosiri în 15 minute", unit="people", place=NORTH,
            source="gate_staffing", before=7, after=15,
        ),
        schemas.OutcomeFigure(
            metric="gate.gap", label="Angajați lipsă", unit="staff", place=NORTH,
            source="gate_staffing", before=2, after=1, better="lower",
        ),
    )  # fmt: skip
    context = assemble(
        inputs(
            # Vârful a trecut: secțiunea nu are `forecast.peak`, deci cifra vine doar din problemă.
            forecast=prognosis(starts_at=at(17), ends_at=at(18)),
            situation=schemas.Situation(event_id=EVENT, as_of=NOW, simulated=True, problems=found),
            decisions=[outcome],
        )
    )
    text = render(context)
    rows = {row["id"]: row for row in context.document["problems"]}
    north = rows["gate-understaffed:poarta-nord"]
    assert north["summary"] == agent_context.HIDDEN_SUMMARY
    # Cifrele operaționale rămân, oricât de mici.
    assert north["evidence"] == [F("gate.gap@gate:poarta-nord", 2)]
    assert rows["forecast-peak:forecast"]["summary"] == agent_context.HIDDEN_SUMMARY
    assert "evidence" not in rows["forecast-peak:forecast"]
    for key in ("gate.arriving_15m@gate:poarta-nord", "forecast.peak"):
        assert key not in context.facts and key in context.hidden, key
    # 12 nu este un grup mic.
    south = rows["gate-understaffed:poarta-sud"]
    assert south["summary"] == "La Poarta de sud sosesc 12 oameni în 15 minute."
    assert south["evidence"] == [F("gate.arriving_15m@gate:poarta-sud", 12)]
    assert "4 oameni" not in text and "7 oameni" not in text
    for fact in context.facts.values():
        if fact.evidence.unit == "people" and fact.evidence.value is not None:
            assert not 0 < fact.evidence.value < 10, fact.key
    [row] = context.document["recent_decisions"]
    assert row["outcome"] == [
        {"label": "Sosiri în 15 minute", "place": "gate:poarta-nord", "before": HIDDEN,
         "after": 15},
        {"label": "Angajați lipsă", "place": "gate:poarta-nord", "before": 2, "after": 1},
    ]  # fmt: skip
    # `outcome_figures`: înainte și după, cu aceeași regulă; angajații rămân.
    def fact(metric, value, place):
        return Fact(fact_key(metric, place), people_value(metric, value, place))

    cited = [
        people_value("gate.arriving_15m", 6, NORTH), people_value("gate.arriving_15m", 3, SOUTH),
        situation.value("gate.gap", 2, "gate_staffing", NOW).model_copy(update={"place": NORTH}),
    ]  # fmt: skip
    now = {
        item.key: item
        for item in (
            fact("gate.arriving_15m", 5, NORTH), fact("gate.arriving_15m", 20, SOUTH),
            Fact("gate.gap@gate:poarta-nord", situation.value("gate.gap", 1, "gate_staffing", NOW)),
        )
    }  # fmt: skip
    north_now, south_now, gap = outcome_figures(cited, now, hidden_now=())
    assert north_now.before is None and north_now.after is None
    assert north_now.before_estimate == north_now.after_estimate == schemas.Estimate(hidden=True)
    assert south_now.before_estimate == schemas.Estimate(hidden=True) and south_now.after == 20
    assert (gap.before, gap.after) == (2, 1)
    assert_every_number_is_a_fact(context)


def test_outcome_figures_requires_hidden_now():
    """Q3: cine uită cifrele ascunse acum nu poate chema funcția."""
    context = assemble(inputs())
    cited = [context.facts["gate.gap@gate:poarta-vest"].evidence]
    parameter = inspect.signature(outcome_figures).parameters["hidden_now"]
    assert parameter.default is inspect.Parameter.empty
    with pytest.raises(TypeError):
        outcome_figures(cited, context.facts)


def test_still_over_the_cap_says_so_and_warns_once(caplog):
    """Q4: tot peste plafon după ce s-a scos tot ce se putea: `over_cap` și un singur WARNING."""
    large = large_inputs()
    with caplog.at_level(logging.WARNING, logger=agent_context.__name__):
        context = assemble(large, max_bytes=1000)
    size = len(render(context).encode())
    assert size > 1000
    truncated = context.document["truncated"]
    assert truncated["over_cap"] is True
    assert len(context.document["problems"]) == len(large.situation.problems)
    records = [record for record in caplog.records if record.name == agent_context.__name__]
    assert len(records) == 1 and records[0].levelno == logging.WARNING
    # Doar numărul de octeți: nimic din document.
    assert records[0].args == (size,)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=agent_context.__name__):
        fits = assemble(large)
    assert "over_cap" not in fits.document["truncated"]
    assert not [record for record in caplog.records if record.name == agent_context.__name__]


def test_the_dispatcher_has_no_null():
    """Q5: un câmp lipsă din setările dispecerului lipsește și din document."""
    shown = picture()
    settings = schemas.DispatcherSettings.model_construct(
        enabled=True, gate_target_wait_seconds=120, gate_lane_rate_per_minute=25.0,
        gate_min_staff=1, gate_max_staff=None,
    )  # fmt: skip
    shown = dataclasses.replace(shown, body=shown.body.model_copy(update={"dispatcher": settings}))
    section = agent_context.staff_section(Sheet(), shown)
    assert section["dispatcher"] == {
        "enabled": True, "gate_target_wait_seconds": 120, "gate_lane_rate_per_minute": 25.0,
        "gate_min_staff": 1,
    }  # fmt: skip
    # Necesarul pe porți vine din tabloul întreg: aici contează doar secțiunea angajaților.
    text = render(assemble(dataclasses.replace(inputs(), picture=shown)))
    assert "null" not in text


# --- 10. Regulile stau la începutul modulului ---


def test_the_rules_are_at_the_top_of_the_module():
    rules = agent_context.__doc__
    for phrase in (
        "Regula de confidențialitate", '{"hidden": true}', "Excepțiile", "`fact_key(metric, place)`",
        "`score`", "nu calculează nicio cifră nouă", "12 kB", "`BETTER`", "sortează cheile",
    ):  # fmt: skip
        assert phrase in rules, phrase
    assert MODULE.read_text().startswith('"""Contextul agentului')


def test_the_module_makes_no_model_call():
    text = MODULE.read_text()
    assert "anthropic" not in text and "agent_model" not in text


# --- 9. `build`, prin baza demo ---


def call(api, function, *arguments, **keywords):
    return api.portal.call(functools.partial(function, **keywords), *arguments)


@pytest.fixture
def evening(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("21:32")
    response = api.put("/v1/simulation/operations", json=example())
    assert response.status_code == 204, response.text
    return night


def no_decisions():
    calls = []

    async def recent(connection, event_id, limit):
        calls.append((event_id, limit))
        return []

    return recent, calls


def test_build_reads_the_services(api, evening):
    recent, calls = no_decisions()
    engine = api.app.state.engine
    context = call(api, agent_context.build, engine, EVENT, recent_decisions=recent)
    assert isinstance(context, Context)
    assert calls == [(EVENT, 5)]
    assert context.run_id == "seara-agent-7f3a"
    assert context.picture_as_of == PICTURE_AS_OF
    assert context.as_of == NOW
    found = call(api, situation.evaluate, engine, EVENT)
    assert context.problems == found.problems
    assert {problem.id for problem in context.problems} >= {
        "incident-deadline:incident-3", "gate-understaffed:poarta-vest",
    }  # fmt: skip
    assert_every_number_is_a_fact(context)
    assert [row["id"] for row in context.document["incidents"]] == ["incident-3", "incident-4"]
    # Seara demo, cu cele nouă zone ale hărții, încape întreagă.
    assert len(render(context).encode()) < agent_context.MAX_BYTES
    assert "truncated" not in context.document


def test_build_hides_a_zone_of_five_phones(api, evening):
    inside = [enter(PERIMETER, "21:00"), enter("beraria", "21:10"), seen("21:30")]
    phones = evening.phones(5, *inside)
    recent, _ = no_decisions()
    context = call(api, agent_context.build, api.app.state.engine, EVENT, recent_decisions=recent)
    text = render(context)
    [beraria] = [row for row in context.document["zones"] if row["id"] == "beraria"]
    assert beraria["people"] == HIDDEN and "ratio" not in beraria
    assert not any("beraria" in key for key in context.facts)
    for device in phones:
        assert device not in text and str(UUID(device)) not in text
    assert "43.9651" not in text and "28.6421" not in text
    assert not UUID_TEXT.search(text) and not COORDINATE_PAIR.search(text)
    for path, _ in walk(context.document):
        assert not (set(path) & FORBIDDEN_KEYS), path
    assert "coverage" not in text


def test_build_uses_decisions_recent_when_no_reader_is_given(api, evening, monkeypatch):
    import festflow.services

    calls = []

    async def recent(connection, event_id, limit):
        calls.append((event_id, limit))
        return decisions()[:1]

    stub = types.ModuleType("festflow.services.decisions")
    stub.recent = recent
    monkeypatch.setitem(sys.modules, "festflow.services.decisions", stub)
    monkeypatch.setattr(festflow.services, "decisions", stub, raising=False)
    context = call(api, agent_context.build, api.app.state.engine, EVENT)
    assert calls == [(EVENT, 5)]
    [recent_row] = context.document["recent_decisions"]
    assert recent_row["summary"] == "Trimit 2 angajați de poartă la Acces rapid Vest."


def test_build_renders_a_decision_kept_by_the_real_decisions_module(api, evening):
    """Fără cititor dat, `build` citește `decisions.recent`: o decizie păstrată apare în document."""
    from festflow.services import decisions as kept

    engine = api.app.state.engine
    draft = kept.Draft(
        kind="action",
        trigger=schemas.DecisionTrigger(kind="heartbeat"),
        summary="Trimit 2 angajați de poartă la Acces rapid Vest.",
        reasoning="La Acces rapid Vest lipsesc angajați de poartă.",
        evidence=[],
        actions=[move()],
        model="claude-opus-5-5",
    )
    recorded = call(api, kept.record, engine, EVENT, draft)
    context = call(api, agent_context.build, engine, EVENT)
    [row] = context.document["recent_decisions"]
    [action_row] = row.pop("actions")
    assert row == {"minutes_ago": 0, "kind": "action", "summary": draft.summary}
    assert action_row == {
        "summary": recorded.actions[0].summary, "status": recorded.actions[0].status,
    }  # fmt: skip
    assert f'"summary":"{draft.summary}"' in render(context)
    # Id-ul deciziei și al comenzii nu intră în document.
    assert str(recorded.id) not in render(context)
    assert_every_number_is_a_fact(context)


def test_build_without_a_picture(api, monkeypatch):
    Night(api, monkeypatch).now("21:32")
    recent, _ = no_decisions()
    context = call(api, agent_context.build, api.app.state.engine, EVENT, recent_decisions=recent)
    assert context.run_id is None and context.picture_as_of is None
    assert context.incidents == [] and context.document["incidents"] == []
    assert context.document["staff"] == {} and context.document["stands"] == []
    assert context.document["data"]["operations_fresh"] is False
    assert_every_number_is_a_fact(context)


def test_fact_is_frozen():
    fact = Fact("arrivals.next_15m", assemble(inputs()).facts["arrivals.next_15m"].evidence)
    with pytest.raises(AttributeError):
        fact.key = "altceva"
