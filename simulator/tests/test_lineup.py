"""The programme in `data/lineup.toml` against the one the backend seeds
(`backend/festflow/seed_data/beach-please-2025.json`), so the simulated evening and the artist
cards of the backend use the same start and end for every concert."""

from __future__ import annotations

import json
import re
import tomllib
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from festflow_sim.engine import load_lineup
from festflow_sim.engine.scenario import CLOSING_LOCAL_HOUR, LINEUP_PATH, local_to_t

BACKEND = Path(__file__).resolve().parents[2] / "backend" / "festflow"
PROGRAM = BACKEND / "seed_data" / "beach-please-2025.json"
SEED = BACKEND / "seed.py"

# The simulator Docker image only has `simulator/`, so there is no backend file to compare with.
needs_backend = pytest.mark.skipif(
    not (PROGRAM.is_file() and SEED.is_file()),
    reason="programul backend-ului nu e în această copie a repo-ului",
)


def backend_evening_end() -> str:
    """The hour the backend ends the last concert of the night (`EVENING_ENDS` in seed.py)."""
    found = re.search(r"^EVENING_ENDS = time\((\d+)\)", SEED.read_text(encoding="utf-8"), re.M)
    assert found, "nu găsesc EVENING_ENDS în backend/festflow/seed.py; actualizează testul"
    return f"{int(found.group(1)):02d}:00"


def backend_performances(evening: str) -> dict[str, tuple[float, float]]:
    """artist_id -> (start_t, end_t) as `performance_rows` in seed.py computes them: only the
    starts are announced, a concert lasts until the next slot starts (a slot without an artist
    included), and the last one until the evening ends."""
    program = json.loads(PROGRAM.read_text(encoding="utf-8"))
    [night] = [e for e in program["evenings"] if e["evening"] == evening]
    starts = [slot["start"] for slot in night["slots"]]
    ends = [*starts[1:], backend_evening_end()]
    return {
        slot["artist_id"]: (local_to_t(start), local_to_t(end))
        for slot, start, end in zip(night["slots"], starts, ends, strict=True)
        if "artist_id" in slot
    }


def test_performances_have_unique_artists_and_a_popularity():
    lineup = load_lineup()
    ids = [p.artist_id for p in lineup.performances]
    assert len(ids) == len(set(ids)) == 12
    assert all(0 < p.popularity <= 1 for p in lineup.performances)


def test_the_last_concert_ends_when_the_evening_does():
    lineup = load_lineup()
    assert lineup.performances[-1].end_t == local_to_t(f"{CLOSING_LOCAL_HOUR:02d}:00")


@needs_backend
def test_start_and_end_of_every_concert_match_the_backend():
    lineup = load_lineup()
    program = json.loads(PROGRAM.read_text(encoding="utf-8"))
    assert lineup.event_id == program["event_id"]

    expected = backend_performances(lineup.evening)
    assert [p.artist_id for p in lineup.performances] == list(expected)  # same artists, same order
    for p in lineup.performances:
        assert (p.start_t, p.end_t) == expected[p.artist_id], p.artist_id


@needs_backend
def test_the_utc_offset_is_the_one_of_the_evening_in_the_backend_timezone():
    raw = tomllib.loads(LINEUP_PATH.read_text(encoding="utf-8"))
    try:
        zone = ZoneInfo(raw["timezone"])
    except ZoneInfoNotFoundError:
        pytest.skip("nu există baza de fusuri orare pe această mașină")
    noon = datetime.combine(date.fromisoformat(raw["evening"]), datetime.min.time(), zone)
    assert noon.utcoffset() == timedelta(hours=raw["utc_offset_hours"])
    assert re.search(rf'^TIMEZONE = ZoneInfo\("{raw["timezone"]}"\)', SEED.read_text("utf-8"), re.M)
