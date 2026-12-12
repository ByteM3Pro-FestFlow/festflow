"""Trimiterea la API, cu un server fals.  Rulare: python3 tests/test_uplink.py"""
import json, re, sys, threading, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from uplink import Uplink

fails = 0
def check(ok, what):
    global fails
    print(("PASS " if ok else "FAIL ") + what); fails += 0 if ok else 1

status, received = [503], []
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        received.append((self.path, self.headers["Authorization"], body))
        self.send_response(status[0]); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")
server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()

now, healthy = [100.0], [True]
up = Uplink(f"http://127.0.0.1:{server.server_address[1]}", "test-token", "senzor-poarta-arena", False,
            lambda: healthy[0], clock=lambda: now[0], wall=lambda: 1781000000.0)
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
server.shutdown()
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
