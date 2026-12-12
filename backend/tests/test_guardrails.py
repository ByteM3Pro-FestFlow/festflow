"""Limitele agentului (`festflow.services.guardrails`): funcții pure, fără bază de date.

Fiecare rând din tabelele regulilor are un test; valorile așteptate sunt calculate de mână, în
comentarii. „Acum” este 21:10 pe ceasul evenimentului, iar tabloul este de la 21:00.
"""

import ast
import os
import random
import socket
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from pydantic import TypeAdapter

from festflow import schemas
from festflow.services import guardrails
from festflow.services.guardrails import Limits, Past

BACKEND = Path(__file__).parents[1]
MODULE = BACKEND / "festflow" / "services" / "guardrails.py"

AS_OF = datetime(2025, 7, 12, 21, 0, tzinfo=UTC)
NOW = AS_OF + timedelta(minutes=10)
LIMITS = Limits()
COMMAND = UUID("0b9d7a3e-4c1f-4e2a-9f3b-2d5e6a7b8c9d")
ACTION = TypeAdapter(schemas.Action)

STATUSES = [
    "proposed", "executing", "applied", "undoing", "undone", "refused", "failed", "rejected",
    "expired",
]  # fmt: skip
EVENTS = [
    "sent", "guardrail_refused", "rejected", "expired", "result_applied", "result_refused",
    "no_result", "undo_sent", "undo_applied", "undo_refused", "undo_no_result",
]  # fmt: skip


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def ref(kind, id):
    return {"kind": kind, "id": id}


def act(kind, **fields):
    """O acțiune din contract, citită exact ca de pe rețea (`from` cu numele lui de acolo)."""
    return ACTION.validate_python({"kind": kind, **fields})


def move(count=1, role="gate", to=("gate", "poarta-est"), source=None):
    fields = {"role": role, "count": count, "to": ref(*to)}
    if source is not None:
        fields["from"] = ref(*source)
    return act("move_staff", **fields)


def notify(target=("poi", "food-corner-bar"), suggest=None):
    fields = {"target": ref(*target), "message": "Coada este mai scurtă la barul de lângă scenă."}
    if suggest is not None:
        fields["suggest"] = ref(*suggest)
    return act("notify_visitors", **fields)


def past(
    action,
    status="executing",
    at=NOW - timedelta(hours=1),
    undo=False,
    effect=None,
    shown=False,
    undone_at=None,
):
    return Past(
        action=action,
        status=status,
        at=at,
        undo=undo,
        effect=effect,
        shown=shown,
        undone_at=undone_at,
    )


def totals():
    return {
        "coverage_mean": 1.0, "uncovered_staff_minutes": 0.0, "max_gate_wait_seconds": 0,
        "incidents_resolved": 0, "incidents_failed": 0, "moves": 0,
    }  # fmt: skip


def incident(id, kind, state="open"):
    return {
        "id": id, "kind": kind, "label": "Incident", "state": state, "opened_at": stamp(AS_OF),
        "required": 2, "present": 0, "responding": 0,
    }  # fmt: skip


def staffing(kind, id, name, **present):
    staff = [{"role": role, "present": count, "en_route": 0} for role, count in present.items()]
    total = sum(present.values())
    return {
        "place": {"kind": kind, "id": id, "name": name}, "required": total, "present": total,
        "en_route": 0, "pinned": 0, "shortfall": 0, "severity": 0.0, "staff": staff,
    }  # fmt: skip


def gate(id, name, open=True, base_lanes=2):
    return {
        "gate_id": id, "name": name, "open": open, "lanes": base_lanes, "base_lanes": base_lanes,
        "staff": 3,
        "queue": 10, "wait_seconds": 60, "entries_5m": 30,
    }  # fmt: skip


def picture(**changes):
    """Tabloul de la 21:00.

    Poarta Vest e deschisă, cu 3 angajați de poartă și 2 de pază; dispecerul cere minimum 2 pe o
    poartă deschisă, deci de acolo poate pleca 1 angajat de poartă. Poarta Est e închisă, cu 2
    angajați de poartă. Berăria are 2 de pază și 1 medical. Liberi: 6 de poartă, 2 de pază și
    niciun medical (rolul lipsește din rezervă).
    """
    data = {
        "event_id": "nibiru-demo",
        "run_id": "rulare-1",
        "as_of": stamp(AS_OF),
        "dispatcher": {
            "enabled": True,
            "gate_target_wait_seconds": 300,
            "gate_lane_rate_per_minute": 10.0,
            "gate_min_staff": 2,
            "gate_max_staff": 8,
        },
        "gates": [
            gate("poarta-vest", "Acces rapid Vest"),
            gate("poarta-est", "Acces rapid Est", False),
        ],
        "posts": [
            staffing("gate", "poarta-vest", "Acces rapid Vest", gate=3, security=2),
            staffing("gate", "poarta-est", "Acces rapid Est", gate=2),
            staffing("zone", "beraria", "Berăria Nibiru", security=2, medical=1),
        ],
        "incidents": [
            incident("incident-1", "medical"),
            incident("incident-2", "security", "responding"),
            incident("incident-3", "gate_surge"),
            incident("incident-4", "crowd"),
            incident("incident-5", "staff_shortage"),
            incident("incident-6", "gate_failure", "working"),
            incident("incident-7", "medical", "resolved"),
            incident("incident-8", "security", "failed"),
        ],
        "staff_pool": [
            {"role": "gate", "total": 10, "free": 6, "pinned": 0},
            {"role": "security", "total": 6, "free": 2, "pinned": 0},
        ],
        "stands": [{"poi_id": "food-corner-bar", "open": True, "servers": 3}],
        "score": {
            "now": {"coverage": 1.0, "needs_open": 0, "staff_shortfall": 0, "incidents_open": 0},
            "live": totals(),
        },
    }
    data.update(changes)
    # `None` înseamnă că tabloul nu are câmpul (contractul nu are `null`).
    data = {name: value for name, value in data.items() if value is not None}
    return schemas.OperationsUpdate.model_validate(data)


PICTURE = picture()


def refused(action, past_actions=(), pic=PICTURE, fresh=True, now=NOW, limits=LIMITS):
    result = guardrails.check(action, pic, fresh, list(past_actions), now, limits)
    return None if result is None else result.code


# --- autonomy ---


@pytest.mark.parametrize(
    ("to", "expected"),
    [
        (("gate", "poarta-est"), "automatic"),
        (("zone", "beraria"), "automatic"),
        (("path", "poarta-vest--j-nord-vest"), "automatic"),
        (("incident", "incident-1"), "needs_acceptance"),
        (("incident", "incident-2"), "needs_acceptance"),
        (("incident", "incident-3"), "automatic"),
        (("incident", "incident-4"), "automatic"),
        (("incident", "incident-5"), "automatic"),
        (("incident", "incident-6"), "automatic"),
        (("incident", "incident-99"), "needs_acceptance"),
        (("poi", "food-corner-bar"), "needs_acceptance"),
    ],
)
def test_autonomy_of_move_staff(to, expected):
    assert guardrails.autonomy(move(to=to), PICTURE) == expected


def test_autonomy_of_move_staff_to_an_incident_without_picture():
    assert guardrails.autonomy(move(to=("incident", "incident-3")), None) == "needs_acceptance"


def test_autonomy_of_move_staff_to_a_gate_without_picture():
    assert guardrails.autonomy(move(to=("gate", "poarta-est")), None) == "automatic"


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        (act("release_staff", command_id=str(COMMAND)), "automatic"),
        (act("set_gate_lanes", gate_id="poarta-vest", lanes=3), "automatic"),
        (act("set_stand_servers", poi_id="food-corner-bar", servers=4), "automatic"),
        (act("set_gate_open", gate_id="poarta-vest", open=False), "needs_acceptance"),
        (act("set_stand_open", poi_id="food-corner-bar", open=False), "needs_acceptance"),
        (act("set_zone_closed", zone_id="beraria", closed=True), "needs_acceptance"),
        (
            act("set_path_closed", path_id="poarta-vest--j-nord-vest", closed=True),
            "needs_acceptance",
        ),
        (notify(), "needs_acceptance"),
        (act("set_dispatcher", enabled=False), "needs_acceptance"),
        (SimpleNamespace(kind="close_festival"), "needs_acceptance"),
    ],
)
def test_autonomy_of_other_kinds(action, expected):
    assert guardrails.autonomy(action, PICTURE) == expected


# --- route ---


@pytest.mark.parametrize(
    ("autonomy", "mode", "expected"),
    [
        ("automatic", "autonomous", "execute"),
        ("needs_acceptance", "autonomous", "propose"),
        ("automatic", "supervised", "propose"),
        ("needs_acceptance", "supervised", "propose"),
        ("automatic", "off", "propose"),
        ("needs_acceptance", "off", "propose"),
    ],
)
def test_route(autonomy, mode, expected):
    assert guardrails.route(autonomy, mode) == expected


# --- G1: tabloul ---


def test_g1_refuses_without_picture():
    assert refused(move(), pic=None) == "stale_picture"


def test_g1_refuses_a_stale_picture():
    assert refused(act("set_dispatcher", enabled=False), fresh=False) == "stale_picture"


def test_g1_passes_a_fresh_picture():
    assert refused(act("set_dispatcher", enabled=False)) is None


@pytest.mark.parametrize("pic", [None, PICTURE])
def test_g1_never_refuses_release_staff(pic):
    assert refused(act("release_staff", command_id=str(COMMAND)), pic=pic, fresh=False) is None


# --- G2: locuri ---


