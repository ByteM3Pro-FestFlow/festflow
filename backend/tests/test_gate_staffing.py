"""Necesarul de angajați pe porți (`GET /v1/events/{event_id}/gate-staffing`).

Primele teste sunt pe funcții pure, fără bază de date: tabelele din regulile de la începutul
fișierului `services/gate_staffing.py`. Restul trec prin API, peste baza demo.
"""

import dataclasses
import json
import math
import os
import random
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import jsonschema
import pytest
import yaml
from referencing import Registry
from referencing.jsonschema import DRAFT202012

from festflow import config, schemas
from festflow.services import estimates, forecast, gate_staffing, operations
from festflow.services.clock import Clock
from festflow.services.gate_staffing import PublicGate, need, split
from tests.conftest import BACKEND, REPO
from tests.test_figures import EVENT, PATH

EXAMPLES = REPO / "contracts/examples/operations"
NOON = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
PERIMETER = "perimetru"
# Porțile pentru public din harta demo, ca le dă `public_gates`.
GATES = [
    PublicGate("poarta-arena", "arena", "Poarta Arenei"),
    PublicGate("poarta-est", PERIMETER, "Acces rapid Est"),
    PublicGate("poarta-vest", PERIMETER, "Acces rapid Vest"),
]
# Câmpurile care depind de tablou și nu au voie să apară fără unul la zi (R8).
FROM_PICTURE = {
    "open", "queue", "wait_seconds", "lanes", "base_lanes", "entries_5m", "staff_needed",
    "staff_present", "staff_en_route", "gap",
}  # fmt: skip


def example(name="evening-peak"):
    return json.loads((EXAMPLES / f"{name}.json").read_text())


def visible(people, devices):
    return schemas.Estimate(hidden=False, people=people, devices=devices)


HIDDEN = schemas.Estimate(hidden=True)


def picture(body=None, seconds_old=0):
    clock = Clock(now=NOON, wall_now=NOON)
    return operations.picture(clock, NOON - timedelta(seconds=seconds_old), body or example())


def build(shown=None, total=None, *, clock_simulated=False, arrivals_simulated=False):
    total = visible(1820, 364) if total is None else total
    clock = Clock(now=NOON, wall_now=NOON, simulated=clock_simulated)
    return gate_staffing.staffing(
        EVENT, clock, PERIMETER, GATES, shown, total, arrivals_simulated
    ).model_dump(mode="json", exclude_none=True)


def rows(answer):
    return {row["gate_id"]: row for row in answer["gates"]}


# --- Tabelul `need` ---


@pytest.mark.parametrize(
    "number, arrivals, queue, base, is_open, settings, expected",
    [
        (1, 0, 0, 2, True, {}, (0, 1)),
        (2, 107.4667, 180, 2, True, {}, (5, 3)),
        (3, 8, 400, 2, True, {}, (8, 6)),
        (4, 0, 100, 2, True, {}, (2, 1)),
        (5, 0, 101, 2, True, {}, (3, 1)),
        (6, 0, 151, 2, True, {}, (4, 2)),
        (7, 25 / 1.1, 0, 0, True, {}, (1, 1)),
        (8, 1000, 0, 2, True, {}, (44, 12)),
        (9, 500, 300, 2, False, {}, (0, 0)),
        (10, 0, 0, 2, True, {"min_staff": 0}, (0, 0)),
        (11, 60, 0, 5, True, {}, (3, 1)),
        (12, 30, 50, 1, True, {"target_wait_seconds": 60}, (2, 1)),
    ],
    ids=lambda value: None,
)
def test_need_table(number, arrivals, queue, base, is_open, settings, expected):
    values = {
        "target_wait_seconds": 120, "lane_rate_per_minute": 25, "min_staff": 1, "max_staff": 12,
        **settings,
    }  # fmt: skip
    assert need(arrivals, queue, base, is_open, **values) == expected, number


def test_the_tolerance_keeps_a_whole_number_of_lanes():
    # Rândul 7 iese exact 1,0 în virgulă mobilă; 2750 × 1,1 ÷ 25 iese însă 121,00000000000001,
    # iar fără toleranță ar cere 122 de culoare.
    assert 2750 * 1.1 / 25 > 121
    assert need(2750, 0, 0, True, 120, 25, 1, 200) == (121, 121)


# --- Tabelul `split` ---

BOTH = {"poarta-vest": True, "poarta-est": True}


