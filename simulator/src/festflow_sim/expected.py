"""The figures expected from a replayed evening, read from its events by the contract rules.

Independent on purpose: this module reads only the exported stream (phones, sensor readings,
location events, one JSON object per line), the zone ids of the shared map and the evening of
the lineup. It imports nothing from the engine, nor from `backend/`, so the numbers it writes
can serve as the reference both are checked against. Only the standard library is used.

The rules (`contracts/README.md`, `contracts/openapi.yaml`); where the contract leaves a choice,
the one documented by the backend (`backend/festflow/services/visits.py`, `docs/02-...`):

- Events are taken in the order they happened (`occurred_at`), not the order they were sent.
- A visit is the interval `[zone_enter, zone_exit)`. A second enter into the same zone continues
  the open visit; an exit without an open visit produces nothing.
- Zones do not overlap: entering a zone closes a visit still open in another. Leaving the
  perimeter closes the zone visit. Entering a zone opens the perimeter visit, if none is open.
- A visit left open without an exit would end at the phone's last signal after more than
  30 minutes of silence. That rule must never be needed for this evening: if it would be,
  the calculation stops instead of guessing.
- A phone is in a zone at moment M when one of its visits has `start <= M < end`.
- Audience: `ticket` if the phone was registered with `has_ticket`, otherwise `promenade`.
- The evening runs from 18:00 to 06:00 local time; intervals are 15 minutes, `starts_at`
  included, `ends_at` not.
- Dwell: every visit, cut to the evening, with its duration up to the end of the stream;
  visits of zero seconds do not count. Averages and medians round halves up.
- Arrivals: perimeter visits that begin in the interval. Split: phones inside the perimeter
  at the end of the interval.

Every figure is in phones, unscaled, and nothing is hidden: the 1–9 rule and the scaling
factor apply on top, in whatever shows the figure.
"""

from __future__ import annotations

import hashlib
import json
import statistics
import tomllib
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

INTERVAL = timedelta(minutes=15)
EVENING_STARTS = time(18)
EVENING_ENDS = time(6)
SILENCE = timedelta(minutes=30)
MOMENTS = ("19:00", "21:00", "23:00", "00:30", "02:00", "04:00", "06:30")
AUDIENCES = ("ticket", "promenade")