@pytest.mark.parametrize(
    "action",
    [
        move(to=("gate", "poarta-nord")),
        move(source=("gate", "poarta-nord"), to=("zone", "beraria")),
        move(to=("incident", "incident-99")),
        move(to=("incident", "incident-7"), role="medical"),
        move(to=("incident", "incident-8"), role="security"),
        move(to=("poi", "toaleta-vest")),
        act("set_gate_lanes", gate_id="poarta-nord", lanes=3),
        act("set_gate_open", gate_id="poarta-nord", open=False),
        act("set_stand_servers", poi_id="toaleta-vest", servers=2),
        act("set_stand_open", poi_id="toaleta-vest", open=False),
        notify(target=("poi", "toaleta-vest")),
        notify(target=("gate", "poarta-nord")),
        notify(target=("incident", "incident-7")),
        notify(suggest=("gate", "poarta-nord")),
    ],
)
def test_g2_refuses_an_unknown_place(action):
    assert refused(action) == "unknown_place"


@pytest.mark.parametrize(
    "action",
    [
        move(to=("gate", "poarta-est")),
        move(to=("incident", "incident-3")),
        move(to=("incident", "incident-6")),
        move(to=("zone", "zona-inexistenta")),
        move(to=("path", "nu-exista--nici-asta")),
        act("set_gate_lanes", gate_id="poarta-vest", lanes=3),
        act("set_stand_servers", poi_id="food-corner-bar", servers=2),
        act("set_zone_closed", zone_id="zona-inexistenta", closed=True),
        act("set_path_closed", path_id="nu-exista--nici-asta", closed=True),
        notify(target=("zone", "zona-inexistenta"), suggest=("gate", "poarta-vest")),
        notify(target=("incident", "incident-4"), suggest=("poi", "food-corner-bar")),
    ],
)
def test_g2_passes_known_places_and_does_not_check_zones_or_paths(action):
    assert refused(action) is None


def test_g2_a_gate_only_in_posts_is_unknown():
    # F11: o poartă există doar dacă este în `gates`.
    posts = [staffing("gate", "poarta-nord", "Poarta Nord", gate=3)]
    pic = picture(posts=posts)
    assert refused(move(to=("gate", "poarta-nord")), pic=pic) == "unknown_place"
    assert (
        refused(act("set_gate_lanes", gate_id="poarta-nord", lanes=2), pic=pic) == "unknown_place"
    )


def test_g2_refuses_a_stand_when_the_picture_has_no_stands():
    assert refused(notify(), pic=picture(stands=None)) == "unknown_place"


# --- G3: câți pleacă deodată ---


def test_g3_passes_exactly_the_maximum():
    assert refused(move(count=4)) is None


def test_g3_refuses_one_over_the_maximum():
    assert refused(move(count=5)) == "max_staff_per_move"


def test_g3_follows_the_limit_given():
    assert refused(move(count=2), limits=Limits(max_staff_per_move=1)) == "max_staff_per_move"


# --- G4: minimul la post ---


def test_g4_leaves_exactly_the_dispatcher_minimum_at_an_open_gate():
    # 3 angajați de poartă, minimum max(1, 2) = 2: pleacă 1, rămân 2.
    assert refused(move(source=("gate", "poarta-vest"), to=("zone", "beraria"))) is None


def test_g4_refuses_one_under_the_dispatcher_minimum_at_an_open_gate():
    # Pleacă 2, rămâne 1 < 2.
    action = move(count=2, source=("gate", "poarta-vest"), to=("zone", "beraria"))
    assert refused(action) == "min_staff_at_post"


def test_g4_uses_the_limit_when_it_is_above_the_dispatcher_minimum():
    # Minimul din limite 3 > 2 al dispecerului: din 3 nu poate pleca niciunul.
    limits = Limits(min_staff_at_post={"gate": 3, "security": 1, "medical": 1})
    action = move(source=("gate", "poarta-vest"), to=("zone", "beraria"))
    assert refused(action, limits=limits) == "min_staff_at_post"


def test_g4_ignores_the_dispatcher_at_a_closed_gate():
    # Poarta Est e închisă: 2 angajați de poartă, minimum 1, deci pleacă 1.
    assert refused(move(source=("gate", "poarta-est"), to=("zone", "beraria"))) is None
    action = move(count=2, source=("gate", "poarta-est"), to=("zone", "beraria"))
    assert refused(action) == "min_staff_at_post"


def test_g4_ignores_the_dispatcher_for_other_roles_at_an_open_gate():
    # 2 de pază la Poarta Vest, minimum 1: pleacă 1, nu 2.
    action = move(role="security", source=("gate", "poarta-vest"), to=("zone", "beraria"))
    assert refused(action) is None
    action = move(count=2, role="security", source=("gate", "poarta-vest"), to=("zone", "beraria"))
    assert refused(action) == "min_staff_at_post"


def test_g4_at_a_zone():
    # Berăria: 2 de pază, minimum 1.
    assert refused(move(role="security", source=("zone", "beraria"))) is None
    assert (
        refused(move(count=2, role="security", source=("zone", "beraria"))) == "min_staff_at_post"
    )


def test_g4_counts_zero_for_a_role_missing_from_the_post():
    # Niciun angajat de poartă în Berărie: 0 − 1 < 1.
    assert refused(move(source=("zone", "beraria"))) == "min_staff_at_post"


def test_g4_counts_zero_for_a_post_missing_from_the_picture():
    # Aleea nu are rând în `posts`.
    assert refused(move(source=("path", "poarta-vest--j-nord-vest"))) == "min_staff_at_post"


def test_g4_matches_the_post_by_kind_and_id():
    # Un post `zone` cu id-ul porții nu este poarta.
    posts = [staffing("zone", "poarta-vest", "Zona", gate=5)]
    action = move(source=("gate", "poarta-vest"), to=("zone", "beraria"))
    assert refused(action, pic=picture(posts=posts)) == "min_staff_at_post"


SOURCE = ("gate", "poarta-vest")
OUT = move(source=SOURCE, to=("zone", "beraria"))


def test_g4_subtracts_executing_moves_out():
    # 3 − 1 deja plecat = 2; încă 1 ar lăsa 1 < 2.
    assert refused(OUT, [past(OUT)]) == "min_staff_at_post"


@pytest.mark.parametrize("status", ["applied", "undoing", "undone"])
def test_g4_subtracts_moves_the_picture_does_not_show(status):
    # F3: 3 la o poartă deschisă, minimum 2; prima mutare nu se vede în tablou, deci a doua
    # ar lăsa 1. Oamenii eliberați nu se întorc neapărat la post.
    assert refused(OUT, [past(OUT, status, at=AS_OF - timedelta(hours=1))]) == "min_staff_at_post"


@pytest.mark.parametrize("status", ["applied", "undoing", "undone"])
def test_g4_does_not_subtract_moves_the_picture_shows(status):
    assert refused(OUT, [past(OUT, status, shown=True)]) is None


def test_g4_does_not_compare_at_with_as_of():
    # F3: `at == as_of` nu înseamnă că tabloul o arată; doar `shown` o spune.
    assert refused(OUT, [past(OUT, "applied", at=AS_OF)]) == "min_staff_at_post"
    assert (
        refused(OUT, [past(OUT, "applied", at=AS_OF - timedelta(hours=2))]) == "min_staff_at_post"
    )


def test_g4_an_executing_move_counts_even_when_marked_shown():
    assert refused(OUT, [past(OUT, "executing", shown=True)]) == "min_staff_at_post"


@pytest.mark.parametrize("status", ["proposed", "refused", "failed", "rejected", "expired"])
def test_g4_ignores_moves_that_did_not_leave(status):
    assert refused(OUT, [past(OUT, status)]) is None


def test_g4_ignores_moves_of_another_role_or_from_another_post():
    other_role = move(role="security", source=SOURCE, to=("zone", "beraria"))
    other_post = move(source=("gate", "poarta-est"), to=("zone", "beraria"))
    pool_other_role = move(role="security", to=("zone", "beraria"))
    assert refused(OUT, [past(other_role), past(other_post), past(pool_other_role)]) is None


@pytest.mark.parametrize("status", ["executing", "applied", "undoing", "undone"])
def test_g4_subtracts_pool_moves_of_the_same_role(status):
    # F4: `free` cuprinde și oamenii de la un post peste necesar, deci o mutare din rezervă
    # poate să fi plecat chiar de la Poarta Vest: 3 − 1 = 2, iar încă 1 ar lăsa 1 < 2.
    pool = move(to=("zone", "beraria"))
    assert refused(OUT, [past(pool, status)]) == "min_staff_at_post"


def test_g4_a_shown_pool_move_is_not_subtracted():
    pool = move(to=("zone", "beraria"))
    assert refused(OUT, [past(pool, "applied", shown=True)]) is None


def test_g4_counts_only_present_not_en_route():
    # F11: 3 prezenți și 2 pe drum: pleacă 1, nu 3.
    post = staffing("gate", "poarta-vest", "Acces rapid Vest", gate=3)
    post["staff"][0]["en_route"] = 2
    post["en_route"] = 2
    pic = picture(posts=[post])
    assert refused(OUT, pic=pic) is None
    assert (
        refused(move(count=2, source=SOURCE, to=("zone", "beraria")), pic=pic)
        == "min_staff_at_post"
    )


@pytest.mark.parametrize("source", [("incident", "incident-3"), ("poi", "food-corner-bar")])
def test_f5_a_move_must_leave_from_a_gate_zone_or_path(source):
    # Locul există în tablou, dar acolo nu stau angajați la post.
    pic = picture(posts=[staffing(source[0], source[1], "Loc", gate=5)])
    assert refused(move(source=source, to=("zone", "beraria")), pic=pic) == "unknown_place"


# --- G5: rezerva ---


def test_g5_passes_exactly_what_is_free():
    # 6 liberi de poartă, 2 deja luați: 4 = 6 − 2 trece (și nu depășește G3).
    taken = past(move(count=2, to=("zone", "beraria")))
    assert refused(move(count=4), [taken]) is None


def test_g5_refuses_one_more_than_is_free():
    taken = past(move(count=3, to=("zone", "beraria")))
    assert refused(move(count=4), [taken]) == "no_staff_available"


def test_g5_counts_zero_for_a_role_missing_from_the_pool():
    assert refused(move(role="medical", to=("zone", "beraria"))) == "no_staff_available"


