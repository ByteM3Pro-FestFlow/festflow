// Inspector: renders inspect / status.watch data for every target kind.
// Layout: a static part (title + action controls, rebuilt only when the selection
// changes) and a data part (re-rendered on every update).

import { $, h, esc, fmt, pct } from "./dom.js";
import { fmtDuration } from "./protocol.js";
import { Chart } from "./charts.js";
import { roleIcon } from "./staff.js";
import { poiIcon, poiGlyph, categoryLabel } from "./poi.js";
import { ROW as STAND, standAt, waitLevel } from "./sensors.js";
import { T, loadLevel } from "./theme.js";

const KIND_LABEL = {
  agent: "Persoană", group: "Grup", wave: "Val", zone: "Zonă", gate: "Poartă", path: "Alee", region: "Regiune", poi: "Punct de interes",
};
const ROLE_LABEL = { visitor: "Vizitator", staff: "Personal", puppet: "Marionetă" };
const PROFILE_LABEL = { punctual: "punctual", late: "întârziat", night_owl: "nocturn", early_leaver: "pleacă devreme" };
const STATE_KEY_LABEL = {
  walking: "merg", dwelling: "stau", queued: "la coadă", lingering: "zăbovesc", leaving: "pleacă", in_zone: "în zonă",
};

export class Inspector {
  constructor(root, app) {
    this.root = root;
    this.app = app;
    this.key = null;
    this.chart = null;
    root.addEventListener("click", (ev) => {
      const nav = ev.target.closest("[data-nav]");
      if (nav) {
        const [kind, ...rest] = nav.dataset.nav.split(":");
        const raw = rest.join(":");
        const id = kind === "zone" || kind === "gate" || kind === "path" ? raw : Number(raw);
        app.select({ kind, id }, { center: true });
      }
    });
  }

  selKey(sel) {
    if (!sel) return "none";
    if (sel.kind === "region") return `region:${sel.x.toFixed(1)}:${sel.y.toFixed(1)}:${sel.r.toFixed(1)}`;
    return `${sel.kind}:${sel.id}`;
  }

  render() {
    const app = this.app;
    const sel = app.sel;
    const data = app.selData;
    const key = this.selKey(sel) + (data ? ":data" : "");
    if (key !== this.key) {
      this.key = key;
      this.buildStatic(sel, data);
    } else {
      this.syncInputs(data);
    }
    const body = $("#insp-data", this.root);
    if (!body) return;
    if (!sel) return;
    if (app.selError) {
      body.innerHTML = `<div class="empty bad">${esc(app.selError)}</div>`;
      return;
    }
    if (!data) {
      body.innerHTML = `<div class="empty">Se încarcă…</div>`;
      return;
    }
    try {
      body.innerHTML = this.renderData(sel, data);
    } catch (e) {
      console.error(e);
      body.innerHTML = `<div class="empty">Nu pot afișa datele (${esc(e.message)})</div>`;
    }
    this.updateChart(sel, data);
  }

  // -------------------------------------------------------------- static part

  buildStatic(sel, data) {
    const app = this.app;
    this.root.innerHTML = "";
    this.chart = null;
    this.stateKey = undefined;
    if (!sel) {
      this.root.append(
        h("div.empty", { html: "Nimic selectat.<br>Click pe un punct, o zonă, o poartă sau o alee.<br>Shift + trage pe hartă pentru o regiune.<br>Click pe un rând din Zone sau Porți." }),
      );
      return;
    }
    const title = this.title(sel, data);
    this.root.append(
      h("div.insp-head", null,
        h("span.kind", null, KIND_LABEL[sel.kind] ?? sel.kind),
        h("h3", null, title),
        h("button.btn.btn-sm.x", { title: "Deselectează (Esc)", on: { click: () => app.select(null) } }, "✕"),
      ),
    );
    const actions = h("div.actions");
    this.root.append(actions);
    this.buildActions(sel, data, actions);
    this.root.append(h("div", { id: "insp-data" }));
    if (sel.kind === "zone" || sel.kind === "gate") {
      const c = h("canvas.chart.small", { id: "insp-chart" });
      this.root.append(h("div.insp-sec", null, sel.kind === "zone" ? "Istoric: real vs telefoane" : "Istoric: intrări, ieșiri, coadă"), c);
      this.chart = new Chart(c);
    }
    this.app.afterInspectorBuild?.();
  }

  title(sel, data) {
    const app = this.app;
    const map = app.state.map;
    switch (sel.kind) {
      case "agent": {
        const role = data?.role ? ROLE_LABEL[data.role] ?? data.role : "";
        return `#${sel.id}${data?.label ? ` · ${data.label}` : role ? ` · ${role}` : ""}`;
      }
      case "group": return `Grup #${sel.id}`;
      case "wave": return data?.label ? `${data.label} (#${sel.id})` : `Val #${sel.id}`;
      case "zone": return map?.zoneById.get(sel.id)?.name ?? sel.id;
      case "gate": return map?.gateById.get(sel.id)?.name ?? sel.id;
      case "path": return sel.id;
      case "region": return `r ${Math.round(sel.r)} m`;
      case "poi": return map?.poiById.get(sel.id)?.name ?? sel.id;
      default: return "";
    }
  }

