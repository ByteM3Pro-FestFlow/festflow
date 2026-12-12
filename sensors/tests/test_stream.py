"""Datele în timp real pentru aplicație: /stream și conexiunea păstrată.  Rulare: python3 tests/test_stream.py"""
import http.client, json, os, signal, socket, subprocess, sys, tempfile, threading, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
APP = str(HERE.parent / "festflow_sensor.py")

fails = 0
def check(ok, what):
    global fails
    print(("PASS " if ok else "FAIL ") + what); fails += 0 if ok else 1
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

# Fără cadre noi, /stream tot trimite o stare pe secundă; un cadru nou pleacă imediat.
from festflow_sensor import DEFAULT_CFG, Unit
unit = Unit(dict(DEFAULT_CFG))
t0 = time.monotonic(); v = unit.wait_change(unit.version, 0.3)
check(0.25 < time.monotonic() - t0 < 1.0 and v == unit.version, "with nothing new, the stream waits only up to its limit")
threading.Timer(0.05, lambda: unit.on_radar([{"x": 100, "y": 900, "s": 0}])).start()
t0 = time.monotonic(); v2 = unit.wait_change(v, 2.0)
check(time.monotonic() - t0 < 0.5 and v2 != v, "a new radar frame wakes the stream at once")

port = free_port()
env = {k: v for k, v in os.environ.items() if k not in ("FESTFLOW_API_URL", "FESTFLOW_TOKEN")}
app = subprocess.Popen([sys.executable, APP, "--simulate", "--host", "127.0.0.1", "--http-port", str(port),
                        "--no-announce", "--settings", str(Path(tempfile.mkdtemp()) / "settings.json")],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
try:
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close(); break
        except OSError:
            time.sleep(0.2)

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", "/data"); r1 = conn.getresponse(); r1.read(); first = conn.sock
    conn.request("GET", "/data"); r2 = conn.getresponse(); body = r2.read()
    check(r1.status == r2.status == 200 and first is not None and conn.sock is first,
          "two /data requests share one connection (no new connection per request)")
    check("radar" in json.loads(body), "/data still answers with the full state")
    conn.close()

    live = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    live.request("GET", "/stream"); r = live.getresponse()
    check(r.status == 200 and r.getheader("Content-Type") == "text/event-stream", "/stream is an event stream")
    events, t0 = [], time.monotonic()
    while time.monotonic() - t0 < 2.0:
        line = r.fp.readline().decode().strip()
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    check(len(events) >= 10, f"frames arrive continuously ({len(events)} in 2 s)")
    check(len(events) <= 2 * 15 + 3, "no more than 15 a second, whatever the radar gives (the simulation gives 20)")
    check(all("radar" in e and "cfg" in e for e in events), "each event is the same state as /data")

    app.send_signal(signal.SIGTERM)
    try:
        app.wait(timeout=8); stopped = True
    except subprocess.TimeoutExpired:
        stopped = False
    check(stopped, "the unit still stops while a phone is streaming")
    live.close()
finally:
    if app.poll() is None:
        app.kill()

print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
