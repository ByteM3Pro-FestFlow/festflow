"""Limitele agentului (`festflow.services.guardrails`): funcții pure, fără bază de date.

Fiecare rând din tabelele regulilor are un test; valorile așteptate sunt calculate de mână, în
comentarii. „Acum” este 21:10 pe ceasul evenimentului, iar tabloul este de la 21:00.
"""

import ast
import dataclasses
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
    released=False,
):
    return Past(
        action=action,
        status=status,
        at=at,
        undo=undo,
        effect=effect,
        shown=shown,
        undone_at=undone_at,
        released=released,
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
        act("set_gate_lanes", gate_id="poarta-nord", lanes=3),
        act("set_gate_open", gate_id="poarta-nord", open=False),
        act("set_stand_servers", poi_id="toaleta-vest", servers=2),
        act("set_stand_open", poi_id="toaleta-vest", open=False),
        notify(target=("poi", "toaleta-vest")),
        notify(target=("gate", "poarta-nord")),
        notify(target=("gate", "poarta-vest"), suggest=("gate", "poarta-nord")),
        notify(suggest=("poi", "toaleta-vest")),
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
        notify(target=("zone", "zona-inexistenta"), suggest=("poi", "food-corner-bar")),
        notify(target=("gate", "poarta-vest"), suggest=("gate", "poarta-est")),
        notify(target=("gate", "poarta-vest"), suggest=("zone", "zona-inexistenta")),
    ],
)
def test_g2_passes_known_places_and_does_not_check_zones_or_paths(action):
    assert refused(action) is None


@pytest.mark.parametrize("stand", ["food-corner-bar", "toaleta-vest"])
def test_g2_a_move_to_a_stand_is_unsupported(stand):
    # B2: contractul spune că simulatorul refuză un `poi` ca destinație cu `unsupported_place`;
    # felul locului este motivul, fie că standul este în tablou, fie că nu.
    for action in (
        move(to=("poi", stand)),
        move(role="security", source=("zone", "beraria"), to=("poi", stand)),
    ):
        refusal = guardrails.check(action, PICTURE, True, [], NOW, LIMITS)
        assert refusal is not None and refusal.code == "unsupported_place"
        assert f"standul {stand}" in refusal.message and refusal.message.endswith(".")
    # Tabloul vechi se spune întâi (G1); o notificare pentru cei de lângă stand rămâne permisă.
    assert refused(move(to=("poi", stand)), fresh=False) == "stale_picture"
    assert refused(notify(target=("poi", "food-corner-bar"))) is None


@pytest.mark.parametrize(
    "action",
    [
        # C5: contractul numește ținta: `zone`, `gate` sau `poi`.
        notify(target=("incident", "incident-4")),
        notify(target=("path", "aleea-mare")),
        # Felul se verifică înainte să se caute locul în tablou.
        notify(target=("incident", "incident-99")),
        # Alternativa: o zonă, un stand sau, doar pentru o țintă poartă, o poartă.
        notify(suggest=("incident", "incident-4")),
        notify(suggest=("path", "aleea-mare")),
        notify(suggest=("gate", "poarta-vest")),
        notify(target=("zone", "beraria"), suggest=("gate", "poarta-vest")),
        notify(target=("zone", "beraria"), suggest=("gate", "poarta-nord")),
    ],
)
def test_g2_a_notification_goes_only_where_the_contract_says(action):
    refusal = guardrails.check(action, PICTURE, True, [], NOW, LIMITS)
    assert refusal is not None and refusal.code == "unsupported_place"
    assert refusal.message.endswith(".") and len(refusal.message) <= 300


@pytest.mark.parametrize(
    "action",
    [
        notify(target=("zone", "beraria")),
        notify(target=("gate", "poarta-vest")),
        notify(target=("poi", "food-corner-bar")),
        notify(target=("zone", "beraria"), suggest=("zone", "food-corner")),
        notify(target=("zone", "beraria"), suggest=("poi", "food-corner-bar")),
        notify(target=("gate", "poarta-vest"), suggest=("gate", "poarta-est")),
    ],
)
def test_g2_a_notification_to_a_zone_gate_or_stand_passes(action):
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


def opening(status, shown=False, gate_id="poarta-est", open=True, undo=False):
    action = act("set_gate_open", gate_id=gate_id, open=open)
    return past(action, status, undo=undo, shown=shown, undone_at=NOW - timedelta(hours=2))


@pytest.mark.parametrize(
    ("status", "shown"),
    [
        ("executing", False),
        ("executing", True),
        ("failed", False),
        ("failed", True),
        ("undoing", False),
        ("undoing", True),
        ("applied", False),
        ("applied", None),
        # Doar `True` înseamnă „se vede”.
        ("applied", 1),
        ("undone", False),
        ("undone", "da"),
    ],
)
@pytest.mark.parametrize("open", [True, False])
def test_g4_a_gate_change_the_picture_may_not_show_keeps_the_larger_minimum(status, shown, open):
    # C2: Poarta Est e închisă în tablou, cu 2 angajați de poartă; dispecerul cere 2 la una
    # deschisă. Cât nu se știe dacă agentul a deschis-o, de acolo nu pleacă niciunul.
    action = move(source=("gate", "poarta-est"), to=("zone", "beraria"))
    assert refused(action, [opening(status, shown, open=open)]) == "min_staff_at_post"


@pytest.mark.parametrize("status", ["applied", "undone"])
def test_g4_a_gate_change_the_picture_shows_uses_the_picture(status):
    action = move(source=("gate", "poarta-est"), to=("zone", "beraria"))
    assert refused(action, [opening(status, True)]) is None


@pytest.mark.parametrize("status", ["proposed", "refused", "rejected", "expired"])
def test_g4_a_gate_change_that_never_left_changes_nothing(status):
    action = move(source=("gate", "poarta-est"), to=("zone", "beraria"))
    assert refused(action, [opening(status)]) is None


def test_g4_only_a_change_of_that_gate_s_open_state_counts():
    action = move(source=("gate", "poarta-est"), to=("zone", "beraria"))
    # Altă poartă, inversa trimisă de o anulare și culoarele aceleiași porți nu spun nimic.
    assert refused(action, [opening("failed", gate_id="poarta-vest")]) is None
    assert refused(action, [opening("executing", undo=True)]) is None
    lanes_change = past(act("set_gate_lanes", gate_id="poarta-est", lanes=2), "failed")
    assert refused(action, [lanes_change]) is None
    # Minimul celorlalte roluri nu depinde de poartă.
    posts = [staffing("gate", "poarta-est", "Acces rapid Est", gate=2, security=2)]
    guard = move(role="security", source=("gate", "poarta-est"), to=("zone", "beraria"))
    assert refused(guard, [opening("failed")], pic=picture(posts=posts)) is None


LONG_AGO = NOW - timedelta(hours=2)
FROM_BAR = move(role="security", source=("zone", "beraria"), to=("gate", "poarta-vest"))


def arrived(
    status, shown, source=("gate", "poarta-est"), role="security", to=("zone", "beraria")
):
    """O mutare de dinainte spre berărie, de la alt post, anulată de un om cu mult timp în urmă."""
    earlier = move(role=role, to=to, source=source)
    return past(earlier, status, at=LONG_AGO, shown=shown, undone_at=LONG_AGO)


@pytest.mark.parametrize(
    ("status", "shown"),
    [("undone", False), ("undone", None), ("undone", 1), ("undoing", False), ("undoing", True)],
)
def test_g4_an_undone_move_took_its_people_from_the_destination(status, shown):
    # C3: berăria are 2 de pază în tablou, minimum 1. Unul venise printr-o mutare pe care un om
    # a anulat-o, iar tabloul nu arată încă eliberarea: de fapt mai este unul.
    assert refused(FROM_BAR, [arrived(status, shown)]) == "min_staff_at_post"


def test_g4_an_undone_move_the_picture_shows_is_not_subtracted():
    assert refused(FROM_BAR, [arrived("undone", True)]) is None


@pytest.mark.parametrize("shown", [False, True])
@pytest.mark.parametrize("status", ["applied", "executing", "failed"])
def test_g4_a_move_that_was_not_undone_still_counts_at_its_destination(status, shown):
    # D1: berăria are 2 de pază, minimum 1; unul a fost adus de agent și pleacă la eliberare
    # (anularea unui om sau cea automată de la `undo_until`), deci nu ține minimul.
    earlier = arrived(status, shown, source=("gate", "poarta-vest"))
    assert refused(FROM_BAR, [earlier]) == "min_staff_at_post"


def test_g4_an_undone_move_counts_only_at_its_own_destination_and_role():
    assert refused(FROM_BAR, [arrived("undone", False, to=("zone", "food-corner"))]) is None
    assert refused(FROM_BAR, [arrived("undone", False, role="medical")]) is None
    assert refused(FROM_BAR, [arrived("undone", False, to=("gate", "beraria"))]) is None


def test_g4_an_undone_move_is_subtracted_once():
    # Venită din rezervă și anulată: contează și ca plecată din rezervă, și ca eliberată de la
    # destinație, dar oamenii ei se scad o singură dată. Din 3 de pază, minimum 1, pleacă 1.
    posts = [staffing("zone", "beraria", "Berăria Nibiru", security=3)]
    lost = [arrived("undone", False, source=None)]
    assert refused(FROM_BAR, lost, pic=picture(posts=posts)) is None
    two = move(count=2, role="security", source=("zone", "beraria"), to=("gate", "poarta-vest"))
    assert refused(two, lost, pic=picture(posts=posts)) == "min_staff_at_post"


# --- D1: oamenii aduși de agent nu țin minimul postului ---

VEST = ("gate", "poarta-vest")
EST = ("gate", "poarta-est")
D1_NOW = NOW + timedelta(minutes=1)
# Agentul a adus la 21:01 doi angajați de poartă din rezervă la Poarta Vest.
BROUGHT_AT = AS_OF + timedelta(minutes=1)
BROUGHT_IN = move(count=2, to=VEST)
# Aceeași mutare, de la alt post: nu poate fi luată din Poarta Vest, deci se scade doar ca adusă.
ARRIVING = move(count=2, source=EST, to=VEST)
TAKE_ONE = move(source=VEST, to=EST)
TAKE_TWO = move(count=2, source=VEST, to=EST)
# Anularea unui om, mult în afara pauzei de după anulare (G6).
UNDONE_LONG_AGO = NOW - timedelta(hours=3)


def at_vest(gate_staff):
    """Tabloul de la 21:10: Poarta Vest deschisă (minimum 2 de la dispecer) cu atâția de poartă."""
    posts = [
        staffing("gate", "poarta-vest", "Acces rapid Vest", gate=gate_staff, security=2),
        staffing("gate", "poarta-est", "Acces rapid Est", gate=2),
    ]
    return picture(as_of=stamp(AS_OF + timedelta(minutes=10)), posts=posts)


