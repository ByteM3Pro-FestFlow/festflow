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
location = [""]         # dacă nu e gol: un 302 spre această adresă
drip = [0.0]            # dacă nu e zero: corpul răspunsului pleacă octet cu octet, cu atâtea secunde între ei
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
        if location[0]:
            self.send_response(302); self.send_header("Location", location[0]); self.send_header("Content-Length", "0")
            self.end_headers(); return
        out = (reply[0] or ingest)(body["readings"]) if status[0] in (200, 201) else b"" if status[0] == 204 else b"{}"
        self.send_response(status[0]); self.send_header("Content-Length", str(len(out))); self.end_headers()
        if drip[0]:
            try:
                for i in range(len(out)): self.wfile.write(out[i:i + 1]); self.wfile.flush(); time.sleep(drip[0])
            except OSError: pass
            return
        self.wfile.write(out[:len(out) - short[0]])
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

# Un 200 care nu se potrivește cu lotul trimis nu e o confirmare.
def result(accepted=0, duplicates=0, rejected=lambda rs: []):
    return lambda rs: json.dumps({"accepted": accepted, "duplicates": duplicates,
                                  "rejected": [{"id": i, "reason": "invalid"} for i in rejected(rs)]}).encode()
ids = batch("in", "out"); sent = up4.sent
for name, answer in [("nothing accounted for", result()), ("accepted 1 of 2", result(1)), ("accepted 10", result(10)),
                     ("accepted 10**30", result(10**30)),
                     ("a rejected id not in the batch", result(1, rejected=lambda rs: [str(uuid.uuid4())])),
                     ("the same id three times in rejected", result(rejected=lambda rs: [rs[0]["id"]] * 3)),
                     ("the same id twice, count matching", result(rejected=lambda rs: [rs[0]["id"]] * 2))]:
    reply[0] = answer; up4.send()
    check([r["id"] for r in up4.queue] == ids and up4.sent == sent and up4.ok is False and unexpected(),
          f"200 that does not match the batch ({name}): the batch stays queued")
reply[0] = None; up4.send()
check(not up4.queue and [r["id"] for r in received[-1][2]["readings"]] == ids and up4.sent == sent + 2 and up4.ok is True,
      "after a mismatched answer, a correct 200 delivers the same readings")

# Nicio excepție nu iese din send(): o redirecționare spre o adresă stricată.
ids = batch("in"); sent = up4.sent; location[0] = "http://[bad/"
try:
    up4.send(); crashed = ""
except Exception as e:
    crashed = repr(e)
location[0] = ""
check(not crashed and [r["id"] for r in up4.queue] == ids and up4.sent == sent and up4.ok is False and up4.error != ""
      and len(up4.error) <= 200, f"a redirect to a broken address keeps the batch and raises nothing {crashed}")
up4.send()
check(not up4.queue and up4.ok is True, "and the next send delivers it")

up6 = Uplink("http://[bad", "t", "senzor-poarta-arena", False, lambda: True,
             clock=lambda: now[0], wall=lambda: 1781000000.0, clock_synced=lambda: False)
up6.record("in"); now[0] += 5; up6.flush()
try:
    up6.send(); crashed = ""
except Exception as e:
    crashed = repr(e)
check(not crashed and len(up6.queue) == 1 and up6.ok is False and up6.error != "",
      f"a broken API address while checking the clock raises nothing {crashed}")

# Bucla din run() supraviețuiește unei excepții și o scrie o singură dată în jurnal.
class Stop(Exception): pass
now5 = [0.0]
up5 = Uplink(url, "t", "senzor-poarta-arena", False, lambda: True,
             clock=lambda: now5[0], wall=lambda: 1781000000.0, clock_synced=lambda: True)
calls, sleeps = [], []
def flaky():
    calls.append(1)
    if len(calls) <= 2: raise RuntimeError("cădere de test")
def fake_sleep(s):
    sleeps.append(s); now5[0] += s
    if len(sleeps) >= 4: raise Stop()
up5.send, up5.sleep = flaky, fake_sleep
del logs[:]
try:
    up5.run(); how = "returned"
