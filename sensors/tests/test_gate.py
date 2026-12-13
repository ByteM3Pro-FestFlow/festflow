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

def play(u, seconds, walkers, radar=True, laser=True, seen=None):
    """walkers: funcții de timp care întorc (x, y) sau None. seen: pe care îi vede radarul (implicit pe toți)."""
    t0 = now[0]
    while now[0] - t0 < seconds:
        pos = [p for p in (w(now[0] - t0) for w in walkers) if p]
        if radar:
            vis = pos if seen is None else [p for p in (w(now[0] - t0) for w in seen) if p]
            u.on_radar([{"i": i + 1, "x": int(x), "y": int(y), "s": 100, "r": 360} for i, (x, y) in enumerate(vis[:3])])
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

# ---- mai mulți oameni în aceeași întrerupere a razei ----
import gate
u = unit(); play(u, 5, [walk(-1500, 1500, y=500), walk(-1500, 1500, y=950)])
s = u.gate.snapshot()
check(counts(u) == (2, 0, 0) and s["groups"] == 1 and s["inferred"] == 0 and s["last"][0]["n"] == 2,
      f"two people side by side are two entries -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500, y=500), walk(-1500, 1500, y=950, start=0.3)])
check(counts(u) == (2, 0, 0), f"side by side, one half a step behind -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500, y=500), walk(1500, -1500, y=950)])
check(counts(u) == (1, 1, 0), f"one enters while another leaves: one entry and one exit -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500, y=400), walk(-1500, 1500, y=700), walk(-1500, 1500, y=1000)])
s = u.gate.snapshot()
check(counts(u) == (3, 0, 0) and s["saturated"], f"three abreast are three, and the count is marked as a minimum -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500, y=700)])
check(not u.gate.snapshot()["saturated"], "one person does not mark the count as a minimum")
u = unit(); play(u, 5, [walk(-1500, 1500, y=700), walk(-1500, 1500, y=780)])
check(counts(u) == (1, 0, 0), f"one person seen by the radar as two close targets counts once -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500, y=500), lambda t: (300, 950)])
check(counts(u) == (1, 0, 0), f"someone standing beside the beam is not added to the one who passes -> {counts(u)}")
def steps_in_and_back(t):                       # intră în rază, trece puțin de ea și se întoarce
    if t < 1.7: return (-1500 + t * 1000, 950)
    if t < 3.4: return (200 - (t - 1.7) * 1000, 950)
u = unit(); play(u, 6, [steps_in_and_back])
check(counts(u) == (0, 0, 0), f"someone who steps through the beam and comes back did not pass -> {counts(u)}")
u = unit(); play(u, 6, [walk(-1500, 1500, y=500, start=0.2), steps_in_and_back])
check(counts(u) == (1, 0, 0), f"...and is not added to the one who passes at the same time -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500)], radar=False)
check(u.gate.snapshot()["inferred"] == 1, "a pass the radar did not see is marked as inferred")
u = unit(laser=False); play(u, 5, [walk(-1500, 1500)], laser=False)
check(u.gate.snapshot()["inferred"] == 0, "radar only, no laser mounted: a pass tracked without a gap is not inferred")
u = unit(); play(u, 5, [walk(-1500, 1500)], laser=False)
check(counts(u) == (1, 0, 0) and u.gate.snapshot()["inferred"] == 1,
      f"laser mounted but silent: the radar still counts, and the pass is marked as inferred -> {counts(u)}")
u = unit(); play(u, 1.5, [lambda t: (0, 500), lambda t: (-300, 900), lambda t: (0, 1600)])
check(u.gate.snapshot()["now"] == 2, f"people in the passage right now: two, the third is behind it -> {u.gate.snapshot()['now']}")
# șir lipit, văzut de radar ca o singură țintă: oprit implicit, pornit aici cu un prag
first, second = walk(-1500, 1500), walk(-1500, 1500, start=0.45)
u = unit(); play(u, 5, [first, second], seen=[first])
check(counts(u) == (1, 0, 0), f"tight file with the rule off stays one pass -> {counts(u)}")
gate.TRAIN_MM = 700
u = unit(); play(u, 5, [first, second], seen=[first])
check(counts(u) == (2, 0, 0) and u.gate.snapshot()["inferred"] == 1, f"tight file with the rule on: two, the second inferred -> {counts(u)}")
u = unit(); play(u, 5, [walk(-1500, 1500)])
check(counts(u) == (1, 0, 0), f"one person with the rule on is still one -> {counts(u)}")
u = unit(); play(u, 10, [lingers])
check(u.gate.snapshot()["total"] == 1, f"standing in the beam with the rule on is still one -> {counts(u)}")
gate.TRAIN_MM = 0

# ---- doar radar (unitatea fără laser): mai mulți oameni deodată ----
import random
def radar_only(walkers, seconds=6, seed=None, jitter=80, lost=0.15, hz=10):
    """Fără laser. Cu `seed`, radarul e ca unul adevărat: 10 cadre pe secundă, ținte care tremură
    cu `jitter` mm, cadre pierdute și sloturi amestecate. Vede ±60° și cel mult trei ținte."""
    u = unit(laser=False)
    rng = random.Random(seed) if seed is not None else None
    t0 = now[0]
    while now[0] - t0 < seconds:
        pos = [p for p in (w(now[0] - t0) for w in walkers) if p and abs(p[0]) <= 1.7 * p[1] + 200]
        if rng:
            pos = [(x + rng.gauss(0, jitter), y + rng.gauss(0, jitter)) for x, y in pos if rng.random() >= lost]
            rng.shuffle(pos)
        u.on_radar([{"i": i + 1, "x": int(x), "y": int(y), "s": 100, "r": 360} for i, (x, y) in enumerate(pos[:3])])
        u.tick()
        now[0] += 1 / hz if rng else 0.05
    return u

def noisy(walkers, seeds=20):
    """Câte intrări și ieșiri ies în total din `seeds` rulări cu radar zgomotos."""
    total = [0, 0]
    for seed in range(seeds):
        c = counts(radar_only(walkers, seed=seed))
        total[0] += c[0]; total[1] += c[1]
    return tuple(total)

u = radar_only([walk(-1500, 1500, y=500), walk(-1500, 1500, y=950)])
s = u.gate.snapshot()
check(counts(u) == (2, 0, 0) and s["groups"] == 1 and s["last"][0]["n"] == 2 and s["inferred"] == 0,
      f"radar only: two people side by side are two entries, one group -> {counts(u)}")
u = radar_only([walk(-1500, 1500, y=500), walk(1500, -1500, y=950)])
check(counts(u) == (1, 1, 0), f"radar only: one enters while another leaves -> {counts(u)}")
u = radar_only([walk(-1500, 1500, start=s) for s in (0, 0.6, 1.2)])
check(counts(u) == (3, 0, 0), f"radar only: three in a file, 60 cm apart -> {counts(u)}")
u = radar_only([walk(-1500, 1500, y=700), walk(-1500, 1500, y=780)])
check(counts(u) == (1, 0, 0), f"radar only: one person seen as two close targets counts once -> {counts(u)}")
u = radar_only([walk(-1500, 1500, y=500), lambda t: (300, 950)])
check(counts(u) == (1, 0, 0), f"radar only: someone standing beside the line is not added -> {counts(u)}")
u = radar_only([walk(-1500, 1500, y=350), walk(-1500, 1500, y=800), walk(-1500, 1500, y=1250)])
check(counts(u) == (3, 0, 0) and u.gate.snapshot()["saturated"],
      f"radar only: three abreast are three, and the count is marked as a minimum -> {counts(u)}")

# aceleași treceri, cu radar zgomotos; pragurile lasă loc pentru o trecere pierdută din douăzeci
got = noisy([walk(-1500, 1500, y=700), walk(1500, -1500, y=700)])
check(got[0] >= 19 and got[1] >= 19 and got[0] <= 20 and got[1] <= 20,
      f"noisy radar: two people crossing each other at the same distance keep their own tracks -> {got} of (20, 20)")
got = noisy([walk(-1500, 1500, y=600), walk(1500, -1500, y=800)])
check(got[0] >= 19 and got[1] >= 19, f"noisy radar: crossing each other 20 cm apart -> {got} of (20, 20)")
got = noisy([walk(-1500, 1500, y=400), walk(-1500, 1500, y=450, start=0.6), walk(1500, -1500, y=900, start=0.2)])
check(38 <= got[0] <= 40 and 19 <= got[1] <= 20, f"noisy radar: two entering one behind the other while one leaves -> {got} of (40, 20)")
got = noisy([walk(-1500, 1500, start=s) for s in (0, 0.6, 1.2)])
check(57 <= got[0] <= 60, f"noisy radar: a file of three, 60 cm apart -> {got[0]} of 60")
got = noisy([walk(-1500, 1500, y=500), walk(-1500, 1500, y=950)])
check(38 <= got[0] <= 40, f"noisy radar: two side by side -> {got[0]} of 40")
got = noisy([walk(-1500, 1500)])
check(got == (20, 0), f"noisy radar: one person is exactly one -> {got}")
got = noisy([sways], seeds=5)
check(got == (0, 0), f"noisy radar: someone swaying next to the unit is still not counted -> {got}")

def leaves_view(t):                             # trece de linie și iese din raza radarului la 25 cm după ea
    if t < 1.75: return (-1500 + t * 1000, 600)
u = radar_only([leaves_view])
s = u.gate.snapshot()
check(counts(u) == (1, 0, 0) and s["inferred"] == 1,
      f"radar only: lost just past the line while still walking: a pass, marked as inferred -> {counts(u)}")
def stops_short(t):                             # dispare la 10 cm înaintea liniei
    if t < 1.4: return (-1500 + t * 1000, 600)
u = radar_only([stops_short])
check(counts(u) == (0, 0, 0), f"radar only: lost before the line is not a pass -> {counts(u)}")
def gap_in_the_middle(t):                       # radarul îl pierde 0,4 s chiar în dreptul liniei
    if not 1.3 < t < 1.7: return walk(-1500, 1500)(t)
u = radar_only([gap_in_the_middle])
s = u.gate.snapshot()
check(counts(u) == (1, 0, 0) and s["inferred"] == 1,
      f"radar only: a pass with a gap in the track is counted once and marked as inferred -> {counts(u)}")
print("\nALL PASSED" if not fails else f"\n{fails} FAILED"); sys.exit(1 if fails else 0)
