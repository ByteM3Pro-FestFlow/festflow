#!/usr/bin/env python3
"""
Puntea FestFlow de pe Raspberry Pi: radar HLK-LD2450 și laser VL53L0X.

Două moduri, alese din aplicația de iPhone sau cu --mode:
  gate  numără trecerile printr-o poartă și le trimite la API
  bar   numără coada de la bar și estimează așteptarea (doar local)

    python3 festflow_sensor.py              cu senzorii
    python3 festflow_sensor.py --simulate   fără senzori
    python3 festflow_sensor.py --check      testează cablajul și iese
    python3 festflow_sensor.py --record f.jsonl.gz   înregistrează ce văd senzorii
    python3 festflow_sensor.py --replay f.jsonl.gz   reia o înregistrare, fără senzori

Aplicația citește GET /data. POST /set și POST /reset cer cheia din
FESTFLOW_KEY în antetul X-Festflow-Key; fără cheie configurată, doar Pi-ul
însuși (127.0.0.1) poate schimba ceva. Vezi README.md.
"""
from __future__ import annotations

import argparse
import hmac
import ipaddress
import json
import os
import signal
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import recording
import simulate
from advertise import Advertiser
from bar import QueueTracker
from drivers import LD2450, NO_TARGET_MM, Laser, log
from gate import GateCounter
from uplink import Uplink

HERE = Path(__file__).resolve().parent

MODES = ("gate", "bar")
DEFAULT_CFG = {"mode": "gate", "gate_w": 1100, "gate_swap": 0,
               "hw": 800, "len": 4500, "spot": 900, "hold": 60, "svc": 20}
CFG_LIMITS = {"gate_w": (300, 1900), "gate_swap": (0, 1),
              "hw": (200, 2000), "len": (800, 6000), "spot": (200, 1200),
              "hold": (5, 600), "svc": (3, 300)}


class Unit:
    """Senzorii fizici și contorul modului activ."""

    def __init__(self, cfg: dict, clock=time.monotonic):
        self.cfg = cfg
        self.now = clock
        self.lock = threading.RLock()
        self.bar = QueueTracker(cfg, clock=clock)
        self.gate = GateCounter(cfg, clock=clock)
        self.uplink: Uplink | None = None
        self.sim = False
        self.fw = ""
        self.frames = 0
        self.last_frame = -1e9
        self.fps = 0.0
        self._fps_t, self._fps_n = clock(), 0
        self.tof_mm = NO_TARGET_MM
        self.tof_t = -1e9
        self.targets: list[dict] = []            # ultimul cadru radar, pentru fila Senzori
        self.recorder: recording.Recorder | None = None
        self.version = 0                         # crește la orice schimbare; /stream îl urmărește
        self.changed = threading.Condition(self.lock)

    def _bump(self) -> None:
        self.version += 1
        self.changed.notify_all()

    def wait_change(self, seen: int, timeout: float) -> int:
        """Așteaptă o schimbare față de `seen`, cel mult `timeout` secunde; întoarce versiunea curentă."""
        with self.changed:
            self.changed.wait_for(lambda: self.version != seen, timeout)
            return self.version

    @property
    def counter(self):
        return self.gate if self.cfg["mode"] == "gate" else self.bar

    def set_laser_present(self) -> None:
        self.bar.laser_present = self.gate.laser_present = True

    def radar_fresh(self) -> bool:
        return self.frames > 0 and self.now() - self.last_frame < 1.0

    def laser_fresh(self) -> bool:
        return self.now() - self.tof_t < 0.5

    def healthy(self) -> bool:
        """Poarta chiar numără acum? Altfel nu trimitem nimic la server."""
        with self.lock:
            return self.cfg["mode"] == "gate" and (self.laser_fresh() or self.radar_fresh())

    def on_radar(self, targets: list[dict]) -> None:
        with self.lock:
            self.frames += 1
            self.last_frame = self.now()
            self.targets = targets
            if self.recorder:
                self.recorder.radar(targets)
            self.counter.on_radar(targets)
            self._bump()

    def on_laser(self, mm: int) -> None:
        with self.lock:
            self.tof_mm, self.tof_t = mm, self.now()
            if self.recorder:
                self.recorder.laser(mm)
            self.counter.on_laser(mm)
            self._bump()

    def tick(self) -> None:
        with self.lock:
            now = self.now()
            self.counter.tick()
            if now - self._fps_t >= 1.0:
                self.fps = (self.frames - self._fps_n) / (now - self._fps_t)
                self._fps_t, self._fps_n = now, self.frames

    def set_cfg(self, updates: dict) -> None:
        with self.lock:
            mode = updates.get("mode")
            if mode in MODES and mode != self.cfg["mode"]:
                self.cfg["mode"] = mode
                if mode == "gate":
                    self.gate.clear_live()
                else:                          # totalurile de la bar rămân, scena nu
                    self.bar.held, self.bar.cur, self.bar.prev = [], [], []
                    self.bar.front_busy, self.bar.raw_on_since = False, None
            for k, (lo, hi) in CFG_LIMITS.items():
                if k in updates:
                    try:
                        self.cfg[k] = max(lo, min(hi, int(float(updates[k]))))
                    except (ValueError, OverflowError):
                        pass
            if self.recorder:
                self.recorder.cfg(self.cfg)
            self._bump()

    def reset(self) -> None:
        with self.lock:
            self.counter.reset()
            self._bump()

    def snapshot(self) -> dict:
        with self.lock:
            laser, radar = self.laser_fresh(), self.radar_fresh()
            out = {
                "sim": self.sim,
                "radar": {"ok": radar, "fps": round(self.fps, 1), "fw": self.fw,
                          "t": [{"x": t["x"], "y": t["y"], "s": t["s"]} for t in self.targets] if radar else []},
                "laser": {"ok": laser, "mm": self.tof_mm, "present": self.gate.laser_present},
                "cfg": dict(self.cfg),
                "uplink": self.uplink.status() if self.uplink else None,
            }
            if self.cfg["mode"] == "gate":
                out["gate"] = self.gate.snapshot()
            else:
                s = self.bar.snapshot()
                out["bar"] = {k: s[k] for k in ("q", "front", "served", "avg", "wait", "p")}
            return out


