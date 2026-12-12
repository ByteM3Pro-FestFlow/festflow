"""Numărătoarea de la poartă, cu ceas fals.  Rulare: python3 tests/test_gate.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import festflow_sensor as fs

fails = 0
def check(ok, what):
    global fails
    print(("PASS " if ok else "FAIL ") + what); fails += 0 if ok else 1

now = [0.0]
def unit(laser=True, **cfg):
    u = fs.Unit({**fs.DEFAULT_CFG, **cfg}, clock=lambda: now[0])
    u.gate.wall = lambda: now[0]
    if laser:
        u.set_laser_present()
    return u

def play(u, seconds, walkers, radar=True, laser=True):
    """walkers: funcții de timp care întorc (x, y) sau None."""
    t0 = now[0]
    while now[0] - t0 < seconds:
        pos = [p for p in (w(now[0] - t0) for w in walkers) if p]
        if radar:
            u.on_radar([{"i": i + 1, "x": int(x), "y": int(y), "s": 100, "r": 360} for i, (x, y) in enumerate(pos[:3])])
        if laser:
            u.on_laser(min((int(y) for x, y in pos if abs(x) < 180), default=9999))
        u.tick()
        now[0] += 0.05

def walk(x0, x1, y=700, start=0.0, speed=1000):
    def at(t):
        d = (t - start) * speed
        if d < 0 or d > abs(x1 - x0):
            return None
        return (x0 + d if x1 > x0 else x0 - d, y)
    return at

def counts(u):
    s = u.gate.snapshot()
    return (s["in"], s["out"], s["unknown"])

u = unit(); play(u, 5, [walk(-1500, 1500)])
check(counts(u) == (1, 0, 0), f"left to right is one entry -> {counts(u)}")
u = unit(); play(u, 5, [walk(1500, -1500)])
check(counts(u) == (0, 1, 0), f"right to left is one exit -> {counts(u)}")
u = unit(gate_swap=1); play(u, 5, [walk(-1500, 1500)])
check(counts(u) == (0, 1, 0), f"swap flips the direction -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500), walk(-1500, 1500, start=1.0)])
check(counts(u) == (2, 0, 0), f"two people one after the other -> {counts(u)}")
def lingers(t):
    if t < 1.5: return (-1500 + t * 1000, 700)
    if t < 7: return (0, 700)
    if t < 8.5: return ((t - 7) * 1000, 700)
u = unit(); play(u, 10, [lingers])
s = u.gate.snapshot()
check(s["total"] == 1, f"someone standing in the beam counts once -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500)], radar=False)
check(counts(u) == (0, 0, 1), f"laser without radar: direction unknown -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500, y=1500)])
check(counts(u) == (0, 0, 0), f"behind the passage width: not counted -> {counts(u)}")
u = unit(laser=False); play(u, 5, [walk(-1500, 1500)], laser=False)
check(counts(u) == (1, 0, 0), f"radar only: crossing the line counts once -> {counts(u)}")
def turns_back(t):
    if t < 1.3: return (-1500 + t * 1000, 700)
    if t < 2.6: return (-200 - (t - 1.3) * 1000, 700)
u = unit(laser=False); play(u, 4, [turns_back], laser=False)
check(counts(u) == (0, 0, 0), f"radar only: turning back before the line -> {counts(u)}")
import math
def sways(t):                                   # stă la 40 cm de unitate și se mișcă, ca la masă
    return (150 + 400 * math.sin(2 * math.pi * t / 6), 400)
u = unit(laser=False); play(u, 20, [sways], laser=False)
check(counts(u) == (0, 0, 0), f"radar only: someone swaying next to the unit is not counted -> {counts(u)}")
u = unit(laser=False); play(u, 25, [walk(-700, 700, y=600, speed=60)], laser=False)
check(counts(u) == (0, 0, 0), f"radar only: drifting slowly across (6 cm/s) is not a pass -> {counts(u)}")
u = unit(laser=False); play(u, 8, [walk(-1500, 1500, speed=400)], laser=False)
check(counts(u) == (1, 0, 0), f"radar only: a slow walker (0.4 m/s) still counts -> {counts(u)}")
def waits_then_walks(t):
    if t < 5: return (-700, 700)
    if t < 7.4: return (-700 + (t - 5) * 1000, 700)
u = unit(laser=False); play(u, 9, [waits_then_walks], laser=False)
check(counts(u) == (1, 0, 0), f"radar only: standing a while, then walking across counts once -> {counts(u)}")
u = unit(); now[0] += 1; u.on_laser(9999); u.on_laser(500); now[0] += 0.05; u.on_laser(9999)
for _ in range(20): now[0] += 0.05; u.on_laser(9999); u.tick()
check(counts(u) == (0, 0, 0), f"a single noisy laser reading is ignored -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500)]); u.reset()
check(counts(u) == (0, 0, 0) and u.gate.snapshot()["last"] == [], "reset clears the totals")
u = unit(); u.set_cfg({"gate_w": "99999", "mode": "nope", "gate_swap": "x"})
check(u.cfg["gate_w"] == 1900 and u.cfg["mode"] == "gate" and u.cfg["gate_swap"] == 0, "bad /set values clamped or ignored")
u = unit(); u.set_cfg({"mode": "bar"}); play(u, 2, [walk(-1500, 1500)])
check(counts(u) == (0, 0, 0) and "bar" in u.snapshot() and not u.healthy(), "bar mode does not count or report the gate")
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
