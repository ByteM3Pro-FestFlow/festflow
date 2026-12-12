"""Flat lists of the points of interest: `map/pois.json` and `map/pois.csv`.

Conveniences for a database seed, a list screen or a spreadsheet. The GeoJSON stays
the single source of geometry: `lat` and `lon` here are exactly the coordinates of
the matching `poi` feature, and `x_m`, `y_m` are the same point in the local frame.
"""

from __future__ import annotations

import csv
import io
import json

from .geojson import _position
from .model import DemoMap

# Column order of both files. Optional fields are left out of the JSON object when
# empty (as in the GeoJSON) and are an empty cell in the CSV.
POI_COLUMNS = (
    "id",
    "name",
    "category",
    "brand",
    "legend",
    "legend_section",
    "zone_id",
    "lat",
    "lon",
    "x_m",
    "y_m",
    "footprint_m",
)


def poi_rows(m: DemoMap) -> list[dict]:
    """One flat dict per point of interest, in the order of the source."""
    rows = []
    for poi in m.pois:
        lon, lat = _position(m.anchor, poi.position)
        row = {
            "id": poi.id,
            "name": poi.name,
            "category": poi.category,
            "brand": poi.brand,
            "legend": poi.legend,
            "legend_section": poi.legend_section,
            "zone_id": poi.zone_id,
            "lat": lat,
            "lon": lon,
            "x_m": round(float(poi.position[0]), 2),
            "y_m": round(float(poi.position[1]), 2),
            "footprint_m": None if poi.footprint_m is None else [float(v) for v in poi.footprint_m],
        }
        rows.append({k: v for k, v in row.items() if v is not None})
    return rows


def to_pois_json(m: DemoMap) -> str:
    """A JSON array, one point of interest per line so that diffs stay readable."""
    rows = [json.dumps(row, ensure_ascii=False, separators=(", ", ": ")) for row in poi_rows(m)]
    return "[\n" + ",\n".join(f"  {row}" for row in rows) + "\n]\n"


def to_pois_csv(m: DemoMap) -> str:
    """UTF-8 CSV with a header row. `footprint_m` is written as JSON, e.g. `[17.0, 30.0]`."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=POI_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in poi_rows(m):
        if "footprint_m" in row:
            row = {**row, "footprint_m": json.dumps(row["footprint_m"])}
        writer.writerow(row)
    return out.getvalue()
