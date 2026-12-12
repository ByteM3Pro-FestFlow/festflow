// The "Senzori" tab: every virtual sensor of the site. Gate sensors count crossings in
// and out; queue sensors (one at every bar, food stand, toilet block, shop, partner
// activation and attraction) report the line, the wait and how many people stopped there.
// PROTOCOL.md, "Senzorii de coadă".

import { $, esc, fmt } from "./dom.js";
import { fmtDuration } from "./protocol.js";

export const ROW = { queue: 0, wait: 1, served: 2, recent: 3, abandoned: 4, nearby: 5, servers: 6, open: 7 };
const MAX_ROWS = 60;
export const WAIT_WARN_S = 300;
export const WAIT_BAD_S = 600;

/** "", "warn" or "bad" for a wait in seconds: under 5 minutes, under 10, longer. */
export function waitLevel(s) {
  return s >= WAIT_BAD_S ? "bad" : s >= WAIT_WARN_S ? "warn" : "";
}

let indexFor = null;
let indexByPoi = new Map();

/** The queue sensor of a point of interest and its current row, or null without one. */
export function standAt(app, poiId) {
  const sensors = app.state.hello?.map?.queue_sensors;
  if (!sensors?.length) return null;
  if (indexFor !== sensors) {
    indexFor = sensors;
    indexByPoi = new Map(sensors.map((s, i) => [s.poi_id, i]));
  }
  const i = indexByPoi.get(poiId);
  if (i === undefined) return null;
  const row = app.state.status?.sensors?.rows?.[i];
  return row ? { sensor: sensors[i], row } : null;
}

/** Close or open a stand, or serve one more or one fewer at a time. */
export function standCommand(app, poiId, name) {
  const at = standAt(app, poiId);
  if (!at) return;
  const msg = { cmd: "stand", id: at.sensor.id };
  if (name === "toggle") msg.open = !at.row[ROW.open];
  else msg.servers = Math.max(1, Math.min(40, at.row[ROW.servers] + (name === "more" ? 1 : -1)));
  app.command(msg, { quiet: true });
}

/** "Bar 12 · Heineken, Nibiru Arena". */
export function standLabel(app, sensor) {
  const zone = app.state.map?.zoneById?.get(sensor.zone_id)?.name;
  const name = sensor.brand && sensor.brand !== sensor.name ? `${sensor.name} · ${sensor.brand}` : sensor.name;
  return zone ? `${name}, ${zone}` : name;
}

export class SensorsPanel {
  constructor(app, el) {
    this.app = app;
    this.el = el;
    this.kind = "all"; // "all", a category id, or "gates"
    this.selected = null; // a queue sensor id
    el.addEventListener("click", (ev) => this.click(ev));
  }

  sensors() {
    return this.app.state.hello?.map?.queue_sensors ?? [];
  }

  click(ev) {
    const chip = ev.target.closest("[data-kind]");
    if (chip) {
      this.kind = chip.dataset.kind;
      return this.render();
    }
    const act = ev.target.closest("[data-act]");
    if (act) return this.act(act.dataset.act);
    const tr = ev.target.closest("tr[data-sensor]");
    if (tr) {
      this.selected = tr.dataset.sensor;
      const sensor = this.sensors().find((s) => s.id === this.selected);
      // stay on this tab: the queue itself opens as a pop-up on the map
      if (sensor) this.app.selectPoi(sensor.poi_id, { center: true, tab: false });
      return this.render();
    }
    const gate = ev.target.closest("tr[data-gate]");
    if (gate) this.app.select({ kind: "gate", id: gate.dataset.gate }, { center: true });
  }

  act(name) {
    const sensor = this.sensors().find((s) => s.id === this.selected);
    if (sensor) standCommand(this.app, sensor.poi_id, name);
  }

