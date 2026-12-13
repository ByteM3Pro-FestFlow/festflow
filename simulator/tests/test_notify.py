"""Notifications to visitors (`notify`): who is reached, who reacts, what is refused."""

from __future__ import annotations

import pytest

from festflow_sim.engine import CommandError
from festflow_sim.engine.core import APPROACH, GONE, QUEUE, VISITOR
from festflow_sim.engine.digest import state_digest
from festflow_sim.engine.notify import FAV_GUARD_S, REACT_SHARE, TEXT_MAX
from festflow_sim.engine.queues import KINDS
from test_dispatch import park
from test_engine import WORLD, empty, failures, make

MUSEUM = "muzeul-planetelor"
BERARIA = "beraria"


def zone(zone_id: str) -> int:
    return WORLD.zone_index[zone_id]


def inside(e) -> list:
    return [
        a for a in e.agents if a.kind == VISITOR and a.arrived_t is not None and a.state != GONE
    ]


def notify(e, audience: dict, suggest: dict | None = None, **more) -> dict:
    c = {"cmd": "notify", "audience": audience, **more}
    if suggest is not None:
        c["suggest"] = suggest
    return e.command(c)


def refused(e, c: dict) -> CommandError:
    before = state_digest(e), len(e.log_entries), len(e.notifications)
    with pytest.raises(CommandError) as caught:
        e.command(c)
    assert (state_digest(e), len(e.log_entries), len(e.notifications)) == before
    assert 0 < len(str(caught.value)) <= 300
    return caught.value


@pytest.fixture(scope="module")
def evening():
    """A real evening at 20:30, never changed: each test works on its own copy."""
    e = make("seara-provocari")
    e.run_until(3.5 * 3600)
    return e


def copy_of(evening):
    e = make("seara-provocari")
    e.run_until(evening.t)
    assert state_digest(e) == state_digest(evening)
    return e


def settle(e, minutes: int) -> None:
    for _ in range(minutes):
        e.advance(60)
        assert failures(e) == []


# ---------------------------------------------------------------------- who is reached


def test_only_phones_with_the_app_in_the_audience_are_reached(evening):
    e = copy_of(evening)
    people = inside(e)
    in_zone = [a for a in people if a.zone == zone(BERARIA)]
    assert len(in_zone) > 50 and any(not a.app for a in in_zone)
    before = state_digest(e)
    result = notify(e, {"zone": BERARIA}, text="Doar o informare")
    assert result == {
        "notification_id": 1,
        "notified": sum(1 for a in in_zone if a.app),
        "groups": 0,
        "reacted": 0,
    }
    # Information only: no draw, nobody moves; the engine only remembers it was sent.
    assert e.notify_rng.getstate() == make("seara-provocari").notify_rng.getstate()
    assert e.notifications[-1]["text"] == "Doar o informare" and state_digest(e) != before
    assert notify(e, {"all": True})["notified"] == sum(1 for a in people if a.app)
    entry = e.log_entries[-1]
    assert entry["kind"] == "notify" and "toată incinta" in entry["text"]


def test_a_stand_a_region_and_a_gate_audience(evening):
    e = copy_of(evening)
    stand = next(p for p in e.stands if p.zone_id == "arena" and p.category == "drink")
    x, y = stand.position
    r = KINDS[stand.category]["reach_m"]
    people = inside(e)
    idx = [a.id for a in people if e.ONMAP[a.id]]
    import numpy as np

    px, py = e.positions(np.array(idx))
    near = {
        i for i, ax, ay in zip(idx, px, py, strict=True) if (ax - x) ** 2 + (ay - y) ** 2 <= r * r
    }
    expected = sum(1 for i in near if e.agents[i].app)
    assert expected > 0
    assert notify(e, {"stand": f"senzor-{stand.id}"})["notified"] == expected
    assert notify(e, {"region": {"x": x, "y": y, "r": r}})["notified"] == expected
    gi = WORLD.gate_index["poarta-est"]
    waiting = [
        a
        for g in e.groups.values()
        if g.gate == gi and g.profile != "no_show"
        for a in g.members
        if a.kind == VISITOR
        and a.arrived_t is None
        and (a.state == QUEUE or (a.state == APPROACH and e.t <= g.arrive_t <= e.t + 1800))
    ]
    assert notify(e, {"gate": "poarta-est"})["notified"] == sum(1 for a in waiting if a.app)


def test_without_the_app_nobody_is_reached_and_the_evening_is_the_one_without_it():
    def run(send: bool):
        e, _ = crowd()
        for a in e.agents:
            a.app = False
        if send:
            result = notify(e, {"all": True}, {"zone": MUSEUM}, share=1.0)
            assert result == {"notification_id": 1, "notified": 0, "groups": 0, "reacted": 0}
        settle(e, 5)
        return list(e.zone_people), e.frame(reported=True), e.notify_rng.getstate()

    assert run(True) == run(False)


