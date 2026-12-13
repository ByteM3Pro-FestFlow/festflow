"""Approach zones in the engine: phones on the way name the zone they pass through.

The zones are on the map (`map/README.md`); the event is the contract's `approach` with
`approach_zone_id`. People on the way have no position in the engine, only a distance to
their gate, so a zone is the stretch of road between its nearest and farthest metre.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import jsonschema
import pytest

from festflow_sim.cli_paths import MAP_DIR, SOURCE_NAME
from festflow_sim.demo_map import load_source
from festflow_sim.engine import Engine, World, load_lineup, load_scenario
from festflow_sim.engine.digest import state_summary

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts" / "schemas"
MAP = load_source(MAP_DIR / SOURCE_NAME)
WORLD = World(MAP)
LINEUP = load_lineup()
GATE_OF = {z.id: z.gate_id for z in MAP.approach_zones}


def make(scenario="seara-mica", **overrides) -> Engine:
    return Engine(WORLD, LINEUP, load_scenario(scenario), overrides, emit=True)


def approaches(e: Engine) -> list[dict]:
    return [ev for ev in e.outbox if ev["type"] == "approach"]


@pytest.fixture(scope="module")
def pair():
    """The same evening twice, to its end: phones naming the zones, and not."""
    runs = []
    for zones in (True, False):
        e = make(people=900, app_share=1.0, ticket_share=1.0, approach_zones=zones)
        e.run_until(e.end_t)
        runs.append(e)
    return runs


def test_the_world_knows_the_stretch_of_road_of_each_zone():
    bands = {
        WORLD.gates[gate].id: [(zone, round(near), round(far)) for zone, near, far in zones]
        for gate, zones in WORLD.approach_bands.items()
    }
    # Farthest first; the same figures as in map/README.md.
    assert bands == {
        "poarta-vest": [("apropiere-vest-gara", 360, 904), ("apropiere-vest-alee", 30, 335)],
        "poarta-est": [("apropiere-est-statiune", 378, 941), ("apropiere-est-faleza", 70, 353)],
    }


def test_the_golden_evening_and_the_default_keep_the_zones_off():
    assert Engine(WORLD, LINEUP, load_scenario("seara-mica")).s["approach_zones"] is False
    assert Engine(WORLD, LINEUP, None).s["approach_zones"] is False
    for name in ("seara-agent", "seara-grea", "seara-demo", "seara-plina", "seara-provocari"):
        assert Engine(WORLD, LINEUP, load_scenario(name)).s["approach_zones"] is True


def test_without_the_setting_no_phone_names_a_zone(pair):
    _, off = pair
    assert approaches(off) and not any("approach_zone_id" in ev for ev in approaches(off))
    assert off.approach_zone_phones == {}


def test_a_zone_is_named_at_most_once_by_a_phone_from_inside_it(pair):
    on, _ = pair
    named = [ev for ev in approaches(on) if "approach_zone_id" in ev]
    assert len(named) > 500
    assert max(Counter((ev["device_id"], ev["approach_zone_id"]) for ev in named).values()) == 1
    stretch = {
        zone: (near, far) for zones in WORLD.approach_bands.values() for zone, near, far in zones
    }
    for ev in named:
        near, far = stretch[ev["approach_zone_id"]]
        assert near < ev["distance_m"] < far
        assert ev["eta_seconds"] >= 0
        assert "position" not in ev and "lat" not in ev and "lon" not in ev
    # A ring is crossed outside every zone (the farthest zone ends before 1 km), so a
    # ring event never carries a zone.
    rings = [ev for ev in approaches(on) if "approach_zone_id" not in ev]
    assert rings and all(ev["distance_m"] in Engine.APPROACH_THRESHOLDS_M for ev in rings)
    assert on.approach_zone_phones == dict(Counter(ev["approach_zone_id"] for ev in named))
    assert on.ev_counts["approach"] == len(approaches(on))


def test_every_zone_event_is_a_valid_location_event(pair):
    on, _ = pair
    schema = json.loads((CONTRACTS / "location-event.schema.json").read_text(encoding="utf-8"))
    declared = "approach_zone_id" in json.dumps(schema)
    validator = jsonschema.Draft202012Validator(schema)
    named = [ev for ev in approaches(on) if "approach_zone_id" in ev][:200]
    for ev in named:
        if not declared:  # the contract that adds the key is not in this tree yet
            ev = {k: v for k, v in ev.items() if k != "approach_zone_id"}
        assert list(validator.iter_errors(ev)) == []


def test_the_zones_named_lead_to_the_gate_the_group_comes_to(pair):
    on, _ = pair
    gate_of_device = {
        a.device_id: WORLD.gates[a.group.gate].id for a in on.agents if a.device_id and a.group
    }
    zones_of = defaultdict(list)
    for ev in approaches(on):
        if "approach_zone_id" in ev:
            zones_of[ev["device_id"]].append(ev["approach_zone_id"])
    seen = set()
    for device, zones in zones_of.items():
        assert {GATE_OF[z] for z in zones} == {gate_of_device[device]}
        # Farthest zone first, then the one by the gate; never the other way round.
        assert zones in (
            ["apropiere-vest-gara", "apropiere-vest-alee"],
            ["apropiere-vest-alee"],
            ["apropiere-est-statiune", "apropiere-est-faleza"],
            ["apropiere-est-faleza"],
        )
        seen.update(zones)
    assert seen == set(GATE_OF)


def test_a_group_reports_together_and_about_a_fifth_come_by_a_road_with_no_zone(pair):
    on, _ = pair
    named = {ev["device_id"] for ev in approaches(on) if "approach_zone_id" in ev}
    reporting = {ev["device_id"] for ev in approaches(on)}
    with_zone = without = 0
    for g in on.groups.values():
        devices = {a.device_id for a in g.members if a.device_id in reporting}
        if not devices:
            continue
        assert devices <= named or not devices & named  # all of a group, or none
        if devices <= named:
            with_zone += 1
        else:
            without += 1
    share = with_zone / (with_zone + without)
    assert 0.7 < share < 0.9, share


def test_naming_the_zones_changes_nothing_else_in_the_evening(pair):
    on, off = pair
    first, second = state_summary(on), state_summary(off)
    differing = {name for name in first if first[name] != second[name]}
    # Only the setting itself, the counters of events sent and the zones' own generator.
    assert differing == {"settings", "phones", "generators"}, differing

    def rest(e):
        return [
            (
                ev["type"],
                ev["device_id"],
                ev["occurred_at"],
                ev.get("zone_id"),
                ev.get("distance_m"),
            )
            for ev in e.outbox
            if "approach_zone_id" not in ev
        ]

    assert rest(on) == rest(off)
    assert on.status()["totals"] == off.status()["totals"]


def test_a_wave_announced_ahead_names_its_zones_and_a_delay_moves_them():
    e = make("teren-gol", staff_gate=0, approach_zones=True)
    e.advance(600)
    e.command(
        {
            "cmd": "wave",
            "count": 300,
            "gate": "poarta-est",
            "spread_s": 300.0,
            "lead_s": 1500.0,
            "ticket_share": 1.0,
            "app_share": 1.0,
        }
    )
    e.run_until(e.t + 2400)
    named = [ev for ev in approaches(e) if "approach_zone_id" in ev]
    assert named and {GATE_OF[ev["approach_zone_id"]] for ev in named} == {"poarta-est"}
    assert max(Counter((ev["device_id"], ev["approach_zone_id"]) for ev in named).values()) == 1
    arrived = {a.device_id: a.arrived_t for a in e.agents if a.device_id and a.arrived_t}
    assert arrived
    for ev in named:
        if ev["device_id"] in arrived:  # the zone comes before the gate
            assert ev["occurred_at"] <= e.iso(arrived[ev["device_id"]])
