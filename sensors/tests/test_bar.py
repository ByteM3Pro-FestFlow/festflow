"""Parserul radarului și logica cozii, fără hardware.  Rulare: python3 tests/test_bar.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bar, drivers

fails = 0
def check(ok, what):
    global fails
    print(('PASS ' if ok else 'FAIL ') + what); fails += 0 if ok else 1

# ---------- parser: datasheet frame split across reads, garbage, ACK ----------
got = []
r = drivers.LD2450(got.append)
frame = bytes([0xAA,0xFF,0x03,0x00, 0x0E,0x03,0xB1,0x86,0x10,0x00,0x40,0x01] + [0]*16 + [0x55,0xCC])
ack = bytes([0xFD,0xFC,0xFB,0xFA,0x0C,0x00,0xA0,0x01,0x00,0x00,0x00,0x01,0x07,0x01,0x16,0x15,0x09,0x22,0x04,0x03,0x02,0x01])
stream = b'\x12\xAA\x55' + frame + ack + frame[:13]
for i in range(0, len(stream), 7): r.feed(stream[i:i+7])
r.feed(frame[13:])
check(len(got) == 2, "two data frames parsed across split reads")
t = got[0][0]
check((t['x'], t['y'], t['s'], t['r']) == (-782, 1713, -16, 320), "datasheet target: x=-782 y=1713 speed=-16 res=320")
check(len(got[0]) == 1, "empty slots dropped")
st, data = r.acks[0xA0]
check(st == 0 and "V%d.%02X.%02X%02X%02X%02X" % (data[3], data[2], data[7], data[6], data[5], data[4]) == "V1.07.22091516",
      "version reply decoded as V1.07.22091516")

# ---------- queue logic: same scenarios as the Arduino test ----------
now = [0.0]
tr = bar.QueueTracker({'hw': 800, 'len': 4500, 'spot': 900, 'hold': 60, 'svc': 20}, clock=lambda: now[0])
tr.laser_present = True
class P:
    def __init__(s, x, y): s.x, s.y, s.v, s.present, s.seen = x, y, 0.0, False, True
A, B, C, D = P(50, 4000), P(-80, 4000), P(120, 4000), P(0, 3000)
def move(p, target, dt=0.1):
    d = target - p.y
    if abs(d) < 1: p.v = 0; return
    s = max(-1000*dt, min(1000*dt, d)); p.y += s; p.v = s/dt/10
def run(until, script):
    while now[0] < until:
        script(now[0])
        people = [p for p in (A, B, C, D) if p.present]
        tr.on_radar([{'i': k+1, 'x': int(p.x), 'y': int(p.y), 's': int(round(p.v)), 'r': 360}
                     for k, p in enumerate([p for p in people if p.seen][:3])])
        near = min((p.y for p in people), default=9999)
        tr.on_laser(int(near) if near < 1300 else 9999)
        for _ in range(2): now[0] += 0.05; tr.tick()
def states(s): return sorted(p['st'] for p in s['p'])

def ph1(t):
    A.present = True; move(A, 600)
    if t > 2: B.present = True; move(B, 1500)
    if t > 7: B.seen = False
    if t > 4: C.present = True; move(C, 2200)
run(9, ph1); s = tr.snapshot()
check(s['q'] == 3 and states(s) == ['c', 'h', 's'], f"t=9s: 3 in queue (ordering, remembered, standing) -> q={s['q']} {states(s)}")
def ph2(t):
    if t > 12: A.present = False
    if t > 13: B.seen = True; move(B, 700)
    if t > 13.5: move(C, 1500)
run(16, ph2); s = tr.snapshot()
check(s['served'] == 1 and 7.5 < s['avg'] < 10, f"A served after ~9 s (avg {s['avg']})")
check(s['q'] == 2 and 'h' not in states(s), f"t=16s: B ordering, C standing, no stale remembered -> {states(s)}")
run(18, lambda t: setattr(C, 'seen', not t > 17)); s = tr.snapshot()
check(s['q'] == 2 and 'h' in states(s), "C remembered after the radar lost them")
tr.cfg['hold'] = 5
run(24, lambda t: None); s = tr.snapshot()
check(s['q'] == 1, "remembered C forgotten after 5 s")
def ph4(t):
    D.present = True; move(D, 4800)
    if D.y > 4400: D.seen = False
run(30, ph4); s = tr.snapshot()
check(s['q'] == 1, "person walking out of the zone is not remembered")
tr.cfg['hold'] = 60; D.x, D.y, D.v, D.seen = 60, 2000, 0, True
run(33, lambda t: setattr(D, 'seen', not t > 31)); s = tr.snapshot()
check('h' in states(s), "F standing at 2.0 m remembered")
def ph5(t):
    if t > 33.5: move(D, 1350); D.seen = D.y < 1450
run(36, ph5); s = tr.snapshot()
check(s['q'] == 2 and 'h' not in states(s), f"late pick-up after stepping forward: no double count -> q={s['q']} {states(s)}")
tr.reset(); check(tr.snapshot()['served'] == 0, "reset clears served")
print('\nALL PASSED' if not fails else f'\n{fails} FAILED'); sys.exit(1 if fails else 0)
