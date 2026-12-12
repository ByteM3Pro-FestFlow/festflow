// Small time-series charts on canvas, no library. One y axis per chart.

import { localTime } from "./protocol.js";
import { STIL, FONT, withAlpha } from "./stil.js";

const AXIS = STIL.dim;
const GRID = withAlpha(STIL.text, 0.06);
const TEXT = STIL.text;

export class Chart {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.data = null;
    this.hoverX = null;
    canvas.addEventListener("pointermove", (ev) => {
      const r = canvas.getBoundingClientRect();
      this.hoverX = ev.clientX - r.left;
      this.draw();
    });
    canvas.addEventListener("pointerleave", () => {
      this.hoverX = null;
      this.draw();
    });
  }

  /**
   * data: {t0, step, clock, series: [{label, color, data: number[], stack?, dash?, width?, fill?}],
   *        markers: [{t, label}], nowT, yUnit}
   */
  set(data) {
    this.data = data;
    this.draw();
  }

  draw() {
    const c = this.canvas;
    const r = c.getBoundingClientRect();
    if (r.width < 10 || r.height < 10) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const W = Math.round(r.width), H = Math.round(r.height);
    if (c.width !== W * dpr || c.height !== H * dpr) {
      c.width = W * dpr;
      c.height = H * dpr;
    }
    const ctx = this.ctx;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const d = this.data;
    ctx.font = `500 11px ${FONT}`;
    if (!d || !d.series?.length || !d.series.some((s) => s.data?.length)) {
      ctx.fillStyle = AXIS;
      ctx.textAlign = "center";
      ctx.fillText("Fără date încă", W / 2, H / 2);
      ctx.textAlign = "start";
      return;
    }
    const len = Math.max(...d.series.map((s) => s.data?.length ?? 0));
    const step = d.step || 60;
    const t0 = d.t0 || 0;
    const tEnd = t0 + Math.max(1, len - 1) * step;

    // stacked totals
    const stacked = d.series.filter((s) => s.stack);
    const stackTop = new Float64Array(len);
    const bases = new Map();
    for (const s of stacked) {
      const base = Float64Array.from(stackTop);
      bases.set(s, base);
      for (let i = 0; i < len; i++) stackTop[i] += +s.data?.[i] || 0;
    }
    let yMax = 1;
    for (const s of d.series) for (const v of s.data ?? []) if (+v > yMax) yMax = +v;
    for (const v of stackTop) if (v > yMax) yMax = v;
    yMax = niceMax(yMax);

    const L = 44, R = 8, T = 20, B = 20;
    const pw = W - L - R, ph = H - T - B;
    const X = (t) => L + ((t - t0) / Math.max(1, tEnd - t0)) * pw;
    const Y = (v) => T + ph - (v / yMax) * ph;

    // grid + y labels
    ctx.strokeStyle = GRID;
    ctx.lineWidth = 1;
    ctx.fillStyle = AXIS;
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let k = 0; k <= 4; k++) {
      const v = (yMax * k) / 4;
      const y = Math.round(Y(v)) + 0.5;
      ctx.beginPath();
      ctx.moveTo(L, y);
      ctx.lineTo(W - R, y);
      ctx.stroke();
      ctx.fillText(shortNum(v), L - 5, y);
    }
    // x labels (local time)
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const span = tEnd - t0;
    const tick = [600, 1800, 3600, 7200, 10800].find((s) => span / s <= 6) ?? 14400;
    for (let t = Math.ceil(t0 / tick) * tick; t <= tEnd; t += tick) {
      ctx.fillText(localTime(d.clock, t), X(t), H - B + 4);
    }
    // lineup markers
    ctx.textAlign = "left";
    for (const m of d.markers ?? []) {
      if (m.t < t0 || m.t > tEnd) continue;
      const x = Math.round(X(m.t)) + 0.5;
      ctx.strokeStyle = m.kind === "closing" ? withAlpha(STIL.error, 0.6) : withAlpha(STIL.staff, 0.5);
      ctx.setLineDash([2, 3]);
      ctx.beginPath();
      ctx.moveTo(x, T);
      ctx.lineTo(x, T + ph);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // areas (stacked) then lines
    for (const s of stacked) {
      const base = bases.get(s);
      ctx.beginPath();
      for (let i = 0; i < len; i++) {
        const x = X(t0 + i * step), y = Y(base[i] + (+s.data?.[i] || 0));
        i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      }
      for (let i = len - 1; i >= 0; i--) ctx.lineTo(X(t0 + i * step), Y(base[i]));
      ctx.closePath();
      ctx.globalAlpha = 0.4;
      ctx.fillStyle = s.color;
      ctx.fill();
      ctx.globalAlpha = 1;
    }
    for (const s of d.series) {
      if (s.stack && !s.line) continue;
      const data = s.data ?? [];
      if (!data.length) continue;
      ctx.beginPath();
      let started = false;
      for (let i = 0; i < data.length; i++) {
        const v = data[i];
        if (v == null || !isFinite(v)) {
          started = false;
          continue;
        }
        const x = X(t0 + i * step), y = Y(+v);
        if (started) ctx.lineTo(x, y);
        else ctx.moveTo(x, y);
        started = true;
      }
      ctx.lineWidth = s.width ?? 2;
      ctx.strokeStyle = s.color;
      ctx.setLineDash(s.dash ?? []);
      ctx.lineJoin = "round";
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // now marker
    if (d.nowT != null && d.nowT >= t0 && d.nowT <= tEnd + step) {
      const x = Math.min(W - R, X(d.nowT));
      ctx.strokeStyle = withAlpha(STIL.text, 0.35);
      ctx.beginPath();
      ctx.moveTo(x, T);
      ctx.lineTo(x, T + ph);
      ctx.stroke();
    }

    // legend
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    let lx = L;
    for (const s of d.series) {
      if (s.noLegend) continue;
      ctx.fillStyle = s.color;
      ctx.fillRect(lx, 6, 10, s.stack ? 8 : 3);
      ctx.fillStyle = TEXT;
      ctx.fillText(s.label, lx + 14, 9);
      lx += ctx.measureText(s.label).width + 28;
    }

    // hover crosshair + values
    if (this.hoverX != null && this.hoverX >= L && this.hoverX <= W - R) {
      const i = Math.max(0, Math.min(len - 1, Math.round(((this.hoverX - L) / pw) * (len - 1))));
      const t = t0 + i * step;
      const x = X(t);
      ctx.strokeStyle = withAlpha(STIL.text, 0.5);
      ctx.beginPath();
      ctx.moveTo(x, T);
      ctx.lineTo(x, T + ph);
      ctx.stroke();
      const lines = [localTime(d.clock, t)];
      for (const s of d.series) {
        const v = s.data?.[i];
        lines.push(`${s.label}: ${v == null ? "—" : Math.round(v).toLocaleString("ro-RO")}`);
        if (v != null && isFinite(v)) {
          const y = s.stack ? Y(bases.get(s)[i] + +v) : Y(+v);
          ctx.beginPath();
          ctx.arc(x, y, 3, 0, Math.PI * 2);
          ctx.fillStyle = s.color;
          ctx.fill();
        }
      }
      const m = (d.markers ?? []).find((mk) => Math.abs(mk.t - t) < step * 2);
      if (m) lines.push(`▸ ${m.label}`);
      const tw = Math.max(...lines.map((l) => ctx.measureText(l).width)) + 12;
      const th = lines.length * 13 + 6;
      let bx = x + 8;
      if (bx + tw > W - 2) bx = x - 8 - tw;
      const by = T + 2;
      ctx.fillStyle = withAlpha(STIL.raised, 0.96);
      ctx.strokeStyle = withAlpha(STIL.text, 0.16);
      ctx.fillRect(bx, by, tw, th);
      ctx.strokeRect(bx + 0.5, by + 0.5, tw - 1, th - 1);
      ctx.fillStyle = TEXT;
      lines.forEach((l, k) => ctx.fillText(l, bx + 6, by + 9 + k * 13));
    }
  }
}

function niceMax(v) {
  if (v <= 1) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

function shortNum(v) {
  if (v >= 10000) return `${Math.round(v / 1000)}k`;
  if (v >= 1000) return `${(v / 1000).toFixed(1).replace(".0", "")}k`;
  return `${Math.round(v)}`;
}