  buildActions(sel, data, box) {
    const app = this.app;
    const btn = (label, fn, cls = "", title = "") => h(`button.btn.btn-sm${cls}`, { title, on: { click: fn } }, label);
    const target = app.targetFor(sel);
    switch (sel.kind) {
      case "agent": {
        const follow = btn(app.follow ? "Nu mai urmări" : "Urmărește", () => {
          app.setFollow(!app.follow);
          follow.textContent = app.follow ? "Nu mai urmări" : "Urmărește";
        });
        box.append(follow, btn("Centrează", () => app.centerOnSelection()));
        if (data?.role === "staff") {
          box.append(
            btn("Trimite la…", () => app.startStaffDispatch([sel.id]), ".btn-accent"),
            btn(app.staffSel.has(sel.id) ? "Scoate din selecție" : "Adaugă la selecție", () => {
              if (app.staffSel.has(sel.id)) app.staffSel.delete(sel.id);
              else app.staffSel.add(sel.id);
              this.key = null;
              this.render();
            }),
          );
          if (data.pinned) box.append(btn("Eliberează fixarea", () => app.staffRelease([sel.id]), "", "Dispecerul îl poate muta din nou"));
          box.append(btn("Scoate din tură", () => app.command({ cmd: "staff", action: "remove", ids: [sel.id] }).then((r) => r && app.select(null)), ".btn-danger"));
          break;
        }
        if (data?.group_id != null) box.append(btn(`Grupul #${data.group_id}`, () => app.select({ kind: "group", id: data.group_id })));
        if (data?.wave_id != null) box.append(btn(`Valul #${data.wave_id}`, () => app.select({ kind: "wave", id: data.wave_id })));
        box.append(
          btn("Dirijează…", () => app.useTool("direct", { target: "agent" })),
          btn("Eliberează", () => app.direct(target, "release")),
          btn("Trimite afară", () => app.direct(target, "leave"), ".btn-danger"),
        );
        if (data?.role === "puppet" && data.external) {
          // a real phone: only its bridge takes it off the map; here it can walk on its own
          const on = !!data.autowalk?.on;
          box.append(h("label.switch", { title: "Telefonul își alege singur țintele, ca un vizitator: după favoriții din aplicație și după oră. Dacă îl tragi cu mouse-ul, se oprește." },
            h("input", { type: "checkbox", id: "insp-autowalk", checked: on, disabled: app.viewOnly, on: { change: (ev) => app.command({ cmd: "puppet", action: "auto", id: sel.id, on: ev.target.checked }) } }),
            h("span", {}, "Merge singur")));
          if (!app.viewOnly) box.append(btn("Notificare de activare", () => app.notifyPhone(sel.id), ".btn-accent", "Telefonul primește o notificare de la activarea cea mai apropiată de locul în care se află"));
        } else if (data?.role === "puppet") box.append(btn("Șterge marioneta", () => app.command({ cmd: "puppet", action: "remove", id: sel.id }).then((r) => r && app.select(null)), ".btn-danger"));
        break;
      }
      case "group":
      case "wave":
      case "region":
        box.append(
          btn("Centrează", () => app.centerOnSelection()),
          btn("Dirijează…", () => app.useTool("direct", { target: sel.kind })),
          btn("Eliberează", () => app.direct(target, "release")),
          btn("Trimite afară", () => app.direct(target, "leave"), ".btn-danger"),
        );
        break;
      case "zone": {
        const closed = !!data?.closed;
        box.append(
          btn(closed ? "Deschide zona" : "Închide zona", () => app.command({ cmd: "zone", id: sel.id, closed: !closed }), closed ? "" : ".btn-danger"),
          btn("Evacuează", () => app.command({ cmd: "incident", kind: "evacuate", zone_id: sel.id }), ".btn-danger"),
          btn("Dirijează pe cei din zonă…", () => app.useTool("direct", { target: "zone" })),
          btn("Personal aici", () => app.staffAdd({ zone: sel.id })),
        );
        const cap = h("input", { type: "number", min: 0, step: 100, value: data?.capacity ?? "", id: "insp-cap" });
        const pull = h("input", { type: "range", min: 0, max: 5, step: 0.1, value: data?.pull ?? 1, id: "insp-pull" });
        const pullVal = h("span.val", { id: "insp-pull-val" }, fmt(data?.pull ?? 1, 1));
        pull.addEventListener("input", () => (pullVal.textContent = fmt(+pull.value, 1)));
        pull.addEventListener("change", () => app.command({ cmd: "zone", id: sel.id, pull: +pull.value }));
        box.append(
          h("div.field", { style: "width:100%" }, "Capacitate",
            h("div.row", null, cap, btn("Aplică", () => {
              const v = Math.round(+cap.value);
              if (Number.isFinite(v) && v >= 0) app.command({ cmd: "zone", id: sel.id, capacity: v });
            }))),
          h("div.field", { style: "width:100%", title: "Cât de mult atrage zona (0 = deloc, 1 = normal, 5 = foarte mult)" }, "Atracție", h("div.row", null, pull, pullVal)),
        );
        break;
      }
      case "gate": {
        const open = data ? data.open !== false : true;
        const lanes = data?.base_lanes ?? data?.lanes ?? 1;
        const lanesInput = h("input", { type: "number", min: 1, max: 40, step: 1, value: lanes, id: "insp-lanes" });
        const setLanes = (v) => {
          v = Math.max(1, Math.min(40, Math.round(v)));
          lanesInput.value = v;
          app.command({ cmd: "gate", id: sel.id, lanes: v });
        };
        box.append(
          btn(open ? "Închide poarta" : "Deschide poarta", () => app.command({ cmd: "gate", id: sel.id, open: !open }), open ? ".btn-danger" : ""),
          h("div.inline", { title: "Culoarele de bază; personalul de la poartă adaugă culoare în plus" }, "Culoare de bază",
            btn("−", () => setLanes(+lanesInput.value - 1)),
            lanesInput,
            btn("+", () => setLanes(+lanesInput.value + 1)),
          ),
          btn("Val aici…", () => app.useTool("wave")),
          btn("Personal aici", () => app.staffAdd({ gate: sel.id })),
        );
        lanesInput.addEventListener("change", () => setLanes(+lanesInput.value));
        break;
      }
      case "poi": {
        const at = { at: [sel.x, sel.y] };
        const staffIds = app.selectedStaffIds();
        if (staffIds.length) box.append(btn(`Trimite aici personalul selectat (${staffIds.length})`, () => app.staffDispatch(staffIds, at), ".btn-accent"));
        for (const r of app.state.hello?.staff_roles ?? []) box.append(btn(`+ ${r.name ?? r.id} aici`, () => app.command({ cmd: "staff", action: "add", role: r.id, count: 1, ...at }), "", "Adaugă un om din personal lângă punct"));
        box.append(btn("Val aici", () => app.waveAt(at), "", "Un val cu setările din unealta Val"));
        for (const k of app.dispatch.kinds().filter((c) => (c.fields ?? []).some((f) => f.type === "place"))) {
          box.append(btn(`Provocare: ${k.label ?? k.kind}`, () => app.dispatch.quickStart(k.kind, at), ".btn-danger"));
        }
        box.append(btn("Centrează", () => app.centerOnSelection()));
        break;
      }
      case "path": {
        const closed = !!data?.closed;
        box.append(btn(closed ? "Deschide aleea" : "Închide aleea", () => app.command({ cmd: "path", id: sel.id, closed: !closed }), closed ? "" : ".btn-danger"));
        break;
      }
    }
  }