def brought(status="applied", shown=True, released=False, action=BROUGHT_IN):
    return past(
        action,
        status,
        at=BROUGHT_AT,
        shown=shown,
        released=released,
        undone_at=UNDONE_LONG_AGO,
    )


def d1(action, earlier, pic=None):
    return refused(action, earlier, pic=pic or at_vest(4), now=D1_NOW)


def test_d1_the_release_first_path_is_refused():
    # Tabloul arată 4 la Poarta Vest: 2 ai ei și 2 aduși de agent. Eliberarea lor (aici
    # automată, de la `undo_until`) este pe drum; dacă agentul ar lua 2, ar rămâne 0 < 2.
    release = act("release_staff", command_id=str(COMMAND))
    assert d1(release, [brought()]) is None
    earlier = [brought(), past(release, "executing", at=D1_NOW)]
    assert d1(TAKE_TWO, earlier) == "min_staff_at_post"
    assert d1(TAKE_ONE, earlier) == "min_staff_at_post"


def test_d1_the_move_first_path_is_refused():
    # Aceeași mutare înainte de eliberare: simulatorul ia întâi oamenii nefixați, iar eliberarea
    # de după lasă poarta goală.
    assert d1(TAKE_TWO, [brought()]) == "min_staff_at_post"
    assert d1(TAKE_ONE, [brought()]) == "min_staff_at_post"


def test_d1_once_the_picture_shows_the_release_the_picture_tells_the_truth():
    # 4 − 0 = 4: pleacă 2, rămân 2.
    assert d1(TAKE_TWO, [brought(released=True)]) is None
    assert d1(move(count=3, source=VEST, to=EST), [brought(released=True)]) == "min_staff_at_post"


def test_d1_leaves_exactly_the_minimum():
    # 5 − 2 aduși = 3: pleacă 1, rămân 2; 2 ar lăsa 1.
    assert d1(TAKE_ONE, [brought()], pic=at_vest(5)) is None
    assert d1(TAKE_TWO, [brought()], pic=at_vest(5)) == "min_staff_at_post"


@pytest.mark.parametrize("released", [1, "da", None, [True], object()])
def test_d1_released_counts_only_when_it_is_exactly_true(released):
    assert d1(TAKE_TWO, [brought(released=released)]) == "min_staff_at_post"


@pytest.mark.parametrize(
    ("status", "shown", "released"),
    [
        ("executing", False, False),
        ("executing", True, True),
        ("failed", False, False),
        ("failed", True, True),
        # `shown` nu contează: tabloul arată oamenii aduși, nu eliberarea lor.
        ("applied", False, False),
        ("applied", True, False),
        # C3: inversa poate să fi fost aplicată deja; `released` nu schimbă nimic.
        ("undoing", True, True),
        ("undoing", False, False),
        # C3: la o mutare anulată, `shown` spune dacă tabloul arată eliberarea.
        ("undone", False, True),
        ("undone", None, True),
    ],
)
def test_d1_a_move_to_the_post_is_subtracted_until_the_picture_shows_it_released(
    status, shown, released
):
    # Mutarea vine de la Poarta Est, deci nu poate fi plecată din Poarta Vest: se scade doar
    # ca adusă. 4 − 2 = 2: nu mai pleacă niciunul.
    earlier = [brought(status, shown, released, ARRIVING)]
    assert d1(TAKE_ONE, earlier) == "min_staff_at_post"


@pytest.mark.parametrize(
    ("status", "shown", "released"),
    [
        ("applied", True, True),
        ("applied", False, True),
        ("undone", True, False),
        ("undone", True, True),
        ("proposed", False, False),
        ("refused", False, False),
        ("rejected", False, False),
        ("expired", False, False),
    ],
)
def test_d1_a_move_the_picture_shows_released_or_that_never_went_is_not_subtracted(
    status, shown, released
):
    earlier = [brought(status, shown, released, ARRIVING)]
    assert d1(TAKE_TWO, earlier) is None


@pytest.mark.parametrize("status", ["applied", "executing", "failed"])
def test_d1_a_move_to_an_incident_is_not_subtracted(status):
    # Incidentul este chiar la Poarta Vest, dar cei trimiși acolo nu sunt la post și nu primesc
    # eliberarea automată; mutarea nu se scade.
    located = incident("incident-3", "gate_surge")
    located["place"] = {"kind": "gate", "id": "poarta-vest"}
    pic = at_vest(4).model_copy(
        update={"incidents": [schemas.Incident.model_validate(located)]}
    )
    to_incident = move(count=2, source=EST, to=("incident", "incident-3"))
    earlier = [brought(status, True, False, to_incident)]
    assert d1(TAKE_TWO, earlier, pic=pic) is None


def test_d1_a_move_of_another_role_or_to_another_place_is_not_subtracted():
    others = [
        brought(action=move(count=2, role="security", source=EST, to=VEST)),
        brought(action=move(count=2, source=VEST, to=("zone", "beraria"))),
        brought(action=move(count=2, to=("zone", "poarta-vest"))),
        brought(action=move(count=2, to=EST)),
    ]
    # Mutarea de la Poarta Vest se vede deja în tablou, iar cea din rezervă la fel (`shown`).
    assert d1(TAKE_TWO, others) is None


def test_d1_a_pool_move_to_the_post_is_subtracted_once():
    # Din rezervă spre Poarta Vest, nearătată de tablou: poate să fi plecat chiar de aici (F4) și
    # este și adusă aici (D1), dar oamenii ei se scad o singură dată. 4 − 1 = 3: pleacă 1.
    once = [brought(shown=False, action=move(count=1, to=VEST))]
    assert d1(TAKE_ONE, once) is None
    assert d1(TAKE_TWO, once) == "min_staff_at_post"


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
    # O mutare din rezervă spre alt loc, ca pauza de după anulare (G6) să nu se amestece.
    pool = move(to=("zone", "food-corner"))
    assert refused(OUT, [past(pool, status, shown=True)]) is None
    assert refused(OUT, [past(pool, status)]) == "min_staff_at_post"
    # De la același post, o mutare anulată ține locul prin G6 cât durează pauza.
    held = None if status == "applied" else "post_cooldown"
    assert refused(OUT, [past(OUT, status, shown=True)]) == held
    if status != "undoing":
        over = past(OUT, status, shown=True, undone_at=NOW - timedelta(hours=3))
        assert refused(OUT, [over]) is None


def test_g4_does_not_compare_at_with_as_of():
    # F3: `at == as_of` nu înseamnă că tabloul o arată; doar `shown` o spune.
    assert refused(OUT, [past(OUT, "applied", at=AS_OF)]) == "min_staff_at_post"
    assert (
        refused(OUT, [past(OUT, "applied", at=AS_OF - timedelta(hours=2))]) == "min_staff_at_post"
    )


def test_g4_an_executing_move_counts_even_when_marked_shown():
    assert refused(OUT, [past(OUT, "executing", shown=True)]) == "min_staff_at_post"


@pytest.mark.parametrize("shown", ["da", "no", 1, [True], object()])
def test_shown_counts_only_when_it_is_exactly_true(shown):
    # A3: orice altceva decât `True` înseamnă că tabloul nu arată încă mutarea.
    assert refused(OUT, [past(OUT, "applied", shown=shown)]) == "min_staff_at_post"
    assert refused(OUT, [past(move(to=("zone", "beraria")), "undone", shown=shown)]) == (
        "min_staff_at_post"
    )
    taken = past(move(count=1, role="security", to=("zone", "beraria")), "applied", shown=shown)
    assert refused(move(count=2, role="security"), [taken]) == "no_staff_available"


def test_check_reads_past_once_whatever_iterable_it_is():
    # A2: un generator se golește la prima trecere; refuzurile trebuie să fie ale unei liste.
    again = move(to=("gate", "poarta-est"))
    cases = [
        (OUT, [past(OUT)], PICTURE, "min_staff_at_post"),
        (move(count=4), [past(move(count=3, to=("zone", "beraria")))], PICTURE, (
            "no_staff_available"
        )),
        (again, [past(again, "applied", at=NOW, shown=True)], PICTURE, "post_cooldown"),
        (notify(), [past(notify(), "applied", at=NOW)], PICTURE, "notification_rate_limit"),
        (lanes(6), [lanes_past(2)], with_base(4), "max_gate_lanes"),
    ]
    for action, earlier, pic, expected in cases:
        assert refused(action, earlier, pic=pic) == expected
        result = guardrails.check(action, pic, True, (entry for entry in earlier), NOW, LIMITS)
        assert result is not None and result.code == expected
        result = guardrails.check(action, pic, True, iter(tuple(earlier)), NOW, LIMITS)
        assert result is not None and result.code == expected


@pytest.mark.parametrize("status", ["proposed", "refused", "rejected", "expired"])
def test_g4_ignores_moves_that_did_not_leave(status):
    assert refused(OUT, [past(OUT, status)]) is None


@pytest.mark.parametrize("shown", [False, True])
def test_g4_a_failed_move_counts_as_gone(shown):
    # B1: comanda a rămas fără rezultat, dar simulatorul poate să o fi aplicat. 3 angajați de
    # poartă la Poarta Vest, minimum 2: după o mutare `failed` de 1, a doua ar lăsa 1. Nu se
    # socotește niciodată arătată de tablou, oricât de veche este.
    lost = past(OUT, "failed", at=NOW - timedelta(hours=5), shown=shown)
    assert refused(OUT, [lost]) == "min_staff_at_post"
    # Și o mutare `failed` din rezervă poate să fi luat oameni chiar de aici (F4).
    pool = past(move(to=("zone", "food-corner")), "failed", shown=shown)
    assert refused(OUT, [pool]) == "min_staff_at_post"
    # Alt rol sau alt post nu contează.
    other_role = move(role="security", source=SOURCE, to=("zone", "beraria"))
    other_post = move(source=("gate", "poarta-est"), to=("zone", "beraria"))
    assert refused(OUT, [past(other_role, "failed"), past(other_post, "failed")]) is None


def test_g4_a_failed_move_adds_nobody_at_its_destination():
    # B1 și D1: doi angajați trimiși spre Poarta Vest printr-o comandă `failed` nu se adaugă
    # celor 5 din tablou; poate au ajuns și tabloul îi arată deja, iar atunci pleacă la
    # eliberare, deci se scad: 5 − 2 = 3, minimum 2, pleacă unul singur.
    pic = picture(posts=[staffing("gate", "poarta-vest", "Acces rapid Vest", gate=5)])
    arriving = past(move(count=2, source=("gate", "poarta-est"), to=SOURCE), "failed")
    assert refused(OUT, [arriving], pic=pic) is None
    assert (
        refused(move(count=2, source=SOURCE, to=("zone", "beraria")), [arriving], pic=pic)
        == "min_staff_at_post"
    )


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
    # Locul există în tablou, dar acolo nu stau angajați la post: codul din contract (A9).
    pic = picture(posts=[staffing(source[0], source[1], "Loc", gate=5)])
    assert refused(move(source=source, to=("zone", "beraria")), pic=pic) == "unsupported_place"