@pytest.mark.parametrize("status", ["executing", "applied", "undoing", "undone"])
def test_g5_counts_moves_the_picture_does_not_show(status):
    taken = past(move(count=1, role="security", to=("zone", "beraria")), status, at=AS_OF)
    assert refused(move(count=2, role="security"), [taken]) == "no_staff_available"
    assert refused(move(count=1, role="security"), [taken]) is None


@pytest.mark.parametrize("status", ["applied", "undoing", "undone"])
def test_g5_does_not_count_moves_the_picture_shows(status):
    taken = past(move(count=1, role="security", to=("zone", "beraria")), status, shown=True)
    assert refused(move(count=2, role="security"), [taken]) is None


def test_g5_uses_free_not_free_minus_pinned():
    # F11: `free` sunt deja cei care pot pleca; `pinned` nu se scade a doua oară.
    pool = [{"role": "gate", "total": 12, "free": 4, "pinned": 3}]
    assert refused(move(count=4), pic=picture(staff_pool=pool)) is None


def test_g5_ignores_moves_with_a_source_or_of_another_role_or_status():
    others = [
        past(move(count=4, source=("gate", "poarta-est"), to=("zone", "beraria"))),
        past(move(count=4, role="security", to=("zone", "beraria"))),
        past(move(count=4, to=("zone", "beraria")), "rejected"),
        past(move(count=4, to=("zone", "beraria")), "proposed"),
    ]
    assert refused(move(count=4), others) is None


# --- G6: pauza după o schimbare ---

RECENT = NOW - timedelta(seconds=299)
SETTLED = NOW - timedelta(seconds=300)


def test_g6_refuses_a_move_touching_a_recently_changed_post():
    earlier = move(to=("gate", "poarta-est"))
    assert refused(move(to=("gate", "poarta-est")), [past(earlier, at=RECENT)]) == "post_cooldown"


def test_g6_passes_at_exactly_the_cooldown():
    earlier = move(to=("gate", "poarta-est"))
    assert refused(move(to=("gate", "poarta-est")), [past(earlier, at=SETTLED)]) is None


@pytest.mark.parametrize(
    ("earlier", "action"),
    [
        # `from` al celei vechi = `to` al celei noi.
        (
            move(source=("gate", "poarta-est"), to=("zone", "beraria")),
            move(to=("gate", "poarta-est")),
        ),
        # `to` al celei vechi = `from` al celei noi.
        (
            move(role="security", to=("gate", "poarta-vest")),
            move(role="security", source=("gate", "poarta-vest")),
        ),
        # Același `from`, alt rol.
        (
            move(role="security", source=("gate", "poarta-vest"), to=("zone", "beraria")),
            move(source=("gate", "poarta-vest"), to=("zone", "food-corner")),
        ),
    ],
)
def test_g6_compares_both_ends_of_a_move(earlier, action):
    # `shown`: tabloul arată deja mutarea, ca G4 să nu o mai scadă și să rămână doar G6.
    assert refused(action, [past(earlier, "applied", at=RECENT, shown=True)]) == "post_cooldown"


def test_g6_compares_kind_and_id():
    earlier = move(to=("zone", "poarta-est"))
    assert refused(move(to=("gate", "poarta-est")), [past(earlier, at=RECENT)]) is None


def test_g6_a_missing_source_matches_nothing():
    earlier = move(to=("zone", "beraria"))
    assert refused(move(to=("zone", "food-corner")), [past(earlier, at=RECENT)]) is None


def test_g6_ignores_an_undo():
    earlier = move(to=("gate", "poarta-est"))
    assert refused(move(to=("gate", "poarta-est")), [past(earlier, at=RECENT, undo=True)]) is None


@pytest.mark.parametrize("status", ["proposed", "refused", "failed", "rejected", "expired"])
def test_g6_ignores_actions_that_did_not_change_anything(status):
    earlier = move(to=("gate", "poarta-est"))
    assert refused(move(to=("gate", "poarta-est")), [past(earlier, status, at=RECENT)]) is None


# Ce era înainte la Poarta Vest, ca reperul lui G8 să fie cunoscut (2 culoare).
KNOWN_LANES = schemas.CommandEffect(previous_lanes=2)

SAME_THING = [
    act("set_gate_lanes", gate_id="poarta-vest", lanes=3),
    act("set_gate_open", gate_id="poarta-vest", open=False),
    act("set_stand_servers", poi_id="food-corner-bar", servers=4),
    act("set_stand_open", poi_id="food-corner-bar", open=False),
    act("set_zone_closed", zone_id="beraria", closed=True),
    act("set_path_closed", path_id="poarta-vest--j-nord-vest", closed=True),
    act("set_dispatcher", enabled=False),
]


@pytest.mark.parametrize("action", SAME_THING)
def test_g6_refuses_the_same_target_inside_the_cooldown(action):
    earlier = past(action, "applied", at=RECENT, effect=KNOWN_LANES)
    assert refused(action, [earlier]) == "post_cooldown"


@pytest.mark.parametrize("action", SAME_THING)
def test_g6_passes_the_same_target_at_exactly_the_cooldown(action):
    # Cu `previous_lanes` cunoscut, ca G8 să nu refuze din alt motiv.
    assert refused(action, [past(action, "applied", at=SETTLED, effect=KNOWN_LANES)]) is None


def test_g6_another_setting_of_the_same_gate_is_another_thing():
    lanes = act("set_gate_lanes", gate_id="poarta-vest", lanes=3)
    other_gate = act("set_gate_lanes", gate_id="poarta-est", lanes=3)
    opened = act("set_gate_open", gate_id="poarta-vest", open=True)
    moved = move(to=("gate", "poarta-vest"))
    assert (
        refused(
            lanes, [past(other_gate, at=RECENT), past(opened, at=RECENT), past(moved, at=RECENT)]
        )
        is None
    )


def test_g6_does_not_apply_to_notifications_or_releases():
    note = notify()
    release = act("release_staff", command_id=str(COMMAND))
    assert refused(release, [past(release, at=RECENT)]) is None
    assert refused(note, [past(note, at=NOW - timedelta(seconds=900))]) is None


# --- G7: notificări ---


def test_g7_refuses_a_second_notification_for_the_same_target():
    assert (
        refused(notify(), [past(notify(), "applied", at=NOW - timedelta(seconds=899))])
        == "notification_rate_limit"
    )


def test_g7_passes_the_same_target_at_exactly_its_window():
    assert refused(notify(), [past(notify(), "applied", at=NOW - timedelta(seconds=900))]) is None


@pytest.mark.parametrize("status", ["proposed", "executing", "applied"])
def test_g7_counts_proposed_executing_and_applied(status):
    assert refused(notify(), [past(notify(), status, at=NOW)]) == "notification_rate_limit"


@pytest.mark.parametrize("status", ["refused", "failed", "rejected", "expired", "undone"])
def test_g7_ignores_notifications_that_did_not_go(status):
    assert refused(notify(), [past(notify(), status, at=NOW)]) is None


def test_g7_compares_target_kind_and_id():
    earlier = notify(target=("zone", "food-corner-bar"))
    assert refused(notify(), [past(earlier, at=NOW)]) is None


TARGETS = [("zone", f"zona-{index}") for index in range(6)]


def test_g7_refuses_over_the_window():
    # 6 notificări în ultima oră, pentru alte locuri; cea mai veche cu 3599 s în urmă.
    earlier = [
        past(notify(target=target), "applied", NOW - timedelta(seconds=3599 - index))
        for index, target in enumerate(TARGETS)
    ]
    assert refused(notify(), earlier) == "notification_rate_limit"


def test_g7_passes_when_the_oldest_leaves_the_window_exactly():
    earlier = [
        past(notify(target=target), "applied", NOW - timedelta(seconds=3600 - index))
        for index, target in enumerate(TARGETS)
    ]
    # Cea de la exact 3600 s nu mai contează: rămân 5 < 6.
    assert refused(notify(), earlier) is None


# --- F8: anularea unui om ține ---

HELD = NOW - timedelta(seconds=1799)
RELEASED = NOW - timedelta(seconds=1800)
LONG_AGO = NOW - timedelta(hours=3)


@pytest.mark.parametrize("status", ["undoing", "undone"])
@pytest.mark.parametrize("action", SAME_THING)
def test_g6_an_undo_holds_the_same_thing(action, status):
    earlier = past(action, status, at=LONG_AGO, undone_at=HELD, effect=KNOWN_LANES)
    refusal = guardrails.check(action, PICTURE, True, [earlier], NOW, LIMITS)
    assert refusal.code == "post_cooldown"
    assert "anulat" in refusal.message
    released = past(action, status, at=LONG_AGO, undone_at=RELEASED, effect=KNOWN_LANES)
    assert refused(action, [released]) is None


@pytest.mark.parametrize("status", ["undoing", "undone"])
def test_g6_an_undo_holds_the_places_of_a_move(status):
    earlier = past(
        move(source=("gate", "poarta-vest"), to=("zone", "beraria")),
        status,
        at=LONG_AGO,
        undone_at=HELD,
        shown=True,
    )
    assert refused(move(to=("zone", "beraria")), [earlier]) == "post_cooldown"
    assert refused(move(to=("zone", "food-corner")), [earlier]) is None


def test_g6_an_undo_without_undone_at_holds_from_at():
    action = act("set_gate_open", gate_id="poarta-vest", open=False)
    assert refused(action, [past(action, "undone", at=HELD)]) == "post_cooldown"
    assert refused(action, [past(action, "undone", at=RELEASED)]) is None


def test_g6_the_hold_follows_the_limit_given():
    action = act("set_gate_open", gate_id="poarta-vest", open=False)
    earlier = [past(action, "undone", at=LONG_AGO, undone_at=NOW - timedelta(seconds=60))]
    assert refused(action, earlier, limits=Limits(undo_hold_seconds=60)) is None
    assert refused(action, earlier, limits=Limits(undo_hold_seconds=61)) == "post_cooldown"


