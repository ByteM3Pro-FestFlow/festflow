"""Where the shared map lives. Kept apart from `cli.py` so the server can import it."""

from __future__ import annotations

import os
from pathlib import Path

# The shared map lives in `map/` at the root of the repo, outside the simulator, so
# that every component can read it. FESTFLOW_MAP_DIR points elsewhere, e.g. in Docker.
MAP_DIR = Path(os.environ.get("FESTFLOW_MAP_DIR") or Path(__file__).resolve().parents[3] / "map")
SOURCE_NAME = 'demo-map.toml'
