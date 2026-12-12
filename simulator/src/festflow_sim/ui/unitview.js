// What the sensor unit at a stand sees: its radar, from above, and its laser.
//
// The unit (`sensors/`, bar mode) sits on the counter and looks along the line. Its
// radar (HLK-LD2450) reports at most three people, up to 6 m, within ±60°; its laser
// (VL53L0X) measures one distance, straight ahead, up to 2 m. `UnitScene` is the head
// of the stand's line as that unit would see it, after `BarQueue` in
// `sensors/simulate.py`: people stand a step apart, the one at the counter leaves at
// the stand's pace, the rest step up, and the radar loses some of those who stand
// still. `drawUnitView` draws it like the "De sus" card of the sensor's iPhone app.
//
// The scene runs in simulated time, so it stops with the clock and keeps the stand's
// pace at any speed. Nothing here touches the DOM except `drawUnitView`.

import { FONT, T, alpha } from "./theme.js";

export const UNIT = {
  hw: 800, // half the width of the counted zone, mm
  len: 4500, // its length along the line, mm
  spot: 900, // the laser sees the person at the counter below this, mm
  radarTargets: 3,
  radarRangeMM: 6000,
  radarHalfFovDeg: 60,
  laserRangeMM: 2000,
  noTargetMM: 9999, // the laser sees nothing in range
};

const DT = 0.05; // simulated seconds per step, as on the unit
const GAP = 650; // mm between two people in line
const WALK = 1000; // mm/s
const ZONE_PEOPLE = 6; // how many fit in the counted zone
const ENTER_Y = UNIT.len + 600; // a newcomer walks in from behind the zone
const LASER_SEES = 1300; // mm: the person at the counter or the one stepping up
const MAX_STEPS = 600; // per call: after a long jump of the clock only the last 30 s are played
const EDGE = Math.tan((UNIT.radarHalfFovDeg * Math.PI) / 180);

function hash(text) {
  let hv = 2166136261;
  for (let i = 0; i < text.length; i++) hv = Math.imul(hv ^ text.charCodeAt(i), 16777619);
  return hv >>> 0;
}

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let x = Math.imul(a ^ (a >>> 15), 1 | a);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

function slotY(k) {
  return k === 0 ? UNIT.spot * 0.6 : UNIT.spot + 250 + (k - 1) * GAP;
}

/**
 * The line a stand hands to its unit: `queue` people waiting, `open`, and `pace`, the
 * simulated seconds one person spends at the head of the line.
 */
export function standLine(queue, servers, serviceS, open) {
  const busy = Math.max(1, Math.min(servers, queue));
  return { queue: open ? queue : 0, open, pace: Math.max(1, serviceS / busy) };
}

export class UnitScene {
  /** `seed`: the sensor's id, so a stand shows the same people on every machine. */
  constructor(seed) {
    this.rand = mulberry32(hash(String(seed)));
    this.t = null;
    this.people = []; // in line, head first
    this.leaving = []; // served, walking off to the side
    this.served = 0;
    this.headSince = null; // since when the head stands at the counter
    this.serveAfter = 0;
    this.targets = [];
    this.mm = UNIT.noTargetMM;
  }

  _person(y, standing) {
    const p = { x: (this.rand() - 0.5) * 500, y, v: 0, stillSince: null, loseAfter: null };
    if (standing) {
      p.stillSince = this.t - this.rand() * 4;
      p.loseAfter = this._loseAfter();
    }
    return p;
  }

  /** The radar loses most people a few seconds after they stop; some it keeps. */
  _loseAfter() {
    return this.rand() < 0.6 ? 3 + 3 * this.rand() : Infinity;
  }

  /** Start at simulated second `t` with the line already standing. */
  reset(t, line) {
    this.t = t;
    this.people = [];
    this.leaving = [];
    const n = Math.min(line.queue, ZONE_PEOPLE);
    for (let k = 0; k < n; k++) this.people.push(this._person(slotY(k), true));
    this.headSince = n ? t - this.rand() * line.pace * 0.5 : null;
    this.serveAfter = this._dwell(line);
    this._sense();
  }