def load_settings(path: Path) -> dict:
    cfg = dict(DEFAULT_CFG)
    try:
        saved = json.loads(path.read_text())
        cfg.update({k: int(v) for k, v in saved.items() if k in CFG_LIMITS})
        if saved.get("mode") in MODES:
            cfg["mode"] = saved["mode"]
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return cfg


def save_settings(path: Path, cfg: dict) -> None:
    try:
        path.write_text(json.dumps(cfg, indent=2))
    except OSError as e:
        log(f"Could not save settings to {path}: {e}")


KEY_HEADER = "X-Festflow-Key"
STREAM_MAX_HZ = 15     # radarul dă ~10 cadre/s; mai des nu are rost pe Wi-Fi
STREAM_IDLE_S = 1.0    # fără cadre noi, tot pleacă o stare pe secundă: semn de viață pentru aplicație
CHANGES = ("/set", "/reset")


def authorized(expected: str, given: str | None, client: str) -> bool:
    """Cine are voie să schimbe reglajele sau să reseteze contoarele.

    Cu o cheie configurată, doar cine o trimite. Fără cheie, doar Pi-ul însuși:
    oricine din Wi-Fi-ul festivalului ar putea altfel goli contorul în demo."""
    if expected:
        return hmac.compare_digest((given or "").encode(), expected.encode())
    try:
        return ipaddress.ip_address(client).is_loopback
    except ValueError:
        return False


def make_handler(unit: Unit, settings_path: Path, key: str = ""):
    class Handler(BaseHTTPRequestHandler):
        server_version = "FestFlowSensor/1.0"
        # Conexiunea rămâne deschisă între cereri: pe Wi-Fi-ul sălii una nouă costă 0,1–0,6 s.
        protocol_version = "HTTP/1.1"
        timeout = 15                             # o conexiune care tace atât se închide

        def log_message(self, *args):
            pass

        def _send(self, code, body: bytes, ctype: str):
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _json(self):
            self._send(200, json.dumps(unit.snapshot()).encode(), "application/json")

        def _error(self, code, message, extra=()):
            body = json.dumps({"error": message}).encode()
            try:
                self.send_response(code)
                for name, value in extra:
                    self.send_header(name, value)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _stream(self):
            """Fiecare cadru nou pe aceeași conexiune (Server-Sent Events), cât e deschisă aplicația."""
            self.close_connection = True
            try:
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                seen = -1
                while True:
                    seen = unit.wait_change(seen, STREAM_IDLE_S)
                    self.wfile.write(b"data: " + json.dumps(unit.snapshot()).encode() + b"\n\n")
                    time.sleep(1 / STREAM_MAX_HZ)
            except OSError:                      # telefonul a plecat sau nu mai primește
                pass

        def do_GET(self):
            path = urlparse(self.path).path.rstrip("/") or "/"
            if path == "/data":
                self._json()
            elif path == "/stream":
                self._stream()
            elif path in CHANGES:
                self._error(405, "Use POST", [("Allow", "POST")])
            else:
                self._send(404, b"Not found", "text/plain")

        def do_POST(self):
            u = urlparse(self.path)
            path = u.path.rstrip("/") or "/"
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(min(length, 4096)).decode("utf-8", "replace") if length > 0 else ""
            if length > 4096:                    # restul corpului ar strica următoarea cerere
                self.close_connection = True
            if path not in CHANGES:
                self._send(404, b"Not found", "text/plain")
                return
            if not authorized(key, self.headers.get(KEY_HEADER), self.client_address[0]):
                self._error(401, "Missing or wrong key")
                return
            if path == "/set":
                params = parse_qs(u.query)
                if self.headers.get("Content-Type", "").startswith("application/x-www-form-urlencoded"):
                    params.update(parse_qs(body))
                unit.set_cfg({k: v[0] for k, v in params.items()})
                save_settings(settings_path, unit.cfg)
            else:
                unit.reset()
            self._json()

    return Handler


