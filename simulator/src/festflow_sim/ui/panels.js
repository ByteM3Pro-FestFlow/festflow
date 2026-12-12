// Right panel: totals, zone and gate tables, charts, log, system. Left panel incidents list.

import { STIL } from "./stil.js";
import { $, h, esc, fmt, pct } from "./dom.js";
import { fmtDuration } from "./protocol.js";
import { Chart } from "./charts.js";
import { errClass, signedPct } from "./inspector.js";

const LOG_KIND_LABEL = {
  wave: "val", gate: "poartă", zone: "zonă", path: "alee", incident: "incident", clock: "ceas", settings: "setări",
  consistency: "consistență", staff: "personal", manual: "manual", lineup: "program", publisher: "publicare",
  dispatcher: "dispecer", challenge: "provocare",
};
const EVENT_LABEL = {
  zone_enter: "intrări în zonă", zone_exit: "ieșiri din zonă", location: "locații", approach: "apropiere", sensor_readings: "citiri senzori",
};

export class Panels {
  constructor(app) {
    this.app = app;
    this.zoneSort = { key: "people", dir: -1 };
    this.gateSort = { key: "queue", dir: -1 };
    this.charts = {
      inside: new Chart($("#chart-inside")),
      flow: new Chart($("#chart-flow")),
      zone: new Chart($("#chart-zone-canvas")),
    };
    this.chartZone = null;
    $("#zones-table").addEventListener("click", (ev) => this.tableClick(ev, "zone"));
    $("#gates-table").addEventListener("click", (ev) => this.tableClick(ev, "gate"));
    $("#log-level").addEventListener("change", () => this.renderLog(true));
    $("#log-kind").addEventListener("change", () => this.renderLog(true));
    $("#chart-zone").addEventListener("change", (ev) => {
      this.chartZone = ev.target.value;
      app.requestSeries();
      this.renderCharts();
    });
  }

  reset() {
    const map = this.app.state.map;
    const sel = $("#chart-zone");
    sel.innerHTML = "";
    for (const z of map?.zones ?? []) sel.append(h("option", { value: z.id }, z.name));
    this.chartZone = map?.zones.find((z) => z.id === "arena")?.id ?? map?.zones[0]?.id ?? null;
    if (this.chartZone) sel.value = this.chartZone;
    this.logKinds = new Set();
    $("#log-kind").innerHTML = `<option value="">Toate tipurile</option>`;
    this.logRendered = -1;
    this.renderLog(true);
  }

  tableClick(ev, kind) {
    const th = ev.target.closest("th[data-sort]");
    if (th) {
      const s = kind === "zone" ? this.zoneSort : this.gateSort;
      if (s.key === th.dataset.sort) s.dir = -s.dir;
      else {
        s.key = th.dataset.sort;
        s.dir = th.dataset.sort === "name" ? 1 : -1;
      }
      kind === "zone" ? this.renderZones() : this.renderGates();
      return;
    }
    const tr = ev.target.closest("tr[data-id]");
    if (!tr) return;
    this.app.select({ kind, id: tr.dataset.id }, { center: true });
    if (kind === "zone") {
      this.chartZone = tr.dataset.id;
      $("#chart-zone").value = tr.dataset.id;
      this.app.requestSeries();
    }
  }

  // ------------------------------------------------------------ totals

  renderTotals() {
    const st = this.app.state.status;
    const t = st?.totals ?? {};
    const tile = (k, v, sub = "", cls = "", title = "") => `<div class="tile ${cls}" title="${esc(title)}"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${sub}</div></div>`;
    const ti = t.ticket_inside ?? 0, pr = t.promenade_inside ?? 0;
    const share = ti + pr ? (ti / (ti + pr)) * 100 : 0;
    $("#totals").innerHTML = [
      `<div class="tile hero"><div class="k">Înăuntru</div><div class="v">${fmt(t.inside)}<span class="of" title="${t.no_show != null ? `${fmt(t.no_show)} n-au venit` : ""}"> din ${fmt(t.people)}</span></div>
        <div class="split"><i class="t" style="width:${share.toFixed(1)}%"></i><i class="p" style="width:${(100 - share).toFixed(1)}%"></i></div>
        <div class="s"><span class="t">${fmt(ti)} cu bilet</span> · <span class="p">${fmt(pr)} promenadă</span></div></div>`,
      tile("Personal", fmt(t.staff), t.puppets ? `${fmt(t.puppets)} marionete` : "pe hartă", "", "Personalul de pe hartă"),
      tile("Pe drum", fmt(t.approaching), t.held ? `<span class="warn" title="Sosiri din scenariu reținute în modul manual">${fmt(t.held)} reținuți</span>` : t.arrivals_5m != null ? `+${fmt(t.arrivals_5m)} în 5 min` : "", "", "Vin spre festival"),
      tile("La coadă", fmt(t.queued), "la intrări", (t.queued ?? 0) > 200 ? "alert" : ""),
      tile("Plecați", fmt(t.departed), t.leaving != null ? `${fmt(t.leaving)} spre ieșire` : t.departures_5m != null ? `${fmt(t.departures_5m)} în 5 min` : ""),
      tile("Telefoane", fmt(t.devices_inside), t.inside ? `${pct(t.devices_inside / t.inside)} acoperire` : "", "", "Telefoane cu aplicația, înăuntru"),
    ].join("");
  }

