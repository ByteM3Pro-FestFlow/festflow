"""Anunțul Bonjour: aplicația găsește unitatea fără adresă.  Rulare: python3 tests/test_advertise.py (cere zeroconf)"""
import signal, socket, subprocess, sys, tempfile, time, uuid
from pathlib import Path
from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
raise RuntimeError("ci proof: import-time failure")
HERE = Path(__file__).resolve().parent
APP = str(HERE.parent / "festflow_sensor.py")
SERVICE = "_festflow-senzor._tcp.local."

fails = 0
def check(ok, what):
    global fails
    print(("PASS " if ok else "FAIL ") + what); fails += 0 if ok else 1
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

sensor_id = f"senzor-test-{uuid.uuid4().hex[:6]}"      # numai al acestui test
port = free_port()
found, gone = {}, set()

class Listener(ServiceListener):
    # Doar se notează numele: o căutare blocantă aici ar ține pe loc firul bibliotecii.
    def add_service(self, zc, type_, name):
        found.setdefault(name, None)
    def update_service(self, zc, type_, name):
        pass
    def remove_service(self, zc, type_, name):
        gone.add(name)

def txt_of(name):
    info = zc.get_service_info(SERVICE, name, timeout=3000)
    return {k.decode(): (v or b"").decode() for k, v in info.properties.items()} if info else {}

zc = Zeroconf()
ServiceBrowser(zc, SERVICE, Listener())
app = subprocess.Popen([sys.executable, APP, "--simulate", "--host", "127.0.0.1", "--http-port", str(port),
                        "--sensor-id", sensor_id, "--settings", str(Path(tempfile.mkdtemp()) / "s.json")],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
try:
    mine = None
    for _ in range(60):
        for name in list(found):
            if found[name] is None:
                found[name] = txt_of(name)
        mine = next((n for n, t in found.items() if t and t.get("id") == sensor_id), None)
        if mine: break
        time.sleep(0.25)
    check(mine is not None, "the unit announces itself as _festflow-senzor._tcp")
    t = found.get(mine) or {}
    check(t.get("addr") == "127.0.0.1" and t.get("port") == str(port) and t.get("host", "").endswith(".local"),
          f"the announcement carries the address the app connects to ({t.get('addr')}:{t.get('port')})")
    app.send_signal(signal.SIGTERM); app.wait(timeout=10)
    for _ in range(40):
        if mine in gone: break
        time.sleep(0.25)
    check(mine in gone, "stopping the unit withdraws the announcement")
finally:
    if app.poll() is None: app.kill()
    zc.close()
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
