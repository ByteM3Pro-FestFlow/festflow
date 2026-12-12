#!/usr/bin/env python3
"""Mută un iPhone acolo unde îl tragi pe harta din panou (docs/09-simulator-harta-demo.md).

Rulează pe Mac-ul la care este legat telefonul. Înregistrează telefonul ca marionetă, îi
urmărește ținta în API și îi schimbă locația la nivel de sistem, prin Xcode. Aplicația nu știe
că este mutată. La oprire (Ctrl+C), telefonul revine la locația lui adevărată.

    API_TOKEN=... ios/scripts/iphone-bridge.py --device <udid> --label "iPhone 1"

Are nevoie doar de Python 3.9+ și de Xcode; fără pachete de instalat.
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

EVENT_ID = "beach-please-2025"
BUNDLE_ID = "com.andreinita.festflow"
# Regulile din contract, pe ceasul evenimentului.
CONFIRM = timedelta(minutes=2)
POINT_EVERY = timedelta(minutes=1)
# La viteze mari un minut al serii trece într-o secundă; mai des de atât nu ajută pe nimeni.
POINT_EVERY_WALL = 2.0
ACCURACY_M = 8
# Semnalul la care aplicația arată notificarea de demo (ios/FestFlow/Location/DemoTrigger.swift).
DEMO_NOTIFICATION = "com.andreinita.festflow.demo.activare"


class Api:
    def __init__(self, base: str, token: str) -> None:
        self.base, self.token = base.rstrip("/"), token

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(
            self.base + path,
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            # Tunelul public respinge cu 403 clienții care se prezintă ca „Python-urllib”.
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "User-Agent": "festflow-bridge/1",
            },
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read() or b"{}")


class Phone:
    """Telefonul văzut prin uneltele Xcode: fizic, prin `devicectl`, sau din Simulator."""

    def __init__(self, udid: str, simulator: bool) -> None:
        self.udid, self.simulator = udid, simulator

    @staticmethod
    def _run(*command: str) -> str:
        result = subprocess.run(["xcrun", *command], capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout).strip() or "comanda Xcode a eșuat")
        return result.stdout

    def move(self, lat: float, lon: float) -> None:
        if self.simulator:
            self._run("simctl", "location", self.udid, "set", f"{lat},{lon}")
        else:
            self._run(
                "devicectl", "device", "simulate", "location", "coordinate",
                "--device", self.udid, "--latitude", str(lat), "--longitude", str(lon),
            )  # fmt: skip

    def notify(self, name: str) -> None:
        """Trimite aplicației o notificare Darwin, fără conținut."""
        if self.simulator:
            self._run("simctl", "spawn", self.udid, "notifyutil", "-p", name)
        else:
            self._run("devicectl", "device", "notification", "post", "--device", self.udid, "--name", name)

    def release(self) -> None:
        if self.simulator:
            self._run("simctl", "location", self.udid, "clear")
        else:
            self._run("devicectl", "device", "simulate", "location", "clear", "--device", self.udid)

    def app_device_id(self, bundle_id: str) -> str:
        """Identificatorul cu care aplicația instalată se prezintă la server."""
        preferences = f"Library/Preferences/{bundle_id}.plist"
        with tempfile.TemporaryDirectory() as folder:
            if self.simulator:
                container = self._run("simctl", "get_app_container", self.udid, bundle_id, "data")
                file = Path(container.strip()) / preferences
            else:
                file = Path(folder) / "preferences.plist"
                self._run(
                    "devicectl", "device", "copy", "from", "--device", self.udid,
                    "--domain-type", "appDataContainer", "--domain-identifier", bundle_id,
                    "--source", preferences, "--destination", str(file),
                )  # fmt: skip
            try:
                return str(uuid.UUID(plistlib.loads(file.read_bytes())["deviceID"])).lower()
            except (OSError, KeyError, ValueError) as error:
                raise RuntimeError(
                    "aplicația nu are încă un identificator: pornește-o o dată, cu API_TOKEN configurat"
                ) from error


class Zones:
    """În ce zonă cade un punct. Zonele nu se suprapun."""

    def __init__(self, collection: dict) -> None:
        self.perimeter_id = ""
        self.perimeter: list = []
        self.zones: list[tuple[str, str, list]] = []
        for feature in collection["features"]:
            properties, rings = feature["properties"], feature["geometry"]["coordinates"]
            if properties["kind"] == "perimeter":
                self.perimeter_id, self.perimeter = properties["id"], rings[0]
            else:
                self.zones.append((properties["id"], properties["name"], rings[0]))

    @staticmethod
    def _contains(ring: list, lat: float, lon: float) -> bool:
        inside = False
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                inside = not inside
        return inside

    def at(self, lat: float, lon: float) -> set[str]:
        """Perimetrul și zona în care se află punctul; gol în afara incintei."""
        if not self._contains(self.perimeter, lat, lon):
            return set()
        zone = [zone_id for zone_id, _, ring in self.zones if self._contains(ring, lat, lon)]
        return {self.perimeter_id, *zone[:1]}

    def name(self, places: set[str]) -> str:
        names = [name for zone_id, name, _ in self.zones if zone_id in places]
        return names[0] if names else "promenadă" if places else "în afara incintei"


class Tracker:
    """Evenimentele pe care le-ar trimite aplicația, până când o face singură (taskul 13).

    Aceleași reguli: intrarea se confirmă după 2 minute continue, cu ora primului punct;
    ieșirea, la al doilea punct din afară, cu ora celui dintâi.
    """

    def __init__(self, device_id: str, zones: Zones) -> None:
        self.device_id, self.zones = device_id, zones
        self.since: dict[str, datetime] = {}
        self.confirmed: set[str] = set()
        self.leaving: dict[str, datetime] = {}
        self.last_point: datetime | None = None
        self.last_place: tuple[float, float] | None = None
        self.last_wall = float("-inf")
        self.last_now: datetime | None = None

    def _event(self, kind: str, at: datetime, **details: object) -> dict:
        return {
            "id": str(uuid.uuid4()),
            "device_id": self.device_id,
            "type": kind,
            "occurred_at": at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "time_basis": "event",
            **details,
        }

    def observe(self, lat: float, lon: float, now: datetime, wall: float) -> list[dict]:
        """O poziție nouă, la ora `now` a serii și la secunda reală `wall`."""
        if self.last_now is not None and now < self.last_now:
            # Seara a fost dată înapoi: ce se știa ține de rularea dinainte.
            self.__init__(self.device_id, self.zones)
        self.last_now = now
        position = {"lat": lat, "lon": lon, "accuracy_m": ACCURACY_M}
        places = self.zones.at(lat, lon)
        perimeter = self.zones.perimeter_id
        events = []
        for place in self.confirmed & places:
            self.leaving.pop(place, None)
        # Zona se părăsește înaintea perimetrului.
        for place in sorted(self.confirmed - places, key=lambda place: place == perimeter):
            if place in self.leaving:
                self.confirmed.discard(place)
                first = self.leaving.pop(place)
                events.append(self._event("zone_exit", first, zone_id=place, position=position))
            else:
                self.leaving[place] = now
        self.since = {place: self.since.get(place, now) for place in places}
        for place in sorted(places - self.confirmed, key=lambda place: place != perimeter):
            if now - self.since[place] >= CONFIRM:
                self.confirmed.add(place)
                events.append(
                    self._event("zone_enter", self.since[place], zone_id=place, position=position)
                )
        moved = (lat, lon) != self.last_place
        due = self.last_point is None or (
            now - self.last_point >= POINT_EVERY and wall - self.last_wall >= POINT_EVERY_WALL
        )
        if perimeter in self.confirmed and perimeter in places and (moved or due):
            self.last_point, self.last_place, self.last_wall = now, (lat, lon), wall
            events.append(self._event("location", now, position=position))
        return events


class Bridge:
    def __init__(self, api: Api, phone: Phone | None, device_id: str, label: str, ticket: bool) -> None:
        self.api, self.phone, self.device_id = api, phone, device_id
        self.label, self.ticket = label, ticket
        self.sequence = 0
        self.target: tuple[float, float] | None = None
        # Ultimul `notify_sequence` văzut; None până la primul.
        self.notified: int | None = None
        self.zones = Zones(api.call("GET", f"/v1/events/{EVENT_ID}/zones"))
        self.tracker: Tracker | None = None
        self.unsent: list[dict] = []

    def register(self) -> None:
        """Telefonul devine marionetă. Favoriții aleși în aplicație rămân cum sunt."""
        favorites: list[str] = []
        try:
            path = f"/v1/devices/{self.device_id}/events/{EVENT_ID}/preferences"
            favorites = self.api.call("GET", path)["favorite_artist_ids"]
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
        device = {
            "device_id": self.device_id, "label": self.label, "puppet": True,
            "has_ticket": self.ticket, "favorite_artist_ids": favorites,
        }  # fmt: skip
        self.api.call("POST", "/v1/simulation/devices", {"event_id": EVENT_ID, "devices": [device]})

    def puppet(self) -> dict | None:
        puppets = self.api.call("GET", "/v1/simulation/puppets")["puppets"]
        return next((puppet for puppet in puppets if puppet["device_id"] == self.device_id), None)

    def follow(self) -> None:
        """O trecere: citește ținta și, dacă s-a schimbat, mută telefonul."""
        mine = self.puppet()
        if mine is None:
            # La fiecare pornire aplicația se declară telefon real; golirea serii îl șterge de tot.
            self.register()
            print(f"{self.label} este înregistrat ca marionetă.")
            mine = self.puppet()
            if mine is None:
                return
        if mine["sequence"] < self.sequence:
            # Ținta a dispărut, deci seara a fost golită: ce s-a întâmplat înainte nu mai contează.
            self.sequence, self.target = 0, None
            self.unsent.clear()
            if self.tracker:
                self.tracker = Tracker(self.device_id, self.zones)
        if mine["sequence"] != self.sequence and "target" in mine:
            place = mine["target"]["lat"], mine["target"]["lon"]
            if self.phone:
                self.phone.move(*place)
            self.target, self.sequence = place, mine["sequence"]
            print(f"{self.label} → {self.zones.name(self.zones.at(*place))} ({place[0]:.5f}, {place[1]:.5f})")
        self.notify(mine)

    def notify(self, mine: dict) -> None:
        """Butonul de notificare din panou: de câte ori crește `notify_sequence`, un singur semnal pe telefon.

        Prima valoare văzută se ține doar minte, ca o apăsare veche să nu sune la pornirea punții. Un server
        mai vechi nu trimite câmpul, iar golirea serii îl duce înapoi la 0.
        """
        count = mine.get("notify_sequence")
        if not isinstance(count, int) or isinstance(count, bool):
            return
        if self.notified is not None and count > self.notified:
            if self.phone:
                self.phone.notify(DEMO_NOTIFICATION)
            print(f"{self.label}: am cerut aplicației notificarea de demo.")
        self.notified = count

    def report(self) -> None:
        if self.tracker is None or self.target is None:
            return
        clock = self.api.call("GET", "/v1/clock")
        now = datetime.strptime(clock["now"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        # La o eroare de rețea evenimentele așteaptă, ca în coada aplicației.
        self.unsent += self.tracker.observe(*self.target, now, time.monotonic())
        if self.unsent:
            batch = self.unsent[:1000]
            self.api.call("POST", "/v1/location-events", {"events": batch})
            del self.unsent[: len(batch)]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--device", metavar="UDID", help="iPhone fizic; vezi `xcrun devicectl list devices`")
    target.add_argument("--simulator", metavar="UDID", help="iPhone din Simulator; merge și `booted`")
    target.add_argument("--no-phone", action="store_true", help="fără telefon, doar urmărește ținta")
    parser.add_argument("--label", default="iPhone 1", help="numele din panou (implicit: iPhone 1)")
    parser.add_argument("--ticket", action="store_true", help="primește bilet, dacă nu are deja unul")
    parser.add_argument("--bundle-id", default=BUNDLE_ID)
    parser.add_argument("--device-id", help="identificatorul din aplicație; implicit se citește de pe telefon")
    parser.add_argument("--api", default=os.environ.get("API_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument(
        "--send-events",
        action="store_true",
        help="trimite evenimentele în locul aplicației, cât timp aceasta nu le trimite singură",
    )
    return parser.parse_args()


def main() -> int:
    options = arguments()
    sys.stdout.reconfigure(line_buffering=True)
    udid = options.device or options.simulator
    phone = Phone(udid, simulator=bool(options.simulator)) if udid else None
    if options.device_id:
        device_id = str(uuid.UUID(options.device_id))
    elif phone:
        device_id = phone.app_device_id(options.bundle_id)
    else:
        sys.exit("--no-phone are nevoie și de --device-id.")
    api = Api(options.api, os.environ.get("API_TOKEN", ""))
    bridge = Bridge(api, phone, device_id, options.label, options.ticket)
    if options.send_events:
        bridge.tracker = Tracker(device_id, bridge.zones)
    # Și oprită din afară, puntea redă telefonului locația adevărată.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    print(f"Urmăresc ținta lui {options.label}. Trage-l pe harta din panou; Ctrl+C oprește.")
    try:
        while True:
            try:
                bridge.follow()
                bridge.report()
                time.sleep(0.5)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                # Rețeaua sau cablul pot cădea; ținta se recitește la trecerea următoare.
                print(f"Încerc din nou: {error}", file=sys.stderr)
                time.sleep(2)
    except KeyboardInterrupt:
        return 0
    finally:
        if phone:
            print("Redau telefonului locația lui adevărată.")
            phone.release()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, urllib.error.URLError) as error:
        sys.exit(f"Nu pot porni: {error}")