def test_f5_the_kind_of_the_source_is_checked_before_the_place_exists():
    # Un incident care nici nu este în tablou: tot felul locului este motivul.
    action = move(source=("incident", "incident-99"), to=("zone", "beraria"))
    assert refused(action) == "unsupported_place"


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


@pytest.mark.parametrize("shown", [False, True])
def test_g5_a_failed_pool_move_counts_as_taken(shown):
    # B1: 6 liberi de poartă; 3 au plecat poate cu o comandă `failed`, deci rămân 3 de trimis.
    taken = past(move(count=3, to=("zone", "beraria")), "failed", shown=shown)
    assert refused(move(count=4), [taken]) == "no_staff_available"
    assert refused(move(count=3), [taken]) is None
    # O mutare `failed` de la un post nu ia din rezervă.
    from_post = past(move(count=3, source=("gate", "poarta-est"), to=("zone", "beraria")), "failed")
    assert refused(move(count=4), [from_post]) is None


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
    # `shown` și `released`: tabloul arată deja mutarea și eliberarea ei, ca G4 să nu o mai
    # scadă (nici ca plecată, nici ca adusă la post) și să rămână doar G6.
    earlier = past(earlier, "applied", at=RECENT, shown=True, released=True)
    assert refused(action, [earlier]) == "post_cooldown"


def test_g6_compares_kind_and_id():
    earlier = move(to=("zone", "poarta-est"))
    assert refused(move(to=("gate", "poarta-est")), [past(earlier, at=RECENT)]) is None


def test_g6_a_missing_source_matches_nothing():
    earlier = move(to=("zone", "beraria"))
    assert refused(move(to=("zone", "food-corner")), [past(earlier, at=RECENT)]) is None


def test_g6_ignores_an_undo():
    earlier = move(to=("gate", "poarta-est"))
    assert refused(move(to=("gate", "poarta-est")), [past(earlier, at=RECENT, undo=True)]) is None


@pytest.mark.parametrize("status", ["proposed", "refused", "rejected", "expired"])
def test_g6_ignores_actions_that_did_not_change_anything(status):
    earlier = move(to=("gate", "poarta-est"))
    assert refused(move(to=("gate", "poarta-est")), [past(earlier, status, at=RECENT)]) is None


@pytest.mark.parametrize(
    ("earlier", "action"),
    [
        (move(to=("gate", "poarta-est")), move(to=("gate", "poarta-est"))),
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=3),
            act("set_gate_lanes", gate_id="poarta-vest", lanes=3),
        ),
        (
            act("set_gate_open", gate_id="poarta-vest", open=False),
            act("set_gate_open", gate_id="poarta-vest", open=True),
        ),
        (
            act("set_stand_servers", poi_id="food-corner-bar", servers=2),
            act("set_stand_servers", poi_id="food-corner-bar", servers=3),
        ),
        (
            act("set_stand_open", poi_id="food-corner-bar", open=False),
            act("set_stand_open", poi_id="food-corner-bar", open=True),
        ),
        (
            act("set_zone_closed", zone_id="beraria", closed=True),
            act("set_zone_closed", zone_id="beraria", closed=False),
        ),
        (
            act("set_path_closed", path_id="poarta-vest--j-nord-vest", closed=True),
            act("set_path_closed", path_id="poarta-vest--j-nord-vest", closed=False),
        ),
        (act("set_dispatcher", enabled=False), act("set_dispatcher", enabled=True)),
    ],
    ids=lambda action: action.kind,
)
def test_g6_a_failed_command_starts_the_cooldown(earlier, action):
    # C1: o comandă fără rezultat poate să fi fost aplicată, deci ține pauza ca una `executing`.
    assert refused(action, [past(earlier, "failed", at=RECENT)]) == "post_cooldown"
    assert refused(action, [past(earlier, "executing", at=RECENT)]) == "post_cooldown"
    assert refused(action, [past(earlier, "failed", at=SETTLED)]) is None


def test_failed_counts_wherever_executing_counts():
    # C1: o singură regulă pentru tot modulul.
    sets = {
        name: value
        for name, value in vars(guardrails).items()
        if isinstance(value, frozenset) and "executing" in value
    }
    assert {"MOVED", "LEFT", "UNSETTLED", "NOTIFIED", "SUPERSEDING", "SETTING_UNKNOWN"} <= set(sets)
    for name, value in sets.items():
        assert "failed" in value, name
    assert (
        "Oriunde o regulă numără o comandă `executing`, una `failed` contează exact la fel, până "
        "când un rezultat târziu o face `applied` sau `refused`"
    ) in plain(guardrails.__doc__)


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


@pytest.mark.parametrize("status", ["refused", "rejected", "expired", "undone"])
def test_g7_ignores_notifications_that_did_not_go(status):
    assert refused(notify(), [past(notify(), status, at=NOW)]) is None


def test_g7_a_failed_notification_counts_like_one_in_flight():
    # C1: aceeași țintă, apoi fereastra: 6 notificări fără rezultat în ultima oră.
    assert refused(notify(), [past(notify(), "failed", at=NOW)]) == "notification_rate_limit"
    lost = [
        past(notify(target=("zone", f"zona-{index}")), "failed", at=NOW - timedelta(minutes=20))
        for index in range(6)
    ]
    assert refused(notify(), lost) == "notification_rate_limit"
    assert refused(notify(), lost[:5]) is None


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


# --- F8, A4, A6: anularea unui om ține ---

HELD = NOW - timedelta(seconds=1799)
RELEASED = NOW - timedelta(seconds=1800)
LONG_AGO = NOW - timedelta(hours=3)
JUST_NOW = NOW - timedelta(seconds=10)


def hold_refusal(action, earlier, pic=PICTURE, limits=LIMITS):
    return guardrails.check(action, pic, True, earlier, NOW, limits)


@pytest.mark.parametrize("action", SAME_THING)
def test_g6_an_undone_action_holds_the_same_thing_until_the_hold_ends(action):
    earlier = past(action, "undone", at=LONG_AGO, undone_at=HELD, effect=KNOWN_LANES)
    refusal = hold_refusal(action, [earlier])
    assert refusal.code == "post_cooldown"
    assert "a anulat" in refusal.message
    released = past(action, "undone", at=LONG_AGO, undone_at=RELEASED, effect=KNOWN_LANES)
    assert refused(action, [released]) is None


@pytest.mark.parametrize("undone_at", [None, JUST_NOW, HELD, RELEASED, LONG_AGO])
@pytest.mark.parametrize("action", SAME_THING)
def test_g6_an_undo_in_flight_always_holds_the_same_thing(action, undone_at):
    # A4: cât inversa nu are rezultat, agentul nu atinge acel lucru, oricât a trecut.
    earlier = past(action, "undoing", at=LONG_AGO, undone_at=undone_at, effect=KNOWN_LANES)
    refusal = hold_refusal(action, [earlier])
    assert refusal.code == "post_cooldown"
    assert "anularea este încă în curs" in refusal.message


@pytest.mark.parametrize("at", [JUST_NOW, HELD, RELEASED, LONG_AGO])
@pytest.mark.parametrize("action", SAME_THING)
def test_g6_an_undone_action_without_undone_at_holds(action, at):
    # A4: fără momentul anulării nu se știe când se termină pauza, deci ține.
    refusal = hold_refusal(action, [past(action, "undone", at=at, effect=KNOWN_LANES)])
    assert refusal.code == "post_cooldown"
    assert "nu se știe" in refusal.message


@pytest.mark.parametrize(
    ("status", "undone_at", "expected"),
    [
        ("undone", HELD, "post_cooldown"),
        ("undone", RELEASED, None),
        ("undone", None, "post_cooldown"),
        ("undoing", HELD, "post_cooldown"),
        ("undoing", RELEASED, "post_cooldown"),
        ("undoing", None, "post_cooldown"),
    ],
)
def test_g6_an_undo_holds_the_places_of_a_move(status, undone_at, expected):
    earlier = past(
        move(source=("gate", "poarta-vest"), to=("zone", "beraria")),
        status,
        at=LONG_AGO,
        undone_at=undone_at,
        shown=True,
    )
    assert refused(move(to=("zone", "beraria")), [earlier]) == expected
    assert refused(move(to=("zone", "food-corner")), [earlier]) is None


def test_g6_the_hold_follows_the_limit_given():
    action = act("set_gate_open", gate_id="poarta-vest", open=False)
    earlier = [past(action, "undone", at=LONG_AGO, undone_at=NOW - timedelta(seconds=60))]
    # D2: pauza de după anulare nu poate fi mai scurtă decât cea obișnuită.
    short = Limits(post_cooldown_seconds=60, undo_hold_seconds=60)
    assert refused(action, earlier, limits=short) is None
    longer = Limits(post_cooldown_seconds=60, undo_hold_seconds=61)
    assert refused(action, earlier, limits=longer) == "post_cooldown"


def test_g6_the_hold_message_says_how_long_ago():
    action = act("set_gate_open", gate_id="poarta-vest", open=False)
    earlier = [
        past(action, "undone", at=LONG_AGO, undone_at=NOW - timedelta(minutes=7, seconds=30))
    ]
    message = hold_refusal(action, earlier).message
    assert "7 minute" in message and len(message) <= 300


def test_g6_an_undone_at_in_the_future_holds():
    action = act("set_gate_open", gate_id="poarta-vest", open=False)
    earlier = [past(action, "undone", at=LONG_AGO, undone_at=NOW + timedelta(minutes=10))]
    assert refused(action, earlier) == "post_cooldown"


def test_g6_an_undo_the_simulator_refused_does_not_hold():
    # Starea s-a întors la `applied`: schimbarea a rămas, deci contează doar pauza obișnuită.
    action = act("set_gate_open", gate_id="poarta-vest", open=False)
    assert refused(action, [past(action, "applied", at=LONG_AGO, undone_at=JUST_NOW)]) is None


def test_g6_the_hold_keeps_to_the_same_thing():
    # A6: alt lucru al aceleiași porți rămâne permis.
    undone_lanes = past(lanes(4), "undone", at=LONG_AGO, undone_at=JUST_NOW, effect=KNOWN_LANES)
    assert refused(move(count=4, to=("gate", "poarta-vest")), [undone_lanes]) is None
    closed = act("set_gate_open", gate_id="poarta-vest", open=False)
    undone_open = past(closed, "undone", at=LONG_AGO, undone_at=JUST_NOW)
    assert refused(lanes(1), [undone_open]) is None
    assert refused(lanes(3), [undone_open]) is None


