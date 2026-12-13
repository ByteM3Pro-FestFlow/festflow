"""Trimite trecerile de la poartă la API-ul FestFlow (`POST /v1/sensor-readings`).

Formatul și regulile sunt în contracts/: o citire cel puțin la 20 de secunde,
chiar și cu zero treceri, dar nimic când senzorul nu mai răspunde. Citirile
stau în coadă până când serverul le confirmă, și nu pleacă până când ceasul
Pi-ului nu e sigur (vezi Clock). Cele care așteaptă mai mult de câteva secunde
se scriu și pe disc, ca o repornire fără rețea să nu le piardă (vezi `save`).
"""
from __future__ import annotations

import email.utils
import http.client
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter, deque
from pathlib import Path

from drivers import log

WINDOW_S = 5          # trecerile se adună pe ferestre de atâtea secunde
HEARTBEAT_S = 14      # sub limita de 20 s din contract, cu tot cu fereastra de 5 s
BATCH_MAX = 1000
CLOCK_RETRY_S = 5     # cât timp ceasul nu e sigur, îl reverificăm des
CLOCK_RECHECK_S = 60  # după aceea, rar
USER_AGENT = "festflow-sensor/1"
BODY_MAX = 256 * 1024  # un IngestResult cu BATCH_MAX citiri respinse are ~100 KiB; mai mult nu e de la API
REASON_MAX = 40        # textul venit de la server intră limitat în eroare
REASONS_SHOWN = 5
ERROR_MAX = 200
CRASH_RELOG_S = 300    # aceeași cădere din buclă se scrie din nou în jurnal cel mult o dată la atâtea secunde
BODY_DEADLINE_S = 10   # tot răspunsul are atâtea secunde; pe lângă cele 5 s ale fiecărei citiri din rețea
QUEUE_MAX = 5000       # citiri ținute cât nu e rețea; peste atât, cele mai vechi se pierd și se numără
SAVE_AFTER_S = 10      # o citire netrimisă atâta timp ajunge pe disc; cu rețea, pe card nu se scrie nimic


def boot_id() -> str:
    """Același cât Pi-ul nu repornește: ceasul monoton continuă, deci momentele din coadă rămân bune."""
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def ingest_result(body: bytes, ids: list) -> dict | None:
    """Răspunsul 200 ca IngestResult pentru lotul cu aceste id-uri, sau None dacă nu e unul.

    Un rezultat care nu socotește exact citirile trimise (număr greșit, id străin sau
    repetat) nu e o confirmare: nu știm ce s-a scris, deci lotul rămâne.
    """
    if len(body) > BODY_MAX:
        return None
    try:
        result = json.loads(body)
    except (ValueError, RecursionError):     # nici JSON, nici UTF-8, sau imbricat fără capăt
        return None
    if not isinstance(result, dict):
        return None
    if not all(type(result.get(k)) is int and result[k] >= 0 for k in ("accepted", "duplicates")):
        return None
    rejected = result.get("rejected")
    if not isinstance(rejected, list) or not all(
            isinstance(r, dict) and isinstance(r.get("id"), str) and isinstance(r.get("reason"), str) and r["reason"]
            for r in rejected):
        return None
    refused = [r["id"] for r in rejected]
    if (result["accepted"] + result["duplicates"] + len(refused) != len(ids)
            or len(set(refused)) != len(refused) or not set(refused) <= set(ids)):
        return None
    return result


def clean(text: str) -> str:
    """Un text venit din afară, fără caractere netipăribile: rândurile noi, secvențele de
    terminal și caracterele stricate (jumătăți de pereche Unicode) devin `?`."""
    return "".join(c if c.isprintable() else "?" for c in text)


def short(e: Exception) -> str:
    """Un text scurt despre o excepție neprevăzută."""
    return clean(str(e) or type(e).__name__)[:ERROR_MAX]