# ---------------------------------------------------------------------- who reacts


def crowd(**settings):
    """An empty site with a crowd standing in Berărie, all with the app, free to decide
    from this instant: they were held there by hand and have just been released."""
    e = empty(app_share=1.0, **settings)
    wave = park(e, 600, BERARIA)
    settle(e, 3)
    e.command({"cmd": "direct", "target": {"wave": wave}, "action": "release"})
    return e, wave


def test_share_zero_moves_nobody_and_share_one_moves_every_eligible_group():
    e, _ = crowd()
    here = [a for a in inside(e) if a.zone == zone(BERARIA)]
    assert len(here) >= 300
    result = notify(e, {"zone": BERARIA}, {"zone": MUSEUM}, share=0.0)
    assert result["notified"] == len(here) and result["groups"] == 0
    groups = {a.group.id: a.group for a in here}
    eligible = [g for g in groups.values() if e._notify_eligible(g, zone(MUSEUM))]
    assert len(eligible) >= 0.9 * len(groups)
    result = notify(e, {"zone": BERARIA}, {"zone": MUSEUM}, share=1.0, text="Muzeul este liber")
    assert result["groups"] == len(eligible)
    assert result["reacted"] == sum(e._notify_group_inside(g) for g in eligible)
    # They walk there as free agents: nobody is directed by hand, and they arrive.
    movers = [a for g in eligible for a in g.members]
    assert not any(a.manual is not None for a in movers)
    assert all(any("Notificare: merge la" in text for _, text in a.history) for a in movers)
    settle(e, 12)
    # Against the same crowd left alone: far more of them are in the museum.
    alone, _ = crowd()
    settle(alone, 12)
    assert e.zone_people[zone(MUSEUM)] >= 0.8 * len(movers)
    assert e.zone_people[zone(MUSEUM)] >= alone.zone_people[zone(MUSEUM)] + 0.5 * len(movers)


def test_the_default_share_moves_about_that_share_of_the_groups():
    e, _ = crowd()
    here = [a for a in inside(e) if a.zone == zone(BERARIA)]
    groups = {a.group.id for a in here}
    result = notify(e, {"zone": BERARIA}, {"zone": MUSEUM})
    # About 250 groups: the binomial spread at 0.35 is 3 points; allow three of them.
    assert len(groups) >= 200
    assert abs(result["groups"] / len(groups) - REACT_SHARE) < 0.09
    assert e.notifications[-1]["groups"] == result["groups"]


def test_one_draw_per_reached_group_whatever_happens_to_it():
    e, _ = crowd()
    here = [a for a in inside(e) if a.zone == zone(BERARIA)]
    groups = {a.group.id for a in here}
    import random

    twin = random.Random()
    twin.setstate(e.notify_rng.getstate())
    notify(e, {"zone": BERARIA}, {"zone": MUSEUM})
    for _ in groups:
        twin.random()
    assert twin.getstate() == e.notify_rng.getstate()


def test_people_directed_by_hand_or_leaving_do_not_react():
    e, wave = crowd()
    e.command({"cmd": "direct", "target": {"wave": wave}, "action": "goto", "zone": BERARIA})
    result = notify(e, {"zone": BERARIA}, {"zone": MUSEUM}, share=1.0)
    assert result["notified"] > 0 and result["groups"] == 0
    e.command({"cmd": "direct", "target": {"wave": wave}, "action": "release"})
    for g in e.groups.values():
        g.leave_t = e.t - 1
    assert notify(e, {"zone": BERARIA}, {"zone": MUSEUM}, share=1.0)["groups"] == 0


def test_fans_keep_their_concert(evening):
    e = copy_of(evening)
    arena = zone("arena")
    fans = {
        a.group.id: a.group
        for a in inside(e)
        if a.zone == arena and a.app and a.group.ticket and a.group.favs
    }
    committed = [
        g
        for g in fans.values()
        if (p := e._next_fav(g)) is not None and p.start_t - e.t < FAV_GUARD_S
    ]
    assert len(committed) >= 20
    notify(e, {"zone": "arena"}, {"zone": MUSEUM}, share=1.0)
    assert all(g.first_goal is None and g.goal.zone == arena for g in committed)
    assert all(
        not any("Notificare" in text for _, text in a.history) for g in committed for a in g.members
    )


def test_a_zone_the_group_cannot_use_is_not_followed(evening):
    e = copy_of(evening)
    without = [a for a in inside(e) if a.zone == zone(BERARIA) and not a.group.ticket]
    assert without
    notify(e, {"zone": BERARIA}, {"zone": "arena"}, share=1.0)
    assert not any("Notificare" in text for a in without for _, text in a.history)