except Stop:
    how = "stopped"
except Exception as e:
    how = repr(e)
check(how == "stopped" and len(calls) == 4 and sleeps == [1, 1, 1, 1], f"run() keeps looping after send raises ({how})")
check(sum("cădere de test" in m for m in logs) == 1, "the same failure in run() is logged once")

# Un 2xx care nu e 200 nu e o confirmare și se vede ca eroare.
for code in (201, 204):
    ids = batch("in"); sent = up4.sent; status[0] = code; up4.send(); status[0] = 200
    check([r["id"] for r in up4.queue] == ids and up4.sent == sent and up4.ok is False and up4.error == f"HTTP {code}",
          f"HTTP {code} keeps the batch and shows the status")
    up4.send()
    check(not up4.queue and up4.ok is True, f"after HTTP {code}, a 200 delivers the batch")

# Textul venit de la server intră limitat în eroare.
def fill(n):
    with up4.lock:
        for _ in range(n): up4.queue.append(up4._reading("unknown", 0, 5))
def reasons(make):
    return lambda rs: json.dumps({"accepted": 0, "duplicates": 0,
                                  "rejected": [{"id": r["id"], "reason": make(i)} for i, r in enumerate(rs)]}).encode()
fill(1); reply[0] = reasons(lambda i: "x" * 100000); up4.send()
check(not up4.queue and up4.error == "citiri respinse de server: " + "x" * 40 + " (1)", "a 100 KB reason is cut to 40 characters")
fill(50); reply[0] = reasons(lambda i: f"motiv-{i:02d}"); up4.send()
check(not up4.queue and up4.error == "citiri respinse de server: motiv-00 (1), motiv-01 (1), motiv-02 (1), motiv-03 (1), motiv-04 (1), …",
      "50 distinct reasons: only the first 5 are listed")
fill(6); reply[0] = reasons(lambda i: f"{i}" + "y" * 100); up4.send()
check(not up4.queue and len(up4.error) <= 200 and up4.error.endswith("…") and up4.error.startswith("citiri respinse de server: 0yyy"),
      "the whole error stays within 200 characters")
fill(3); reply[0] = reasons(lambda i: "unknown_sensor" if i == 1 else "z" * 1000); up4.send()
check(up4.error == "senzor necunoscut pe server: senzor-poarta-arena", "the unknown_sensor message is unchanged")

# Textul venit de la server nu poate strica nici jurnalul, nici starea: un jurnal care refuză
# caracterele pe care `print` nu le poate scrie (ca drivers.log pe Pi) nu trebuie să vadă niciunul.
def strict_log(m):
    m.encode("utf-8"); logs.append(m)
uplink.log = strict_log
reply[0] = None; fill(1); up4.send()
check(up4.ok is True and up4.error == "", "(setup) the unit is ok before the hostile answers")
for name, reason in (("a lone surrogate", "\ud800"), ("a newline and an escape", "a\nFAKE 12:00:00 Trimitere reușită\x1b[31m")):
    fill(2); sent = up4.sent; reply[0] = reasons(lambda i, reason=reason: reason); del logs[:]
    try:
        up4.send(); crashed = ""
    except Exception as e:
        crashed = repr(e)
    err = up4.status()["error"]
    check(not crashed and not up4.queue and up4.sent == sent and up4.status()["ok"] is False
          and err.startswith("citiri respinse de server: ") and err.isprintable() and len(logs) == 1 and logs[0].isprintable(),
          f"a reason with {name} is shown as a rejection, with nothing unprintable in the status or the log {crashed}")
# Chiar dacă jurnalul însuși cade, starea spune adevărul și send() nu aruncă nimic.
def broken_log(m): raise OSError("jurnal stricat")
uplink.log = broken_log
reply[0] = None; fill(1); up4.send()
fill(1); reply[0] = rejecting("invalid")
try:
    up4.send(); crashed = ""
except Exception as e:
    crashed = repr(e)
