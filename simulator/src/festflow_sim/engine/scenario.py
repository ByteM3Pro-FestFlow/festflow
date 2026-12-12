"""Scenario files (`simulator/scenarios/*.toml`) and the lineup (`simulator/data/lineup.toml`)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import settings as settings_mod

SIM_DIR = Path(os.environ.get("FESTFLOW_SIM_DIR") or Path(__file__).resolve().parents[3])
SCENARIO_DIR = SIM_DIR / "scenarios"
LINEUP_PATH = SIM_DIR / "data" / "lineup.toml"

# The simulated clock starts one hour before the evening (18:00 local), when gates open.
START_LOCAL_HOUR = 17
EVENING_LOCAL_HOUR = 18
CLOSING_LOCAL_HOUR = 6  # next day
END_T = 13.5 * 3600  # 06:30, half an hour after closing, to watch the site empty


def local_to_t(hhmm: str) -> float:
    """'21:10' → seconds since the simulated clock started; early hours are next day."""
    hours, minutes = hhmm.split(":")
    seconds = int(hours) * 3600 + int(minutes) * 60 - START_LOCAL_HOUR * 3600
    return float(seconds % 86400)


@dataclass
class Performance:
    index: int
    performance_id: str
    artist_id: str
    name: str
    zone_id: str
    start_t: float
    end_t: float
    popularity: float


@dataclass
class Lineup:
    event_id: str
    evening: str
    start_iso: str
    tz_offset_s: int
    performances: list[Performance]


def load_lineup(path: Path | str = LINEUP_PATH) -> Lineup:
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    offset = int(raw["utc_offset_hours"])
    performances = [
        Performance(
            index=i,
            performance_id=p.get("performance_id", p["artist_id"]),
            artist_id=p["artist_id"],
            name=p["name"],
            zone_id=raw["stage_zone_id"],
            start_t=local_to_t(p["start"]),
            end_t=local_to_t(p["end"]),
            popularity=float(p["popularity"]),
        )
        for i, p in enumerate(raw["performances"])
    ]
    for a, b in zip(performances, performances[1:], strict=False):
        if not a.start_t < a.end_t <= b.start_t:
            raise ValueError(f"lineup: {a.name} and {b.name} overlap or are out of order")
    return Lineup(
        event_id=raw["event_id"],
        evening=raw["evening"],
        start_iso=f"{raw['evening']}T{START_LOCAL_HOUR - offset:02d}:00:00Z",
        tz_offset_s=offset * 3600,
        performances=performances,
    )


@dataclass
class Scenario:
    id: str
    name: str
    description: str
    settings: dict = field(default_factory=dict)
    incidents: list[dict] = field(default_factory=list)


def load_scenario(scenario_id: str) -> Scenario:
    path = SCENARIO_DIR / f"{scenario_id}.toml"
    if not path.is_file():
        raise ValueError(f"scenariu necunoscut: {scenario_id}")
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    overrides = {k: settings_mod.coerce(k, v) for k, v in raw.get("settings", {}).items()}
    incidents = []
    for item in raw.get("incidents", []):
        item = dict(item)
        item["t"] = local_to_t(item.pop("at"))
        incidents.append(item)
    return Scenario(
        id=scenario_id,
        name=raw.get("name", scenario_id),
        description=raw.get("description", ""),
        settings=overrides,
        incidents=incidents,
    )


def list_scenarios() -> list[Scenario]:
    return [load_scenario(p.stem) for p in sorted(SCENARIO_DIR.glob("*.toml"))]