  render() {
    const st = this.app.state.status?.sensors;
    const sensors = this.sensors();
    const count = $("#sensors-count");
    if (count) count.textContent = st ? fmt(st.sensors) : "";
    if (!st || !sensors.length) {
      this.el.innerHTML = `<div class="note">Harta nu are puncte de interes cu senzori de coadă.</div>`;
      return;
    }
    const longest = st.longest ? sensors.find((s) => s.id === st.longest.id) : null;
    const tile = (k, v, sub = "", cls = "") =>
      `<div class="tile ${cls}"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${sub}</div></div>`;
    const waitCls = waitLevel;
    let html = `<div class="sens-tiles">
      ${tile("Senzori", fmt(st.sensors), `${fmt(st.queue_sensors)} de coadă · ${fmt(st.gate_sensors)} la porți`)}
      ${tile("La cozi", fmt(st.queue), `${fmt(st.served)} serviți în total`)}
      ${tile("Cea mai lungă", st.longest ? fmtDuration(st.longest.wait_s) : "–", longest ? esc(this.label(longest)) : "nimeni nu așteaptă", st.longest ? waitCls(st.longest.wait_s) && "alert" : "")}
      ${tile("Au renunțat", fmt(st.abandoned), "coadă prea lungă sau stand închis")}
    </div>`;

    const chip = (id, label, n) => `<button class="chip ${this.kind === id ? "on" : ""}" data-kind="${esc(id)}">${esc(label)} <b>${fmt(n)}</b></button>`;
    html += `<div class="chips sens-chips">${chip("all", "Toate cozile", st.queue_sensors)}${(st.kinds ?? []).map((k) => chip(k.id, k.label, k.sensors)).join("")}${chip("gates", "Porți", st.gate_sensors)}</div>`;

    if (this.kind === "gates") html += this.gatesTable();
    else html += this.kindsTable(st) + this.selectedBox(st, sensors) + this.sensorsTable(st, sensors, waitCls);
    html += `<div class="note">DATE SIMULATE. Senzorii de coadă numără ca unitatea reală în modul „coadă la bar”: oameni la rând, serviți și așteptarea estimată. Click pe un stand: harta îl arată, cu coada lui. Cozile sunt un strat peste seară: oamenii de pe hartă nu merg la stand, iar cifrele nu se trimit încă la API.</div>`;
    this.el.innerHTML = html;
  }

  label(sensor) {
    return standLabel(this.app, sensor);
  }

  kindsTable(st) {
    const kinds = (st.kinds ?? []).filter((k) => this.kind === "all" || k.id === this.kind);
    let html = `<table class="tbl sens-kinds"><colgroup><col style="width:34%"><col style="width:14%"><col style="width:18%"><col style="width:17%"><col style="width:17%"></colgroup>
      <thead><tr><th>Fel</th><th title="Oameni la coadă acum">Coadă</th><th title="Cea mai lungă așteptare de acum; dedesubt, cea mai lungă din seară">Așteptare</th><th title="Serviți sau opriți, în total; dedesubt, în ultimele 30 de minute">Serviți</th><th title="Au găsit coada prea lungă sau standul închis">Renunțat</th></tr></thead><tbody>`;
    for (const k of kinds) {
      html += `<tr><td>${esc(k.label)} <span class="dim">${fmt(k.sensors)}</span></td>
        <td class="n"><b>${fmt(k.queue)}</b></td>
        <td class="n">${fmtDuration(k.wait_s)}<div class="sub dim">max ${fmtDuration(k.max_wait_s)}</div></td>
        <td class="n">${fmt(k.served)}<div class="sub dim">+${fmt(k.served_30m)}</div></td>
        <td class="n ${k.abandoned ? "warn" : "dim"}">${fmt(k.abandoned)}</td></tr>`;
    }
    return `${html}</tbody></table>`;
  }

  selectedBox(st, sensors) {
    const i = sensors.findIndex((s) => s.id === this.selected);
    const row = st.rows?.[i];
    if (!row) return "";
    const s = sensors[i];
    const control = !this.app.viewOnly;
    return `<div class="sens-sel">
      <div><b>${esc(this.label(s))}</b> <span class="dim">${esc(s.id)}</span>${row[ROW.open] ? "" : ` <span class="tag bad">închis</span>`}</div>
      <div class="dim">${fmt(row[ROW.queue])} la coadă · ${fmtDuration(row[ROW.wait])} așteptare · servește ${fmt(row[ROW.servers])} deodată, ${fmt(s.service_s)} s fiecare · ${fmt(row[ROW.nearby])} oameni în apropiere</div>
      ${control ? `<div class="sens-acts"><button class="btn btn-sm" data-act="toggle">${row[ROW.open] ? "Închide standul" : "Deschide standul"}</button>
        <button class="btn btn-sm" data-act="less" title="Servește cu unul mai puțin deodată">− servire</button>
        <button class="btn btn-sm" data-act="more" title="Servește cu unul mai mult deodată">+ servire</button></div>` : ""}
    </div>`;
  }