ARENA = {"kind": "zone", "id": "arena", "name": "Arena"}
# Incidentele 3 și 5 sunt în zona Arena; incidentul 4 nu are loc în tablou.
AT_ARENA = picture(
    incidents=[
        {**incident("incident-3", "crowd"), "place": ARENA},
        incident("incident-4", "crowd"),
        {**incident("incident-5", "staff_shortage"), "place": ARENA},
    ]
)
TO_ARENA = move(role="security", to=("zone", "arena"))
TO_INCIDENT = move(role="security", to=("incident", "incident-3"))
FROM_ARENA = move(role="security", source=("zone", "arena"), to=("zone", "beraria"))


@pytest.mark.parametrize(
    ("earlier", "action"),
    [
        (TO_ARENA, TO_INCIDENT),
        (TO_INCIDENT, TO_ARENA),
        (FROM_ARENA, TO_INCIDENT),
        (TO_INCIDENT, TO_INCIDENT),
        (move(role="security", to=("incident", "incident-5")), TO_INCIDENT),
    ],
)
def test_g6_a_move_to_an_incident_counts_as_a_move_to_its_place(earlier, action):
    # A6, pauza obișnuită: mutarea de dinainte se vede deja în tablou, deci rămâne doar G6.
    recent = [past(earlier, "applied", at=RECENT, shown=True)]
    assert refused(action, recent, pic=AT_ARENA) == "post_cooldown"
    assert refused(action, [past(earlier, "applied", at=SETTLED, shown=True)], pic=AT_ARENA) is None
    # A6, pauza de după anularea unui om.
    undone = [past(earlier, "undone", at=LONG_AGO, undone_at=JUST_NOW, shown=True)]
    assert refused(action, undone, pic=AT_ARENA) == "post_cooldown"
    in_flight = [past(earlier, "undoing", at=LONG_AGO, undone_at=LONG_AGO, shown=True)]
    assert refused(action, in_flight, pic=AT_ARENA) == "post_cooldown"


def test_g6_an_incident_without_a_place_matches_only_by_its_own_id():
    to_plain = move(role="security", to=("incident", "incident-4"))
    for earlier in (TO_ARENA, TO_INCIDENT, FROM_ARENA):
        recent = [past(earlier, "applied", at=RECENT, shown=True)]
        assert refused(to_plain, recent, pic=AT_ARENA) is None
    recent = [past(to_plain, "applied", at=RECENT, shown=True)]
    assert refused(to_plain, recent, pic=AT_ARENA) == "post_cooldown"
    assert refused(TO_ARENA, recent, pic=AT_ARENA) is None
    # Tabloul de bază nu spune unde este incidentul 3.
    recent = [past(TO_ARENA, "applied", at=RECENT, shown=True)]
    assert refused(TO_INCIDENT, recent) is None


def test_g6_an_incident_absent_from_the_picture_matches_only_by_its_own_id():
    gone = move(role="security", to=("incident", "incident-99"))
    recent = [past(gone, "applied", at=RECENT, shown=True)]
    assert refused(TO_ARENA, recent, pic=AT_ARENA) is None
    assert refused(TO_INCIDENT, recent, pic=AT_ARENA) is None
    undone = [past(gone, "undone", at=LONG_AGO, undone_at=JUST_NOW, shown=True)]
    assert refused(TO_ARENA, undone, pic=AT_ARENA) is None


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


@pytest.mark.parametrize("status", STATUSES)
def test_check_refuses_a_naive_undone_at_on_any_entry(status):
    # A11: și pe o acțiune care nu are legătură cu cea verificată, și la `release_staff`.
    other = act("set_stand_open", poi_id="food-corner-bar", open=False)
    naive = past(other, status, at=LONG_AGO, undone_at=NOW.replace(tzinfo=None))
    for action in (move(), act("release_staff", command_id=str(COMMAND)), other):
        with pytest.raises(ValueError):
            guardrails.check(action, PICTURE, True, [naive], NOW, LIMITS)


def test_g7_names_the_target_from_the_picture():
    note = notify(target=("gate", "poarta-vest"))
    message = guardrails.check(note, PICTURE, True, [past(note, at=NOW)], NOW, LIMITS).message
    assert "Acces rapid Vest" in message
    note = notify(target=("zone", "beraria"))
    message = guardrails.check(note, PICTURE, True, [past(note, at=NOW)], NOW, LIMITS).message
    assert "Berăria Nibiru" in message
    note = notify(target=("zone", "zona-fara-nume"))
    message = guardrails.check(note, PICTURE, True, [past(note, at=NOW)], NOW, LIMITS).message
    assert "zona zona-fara-nume" in message


def test_g7_the_name_of_a_gate_comes_from_gates_before_posts():
    # A11: aceeași poartă are un nume în `gates` și altul pe rândul ei din `posts`.
    posts = [staffing("gate", "poarta-vest", "Postul de la Vest", gate=3)]
    note = notify(target=("gate", "poarta-vest"))
    earlier = [past(note, at=NOW)]
    message = guardrails.check(note, picture(posts=posts), True, earlier, NOW, LIMITS).message
    assert "Acces rapid Vest" in message and "Postul de la Vest" not in message
    # Fără nume în `gates`, rămâne cel din `posts`.
    unnamed = gate("poarta-vest", "x")
    del unnamed["name"]
    pic = picture(posts=posts, gates=[unnamed])
    message = guardrails.check(note, pic, True, earlier, NOW, LIMITS).message
    assert "Postul de la Vest" in message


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
        (notify(suggest=("poi", "toaleta-vest")), [past(notify(), at=NOW)], True, "unknown_place"),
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
        (move(source=("incident", "incident-3"), to=("zone", "beraria")), [], PICTURE),
        (lanes(4), [sent(3, "failed")], with_base(3)),
        (lanes(3), [lanes_past(None)], PICTURE),
        (lanes(3), [past(lanes(3), "undoing", at=LONG_AGO, effect=KNOWN_LANES)], PICTURE),
        (lanes(3), [past(lanes(3), "undone", at=LONG_AGO, effect=KNOWN_LANES)], PICTURE),
        (
            lanes(3),
            [past(lanes(3), "undone", at=LONG_AGO, undone_at=JUST_NOW, effect=KNOWN_LANES)],
            PICTURE,
        ),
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
    previous,
    status="applied",
    at=NOW - timedelta(hours=1),
    gate_id="poarta-vest",
    undo=False,
    undone_at=None,
):
    effect = schemas.CommandEffect(previous_lanes=previous) if previous is not None else None
    return past(
        lanes(previous or 1, gate_id), status, at=at, undo=undo, effect=effect, undone_at=undone_at
    )


def sent(count, status, at=NOW - timedelta(hours=1), previous=None, gate_id="poarta-vest", **more):
    """O schimbare de culoare de dinainte: câte a cerut, starea ei și ce era înainte, dacă se știe."""
    effect = schemas.CommandEffect(previous_lanes=previous) if previous is not None else None
    return past(lanes(count, gate_id), status, at=at, effect=effect, **more)


def g8(action, past_actions=(), pic=PICTURE, limits=LIMITS):
    """Doar regula G8, pentru cazurile în care pauza de după o anulare (G6) răspunde prima."""
    result = guardrails._check_lanes(action, pic, tuple(past_actions), limits)
    return None if result is None else result.code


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


@pytest.mark.parametrize("status", ["proposed", "refused", "rejected", "expired"])
def test_g8_a_change_that_never_left_sets_nothing(status):
    # Fără reper din acțiuni, contează baza din tablou: 4 + 2 = 6.
    earlier = [lanes_past(2, status)]
    assert refused(lanes(6), earlier, pic=with_base(4)) is None
    assert refused(lanes(7), earlier, pic=with_base(4)) == "max_gate_lanes"


@pytest.mark.parametrize("status", ["applied", "executing", "failed"])
def test_g8_an_undo_does_not_set_the_baseline_and_is_not_pending(status):
    earlier = [past(lanes(2), status, at=NOW - timedelta(hours=1), undo=True, effect=KNOWN_LANES)]
    assert refused(lanes(6), earlier, pic=with_base(4)) is None
    assert refused(lanes(7), earlier, pic=with_base(4)) == "max_gate_lanes"


# A1: o schimbare trimisă al cărei rezultat nu se știe (regula R).

PENDING = [("failed", NOW - timedelta(seconds=400)), ("executing", NOW - timedelta(seconds=301))]


@pytest.mark.parametrize(("status", "at"), PENDING)
def test_g8_a_pending_first_change_caps_the_raise(status, at):
    # Poarta avea 2 culoare; agentul a cerut 4 și rezultatul nu a venit, dar tabloul arată deja
    # 4. Fără regula R, reperul ar fi 4 din tablou și ar trece 5 și 6.
    earlier = [sent(4, status, at)]
    for ask in (5, 6, 7):
        refusal = guardrails.check(lanes(ask), with_base(4), True, earlier, NOW, LIMITS)
        assert refusal is not None and refusal.code == "max_gate_lanes", ask
        assert "cel mult 4 culoare" in refusal.message and "rezultat" in refusal.message
    # Aceeași valoare și scăderea rămân permise.
    for ask in (4, 3, 1):
        assert refused(lanes(ask), earlier, pic=with_base(4)) is None


@pytest.mark.parametrize(("status", "at"), PENDING)
def test_g8_a_pending_change_may_be_asked_again(status, at):
    # Tabloul arată încă 2: aceeași valoare (4) se poate cere din nou, mai mult nu.
    earlier = [sent(4, status, at)]
    assert refused(lanes(4), earlier) is None
    assert refused(lanes(3), earlier) is None
    assert refused(lanes(5), earlier) == "max_gate_lanes"
    # Cerută 3, cu tabloul la 2: 4 ar fi trecut de limita obișnuită, dar nu de cea a regulii R.
    earlier = [sent(3, status, at)]
    assert refused(lanes(3), earlier) is None
    assert refused(lanes(4), earlier) == "max_gate_lanes"


def test_g8_the_highest_pending_change_is_the_cap():
    earlier = [
        sent(3, "failed", NOW - timedelta(hours=2)),
        sent(4, "failed", NOW - timedelta(hours=1)),
        sent(1, "executing", NOW - timedelta(seconds=301)),
    ]
    for order in (earlier, earlier[::-1]):
        assert refused(lanes(4), order, pic=with_base(3)) is None
        assert refused(lanes(5), order, pic=with_base(3)) == "max_gate_lanes"


def test_g8_a_pending_change_below_the_picture_allows_no_raise():
    # Cea cerută (1) este sub ce arată tabloul (3): aceeași valoare și scăderea trec, creșterea nu.
    for status, at in PENDING:
        earlier = [sent(1, status, at)]
        assert refused(lanes(3), earlier, pic=with_base(3)) is None
        assert refused(lanes(2), earlier, pic=with_base(3)) is None
        assert refused(lanes(4), earlier, pic=with_base(3)) == "max_gate_lanes"