@pytest.mark.parametrize(
    "number, total, weights, open_, vest, est",
    [
        ("S1", visible(1820, 364), (310, 40), BOTH, (0.89, 1612, 322), (0.11, 208, 42)),
        ("S2", visible(1820, 364), (0, 0), BOTH, (0.5, 910, 182), (0.5, 910, 182)),
        ("S3", visible(300, 60), (310, 40), BOTH, None, None),
        ("S4", HIDDEN, (310, 40), BOTH, None, None),
        (
            "S5",
            visible(1820, 364),
            (310, 40),
            {"poarta-vest": True, "poarta-est": False},
            (1.0, 1820, 364),
            (0, 0, 0),
        ),
        ("S6", visible(0, 0), (310, 40), BOTH, (0.89, 0, 0), (0.11, 0, 0)),
        ("S7", visible(100, 20), (1, 1), BOTH, (0.5, 50, 10), (0.5, 50, 10)),
        ("S8", visible(90, 18), (1, 1), BOTH, None, None),
        # Est ar avea 2 oameni pe 0 telefoane; fără telefoane, nici oameni (G2). Totalul iese
        # 1818, cu cei 2 puși pe zero mai puțin.
        ("S9", visible(1820, 364), (1000, 1), BOTH, (1.0, 1818, 364), (0.0, 0, 0)),
    ],
)
def test_split_table(number, total, weights, open_, vest, est):
    parts = split(total, dict(zip(["poarta-vest", "poarta-est"], weights)), open_)
    assert list(parts) == ["poarta-vest", "poarta-est"]
    for gate_id, expected in (("poarta-vest", vest), ("poarta-est", est)):
        share, arriving = parts[gate_id]
        if expected is None:
            assert (share, arriving) == (None, HIDDEN), (number, gate_id)
        else:
            reported, people, devices = expected
            assert gate_staffing.reported_share(share) == reported, (number, gate_id)
            assert arriving == visible(people, devices), (number, gate_id)


def test_split_s3_would_show_7_devices_at_est():
    # Motivul lui S3: fără regula R5, Est ar avea 7 telefoane, iar Vest 53.
    share = 40 / 350
    assert estimates.rounded(60 * share) == 7 and estimates.rounded(60 * (1 - share)) == 53


def test_split_uses_the_unrounded_share():
    share, arriving = split(
        visible(1820, 364), {"vest": 310, "est": 40}, {"vest": True, "est": True}
    )["vest"]
    assert share == 310 / 350
    # Cu partea rotunjită (0,89), Vest ar avea 1620 de oameni, nu 1612.
    assert arriving.people == 1612


def test_split_with_no_open_entrance_gives_nobody_arrivals():
    parts = split(visible(1820, 364), {"vest": 310, "est": 40}, {"vest": False, "est": False})
    assert parts == {"vest": (0.0, visible(0, 0)), "est": (0.0, visible(0, 0))}


def test_split_into_thirds_reports_two_decimals():
    parts = split(visible(300, 60), {"a": 0, "b": 0, "c": 0}, {"a": True, "b": True, "c": True})
    assert [gate_staffing.reported_share(share) for share, _ in parts.values()] == [0.33] * 3
    assert [arriving for _, arriving in parts.values()] == [visible(100, 20)] * 3


# --- Rândurile, din tabloul `evening-peak` ---


def test_evening_peak_rows():
    answer = build(picture())
    assert {key: value for key, value in answer.items() if key != "gates"} == {
        "event_id": EVENT, "as_of": "2026-12-12T12:00:00Z", "simulated": True,
        "horizon_seconds": 900, "arrivals_source": "entry_share", "operations_status": "ok",
        "operations_as_of": "2025-07-12T18:30:00Z", "target_wait_seconds": 120,
        "lane_rate_per_minute": 25, "min_staff": 1, "max_staff": 12,
    }  # fmt: skip
    assert answer["gates"] == [
        {
            "gate_id": "poarta-arena", "name": "Poarta Arenei", "zone_id": "arena", "open": True,
            "entries_5m": 55, "queue": 0, "wait_seconds": 0, "lanes": 6, "base_lanes": 3,
            "lanes_needed": 1, "staff_needed": 1, "staff_present": 3, "staff_en_route": 0,
            "gap": -2, "inputs": ["entries", "queue", "operations"],
        },
        {
            "gate_id": "poarta-est", "name": "Acces rapid Est", "zone_id": PERIMETER, "open": True,
            "arriving_15m": {"hidden": False, "people": 208, "devices": 42},
            "arrival_share": 0.11, "entries_5m": 40, "queue": 12, "wait_seconds": 7, "lanes": 4,
            "base_lanes": 2, "lanes_needed": 1, "staff_needed": 1, "staff_present": 2,
            "staff_en_route": 0, "gap": -1,
            "inputs": ["arrivals", "entry_share", "entries", "queue", "operations"],
        },
        {
            "gate_id": "poarta-vest", "name": "Acces rapid Vest", "zone_id": PERIMETER,
            "open": True, "arriving_15m": {"hidden": False, "people": 1612, "devices": 322},
            "arrival_share": 0.89, "entries_5m": 310, "queue": 180, "wait_seconds": 144,
            "lanes": 3, "base_lanes": 2, "lanes_needed": 5, "staff_needed": 3,
            "staff_present": 1, "staff_en_route": 0, "gap": 2,
            "inputs": ["arrivals", "entry_share", "entries", "queue", "operations"],
        },
    ]  # fmt: skip


