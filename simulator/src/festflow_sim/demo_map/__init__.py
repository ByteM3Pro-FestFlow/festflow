"""The demo map: source in metres, validation, GeoJSON export, SVG preview, flat POI lists."""

from .geojson import dumps, from_geojson, to_geojson
from .model import (
    POI_CATEGORIES,
    Anchor,
    DemoMap,
    Gate,
    MapError,
    Node,
    PathEdge,
    Poi,
    Rules,
    Sensor,
    Zone,
    load_source,
)
from .pois import POI_COLUMNS, poi_rows, to_pois_csv, to_pois_json
from .preview import to_svg
from .projection import to_local, to_wgs84
from .validate import validate

__all__ = [
    "POI_CATEGORIES",
    "POI_COLUMNS",
    "Anchor",
    "DemoMap",
    "Gate",
    "MapError",
    "Node",
    "PathEdge",
    "Poi",
    "Rules",
    "Sensor",
    "Zone",
    "dumps",
    "from_geojson",
    "load_source",
    "poi_rows",
    "to_geojson",
    "to_local",
    "to_pois_csv",
    "to_pois_json",
    "to_svg",
    "to_wgs84",
    "validate",
]
