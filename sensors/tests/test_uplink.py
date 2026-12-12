"""Trimiterea la API, cu un server fals.  Rulare: python3 tests/test_uplink.py"""
import email.utils, json, re, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uplink
from uplink import Uplink

fails = 0
def check(ok, what):
    global fails
    print(("PASS " if ok else "FAIL ") + what); fails += 0 if ok else 1

status, received = [503], []
health, server_clock = ["up"], [0.0]       # /health: "up" cu antetul Date de mai jos, "down" fără răspuns
reply = [None]          # None: un IngestResult corect (toate acceptate); altfel o funcție readings -> bytes
during_post = [None]    # apelată cât timp cererea e la server, înainte de răspuns
garbage = [b""]         # dacă nu e gol: se trimite în locul unui răspuns HTTP
short = [0]             # câți octeți de la coada răspunsului nu se mai trimit (răspuns tăiat)
def ingest(readings):
    return json.dumps({"accepted": len(readings), "duplicates": 0, "rejected": []}).encode()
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
        if during_post[0]: during_post[0]()
        if garbage[0]: self.wfile.write(garbage[0]); self.close_connection = True; return
        out = (reply[0] or ingest)(body["readings"]) if status[0] == 200 else b"{}"
        self.send_response(status[0]); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out[:len(out) - short[0]])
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

# Răspunsul 200 se citește: IngestResult spune ce a fost scris și ce a fost respins definitiv.
logs, real_log = [], uplink.log
uplink.log = logs.append
status[0], now[0] = 200, 1000.0
up4 = Uplink(url, "t", "senzor-poarta-arena", False, lambda: True,
             clock=lambda: now[0], wall=lambda: 1781000000.0, clock_synced=lambda: True)
def batch(*directions):
    for d in directions: up4.record(d)
    now[0] += 5; up4.flush()
    return [r["id"] for r in up4.queue]
def rejecting(reason):
    return lambda readings: json.dumps({"accepted": 0, "duplicates": 0,
                                        "rejected": [{"id": r["id"], "reason": reason} for r in readings]}).encode()
def unexpected(): return up4.status()["error"] == "răspuns neașteptat de la server"

reply[0] = rejecting("unknown_sensor"); batch("in", "out"); sent = up4.sent; up4.send()
s = up4.status()
check(not up4.queue and s["sent"] == sent and s["ok"] is False
      and s["error"] == "senzor necunoscut pe server: senzor-poarta-arena",
      "unknown_sensor for the whole batch: dropped, not counted as sent, error names the sensor")
batch("in"); up4.send()
check(not up4.queue and sum("senzor necunoscut" in m for m in logs) == 1, "the same rejection twice is logged once")
up4.send(); now[0] += 1; up4.send()
check(up4.status()["ok"] is False and up4.status()["error"].startswith("senzor necunoscut"),
      "an empty queue does not hide the rejection")

reply[0] = lambda rs: json.dumps({"accepted": 1, "duplicates": 1,
                                  "rejected": [{"id": rs[2]["id"], "reason": "invalid"}]}).encode()
ids = batch("in", "out", "unknown"); sent = up4.sent; up4.send()
check(len(ids) == 3 and not up4.queue and up4.sent == sent + 2 and up4.ok is False
      and up4.error == "citiri respinse de server: invalid (1)",
      "mixed result: sent grows by accepted + duplicates, the rejected reading is not resent")
reply[0] = lambda rs: json.dumps({"accepted": 0, "duplicates": 0,
    "rejected": [{"id": r["id"], "reason": why} for r, why in zip(rs, ["unknown_zone", "invalid", "invalid"])]}).encode()
batch("in", "out", "unknown"); up4.send()
check(up4.error == "citiri respinse de server: invalid (2), unknown_zone (1)", "several reasons, sorted, with their counts")

reply[0] = None; batch("in", "out"); sent = up4.sent; up4.send()
check(not up4.queue and up4.sent == sent + 2 and up4.ok is True and up4.error == "",
      "a later accepted batch clears the rejection")
reply[0] = lambda rs: json.dumps({"accepted": 1, "duplicates": len(rs) - 1, "rejected": []}).encode()
batch("in", "out"); sent = up4.sent; up4.send()
check(not up4.queue and up4.sent == sent + 2 and up4.ok is True and up4.error == "", "duplicates count as sent")

ids = batch("in", "out"); sent = up4.sent
for name, body in [("{}", b"{}"), ("an HTML page", b"<html><body>Wi-Fi login</body></html>"), ("a JSON array", b"[]"),
                   ("wrong types", b'{"accepted": "2", "duplicates": 0, "rejected": []}'),
                   ("a rejection without a reason", b'{"accepted": 0, "duplicates": 0, "rejected": [{"id": "x"}]}')]:
    reply[0] = lambda rs, body=body: body; up4.send()
    check([r["id"] for r in up4.queue] == ids and up4.sent == sent and up4.ok is False and unexpected(),
          f"200 with {name} is not a confirmation: the batch stays queued")
reply[0] = None; posts = len(received); up4.send()
check(len(received) == posts + 1 and not up4.queue and [r["id"] for r in received[-1][2]["readings"]] == ids and up4.sent == sent + 2
      and up4.ok is True and up4.error == "", "the next valid 200 sends the same readings and clears the error")

ids = batch("in"); sent = up4.sent
reply[0] = lambda rs: json.dumps({"accepted": 1, "duplicates": 0, "rejected": [], "pad": "x" * 300000}).encode(); up4.send()
check([r["id"] for r in up4.queue] == ids and up4.sent == sent and unexpected(), "an oversized 200 body is not a confirmation")
reply[0], short[0] = None, 10
try:
    up4.send(); crashed = False
except Exception:
    crashed = True
short[0] = 0
check(not crashed and [r["id"] for r in up4.queue] == ids and up4.sent == sent and unexpected(),
      "a cut-off 200 body keeps the batch and does not stop the uplink")
garbage[0] = b"NU E HTTP\r\n\r\n"
try:
    up4.send(); crashed = False
except Exception:
    crashed = True
garbage[0] = b""
check(not crashed and [r["id"] for r in up4.queue] == ids and up4.sent == sent and unexpected(),
      "a broken status line keeps the batch and does not stop the uplink")
up4.send()
check(not up4.queue and up4.ok is True, "and the next send delivers it")

with up4.lock:
    for _ in range(1000): up4.queue.append(up4._reading("unknown", 0, 5))
reply[0] = lambda rs: json.dumps({"accepted": 0, "duplicates": 0,
    "rejected": [{"id": r["id"], "reason": "unknown_sensor"} for r in rs]}, indent=2).encode()
sent = up4.sent; up4.send()
check(len(received[-1][2]["readings"]) == 1000 and not up4.queue and up4.sent == sent
      and up4.error == "senzor necunoscut pe server: senzor-poarta-arena", "a full batch of 1000 rejections is read whole")

# Citirile făcute cât timp lotul e la server rămân în coadă, oricare ar fi răspunsul.
for name, answer in [("accepted", None), ("rejected", rejecting("unknown_sensor")), ("unexpected", lambda rs: b"{}")]:
    reply[0] = answer; ids = batch("in")
    during_post[0] = lambda: (up4.record("out"), now.__setitem__(0, now[0] + 5), up4.flush())
    up4.send(); during_post[0] = None
    left = list(up4.queue)
    expected = 2 if name == "unexpected" else 1
    check(len(left) == expected and left[-1]["direction"] == "out" and left[-1]["id"] not in ids,
          f"a reading made while the batch was at the server survives ({name})")
    reply[0] = None; up4.send()
uplink.log = real_log
server.shutdown()
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
