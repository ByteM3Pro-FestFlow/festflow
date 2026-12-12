// Map canvas: camera, static layers, batched dots, overlays, hit testing.

import { FLAG, STATE, STATE_LABELS, DEST_EXIT, DEST_PROMENADE, NO_REPORT } from "./protocol.js";
import { pointInPoly, segDist } from "./store.js";

export const COLORS = {
  bg: "#0a0e13",
  site: "#121922",
  siteEdge: "#3a4a5e",
  grid: "rgba(150,170,200,0.05)",
  path: "#263140",
  pathEdge: "#2f3c4e",
  text: "#d8e0ea",
  textDim: "#8796a8",
  accent: "#6ea8fe",
  ok: "#4fd18b",
  warn: "#f5b031",
  bad: "#ff5468",
  ticket: "#f5b031",
  promenade: "#2fc6e8",
  staff: "#d16bff",
  puppet: "#ffffff",
};

const ZONE_FILL = {
  stage: ["rgba(126,98,196,0.20)", "rgba(160,132,230,0.55)"],
  bar: ["rgba(186,128,62,0.20)", "rgba(220,160,90,0.55)"],
  stand: ["rgba(70,150,120,0.20)", "rgba(100,190,150,0.55)"],
  attraction: ["rgba(70,118,186,0.20)", "rgba(110,160,226,0.55)"],
};
const ZONE_FILL_DEFAULT = ["rgba(120,130,150,0.18)", "rgba(160,170,190,0.5)"];

