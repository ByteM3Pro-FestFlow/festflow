"""Scenario files (`simulator/scenarios/*.toml`) and the lineup (`simulator/data/lineup.toml`)."""

from __future__ import annotations

import os
import re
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
# Operator commands a scenario may run at a fixed hour (`kind = "command"`).
SCRIPTED_COMMANDS = ("gate", "zone", "path", "stand", "wave", "staff", "set")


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
    # On the map from the start: {"label", "ticket", "at"}; `at` is a zone id or [x, y].
    puppets: list[dict] = field(default_factory=list)
    # Playback speed changes on the simulated clock, (t, speed), in order of t.
    speeds: list[tuple[float, float]] = field(default_factory=list)
    # The moments to watch (`[[moments]]`), in order on the clock:
    # {"id", "title", "text", "start_t", "end_t"}.
    moments: list[dict] = field(default_factory=list)


def _puppet(scenario_id: str, item: dict) -> dict:
    label, ticket, at = item.get("label"), item.get("ticket", True), item.get("at")
    if not isinstance(label, str) or not 0 < len(label) <= 64:
        raise ValueError(f"{scenario_id}: o marionetă are nevoie de `label`, până la 64 de litere")
    if not isinstance(ticket, bool):
        raise ValueError(f"{scenario_id}: `ticket` al marionetei {label} este true sau false")
    is_point = (
        isinstance(at, list)
        and len(at) == 2
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in at)
    )
    if not (isinstance(at, str) or is_point):
        raise ValueError(f"{scenario_id}: `at` al marionetei {label} este o zonă sau [x, y]")
    return {"label": label, "ticket": ticket, "at": at if isinstance(at, str) else list(at)}


def _speed(scenario_id: str, item: dict) -> tuple[float, float]:
    speed = item.get("speed")
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not 0.1 <= speed <= 3600:
        raise ValueError(f"{scenario_id}: `speed` din [[clock]] este un număr între 0.1 și 3600")
    if not isinstance(item.get("at"), str):
        raise ValueError(f'{scenario_id}: `at` din [[clock]] este o oră, de exemplu "21:25"')
    return (local_to_t(item["at"]), float(speed))


_HOUR = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
MOMENT_KEYS = ("id", "title", "text", "at", "until")


def _moments(scenario_id: str, items: list) -> list[dict]:
    """`[[moments]]`: what to watch and when, for the demo script, the score and the API.
    Each one lies inside the run (17:00–06:30), after the one before it, without overlap."""
    moments: list[dict] = []
    for item in items:
        mid = item.get("id") if isinstance(item, dict) else None
        if not isinstance(mid, str) or not mid:
            raise ValueError(f"{scenario_id}: fiecare moment are nevoie de `id`")
        unknown = sorted(set(item) - set(MOMENT_KEYS))
        if unknown:
            raise ValueError(
                f"{scenario_id}: momentul {mid} are chei necunoscute: {', '.join(unknown)} "
                f"(se pot folosi {', '.join(MOMENT_KEYS)})"
            )
        if any(m["id"] == mid for m in moments):
            raise ValueError(f"{scenario_id}: momentul {mid} apare de două ori")
        for key in ("title", "text"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise ValueError(f"{scenario_id}: momentul {mid} are nevoie de `{key}`")
        for key in ("at", "until"):
            if not isinstance(item.get(key), str) or not _HOUR.match(item[key]):
                raise ValueError(
                    f'{scenario_id}: `{key}` al momentului {mid} este o oră, de exemplu "18:40"'
                )
        start_t, end_t = local_to_t(item["at"]), local_to_t(item["until"])
        for key, t in (("at", start_t), ("until", end_t)):
            if t > END_T:  # 06:31–16:59: before the run starts or after it ends
                raise ValueError(
                    f"{scenario_id}: `{key}` al momentului {mid} ({item[key]}) este în afara "
                    "serii, care ține de la 17:00 la 06:30"
                )
        if not start_t < end_t:
            raise ValueError(f"{scenario_id}: momentul {mid} se termină înainte să înceapă")
        if moments and start_t <= moments[-1]["start_t"]:
            raise ValueError(
                f"{scenario_id}: momentul {mid} începe înaintea lui {moments[-1]['id']}; "
                "momentele se scriu în ordinea orelor"
            )
        if moments and start_t < moments[-1]["end_t"]:
            raise ValueError(
                f"{scenario_id}: momentul {mid} începe înainte să se termine "
                f"{moments[-1]['id']}; momentele nu se suprapun"
            )
        moments.append(
            {
                "id": mid,
                "title": item["title"],
                "text": item["text"],
                "start_t": start_t,
                "end_t": end_t,
            }
        )
    return moments


def load_scenario(scenario_id: str) -> Scenario:
    path = SCENARIO_DIR / f"{scenario_id}.toml"
    if not path.is_file():
        raise ValueError(f"scenariu necunoscut: {scenario_id}")
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    overrides = {k: settings_mod.coerce(k, v) for k, v in raw.get("settings", {}).items()}
    incidents = []
    for item in raw.get("incidents", []):
        item = dict(item)
        if item.get("kind") == "command" and item.get("cmd") not in SCRIPTED_COMMANDS:
            raise ValueError(
                f"{scenario_id}: comanda programată la {item.get('at')} este una dintre "
                f"{', '.join(SCRIPTED_COMMANDS)}, nu {item.get('cmd')}"
            )
        item["t"] = local_to_t(item.pop("at"))
        incidents.append(item)
    return Scenario(
        id=scenario_id,
        name=raw.get("name", scenario_id),
        description=raw.get("description", ""),
        settings=overrides,
        incidents=incidents,
        puppets=[_puppet(scenario_id, item) for item in raw.get("puppets", [])],
        speeds=sorted(_speed(scenario_id, item) for item in raw.get("clock", [])),
        moments=_moments(scenario_id, raw.get("moments", [])),
    )


def list_scenarios() -> list[Scenario]:
    return [load_scenario(p.stem) for p in sorted(SCENARIO_DIR.glob("*.toml"))]