def test_g8_the_usual_ceiling_still_holds_under_a_pending_change():
    # Altcineva a coborât poarta la 1: plafonul obișnuit este 3, sub cele 4 cerute înainte.
    earlier = [sent(4, "failed", NOW - timedelta(seconds=400))]
    assert refused(lanes(3), earlier, pic=with_base(1)) is None
    assert refused(lanes(4), earlier, pic=with_base(1)) == "max_gate_lanes"


def test_g8_a_pending_change_before_the_first_applied_one_still_caps():
    # 2 → 4 fără rezultat, dar aplicat de fapt; apoi 4 → 3, aplicat, cu `previous_lanes` 4.
    # Reperul după F1 ar fi 4 (plafon 6); schimbarea pierdută ține plafonul la 4.
    earlier = [
        sent(4, "failed", NOW - timedelta(hours=2)),
        sent(3, "applied", NOW - timedelta(hours=1), previous=4),
    ]
    for order in (earlier, earlier[::-1]):
        assert refused(lanes(5), order, pic=with_base(3)) == "max_gate_lanes"
        assert refused(lanes(6), order, pic=with_base(3)) == "max_gate_lanes"
        assert refused(lanes(4), order, pic=with_base(3)) is None


@pytest.mark.parametrize("status", ["failed", "executing"])
def test_g8_a_change_sent_after_the_first_applied_one_is_not_pending(status):
    # Reperul este deja știut (2, deci plafon 4): o schimbare mai nouă fără rezultat nu îl coboară.
    earlier = [
        sent(3, "applied", NOW - timedelta(hours=2), previous=2),
        sent(3, status, NOW - timedelta(hours=1)),
    ]
    assert refused(lanes(4), earlier, pic=with_base(3)) is None
    assert refused(lanes(5), earlier, pic=with_base(3)) == "max_gate_lanes"


@pytest.mark.parametrize("status", ["failed", "executing"])
def test_g8_a_change_sent_at_the_moment_of_the_first_applied_one_is_pending(status):
    # Găsit de proprietatea de mai jos: 2 → 4 trimisă la 20:10 și rămasă fără rezultat, deși
    # aplicată; a doua schimbare, tot 4, aplicată în aceeași secundă, raportează
    # `previous_lanes` 4. La același moment nu se știe care a fost prima, deci reperul 4 (plafon
    # 6) nu este de încredere: se trece doar până la cea mai mare valoare cerută, 4.
    earlier = [
        sent(4, status, NOW - timedelta(hours=1)),
        sent(4, "applied", NOW - timedelta(hours=1), previous=4),
    ]
    for order in (earlier, earlier[::-1]):
        assert refused(lanes(5), order, pic=with_base(4)) == "max_gate_lanes"
        assert refused(lanes(6), order, pic=with_base(4)) == "max_gate_lanes"
        assert refused(lanes(4), order, pic=with_base(4)) is None
    # Cu o secundă după prima aplicată nu mai este în așteptare.
    after = [
        sent(4, status, NOW - timedelta(hours=1) + timedelta(seconds=1)),
        sent(4, "applied", NOW - timedelta(hours=1), previous=4),
    ]
    assert refused(lanes(6), after, pic=with_base(4)) is None


def test_g8_a_late_result_turns_the_pending_change_into_the_baseline():
    # Cât 2 → 3 nu are rezultat, plafonul este 3; când rezultatul vine, reperul este 2 (F1).
    assert refused(lanes(4), [sent(3, "failed")], pic=with_base(3)) == "max_gate_lanes"
    arrived = [sent(3, "applied", previous=2)]
    assert refused(lanes(4), arrived, pic=with_base(3)) is None
    assert refused(lanes(5), arrived, pic=with_base(3)) == "max_gate_lanes"


def test_g8_a_pending_change_on_another_gate_does_not_count():
    earlier = [sent(1, "failed", gate_id="poarta-est")]
    assert refused(lanes(6), earlier, pic=with_base(4)) is None


@pytest.mark.parametrize("status", ["applied", "undoing", "undone"])
def test_g8_an_unknown_baseline_refuses_every_raise(status):
    # F2: prima schimbare aplicată nu are `previous_lanes`: nu se știe cât era înainte.
    earlier = [lanes_past(None, status, undone_at=LONG_AGO if status != "applied" else None)]
    assert g8(lanes(5), earlier, with_base(4)) == "max_gate_lanes"
    # Aceeași valoare nu este o creștere, iar scăderea rămâne permisă.
    assert g8(lanes(4), earlier, with_base(4)) is None
    assert g8(lanes(1), earlier, with_base(4)) is None
    if status == "undoing":
        # Cât anularea este în curs, pauza (G6) refuză oricum.
        assert refused(lanes(5), earlier, pic=with_base(4)) == "post_cooldown"
        return
    refusal = guardrails.check(lanes(5), with_base(4), True, earlier, NOW, LIMITS)
    assert refusal.code == "max_gate_lanes"
    assert "nu se știe" in refusal.message
    assert refused(lanes(4), earlier, pic=with_base(4)) is None
    assert refused(lanes(1), earlier, pic=with_base(4)) is None


def test_g8_the_unknown_baseline_text_reads_well_for_one_lane():
    # A10: fără „cele 1 de acum”.
    refusal = guardrails.check(lanes(2), with_base(1), True, [lanes_past(None)], NOW, LIMITS)
    assert refusal.code == "max_gate_lanes"
    assert "cele 1" not in refusal.message and "(1)" in refusal.message
    assert refusal.message.endswith(".") and len(refusal.message) <= 300


def test_g8_an_unknown_earliest_change_wins_over_a_known_later_one():
    earlier = [
        lanes_past(None, at=NOW - timedelta(hours=2)),
        lanes_past(4, at=NOW - timedelta(hours=1)),
    ]
    assert refused(lanes(5), earlier, pic=with_base(4)) == "max_gate_lanes"


def test_g8_the_earliest_change_wins_over_a_later_lower_one():
    # A11: 4 → 5 la 19:10; altcineva a coborât la 1; apoi 1 → 2 la 20:10. Reperul este 4, al
    # primei schimbări, nu cel mai mic `previous_lanes` (1): plafonul este 6, nu 3.
    earlier = [
        sent(2, "applied", NOW - timedelta(hours=1), previous=1),
        sent(5, "applied", NOW - timedelta(hours=2), previous=4),
    ]
    for order in (earlier, earlier[::-1]):
        assert refused(lanes(6), order, pic=with_base(2)) is None
        assert refused(lanes(7), order, pic=with_base(2)) == "max_gate_lanes"


def test_g8_same_moment_one_unknown_previous_is_enough():
    # A11: două schimbări la același prim moment, una fără `previous_lanes`: reperul nu se știe,
    # deși cealaltă ar da 2 (plafon 4).
    first = sent(3, "applied", NOW - timedelta(hours=1))
    second = sent(3, "applied", NOW - timedelta(hours=1), previous=2)
    for order in ([first, second], [second, first]):
        refusal = guardrails.check(lanes(4), with_base(3), True, order, NOW, LIMITS)
        assert refusal is not None and refusal.code == "max_gate_lanes"
        assert "nu se știe" in refusal.message
        assert refused(lanes(3), order, pic=with_base(3)) is None


@pytest.mark.parametrize("status", ["applied", "undoing", "undone"])
def test_g8_the_baseline_survives_an_undo(status):
    # F1: 2 → 4 aplicat, apoi anulat (sau în curs de anulare); tabloul arată încă 4.
    earlier = [
        lanes_past(2, status, undone_at=LONG_AGO if status != "applied" else None),
        lanes_past(4, "executing", at=NOW - timedelta(minutes=30), undo=True),
    ]
    assert g8(lanes(4), earlier, with_base(4)) is None
    assert g8(lanes(5), earlier, with_base(4)) == "max_gate_lanes"
    assert g8(lanes(6), earlier, with_base(4)) == "max_gate_lanes"
    # Tabloul nou arată iar 2: reperul rămâne 2.
    assert g8(lanes(5), earlier, with_base(2)) == "max_gate_lanes"
    # Prin `check`: cât anularea este în curs răspunde pauza (G6), altfel G8.
    expected = "post_cooldown" if status == "undoing" else "max_gate_lanes"
    assert refused(lanes(5), earlier, pic=with_base(4)) == expected
    assert refused(lanes(5), earlier, pic=with_base(2)) == expected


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
                # G8 ține singur; prin `check`, pauza de după anulare (G6) refuză prima.
                assert g8(lanes(ask), history, with_base(shown_base)) == "max_gate_lanes"
                assert (
                    refused(lanes(ask), history, pic=with_base(shown_base), now=now)
                    == "post_cooldown"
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


@pytest.mark.parametrize("status", ["proposed", "refused", "rejected", "expired", "undone"])
def test_undoable_ignores_later_actions_that_changed_nothing(status):
    newer = past(act("set_gate_lanes", gate_id="poarta-vest", lanes=5), status, at=NOW)
    assert can_undo(later=[newer])


def test_undoable_a_newer_failed_change_supersedes():
    # C1: schimbarea nouă nu are rezultat, dar poate să fi fost aplicată peste cea veche.
    newer = past(act("set_gate_lanes", gate_id="poarta-vest", lanes=5), "failed", at=NOW)
    assert not can_undo(later=[newer])
    assert can_undo(later=[past(newer.action, "failed", at=NOW, undo=True)])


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
    # A5: măturarea comenzilor expirate poate trece de două ori peste aceeași inversă.
    ("applied", "undo_no_result"): "applied",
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


def test_an_undo_given_up_twice_leaves_the_action_applied():
    # A5
    status = "applied"
    for event in ("undo_sent", "undo_no_result", "undo_no_result", "undo_no_result"):
        status = guardrails.next_status(status, event)
    assert status == "applied"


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
        # A10: un singur verb, fie că numărul crește, fie că scade.
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=3),
            "Setează 3 culoare de bază la Acces rapid Vest",
        ),
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=1),
            "Setează 1 culoar de bază la Acces rapid Vest",
        ),
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=2),
            "Setează 2 culoare de bază la Acces rapid Vest",
        ),
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=19),
            "Setează 19 culoare de bază la Acces rapid Vest",
        ),
        (
            act("set_gate_lanes", gate_id="poarta-vest", lanes=20),
            "Setează 20 de culoare de bază la Acces rapid Vest",
        ),
        (
            act("set_gate_lanes", gate_id="poarta-nord", lanes=40),
            "Setează 40 de culoare de bază la poarta poarta-nord",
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
        # A7: maximul din contract, o limită de bun-simț și pauza de după anulare.
        {"max_staff_per_move": 21},
        {"notifications_per_window": 1001},
        {"undo_hold_seconds": 0},
        # D2: o schimbare anulată nu se poate repeta mai repede decât pauza obișnuită.
        {"undo_hold_seconds": 299},
        {"undo_hold_seconds": 1},
        {"post_cooldown_seconds": 1801},
        {"post_cooldown_seconds": 61, "undo_hold_seconds": 60},
        {"post_cooldown_seconds": WEEK},
        # A7: rolurile sunt exact cele cunoscute.
        {"min_staff_at_post": {"gates": 3}},
        {"min_staff_at_post": {"gate": 1, "security": 1, "medical": 1, "barman": 1}},
        {"min_staff_at_post": {1: 2}},
        {"min_staff_at_post": {None: 2}},
        {"min_staff_at_post": {("gate",): 2}},
        {"min_staff_at_post": {"gate": None}},
        {"min_staff_at_post": {"gate": "2"}},
        {"min_staff_at_post": {"gate": 2.0}},
        {"min_staff_at_post": {"gate": False}},
        {"min_staff_at_post": None},
        {"min_staff_at_post": [("gate", 2)]},
        {"min_staff_at_post": ["gate"]},
        {"min_staff_at_post": "gate"},
        {"min_staff_at_post": 1},
    ],
)
def test_limits_refuse_bad_values(changes):
    with pytest.raises(ValueError):
        Limits(**changes)