check(not crashed and up4.status()["ok"] is False and up4.status()["error"] == "citiri respinse de server: invalid (1)",
      f"a failing log does not hide the rejection {crashed}")
uplink.log = logs.append
reply[0] = None; fill(1); up4.send()

# Motivele care arată la fel după tăiere se numără împreună.
fill(3); reply[0] = reasons(lambda i: "b" * 40 + str(i)); up4.send()
check(up4.error == "citiri respinse de server: " + "b" * 40 + " (3)", "reasons that look the same once cut are counted together")

# Un server care trimite răspunsul câte un octet nu ține send() blocat: corpul are un termen total.
reply[0] = None; ids = fill(1) or [r["id"] for r in up4.queue]; sent = up4.sent
deadline = uplink.BODY_DEADLINE_S; uplink.BODY_DEADLINE_S, drip[0] = 1.0, 0.25
started = time.monotonic(); up4.send(); took = time.monotonic() - started
drip[0] = 0.0; uplink.BODY_DEADLINE_S = deadline
check(took < 4 and [r["id"] for r in up4.queue] == ids and up4.sent == sent and up4.ok is False and up4.error != "",
      f"a dripping answer is given up after the body deadline ({took:.1f} s) and the batch is kept")
up4.send()
check(not up4.queue and up4.ok is True, "and the next normal answer delivers it")

# O cădere care se repetă în run() se scrie din nou abia după 5 minute, cu tipul ei, nu la fiecare pas:
# o adresă de API greșită ar umple altfel jurnalul.
now7 = [0.0]
up7 = Uplink(url, "t", "senzor-poarta-arena", False, lambda: True,
             clock=lambda: now7[0], wall=lambda: 1781000000.0, clock_synced=lambda: True)
calls7, sleeps7 = [], []
def flaky7():
    calls7.append(1)
    if len(calls7) % 2: raise RuntimeError("cădere de test")      # cade o dată la două iterații
def fake_sleep7(s):
    sleeps7.append(s); now7[0] += s
    if len(sleeps7) == 60: now7[0] += 300
    if len(sleeps7) >= 62: raise Stop()
up7.send, up7.sleep = flaky7, fake_sleep7
del logs[:]
try:
    up7.run()
except Stop:
    pass
check(sum("cădere de test" in m for m in logs) == 2 and all("RuntimeError" in m for m in logs),
      f"a failure that keeps coming back in run() is logged once, then again after 5 minutes, with its type ({len(logs)} lines)")
# Nici un jurnal care cade nu oprește bucla.
uplink.log = broken_log
calls7.clear(); sleeps7.clear()
try:
    up7.run(); how = "returned"
except Stop:
    how = "stopped"
except Exception as e:
    how = repr(e)
uplink.log = logs.append
check(how == "stopped" and len(sleeps7) == 62, f"a failing log does not stop run() ({how})")
# Și textul unei excepții ajunge curățat în stare.
up8 = Uplink("http://127.0.0.1:1", "t", "senzor-poarta-arena", False, lambda: True,
             clock=lambda: 0.0, wall=lambda: 1781000000.0, clock_synced=lambda: True)
def bad_clock(): raise RuntimeError("linia 1\nlinia 2\x1b[31m \ud800")
up8.clock.correction = bad_clock
with up8.lock: up8.queue.append(up8._reading("in", 1, 5))
del logs[:]; up8.send()
check(up8.status()["ok"] is False and up8.status()["error"] == "linia 1?linia 2?[31m ?" and logs and logs[0].isprintable(),
      f"the text of an exception is cleaned too ({up8.status()['error']!r})")
reply[0] = None
uplink.log = real_log

# ---- coada pe disc: o repornire fără rețea nu pierde citirile ----
import tempfile
tmp = Path(tempfile.mkdtemp())
URL = f"http://127.0.0.1:{server.server_address[1]}"
WALL = 1781000000.0
def unit_at(store, mono, boot="boot-1", synced=True, wall=WALL):
    return Uplink(URL, "test-token", "senzor-poarta-arena", False, lambda: True, clock=lambda: mono[0],
                  wall=lambda: wall, clock_synced=lambda: synced, store=store, boot=boot)