def local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))     # no packet is sent; just picks the outgoing interface
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def run_check(port: str, baud: int, use_laser: bool) -> int:
    problems = 0
    print(f"\n== Radar on {port} at {baud} baud ==")
    try:
        radar = LD2450(lambda t: None, port, baud)
    except Exception as e:
        print(f"Can't open {port}: {e}")
        print("  -> Run setup.sh (or raspi-config: Serial Port -> login shell No, hardware Yes), then reboot.")
        print("  -> Permission denied? Add yourself to the dialout group: sudo usermod -aG dialout $USER, then log out/in.")
        radar = None
        problems += 1
    if radar:
        threading.Thread(target=radar.run, daemon=True).start()
        time.sleep(3)
        print(f"Received {radar.bytes_in} bytes, {radar.frames} radar frames in 3 s "
              f"(expect ~30 frames). First bytes: {radar.first_bytes[:16].hex(' ')}")
        if radar.frames >= 5:
            fw = radar.configure()
            print("Radar OK." + (f" Firmware {fw}." if fw else
                  " But it ignored commands: check Pi pin 8 (TXD) -> radar RX."))
        elif radar.bytes_in:
            print("Bytes arrive but no valid radar frames.")
            print("  -> Usually the Pi's mini UART: add dtoverlay=disable-bt to /boot/firmware/config.txt "
                  "(setup.sh does this) and reboot. Also check the GND wire.")
            problems += 1
        else:
            print("Nothing arrives from the radar.")
            print("  -> Check: radar 5V -> Pi pin 2, GND -> pin 6, radar TX -> pin 10 (GPIO15/RXD).")
            print("     Read the labels next to the radar's plug, not the wire colours.")
            problems += 1
    if use_laser:
        print("\n== VL53L0X laser on I2C ==")
        try:
            laser = Laser(lambda mm: None)
            vals = [laser.read_mm() for _ in range(10)]
            print("Readings (mm, 9999 = nothing in range):", vals)
            print("Laser OK.")
        except ImportError as e:
            print(f"Laser library missing ({e}).")
            print("  -> Run with the setup's Python: ~/festflow-sensor-env/bin/python festflow_sensor.py --check")
            problems += 1
        except Exception as e:
            print(f"Laser not working: {e}")
            print("  -> Check: VIN -> pin 1 (3.3V), GND -> pin 9, SDA -> pin 3, SCL -> pin 5.")
            print("  -> 'i2cdetect -y 1' should show 29. I2C enabled? (setup.sh / raspi-config)")
            problems += 1
    print("\nAll good." if not problems else f"\n{problems} problem(s) found.")
    return 1 if problems else 0


def parse_truth(text: str) -> dict:
    """„in=25,out=24” -> {"in": 25, "out": 24}: ce s-a numărat de mână."""
    truth = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        key, _, value = part.partition("=")
        truth[key.strip()] = int(value)
    return truth