# ---------------------------------------------------------------------- refusals


@pytest.mark.parametrize(
    ("c", "code"),
    [
        ({"audience": None}, "invalid_command"),
        ({"audience": {}}, "invalid_command"),
        ({"audience": {"zone": BERARIA, "all": True}}, "invalid_command"),
        ({"audience": {"planet": "x"}}, "invalid_command"),
        ({"audience": {"all": False}}, "invalid_command"),
        ({"audience": {"zone": "luna"}}, "unknown_place"),
        ({"audience": {"zone": ["x"]}}, "unknown_place"),
        ({"audience": {"stand": "senzor-nu-exista"}}, "unknown_place"),
        ({"audience": {"stand": "bar-10"}}, "unknown_place"),
        ({"audience": {"gate": "poarta-nord"}}, "unknown_place"),
        ({"audience": {"gate": "poarta-arena"}}, "unsupported_place"),
        ({"audience": {"region": {"x": 1}}}, "invalid_command"),
        ({"audience": {"all": True}, "share": 1.5}, "out_of_range"),
        ({"audience": {"all": True}, "share": "mult"}, "out_of_range"),
        ({"audience": {"all": True}, "text": "x" * (TEXT_MAX + 1)}, "invalid_command"),
        ({"audience": {"all": True}, "text": 5}, "invalid_command"),
        ({"audience": {"all": True}, "suggest": {}}, "invalid_command"),
        ({"audience": {"all": True}, "suggest": {"zone": "luna"}}, "unknown_place"),
        ({"audience": {"zone": BERARIA}, "suggest": {"zone": BERARIA}}, "unsupported_place"),
        ({"audience": {"all": True}, "suggest": {"gate": "poarta-est"}}, "unsupported_place"),
        (
            {"audience": {"gate": "poarta-est"}, "suggest": {"gate": "poarta-vest"}},
            "unsupported_place",
        ),
        ({"audience": {"gate": "poarta-est"}, "suggest": {"zone": BERARIA}}, "unsupported_place"),
        ({"audience": {"all": True}, "suggest": {"zone": "sala-comedie"}}, "conflict"),
    ],
)
def test_a_bad_notification_is_refused_with_its_code_and_changes_nothing(evening, c, code):
    e = evening  # refusals leave it as it was, so the shared evening is safe to use
    closed = e.zone_closed[zone("sala-comedie")]
    e.zone_closed[zone("sala-comedie")] = True
    try:
        assert refused(e, {"cmd": "notify", **c}).code == code
    finally:
        e.zone_closed[zone("sala-comedie")] = closed


def test_a_stand_on_the_promenade_cannot_be_proposed_and_one_in_a_zone_means_its_zone(evening):
    e = copy_of(evening)
    outside = next(p for p in e.stands if p.zone_id not in WORLD.zone_index)
    assert (
        refused(
            e,
            {
                "cmd": "notify",
                "audience": {"all": True},
                "suggest": {"stand": f"senzor-{outside.id}"},
            },
        ).code
        == "unsupported_place"
    )
    bar = next(p for p in e.stands if p.zone_id == BERARIA)
    result = notify(e, {"zone": "food-corner"}, {"stand": f"senzor-{bar.id}"}, share=1.0)
    assert result["groups"] > 0
    assert "Berăria" in e.log_entries[-1]["text"]


def test_after_the_end_of_the_evening_it_is_refused():
    e = empty()
    e.run_until(e.end_t)
    with pytest.raises(CommandError) as caught:
        notify(e, {"all": True})
    assert caught.value.code == "finished"


# ---------------------------------------------------------------------- the evening


def test_the_same_notification_at_the_same_time_gives_the_same_evening(evening):
    def run():
        e = copy_of(evening)
        result = notify(e, {"all": True}, {"zone": MUSEUM}, text="Muzeul Planetelor este liber")
        settle(e, 30)
        return result, state_digest(e), e.zone_people[zone(MUSEUM)]

    first, second = run(), run()
    assert first == second
    assert first[0]["groups"] >= 50 and first[2] > evening.zone_people[zone(MUSEUM)] + 100


def test_twice_is_twice(evening):
    e = copy_of(evening)
    a = notify(e, {"zone": BERARIA}, {"zone": MUSEUM})
    b = notify(e, {"zone": BERARIA}, {"zone": MUSEUM})
    assert [n["id"] for n in e.notifications] == [a["notification_id"], b["notification_id"]]
    assert b["notification_id"] == a["notification_id"] + 1


def test_an_evening_without_notifications_never_draws(evening):
    assert evening.notifications == []
    assert evening.notify_rng.getstate() == make("seara-provocari").notify_rng.getstate()