  syncInputs(data) {
    if (!data) return;
    const set = (id, v) => {
      const el = document.getElementById(id);
      if (el && document.activeElement !== el && v != null) el.value = v;
    };
    set("insp-cap", data.capacity);
    set("insp-lanes", data.base_lanes ?? data.lanes);
    set("insp-pull", data.pull);
    const pv = document.getElementById("insp-pull-val");
    if (pv && data.pull != null && document.activeElement?.id !== "insp-pull") pv.textContent = fmt(data.pull, 1);
    // toggles whose label depends on state: rebuild if it changed
    const sel = this.app.sel;
    const stateKey = sel?.kind === "gate" ? data.open : sel?.kind === "zone" || sel?.kind === "path" ? data.closed : sel?.kind === "agent" ? `${data.role}:${data.pinned}:${data.autowalk?.on}` : null;
    if (this.stateKey !== undefined && this.stateKey !== stateKey) {
      this.key = null; // forces a static rebuild on next render
      this.stateKey = stateKey;
      this.render();
      return;
    }
    this.stateKey = stateKey;
  }

  // -------------------------------------------------------------- data part

  renderData(sel, d) {
    if (sel.kind === "poi") return this.poi(sel, d);
    switch (d.kind ?? sel.kind) {
      case "agent": return this.agent(d);
      case "group": return this.group(d);
      case "wave": return this.wave(d);
      case "zone": return this.zone(d);
      case "gate": return this.gate(d);
      case "path": return this.path(d);
      case "region": return this.region(d);
      default: return `<pre class="mono">${esc(JSON.stringify(d, null, 1))}</pre>`;
    }
  }

