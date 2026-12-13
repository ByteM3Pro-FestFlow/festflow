"""Staff orders: `staff_send` (by role and count) and `staff_free` (by order)."""

from __future__ import annotations

import contextlib
import math
import re

import pytest

from festflow_sim.engine import CommandError
from festflow_sim.engine.core import STAFF
from festflow_sim.engine.digest import state_digest
from festflow_sim.engine.orders import MAX_ORDER_COUNT, NEED_ROLES, PLACE_ROLES
from festflow_sim.operations import ROLE_OF, build_picture
from test_dispatch import field, park, sandbox, staff
from test_engine import WORLD, failures, make

EVENT = "8b0f4c1e-6f0a-4a57-9a3b-2c5d0e7f1a23"
VEST = {"kind": "gate", "id": "poarta-vest"}
EST = {"kind": "gate", "id": "poarta-est"}
ARENA = {"kind": "zone", "id": "arena"}
BERARIA = {"kind": "zone", "id": "beraria"}


def send(e, role: str, count: int, to: dict, order: str, origin: dict | None = None) -> dict:
    c = {"cmd": "staff_send", "role": role, "count": count, "to": to, "order": order}
    if origin is not None:
        c["from"] = origin
    return e.command(c)


def free(e, order: str) -> dict:
    return e.command({"cmd": "staff_free", "order": order})


def held(e, order: str) -> list:
    return [e.agents[i] for i in sorted(e.orders[order]["ids"])]


def refused(e, c: dict) -> CommandError:
    """The command is refused and nothing at all changes."""
    before = state_digest(e), list(e.command_log), e.staffing_status()
    with pytest.raises(CommandError) as caught:
        e.command(c)
    assert (state_digest(e), e.command_log, e.staffing_status()) == before
    error = caught.value
    text = str(error)
    assert 0 < len(text) <= 300
    labels = {a.label for a in e.agents if a.kind == STAFF}
    assert not any(label in text for label in labels), text
    assert not re.search(r"#\d", text), text
    return error


def settle(e, cycles: int = 20) -> None:
    for _ in range(cycles):
        e.advance(30)
        assert failures(e) == []


def start(e, **challenge) -> int:
    return e.command({"cmd": "challenge", **challenge})["challenge_id"]


# ---------------------------------------------------------------------- 1. who is free


def test_free_staff_is_patrol_and_surplus_never_pinned_walking_or_responding():
    e = sandbox(False)
    counts = e.staffing_status()["free"]
    # Eight guards on patrol; each gate asks for one and has two; the medics stand at
    # stages that need nobody.
    assert counts == {"poarta": 3, "securitate": 8, "medical": 2}
    assert [a.post for a in e.free_staff("securitate")] == [None] * 8
    # The surplus at a post is whoever the need does not count first: the pinned cover it.
    gate_pair = [a for a in staff(e, "poarta") if a.post == ("gate", 0)]
    assert [a for a in e.free_staff("poarta") if a.post == ("gate", 0)] == gate_pair[1:]
    e.command({"cmd": "staff", "action": "dispatch", "ids": [gate_pair[1].id], "gate": VEST["id"]})
    settle(e, 2)
    assert [a for a in e.free_staff("poarta") if a.post == ("gate", 0)] == gate_pair[:1]
    # Pinned on patrol is not free; someone walking is not free; a responder is not free.
    guard = staff(e, "securitate")[0]
    e.command({"cmd": "staff", "action": "dispatch", "ids": [guard.id], "zone": "arena"})
    assert guard not in e.free_staff("securitate") and not guard.at_post
    e.command({"cmd": "staff", "action": "release", "ids": [guard.id]})
    assert guard not in e.free_staff("securitate")  # still walking
    medic = staff(e, "medical")[0]
    start(e, kind="medical", zone="food-corner")
    e.command({"cmd": "staff", "action": "dispatch", "ids": [medic.id], "zone": "food-corner"})
    while not medic.at_post:
        settle(e, 1)
    assert medic.challenge is not None and medic not in e.free_staff("medical")
    assert e.staffing_status()["free"]["medical"] == 1


def test_the_place_roles_are_the_dispatchers_own():
    e = make("seara-provocari")
    seen: dict[str, set] = {}
    while e.t < 4 * 3600:
        e.advance(600)
        for need in e.needs.values():
            if need.kind in NEED_ROLES:
                seen.setdefault(need.kind, set()).add(tuple(need.roles))
    assert seen == {kind: {roles} for kind, roles in NEED_ROLES.items() if kind in seen}
    assert {"gate", "zone"} <= set(seen)
    for kind, roles in NEED_ROLES.items():
        extra = set(PLACE_ROLES[kind]) - set(roles)
        assert extra == ({"medical"} if kind == "zone" else set())