def sent_ids():
    return [x["id"] for _, _, b in received for x in b["readings"]]

store, mono = tmp / "a.json", [100.0]
status[0], reply[0], health[0] = 200, None, "up"
a = unit_at(store, mono); a.record("in"); mono[0] += 5; a.flush(); a.send(); a.save()
check(not a.queue and not store.exists(), "with the network up nothing is written to the card")

status[0] = 503
a.record("in"); a.record("in"); mono[0] += 5; a.flush(); a.send(); a.save()
check(len(a.queue) == 1 and not store.exists(), "a reading that has waited a few seconds is not on disk yet")
mono[0] += 12; a.send(); a.save()
check(store.exists() and len(json.loads(store.read_text())["readings"]) == 1, "after ten seconds without the server it is on disk")
before = store.stat().st_mtime_ns; mono[0] += 1; a.send(); a.save()
check(store.stat().st_mtime_ns == before, "the file is not rewritten while the queue is the same")
waiting = a.queue[0]["id"]

mono[0] += 30                                     # serviciul repornește, Pi-ul nu: ceasul monoton continuă
b = unit_at(store, mono)
check([r["id"] for r in b.queue] == [waiting] and b.lost == 0, "a service restart finds the reading again")
status[0] = 200; received.clear(); b.send(); b.save()
got = received[-1][2]["readings"][0]
check(sent_ids() == [waiting] and got["count"] == 2 and got["measured_at"] == time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(WALL - 43)),
      f"...and sends it once, with the moment it was counted ({got['measured_at']})")
check(not b.queue and json.loads(store.read_text())["readings"] == [], "the file is emptied after the server confirms")
received.clear(); c = unit_at(store, mono); c.send()
check(not c.queue and not received, "a second restart does not send it again")

store, mono = tmp / "b.json", [100.0]             # Pi-ul repornește: ceasul monoton o ia de la zero
status[0] = 503
d = unit_at(store, mono); d.record("out"); mono[0] += 5; d.flush(); mono[0] += 12; d.send(); d.save()
waiting = d.queue[0]["id"]
mono2 = [3.0]; e = unit_at(store, mono2, boot="boot-2", wall=WALL + 3600)
status[0] = 200; received.clear(); e.send()
got = received[-1][2]["readings"][0]
check(sent_ids() == [waiting] and got["measured_at"] == time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(WALL - 12)),
      f"after a reboot the reading keeps the moment known before it ({got['measured_at']})")

store, mono = tmp / "c.json", [100.0]             # ...dar fără ceas sigur înainte, momentul nu se mai poate afla
health[0] = "down"
f = unit_at(store, mono, synced=False); f.record("in"); mono[0] += 5; f.flush(); mono[0] += 12; f.send(); f.save()
check(json.loads(store.read_text())["readings"][0]["at"] is None, "without a sure clock the reading is saved without a moment")
g = unit_at(store, mono)
check(len(g.queue) == 1 and g.lost == 0, "same boot: it still waits, its moment can be worked out later")
health[0] = "up"; received.clear()
h = unit_at(store, [3.0], boot="boot-2"); h.send()
check(not h.queue and h.lost == 1 and h.status()["lost"] == 1 and not received,
      "after a reboot a reading with no known moment is counted as lost, not sent with a wrong time")

store = tmp / "d.json"; store.write_text("{not json")
uplink.log = lambda *a: None
i = unit_at(store, [100.0])
uplink.log = real_log
i.record("in"); i.now = lambda: 105.0; i.flush()
check(len(i.queue) == 1, "a damaged queue file does not stop the counting")

old_max = uplink.QUEUE_MAX; uplink.QUEUE_MAX = 3
status[0] = 503; mono = [100.0]; j = unit_at(None, mono)
for _ in range(5): j.record("in"); mono[0] += 5; j.flush()
check(len(j.queue) == 3 and j.status()["lost"] == 2, "past the limit the oldest readings are dropped and counted")
uplink.QUEUE_MAX = old_max; status[0] = 200
server.shutdown()
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