  sensorsTable(st, sensors, waitCls) {
    const interest = (s) => s.mode === "interest";
    let list = sensors.map((s, i) => ({ s, r: st.rows[i] })).filter((x) => x.r && (this.kind === "all" || x.s.category === this.kind));
    const onlyInterest = list.length > 0 && list.every((x) => interest(x.s));
    // Lines by the longest wait; places people stop at by how many stopped lately.
    list.sort((a, b) => (onlyInterest ? b.r[ROW.recent] - a.r[ROW.recent] : b.r[ROW.wait] - a.r[ROW.wait] || b.r[ROW.recent] - a.r[ROW.recent]));
    const total = list.length;
    list = list.slice(0, MAX_ROWS);
    const head = onlyInterest
      ? `<th>Loc</th><th title="Câți s-au oprit în ultimele 30 de minute">Interes 30 min</th><th title="Vizitatori pentru care acesta este cel mai apropiat loc de felul lui">În apropiere</th><th title="Câți s-au oprit în total">Total</th><th title="Oameni care așteaptă; dedesubt, așteptarea">Coadă</th>`
      : `<th>Stand</th><th title="Oameni la coadă acum">Coadă</th><th title="Așteptarea estimată: coadă × timp de servire ÷ câți servește deodată">Așteptare</th><th title="Serviți în total; dedesubt, în ultimele 30 de minute">Serviți</th><th title="Au găsit coada prea lungă sau standul închis">Renunțat</th>`;
    let html = `<table class="tbl sens-rows"><colgroup><col style="width:36%"><col style="width:16%"><col style="width:16%"><col style="width:16%"><col style="width:16%"></colgroup><thead><tr>${head}</tr></thead><tbody>`;
    for (const { s, r } of list) {
      const closed = r[ROW.open] ? "" : `<span class="tag bad">închis</span> `;
      const cells = onlyInterest
        ? `<td class="n"><b>${fmt(r[ROW.recent])}</b></td><td class="n">${fmt(r[ROW.nearby])}</td><td class="n">${fmt(r[ROW.served])}</td><td class="n ${waitCls(r[ROW.wait])}">${fmt(r[ROW.queue])}<div class="sub dim">${fmtDuration(r[ROW.wait])}</div></td>`
        : `<td class="n"><b>${fmt(r[ROW.queue])}</b></td><td class="n ${waitCls(r[ROW.wait])}">${fmtDuration(r[ROW.wait])}</td><td class="n">${fmt(r[ROW.served])}<div class="sub dim">+${fmt(r[ROW.recent])}</div></td><td class="n ${r[ROW.abandoned] ? "warn" : "dim"}">${fmt(r[ROW.abandoned])}</td>`;
      html += `<tr class="row ${s.id === this.selected ? "sel" : ""}" data-sensor="${esc(s.id)}"><td title="${esc(this.label(s))} (${esc(s.id)})">${closed}${esc(this.label(s))}</td>${cells}</tr>`;
    }
    html += `</tbody></table>`;
    if (total > MAX_ROWS) html += `<div class="note">Primele ${MAX_ROWS} din ${fmt(total)}. Alege un fel de stand ca să le vezi pe toate.</div>`;
    return html;
  }

  gatesTable() {
    const st = this.app.state.status;
    const map = this.app.state.map;
    const gates = st.gates ?? [];
    let html = `<table class="tbl sens-rows"><colgroup><col style="width:40%"><col style="width:20%"><col style="width:20%"><col style="width:20%"></colgroup>
      <thead><tr><th>Poartă</th><th title="Intrări numărate de senzor; dedesubt, în ultimele 5 minute">Intrări</th><th title="Ieșiri numărate de senzor; dedesubt, în ultimele 5 minute">Ieșiri</th><th title="Intrări minus ieșiri">Rămași</th></tr></thead><tbody>`;
    let tin = 0, tout = 0;
    for (const g of gates) {
      tin += g.in_total;
      tout += g.out_total;
      html += `<tr class="row" data-gate="${esc(g.id)}"><td>${g.open === false ? `<span class="tag bad">închisă</span> ` : ""}${esc(map?.gateById.get(g.id)?.name ?? g.id)}</td>
        <td class="n">${fmt(g.in_total)}<div class="sub dim">+${fmt(g.in_5m)}</div></td>
        <td class="n">${fmt(g.out_total)}<div class="sub dim">+${fmt(g.out_5m)}</div></td>
        <td class="n"><b>${fmt(g.in_total - g.out_total)}</b></td></tr>`;
    }
    html += `<tr><td class="dim">Toate porțile</td><td class="n">${fmt(tin)}</td><td class="n">${fmt(tout)}</td><td class="n"><b>${fmt(tin - tout)}</b></td></tr></tbody></table>`;
    return html;
  }
}
