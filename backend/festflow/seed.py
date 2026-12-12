"""Încarcă datele demo: evenimentul, zonele, programul și biletele.

Se poate rula oricând din nou, cu `python -m festflow.seed`: actualizează conținutul și lasă
neatinse telefoanele, biletele înregistrate, preferințele și evenimentele de locație.

Fișierele din `seed_data/` sunt copii ale hărții din `map/` și ale programului din `ios/`,
pentru că imaginea Docker vede doar `backend/`. Un test verifică dacă au rămas identice.
"""

import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, create_engine, delete, func
from sqlalchemy.dialects.postgresql import insert

from festflow import config
from festflow.models import Artist, Base, Evening, Event, Performance, Sensor, Ticket, Zone

DATA = Path(__file__).parent / "seed_data"

TIMEZONE = ZoneInfo("Europe/Bucharest")
# O seară ține de la 18:00 la 06:00 (docs/02-indicatori-si-prognoza.md).
EVENING_STARTS = time(18)
EVENING_ENDS = time(6)
# Main Stage este în Arena, ca în aplicația iOS.
MAIN_STAGE_ZONE = "arena"
# La fiecare kilometru, de la 5 km la 1 km de complex.
APPROACH_THRESHOLDS_M = [5_000, 4_000, 3_000, 2_000, 1_000]
# FF-DEMO-2026 este codul afișat în aplicația iOS; celelalte sunt cele promise de contract.
TICKET_CODES = ["FF-DEMO-2026", *(f"FF-DEMO-{number:04d}" for number in range(1, 101))]


def _moment(evening: date, local: time) -> datetime:
    """Ora locală dintr-o seară, în UTC. Orele de dinainte de prânz sunt ale zilei următoare."""
    day = evening + timedelta(days=1) if local < time(12) else evening
    return datetime.combine(day, local, TIMEZONE).astimezone(UTC)


def evening_rows(program: dict[str, Any]) -> list[dict[str, Any]]:
    evenings = [date.fromisoformat(evening["evening"]) for evening in program["evenings"]]
    return [
        {
            "event_id": program["event_id"],
            "evening": evening,
            "starts_at": _moment(evening, EVENING_STARTS),
            "ends_at": _moment(evening, EVENING_ENDS),
        }
        for evening in evenings
    ]


def performance_rows(program: dict[str, Any]) -> list[dict[str, Any]]:
    """Se anunță doar orele de început: un concert ține până la următorul moment din program.

    Momentele fără artist nu se publică, dar încheie concertul dinainte.
    """
    rows = []
    for evening in program["evenings"]:
        day = date.fromisoformat(evening["evening"])
        starts = [_moment(day, time.fromisoformat(slot["start"])) for slot in evening["slots"]]
        ends = [*starts[1:], _moment(day, EVENING_ENDS)]
        for slot, starts_at, ends_at in zip(evening["slots"], starts, ends, strict=True):
            if "artist_id" in slot:
                rows.append(
                    {
                        "id": f"{day}-{slot['artist_id']}",
                        "event_id": program["event_id"],
                        "evening": day,
                        "artist_id": slot["artist_id"],
                        "stage_zone_id": MAIN_STAGE_ZONE,
                        "stage_name": program["stage"],
                        "starts_at": starts_at,
                        "ends_at": ends_at,
                    }
                )
    return rows


def artist_rows(program: dict[str, Any]) -> list[dict[str, Any]]:
    names = {
        slot["artist_id"]: slot["artist"]
        for evening in program["evenings"]
        for slot in evening["slots"]
        if "artist_id" in slot
    }
    return [{"id": artist_id, "name": name} for artist_id, name in names.items()]


def zone_rows(event_id: str, demo_map: dict[str, Any]) -> list[dict[str, Any]]:
    """Perimetrul și zonele. Porțile, senzorii și aleile nu trec prin `/zones`."""
    optional = (
        "zone_type", "requires_ticket", "capacity", "area_m2", "stage_name", "monitor_circle",
    )  # fmt: skip
    return [
        {
            "id": feature["properties"]["id"],
            "event_id": event_id,
            "map_order": order,
            "kind": feature["properties"]["kind"],
            "name": feature["properties"]["name"],
            "geometry": func.ST_GeomFromGeoJSON(json.dumps(feature["geometry"])),
            **{name: feature["properties"].get(name) for name in optional},
        }
        for order, feature in enumerate(demo_map["features"])
        if feature["properties"]["kind"] in ("perimeter", "zone")
    ]