def _moment(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _rounded(value: float) -> int:
    """Halves go up, as in the backend (`round` would send them to the even number)."""
    return int(value + 0.5)


class Evening:
    """The evening of the lineup: local hours before noon belong to the next day."""

    def __init__(self, evening: date, utc_offset_hours: int):
        self.day = evening
        self.offset = timedelta(hours=utc_offset_hours)
        self.starts_at = self.at(EVENING_STARTS)
        self.ends_at = self.at(EVENING_ENDS)

    @classmethod
    def from_lineup(cls, path: Path) -> Evening:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        return cls(date.fromisoformat(data["evening"]), int(data["utc_offset_hours"]))

    def at(self, local: time) -> datetime:
        day = self.day + timedelta(days=1) if local < time(12) else self.day
        return datetime.combine(day, local, UTC) - self.offset

    def intervals(self) -> list[tuple[datetime, datetime]]:
        out, start = [], self.starts_at
        while start < self.ends_at:
            out.append((start, min(start + INTERVAL, self.ends_at)))
            start += INTERVAL
        return out


def map_zones(geojson: Path) -> tuple[str, list[str]]:
    """The perimeter id and the zone ids, in the order of the map."""
    features = json.loads(geojson.read_text(encoding="utf-8"))["features"]
    perimeter = next(
        f["properties"]["id"] for f in features if f["properties"]["kind"] == "perimeter"
    )
    zones = [f["properties"]["id"] for f in features if f["properties"]["kind"] == "zone"]
    return perimeter, zones


def read_stream(text: str) -> tuple[dict[str, str], list[dict], list[dict]]:
    """Phones (id → audience), sensor readings and location events, as sent. A phone must be
    registered before its first event, as the contract asks."""
    devices: dict[str, str] = {}
    readings: list[dict] = []
    events: list[dict] = []
    for number, line in enumerate(text.splitlines(), 1):
        item = json.loads(line)
        if "device" in item:
            device = item["device"]
            devices[device["device_id"].lower()] = "ticket" if device["has_ticket"] else "promenade"
        elif "reading" in item:
            readings.append(item["reading"])
        elif item["device_id"].lower() in devices:
            events.append(item)
        else:
            raise ValueError(f"line {number}: event of a phone not registered before it")
    return devices, readings, events


class Visit:
    __slots__ = ("device", "zone", "start", "end")

    def __init__(self, device: str, zone: str, start: datetime):
        self.device, self.zone, self.start = device, zone, start
        self.end: datetime | None = None

    def includes(self, moment: datetime) -> bool:
        return self.start <= moment and (self.end is None or moment < self.end)


def visits(events: list[dict], perimeter: str, as_of: datetime) -> list[Visit]:
    """Every visit of every phone, perimeter included."""
    by_device: dict[str, list[tuple[datetime, int, dict]]] = defaultdict(list)
    for index, event in enumerate(events):
        by_device[event["device_id"].lower()].append((_moment(event["occurred_at"]), index, event))
    out: list[Visit] = []
    for device, items in by_device.items():
        items.sort(key=lambda item: (item[0], item[1]))
        site: Visit | None = None
        zone: Visit | None = None
        last_signal: datetime | None = None
        for at, _, event in items:
            if (site or zone) and last_signal is not None and at - last_signal > SILENCE:
                raise ValueError(f"{device}: silent from {_iso(last_signal)} to {_iso(at)}")
            last_signal = at
            kind = event["type"]
            target = event.get("zone_id")
            if kind == "zone_enter" and target == perimeter:
                if site is None:
                    site = Visit(device, perimeter, at)
                    out.append(site)
            elif kind == "zone_enter":
                if site is None:
                    site = Visit(device, perimeter, at)
                    out.append(site)
                if zone is not None and zone.zone != target:
                    zone.end, zone = at, None
                if zone is None:
                    zone = Visit(device, target, at)
                    out.append(zone)
            elif kind == "zone_exit" and target == perimeter:
                if zone is not None:
                    zone.end, zone = at, None
                if site is not None:
                    site.end, site = at, None
            elif kind == "zone_exit" and zone is not None and zone.zone == target:
                zone.end, zone = at, None
        if (site or zone) and last_signal is not None and as_of - last_signal > SILENCE:
            raise ValueError(f"{device}: silent from {_iso(last_signal)} to the end")
    return out


def _count(devices: Iterable[str], audience: dict[str, str]) -> dict[str, int]:
    """Items per audience: a set counts phones, a list counts one phone as often as it appears."""
    count = Counter(audience[device] for device in devices)
    return {"total": count.total(), "ticket": count["ticket"], "promenade": count["promenade"]}


def _dwell(durations: dict[str, list[float]]) -> dict:
    flat = [seconds for times in durations.values() for seconds in times]
    out = {"visits": len(flat), "devices": len(durations)}
    if flat:
        out["avg_seconds"] = _rounded(sum(flat) / len(flat))
        out["median_seconds"] = _rounded(statistics.median(flat))
    return out


def compute(text: str, geojson: Path, lineup: Path, moments=MOMENTS) -> dict:
    """The expected figures of one exported evening."""
    perimeter, zones = map_zones(geojson)
    evening = Evening.from_lineup(lineup)
    audience, readings, events = read_stream(text)
    as_of = max(
        [_moment(e["occurred_at"]) for e in events] + [_moment(r["measured_at"]) for r in readings]
    )
    all_visits = visits(events, perimeter, as_of)
    places = [perimeter, *zones]

    phones = {}
    for label in moments:
        moment = evening.at(time.fromisoformat(label))
        present: dict[str, set[str]] = {place: set() for place in places}
        for visit in all_visits:
            if visit.includes(moment):
                present[visit.zone].add(visit.device)
        phones[label] = {
            "at": _iso(moment),
            "zones": {place: _count(present[place], audience) for place in places},
        }

    dwell = {}
    for place in places:
        durations: dict[str, dict[str, list[float]]] = {
            "all": defaultdict(list),
            "ticket": defaultdict(list),
            "promenade": defaultdict(list),
        }
        for visit in all_visits:
            if visit.zone != place:
                continue
            first = max(visit.start, evening.starts_at)
            last = min(visit.end or as_of, evening.ends_at, as_of)
            if last > first:
                seconds = (last - first).total_seconds()
                durations["all"][visit.device].append(seconds)
                durations[audience[visit.device]][visit.device].append(seconds)
        dwell[place] = {scope: _dwell(durations[scope]) for scope in durations}

    starts = [v for v in all_visits if v.zone == perimeter]
    arrivals, split = [], []
    for starts_at, ends_at in evening.intervals():
        arrived = [v for v in starts if starts_at <= v.start < ends_at]
        arrivals.append(
            {
                "starts_at": _iso(starts_at),
                **_count([v.device for v in arrived], audience),
            }
        )
        inside = {v.device for v in starts if v.includes(ends_at)}
        split.append({"ends_at": _iso(ends_at), **_count(inside, audience)})
    outside = [v for v in starts if not evening.starts_at <= v.start < evening.ends_at]

    sensors: dict[str, dict[str, int]] = defaultdict(lambda: {"in": 0, "out": 0})
    for reading in readings:
        sensors[reading["sensor_id"]][reading["direction"]] += reading["count"]

    kinds = Counter(e["type"] for e in events)
    return {
        "stream": {
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "devices": len(audience),
            "ticket_devices": sum(1 for a in audience.values() if a == "ticket"),
            "events": {kind: kinds[kind] for kind in sorted(kinds)},
            "readings": len(readings),
        },
        "evening": {"starts_at": _iso(evening.starts_at), "ends_at": _iso(evening.ends_at)},
        "as_of": _iso(as_of),
        "phones": phones,
        "dwell": dwell,
        "arrivals": {
            "interval_minutes": int(INTERVAL.total_seconds()) // 60,
            "outside_evening": _count([v.device for v in outside], audience),
            "intervals": arrivals,
        },
        "visitor_split": split,
        "sensors": {sensor: sensors[sensor] for sensor in sorted(sensors)},
    }