  t(t) {
    return t == null ? "—" : this.app.localTime(t);
  }

  zoneLink(id) {
    if (id == null) return `<span class="dim">promenadă</span>`;
    if (id === "promenade") return "promenadă";
    if (id === "exit") return "ieșire";
    const z = this.app.state.map?.zoneById.get(id);
    if (!z) return esc(id);
    return `<a class="chip" data-nav="zone:${esc(id)}">${esc(z.name)}</a>`;
  }

  gateLink(id) {
    const g = this.app.state.map?.gateById.get(id);
    return `<a class="chip" data-nav="gate:${esc(id)}">${esc(g?.name ?? id)}</a>`;
  }

  /** A staff post: gate id, zone id, point or object with one of those. */
  place(p) {
    const map = this.app.state.map;
    if (p == null) return "—";
    if (typeof p === "string") return map?.gateById.has(p) ? this.gateLink(p) : map?.zoneById.has(p) ? this.zoneLink(p) : esc(p);
    if (Array.isArray(p)) return `${fmt(p[0], 0)}, ${fmt(p[1], 0)} m`;
    if (typeof p === "object") {
      if (p.gate) return this.gateLink(p.gate);
      if (p.zone) return this.zoneLink(p.zone);
      if (Array.isArray(p.at)) return `${fmt(p.at[0], 0)}, ${fmt(p.at[1], 0)} m`;
      return esc(JSON.stringify(p));
    }
    return esc(p);
  }

  ids(kind, list, max = 60) {
    if (!Array.isArray(list) || !list.length) return `<span class="dim">—</span>`;
    const more = list.length > max ? ` <span class="dim">+${list.length - max}</span>` : "";
    return `<div class="chips">${list.slice(0, max).map((id) => `<span class="chip" data-nav="${kind}:${esc(id)}">#${esc(id)}</span>`).join("")}${more}</div>`;
  }

  kv(rows) {
    return `<div class="kv">${rows.filter(Boolean).map(([k, v, cls = ""]) => `<div class="k">${esc(k)}</div><div class="v ${cls}">${v}</div>`).join("")}</div>`;
  }

  counts(obj, labels = {}) {
    if (!obj || typeof obj !== "object") return "";
    const entries = Object.entries(obj).sort((a, b) => b[1] - a[1]);
    if (!entries.length) return `<span class="dim">—</span>`;
    return `<table class="mini-tbl">${entries.map(([k, v]) => `<tr><td>${labels[k] ?? (this.app.state.map?.zoneById.has(k) ? this.zoneLink(k) : esc(k))}</td><td class="n mono">${fmt(v)}</td></tr>`).join("")}</table>`;
  }