@pytest.mark.parametrize("dispatcher", [True, False])
def test_the_picture_counts_the_free_staff_as_the_engine_does(dispatcher):
    e = make("seara-provocari", dispatcher=dispatcher)
    n = 0
    while e.t < e.end_t - 600:
        e.advance(420)
        if n % 3 == 0 and e.t < e.end_t:
            with contextlib.suppress(CommandError):
                send(e, ["securitate", "poarta", "medical"][n % 9 // 3], 2, ARENA, f"o{n}")
        n += 1
        picture = build_picture(e, event_id=EVENT, run_id="x")
        pool = {row["role"]: row["free"] for row in picture["staff_pool"]}
        engine = {ROLE_OF[role]: count for role, count in e.staffing_status()["free"].items()}
        assert pool == engine, e.local()


# ---------------------------------------------------------------------- 2. sending


def test_send_takes_the_soonest_free_people_pins_them_and_the_dispatcher_leaves_them():
    e = sandbox(True)
    post = ("gate", WORLD.gate_index["poarta-vest"])
    free_guards = e.free_staff("securitate")
    expected = sorted(free_guards, key=lambda a: (e._walk_seconds(a, post), a.id))[:3]
    moves = e.staffing_status()["score"]["moves"]
    assert send(e, "securitate", 3, VEST, "o1") == {"moved": 3, "order": "o1"}
    people = held(e, "o1")
    assert sorted(a.id for a in expected) == [a.id for a in people]
    assert all(a.pinned and a.post == post and e.staff_order[a.id] == "o1" for a in people)
    assert e.staffing_status()["score"]["moves"] == moves + 3
    rows = {m["id"]: m for m in e.staffing_status()["staff"]}
    assert all(rows[a.id]["order"] == "o1" and rows[a.id]["pinned"] for a in people)
    assert [m["order"] for m in rows.values()].count(None) == len(rows) - 3
    assert e.staffing_status()["orders"] == [
        {"order": "o1", "t": 300.0, "to": VEST, "role": "securitate", "pinned": 3}
    ]
    assert e.staffing_status()["free"]["securitate"] == 5
    # A crowd elsewhere starves a need; the dispatcher covers it with others, never them.
    park(e, 900, "food-corner")
    for _ in range(40):
        e.advance(30)
        assert failures(e) == []
        assert all(a.pinned and a.post == post for a in people)
    assert all(a.at_post and a.lane for a in people)
    need = e.needs["zone:food-corner"]
    assert need.required >= 2 and need.present >= 1
    last = e.log_entries[-1] if e.log_entries else None
    assert last is not None


def test_the_log_and_the_reply_name_nobody():
    e = sandbox(True)
    before = len(e.log_entries)
    reply = send(e, "securitate", 2, VEST, "o1")
    reply.update(free(e, "o1"))
    text = " ".join(str(entry) for entry in e.log_entries[before:]) + str(reply)
    labels = {a.label for a in e.agents if a.kind == STAFF}
    assert not any(label in text for label in labels)
    assert "Ordin: 2 × securitate la Acces rapid Vest" in text


def test_a_medic_sent_to_wait_in_a_zone_answers_at_once():
    def response(prepositioned: bool) -> float:
        e = sandbox(True)
        if prepositioned:
            send(e, "medical", 1, BERARIA, "o1")
            settle(e, 30)
            medic = held(e, "o1")[0]
            assert medic.at_post and medic.post == ("zone", WORLD.zone_index["beraria"])
            free(e, "o1")
            settle(e, 10)  # released, they stay: nothing calls a medic home
            assert medic.at_post and medic.post == ("zone", WORLD.zone_index["beraria"])
        assert all(a.home != ("zone", WORLD.zone_index["beraria"]) for a in staff(e, "medical"))
        cid = start(e, kind="medical", zone="beraria")
        for _ in range(60):
            e.advance(30)
            if field(e, cid)["response_s"] is not None:
                break
        return field(e, cid)["response_s"]

    assert response(True) == 0
    assert response(False) >= 60


# ---------------------------------------------------------------------- 3. refusals


def test_one_more_than_are_free_is_refused_and_nothing_changes():
    e = sandbox(True)
    error = refused(
        e, {"cmd": "staff_send", "role": "securitate", "count": 9, "to": VEST, "order": "o1"}
    )
    assert error.code == "no_staff_available"
    assert "8" in str(error) and "9" in str(error)
    assert send(e, "securitate", 8, VEST, "o1")["moved"] == 8
    error = refused(
        e, {"cmd": "staff_send", "role": "securitate", "count": 1, "to": EST, "order": "o2"}
    )
    assert error.code == "no_staff_available"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"role": "bucatar"}, "invalid_command"),
        ({"role": None}, "invalid_command"),
        ({"count": 0}, "out_of_range"),
        ({"count": MAX_ORDER_COUNT + 1}, "out_of_range"),
        ({"count": 1.5}, "invalid_command"),
        ({"count": True}, "invalid_command"),
        ({"order": ""}, "invalid_command"),
        ({"order": 7}, "invalid_command"),
        ({"order": "old"}, "invalid_command"),
        ({"to": None}, "invalid_command"),
        ({"to": {"kind": "gate"}}, "invalid_command"),
        ({"to": {"kind": "gate", "id": "poarta-nord"}}, "unknown_place"),
        ({"to": {"kind": "zone", "id": "luna"}}, "unknown_place"),
        ({"to": {"kind": "path", "id": "aleea-care-nu-e"}}, "unknown_place"),
        ({"to": {"kind": "incident", "id": "incident-99"}}, "unknown_place"),
        ({"to": {"kind": "incident", "id": "incident-x"}}, "unknown_place"),
        ({"to": {"kind": "poi", "id": "bar-10"}}, "unsupported_place"),
        ({"to": {"kind": "planet", "id": "x"}}, "unsupported_place"),
        ({"role": "medical", "to": VEST}, "unsupported_place"),
        ({"role": "medical", "to": {"kind": "path", "id": WORLD.edges[0].id}}, "unsupported_place"),
        ({"from": {"kind": "incident", "id": "incident-1"}}, "unsupported_place"),
        ({"from": {"kind": "poi", "id": "bar-10"}}, "unsupported_place"),
        ({"from": {"kind": "gate", "id": "poarta-nord"}}, "unknown_place"),
        ({"from": VEST}, "invalid_command"),
        ({"from": ARENA}, "no_staff_available"),
    ],
)
def test_a_bad_order_is_refused_with_its_code_and_changes_nothing(change, code):
    e = sandbox(True)
    send(e, "securitate", 1, EST, "old")
    c = {"cmd": "staff_send", "role": "securitate", "count": 1, "to": VEST, "order": "new"}
    assert refused(e, {**c, **change}).code == code


