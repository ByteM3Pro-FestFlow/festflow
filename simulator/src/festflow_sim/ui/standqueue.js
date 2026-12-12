// Stand queues on the map: a badge with the people in line at every stand that has a
// queue sensor, the line itself drawn as dots when zoomed in, and the pop-up that opens
// over the selected stand with its queue person by person and, on its second tab, what
// the sensor unit at that stand sees (`unitview.js`). Reads `status.sensors`
// (PROTOCOL.md, "Senzorii de coadă"); nothing here changes the protocol.

import { esc, fmt, h } from "./dom.js";
import { fmtDuration } from "./protocol.js";
import { categoryLabel, poiGlyph, poiIcon } from "./poi.js";
import { pref, setPref } from "./prefs.js";
import { ROW, WAIT_BAD_S, WAIT_WARN_S, standAt, standCommand, waitLevel } from "./sensors.js";
import { UNIT, UnitScene, drawUnitView, standLine } from "./unitview.js";

const FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
const LEVEL_COLOR = { "": "#4fd18b", warn: "#f5b031", bad: "#ff5468" };
const BADGE_FILL = { "": "#243044", warn: "#f5b031", bad: "#ff5468" };
const BADGE_TEXT = { "": "#e6ecf3", warn: "#0a0e13", bad: "#0a0e13" };

// ---------------------------------------------------------------- map layer

const DOTS_FROM = 3.2; // px per metre: from here on the line is drawn person by person
const DOTS_PER_ROW = 6;
const DOTS_MAX = 48;
const DOT_STEP_M = 0.9; // a person every 0.9 m: the line grows with the zoom, like the map
const DOT_STEP_MIN = 3.6;
const FAR_MIN_QUEUE = 5;

/**
 * Draw the queue of every stand over the markers `drawPois` just drew (screen space).
 * A single stand gets its own badge; a cluster of stands gets the sum of its lines,
 * coloured by the longest wait among them.
 */
export function drawStandQueues(view) {
  const app = view.app;
  if (!app.layers.queues || !app.layers.pois) return;
  const drawn = view.poiDrawn;
  if (!drawn?.length || !app.state.status?.sensors) return;
  const ctx = view.ctx;
  const s = view.cam.s;
  const far = s < 1.5; // the whole site on screen: only lines worth a look
  ctx.save();
  ctx.textBaseline = "middle";
  ctx.textAlign = "start";
  for (const d of drawn) {
    let queue = 0, wait = 0, closed = false, perPerson = 0;
    if (d.kind === "poi") {
      const at = standAt(app, d.id);
      if (!at) continue;
      queue = at.row[ROW.queue];
      wait = at.row[ROW.wait];
      closed = !at.row[ROW.open];
      perPerson = at.sensor.service_s / Math.max(1, at.row[ROW.servers]);
    } else if (d.kind === "poicluster") {
      for (const id of d.ids) {
        const at = standAt(app, id);
        if (!at) continue;
        queue += at.row[ROW.queue];
        wait = Math.max(wait, at.row[ROW.wait]);
      }
    } else continue;
    if (closed) {
      closedMark(ctx, d.x + d.r - 3, d.y - d.r + 3);
      continue;
    }
    if (queue <= 0) continue;
    const level = waitLevel(wait);
    if (far && !level && queue < FAR_MIN_QUEUE) continue;
    if (d.kind === "poi" && s >= DOTS_FROM) lineOfDots(ctx, d.x, d.y + d.r + 2, queue, perPerson, Math.max(DOT_STEP_MIN, DOT_STEP_M * s));
    badge(ctx, d.x + d.r - 4, d.y - d.r - 6, fmt(queue), level, far);
  }
  ctx.restore();
}

/** A pill with a small person and the number, its left edge at x and its centre at y. */
function badge(ctx, x, y, text, level, small) {
  const hgt = small ? 14 : 16;
  ctx.font = `700 ${small ? 10.5 : 11.5}px ${FONT}`;
  const w = ctx.measureText(text).width + 19;
  ctx.beginPath();
  ctx.roundRect(x, y - hgt / 2, w, hgt, hgt / 2);
  ctx.fillStyle = BADGE_FILL[level];
  ctx.fill();
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = "rgba(4,6,10,0.9)";
  ctx.stroke();
  ctx.fillStyle = BADGE_TEXT[level];
  person(ctx, x + 8, y, 0.8);
  ctx.fillText(text, x + 14, y + 0.5);
}

