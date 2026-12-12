"""Trimiterea la API, cu un server fals.  Rulare: python3 tests/test_uplink.py"""
import email.utils, json, re, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from uplink import Uplink

fails = 0
def check(ok, what):
    global fails
    print(("PASS " if ok else "FAIL ") + what); fails += 0 if ok else 1

status, received = [503], []
health, server_clock = ["up"], [0.0]       # /health: "up" cu antetul Date de mai jos, "down" fără răspuns
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def date_time_string(self, timestamp=None):
        return email.utils.formatdate(server_clock[0], usegmt=True)
    def do_GET(self):
        if self.path != "/health" or health[0] == "down":
            self.close_connection = True; return
        self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        received.append((self.path, self.headers["Authorization"], body))
        self.send_response(status[0]); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")
server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()

now, healthy = [100.0], [True]
up = Uplink(f"http://127.0.0.1:{server.server_address[1]}", "test-token", "senzor-poarta-arena", False,
            lambda: healthy[0], clock=lambda: now[0], wall=lambda: 1781000000.0, clock_synced=lambda: True)
up.record("in"); up.record("in"); up.record("out")
now[0] += 5; up.flush(); up.send()
check(len(up.queue) == 2 and up.ok is False, "a 503 keeps the readings queued")
status[0] = 200; up.send()
path, auth, body = received[-1]
check(not up.queue and up.ok and path == "/v1/sensor-readings" and auth == "Bearer test-token", "resent with the token and removed after 200")
r = {x["direction"]: x for x in body["readings"]}
check(r["in"]["count"] == 2 and r["out"]["count"] == 1 and r["in"]["window_seconds"] == 5, "one reading per direction")
fields = {"id", "sensor_id", "measured_at", "time_basis", "window_seconds", "count", "direction", "virtual"}
check(set(r["in"]) == fields and uuid.UUID(r["in"]["id"]) and r["in"]["time_basis"] == "wall"
      and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", r["in"]["measured_at"]), "reading has exactly the contract fields")
for _ in range(3): now[0] += 5; up.flush()
check(len(up.queue) == 1 and up.queue[0]["count"] == 0 and up.queue[0]["window_seconds"] == 15, "zero reading within 20 s")
up.send(); healthy[0] = False
for _ in range(10): now[0] += 5; up.flush()
check(not up.queue, "a dead sensor sends nothing")
healthy[0] = True; up.record("unknown"); status[0] = 422; now[0] += 5; up.flush(); up.send()
check(not up.queue and up.ok is False, "422 drops the batch")

# Ceasul: un Pi pornit fără internet ține ora de la ultima oprire, aici cu 2,5 ani în urmă.
url = f"http://127.0.0.1:{server.server_address[1]}"
def true(m): return 1781000000.0 + m            # ora reală la momentul monoton m
def fmt(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
BEHIND = 8.1e7
mono, wall, synced = [100.0], [0.0], [False]
def at(m, wrong=True):
    mono[0] = m; wall[0] = true(m) - (BEHIND if wrong else 0); server_clock[0] = true(m)
status[0] = 200; health[0] = "down"; at(100)
up2 = Uplink(url, "t", "senzor-poarta-arena", False, lambda: True,
             clock=lambda: mono[0], wall=lambda: wall[0], clock_synced=lambda: synced[0])
up2.record("in"); at(105); up2.flush(); before = len(received); up2.send()
check(len(received) == before and len(up2.queue) == 1 and up2.ok is False and up2.status()["clock"] == "",
      "wrong clock, no NTP, no server: nothing is sent")
at(200, wrong=False); synced[0] = True; up2.send()
check(not up2.queue and received[-1][2]["readings"][0]["measured_at"] == fmt(true(105)) and up2.status()["clock"] == "ntp",
      "after NTP sets the clock, the reading carries the real time it was made")

synced[0] = False; health[0] = "up"; at(300)
up3 = Uplink(url, "t", "senzor-poarta-arena", False, lambda: True,
             clock=lambda: mono[0], wall=lambda: wall[0], clock_synced=lambda: synced[0])
up3.record("out"); at(305); up3.flush(); at(330); up3.send()
r3 = received[-1][2]["readings"][0]
check(not up3.queue and r3["direction"] == "out" and r3["measured_at"] == fmt(true(305)) and up3.status()["clock"] == "server",
      "NTP blocked: the server's Date header gives the real time")
check("_mono" not in r3, "the internal time stamp is not sent")
server.shutdown()
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