def test_incident_places():
    e = sandbox(False)
    surge = start(e, kind="gate_surge", gate="poarta-est", count=300)
    medical = start(e, kind="medical", zone="beraria", severity=2)
    required = field(e, medical)["required"]
    assert required == 2
    c = {"cmd": "staff_send", "role": "medical", "count": 1, "order": "new"}
    # A surge is answered at the gate, not at the incident; a guard does not treat anyone.
    assert refused(e, {**c, "to": {"kind": "incident", "id": f"incident-{surge}"}}).code == (
        "unsupported_place"
    )
    place = {"kind": "incident", "id": f"incident-{medical}"}
    assert refused(e, {**c, "role": "securitate", "to": place}).code == "unsupported_place"
    assert refused(e, {**c, "count": 3, "to": place}).code == "conflict"
    # Sent by order they become its responders, and with the dispatcher off they resolve it.
    assert send(e, "medical", 2, place, "o1")["moved"] == 2
    medics = held(e, "o1")
    assert field(e, medical)["state"] == "responding"
    assert sorted(field(e, medical)["responders"]) == [a.id for a in medics]
    assert refused(e, {**c, "to": place}).code == "conflict"
    homes = {a.id: a.home for a in medics}
    for _ in range(120):
        e.advance(30)
        assert failures(e) == []
        if field(e, medical)["state"] in ("resolved", "failed"):
            break
    assert field(e, medical)["state"] == "resolved"
    # The incident is over: the order holds nobody, and they are on their way home.
    assert e.orders["o1"]["ids"] == set() and e.staff_order == {}
    assert all(not a.pinned and a.post == homes[a.id] for a in medics)
    assert refused(e, {"cmd": "staff_free", "order": "o1"}).code == "nothing_to_release"
    assert refused(e, {**c, "to": place}).code == "unknown_place"  # ended


def test_a_place_behind_a_closed_alley_is_unreachable():
    e = sandbox(True)
    gate = e.gates[WORLD.gate_index["poarta-vest"]]
    e.command({"cmd": "path", "id": WORLD.edges[gate.info.edge].id, "closed": True})
    error = refused(
        e, {"cmd": "staff_send", "role": "securitate", "count": 2, "to": VEST, "order": "o1"}
    )
    assert error.code == "unreachable"
    assert send(e, "securitate", 2, EST, "o1")["moved"] == 2


