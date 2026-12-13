"""The automatic dispatcher and the challenges: needs, decisions, outcomes."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import pickle
import random
import re

import pytest

from festflow_sim.engine import CommandError
from festflow_sim.engine.core import APPROACH, GONE, STAFF
from festflow_sim.engine.dispatch import CHALLENGE_SPECS, DISPATCH_INTERVAL_S
from test_engine import WORLD, at, digest, empty, failures, make


def field(e, cid: int) -> dict:
    return next(c for c in e.challenges_status() if c["id"] == cid)


def run_challenge(e, command: dict, seconds: float = 3600.0) -> dict:
    """Start a challenge and follow it to its end; returns its last reported state."""
    cid = e.command({"cmd": "challenge", **command})["challenge_id"]
    last = field(e, cid)
    end = e.t + seconds
    while e.t < end and last["state"] not in ("resolved", "failed"):
        e.advance(DISPATCH_INTERVAL_S)
        assert failures(e) == []
        last = field(e, cid)
    return last


def staff(e, role: str | None = None) -> list:
    return [a for a in e.staff_list if role in (None, a.role)]


def park(e, count: int, zone_id: str) -> int:
    """Put a crowd in a zone and keep it there (directed by hand), for a steady need."""
    point = WORLD.zone_polys[WORLD.zone_index[zone_id]].representative_point()
    wave = e.command({"cmd": "wave", "count": count, "at": [point.x, point.y]})["wave_id"]
    e.command({"cmd": "direct", "target": {"wave": wave}, "action": "goto", "zone": zone_id})
    return wave


def sandbox(dispatcher: bool, **overrides):
    """An empty site with a small crew: two at each gate, eight on patrol, two medics."""
    settings = {"staff_gate": 2, "staff_security": 8, "staff_medical": 2, **overrides}
    e = empty(dispatcher=dispatcher, **settings)
    e.advance(300)
    return e


# ---------------------------------------------------------------------- protocol


def test_protocol_shapes():
    e = sandbox(True)
    hello = e.hello()
    assert hello["challenges"] == CHALLENGE_SPECS
    kinds = {c["kind"] for c in hello["challenges"]}
    assert kinds == {"medical", "security", "gate_surge", "crowd", "staff_shortage", "gate_failure"}
    for spec in hello["challenges"]:
        assert {"kind", "label", "description", "fields"} <= set(spec)
        for f in spec["fields"]:
            assert f["type"] in ("number", "bool", "select", "zone", "gate", "place")
            assert {"key", "label", "type"} <= set(f)
    setting = next(s for s in hello["settings"] if s["key"] == "dispatcher")
    assert (setting["type"], setting["live"], setting["value"], setting["group"]) == (
        "bool",
        True,
        True,
        "Dispecer",
    )

    e.command({"cmd": "challenge", "kind": "medical", "zone": "beraria", "severity": 2})
    park(e, 1300, "muzeul-planetelor")
    e.advance(60)
    status = e.status()
    staffing = status["staffing"]
    assert set(staffing) == {"auto", "staff", "free", "orders", "needs", "decisions", "score"}
    assert set(staffing["free"]) == {"poarta", "securitate", "medical"} and staffing["orders"] == []
    assert staffing["auto"] is True and len(staffing["staff"]) == 16
    for row in staffing["staff"]:
        assert set(row) == {
            "id",
            "role",
            "label",
            "state",
            "pinned",
            "order",
            "post",
            "task",
            "need_id",
            "challenge_id",
            "eta_s",
        }
        assert row["state"] in ("post", "moving", "patrol", "responding", "working")
        assert row["post"]["kind"] in ("gate", "zone", "point", "patrol")
        assert ("id" in row["post"]) == (row["post"]["kind"] in ("gate", "zone"))
        assert ("at" in row["post"]) == (row["post"]["kind"] != "patrol")
        if row["post"]["kind"] == "gate":
            gate = WORLD.gates[WORLD.gate_index[row["post"]["id"]]]
            assert row["post"]["at"] == [gate.x, gate.y]
        assert (row["challenge_id"] is not None) == (row["state"] in ("responding", "working"))
    assert staffing["needs"], "a crowd in the museum and three gates need people"
    for need in staffing["needs"]:
        assert set(need) == {
            "id",
            "kind",
            "ref",
            "label",
            "required",
            "present",
            "en_route",
            "shortfall",
            "severity",
            "since_t",
            "detail",
            "x",
            "y",
        }
        assert 0 <= need["x"] <= WORLD.map.width_m and 0 <= need["y"] <= WORLD.map.height_m
        assert need["kind"] in ("gate", "zone", "path", "medical", "security")
        assert need["shortfall"] == max(0, need["required"] - need["present"] - need["en_route"])
        assert 0 <= need["severity"] <= 1
    keeper = next(r for r in staffing["staff"] if r["post"].get("id") == "poarta-est")
    assert keeper["task"] == "La post: Acces rapid Est" and keeper["state"] == "post"
    severities = [n["severity"] for n in staffing["needs"]]
    assert severities == sorted(severities, reverse=True)
    assert staffing["decisions"] and set(staffing["decisions"][-1]) == {
        "seq",
        "t",
        "text",
        "staff_ids",
        "need_id",
    }
    assert {
        "coverage",
        "needs_open",
        "challenges_open",
        "challenges_resolved",
        "challenges_failed",
        "avg_response_s",
        "max_gate_wait_s",
        "uncovered_staff_minutes",
    } <= set(staffing["score"])
    challenge = status["challenges"][0]
    assert {
        "id",
        "kind",
        "label",
        "state",
        "x",
        "y",
        "zone_id",
        "started_t",
        "deadline_t",
        "required",
        "present",
        "responders",
        "response_s",
        "resolved_t",
        "progress",
        "text",
    } <= set(challenge)
    assert challenge["state"] in ("open", "responding", "working", "resolved", "failed")
    json.dumps(status)
    assert any(entry["kind"] == "dispatcher" for entry in e.log_entries)
    assert any(entry["kind"] == "challenge" for entry in e.log_entries)
    medic = next(a for a in staff(e, "medical") if a.challenge is not None)
    data = e.inspect({"agent": medic.id})
    assert data["challenge_id"] == challenge["id"] and data["need_id"] == "challenge:1"
    assert data["pinned"] is False and data["shift"]["posts"]
    assert data["staff_state"] in ("responding", "working")
    series = e.series(["coverage", "needs_open", "staff_shortfall"])["data"]
    assert len(series["coverage"]) == int(e.t // 60)


# ---------------------------------------------------------------------- challenges


@pytest.mark.parametrize(
    "command",
    [
        {"kind": "medical", "zone": "beraria", "severity": 2},
        {"kind": "medical", "at": [300, 376], "severity": 1},
        {"kind": "medical", "gate": "poarta-est", "severity": 1},
        {"kind": "security", "zone": "food-corner", "guards": 3},
        {"kind": "security", "at": [482, 175], "guards": 2},
    ],
)
def test_an_incident_is_resolved_with_the_dispatcher_and_lost_without(command):
    on = run_challenge(sandbox(True), command)
    assert on["state"] == "resolved" and on["progress"] == 1.0
    assert 0 <= on["response_s"] <= 360
    assert len(on["responders"]) == on["required"]
    off = run_challenge(sandbox(False), command)
    assert off["state"] == "failed" and off["response_s"] is None and off["responders"] == []
    assert off["resolved_t"] == off["deadline_t"]


def test_responders_go_back_where_they_came_from():
    e = sandbox(True)
    medics = staff(e, "medical")
    homes = {a.id: a.post for a in medics}
    result = run_challenge(e, {"kind": "medical", "zone": "beraria", "severity": 2})
    assert result["state"] == "resolved"
    assert all(a.challenge is None and a.need is None for a in medics)
    e.advance(900)
    for a in medics:
        assert a.post == homes[a.id] and a.at_post and e._staff_state(a) == "post"
        assert len(a.shift) == 2  # out, and back
    score = e.staffing_status()["score"]
    assert score["challenges_resolved"] == 1 and score["avg_response_s"] == result["response_s"]


def test_more_hands_finish_sooner_and_one_medic_alone_still_gets_there():
    def duration(medics: int) -> float:
        e = sandbox(True, staff_medical=medics)
        done = run_challenge(e, {"kind": "medical", "zone": "arena", "severity": 3}, 7200)
        assert done["state"] == "resolved"
        return done["resolved_t"] - done["started_t"]

    assert duration(1) > duration(3) + 600


def test_an_answer_sent_by_hand_counts_and_stays_pinned():
    e = sandbox(False)
    medic = staff(e, "medical")[0]
    cid = e.command({"cmd": "challenge", "kind": "medical", "zone": "food-corner"})["challenge_id"]
    e.command({"cmd": "staff", "action": "dispatch", "ids": [medic.id], "zone": "food-corner"})
    assert medic.pinned
    for _ in range(40):
        e.advance(30)
        if field(e, cid)["state"] in ("resolved", "failed"):
            break
    done = field(e, cid)
    assert done["state"] == "resolved" and done["responders"] == [medic.id]
    assert medic.post == ("zone", WORLD.zone_index["food-corner"]) and medic.at_post
    assert failures(e) == []


def test_gate_surge_dispatcher_keeps_the_wait_down():
    results = {}
    for dispatcher in (False, True):
        e = sandbox(dispatcher, staff_gate=1)
        gate = e.gates[WORLD.gate_index["poarta-vest"]]
        cid = e.command(
            {
                "cmd": "challenge",
                "kind": "gate_surge",
                "gate": "poarta-vest",
                "count": 1500,
                "spread_s": 300,
            }
        )["challenge_id"]
        start, cleared, peak_staff, last = e.t, None, 0, None
        while e.t < start + 3600 and (
            last is None or last["state"] in ("open", "responding", "working")
        ):
            e.advance(30)
            last = field(e, cid)
            peak_staff = max(peak_staff, gate.staff)
            if cleared is None and e.t > start + 300 and not gate.queue:
                cleared = e.t - start
        results[dispatcher] = (
            last,
            cleared or 3600.0,
            peak_staff,
            e.staffing_status()["score"]["max_gate_wait_s"],
        )
        assert failures(e) == []
    off, on = results[False], results[True]
    assert off[0]["state"] == "failed" and on[0]["state"] == "resolved"
    assert on[0]["response_s"] <= 240 and off[0]["response_s"] is None
    assert on[1] <= 0.6 * off[1]  # the queue is gone in little more than half the time
    assert on[3] <= 0.5 * off[3] and off[3] > 600  # and the longest wait is halved
    assert on[2] >= 6 and off[2] == 1


def test_a_surge_announced_ahead_is_judged_only_once_it_arrives():
    """A train 20 minutes away: nothing is won or lost before the people reach the gate,
    and a queue that came and went before them is not theirs."""
    e = sandbox(True, staff_gate=0, disp_gate_min=0)
    gate = e.gates[WORLD.gate_index["poarta-vest"]]
    t0, lead = e.t, 1200.0
    cid = e.command(
        {
            "cmd": "challenge",
            "kind": "gate_surge",
            "gate": "poarta-vest",
            "count": 600,
            "spread_s": 300,
            "lead_s": lead,
        }
    )["challenge_id"]
    ch = e.challenges[cid]
    assert ch.deadline_t == t0 + lead + 300 + 1800
    # Someone else's long queue, gone before the wave arrives, with nobody to help.
    e.command({"cmd": "set", "key": "dispatcher", "value": False})
    e.command({"cmd": "wave", "count": 700, "gate": "poarta-vest", "spread_s": 0})
    e.advance(120)
    assert len(gate.queue) / e._rate_per_min(gate) * 60 > e.s["disp_fail_wait_s"]
    while e.t < t0 + lead - 30:
        e.advance(DISPATCH_INTERVAL_S)
        last = field(e, cid)
        assert last["state"] in ("open", "responding", "working") and last["progress"] == 0
        assert ch.extra.get("max_wait", 0.0) == 0.0
        assert last["text"].startswith(f"sosesc de la {e.local(t0 + lead)}; au intrat 0 din 600")
        assert failures(e) == []
    assert not gate.queue
    e.command({"cmd": "set", "key": "dispatcher", "value": True})
    last = run_challenge_to_end(e, cid)
    assert last["state"] == "resolved" and last["progress"] == 1.0
    assert all(a.arrived_t >= t0 + lead for a in ch.extra["members"])


def run_challenge_to_end(e, cid: int, seconds: float = 7200.0) -> dict:
    last = field(e, cid)
    end = e.t + seconds
    while e.t < end and last["state"] not in ("resolved", "failed"):
        e.advance(DISPATCH_INTERVAL_S)
        assert failures(e) == []
        last = field(e, cid)
    return last


def test_the_forecast_sees_a_surge_announced_ahead_only_in_its_last_five_minutes():
    e = sandbox(True, staff_gate=1)
    gi = WORLD.gate_index["poarta-vest"]
    t0 = e.t
    e.command(
        {
            "cmd": "challenge",
            "kind": "gate_surge",
            "gate": "poarta-vest",
            "count": 1500,
            "spread_s": 300,
            "lead_s": 1200,
        }
    )
    floor = int(e.s["disp_gate_min"])
    e.run_until(t0 + 600)
    need = e.needs["gate:poarta-vest"]
    assert e._arrival_forecast()[gi] == 0
    assert need.required == floor and not need.label.startswith("Val așteptat")
    assert "așteptate 0/min" in need.detail
    e.run_until(t0 + 1200)
    need = e.needs["gate:poarta-vest"]
    assert e._arrival_forecast()[gi] > 0
    assert need.required > floor and need.label == "Val așteptat la Acces rapid Vest"
    assert failures(e) == []


# `seara-provocari` (a `gate_surge` at 19:30, without `lead_s`) played to 21:00, measured
# on the code before `lead_s` existed (feat/simulator at 10e1266) with
# `e = make("seara-provocari"); e.run_until(at("21:00")); digest(e), e.ev_counts`.
PROVOCARI_21H_DIGEST = "a7fe4bd9f37422f65b56bb818413dbb6eec6ec215417c09ea356fbf096ab2861"
PROVOCARI_21H_EV_COUNTS = {
    "zone_enter": 6979,
    "zone_exit": 4967,
    "location": 78755,
    "approach": 2820,
    "sensor_readings": 288,
}


def test_a_surge_without_lead_is_the_surge_of_before():
    # Without the approach zones, which only add `approach` events (3,937 instead of 2,820
    # by 21:00) and change nothing else: tests/test_approach_zones.py.
    e = make("seara-provocari", approach_zones=False)
    e.run_until(at("21:00"))
    assert digest(e) == PROVOCARI_21H_DIGEST
    assert e.ev_counts == PROVOCARI_21H_EV_COUNTS
    # An explicit zero, as the page sends it from the form's default, is the same surge.
    a, b = sandbox(True), sandbox(True)
    surge = {"cmd": "challenge", "kind": "gate_surge", "gate": "poarta-est", "count": 300}
    a.command(surge)
    b.command({**surge, "lead_s": 0})
    a.advance(1800)
    b.advance(1800)
    assert digest(a) == digest(b) and a.challenges_status() == b.challenges_status()


def test_crowd_gets_its_guards_only_with_the_dispatcher():
    command = {"kind": "crowd", "zone": "muzeul-planetelor", "count": 1500}
    on_engine = sandbox(True)
    on = run_challenge(on_engine, command)
    museum = WORLD.zone_index["muzeul-planetelor"]
    assert on["state"] == "resolved" and on["present"] >= on["required"] == 3
    assert on_engine.zone_staff[museum] == 3 and on_engine.zone_people[museum] > 1400
    off = run_challenge(sandbox(False), command)
    assert off["state"] == "failed" and off["present"] == 0 and off["required"] == 3


def test_staff_shortage_is_absorbed_or_shown_as_a_gap():
    e = sandbox(True)
    before = len(e.staff_list)
    done = run_challenge(e, {"kind": "staff_shortage", "share": 0.25})
    assert len(e.staff_list) == before - 4 and done["state"] == "resolved"
    assert sum(1 for a in e.agents if a.kind == STAFF and a.state == GONE) == 4

    # Take every gate keeper away with the dispatcher off: the gates stay uncovered.
    e = sandbox(False)
    done = run_challenge(e, {"kind": "staff_shortage", "share": 1, "role": "poarta"})
    assert done["state"] == "failed" and staff(e, "poarta") == []
    assert e.staffing_status()["score"]["staff_shortfall"] == 3
    # With it on, security people take the gates.
    e = sandbox(True)
    done = run_challenge(e, {"kind": "staff_shortage", "share": 1, "role": "poarta"})
    assert done["state"] == "resolved"
    assert all(gate.staff == 1 for gate in e.gates)


def test_staff_shortage_degrades_the_score():
    def after_an_hour(shortage: bool) -> dict:
        e = sandbox(True)
        park(e, 3000, "muzeul-planetelor")  # five guards needed, eight on security
        e.advance(900)
        if shortage:
            e.command(
                {"cmd": "challenge", "kind": "staff_shortage", "share": 1, "role": "securitate"}
            )
        before = e.staffing_status()["score"]["uncovered_staff_minutes"]
        e.advance(3600)
        assert failures(e) == []
        score = e.staffing_status()["score"]
        score["grew"] = score["uncovered_staff_minutes"] - before
        return score

    full, short = after_an_hour(False), after_an_hour(True)
    assert full["coverage"] == 1.0 and full["grew"] == 0
    # Every guard left; three gate keepers can step in, so two places stay empty.
    assert short["staff_shortfall"] == 2 and short["coverage"] == pytest.approx(6 / 8)
    assert short["grew"] == pytest.approx(2 * 60, abs=25)
    assert short["challenges_failed"] == 1


def test_gate_failure_closes_the_gate_for_its_duration_and_can_be_cleared():
    e = sandbox(True)
    east = e.gates[WORLD.gate_index["poarta-est"]]
    cid = e.command(
        {"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-est", "duration_s": 600}
    )["challenge_id"]
    assert not east.open and field(e, cid)["state"] == "working"
    with pytest.raises(CommandError):
        e.command({"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-est"})
    e.advance(599)
    assert not east.open
    e.advance(2)
    done = field(e, cid)
    assert east.open and done["state"] == "resolved" and done["resolved_t"] == 900.0

    cid = e.command(
        {"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-vest", "duration_s": 3600}
    )["challenge_id"]
    e.advance(120)
    counted = e.staffing_status()["score"]
    e.command({"cmd": "challenge_clear", "id": cid})
    assert e.gates[WORLD.gate_index["poarta-vest"]].open
    cleared = field(e, cid)
    assert (cleared["state"], cleared["text"]) == ("resolved", "închisă de operator")
    score = e.staffing_status()["score"]  # closed by hand: not an outcome, so not scored
    assert score["challenges_resolved"] == counted["challenges_resolved"] == 1
    assert score["avg_response_s"] == counted["avg_response_s"]
    assert (score["challenges_cleared"], score["challenges_open"]) == (1, 0)
    with pytest.raises(CommandError):
        e.command({"cmd": "challenge_clear", "id": cid})
    e.advance(7200)  # the old end-of-failure event must not touch the gate again
    assert e.gates[WORLD.gate_index["poarta-vest"]].open and failures(e) == []


def test_staff_of_a_failed_gate_help_the_other_one():
    e = sandbox(True, staff_gate=3)
    west, east = (e.gates[WORLD.gate_index[k]] for k in ("poarta-vest", "poarta-est"))
    e.command(
        {"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-est", "duration_s": 3600}
    )
    e.command({"cmd": "wave", "count": 3000, "gate": "poarta-vest", "spread_s": 600})
    fewest_east, most_west = 3, 3
    for _ in range(40):
        e.advance(30)
        fewest_east, most_west = min(fewest_east, east.staff), max(most_west, west.staff)
        assert failures(e) == []
    assert fewest_east == 0  # a closed gate needs nobody: its keepers went to help
    assert most_west >= 10
    e.advance(3600 + 1800)  # the gate is open again and everyone is back home
    assert (west.staff, east.staff) == (3, 3) and failures(e) == []
    assert all(a.post == a.home and a.at_post for a in staff(e, "poarta"))


def test_ended_challenges_stay_ten_minutes_then_disappear():
    e = sandbox(True)
    done = run_challenge(e, {"kind": "medical", "zone": "arena"})
    e.run_until(done["resolved_t"] + 570)
    assert [c["id"] for c in e.challenges_status()] == [done["id"]]
    e.advance(60)
    assert e.challenges_status() == []
    assert e.staffing_status()["score"]["challenges_resolved"] == 1


def test_scripted_challenges_run_from_a_scenario():
    e = make("seara-provocari")
    assert e.s["dispatcher"] is True
    seen: dict[int, dict] = {}
    while e.t < e.end_t:
        e.advance(120)
        seen.update({c["id"]: c for c in e.challenges_status()})
        assert failures(e) == []
    assert [c["kind"] for c in seen.values()] == [
        "gate_surge",
        "medical",
        "crowd",
        "staff_shortage",
        "security",
        "gate_failure",
        "medical",
    ]
    assert all(c["state"] == "resolved" for c in seen.values())
    score = e.staffing_status()["score"]
    assert (score["challenges_resolved"], score["challenges_failed"]) == (7, 0)
    assert e.inside == 0


def test_bad_challenges_are_refused_without_side_effects():
    e = sandbox(True)
    before = digest(e)
    for bad in (
        {"kind": "meteor"},
        {"kind": "medical"},
        {"kind": "medical", "zone": "nope"},
        {"kind": "medical", "zone": "arena", "severity": 9},
        {"kind": "medical", "at": [9000, 9000]},
        {"kind": "security", "zone": "arena", "guards": 0},
        {"kind": "gate_surge", "gate": "poarta-arena"},
        {"kind": "gate_surge", "gate": "poarta-vest", "count": 3},
        {"kind": "gate_surge", "gate": ["poarta-vest"]},
        {"kind": "gate_surge", "gate": "poarta-vest", "lead_s": 3601},
        {"kind": "gate_surge", "gate": "poarta-vest", "lead_s": -60},
        {"kind": "gate_surge", "gate": "poarta-vest", "lead_s": "1200"},
        {"kind": "crowd", "zone": "arena", "count": 999999},
        {"kind": "crowd"},
        {"kind": "staff_shortage", "share": 7},
        {"kind": "staff_shortage", "role": "dj"},
        {"kind": "staff_shortage", "role": ["poarta"]},
        {"kind": "gate_failure", "gate": "x"},
        {"kind": "gate_failure", "gate": "poarta-est", "duration_s": 1},
    ):
        with pytest.raises(CommandError):
            e.command({"cmd": "challenge", **bad})
    for bad_id in (99, "1", [1], True, None):
        with pytest.raises(CommandError):
            e.command({"cmd": "challenge_clear", "id": bad_id})
    assert digest(e) == before and e.challenges == {} and e.waves == {}
    assert len(e.staff_list) == 16


# ---------------------------------------------------------------------- the dispatcher


def test_needs_and_score_are_computed_even_with_the_dispatcher_off():
    e = empty(staff_gate=0, staff_security=0, staff_medical=0)
    park(e, 1300, "muzeul-planetelor")
    e.advance(60)
    staffing = e.staffing_status()
    needs = {n["id"]: n for n in staffing["needs"]}
    assert needs["zone:muzeul-planetelor"]["required"] == 3  # 1300 people, one guard per 600
    assert {k for k in needs if k.startswith("gate:")} == {
        "gate:poarta-vest",
        "gate:poarta-est",
        "gate:poarta-arena",
    }
    score = staffing["score"]
    assert (score["coverage"], score["needs_open"], score["staff_shortfall"]) == (0.0, 4, 6)
    assert staffing["auto"] is False and staffing["decisions"] == []

    ids = e.command(
        {
            "cmd": "staff",
            "action": "add",
            "role": "securitate",
            "count": 2,
            "zone": "muzeul-planetelor",
        }
    )["ids"]
    assert len(ids) == 2
    minutes_before = score["uncovered_staff_minutes"]
    e.advance(600)
    score = e.staffing_status()["score"]
    assert score["coverage"] == pytest.approx(2 / 6, abs=1e-3) and score["staff_shortfall"] == 4
    assert score["uncovered_staff_minutes"] == pytest.approx(minutes_before + 4 * 10)
    assert score["moves"] == 0


def test_nobody_ping_pongs_in_a_steady_state():
    e = sandbox(True)
    park(e, 1500, "muzeul-planetelor")
    park(e, 900, "scena-centrala")
    e.advance(900)
    settled = e.staffing_status()["score"]["moves"]
    posts = {a.id: a.post for a in e.staff_list}
    e.advance(4 * 3600)
    assert e.staffing_status()["score"]["moves"] == settled  # four hours, nobody moved
    assert {a.id: a.post for a in e.staff_list} == posts
    assert e.staffing_status()["score"]["coverage"] == 1.0
    assert max(len(a.shift) for a in e.staff_list) <= 1


def test_moves_stay_bounded_over_a_whole_evening():
    e = make("seara-demo", dispatcher=True)
    while e.t < e.end_t:
        e.advance(600)
        assert failures(e) == []
    moves = [len(a.shift) for a in e.staff_list]
    assert 10 < sum(moves) < 80 and max(moves) <= 10
    hours = e.end_t / 3600
    assert sum(moves) / len(e.staff_list) / hours < 0.5  # under one move every two hours
    without = make("seara-demo")
    without.run_until(without.end_t)
    assert (
        e.staffing_status()["score"]["uncovered_staff_minutes"]
        < 0.1 * without.staffing_status()["score"]["uncovered_staff_minutes"]
    )


def test_minimum_stay_and_hysteresis_hold_people_in_place():
    e = sandbox(True, disp_min_stay_s=1800)
    park(e, 700, "muzeul-planetelor")
    e.advance(600)
    museum = WORLD.zone_index["muzeul-planetelor"]
    guards = [a for a in e.staff_list if a.post == ("zone", museum)]
    assert len(guards) == 2
    e.command({"cmd": "direct", "target": {"all": True}, "action": "leave"})
    e.advance(900)  # the crowd has left, but the minimum stay has not passed
    assert e.zone_people[museum] < 50
    assert all(a.post == ("zone", museum) for a in guards)
    e.advance(1200)
    assert all(a.post is None for a in guards)  # back on patrol


def test_a_post_is_never_stripped_below_its_own_need():
    e = sandbox(True, staff_security=0, staff_gate=2)
    park(e, 2500, "muzeul-planetelor")
    for _ in range(60):
        e.advance(60)
        # Gate keepers may help in the zone, but every open gate keeps its minimum.
        assert all(
            gate.staff
            + sum(1 for a in e.staff_list if a.post == ("gate", gate.info.index) and not a.at_post)
            >= 1
            for gate in e.gates
        )
    museum = WORLD.zone_index["muzeul-planetelor"]
    assert e.zone_staff[museum] == 3  # one spare keeper from each gate
    assert e.staffing_status()["score"]["staff_shortfall"] == 2


def test_medics_only_answer_medical_needs():
    e = sandbox(True, staff_security=0, staff_gate=0)
    park(e, 2000, "muzeul-planetelor")
    e.command({"cmd": "challenge", "kind": "security", "zone": "arena", "guards": 2})
    e.advance(1800)
    assert all(a.post == a.home for a in staff(e, "medical"))
    assert e.staffing_status()["score"]["moves"] == 0


def test_an_emergency_may_borrow_from_a_lesser_cover():
    e = sandbox(True, staff_security=3)
    park(e, 1500, "muzeul-planetelor")
    e.advance(900)
    museum = WORLD.zone_index["muzeul-planetelor"]
    assert e.zone_staff[museum] == 3  # everyone on security is covering the crowd
    done = run_challenge(e, {"kind": "security", "zone": "beraria", "guards": 2})
    assert done["state"] == "resolved"
    e.advance(1200)
    assert e.zone_staff[museum] == 3  # and they came back


def test_pinned_staff_are_left_alone_until_released():
    e = sandbox(True, staff_gate=0, disp_gate_min=0)
    guards = staff(e, "securitate")
    pinned = guards[:6]
    e.command(
        {"cmd": "staff", "action": "dispatch", "ids": [a.id for a in pinned], "at": [482, 120]}
    )
    posts = {a.id: a.post for a in pinned}
    park(e, 3000, "muzeul-planetelor")
    e.command({"cmd": "challenge", "kind": "security", "zone": "arena", "guards": 4})
    e.advance(3600)
    assert all(a.pinned and a.post == posts[a.id] and a.at_post for a in pinned)
    assert all(row["pinned"] == (row["id"] in posts) for row in e.staffing_status()["staff"])
    museum = WORLD.zone_index["muzeul-planetelor"]
    assert e.zone_staff[museum] <= 2 and e.staffing_status()["score"]["staff_shortfall"] > 0

    e.command({"cmd": "staff", "action": "release", "ids": [a.id for a in pinned]})
    assert not any(a.pinned for a in pinned)
    e.advance(1200)
    assert e.zone_staff[museum] == 5  # 3000 people, one guard per 600
    assert failures(e) == []


def test_switching_the_dispatcher_on_acts_at_once_and_off_freezes_it():
    e = sandbox(False)
    park(e, 1500, "muzeul-planetelor")
    e.advance(900)
    assert e.staffing_status()["score"]["moves"] == 0
    e.command({"cmd": "set", "key": "dispatcher", "value": True})
    assert e.staffing_status()["score"]["moves"] == 3  # in the same instant
    e.command({"cmd": "set", "key": "dispatcher", "value": False})
    park(e, 1500, "scena-centrala")
    e.advance(1800)
    assert e.staffing_status()["score"]["moves"] == 3


def test_evacuation_asks_for_two_more_guards():
    e = sandbox(True)
    park(e, 700, "muzeul-planetelor")
    e.advance(600)
    need = e.needs["zone:muzeul-planetelor"]
    assert (need.required, need.label) == (2, "Acoperire în Muzeul Planetelor")
    e.command({"cmd": "incident", "kind": "evacuate", "zone_id": "muzeul-planetelor"})
    e.advance(30)
    need = e.needs["zone:muzeul-planetelor"]
    assert need.label == "Evacuare: Muzeul Planetelor" and need.required >= 3


def test_a_steward_speeds_up_a_jammed_alley():
    e = sandbox(True, staff_gate=0, staff_medical=0, staff_security=2, disp_gate_min=0)
    alley = WORLD.edge_index["j-nord-2--j-scena-centrala"]
    area = WORLD.edge_len[alley] * WORLD.edge_width[alley]
    e.edge_n[alley] += int(1.5 * area)  # as if 1.5 people stood on every square metre
    e.advance(30)
    assert e.needs[f"path:{WORLD.edges[alley].id}"].required == 1
    e.advance(600)
    assert e.edge_stewards[alley] == 1
    fast = e._edge_factor(alley)
    e.edge_stewards[alley] = 0
    slow = e._edge_factor(alley)
    e.edge_stewards[alley] = 1
    assert slow < 0.7 and fast == pytest.approx(slow * 1.25)
    e.edge_n[alley] -= int(1.5 * area)
    e.advance(900)
    assert e.edge_stewards[alley] == 0 and failures(e) == []


def test_the_dispatcher_looks_ahead_at_who_is_on_the_way():
    e = sandbox(True, staff_gate=1)
    e.command({"cmd": "wave", "count": 1500, "gate": "poarta-est", "spread_s": 300})
    need = e._compute_needs()["gate:poarta-est"]  # nobody queues yet, but they are coming
    assert need.label == "Val așteptat la Acces rapid Est" and need.required >= 6
    e.advance(30)
    need = e.needs["gate:poarta-est"]
    assert need.en_route >= 5 and len(e.gates[WORLD.gate_index["poarta-est"]].queue) < 250
    # In manual mode the scripted arrivals are held, so they are not expected either.
    quiet = make("seara-mica", dispatcher=True)
    quiet.command({"cmd": "mode", "mode": "manual"})
    quiet.run_until(at("21:00"))
    assert quiet.needs["gate:poarta-vest"].required == 1


# ---------------------------------------------------------------------- consistency


def test_the_evening_is_the_same_with_the_dispatcher_on_however_it_is_sliced():
    def play(slices: bool, emit: bool):
        e = make("seara-provocari", people=1500, emit=emit)
        rng = random.Random(4)
        while e.t < 6 * 3600:
            e.run_until(min(6 * 3600, e.t + (rng.uniform(0.3, 40) if slices else 3600)))
        return e

    a, b, c = play(False, False), play(True, False), play(True, True)
    assert digest(a) == digest(b) == digest(c)
    assert a.decisions == b.decisions == c.decisions and len(a.decisions) > 10
    assert a.challenges_status() == b.challenges_status()
    assert a.staffing_status() == b.staffing_status()


def test_default_behaviour_is_untouched_by_the_dispatcher_code():
    """With the dispatcher off, needs are watched but nothing in the evening changes."""
    watched = make("seara-mica")
    watched.run_until(at("22:00"))
    assert watched.staffing_status()["score"]["moves"] == 0 and watched.decisions == []
    assert all(len(a.shift) == 0 for a in watched.staff_list)


def test_the_staffing_check_catches_a_broken_ledger():
    e = sandbox(True)
    assert failures(e) == []
    e.gates[0].staff += 1
    assert [f[0] for f in failures(e)] == ["staffing"]
    e.gates[0].staff -= 1
    e.edge_stewards[3] += 1
    assert [f[0] for f in failures(e)] == ["staffing"]
    e.edge_stewards[3] -= 1
    e.staff_list[0].challenge = 99
    assert [f[0] for f in failures(e)] == ["staffing"]


def test_random_challenges_and_commands_keep_everything_consistent():
    rng = random.Random(11)
    e = make("seara-mica", dispatcher=True, seed=5)
    zones = [z.id for z in WORLD.zones]
    gates = ["poarta-vest", "poarta-est", "poarta-arena"]
    refused = 0
    for step in range(700):
        e.advance(rng.choice((5, 30, 45, 120, 400)))
        ids = [a.id for a in e.staff_list]
        active = [
            c.id for c in e.challenges.values() if c.state in ("open", "responding", "working")
        ]
        command = rng.choice(
            (
                {
                    "cmd": "challenge",
                    "kind": "medical",
                    "zone": rng.choice(zones),
                    "severity": rng.randint(1, 3),
                },
                {
                    "cmd": "challenge",
                    "kind": "medical",
                    "at": [rng.uniform(0, 570), rng.uniform(0, 460)],
                },
                {
                    "cmd": "challenge",
                    "kind": "security",
                    "gate": rng.choice(gates),
                    "guards": rng.randint(1, 6),
                },
                {
                    "cmd": "challenge",
                    "kind": "gate_surge",
                    "gate": rng.choice(gates[:2]),
                    "count": rng.choice((50, 300)),
                    "spread_s": rng.choice((0, 200)),
                },
                {"cmd": "challenge", "kind": "crowd", "zone": rng.choice(zones), "count": 200},
                {
                    "cmd": "challenge",
                    "kind": "staff_shortage",
                    "share": 0.1,
                    "role": rng.choice(("any", "poarta", "securitate", "medical")),
                },
                {
                    "cmd": "challenge",
                    "kind": "gate_failure",
                    "gate": rng.choice(gates),
                    "duration_s": rng.choice((60, 600)),
                },
                {"cmd": "challenge_clear", "id": rng.choice(active) if active else 0},
                {
                    "cmd": "staff",
                    "action": "add",
                    "role": rng.choice(("poarta", "securitate", "medical")),
                    "count": rng.randint(1, 3),
                    "zone": rng.choice(zones),
                },
                {"cmd": "staff", "action": "add", "role": "securitate"},
                {
                    "cmd": "staff",
                    "action": "dispatch",
                    "ids": rng.sample(ids, min(2, len(ids))),
                    "gate": rng.choice(gates),
                },
                {
                    "cmd": "staff",
                    "action": "dispatch",
                    "ids": rng.sample(ids, min(2, len(ids))),
                    "at": [rng.uniform(50, 520), rng.uniform(50, 420)],
                },
                {"cmd": "staff", "action": "release", "ids": rng.sample(ids, min(3, len(ids)))},
                {"cmd": "staff", "action": "remove", "ids": rng.sample(ids, min(1, len(ids)))},
                {"cmd": "gate", "id": rng.choice(gates), "open": rng.random() < 0.6},
                {"cmd": "zone", "id": rng.choice(zones), "closed": rng.random() < 0.3},
                {"cmd": "path", "id": rng.choice(WORLD.edges).id, "closed": rng.random() < 0.3},
                {"cmd": "incident", "kind": "evacuate", "zone_id": rng.choice(zones)},
                {"cmd": "set", "key": "dispatcher", "value": rng.random() < 0.8},
                {"cmd": "set", "key": "disp_min_stay_s", "value": rng.choice((0, 300))},
                {"cmd": "set", "key": "disp_people_per_guard", "value": rng.choice((50, 600))},
                {"cmd": "set", "key": "disp_gate_min", "value": rng.choice((0, 1, 3))},
                {"cmd": "mode", "mode": rng.choice(("auto", "manual"))},
                {"cmd": "wave", "count": 40, "at": [rng.uniform(50, 520), rng.uniform(50, 420)]},
            )
        )
        try:
            e.command(command)
        except CommandError:
            refused += 1
        assert failures(e) == [], (step, command)
        assert all(gate.staff >= 0 for gate in e.gates)
        assert all(n >= 0 for n in e.edge_stewards)
    assert refused < 350  # most of the commands really ran
    json.dumps(e.status())


# ---------------------------------------------------------------------- review findings


def working_medical(e, severity: int = 3):
    """An emergency in Food Corner with one medic, sent by hand, already at work."""
    medic = staff(e, "medical")[0]
    cid = e.command(
        {"cmd": "challenge", "kind": "medical", "zone": "food-corner", "severity": severity}
    )["challenge_id"]
    e.command({"cmd": "staff", "action": "dispatch", "ids": [medic.id], "zone": "food-corner"})
    while field(e, cid)["state"] != "working":
        e.advance(10)
    return cid, medic


@pytest.mark.parametrize("how", ["remove", "dispatch", "shortage"])
def test_an_abandoned_incident_fails_after_a_new_deadline(how):
    e = sandbox(False)
    cid, medic = working_medical(e)
    e.advance(40)
    if how == "remove":
        e.command({"cmd": "staff", "action": "remove", "ids": [medic.id]})
    elif how == "dispatch":
        e.command({"cmd": "staff", "action": "dispatch", "ids": [medic.id], "zone": "beraria"})
    else:
        e.command({"cmd": "challenge", "kind": "staff_shortage", "share": 1, "role": "medical"})
    left_t = e.t
    now = field(e, cid)
    assert (now["state"], now["responders"], now["resolved_t"]) == ("open", [], None)
    assert 0 < now["progress"] < 1
    assert now["deadline_t"] == left_t + 360  # a new deadline, from the moment it was left
    e.advance(30)
    assert "a rămas fără nimeni" in field(e, cid)["text"]
    e.run_until(left_t + 359)
    assert field(e, cid)["state"] == "open"
    e.run_until(left_t + 361)
    done = field(e, cid)
    assert (done["state"], done["resolved_t"]) == ("failed", left_t + 360)
    assert done["text"] == "abandonată: 6 min fără nimeni la fața locului"
    assert done["response_s"] is not None and failures(e) == []


def test_an_abandoned_incident_is_picked_up_again_by_the_dispatcher():
    e = sandbox(True, staff_medical=2)
    cid = e.command({"cmd": "challenge", "kind": "medical", "zone": "food-corner", "severity": 1})[
        "challenge_id"
    ]
    while field(e, cid)["state"] != "working":
        e.advance(10)
    first = field(e, cid)["responders"]
    e.command({"cmd": "staff", "action": "remove", "ids": first})
    e.advance(30)
    again = field(e, cid)
    assert again["state"] == "responding" and again["responders"] not in ([], first)
    last = again
    while last["resolved_t"] is None:
        e.advance(30)
        last = field(e, cid)
    assert last["state"] == "resolved" and last["responders"] != first
    assert e.staffing_status()["score"]["challenges_failed"] == 0


def test_two_emergencies_share_the_medics():
    e = sandbox(True, staff_medical=3)
    one = e.command({"cmd": "challenge", "kind": "medical", "zone": "beraria", "severity": 3})[
        "challenge_id"
    ]
    two = e.command({"cmd": "challenge", "kind": "medical", "zone": "loc-joaca", "severity": 3})[
        "challenge_id"
    ]
    sizes = sorted(len(field(e, cid)["responders"]) for cid in (one, two))
    assert sizes == [1, 2]  # each gets its first medic before either gets a second
    ended: dict[int, dict] = {}
    for _ in range(200):
        e.advance(30)
        ended.update({c["id"]: c for c in e.challenges_status() if c["resolved_t"] is not None})
        assert failures(e) == []
    assert {cid: ended[cid]["state"] for cid in (one, two)} == {one: "resolved", two: "resolved"}
    assert all(ended[cid]["response_s"] is not None for cid in (one, two))
    # Whoever finishes at the first one goes on to help at the second.
    assert len(set(ended[one]["responders"]) | set(ended[two]["responders"])) == 3


def test_a_gate_over_its_target_wait_keeps_its_staff():
    e = sandbox(True, staff_gate=0, staff_medical=0, staff_security=10)
    gate = e.gates[WORLD.gate_index["poarta-vest"]]
    index = gate.info.index
    target = e.s["disp_gate_wait_s"]
    e.command({"cmd": "wave", "count": 2500, "gate": "poarta-vest", "spread_s": 0})
    park(e, 3000, "muzeul-planetelor")  # a lesser need that also wants five guards
    e.command({"cmd": "challenge", "kind": "security", "zone": "arena", "guards": 2})
    assigned, over, taken = 0, 0, []
    for _ in range(80):
        wait = len(gate.queue) / e._rate_per_min(gate) * 60
        before = sum(1 for a in e.staff_list if a.post == ("gate", index))
        e.advance(30)
        now = sum(1 for a in e.staff_list if a.post == ("gate", index))
        assigned = max(assigned, now)
        if wait > target:
            over += 1
            if now < before:
                taken.append((e.t, round(wait), before, now))
        assert failures(e) == []
    assert over > 10 and taken == []  # nobody left while the queue was over the target
    assert assigned >= 8
    # Lanes are sized for the queue: whoever is queuing is served within the target.
    need = e._compute_needs()["gate:poarta-vest"]
    lanes = gate.lanes + need.required
    assert len(gate.queue) / (lanes * e.s["gate_rate"]) * 60 <= target + 1e-6 or need.required == 12
    e.advance(3600)
    assert not gate.queue and e.zone_staff[WORLD.zone_index["muzeul-planetelor"]] == 5


def test_the_wait_settles_at_the_target_not_above_it():
    e = sandbox(True, staff_gate=1, staff_medical=0, staff_security=12)
    gate = e.gates[WORLD.gate_index["poarta-vest"]]
    e.command({"cmd": "wave", "count": 4000, "gate": "poarta-vest", "spread_s": 1800})
    e.advance(900)  # everyone needed has had time to walk over
    waits = []
    for _ in range(25):
        e.advance(30)
        waits.append(len(gate.queue) / e._rate_per_min(gate) * 60)
    assert max(waits) <= e.s["disp_gate_wait_s"] + 15


def test_nobody_is_sent_to_an_incident_on_a_closed_alley():
    e = sandbox(True)
    alley = "j-nord-2--j-scena-centrala"
    e.command({"cmd": "path", "id": alley, "closed": True})
    cid = e.command({"cmd": "challenge", "kind": "medical", "at": [342, 376]})["challenge_id"]
    e.advance(30)
    now = field(e, cid)
    assert (now["state"], now["responders"]) == ("open", [])
    assert now["text"] == "aleea este închisă: nimeni nu poate ajunge"
    e.advance(400)
    assert field(e, cid)["state"] == "failed"
    assert e.staffing_status()["score"]["moves"] == 0
    assert not any("Nu găsește drum" in text for a in e.staff_list for _, text in a.history)

    # The alley closes while the medic is on the way: called back, not left circling.
    e = sandbox(True)
    cid = e.command({"cmd": "challenge", "kind": "medical", "at": [342, 376]})["challenge_id"]
    medic = e.agents[field(e, cid)["responders"][0]]
    e.advance(20)
    e.command({"cmd": "path", "id": alley, "closed": True})
    e.advance(30)
    assert medic.challenge is None and medic.post == medic.home
    assert "nu mai poate ajunge" in e.decisions[-1]["text"]
    e.advance(900)
    assert medic.at_post and failures(e) == []


def test_status_counts_staff_as_they_are_now_and_reading_it_changes_nothing():
    e = sandbox(False)
    e.advance(7)  # between two dispatcher cycles
    ids = e.command(
        {"cmd": "staff", "action": "add", "role": "poarta", "count": 3, "gate": "poarta-est"}
    )["ids"]
    assert len(ids) == 3
    status = e.status()
    gate_row = next(g for g in status["gates"] if g["id"] == "poarta-est")
    need_row = next(n for n in status["staffing"]["needs"] if n["id"] == "gate:poarta-est")
    assert gate_row["staff"] == need_row["present"] == 5
    park(e, 1300, "muzeul-planetelor")
    e.advance(31)
    e.command(
        {
            "cmd": "staff",
            "action": "add",
            "role": "securitate",
            "count": 2,
            "zone": "muzeul-planetelor",
        }
    )
    staffing = e.staffing_status()
    required = sum(n["required"] for n in staffing["needs"])
    covered = sum(min(n["present"], n["required"]) for n in staffing["needs"])
    score = staffing["score"]
    assert score["coverage"] == pytest.approx(covered / required, abs=1e-3)
    assert score["staff_shortfall"] == required - covered == 1

    def play(poll: bool):
        engine = make("seara-provocari", people=1200)
        while engine.t < 5 * 3600:
            engine.advance(47)
            if poll:
                engine.status()
                engine.staffing_status()
        return engine

    quiet, polled = play(False), play(True)
    assert digest(quiet) == digest(polled) and quiet.decisions == polled.decisions


def test_gate_failure_is_for_site_gates_only():
    e = sandbox(True)
    with pytest.raises(CommandError):
        e.command({"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-arena"})
    assert e.gates[WORLD.gate_index["poarta-arena"]].open and e.challenges == {}
    for spec in e.hello()["challenges"]:
        for f in spec["fields"]:
            if f["type"] == "gate":
                assert f["site_only"] is True and spec["kind"] in ("gate_surge", "gate_failure")


def test_hand_added_staff_do_not_overfill_an_incident():
    e = sandbox(False, staff_medical=0)
    cid = e.command({"cmd": "challenge", "kind": "medical", "at": [300, 376]})["challenge_id"]
    ids = e.command(
        {"cmd": "staff", "action": "add", "role": "medical", "count": 3, "at": [300, 376]}
    )["ids"]
    now = field(e, cid)
    assert now["state"] == "working" and len(now["responders"]) == now["required"] == 1
    extra = [e.agents[i] for i in ids if i not in now["responders"]]
    assert len(extra) == 2 and all(a.challenge is None and a.at_post for a in extra)
    assert failures(e) == []
    e.advance(600)
    assert field(e, cid)["state"] == "resolved"


def test_a_guard_answering_an_incident_at_a_gate_is_not_a_lane_meanwhile():
    e = sandbox(False, disp_security_deadline_s=1800)  # sent by hand, so walking, not hurrying
    gate = e.gates[WORLD.gate_index["poarta-est"]]
    guard = staff(e, "securitate")[0]
    cid = e.command({"cmd": "challenge", "kind": "security", "gate": "poarta-est", "guards": 1})[
        "challenge_id"
    ]
    e.command({"cmd": "staff", "action": "dispatch", "ids": [guard.id], "gate": "poarta-est"})
    while not guard.at_post:
        e.advance(10)
    now = field(e, cid)
    assert now["state"] == "working" and now["responders"] == [guard.id]
    assert gate.staff == 2 and not guard.lane  # one person covers one thing
    row = next(n for n in e.staffing_status()["needs"] if n["id"] == "gate:poarta-est")
    assert row["present"] == 2
    assert failures(e) == []
    e.advance(600)
    assert field(e, cid)["state"] == "resolved"
    assert gate.staff == 3 and guard.lane and guard.need == "gate:poarta-est"  # a lane again
    assert guard.pinned and failures(e) == []
    guard.lane = False  # and the check notices a ledger that says otherwise
    assert [f[0] for f in failures(e)] == ["staffing"]


def test_open_challenges_fail_when_the_evening_ends():
    e = sandbox(False)
    e.run_until(e.end_t - 120)
    medical = e.command({"cmd": "challenge", "kind": "medical", "zone": "arena"})["challenge_id"]
    blocked = e.command(
        {"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-est", "duration_s": 3600}
    )["challenge_id"]
    assert field(e, medical)["deadline_t"] > e.end_t
    e.run_until(e.end_t)
    ended = field(e, medical)
    assert (ended["state"], ended["resolved_t"]) == ("failed", e.end_t)
    assert ended["text"] == "seara s-a încheiat înainte să fie rezolvată"
    assert field(e, blocked)["state"] == "resolved"
    assert e.gates[WORLD.gate_index["poarta-est"]].open
    score = e.staffing_status()["score"]
    assert (score["challenges_failed"], score["challenges_resolved"], score["challenges_open"]) == (
        1,
        1,
        0,
    )
    assert failures(e) == []


def test_restart_through_the_server_with_the_dispatcher_running():
    from festflow_sim.publisher import Publisher
    from festflow_sim.server import Client, ControlRoom

    room = ControlRoom("seara-provocari", Publisher())
    client = Client(None)
    room.handle(client, {"cmd": "clock", "running": True, "speed": 3600})
    room.advance(0.05)  # the loop advances the run...
    assert room.engine.t > 0
    room.engine.run_until(3.5 * 3600)  # ...and the rest is driven directly, free of wall time
    cid = room.handle(
        client, {"cmd": "challenge", "kind": "medical", "zone": "beraria", "severity": 2}
    )[0]["result"]["challenge_id"]
    before = room.status(client)
    assert before["staffing"]["auto"] and before["staffing"]["decisions"]
    assert [c["id"] for c in before["challenges"]][-1] == cid
    old = room.engine

    hello = room.handle(client, {"cmd": "restart"})[1]["_broadcast"]
    assert hello["run_id"] == 2 and hello["challenges"]
    assert next(s for s in hello["settings"] if s["key"] == "dispatcher")["value"] is True
    fresh = room.status(client)
    assert room.engine is not old and room.engine.t == 0 and not room.running
    assert fresh["challenges"] == [] and fresh["staffing"]["decisions"] == []
    assert fresh["staffing"]["auto"] is True
    assert fresh["staffing"]["score"]["moves"] == 0
    assert fresh["consistency"]["ok"]
    # The new run behaves like any first run of the same scenario.
    again = ControlRoom("seara-provocari", Publisher())
    for r in (room, again):
        r.handle(client, {"cmd": "clock", "running": True, "speed": 3600})
        r.engine.run_until(4 * 3600)
    assert digest(room.engine) == digest(again.engine)
    assert room.engine.decisions == again.engine.decisions

    hello = room.handle(client, {"cmd": "restart", "settings": {"dispatcher": False}})[1][
        "_broadcast"
    ]
    assert next(s for s in hello["settings"] if s["key"] == "dispatcher")["value"] is False
    assert room.status(client)["staffing"]["auto"] is False


# ---------------------------------------------------------------------- score integrity
#
# An agent is scored on these figures against the rule-based dispatcher: a figure that
# is reproducible but wrong teaches it the wrong thing (#258, #260, #262, #268).

WEST, EAST = "poarta-vest", "poarta-est"
QUEUE_OVER_TARGET = 0.2 + 0.7 / 3.0  # a gate's severity once its wait reaches the target


def gate_row(e, gate_id: str) -> dict:
    return next(g for g in e.status()["gates"] if g["id"] == gate_id)


def test_a_closed_gate_with_a_queue_counts_its_wait_and_keeps_its_minimum():
    e = sandbox(False)
    west = e.gates[WORLD.gate_index[WEST]]
    for gate_id in (WEST, EAST):
        e.command({"cmd": "gate", "id": gate_id, "open": False})
    e.advance(120)
    # Closed with nobody waiting: no need and no wait, as before.
    assert "gate:poarta-vest" not in e.needs and gate_row(e, WEST)["wait_s"] == 0
    assert e.staffing_status()["score"]["max_gate_wait_s"] == 0
    e.command({"cmd": "wave", "count": 200, "gate": WEST, "spread_s": 0})
    while not west.queue:
        e.advance(5)
    first_t = e.t  # the queue became non-empty within the last 5 s
    e.advance(1200)
    queue = len(west.queue)
    assert queue == 200  # a closed gate lets nobody in
    serve = queue / e._rate_per_min(west) * 60.0  # if it reopened now, at its current lanes
    row = gate_row(e, WEST)
    assert e.t - first_t + serve - 1 <= row["wait_s"] <= e.t - first_t + 5 + serve + 1
    score = e.staffing_status()["score"]
    assert e.t - first_t - 30 + serve - 1 <= score["max_gate_wait_s"] <= row["wait_s"] + 1
    # It keeps the need it would have if it reopened now: enough lanes to serve the queue
    # within the target wait (nobody else is coming), and never below the minimum.
    need = e.needs["gate:poarta-vest"]
    lanes = math.ceil(queue * 60.0 / e.s["disp_gate_wait_s"] / e.s["gate_rate"] - 1e-9)
    assert need.required == min(12, max(e.s["disp_gate_min"], lanes - west.lanes)) >= 1
    assert need.label == "Poartă închisă cu coadă la Acces rapid Vest"
    assert re.fullmatch(r"coadă 200, poarta închisă, așteptare \d+,\d min", need.detail)
    assert need.severity >= QUEUE_OVER_TARGET
    assert "gate:poarta-est" not in e.needs  # closed, but nobody waits there
    assert failures(e) == []
    # Reopened: the queue is served and the wait is the ordinary one again.
    e.command({"cmd": "gate", "id": WEST, "open": True})
    row = gate_row(e, WEST)
    assert row["wait_s"] == round(len(west.queue) / e._rate_per_min(west) * 60.0)


def test_people_sent_round_by_a_closed_gate_count_their_lost_minutes():
    e = sandbox(False)
    west = e.gates[WORLD.gate_index[WEST]]
    e.command({"cmd": "wave", "count": 400, "gate": WEST, "spread_s": 0})
    while len(west.queue) < 300:
        e.advance(5)
    e.advance(60 - e.t % 60 + 1)  # just past a minute, so the series has a row before
    before = e.staffing_status()["score"]
    assert before["gate_diverted_person_minutes"] == 0.0
    in_line = {a.id for a in west.queue}
    queued = {a.group.id: a.group for a in west.queue}
    whole = [g for g in queued.values() if all(a.id in in_line for a in g.members)]
    closed_t = e.t
    e.command({"cmd": "gate", "id": WEST, "open": False})
    # Recounted from the groups that walk round: each person loses the minutes between the
    # diversion and the new arrival time at the other gate (8 to 14 minutes).
    expected_minutes = sum(len(g.members) * (g.arrive_t - closed_t) / 60.0 for g in whole)
    assert all(480 <= g.arrive_t - closed_t <= 840 for g in whole)
    assert expected_minutes >= 8 * 250
    score = e.staffing_status()["score"]
    assert score["gate_diverted_person_minutes"] == round(expected_minutes, 1)
    e.advance(60)
    series = e.series(["gate_diverted_person_minutes"])["data"]["gate_diverted_person_minutes"]
    assert series[-2] == 0.0 and series[-1] == round(expected_minutes, 1)
    # Whoever arrives at the closed gate later walks round too, and loses the same way.
    wave_t = e.t
    wave = e.command({"cmd": "wave", "count": 100, "gate": WEST, "spread_s": 0})["wave_id"]
    e.advance(1)
    late = [e.groups[gid] for gid in e.waves[wave]["groups"]]
    assert all(g.gate == WORLD.gate_index[EAST] and 480 <= g.arrive_t - wave_t <= 840 for g in late)
    expected_minutes += sum(len(g.members) * (g.arrive_t - wave_t) / 60.0 for g in late)
    score = e.staffing_status()["score"]
    assert score["gate_diverted_person_minutes"] == round(expected_minutes, 1)
    # Closing the other gate too sends nobody round (there is nowhere to go): nothing added.
    e.command({"cmd": "gate", "id": EAST, "open": False})
    assert e.staffing_status()["score"]["gate_diverted_person_minutes"] == round(
        expected_minutes, 1
    )
    assert failures(e) == []


CLOSURE = ("19:00", "20:00")


@pytest.fixture(scope="module")
def plina_closures() -> dict:
    """`seara-plina` (#258) to the end of an hour with none, one or both entrances closed
    during the arrivals; the closed gates reopen at the end of the hour."""
    runs = {}
    for closed in (0, 1, 2):
        e = make("seara-plina")
        e.run_until(at(CLOSURE[0]))
        gates = [e.gates[gi].info.id for gi in WORLD.site_gates][:closed]
        for gate_id in gates:
            e.command({"cmd": "gate", "id": gate_id, "open": False})
        waited_from = {}
        while e.t < at(CLOSURE[1]):
            e.advance(30)
            for gate_id in gates:
                if e.gates[WORLD.gate_index[gate_id]].queue:
                    waited_from.setdefault(gate_id, e.t)
                else:
                    waited_from.pop(gate_id, None)  # the queue emptied: not waiting throughout
            assert failures(e) == []
        score = dict(e.staffing_status()["score"])
        first, last = int(at(CLOSURE[0]) // 60), int(at(CLOSURE[1]) // 60)
        coverage = e.series(["coverage"])["data"]["coverage"][first:last]
        score["coverage_mean"] = sum(coverage) / len(coverage)
        score["entrance_person_minutes"] = entrance_person_minutes(e)
        runs[closed] = (score, waited_from)
    return runs


@pytest.mark.parametrize("closed", [1, 2])
def test_closing_entrances_never_improves_the_score(plina_closures, closed):
    open_score, _ = plina_closures[0]
    score, waited_from = plina_closures[closed]
    assert score["max_gate_wait_s"] >= open_score["max_gate_wait_s"]
    assert score["uncovered_staff_minutes"] >= open_score["uncovered_staff_minutes"]
    assert score["gate_diverted_person_minutes"] >= open_score["gate_diverted_person_minutes"]
    assert score["coverage_mean"] <= open_score["coverage_mean"]
    assert score["entrance_person_minutes"] >= open_score["entrance_person_minutes"]
    for since in waited_from.values():  # people waited at a closed gate from `since` on
        assert score["max_gate_wait_s"] >= at(CLOSURE[1]) - since - 30
    if closed == 2:  # both closed: nobody can go round, so they wait the whole hour
        assert len(waited_from) == 2
        assert score["max_gate_wait_s"] >= at(CLOSURE[1]) - at(CLOSURE[0]) - 60
    else:  # one closed: its queue walks round, and those minutes are counted
        assert score["gate_diverted_person_minutes"] > 0


def gate_failure_with_a_wave_at_the_other_entrance(close_other: bool) -> tuple:
    """A wave of 4000 to the east entrance while the west one fails for 20 minutes; the
    east one may also be closed by hand (it is not the failed gate)."""
    e = sandbox(True, staff_gate=1, staff_security=2, staff_medical=0)
    e.command({"cmd": "wave", "count": 4000, "gate": EAST, "spread_s": 900})
    e.advance(60)
    cid = e.command({"cmd": "challenge", "kind": "gate_failure", "gate": WEST, "duration_s": 1200})[
        "challenge_id"
    ]
    if close_other:
        e.command({"cmd": "gate", "id": EAST, "open": False})
    return e, run_challenge_to_end(e, cid, seconds=2400)


def test_closing_the_remaining_entrance_does_not_win_a_gate_failure():
    """Every entrance but the failed one is judged, open or closed: closing the east one by
    hand does not hide the people stuck at it, and the failure is lost as without it."""
    plain, lost = gate_failure_with_a_wave_at_the_other_entrance(False)
    closed, last = gate_failure_with_a_wave_at_the_other_entrance(True)
    assert lost["state"] == last["state"] == "failed"
    assert last["text"].startswith("așteptarea a ajuns la ")
    a, b = plain.staffing_status()["score"], closed.staffing_status()["score"]
    assert (b["challenges_resolved"], b["challenges_failed"]) == (0, 1)
    assert b["max_gate_wait_s"] >= a["max_gate_wait_s"]
    assert failures(closed) == []


def test_the_failed_gate_s_own_queue_is_the_challenge_not_a_fault():
    """Only the failed gate is left out: with the other entrance closed by hand and nobody
    there, the people stuck at the failed gate are the challenge itself. The score still
    counts their wait."""
    e = sandbox(True)
    e.command({"cmd": "gate", "id": EAST, "open": False})
    e.command({"cmd": "wave", "count": 300, "gate": WEST, "spread_s": 0})
    west = e.gates[WORLD.gate_index[WEST]]
    while len(west.queue) < 250:
        e.advance(5)
    last = run_challenge(
        e, {"kind": "gate_failure", "gate": WEST, "duration_s": 1200}, seconds=1500
    )
    assert e.staffing_status()["score"]["max_gate_wait_s"] >= 1200
    assert last["state"] == "resolved"
    assert last["text"] == "așteptarea cea mai lungă: 0,0 min"
    assert failures(e) == []


def test_a_gate_failure_is_judged_by_the_entrances_not_by_the_arena_gate():
    """The Arena's own gate is not an entrance to the site: a long queue there does not
    decide a gate failure, as before."""
    e = sandbox(False, staff_gate=0)
    arena = e.gates[WORLD.gate_index["poarta-arena"]]
    e.command({"cmd": "gate", "id": "poarta-arena", "lanes": 1})
    far = (
        WORLD.edge_v[arena.info.edge]
        if WORLD.edge_u[arena.info.edge] == arena.info.node
        else (WORLD.edge_u[arena.info.edge])
    )
    x, y = WORLD.node_point(far, 0.0, 0.0)
    e.command({"cmd": "wave", "count": 900, "at": [x, y], "ticket_share": 1.0, "dest": "arena"})
    worst = 0.0
    while e.t < 3600 and worst <= e.s["disp_fail_wait_s"] + 120:
        e.advance(30)
        worst = max(worst, e._gate_wait_s(arena))
    assert worst > e.s["disp_fail_wait_s"] + 120 and len(arena.queue) > 100
    last = run_challenge(e, {"kind": "gate_failure", "gate": WEST, "duration_s": 300})
    assert last["state"] == "resolved" and last["text"] == "așteptarea cea mai lungă: 0,0 min"


def test_the_gate_failure_of_seara_provocari_ends_as_before():
    """Measured on feat/simulator at 2d26618, before the closed-gate rules: at 00:20 the
    east entrance fails for 15 minutes and the challenge is resolved at 00:35."""
    e = make("seara-provocari")
    e.run_until(at("00:20") + 1)
    cid = next(c["id"] for c in e.challenges_status() if c["kind"] == "gate_failure")
    e.run_until(at("00:35") + 1)
    done = field(e, cid)
    assert (done["state"], done["resolved_t"], done["required"], done["present"]) == (
        "resolved",
        at("00:35"),
        2,
        4,
    )
    assert done["text"] == "așteptarea cea mai lungă: 0,0 min"
    assert failures(e) == []


@pytest.mark.parametrize("how", ["clear", "resolved"])
def test_a_guard_at_their_own_gate_is_a_lane_again_after_the_incident(how):
    """#260: a guard whose home is the gate of the incident stays there afterwards, as a
    lane again, whether the incident is resolved or cleared by hand."""
    e = sandbox(False)
    gate = e.gates[WORLD.gate_index[WEST]]
    cid = e.command({"cmd": "challenge", "kind": "security", "gate": WEST, "guards": 1})[
        "challenge_id"
    ]
    guard = e.agents[
        e.command({"cmd": "staff", "action": "add", "role": "securitate", "gate": WEST})["ids"][0]
    ]
    assert guard.home == guard.post == ("gate", gate.info.index) and guard.at_post
    assert guard.challenge == cid and not guard.lane and gate.staff == 2
    if how == "clear":
        e.command({"cmd": "challenge_clear", "id": cid})
    else:
        e.advance(400)
        assert field(e, cid)["state"] == "resolved"
    assert guard.challenge is None and guard.need == "gate:poarta-vest"
    assert guard.lane and gate.staff == 3 and gate_row(e, WEST)["lanes"] == gate.lanes + 3
    assert failures(e) == []
    e.advance(3600)
    assert guard.lane and gate.staff == 3 and failures(e) == []


def jam(e, alley: int, per_m2: float = 1.5) -> int:
    """As if `per_m2` people stood on every square metre of the alley (undo with `-n`)."""
    n = int(per_m2 * WORLD.edge_len[alley] * WORLD.edge_width[alley])
    e.edge_n[alley] += n
    return n


def failures_but_jam(e) -> list:
    """The checks, except the alley recount that a jam made by hand contradicts."""
    return [f for f in failures(e) if f[0] != "paths"]


def path_row(e, need_id: str) -> dict:
    return next(n for n in e.staffing_status()["needs"] if n["id"] == need_id)


@pytest.mark.parametrize("how", ["add", "dispatch"])
def test_staff_sent_by_hand_to_a_crowded_alley_count_as_its_stewards(how):
    """#262: staff placed by hand on an alley that needs stewards are its stewards once
    there: counted present, the walk speeds up, and the dispatcher sends nobody else."""
    e = sandbox(False, staff_gate=0, staff_medical=0, staff_security=4, disp_gate_min=0)
    alley = WORLD.edge_index["j-nord-2--j-scena-centrala"]
    need_id = f"path:{WORLD.edges[alley].id}"
    jammed = jam(e, alley, 3.0)  # two stewards wanted
    e.advance(30)
    assert e.needs[need_id].required == 2
    slow = e._edge_factor(alley)
    row = path_row(e, need_id)
    point = [row["x"], row["y"]]
    if how == "add":
        ids = e.command(
            {"cmd": "staff", "action": "add", "role": "securitate", "count": 2, "at": point}
        )["ids"]
    else:
        ids = [a.id for a in staff(e, "securitate")[:2]]
        e.command({"cmd": "staff", "action": "dispatch", "ids": ids, "at": point})
        while not all(e.agents[i].at_post for i in ids):
            e.advance(5)
    hands = [e.agents[i] for i in ids]
    assert all(a.need == need_id and a.at_post for a in hands)
    assert e.edge_stewards[alley] == 2
    fast = e._edge_factor(alley)
    e.edge_stewards[alley] = 0
    without = e._edge_factor(alley)  # the same crowd, themselves included, undirected
    e.edge_stewards[alley] = 2
    assert without <= slow < 0.7 and fast == pytest.approx(without * 1.5)
    e.command({"cmd": "set", "key": "dispatcher", "value": True})
    e.advance(60)
    row = path_row(e, need_id)
    assert (row["present"], row["shortfall"]) == (2, 0)
    assert not [d for d in e.decisions if d["need_id"] == need_id]  # nobody else sent
    assert failures_but_jam(e) == []
    # They leave: they stop counting.
    e.command({"cmd": "staff", "action": "dispatch", "ids": ids, "zone": "beraria"})
    assert e.edge_stewards[alley] == 0 and failures_but_jam(e) == []
    e.edge_n[alley] -= jammed
    assert failures(e) == []


def test_staff_on_a_quiet_alley_or_at_an_incident_are_not_stewards():
    e = sandbox(False, staff_gate=0, staff_medical=0, staff_security=0, disp_gate_min=0)
    alley = WORLD.edge_index["j-nord-2--j-scena-centrala"]
    x, y = WORLD.edge_point(alley, WORLD.edge_len[alley] / 2, 0.0, 0.0)
    quiet = e.agents[
        e.command({"cmd": "staff", "action": "add", "role": "securitate", "at": [x, y]})["ids"][0]
    ]
    assert quiet.need is None and e.edge_stewards[alley] == 0  # no need there: unchanged
    e.command({"cmd": "staff", "action": "remove", "ids": [quiet.id]})
    jammed = jam(e, alley)
    e.advance(30)
    assert e.needs[f"path:{WORLD.edges[alley].id}"].required == 1
    # Rule 7: someone answering an incident on that alley is not also its steward.
    cid = e.command({"cmd": "challenge", "kind": "security", "at": [x, y], "guards": 1})[
        "challenge_id"
    ]
    guard = e.agents[
        e.command({"cmd": "staff", "action": "add", "role": "securitate", "at": [x, y]})["ids"][0]
    ]
    assert guard.challenge == cid and guard.need == f"challenge:{cid}"
    assert e.edge_stewards[alley] == 0 and failures_but_jam(e) == []
    e.edge_n[alley] -= jammed
    assert failures(e) == []


def on_the_way(e) -> list[int]:
    """Independent recount of who reaches each gate within the forecast's five minutes:
    every group of the evening that has not arrived and will, not the pending list."""
    counts = [0] * len(e.gates)
    for g in e.groups.values():
        if g.arrived or g.profile == "no_show" or g.arrive_t > e.t + 300:
            continue
        if g.scripted and g.arrive_t >= e.closing_t:
            continue  # too late: the site will have closed
        counts[g.gate] += sum(1 for a in g.members if a.state == APPROACH)
    return counts


def test_no_group_is_pending_twice_and_the_forecast_is_who_is_on_the_way():
    """After a gate closes, the groups sent round were added again to the pending list
    while their old entry was still there: the forecast counted them twice."""
    e = make("seara-provocari")
    e.run_until(at("19:31") + 10)
    e.command({"cmd": "gate", "id": WEST, "open": False})
    for step in range(120):
        ids = [g.id for g in e._pending_groups]
        assert len(ids) == len(set(ids)), f"{e.local()}: a group is pending twice"
        forecast = e._arrival_forecast()
        assert [round(f * 5) for f in forecast] == on_the_way(e), e.local()
        if step == 40:
            e.command({"cmd": "gate", "id": WEST, "open": True})
        if step == 60:
            e.command({"cmd": "gate", "id": EAST, "open": False})
        if step == 80:
            e.command({"cmd": "gate", "id": EAST, "open": True})
        e.advance(30)
    assert failures(e) == []


def test_the_forecast_leaves_out_the_groups_that_never_come():
    e = make("seara-mica")
    seen_no_show = 0
    for hhmm in ("19:00", "20:00", "21:00", "22:00", "23:00"):
        e.run_until(at(hhmm))
        seen_no_show += sum(
            len(g.members)
            for g in e._pending_groups
            if g.profile == "no_show" and not g.arrived and g.arrive_t <= e.t + 300
        )
        assert [round(f * 5) for f in e._arrival_forecast()] == on_the_way(e), hhmm
    assert seen_no_show > 0  # the check met groups that never come


def surge_at_west(close: bool) -> tuple:
    """A surge of 2500 at the west entrance that the crew cannot absorb; the west gate may
    be closed by hand a second after it starts, so the wave walks round to the east."""
    e = sandbox(True, staff_gate=1, staff_security=2, staff_medical=0)
    cid = e.command({"cmd": "challenge", "kind": "gate_surge", "gate": WEST, "count": 2500})[
        "challenge_id"
    ]
    members = e.challenges[cid].extra["members"]
    e.advance(1)
    if close:
        e.command({"cmd": "gate", "id": WEST, "open": False})
    last = field(e, cid)
    while e.t < 7200 and last["state"] not in ("resolved", "failed"):
        e.advance(30)
        assert failures(e) == []
        last = field(e, cid)
    if last["state"] == "resolved":  # never while anyone of the wave is still outside
        assert all(a.arrived_t is not None for a in members)
    return e, last


def entrance_person_minutes(e) -> float:
    """Everyone's minutes lost at the entrances: queuing at any gate (the per-minute queue
    series) plus walking round a closed one (the engine's cumulative counter)."""
    data = e.series(None)["data"]
    queued = sum(sum(data[f"queue:{g.info.id}"]) for g in e.gates)
    return queued + e.dispatch_score["gate_diverted_person_minutes"]


def test_closing_the_surge_gate_does_not_win_the_surge():
    """The surge is about its people, not about one gate: with its gate closed they queue
    at the other entrance, and that wait is theirs."""
    plain, lost = surge_at_west(False)
    closed, last = surge_at_west(True)
    assert lost["state"] == last["state"] == "failed"
    assert last["text"].startswith("așteptarea a ajuns la ")
    a, b = plain.staffing_status()["score"], closed.staffing_status()["score"]
    assert b["challenges_resolved"] <= a["challenges_resolved"] == 0
    assert b["challenges_failed"] >= a["challenges_failed"] == 1
    # The time the wave loses at the entrances, walking round included, is far worse.
    # Not asserted: `max_gate_wait_s` (953 s without the closure, 738 s with it) and
    # `uncovered_staff_minutes` (163,0 and 162,5) come out a little lower, because the walk
    # round (8 to 14 minutes) spreads the wave's arrivals at the east entrance.
    assert b["gate_diverted_person_minutes"] > 0
    assert entrance_person_minutes(closed) > 1.5 * entrance_person_minutes(plain)


def test_nothing_done_at_a_closed_gate_lowers_its_wait_or_its_need():
    """Staff or lanes added at a closed gate serve nobody: its wait and its need stay those
    of the moment it closed, until it reopens."""
    e = sandbox(False)
    west = e.gates[WORLD.gate_index[WEST]]
    e.command({"cmd": "gate", "id": EAST, "open": False})
    e.command({"cmd": "wave", "count": 600, "gate": WEST, "spread_s": 0})
    while len(west.queue) < 300:
        e.advance(5)
    rate = e._rate_per_min(west)
    e.command({"cmd": "gate", "id": WEST, "open": False})
    e.advance(600)
    wait, required = gate_row(e, WEST)["wait_s"], e.needs["gate:poarta-vest"].required
    assert wait == round(600 + len(west.queue) / rate * 60.0)
    e.command({"cmd": "staff", "action": "add", "role": "poarta", "count": 6, "gate": WEST})
    assert west.staff == 8 and gate_row(e, WEST)["wait_s"] == wait
    e.command({"cmd": "gate", "id": WEST, "lanes": 20})
    assert gate_row(e, WEST)["wait_s"] == wait
    e.advance(30)
    assert gate_row(e, WEST)["wait_s"] == wait + 30
    assert e.needs["gate:poarta-vest"].required == required
    assert e.staffing_status()["score"]["max_gate_wait_s"] >= wait
    e.command({"cmd": "gate", "id": WEST, "open": True})  # reopened: the new lanes count
    assert gate_row(e, WEST)["wait_s"] == round(len(west.queue) / e._rate_per_min(west) * 60)
    assert failures(e) == []


def test_the_dispatcher_keeps_only_the_minimum_at_a_closed_gate():
    """The score keeps a closed gate's full need, but the dispatcher sends nobody there and
    keeps only `disp_gate_min`: the rest of its people are free for the site."""
    e = sandbox(True, staff_gate=3, staff_security=0, staff_medical=0)
    for gate_id in (WEST, EAST):
        e.command({"cmd": "gate", "id": gate_id, "open": False})
        e.command({"cmd": "wave", "count": 1500, "gate": gate_id, "spread_s": 0})
    park(e, 3000, "muzeul-planetelor")  # five guards wanted
    floor = e.s["disp_gate_min"]
    for _ in range(40):
        e.advance(30)
        assert failures(e) == []
        for gate_id in (WEST, EAST):  # never stripped below the minimum
            gi = WORLD.gate_index[gate_id]
            kept = sum(1 for a in e.staff_list if a.post == ("gate", gi) and a.at_post)
            assert kept >= floor
    zone = e.needs["zone:muzeul-planetelor"]
    assert zone.required == 5 and zone.present == 5
    assert not [d for d in e.decisions if d["need_id"] in ("gate:poarta-vest", "gate:poarta-est")]
    rows = {n["id"]: n for n in e.staffing_status()["needs"]}
    score = e.staffing_status()["score"]
    for gate_id in (WEST, EAST):
        row = rows[f"gate:{gate_id}"]
        gi = WORLD.gate_index[gate_id]
        assert len(e.gates[gi].queue) >= 1400
        assert row["required"] == 12 and row["shortfall"] == 12 - row["present"] > 0
        assert e.needs[f"gate:{gate_id}"].aim == floor
    assert score["staff_shortfall"] >= 2 * (12 - 3)


@pytest.mark.parametrize("how", ["add", "dispatch"])
def test_staff_already_on_an_alley_become_its_stewards_when_it_fills_up(how):
    """#262: people placed by hand on an alley before it is crowded count as its stewards
    once it is, and stop when it clears; they stay where they were put."""
    e = sandbox(False, staff_gate=0, staff_security=4, staff_medical=0, disp_gate_min=0)
    alley = WORLD.edge_index["j-nord-2--j-scena-centrala"]
    need_id = f"path:{WORLD.edges[alley].id}"
    x, y = WORLD.edge_point(alley, WORLD.edge_len[alley] / 2, 0.0, 0.0)
    if how == "add":
        ids = e.command(
            {"cmd": "staff", "action": "add", "role": "securitate", "count": 2, "at": [x, y]}
        )["ids"]
    else:
        ids = [a.id for a in staff(e, "securitate")[:2]]
        e.command({"cmd": "staff", "action": "dispatch", "ids": ids, "at": [x, y]})
        while not all(e.agents[i].at_post for i in ids):
            e.advance(5)
    hands = [e.agents[i] for i in ids]
    posts = [a.post for a in hands]
    assert all(a.need is None for a in hands) and e.edge_stewards[alley] == 0
    jammed = jam(e, alley, 3.0)  # two stewards wanted, from now on
    e.advance(30)
    row = path_row(e, need_id)
    assert (row["required"], row["present"], row["shortfall"]) == (2, 2, 0)
    assert all(a.need == need_id for a in hands) and e.edge_stewards[alley] == 2
    assert failures_but_jam(e) == []
    e.command({"cmd": "set", "key": "dispatcher", "value": True})
    e.advance(600)
    assert not [d for d in e.decisions if d["need_id"] == need_id]  # nobody else sent
    assert path_row(e, need_id)["present"] == 2
    e.edge_n[alley] -= jammed  # the alley clears: they are no longer its stewards
    e.advance(60)
    assert need_id not in e.needs
    assert all(a.need is None and a.at_post for a in hands)
    assert [a.post for a in hands] == posts  # still where they were put
    assert e.edge_stewards[alley] == 0 and failures(e) == []
    jam(e, alley, 3.0)  # and again
    e.advance(30)
    assert all(a.need == need_id for a in hands) and e.edge_stewards[alley] == 2
    assert failures_but_jam(e) == []


def test_someone_reaching_an_alley_that_filled_up_on_the_way_is_a_steward_on_arrival():
    """Sent by hand to a quiet alley that becomes crowded while they walk: they count from
    the moment they arrive, not from the next cycle."""
    e = sandbox(False, staff_gate=0, staff_security=1, staff_medical=0, disp_gate_min=0)
    alley = WORLD.edge_index["j-nord-2--j-scena-centrala"]
    need_id = f"path:{WORLD.edges[alley].id}"
    x, y = WORLD.edge_point(alley, WORLD.edge_len[alley] / 2, 0.0, 0.0)
    guard = staff(e, "securitate")[0]
    e.command({"cmd": "staff", "action": "dispatch", "ids": [guard.id], "at": [x, y]})
    assert guard.need is None and not guard.at_post
    jam(e, alley)
    e._compute_needs()  # the alley needs a steward while the guard is still walking
    assert e.needs[need_id].required == 1 and guard.need is None
    while not guard.at_post:
        before = e.t
        e.advance(1)
        cycles = int(e.t // DISPATCH_INTERVAL_S) - int(before // DISPATCH_INTERVAL_S)
    assert cycles == 0  # no cycle in the step of the arrival: the arrival itself linked
    assert guard.need == need_id and e.edge_stewards[alley] == 1
    assert failures_but_jam(e) == []


def test_the_forecast_leaves_out_who_would_arrive_after_closing():
    e = make("seara-mica")
    e.closing_t = at("20:00")  # as if the site closed at eight, to have late arrivals
    e.run_until(at("19:59"))
    late = sum(
        len(g.members)
        for g in e._pending_groups
        if g.scripted
        and not g.arrived
        and g.profile != "no_show"
        and e.closing_t <= g.arrive_t <= e.t + 300
    )
    assert late > 0
    assert [round(f * 5) for f in e._arrival_forecast()] == on_the_way(e)


DECIMAL_POINT = re.compile(r"\d\.\d")


def test_dispatcher_texts_use_the_decimal_comma():
    e = sandbox(True, staff_gate=1)
    alley = WORLD.edge_index["j-nord-2--j-scena-centrala"]
    jam(e, alley)
    e.command({"cmd": "challenge", "kind": "gate_surge", "gate": WEST, "count": 900})
    e.advance(400)
    e.command({"cmd": "challenge", "kind": "gate_failure", "gate": EAST, "duration_s": 600})
    texts = []
    for _ in range(60):
        e.advance(30)
        texts += [n["detail"] for n in e.staffing_status()["needs"]]
        texts += [c["text"] for c in e.challenges_status()]
    texts += [d["text"] for d in e.decisions]
    texts += [x["text"] for x in e.log_entries if x["kind"] in ("dispatcher", "challenge")]
    assert [t for t in texts if DECIMAL_POINT.search(t)] == []
    assert any(re.search(r"\d,\d min", t) for t in texts)
    assert any(re.search(r"\d,\d oameni pe metru pătrat", t) for t in texts)
    # Numbers in the JSON fields stay numbers.
    assert all(isinstance(n["severity"], float) for n in e.staffing_status()["needs"])


GATE_CLOSURES = {  # one entrance, then both, closed by hand during the arrivals
    "19:00": [(WEST, False)],
    "19:40": [(WEST, True)],
    "20:30": [(WEST, False), (EAST, False)],
    "20:50": [(WEST, True), (EAST, True)],
}


@pytest.mark.parametrize("closures", [False, True], ids=["as-is", "gates-closed"])
@pytest.mark.parametrize("scenario", ["seara-provocari", "seara-demo", "seara-plina"])
def test_whole_evenings_stay_consistent(scenario, closures):
    e = make(scenario, dispatcher=True)
    marks = sorted({at(h) for h in GATE_CLOSURES} if closures else set())
    while e.t < e.end_t:
        step = min([m for m in marks if m > e.t] + [e.t + 1800])
        e.run_until(step)
        for gate_id, is_open in GATE_CLOSURES.get(e.local(), []) if closures else []:
            e.command({"cmd": "gate", "id": gate_id, "open": is_open})
        assert failures(e) == [], e.local()
        ids = [g.id for g in e._pending_groups]
        assert len(ids) == len(set(ids)), e.local()


# ---------------------------------------------------------------------- pure read-outs
#
# The server reads the engine every real second, at whatever simulated instant it is.
# A read that stores anything (even a float summed in two steps instead of one) makes the
# read evening drift away from the unread one, so every read-out must be a pure read.

NOT_STATE = {"world", "lineup", "scenario", "log_entries", "_consistency"}


def fingerprint(e) -> dict:
    """The engine's whole state, generators included, one hash per attribute. Left out:
    the shared map, lineup and scenario, the log, and the consistency check's own record
    (`check_consistency()` may update those two)."""
    return {
        k: hashlib.sha256(pickle.dumps(v, protocol=5)).hexdigest()
        for k, v in vars(e).items()
        if k not in NOT_STATE
    }


def changed(before: dict, after: dict) -> list[str]:
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def twin(e):
    """A full copy of a running engine that shares only the read-only map and lineup."""
    shared = {id(e.world): e.world, id(e.lineup): e.lineup, id(e.scenario): e.scenario}
    return copy.deepcopy(e, shared)


READ_INSTANTS = ("19:33", "20:46", "21:45", "22:33", "23:17", "00:25")  # a challenge live at each


@pytest.fixture(scope="module")
def busy_instants() -> dict:
    """`seara-provocari` at 7,3 s past a minute (between two dispatch cycles), each time
    with one of its challenges running."""
    e = make("seara-provocari")
    out = {}
    for hhmm in sorted(READ_INSTANTS, key=at):
        e.run_until(at(hhmm) + 7.3)
        assert any(c.state in ("open", "responding", "working") for c in e.challenges.values())
        out[hhmm] = twin(e)
    return out


def read_outs(e) -> dict:
    visitor = next(a.id for a in e.agents if a.kind == 0 and a.state not in (0, GONE))
    responder = next((a.id for a in e.staff_list if a.challenge is not None), e.staff_list[0].id)
    group = next(iter(e.groups))
    x, y = e._post_xy(("gate", 0))
    reads = {
        "status": lambda: e.status(),
        "staffing_status": lambda: e.staffing_status(),
        "challenges_status": lambda: e.challenges_status(),
        "queues_status": lambda: e.queues_status(),
        "frame": lambda: e.frame(),
        "frame_reported": lambda: e.frame(reported=True),
        "series_all": lambda: e.series(None),
        "series_keys": lambda: e.series(["coverage", "gate_diverted_person_minutes"]),
        "inspect_visitor": lambda: e.inspect({"agent": visitor}),
        "inspect_staff": lambda: e.inspect({"agent": responder}),
        "inspect_group": lambda: e.inspect({"group": group}),
        "inspect_gate": lambda: e.inspect({"gate": "poarta-vest"}),
        "inspect_zone": lambda: e.inspect({"zone": "arena"}),
        "inspect_path": lambda: e.inspect({"path": WORLD.edges[0].id}),
        "inspect_region": lambda: e.inspect({"region": {"x": x, "y": y, "r": 80}}),
        "hello": lambda: e.hello(),
        "check_consistency": lambda: e.check_consistency(),
    }
    if e.waves:
        wave = next(iter(e.waves))
        reads["inspect_wave"] = lambda: e.inspect({"wave": wave})
    return reads


READS = [
    "status",
    "staffing_status",
    "challenges_status",
    "queues_status",
    "frame",
    "frame_reported",
    "series_all",
    "series_keys",
    "inspect_visitor",
    "inspect_staff",
    "inspect_group",
    "inspect_gate",
    "inspect_zone",
    "inspect_path",
    "inspect_region",
    "hello",
    "check_consistency",
]


@pytest.mark.parametrize("read", READS)
def test_every_read_out_is_a_pure_read(busy_instants, read):
    for hhmm, base in busy_instants.items():
        e = twin(base)
        before = fingerprint(e)
        read_outs(e)[read]()
        assert changed(before, fingerprint(e)) == [], f"{read} at {hhmm}"


def test_a_wave_read_out_is_a_pure_read(busy_instants):
    e = twin(busy_instants["19:33"])
    before = fingerprint(e)
    read_outs(e)["inspect_wave"]()
    assert changed(before, fingerprint(e)) == []


def test_reading_the_status_every_second_does_not_change_the_evening():
    """Two runs of the same evening, one read like the server reads it (here every 0,773
    simulated seconds for 45 minutes, with five incidents being worked on), one never
    read: the same state at 23:30, staff histories included."""

    def build():
        e = make("seara-provocari", people=600, staff_medical=6, staff_security=14, seed=4242)
        e.run_until(at("19:00") + 3.7)
        for c in (
            {"cmd": "challenge", "kind": "medical", "zone": "beraria", "severity": 3},
            {"cmd": "challenge", "kind": "security", "zone": "scena-centrala", "guards": 5},
            {"cmd": "challenge", "kind": "medical", "at": [300, 376], "severity": 3},
            {"cmd": "challenge", "kind": "security", "gate": "poarta-vest", "guards": 6},
            {"cmd": "challenge", "kind": "security", "zone": "arena", "guards": 3},
        ):
            e.command(c)
        return e

    unread, read = build(), build()
    t = read.t
    while t < at("19:45"):
        t = min(at("19:45"), t + 0.773)
        unread.run_until(t)
        read.run_until(t)
        read.status()
    for e in (unread, read):
        e.run_until(at("23:30"))
    assert changed(fingerprint(unread), fingerprint(read)) == []
    assert [a.shift for a in unread.staff_list] == [a.shift for a in read.staff_list]
    assert unread.challenges_status() == read.challenges_status()


@pytest.mark.parametrize("action", ["dispatch", "release", "remove"])
def test_a_staff_command_with_a_repeated_id_is_refused_and_changes_nothing(action):
    e = sandbox(True)
    sid = staff(e, "securitate")[0].id
    command = {"cmd": "staff", "action": action, "ids": [sid, sid]}
    if action == "dispatch":
        command["zone"] = "beraria"
    before, log = fingerprint(e), list(e.command_log)
    with pytest.raises(CommandError, match="id repetat"):
        e.command(command)
    assert changed(before, fingerprint(e)) == [] and e.command_log == log
    e.command({**command, "ids": [sid]})  # the same command without the repeat is fine
    assert failures(e) == []


def test_reading_an_incident_as_its_first_responder_arrives_is_a_pure_read():
    """Between two cycles the stored `present` of an incident lags behind who is there: the
    read-out shows who is there now and stores nothing."""
    e = sandbox(True)
    cid = e.command({"cmd": "challenge", "kind": "medical", "zone": "beraria"})["challenge_id"]
    ch = e.challenges[cid]
    while not any(e.agents[s].at_post for s in ch.responders):
        e.advance(1)
    assert e.t % DISPATCH_INTERVAL_S and ch.present == 0  # arrived after the last cycle
    e.advance(3.3)
    before = fingerprint(e)
    shown = field(e, cid)
    assert changed(before, fingerprint(e)) == []
    assert shown["present"] == 1 and ch.present == 0 and 0 < shown["progress"] < 1
