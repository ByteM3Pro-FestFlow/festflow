"""A real phone that walks the festival on its own: like a visitor, and unseen by the crowd."""

from __future__ import annotations

import json

import numpy as np
import pytest

from festflow_sim.engine import CommandError
from festflow_sim.engine.autowalk import MIN_STOP_S, STOPPED_AT_EXIT, STOPPED_BY_DRAG
from test_engine import at, failures, make

DEVICE = "0b6d1c1e-5a53-4a3e-9c59-000000000001"


def phone(e, device_id: str = DEVICE, where=None) -> int:
    """A real phone's marker, as the server adopts it from the API's list."""
    if where is None:
        p = e.world.perimeter_poly.representative_point()
        where = (p.x, p.y)
    return e.adopt_puppet(device_id, "iPhone 1", *where)


def crowd(e, marker: int) -> str:
    """Everything about the evening except the marker itself."""
    n = len(e.agents)
    others = np.array([i for i in range(n) if i != marker])
    x, y = e.positions(others)
    return json.dumps(
        [
            e.status()["totals"],
            e.ev_counts,
            e.zone_people,
            e.zone_in,
            e.edge_n,
            [(g.in_total, g.out_total, g.joined, len(g.queue)) for g in e.gates],
            np.round(x, 3).tolist(),
            np.round(y, 3).tolist(),
            e.STATE[others].tolist(),
            e.ZONE[others].tolist(),
            e.q_served.tolist(),
            e.q_abandoned.tolist(),
            e.outbox,
            e.readings_outbox,
            repr(e.rng.getstate()),
        ],
        sort_keys=True,
        default=str,
    )


def zone_ids(e, a) -> list[str]:
    return [e.world.zones[v[0]].id for v in a.visits]


@pytest.fixture(scope="module")
def night():
    """`seara-demo` with a phone that likes two artists and walks from the opening on."""
    e = make("seara-demo")
    marker = phone(e)
    favs = [e.perfs[2].artist_id, e.perfs[5].artist_id]
    assert e.autowalk_favorites(marker, favs) == favs
    e.run_until(at("17:10"))
    e.autowalk(marker, True)
    e.problems = []
    e.seen_at = {}  # performance index -> the zones the phone was in while it played
    while e.t < e.end_t:
        e.advance(300)
        e.problems += failures(e)
        for k in (2, 5):
            p = e.perfs[k]
            if p.start_t + 600 <= e.t <= p.end_t - 600:
                e.seen_at.setdefault(k, []).append(int(e.ZONE[marker]))
    e.marker = e.agents[marker]
    return e


def test_the_crowd_does_not_notice_the_phone_walking():
    plain, walking = make(emit=True), make(emit=True)
    for e in (plain, walking):
        marker = phone(e)
        e.run_until(at("17:20"))
    walking.autowalk_favorites(marker, [walking.perfs[1].artist_id, walking.perfs[3].artist_id])
    walking.autowalk(marker, True)
    for e in (plain, walking):
        e.run_until(at("23:00"))
    assert len(walking.agents[marker].visits) >= 3
    assert not plain.agents[marker].visits
    assert crowd(walking, marker) == crowd(plain, marker)
    assert failures(walking) == []


def test_a_phone_with_two_favourites_sees_them_and_walks_the_festival(night):
    a = night.marker
    assert night.problems == []
    assert len(set(zone_ids(night, a))) >= 4
    for k in (2, 5):  # at the favourite's stage for the whole middle of the concert
        assert night.seen_at[k] and set(night.seen_at[k]) == {night.arena}
    info = night.autowalk_info(a)
    assert info["ticket"] and [f["artist_id"] for f in info["favorites"]] == [
        night.perfs[2].artist_id,
        night.perfs[5].artist_id,
    ]
    # It stays to the end, then walks out and stands at the gate.
    assert not info["on"] and info["stopped"] == STOPPED_AT_EXIT
    assert a.visits[-1][2] >= night.closing_t - 1800


def test_every_stop_lasts_long_enough_for_the_real_phone_to_confirm_it(night):
    need = max(MIN_STOP_S, night.s["autowalk_stop_wall_s"] * night.playback_speed)
    stays = [v[2] - v[1] for v in night.marker.visits]
    assert stays and min(stays) >= need


def test_the_minimum_stop_follows_the_playback_speed():
    e = make("seara-demo")
    marker = phone(e)
    e.set_playback_speed(1.0)  # 20 real seconds are 20 simulated ones: the 2 minutes rule
    assert e._aw_min_stop() == MIN_STOP_S
    e.set_playback_speed(180.0)
    assert e._aw_min_stop() == 3600.0
    e.run_until(at("19:00"))
    e.autowalk(marker, True)
    e.run_until(at("23:30"))
    closed = [v[2] - v[1] for v in e.agents[marker].visits if v[2] is not None]
    assert closed and min(closed) >= 3600.0