def read_body(response, now=time.monotonic) -> bytes:
    """Corpul răspunsului, cel mult BODY_MAX + 1 octeți, citit în cel mult BODY_DEADLINE_S.

    Fiecare citire din rețea are limita ei de timp, dar un server care trimite câte un octet
    ar ține altfel trimiterea blocată oricât.
    """
    deadline, parts, size = now() + BODY_DEADLINE_S, [], 0
    while size <= BODY_MAX:
        if now() > deadline:
            raise TimeoutError("răspunsul serverului vine prea încet")
        part = response.read1(min(65536, BODY_MAX + 1 - size))
        if not part:
            break
        parts.append(part)
        size += len(part)
    return b"".join(parts)


def ntp_synced() -> bool:
    """Ceasul sistemului e sincronizat prin NTP? Fără timedatectl (un laptop), îl credem."""
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return True
    return out.stdout.strip() == "yes"


class Clock:
    """Ora reală pentru `measured_at`.

    Raspberry Pi 4 nu are ceas cu baterie: pornit fără internet, ține ora de la
    ultima oprire (fake-hwclock), iar trecerile ar cădea în altă fereastră pe
    panou. Ora e sigură când NTP a sincronizat ceasul sau când știm diferența
    față de ora serverului, din antetul Date de la /health (pentru rețelele
    care blochează NTP). Până atunci, `correction()` dă None și nu se trimite nimic.
    """

    def __init__(self, server_time, synced=ntp_synced, wall=time.time, mono=time.monotonic):
        self.server_time = server_time   # funcție: ora serverului, în secunde, sau None
        self.synced = synced
        self.wall = wall
        self.mono = mono
        self.offset: float | None = None  # secunde de adunat la ceasul local
        self.source = ""                  # "ntp", "server" sau "" cât timp nu știm
        self.checked = -1e9

    def correction(self) -> float | None:
        now = self.mono()
        if now - self.checked < (CLOCK_RETRY_S if self.offset is None else CLOCK_RECHECK_S):
            return self.offset
        self.checked = now
        if self.synced():
            self.offset, self.source = 0.0, "ntp"
        else:
            server = self.server_time()
            if server is not None:
                self.offset, self.source = server - self.wall(), "server"
        return self.offset