  agent(d) {
    const app = this.app;
    const role = d.role === "staff" ? `${roleIcon(d.staff_role, 16)} Personal · ${esc(app.staffRoleName(d.staff_role))}` : ROLE_LABEL[d.role] ?? esc(d.role ?? "—");
    const tags = d.role === "staff" ? "" : [
      d.ticket ? `<span class="tag t">cu bilet</span>` : `<span class="tag p">promenadă</span>`,
      d.external ? `<span class="tag" title="Evenimentele vin de la telefonul adevărat, nu de la simulator">raportează singur</span>` : d.app ? `<span class="tag ok">aplicație</span>` : `<span class="tag">fără aplicație</span>`,
      d.manual ? `<span class="tag m">dirijat manual</span>` : "",
    ].join(" ");
    const ph = d.phone ?? {};
    const mismatch = d.app && ph.zone_id !== undefined && (ph.zone_id ?? null) !== (d.zone_id ?? null);
    let out = "";
    if (d.activity) out += `<div class="activity">${esc(d.activity)}</div>`;
    if (d.autowalk) out += this.autowalk(d.autowalk);
    out += this.kv([
      ["Rol", `${d.external ? "Telefon real" : role} ${tags}`, "txt"],
      ["Stare", esc(d.state_label ?? app.stateLabel(d.state)), "txt"],
      ["Zona reală", this.zoneLink(d.zone_id), "txt"],
      ["Merge spre", d.dest == null ? `<span class="dim">fără țintă</span>` : this.zoneLink(d.dest), "txt"],
      d.role === "staff" && ["Post", d.post == null ? "patrulă" : `${d.post === "promenade" ? "punct pe alei" : this.place(d.post)}${d.at_post === false ? ` <span class="tag m">pe drum spre post</span>` : d.at_post ? ` <span class="tag ok">la post</span>` : ""}`, "txt"],
      d.role === "staff" && d.pinned != null && ["Fixat", d.pinned ? `<span class="tag w">da, de mână</span>` : `<span class="dim">nu: îl mută dispecerul</span>`, "txt"],
      d.role === "staff" && d.challenge_id != null && ["Provocare", `#${esc(d.challenge_id)}`],
      ["Poziție", Array.isArray(d.pos) ? `${fmt(d.pos[0], 1)}, ${fmt(d.pos[1], 1)} m` : `<span class="dim">nu e pe hartă</span>`],
      d.arrive_t != null && ["Ajunge la poartă", `${this.t(d.arrive_t)}${d.gate_id ? ` · ${this.gateLink(d.gate_id)}` : ""}`, "txt"],
      d.gone_t != null && ["A plecat la", this.t(d.gone_t)],
      d.speed_mps != null && ["Viteză", `${fmt(d.speed_mps, 2)} m/s`],
      d.profile && ["Profil", esc(PROFILE_LABEL[d.profile] ?? d.profile), "txt"],
      d.group_id != null && ["Grup", `<span class="chip" data-nav="group:${esc(d.group_id)}">#${esc(d.group_id)}</span> ${d.group_size != null ? `<span class="dim">${fmt(d.group_size)} pers.</span>` : ""}`],
      d.wave_id != null && ["Val", `<span class="chip" data-nav="wave:${esc(d.wave_id)}">#${esc(d.wave_id)}</span>`],
      ["Sosit", this.t(d.arrived_t)],
      ["Pleacă pe la", this.t(d.leave_t)],
      d.next_decision_t != null && ["Următoarea decizie", this.t(d.next_decision_t)],
    ]);
    if (d.phone || Array.isArray(d.reported)) {
      out += `<div class="insp-sec">Telefon</div>`;
      out += this.kv([
        d.device_id && ["Dispozitiv", `<span title="${esc(d.device_id)}">${esc(String(d.device_id).slice(0, 8))}…</span>`],
        ["Poziție raportată", Array.isArray(d.reported) ? `${fmt(d.reported[0], 1)}, ${fmt(d.reported[1], 1)} m` : `<span class="dim">nimic</span>`],
        d.gps_error_m != null && ["Eroare GPS", `<span class="${d.gps_error_m > 15 ? "warn" : ""}">${fmt(d.gps_error_m, 1)} m</span>`],
        d.accuracy_m != null && ["Precizie anunțată", `${fmt(d.accuracy_m, 0)} m`],
        ["Zona după telefon", `${this.zoneLink(ph.zone_id)}${mismatch ? ` <span class="tag bad">diferă de realitate</span>` : ""}`, "txt"],
        ph.candidate_zone_id && ["Candidat", `${this.zoneLink(ph.candidate_zone_id)} <span class="dim">din ${this.t(ph.candidate_since_t)}</span>`, "txt"],
        ph.in_perimeter != null && ["În perimetru", ph.in_perimeter ? "da" : "nu"],
        ph.events_sent != null && ["Evenimente trimise", fmt(ph.events_sent)],
      ]);
    }
    if (Array.isArray(d.favorites) && d.favorites.length) {
      out += `<div class="insp-sec">Favoriți</div><table class="mini-tbl">${d.favorites.map((f) => `<tr><td>${esc(f.name ?? f.artist_id)}</td><td class="n mono">${this.t(f.start_t)}</td></tr>`).join("")}</table>`;
    }
    if (Array.isArray(d.shift?.posts) && d.shift.posts.length) {
      out += `<div class="insp-sec">Tura</div><div class="hist">${d.shift.posts.slice().reverse().map((e) => `<div><span class="t">${this.t(e.t)}</span><span>${esc(e.text)}</span></div>`).join("")}</div>`;
    }
    if (Array.isArray(d.visits) && d.visits.length) {
      out += `<div class="insp-sec">Vizite (${d.visits.length})</div><table class="mini-tbl">${d.visits.slice().reverse().map((v) => `<tr><td>${this.zoneLink(v.zone_id)}</td><td class="n mono">${this.t(v.enter_t)}–${v.exit_t == null ? "acum" : this.t(v.exit_t)}</td><td class="n mono">${v.exit_t == null ? "" : fmtDuration(v.exit_t - v.enter_t)}</td></tr>`).join("")}</table>`;
    }
    if (Array.isArray(d.history) && d.history.length) {
      out += `<div class="insp-sec">Istoric</div><div class="hist">${d.history.slice().reverse().map((e) => `<div><span class="t">${this.t(e.t)}</span><span>${esc(e.text)}</span></div>`).join("")}</div>`;
    }
    return out;
  }

  /** A real phone's own walk: on or off, where it is heading, why it stopped. */
  autowalk(w) {
    const state = w.on
      ? `<span class="tag ok">merge singur</span>`
      : w.stopped
        ? `<span class="tag w">oprit</span> <span class="dim">${esc(w.stopped)}</span>`
        : `<span class="dim">oprit; pornește-l cu comutatorul de sus</span>`;
    return `<div class="insp-sec">Mers automat</div>${this.kv([
      ["Mers", state, "txt"],
      w.on && w.until_t != null && ["Stă până la", this.t(w.until_t)],
      w.on && w.until_t == null && ["Acum", `<span class="dim">pe drum</span>`, "txt"],
      ["Tratat ca", w.ticket ? `<span class="tag t">cu bilet</span> <span class="dim">are favoriți</span>` : `<span class="tag p">promenadă</span> <span class="dim">fără favoriți în API</span>`, "txt"],
      ["Opriri în zone", fmt(w.stops)],
    ])}`;
  }