def test_without_favourites_the_phone_keeps_to_the_free_zones():
    e = make("seara-demo")
    marker = phone(e)
    e.run_until(at("19:00"))
    info = e.autowalk(marker, True)
    assert info["on"] and not info["ticket"] and info["favorites"] == []
    e.run_until(at("01:00"))
    visited = {v[0] for v in e.agents[marker].visits}
    assert len(visited) >= 2
    assert not any(e.world.zones[zi].requires_ticket for zi in visited)


def test_it_walks_on_the_alleys_and_stops_well_inside_the_zone():
    e = make("seara-demo")
    w = e.world
    node = w.zone_entries[0][0]
    marker = phone(e, where=tuple(float(v) for v in w.node_xy[node]))
    a = e.agents[marker]
    e.run_until(at("20:00"))
    e.autowalk(marker, True)
    reach = max(w.node_radius) + 0.5
    fastest = 0.0
    last = e.pos(a)
    stops = []
    while e.t < at("23:30"):
        e.advance(10)
        x, y = e.pos(a)
        fastest = max(fastest, float(np.hypot(x - last[0], y - last[1])) / 10)
        last = (x, y)
        zi = w.zone_at(x, y)
        if zi < 0:
            assert w.snap_to_path(x, y)[2] <= reach, (e.local(), x, y)
        elif e.STATE[marker] == 3 and e.T1[marker] <= e.t:  # standing in the zone
            stops.append(w.boundary_distance(zi, x, y))
    assert 0.5 < fastest < 2.5  # a pedestrian
    assert stops and min(stops) >= 5.0


def test_a_hand_on_the_marker_stops_the_walk_until_asked_again():
    e = make("seara-demo")
    marker = phone(e)
    a = e.agents[marker]
    e.run_until(at("20:00"))
    e.autowalk(marker, True)
    e.advance(900)
    e.command({"cmd": "puppet", "action": "move", "id": marker, "at": [200.0, 200.0]})
    info = e.autowalk_info(a)
    assert not info["on"] and info["stopped"] == STOPPED_BY_DRAG
    there = e.pos(a)
    e.advance(1800)
    assert e.pos(a) == there
    assert e.autowalk(marker, True)["on"]
    e.advance(1800)
    assert e.pos(a) != there
    assert e.autowalk(marker, False)["stopped"]
    assert failures(e) == []


def test_only_a_real_phone_walks_on_its_own():
    e = make()
    puppet = e.command({"cmd": "puppet", "action": "add", "at": [200.0, 200.0]})["id"]
    for agent_id in (puppet, 0, -1, None):
        with pytest.raises(CommandError):
            e.autowalk(agent_id, True)
        with pytest.raises(CommandError):
            e.autowalk_favorites(agent_id, [])
    assert e.autowalk_info(e.agents[puppet]) is None
    marker = phone(e)
    assert e.autowalk_info(e.agents[marker]) == {
        "on": False,
        "stopped": None,
        "favorites": [],
        "ticket": False,
        "stops": 0,
    }


def test_the_walk_depends_only_on_the_device():
    def walk(device_id: str) -> list:
        e = make("seara-demo")
        marker = phone(e, device_id)
        e.run_until(at("19:00"))
        e.autowalk(marker, True)
        e.run_until(at("22:00"))
        return e.agents[marker].history

    assert walk(DEVICE) == walk(DEVICE)
    assert walk(DEVICE) != walk("another-phone")


def test_a_favourite_chosen_during_the_evening_is_not_missed():
    e = make("seara-demo")
    marker = phone(e)
    e.run_until(at("20:00"))
    e.autowalk(marker, True)
    e.run_until(at("21:00"))
    nav = next(p for p in e.perfs if p.artist_id == "nav")  # 21:10 to 22:25
    assert e.autowalk_favorites(marker, ["nav", "nobody-on-the-bill"]) == ["nav"]
    assert e.FLAGS[marker] & 1  # shown as a ticket holder from now on
    e.run_until(nav.end_t - 900)
    assert e.ZONE[marker] == e.arena
    assert e.autowalk_favorites(marker, []) == []
    assert not e.FLAGS[marker] & 1


def test_a_phone_the_api_no_longer_lists_stops_walking():
    e = make("seara-demo")
    marker = phone(e)
    e.run_until(at("20:00"))
    e.autowalk(marker, True)
    e.advance(600)
    e.drop_puppet(marker)
    assert marker not in e.autowalks
    e.advance(3600)
    assert failures(e) == []