  // ------------------------------------------------------------ zones

  renderZones() {
    const app = this.app;
    const st = app.state.status;
    const map = app.state.map;
    if (!st || !map) {
      $("#zones-table").innerHTML = "";
      return;
    }
    const rows = (st.zones ?? []).map((r) => {
      const z = map.zoneById.get(r.id);
      const cap = r.capacity ?? z?.capacity;
      return { ...r, name: z?.name ?? r.id, cap, ratio: cap ? r.people / cap : 0, err: r.people ? (r.estimate - r.people) / r.people : null };
    });
    const { key, dir } = this.zoneSort;
    rows.sort((a, b) => {
      const va = a[key], vb = b[key];
      if (typeof va === "string") return dir * va.localeCompare(vb, "ro");
      return dir * ((va ?? -Infinity) - (vb ?? -Infinity));
    });
    const th = (k, label, title = "") => `<th data-sort="${k}" title="${esc(title)}" class="${key === k ? (dir < 0 ? "sorted desc" : "sorted asc") : ""}">${label}</th>`;
    const sel = app.sel?.kind === "zone" ? app.sel.id : null;
    let html = `<colgroup><col style="width:34%"><col style="width:14%"><col style="width:10%"><col style="width:18%"><col style="width:14%"><col style="width:10%"></colgroup><thead><tr>${th("name", "Zonă")}${th("people", "Real", "Oameni în zonă (adevărul)")}${th("phone_devices", "Tel", "Telefoane cu vizită confirmată")}${th("estimate", "Est.", "Estimarea din telefoane; dedesubt eroarea (Est − Real) ÷ Real")}${th("in_5m", "5 min", "Intrări / ieșiri în ultimele 5 minute; dedesubt: ședere medie")}${th("phone_false", "Fals", "Confirmări false")}</tr></thead><tbody>`;
    for (const r of rows) {
      const bc = r.ratio >= 0.9 ? "bad" : r.ratio >= 0.7 ? "warn" : "";
      html += `<tr class="row ${r.id === sel ? "sel" : ""}" data-id="${esc(r.id)}">
        <td title="${esc(r.name)}">${r.closed ? `<span class="tag bad">închis</span> ` : ""}${esc(r.name)}<div class="bar" title="${pct(r.ratio)} din ${fmt(r.cap)}"><i class="${bc}" style="width:${Math.min(100, r.ratio * 100).toFixed(1)}%"></i></div></td>
        <td class="n"><b>${fmt(r.people)}</b><div class="sub dim">${pct(r.ratio)}</div></td>
        <td class="n">${fmt(r.phone_devices)}</td>
        <td class="n">${fmt(r.estimate)}<div class="sub ${errClass(r.err)}">${signedPct(r.err)}</div></td>
        <td class="n">${fmt(r.in_5m)}/${fmt(r.out_5m)}<div class="sub dim" title="Ședere medie">${fmtDuration(r.avg_dwell_s)}</div></td>
        <td class="n ${r.phone_false > 0 ? "warn" : "dim"}">${fmt(r.phone_false)}</td></tr>`;
    }
    const p = st.promenade;
    if (p) html += `<tr class="total"><td title="Tot ce e în perimetru, în afara zonelor">Promenadă</td><td class="n">${fmt(p.people)}</td><td class="n" title="Telefoane cu aplicație aflate pe promenadă">${fmt(p.devices)}</td><td colspan="3"></td></tr>`;
    const sum = rows.reduce((a, r) => ({ people: a.people + (r.people || 0), ph: a.ph + (r.phone_devices || 0), est: a.est + (r.estimate || 0) }), { people: 0, ph: 0, est: 0 });
    const se = sum.people ? (sum.est - sum.people) / sum.people : null;
    html += `<tr class="total"><td>Toate zonele</td><td class="n">${fmt(sum.people)}</td><td class="n">${fmt(sum.ph)}</td><td class="n">${fmt(sum.est)}<div class="sub ${errClass(se)}">${signedPct(se)}</div></td><td colspan="2"></td></tr>`;
    $("#zones-table").innerHTML = html + "</tbody>";
  }

