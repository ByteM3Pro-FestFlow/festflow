"""The golden evening exported as a replayable stream, and the figures expected from it."""

from __future__ import annotations

import ast
import json
import lzma
import sys
from pathlib import Path

import pytest

from festflow_sim import expected, golden
from festflow_sim.expected import read_stream, visits
from test_engine import at, make

REGENERATE = "out of date: run `uv run festflow-sim golden` and review the diff"


@pytest.fixture(scope="module")
def exported() -> tuple[str, int]:
    return golden.stream()


def test_golden_files_are_up_to_date(exported):
    text, seed = exported
    stream_path = golden.GOLDEN_DIR / golden.STREAM_NAME
    expected_path = golden.GOLDEN_DIR / golden.EXPECTED_NAME
    committed = lzma.decompress(stream_path.read_bytes()).decode("utf-8")
    assert committed == text, REGENERATE
    # The figures come from the committed stream alone.
    assert expected_path.read_text(encoding="utf-8") == golden.expected_text(committed, seed), (
        REGENERATE
    )


def test_same_seed_same_stream(exported):
    assert golden.stream() == exported


def test_stream_is_in_sending_order(exported):
    """Phones register before they report; points, approaches and readings are sent as they
    happen, so they come in time order. Visits are dated at their first fix but sent once
    confirmed, so `zone_enter` and `zone_exit` may come later than newer points."""
    text, _ = exported
    registered: set[str] = set()
    last = {"reading": "", "event": ""}
    for line in map(json.loads, text.splitlines()):
        if "device" in line:
            registered.add(line["device"]["device_id"])
        elif "reading" in line:
            assert line["reading"]["virtual"] is True
            assert line["reading"]["measured_at"] >= last["reading"]
            last["reading"] = line["reading"]["measured_at"]
        else:
            assert line["device_id"] in registered
            assert line["time_basis"] == "event"
            if line["type"] in ("location", "approach"):
                assert line["occurred_at"] >= last["event"]
                last["event"] = line["occurred_at"]
    assert registered and last["reading"] and last["event"]


def test_phones_counted_from_what_was_sent_match_the_engine():
    """The cross-check with `phone_devices` in `seara-mica.json`: fed only the events sent
    by a moment, the calculation finds exactly the phones the engine has confirmed there.
    The expected file counts after the whole evening, so a visit dated at its first fix
    but confirmed after the moment is in it, and one whose exit is dated before the moment
    but confirmed after it is not."""
    e = make(emit=True)
    sent: list[dict] = []
    for label in expected.MOMENTS:
        e.run_until(at(label))
        sent += e.outbox
        e.outbox = []
        moment = expected._moment(e.iso())
        present: dict[str, int] = {}
        for visit in visits(sent, "perimetru", moment):
            if visit.includes(moment):
                present[visit.zone] = present.get(visit.zone, 0) + 1
        status = e.status()
        for zone in status["zones"]:
            assert present.get(zone["id"], 0) == zone["phone_devices"], (label, zone["id"])


# ---------------------------------------------------------------------- the rules

DEVICES = [
    {"device_id": "00000000-0000-4000-8000-000000000001", "has_ticket": True},
    {"device_id": "00000000-0000-4000-8000-000000000002", "has_ticket": False},
]
A, B = (d["device_id"] for d in DEVICES)


def _event(device: str, kind: str, hhmm: str, zone: str | None = None) -> dict:
    """An event at a local hour of the evening, before midnight (UTC+3)."""
    hours, minutes = (int(x) for x in hhmm.split(":"))
    item = {
        "id": "x",
        "device_id": device,
        "type": kind,
        "occurred_at": f"2025-07-12T{hours - 3:02d}:{minutes:02d}:00Z",
        "time_basis": "event",
    }
    if zone:
        item["zone_id"] = zone
    return item


def _stream(*events: dict) -> str:
    lines = [{"device": {**d, "favorite_artist_ids": []}} for d in DEVICES]
    return "".join(json.dumps(item) + "\n" for item in [*lines, *events])