def test_g6_the_hold_message_says_how_long_ago():
    action = act("set_gate_open", gate_id="poarta-vest", open=False)
    earlier = [
        past(action, "undone", at=LONG_AGO, undone_at=NOW - timedelta(minutes=7, seconds=30))
    ]
    message = guardrails.check(action, PICTURE, True, earlier, NOW, LIMITS).message
    assert "7 minute" in message and len(message) <= 300


# --- F10: intrări greșite ---


@pytest.mark.parametrize("fresh", [1, "da", None, [True], object()])
def test_check_treats_anything_but_true_as_stale(fresh):
    assert refused(act("set_dispatcher", enabled=False), fresh=fresh) == "stale_picture"


def test_check_refuses_naive_moments():
    with pytest.raises(ValueError):
        guardrails.check(move(), PICTURE, True, [], NOW.replace(tzinfo=None), LIMITS)
    naive = past(move(), "applied", at=NOW.replace(tzinfo=None))
    with pytest.raises(ValueError):
        guardrails.check(move(), PICTURE, True, [naive], NOW, LIMITS)


def test_g7_names_the_target_from_the_picture():
    note = notify(target=("gate", "poarta-vest"))
    message = guardrails.check(note, PICTURE, True, [past(note, at=NOW)], NOW, LIMITS).message
    assert "Acces rapid Vest" in message
    note = notify(target=("zone", "beraria"))
    message = guardrails.check(note, PICTURE, True, [past(note, at=NOW)], NOW, LIMITS).message
    assert "Berăria Nibiru" in message
    note = notify(target=("incident", "incident-4"))
    message = guardrails.check(note, PICTURE, True, [past(note, at=NOW)], NOW, LIMITS).message
    assert "Incident" in message
    note = notify(target=("zone", "zona-fara-nume"))
    message = guardrails.check(note, PICTURE, True, [past(note, at=NOW)], NOW, LIMITS).message
    assert "zona zona-fara-nume" in message


# --- ordinea regulilor ---


@pytest.mark.parametrize(
    ("action", "past_actions", "fresh", "expected"),
    [
        # G1 și G2.
        (act("set_gate_lanes", gate_id="poarta-nord", lanes=3), [], False, "stale_picture"),
        # G2 și G3.
        (move(count=5, to=("gate", "poarta-nord")), [], True, "unknown_place"),
        # G3 și G4.
        (
            move(count=5, source=("gate", "poarta-vest"), to=("zone", "beraria")),
            [],
            True,
            "max_staff_per_move",
        ),
        # G3 și G5.
        (move(count=5, role="medical"), [], True, "max_staff_per_move"),
        # G4 și G6.
        (
            move(count=2, source=("gate", "poarta-vest"), to=("zone", "beraria")),
            [past(move(to=("zone", "beraria")), at=RECENT)],
            True,
            "min_staff_at_post",
        ),
        # G5 și G6.
        (
            move(role="medical"),
            [past(move(to=("gate", "poarta-est")), at=RECENT)],
            True,
            "no_staff_available",
        ),
        # G2 și G7.
        (notify(suggest=("gate", "poarta-nord")), [past(notify(), at=NOW)], True, "unknown_place"),
    ],
)
def test_check_returns_the_first_rule_that_fails(action, past_actions, fresh, expected):
    assert refused(action, past_actions, fresh=fresh) == expected


def test_refusals_are_short_romanian_sentences():
    cases = [
        (move(), [], None),
        (move(to=("gate", "poarta-nord")), [], PICTURE),
        (move(count=5), [], PICTURE),
        (move(count=2, source=("gate", "poarta-vest"), to=("zone", "beraria")), [], PICTURE),
        (move(role="medical"), [], PICTURE),
        (act("set_gate_lanes", gate_id="poarta-vest", lanes=5), [], PICTURE),
        (move(to=("gate", "poarta-est")), [past(move(to=("gate", "poarta-est")), at=NOW)], PICTURE),
        (notify(), [past(notify(), at=NOW)], PICTURE),
    ]
    for action, past_actions, pic in cases:
        refusal = guardrails.check(action, pic, True, past_actions, NOW, LIMITS)
        assert isinstance(refusal, schemas.Refusal)
        assert 0 < len(refusal.message) <= 300
        assert refusal.message.endswith(".")
        assert "staff" not in refusal.message and "hotărâre" not in refusal.message
    superseded = guardrails.undo_refusal_superseded()
    assert superseded.code == "superseded" and 0 < len(superseded.message) <= 300


# --- G8: culoarele de bază ---


def lanes(count, gate_id="poarta-vest"):
    return act("set_gate_lanes", gate_id=gate_id, lanes=count)


def lanes_past(
    previous, status="applied", at=NOW - timedelta(hours=1), gate_id="poarta-vest", undo=False
):
    effect = schemas.CommandEffect(previous_lanes=previous) if previous is not None else None
    return past(lanes(previous or 1, gate_id), status, at=at, undo=undo, effect=effect)


def with_base(base, other_base=2):
    """Tabloul de la 21:00 cu culoarele de bază date la Poarta Vest (și la Poarta Est)."""
    gates = [
        gate("poarta-vest", "Acces rapid Vest", base_lanes=base),
        gate("poarta-est", "Acces rapid Est", False, base_lanes=other_base),
    ]
    return picture(gates=gates)


def test_g8_baseline_from_the_picture():
    # Bază 2, fără nicio schimbare a agentului: cel mult 2 + 2 = 4.
    assert refused(lanes(4)) is None
    assert refused(lanes(5)) == "max_gate_lanes"


def test_g8_baseline_from_the_earliest_applied_change():
    # Agentul a pus deja 4 (înainte erau 2): tabloul arată 4, reperul rămâne 2, deci cel mult 4.
    earlier = [lanes_past(2)]
    assert refused(lanes(4), earlier, pic=with_base(4)) is None
    assert refused(lanes(5), earlier, pic=with_base(4)) == "max_gate_lanes"


def test_g8_takes_the_earliest_change_whatever_the_order():
    # 2 → 3 la 19:00, apoi 3 → 4 la 20:00: reperul este 2, nu 3.
    earlier = [
        lanes_past(3, at=NOW - timedelta(hours=1)),
        lanes_past(2, at=NOW - timedelta(hours=2)),
    ]
    assert refused(lanes(4), earlier, pic=with_base(4)) is None
    assert refused(lanes(5), earlier, pic=with_base(4)) == "max_gate_lanes"


@pytest.mark.parametrize(
    "status", ["proposed", "executing", "refused", "failed", "rejected", "expired"]
)
def test_g8_only_an_ever_applied_change_sets_the_baseline(status):
    # Fără reper din acțiuni, contează baza din tablou: 4 + 2 = 6.
    earlier = [lanes_past(2, status)]
    assert refused(lanes(6), earlier, pic=with_base(4)) is None
    assert refused(lanes(7), earlier, pic=with_base(4)) == "max_gate_lanes"


def test_g8_an_undo_does_not_set_the_baseline():
    earlier = [lanes_past(2, undo=True)]
    assert refused(lanes(6), earlier, pic=with_base(4)) is None


@pytest.mark.parametrize("status", ["applied", "undoing", "undone"])
def test_g8_an_unknown_baseline_refuses_every_raise(status):
    # F2: prima schimbare aplicată nu are `previous_lanes`: nu se știe cât era înainte.
    earlier = [lanes_past(None, status)]
    refusal = guardrails.check(lanes(5), with_base(4), True, earlier, NOW, LIMITS)
    assert refusal.code == "max_gate_lanes"
    assert "nu se știe" in refusal.message
    # Aceeași valoare nu este o creștere, iar scăderea rămâne permisă.
    assert refused(lanes(4), earlier, pic=with_base(4)) is None
    assert refused(lanes(1), earlier, pic=with_base(4)) is None


def test_g8_an_unknown_earliest_change_wins_over_a_known_later_one():
    earlier = [
        lanes_past(None, at=NOW - timedelta(hours=2)),
        lanes_past(4, at=NOW - timedelta(hours=1)),
    ]
    assert refused(lanes(5), earlier, pic=with_base(4)) == "max_gate_lanes"


@pytest.mark.parametrize("status", ["applied", "undoing", "undone"])
def test_g8_the_baseline_survives_an_undo(status):
    # F1: 2 → 4 aplicat, apoi anulat (sau în curs de anulare); tabloul arată încă 4.
    earlier = [
        lanes_past(2, status),
        lanes_past(4, "executing", at=NOW - timedelta(minutes=30), undo=True),
    ]
    assert refused(lanes(4), earlier, pic=with_base(4)) is None
    assert refused(lanes(5), earlier, pic=with_base(4)) == "max_gate_lanes"
    assert refused(lanes(6), earlier, pic=with_base(4)) == "max_gate_lanes"
    # Tabloul nou arată iar 2: reperul rămâne 2.
    assert refused(lanes(5), earlier, pic=with_base(2)) == "max_gate_lanes"


def test_g8_same_moment_the_lower_previous_wins_in_any_order():
    first = lanes_past(4, at=NOW - timedelta(hours=1))
    second = lanes_past(2, at=NOW - timedelta(hours=1))
    for earlier in ([first, second], [second, first]):
        assert refused(lanes(4), earlier, pic=with_base(4)) is None
        assert refused(lanes(5), earlier, pic=with_base(4)) == "max_gate_lanes"


def test_g8_uses_base_lanes_not_lanes():
    # F11: `lanes` (cu culoarele deschise de dispecer) este 9, `base_lanes` este 2.
    gates = [{**gate("poarta-vest", "Acces rapid Vest"), "lanes": 9}]
    pic = picture(gates=gates)
    assert refused(lanes(4), pic=pic) is None
    assert refused(lanes(5), pic=pic) == "max_gate_lanes"