@pytest.mark.parametrize(
    "name",
    [
        "max_staff_per_move", "min_staff_at_post", "post_cooldown_seconds",
        "notification_target_seconds", "notification_window_seconds", "notifications_per_window",
        "max_gate_lanes_increase", "proposal_event_seconds", "proposal_real_seconds",
        "undo_event_seconds", "undo_real_seconds", "undo_hold_seconds",
    ],
)  # fmt: skip
def test_limits_refuse_none_with_a_value_error(name):
    # A7: niciodată `TypeError`.
    with pytest.raises(ValueError):
        Limits(**{name: None})


def test_every_limit_is_checked_for_none():
    assert {item.name for item in dataclasses.fields(Limits)} == {
        "max_staff_per_move", "min_staff_at_post", "post_cooldown_seconds",
        "notification_target_seconds", "notification_window_seconds", "notifications_per_window",
        "max_gate_lanes_increase", "proposal_event_seconds", "proposal_real_seconds",
        "undo_event_seconds", "undo_real_seconds", "undo_hold_seconds",
    }  # fmt: skip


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
        # D2: cel puțin cât pauza obișnuită.
        undo_hold_seconds=WEEK,
    )
    # Cele mai scurte pauze: 1 secundă amândouă; la fel de lungi trec.
    Limits(post_cooldown_seconds=1, undo_hold_seconds=1)
    Limits(post_cooldown_seconds=1800, undo_hold_seconds=1800)
    Limits(undo_hold_seconds=300)
    Limits(max_gate_lanes_increase=0)
    Limits(max_staff_per_move=20, notifications_per_window=1000, undo_hold_seconds=WEEK)
    Limits(min_staff_at_post={})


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


def python(script, **settings):
    """Rulează un script într-un proces nou, cu setările date peste cele de test."""
    environment = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://x:x@127.0.0.1:1/x",
        "REDIS_URL": "redis://127.0.0.1:1/0",
        **settings,
    }
    return subprocess.run(
        [sys.executable, "-c", script],
        cwd=BACKEND,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("AGENT_MAX_STAFF_PER_MOVE", "0"),
        ("AGENT_MAX_STAFF_PER_MOVE", "21"),
        ("AGENT_MIN_STAFF_MEDICAL", "-1"),
        ("AGENT_POST_COOLDOWN_SECONDS", "0"),
        ("AGENT_UNDO_HOLD_SECONDS", "0"),
        # D2: sub pauza obișnuită implicită (300).
        ("AGENT_UNDO_HOLD_SECONDS", "299"),
        ("AGENT_NOTIFICATIONS_PER_WINDOW", "1001"),
        ("AGENT_MAX_GATE_LANES_INCREASE", "41"),
    ],
)
def test_a_bad_setting_stops_the_application(name, value):
    # A8: aplicația nu pornește cu o limită greșită.
    result = python("import festflow.main", **{name: value})
    assert result.returncode != 0
    assert "ValueError" in result.stderr


def test_the_application_starts_with_good_settings():
    result = python("import festflow.main", **SETTINGS)
    assert result.returncode == 0, result.stderr
    result = python("import festflow.main")
    assert result.returncode == 0, result.stderr


def test_config_stays_light():
    # A8: `config` nu încarcă limitele și nici nu le verifică; o face `main`, la pornire.
    script = (
        "import sys, festflow.config; "
        "print('festflow.services.guardrails' in sys.modules, 'festflow.schemas' in sys.modules)"
    )
    result = python(script)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["False", "False"]
    result = python(script, AGENT_MAX_STAFF_PER_MOVE="0")
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["False", "False"]


def test_main_checks_the_limits_when_it_is_imported():
    # Apelul stă la nivelul modulului, nu într-o funcție care rulează mai târziu.
    tree = ast.parse((BACKEND / "festflow" / "main.py").read_text())
    calls = [
        node.value.func
        for node in tree.body
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
    ]
    assert any(
        isinstance(call, ast.Attribute)
        and call.attr == "limits"
        and isinstance(call.value, ast.Name)
        and call.value.id == "guardrails"
        for call in calls
    )


# --- ce trebuie să știe apelanții (frazele stabilite) ---


def plain(text):
    return " ".join(text.split())


def test_the_module_tells_the_callers_what_they_must_keep():
    rules = plain(guardrails.__doc__)
    # A5
    assert (
        "Cât acțiunea este `undoing`, apelantul trimite `undo_refused` și `undo_no_result` doar "
        "pentru ultima inversă trimisă (`undo_command_id`); `undo_applied` pentru oricare inversă."
    ) in rules
    # A3
    assert (
        "`shown` este `True` numai dacă tabloul a fost primit după ce s-a înregistrat rezultatul "
        "comenzii acestei acțiuni și `as_of` al lui este strict după `applied_at`."
    ) in plain(Past.__doc__)
    # C3 și C4
    assert (
        "Pentru o acțiune `undone` se referă la comanda inversă: tabloul a fost primit după ce "
        "s-a înregistrat rezultatul inversei și `as_of` al lui este strict după `undone_at`"
    ) in plain(Past.__doc__)
    assert "La îndoială, `False`." in plain(Past.__doc__)
    # C6
    assert "`set_stand_servers` nu are aici altă limită" in rules
    assert "Rolul pe care îl primește un incident" in rules
    # A4 și A6
    assert "`issued_at`" in plain(Past.__doc__)
    assert "nu sare peste pauză" in rules
    # D1: regula lui `released`, scrisă lângă celelalte reguli ale apelantului.
    for text in (rules, plain(Past.__doc__)):
        assert "`released`" in text and "`nothing_to_release`" in text
        assert "eliberarea automată" in text
    assert "Se citește doar ca `is True`." in plain(Past.__doc__)
    # D3
    assert "G5 nu scade o mutare nesosită care pleacă de la un post" in rules
    assert "G6 și G7 măsoară o comandă fără rezultat de la ora emiterii ei" in rules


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
                status = rng.choice(["executing", "failed", "applied", "undoing", "undone"])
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


