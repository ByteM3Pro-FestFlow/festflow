"""Capăt la capăt, prin pyserial pe un pseudo-terminal, plus API-ul pentru aplicație (Linux/macOS).
Rulare: python3 tests/test_serial.py   (cere pyserial)"""
import json, os, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import fake_radar
from festflow_sensor import authorized

APP = str(HERE.parent / "festflow_sensor.py")
# Pseudo-terminalele din macOS refuză 256000 baud; pe Pi rămâne viteza radarului.
BAUD = "115200" if sys.platform == "darwin" else "256000"
fails = 0
def check(ok, what):
    global fails
    print(("PASS " if ok else "FAIL ") + what); fails += 0 if ok else 1
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]
def get(url):
    return json.loads(urllib.request.urlopen(url, timeout=3).read())
KEY = "k7p2-x9qm-4hdt"
def post(url, key=KEY):
    """Întoarce (cod, json); schimbările merg doar prin POST, cu cheia în antet."""
    headers = {"X-Festflow-Key": key} if key is not None else {}
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, data=b"", method="POST", headers=headers), timeout=3)
        return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")

check(authorized("", None, "127.0.0.1") and authorized("", None, "::1"), "no key set: the Pi itself may change settings")
check(not authorized("", None, "192.168.1.50"), "no key set: nobody else on the network may")
check(authorized(KEY, KEY, "192.168.1.50"), "with a key: the right key from the network works")
check(not authorized(KEY, None, "127.0.0.1") and not authorized(KEY, "wrong", "192.168.1.50"),
      "with a key: a missing or wrong key is refused, even locally")

port = fake_radar.start()
chk = subprocess.run([sys.executable, APP, "--check", "--no-laser", "--port", port, "--baud", BAUD], capture_output=True, text=True, timeout=60)
check(chk.returncode == 0 and "Firmware V1.07.22091516" in chk.stdout, "--check finds frames and reads the firmware")

http = free_port()
settings = Path(tempfile.mkdtemp()) / "settings.json"
env = {**os.environ, "FESTFLOW_KEY": KEY}
env.pop("FESTFLOW_API_URL", None); env.pop("FESTFLOW_TOKEN", None)
app = subprocess.Popen([sys.executable, APP, "--mode", "bar", "--host", "127.0.0.1", "--port", port, "--baud", BAUD, "--no-laser", "--http-port", str(http), "--settings", str(settings), "--no-announce"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
try:
    time.sleep(5)
    base = f"http://127.0.0.1:{http}"
    d = get(base + "/data")
    check(d["radar"]["ok"] and d["radar"]["fw"] == "V1.07.22091516" and d["bar"]["q"] == 1 and d["bar"]["p"][0]["st"] in "ms",
          "/data: radar live, one person in the bar queue")
    try:
        urllib.request.urlopen(base + "/set?spot=700", timeout=3)
        check(False, "GET /set is refused")
    except urllib.error.HTTPError as e:
        check(e.code == 405, "GET /set is refused")
    code, _ = post(base + "/set?spot=700", key=None)
    check(code == 401 and get(base + "/data")["cfg"]["spot"] != 700, "POST /set without the key: 401, nothing changes")
    code, _ = post(base + "/reset", key="wrong")
    check(code == 401, "POST /reset with a wrong key: 401")
    code, s = post(base + "/set?spot=700&hold=9999")
    check(code == 200 and s["cfg"]["spot"] == 700 and s["cfg"]["hold"] == 600, "/set applies and clamps values")
    check(json.loads(settings.read_text())["spot"] == 700, "/set saves settings.json")
    code, r = post(base + "/reset")
    check(code == 200 and r["bar"]["served"] == 0, "/reset works")
    code, g = post(base + "/set?mode=gate")
    check(g["cfg"]["mode"] == "gate" and g["gate"]["total"] == 0, "/set switches to gate mode")
    check(d["radar"]["t"] and d["radar"]["t"][0]["y"] == 2500 and set(d["radar"]["t"][0]) == {"x", "y", "s"},
          "/data: raw radar targets for the sensor view")
    try:
        urllib.request.urlopen(base + "/", timeout=3)
        check(False, "only /data, /set and /reset answer")
    except urllib.error.HTTPError as e:
        check(e.code == 404, "only /data, /set and /reset answer")
finally:
    app.terminate(); app.wait(timeout=5)
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