def test_the_contract_example_is_this_answer():
    contract = __import__("yaml").safe_load((REPO / "contracts/openapi.yaml").read_text())
    operation = contract["paths"]["/v1/events/{event_id}/gate-staffing"]["get"]
    expected = operation["responses"]["200"]["content"]["application/json"]["example"]
    answer = build(picture())
    assert answer["gates"] == expected["gates"]


def test_staff_en_route_comes_from_the_post_of_the_gate():
    body = example()
    for post in body["posts"]:
        if post["place"] == {"kind": "gate", "id": "poarta-vest", "name": "Acces rapid Vest"}:
            post["en_route"] = 2
    vest = rows(build(picture(body)))["poarta-vest"]
    assert (vest["staff_needed"], vest["staff_present"], vest["staff_en_route"], vest["gap"]) == (
        3, 1, 2, 0,
    )  # fmt: skip


def test_a_gate_without_a_post_has_nobody_en_route():
    body = example()
    body["posts"] = [post for post in body["posts"] if post["place"]["kind"] != "gate"]
    assert {row["staff_en_route"] for row in build(picture(body))["gates"]} == {0}


def test_measured_entries_win_when_they_are_higher():
    # Vest: 900 × 310 ÷ 350 = 797,1, deci 797 de oameni; 797 ÷ 15 = 53,1 pe minut, sub cele
    # 310 ÷ 5 = 62 măsurate. 62 × 1,1 = 68,2 față de 90 din coadă: 90 ÷ 25 = 3,6, deci 4 culoare
    # și 2 angajați. `arrivals` rămâne printre intrări, deși a câștigat măsurătoarea.
    vest = rows(build(picture(), visible(900, 180)))["poarta-vest"]
    assert vest["arriving_15m"] == {"hidden": False, "people": 797, "devices": 159}
    assert (vest["lanes_needed"], vest["staff_needed"]) == (4, 2)
    assert vest["inputs"] == ["arrivals", "entry_share", "entries", "queue", "operations"]


def test_a_closed_gate_needs_nobody():
    body = example()
    body["gates"][2]["open"] = False  # poarta-vest
    answer = build(picture(body))
    vest, est = rows(answer)["poarta-vest"], rows(answer)["poarta-est"]
    assert vest["open"] is False
    assert (vest["lanes_needed"], vest["staff_needed"], vest["gap"]) == (0, 0, -1)
    assert vest["arriving_15m"] == {"hidden": False, "people": 0, "devices": 0}
    assert vest["arrival_share"] == 0
    # Est primește toate sosirile.
    assert (est["arriving_15m"], est["arrival_share"]) == (
        {"hidden": False, "people": 1820, "devices": 364}, 1.0,
    )  # fmt: skip


def test_settings_come_from_a_fresh_picture():
    body = example()
    body["dispatcher"] = {
        "enabled": True, "gate_target_wait_seconds": 60, "gate_lane_rate_per_minute": 20.5,
        "gate_min_staff": 0, "gate_max_staff": 2,
    }  # fmt: skip
    answer = build(picture(body))
    assert (
        answer["target_wait_seconds"], answer["lane_rate_per_minute"], answer["min_staff"],
        answer["max_staff"],
    ) == (60, 20.5, 0, 2)  # fmt: skip
    # Vest: 1612 ÷ 15 × 1,1 = 118,2 față de 180 × 60 ÷ 60 = 180; 180 ÷ 20,5 = 8,78: 9 culoare.
    vest = rows(answer)["poarta-vest"]
    assert (vest["lanes_needed"], vest["staff_needed"]) == (9, 2)


