"""Command line: `festflow-sim map build|check`, `festflow-sim run` and `festflow-sim golden`.

`map build` writes, next to the source: demo-map.geojson, demo-map.svg, pois.json, pois.csv.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .cli_paths import MAP_DIR, SOURCE_NAME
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


def _golden(check: bool) -> int:
    # Imported here, like the engine for `run`: the map commands need neither.
    from . import golden

    if check:
        stale = golden.stale()
        for path in stale:
            print(f"out of date: {path} (run `festflow-sim golden`)", file=sys.stderr)
        if not stale:
            print("golden ok: the stream and the expected figures are up to date")
        return 1 if stale else 0
    for path in golden.write():
        print(f"wrote {path}")
    return 0


def _run(args) -> int:
    # Imported here so that the map commands work without the server's dependencies.
    from .engine import load_lineup
    from .publisher import Publisher
    from .server import run

    url = os.environ.get("FESTFLOW_API_URL", "http://127.0.0.1:8000") if args.publish else ""
    token = os.environ.get("FESTFLOW_API_TOKEN", "")
    if args.publish and not token:
        print("error: --publish needs FESTFLOW_API_TOKEN", file=sys.stderr)
        return 2
    if args.speed is not None and not 0.1 <= args.speed <= 3600:
        print("error: --speed must be between 0.1 and 3600", file=sys.stderr)
        return 2
    publisher = Publisher(
        url,
        token,
        load_lineup().event_id,
        args.events_out,
        reset_remote=args.reset_api,
        wait_for_start=args.wait_for_start,
    )
    return run(args.host, args.port, args.scenario, publisher, speed=args.speed, start=args.start)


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

    run_parser = commands.add_parser("run", help="start the simulation and its control room")
    run_parser.add_argument("--host", default="127.0.0.1")
    run_parser.add_argument("--port", type=int, default=8765)
    run_parser.add_argument("--scenario", default="seara-demo")
    run_parser.add_argument(
        "--publish",
        action="store_true",
        help="send events to the API at FESTFLOW_API_URL, with the token in FESTFLOW_API_TOKEN",
    )
    run_parser.add_argument(
        "--reset-api",
        action="store_true",
        help="with --publish: ask the API to empty the evening whenever a run (re)starts; "
        "this deletes the simulated data of everyone using that API",
    )
    run_parser.add_argument(
        "--wait-for-start",
        action="store_true",
        help="with --publish: leave the API untouched until the first start, step or restart "
        "command, so that restarting this process alone never empties the evening",
    )
    run_parser.add_argument(
        "--events-out",
        type=Path,
        help="also append every phone, sensor reading and event sent to this JSON Lines file",
    )

    golden_parser = commands.add_parser(
        "golden",
        help="write the golden evening as a stream to replay on the API, with its expected figures",
    )
    golden_parser.add_argument(
        "--check", action="store_true", help="only verify that the files are up to date"
    )
    run_parser.add_argument(
        "--start",
        action="store_true",
        help="start the evening at once, without a click in the control room",
    )
    run_parser.add_argument(
        "--speed",
        type=float,
        help="starting speed, 0.1–3600 (default 72); the scenario's [[clock]] lines change it "
        "later at their simulated hour",
    )

    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args)
    if args.command == "golden":
        return _golden(args.check)
    try:
        if args.map_command == "build":
            return _map_build(args.source)
        return _map_check(args.source)
    except MapError as error:
        print(f"map error:\n{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