class Uplink:
    def __init__(self, url: str, token: str, sensor_id: str, virtual: bool, healthy,
                 clock=time.monotonic, wall=time.time, clock_synced=ntp_synced,
                 store: Path | None = None, boot: str | None = None):
        self.base = url.rstrip("/")
        self.url = self.base + "/v1/sensor-readings"
        self.token = token
        self.sensor_id = sensor_id
        self.virtual = virtual
        self.healthy = healthy           # funcție: senzorul chiar numără acum?
        self.now = clock
        self.wall = wall
        self.lock = threading.Lock()
        self.counts = {"in": 0, "out": 0, "unknown": 0}
        self.queue: deque = deque()
        self.lost = 0                    # citiri care nu vor mai ajunge la server: coadă plină sau moment necunoscut
        self.store = store               # fișierul cozii; None = doar în memorie
        self.boot = boot_id() if boot is None else boot
        self.saved: list = []            # id-urile scrise ultima dată pe disc
        self.window_start = clock()
        self.last_reading = -1e9
        self.ok = None                   # None = încă nimic trimis
        self.error = ""
        self.sent = 0
        self.clock = Clock(self._server_time, clock_synced, wall, clock)
        self.sleep = time.sleep
        self.load()

    # ---- coada pe disc ----
    def load(self) -> None:
        """Reia citirile rămase de la rularea dinainte. După o repornire a Pi-ului rămân doar cele
        al căror moment era deja știut; restul nu mai pot fi așezate în timp și se numără ca pierdute."""
        if not self.store:
            return
        try:
            data = json.loads(self.store.read_text())
            same_boot = bool(self.boot) and data.get("boot") == self.boot
            kept = []
            for r in data["readings"]:
                at = r.pop("at", None)
                if not (isinstance(r.get("id"), str) and r.get("sensor_id") == self.sensor_id):
                    continue
                if same_boot and isinstance(r.get("_mono"), (int, float)):
                    kept.append(r)
                elif isinstance(at, (int, float)):
                    r.pop("_mono", None)
                    kept.append({**r, "_at": at})
                else:
                    self.lost += 1
        except FileNotFoundError:
            return
        except Exception as e:                   # un fișier stricat nu oprește numărătoarea
            log(f"Coada de pe disc nu a putut fi citită ({short(e)}); se pornește cu una goală.")
            return
        self.queue.extend(kept[-QUEUE_MAX:])
        self.saved = [r["id"] for r in self.queue]
        if kept or self.lost:
            log(f"Coada de pe disc: {len(kept)} citiri reluate, {self.lost} fără moment cunoscut, pierdute.")

    def save(self) -> None:
        """Scrie pe disc citirile care așteaptă de mai mult de `SAVE_AFTER_S`; golește fișierul când au plecat."""
        if not self.store:
            return
        with self.lock:
            now, wall, offset = self.now(), self.wall(), self.clock.offset
            waiting = list(self.queue)
            if not any("_at" in r or now - r["_mono"] >= SAVE_AFTER_S for r in waiting):
                waiting = []
            ids = [r["id"] for r in waiting]
            if ids == self.saved:
                return
            readings = []
            for r in waiting:                    # `at`: momentul real, dacă ceasul e sigur acum
                at = r.get("_at", None if offset is None else wall + offset - (now - r.get("_mono", now)))
                readings.append({**{k: v for k, v in r.items() if k != "_at"}, "at": at})
        try:
            tmp = self.store.with_name(self.store.name + ".tmp")
            tmp.write_text(json.dumps({"boot": self.boot, "readings": readings}))
            os.replace(tmp, self.store)
            self.saved = ids
        except OSError as e:
            self._result(self.ok is True, f"coada nu se poate scrie pe disc: {short(e)}")

    def _push(self, reading: dict) -> None:
        """Cu `self.lock` ținut. Peste `QUEUE_MAX`, cea mai veche citire se pierde și se numără."""
        self.queue.append(reading)
        while len(self.queue) > QUEUE_MAX:
            self.queue.popleft()
            self.lost += 1

    def record(self, direction: str) -> None:
        with self.lock:
            self.counts[direction] += 1

    def _reading(self, direction, count, window):
        # Ora se scrie abia la trimitere, din momentul pe ceasul monoton (`_mono`),
        # ca să fie corectă și pentru citirile făcute înainte de sincronizarea ceasului.
        return {
            "_mono": self.now(),
            "id": str(uuid.uuid4()),
            "sensor_id": self.sensor_id,
            "time_basis": "wall",
            "window_seconds": max(1, round(window)),
            "count": count,
            "direction": direction,
            "virtual": self.virtual,
        }

    def flush(self) -> None:
        """Închide fereastra curentă și pune citirile în coadă."""
        healthy = self.healthy()
        with self.lock:
            now = self.now()
            window = now - self.window_start
            passed = {d: n for d, n in self.counts.items() if n}
            if passed:
                for direction, n in passed.items():
                    self._push(self._reading(direction, n, window))
                self.counts = dict.fromkeys(self.counts, 0)
                self.last_reading = self.window_start = now
            elif not healthy:
                self.window_start = now          # un senzor mort nu raportează zerouri
            elif now - self.last_reading >= HEARTBEAT_S:
                self._push(self._reading("unknown", 0, window))
                self.last_reading = self.window_start = now

    def _server_time(self) -> float | None:
        """Ora serverului, din antetul Date de la /health; None dacă nu răspunde."""
        request = urllib.request.Request(self.base + "/health", headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                date = response.headers.get("Date")
        except urllib.error.HTTPError as e:
            date = e.headers.get("Date")
        except OSError:
            return None
        try:
            return email.utils.parsedate_to_datetime(date).timestamp() + 0.5   # Date are secunde întregi
        except (TypeError, ValueError):
            return None

    def _wire(self, reading: dict, offset: float, mono: float, wall: float) -> dict:
        # `_at`: citire reluată de pe disc după o repornire, cu momentul ei real deja știut.
        at = reading["_at"] if "_at" in reading else wall + offset - (mono - reading["_mono"])
        out = {k: v for k, v in reading.items() if k not in ("_mono", "_at")}
        out["measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))
        return out

    def send(self) -> None:
        with self.lock:
            batch = list(self.queue)[:BATCH_MAX]
        if not batch:
            return
        try:
            offset = self.clock.correction()
        except Exception as e:                   # nici aici nu iese o excepție din send()
            self._result(False, short(e))
            return
        if offset is None:
            self._result(False, "ceasul Pi-ului nu e sincronizat")
            return
        done, error, stored = False, "", len(batch)
        try:
            mono, wall = self.now(), self.wall()
            readings = [self._wire(r, offset, mono, wall) for r in batch]
            request = urllib.request.Request(
                self.url, data=json.dumps({"readings": readings}).encode(), method="POST",
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.token}",
                         "User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=5) as response:
                if response.status != 200:       # 201, 204: nu e răspunsul din contract; lotul rămâne
                    error = f"HTTP {response.status}"
                else:
                    result = ingest_result(read_body(response), [r["id"] for r in batch])
                    if result is None:           # alt răspuns (pagina unui portal Wi-Fi): lotul rămâne
                        error = "răspuns neașteptat de la server"
                    else:                        # lotul e închis, și citirile respinse nu se retrimit
                        done, stored = True, result["accepted"] + result["duplicates"]
                        error = self._rejection(result["rejected"])
        except urllib.error.HTTPError as e:
            done = e.code == 422                 # lotul nu poate fi citit: se aruncă
            error = f"HTTP {e.code}"
        except OSError as e:
            error = str(getattr(e, "reason", e))
        except http.client.HTTPException:        # răspuns tăiat sau stricat; lotul rămâne
            error = "răspuns neașteptat de la server"
        except Exception as e:                   # orice altceva (o redirecționare stricată): lotul rămâne
            error = short(e)
        with self.lock:
            if done:
                ids = {r["id"] for r in batch}
                while self.queue and self.queue[0]["id"] in ids:
                    self.queue.popleft()
                self.sent += stored
        self._result(done and not error, error)

    def _rejection(self, rejected: list) -> str:
        """Textul de eroare pentru citirile respinse definitiv; gol dacă nu e niciuna."""
        if not rejected:
            return ""
        if any(r["reason"] == "unknown_sensor" for r in rejected):   # tot ce trimite unitatea va fi respins
            return f"senzor necunoscut pe server: {self.sensor_id}"
        # Motivele se numără așa cum se văd: curățate și tăiate.
        reasons = Counter(clean(r["reason"])[:REASON_MAX] for r in rejected)
        shown = [f"{why} ({n})" for why, n in sorted(reasons.items())[:REASONS_SHOWN]]
        if len(reasons) > REASONS_SHOWN:
            shown.append("…")
        text = "citiri respinse de server: " + ", ".join(shown)
        return text if len(text) <= ERROR_MAX else text[:ERROR_MAX - 1] + "…"

    def _result(self, ok: bool, error: str) -> None:
        error = clean(error)[:ERROR_MAX]
        with self.lock:
            changed = bool(error) and error != self.error
            self.ok, self.error = ok, error      # starea întâi: jurnalul nu o poate strica
        if changed:
            try:
                log(f"Trimitere eșuată: {error}")
            except Exception:                    # un jurnal care nu se poate scrie nu oprește trimiterea
                pass

    def run(self) -> None:
        next_flush = self.now() + WINDOW_S
        crash, crash_at = "", -1e9
        while True:
            try:
                if self.now() >= next_flush:
                    self.flush()
                    next_flush = self.now() + WINDOW_S
                self.clock.correction()      # și când nu e nimic de trimis, ca aplicația să știe
                self.send()
                self.save()
            except Exception as e:           # bucla nu se oprește; o cădere repetată se scrie rar, nu la fiecare pas
                text = f"{type(e).__name__}: {short(e)}"
                if text != crash or self.now() - crash_at >= CRASH_RELOG_S:
                    crash, crash_at = text, self.now()
                    try:
                        log(f"Trimiterea s-a împiedicat: {crash}")
                    except Exception:
                        pass
            self.sleep(1)

    def status(self) -> dict:
        with self.lock:
            return {"ok": self.ok, "queued": len(self.queue), "sent": self.sent, "lost": self.lost,
                    "error": self.error, "sensor_id": self.sensor_id, "clock": self.clock.source}