  group(d) {
    let out = d.activity ? `<div class="activity">${esc(d.activity)}</div>` : "";
    out += this.kv([
      ["Mărime", `${fmt(d.size)}${d.on_map != null ? ` <span class="dim">· ${fmt(d.on_map)} pe hartă</span>` : ""}`],
      ["Cu bilet", d.ticket ? `<span class="tag t">da</span>` : `<span class="tag p">nu</span>`, "txt"],
      d.dest !== undefined && ["Merg spre", d.dest == null ? `<span class="dim">fără țintă</span>` : this.zoneLink(d.dest), "txt"],
      d.profile && ["Profil", esc(PROFILE_LABEL[d.profile] ?? d.profile), "txt"],
      d.arrive_t != null && ["Sosire", `${this.t(d.arrive_t)}${d.gate_id ? ` · ${this.gateLink(d.gate_id)}` : ""}`, "txt"],
      d.leave_t != null && ["Pleacă pe la", this.t(d.leave_t)],
      d.centroid && ["Centru", `${fmt(d.centroid[0], 1)}, ${fmt(d.centroid[1], 1)} m`],
      d.spread_m != null && ["Împrăștiere", `${fmt(d.spread_m, 1)} m`],
      d.wave_id != null && ["Val", `<span class="chip" data-nav="wave:${esc(d.wave_id)}">#${esc(d.wave_id)}</span>`],
    ]);
    if (Array.isArray(d.favorites) && d.favorites.length) {
      out += `<div class="insp-sec">Favoriți</div><table class="mini-tbl">${d.favorites.map((f) => `<tr><td>${esc(f.name ?? f.artist_id)}</td><td class="n mono">${this.t(f.start_t)}</td></tr>`).join("")}</table>`;
    }
    out += `<div class="insp-sec">Membri</div>${this.ids("agent", d.members)}`;
    return out;
  }

  wave(d) {
    let out = this.kv([
      ["Creat la", this.t(d.created_t)],
      ["Oameni", fmt(d.count)],
      d.approaching != null ? ["Pe drum", fmt(d.approaching)] : d.count ? ["Încă pe drum", fmt(Math.max(0, d.count - (d.inside ?? 0) - (d.departed ?? 0) - (d.queued ?? 0)))] : null,
      d.queued != null && ["La coadă", fmt(d.queued)],
      ["În incintă", fmt(d.inside)],
      ["Plecați", fmt(d.departed)],
    ]);
    if (d.by_zone) out += `<div class="insp-sec">Unde sunt</div>${this.counts(d.by_zone, { promenade: "promenadă" })}`;
    out += `<div class="insp-sec">Eșantion</div>${this.ids("agent", d.members_sample)}`;
    return out;
  }

  zone(d) {
    const cap = d.capacity;
    const ratio = cap ? d.people / cap : null;
    const err = d.people ? (d.estimate - d.people) / d.people : null;
    let out = "";
    if (d.closed) out += `<div class="activity" style="border-color:var(--bad)">Zona este închisă: nimeni nu mai intră.</div>`;
    out += this.kv([
      ["Tip", `${esc(d.type ?? "")}${d.requires_ticket ? ` <span class="tag t">cu bilet</span>` : ` <span class="tag p">acces liber</span>`}`, "txt"],
      ["Oameni (real)", `<b>${fmt(d.people)}</b>${cap ? ` / ${fmt(cap)} <span class="${loadLevel(ratio) || "dim"}">${pct(ratio)}</span>` : ""}`],
      d.ticket_people != null && ["Cu bilet / promenadă", `<span style="color:var(--ticket)">${fmt(d.ticket_people)}</span> / <span style="color:var(--promenade)">${fmt(d.promenade_people)}</span>`],
      ["Telefoane reale", fmt(d.devices)],
      ["Telefoane confirmate", fmt(d.phone_devices)],
      ["Estimare", `${fmt(d.estimate)} <span class="${errClass(err)}">${err == null ? "" : signedPct(err)}</span>`],
      ["Confirmări false", `<span class="${d.phone_false > 0 ? "warn" : ""}">${fmt(d.phone_false)}</span>`],
      ["Intrări / ieșiri 5 min", `${fmt(d.in_5m)} / ${fmt(d.out_5m)}`],
      ["Ședere medie", fmtDuration(d.avg_dwell_s)],
      d.visits_total != null && ["Vizite în total", fmt(d.visits_total)],
      d.staff != null && ["Personal", fmt(d.staff)],
      d.queue != null && ["Coadă la intrare", fmt(d.queue)],
      d.pull != null && ["Atracție", fmt(d.pull, 1)],
    ]);
    if (d.by_state) out += `<div class="insp-sec">După stare</div>${this.counts(d.by_state, STATE_KEY_LABEL)}`;
    if (Array.isArray(d.top_next) && d.top_next.length) {
      out += `<div class="insp-sec">Unde merg după</div><table class="mini-tbl">${d.top_next.map((r) => `<tr><td>${this.zoneLink(r.dest)}</td><td class="n mono">${fmt(r.n)}</td></tr>`).join("")}</table>`;
    }
    if (Array.isArray(d.staff_ids) && d.staff_ids.length) out += `<div class="insp-sec">Personal în zonă</div>${this.ids("agent", d.staff_ids)}`;
    if (d.sample) out += `<div class="insp-sec">Eșantion</div>${this.ids("agent", d.sample)}`;
    return out;
  }

