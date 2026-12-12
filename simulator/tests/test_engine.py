"""The simulation engine: determinism, conservation, geometry, the phone rules, the
contract events and every operator command."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import random
import struct
from datetime import datetime
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from festflow_sim.cli_paths import MAP_DIR, SOURCE_NAME
from festflow_sim.demo_map import load_source
from festflow_sim.demo_map.projection import to_wgs84
from festflow_sim.engine import CommandError, Engine, Scenario, World, load_lineup, load_scenario
from festflow_sim.engine.core import GONE, PUPPET, QUEUE, STAFF, VISITOR, travel_seconds
from festflow_sim.engine.scenario import _puppet, local_to_t

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts" / "schemas"
WORLD = World(load_source(MAP_DIR / SOURCE_NAME))
LINEUP = load_lineup()


def make(scenario="seara-mica", emit=False, **overrides) -> Engine:
    return Engine(WORLD, LINEUP, load_scenario(scenario), overrides, emit=emit)


def empty(**overrides) -> Engine:
    return make("teren-gol", **overrides)


def failures(e: Engine) -> list:
    return [
        (c["id"], c["detail"])
        for c in e.check_consistency()["checks"]
        if not c["ok"] and c["severity"] == "error"
    ]


def digest(e: Engine) -> str:
    h = hashlib.sha256(e.frame(reported=True))
    h.update(
        json.dumps(
            [e.status()["totals"], e.ev_counts, e.zone_people, [g.in_total for g in e.gates]],
            sort_keys=True,
        ).encode()
    )
    return h.hexdigest()


def at(hhmm: str) -> float:
    return local_to_t(hhmm)


@pytest.fixture(scope="module")
def evening() -> Engine:
    """A whole small evening, checked every ten simulated minutes."""
    e = make(emit=True)
    e.problems = []
    e.peak_inside = 0
    while e.t < e.end_t:
        e.advance(600)
        e.problems += [(e.local(), f) for f in failures(e)]
        e.peak_inside = max(e.peak_inside, e.inside)
    return e


# ---------------------------------------------------------------------- determinism


def test_same_seed_same_evening():
    a, b = make(), make()
    a.advance(4 * 3600)
    b.advance(4 * 3600)
    assert digest(a) == digest(b)


def test_playback_granularity_does_not_change_the_evening():
    """Advancing in one call or in thousands of uneven slices gives the same world."""
    a, b = make(), make()
    a.advance(3 * 3600)
    step = 0
    while b.t < 3 * 3600:
        step += 1
        b.run_until(min(3 * 3600, b.t + 0.37 + (step % 7) * 1.91))
    assert digest(a) == digest(b)


def test_another_seed_gives_another_evening():
    a, b = make(seed=1), make(seed=2)
    a.advance(3 * 3600)
    b.advance(3 * 3600)
    assert digest(a) != digest(b)


# ---------------------------------------------------------------------- a whole evening


def test_evening_stays_consistent(evening):
    assert evening.problems == []


def test_evening_ends_empty_and_everyone_is_accounted_for(evening):
    e = evening
    assert e.inside == 0 and e.queued == 0 and e.approaching == 0
    assert e.departed + e.no_show == e.n_people == 800
    assert 0 < e.no_show < 100
    assert all(n == 0 for n in e.zone_people)
    assert all(n == 0 for n in e.edge_n[: WORLD.ne]) or sum(e.edge_n) == sum(
        1 for a in e.agents if a.kind == STAFF and a.edge >= 0
    )
    assert e.peak_inside > 300


def test_site_gate_ledger_matches_population(evening):
    e = evening
    sites = [e.gates[i] for i in WORLD.site_gates]
    assert sum(g.in_total for g in sites) == e.departed
    assert sum(g.out_total for g in sites) == e.departed


def test_every_visit_was_closed(evening):
    for a in evening.agents:
        if a.kind == VISITOR:
            assert all(v[2] is not None and v[2] >= v[1] for v in a.visits)


def test_fans_are_in_the_arena_for_their_favourite():
    """The behaviour the forecast is meant to confirm."""
    e = make("seara-demo", people=1500, late_share=0.0, no_show_share=0.0)
    rocky = next(p for p in e.perfs if p.artist_id == "asap-rocky")
    for item in e.scenario.incidents:  # this test wants the programme as announced
        item["kind"] = "noop" if item["kind"] == "artist_delay" else item["kind"]
    e.mode = "manual"  # no scripted incidents
    for g in e.groups.values():
        g.scripted = False  # still arrive
    e.run_until((rocky.start_t + rocky.end_t) / 2)
    fans = [a for g in e.groups.values() if rocky.index in g.favs for a in g.members]
    present = sum(1 for a in fans if a.zone == e.arena)
    assert len(fans) > 300
    assert present / len(fans) > 0.85


# ---------------------------------------------------------------------- geometry


def test_people_walk_only_on_the_alleys_and_never_too_fast():
    e = make(people=1200)
    limit = max(WORLD.node_radius) + 0.05
    top_speed = e.s["walk_speed"] * 1.5 + 1e-6
    worst = 0.0
    for _ in range(40):
        e.advance(293)
        n = len(e.agents)
        idx = np.flatnonzero(
            e.ONMAP[:n] & (e.ZONE[:n] == 255) & (e.INS[:n] | (e.KIND[:n] == STAFF))
        )
        xs, ys = e.positions(idx)
        for x, y in zip(xs, ys, strict=True):
            worst = max(worst, WORLD.snap_to_path(float(x), float(y))[2])
        moving = np.flatnonzero(e.ONMAP[:n] & (e.T1[:n] > e.t))
        dist = np.hypot(e.BX[moving] - e.AX[moving], e.BY[moving] - e.AY[moving])
        speed = dist / (e.T1[moving] - e.T0[moving])
        assert speed.max(initial=0.0) <= top_speed
    assert worst <= limit


def test_logical_zone_matches_geometry_at_many_instants():
    e = make(people=1500)
    for _ in range(60):
        e.advance(97)
        assert failures(e) == []


def test_spots_are_inside_their_zone_and_visible_from_the_entries():
    for zi in range(WORLD.nz):
        xs, ys = WORLD.spots[zi][:, 0], WORLD.spots[zi][:, 1]
        assert (WORLD.zones_of(xs, ys) == zi).all()
        for node in WORLD.zone_entries[zi]:
            assert len(WORLD.entry_spots[node]) > 50


def test_vectorised_zone_lookup_agrees_with_the_map_model():
    rng = np.random.default_rng(3)
    xs = rng.uniform(0, WORLD.map.width_m, 4000)
    ys = rng.uniform(0, WORLD.map.height_m, 4000)
    zones = WORLD.zones_of(xs, ys)
    inside = WORLD.in_perimeter(xs, ys)
    for x, y, zi, ok in zip(xs, ys, zones, inside, strict=True):
        expected = WORLD.map.zone_at((float(x), float(y)))
        assert (WORLD.zones[zi].id if zi >= 0 else None) == (expected.id if expected else None)
        assert bool(ok) == WORLD.map.in_perimeter((float(x), float(y)))


def test_fast_projection_matches_the_reference():
    for x, y in ((0, 0), (574, 462), (305, 166), (-40, 500)):
        lon, lat = WORLD.to_lonlat(x, y)
        ref_lon, ref_lat = to_wgs84(WORLD.map.anchor, (float(x), float(y)))
        assert abs(lon - ref_lon) < 1e-9 and abs(lat - ref_lat) < 1e-9


# ---------------------------------------------------------------------- phones


def puppet_events(e: Engine, pid: int) -> list[dict]:
    device = e.agents[pid].device_id
    return [ev for ev in e.outbox if ev["device_id"] == device and ev["type"] != "location"]


def test_visit_needs_two_minutes_and_exit_needs_two_fixes():
    e = empty(emit=True)
    e.command({"cmd": "set", "key": "gps_noise", "value": 0})
    bar = WORLD.zone_polys[WORLD.zone_index["beraria"]].centroid
    pid = e.command({"cmd": "puppet", "action": "add", "at": [bar.x, bar.y]})["id"]
    # Fixes come every 15 s, at 15, 30, …; the first one inside is at t = 15.
    e.run_until(134)
    assert puppet_events(e, pid) == []
    e.run_until(135)
    kinds = [(ev["type"], ev["zone_id"], ev["occurred_at"]) for ev in puppet_events(e, pid)]
    assert kinds == [("zone_enter", "perimetru", e.iso(15)), ("zone_enter", "beraria", e.iso(15))]

    e.command({"cmd": "puppet", "action": "move", "id": pid, "at": [102, 361]})  # on the alley
    e.run_until(150)  # one fix outside the zone: not yet an exit
    assert len(puppet_events(e, pid)) == 2
    e.command({"cmd": "puppet", "action": "move", "id": pid, "at": [bar.x, bar.y]})
    e.run_until(165)  # back inside: the single outside fix is forgiven
    e.command({"cmd": "puppet", "action": "move", "id": pid, "at": [102, 361]})
    e.run_until(195)  # two consecutive fixes outside, at 180 and 195
    last = puppet_events(e, pid)[-1]
    assert (last["type"], last["zone_id"], last["occurred_at"]) == (
        "zone_exit",
        "beraria",
        e.iso(180),
    )
    assert failures(e) == []


def test_puppet_dragged_from_bar_to_stage_closes_one_visit_and_opens_the_other():
    e = empty(emit=True)
    e.command({"cmd": "set", "key": "gps_noise", "value": 0})
    bar = WORLD.zone_polys[WORLD.zone_index["beraria"]].centroid
    stage = WORLD.zone_polys[WORLD.zone_index["scena-centrala"]].centroid
    pid = e.command({"cmd": "puppet", "action": "add", "at": [bar.x, bar.y]})["id"]
    e.run_until(300)
    e.command({"cmd": "puppet", "action": "move", "id": pid, "at": [stage.x, stage.y]})
    e.run_until(600)
    seen = [(ev["type"], ev["zone_id"]) for ev in puppet_events(e, pid)]
    assert seen == [
        ("zone_enter", "perimetru"),
        ("zone_enter", "beraria"),
        ("zone_exit", "beraria"),
        ("zone_enter", "scena-centrala"),
    ]
    assert e.inspect({"agent": pid})["phone"]["zone_id"] == "scena-centrala"


def test_scenario_puppets_are_on_the_map_from_the_start_and_leave_the_crowd_alone():
    scenario = load_scenario("seara-demo")
    assert scenario.puppets == [
        {"label": "Marioneta cu bilet", "ticket": True, "at": "beraria"},
        {"label": "Marioneta fără bilet", "ticket": False, "at": "food-corner"},
    ]
    e = Engine(WORLD, LINEUP, scenario, {"people": 600}, emit=True)
    bare = Engine(WORLD, LINEUP, dataclasses.replace(scenario, puppets=[]), {"people": 600})
    puppets = [a for a in e.agents if a.kind == PUPPET]
    assert [(a.label, a.ticket, WORLD.zones[e.ZONE[a.id]].id) for a in puppets] == [
        ("Marioneta cu bilet", True, "beraria"),
        ("Marioneta fără bilet", False, "food-corner"),
    ]
    assert [d["puppet"] for d in e.device_manifest(e.new_devices) if d.get("puppet")] == [
        True,
        True,
    ]
    for engine in (e, bare):
        engine.run_until(at("20:00"))
    assert e.zone_people == bare.zone_people  # puppets are phones, not people
    assert [g.in_total for g in e.gates] == [g.in_total for g in bare.gates]
    keys = ("people", "approaching", "queued", "inside", "departed", "no_show", "staff")
    totals, other = e.status()["totals"], bare.status()["totals"]
    assert {k: totals[k] for k in keys} == {k: other[k] for k in keys}
    assert totals["puppets"] == 2 and other["puppets"] == 0
    assert failures(e) == []
    assert [(ev["type"], ev["zone_id"]) for ev in puppet_events(e, puppets[0].id)] == [
        ("zone_enter", "perimetru"),
        ("zone_enter", "beraria"),
    ]


@pytest.mark.parametrize(
    "item",
    [
        {"ticket": True, "at": "beraria"},
        {"label": "M", "ticket": "da", "at": "beraria"},
        {"label": "M", "at": [1, 2, 3]},
        {"label": "M", "at": 21.3},
    ],
)
def test_a_badly_declared_puppet_is_refused(item):
    with pytest.raises(ValueError):
        _puppet("test", item)
    with pytest.raises(CommandError):
        Engine(
            WORLD,
            LINEUP,
            dataclasses.replace(
                load_scenario("teren-gol"),
                puppets=[{"label": "M", "ticket": True, "at": "nicaieri"}],
            ),
        )


def test_seara_demo_slows_down_for_what_must_be_seen():
    """The outage stays under the API's 30 minutes of silence, so no visit closes by
    itself, and lasts long enough in real seconds to be watched in the panel."""
    scenario = load_scenario("seara-demo")
    assert scenario.speeds == [
        (at("20:00"), 10.0),
        (at("20:30"), 72.0),
        (at("21:25"), 24.0),
        (at("21:55"), 72.0),
        (at("01:30"), 144.0),
    ]

    def speed_at(t: float) -> float:
        return next((v for when, v in reversed(scenario.speeds) if when <= t), 72.0)

    outage = next(i for i in scenario.incidents if i["kind"] == "network_outage")
    assert outage["duration_s"] < 30 * 60
    assert speed_at(outage["t"]) == speed_at(outage["t"] + outage["duration_s"]) == 24.0
    assert outage["duration_s"] / speed_at(outage["t"]) >= 45  # real seconds
    delay = next(i for i in scenario.incidents if i["kind"] == "arrival_delay")
    asap = next(p for p in LINEUP.performances if p.performance_id == "asap-rocky")
    assert asap.start_t - 3600 <= delay["t"] < asap.start_t


def test_the_road_delay_of_seara_demo_makes_headliner_fans_late():
    e = make("seara-demo", people=1500)
    asap = next(p for p in e.perfs if p.performance_id == "asap-rocky")

    def late() -> int:
        return sum(
            len(g.members)
            for g in e.groups.values()
            if not g.arrived and asap.index in g.favs and g.arrive_t > at("00:00")
        )

    e.run_until(at("23:14"))
    before = late()
    e.run_until(at("23:16"))
    assert any(x["text"].startswith("Trafic: ") for x in e.log_entries)
    assert late() > before + 10
    assert failures(e) == []


def test_puppet_outside_the_perimeter_sends_nothing():
    e = empty(emit=True)
    e.command({"cmd": "puppet", "action": "add", "at": [-80, 200]})
    e.run_until(900)
    assert e.outbox == []


def test_fixes_worse_than_fifty_metres_are_ignored():
    e = empty(emit=True)
    e.command({"cmd": "set", "key": "gps_noise", "value": 5})
    e.command({"cmd": "wave", "count": 200, "at": [300, 376], "app_share": 1})
    e.run_until(900)
    accuracies = {ev["position"]["accuracy_m"] for ev in e.outbox if "position" in ev}
    assert accuracies and max(accuracies) <= 50
    assert e.fixes_ignored > 0


def test_gps_error_is_five_to_fifteen_metres():
    e = make(people=2000, app_share=1.0)
    e.run_until(at("21:00"))
    n = len(e.agents)
    idx = np.flatnonzero(e.ONMAP[:n] & e.APP[:n] & e.HASFIX[:n])
    assert len(idx) > 300
    # A fix is up to one interval old, so compare with the stored error, not the position.
    error = np.hypot(e.ERRX[idx], e.ERRY[idx])
    assert 5.0 < float(np.mean(error)) < 15.0
    assert e.ACC[idx].min() >= 5.0 and e.ACC[idx].max() <= 15.0


def test_events_respect_the_contract(evening):
    schema = json.loads((CONTRACTS / "location-event.schema.json").read_text(encoding="utf-8"))
    reading_schema = json.loads(
        (CONTRACTS / "sensor-reading.schema.json").read_text(encoding="utf-8")
    )
    checker = jsonschema.FormatChecker()
    validator = jsonschema.Draft202012Validator(schema, format_checker=checker)
    events = evening.outbox
    assert len(events) > 20000
    for ev in events[::37] + [ev for ev in events if ev["type"] != "location"][:3000]:
        validator.validate(ev)
    reading_validator = jsonschema.Draft202012Validator(reading_schema, format_checker=checker)
    for reading in evening.readings_outbox:
        reading_validator.validate(reading)
    ids = [ev["id"] for ev in events] + [r["id"] for r in evening.readings_outbox]
    assert len(set(ids)) == len(ids)
    zone_ids = {z.id for z in WORLD.zones} | {WORLD.map.perimeter_id}
    assert {ev["zone_id"] for ev in events if "zone_id" in ev} <= zone_ids
    assert {ev["type"] for ev in events} == {"zone_enter", "zone_exit", "location", "approach"}


def test_each_phone_alternates_enter_and_exit(evening):
    open_visits: dict[tuple, str] = {}
    in_zone: dict[str, str] = {}
    for ev in evening.outbox:
        if ev["type"] not in ("zone_enter", "zone_exit"):
            continue
        key = (ev["device_id"], ev["zone_id"])
        if ev["type"] == "zone_enter":
            assert key not in open_visits
            open_visits[key] = ev["occurred_at"]
            if ev["zone_id"] != "perimetru":
                assert ev["device_id"] not in in_zone  # one zone at a time
                in_zone[ev["device_id"]] = ev["zone_id"]
        else:
            assert open_visits.pop(key) <= ev["occurred_at"]
            if ev["zone_id"] != "perimetru":
                assert in_zone.pop(ev["device_id"]) == ev["zone_id"]
    assert open_visits == {} and in_zone == {}


def test_location_points_come_every_one_to_two_minutes_from_inside(evening):
    by_device: dict[str, list[datetime]] = {}
    for ev in evening.outbox:
        if ev["type"] == "location":
            moment = datetime.strptime(ev["occurred_at"], "%Y-%m-%dT%H:%M:%SZ")
            by_device.setdefault(ev["device_id"], []).append(moment)
    gaps = [
        (b - a).total_seconds()
        for times in by_device.values()
        for a, b in zip(times, times[1:], strict=False)
    ]
    assert len(gaps) > 10000
    assert min(gaps) >= 60
    # Longer gaps: a fix that fell outside the perimeter, or someone who left and came back.
    assert sum(1 for g in gaps if g <= 120) / len(gaps) > 0.97


def test_phone_counts_track_the_truth(evening):
    """Confirmed visits lag and wobble, but the scaled estimate stays near the truth."""
    e = make(people=3000)
    e.run_until(at("22:00"))
    arena = next(z for z in e.status()["zones"] if z["id"] == "arena")
    assert arena["people"] > 300
    assert abs(arena["estimate"] - arena["people"]) / arena["people"] < 0.2
    assert arena["phone_false"] <= 0.05 * arena["phone_devices"] + 3


def test_sensors_count_every_crossing_in_whole_windows(evening):
    e = evening
    for gate in e.gates:
        mine = [r for r in e.readings_outbox if r["sensor_id"] == gate.info.sensor_id]
        assert sum(r["count"] for r in mine if r["direction"] == "in") == gate.in_total
        assert sum(r["count"] for r in mine if r["direction"] == "out") == gate.out_total
        assert all(r["virtual"] and r["window_seconds"] == 300 for r in mine)
        assert len(mine) == 2 * int(e.end_t // 300)
    arena_gate = e.gates[WORLD.gate_index["poarta-arena"]]
    assert arena_gate.in_total == e.zone_in[e.arena] > 500


def test_sensor_window_shrinks_when_the_clock_slows_down():
    e = empty(emit=True)
    e.run_until(310.5)
    e.set_sensor_window(10)
    e.run_until(400)
    windows = [
        r["window_seconds"]
        for r in e.readings_outbox
        if r["direction"] == "in" and r["sensor_id"] == "senzor-poarta-vest"
    ]
    assert windows[:3] == [300, 11, 10] and set(windows[2:]) == {10}
    assert failures(e) == []


def test_approach_events_carry_a_usable_eta():
    e = make(people=600, app_share=1.0, ticket_share=1.0, emit=True)
    e.run_until(e.end_t)
    arrived = {a.device_id: a.arrived_t for a in e.agents if a.device_id and a.arrived_t}
    errors = []
    for ev in e.outbox:
        if ev["type"] != "approach" or ev["device_id"] not in arrived:
            continue
        assert ev["distance_m"] in Engine.APPROACH_THRESHOLDS_M
        sent = (
            datetime.strptime(ev["occurred_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=e.start_dt.tzinfo
            )
            - e.start_dt
        ).total_seconds()
        actual = arrived[ev["device_id"]] - sent
        assert abs(actual - travel_seconds(ev["distance_m"])) < 240  # gate queue included
        errors.append(
            abs(ev["eta_seconds"] - travel_seconds(ev["distance_m"]))
            / travel_seconds(ev["distance_m"])
        )
    assert len(errors) > 400
    assert sum(errors) / len(errors) < 0.1


# ---------------------------------------------------------------------- commands


def test_wave_at_a_gate_enters_through_the_queue_at_the_gate_rate():
    e = empty(staff_gate=0)
    e.command({"cmd": "wave", "count": 600, "gate": "poarta-vest", "spread_s": 0})
    e.advance(1)
    assert e.queued == 600 and e.inside == 0
    rate = 2 * e.s["gate_rate"]  # two lanes, nobody on staff
    gate = e.gates[WORLD.gate_index["poarta-vest"]]
    e.advance(300)
    admitted = 600 - len(gate.queue)  # some are still walking the last metres to the gate
    assert abs(admitted - 5 * rate) <= 1
    assert 0 < e.inside <= admitted
    e.command({"cmd": "gate", "id": "poarta-vest", "lanes": 8})
    e.advance(60)
    assert abs(600 - len(gate.queue) - (5 * rate + 8 * e.s["gate_rate"])) <= 2
    e.advance(600)
    assert e.inside == 600 and e.queued == 0
    assert failures(e) == []


def sent_t(e: Engine, ev: dict) -> float:
    moment = datetime.strptime(ev["occurred_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=e.start_dt.tzinfo
    )
    return (moment - e.start_dt).total_seconds()


def test_a_wave_announced_ahead_arrives_after_its_lead_and_reports_its_approach():
    e = empty(staff_gate=0, emit=True)
    e.advance(600)
    t0, lead, spread = e.t, 1200.0, 300.0
    before = e.status()["totals"]["approaching"]
    wave_id = e.command(
        {
            "cmd": "wave",
            "count": 300,
            "gate": "poarta-vest",
            "spread_s": spread,
            "lead_s": lead,
            "ticket_share": 1.0,
            "app_share": 1.0,
        }
    )["wave_id"]
    groups = [e.groups[gid] for gid in e.waves[wave_id]["groups"]]
    members = [a for g in groups for a in g.members]
    assert e.status()["totals"]["approaching"] == before + 300
    assert all(t0 + lead <= g.arrive_t <= t0 + lead + spread for g in groups)
    gate = e.gates[WORLD.gate_index["poarta-vest"]]
    for moment in (t0 + 300, t0 + 900, t0 + lead - 1):
        e.run_until(moment)
        assert not any(e.ONMAP[a.id] for a in members) and not gate.queue
        assert e.approaching == 300 and e.queued == 0
        assert failures(e) == []
    # Every phone with a ticket reports each ring it still has ahead, before arriving.
    device = {a.device_id: a for a in members}
    approach = [ev for ev in e.outbox if ev["type"] == "approach"]
    assert approach and all(ev["device_id"] in device for ev in approach)
    for a in members:
        rings = [d for d in Engine.APPROACH_THRESHOLDS_M if d < a.group.origin_m]
        assert sorted(ev["distance_m"] for ev in approach if ev["device_id"] == a.device_id) == (
            sorted(rings)
        )
    errors = []
    for ev in approach:
        g = device[ev["device_id"]].group
        left = g.arrive_t - sent_t(e, ev)
        assert sent_t(e, ev) < t0 + lead and left == pytest.approx(
            travel_seconds(ev["distance_m"]), abs=1
        )
        errors.append(abs(ev["eta_seconds"] - left) / left)
    assert max(errors) < 0.4 and sum(errors) / len(errors) < 0.1  # the usual 8 % noise
    assert e.ev_counts["approach"] == len(approach)
    for moment in (t0 + lead + 60, t0 + lead + spread, t0 + lead + spread + 900):
        e.run_until(moment)
        assert failures(e) == []
    assert e.inside == 300 and e.approaching == 0
    assert all(t0 + lead <= a.arrived_t for a in members)


# A lead-0 wave of 300 ticket holders with the app, spread over an hour, on `teren-gol`,
# played to t + 4000 s, measured on the code before `lead_s` existed (feat/simulator at
# 10e1266) with the run in `test_a_wave_without_lead_reports_no_approach`.
LEAD0_WAVE_DIGEST = "10036a12e6056e52e7cbca445b825a655f990130010b8aba4930c676dc9d4167"
LEAD0_WAVE_EV_COUNTS = {
    "zone_enter": 866,
    "zone_exit": 343,
    "location": 6808,
    "approach": 0,
    "sensor_readings": 78,
}


def test_a_wave_without_lead_reports_no_approach():
    """Without a lead, nobody in a wave reports an approach, however long its spread."""

    def run() -> Engine:
        e = empty(emit=True)
        wave = {"cmd": "wave", "count": 300, "gate": "poarta-vest", "spread_s": 3600}
        wave_id = e.command(wave | {"ticket_share": 1.0, "app_share": 1.0})["wave_id"]
        devices = {a.device_id for gid in e.waves[wave_id]["groups"] for a in e.groups[gid].members}
        e.advance(4000)
        assert e.approaching == 0 and e.inside == 300
        assert not [
            ev for ev in e.outbox if ev["type"] == "approach" and ev["device_id"] in devices
        ]
        return e

    a, b = run(), run()
    assert a.rng.getstate() == b.rng.getstate()
    assert digest(a) == LEAD0_WAVE_DIGEST and a.ev_counts == LEAD0_WAVE_EV_COUNTS
    assert failures(a) == []


def test_a_wave_announced_ahead_still_comes_in_manual_mode():
    e = empty(staff_gate=0)
    e.command({"cmd": "mode", "mode": "manual"})
    e.command({"cmd": "wave", "count": 40, "gate": "poarta-est", "spread_s": 0, "lead_s": 600})
    e.advance(599)
    assert e.approaching == 40 and e.inside == 0
    e.advance(301)
    assert e.inside == 40
    assert failures(e) == []


def test_lead_is_only_for_a_wave_at_a_site_gate():
    e = empty()
    before = digest(e)
    point = WORLD.zone_polys[WORLD.zone_index["beraria"]].representative_point()
    for bad in (
        {"cmd": "wave", "count": 10, "at": [0.5, 432], "lead_s": 600},
        {"cmd": "wave", "count": 10, "at": [point.x, point.y], "lead_s": 600},
        {"cmd": "wave", "count": 10, "zone": "beraria", "lead_s": 60},
        {"cmd": "wave", "count": 10, "gate": "poarta-vest", "lead_s": -1},
        {"cmd": "wave", "count": 10, "gate": "poarta-vest", "lead_s": 7201},
        {"cmd": "wave", "count": 10, "gate": "poarta-vest", "lead_s": "600"},
        {"cmd": "wave", "count": 10, "gate": "poarta-vest", "lead_s": True},
    ):
        with pytest.raises(CommandError):
            e.command(bad)
    with pytest.raises(CommandError, match="lead_s se folosește doar cu o poartă"):
        e.command({"cmd": "wave", "count": 10, "at": [0.5, 432], "lead_s": 600})
    assert digest(e) == before and e.command_log == [] and e.waves == {}
    # Zero, or no lead at all, is the wave of before: the same draws, the same evening.
    a, b = empty(), empty()
    a.command({"cmd": "wave", "count": 200, "gate": "poarta-vest", "spread_s": 300})
    b.command({"cmd": "wave", "count": 200, "gate": "poarta-vest", "spread_s": 300, "lead_s": 0})
    a.command({"cmd": "wave", "count": 20, "at": [0.5, 432]})
    b.command({"cmd": "wave", "count": 20, "at": [0.5, 432], "lead_s": 0})
    a.advance(1800)
    b.advance(1800)
    assert digest(a) == digest(b)


def test_staff_at_a_gate_add_lanes():
    e = empty(staff_gate=0)
    gate = e.gates[WORLD.gate_index["poarta-est"]]
    ids = e.command(
        {"cmd": "staff", "action": "add", "role": "poarta", "count": 3, "gate": "poarta-est"}
    )["ids"]
    assert gate.staff == 3
    e.command({"cmd": "staff", "action": "dispatch", "ids": ids[:2], "zone": "beraria"})
    assert gate.staff == 1
    e.advance(900)
    assert e.zone_staff[WORLD.zone_index["beraria"]] == 2
    e.command({"cmd": "staff", "action": "dispatch", "ids": ids[:2], "gate": "poarta-est"})
    e.advance(900)
    assert gate.staff == 3 and e.zone_staff[WORLD.zone_index["beraria"]] == 0
    e.command({"cmd": "staff", "action": "remove", "ids": ids})
    assert gate.staff == 0
    assert failures(e) == []


def test_closing_a_site_gate_sends_the_queue_to_the_other_one():
    e = empty()
    e.command({"cmd": "wave", "count": 400, "gate": "poarta-vest", "spread_s": 0})
    e.advance(60)
    west, east = (e.gates[WORLD.gate_index[k]] for k in ("poarta-vest", "poarta-est"))
    # Whoever was already let through and is walking the last metres still enters.
    let_through = west.in_total + sum(1 for a in e.agents if a.leg and a.leg[0] == "gate")
    assert len(west.queue) > 200
    e.command({"cmd": "gate", "id": "poarta-vest", "open": False})
    assert len(west.queue) == 0
    e.advance(1800)
    assert west.in_total == let_through
    assert east.in_total == 400 - west.in_total
    assert e.inside + e.departed == 400
    assert failures(e) == []


def test_nobody_leaves_through_a_closed_gate():
    e = empty()
    e.command({"cmd": "wave", "count": 150, "at": [80, 406], "stay_min": 5})
    e.command({"cmd": "gate", "id": "poarta-vest", "open": False})
    e.advance(3600)
    west, east = (e.gates[WORLD.gate_index[k]] for k in ("poarta-vest", "poarta-est"))
    assert west.out_total == 0 and east.out_total == 150
    assert failures(e) == []


def test_closed_zone_lets_nobody_in_and_evacuation_empties_it():
    e = empty()
    bar = WORLD.zone_index["beraria"]
    e.command({"cmd": "zone", "id": "beraria", "closed": True})
    e.command(
        {"cmd": "wave", "count": 200, "gate": "poarta-vest", "dest": "beraria", "spread_s": 0}
    )
    e.advance(1800)
    assert e.zone_people[bar] == 0 and e.zone_in[bar] == 0
    e.command({"cmd": "zone", "id": "beraria", "closed": False})
    e.command({"cmd": "direct", "target": {"wave": 1}, "action": "goto", "zone": "beraria"})
    e.advance(1200)
    assert e.zone_people[bar] == 200
    incident = e.command({"cmd": "incident", "kind": "evacuate", "zone_id": "beraria"})
    e.advance(600)
    assert e.zone_people[bar] == 0 and e.zone_closed[bar]
    e.command({"cmd": "incident", "kind": "clear", "id": incident["id"]})
    assert not e.zone_closed[bar]
    assert failures(e) == []


def test_capacity_is_respected():
    e = empty()
    theatre = WORLD.zone_index["space-theatre"]
    e.command({"cmd": "zone", "id": "space-theatre", "capacity": 40})
    e.command(
        {"cmd": "wave", "count": 300, "gate": "poarta-est", "dest": "space-theatre", "spread_s": 0}
    )
    peak = 0
    for _ in range(60):
        e.advance(60)
        peak = max(peak, e.zone_people[theatre])
    assert peak == 40


def test_closed_alley_is_avoided():
    e = empty()
    alley = WORLD.edge_index["j-nord-2--j-food-corner"]
    e.command({"cmd": "path", "id": "j-nord-2--j-food-corner", "closed": True})
    e.command(
        {
            "cmd": "wave",
            "count": 200,
            "gate": "poarta-vest",
            "dest": "arena",
            "ticket_share": 1,
            "spread_s": 0,
        }
    )
    seen = 0
    for _ in range(80):
        e.advance(30)
        seen = max(seen, e.edge_n[alley])
    assert seen == 0
    assert e.zone_in[e.arena] == 200  # they all found the way round
    assert failures(e) == []


def test_directing_a_region_and_releasing_it():
    e = empty()
    e.command({"cmd": "wave", "count": 120, "at": [300, 376]})
    e.advance(5)
    result = e.command(
        {
            "cmd": "direct",
            "target": {"region": {"x": 300, "y": 376, "r": 60}},
            "action": "goto",
            "zone": "parc-distractii",
        }
    )
    assert result["affected"] == 120
    e.advance(1500)
    park = WORLD.zone_index["parc-distractii"]
    assert e.zone_people[park] == 120
    e.advance(7200)  # directed people stay until released
    assert e.zone_people[park] == 120
    assert (
        e.command({"cmd": "direct", "target": {"zone": "parc-distractii"}, "action": "release"})[
            "affected"
        ]
        == 120
    )
    e.advance(3 * 3600)
    assert e.zone_people[park] < 120
    assert e.command({"cmd": "direct", "target": {"all": True}, "action": "leave"})["affected"] > 0
    e.advance(1800)
    assert e.inside == 0 and e.departed == 120
    assert failures(e) == []


def test_directing_to_a_point_keeps_people_on_the_alley():
    e = empty()
    e.command({"cmd": "wave", "count": 40, "at": [300, 376]})
    e.command({"cmd": "direct", "target": {"all": True}, "action": "goto", "at": [470, 120]})
    e.advance(1800)
    n = len(e.agents)
    xs, ys = e.positions(np.flatnonzero(e.INS[:n]))
    assert max(math.hypot(x - 482, y - 120) for x, y in zip(xs, ys, strict=True)) < 6


def test_manual_mode_holds_scripted_arrivals_and_incidents():
    e = make("seara-demo", people=600)
    e.run_until(at("19:00"))
    before = e.inside + e.departed
    e.command({"cmd": "mode", "mode": "manual"})
    e.run_until(at("22:30"))
    assert e.inside + e.departed + e.queued == before
    assert e.incidents == {} and not e.network_down  # the 21:30 outage did not fire
    held = e.status()["totals"]["held"]
    assert held > 100
    e.command({"cmd": "wave", "count": 50, "gate": "poarta-est"})  # manual waves still enter
    e.advance(600)
    assert e.inside + e.departed == before + 50
    e.command({"cmd": "mode", "mode": "auto"})
    e.advance(900)
    assert e.status()["totals"]["held"] == 0
    assert e.inside + e.departed >= before + 50 + held
    assert failures(e) == []


def test_scripted_incidents_fire_in_auto_mode():
    e = make("seara-demo", people=300)
    rocky = next(p for p in e.perfs if p.artist_id == "asap-rocky")
    planned = rocky.start_t
    outage = next(i for i in e.scenario.incidents if i["kind"] == "network_outage")
    e.run_until(outage["t"] + 60)
    assert e.network_down
    e.run_until(outage["t"] + outage["duration_s"] + 1)
    assert not e.network_down
    e.run_until(at("23:41"))
    assert rocky.start_t == planned + 900
    later = e.perfs[rocky.index + 1]
    assert later.start_t == rocky.end_t  # back to back, as in the lineup: no gap added


def scripted(*items: dict, **settings) -> Engine:
    """An evening whose scenario holds only the given lines (`at` is the hour)."""
    incidents = [
        {k: v for k, v in item.items() if k != "at"} | {"t": at(item["at"])} for item in items
    ]
    scenario = Scenario(
        id="test-comenzi",
        name="Comenzi programate",
        description="",
        settings={"people": 300, **settings},
        incidents=incidents,
    )
    return Engine(WORLD, LINEUP, scenario)


def zone_pull(e: Engine, zone_id: str) -> float:
    return next(z["pull"] for z in e.status()["zones"] if z["id"] == zone_id)


MUSEUM_DIMMED = (
    {"at": "19:00", "kind": "command", "cmd": "zone", "id": "muzeul-planetelor", "pull": 0.2},
    {"at": "19:30", "kind": "command", "cmd": "zone", "id": "muzeul-planetelor", "pull": 1.0},
)


def test_a_scenario_runs_operator_commands_at_their_hours():
    e = scripted(*MUSEUM_DIMMED)
    seen = []
    for hhmm in ("18:59", "19:00", "19:29", "19:30"):
        e.run_until(at(hhmm))
        seen.append(zone_pull(e, "muzeul-planetelor"))
        assert failures(e) == []
    assert seen == [1.0, 0.2, 0.2, 1.0]
    assert e.command_log == []  # the scenario's own: a replay must not apply them twice
    # The same handler as the operator's: the same log line.
    by_hand = scripted()
    by_hand.run_until(at("19:00"))
    by_hand.command({"cmd": "zone", "id": "muzeul-planetelor", "pull": 0.2})
    texts = [x["text"] for x in e.log_entries if x["kind"] == "zone"]
    assert texts[0] == next(x["text"] for x in by_hand.log_entries if x["kind"] == "zone")
    assert len(texts) == 2


def test_every_allowed_command_can_be_scripted():
    stand = f"senzor-{empty().stands[0].id}"
    point = WORLD.zone_polys[WORLD.zone_index["beraria"]].representative_point()
    e = scripted(
        {"at": "18:00", "kind": "command", "cmd": "gate", "id": "poarta-vest", "lanes": 5},
        {
            "at": "18:00",
            "kind": "command",
            "cmd": "path",
            "id": "j-arena--poarta-arena",
            "closed": True,
        },
        {"at": "18:00", "kind": "command", "cmd": "stand", "id": stand, "open": False},
        {"at": "18:00", "kind": "command", "cmd": "set", "key": "walk_speed", "value": 1.2},
        {
            "at": "18:00",
            "kind": "command",
            "cmd": "staff",
            "action": "add",
            "role": "medical",
            "zone": "beraria",
        },
        {"at": "18:00", "kind": "command", "cmd": "wave", "count": 30, "point": [point.x, point.y]},
        {
            "at": "18:00",
            "kind": "command",
            "cmd": "wave",
            "count": 40,
            "gate": "poarta-est",
            "lead_s": 600,
        },
        {"at": "18:00", "kind": "command", "cmd": "zone", "id": "beraria", "capacity": 900},
    )
    staff_before = len(e.staff_list)
    e.run_until(at("18:01"))
    assert e.gates[WORLD.gate_index["poarta-vest"]].lanes == 5
    assert e.edge_closed[WORLD.edge_index["j-arena--poarta-arena"]]
    assert not e.q_open[e.stand_index[stand[len("senzor-") :]]]
    assert e.s["walk_speed"] == 1.2
    assert len(e.staff_list) == staff_before + 1
    assert [w["count"] for w in e.waves.values()] == [30, 40]
    assert e.zone_capacity[WORLD.zone_index["beraria"]] == 900
    assert e.command_log == []
    assert not [x for x in e.log_entries if "respins" in x["text"]]
    e.run_until(at("18:30"))
    assert failures(e) == []


def test_scripted_commands_wait_in_manual_mode():
    e = scripted(*MUSEUM_DIMMED)
    e.command({"cmd": "mode", "mode": "manual"})
    e.run_until(at("20:00"))
    assert zone_pull(e, "muzeul-planetelor") == 1.0
    assert not [x for x in e.log_entries if x["kind"] == "zone"]
    assert [c["cmd"] for c in e.command_log] == ["mode"]


@pytest.mark.parametrize(
    "cmd", ["mode", "incident", "challenge", "direct", "puppet", "restart", None]
)
def test_a_command_a_scenario_may_not_run_is_refused_and_the_evening_goes_on(cmd):
    line = {
        "at": "19:00",
        "kind": "command",
        "id": "muzeul-planetelor",
        "pull": 0.2,
        "mode": "manual",
    }
    if cmd is not None:
        line["cmd"] = cmd
    e = scripted(line, MUSEUM_DIMMED[0] | {"at": "19:10"})
    e.run_until(at("19:05"))
    assert e.mode == "auto" and zone_pull(e, "muzeul-planetelor") == 1.0
    refused = [x for x in e.log_entries if x["text"].startswith("Incident din scenariu respins")]
    assert len(refused) == 1 and refused[0]["level"] == "error"
    e.run_until(at("19:10"))
    assert zone_pull(e, "muzeul-planetelor") == 0.2  # the next line still runs


def test_the_page_cannot_send_a_scripted_command():
    e = empty()
    before = digest(e)
    with pytest.raises(CommandError):
        e.command({"cmd": "incident", "kind": "command", "id": "muzeul-planetelor", "pull": 0.2})
    assert digest(e) == before and e.command_log == []
    assert zone_pull(e, "muzeul-planetelor") == 1.0


def test_a_scenario_with_a_command_it_may_not_run_does_not_load(tmp_path, monkeypatch):
    from festflow_sim.engine import scenario as scenario_mod

    monkeypatch.setattr(scenario_mod, "SCENARIO_DIR", tmp_path)
    good = '[[incidents]]\nat = "21:30"\nkind = "command"\ncmd = "zone"\nid = "arena"\npull = 0.2\n'
    (tmp_path / "bun.toml").write_text(good, encoding="utf-8")
    assert scenario_mod.load_scenario("bun").incidents[0]["cmd"] == "zone"
    (tmp_path / "rau.toml").write_text(good.replace('"zone"', '"mode"', 1), encoding="utf-8")
    with pytest.raises(ValueError, match="rau"):
        scenario_mod.load_scenario("rau")


def test_artist_delay_keeps_fans_in_place_and_shifts_the_programme():
    e = make(people=800)
    nav = next(p for p in e.perfs if p.artist_id == "nav")
    e.run_until(nav.start_t + 600)
    inside_before = e.zone_people[e.arena]
    old_end = nav.end_t
    e.command({"cmd": "incident", "kind": "artist_delay", "performance_id": "nav", "delay_s": 1800})
    assert nav.end_t == old_end + 1800
    starts = [p.start_t for p in e.perfs]
    assert starts == sorted(starts)
    assert all(a.end_t <= b.start_t for a, b in zip(e.perfs, e.perfs[1:], strict=False))
    e.run_until(old_end + 600)  # the set would have been over; the fans are still there
    assert e.zone_people[e.arena] > 0.6 * inside_before
    with pytest.raises(CommandError):
        e.command(
            {"cmd": "incident", "kind": "artist_delay", "performance_id": "badd-g", "delay_s": 600}
        )


def programme(e: Engine) -> list[tuple[float, float]]:
    return [(p.start_t, p.end_t) for p in e.perfs]


def hours(e: Engine, perf) -> tuple[str, str]:
    return e.local(perf.start_t), e.local(perf.end_t)


def assert_programme_holds(e: Engine) -> None:
    """The invariants of the programme after any accepted delay."""
    original = {p.performance_id: p.end_t - p.start_t for p in LINEUP.performances}
    ids = [p.performance_id for p in e.perfs]
    assert ids == [p.performance_id for p in LINEUP.performances]  # order unchanged
    for a, b in zip(e.perfs, e.perfs[1:], strict=False):
        assert a.end_t <= b.start_t
    for p in e.perfs:
        assert p.start_t < p.end_t <= e.closing_t
        if p.start_t + original[p.performance_id] <= e.closing_t:  # still fits: full length
            assert p.end_t - p.start_t == original[p.performance_id]


def delay(e: Engine, performance_id: str, seconds: float) -> dict:
    return e.command(
        {
            "cmd": "incident",
            "kind": "artist_delay",
            "performance_id": performance_id,
            "delay_s": seconds,
        }
    )


def test_a_delayed_headliner_does_not_push_the_evening_past_closing():
    """#135: in `seara-demo`, A$AP Rocky is 15 minutes late. The concerts after him follow
    back to back, without an extra gap, and the last one is cut at closing time."""
    e = make("seara-demo")
    rocky = next(p for p in e.perfs if p.artist_id == "asap-rocky")
    checks = (at("23:00"), at("23:45"), at("03:00"), at("05:50"))
    for moment in checks:
        e.run_until(moment)
        assert failures(e) == []
    e.run_until(e.end_t)
    assert_programme_holds(e)
    by_id = {p.performance_id: p for p in e.perfs}
    assert hours(e, by_id["lil-baby"]) == ("01:45", "03:00")
    assert hours(e, by_id["ian"]) == ("05:15", "06:00")
    assert e.perfs[-1].end_t == e.closing_t
    for p, planned in zip(e.perfs, LINEUP.performances, strict=True):
        if p.index < rocky.index:  # before the delayed one: never changed
            assert (p.start_t, p.end_t) == (planned.start_t, planned.end_t)
        elif p is not e.perfs[-1]:  # back to back in the lineup: everything moves 15 min
            assert (p.start_t, p.end_t) == (planned.start_t + 900, planned.end_t + 900)
    assert failures(e) == []


def test_a_gap_in_the_programme_absorbs_a_delay():
    """Killa Fonic ends at 19:45 and Oscar starts at 20:10: 25 minutes of slack."""
    e = empty()
    planned = programme(e)
    killa = next(p for p in e.perfs if p.artist_id == "killa-fonic")
    delay(e, "killa-fonic", 600)
    assert hours(e, killa) == ("19:15", "19:55")
    assert programme(e)[killa.index + 1 :] == planned[killa.index + 1 :]
    assert_programme_holds(e)

    e = empty()
    killa = e.perfs[killa.index]
    oscar = e.perfs[killa.index + 1]
    delay(e, "killa-fonic", 1800)
    assert hours(e, killa) == ("19:35", "20:15")
    assert hours(e, oscar) == ("20:15", "20:50")  # moved 5 minutes, not 30, no added gap
    assert programme(e)[oscar.index + 1 :] == planned[oscar.index + 1 :]  # NAV at 21:10
    assert_programme_holds(e)


def test_the_minimum_left_before_closing_is_ten_minutes_or_the_whole_set():
    e = empty()
    ian = e.perfs[-1]  # 05:00–06:00
    delay(e, "ian", 3000)
    assert hours(e, ian) == ("05:50", "06:00") and ian.end_t - ian.start_t == 600
    e = empty()
    ian = e.perfs[-1]
    before, logged = programme(e), len(e.log_entries)
    with pytest.raises(CommandError, match="IAN"):
        delay(e, "ian", 3001)  # 599 s left
    assert programme(e) == before and len(e.log_entries) == logged
    delay(e, "ian", 1800)  # cut at closing, shorter than its hour but over ten minutes
    assert hours(e, ian) == ("05:30", "06:00")
    assert_programme_holds(e)
    # A set shorter than ten minutes keeps its own length as the minimum: it may move.
    short = dataclasses.replace(
        LINEUP.performances[-1], start_t=at("05:00"), end_t=at("05:00") + 300
    )
    lineup = dataclasses.replace(LINEUP, performances=[*LINEUP.performances[:-1], short])
    e = Engine(WORLD, lineup, load_scenario("teren-gol"))
    delay(e, "ian", 60)
    assert hours(e, e.perfs[-1]) == ("05:01", "05:06")
    with pytest.raises(CommandError, match="IAN"):
        delay(e, "ian", 3300)  # 05:56: only 240 s of its 300 left


def test_delays_in_a_row_keep_the_programme_whole():
    e = empty()
    delay(e, "nav", 1800)
    assert_programme_holds(e)
    delay(e, "lil-pump", 1200)
    assert_programme_holds(e)
    # Many delays, accepted or refused, from a fixed sequence: the invariants always hold.
    rng = random.Random(135)
    accepted = 0
    for _ in range(40):
        p = rng.choice(e.perfs)
        before = programme(e)
        try:
            delay(e, p.performance_id, rng.choice((60, 300, 600, 900, 1800)))
            accepted += 1
        except CommandError:
            assert programme(e) == before
        assert_programme_holds(e)
    assert accepted > 5


def test_a_delay_that_leaves_no_time_before_closing_is_refused_and_changes_nothing():
    e = make(people=300)
    e.run_until(at("20:00"))
    before, state, logged = programme(e), digest(e), len(e.log_entries)
    lil_pump = e.perfs[-2]
    with pytest.raises(CommandError, match=lil_pump.name):
        delay(e, lil_pump.performance_id, 7200)
    assert programme(e) == before
    assert digest(e) == state and len(e.log_entries) == logged and e.command_log == []
    # IAN could keep its whole hour only past closing: cut, but kept at 10 minutes or more.
    with pytest.raises(CommandError, match="IAN"):
        delay(e, "lil-pump", 3600)  # Lil Pump 05:05–06:00, IAN would have nothing left
    assert programme(e) == before
    delay(e, "lil-pump", 900)
    assert hours(e, e.perfs[-1]) == ("05:15", "06:00")
    assert_programme_holds(e)


def test_arrival_delay_moves_those_on_the_way():
    e = make(people=600)
    e.run_until(at("19:30"))
    on_the_way = [
        g
        for g in e.groups.values()
        if not g.arrived
        and g.profile != "no_show"
        and g.arrive_t - travel_seconds(g.origin_m) <= e.t
    ]
    planned = {g.id: g.arrive_t for g in on_the_way}
    result = e.command({"cmd": "incident", "kind": "arrival_delay", "delay_s": 1200})
    assert result["affected"] == sum(len(g.members) for g in on_the_way) > 0
    e.run_until(e.end_t)
    for g in on_the_way:
        assert g.arrive_t == planned[g.id] + 1200
        assert all(a.arrived_t >= g.arrive_t for a in g.members)


def test_live_settings_take_effect_and_fixed_ones_are_refused():
    e = empty()
    e.command({"cmd": "wave", "count": 1, "at": [0.5, 432]})
    e.command({"cmd": "set", "key": "walk_speed", "value": 2.0})
    e.command({"cmd": "direct", "target": {"all": True}, "action": "goto", "at": [80, 406]})
    a = next(x for x in e.agents if x.kind == VISITOR)
    speed = math.hypot(e.BX[a.id] - e.AX[a.id], e.BY[a.id] - e.AY[a.id]) / (e.T1[a.id] - e.T0[a.id])
    assert speed == pytest.approx(2.0 * a.speed)
    with pytest.raises(CommandError):
        e.command({"cmd": "set", "key": "people", "value": 10})
    with pytest.raises(CommandError):
        e.command({"cmd": "set", "key": "walk_speed", "value": 99})


def test_congestion_slows_a_crowded_alley_and_can_be_switched_off():
    e = empty()
    alley = WORLD.edge_index["j-arena--poarta-arena"]
    e.edge_n[alley] = 300  # 2.8 people per square metre
    assert 0.1 <= e._edge_factor(alley) < 0.4
    e.command({"cmd": "set", "key": "congestion", "value": False})
    assert e._edge_factor(alley) == 1.0


def test_bad_commands_are_refused_without_side_effects():
    e = empty()
    before = digest(e)
    for bad in (
        {"cmd": "nope"},
        {"cmd": "wave", "count": 0},
        {"cmd": "wave", "count": 10, "gate": "poarta-arena"},
        {"cmd": "wave", "count": 10, "at": [5000, 5000]},
        {"cmd": "gate", "id": "x", "open": False},
        {"cmd": "gate", "id": "poarta-vest", "open": "no"},
        {"cmd": "zone", "id": "arena", "capacity": -1},
        {"cmd": "path", "id": "x", "closed": True},
        {"cmd": "direct", "target": {"agents": [999999]}, "action": "leave"},
        {"cmd": "direct", "target": {"all": True}, "action": "fly"},
        {"cmd": "puppet", "action": "move", "id": 0, "at": [1, 1]},
        {"cmd": "staff", "action": "add", "role": "dj"},
        {"cmd": "incident", "kind": "earthquake"},
        {"cmd": "mode", "mode": "turbo"},
    ):
        with pytest.raises(CommandError):
            e.command(bad)
    assert digest(e) == before and e.command_log == []


def test_inspection_reports_what_the_engine_knows():
    e = make(people=600)
    e.run_until(at("21:00"))
    a = next(x for x in e.agents if x.kind == VISITOR and x.zone >= 0 and x.app)
    data = e.inspect({"agent": a.id})
    assert data["zone_id"] == WORLD.zones[a.zone].id and data["state"] == a.state
    assert data["visits"][-1]["exit_t"] is None and data["history"]
    assert data["phone"]["in_perimeter"] in (True, False)
    group = e.inspect({"group": data["group_id"]})
    assert a.id in group["members"] and group["size"] == data["group_size"]
    zone = e.inspect({"zone": data["zone_id"]})
    assert zone["people"] == e.zone_people[a.zone]
    assert zone["ticket_people"] + zone["promenade_people"] == zone["people"]
    assert len(zone["series"]["people"]) == int(e.t // 60)
    x, y = data["pos"]
    region = e.inspect({"region": {"x": x, "y": y, "r": 1000}})
    assert region["people"] == e.inside + e.queued
    assert sum(region["by_zone"].values()) == region["people"]
    gate = e.inspect({"gate": "poarta-vest"})
    assert gate["lanes"] == gate["base_lanes"] + gate["staff"]
    assert e.inspect({"path": "j-sud--j-arena"})["length_m"] == 28.0
    staff = next(x for x in e.agents if x.kind == STAFF)
    assert e.inspect({"agent": staff.id})["role"] == "staff"
    with pytest.raises(CommandError):
        e.inspect({"zone": "nope"})


def test_frame_layout_matches_the_protocol():
    e = make(people=600)
    e.run_until(at("20:00"))
    e.command({"cmd": "puppet", "action": "add", "at": [300, 300]})
    e.advance(30)
    for reported in (False, True):
        raw = e.frame(reported)
        kind, version, flags, n, t = struct.unpack_from("<BBHId", raw)
        assert (kind, version, flags, t) == (1, 1, int(reported), e.t)
        assert len(raw) == 16 + 12 * n + (4 * n if reported else 0)
        ids = np.frombuffer(raw, "<u4", n, 16)
        xy = np.frombuffer(raw, "<i2", 2 * n, 16 + 4 * n)
        attr = np.frombuffer(raw, np.uint8, 4 * n, 16 + 8 * n).reshape(n, 4)
        assert (
            n
            == int(e.ONMAP.sum())
            == e.inside
            + e.queued
            + sum(1 for a in e.agents if a.kind in (STAFF, PUPPET) and a.state != GONE)
        )
        for k in (0, n // 2, n - 1):
            a = e.agents[ids[k]]
            x, y = e.pos(a)
            assert abs(xy[2 * k] / 10 - x) <= 0.051 and abs(xy[2 * k + 1] / 10 - y) <= 0.051
            assert attr[k, 1] == a.state
            zone = WORLD.zone_at(x, y) if a.kind == PUPPET else a.zone
            assert attr[k, 2] == (zone if zone >= 0 else 255)
            assert bool(attr[k, 0] & 1) == a.ticket and bool(attr[k, 0] & 2) == a.app
        assert set(attr[:, 1]) <= {1, 2, 3, 4, 5}
        assert int((attr[:, 0] & 8 > 0).sum()) == 1


def test_groups_stay_together():
    e = make(people=600)
    e.run_until(at("21:00"))
    spreads = []
    for g in e.groups.values():
        members = [a for a in g.members if e.INS[a.id]]
        if len(members) >= 2 and len({a.zone for a in members}) == 1 and members[0].zone >= 0:
            spreads.append(1)
        elif len(members) >= 2:
            spreads.append(0)
    assert len(spreads) > 50
    assert sum(spreads) / len(spreads) > 0.6  # the rest are walking between places


def test_queued_visitors_are_not_inside_yet():
    e = empty(staff_gate=0)
    e.command({"cmd": "wave", "count": 300, "gate": "poarta-vest", "spread_s": 0})
    e.advance(30)
    n = len(e.agents)
    waiting = np.flatnonzero(e.ONMAP[:n] & (e.STATE[:n] == QUEUE))
    xs, ys = e.positions(waiting)
    assert len(waiting) > 250
    assert not WORLD.in_perimeter(xs, ys).any()


# ---------------------------------------------------------------------- review findings


def test_emitting_events_does_not_change_the_evening():
    """Publishing, and how many sensor readings go out, must not steer behaviour."""
    quiet, loud, chatty = make(), make(emit=True), make(emit=True)
    chatty.set_sensor_window(10)
    for e in (quiet, loud, chatty):
        e.advance(4 * 3600)
    assert digest(quiet) == digest(loud)

    def world(e):
        counts = {k: v for k, v in e.ev_counts.items() if k != "sensor_readings"}
        gates = [(g.in_total, g.out_total) for g in e.gates]
        return e.frame(reported=True), e.status()["totals"], counts, e.zone_people, gates

    assert world(chatty) == world(loud)
    assert len(chatty.readings_outbox) > 10 * len(loud.readings_outbox)
    # The ids themselves are reproducible too.
    again = make(emit=True)
    again.advance(4 * 3600)
    assert [ev["id"] for ev in again.outbox] == [ev["id"] for ev in loud.outbox]


def test_nobody_queues_at_a_closed_arena_gate():
    e = make(people=800)
    e.run_until(at("20:30"))
    gate = e.gates[WORLD.gate_index["poarta-arena"]]
    e.command({"cmd": "gate", "id": "poarta-arena", "open": False})
    entered = gate.in_total
    for _ in range(40):
        e.advance(300)
        assert len(gate.queue) == 0
    assert gate.in_total <= entered + 12  # at most those on the last metres at closing time
    e.command({"cmd": "gate", "id": "poarta-arena", "open": True})
    e.advance(1800)
    assert gate.in_total > entered + 12
    assert failures(e) == []


def test_a_full_arena_turns_the_queue_away_and_never_overfills():
    e = empty()
    e.command({"cmd": "zone", "id": "arena", "capacity": 60})
    e.command(
        {
            "cmd": "wave",
            "count": 400,
            "gate": "poarta-vest",
            "dest": "arena",
            "ticket_share": 1,
            "spread_s": 0,
        }
    )
    gate = e.gates[WORLD.gate_index["poarta-arena"]]
    peak = longest = 0
    for _ in range(240):
        e.advance(30)
        peak = max(peak, e.zone_people[e.arena])
        longest = max([longest] + [e.t - a.q_t for a in gate.queue])
    assert peak == 60
    assert longest < 120  # nobody waits at a gate that will not let them in
    assert failures(e) == []


def test_people_told_to_leave_find_another_gate_when_theirs_closes():
    e = empty()
    e.command({"cmd": "wave", "count": 200, "at": [80, 406]})
    e.advance(600)
    e.command({"cmd": "direct", "target": {"all": True}, "action": "leave"})
    e.command({"cmd": "gate", "id": "poarta-vest", "open": False})
    e.advance(3600)
    assert e.inside == 0 and e.departed == 200
    assert e.gates[WORLD.gate_index["poarta-est"]].out_total == 200
    # With every gate closed they wait, and leave when one opens again.
    e.command({"cmd": "wave", "count": 50, "at": [300, 376]})
    e.command({"cmd": "gate", "id": "poarta-est", "open": False})
    e.command({"cmd": "direct", "target": {"all": True}, "action": "leave"})
    e.advance(3600)
    assert e.inside == 50 and failures(e) == []
    e.command({"cmd": "gate", "id": "poarta-vest", "open": True})
    e.advance(3600)
    assert e.inside == 0


def test_puppet_zone_is_shown_and_its_phone_is_counted():
    e = empty()
    e.command({"cmd": "set", "key": "gps_noise", "value": 0})
    bar = WORLD.zone_polys[WORLD.zone_index["beraria"]].centroid
    pid = e.command({"cmd": "puppet", "action": "add", "at": [bar.x, bar.y]})["id"]
    e.advance(300)
    raw = e.frame()
    n = struct.unpack_from("<I", raw, 4)[0]
    ids = list(np.frombuffer(raw, "<u4", n, 16))
    attr = np.frombuffer(raw, np.uint8, 4 * n, 16 + 8 * n).reshape(n, 4)
    flags, _, zone, _ = attr[ids.index(pid)]
    assert zone == WORLD.zone_index["beraria"] and not flags & 16  # no "phone disagrees" flag
    row = next(z for z in e.status()["zones"] if z["id"] == "beraria")
    assert (row["people"], row["devices"], row["phone_devices"], row["phone_false"]) == (0, 1, 1, 0)
    e.command({"cmd": "puppet", "action": "move", "id": pid, "at": [102, 361]})
    assert e.frame()[16 + 8 * n + 4 * ids.index(pid) + 2] == 255
    e.command({"cmd": "puppet", "action": "remove", "id": pid})
    assert failures(e) == []


def test_refused_commands_change_nothing_at_all():
    e = empty()
    gate = e.gates[WORLD.gate_index["poarta-vest"]]
    bar = WORLD.zone_index["beraria"]
    before = (gate.lanes, e.zone_capacity[bar], e.zone_pull[bar], len(e.log_entries))
    for bad in (
        {"cmd": "gate", "id": "poarta-vest", "lanes": 9, "open": "no"},
        {"cmd": "zone", "id": "beraria", "capacity": 5, "closed": "yes"},
        {"cmd": "zone", "id": "beraria", "pull": 2, "capacity": -1},
        {"cmd": "gate", "id": ["poarta-vest"], "open": False},
        {"cmd": "zone", "id": {"x": 1}, "closed": True},
        {"cmd": "path", "id": ["a"], "closed": True},
        {"cmd": "set", "key": ["walk_speed"], "value": 1},
        {"cmd": "incident", "kind": "clear", "id": [1]},
        {"cmd": "incident", "kind": "artist_delay", "performance_id": ["nav"], "delay_s": 600},
        {"cmd": "direct", "target": {"group": [1]}, "action": "leave"},
        {"cmd": "direct", "target": {"wave": {"a": 1}}, "action": "leave"},
        {"cmd": "direct", "target": {"agents": 5}, "action": "leave"},
        {"cmd": "direct", "target": {"zone": ["arena"]}, "action": "leave"},
        {"cmd": "staff", "action": "add", "role": ["poarta"]},
        {"cmd": "puppet", "action": "move", "id": True, "at": [1, 1]},
    ):
        with pytest.raises(CommandError):
            e.command(bad)
    for target in (
        {"zone": ["arena"]},
        {"gate": {"a": 1}},
        {"path": ["x"]},
        {"group": "1"},
        {"wave": [1]},
        {"agent": "5"},
    ):
        with pytest.raises(CommandError):
            e.inspect(target)
    assert (gate.lanes, e.zone_capacity[bar], e.zone_pull[bar], len(e.log_entries)) == before


def test_those_delayed_past_closing_never_enter():
    e = make(people=400)
    e.run_until(at("05:20"))
    e.command({"cmd": "wave", "count": 30, "gate": "poarta-vest", "spread_s": 0})
    late = [g for g in e.groups.values() if not g.arrived and g.scripted]
    for g in late:  # a jam that lasts past closing time
        g.arrive_t = e.closing_t + 120
    entered = e.arrivals
    e.run_until(e.end_t)
    assert e.arrivals == entered + 30  # the manual wave, nobody else
    assert all(a.arrived_t is None for g in late for a in g.members)
    assert e.inside == 0 and e.queued == 0 and e.approaching == 0
    assert failures(e) == []


def test_location_points_only_after_the_perimeter_visit_exists(evening):
    confirmed: dict[str, str] = {}
    for ev in evening.outbox:
        if ev.get("zone_id") == "perimetru":
            if ev["type"] == "zone_enter":
                confirmed[ev["device_id"]] = ev["occurred_at"]
            else:
                confirmed.pop(ev["device_id"])
        elif ev["type"] == "location":
            assert confirmed[ev["device_id"]] <= ev["occurred_at"]


def test_the_arena_sensor_counts_staff_too():
    e = empty(staff_gate=0)
    gate = e.gates[WORLD.gate_index["poarta-arena"]]
    ids = e.command(
        {"cmd": "staff", "action": "add", "role": "securitate", "count": 2, "gate": "poarta-vest"}
    )["ids"]
    e.command({"cmd": "staff", "action": "dispatch", "ids": ids, "zone": "arena"})
    e.advance(1800)
    assert (gate.in_total, gate.out_total, e.zone_staff[e.arena]) == (2, 0, 2)
    e.command({"cmd": "staff", "action": "dispatch", "ids": ids, "gate": "poarta-vest"})
    e.advance(1800)
    assert (gate.in_total, gate.out_total, e.zone_staff[e.arena]) == (2, 2, 0)
    assert failures(e) == []


def test_closing_a_site_gate_closes_the_visits_of_those_sent_round():
    e = empty(emit=True, staff_gate=0)
    e.command({"cmd": "set", "key": "gate_rate", "value": 1})
    e.command({"cmd": "wave", "count": 80, "gate": "poarta-vest", "app_share": 1, "spread_s": 0})
    e.advance(900)  # long enough for phones in the queue to "confirm" the perimeter by GPS error
    e.command({"cmd": "gate", "id": "poarta-vest", "open": False})
    n = len(e.agents)
    away = np.flatnonzero(~e.ONMAP[:n] & e.APP[:n])
    assert len(away) > 40
    assert not e.PER_CONF[away].any() and (e.CONF[away] == -1).all()
    assert failures(e) == []


def test_an_outage_still_running_at_the_end_releases_its_events():
    e = make(people=300, app_share=1.0, emit=True)
    e.run_until(e.end_t - 3600)
    e.command({"cmd": "wave", "count": 60, "at": [300, 376], "app_share": 1, "stay_min": 600})
    e.command({"cmd": "incident", "kind": "network_outage", "duration_s": 7200})
    e.run_until(e.end_t - 1)
    held = len(e.offline_queue)
    assert held > 100 and e.network_down
    sent = len(e.outbox)
    e.run_until(e.end_t)
    assert e.offline_queue == [] and not e.network_down
    assert len(e.outbox) >= sent + held


def test_the_staff_entrance_belongs_to_the_real_sensor_alone():
    """Nobody in the simulation knows about it: no gate, no readings, nobody near it."""
    e = make(emit=True)
    staff_gate = WORLD.map.gate("poarta-personal")
    for hour in ("20:00", "22:00", "00:30", "03:00", "06:30"):
        e.run_until(at(hour))
        idx = np.flatnonzero(e.ONMAP[: len(e.agents)])
        xs, ys = e.positions(idx)
        if len(idx):
            assert np.hypot(xs - staff_gate.position[0], ys - staff_gate.position[1]).min() > 20
    assert "poarta-personal" not in WORLD.gate_index
    assert "senzor-poarta-personal" not in {g.sensor_id for g in WORLD.gates}
    assert "senzor-poarta-personal" not in {r["sensor_id"] for r in e.readings_outbox}