def _compute(*events: dict) -> dict:
    return expected.compute(_stream(*events), golden.GEOJSON, golden.LINEUP_PATH)


def test_visits_follow_the_contract_rules():
    figures = _compute(
        # Sent after the points that follow it, dated at its first fix.
        _event(A, "location", "18:50"),
        _event(A, "zone_enter", "18:40", "perimetru"),
        _event(A, "zone_enter", "18:45", "arena"),
        _event(A, "zone_enter", "18:50", "arena"),  # a second enter continues the visit
        _event(A, "location", "19:10"),
        _event(A, "zone_enter", "19:20", "beraria"),  # closes the Arena: zones do not overlap
        _event(A, "location", "19:30"),
        _event(A, "zone_exit", "19:40", "perimetru"),  # closes the beer garden too
        _event(B, "zone_exit", "18:30", "arena"),  # an exit without an enter: nothing
        _event(B, "zone_enter", "19:05", "loc-joaca"),  # opens the perimeter as well
        _event(B, "location", "19:25"),
        _event(B, "zone_exit", "19:35", "loc-joaca"),
        _event(B, "zone_exit", "19:35", "perimetru"),
    )
    at_19 = figures["phones"]["19:00"]["zones"]
    assert at_19["perimetru"] == {"total": 1, "ticket": 1, "promenade": 0}
    assert at_19["arena"] == {"total": 1, "ticket": 1, "promenade": 0}
    assert figures["phones"]["21:00"]["zones"]["perimetru"]["total"] == 0
    dwell = figures["dwell"]
    assert dwell["arena"]["all"] == {
        "visits": 1,
        "devices": 1,
        "avg_seconds": 35 * 60,
        "median_seconds": 35 * 60,
    }
    assert dwell["beraria"]["ticket"]["avg_seconds"] == 20 * 60
    assert dwell["loc-joaca"]["promenade"]["avg_seconds"] == 30 * 60
    assert dwell["perimetru"]["all"]["visits"] == 2
    # One perimeter visit each: A at 18:40, B at 19:05 (opened by its zone enter).
    arrivals = {
        i["starts_at"]: (i["total"], i["ticket"], i["promenade"])
        for i in figures["arrivals"]["intervals"]
        if i["total"]
    }
    assert arrivals == {"2025-07-12T15:30:00Z": (1, 1, 0), "2025-07-12T16:00:00Z": (1, 0, 1)}
    split = {s["ends_at"]: s["total"] for s in figures["visitor_split"]}
    assert split["2025-07-12T16:15:00Z"] == 2  # both inside at 19:15
    assert split["2025-07-12T16:45:00Z"] == 0  # both left before 19:45


def test_dwell_is_cut_to_the_evening_and_rounds_halves_up():
    figures = _compute(
        _event(A, "zone_enter", "17:30", "perimetru"),  # the evening starts at 18:00
        _event(A, "location", "17:55"),
        _event(A, "location", "18:20"),
        _event(A, "zone_exit", "18:30", "perimetru"),
    )
    assert figures["dwell"]["perimetru"]["all"]["avg_seconds"] == 30 * 60
    assert figures["arrivals"]["outside_evening"]["total"] == 1
    assert expected._rounded(2.5) == 3 and expected._rounded(3.5) == 4


def test_the_silence_rule_is_never_guessed():
    with pytest.raises(ValueError, match="silent"):
        _compute(
            _event(A, "zone_enter", "19:00", "perimetru"),
            _event(A, "zone_exit", "20:00", "perimetru"),
        )


def test_an_event_needs_its_phone_registered_first():
    text = json.dumps(_event(A, "zone_enter", "19:00", "perimetru")) + "\n" + _stream()
    with pytest.raises(ValueError, match="not registered"):
        read_stream(text)


def test_the_calculation_uses_only_the_standard_library():
    """Independent of the engine and of backend/: nothing outside the standard library."""
    tree = ast.parse(Path(expected.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative imports"
            names = [node.module or ""]
        elif isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        else:
            continue
        for name in names:
            root = name.split(".")[0]
            assert root == "__future__" or root in sys.stdlib_module_names, name
