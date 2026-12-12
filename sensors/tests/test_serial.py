"""Capăt la capăt, prin pyserial pe un pseudo-terminal, plus API-ul pentru aplicație (Linux/macOS).
Rulare: python3 tests/test_serial.py   (cere pyserial)"""
import json, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fake_radar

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

port = fake_radar.start()
chk = subprocess.run([sys.executable, APP, "--check", "--no-laser", "--port", port, "--baud", BAUD], capture_output=True, text=True, timeout=60)
check(chk.returncode == 0 and "Firmware V1.07.22091516" in chk.stdout, "--check finds frames and reads the firmware")

http = free_port()
settings = Path(tempfile.mkdtemp()) / "settings.json"
app = subprocess.Popen([sys.executable, APP, "--mode", "bar", "--host", "127.0.0.1", "--port", port, "--baud", BAUD, "--no-laser", "--http-port", str(http), "--settings", str(settings)],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
try:
    time.sleep(5)
    base = f"http://127.0.0.1:{http}"
    d = get(base + "/data")
    check(d["radar"]["ok"] and d["radar"]["fw"] == "V1.07.22091516" and d["bar"]["q"] == 1 and d["bar"]["p"][0]["st"] in "ms",
          "/data: radar live, one person in the bar queue")
    s = get(base + "/set?spot=700&hold=9999")
    check(s["cfg"]["spot"] == 700 and s["cfg"]["hold"] == 600, "/set applies and clamps values")
    check(json.loads(settings.read_text())["spot"] == 700, "/set saves settings.json")
    check(get(base + "/reset")["bar"]["served"] == 0, "/reset works")
    g = get(base + "/set?mode=gate")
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