@pytest.mark.parametrize("shown", [None, "stale"])
def test_without_a_fresh_picture_settings_come_from_the_server(shown, monkeypatch):
    monkeypatch.setattr(config, "GATE_TARGET_WAIT_SECONDS", 90)
    monkeypatch.setattr(config, "GATE_LANE_RATE_PER_MINUTE", 30.0)
    monkeypatch.setattr(config, "GATE_MIN_STAFF", 2)
    monkeypatch.setattr(config, "GATE_MAX_STAFF", 8)
    answer = build(picture(seconds_old=61) if shown else None)
    assert (
        answer["target_wait_seconds"], answer["lane_rate_per_minute"], answer["min_staff"],
        answer["max_staff"],
    ) == (90, 30.0, 2, 8)  # fmt: skip


def test_server_settings_have_the_agreed_defaults():
    assert (
        config.GATE_TARGET_WAIT_SECONDS, config.GATE_LANE_RATE_PER_MINUTE, config.GATE_MIN_STAFF,
        config.GATE_MAX_STAFF,
    ) == (120, 25, 1, 12)  # fmt: skip


def test_the_default_server_settings_pass():
    assert gate_staffing.server_settings() == gate_staffing.Settings(120, 25, 1, 12)


@pytest.mark.parametrize(
    "name, value",
    [
        ("GATE_TARGET_WAIT_SECONDS", 0),
        ("GATE_TARGET_WAIT_SECONDS", -5),
        ("GATE_LANE_RATE_PER_MINUTE", 0.0),
        ("GATE_LANE_RATE_PER_MINUTE", -1.0),
        ("GATE_LANE_RATE_PER_MINUTE", math.nan),
        ("GATE_LANE_RATE_PER_MINUTE", math.inf),
        ("GATE_MIN_STAFF", -1),
        ("GATE_MAX_STAFF", -1),
    ],
)
def test_a_bad_server_setting_is_a_value_error(name, value, monkeypatch):
    monkeypatch.setattr(config, name, value)
    with pytest.raises(ValueError, match=name):
        gate_staffing.server_settings()
    # Nu mai ajunge la o împărțire la zero în mijlocul unei cereri.
    with pytest.raises(ValueError, match=name):
        build()


@pytest.mark.parametrize(
    "name, value",
    [
        ("GATE_TARGET_WAIT_SECONDS", 1),
        ("GATE_LANE_RATE_PER_MINUTE", 0.5),
        ("GATE_MIN_STAFF", 0),
        ("GATE_MAX_STAFF", 0),
    ],
)
def test_the_smallest_good_server_settings_pass(name, value, monkeypatch):
    monkeypatch.setattr(config, name, value)
    assert getattr(gate_staffing.server_settings(), name.removeprefix("GATE_").lower()) == value


