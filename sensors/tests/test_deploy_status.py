"""Linia de stare de la sfârșitul lui deploy.sh, cu unitatea simulată și un API fals.
Rulare: python3 tests/test_deploy_status.py  (durează ~10 s)"""
import email.utils, json, os, re, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
HERE = Path(__file__).resolve().parent
SENSORS = HERE.parent
APP = str(SENSORS / "festflow_sensor.py")
STATUS = SENSORS / "deploy_status.py"
SENSOR_ID = "senzor-test-necunoscut"

fails = 0
def check(ok, what):
    global fails
    print(("PASS " if ok else "FAIL ") + what); fails += 0 if ok else 1
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

# deploy.sh rulează pe Pi exact acest fișier, deci testul de mai jos acoperă ce vede omul.
deploy = (SENSORS / "deploy.sh").read_text()
check('"$VENV/bin/python" deploy_status.py' in deploy and "--exclude deploy_status" not in deploy,
      "deploy.sh prints its status line with deploy_status.py, which is copied to the Pi")

# API-ul fals nu cunoaște senzorul: răspunde 200 cu toate citirile respinse.
class Api(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        out = json.dumps({"accepted": 0, "duplicates": 0, "rejected": [
            {"id": r["id"], "reason": "unknown_sensor"} for r in body["readings"]]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
api = ThreadingHTTPServer(("127.0.0.1", 0), Api)
threading.Thread(target=api.serve_forever, daemon=True).start()

def unit(port, uplink):
    env = {k: v for k, v in os.environ.items() if not k.startswith("FESTFLOW_")}
    if uplink:
        env.update(FESTFLOW_API_URL=f"http://127.0.0.1:{api.server_address[1]}", FESTFLOW_TOKEN="t",
                   FESTFLOW_SENSOR_ID=SENSOR_ID)
    return subprocess.Popen([sys.executable, APP, "--simulate", "--mode", "gate", "--host", "127.0.0.1",
                             "--http-port", str(port), "--no-announce",
                             "--settings", str(Path(tempfile.mkdtemp()) / "settings.json")],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)

def status_line(port):
    """Ce face deploy.sh imediat după `systemctl restart`, aici pe alt port."""
    t0 = time.monotonic()
    out = subprocess.run([sys.executable, str(STATUS), f"http://127.0.0.1:{port}/data"],
                         capture_output=True, text=True, timeout=60, cwd=SENSORS)
    return out.returncode, out.stdout.strip(), time.monotonic() - t0

for uplink, expected in [(True, f"| Server: NU, senzor necunoscut pe server: {SENSOR_ID}"), (False, "| Server: nu e configurat")]:
    port = free_port()
    app = unit(port, uplink)
    try:
        code, line, took = status_line(port)
    finally:
        app.terminate(); app.wait(timeout=10)
    check(code == 0 and line.startswith("Mod: gate | Radar: da") and line.endswith(expected),
          f"right after the restart, deploy prints {expected!r} ({took:.1f} s): {line!r}")

# Dacă nimic nu pleacă în 15 s, rămâne „încă nimic trimis”; un serviciu care nu răspunde dă cod de ieșire 3.
sys.path.insert(0, str(SENSORS))
try:
    import deploy_status
except ImportError:
    deploy_status = None
if deploy_status:
    clock, polls = [0.0], []
    def sleep(s): clock[0] += s
    def fetch(url):
        polls.append(clock[0])
        return {"cfg": {"mode": "gate"}, "radar": {"ok": True, "fps": 10}, "laser": {"ok": True},
                "uplink": {"ok": None, "error": ""}}
    import io, contextlib
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = deploy_status.main("u", fetch=fetch, sleep=sleep, now=lambda: clock[0])
    check(code == 0 and out.getvalue().strip().endswith("| Server: încă nimic trimis") and polls[-1] - polls[0] == 15,
          f"still nothing sent after 15 s: 'încă nimic trimis' ({len(polls)} polls)")
    polls.clear(); out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = deploy_status.main("u", fetch=lambda url: polls.append(1), sleep=sleep, now=lambda: clock[0])
    check(code == 3 and out.getvalue() == "" and len(polls) == 20, "a service that never answers: exit 3 after 20 tries")
    # Un răspuns /data tăiat la mijloc (serviciul moare în timp ce răspunde) nu e o cădere: se mai încearcă.
    cut = socket.socket(); cut.bind(("127.0.0.1", 0)); cut.listen(1)
    def serve_cut():
        conn, _ = cut.accept(); conn.recv(4096)
        conn.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n{"cfg"'); conn.close()
    threading.Thread(target=serve_cut, daemon=True).start()
    try:
        got, crashed = deploy_status.fetch(f"http://127.0.0.1:{cut.getsockname()[1]}/data"), ""
    except Exception as e:
        got, crashed = "x", repr(e)
    cut.close()
    check(got is None and not crashed, f"a /data answer cut mid-body counts as no answer {crashed}")
else:
    check(False, "deploy_status.py can be imported")
api.shutdown()
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
