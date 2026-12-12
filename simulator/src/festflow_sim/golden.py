"""The golden evening as a stream that can be replayed on the backend, with the figures
expected from it.

`festflow-sim golden` runs the fixed scenario and writes, in `tests/golden/`:

- `seara-mica-stream.jsonl.xz`: what the evening sends to the API, one JSON object per line, in
  the format of `--events-out` and in the order the publisher sends it: `{"device": …}` lines
  (`POST /v1/simulation/devices`), then `{"reading": …}` lines (`POST /v1/sensor-readings`),
  then the bare location events (`POST /v1/location-events`), one delivery every 30 simulated
  seconds. Compressed with xz, because the evening has some 60,000 events.
- `seara-mica-expected.json`: the figures computed from that stream alone by `expected.py`.

The same seed gives the same stream, byte for byte: everything runs on simulated time.
"""

from __future__ import annotations

import json
import lzma
import tempfile
from pathlib import Path

from .cli_paths import MAP_DIR, SOURCE_NAME
from .demo_map import load_source
from .engine import Engine, World, load_lineup, load_scenario
from .engine.scenario import LINEUP_PATH, SIM_DIR
from .expected import compute
from .publisher import Publisher

SCENARIO = "seara-mica"
GOLDEN_DIR = SIM_DIR / "tests" / "golden"
STREAM_NAME = f"{SCENARIO}-stream.jsonl.xz"
EXPECTED_NAME = f"{SCENARIO}-expected.json"
DELIVERY_S = 30.0  # simulated seconds between two deliveries, as the server's engine slices
GEOJSON = MAP_DIR / "demo-map.geojson"


def stream(scenario: str = SCENARIO) -> tuple[str, int]:
    """The whole evening as it is sent, and the seed it was run with."""
    engine = Engine(
        World(load_source(MAP_DIR / SOURCE_NAME)),
        load_lineup(),
        load_scenario(scenario),
        emit=True,
    )
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "stream.jsonl"
        publisher = Publisher(events_out=path)
        try:
            while engine.t < engine.end_t:
                engine.run_until(min(engine.end_t, engine.t + DELIVERY_S))
                publisher.offer(
                    engine.device_manifest(engine.new_devices),
                    engine.outbox,
                    engine.readings_outbox,
                )
                engine.new_devices, engine.outbox, engine.readings_outbox = [], [], []
                engine.queue_readings_outbox = []  # not part of the golden stream
        finally:
            publisher.close()
        return path.read_text(encoding="utf-8"), int(engine.s["seed"])


def expected_text(text: str, seed: int, scenario: str = SCENARIO) -> str:
    figures = {"scenario": scenario, "seed": seed, "stream_file": STREAM_NAME}
    figures.update(compute(text, GEOJSON, LINEUP_PATH))
    return json.dumps(figures, indent=2, ensure_ascii=False) + "\n"


def outputs(directory: Path = GOLDEN_DIR) -> tuple[str, dict[Path, str]]:
    """The stream and the expected figures, with the paths they belong at."""
    text, seed = stream()
    return text, {directory / EXPECTED_NAME: expected_text(text, seed)}


def write(directory: Path = GOLDEN_DIR) -> list[Path]:
    text, others = outputs(directory)
    path = directory / STREAM_NAME
    # No timestamp and no file name in xz: the same text gives the same bytes.
    path.write_bytes(lzma.compress(text.encode("utf-8"), preset=9 | lzma.PRESET_EXTREME))
    for other, content in others.items():
        other.write_text(content, encoding="utf-8")
    return [path, *others]


def stale(directory: Path = GOLDEN_DIR) -> list[Path]:
    """The files that no longer match what the engine produces now."""
    text, others = outputs(directory)
    path = directory / STREAM_NAME
    out = []
    if not path.exists() or lzma.decompress(path.read_bytes()) != text.encode("utf-8"):
        out.append(path)
    for other, content in others.items():
        if not other.exists() or other.read_text(encoding="utf-8") != content:
            out.append(other)
    return out