def run_replay(path: str, accept: bool, truth: str) -> int:
    header, snapshot = recording.replay(path, Unit)
    _, events = recording.read(path)
    got = recording.counts(snapshot)
    if truth:
        header["truth"] = parse_truth(truth)
    if accept:
        header["expect"] = got
    if accept or truth:
        recording.rewrite_header(path, header)
    print(recording.describe(path, header, events, got))
    if accept:
        print("Accepted: the golden tests now expect these numbers for this recording.")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description="FestFlow gate and bar-queue sensor (LD2450 + VL53L0X)")
    ap.add_argument("--mode", choices=MODES, help="gate or bar (default: the saved one)")
    ap.add_argument("--port", default="/dev/serial0", help="radar serial port (default /dev/serial0)")
    ap.add_argument("--baud", type=int, default=256000)
    ap.add_argument("--host", default="0.0.0.0", help="address the app connects to")
    ap.add_argument("--http-port", type=int, default=8080)
    ap.add_argument("--no-laser", action="store_true", default=os.environ.get("FESTFLOW_NO_LASER") == "1",
                    help="run without the VL53L0X, radar only (or FESTFLOW_NO_LASER=1)")
    ap.add_argument("--simulate", action="store_true", help="simulated sensors")
    ap.add_argument("--check", action="store_true", help="test the wiring and exit")
    ap.add_argument("--settings", default=str(HERE / "settings.json"))
    ap.add_argument("--api-url", default=os.environ.get("FESTFLOW_API_URL", ""),
                    help="FestFlow API; readings are sent only if this and FESTFLOW_TOKEN are set")
    ap.add_argument("--sensor-id",
                    default=os.environ.get("FESTFLOW_SENSOR_ID", "senzor-poarta-personal"))
    ap.add_argument("--record", metavar="FILE", help="also write what the sensors see to FILE (.jsonl or .jsonl.gz)")
    ap.add_argument("--note", default="", help="with --record: a note for the recording header")
    ap.add_argument("--replay", metavar="FILE", help="run a recording through the counting logic and exit")
    ap.add_argument("--truth", default="", help='with --replay: hand counts, e.g. "in=25,out=24"')
    ap.add_argument("--accept", action="store_true", help="with --replay: lock today's result as the golden test")
    ap.add_argument("--no-announce", action="store_true", help="do not announce the unit on the network (Bonjour)")
    args = ap.parse_args()

    if args.check:
        sys.exit(run_check(args.port, args.baud, not args.no_laser))
    if args.replay:
        sys.exit(run_replay(args.replay, args.accept, args.truth))

    settings_path = Path(args.settings)
    unit = Unit(load_settings(settings_path))
    if args.mode:
        unit.set_cfg({"mode": args.mode})

    token = os.environ.get("FESTFLOW_TOKEN", "")     # doar din mediu, niciodată din argumente
    if args.api_url and token:
        unit.uplink = Uplink(args.api_url, token, args.sensor_id, args.simulate, unit.healthy,
                             store=None if args.simulate else settings_path.with_name("queue.json"))
        unit.gate.on_pass = unit.uplink.record
        threading.Thread(target=unit.uplink.run, daemon=True).start()
        log(f"Readings go to {args.api_url} as {args.sensor_id}")
    else:
        log("No FESTFLOW_API_URL / FESTFLOW_TOKEN: nothing is sent to the server.")

    if args.simulate:
        unit.sim = True
        unit.set_laser_present()
        threading.Thread(target=simulate.run, args=(unit,), daemon=True).start()
        log("Simulated sensors.")
    else:
        try:
            radar = LD2450(unit.on_radar, args.port, args.baud)
            threading.Thread(target=radar.run, daemon=True).start()
            fw = radar.configure()
            if fw is None:
                log("Radar did not answer commands. Run with --check to test the wiring.")
            else:
                unit.fw = fw
                log(f"Radar ready, firmware {fw}.")
        except Exception as e:
            log(f"Radar not available on {args.port}: {e}  (run with --check)")
        if args.no_laser:
            log("No laser (--no-laser / FESTFLOW_NO_LASER=1): the radar counts alone.")
        else:
            try:
                laser = Laser(unit.on_laser)
                unit.set_laser_present()
                threading.Thread(target=laser.run, daemon=True).start()
                log("VL53L0X laser ready.")
            except ImportError as e:
                log(f"Laser library missing ({e}) - run setup.sh. Running radar-only.")
            except Exception as e:
                log(f"Laser not available ({e}). Running radar-only.")

    if args.record:
        unit.recorder = recording.Recorder(args.record, unit.cfg, laser=unit.gate.laser_present, note=args.note)
        log(f"Recording to {args.record}")

    def ticker():
        while True:
            unit.tick()
            time.sleep(recording.TICK_S)

    threading.Thread(target=ticker, daemon=True).start()

    key = os.environ.get("FESTFLOW_KEY", "").strip()   # doar din mediu, ca tokenul
    if key:
        log("Changes from the app need the key (FESTFLOW_KEY).")
    else:
        log("No FESTFLOW_KEY: only this machine can change settings or reset the counters.")

    server = ThreadingHTTPServer((args.host, args.http_port), make_handler(unit, settings_path, key))
    server.daemon_threads = True
    shown = local_ip() if args.host == "0.0.0.0" else args.host
    log(f"Data for the app: http://{shown}:{args.http_port}/data (live: /stream)")
    def stop(*_):
        raise KeyboardInterrupt            # systemctl stop: închidem curat înregistrarea
    signal.signal(signal.SIGTERM, stop)
    advertiser = None
    try:
        if not args.no_announce:                   # aplicația găsește unitatea fără adresă scrisă de mână
            advertiser = Advertiser(args.http_port, args.sensor_id,
                                    local_ip if args.host == "0.0.0.0" else (lambda: args.host))
            advertiser.start()
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if advertiser:
            advertiser.stop()
        if unit.recorder:
            unit.recorder.close()


if __name__ == "__main__":
    main()