def test_g8_stops_the_undo_ratchet():
    # Scenariul verificatorului: 2 → 4, omul anulează, agentul cere 6, apoi 8 ... Fiecare pas
    # trebuie oprit la 4, oricât rămâne tabloul în urmă.
    world, now = 2, NOW
    history = [lanes_past(2, "applied", at=now)]
    world = 4
    for _ in range(6):
        now += timedelta(seconds=400)
        original = history[-1]
        history[-1] = past(
            original.action,
            "undoing",
            at=original.at,
            effect=original.effect,
            undone_at=now - timedelta(hours=1),
        )
        history.append(past(lanes(2), "executing", at=now, undo=True))
        now += timedelta(seconds=2)
        for shown_base in (world, 2):
            for ask in range(5, 41):
                assert (
                    refused(lanes(ask), history, pic=with_base(shown_base), now=now)
                    == "max_gate_lanes"
                )
        history[-2] = past(
            original.action,
            "undone",
            at=original.at,
            effect=original.effect,
            undone_at=now - timedelta(hours=1),
        )
        history[-1] = past(
            lanes(2),
            "applied",
            at=now,
            undo=True,
            effect=schemas.CommandEffect(previous_lanes=world),
        )
        world = 2
        now += timedelta(seconds=400)
        assert refused(lanes(4), history, pic=with_base(world), now=now) is None
        history.append(
            past(lanes(4), "applied", at=now, effect=schemas.CommandEffect(previous_lanes=world))
        )
        world = 4


def test_g8_a_change_on_another_gate_does_not_count():
    earlier = [lanes_past(1, gate_id="poarta-est")]
    assert refused(lanes(6), earlier, pic=with_base(4)) is None
    assert refused(lanes(7), earlier, pic=with_base(4)) == "max_gate_lanes"


def test_g8_never_refuses_lowering():
    # Reper 2, deci plafon 4; poarta are acum 8 (pus de altcineva): scăderea la 7 trece.
    earlier = [lanes_past(2)]
    assert refused(lanes(7), earlier, pic=with_base(8)) is None
    assert refused(lanes(1), earlier, pic=with_base(8)) is None
    # A rămâne la 8 nu este scădere.
    assert refused(lanes(8), earlier, pic=with_base(8)) == "max_gate_lanes"


def test_g8_follows_the_limit_given():
    assert refused(lanes(3), limits=Limits(max_gate_lanes_increase=0)) == "max_gate_lanes"
    assert refused(lanes(2), limits=Limits(max_gate_lanes_increase=0)) is None


def test_g8_comes_after_g6_and_g2():
    # În pauza de după schimbare se refuză cu `post_cooldown`, nu cu `max_gate_lanes`.
    assert refused(lanes(9), [lanes_past(2, at=RECENT)]) == "post_cooldown"
    assert refused(lanes(9, "poarta-nord")) == "unknown_place"


# --- target_key ---


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        (act("set_gate_lanes", gate_id="poarta-vest", lanes=3), "gate:poarta-vest:lanes"),
        (act("set_gate_open", gate_id="poarta-vest", open=True), "gate:poarta-vest:open"),
        (
            act("set_stand_servers", poi_id="food-corner-bar", servers=2),
            "poi:food-corner-bar:servers",
        ),
        (act("set_stand_open", poi_id="food-corner-bar", open=True), "poi:food-corner-bar:open"),
        (act("set_zone_closed", zone_id="beraria", closed=True), "zone:beraria:closed"),
        (act("set_path_closed", path_id="a--b", closed=False), "path:a--b:closed"),
        (act("set_dispatcher", enabled=True), "dispatcher"),
        (move(), None),
        (act("release_staff", command_id=str(COMMAND)), None),
        (notify(), None),
        (SimpleNamespace(kind="close_festival", gate_id="poarta-vest"), None),
    ],
)
def test_target_key(action, expected):
    assert guardrails.target_key(action) == expected


# --- inverse ---

# F11: o inversă care citește alt câmp `previous_*` trebuie să dea alt rezultat. Trei valori logice
# nu pot fi toate diferite într-un singur efect, deci sunt patru: în A și B diferă `open` de
# `closed` și `closed` de `enabled`, în C și D diferă `open` de `enabled`; B și D sunt A și C
# întoarse, ca fiecare fel să fie încercat în ambele sensuri.
EFFECT = EFFECT_A = schemas.CommandEffect(
    previous_lanes=2,
    previous_servers=3,
    previous_open=False,
    previous_closed=True,
    previous_enabled=False,
)
EFFECT_B = schemas.CommandEffect(
    previous_lanes=5,
    previous_servers=7,
    previous_open=True,
    previous_closed=False,
    previous_enabled=True,
)
EFFECT_C = schemas.CommandEffect(
    previous_lanes=4,
    previous_servers=6,
    previous_open=False,
    previous_closed=False,
    previous_enabled=True,
)
EFFECT_D = schemas.CommandEffect(
    previous_lanes=6,
    previous_servers=4,
    previous_open=True,
    previous_closed=True,
    previous_enabled=False,
)


@pytest.mark.parametrize("effect", [EFFECT_A, EFFECT_B, EFFECT_C, EFFECT_D])
@pytest.mark.parametrize(
    ("action", "field", "value"),
    [
        (act("set_gate_lanes", gate_id="poarta-vest", lanes=3), "lanes", "previous_lanes"),
        (
            act("set_stand_servers", poi_id="food-corner-bar", servers=4),
            "servers",
            "previous_servers",
        ),
        (act("set_gate_open", gate_id="poarta-vest", open=True), "open", "previous_open"),
        (act("set_stand_open", poi_id="food-corner-bar", open=True), "open", "previous_open"),
        (act("set_zone_closed", zone_id="beraria", closed=True), "closed", "previous_closed"),
        (act("set_path_closed", path_id="a--b", closed=True), "closed", "previous_closed"),
        (act("set_dispatcher", enabled=True), "enabled", "previous_enabled"),
    ],
)
def test_inverse_reads_its_own_previous_field(action, field, value, effect):
    assert getattr(guardrails.inverse(action, COMMAND, effect), field) == getattr(effect, value)


def test_inverse_of_move_staff_without_command_id_is_none():
    assert guardrails.inverse(move(), None, None) is None
    assert guardrails.inverse(move(), None, EFFECT_A) is None


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        (move(), {"kind": "release_staff", "command_id": COMMAND}),
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=3),
            {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 2},
        ),
        (
            act("set_stand_servers", poi_id="food-corner-bar", servers=5),
            {"kind": "set_stand_servers", "poi_id": "food-corner-bar", "servers": 3},
        ),
        (
            act("set_gate_open", gate_id="poarta-vest", open=True),
            {"kind": "set_gate_open", "gate_id": "poarta-vest", "open": False},
        ),
        (
            act("set_stand_open", poi_id="food-corner-bar", open=True),
            {"kind": "set_stand_open", "poi_id": "food-corner-bar", "open": False},
        ),
        (
            act("set_zone_closed", zone_id="beraria", closed=False),
            {"kind": "set_zone_closed", "zone_id": "beraria", "closed": True},
        ),
        (
            act("set_path_closed", path_id="a--b", closed=False),
            {"kind": "set_path_closed", "path_id": "a--b", "closed": True},
        ),
        (act("set_dispatcher", enabled=True), {"kind": "set_dispatcher", "enabled": False}),
    ],
)
def test_inverse(action, expected):
    result = guardrails.inverse(action, COMMAND, EFFECT)
    assert result == ACTION.validate_python(expected)
    assert result.model_dump(by_alias=True, exclude_none=True) == expected


def test_inverse_of_move_staff_needs_no_effect():
    assert guardrails.inverse(move(), COMMAND, None) == act(
        "release_staff", command_id=str(COMMAND)
    )


@pytest.mark.parametrize("action", SAME_THING)
def test_inverse_is_none_without_effect(action):
    assert guardrails.inverse(action, COMMAND, None) is None


@pytest.mark.parametrize("action", SAME_THING)
def test_inverse_is_none_without_the_previous_value(action):
    assert guardrails.inverse(action, COMMAND, schemas.CommandEffect(staff_moved=0)) is None


@pytest.mark.parametrize(
    "action",
    [
        act("release_staff", command_id=str(COMMAND)),
        notify(),
        SimpleNamespace(kind="close_festival"),
    ],
)
def test_inverse_is_always_none_for_the_rest(action):
    assert guardrails.inverse(action, COMMAND, EFFECT) is None


# --- undoable ---

LANES = act("set_gate_lanes", gate_id="poarta-vest", lanes=3)
APPLIED_AT = NOW - timedelta(minutes=5)
UNDO_UNTIL = APPLIED_AT + timedelta(seconds=1800)


def can_undo(action=LANES, **changes):
    arguments = {
        "action": action, "status": "applied", "command_id": COMMAND, "effect": EFFECT,
        "applied_at": APPLIED_AT, "undo_until": UNDO_UNTIL, "later": [], "now": NOW, "same_run": True,
    }  # fmt: skip
    arguments.update(changes)
    return guardrails.undoable(**arguments)


def test_undoable_when_everything_holds():
    assert can_undo()
    assert can_undo(move(), effect=None)


@pytest.mark.parametrize("status", [status for status in STATUSES if status != "applied"])
def test_undoable_only_when_applied(status):
    assert not can_undo(status=status)


def test_undoable_needs_an_inverse():
    assert not can_undo(effect=None)
    assert not can_undo(notify())
    assert not can_undo(act("release_staff", command_id=str(COMMAND)))


def test_undoable_needs_undo_until():
    assert not can_undo(undo_until=None)


def test_undoable_is_false_at_exactly_undo_until():
    assert can_undo(now=UNDO_UNTIL - timedelta(seconds=1))
    assert not can_undo(now=UNDO_UNTIL)


def test_undoable_needs_the_same_run():
    assert not can_undo(same_run=False)


