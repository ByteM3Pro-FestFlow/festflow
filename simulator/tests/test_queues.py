"""The queue sensors: one at every stand, a layer over the evening that must never change it."""

from __future__ import annotations

import numpy as np
import pytest

from festflow_sim.engine import CommandError
from festflow_sim.engine.queues import KINDS, QUEUE_INTERVAL_S
from test_engine import at, digest, failures, make


def figures(e) -> list:
    return [
        e.q_len.tolist(),
        e.q_arrivals.tolist(),
        e.q_served.tolist(),
        e.q_abandoned.tolist(),
        e.q_max_wait.tolist(),
    ]


def busiest(e, category: str) -> int:
    """The stand of a kind with the most people around it."""
    members = [i for i, poi in enumerate(e.stands) if poi.category == category]
    return max(members, key=lambda i: e.q_arrivals[i])


@pytest.fixture(scope="module")
def night():
    e = make("seara-demo")
    e.run_until(at("23:30"))
    return e


def test_there_is_a_sensor_at_every_stand_people_queue_at():
    e = make()
    expected = [p.id for p in e.world.map.pois if p.category in KINDS]
    assert len(expected) > 100
    hello = e.hello()["map"]["queue_sensors"]
    assert [s["poi_id"] for s in hello] == expected
    assert all(s["id"] == f"senzor-{s['poi_id']}" for s in hello)
    assert {s["mode"] for s in hello} == {"queue", "interest"}
    status = e.status()["sensors"]
    assert status["queue_sensors"] == len(hello) == len(status["rows"])
    assert status["sensors"] == status["queue_sensors"] + status["gate_sensors"]
    # Every kind of the configuration has its sensors on the demo map, none is left out.
    assert [k["id"] for k in status["kinds"]] == list(KINDS)
    assert sum(k["sensors"] for k in status["kinds"]) == len(hello)
    assert {s["category"] for s in hello} == set(KINDS)


def test_queues_form_where_the_crowd_is(night):
    status = night.status()["sensors"]
    assert status["queue"] > 0 and status["served"] > 1000
    assert status["longest"]["wait_s"] > 120
    # Totals are the sums of the rows, and of the kinds.
    rows = np.array(status["rows"])
    assert status["queue"] == rows[:, 0].sum() == sum(k["queue"] for k in status["kinds"])
    assert status["served"] == rows[:, 2].sum() == sum(k["served"] for k in status["kinds"])
    assert status["abandoned"] == rows[:, 4].sum()
    # The wait is the line, served `servers` at a time.
    for i, row in enumerate(status["rows"]):
        service = KINDS[night.stands[i].category]["service_s"]
        assert row[1] == round(row[0] * service / row[6])
    assert failures(night) == []


def test_everyone_who_came_is_accounted_for_and_the_lines_empty_at_the_end():
    e = make()
    for hhmm in ("19:00", "21:00", "23:00", "02:00", "06:30"):
        e.run_until(at(hhmm))
        ok, detail = e.queues_consistent()
        assert ok, detail
    assert int(e.q_len.sum()) == 0
    assert int(e.q_arrivals.sum()) == int(e.q_served.sum()) + int(e.q_abandoned.sum()) > 0
    assert failures(e) == []


def test_the_queues_do_not_change_the_evening():
    with_queues, without = make(), make(queue_demand=0.0)
    for e in (with_queues, without):
        e.run_until(at("23:00"))
    assert int(with_queues.q_arrivals.sum()) > 0
    assert int(without.q_arrivals.sum()) == 0
    assert digest(with_queues) == digest(without)


def test_same_seed_same_queues_whatever_the_playback_steps():
    once, stepped = make(), make()
    once.run_until(at("22:00"))
    t = 0.0
    while t < at("22:00"):
        t = min(at("22:00"), t + 7.3)
        stepped.run_until(t)
    assert figures(once) == figures(stepped)
    assert figures(make(seed=99)) != figures(once)