  renderGates() {
    const app = this.app;
    const st = app.state.status;
    const map = app.state.map;
    if (!st || !map) {
      $("#gates-table").innerHTML = "";
      return;
    }
    const rows = (st.gates ?? []).map((g) => ({ ...g, name: map.gateById.get(g.id)?.name ?? g.id }));
    const { key, dir } = this.gateSort;
    rows.sort((a, b) => {
      const va = a[key], vb = b[key];
      if (typeof va === "string") return dir * va.localeCompare(vb, "ro");
      return dir * ((va ?? -Infinity) - (vb ?? -Infinity));
    });
    const th = (k, label, title = "") => `<th data-sort="${k}" title="${esc(title)}" class="${key === k ? (dir < 0 ? "sorted desc" : "sorted asc") : ""}">${label}</th>`;
    const sel = app.sel?.kind === "gate" ? app.sel.id : null;
    let html = `<colgroup><col style="width:34%"><col style="width:16%"><col style="width:18%"><col style="width:16%"><col style="width:16%"></colgroup><thead><tr>${th("name", "Poartă")}${th("queue", "Coadă", "Oameni la coadă; dedesubt: așteptarea")}${th("lanes", "Culoare", "Culoare deschise (de bază + personal)")}${th("in_total", "Intrați", "Intrați în total; dedesubt: în ultimele 5 minute")}${th("out_total", "Ieșiți", "Ieșiți în total; dedesubt: în ultimele 5 minute")}</tr></thead><tbody>`;
    for (const g of rows) {
      html += `<tr class="row ${g.id === sel ? "sel" : ""}" data-id="${esc(g.id)}">
        <td title="${esc(g.name)}">${g.open === false ? `<span class="tag bad">închisă</span> ` : ""}${esc(g.name)}</td>
        <td class="n ${g.queue > 200 ? "bad" : g.queue > 50 ? "warn" : ""}"><b>${fmt(g.queue)}</b><div class="sub dim">${fmtDuration(g.wait_s)}</div></td>
        <td class="n" title="${g.base_lanes != null ? `${fmt(g.base_lanes)} de bază + ${fmt(g.staff)} de la personal` : ""}">${fmt(g.lanes)}${g.staff ? `<div class="sub dim">+${fmt(g.staff)} pers.</div>` : ""}</td>
        <td class="n">${fmt(g.in_total)}<div class="sub dim">+${fmt(g.in_5m)}</div></td>
        <td class="n">${fmt(g.out_total)}<div class="sub dim">+${fmt(g.out_5m)}</div></td></tr>`;
    }
    $("#gates-table").innerHTML = html + "</tbody>";
  }

  // ------------------------------------------------------------ charts

  seriesKeys() {
    const keys = ["inside", "ticket_inside", "promenade_inside", "arrivals", "departures", "queued"];
    if (this.chartZone) keys.push(`zone:${this.chartZone}`, `phone:${this.chartZone}`);
    return keys;
  }

  renderCharts() {
    const app = this.app;
    const s = app.state.series;
    const clock = app.state.hello?.clock;
    const base = { t0: s?.t0 ?? 0, step: s?.step_s ?? 60, clock, markers: app.lineupMarkers(), nowT: app.state.status?.t };
    const D = s?.data ?? {};
    this.charts.inside.set(s ? { ...base, series: [
      { label: "Promenadă", color: STIL.promenade, data: D.promenade_inside, stack: true },
      { label: "Bilet", color: STIL.ticket, data: D.ticket_inside, stack: true },
      { label: "Total", color: STIL.text, data: D.inside, width: 1.2 },
    ] } : null);
    this.charts.flow.set(s ? { ...base, series: [
      { label: "Sosiri", color: STIL.promenade, data: D.arrivals },
      { label: "Plecări", color: STIL.staff, data: D.departures },
      { label: "La coadă", color: STIL.high, data: D.queued, width: 1.2, dash: [4, 3] },
    ] } : null);
    const z = this.chartZone;
    const zs = D[`zone:${z}`];
    const ph = D[`phone:${z}`];
    // estimate line: phone counts scaled by the live estimate/phone ratio of this zone
    const row = app.state.status?.zones?.find((r) => r.id === z);
    const ratio = row && row.phone_devices > 0 ? row.estimate / row.phone_devices : null;
    const series = [
      { label: "Real", color: STIL.text, data: zs },
      { label: "Telefoane", color: STIL.promenade, data: ph },
    ];
    if (ratio && Array.isArray(ph)) series.push({ label: "Estimare", color: STIL.staff, data: ph.map((v) => (v == null ? null : v * ratio)), dash: [5, 3], width: 1.5 });
    this.charts.zone.set(s && (zs || ph) ? { ...base, series } : null);
  }