@pytest.mark.parametrize("status", ["applied", "executing", "undoing"])
def test_undoable_is_false_once_a_newer_change_touched_the_same_target(status):
    newer = past(act("set_gate_lanes", gate_id="poarta-vest", lanes=5), status, at=APPLIED_AT)
    assert not can_undo(later=[newer])


def test_undoable_again_once_the_newer_change_is_undone():
    # F7, fraza din contract: după ce omul a anulat schimbarea mai nouă, cea veche se poate
    # anula din nou, chiar dacă inversa celei noi este în `later`.
    newer = past(
        act("set_gate_lanes", gate_id="poarta-vest", lanes=5),
        "undone",
        at=NOW - timedelta(minutes=2),
    )
    its_inverse = past(
        act("set_gate_lanes", gate_id="poarta-vest", lanes=3), "applied", at=NOW, undo=True
    )
    assert can_undo(later=[newer])
    assert can_undo(later=[newer, its_inverse])


@pytest.mark.parametrize("status", ["executing", "applied", "undoing"])
def test_undoable_an_inverse_never_supersedes(status):
    inverse = past(act("set_gate_lanes", gate_id="poarta-vest", lanes=2), status, at=NOW, undo=True)
    assert can_undo(later=[inverse])


def test_undoable_a_setting_needs_applied_at():
    # F11
    assert not can_undo(applied_at=None)
    assert can_undo(move(), effect=None, applied_at=None)


@pytest.mark.parametrize(
    "status", ["proposed", "refused", "failed", "rejected", "expired", "undone"]
)
def test_undoable_ignores_later_actions_that_changed_nothing(status):
    newer = past(act("set_gate_lanes", gate_id="poarta-vest", lanes=5), status, at=NOW)
    assert can_undo(later=[newer])


def test_undoable_ignores_older_changes_and_other_targets():
    older = past(
        act("set_gate_lanes", gate_id="poarta-vest", lanes=5),
        "applied",
        at=APPLIED_AT - timedelta(seconds=1),
    )
    other_gate = past(act("set_gate_lanes", gate_id="poarta-est", lanes=5), "applied", at=NOW)
    other_setting = past(act("set_gate_open", gate_id="poarta-vest", open=False), "applied", at=NOW)
    assert can_undo(later=[older, other_gate, other_setting])


def test_undoable_move_staff_is_never_superseded():
    newer = past(move(to=("gate", "poarta-est")), "applied", at=NOW)
    assert can_undo(move(to=("gate", "poarta-est")), effect=None, later=[newer])


def test_undo_order_is_reverse_position():
    assert guardrails.undo_order([0, 2, 1, 5]) == [5, 2, 1, 0]
    assert guardrails.undo_order([]) == []


# --- expires_at și undo_until ---

DECIDED = AS_OF


@pytest.mark.parametrize(
    ("speed", "running", "seconds"),
    [
        (1, True, 600),  # max(600, 60)
        (10, True, 600),  # max(600, 600)
        (60, True, 3600),  # max(600, 3600)
        (2.5, True, 600),
        (720, True, 43200),
        (60, False, 600),  # ceasul stă
    ],
)
def test_expires_at(speed, running, seconds):
    assert guardrails.expires_at(DECIDED, speed, running, LIMITS) == DECIDED + timedelta(
        seconds=seconds
    )


@pytest.mark.parametrize(
    ("speed", "running", "seconds"),
    [
        (1, True, 1800),  # max(1800, 120)
        (15, True, 1800),  # max(1800, 1800)
        (72, True, 8640),  # max(1800, 8640)
        (720, True, 86400),
        (72, False, 1800),  # ceasul stă
    ],
)
def test_undo_until(speed, running, seconds):
    assert guardrails.undo_until(APPLIED_AT, speed, running, LIMITS) == APPLIED_AT + timedelta(
        seconds=seconds
    )


@pytest.mark.parametrize(
    ("speed", "seconds"),
    [
        (10**6, 600000),  # 60 × 10000: viteza se taie la 10000
        (10000, 600000),
        (float("inf"), 600),  # fără prag real
        (float("nan"), 600),
        (0, 600),
        (-5, 600),
        (0.1, 600),
    ],
)
def test_expires_at_clamps_the_speed(speed, seconds):
    assert guardrails.expires_at(DECIDED, speed, True, LIMITS) == DECIDED + timedelta(
        seconds=seconds
    )


@pytest.mark.parametrize("speed", [10**6, float("inf"), float("nan"), 0, -5])
def test_undo_until_clamps_the_speed(speed):
    expected = 1_200_000 if speed == 10**6 else 1800
    assert guardrails.undo_until(APPLIED_AT, speed, True, LIMITS) == APPLIED_AT + timedelta(
        seconds=expected
    )


def test_windows_are_utc_whole_seconds():
    # 120 × 15,123456789 = 1814,81... s: se taie fracțiunea, ca valoarea păstrată să fie cea afișată.
    result = guardrails.undo_until(APPLIED_AT, 15.123456789, True, LIMITS)
    assert result == APPLIED_AT + timedelta(seconds=1814)
    assert result.microsecond == 0 and result.utcoffset() == timedelta(0)
    bucharest = timezone(timedelta(hours=3))
    moved = guardrails.expires_at(DECIDED.astimezone(bucharest), 1, True, LIMITS)
    assert moved == DECIDED + timedelta(seconds=600) and moved.tzinfo == UTC
    with_fraction = guardrails.expires_at(DECIDED + timedelta(microseconds=700000), 1, True, LIMITS)
    assert with_fraction == DECIDED + timedelta(seconds=600)


@pytest.mark.parametrize("function", [guardrails.expires_at, guardrails.undo_until])
def test_windows_refuse_naive_moments_and_bad_speeds(function):
    with pytest.raises(ValueError):
        function(DECIDED.replace(tzinfo=None), 1, True, LIMITS)
    for speed in ("72", None, True):
        with pytest.raises(ValueError):
            function(DECIDED, speed, True, LIMITS)


def test_undo_until_follows_the_limits_given():
    limits = Limits(undo_event_seconds=60, undo_real_seconds=10)
    assert guardrails.undo_until(APPLIED_AT, 1, True, limits) == APPLIED_AT + timedelta(seconds=60)
    assert guardrails.undo_until(APPLIED_AT, 30, True, limits) == APPLIED_AT + timedelta(
        seconds=300
    )


# --- automatul de stări ---

TRANSITIONS = {
    ("proposed", "sent"): "executing",
    ("proposed", "guardrail_refused"): "refused",
    ("proposed", "rejected"): "rejected",
    ("proposed", "expired"): "expired",
    ("executing", "result_applied"): "applied",
    ("executing", "result_refused"): "refused",
    ("executing", "no_result"): "failed",
    ("failed", "result_applied"): "applied",
    ("failed", "result_refused"): "refused",
    ("applied", "undo_sent"): "undoing",
    ("undoing", "undo_applied"): "undone",
    ("undoing", "undo_refused"): "applied",
    ("undoing", "undo_no_result"): "applied",
    ("applied", "undo_applied"): "undone",
    ("applied", "undo_refused"): "applied",
    ("undone", "undo_applied"): "undone",
    ("undone", "undo_refused"): "undone",
    ("undone", "undo_no_result"): "undone",
}

# Trecerile din `ActionStatus` în contract (fără cele care lasă starea pe loc).
CONTRACT_TRANSITIONS = {
    ("proposed", "executing"), ("proposed", "refused"), ("proposed", "rejected"),
    ("proposed", "expired"), ("executing", "applied"), ("executing", "refused"),
    ("executing", "failed"), ("applied", "undoing"), ("undoing", "undone"),
    ("undoing", "applied"), ("failed", "applied"), ("failed", "refused"), ("applied", "undone"),
}  # fmt: skip


def test_transitions_are_the_contract_s():
    changes = {
        (current, guardrails.next_status(current, event))
        for current in STATUSES
        for event in EVENTS
        if (current, event) in TRANSITIONS
    }
    assert {(a, b) for a, b in changes if a != b} == CONTRACT_TRANSITIONS


@pytest.mark.parametrize("status", ["applied", "undoing", "undone"])
@pytest.mark.parametrize("event", ["result_applied", "result_refused", "no_result"])
def test_a_repeated_result_never_changes_anything(status, event):
    with pytest.raises(ValueError):
        guardrails.next_status(status, event)


@pytest.mark.parametrize(("pair", "expected"), list(TRANSITIONS.items()))
def test_next_status(pair, expected):
    assert guardrails.next_status(*pair) == expected


@pytest.mark.parametrize(
    "pair",
    [
        (status, event)
        for status in STATUSES
        for event in EVENTS
        if (status, event) not in TRANSITIONS
    ]
    + [("proposed", "accepted"), ("noted", "sent"), ("", "")],
)
def test_next_status_raises_on_every_other_pair(pair):
    with pytest.raises(ValueError):
        guardrails.next_status(*pair)


@pytest.mark.parametrize("status", ["undone", "refused", "rejected", "expired"])
def test_terminal_statuses_have_no_way_out(status):
    for event in EVENTS:
        try:
            assert guardrails.next_status(status, event) == status
        except ValueError:
            pass


# --- decision_status ---

ORDER = [
    "proposed",
    "executing",
    "undoing",
    "applied",
    "undone",
    "refused",
    "failed",
    "rejected",
    "expired",
]


@pytest.mark.parametrize("index", range(len(ORDER)))
def test_decision_status_takes_the_first_in_order(index):
    statuses = ORDER[index:]
    assert guardrails.decision_status(statuses) == ORDER[index]
    assert guardrails.decision_status(list(reversed(statuses))) == ORDER[index]
    assert guardrails.decision_status([ORDER[index]]) == ORDER[index]


@pytest.mark.parametrize("argument", ["applied", ["applied", "noted"], ["gata"], [None]])
def test_decision_status_refuses_a_string_or_an_unknown_status(argument):
    with pytest.raises(ValueError):
        guardrails.decision_status(argument)