def test_the_app_does_not_start_with_a_bad_server_setting():
    environment = {**os.environ, "GATE_LANE_RATE_PER_MINUTE": "0"}
    started = subprocess.run(
        [sys.executable, "-c", "import festflow.main"],
        cwd=BACKEND, env=environment, capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert started.returncode != 0
    assert "ValueError: GATE_LANE_RATE_PER_MINUTE trebuie să fie" in started.stderr


# --- Fără un tablou la zi (R8) ---


@pytest.mark.parametrize("seconds_old", [None, 61])
def test_without_a_fresh_picture_nothing_reads_as_zero(seconds_old):
    shown = None if seconds_old is None else picture(seconds_old=seconds_old)
    answer = build(shown)
    assert answer["operations_status"] == "no_data"
    if seconds_old is None:
        assert "operations_as_of" not in answer
    else:
        assert answer["operations_as_of"] == "2025-07-12T18:30:00Z"
    for row in answer["gates"]:
        assert not FROM_PICTURE & row.keys(), row
    arena, est, vest = answer["gates"]
    assert arena == {
        "gate_id": "poarta-arena", "name": "Poarta Arenei", "zone_id": "arena", "inputs": [],
    }  # fmt: skip
    # Părți egale: 910 oameni pe fiecare intrare; 910 ÷ 15 × 1,1 ÷ 25 = 2,67, deci 3 culoare.
    for row in (est, vest):
        assert row["arriving_15m"] == {"hidden": False, "people": 910, "devices": 182}
        assert row["arrival_share"] == 0.5
        assert row["lanes_needed"] == 3
        assert row["inputs"] == ["arrivals", "entry_share"]


@pytest.mark.parametrize("seconds_old", [None, 61])
def test_without_a_fresh_picture_and_hidden_arrivals_there_are_no_lanes(seconds_old):
    shown = None if seconds_old is None else picture(seconds_old=seconds_old)
    for total in (HIDDEN, visible(90, 18)):
        answer = build(shown, total)
        for row in answer["gates"]:
            assert not FROM_PICTURE & row.keys()
            assert "lanes_needed" not in row and "arrival_share" not in row
            assert row["inputs"] == []
        assert [row.get("arriving_15m") for row in answer["gates"]] == [
            None, {"hidden": True}, {"hidden": True},
        ]  # fmt: skip


def test_a_picture_exactly_60_seconds_old_still_counts():
    answer = build(picture(seconds_old=60))
    assert answer["operations_status"] == "ok"
    assert answer["gates"] == build(picture())["gates"]


def without(body, gate_id):
    """Tabloul fără o poartă și fără postul ei."""
    body["gates"] = [gate for gate in body["gates"] if gate["gate_id"] != gate_id]
    body["posts"] = [post for post in body["posts"] if post["place"]["id"] != gate_id]
    return body


def build_on(gates, shown, total=None):
    """Ca `build`, dar pe alte porți ale hărții."""
    total = visible(1820, 364) if total is None else total
    clock = Clock(now=NOON, wall_now=NOON)
    return gate_staffing.staffing(
        EVENT, clock, PERIMETER, gates, shown, total, False
    ).model_dump(mode="json", exclude_none=True)


@pytest.mark.parametrize("missing", ["poarta-est", "poarta-vest", "poarta-arena"])
def test_a_gate_missing_from_a_fresh_picture_is_unknown_for_that_gate_only(missing):
    answer = build(picture(without(example(), missing)))
    assert answer["operations_status"] == "ok"
    gone = rows(answer)[missing]
    # Doar ce se știe fără tablou: nicio cifră, nicio parte, nimic care să se citească zero.
    assert gone == {
        "gate_id": missing, "name": gone["name"], "zone_id": gone["zone_id"], "inputs": [],
    }  # fmt: skip
    for gate_id, row in rows(answer).items():
        if gate_id != missing:
            assert FROM_PICTURE <= row.keys(), row
    if missing == "poarta-est":
        vest = rows(answer)["poarta-vest"]
        assert (vest["arriving_15m"], vest["arrival_share"]) == (
            {"hidden": False, "people": 1820, "devices": 364}, 1.0,
        )  # fmt: skip


@pytest.mark.parametrize("missing", ["poarta-est", "poarta-vest", "poarta-arena"])
@pytest.mark.parametrize(
    "total", [visible(1820, 364), visible(300, 60), visible(90, 18), visible(0, 0), HIDDEN]
)
def test_a_missing_gate_is_as_if_it_were_not_on_the_map(missing, total):
    body = without(example(), missing)
    answer = rows(build(picture(body), total))
    on_the_map = [gate for gate in GATES if gate.gate_id != missing]
    elsewhere = rows(build_on(on_the_map, picture(body), total))
    assert {gate_id: row for gate_id, row in answer.items() if gate_id != missing} == elsewhere


def test_small_groups_are_judged_only_among_the_gates_that_take_part():
    # 90 de oameni pe 18 telefoane: împărțite 310 / 40 între Vest și Est, Est ar avea 2 telefoane
    # și s-ar ascunde tot. Fără Est în tablou, Vest le primește pe toate 18, deci se văd.
    assert rows(build(picture(), visible(90, 18)))["poarta-vest"]["arriving_15m"] == {
        "hidden": True,
    }  # fmt: skip
    vest = rows(build(picture(without(example(), "poarta-est")), visible(90, 18)))["poarta-vest"]
    assert (vest["arriving_15m"], vest["arrival_share"]) == (
        {"hidden": False, "people": 90, "devices": 18}, 1.0,
    )  # fmt: skip
    # Cu Est în tablou, dar cu 1–9 telefoane la Vest, se ascund amândouă.
    body = example()
    body["gates"][1]["entries_5m"] = 1000  # poarta-est
    hidden = rows(build(picture(body), visible(100, 20)))
    assert hidden["poarta-vest"]["arriving_15m"] == hidden["poarta-est"]["arriving_15m"] == {
        "hidden": True,
    }  # fmt: skip


# --- Cifre ascunse (R5) ---


def test_hidden_arrivals_leave_only_measured_figures():
    for total in (HIDDEN, visible(300, 60)):
        answer = build(picture(), total)
        _arena, est, vest = answer["gates"]
        assert est["arriving_15m"] == vest["arriving_15m"] == {"hidden": True}
        assert "arrival_share" not in est and "arrival_share" not in vest
        assert vest["inputs"] == ["entries", "queue", "operations"]
        # Vest: 310 ÷ 5 = 62; 62 × 1,1 = 68,2 față de 90 din coadă: 3,6, deci 4 culoare.
        assert (vest["lanes_needed"], vest["staff_needed"]) == (4, 2)
        # Est: 40 ÷ 5 = 8; 8,8 față de 6: 1 culoar.
        assert (est["lanes_needed"], est["staff_needed"]) == (1, 1)


def test_no_answer_ever_reveals_a_small_group():
    """R5 pe 2000 de cazuri: nicio cifră vizibilă de 1–9 telefoane și niciun amestec."""
    generator = random.Random(20261212)
    for _ in range(2000):
        devices = generator.choice([0, generator.randint(1, 9), generator.randint(10, 60),
                                    generator.randint(0, 2000)])  # fmt: skip
        total = (
            visible(estimates.rounded(devices * generator.uniform(1, 6)), devices)
            if not estimates.is_hidden(devices)
            else HIDDEN
        )
        gates = [f"poarta-{index}" for index in range(generator.randint(1, 4))]
        weights = {gate: generator.choice([0, generator.randint(0, 5), generator.randint(0, 400)])
                   for gate in gates}  # fmt: skip
        open_ = {gate: generator.random() > 0.2 for gate in gates}
        parts = split(total, weights, open_)
        # Cele cu partea zero au mereu zero telefoane; restul nu au voie să se amestece.
        shown = [arriving for share, arriving in parts.values() if share != 0]
        assert all(not (arriving.devices and estimates.is_hidden(arriving.devices))
                   for arriving in shown if not arriving.hidden)  # fmt: skip
        assert len({arriving.hidden for arriving in shown}) <= 1
        for share, arriving in parts.values():
            assert (share is None) == arriving.hidden
            if not arriving.hidden:
                assert not estimates.is_hidden(arriving.devices)
                # Fără telefoane, nici oameni.
                assert arriving.devices or not arriving.people, (total, weights, open_)


def test_no_row_ever_reveals_a_small_group():
    """Aceeași regulă, pe rândurile întregi, cu tablouri și sosiri la întâmplare."""
    generator = random.Random(1812)
    for _ in range(600):
        body = example()
        for gate in body["gates"]:
            gate["entries_5m"] = generator.choice(
                [0, generator.randint(0, 3), generator.randint(0, 400)]
            )
            gate["open"] = generator.random() > 0.2
        devices = generator.choice([0, generator.randint(1, 30), generator.randint(0, 900)])
        total = HIDDEN if estimates.is_hidden(devices) else visible(devices * 5, devices)
        shown = generator.choice([None, picture(body), picture(body, seconds_old=61)])
        answer = build(shown, total)
        entrances = [row for row in answer["gates"] if row["zone_id"] == PERIMETER]
        figures = [row["arriving_15m"] for row in entrances if row.get("arrival_share", 1)]
        assert len({figure["hidden"] for figure in figures}) <= 1, answer
        for row in entrances:
            arriving = row["arriving_15m"]
            assert arriving["hidden"] or not estimates.is_hidden(arriving["devices"]), answer
            assert ("arrival_share" in row) == (not arriving["hidden"])
            assert ("arrivals" in row["inputs"]) == (not arriving["hidden"])


# --- Estimări, scara simulată ---


def test_people_figures_go_through_estimates(monkeypatch):
    rounded, hidden = [], []
    original_rounded, original_hidden = estimates.rounded, estimates.is_hidden

    def spy_rounded(value):
        rounded.append(value)
        return original_rounded(value)

    def spy_hidden(devices):
        hidden.append(devices)
        return original_hidden(devices)

    monkeypatch.setattr(estimates, "rounded", spy_rounded)
    monkeypatch.setattr(estimates, "is_hidden", spy_hidden)
    build(picture())
    assert pytest.approx(1820 * 310 / 350) in rounded and pytest.approx(364 * 40 / 350) in rounded
    assert 322 in hidden and 42 in hidden


@pytest.mark.parametrize(
    "shown, clock_simulated, arrivals_simulated, expected",
    [
        (None, False, False, False),
        (None, True, False, True),
        (None, False, True, True),
        ("fresh", False, False, True),
        ("stale", False, False, False),
    ],
)
def test_simulated_is_carried(shown, clock_simulated, arrivals_simulated, expected):
    shown = {None: None, "fresh": picture(), "stale": picture(seconds_old=61)}[shown]
    answer = build(shown, clock_simulated=clock_simulated, arrivals_simulated=arrivals_simulated)
    assert answer["simulated"] is expected


def test_the_rules_are_at_the_top_of_the_service():
    rules = gate_staffing.__doc__
    for rule in ("R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10"):
        assert f"{rule}." in rules


# --- Prin API ---

GATE_STAFFING = f"{PATH}/gate-staffing"


def put(api, body):
    response = api.put("/v1/simulation/operations", json=body)
    assert response.status_code == 204, response.text


def get(api):
    response = api.get(GATE_STAFFING)
    assert response.status_code == 200, response.text
    return response.json()


def received(database, seconds_ago):
    database.execute(
        "UPDATE operations_snapshots SET received_at = %s",
        (datetime.now(UTC) - timedelta(seconds=seconds_ago),),
    )


@pytest.fixture
def arrivals(monkeypatch):
    """Sosirile reale ale serii, cu `next_15m` înlocuit; `set(...)` îl schimbă."""
    real = forecast.get_arrivals
    chosen = {"next_15m": visible(1820, 364), "simulated": False}

    async def fake(engine, event_id, evening=None):
        answer = await real(engine, event_id, evening)
        return answer.model_copy(update=chosen)

    monkeypatch.setattr(forecast, "get_arrivals", fake)
    return chosen


def test_the_evening_peak_through_the_api(api, arrivals):
    put(api, example())
    answer = get(api)
    expected = build(picture(), arrivals_simulated=False)
    assert answer["operations_status"] == "ok" and answer["simulated"] is True
    assert answer["gates"] == expected["gates"]
    assert answer["operations_as_of"] == "2025-07-12T18:30:00Z"
    assert answer["as_of"].endswith("Z") and "." not in answer["as_of"]


def test_the_staff_gate_never_appears(api, arrivals):
    for shown in (False, True):
        if shown:
            put(api, example())
        gates = [row["gate_id"] for row in get(api)["gates"]]
        assert gates == ["poarta-arena", "poarta-est", "poarta-vest"]


def test_without_any_picture_through_the_api(api, arrivals):
    answer = get(api)
    assert answer["operations_status"] == "no_data" and "operations_as_of" not in answer
    assert answer["simulated"] is False
    arena, est, vest = answer["gates"]
    assert arena == {
        "gate_id": "poarta-arena", "name": "Poarta Arenei", "zone_id": "arena", "inputs": [],
    }  # fmt: skip
    for row in (est, vest):
        assert not FROM_PICTURE & row.keys()
        assert row["lanes_needed"] == 3 and row["inputs"] == ["arrivals", "entry_share"]
    arrivals["next_15m"] = HIDDEN
    for row in get(api)["gates"]:
        assert not FROM_PICTURE & row.keys() and "lanes_needed" not in row
        assert row["inputs"] == []


def test_a_stale_picture_through_the_api(api, database, arrivals):
    put(api, example())
    received(database, 61)
    answer = get(api)
    assert (answer["operations_status"], answer["operations_as_of"]) == (
        "no_data", "2025-07-12T18:30:00Z",
    )  # fmt: skip
    for row in answer["gates"]:
        assert not FROM_PICTURE & row.keys()
    assert [row.get("lanes_needed") for row in answer["gates"]] == [None, 3, 3]
    arrivals["next_15m"] = HIDDEN
    assert all("lanes_needed" not in row for row in get(api)["gates"])


def test_a_picture_exactly_60_seconds_old_through_the_api(api, database, arrivals):
    put(api, example())
    received(database, 60)
    answer = get(api)
    assert answer["operations_status"] == "ok"
    assert answer["gates"] == build(picture())["gates"]


def gate_staffing_schema():
    """Validatorul schemei `GateStaffing` din contract, cu `$ref`-urile lui, Draft 2020-12."""
    contract = yaml.safe_load((REPO / "contracts/openapi.yaml").read_text())
    registry = Registry().with_resource("urn:contract", DRAFT202012.create_resource(contract))
    schema = {"$ref": "urn:contract#/components/schemas/GateStaffing"}
    return jsonschema.Draft202012Validator(schema, registry=registry)


def no_null(value):
    if isinstance(value, dict):
        return all(no_null(item) for item in value.values())
    if isinstance(value, list):
        return all(no_null(item) for item in value)
    return value is not None


def test_real_answers_match_the_contract_schema(api, arrivals):
    validator = gate_staffing_schema()
    answers = {"no picture": get(api)}
    put(api, example())
    answers["fresh picture"] = get(api)
    arrivals["next_15m"] = HIDDEN
    answers["hidden arrivals"] = get(api)
    arrivals["next_15m"] = visible(1820, 364)
    put(api, without(example(), "poarta-est") | {"as_of": "2025-07-12T18:31:00Z"})
    answers["fresh picture missing a gate"] = get(api)
    for name, answer in answers.items():
        assert not list(validator.iter_errors(answer)), name
        assert no_null(answer), name
    # Tabloul fără Est: rândul ei are doar ce se știe fără tablou, iar Vest ia toate sosirile.
    missing = rows(answers["fresh picture missing a gate"])
    assert missing["poarta-est"] == {
        "gate_id": "poarta-est", "name": "Acces rapid Est", "zone_id": PERIMETER, "inputs": [],
    }  # fmt: skip
    assert missing["poarta-vest"]["arriving_15m"] == {
        "hidden": False, "people": 1820, "devices": 364,
    }  # fmt: skip
    assert answers["fresh picture"]["gates"] == build(picture())["gates"]


def test_simulated_arrivals_are_carried_through_the_api(api, arrivals):
    arrivals["simulated"] = True
    assert get(api)["simulated"] is True


def test_the_real_arrivals_are_used(api):
    # Fără telefoane, sosirile sunt zero: părți egale, zero oameni, zero culoare.
    answer = get(api)
    real = api.get(f"{PATH}/arrivals").json()["next_15m"]
    assert real == {"hidden": False, "people": 0, "devices": 0}
    for row in answer["gates"][1:]:
        assert (row["arriving_15m"], row["arrival_share"], row["lanes_needed"]) == (real, 0.5, 0)


def test_an_unknown_event_is_404(api):
    for event in ("alt-festival", "Nu-Este-Slug"):
        response = api.get(f"/v1/events/{event}/gate-staffing")
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_the_route_needs_the_token(api):
    unauthorized = {"code": "unauthorized", "message": "Tokenul lipsește sau este greșit."}
    for headers in ({"Authorization": ""}, {"Authorization": "Bearer gresit"}):
        for path in (GATE_STAFFING, "/v1/events/alt-festival/gate-staffing"):
            response = api.get(path, headers=headers)
            assert (response.status_code, response.json()) == (401, unauthorized)


def test_public_gates_are_the_gates_of_the_map_without_the_staff_gate(api):
    async def read():
        from festflow.services import clock as event_clock
        from festflow.services import sensors

        async with api.app.state.engine.connect() as connection:
            clock = await event_clock.current(connection)
            return gate_staffing.public_gates(await sensors.load_gates(connection, EVENT, clock))

    assert api.portal.call(read) == GATES


def test_picture_fields_are_as_expected():
    # Regulile citesc tabloul doar prin `operations.Picture`.
    assert [field.name for field in dataclasses.fields(operations.Picture)] == [
        "run_id", "as_of", "received_at", "age_seconds", "fresh", "body",
    ]  # fmt: skip


# --- Cele mai mari numere pe care le primește tabloul (#350) ---


def at_the_limits(body, rate, target_wait):
    """Fiecare număr al tabloului la cea mai mare valoare primită: `MAX_COUNT`, iar culoarele și
    servitorii la plafonul din contract. Debitul și așteptarea-țintă sunt alese de test."""
    limits = {"lanes": 100, "base_lanes": 40, "servers": 40}

    def walk(value, key=None):
        if isinstance(value, dict):
            return {name: walk(item, name) for name, item in value.items()}
        if isinstance(value, list):
            return [walk(item, key) for item in value]
        if isinstance(value, int) and not isinstance(value, bool):
            return limits.get(key, operations.MAX_COUNT)
        return value

    body = walk(body)
    body["dispatcher"].update(gate_lane_rate_per_minute=rate, gate_target_wait_seconds=target_wait)
    return body


@pytest.mark.parametrize("target_wait", [1, operations.MAX_COUNT])
@pytest.mark.parametrize("rate", [1 / operations.MAX_COUNT, operations.MAX_COUNT])
def test_the_largest_accepted_picture_never_breaks_the_gate_staffing(api, arrivals, rate, target_wait):
    put(api, at_the_limits(example(), rate, target_wait))
    answer = get(api)
    assert answer["operations_status"] == "ok"
    assert all(row["gap"] is not None for row in answer["gates"])
    assert api.get(f"{PATH}/situation").status_code == 200


def test_a_number_that_does_not_fit_is_refused_before_the_gate_staffing_reads_it(api, arrivals):
    body = example()
    body["gates"][0]["queue"] = 10**400
    assert api.put("/v1/simulation/operations", json=body).status_code == 422
    assert get(api)["operations_status"] == "no_data"