def test_closing_a_stand_sends_its_line_away_and_more_servers_shorten_the_wait():
    e = make("seara-demo")
    e.run_until(at("23:00"))
    i = busiest(e, "drink")
    sensor = f"senzor-{e.stands[i].id}"

    e.command({"cmd": "stand", "id": sensor, "servers": 1})
    e.run_until(e.t + 1800)
    slow = int(e.q_len[i])
    assert slow > 0
    e.command({"cmd": "stand", "id": sensor, "servers": 12})
    e.run_until(e.t + 1800)
    assert int(e.q_len[i]) < slow

    e.command({"cmd": "stand", "id": sensor, "servers": 1})
    e.run_until(e.t + 900)
    waiting, arrivals = int(e.q_len[i]), int(e.q_arrivals[i])
    assert waiting > 0
    result = e.command({"cmd": "stand", "id": sensor, "open": False})
    assert result == {"id": sensor, "open": False, "servers": 1}
    abandoned = int(e.q_abandoned[i])
    e.run_until(e.t + 4 * QUEUE_INTERVAL_S)
    assert int(e.q_len[i]) == 0
    assert int(e.q_abandoned[i]) == abandoned + waiting
    assert int(e.q_arrivals[i]) == arrivals  # nobody comes to a closed stand
    assert e.status()["sensors"]["rows"][i][7] == 0
    assert failures(e) == []


def test_a_shop_gets_visitors_serves_them_and_loses_some_when_the_wait_is_long():
    e = make("seara-demo", queue_demand=3.0)
    e.run_until(at("22:00"))
    shops = [i for i, poi in enumerate(e.stands) if poi.category == "shop"]
    assert len(shops) == sum(p.category == "shop" for p in e.world.map.pois) > 0
    kind = next(k for k in e.status()["sensors"]["kinds"] if k["id"] == "shop")
    assert (kind["label"], kind["mode"], kind["sensors"]) == ("Magazine", "queue", len(shops))
    assert kind["served"] == int(e.q_served[shops].sum()) > 100
    hello = e.hello()["map"]["queue_sensors"]
    assert all(hello[i]["mode"] == "queue" and hello[i]["service_s"] == 60.0 for i in shops)

    # With its two sellers the busiest shop keeps up; with one, before the headliner,
    # the wait passes the patience and people walk away.
    i = busiest(e, "shop")
    assert int(e.q_served[i]) > 0 and int(e.q_abandoned[i]) == 0
    e.command({"cmd": "stand", "id": f"senzor-{e.stands[i].id}", "servers": 1})
    e.run_until(e.t + 3600)
    assert float(e.q_max_wait[i]) > KINDS["shop"]["patience_s"]
    assert int(e.q_abandoned[i]) > 0
    row = e.status()["sensors"]["rows"][i]
    assert row[1] == round(row[0] * KINDS["shop"]["service_s"] / 1)
    assert int(e.q_arrivals[i]) == int(e.q_served[i]) + int(e.q_abandoned[i]) + int(e.q_len[i])
    assert failures(e) == []


def test_a_closed_zone_closes_its_stands():
    e = make("seara-demo")
    e.run_until(at("22:00"))
    arena = e.world.zone_index["arena"]
    inside = [i for i in range(len(e.stands)) if e.q_zone[i] == arena]
    assert inside
    e.command({"cmd": "zone", "id": "arena", "closed": True})
    e.run_until(e.t + 2 * QUEUE_INTERVAL_S)
    before = e.q_arrivals[inside].copy()
    e.run_until(e.t + 1800)
    assert (e.q_arrivals[inside] == before).all()
    assert int(e.q_len[inside].sum()) == 0
    assert all(e.status()["sensors"]["rows"][i][7] == 0 for i in inside)


def test_a_refused_stand_command_changes_nothing():
    e = make()
    sensor = f"senzor-{e.stands[0].id}"
    for bad in (
        {"cmd": "stand", "id": "senzor-nu-exista", "open": False},
        {"cmd": "stand", "id": e.stands[0].id, "open": False},
        {"cmd": "stand", "id": sensor},
        {"cmd": "stand", "id": sensor, "open": False, "servers": 0},
        {"cmd": "stand", "id": sensor, "open": "nu"},
        {"cmd": "stand", "id": sensor, "servers": True},
    ):
        with pytest.raises(CommandError):
            e.command(bad)
    assert bool(e.q_open[0]) and int(e.q_servers[0]) == KINDS[e.stands[0].category]["servers"]