  _dwell(line) {
    return line.pace * (0.75 + 0.5 * this.rand());
  }

  /** Play the scene up to simulated second `t`. */
  advance(t, line) {
    if (this.t === null || t < this.t - 5) return this.reset(t, line); // a new run
    let steps = Math.floor((t - this.t) / DT);
    if (steps <= 0) return;
    if (steps > MAX_STEPS) {
      this.t = t - MAX_STEPS * DT;
      steps = MAX_STEPS;
    }
    for (let i = 0; i < steps; i++) this._step(line);
  }

  _step(line) {
    this.t += DT;
    const now = this.t;
    const people = this.people;
    if (!line.open && people.length) {
      // the stand closed: whoever waited walks off
      for (const p of people) this._leave(p);
      people.length = 0;
      this.headSince = null;
    }
    const head = people[0];
    if (head && head.y < UNIT.spot && head.v === 0) {
      if (this.headSince === null) this.headSince = now;
      if (now - this.headSince >= this.serveAfter) {
        this._leave(people.shift());
        this.served += 1;
        this.headSince = null;
        this.serveAfter = this._dwell(line);
      }
    }
    const want = Math.min(line.queue, ZONE_PEOPLE);
    const last = people[people.length - 1];
    if (people.length < want && (!last || last.y <= ENTER_Y - GAP)) people.push(this._person(ENTER_Y, false));

    for (let k = 0; k < people.length; k++) {
      const p = people[k];
      const d = slotY(k) - p.y;
      if (Math.abs(d) > 15) {
        const step = Math.max(-WALK * DT, Math.min(WALK * DT, d));
        p.y += step;
        p.v = step / DT / 10; // cm/s, negative = coming closer
        p.stillSince = null;
        p.loseAfter = null;
      } else {
        p.v = 0;
        if (p.stillSince === null) p.stillSince = now;
        if (p.loseAfter === null) p.loseAfter = this._loseAfter();
      }
    }
    for (const p of this.leaving) p.x += p.side * WALK * DT;
    this.leaving = this.leaving.filter((p) => Math.abs(p.x) <= UNIT.hw + 900);
    this._sense();
  }

  _leave(p) {
    p.side = p.x < 0 ? -1 : 1;
    this.leaving.push(p);
  }

  /** The radar frame and the laser distance of this instant. */
  _sense() {
    const now = this.t;
    const inFan = (p) => p.y > 0 && p.y <= UNIT.radarRangeMM && Math.abs(p.x) <= EDGE * p.y;
    const seen = [];
    for (const p of this.leaving) if (inFan(p)) seen.push({ x: p.x, y: p.y, s: 0 });
    for (const p of this.people) {
      const lost = p.stillSince !== null && p.loseAfter !== null && now - p.stillSince >= p.loseAfter;
      if (!lost && inFan(p)) seen.push({ x: p.x, y: p.y, s: p.v });
    }
    this.targets = seen
      .slice(0, UNIT.radarTargets)
      .map((p, i) => ({ i: i + 1, x: Math.round(p.x), y: Math.round(p.y), s: Math.round(p.s) }));
    let nearest = UNIT.noTargetMM;
    for (const p of this.people) nearest = Math.min(nearest, p.y);
    this.mm = nearest < LASER_SEES ? Math.round(nearest) : UNIT.noTargetMM;
  }

  /** What the unit reads now: `{targets: [{i, x, y, s}], mm}`, in mm and cm/s. */
  frame() {
    return { targets: this.targets, mm: this.mm };
  }
}

// ---------------------------------------------------------------- drawing

// The people the radar sees are plain white marks, the laser is the view's one accent.
const COLOR = {
  fan: alpha(T.dim, 0.07),
  grid: T.line,
  label: T.faint,
  zone: alpha(T.dim, 0.7),
  spot: alpha(T.brand, 0.12),
  laserHit: alpha(T.brand, 0.5),
  laserFree: alpha(T.brand, 0.1),
  target: T.text,
  targetEdge: T.bg,
  unit: T.text,
};
const LABEL_FONT = `10.5px ${FONT}`;