def sensor_rows(event_id: str, demo_map: dict[str, Any]) -> list[dict[str, Any]]:
    """Senzorii, cu zona și felul accesului luate de la poarta lor."""
    gates = {
        feature["properties"]["id"]: feature["properties"]
        for feature in demo_map["features"]
        if feature["properties"]["kind"] == "gate"
    }
    return [
        {
            "id": feature["properties"]["id"],
            "event_id": event_id,
            "map_order": order,
            "name": feature["properties"]["name"],
            "gate_id": feature["properties"]["gate_id"],
            "zone_id": gates[feature["properties"]["gate_id"]]["zone_id"],
            "access": gates[feature["properties"]["gate_id"]].get("access", "public"),
            "location": func.ST_GeomFromGeoJSON(json.dumps(feature["geometry"])),
            "virtual": feature["properties"]["virtual"],
        }
        for order, feature in enumerate(demo_map["features"])
        if feature["properties"]["kind"] == "sensor"
    ]


def _upsert(connection: Connection, table: type[Base], rows: list[dict[str, Any]]) -> None:
    statement = insert(table).values(rows)
    key = [column.name for column in table.__table__.primary_key]
    changes = {name: statement.excluded[name] for name in rows[0] if name not in key}
    connection.execute(statement.on_conflict_do_update(index_elements=key, set_=changes))


def seed(connection: Connection) -> dict[str, int]:
    program = json.loads((DATA / "beach-please-2025.json").read_text())
    demo_map = json.loads((DATA / "demo-map.geojson").read_text())
    event_id = program["event_id"]
    evenings = evening_rows(program)
    zones = zone_rows(event_id, demo_map)
    sensors = sensor_rows(event_id, demo_map)
    artists = artist_rows(program)
    performances = performance_rows(program)
    [perimeter] = [zone for zone in zones if zone["kind"] == "perimeter"]
    lon, lat = perimeter["monitor_circle"]["center"]

    _upsert(
        connection,
        Event,
        [
            {
                "id": event_id,
                "name": program["name"],
                "timezone": TIMEZONE.key,
                "starts_at": min(evening["starts_at"] for evening in evenings),
                "ends_at": max(evening["ends_at"] for evening in evenings),
                "venue_name": program["venue"],
                "venue_location": f"SRID=4326;POINT({lon} {lat})",
                "approach_thresholds_m": APPROACH_THRESHOLDS_M,
                "simulated": True,
            }
        ],
    )
    # Serile, zonele și concertele dispărute din fișiere dispar și de aici. O zonă cu evenimente de locație nu se poate
    # șterge: comanda se oprește fără să schimbe nimic, iar simularea trebuie întâi resetată.
    connection.execute(delete(Performance).where(Performance.event_id == event_id))
    connection.execute(
        delete(Evening).where(
            Evening.event_id == event_id,
            Evening.evening.not_in([evening["evening"] for evening in evenings]),
        )
    )
    connection.execute(
        delete(Sensor).where(
            Sensor.event_id == event_id, Sensor.id.not_in([sensor["id"] for sensor in sensors])
        )
    )
    connection.execute(
        delete(Zone).where(Zone.event_id == event_id, Zone.id.not_in([zone["id"] for zone in zones]))
    )
    _upsert(connection, Evening, evenings)
    _upsert(connection, Zone, zones)
    _upsert(connection, Sensor, sensors)
    _upsert(connection, Artist, artists)
    _upsert(connection, Performance, performances)
    tickets = [{"code": code, "event_id": event_id} for code in TICKET_CODES]
    connection.execute(insert(Ticket).values(tickets).on_conflict_do_nothing())
    return {
        "seri": len(evenings),
        "zone": len(zones),
        "senzori": len(sensors),
        "artiști": len(artists),
        "concerte": len(performances),
        "bilete": len(tickets),
    }


def main() -> None:
    engine = create_engine(config.DATABASE_URL)
    with engine.begin() as connection:
        counts = seed(connection)
    engine.dispose()
    print("Date demo încărcate:", ", ".join(f"{count} {name}" for name, count in counts.items()))


if __name__ == "__main__":
    main()
