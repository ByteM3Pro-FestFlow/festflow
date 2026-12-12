// Map canvas: camera, static layers, batched dots, overlays, hit testing.

import { FLAG, STATE, STATE_LABELS, DEST_EXIT, DEST_PROMENADE, NO_REPORT } from "./protocol.js";
import { pointInPoly, segDist } from "./store.js";
import { roleStyle, shapePath } from "./staff.js";
import { drawPois } from "./poi.js";
import { drawStandQueues } from "./standqueue.js";
import { FONT, MONO, NEARLY_FULL, OVER_CAPACITY, T, alpha, mix } from "./theme.js";

// Every colour of the map comes from the common theme (`theme.js`).
export const COLORS = {
  bg: T.bg,
  site: T.surface,
  siteEdge: T.control,
  grid: alpha(T.dim, 0.05),
  path: mix(T.control, T.surface, 0.5),
  pathMinor: T.line,
  text: T.text,
  textDim: T.dim,
  accent: T.brand,
  ok: T.ok,
  warn: T.warn,
  bad: T.bad,
  ticket: T.ticket,
  promenade: T.promenade,
  staff: T.staff,
  puppet: T.text,
  halo: T.halo,
};

/** Challenge marker colour by state (see PROTOCOL.md, status.challenges). */
export const CHALLENGE_COLOR = {
  open: T.error,
  responding: T.warn,
  working: T.staff,
  resolved: T.ok,
  failed: T.forecast,
};
const ACTIVE_CHALLENGE = new Set(["open", "responding", "working"]);

// A zone's outline tells who gets in: a full line where a ticket is needed, a dashed one
// on the promenade. Its fill tells how full it is (`occColor`). The zone's type has no
// colour of its own.
const ZONE_FILL = alpha(T.text, 0.03);
const ZONE_DASH = [5, 4]; // screen pixels

// Dot palettes per colour mode. Order = draw order (later on top). The theme has no set
// of colours for ten destinations, so they are its own colours and blends of them; this
// mode has its own legend.
const DEST_HUES = [
  T.promenade, T.warn, T.ok, T.ticket, T.staff, T.bad, T.glow,
  mix(T.promenade, T.staff, 0.5), mix(T.ok, T.promenade, 0.5), mix(T.warn, T.bad, 0.5),
];

export const COLOR_MODES = {
  audience: { label: "Public" },
  state: { label: "Stare" },
  dest: { label: "Destinație" },
  mismatch: { label: "Telefon vs realitate" },
};

/** Build the palette (classes) for a colour mode. */
export function paletteFor(mode, map) {
  switch (mode) {
    case "state":
      return [
        { label: STATE_LABELS[5], color: T.forecast },
        { label: STATE_LABELS[4], color: T.glow },
        { label: STATE_LABELS[3], color: T.ok },
        { label: STATE_LABELS[2], color: T.promenade },
        { label: STATE_LABELS[1], color: T.warn },
        { label: "Necunoscut", color: T.control },
      ];
    case "dest": {
      const p = [
        { label: "Fără țintă", color: T.control },
        { label: "Promenadă", color: T.forecast },
        { label: "Ieșire", color: T.text },
      ];
      (map?.zones ?? []).forEach((z, i) => p.push({ label: z.name, color: DEST_HUES[i % DEST_HUES.length], zoneIndex: z.index }));
      return p;
    }
    case "mismatch":
      return [
        { label: "Fără aplicație", color: T.control },
        { label: "Telefon corect", color: mix(T.promenade, T.bg, 0.55) },
        { label: "Telefon în altă zonă", color: T.error },
      ];
    case "audience":
    default:
      return [
        { label: "Promenadă", color: COLORS.promenade },
        { label: "Cu bilet", color: COLORS.ticket },
        { label: "Personal", color: COLORS.staff },
        { label: "Marionetă", color: COLORS.puppet },
      ];
  }
}

/** Class index of every agent for a mode, grouped for batched drawing. */
export function classify(frame, mode, map) {
  const pal = paletteFor(mode, map);
  const n = frame.n;
  const a = frame.attrs;
  const cls = new Uint8Array(n);
  let destSlot = null;
  if (mode === "dest") {
    destSlot = new Int16Array(256).fill(0);
    destSlot[DEST_PROMENADE] = 1;
    destSlot[DEST_EXIT] = 2;
    pal.forEach((p, i) => {
      if (p.zoneIndex != null && p.zoneIndex < 253) destSlot[p.zoneIndex] = i;
    });
  }
  for (let i = 0; i < n; i++) {
    const f = a[4 * i];
    let c;
    switch (mode) {
      case "state": {
        const s = a[4 * i + 1];
        c = s === STATE.LEAVE ? 0 : s === STATE.LINGER ? 1 : s === STATE.ZONE ? 2 : s === STATE.WALK ? 3 : s === STATE.QUEUE ? 4 : 5;
        break;
      }
      case "dest":
        c = destSlot[a[4 * i + 3]];
        break;
      case "mismatch":
        c = f & FLAG.MISMATCH ? 2 : f & FLAG.APP ? 1 : 0;
        break;
      default:
        c = f & FLAG.PUPPET ? 3 : f & FLAG.STAFF ? 2 : f & FLAG.TICKET ? 1 : 0;
    }
    cls[i] = c;
  }
  const k = pal.length;
  const counts = new Int32Array(k);
  for (let i = 0; i < n; i++) counts[cls[i]]++;
  const starts = new Int32Array(k + 1);
  for (let c = 0; c < k; c++) starts[c + 1] = starts[c] + counts[c];
  const fill = starts.slice(0, k);
  const order = new Uint32Array(n);
  for (let i = 0; i < n; i++) order[fill[cls[i]]++] = i;
  return { mode, pal, cls, counts, starts, order, frame };
}

/** How full a zone is, as its fill: green below 80 %, gold up to 100 %, red over it. */
function occColor(r) {
  if (!(r > 0)) return null;
  if (r < NEARLY_FULL) return alpha(T.ok, 0.08 + r * 0.2);
  if (r < OVER_CAPACITY) return alpha(T.warn, 0.26 + (r - NEARLY_FULL) * 0.6);
  return alpha(T.bad, Math.min(0.55, 0.4 + (r - OVER_CAPACITY) * 0.5));
}

function densityColor(d) {
  // people per m²: calm < 0.5, busy ~1.5, critical >= 3
  if (!(d > 0.3)) return null;
  if (d < 1.5) return alpha(T.warn, 0.25 + (d - 0.3) * 0.4);
  if (d < 3) return alpha(mix(T.warn, T.bad, 0.5), 0.6 + (d - 1.5) * 0.2);
  return alpha(T.bad, 0.95);
}