# ---------------------------------------------------------------------- 4. from a post


def test_from_a_post_takes_only_from_there_unpinned_first_then_an_older_order():
    e = sandbox(False)
    send(e, "securitate", 3, EST, "old")
    settle(e, 30)
    old = held(e, "old")
    assert all(a.at_post for a in old)
    gate_staff = [
        a for a in staff(e, "poarta") if a.post == ("gate", WORLD.gate_index["poarta-est"])
    ]
    by_hand = gate_staff[0]
    e.command({"cmd": "staff", "action": "dispatch", "ids": [by_hand.id], "gate": EST["id"]})
    settle(e, 2)
    # Gate staff at Est: one pinned by hand (never taken), one free.
    assert send(e, "poarta", 1, VEST, "p1", origin=EST)["moved"] == 1
    assert held(e, "p1") == [gate_staff[1]]
    error = refused(
        e,
        {"cmd": "staff_send", "role": "poarta", "count": 1, "to": VEST, "order": "p2", "from": EST},
    )
    assert error.code == "no_staff_available" and by_hand.pinned
    assert by_hand.post == ("gate", WORLD.gate_index["poarta-est"])
    # Guards at Est: all three held by the older order; two pass to the new one.
    assert send(e, "securitate", 2, ARENA, "new", origin=EST)["moved"] == 2
    moved = held(e, "new")
    assert len(moved) == 2 and set(moved) < set(old)
    assert held(e, "old") == [a for a in old if a not in moved]
    assert all(e.staff_order[a.id] == "new" and a.pinned for a in moved)
    assert free(e, "old") == {"released": 1}
    settle(e, 2)
    assert e.check_staffing()[0]


def test_nobody_leaves_a_gate_whose_wait_is_over_the_target():
    e = sandbox(False, gate_rate=4)
    start(e, kind="gate_surge", gate="poarta-est", count=600)
    for _ in range(40):
        e.advance(30)
        if e._gate_wait_s(e.gates[WORLD.gate_index["poarta-est"]]) > e.s["disp_gate_wait_s"]:
            break
    assert e._gate_wait_s(e.gates[WORLD.gate_index["poarta-est"]]) > e.s["disp_gate_wait_s"]
    c = {"cmd": "staff_send", "role": "poarta", "count": 1, "to": VEST, "order": "o1", "from": EST}
    assert refused(e, c).code == "post_locked"
    assert send(e, "poarta", 1, EST, "o1", origin=VEST)["moved"] == 1  # the other way is fine


def test_an_alley_is_a_place():
    e = sandbox(True)
    edge = next(i for i, x in enumerate(WORLD.edges) if WORLD.edge_len[i] > 40)
    place = {"kind": "path", "id": WORLD.edges[edge].id}
    assert send(e, "securitate", 2, place, "o1")["moved"] == 2
    settle(e, 30)
    people = held(e, "o1")
    assert all(a.at_post and a.post[:2] == ("point", edge) for a in people)
    assert send(e, "securitate", 1, VEST, "o2", origin=place)["moved"] == 1
    assert len(held(e, "o1")) == 1 and e.check_staffing()[0]


# ---------------------------------------------------------------------- 5. releasing


def test_release_with_the_dispatcher_on_lets_it_move_them_again():
    e = sandbox(True)
    send(e, "securitate", 3, VEST, "o1")
    settle(e, 30)
    people = held(e, "o1")
    assert free(e, "o1") == {"released": 3}
    assert all(not a.pinned and a.post == ("gate", 0) for a in people)  # they stay for now
    assert e.orders["o1"]["ids"] == set() and e.staffing_status()["orders"] == []
    settle(e, 20)
    assert all(a.post is None for a in people)  # the gate did not need them: back on patrol
    assert refused(e, {"cmd": "staff_free", "order": "o1"}).code == "nothing_to_release"
    assert refused(e, {"cmd": "staff_free", "order": "never"}).code == "nothing_to_release"
    assert refused(e, {"cmd": "staff_free", "order": None}).code == "invalid_command"


def test_release_with_the_dispatcher_off_sends_them_home_at_once():
    e = sandbox(False)
    send(e, "poarta", 1, VEST, "o1", origin=EST)
    settle(e, 30)
    person = held(e, "o1")[0]
    assert person.at_post and person.post == ("gate", 0) and person.home == ("gate", 1)
    assert free(e, "o1") == {"released": 1}
    assert person.post == person.home and not person.at_post and not person.pinned
    settle(e, 30)
    assert person.at_post


# ---------------------------------------------------------------------- 6. pins that end