  gate(d) {
    let out = this.kv([
      ["Stare", d.open === false ? `<span class="tag bad">închisă</span>` : `<span class="tag ok">deschisă</span>`, "txt"],
      ["Coadă", `<b class="${d.queue > 200 ? "bad" : d.queue > 50 ? "warn" : ""}">${fmt(d.queue)}</b>`],
      ["Culoare", `${fmt(d.lanes)}${d.base_lanes != null ? ` <span class="dim">= ${fmt(d.base_lanes)} de bază + ${fmt(typeof d.staff === "number" ? d.staff : d.lanes - d.base_lanes)} de la personal</span>` : ""}`],
      d.zone_id && ["Duce în", d.zone_id === this.app.state.map?.perimeterId ? "incintă" : this.zoneLink(d.zone_id), "txt"],
      d.rate_per_min != null && ["Debit", `${fmt(d.rate_per_min)} / min`],
      d.wait_s != null && ["Așteptare", fmtDuration(d.wait_s)],
      ["Intrați / ieșiți", `${fmt(d.in_total)} / ${fmt(d.out_total)}`],
      ["În ultimele 5 min", `${fmt(d.in_5m)} / ${fmt(d.out_5m)}`],
      d.sensor_id && ["Senzor", esc(d.sensor_id)],
    ]);
    const sn = d.sensor;
    if (sn && typeof sn === "object") {
      out += `<div class="insp-sec">Senzorul porții</div>` + this.kv([
        ["Fereastra curentă", `${fmt(sn.window_in)} intrări / ${fmt(sn.window_out)} ieșiri <span class="dim">(${fmtDuration(sn.window_s)})</span>`],
        ["Trimise", `${fmt(sn.sent_in)} intrări / ${fmt(sn.sent_out)} ieșiri`],
      ]);
    }
    const staffIds = Array.isArray(d.staff_ids) ? d.staff_ids : Array.isArray(d.staff) ? d.staff : [];
    out += `<div class="insp-sec">Personal la poartă</div>${this.ids("agent", staffIds)}`;
    out += `<div class="insp-sec">Eșantion din coadă</div>${this.ids("agent", d.queue_sample)}`;
    return out;
  }

  path(d) {
    const map = this.app.state.map;
    const p = map?.pathById.get(d.id);
    return this.kv([
      ["Stare", d.closed ? `<span class="tag bad">închisă</span>` : `<span class="tag ok">deschisă</span>`, "txt"],
      ["De la / la", `${esc(d.from ?? p?.from)} → ${esc(d.to ?? p?.to)}`],
      ["Tip", esc(d.type ?? p?.type), "txt"],
      ["Lățime / lungime", `${fmt(d.width_m ?? p?.width_m, 0)} m / ${fmt(d.length_m ?? p?.length_m, 0)} m`],
      ["Oameni", fmt(d.n)],
      ["Densitate", `<span class="${d.density >= 3 ? "bad" : d.density >= 1.5 ? "warn" : ""}">${fmt(d.density, 2)} pers./m²</span>`],
      d.speed_factor != null && ["Factor de viteză", fmt(d.speed_factor, 2)],
    ]) + `<div class="insp-sec">Eșantion</div>${this.ids("agent", d.sample)}`;
  }