  // ------------------------------------------------------------ log

  renderLog(force = false) {
    const log = this.app.state.log;
    if (!force && log.length === this.logRendered && this.lastLogTail === log[log.length - 1]) return;
    this.logRendered = log.length;
    this.lastLogTail = log[log.length - 1];
    const kindSel = $("#log-kind");
    for (const e of log) {
      if (e.kind && !this.logKinds.has(e.kind)) {
        this.logKinds.add(e.kind);
        kindSel.append(h("option", { value: e.kind }, LOG_KIND_LABEL[e.kind] ?? e.kind));
      }
    }
    const lvl = $("#log-level").value;
    const kind = kindSel.value;
    const out = [];
    for (let i = log.length - 1; i >= 0 && out.length < 400; i--) {
      const e = log[i];
      if (lvl && e.level !== lvl) continue;
      if (kind && e.kind !== kind) continue;
      out.push(`<div class="log-row ${esc(e.level)}"><span class="t">${this.app.localTime(e.t)}</span><span class="kind">${esc(LOG_KIND_LABEL[e.kind] ?? e.kind ?? "")}</span><span class="text">${esc(e.text)}</span></div>`);
    }
    $("#log-list").innerHTML = out.join("") || `<div class="empty">Nicio intrare.</div>`;
  }

  // ------------------------------------------------------------ system