def test_by_hand_dispatch_release_and_removal_take_people_out_of_their_order():
    e = sandbox(True)
    send(e, "securitate", 4, VEST, "o1")
    a, b, c, d = held(e, "o1")
    e.command({"cmd": "staff", "action": "dispatch", "ids": [a.id], "zone": "arena"})
    assert a.pinned and a.id not in e.staff_order
    e.command({"cmd": "staff", "action": "release", "ids": [b.id]})
    assert not b.pinned and b.id not in e.staff_order
    e.command({"cmd": "staff", "action": "remove", "ids": [c.id]})
    assert held(e, "o1") == [d]
    settle(e, 10)
    assert free(e, "o1") == {"released": 1}
    assert a.pinned  # pinned by hand: the order's release does not touch them
    settle(e, 10)


def test_after_the_end_of_the_evening_orders_are_refused_and_hold_nobody():
    e = sandbox(True)
    send(e, "securitate", 2, VEST, "o1")
    people = held(e, "o1")
    e.run_until(e.end_t)
    assert e.staff_order == {} and e.staffing_status()["orders"] == []
    assert not any(a.pinned for a in people)
    for c in (
        {"cmd": "staff_send", "role": "securitate", "count": 1, "to": VEST, "order": "o2"},
        {"cmd": "staff_free", "order": "o1"},
    ):
        with pytest.raises(CommandError) as caught:
            e.command(c)
        assert caught.value.code == "finished"


def test_every_other_refusal_of_the_engine_has_the_default_code():
    e = sandbox(True)
    with pytest.raises(CommandError) as caught:
        e.command({"cmd": "gate", "id": "poarta-nord", "open": True})
    assert caught.value.code == "invalid_command"
    assert CommandError("x").code == "invalid_command" and str(CommandError("x")) == "x"


# ---------------------------------------------------------------------- 7. a whole evening


def script(e) -> list[dict]:
    """Thirty orders over the evening, some of them bound to be refused."""
    gates = [g.info.id for g in e.gates]
    zones = [z.id for z in WORLD.zones]
    out = []
    for k in range(30):
        if k % 3 == 2:
            out.append({"cmd": "staff_free", "order": f"o{k - 2}"})
            continue
        role = ["securitate", "poarta", "medical", "securitate"][k % 4]
        to = (
            {"kind": "zone", "id": zones[k % len(zones)]}
            if role == "medical" or k % 2
            else {"kind": "gate", "id": gates[k % len(gates)]}
        )
        c = {"cmd": "staff_send", "role": role, "count": 1 + k % 4, "to": to, "order": f"o{k}"}
        if k % 5 == 0 and role != "medical":
            c["from"] = {"kind": "gate", "id": gates[(k + 1) % len(gates)]}
        out.append(c)
    return out


def run_with_orders(dispatcher: bool):
    e = make("seara-provocari", dispatcher=dispatcher)
    commands = script(e)
    step = (e.end_t - 1800) / len(commands)
    applied = refusals = 0
    for k, c in enumerate(commands):
        e.run_until(900 + k * step)
        try:
            e.command(c)
            applied += 1
        except CommandError as error:
            assert error.code in ("no_staff_available", "nothing_to_release", "post_locked")
            refusals += 1
        assert failures(e) == [], (k, e.local())
        assert e.check_staffing()[0], e.check_staffing()[1]
        for _ in range(4):
            e.advance(150)
            assert failures(e) == [], (k, e.local())
    e.run_until(e.end_t)
    assert failures(e) == []
    return e, applied, refusals


@pytest.mark.parametrize("dispatcher", [True, False])
def test_a_whole_evening_with_orders_stays_consistent_and_repeats(dispatcher):
    e, applied, refusals = run_with_orders(dispatcher)
    assert applied >= 12 and applied + refusals == 30
    assert len(e.command_log) == applied
    again, applied_again, _ = run_with_orders(dispatcher)
    assert applied_again == applied and state_digest(again) == state_digest(e)
    assert e.staff_order == {}
    assert math.isfinite(e.staffing_status()["score"]["uncovered_staff_minutes"])


def test_an_evening_without_orders_is_the_evening_of_before():
    """The baselines and the golden files pin the figures; here: the new fields stay empty
    and the read-outs do not move anything."""
    e = make("seara-mica")
    e.run_until(2 * 3600 + 15)
    before = state_digest(e)
    status = e.staffing_status()
    assert status["orders"] == [] and e.orders == {} and e.staff_order == {}
    assert set(status["free"]) == {"poarta", "securitate", "medical"}
    assert all(m["order"] is None for m in status["staff"])
    e.free_staff("poarta")
    e.orders_status()
    assert state_digest(e) == before