/**
 * Draw the radar from above on a `w` × `h` canvas (CSS pixels): the unit at the bottom,
 * its ±60° fan up to 6 m, the counted zone, the laser's cone and the people the radar
 * sees. `trail` holds earlier radar frames, oldest first.
 */
export function drawUnitView(ctx, w, h, frame, trail = []) {
  const far = UNIT.radarRangeMM;
  const half = UNIT.radarHalfFovDeg;
  const scale = Math.min((h - 16) / far, (w / 2 - 6) / (far * Math.sin((half * Math.PI) / 180)));
  const ox = w / 2;
  const oy = h - 8;
  const pt = (x, y) => [ox + x * scale, oy - y * scale];
  const polar = (mm, deg) => pt(mm * Math.sin((deg * Math.PI) / 180), mm * Math.cos((deg * Math.PI) / 180));
  const arc = (mm, from, to) => {
    for (let deg = from; deg <= to; deg += 2) ctx.lineTo(...polar(mm, deg));
  };

  ctx.clearRect(0, 0, w, h);
  ctx.lineJoin = "round";

  ctx.beginPath();
  ctx.moveTo(ox, oy);
  arc(far, -half, half);
  ctx.closePath();
  ctx.fillStyle = COLOR.fan;
  ctx.fill();

  ctx.beginPath();
  for (let m = 1; m <= far / 1000; m++) {
    ctx.moveTo(...polar(m * 1000, -half));
    arc(m * 1000, -half + 2, half);
  }
  for (const deg of [-half, -half / 2, 0, half / 2, half]) {
    ctx.moveTo(ox, oy);
    ctx.lineTo(...polar(far, deg));
  }
  ctx.strokeStyle = COLOR.grid;
  ctx.lineWidth = 1;
  ctx.stroke();

  ctx.font = LABEL_FONT;
  ctx.fillStyle = COLOR.label;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const m of [2, 4, 6]) ctx.fillText(`${m} m`, ...polar(m * 1000 - 260, 49));

  // the counted zone, with the place at the counter
  const [zx, zy] = pt(-UNIT.hw, UNIT.len);
  const zw = 2 * UNIT.hw * scale;
  ctx.fillStyle = COLOR.spot;
  ctx.fillRect(zx, oy - UNIT.spot * scale, zw, UNIT.spot * scale);
  ctx.setLineDash([4, 4]);
  ctx.strokeStyle = COLOR.zone;
  ctx.lineWidth = 1.5;
  ctx.strokeRect(zx, zy, zw, UNIT.len * scale);
  ctx.setLineDash([]);

  // the laser's cone, up to what it hits
  const hit = frame.mm < UNIT.laserRangeMM;
  const reach = hit ? frame.mm : UNIT.laserRangeMM;
  ctx.beginPath();
  ctx.moveTo(ox, oy);
  ctx.lineTo(...polar(reach, -12.5));
  ctx.lineTo(...polar(reach, 12.5));
  ctx.closePath();
  ctx.fillStyle = hit ? COLOR.laserHit : COLOR.laserFree;
  ctx.fill();

  trail.forEach((targets, age) => {
    ctx.fillStyle = alpha(COLOR.target, 0.1 + (0.35 * age) / Math.max(1, trail.length));
    for (const t of targets) {
      ctx.beginPath();
      ctx.arc(...pt(t.x, t.y), 3, 0, 2 * Math.PI);
      ctx.fill();
    }
  });
  for (const t of frame.targets) {
    ctx.beginPath();
    ctx.arc(...pt(t.x, t.y), 7, 0, 2 * Math.PI);
    ctx.fillStyle = COLOR.target;
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = COLOR.targetEdge;
    ctx.stroke();
  }

  ctx.fillStyle = COLOR.unit;
  ctx.beginPath();
  ctx.roundRect(ox - 14, oy - 4, 28, 8, 3);
  ctx.fill();
  ctx.fillStyle = COLOR.label;
  ctx.textAlign = "left";
  ctx.fillText("unitatea", ox + 34, oy);
}
