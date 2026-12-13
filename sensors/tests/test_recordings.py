"""Înregistrări reluate prin logica de numărare: testele de aur ale senzorului.

    python3 tests/test_recordings.py                  rulează testele
    python3 tests/test_recordings.py --make-samples   refă înregistrările simulate din tests/recordings/

1. O scenă simulată, numărată „live” și înregistrată în același timp, dă aceleași cifre la reluare.
2. Fiecare înregistrare din tests/recordings/ cu `expect` dă exact cifrele acceptate. Dacă o
   schimbare din gate.py sau bar.py le schimbă, testul pică: ori e o greșeală, ori schimbarea
   e voită și înregistrarea se acceptă din nou cu --replay FILE --accept.
"""
import gzip, random, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import drivers, recording, simulate
from festflow_sensor import DEFAULT_CFG, Unit
drivers.QUIET = True

RECORDINGS = HERE / "recordings"
APP = str(HERE.parent / "festflow_sensor.py")
fails = 0
def check(ok, what):
    global fails
    print(("PASS " if ok else "FAIL ") + what); fails += 0 if ok else 1


def live(mode, seconds, seed, path, change_at=None, note=""):
    """Scena simulată pe un ceas simulat, cu ordinea din festflow_sensor; dă ce arăta /data la sfârșit."""
    random.seed(seed)
    now = [0.0]
    unit = Unit(dict(DEFAULT_CFG, mode=mode), clock=lambda: now[0])
    unit.set_laser_present()
    unit.recorder = recording.Recorder(path, unit.cfg, laser=True, clock=lambda: now[0], note=note)
    scene = (simulate.GateCrowd if mode == "gate" else simulate.BarQueue)(unit.cfg, now=0.0)
    steps = int(seconds / simulate.DT)
    for k in range(steps):
        now[0] = round(k * simulate.DT, 6)
        unit.tick()
        if change_at and k == int(change_at[0] / simulate.DT):
            unit.set_cfg(change_at[1])             # ca un reglaj din aplicație
        targets, mm = scene.step(now[0])
        unit.on_radar(targets)
        unit.on_laser(mm)
    t, end = now[0], now[0] + recording.DRAIN_S
    while t <= end:
        now[0] = t
        unit.tick()
        t = round(t + recording.TICK_S, 6)
    unit.recorder.close()
    return unit.snapshot()


def make_samples():
    RECORDINGS.mkdir(exist_ok=True)
    for mode, seed in (("gate", 7), ("bar", 11)):
        path = RECORDINGS / f"sim-{mode}.jsonl.gz"
        live(mode, 90, seed, path, note=f"Simulat (simulate.py, seed {seed}), nu de la senzori reali.")
        header, snapshot = recording.replay(path, Unit)
        header["expect"] = recording.counts(snapshot)
        recording.rewrite_header(path, header)
        print(f"{path.name}: {header['expect']}  ({path.stat().st_size // 1024} KiB)")


if "--make-samples" in sys.argv:
    make_samples(); sys.exit(0)

tmp = Path(tempfile.mkdtemp())

# 1. Reluarea dă exact ce s-a numărat live, și pe poartă, și la bar, cu reglaje schimbate pe drum.
gate_snap = live("gate", 120, 3, tmp / "gate.jsonl.gz", change_at=(60, {"gate_w": 1300}))
gate_live = recording.counts(gate_snap)
_, snap = recording.replay(tmp / "gate.jsonl.gz", Unit)
# `at` din ultimele treceri este ora reală la care s-a numărat, alta la reluare: se compară sensul și grupul.
passes = lambda s: [(p["dir"], p["n"]) for p in s["gate"]["last"]]
check(gate_live["total"] >= 20 and recording.counts(snap) == gate_live and passes(snap) == passes(gate_snap),
      f"gate: the replay counts exactly what was counted live ({gate_live})")
check(snap["cfg"]["gate_w"] == 1300, "a setting changed during the recording is replayed")
bar_snap = live("bar", 120, 5, tmp / "bar.jsonl")
_, snap = recording.replay(tmp / "bar.jsonl", Unit)
check(bar_snap["bar"]["q"] >= 1 and snap["bar"] == bar_snap["bar"],
      f"bar: the replay ends in exactly the live state (queue {bar_snap['bar']['q']}, served {bar_snap['bar']['served']})")

# 2. Un .gz neînchis (Pi scos din priză) se citește până unde s-a scris.
raw = (tmp / "gate.jsonl.gz").read_bytes()
(tmp / "cut.jsonl.gz").write_bytes(raw[: len(raw) * 2 // 3])
header, events = recording.read(tmp / "cut.jsonl.gz")
check(header["mode"] == "gate" and 0 < len(events), f"a cut-off recording still reads ({len(events)} readings)")

# 3. Linia de comandă: --replay arată cifrele, --truth și --accept le scriu în antet.
copy = tmp / "cli.jsonl.gz"
shutil.copy(tmp / "gate.jsonl.gz", copy)
out = subprocess.run([sys.executable, APP, "--replay", str(copy), "--truth", "in=30,out=20", "--accept"],
                     capture_output=True, text=True, timeout=60)
header, _ = recording.read(copy)
check(out.returncode == 0 and "Counted now" in out.stdout and "total error" in out.stdout,
      "--replay prints the counts and the error against the hand count")
check(header["expect"] == gate_live and header["truth"] == {"in": 30, "out": 20}, "--accept and --truth are saved in the header")

# 4. Testele de aur: fiecare înregistrare din tests/recordings/ dă exact cifrele acceptate.
golden = sorted(p for p in RECORDINGS.glob("*.jsonl*")) if RECORDINGS.exists() else []
check(len(golden) >= 2, f"there are golden recordings ({len(golden)})")
for path in golden:
    header, snap = recording.replay(path, Unit)
    got = recording.counts(snap)
    if "expect" not in header:
        check(False, f"{path.name}: accepted with --replay {path.name} --accept"); continue
    check(all(got.get(k) == v for k, v in header["expect"].items()),
          f"{path.name}: replay gives the accepted numbers {header['expect']} (got {got})")

shutil.rmtree(tmp, ignore_errors=True)
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