// Dot palettes per colour mode. Order = draw order (later on top).
const DEST_HUES = ["#338ced", "#e76624", "#00b894", "#e0b020", "#e24d8b", "#33c24a", "#9887ef", "#eb6263", "#7fd4e8", "#c9a36b"];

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
        { label: STATE_LABELS[5], color: "#8a94a6" },
        { label: STATE_LABELS[4], color: "#c7a6ff" },
        { label: STATE_LABELS[3], color: "#4fd18b" },
        { label: STATE_LABELS[2], color: "#4ea8ff" },
        { label: STATE_LABELS[1], color: "#ff8a4c" },
        { label: "Necunoscut", color: "#555f6e" },
      ];
    case "dest": {
      const p = [
        { label: "Fără țintă", color: "#4a5566" },
        { label: "Promenadă", color: "#8796a8" },
        { label: "Ieșire", color: "#ffffff" },
      ];
      (map?.zones ?? []).forEach((z, i) => p.push({ label: z.name, color: DEST_HUES[i % DEST_HUES.length], zoneIndex: z.index }));
      return p;
    }
    case "mismatch":
      return [
        { label: "Fără aplicație", color: "#3d4757" },
        { label: "Telefon corect", color: "#2a8fa6" },
        { label: "Telefon în altă zonă", color: "#ff5468" },
      ];
    case "audience":
    default:
      return [
        { label: "Promenadă", color: COLORS.promenade },
        { label: "Bilet", color: COLORS.ticket },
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

function occColor(r) {
  if (!(r > 0)) return null;
  if (r < 0.5) return `rgba(245,176,49,${0.05 + r * 0.22})`;
  if (r < 0.85) return `rgba(255,140,60,${0.16 + (r - 0.5) * 0.4})`;
  return `rgba(255,84,104,${Math.min(0.5, 0.3 + (r - 0.85) * 0.6)})`;
}

function densityColor(d) {
  // people per m²: calm < 0.5, busy ~1.5, critical >= 3
  if (!(d > 0.3)) return null;
  if (d < 1.5) return `rgba(245,176,49,${0.25 + (d - 0.3) * 0.4})`;
  if (d < 3) return `rgba(255,120,60,${0.6 + (d - 1.5) * 0.2})`;
  return "rgba(255,84,104,0.95)";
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
    this.zonePaths = new Map();
    this.sitePath = null;
    this.mapId = null;
    this.drag = null;
    this.mouse = null;
    this.fittedFor = null;
    this.bindEvents();
  }

  setMap(map) {
    this.zonePaths.clear();
    this.sitePath = polyPath(map.perimeter);
    for (const z of map.zones) this.zonePaths.set(z.id, polyPath(z.polygon));
    this.classes = null;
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
    const pad = 40;
    const s = Math.min((this.W - 2 * pad) / Math.max(1, x1 - x0), (this.H - 2 * pad) / Math.max(1, y1 - y0));
    this.cam = { x: (x0 + x1) / 2, y: (y0 + y1) / 2, s: Math.max(0.1, s) };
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

  // ---------------------------------------------------------------- drawing

  render(now) {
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
    ctx.lineWidth = 1.5 / s;
    ctx.strokeStyle = COLORS.siteEdge;
    ctx.stroke(this.sitePath);

    // paths
    ctx.lineCap = "round";
    for (const p of map.paths) {
      ctx.beginPath();
      ctx.moveTo(p.ax, p.ay);
      ctx.lineTo(p.bx, p.by);
      ctx.lineWidth = Math.max(p.width_m || 4, 1.5 / s);
      ctx.strokeStyle = p.type === "promenade" ? COLORS.path : "#222b37";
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
      ctx.lineWidth = Math.max(2.5 / s, (p.width_m || 4) * 0.35);
      ctx.strokeStyle = COLORS.bad;
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // zones
    for (const z of map.zones) {
      const path = this.zonePaths.get(z.id);
      const [fill, edge] = ZONE_FILL[z.type] ?? ZONE_FILL_DEFAULT;
      ctx.fillStyle = fill;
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
      ctx.lineWidth = 1.2 / s;
      ctx.strokeStyle = edge;
      ctx.stroke(path);
      if (row?.closed) this.hatch(path, "rgba(255,84,104,0.35)");
    }

    // selection shapes under the dots
    this.drawSelectionUnder(map, s);

    // dots
    this.drawDots(now);

    // overlays in screen space
    this.screenTransform();
    this.drawSelectionOver(map);
    this.drawGates(map, status);
    if (L.labels) this.drawLabels(map, zoneRows);
    this.drawInteraction();
    this.drawScale();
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
    this.screenTransform();
    const ctx = this.ctx;
    const n = f.n;
    const sx = this.sx, sy = this.sy;
    const W = this.W, H = this.H;
    const r = Math.max(1.1, Math.min(3.6, this.cam.s * 0.5));
    const d = r * 2;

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
      ctx.fillStyle = "rgba(220,230,255,0.22)";
      ctx.fill();
    }

    if (!app.layers.dots) return;
    if (!this.classes || this.classes.frame !== f || this.classes.mode !== app.colorMode) {
      this.classes = classify(f, app.colorMode, app.state.map);
      app.onClassified?.(this.classes);
    }
    const C = this.classes;
    const drag = app.puppetDrag;
    const round = r >= 2.2; // squares are cheaper; circles once dots are big enough to see the shape
    const TAU = Math.PI * 2;
    for (let c = 0; c < C.pal.length; c++) {
      const a = C.starts[c], b = C.starts[c + 1];
      if (a === b) continue;
      ctx.beginPath();
      for (let q = a; q < b; q++) {
        const i = C.order[q];
        const x = sx[i], y = sy[i];
        if (x < -4 || y < -4 || x > W + 4 || y > H + 4) continue;
        if (round) {
          ctx.moveTo(x + r, y);
          ctx.arc(x, y, r, 0, TAU);
        } else ctx.rect(x - r, y - r, d, d);
      }
      ctx.fillStyle = C.pal[c].color;
      ctx.fill();
    }
    // staff and puppets get a ring so they are found at any zoom
    const attrs = f.attrs;
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      if (!(attrs[4 * i] & FLAG.STAFF)) continue;
      ctx.moveTo(sx[i] + r + 2, sy[i]);
      ctx.arc(sx[i], sy[i], r + 2, 0, Math.PI * 2);
    }
    ctx.lineWidth = 1.2;
    ctx.strokeStyle = COLORS.staff;
    ctx.stroke();
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      if (!(attrs[4 * i] & FLAG.PUPPET)) continue;
      let x = sx[i], y = sy[i];
      if (drag && drag.id === f.ids[i] && drag.screen) [x, y] = drag.screen;
      ctx.moveTo(x + r + 4, y);
      ctx.arc(x, y, r + 4, 0, Math.PI * 2);
      ctx.moveTo(x + 2.5, y);
      ctx.arc(x, y, 2.5, 0, Math.PI * 2);
    }
    ctx.lineWidth = 2;
    ctx.strokeStyle = "#ff5fa2";
    ctx.stroke();
    if (app.layers.manual) {
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        if (!(attrs[4 * i] & FLAG.MANUAL)) continue;
        ctx.rect(sx[i] - r - 1.5, sy[i] - r - 1.5, d + 3, d + 3);
      }
      ctx.lineWidth = 1;
      ctx.strokeStyle = "rgba(255,255,255,0.32)";
      ctx.stroke();
    }
  }

  drawSelectionUnder(map, s) {
    const ctx = this.ctx;
    const sel = this.app.sel;
    if (!sel) return;
    if (sel.kind === "zone") {
      const p = this.zonePaths.get(sel.id);
      if (p) {
        ctx.fillStyle = "rgba(110,168,254,0.10)";
        ctx.fill(p);
      }
    } else if (sel.kind === "path") {
      const p = map.pathById.get(sel.id);
      if (p) {
        ctx.beginPath();
        ctx.moveTo(p.ax, p.ay);
        ctx.lineTo(p.bx, p.by);
        ctx.lineWidth = Math.max((p.width_m || 4) + 6 / s, 6 / s);
        ctx.strokeStyle = "rgba(110,168,254,0.35)";
        ctx.stroke();
      }
    }
  }

  drawSelectionOver(map) {
    const ctx = this.ctx;
    const app = this.app;
    const sel = app.sel;
    const data = app.selData;
    if (!sel) return;
    ctx.save();
    ctx.strokeStyle = COLORS.accent;
    ctx.fillStyle = COLORS.accent;
    if (sel.kind === "zone") {
      this.worldTransform();
      ctx.lineWidth = 2.5 / this.cam.s;
      const p = this.zonePaths.get(sel.id);
      if (p) ctx.stroke(p);
      this.screenTransform();
    } else if (sel.kind === "gate") {
      const g = map.gateById.get(sel.id);
      if (g) {
        const [x, y] = this.toScreen(g.x, g.y);
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(x, y, 14, 0, Math.PI * 2);
        ctx.stroke();
      }
    } else if (sel.kind === "region") {
      const [x, y] = this.toScreen(sel.x, sel.y);
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(x, y, sel.r * this.cam.s, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = "rgba(110,168,254,0.07)";
      ctx.fill();
    } else if (sel.kind === "group" && data?.centroid) {
      const [x, y] = this.toScreen(data.centroid[0], data.centroid[1]);
      ctx.setLineDash([3, 3]);
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(x, y, Math.max(8, (data.spread_m || 5) * this.cam.s), 0, Math.PI * 2);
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
      ctx.lineWidth = 2;
      ctx.setLineDash([7, 5]);
      ctx.strokeStyle = "rgba(110,168,254,0.85)";
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.arc(x, y, 5, 0, Math.PI * 2);
      ctx.fillStyle = COLORS.accent;
      ctx.fill();
    }

    // highlighted agents (selected agent, group members, samples)
    const idx = app.highlightIdx;
    if (idx && idx.length && this.drawn) {
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = "#ffffff";
      ctx.beginPath();
      for (const i of idx) {
        if (i >= this.drawn) continue;
        ctx.moveTo(this.sx[i] + 6, this.sy[i]);
        ctx.arc(this.sx[i], this.sy[i], 6, 0, Math.PI * 2);
      }
      ctx.stroke();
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
        ctx.fillStyle = "rgba(255,84,104,0.9)";
        ctx.fill();
        if (data?.accuracy_m) {
          ctx.beginPath();
          ctx.arc(rx, ry, data.accuracy_m * this.cam.s, 0, Math.PI * 2);
          ctx.lineWidth = 1;
          ctx.strokeStyle = "rgba(255,84,104,0.35)";
          ctx.stroke();
        }
      }
      ctx.beginPath();
      ctx.arc(x, y, 9, 0, Math.PI * 2);
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = COLORS.accent;
      ctx.stroke();
    }
    ctx.restore();
  }

  drawGates(map, status) {
    const ctx = this.ctx;
    const rows = new Map((status?.gates ?? []).map((g) => [g.id, g]));
    ctx.font = "600 11px system-ui, sans-serif";
    ctx.textBaseline = "middle";
    for (const g of map.gates) {
      const [x, y] = this.toScreen(g.x, g.y);
      const row = rows.get(g.id);
      const open = row ? row.open !== false : true;
      ctx.beginPath();
      ctx.arc(x, y, 7, 0, Math.PI * 2);
      ctx.fillStyle = "#0a0e13";
      ctx.fill();
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = open ? COLORS.ok : COLORS.bad;
      ctx.stroke();
      if (!open) {
        ctx.beginPath();
        ctx.moveTo(x - 4, y - 4);
        ctx.lineTo(x + 4, y + 4);
        ctx.moveTo(x + 4, y - 4);
        ctx.lineTo(x - 4, y + 4);
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      if (this.app.layers.queues && row && row.queue != null) {
        const q = row.queue;
        const text = `${q}`;
        const w = ctx.measureText(text).width + 10;
        const bx = x + 11, by = y - 9;
        ctx.fillStyle = q > 200 ? COLORS.bad : q > 50 ? COLORS.warn : "#2a3546";
        roundRect(ctx, bx, by, w, 18, 4);
        ctx.fill();
        ctx.fillStyle = q > 50 ? "#0a0e13" : COLORS.text;
        ctx.fillText(text, bx + 5, by + 9.5);
      }
      if (this.app.layers.labels && this.cam.s > 0.9) {
        ctx.fillStyle = COLORS.textDim;
        ctx.font = "500 10px system-ui, sans-serif";
        ctx.fillText(g.name ?? g.id, x + 11, y + 15);
        ctx.font = "600 11px system-ui, sans-serif";
      }
    }
  }

  drawLabels(map, zoneRows) {
    const ctx = this.ctx;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const s = this.cam.s;
    for (const z of map.zones) {
      const [cx, cy] = this.toScreen(z.centroid[0], z.centroid[1]);
      const wpx = (z.bbox[2] - z.bbox[0]) * s;
      if (wpx < 34) continue;
      const row = zoneRows.get(z.id);
      const size = Math.max(10, Math.min(13, wpx / 9));
      ctx.font = `600 ${size}px system-ui, sans-serif`;
      ctx.lineJoin = "round";
      ctx.lineWidth = 3;
      ctx.strokeStyle = "rgba(10,14,19,0.85)";
      ctx.strokeText(z.name, cx, cy - (row ? 8 : 0));
      ctx.fillStyle = "rgba(216,224,234,0.95)";
      ctx.fillText(z.name, cx, cy - (row ? 8 : 0));
      if (row) {
        const cap = row.capacity ?? z.capacity;
        const ratio = cap ? row.people / cap : 0;
        ctx.font = `500 ${size - 1}px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`;
        ctx.fillStyle = ratio >= 0.9 ? COLORS.bad : ratio >= 0.7 ? COLORS.warn : COLORS.textDim;
        const txt = cap ? `${fmtInt(row.people)} / ${fmtInt(cap)}` : fmtInt(row.people);
        const label = row.closed ? `ÎNCHIS · ${txt}` : txt;
        ctx.strokeText(label, cx, cy + 8);
        ctx.fillText(label, cx, cy + 8);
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
      ctx.font = "500 11px system-ui, sans-serif";
      ctx.fillText(`r ${Math.round(d.r)} m`, x + d.r * this.cam.s + 6, y);
    }
    const m = this.mouse;
    const tool = this.app.tool;
    if (m && (tool === "wave" || tool === "puppet" || tool === "staff" || (tool === "direct" && this.app.directNeedsPoint?.()))) {
      ctx.beginPath();
      ctx.arc(m.x, m.y, 10, 0, Math.PI * 2);
      ctx.moveTo(m.x - 15, m.y);
      ctx.lineTo(m.x - 5, m.y);
      ctx.moveTo(m.x + 5, m.y);
      ctx.lineTo(m.x + 15, m.y);
      ctx.moveTo(m.x, m.y - 15);
      ctx.lineTo(m.x, m.y - 5);
      ctx.moveTo(m.x, m.y + 5);
      ctx.lineTo(m.x, m.y + 15);
      ctx.lineWidth = 1.2;
      ctx.strokeStyle = tool === "wave" ? COLORS.warn : tool === "puppet" ? "#ff5fa2" : tool === "staff" ? COLORS.staff : COLORS.accent;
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
    const x = this.W - w - 16, y = this.H - 16;
    ctx.beginPath();
    ctx.moveTo(x, y - 5);
    ctx.lineTo(x, y);
    ctx.lineTo(x + w, y);
    ctx.lineTo(x + w, y - 5);
    ctx.lineWidth = 1;
    ctx.strokeStyle = COLORS.textDim;
    ctx.stroke();
    ctx.fillStyle = COLORS.textDim;
    ctx.font = "500 10px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`${m} m`, x + w / 2, y - 8);
    ctx.textAlign = "start";
  }

  // ---------------------------------------------------------------- hit testing

  /** What is under the screen point. Agents first, then gates, zones, paths. */
  hitTest(px, py, { agents = true, puppetsOnly = false } = {}) {
    const st = this.app.state;
    const map = st.map;
    const [wx, wy] = this.toWorld(px, py);
    const res = { wx, wy, inSite: map ? pointInPoly(wx, wy, map.perimeter) : false };
    if (!map) return { ...res, kind: "none" };
    const f = st.frame;
    if (agents && f && this.drawn === f.n && (this.app.layers.dots || puppetsOnly)) {
      let best = -1, bd = puppetsOnly ? 14 * 14 : 7 * 7;
      for (let i = 0; i < f.n; i++) {
        if (puppetsOnly && !(f.attrs[4 * i] & FLAG.PUPPET)) continue;
        const dx = this.sx[i] - px, dy = this.sy[i] - py;
        const d2 = dx * dx + dy * dy;
        if (d2 < bd) {
          bd = d2;
          best = i;
        }
      }
      if (best >= 0) return { ...res, kind: "agent", id: f.ids[best], index: best, flags: f.attrs[4 * best] };
      if (puppetsOnly) return { ...res, kind: "none" };
    }
    for (const g of map.gates) {
      const [gx, gy] = this.toScreen(g.x, g.y);
      if ((gx - px) ** 2 + (gy - py) ** 2 < 12 * 12) return { ...res, kind: "gate", id: g.id };
    }
    for (const z of map.zones) {
      const b = z.bbox;
      if (wx < b[0] || wx > b[2] || wy < b[1] || wy > b[3]) continue;
      if (pointInPoly(wx, wy, z.polygon)) return { ...res, kind: "zone", id: z.id };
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
    if (bestPath) return { ...res, kind: "path", id: bestPath.id };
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
    }, { passive: false });
    c.addEventListener("contextmenu", (ev) => ev.preventDefault());
    c.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 && ev.button !== 1 && ev.button !== 2) return;
      const [x, y] = pos(ev);
      c.setPointerCapture(ev.pointerId);
      const app = this.app;
      const [wx, wy] = this.toWorld(x, y);
      if (ev.button === 0 && app.tool === "puppet") {
        const hit = this.hitTest(x, y, { puppetsOnly: true });
        if (hit.kind === "agent") {
          this.drag = { kind: "puppet", id: hit.id, x0: x, y0: y, moved: false };
          app.puppetDrag = { id: hit.id, screen: [x, y], world: [wx, wy] };
          return;
        }
      }
      if (ev.button === 0 && ev.shiftKey && app.tool === "select") {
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
        if (!d.moved && Math.hypot(x - d.x0, y - d.y0) > 3) d.moved = true;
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
        if (d.button === 2) app.onRightClick?.(this.hitTest(x, y), ev);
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