/** A head and shoulders, centred at (x, y), in the current fill colour. */
function person(ctx, x, y, k = 1) {
  ctx.beginPath();
  ctx.arc(x, y - 2.6 * k, 2.1 * k, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.arc(x, y + 4.6 * k, 4 * k, Math.PI, 0);
  ctx.fill();
}

function closedMark(ctx, x, y) {
  ctx.beginPath();
  ctx.arc(x, y, 6, 0, Math.PI * 2);
  ctx.fillStyle = "#ff5468";
  ctx.fill();
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = "rgba(4,6,10,0.9)";
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(x - 2.6, y - 2.6);
  ctx.lineTo(x + 2.6, y + 2.6);
  ctx.moveTo(x + 2.6, y - 2.6);
  ctx.lineTo(x - 2.6, y + 2.6);
  ctx.lineWidth = 1.8;
  ctx.strokeStyle = "#0a0e13";
  ctx.stroke();
}

/**
 * The line under a stand, one dot a person (the first DOTS_MAX of them), folded every
 * few people. Each dot has the colour of that person's own wait, so the place where
 * the line turns long shows. The badge above the stand carries the full count.
 */
function lineOfDots(ctx, cx, top, queue, perPerson, step) {
  const n = Math.min(queue, DOTS_MAX);
  const r = Math.max(1.3, Math.min(2.8, step * 0.34));
  const cols = Math.min(n, DOTS_PER_ROW);
  const x0 = cx - ((cols - 1) * step) / 2;
  const rows = Math.ceil(n / DOTS_PER_ROW);
  // a dark plate under the line, so it reads over the crowd
  ctx.beginPath();
  ctx.roundRect(x0 - r - 2.5, top, (cols - 1) * step + 2 * r + 5, (rows - 1) * step + 2 * r + 5, 4);
  ctx.fillStyle = "rgba(6,9,14,0.78)";
  ctx.fill();
  for (let i = 0; i < n; i++) {
    const row = Math.floor(i / DOTS_PER_ROW);
    const col = i % DOTS_PER_ROW;
    const x = x0 + (row % 2 ? cols - 1 - col : col) * step;
    const y = top + r + 2.5 + row * step;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = LEVEL_COLOR[waitLevel((i + 1) * perPerson)];
    ctx.fill();
  }
}

// ---------------------------------------------------------------- pop-up

const PEOPLE_PER_ROW = 12;
const PEOPLE_MAX = 60;
const PERSON_SVG = `<svg viewBox="0 0 12 16" width="12" height="16" aria-hidden="true"><circle cx="6" cy="3.6" r="3"/><path d="M0.8 16v-3.2a5.2 5.2 0 0 1 10.4 0V16z"/></svg>`;

const UNIT_VIEW_H = 168; // CSS pixels
const UNIT_TRAIL = 6; // earlier radar frames drawn behind the people
const UNIT_READ_MS = 200; // the figures under the view change at most this often

/**
 * The pop-up over the selected stand: how many people are in line, the wait, and the
 * line itself with the service points at its head, or, on the second tab, what the
 * stand's sensor unit sees. It follows the stand as the map moves and closes with the
 * selection, with its × or with Esc.
 */
export class QueuePopup {
  constructor(app, parent) {
    this.app = app;
    this.el = h("div.qpop.hidden", { role: "dialog", "aria-label": "Coada la standul selectat" });
    parent.append(this.el);
    this.poiId = null; // the stand shown
    this.dismissed = null; // a stand whose pop-up was closed by hand
    this.key = "";
    this.shown = 0; // people drawn at the last render, to animate only the new ones
    this.tab = pref("queuePopupTab", "line") === "unit" ? "unit" : "line";
    this.scene = null; // what the stand's unit sees, while its tab is open
    this.trail = [];
    this.line = null;
    this.clock = null; // the last status: its simulated second, when it came, the speed
    this.status = null;
    this.readAt = 0;
    this.el.addEventListener("click", (ev) => {
      const act = ev.target.closest("[data-act]")?.dataset.act;
      if (!act) return;
      if (act === "close") {
        this.dismissed = this.poiId;
        this.sync();
      } else if (act === "tab-line" || act === "tab-unit") {
        this.tab = act === "tab-unit" ? "unit" : "line";
        setPref("queuePopupTab", this.tab);
        this.key = "";
        this.sync();
      } else standCommand(this.app, this.poiId, act);
    });
    // the map under the pop-up must not zoom or start a drag through it
    for (const type of ["pointerdown", "wheel", "contextmenu"]) this.el.addEventListener(type, (ev) => ev.stopPropagation());
  }

  /** Call after the selection or the status changed. */
  sync() {
    const sel = this.app.sel;
    const st = this.app.state.status;
    if (st && st !== this.status) {
      this.status = st;
      const c = st.clock ?? {};
      this.clock = { t: st.t ?? 0, at: performance.now(), rate: c.running && !c.finished ? c.effective_speed || c.speed || 0 : 0 };
    }
    const id = sel?.kind === "poi" ? sel.id : null;
    if (id !== this.dismissed) this.dismissed = null;
    const at = id && id !== this.dismissed ? standAt(this.app, id) : null;
    if (!at) {
      this.poiId = null;
      this.key = "";
      this.scene = null;
      this.el.classList.add("hidden");
      return;
    }
    if (this.poiId !== id) {
      this.poiId = id;
      this.shown = 0;
      this.key = "";
      this.scene = null;
    }
    const row = at.row;
    this.line = standLine(row[ROW.queue], row[ROW.servers], at.sensor.service_s, !!row[ROW.open]);
    if (this.tab !== "unit") this.scene = null;
    else if (!this.scene) {
      this.scene = new UnitScene(at.sensor.id);
      this.scene.reset(this.simNow(), this.line);
      this.trail = [];
    }
    const control = !this.app.viewOnly && !this.app.mapOnly;
    const key = `${row.join(",")}|${control}|${this.tab}`;
    if (key === this.key) return;
    this.key = key;
    this.el.innerHTML = this.html(at, control);
    this.el.classList.remove("hidden");
    this.shown = Math.min(row[ROW.queue], PEOPLE_MAX);
    this.size = null;
    this.canvas = this.el.querySelector("canvas.qpop-unit-view");
    this.readAt = 0;
    this.place();
    this.tick();
  }

  /** The simulated second of this instant: the last status, carried on at its speed. */
  simNow() {
    const c = this.clock;
    if (!c) return 0;
    return c.t + (Math.min(performance.now() - c.at, 1500) / 1000) * c.rate;
  }

  /** Play and draw what the unit sees; called every frame. */
  tick() {
    const canvas = this.canvas;
    if (!this.scene || !canvas || !this.poiId || this.el.classList.contains("away")) return;
    const before = this.scene.t;
    this.scene.advance(this.simNow(), this.line);
    const frame = this.scene.frame();
    if (this.scene.t !== before) {
      this.trail.push(frame.targets);
      if (this.trail.length > UNIT_TRAIL) this.trail.shift();
    }
    const w = canvas.clientWidth;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(w * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(UNIT_VIEW_H * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    drawUnitView(ctx, w, UNIT_VIEW_H, frame, this.trail.slice(0, -1));
    const now = performance.now();
    if (now - this.readAt < UNIT_READ_MS) return;
    this.readAt = now;
    const n = frame.targets.length;
    const hit = frame.mm < UNIT.laserRangeMM;
    const radar = this.el.querySelector("[data-read=radar]");
    const laser = this.el.querySelector("[data-read=laser]");
    if (radar) radar.textContent = `${n} ${n === 1 ? "țintă" : "ținte"}`;
    if (laser) laser.textContent = hit ? `${(frame.mm / 1000).toFixed(2).replace(".", ",")} m` : "liber";
    canvas.setAttribute("aria-label", `Radarul văzut de sus, ${n} ${n === 1 ? "țintă" : "ținte"}`);
  }

  html({ sensor, row }, control) {
    const app = this.app;
    const p = app.state.map?.poiById.get(sensor.poi_id);
    const queue = row[ROW.queue];
    const open = !!row[ROW.open];
    const servers = row[ROW.servers];
    const perPerson = sensor.service_s / Math.max(1, servers);
    const level = waitLevel(row[ROW.wait]);
    const interest = sensor.mode === "interest";
    const zone = p ? app.poiZoneName(p) : "";
    const sub = [categoryLabel(app, sensor.category), sensor.brand && sensor.brand !== sensor.name ? sensor.brand : "", zone].filter(Boolean).join(" · ");

    let line;
    if (!open) line = `<div class="qpop-empty bad">Stand închis. Cine aștepta a plecat.</div>`;
    else if (!queue) line = `<div class="qpop-empty">Nimeni la coadă.</div>`;
    else {
      const n = Math.min(queue, PEOPLE_MAX);
      let rows = "";
      for (let r = 0; r * PEOPLE_PER_ROW < n; r++) {
        let people = "";
        for (let i = r * PEOPLE_PER_ROW; i < Math.min(n, (r + 1) * PEOPLE_PER_ROW); i++) {
          const wait = (i + 1) * perPerson;
          people += `<i class="qp ${waitLevel(wait)}${i >= this.shown ? " new" : ""}" title="Locul ${i + 1}: încă ${fmtDuration(Math.round(wait))}">${PERSON_SVG}</i>`;
        }
        rows += `<div class="qpop-row${r % 2 ? " back" : ""}">${people}</div>`;
      }
      const more = queue > n ? `<div class="qpop-more ${level}">+ încă ${fmt(queue - n)} ${queue - n === 1 ? "persoană" : "persoane"}</div>` : "";
      line = `<div class="qpop-line">${rows}</div>${more}`;
    }

    const counters = Array.from({ length: Math.min(servers, 16) }, () => `<i class="qc${open && queue ? " busy" : ""}"></i>`).join("");
    const head = `<div class="qpop-counters" title="Puncte de servire: câți oameni sunt serviți deodată">${counters}${servers > 16 ? `<span class="dim">+${servers - 16}</span>` : ""}
      <span class="qpop-counters-k">${fmt(servers)} ${servers === 1 ? "punct de servire" : "puncte de servire"} · ${fmt(sensor.service_s)} s de om</span></div>`;

    const stats = interest
      ? [[fmt(row[ROW.recent]), "s-au oprit în 30 min"], [fmt(row[ROW.served]), "s-au oprit în total"], [fmt(row[ROW.nearby]), "în apropiere"]]
      : [[fmt(row[ROW.served]), `serviți, +${fmt(row[ROW.recent])} în 30 min`], [fmt(row[ROW.abandoned]), "au renunțat"], [fmt(row[ROW.nearby]), "în apropiere"]];

    const unit = this.tab === "unit";
    const tabs = `<div class="qpop-tabs" role="tablist">
        <button role="tab" data-act="tab-line" aria-selected="${!unit}"${unit ? "" : ' class="on"'}>Coada</button>
        <button role="tab" data-act="tab-unit" aria-selected="${unit}"${unit ? ' class="on"' : ""}>Ce vede senzorul</button>
      </div>`;
    const body = unit
      ? `<div class="qpop-unit">
        <div class="qpop-unit-frame" title="Unitatea stă în capul cozii și privește în lungul ei. Radarul vede cel mult trei oameni, până la 6 m, în ±60°. Laserul măsoară o singură distanță, în fața lui, până la 2 m.">
          <canvas class="qpop-unit-view" role="img" style="height:${UNIT_VIEW_H}px"></canvas>
          <div class="qpop-unit-read"><span>Radar</span><b data-read="radar">–</b></div>
          <div class="qpop-unit-read right"><span>Laser</span><b data-read="laser">–</b></div>
        </div>
        <div class="qpop-key"><span><i class="k radar"></i>om văzut de radar</span><span><i class="k laser"></i>laser</span><span><i class="k zone"></i>zona numărată</span></div>
        <div class="qpop-unit-note">Radarul vede cel mult trei oameni, până la 6 m.</div>
      </div>`
      : `<div class="qpop-queue">${head}${line}</div>
      ${open && queue ? `<div class="qpop-key"><span><i class="k"></i>sub ${WAIT_WARN_S / 60} min</span><span><i class="k warn"></i>${WAIT_WARN_S / 60}–${WAIT_BAD_S / 60} min</span><span><i class="k bad"></i>peste ${WAIT_BAD_S / 60} min</span></div>` : ""}`;

    return `<div class="qpop-head">
        ${poiIcon(sensor.category, 28, p ? poiGlyph(p) : null)}
        <div class="qpop-title"><b>${esc(sensor.name)}</b><div class="dim">${esc(sub)}</div></div>
        <button class="qpop-x" data-act="close" title="Închide (Esc)" aria-label="Închide">×</button>
      </div>
      <div class="qpop-nums">
        <div class="qpop-num"><b>${fmt(queue)}</b><span>${queue === 1 ? "persoană la coadă" : "persoane la coadă"}</span></div>
        <div class="qpop-num ${level}"><b>${open ? fmtDuration(row[ROW.wait]) : "–"}</b><span>așteptare estimată</span></div>
      </div>
      ${tabs}
      ${body}
      <div class="qpop-stats">${stats.map(([v, k]) => `<div><b>${v}</b><span>${k}</span></div>`).join("")}</div>
      ${control ? `<div class="qpop-acts"><button class="btn btn-sm" data-act="toggle">${open ? "Închide standul" : "Deschide standul"}</button>
        <button class="btn btn-sm" data-act="less" title="Servește cu unul mai puțin deodată"${servers <= 1 ? " disabled" : ""}>− servire</button>
        <button class="btn btn-sm" data-act="more" title="Servește cu unul mai mult deodată"${servers >= 40 ? " disabled" : ""}>+ servire</button></div>` : ""}
      <div class="qpop-foot">DATE SIMULATE · ${esc(sensor.id)}</div>
      <i class="qpop-arrow"></i>`;
  }

  /** Keep the pop-up over its stand; called every frame. */
  place() {
    if (!this.poiId) return;
    const view = this.app.view;
    const p = this.app.state.map?.poiById.get(this.poiId);
    if (!p || !view) return;
    const [x, y] = view.toScreen(p.x, p.y);
    const off = x < -20 || y < -20 || x > view.W + 20 || y > view.H + 20;
    this.el.classList.toggle("away", off);
    if (off) return;
    if (!this.size) this.size = [this.el.offsetWidth, this.el.offsetHeight];
    const [w, hgt] = this.size;
    const pad = 8, gap = 22;
    const gapRight = 62; // the stand's own badge sits to its right
    // above the stand, else below, else beside it: the stand itself stays in sight
    let side = "above";
    if (y - gap - hgt >= pad) side = "above";
    else if (y + gap + hgt <= view.H - pad) side = "below";
    else if (x + gapRight + w <= view.W - pad) side = "right";
    else if (x - gap - w >= pad) side = "left";
    const beside = side === "right" || side === "left";
    let left = side === "right" ? x + gapRight : side === "left" ? x - gap - w : x - w / 2;
    let top = side === "above" ? y - gap - hgt : side === "below" ? y + gap : y - hgt / 2;
    left = Math.max(pad, Math.min(view.W - w - pad, left));
    top = Math.max(pad, Math.min(view.H - hgt - pad, top));
    this.el.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
    if (side !== this.side) {
      this.el.classList.remove("above", "below", "right", "left");
      this.el.classList.add(side);
      this.side = side;
    }
    const arrow = beside ? Math.max(14, Math.min(hgt - 14, y - top)) : Math.max(14, Math.min(w - 14, x - left));
    this.el.style.setProperty("--arrow", `${Math.round(arrow)}px`);
  }
}
