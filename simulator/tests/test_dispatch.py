"""The automatic dispatcher and the challenges: needs, decisions, outcomes."""

from __future__ import annotations

import json
import random

import pytest

from festflow_sim.engine import CommandError
from festflow_sim.engine.core import GONE, STAFF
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
    assert set(staffing) == {"auto", "staff", "needs", "decisions", "score"}
    assert staffing["auto"] is True and len(staffing["staff"]) == 16
    for row in staffing["staff"]:
        assert set(row) == {
            "id",
            "role",
            "label",
            "state",
            "pinned",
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