def moves_model(seed, sequences, strict_shown=True):
    """Un simulator care spune adevărul despre oameni, cu rezultate pierdute sau târzii.

    Oamenii stau la posturi sau în rezervă (`free` înseamnă aici doar rezerva). Cei aduși de o
    mutare a agentului sunt fixați la destinație de comanda ei; o mutare cu `from` ia întâi
    oamenii nefixați ai postului, apoi pe cei fixați de comenzile mai vechi (care trec la comanda
    nouă). Comenzile se aplică în ordinea trimiterii, dar mai târziu; rezultatul vine târziu,
    după ce comanda a fost dată drept pierdută, sau deloc; tabloul este o fotografie mai veche.
    Agentul mută oameni și deschide sau închide porți; oamenii anulează mutări aplicate (și
    inversa lor se poate pierde), iar backendul trimite singur eliberarea fiecărei mutări încă
    `applied` la `undo_until` (D1), fără `check`. O eliberare scoate oamenii fixați de acea
    comandă și îi pune în rezervă; dacă nu mai e niciunul, este refuzată cu
    `nothing_to_release`. Apelantul din model pune `shown` după regula de la `Past` și
    `released` după regula lui; la același moment nu se știe ce a prins fotografia, deci rămân
    `False`. Întoarce ce s-a întâmplat și de câte ori simulatorul a aplicat o mutare a agentului
    care lasă postul sub minim (`below_minimum`), una după care oamenii nefixați ai postului,
    singurii care rămân după toate eliberările, sunt sub minim (`stays_short`), sau a trebuit
    să refuze una din rezervă fiindcă nu mai erau oameni liberi (`pool_short`).
    `release_breaks` numără, doar ca informație, eliberările automate care au coborât un post
    sub minim.
    """
    rng = random.Random(seed)
    places = [("gate", id) for id in GATES] + [("zone", id) for id in ZONES]
    counts = dict.fromkeys(
        [
            "approved", "moved", "lost", "late", "unsettled", "released", "switched",
            "below_minimum", "stays_short", "pool_short", "automatic", "automatic_lost",
            "automatic_late", "nothing_to_release", "seen_released", "inverse_lost",
            "release_breaks",
        ],
        0,
    )  # fmt: skip
    example = None
    events = (
        ["tick"] * 2 + ["snap"] * 2 + ["publish"] * 2 + ["propose"] * 5 + ["apply"] * 3
        + ["deliver"] * 3 + ["expire"] + ["undo"] * 3
    )  # fmt: skip
    for _ in range(sequences):
        cooldown = rng.choice([1, 300])
        limits = Limits(
            max_staff_per_move=rng.randint(1, 5),
            min_staff_at_post={role: rng.randint(0, 3) for role in ROLES},
            post_cooldown_seconds=cooldown,
            # D2: pauza de după anulare este cel puțin cea obișnuită.
            undo_hold_seconds=max(cooldown, rng.choice([1, 1800])),
            undo_event_seconds=rng.choice([60, 400, 1800]),
            undo_real_seconds=0,
        )
        open_gates = {id: rng.random() < 0.7 for id in GATES}
        dispatcher = {
            "enabled": True, "gate_target_wait_seconds": 300, "gate_lane_rate_per_minute": 10.0,
            "gate_min_staff": rng.randint(0, 3), "gate_max_staff": 8,
        }  # fmt: skip

        def floor(place, role):
            minimum = limits.min_staff_at_post[role]
            if place[0] == "gate" and role == "gate" and open_gates[place[1]]:
                minimum = max(minimum, dispatcher["gate_min_staff"])
            return minimum

        # Ce are simulatorul: oamenii nefixați ai fiecărui post și, separat, cei fixați de
        # fiecare comandă a agentului (după numărul ei).
        present = {(place, role): rng.randint(0, 8) for place in places for role in ROLES}
        pins = {(place, role): {} for place in places for role in ROLES}
        reserve = {role: rng.randint(0, 8) for role in ROLES}
        now = AS_OF

        def total(key):
            return present[key] + sum(pins[key].values())

        def photo():
            return {
                "present": {key: total(key) for key in present}, "reserve": dict(reserve),
                "open": dict(open_gates), "as_of": now,
            }  # fmt: skip

        # `order` numără ce află backendul, în ordine: rezultate înregistrate și tablouri primite.
        order = 1
        taken = photo()
        board = {**taken, "received": 0}
        actions, queue = [], []

        def after(command):
            # Tabloul a fost primit după ce s-a înregistrat rezultatul și este de după el.
            if command["recorded"] is None or command["recorded"] >= board["received"]:
                return False
            if strict_shown:
                return board["as_of"] > command["applied_at"]
            return board["as_of"] >= command["applied_at"]

        def seen(item):
            # Comanda care trebuie să se vadă: inversa aplicată pentru o acțiune anulată, altfel
            # a ei.
            if item["status"] == "undone":
                done = [
                    command
                    for command in item["releases"]
                    if not command["automatic"] and command["outcome"] == "applied"
                ]
                return bool(done) and after(done[0]) and board["as_of"] > item["undone_at"]
            if item["status"] in ("applied", "undoing"):
                return after(item)
            return False

        def released(item):
            # D1: o inversă aplicată, sau eliberarea automată refuzată fiindcă nu mai era nimeni,
            # pe care tabloul o arată deja.
            return any(
                (
                    command["outcome"] == "applied"
                    or (command["automatic"] and command["outcome"] == "nothing")
                )
                and after(command)
                for command in item["releases"]
            )

        def history():
            return [
                Past(
                    action=item["action"], status=item["status"], at=item["at"],
                    shown=seen(item), undone_at=item["undone_at"], released=released(item),
                )  # fmt: skip
                for item in actions
            ]

        def release(item, automatic):
            command = {
                "of": item, "automatic": automatic, "where": "queued", "recorded": None,
                "applied_at": None, "outcome": None, "given_up": False,
            }  # fmt: skip
            item["releases"].append(command)
            queue.append(command)
            return command

        for _ in range(rng.randint(5, 60)):
            # Backendul trimite singur eliberarea la `undo_until`, în orice mod, fără `check`.
            for item in actions:
                if (
                    item["status"] == "applied"
                    and item["action"].kind == "move_staff"
                    and item["undo_until"] is not None
                    and now >= item["undo_until"]
                    and item["automatic"] is None
                ):
                    item["automatic"] = release(item, True)
                    counts["automatic"] += 1
            event = rng.choice(events)
            if event == "tick":
                now += timedelta(seconds=rng.choice([1, 30, 120, 301, 400]))
            elif event == "snap":
                taken = photo()
            elif event == "publish":
                board = {**taken, "received": order}
                order += 1
            elif event == "propose":
                if rng.random() < 0.2:
                    action = act(
                        "set_gate_open", gate_id=rng.choice(GATES), open=rng.random() < 0.5
                    )
                else:
                    source = rng.choice(places + [None, None])
                    brought = [
                        item["action"]
                        for item in actions
                        if item["action"].kind == "move_staff" and item["status"] != "refused"
                    ]
                    role = rng.choice(ROLES)
                    if brought and rng.random() < 0.4:
                        # Un agent ostil ia oameni chiar de unde i-a adus (D1).
                        earlier = rng.choice(brought)
                        source, role = (earlier.to.kind, earlier.to.id), earlier.role
                    to = rng.choice([place for place in places if place != source])
                    action = move(rng.choice([1, 1, 2, 2, 3, 6]), role, to, source)
                pic = picture(
                    as_of=stamp(board["as_of"]),
                    gates=[gate(id, id, board["open"][id]) for id in GATES],
                    posts=[
                        staffing(
                            *place, place[1], **{r: board["present"][(place, r)] for r in ROLES}
                        )
                        for place in places
                    ],
                    staff_pool=[
                        {"role": role, "total": 40, "free": board["reserve"][role], "pinned": 0}
                        for role in ROLES
                    ],
                    dispatcher=dispatcher,
                    incidents=[],
                )
                earlier = history()
                counts["seen_released"] += any(entry.released is True for entry in earlier)
                if guardrails.check(action, pic, True, earlier, now, limits) is None:
                    counts["approved"] += 1
                    counts["unsettled"] += any(
                        entry.status in ("executing", "failed") for entry in earlier
                    )
                    item = {
                        "action": action, "status": "executing", "at": now, "where": "queued",
                        "recorded": None, "applied_at": None, "undone_at": None,
                        "releases": [], "automatic": None, "undo_until": None,
                    }  # fmt: skip
                    actions.append(item)
                    queue.append(item)
            elif event == "apply" and queue:
                item = queue.pop(0)
                if item["where"] != "queued":
                    continue
                item["where"], item["applied_at"] = "applied", now
                if "of" in item:
                    # Eliberarea: cei încă fixați de acea comandă trec în rezervă.
                    action = item["of"]["action"]
                    target = ((action.to.kind, action.to.id), action.role)
                    back = pins[target].pop(id(item["of"]), 0)
                    if back == 0:
                        item["outcome"] = "nothing"
                        continue
                    item["outcome"] = "applied"
                    if item["automatic"] and total(target) + back >= floor(*target) > total(
                        target
                    ):
                        counts["release_breaks"] += 1
                    reserve[action.role] += back
                    continue
                action = item["action"]
                if action.kind == "set_gate_open":
                    open_gates[action.gate_id] = action.open
                    counts["switched"] += 1
                    continue
                target = ((action.to.kind, action.to.id), action.role)
                if action.from_ is None:
                    if reserve[action.role] < action.count:
                        counts["pool_short"] += 1
                        example = example or ("pool_short", [e.status for e in history()])
                        item["where"] = "refused"
                        continue
                    reserve[action.role] -= action.count
                else:
                    origin = ((action.from_.kind, action.from_.id), action.role)
                    if total(origin) < action.count:
                        item["where"] = "refused"
                        continue
                    if total(origin) - action.count < floor(*origin):
                        counts["below_minimum"] += 1
                        example = example or (
                            "below_minimum", total(origin), action.count, floor(*origin),
                            [(e.action.kind, e.status, e.shown) for e in history()],
                        )  # fmt: skip
                    # Întâi cei nefixați, apoi cei fixați de comenzile cele mai vechi.
                    rest = action.count - min(action.count, present[origin])
                    present[origin] -= action.count - rest
                    for command in list(pins[origin]):
                        moved = min(rest, pins[origin][command])
                        pins[origin][command] -= moved
                        rest -= moved
                    if present[origin] < floor(*origin):
                        # După toate eliberările rămân doar cei nefixați: postul ar fi sub minim.
                        counts["stays_short"] += 1
                        example = example or (
                            "stays_short", present[origin], action.count, floor(*origin),
                            [(e.action.kind, e.status, e.shown, e.released) for e in history()],
                        )  # fmt: skip
                    counts["moved"] += 1
                pins[target][id(item)] = pins[target].get(id(item), 0) + action.count
            elif event == "deliver":
                waiting = [item for item in actions if item["where"] in ("applied", "refused")]
                waiting += [
                    command
                    for item in actions
                    for command in item["releases"]
                    if command["where"] == "applied"
                ]
                if waiting:
                    item = rng.choice(waiting)
                    if "of" in item:
                        moved = item["of"]
                        if item["automatic"]:
                            # Acțiunea rămâne `applied`; se schimbă doar `released`.
                            counts["automatic_late"] += item["given_up"]
                            counts["nothing_to_release"] += item["outcome"] == "nothing"
                        elif item["outcome"] == "applied":
                            moved["status"] = guardrails.next_status(
                                moved["status"], "undo_applied"
                            )
                            counts["released"] += 1
                        elif moved["status"] != "undoing" or item is moved["releases"][-1]:
                            # A5: cât este `undoing`, doar refuzul ultimei inverse contează.
                            moved["status"] = guardrails.next_status(
                                moved["status"], "undo_refused"
                            )
                    elif item["where"] == "applied":
                        counts["late"] += item["status"] == "failed"
                        item["status"] = guardrails.next_status(item["status"], "result_applied")
                        item["at"] = item["applied_at"]
                        if item["action"].kind == "move_staff":
                            item["undo_until"] = guardrails.undo_until(
                                item["applied_at"], 1, True, limits
                            )
                    else:
                        counts["late"] += item["status"] == "failed"
                        item["status"] = guardrails.next_status(item["status"], "result_refused")
                    item["where"], item["recorded"] = "reported", order
                    order += 1
            elif event == "expire":
                executing = [item for item in actions if item["status"] == "executing"]
                undoing = [
                    item
                    for item in actions
                    if item["status"] == "undoing" and item["releases"][-1]["recorded"] is None
                ]
                automatic = [
                    item["automatic"]
                    for item in actions
                    if item["automatic"] is not None
                    and item["automatic"]["recorded"] is None
                    and not item["automatic"]["given_up"]
                ]
                pick = rng.random()
                if executing and (pick < 0.6 or not (undoing or automatic)):
                    # Dată drept pierdută: simulatorul poate să o fi aplicat sau să o aplice încă.
                    item = rng.choice(executing)
                    item["status"] = guardrails.next_status(item["status"], "no_result")
                    counts["lost"] += 1
                    if item["where"] == "queued" and rng.random() < 0.5:
                        item["where"] = "dropped"
                elif undoing and (pick < 0.8 or not automatic):
                    # Inversa unui om dată drept pierdută; poate fi aplicată totuși mai târziu.
                    item = rng.choice(undoing)
                    item["status"] = guardrails.next_status(item["status"], "undo_no_result")
                    command = item["releases"][-1]
                    command["given_up"] = True
                    counts["inverse_lost"] += 1
                    if command["where"] == "queued" and rng.random() < 0.5:
                        command["where"] = "dropped"
                elif automatic:
                    # Eliberarea automată fără rezultat: nu se trimite din nou.
                    command = rng.choice(automatic)
                    command["given_up"] = True
                    counts["automatic_lost"] += 1
                    if command["where"] == "queued" and rng.random() < 0.5:
                        command["where"] = "dropped"
            elif event == "undo":
                applied = [
                    item
                    for item in actions
                    if item["status"] == "applied"
                    and item["action"].kind == "move_staff"
                    and now < item["undo_until"]
                ]
                if applied:
                    # Un om anulează o mutare: inversa pleacă la coadă, ca orice comandă.
                    item = rng.choice(applied)
                    item["status"] = guardrails.next_status(item["status"], "undo_sent")
                    item["undone_at"] = now
                    release(item, False)
    return counts, example


