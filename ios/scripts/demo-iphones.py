#!/usr/bin/env python3
"""Pornește câte o punte pentru fiecare iPhone legat la acest Mac (docs/09-simulator-harta-demo.md).

O singură comandă, fără argumente:

    ios/scripts/demo-iphones.py

Adresa serverului și tokenul se citesc din `ios/Config/Local.xcconfig`, același fișier cu care a
fost construită aplicația, deci telefonul și puntea vorbesc mereu cu același server. Fiecare iPhone
găsit primește un nume stabil („iPhone 1”, „iPhone 2”, …) și apare cu el pe harta din panou; îl
muți trăgându-l pe hartă. Un telefon legat mai târziu este prins singur. Ctrl+C oprește tot și
redă telefoanelor locația adevărată.

Are nevoie doar de Python 3.9+ și de Xcode.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parent / "Config" / "Local.xcconfig"
NAMES = Path.home() / ".festflow" / "iphones.json"
PANELS = {"https://api.andreinita.com": "https://festflow.andreinita.com/live"}
LOOK_EVERY = 5.0


def settings(text: str) -> dict[str, str]:
    """Valorile dintr-un `.xcconfig`. `http:/$()/gazda` este felul Xcode de a scrie `http://gazda`."""
    found = {}
    for line in text.splitlines():
        if line.lstrip().startswith("//"):
            continue
        match = re.match(r"\s*([A-Z_]+)\s*=\s*(.*?)\s*$", line)
        if match and match.group(2):
            found[match.group(1)] = match.group(2).replace("$()", "")
    return found


def server() -> tuple[str, str]:
    file = settings(CONFIG.read_text()) if CONFIG.exists() else {}
    base = os.environ.get("API_BASE_URL") or file.get("API_BASE_URL") or "http://127.0.0.1:8000"
    token = os.environ.get("API_TOKEN") or file.get("API_TOKEN") or ""
    return base.rstrip("/"), token


def connected(listing: dict) -> list[tuple[str, str]]:
    """iPhone-urile fizice la care Xcode poate ajunge acum: (udid, model), în ordinea udid-ului."""
    phones = []
    for device in listing.get("result", {}).get("devices", []):
        hardware = device.get("hardwareProperties", {})
        link = device.get("connectionProperties", {})
        if (
            hardware.get("reality") == "physical"
            and hardware.get("deviceType") == "iPhone"
            and link.get("pairingState") == "paired"
            and link.get("tunnelState") != "unavailable"
            and hardware.get("udid")
        ):
            phones.append((hardware["udid"], hardware.get("marketingName", "iPhone")))
    return sorted(phones)


def look() -> list[tuple[str, str]]:
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "devices.json"
        subprocess.run(
            ["xcrun", "devicectl", "list", "devices", "--json-output", str(file)],
            capture_output=True, timeout=60, check=False,
        )  # fmt: skip
        try:
            return connected(json.loads(file.read_text()))
        except (OSError, ValueError):
            return []


def name_for(udid: str, names: dict[str, str]) -> str:
    """Același telefon păstrează același nume de la o pornire la alta."""
    if udid not in names:
        taken = set(names.values())
        names[udid] = next(f"iPhone {n}" for n in range(1, 100) if f"iPhone {n}" not in taken)
        NAMES.parent.mkdir(parents=True, exist_ok=True)
        NAMES.write_text(json.dumps(names, indent=2))
    return names[udid]


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)
    base, token = server()
    if not token and not base.startswith("http://127.0.0.1"):
        sys.exit(f"Lipsește API_TOKEN pentru {base}: pune-l în {CONFIG} sau în mediu.")
    names: dict[str, str] = json.loads(NAMES.read_text()) if NAMES.exists() else {}
    bridges: dict[str, subprocess.Popen] = {}
    waiting: dict[str, float] = {}
    environment = {**os.environ, "API_TOKEN": token}
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    print(f"Server: {base}")
    print(f"Hartă:  {PANELS.get(base, 'panoul legat la acest server, pagina /live')}")
    print("Caut iPhone-uri legate la acest Mac. Ctrl+C oprește și le redă locația adevărată.\n")
    try:
        while True:
            now = time.monotonic()
            for udid, model in look():
                running = bridges.get(udid)
                if running and running.poll() is None:
                    continue
                if now < waiting.get(udid, 0):
                    continue
                label = name_for(udid, names)
                if running:
                    print(f"{label} ({model}): puntea s-a oprit; încerc din nou în 15 secunde.")
                    del bridges[udid]
                    waiting[udid] = now + 15
                    continue
                print(f"{label} ({model}): pornesc puntea.")
                bridges[udid] = subprocess.Popen(
                    [sys.executable, str(HERE / "iphone-bridge.py"), "--device", udid,
                     "--label", label, "--ticket", "--api", base],
                    env=environment,
                )  # fmt: skip
            if not bridges:
                print("Niciun iPhone găsit încă: leagă-l cu cablul, deblochează-l și acceptă „Trust”.", end="\r")
            time.sleep(LOOK_EVERY)
    except KeyboardInterrupt:
        return 0
    finally:
        for bridge in bridges.values():
            if bridge.poll() is None:
                bridge.send_signal(signal.SIGINT)
        for bridge in bridges.values():
            try:
                bridge.wait(timeout=30)
            except subprocess.TimeoutExpired:
                bridge.kill()


if __name__ == "__main__":
    sys.exit(main())