def test_decision_status_without_actions_is_noted():
    assert guardrails.decision_status([]) == "noted"


# --- summary ---

NAMES = {
    ("gate", "poarta-vest"): "Acces rapid Vest",
    ("gate", "poarta-est"): "Acces rapid Est",
    ("zone", "beraria"): "Berăria Nibiru",
    ("poi", "food-corner-bar"): "Food Corner",
    ("incident", "incident-1"): "Urgență medicală la Berăria Nibiru",
}


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        (
            move(count=2, source=("gate", "poarta-est"), to=("gate", "poarta-vest")),
            "Mută 2 angajați de poartă de la Acces rapid Est la Acces rapid Vest",
        ),
        (
            move(count=1, role="security", to=("zone", "beraria")),
            "Trimite 1 angajat de pază din rezervă la Berăria Nibiru",
        ),
        (
            move(count=2, role="medical", to=("incident", "incident-1")),
            "Trimite 2 angajați medicali din rezervă la Urgență medicală la Berăria Nibiru",
        ),
        (
            move(count=1, role="medical", to=("incident", "incident-1")),
            "Trimite 1 angajat medical din rezervă la Urgență medicală la Berăria Nibiru",
        ),
        (
            move(count=20, to=("path", "a--b")),
            "Trimite 20 de angajați de poartă din rezervă la aleea a--b",
        ),
        (
            act("release_staff", command_id=str(COMMAND)),
            "Eliberează angajații fixați de mutarea 0b9d7a3e",
        ),
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=3),
            "Deschide 3 culoare de bază la Acces rapid Vest",
        ),
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=1),
            "Deschide 1 culoar de bază la Acces rapid Vest",
        ),
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=20),
            "Deschide 20 de culoare de bază la Acces rapid Vest",
        ),
        (act("set_gate_open", gate_id="poarta-vest", open=False), "Închide Acces rapid Vest"),
        (act("set_gate_open", gate_id="poarta-nord", open=True), "Deschide poarta poarta-nord"),
        (
            act("set_stand_servers", poi_id="food-corner-bar", servers=4),
            "Lasă 4 locuri de servire la Food Corner",
        ),
        (
            act("set_stand_servers", poi_id="food-corner-bar", servers=1),
            "Lasă un loc de servire la Food Corner",
        ),
        (act("set_stand_open", poi_id="food-corner-bar", open=False), "Închide Food Corner"),
        (act("set_stand_open", poi_id="toaleta-vest", open=True), "Deschide standul toaleta-vest"),
        (act("set_zone_closed", zone_id="beraria", closed=True), "Închide Berăria Nibiru"),
        (act("set_zone_closed", zone_id="beraria", closed=False), "Redeschide Berăria Nibiru"),
        (act("set_path_closed", path_id="a--b", closed=True), "Închide aleea a--b"),
        (act("set_path_closed", path_id="a--b", closed=False), "Redeschide aleea a--b"),
        (notify(), "Trimite o notificare celor de la Food Corner"),
        (
            notify(suggest=("zone", "beraria")),
            "Trimite o notificare celor de la Food Corner, cu Berăria Nibiru ca alternativă",
        ),
        (act("set_dispatcher", enabled=True), "Pornește dispecerul simulatorului"),
        (act("set_dispatcher", enabled=False), "Oprește dispecerul simulatorului"),
        (SimpleNamespace(kind="close_festival"), "Acțiune necunoscută: close_festival"),
    ],
)
def test_summary(action, expected):
    assert guardrails.summary(action, NAMES) == expected


def test_summary_is_at_most_200_characters():
    long = "x" * 130
    names = {("zone", "a"): "N" * 80, ("zone", "b"): "M" * 80}
    for action in [
        move(count=20, role="medical", source=("zone", "a"), to=("zone", "b")),
        notify(target=("zone", long), suggest=("zone", long)),
        act("set_path_closed", path_id=f"{'p' * 64}--{'q' * 64}", closed=True),
    ]:
        text = guardrails.summary(action, names)
        assert 0 < len(text) <= 200
        assert "staff" not in text


# --- limitele și configurarea ---


def test_limits_default():
    assert Limits() == Limits(
        max_staff_per_move=4,
        min_staff_at_post={"gate": 1, "security": 1, "medical": 1},
        post_cooldown_seconds=300,
        notification_target_seconds=900,
        notification_window_seconds=3600,
        notifications_per_window=6,
        max_gate_lanes_increase=2,
        proposal_event_seconds=600,
        proposal_real_seconds=60,
        undo_event_seconds=1800,
        undo_real_seconds=120,
        undo_hold_seconds=1800,
    )
    assert guardrails.limits() == Limits()


SETTINGS = {
    "AGENT_MAX_STAFF_PER_MOVE": "3",
    "AGENT_MIN_STAFF_GATE": "2",
    "AGENT_MIN_STAFF_SECURITY": "0",
    "AGENT_MIN_STAFF_MEDICAL": "4",
    "AGENT_POST_COOLDOWN_SECONDS": "60",
    "AGENT_NOTIFICATION_TARGET_SECONDS": "120",
    "AGENT_NOTIFICATION_WINDOW_SECONDS": "1200",
    "AGENT_NOTIFICATIONS_PER_WINDOW": "2",
    "AGENT_MAX_GATE_LANES_INCREASE": "5",
    "AGENT_PROPOSAL_EVENT_SECONDS": "300",
    "AGENT_PROPOSAL_REAL_SECONDS": "30",
    "AGENT_UNDO_EVENT_SECONDS": "900",
    "AGENT_UNDO_REAL_SECONDS": "45",
    "AGENT_UNDO_HOLD_SECONDS": "600",
}


def test_limits_come_from_the_environment():
    # Configurarea se citește la import, deci într-un proces nou.
    script = "from festflow.services import guardrails; print(repr(guardrails.limits()))"
    environment = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://x:x@127.0.0.1:1/x",
        "REDIS_URL": "redis://127.0.0.1:1/0",
        **SETTINGS,
    }
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=BACKEND,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == repr(
        Limits(
            max_staff_per_move=3,
            min_staff_at_post={"gate": 2, "security": 0, "medical": 4},
            post_cooldown_seconds=60,
            notification_target_seconds=120,
            notification_window_seconds=1200,
            notifications_per_window=2,
            max_gate_lanes_increase=5,
            proposal_event_seconds=300,
            proposal_real_seconds=30,
            undo_event_seconds=900,
            undo_real_seconds=45,
            undo_hold_seconds=600,
        )
    )


WEEK = 7 * 86400


@pytest.mark.parametrize(
    "changes",
    [
        {"max_staff_per_move": 0},
        {"max_staff_per_move": -1},
        {"min_staff_at_post": {"gate": -1, "security": 1, "medical": 1}},
        {"post_cooldown_seconds": 0},
        {"post_cooldown_seconds": -300},
        {"notification_target_seconds": 0},
        {"notification_window_seconds": 0},
        {"notifications_per_window": 0},
        {"max_gate_lanes_increase": -1},
        {"max_gate_lanes_increase": 41},
        {"proposal_event_seconds": -1},
        {"proposal_real_seconds": -1},
        {"undo_event_seconds": -1},
        {"undo_real_seconds": -1},
        {"undo_hold_seconds": -1},
        {"post_cooldown_seconds": WEEK + 1},
        {"notification_target_seconds": WEEK + 1},
        {"notification_window_seconds": WEEK + 1},
        {"proposal_event_seconds": WEEK + 1},
        {"proposal_real_seconds": WEEK + 1},
        {"undo_event_seconds": WEEK + 1},
        {"undo_real_seconds": WEEK + 1},
        {"undo_hold_seconds": WEEK + 1},
        {"max_staff_per_move": 2.5},
        {"max_staff_per_move": True},
        {"post_cooldown_seconds": "300"},
    ],
)
def test_limits_refuse_bad_values(changes):
    with pytest.raises(ValueError):
        Limits(**changes)


def test_limits_accept_their_edges():
    Limits(
        max_staff_per_move=1,
        min_staff_at_post={"gate": 0, "security": 0, "medical": 0},
        post_cooldown_seconds=WEEK,
        notification_target_seconds=1,
        notification_window_seconds=WEEK,
        notifications_per_window=1,
        max_gate_lanes_increase=40,
        proposal_event_seconds=0,
        proposal_real_seconds=0,
        undo_event_seconds=WEEK,
        undo_real_seconds=0,
        undo_hold_seconds=0,
    )
    Limits(max_gate_lanes_increase=0)


def test_a_role_missing_from_the_minimums_has_minimum_one():
    # Berăria are 2 de pază: cu minimum 1 pleacă 1, nu 2.
    limits = Limits(min_staff_at_post={"gate": 1})
    assert refused(move(role="security", source=("zone", "beraria")), limits=limits) is None
    action = move(count=2, role="security", source=("zone", "beraria"))
    assert refused(action, limits=limits) == "min_staff_at_post"


def test_limits_are_hashable_and_immutable():
    assert hash(Limits()) == hash(Limits())
    assert len({Limits(), Limits(), Limits(max_staff_per_move=3)}) == 2
    with pytest.raises(TypeError):
        Limits().min_staff_at_post["gate"] = 0


