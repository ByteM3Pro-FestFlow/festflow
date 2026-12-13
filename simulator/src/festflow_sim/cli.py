"""Command line: `festflow-sim map build|check`, `festflow-sim run`, `festflow-sim golden`
and `festflow-sim score`.

`map build` writes, next to the source: demo-map.geojson, demo-map.svg, pois.json, pois.csv.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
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
    if args.operations and not args.publish:
        print("error: --operations needs --publish", file=sys.stderr)
        return 2
    # From the environment too, for Docker; without --publish there is nothing to send to.
    operations = args.operations or os.environ.get("FESTFLOW_OPERATIONS", "") == "1"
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
        operations=operations,
    )
    return run(args.host, args.port, args.scenario, publisher, speed=args.speed, start=args.start)


def _until_t(text: str) -> float:
    """`HH:MM`, local time, within the run (after 17:00, at most 06:30)."""
    from .engine.scenario import END_T, local_to_t

    hours, sep, minutes = text.partition(":")
    if not (sep and hours.isdigit() and minutes.isdigit() and len(minutes) == 2):
        raise ValueError(f"--until {text}: ora se scrie HH:MM, de exemplu 21:00")
    if int(hours) > 23 or int(minutes) > 59:
        raise ValueError(f"--until {text}: oră inexistentă")
    t = local_to_t(text)
    if not 0 < t <= END_T:
        raise ValueError(f"--until {text}: rularea ține de la 17:00 la 06:30")
    return t


def _overrides(args) -> dict:
    from .engine import settings

    overrides: dict = {"dispatcher": args.dispatcher == "on"}
    for item in args.set:
        key, sep, raw = item.partition("=")
        if not sep:
            raise ValueError(f"--set {item}: se scrie cheie=valoare")
        if key == "dispatcher":
            raise ValueError("dispecerul se alege cu --dispatcher on|off")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            value = raw
        overrides[key] = settings.coerce(key, value)
    return overrides


def _out_problem(path: Path) -> str | None:
    """Why the score could not be written to `path`, checked before the evening runs."""
    parent = path.parent
    if path.is_dir():
        return f"--out {path}: este un director"
    if not parent.is_dir():
        return f"--out {path}: directorul {parent} nu există"
    if path.exists() and not os.access(path, os.W_OK):
        return f"--out {path}: fișierul nu se poate scrie"
    if not path.exists() and not os.access(parent, os.W_OK):
        return f"--out {path}: în directorul {parent} nu se poate scrie"
    return None


def _check_baselines(args) -> int:
    from . import score

    given = [
        name
        for name, value in (
            ("--scenario", args.scenario),
            ("--dispatcher", args.dispatcher),
            ("--set", args.set),
            ("--until", args.until),
            ("--out", args.out),
            ("--write-baseline", args.write_baseline),
        )
        if value
    ]
    if given:
        print(f"eroare: --check-baselines nu se combină cu {', '.join(given)}", file=sys.stderr)
        return 2
    checked = sorted(p.name for p in score.BASELINE_DIR.glob("*.json"))
    if not checked:
        print(f"eroare: niciun reper de verificat în {score.BASELINE_DIR}", file=sys.stderr)
        return 1
    started = time.perf_counter()
    differing = score.check_baselines()
    for name, keys in differing.items():
        print(f"diferă: {name}: {', '.join(keys)}", file=sys.stderr)
    if not differing:
        print(f"repere ok: {', '.join(checked)}")
    print(f"{len(checked)} repere în {time.perf_counter() - started:.1f} s", file=sys.stderr)
    return 1 if differing else 0


def _score(args) -> int:
    from . import score

    if args.check_baselines:
        return _check_baselines(args)
    if args.scenario is None or args.dispatcher is None:
        print("eroare: sunt necesare --scenario și --dispatcher on|off", file=sys.stderr)
        return 2
    if args.write_baseline and (args.set or args.until):
        print("eroare: un reper este scenariul așa cum e scris, toată seara", file=sys.stderr)
        return 2
    try:
        overrides = _overrides(args)
        until = _until_t(args.until) if args.until else None
        from .engine import load_scenario

        load_scenario(args.scenario)
    except ValueError as error:
        print(f"eroare: {error}", file=sys.stderr)
        return 2
    problem = _out_problem(args.out) if args.out else None
    if problem:
        print(f"eroare: {problem}", file=sys.stderr)
        return 2
    started = time.perf_counter()
    engine, samples = score.run_evening(args.scenario, overrides, until_t=until)
    result = score.score(engine, samples)
    text = score.dumps(result)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    print(
        f"scor {args.scenario}, dispecer {args.dispatcher}, până la {engine.local()}: "
        f"{time.perf_counter() - started:.1f} s (date simulate)",
        file=sys.stderr,
    )
    for failure in result["consistency"]["failed"]:
        print(
            f"verificare picată la t={failure['t']:g}: {failure['id']}: {failure['detail']}",
            file=sys.stderr,
        )
    for refused in result["refused"]:
        print(f"comandă refuzată la t={refused['t']:g}: {refused['message']}", file=sys.stderr)
    if args.write_baseline:
        path = score.baseline_path(args.scenario, overrides["dispatcher"])
        if not result["consistency"]["ok"] or result["refused"]:
            print(
                f"eroare: reperul {path.name} nu s-a scris: rularea are verificări picate "
                "sau comenzi refuzate",
                file=sys.stderr,
            )
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"am scris {path}", file=sys.stderr)
    return 0 if result["consistency"]["ok"] else 1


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
        "--operations",
        action="store_true",
        help="with --publish: also send the operations picture (staff per post, gates, "
        "incidents, stands, the score) to PUT /v1/simulation/operations, and apply the "
        "backend's commands from GET /v1/simulation/commands; FESTFLOW_OPERATIONS=1 does "
        "the same",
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

    score_parser = commands.add_parser(
        "score", help="run one evening headless, without the server, and write its score as JSON"
    )
    score_parser.add_argument("--scenario", help="required, except with --check-baselines")
    score_parser.add_argument("--dispatcher", choices=("on", "off"))
    score_parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="another setting for this run, e.g. --set queue_demand=1.5",
    )
    score_parser.add_argument("--until", metavar="HH:MM", help="stop at this local time")
    score_parser.add_argument("--out", type=Path, help="write the JSON here, not to stdout")
    score_parser.add_argument(
        "--write-baseline",
        action="store_true",
        help="also store it as baselines/<scenario>.<on|off>.json",
    )
    score_parser.add_argument(
        "--check-baselines",
        action="store_true",
        help="re-run every stored baseline and fail if one differs",
    )

    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args)
    if args.command == "score":
        return _score(args)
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