export class MapView {
  constructor(canvas, app) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d", { alpha: false });
    this.app = app;
    this.cam = { x: 287, y: 231, s: 1.5 };
    this.W = 0;
    this.H = 0;
    this.dpr = 1;
    this.sx = new Float32Array(0);
    this.sy = new Float32Array(0);
    this.drawn = 0;
    this.classes = null;
    this.special = null; // staff / puppet indices of the current frame
    this.zonePaths = new Map();
    this.sitePath = null;
    this.mapId = null;
    this.drag = null;
    this.mouse = null;
    this.fittedFor = null;
    this.renderMs = 0; // smoothed cost of one render
    this.bindEvents();
  }

  setMap(map) {
    this.zonePaths.clear();
    this.sitePath = polyPath(map.perimeter);
    for (const z of map.zones) this.zonePaths.set(z.id, polyPath(z.polygon));
    this.classes = null;
    this.special = null;
    if (this.fittedFor !== map.id) {
      this.fittedFor = map.id;
      this.needFit = true; // done on the next render, once the canvas has a size
    }
  }

  resize() {
    const r = this.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(1, Math.round(r.width));
    const h = Math.max(1, Math.round(r.height));
    if (w !== this.W || h !== this.H || dpr !== this.dpr) {
      this.W = w;
      this.H = h;
      this.dpr = dpr;
      this.canvas.width = Math.round(w * dpr);
      this.canvas.height = Math.round(h * dpr);
    }
  }

  fit() {
    const map = this.app.state.map;
    if (!map || !this.W) return;
    const [x0, y0, x1, y1] = map.bbox;
    // room for the toolbar at the top and the legend / programme at the bottom
    const padX = 30, top = 56, bottom = 44;
    const s = Math.max(0.1, Math.min((this.W - 2 * padX) / Math.max(1, x1 - x0), (this.H - top - bottom) / Math.max(1, y1 - y0)));
    this.cam = { x: (x0 + x1) / 2, y: (y0 + y1) / 2 + (top - bottom) / 2 / s, s };
  }

  zoomBy(f, px = this.W / 2, py = this.H / 2) {
    const [wx, wy] = this.toWorld(px, py);
    const s = Math.max(0.15, Math.min(60, this.cam.s * f));
    this.cam.s = s;
    // keep (wx, wy) under the cursor
    this.cam.x = wx - (px - this.W / 2) / s;
    this.cam.y = wy + (py - this.H / 2) / s;
  }

  centerOn(x, y, minScale) {
    this.cam.x = x;
    this.cam.y = y;
    if (minScale && this.cam.s < minScale) this.cam.s = minScale;
  }

  toWorld(px, py) {
    return [(px - this.W / 2) / this.cam.s + this.cam.x, this.cam.y - (py - this.H / 2) / this.cam.s];
  }

  toScreen(x, y) {
    return [(x - this.cam.x) * this.cam.s + this.W / 2, this.H / 2 - (y - this.cam.y) * this.cam.s];
  }

  worldTransform() {
    const { s, x, y } = this.cam;
    const d = this.dpr;
    this.ctx.setTransform(s * d, 0, 0, -s * d, (this.W / 2 - x * s) * d, (this.H / 2 + y * s) * d);
  }

  screenTransform() {
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
  }

  invalidateClasses() {
    this.classes = null;
  }

  /** Visitor dot radius in screen px: grows gently with zoom, times the user's size factor. */
  dotRadius() {
    return Math.max(1, Math.min(5.5, 0.9 + this.cam.s * 0.35)) * (this.app.dotScale || 1);
  }

  /** Staff, puppets and an id -> index map for them, once per frame. */
  specialFor(f) {
    if (this.special && this.special.frame === f) return this.special;
    const staff = [], puppets = [];
    const idx = new Map();
    const a = f.attrs;
    for (let i = 0; i < f.n; i++) {
      const fl = a[4 * i];
      if (fl & FLAG.STAFF) {
        staff.push(i);
        idx.set(f.ids[i], i);
      } else if (fl & FLAG.PUPPET) {
        puppets.push(i);
        idx.set(f.ids[i], i);
      }
    }
    this.special = { frame: f, staff, puppets, idx };
    if (this.staffPos) {
      // carry the fan-out over to the new indices until the next draw
      const prev = this.staffPosIds ?? new Map();
      const next = new Map();
      for (const i of staff) {
        const p = prev.get(f.ids[i]);
        if (p) next.set(i, p);
      }
      this.staffPos = next;
    }
    return this.special;
  }

  /** Where agent i is drawn: staff sharing a spot are fanned out around it. */
  pos(i) {
    return this.staffPos?.get(i) ?? [this.sx[i], this.sy[i]];
  }

  /** Current frame index of an agent id (staff and puppets via the map, others by scan). */
  indexOf(id, hint = -1) {
    const f = this.app.state.frame;
    if (!f || this.drawn !== f.n) return -1;
    if (hint >= 0 && hint < f.n && f.ids[hint] === id) return hint;
    const sp = this.specialFor(f);
    const i = sp.idx.get(id);
    if (i !== undefined) return i;
    const ids = f.ids;
    for (let k = 0; k < f.n; k++) if (ids[k] === id) return k;
    return -1;
  }

  // ---------------------------------------------------------------- drawing

  render(now) {
    const t0 = performance.now();
    this.resize();
    const ctx = this.ctx;
    const app = this.app;
    const st = app.state;
    this.screenTransform();
    ctx.fillStyle = COLORS.bg;
    ctx.fillRect(0, 0, this.W, this.H);
    const map = st.map;
    if (!map) return;
    if (this.needFit && this.W > 50) {
      this.needFit = false;
      this.fit();
    }

    if (app.follow && app.selAgentPos) {
      const [fx, fy] = app.selAgentPos;
      this.cam.x += (fx - this.cam.x) * 0.15;
      this.cam.y += (fy - this.cam.y) * 0.15;
    }

    const status = st.status;
    const zoneRows = new Map((status?.zones ?? []).map((z) => [z.id, z]));
    const pathRows = new Map((status?.paths ?? []).map((p) => [p.id, p]));
    const L = app.layers;
    const s = this.cam.s;

    // site + grid
    this.worldTransform();
    ctx.fillStyle = COLORS.site;
    ctx.fill(this.sitePath);
    this.drawGrid(map);
    // the perimeter is a dashed line, like the geofence in the panel
    ctx.lineWidth = 1.5 / s;
    ctx.setLineDash([6 / s, 5 / s]);
    ctx.strokeStyle = COLORS.siteEdge;
    ctx.stroke(this.sitePath);
    ctx.setLineDash([]);

    // paths
    ctx.lineCap = "round";
    for (const p of map.paths) {
      ctx.beginPath();
      ctx.moveTo(p.ax, p.ay);
      ctx.lineTo(p.bx, p.by);
      ctx.lineWidth = Math.max(p.width_m || 4, 1.5 / s);
      ctx.strokeStyle = p.type === "promenade" ? COLORS.path : COLORS.pathMinor;
      ctx.stroke();
    }
    if (L.density) {
      for (const p of map.paths) {
        const row = pathRows.get(p.id);
        const c = row && densityColor(row.density);
        if (!c) continue;
        ctx.beginPath();
        ctx.moveTo(p.ax, p.ay);
        ctx.lineTo(p.bx, p.by);
        ctx.lineWidth = Math.max((p.width_m || 4) * 0.6, 1.2 / s);
        ctx.strokeStyle = c;
        ctx.stroke();
      }
    }
    for (const p of map.paths) {
      if (!pathRows.get(p.id)?.closed) continue;
      ctx.beginPath();
      ctx.moveTo(p.ax, p.ay);
      ctx.lineTo(p.bx, p.by);
      ctx.setLineDash([6 / s, 5 / s]);
      ctx.lineWidth = Math.max(3 / s, (p.width_m || 4) * 0.4);
      ctx.strokeStyle = COLORS.bad;
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // zones
    for (const z of map.zones) {
      const path = this.zonePaths.get(z.id);
      ctx.fillStyle = ZONE_FILL;
      ctx.fill(path);
      const row = zoneRows.get(z.id);
      if (L.heat && row) {
        const cap = row.capacity ?? z.capacity;
        const c = occColor(cap ? row.people / cap : 0);
        if (c) {
          ctx.fillStyle = c;
          ctx.fill(path);
        }
      }
      ctx.lineWidth = 1.6 / s;
      ctx.strokeStyle = z.requires_ticket ? COLORS.ticket : COLORS.promenade;
      if (!z.requires_ticket) ctx.setLineDash(ZONE_DASH.map((d) => d / s));
      ctx.stroke(path);
      ctx.setLineDash([]);
      if (row?.closed) this.hatch(path, alpha(T.bad, 0.4));
    }

    // points of interest: above zones and alleys, under people and staff
    this.screenTransform();
    this.poiDrawn = drawPois(this, now);
    this.worldTransform();

    // selection shapes under the dots
    this.drawSelectionUnder(map, s);

    // visitors
    this.drawDots(now);

    // overlays in screen space; staff last so nothing covers them
    this.screenTransform();
    this.drawSelectionOver(map);
    this.drawNeedFocus(map, now);
    this.drawGates(map, status);
    if (L.labels) this.drawLabels(map, zoneRows);
    drawStandQueues(this); // over the crowd and the zone names, so a line stays readable
    this.drawHover(map);
    this.drawChallenges(now);
    this.drawStaffLines();
    this.drawStaff(now);
    this.drawSelectedAgent();
    this.drawInteraction();
    this.drawScale();
    const dt = performance.now() - t0;
    this.renderMs = this.renderMs ? this.renderMs * 0.9 + dt * 0.1 : dt;
  }

  drawGrid(map) {
    const ctx = this.ctx;
    const step = this.cam.s > 3 ? 10 : 50;
    const [x0, y0, x1, y1] = map.bbox;
    ctx.save();
    ctx.clip(this.sitePath);
    ctx.beginPath();
    for (let x = Math.floor(x0 / step) * step; x <= x1; x += step) {
      ctx.moveTo(x, y0);
      ctx.lineTo(x, y1);
    }
    for (let y = Math.floor(y0 / step) * step; y <= y1; y += step) {
      ctx.moveTo(x0, y);
      ctx.lineTo(x1, y);
    }
    ctx.lineWidth = 1 / this.cam.s;
    ctx.strokeStyle = COLORS.grid;
    ctx.stroke();
    ctx.restore();
  }

  hatch(path, color) {
    const ctx = this.ctx;
    ctx.save();
    ctx.clip(path);
    this.screenTransform();
    ctx.beginPath();
    for (let x = -this.H; x < this.W; x += 9) {
      ctx.moveTo(x, this.H);
      ctx.lineTo(x + this.H, 0);
    }
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = color;
    ctx.stroke();
    ctx.restore();
    this.worldTransform();
  }

  /** Interpolated screen positions of every agent into this.sx/this.sy. */
  computePositions(now) {
    const st = this.app.state;
    const f = st.frame;
    if (!f) {
      this.drawn = 0;
      return null;
    }
    const n = f.n;
    if (this.sx.length < n) {
      this.sx = new Float32Array(Math.ceil(n * 1.25));
      this.sy = new Float32Array(Math.ceil(n * 1.25));
    }
    const prev = st.prevFrame;
    const pidx = st.prevIndex;
    const interp = this.app.interpolate && prev && pidx && pidx.length === n;
    const alpha = interp ? Math.max(0, Math.min(1, (now - st.frameArrival) / st.frameInterval)) : 1;
    const { s, x: cx, y: cy } = this.cam;
    const ox = this.W / 2, oy = this.H / 2;
    const k = s / 10; // decimetres -> px
    const pos = f.pos;
    const ppos = prev?.pos;
    const sx = this.sx, sy = this.sy;
    const cxk = cx * 10, cyk = cy * 10;
    for (let i = 0; i < n; i++) {
      let x = pos[2 * i], y = pos[2 * i + 1];
      if (interp && alpha < 1) {
        const j = pidx[i];
        if (j >= 0) {
          const px = ppos[2 * j], py = ppos[2 * j + 1];
          const dx = x - px, dy = y - py;
          if (dx * dx + dy * dy < 2250000) {
            // < 150 m: interpolate; bigger jumps are teleports
            x = px + dx * alpha;
            y = py + dy * alpha;
          }
        }
      }
      sx[i] = (x - cxk) * k + ox;
      sy[i] = oy - (y - cyk) * k;
    }
    this.drawn = n;
    return f;
  }

  drawDots(now) {
    const app = this.app;
    const f = this.computePositions(now);
    if (!f) return;
    this.specialFor(f);
    this.screenTransform();
    const ctx = this.ctx;
    const n = f.n;
    const sx = this.sx, sy = this.sy;
    const W = this.W, H = this.H;
    const r = this.dotRadius();
    const d = r * 2;
    const dim = app.emphStaff;

    // phone-reported positions: faint, underneath
    if (app.layers.reported && f.reported) {
      const rep = f.reported;
      const { s, x: cx, y: cy } = this.cam;
      const k = s / 10, ox = W / 2, oy = H / 2;
      ctx.beginPath();
      const rr = Math.max(0.8, r * 0.7);
      for (let i = 0; i < n; i++) {
        const x = rep[2 * i];
        if (x === NO_REPORT) continue;
        const px = (x - cx * 10) * k + ox;
        const py = oy - (rep[2 * i + 1] - cy * 10) * k;
        if (px < -4 || py < -4 || px > W + 4 || py > H + 4) continue;
        ctx.rect(px - rr, py - rr, rr * 2, rr * 2);
      }
      ctx.fillStyle = alpha(T.text, dim ? 0.08 : 0.22);
      ctx.fill();
    }

    if (!app.layers.dots) return;
    if (!this.classes || this.classes.frame !== f || this.classes.mode !== app.colorMode) {
      this.classes = classify(f, app.colorMode, app.state.map);
      app.onClassified?.(this.classes);
    }
    const C = this.classes;
    const attrs = f.attrs;
    const skip = FLAG.STAFF | FLAG.PUPPET; // drawn on top, with their own shapes
    const round = r >= 2.2; // squares are cheaper; circles once dots are big enough to see the shape
    const TAU = Math.PI * 2;
    if (dim) ctx.globalAlpha = 0.22;
    for (let c = 0; c < C.pal.length; c++) {
      const a = C.starts[c], b = C.starts[c + 1];
      if (a === b) continue;
      ctx.beginPath();
      for (let q = a; q < b; q++) {
        const i = C.order[q];
        if (attrs[4 * i] & skip) continue;
        const x = sx[i], y = sy[i];
        if (x < -6 || y < -6 || x > W + 6 || y > H + 6) continue;
        if (round) {
          ctx.moveTo(x + r, y);
          ctx.arc(x, y, r, 0, TAU);
        } else ctx.rect(x - r, y - r, d, d);
      }
      ctx.fillStyle = C.pal[c].color;
      ctx.fill();
    }
    if (app.layers.manual) {
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        if (!(attrs[4 * i] & FLAG.MANUAL) || attrs[4 * i] & skip) continue;
        ctx.rect(sx[i] - r - 1.5, sy[i] - r - 1.5, d + 3, d + 3);
      }
      ctx.lineWidth = 1;
      ctx.strokeStyle = alpha(T.text, 0.45);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }

  /** Staff (shape per role) and puppets, on top of everything, constant size on screen. */
  drawStaff(now) {
    const app = this.app;
    const f = app.state.frame;
    if (!f || this.drawn !== f.n) return;
    const sp = this.specialFor(f);
    const ctx = this.ctx;
    const W = this.W, H = this.H;
    const sx = this.sx, sy = this.sy;
    const R = this.cam.s >= 3 ? 8.5 : 7;
    const dir = app.staff;
    const vis = [];
    for (const i of sp.staff) {
      const x = sx[i], y = sy[i];
      if (x < -20 || y < -20 || x > W + 20 || y > H + 20) continue;
      const id = f.ids[i];
      const row = dir?.byId.get(id);
      vis.push({ i, id, x, y, row, st: roleStyle(row?.role ?? dir?.role(id)) });
    }
    // two gate staff on the same gate would hide each other: fan them out around the spot
    const spots = new Map();
    for (const v of vis) {
      const key = `${Math.round(v.x / 4)}:${Math.round(v.y / 4)}`;
      if (!spots.has(key)) spots.set(key, []);
      spots.get(key).push(v);
    }
    for (const list of spots.values()) {
      if (list.length < 2) continue;
      list.sort((a, b) => a.id - b.id);
      const rad = R + 3 + list.length;
      list.forEach((v, k) => {
        const ang = -Math.PI / 2 + (2 * Math.PI * k) / list.length;
        v.x += Math.cos(ang) * rad;
        v.y += Math.sin(ang) * rad;
      });
    }
    this.staffPos = new Map(vis.map((v) => [v.i, [v.x, v.y]]));
    this.staffPosIds = new Map(vis.map((v) => [v.id, [v.x, v.y]]));
    // halo first, in one pass: dark outline that pops on any background
    if (vis.length) {
      ctx.beginPath();
      for (const v of vis) shapePath(ctx, v.st.shape, v.x, v.y, R + 2.6);
      ctx.fillStyle = COLORS.halo;
      ctx.fill();
      // responding / working: pulsing ring in the role colour
      const phase = (now % 1400) / 1400;
      for (const v of vis) {
        const s = v.row?.state;
        if (s !== "responding" && s !== "working") continue;
        ctx.beginPath();
        ctx.arc(v.x, v.y, R + 5 + phase * 9, 0, Math.PI * 2);
        ctx.lineWidth = 2;
        ctx.strokeStyle = alpha(v.st.color, 0.9 * (1 - phase));
        ctx.stroke();
      }
      const groups = new Map();
      for (const v of vis) {
        if (!groups.has(v.st)) groups.set(v.st, []);
        groups.get(v.st).push(v);
      }
      for (const [st, list] of groups) {
        ctx.beginPath();
        for (const v of list) shapePath(ctx, st.shape, v.x, v.y, R);
        ctx.fillStyle = st.color;
        ctx.fill();
        ctx.lineWidth = 1.3;
        ctx.strokeStyle = alpha(T.text, 0.9);
        ctx.stroke();
      }
      // role initial inside square / diamond
      ctx.font = `800 ${Math.round(R * 1.2)}px ${FONT}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = T.onFill;
      for (const v of vis) if (v.st.letter && v.st.shape !== "cross") ctx.fillText(v.st.letter, v.x, v.y + 0.5);
      // pinned: small white pin at the top right
      ctx.beginPath();
      for (const v of vis) {
        if (!v.row?.pinned) continue;
        const px = v.x + R + 1, py = v.y - R - 1;
        ctx.moveTo(px + 3.2, py);
        ctx.arc(px, py, 3.2, 0, Math.PI * 2);
      }
      ctx.fillStyle = T.text;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = T.onFill;
      ctx.stroke();
      // labels once zoomed in
      if (this.cam.s >= 3.2 && app.layers.labels) {
        ctx.font = `600 12px ${FONT}`;
        ctx.textAlign = "start";
        ctx.lineJoin = "round";
        ctx.lineWidth = 3.5;
        ctx.strokeStyle = COLORS.halo;
        for (const v of vis) {
          const label = v.row?.label ?? "";
          if (!label) continue;
          ctx.strokeText(label, v.x + R + 6, v.y);
          ctx.fillStyle = T.text;
          ctx.fillText(label, v.x + R + 6, v.y);
        }
      }
      ctx.textAlign = "start";
    }

    // puppets: white phone with a pink ring
    const drag = app.puppetDrag;
    if (sp.puppets.length) {
      ctx.beginPath();
      const pts = [];
      for (const i of sp.puppets) {
        let x = sx[i], y = sy[i];
        if (drag && drag.id === f.ids[i] && drag.screen) [x, y] = drag.screen;
        pts.push([x, y]);
        ctx.moveTo(x + 11, y);
        ctx.arc(x, y, 11, 0, Math.PI * 2);
      }
      ctx.fillStyle = COLORS.halo;
      ctx.fill();
      ctx.beginPath();
      for (const [x, y] of pts) {
        ctx.moveTo(x + 8.5, y);
        ctx.arc(x, y, 8.5, 0, Math.PI * 2);
      }
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = T.brand;
      ctx.stroke();
      ctx.beginPath();
      for (const [x, y] of pts) {
        ctx.moveTo(x + 4, y);
        ctx.arc(x, y, 4, 0, Math.PI * 2);
      }
      ctx.fillStyle = T.text;
      ctx.fill();
      // a real phone walking on its own: a turning dashed ring around the marker
      const auto = sp.puppets.filter((i) => f.attrs[4 * i] & FLAG.AUTO);
      if (auto.length) {
        ctx.beginPath();
        for (const i of auto) {
          if (drag && drag.id === f.ids[i]) continue;
          ctx.moveTo(sx[i] + 13.5, sy[i]);
          ctx.arc(sx[i], sy[i], 13.5, 0, Math.PI * 2);
        }
        ctx.setLineDash([5, 4]);
        ctx.lineDashOffset = -(now / 70) % 9;
        ctx.lineWidth = 2;
        ctx.strokeStyle = COLORS.accent;
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.lineDashOffset = 0;
      }
    }
  }

  /** Dashed line from each selected staff member to where they are heading. */
  drawStaffLines() {
    const app = this.app;
    const f = app.state.frame;
    if (!f || this.drawn !== f.n || !app.staff) return;
    const ids = new Set(app.staffSel);
    if (app.sel?.kind === "agent" && app.selData?.role === "staff") ids.add(app.sel.id);
    if (!ids.size) return;
    const ctx = this.ctx;
    const sp = this.specialFor(f);
    ctx.save();
    for (const id of ids) {
      const i = sp.idx.get(id);
      if (i === undefined) continue;
      const dest = app.staff.dest(id);
      if (!dest) continue;
      const [dx, dy] = this.toScreen(dest[0], dest[1]);
      const [x, y] = this.pos(i);
      if (Math.hypot(dx - x, dy - y) < 6) continue;
      const color = roleStyle(app.staff.role(id)).color;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(dx, dy);
      ctx.setLineDash([]);
      ctx.lineWidth = 5;
      ctx.strokeStyle = alpha(T.bg, 0.7);
      ctx.stroke();
      ctx.setLineDash([8, 5]);
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = color;
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.arc(dx, dy, 6, 0, Math.PI * 2);
      ctx.lineWidth = 2.5;
      ctx.stroke();
    }
    ctx.restore();
  }

  drawSelectionUnder(map, s) {
    const ctx = this.ctx;
    const sel = this.app.sel;
    if (!sel) return;
    if (sel.kind === "zone") {
      const p = this.zonePaths.get(sel.id);
      if (p) {
        ctx.fillStyle = alpha(T.brand, 0.12);
        ctx.fill(p);
      }
    } else if (sel.kind === "path") {
      const p = map.pathById.get(sel.id);
      if (p) {
        ctx.beginPath();
        ctx.moveTo(p.ax, p.ay);
        ctx.lineTo(p.bx, p.by);
        ctx.lineWidth = Math.max((p.width_m || 4) + 8 / s, 8 / s);
        ctx.strokeStyle = alpha(T.brand, 0.45);
        ctx.stroke();
      }
    }
  }

  drawSelectionOver(map) {
    const ctx = this.ctx;
    const app = this.app;
    const sel = app.sel;
    const data = app.selData;
    ctx.save();
    // highlighted agents (group members, samples, decision staff...)
    const idx = app.highlightIdx;
    if (idx && idx.length && this.drawn) {
      ctx.beginPath();
      for (const i of idx) {
        if (i >= this.drawn) continue;
        ctx.moveTo(this.sx[i] + 7, this.sy[i]);
        ctx.arc(this.sx[i], this.sy[i], 7, 0, Math.PI * 2);
      }
      ctx.lineWidth = 4;
      ctx.strokeStyle = alpha(T.bg, 0.8);
      ctx.stroke();
      ctx.lineWidth = 2;
      ctx.strokeStyle = T.text;
      ctx.stroke();
    }
    if (!sel) {
      ctx.restore();
      return;
    }
    ctx.strokeStyle = COLORS.accent;
    ctx.fillStyle = COLORS.accent;
    if (sel.kind === "zone") {
      this.worldTransform();
      const p = this.zonePaths.get(sel.id);
      if (p) {
        ctx.lineWidth = 6 / this.cam.s;
        ctx.strokeStyle = alpha(T.bg, 0.7);
        ctx.stroke(p);
        ctx.lineWidth = 3 / this.cam.s;
        ctx.strokeStyle = COLORS.accent;
        ctx.stroke(p);
      }
      this.screenTransform();
    } else if (sel.kind === "gate") {
      const g = map.gateById.get(sel.id);
      if (g) {
        const [x, y] = this.toScreen(g.x, g.y);
        ring(ctx, x, y, 19, COLORS.accent, 3);
      }
    } else if (sel.kind === "poi") {
      const [x, y] = this.toScreen(sel.x, sel.y);
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(x, y, (sel.r ?? 15) * this.cam.s, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);
      ring(ctx, x, y, 12, COLORS.accent, 3);
    } else if (sel.kind === "region") {
      const [x, y] = this.toScreen(sel.x, sel.y);
      ctx.setLineDash([6, 4]);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(x, y, sel.r * this.cam.s, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = alpha(T.brand, 0.08);
      ctx.fill();
    } else if (sel.kind === "group" && data?.centroid) {
      const [x, y] = this.toScreen(data.centroid[0], data.centroid[1]);
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(x, y, Math.max(10, (data.spread_m || 5) * this.cam.s), 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.setLineDash([]);

    // route of the selected agent
    if (sel.kind === "agent" && app.layers.route && Array.isArray(data?.route) && data.route.length > 1) {
      ctx.beginPath();
      const pts = data.route;
      const start = app.selAgentPos ?? pts[0];
      let [x, y] = this.toScreen(start[0], start[1]);
      ctx.moveTo(x, y);
      for (let i = 1; i < pts.length; i++) {
        [x, y] = this.toScreen(pts[i][0], pts[i][1]);
        ctx.lineTo(x, y);
      }
      ctx.lineWidth = 2.5;
      ctx.setLineDash([7, 5]);
      ctx.strokeStyle = alpha(T.brand, 0.9);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.arc(x, y, 5, 0, Math.PI * 2);
      ctx.fillStyle = COLORS.accent;
      ctx.fill();
    }

    if (sel.kind === "agent" && app.selAgentIdx >= 0 && app.selAgentIdx < this.drawn) {
      const i = app.selAgentIdx;
      const x = this.sx[i], y = this.sy[i];
      // error line to the phone-reported position
      const rep = app.state.frame?.reported;
      let rx = null, ry = null;
      if (rep && rep[2 * i] !== NO_REPORT) {
        [rx, ry] = this.toScreen(rep[2 * i] / 10, rep[2 * i + 1] / 10);
      } else if (Array.isArray(data?.reported)) {
        [rx, ry] = this.toScreen(data.reported[0], data.reported[1]);
      }
      if (rx != null) {
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(rx, ry);
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = COLORS.bad;
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(rx, ry, 4, 0, Math.PI * 2);
        ctx.fillStyle = alpha(T.error, 0.9);
        ctx.fill();
        if (data?.accuracy_m) {
          ctx.beginPath();
          ctx.arc(rx, ry, data.accuracy_m * this.cam.s, 0, Math.PI * 2);
          ctx.lineWidth = 1;
          ctx.strokeStyle = alpha(T.error, 0.35);
          ctx.stroke();
        }
      }
    }
    ctx.restore();
  }

  /** Ring around the selected person, drawn after the staff so it is never hidden. */
  drawSelectedAgent() {
    const app = this.app;
    if (app.sel?.kind !== "agent" || app.selAgentIdx < 0 || app.selAgentIdx >= this.drawn) return;
    const i = app.selAgentIdx;
    const f = app.state.frame;
    const special = f && f.attrs[4 * i] & (FLAG.STAFF | FLAG.PUPPET);
    const [x, y] = this.pos(i);
    ring(this.ctx, x, y, special ? 16 : 11, COLORS.accent, 3);
  }

  /** Hover feedback: a ring / outline on whatever the next click would hit. */
  drawHover(map) {
    const app = this.app;
    const hit = app.hover;
    if (!hit || this.drag) return;
    const ctx = this.ctx;
    ctx.save();
    if (hit.kind === "agent") {
      const i = this.indexOf(hit.id, hit.index);
      if (i >= 0) {
        const special = hit.flags & (FLAG.STAFF | FLAG.PUPPET);
        const [x, y] = this.pos(i);
        ring(ctx, x, y, special ? 15 : 9, alpha(T.text, 0.95), 2);
      }
    } else if (hit.kind === "poi" || hit.kind === "poicluster") {
      const d = (this.poiDrawn ?? []).find((q) => q.kind === hit.kind && (hit.kind === "poi" ? q.id === hit.id : q.key === hit.key));
      if (d) ring(ctx, d.x, d.y, d.r + 2, alpha(T.text, 0.9), 2);
    } else if (hit.kind === "gate") {
      const g = map.gateById.get(hit.id);
      if (g) {
        const [x, y] = this.toScreen(g.x, g.y);
        ring(ctx, x, y, 17, alpha(T.text, 0.9), 2);
      }
    } else if (hit.kind === "zone") {
      const p = this.zonePaths.get(hit.id);
      if (p) {
        this.worldTransform();
        ctx.lineWidth = 2.2 / this.cam.s;
        ctx.strokeStyle = alpha(T.text, 0.7);
        ctx.stroke(p);
        this.screenTransform();
      }
    } else if (hit.kind === "path") {
      const p = map.pathById.get(hit.id);
      if (p) {
        const [ax, ay] = this.toScreen(p.ax, p.ay);
        const [bx, by] = this.toScreen(p.bx, p.by);
        ctx.beginPath();
        ctx.moveTo(ax, ay);
        ctx.lineTo(bx, by);
        ctx.lineCap = "round";
        ctx.lineWidth = Math.max(6, (p.width_m || 4) * this.cam.s + 4);
        ctx.strokeStyle = alpha(T.text, 0.18);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  /** A need or challenge clicked in the Dispecer tab: pulse where it is. */
  drawNeedFocus(map, now) {
    const foc = this.app.focus;
    if (!foc || now > foc.until) return;
    const ctx = this.ctx;
    const phase = (now % 1000) / 1000;
    ctx.save();
    if (foc.zone) {
      const p = this.zonePaths.get(foc.zone);
      if (p) {
        this.worldTransform();
        ctx.lineWidth = (4 + 3 * Math.sin(phase * Math.PI * 2)) / this.cam.s;
        ctx.strokeStyle = COLORS.warn;
        ctx.stroke(p);
        this.screenTransform();
      }
    }
    if (foc.path) {
      const p = map.pathById.get(foc.path);
      if (p) {
        const [ax, ay] = this.toScreen(p.ax, p.ay);
        const [bx, by] = this.toScreen(p.bx, p.by);
        ctx.beginPath();
        ctx.moveTo(ax, ay);
        ctx.lineTo(bx, by);
        ctx.lineWidth = Math.max(8, (p.width_m || 4) * this.cam.s + 6);
        ctx.strokeStyle = alpha(COLORS.warn, 0.35 + 0.3 * Math.sin(phase * Math.PI * 2));
        ctx.stroke();
      }
    }
    if (foc.at) {
      const [x, y] = this.toScreen(foc.at[0], foc.at[1]);
      ring(ctx, x, y, 18 + phase * 22, alpha(COLORS.warn, 1 - phase), 3);
      ring(ctx, x, y, 18, COLORS.warn, 2.5);
    }
    ctx.restore();
  }

  /** Challenges: pulsing marker coloured by state, with lines to the responders. */
  drawChallenges(now) {
    const app = this.app;
    const list = app.state.status?.challenges;
    if (!Array.isArray(list) || !list.length) return;
    const f = app.state.frame;
    const sp = f && this.drawn === f.n ? this.specialFor(f) : null;
    const ctx = this.ctx;
    const t = app.state.status?.t ?? 0;
    const phase = (now % 1300) / 1300;
    ctx.save();
    for (const c of list) {
      if (c.x == null || c.y == null) continue;
      const [x, y] = this.toScreen(c.x, c.y);
      const color = CHALLENGE_COLOR[c.state] ?? COLORS.warn;
      const active = ACTIVE_CHALLENGE.has(c.state);
      // lines to responders
      if (sp && Array.isArray(c.responders) && active) {
        ctx.beginPath();
        for (const id of c.responders) {
          const i = sp.idx.get(id);
          if (i === undefined) continue;
          ctx.moveTo(...this.pos(i));
          ctx.lineTo(x, y);
        }
        ctx.lineWidth = 4.5;
        ctx.strokeStyle = alpha(T.bg, 0.7);
        ctx.stroke();
        ctx.setLineDash([7, 5]);
        ctx.lineWidth = 2.2;
        ctx.strokeStyle = color;
        ctx.stroke();
        ctx.setLineDash([]);
      }
      if (active) ring(ctx, x, y, 14 + phase * 20, alpha(color, 0.9 * (1 - phase)), 3);
      ctx.beginPath();
      ctx.arc(x, y, 15, 0, Math.PI * 2);
      ctx.fillStyle = COLORS.halo;
      ctx.fill();
      ctx.beginPath();
      ctx.arc(x, y, 12, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = T.text;
      ctx.stroke();
      ctx.fillStyle = T.onFill;
      ctx.font = `900 15px ${FONT}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const glyph = c.state === "resolved" ? "✓" : c.state === "failed" ? "✕" : c.kind === "medical" ? "+" : "!";
      ctx.fillText(glyph, x, y + 1);
      // label + countdown under the marker
      const left = c.deadline_t != null && active && c.state !== "working" ? c.deadline_t - t : null;
      const label = (c.label ?? c.kind ?? "") + (left != null ? ` · ${clockLeft(left)}` : c.state === "working" && c.progress != null ? ` · ${Math.round(c.progress * 100)}%` : "");
      ctx.font = `700 12.5px ${FONT}`;
      ctx.lineJoin = "round";
      ctx.lineWidth = 4;
      ctx.strokeStyle = COLORS.halo;
      const half = ctx.measureText(label).width / 2;
      const lx = Math.max(half + 4, Math.min(this.W - half - 4, x)); // keep the label on the canvas
      ctx.strokeText(label, lx, y + 27);
      ctx.fillStyle = left != null && left < 60 ? T.error : T.text;
      ctx.fillText(label, lx, y + 27);
    }
    ctx.textAlign = "start";
    ctx.restore();
  }

  drawGates(map, status) {
    const ctx = this.ctx;
    const rows = new Map((status?.gates ?? []).map((g) => [g.id, g]));
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    for (const g of map.gates) {
      const [x, y] = this.toScreen(g.x, g.y);
      const row = rows.get(g.id);
      const open = row ? row.open !== false : true;
      ctx.beginPath();
      ctx.arc(x, y, 10, 0, Math.PI * 2);
      ctx.fillStyle = T.bg;
      ctx.fill();
      ctx.lineWidth = 3.5;
      ctx.strokeStyle = open ? COLORS.ok : COLORS.bad;
      ctx.stroke();
      if (!open) {
        ctx.beginPath();
        ctx.moveTo(x - 4.5, y - 4.5);
        ctx.lineTo(x + 4.5, y + 4.5);
        ctx.moveTo(x + 4.5, y - 4.5);
        ctx.lineTo(x - 4.5, y + 4.5);
        ctx.lineWidth = 2.5;
        ctx.stroke();
      }
      const name = g.name ?? g.id;
      ctx.font = `600 12px ${FONT}`;
      const nameW = this.app.layers.labels && this.cam.s > 0.6 ? ctx.measureText(name).width : 0;
      let q = null, text = "", bw = 0;
      if (this.app.layers.queues && row && row.queue != null) {
        q = row.queue;
        text = `${fmtInt(q)}${row.wait_s >= 60 ? ` · ${Math.round(row.wait_s / 60)} min` : ""}`;
        ctx.font = `700 13px ${FONT}`;
        bw = ctx.measureText(text).width + 12;
      }
      // labels go to the right of the gate, or to the left near the right edge
      const left = x + 15 + Math.max(bw, nameW) > this.W - 6;
      const lx = (w) => (left ? x - 15 - w : x + 15);
      if (q != null) {
        const bx = lx(bw), by = y - 11;
        ctx.fillStyle = q > 200 ? COLORS.bad : q > 50 ? COLORS.warn : T.raised2;
        roundRect(ctx, bx, by, bw, 22, 5);
        ctx.fill();
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = alpha(T.bg, 0.8);
        ctx.stroke();
        ctx.font = `700 13px ${FONT}`;
        ctx.fillStyle = q > 50 ? T.onFill : COLORS.text;
        ctx.fillText(text, bx + 6, by + 11.5);
      }
      if (nameW) {
        const nx = lx(nameW);
        ctx.font = `600 12px ${FONT}`;
        ctx.lineWidth = 3.5;
        ctx.strokeStyle = COLORS.halo;
        ctx.strokeText(name, nx, y + 22);
        ctx.fillStyle = T.dim;
        ctx.fillText(name, nx, y + 22);
      }
    }
  }

  drawLabels(map, zoneRows) {
    const ctx = this.ctx;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    const s = this.cam.s;
    for (const z of map.zones) {
      const [cx, cy] = this.toScreen(z.centroid[0], z.centroid[1]);
      if (cx < -100 || cy < -40 || cx > this.W + 100 || cy > this.H + 40) continue;
      const wpx = (z.bbox[2] - z.bbox[0]) * s;
      const row = zoneRows.get(z.id);
      const size = Math.round(Math.max(12, Math.min(17, wpx / 8)));
      const withCount = row && wpx >= 60;
      ctx.font = `700 ${size}px ${FONT}`;
      const nameW = ctx.measureText(z.name).width;
      let txt = "", ratio = 0;
      if (withCount) {
        const cap = row.capacity ?? z.capacity;
        ratio = cap ? row.people / cap : 0;
        txt = cap ? `${fmtInt(row.people)} / ${fmtInt(cap)}` : fmtInt(row.people);
        if (row.closed) txt = `ÎNCHIS · ${txt}`;
      }
      const small = size - 1;
      ctx.font = `500 ${small}px ${MONO}`;
      const cntW = txt ? ctx.measureText(txt).width : 0;
      const w = Math.max(nameW, cntW) + 14;
      const h = txt ? size + small + 12 : size + 8;
      const top = cy - h / 2;
      ctx.fillStyle = alpha(T.bg, 0.74);
      roundRect(ctx, cx - w / 2, top, w, h, 5);
      ctx.fill();
      ctx.font = `700 ${size}px ${FONT}`;
      ctx.fillStyle = T.text;
      ctx.fillText(z.name, cx, top + 4 + size / 2);
      if (txt) {
        ctx.font = `500 ${small}px ${MONO}`;
        ctx.fillStyle = row.closed || ratio >= OVER_CAPACITY ? COLORS.bad : ratio >= NEARLY_FULL ? COLORS.warn : COLORS.textDim;
        ctx.fillText(txt, cx, top + 6 + size + small / 2);
      }
    }
    ctx.textAlign = "start";
  }

  drawInteraction() {
    const ctx = this.ctx;
    const d = this.drag;
    if (d && d.kind === "region" && d.r > 0) {
      const [x, y] = this.toScreen(d.wx, d.wy);
      ctx.beginPath();
      ctx.arc(x, y, d.r * this.cam.s, 0, Math.PI * 2);
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = COLORS.accent;
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = COLORS.text;
      ctx.font = `600 13px ${FONT}`;
      ctx.fillText(`r ${Math.round(d.r)} m`, x + d.r * this.cam.s + 6, y);
    }
    const m = this.mouse;
    const app = this.app;
    const tool = app.tool;
    const placing = app.pick || tool === "wave" || tool === "puppet" || tool === "staff" || (tool === "direct" && app.directNeedsPoint?.());
    if (m && placing && !d) {
      ctx.beginPath();
      ctx.arc(m.x, m.y, 12, 0, Math.PI * 2);
      ctx.moveTo(m.x - 18, m.y);
      ctx.lineTo(m.x - 6, m.y);
      ctx.moveTo(m.x + 6, m.y);
      ctx.lineTo(m.x + 18, m.y);
      ctx.moveTo(m.x, m.y - 18);
      ctx.lineTo(m.x, m.y - 6);
      ctx.moveTo(m.x, m.y + 6);
      ctx.lineTo(m.x, m.y + 18);
      ctx.lineWidth = 4;
      ctx.strokeStyle = alpha(T.bg, 0.7);
      ctx.stroke();
      ctx.lineWidth = 2;
      ctx.strokeStyle = app.pick ? COLORS.warn : tool === "wave" ? COLORS.warn : tool === "puppet" ? T.brand : tool === "staff" ? COLORS.staff : COLORS.accent;
      ctx.stroke();
    }
  }

  drawScale() {
    const ctx = this.ctx;
    const s = this.cam.s;
    const target = 110 / s;
    const steps = [5, 10, 20, 25, 50, 100, 200, 250, 500, 1000];
    const m = steps.find((v) => v >= target * 0.6) ?? 1000;
    const w = m * s;
    // above the programme chip in the bottom-right corner
    const x = this.W - w - 16, y = this.H - (document.body.classList.contains("manual") ? 74 : 48);
    ctx.beginPath();
    ctx.moveTo(x, y - 5);
    ctx.lineTo(x, y);
    ctx.lineTo(x + w, y);
    ctx.lineTo(x + w, y - 5);
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = COLORS.textDim;
    ctx.stroke();
    ctx.fillStyle = COLORS.textDim;
    ctx.font = `600 12px ${FONT}`;
    ctx.textAlign = "center";
    ctx.fillText(`${m} m`, x + w / 2, y - 10);
    ctx.textAlign = "start";
  }

  // ---------------------------------------------------------------- hit testing

  /**
   * What is under the screen point, in screen pixels and by priority: challenge
   * markers, staff and puppets (generous radius), gates, visitors, paths, zones.
   */
  hitTest(px, py, { agents = true, puppetsOnly = false } = {}) {
    const st = this.app.state;
    const map = st.map;
    const [wx, wy] = this.toWorld(px, py);
    const res = { wx, wy, inSite: map ? pointInPoly(wx, wy, map.perimeter) : false };
    if (!map) return { ...res, kind: "none" };
    const f = st.frame;
    const fresh = f && this.drawn === f.n;
    if (agents && !puppetsOnly) {
      for (const c of st.status?.challenges ?? []) {
        if (c.x == null) continue;
        const [cx, cy] = this.toScreen(c.x, c.y);
        if ((cx - px) ** 2 + (cy - py) ** 2 <= 17 * 17) return { ...res, kind: "challenge", id: c.id };
      }
    }
    if (agents && fresh) {
      const sp = this.specialFor(f);
      let best = -1, bd = 15 * 15;
      const scan = (list) => {
        for (const i of list) {
          const [qx, qy] = this.pos(i);
          const dx = qx - px, dy = qy - py;
          const d2 = dx * dx + dy * dy;
          if (d2 < bd) {
            bd = d2;
            best = i;
          }
        }
      };
      scan(sp.puppets);
      if (!puppetsOnly) scan(sp.staff);
      if (best >= 0) return { ...res, kind: "agent", id: f.ids[best], index: best, flags: f.attrs[4 * best] };
      if (puppetsOnly) return { ...res, kind: "none" };
    }
    for (const g of map.gates) {
      const [gx, gy] = this.toScreen(g.x, g.y);
      if ((gx - px) ** 2 + (gy - py) ** 2 <= 17 * 17) return { ...res, kind: "gate", id: g.id };
    }
    if (agents) {
      let best = null, bd = Infinity;
      for (const d of this.poiDrawn ?? []) {
        const d2 = (d.x - px) ** 2 + (d.y - py) ** 2;
        if (d2 <= d.r * d.r && d2 < bd) {
          bd = d2;
          best = d;
        }
      }
      if (best?.kind === "poi") return { ...res, kind: "poi", id: best.id };
      if (best) return { ...res, kind: "poicluster", key: `${Math.round(best.x)}:${Math.round(best.y)}`, ids: best.ids, counts: best.counts, sx: best.x, sy: best.y };
    }
    if (agents && fresh && this.app.layers.dots) {
      const lim = Math.max(6, this.dotRadius() + 4);
      let best = -1, bd = lim * lim;
      const a = f.attrs;
      for (let i = 0; i < f.n; i++) {
        const dx = this.sx[i] - px, dy = this.sy[i] - py;
        const d2 = dx * dx + dy * dy;
        if (d2 < bd && !(a[4 * i] & (FLAG.STAFF | FLAG.PUPPET))) {
          bd = d2;
          best = i;
        }
      }
      if (best >= 0) return { ...res, kind: "agent", id: f.ids[best], index: best, flags: f.attrs[4 * best] };
    }
    let bestPath = null, bestD = Infinity;
    for (const p of map.paths) {
      const dist = segDist(wx, wy, p.ax, p.ay, p.bx, p.by);
      const tol = Math.max((p.width_m || 4) / 2, 5 / this.cam.s);
      if (dist <= tol && dist < bestD) {
        bestD = dist;
        bestPath = p;
      }
    }
    // a path end inside a zone belongs to the zone
    const zone = map.zones.find((z) => {
      const b = z.bbox;
      return wx >= b[0] && wx <= b[2] && wy >= b[1] && wy <= b[3] && pointInPoly(wx, wy, z.polygon);
    });
    if (bestPath && !zone) return { ...res, kind: "path", id: bestPath.id };
    if (zone) return { ...res, kind: "zone", id: zone.id };
    return { ...res, kind: "none" };
  }

  // ---------------------------------------------------------------- input

  bindEvents() {
    const c = this.canvas;
    const pos = (ev) => {
      const r = c.getBoundingClientRect();
      return [ev.clientX - r.left, ev.clientY - r.top];
    };
    c.addEventListener("wheel", (ev) => {
      ev.preventDefault();
      const [x, y] = pos(ev);
      const dy = ev.deltaMode === 1 ? ev.deltaY * 16 : ev.deltaY;
      this.zoomBy(Math.exp(-dy * 0.0015), x, y);
      this.app.onMapInteract?.();
    }, { passive: false });
    c.addEventListener("contextmenu", (ev) => ev.preventDefault());
    c.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 && ev.button !== 1 && ev.button !== 2) return;
      const [x, y] = pos(ev);
      c.setPointerCapture(ev.pointerId);
      const app = this.app;
      app.onMapInteract?.();
      const [wx, wy] = this.toWorld(x, y);
      if (ev.button === 0 && app.tool === "puppet" && !app.pick) {
        const hit = this.hitTest(x, y, { puppetsOnly: true });
        if (hit.kind === "agent") {
          this.drag = { kind: "puppet", id: hit.id, x0: x, y0: y, moved: false };
          app.puppetDrag = { id: hit.id, screen: [x, y], world: [wx, wy] };
          return;
        }
      }
      if (ev.button === 0 && ev.shiftKey && app.tool === "select" && !app.pick) {
        this.drag = { kind: "region", wx, wy, r: 0, x0: x, y0: y, moved: false };
        return;
      }
      this.drag = { kind: "pan", x0: x, y0: y, cx: this.cam.x, cy: this.cam.y, moved: false, button: ev.button };
    });
    c.addEventListener("pointermove", (ev) => {
      const [x, y] = pos(ev);
      this.mouse = { x, y };
      const d = this.drag;
      const app = this.app;
      if (d) {
        if (!d.moved && Math.hypot(x - d.x0, y - d.y0) > 4) d.moved = true;
        if (d.kind === "pan" && d.moved) {
          this.cam.x = d.cx - (x - d.x0) / this.cam.s;
          this.cam.y = d.cy + (y - d.y0) / this.cam.s;
          if (app.follow) app.setFollow?.(false);
          c.style.cursor = "grabbing";
        } else if (d.kind === "region") {
          const [wx, wy] = this.toWorld(x, y);
          d.r = Math.hypot(wx - d.wx, wy - d.wy);
        } else if (d.kind === "puppet" && d.moved) {
          const [wx, wy] = this.toWorld(x, y);
          app.puppetDrag = { id: d.id, screen: [x, y], world: [wx, wy] };
          app.onPuppetMove?.(d.id, [wx, wy], false);
        }
      }
      app.onHover?.(x, y);
    });
    const end = (ev) => {
      const d = this.drag;
      this.drag = null;
      c.style.cursor = "";
      if (!d) return;
      const [x, y] = pos(ev);
      const app = this.app;
      if (d.kind === "region") {
        if (d.r >= 3) app.onRegion?.(d.wx, d.wy, d.r);
        return;
      }
      if (d.kind === "puppet") {
        app.puppetDrag = null;
        if (d.moved) {
          const [wx, wy] = this.toWorld(x, y);
          app.onPuppetMove?.(d.id, [wx, wy], true);
        } else {
          app.onMapClick?.(this.hitTest(x, y), ev);
        }
        return;
      }
      if (!d.moved && ev.type === "pointerup") {
        if (d.button === 2) app.onRightClick?.(this.hitTest(x, y), ev, x, y);
        else if (d.button === 0) app.onMapClick?.(this.hitTest(x, y), ev);
      }
    };
    c.addEventListener("pointerup", end);
    c.addEventListener("pointercancel", end);
    c.addEventListener("pointerleave", () => {
      this.mouse = null;
      this.app.onHover?.(null, null);
    });
  }
}

function ring(ctx, x, y, r, color, w) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.lineWidth = w + 2.5;
  ctx.strokeStyle = alpha(T.bg, 0.75);
  ctx.stroke();
  ctx.lineWidth = w;
  ctx.strokeStyle = color;
  ctx.stroke();
}


/** Simulated seconds left as m:ss (negative: overdue). */
export function clockLeft(s) {
  const neg = s < 0;
  s = Math.abs(Math.round(s));
  return `${neg ? "−" : ""}${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function polyPath(poly) {
  const p = new Path2D();
  poly.forEach(([x, y], i) => (i ? p.lineTo(x, y) : p.moveTo(x, y)));
  p.closePath();
  return p;
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

export function fmtInt(v) {
  if (v == null || !isFinite(v)) return "—";
  return Math.round(v).toLocaleString("ro-RO");
}