def test_a_bad_setting_stops_the_import_of_config():
    environment = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://x:x@127.0.0.1:1/x",
        "REDIS_URL": "redis://127.0.0.1:1/0",
        "AGENT_MAX_STAFF_PER_MOVE": "0",
    }
    result = subprocess.run(
        [sys.executable, "-c", "import festflow.config"],
        cwd=BACKEND,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "ValueError" in result.stderr


# --- fără I/O, fără ceas, fără mediu ---

FORBIDDEN_MODULES = {
    "os", "time", "random", "socket", "asyncio", "subprocess", "httpx", "redis", "sqlalchemy",
    "psycopg", "pathlib", "festflow.db", "festflow.models", "festflow.services.clock",
}  # fmt: skip
# Apeluri care ar citi ceasul, mediul sau fișiere ori ar scrie ceva.
FORBIDDEN_CALLS = {
    "open",
    "print",
    "input",
    "now",
    "utcnow",
    "today",
    "getenv",
    "sleep",
    "time",
    "monotonic",
}


def test_the_module_reads_no_clock_environment_or_files():
    tree = ast.parse(MODULE.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert not {alias.name for alias in node.names} & FORBIDDEN_MODULES
        if isinstance(node, ast.ImportFrom):
            assert node.module not in FORBIDDEN_MODULES
        if isinstance(node, ast.Call):
            name = (
                node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            )
            assert name not in FORBIDDEN_CALLS, name
        if isinstance(node, ast.Name | ast.Attribute):
            assert "environ" not in {getattr(node, "id", ""), getattr(node, "attr", "")}
    # Configurarea se citește doar în `limits()`; funcțiile de verificare primesc `Limits`.
    readers = {
        function.name
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef)
        for node in ast.walk(function)
        if isinstance(node, ast.Name) and node.id == "config"
    }
    assert readers == {"limits"}


def test_every_function_runs_without_io(monkeypatch):
    def blocked(*arguments, **keywords):
        raise AssertionError("I/O în limite")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr("builtins.open", blocked)
    monkeypatch.setattr(subprocess, "Popen", blocked)
    action = move(source=("gate", "poarta-vest"), to=("zone", "beraria"))
    guardrails.autonomy(action, PICTURE)
    guardrails.route("automatic", "autonomous")
    guardrails.check(action, PICTURE, True, [past(action)], NOW, LIMITS)
    guardrails.target_key(action)
    guardrails.inverse(action, COMMAND, None)
    guardrails.undoable(action, "applied", COMMAND, None, APPLIED_AT, UNDO_UNTIL, [], NOW, True)
    guardrails.undo_refusal_superseded()
    guardrails.undo_order([0, 1])
    guardrails.expires_at(DECIDED, 60, True, LIMITS)
    guardrails.undo_until(APPLIED_AT, 60, True, LIMITS)
    guardrails.next_status("proposed", "sent")
    guardrails.decision_status(["proposed"])
    guardrails.summary(action, NAMES)


# --- proprietăți, pe secvențe generate ---

ROLES = ["gate", "security", "medical"]
GATES = ["poarta-a", "poarta-b", "poarta-c"]
ZONES = ["zona-a", "zona-b"]
SEQUENCES = 2000


def random_picture(rng):
    """Un tablou valid, cu posturi pe porți și zone, porți deschise sau închise și o rezervă."""
    gates = [gate(id, id, rng.random() < 0.7) for id in GATES]
    posts = []
    for kind, ids in (("gate", GATES), ("zone", ZONES)):
        for id in ids:
            present = {role: rng.randint(0, 6) for role in ROLES if rng.random() < 0.8}
            posts.append(staffing(kind, id, id, **present))
    pool = [
        {"role": role, "total": 20, "free": rng.randint(0, 8), "pinned": 0}
        for role in ROLES
        if rng.random() < 0.85
    ]
    dispatcher = {
        "enabled": True, "gate_target_wait_seconds": 300, "gate_lane_rate_per_minute": 10.0,
        "gate_min_staff": rng.randint(0, 3), "gate_max_staff": 8,
    }  # fmt: skip
    return picture(gates=gates, posts=posts, staff_pool=pool, dispatcher=dispatcher, incidents=[])


def random_limits(rng):
    return Limits(
        max_staff_per_move=rng.randint(1, 5),
        min_staff_at_post={role: rng.randint(0, 3) for role in ROLES},
        post_cooldown_seconds=rng.choice([1, 60, 300]),
    )


def minimum(pic, limits, kind, id, role):
    floor = limits.min_staff_at_post[role]
    if kind == "gate" and role == "gate" and next(g for g in pic.gates if g.gate_id == id).open:
        return max(floor, pic.dispatcher.gate_min_staff)
    return floor


def test_property_moves_never_break_the_limits():
    rng = random.Random(20261212)
    allowed_total = 0
    for _ in range(SEQUENCES):
        pic = random_picture(rng)
        limits = random_limits(rng)
        places = [("gate", id) for id in GATES] + [("zone", id) for id in ZONES]
        history, allowed = [], []
        now = AS_OF
        for _ in range(rng.randint(1, 25)):
            now += timedelta(seconds=rng.choice([0, 30, 120, 400]))
            source = rng.choice(places + [None, None])
            to = rng.choice([place for place in places if place != source])
            action = move(count=rng.randint(1, 7), role=rng.choice(ROLES), source=source, to=to)
            if guardrails.check(action, pic, True, history, now, limits) is None:
                # Tabloul rămâne cel de la început, deci nicio mutare nu se vede în el (F3).
                status = rng.choice(["executing", "applied", "undoing", "undone"])
                history.append(Past(action=action, status=status, at=now))
                allowed.append(action)
        allowed_total += len(allowed)
        for current in allowed:
            assert current.count <= limits.max_staff_per_move
        for post in pic.posts:
            for role in ROLES:
                present = next((row.present for row in post.staff if row.role == role), 0)
                gone = sum(
                    current.count
                    for current in allowed
                    if current.from_ is not None
                    and (current.from_.kind, current.from_.id) == (post.place.kind, post.place.id)
                    and current.role == role
                )
                floor = minimum(pic, limits, post.place.kind, post.place.id, role)
                if gone:
                    assert present - gone >= floor
        for role in ROLES:
            free = next((row.free for row in pic.staff_pool if row.role == role), 0)
            taken = sum(
                current.count
                for current in allowed
                if current.from_ is None and current.role == role
            )
            assert taken <= free
    # Proprietatea spune ceva doar dacă au trecut destule mutări.
    assert allowed_total > SEQUENCES


def test_property_notifications_never_break_the_rate_limit():
    rng = random.Random(1212)
    targets = [
        ("zone", "zona-a"),
        ("zone", "zona-b"),
        ("poi", "food-corner-bar"),
        ("gate", "poarta-vest"),
    ]
    allowed_total = 0
    for _ in range(SEQUENCES):
        limits = Limits(
            notification_target_seconds=rng.choice([60, 300, 900]),
            notification_window_seconds=rng.choice([600, 1800, 3600]),
            notifications_per_window=rng.randint(1, 6),
        )
        history, allowed = [], []
        seconds = 0
        for _ in range(rng.randint(1, 30)):
            seconds += rng.choice([0, 1, 59, 60, 120, 300, 600])
            now = AS_OF + timedelta(seconds=seconds)
            target = rng.choice(targets)
            action = notify(target=target)
            if guardrails.check(action, PICTURE, True, history, now, limits) is None:
                history.append(
                    Past(
                        action=action,
                        status=rng.choice(["proposed", "executing", "applied"]),
                        at=now,
                    )
                )
                allowed.append((seconds, target))
        allowed_total += len(allowed)
        window, per_window = limits.notification_window_seconds, limits.notifications_per_window
        for end, _ in allowed:
            inside = [moment for moment, _ in allowed if end - window < moment <= end]
            assert len(inside) <= per_window
        for index, (first, target) in enumerate(allowed):
            for second, other in allowed[index + 1 :]:
                if other == target:
                    assert second - first >= limits.notification_target_seconds
    assert allowed_total > SEQUENCES


def test_property_lanes_never_rise_more_than_the_limit_over_the_first_baseline():
    """Schimbări, anulări (în curs sau gata) și tablouri rămase în urmă, amestecate."""
    rng = random.Random(4040)
    allowed_total = undos = 0
    for _ in range(SEQUENCES):
        limits = Limits(
            max_gate_lanes_increase=rng.randint(0, 3),
            post_cooldown_seconds=rng.choice([1, 300]),
            undo_hold_seconds=rng.choice([0, 1800]),
        )
        first = {id: rng.randint(1, 6) for id in GATES}
        # Ce are simulatorul și ce arată tabloul, care poate rămâne în urmă.
        base, shown = dict(first), dict(first)
        history = []
        now = AS_OF
        for _ in range(rng.randint(1, 20)):
            now += timedelta(seconds=rng.choice([0, 120, 301, 2000]))
            if rng.random() < 0.7:
                shown = dict(base)
            target = rng.choice(GATES)
            applied = [
                index
                for index, entry in enumerate(history)
                if not entry.undo and entry.status == "applied" and entry.action.gate_id == target
            ]
            if applied and rng.random() < 0.3:
                # Omul anulează ultima schimbare aplicată a porții; inversa merge sau a mers.
                entry = history[applied[-1]]
                status = rng.choice(["undoing", "undone"])
                history[applied[-1]] = Past(
                    action=entry.action,
                    status=status,
                    at=entry.at,
                    effect=entry.effect,
                    undone_at=now,
                )
                back = lanes(entry.effect.previous_lanes, target)
                if status == "undone":
                    effect = schemas.CommandEffect(previous_lanes=base[target])
                    history.append(
                        Past(action=back, status="applied", at=now, undo=True, effect=effect)
                    )
                    base[target] = entry.effect.previous_lanes
                else:
                    history.append(Past(action=back, status="executing", at=now, undo=True))
                undos += 1
                continue
            pic = picture(gates=[gate(id, id, base_lanes=shown[id]) for id in GATES], incidents=[])
            action = lanes(rng.randint(1, 12), target)
            if guardrails.check(action, pic, True, history, now, limits) is None:
                allowed_total += 1
                assert action.lanes <= first[target] + limits.max_gate_lanes_increase
                effect = schemas.CommandEffect(previous_lanes=base[target])
                history.append(Past(action=action, status="applied", at=now, effect=effect))
                base[target] = action.lanes
            elif rng.random() < 0.2:
                # Acțiuni care nu au schimbat nimic nu mută reperul.
                status = rng.choice(["refused", "rejected", "expired"])
                history.append(Past(action=action, status=status, at=now))
    assert allowed_total > SEQUENCES
    assert undos > SEQUENCES // 4