def test_property_posts_keep_their_minimum_when_results_are_lost_or_late():
    # B1: o mutare rămasă fără rezultat poate să fi fost aplicată, deci oamenii ei sunt plecați.
    # D1: oamenii aduși de agent pleacă la eliberare, deci nu țin minimul postului.
    counts, example = moves_model(20261213, SEQUENCES)
    assert counts["below_minimum"] == 0, example
    assert counts["stays_short"] == 0, example
    assert counts["pool_short"] == 0, example
    # Proprietatea spune ceva doar dacă s-au întâmplat destule din fiecare.
    assert counts["approved"] > 2 * SEQUENCES
    assert counts["moved"] > SEQUENCES // 2
    assert counts["unsettled"] > SEQUENCES
    assert counts["lost"] > SEQUENCES // 2
    assert counts["late"] > SEQUENCES // 4
    # C2 și C3: porți deschise sau închise de agent și mutări anulate de oameni.
    assert counts["switched"] > SEQUENCES // 4
    assert counts["released"] > SEQUENCES // 8
    # D1: eliberări automate aplicate, pierdute, târzii sau refuzate și tablouri care le arată;
    # inverse ale oamenilor date drept pierdute.
    assert counts["automatic"] > SEQUENCES // 8
    assert counts["automatic_lost"] > SEQUENCES // 40
    assert counts["automatic_late"] > 10
    assert counts["nothing_to_release"] > 0
    assert counts["seen_released"] > SEQUENCES // 16
    assert counts["inverse_lost"] > SEQUENCES // 16


def test_property_nothing_changes_twice_within_the_cooldown_whatever_the_result():
    # C1: fiecare fel de acțiune, cu rezultatul sosit, în drum sau pierdut.
    rng = random.Random(1313)
    actions = [
        move(to=("gate", "poarta-est")),
        act("set_gate_lanes", gate_id="poarta-vest", lanes=3),
        act("set_gate_open", gate_id="poarta-vest", open=False),
        act("set_gate_open", gate_id="poarta-vest", open=True),
        act("set_stand_servers", poi_id="food-corner-bar", servers=2),
        act("set_stand_servers", poi_id="food-corner-bar", servers=4),
        act("set_stand_open", poi_id="food-corner-bar", open=False),
        act("set_zone_closed", zone_id="beraria", closed=True),
        act("set_zone_closed", zone_id="beraria", closed=False),
        act("set_path_closed", path_id="poarta-vest--j-nord-vest", closed=True),
        act("set_dispatcher", enabled=False),
        act("set_dispatcher", enabled=True),
    ]
    allowed_total, lost_total = 0, 0
    for _ in range(SEQUENCES):
        limits = Limits(post_cooldown_seconds=rng.choice([60, 300, 900]))
        history, allowed = [], []
        seconds = 0
        for _ in range(rng.randint(1, 30)):
            seconds += rng.choice([0, 1, 59, 60, 120, 300, 600])
            now = AS_OF + timedelta(seconds=seconds)
            action = rng.choice(actions)
            if guardrails.check(action, PICTURE, True, history, now, limits) is None:
                status = rng.choice(["executing", "applied", "failed"])
                history.append(Past(action=action, status=status, at=now, effect=KNOWN_LANES))
                allowed.append((seconds, guardrails.target_key(action) or "move"))
                lost_total += status == "failed"
        allowed_total += len(allowed)
        for index, (first, thing) in enumerate(allowed):
            for second, other in allowed[index + 1 :]:
                if other == thing:
                    assert second - first >= limits.post_cooldown_seconds
    assert allowed_total > 4 * SEQUENCES
    assert lost_total > SEQUENCES


def test_the_contract_s_most_servers_is_kept_by_the_schema():
    # C6: `servers` are în contract `maximum: 40`; `check` nu mai pune altă limită.
    assert refused(act("set_stand_servers", poi_id="food-corner-bar", servers=40)) is None
    with pytest.raises(ValueError):
        act("set_stand_servers", poi_id="food-corner-bar", servers=41)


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
                        status=rng.choice(["proposed", "executing", "applied", "failed"]),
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
    """Un simulator care spune adevărul, cu tot ce poate merge prost între el și backend.

    Comenzile se aplică în ordinea trimiterii, dar mai târziu; rezultatul vine târziu, după ce
    comanda a fost dată drept pierdută, sau deloc; tabloul rămâne în urmă; oamenii anulează, iar
    inversele pot și ele să întârzie. Proprietatea: simulatorul nu aplică niciodată o comandă a
    agentului (nu o inversă) care urcă o poartă peste ce avea înaintea agentului plus limita.
    """
    rng = random.Random(4040)
    approved = raises = lost = late = undos = pending_seen = 0
    events = (
        ["tick"] * 2 + ["publish"] * 2 + ["propose"] * 4 + ["apply"] * 2 + ["deliver"] * 2
        + ["expire", "undo", "undo"]
    )  # fmt: skip
    for _ in range(SEQUENCES):
        # Aceeași ordine a numerelor la întâmplare ca înainte.
        increase = rng.randint(0, 3)
        cooldown = rng.choice([1, 300])
        limits = Limits(
            max_gate_lanes_increase=increase,
            post_cooldown_seconds=cooldown,
            # D2: pauza de după anulare este cel puțin cea obișnuită.
            undo_hold_seconds=max(cooldown, rng.choice([1, 1800])),
        )
        gates = GATES[: rng.randint(1, 3)]
        first = {id: rng.randint(1, 6) for id in gates}
        # Ce are simulatorul și ce arată tabloul, care poate rămâne în urmă.
        truth, shown = dict(first), dict(first)
        now = AS_OF
        # Acțiunile agentului și comenzile lor, în ordinea trimiterii. `where` spune unde este
        # comanda: `queued`, `applied` (aplicată, cu rezultatul pe drum), `reported`, `dropped`.
        actions, queue = [], []

        def history():
            entries = []
            for item in actions:
                entries.append(
                    Past(
                        action=item["action"],
                        status=item["status"],
                        at=item["at"],
                        effect=item["effect"],
                        undone_at=item["undone_at"],
                    )
                )
                for inverse in item["inverses"]:
                    status = {"reported": "applied", "dropped": "failed"}.get(
                        inverse["where"], "failed" if inverse["given_up"] else "executing"
                    )
                    entries.append(
                        Past(action=inverse["action"], status=status, at=inverse["at"], undo=True)
                    )
            return entries

        for _ in range(rng.randint(5, 60)):
            event = rng.choice(events)
            if event == "tick":
                now += timedelta(seconds=rng.choice([1, 30, 120, 301, 400, 1801]))
            elif event == "publish":
                shown = dict(truth)
            elif event == "propose":
                target = rng.choice(gates)
                # Oriunde, puțin peste ce arată tabloul sau chiar lângă plafon.
                wanted = rng.choice(
                    [
                        rng.randint(1, 12),
                        shown[target] + rng.randint(0, 3),
                        first[target] + limits.max_gate_lanes_increase + rng.randint(-1, 1),
                    ]
                )
                action = lanes(max(1, wanted), target)
                pic = picture(
                    gates=[gate(id, id, base_lanes=shown[id]) for id in gates], incidents=[]
                )
                earlier = history()
                if guardrails.check(action, pic, True, earlier, now, limits) is None:
                    approved += 1
                    pending_seen += any(
                        entry.status in ("executing", "failed") and not entry.undo
                        for entry in earlier
                    )
                    item = {
                        "action": action, "status": "executing", "at": now, "effect": None,
                        "undone_at": None, "where": "queued", "inverses": [],
                    }  # fmt: skip
                    actions.append(item)
                    queue.append((item, None))
            elif event == "apply" and queue:
                item, inverse = queue.pop(0)
                target = item["action"].gate_id
                if inverse is not None:
                    if inverse["where"] == "queued":
                        truth[target] = inverse["action"].lanes
                        inverse["where"] = "applied"
                elif item["where"] == "queued":
                    wanted = item["action"].lanes
                    if wanted > truth[target]:
                        raises += 1
                        assert wanted <= first[target] + limits.max_gate_lanes_increase, (
                            first[target], truth[target], wanted, [e.status for e in history()]
                        )  # fmt: skip
                    item["previous"], item["applied_at"] = truth[target], now
                    truth[target] = wanted
                    item["where"] = "applied"
            elif event == "deliver":
                waiting = [item for item in actions if item["where"] == "applied"]
                inverses = [
                    (item, inverse)
                    for item in actions
                    for inverse in item["inverses"]
                    if inverse["where"] == "applied"
                ]
                if waiting and (not inverses or rng.random() < 0.5):
                    item = rng.choice(waiting)
                    late += item["status"] == "failed"
                    item["status"] = guardrails.next_status(item["status"], "result_applied")
                    item["at"] = item["applied_at"]
                    item["effect"] = schemas.CommandEffect(previous_lanes=item["previous"])
                    item["where"] = "reported"
                elif inverses:
                    item, inverse = rng.choice(inverses)
                    item["status"] = guardrails.next_status(item["status"], "undo_applied")
                    inverse["where"] = "reported"
            elif event == "expire":
                executing = [item for item in actions if item["status"] == "executing"]
                undoing = [item for item in actions if item["status"] == "undoing"]
                if executing and (not undoing or rng.random() < 0.7):
                    # Comanda este dată drept pierdută; simulatorul poate să o fi aplicat deja sau
                    # să o aplice de acum încolo.
                    item = rng.choice(executing)
                    item["status"] = guardrails.next_status(item["status"], "no_result")
                    lost += 1
                    if item["where"] == "queued" and rng.random() < 0.5:
                        item["where"] = "dropped"
                elif undoing:
                    item = rng.choice(undoing)
                    item["status"] = guardrails.next_status(item["status"], "undo_no_result")
                    inverse = item["inverses"][-1]
                    inverse["given_up"] = True
                    if inverse["where"] == "queued" and rng.random() < 0.5:
                        inverse["where"] = "dropped"
            elif event == "undo":
                candidates = [item for item in actions if item["status"] == "applied"]
                rng.shuffle(candidates)
                for item in candidates:
                    later = [
                        Past(
                            action=other["action"],
                            status=other["status"],
                            at=other["at"],
                            effect=other["effect"],
                        )
                        for other in actions
                        if other is not item
                    ]
                    if guardrails.undoable(
                        item["action"], item["status"], COMMAND, item["effect"], item["at"],
                        item["at"] + timedelta(days=1), later, now, True,
                    ):  # fmt: skip
                        item["status"] = guardrails.next_status(item["status"], "undo_sent")
                        item["undone_at"] = now
                        back = guardrails.inverse(item["action"], COMMAND, item["effect"])
                        inverse = {"action": back, "at": now, "where": "queued", "given_up": False}
                        item["inverses"].append(inverse)
                        queue.append((item, inverse))
                        undos += 1
                        break
    # Proprietatea spune ceva doar dacă s-au întâmplat destule din fiecare.
    assert approved > 2 * SEQUENCES
    assert raises > SEQUENCES // 2
    assert pending_seen > SEQUENCES
    assert lost > SEQUENCES // 2
    assert late > SEQUENCES // 4
    assert undos > SEQUENCES // 2