  /** A point of interest: what it is, then the region of 15 m around it. */
  poi(sel, d) {
    const app = this.app;
    const p = app.state.map?.poiById.get(sel.id);
    if (!p) return `<div class="empty">Punctul nu mai este pe hartă.</div>`;
    const zone = p.zone_id && p.zone_id !== app.state.map.perimeterId ? this.zoneLink(p.zone_id) : `<span class="dim">promenadă</span>`;
    let out = `<div class="poi-head">${poiIcon(p.category, 26, poiGlyph(p))}<div><b>${esc(categoryLabel(app, p.category))}</b>${p.brand ? `<div class="dim">${esc(p.brand)}</div>` : ""}</div></div>`;
    out += this.kv([
      ["Zona", zone, "txt"],
      p.legend != null && ["Semn pe hartă", `<b>${esc(p.legend)}</b>${p.legend_section ? ` <span class="dim">· ${esc(p.legend_section)}</span>` : ""}`, "txt"],
      p.legend == null && p.legend_section && ["Secțiune", esc(p.legend_section), "txt"],
      ["Coordonate", `${fmt(p.x, 1)}, ${fmt(p.y, 1)} m`],
    ]);
    const at = standAt(app, p.id);
    if (at) {
      const r = at.row;
      out += `<div class="insp-sec">Senzor de coadă · ${esc(at.sensor.id)}</div>`;
      out += this.kv([
        ["La coadă", r[STAND.open] ? `<b>${fmt(r[STAND.queue])}</b>` : `<span class="tag bad">închis</span>`],
        ["Așteptare estimată", `<span class="${waitLevel(r[STAND.wait])}">${fmtDuration(r[STAND.wait])}</span>`],
        ["Serviți", `${fmt(r[STAND.served])} <span class="dim">· +${fmt(r[STAND.recent])} în 30 min</span>`],
        ["Au renunțat", fmt(r[STAND.abandoned])],
        ["Servire", `${fmt(r[STAND.servers])} deodată, ${fmt(at.sensor.service_s)} s de om`, "txt"],
      ]);
    }
    out += `<div class="insp-sec">Cine e în jur · ${fmt(sel.r ?? 15)} m</div>`;
    out += this.kv([
      ["Oameni", `<b>${fmt(d.people)}</b>`],
      ["Cu bilet / promenadă", `<span style="color:var(--ticket)">${fmt(d.ticket)}</span> / <span style="color:var(--promenade)">${fmt(d.promenade)}</span>`],
      ["Telefoane", fmt(d.devices)],
      ["Personal", `<b>${fmt(d.staff)}</b>`],
      d.r ? ["Densitate", `${fmt(d.people / (Math.PI * d.r * d.r), 2)} pers./m²`] : null,
    ]);
    if (d.by_state) out += `<div class="insp-sec">După stare</div>${this.counts(d.by_state, STATE_KEY_LABEL)}`;
    out += `<div class="insp-sec">Eșantion</div>${this.ids("agent", d.sample)}`;
    return out;
  }

  region(d) {
    let out = this.kv([
      ["Centru", `${fmt(d.x, 0)}, ${fmt(d.y, 0)} m · r ${fmt(d.r, 0)} m`],
      ["Oameni", `<b>${fmt(d.people)}</b>`],
      ["Cu bilet / promenadă", `<span style="color:var(--ticket)">${fmt(d.ticket)}</span> / <span style="color:var(--promenade)">${fmt(d.promenade)}</span>`],
      ["Telefoane", fmt(d.devices)],
      ["Personal", fmt(d.staff)],
      d.puppets != null && ["Marionete", fmt(d.puppets)],
      d.r ? ["Densitate medie", `${fmt(d.people / (Math.PI * d.r * d.r), 2)} pers./m²`] : null,
    ]);
    if (d.by_zone) out += `<div class="insp-sec">După zonă</div>${this.counts(d.by_zone, { promenade: "promenadă" })}`;
    if (d.by_state) out += `<div class="insp-sec">După stare</div>${this.counts(d.by_state, STATE_KEY_LABEL)}`;
    out += `<div class="insp-sec">Eșantion</div>${this.ids("agent", d.sample)}`;
    return out;
  }

  updateChart(sel, d) {
    if (!this.chart) return;
    const s = d.series;
    const app = this.app;
    if (!s) {
      this.chart.set(null);
      return;
    }
    const common = { t0: s.t0 ?? 0, step: s.step_s ?? 60, clock: app.state.hello?.clock, markers: app.lineupMarkers(), nowT: app.state.status?.t };
    if (sel.kind === "zone") {
      this.chart.set({ ...common, series: [
        { label: "Real", color: T.text, data: s.people },
        { label: "Telefoane", color: T.forecast, data: s.phone_devices },
      ] });
    } else {
      this.chart.set({ ...common, series: [
        { label: "Intrări", color: T.text, data: s.in },
        { label: "Ieșiri", color: T.forecast, data: s.out },
        { label: "Coadă", color: T.warn, data: s.queue },
      ] });
    }
  }
}

function errClass(e) {
  if (e == null) return "dim";
  const a = Math.abs(e);
  return a > 0.25 ? "bad" : a > 0.1 ? "warn" : "good";
}

export function signedPct(e) {
  if (e == null || !isFinite(e)) return "—";
  const v = Math.round(e * 100);
  return `${v > 0 ? "+" : ""}${v}%`;
}

export { errClass };