  renderSystem() {
    const app = this.app;
    const st = app.state.status;
    const c = st?.consistency;
    let html = "";
    if (c) {
      const fails = (c.checks ?? []).filter((x) => !x.ok && x.severity !== "warn");
      const warns = (c.checks ?? []).filter((x) => !x.ok && x.severity === "warn");
      html += `<div class="consistency-banner ${c.ok ? (warns.length ? "warn" : "ok") : "fail"}">${c.ok ? `✓ Consistență OK${warns.length ? ` · ${warns.length} avertisment${warns.length > 1 ? "e" : ""}` : ""}` : `✕ CONSISTENȚĂ: ${fails.length || ""} VERIFICĂRI PICATE`}<span style="float:right;font-weight:400">${c.checked_t != null ? `la ${app.localTime(c.checked_t, true)}` : ""}</span></div>`;
      const rank = (x) => (x.ok ? 2 : x.severity === "warn" ? 1 : 0);
      const checks = (c.checks ?? []).slice().sort((a, b) => rank(a) - rank(b));
      html += checks.map((x) => { const w = !x.ok && x.severity === "warn"; return `<div class="check-row ${x.ok ? "" : w ? "warn" : "fail"}" title="${x.severity === "warn" ? "avertisment: nu strică consistența" : "eroare"}"><span class="ic ${x.ok ? "good" : w ? "warn" : "bad"}">${x.ok ? "✓" : w ? "⚠" : "✕"}</span><div><div class="lbl">${esc(x.label ?? x.id)}</div>${x.detail ? `<div class="detail">${esc(x.detail)}</div>` : ""}</div></div>`; }).join("");
    } else {
      html += `<div class="empty">Nicio verificare primită încă.</div>`;
    }
    const p = st?.publisher;
    if (p) {
      html += `<div class="insp-sec">Publicare spre backend</div><div class="kv">
        <div class="k">Stare</div><div class="v">${p.enabled ? (p.online ? `<span class="tag ok">pornită</span>` : `<span class="tag bad">offline</span>`) : `<span class="tag">oprită</span>`}</div>
        ${p.target ? `<div class="k">Țintă</div><div class="v">${esc(p.target)}</div>` : ""}
        ${p.phones_offline ? `<div class="k">Telefoane</div><div class="v"><span class="tag bad">fără rețea</span></div>` : ""}
        <div class="k">În coadă</div><div class="v ${p.queued > 1000 ? "warn" : ""}">${fmt(p.queued)}${p.queued_events != null ? ` <span class="dim">(${fmt(p.queued_events)} evenimente)</span>` : ""}</div>
        <div class="k">Evenimente trimise</div><div class="v">${fmt(p.sent_events)}</div>
        <div class="k">Citiri trimise</div><div class="v">${fmt(p.sent_readings)}</div>
        ${p.sent_queue_readings != null ? `<div class="k">Citiri de coadă trimise</div><div class="v">${fmt(p.sent_queue_readings)}</div>` : ""}
        ${p.sent_devices != null ? `<div class="k">Dispozitive trimise</div><div class="v">${fmt(p.sent_devices)}</div>` : ""}
        ${p.rejected != null ? `<div class="k">Respinse</div><div class="v ${p.rejected > 0 ? "warn" : ""}">${fmt(p.rejected)}</div>` : ""}
        <div class="k">Erori</div><div class="v ${p.errors > 0 ? "bad" : ""}">${fmt(p.errors)}</div>
        ${p.last_error ? `<div class="k">Ultima eroare</div><div class="v txt bad">${esc(p.last_error)}</div>` : ""}</div>`;
    }
    const ph = st?.phones;
    if (ph) {
      html += `<div class="insp-sec">Telefoane virtuale</div><table class="mini-tbl">
        <tr><td>Telefoane cu aplicație</td><td class="n mono">${fmt(ph.devices)}</td></tr>
        <tr><td>Poziții GPS calculate</td><td class="n mono">${fmt(ph.fixes)}</td></tr>
        <tr><td>Poziții ignorate (precizie slabă)</td><td class="n mono">${fmt(ph.fixes_ignored)}</td></tr></table>`;
    }
    const ev = st?.events;
    if (ev) {
      html += `<div class="insp-sec">Evenimente emise de telefoane și senzori</div><table class="mini-tbl">${Object.entries(ev).map(([k, v]) => `<tr><td>${esc(EVENT_LABEL[k] ?? k)}</td><td class="n mono">${fmt(v)}</td></tr>`).join("")}</table>`;
    }
    const t = st?.totals;
    if (t) {
      html += `<div class="insp-sec">Pe hartă</div><table class="mini-tbl">
        <tr><td>Merg</td><td class="n mono">${fmt(t.walking)}</td></tr>
        <tr><td>În zone</td><td class="n mono">${fmt(t.in_zones)}</td></tr>
        <tr><td>Zăbovesc pe promenadă</td><td class="n mono">${fmt(t.lingering)}</td></tr>
        ${t.leaving != null ? `<tr><td>Merg spre ieșire</td><td class="n mono">${fmt(t.leaving)}</td></tr>` : ""}
        ${t.held != null ? `<tr><td>Sosiri reținute (manual)</td><td class="n mono">${fmt(t.held)}</td></tr>` : ""}
        ${t.no_show != null ? `<tr><td>Nu au mai venit</td><td class="n mono">${fmt(t.no_show)}</td></tr>` : ""}</table>`;
    }
    const f = app.state.frame;
    html += `<div class="insp-sec">Conexiune</div><div class="kv">
      <div class="k">Rulare</div><div class="v">#${esc(app.state.runId ?? "—")} · ${esc(app.state.hello?.scenario ?? "")}</div>
      <div class="k">Protocol</div><div class="v">${esc(app.state.hello?.protocol ?? "—")}</div>
      <div class="k">Cadre</div><div class="v">${fmt(app.fpsMeasured, 1)} / s · ${fmt(f?.n)} puncte · ${fmt((f?.bytes ?? 0) / 1024, 1)} KB</div>
      <div class="k">Desen</div><div class="v">${fmt(app.renderFps, 0)} fps</div></div>`;
    $("#system").innerHTML = html;
  }

  // ------------------------------------------------------------ incidents (left)

  renderIncidents() {
    const app = this.app;
    const list = app.state.status?.incidents ?? [];
    const box = $("#incident-active");
    const count = $("#incident-count");
    count.textContent = list.length;
    count.className = `pill ${list.length ? "pill-bad" : "pill-dim"}`;
    const key = JSON.stringify(list.map((i) => [i.id, i.label, i.until_t]));
    if (key === this.incKey) {
      for (const el of box.querySelectorAll("[data-until]")) el.textContent = this.remaining(+el.dataset.until);
      return;
    }
    this.incKey = key;
    box.innerHTML = "";
    for (const inc of list) {
      box.append(h("div.list-item", null,
        h("div.grow", null,
          h("div", null, inc.label ?? inc.kind, inc.zone ? h("span.dim", null, ` · ${app.zoneName(inc.zone)}`) : null),
          h("div.sub", null, inc.until_t != null ? h("span", { "data-until": inc.until_t }, this.remaining(inc.until_t)) : "până la oprire"),
        ),
        h("button.btn.btn-sm", { on: { click: () => app.command({ cmd: "incident", kind: "clear", id: inc.id }) } }, "Încheie"),
      ));
    }
  }

  remaining(until) {
    const t = this.app.state.status?.t;
    if (t == null) return "";
    return `până la ${this.app.localTime(until)} (încă ${fmtDuration(until - t)})`;
  }
}
