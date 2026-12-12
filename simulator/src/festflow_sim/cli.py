"""Command line: `festflow-sim map build` and `festflow-sim map check`.

`build` writes, next to the source: demo-map.geojson, demo-map.svg, pois.json, pois.csv.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .demo_map import (
    MapError,
    dumps,
    load_source,
    to_geojson,
    to_pois_csv,
    to_pois_json,
    to_svg,
    validate,
)

# The shared map lives in `map/` at the root of the repo, outside the simulator, so
# that every component can read it. FESTFLOW_MAP_DIR points elsewhere, e.g. in Docker.
MAP_DIR = Path(os.environ.get("FESTFLOW_MAP_DIR") or Path(__file__).resolve().parents[3] / "map")
SOURCE_NAME = "demo-map.toml"


def _outputs(source: Path) -> dict[Path, str]:
    """Generated files and their expected content. Raises MapError if the map breaks a rule."""
    if source.suffix != ".toml":
        raise MapError(f"{source}: the map source must be a .toml file")
    demo_map = load_source(source)
    problems = validate(demo_map)
    if problems:
        raise MapError("\n".join(f"  - {p}" for p in problems))
    return {
        source.with_suffix(".geojson"): dumps(to_geojson(demo_map)),
        source.with_suffix(".svg"): to_svg(demo_map),
        # Flat lists of the points of interest, derived from the same map.
        source.with_name("pois.json"): to_pois_json(demo_map),
        source.with_name("pois.csv"): to_pois_csv(demo_map),
    }


def _map_build(source: Path) -> int:
    for path, content in _outputs(source).items():
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path}")
    return 0


def _map_check(source: Path) -> int:
    stale = [
        path
        for path, content in _outputs(source).items()
        if not path.exists() or path.read_text(encoding="utf-8") != content
    ]
    for path in stale:
        print(f"out of date: {path} (run `festflow-sim map build`)", file=sys.stderr)
    if not stale:
        print("map ok: rules respected, generated files up to date")
    return 1 if stale else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="festflow-sim")
    commands = parser.add_subparsers(dest="command", required=True)
    map_parser = commands.add_parser("map", help="the demo map")
    map_commands = map_parser.add_subparsers(dest="map_command", required=True)
    for name, help_text in (
        ("build", "validate the source and regenerate the GeoJSON, the SVG and the POI lists"),
        ("check", "validate the source and verify the generated files are up to date"),
    ):
        sub = map_commands.add_parser(name, help=help_text)
        sub.add_argument("--source", type=Path, default=MAP_DIR / SOURCE_NAME)

    args = parser.parse_args(argv)
    try:
        if args.map_command == "build":
            return _map_build(args.source)
        return _map_check(args.source)
    except MapError as error:
        print(f"map error:\n{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
