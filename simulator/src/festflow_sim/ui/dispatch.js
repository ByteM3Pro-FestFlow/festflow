// Automatic dispatcher and challenges (PROTOCOL.md, "Dispecerul automat și provocările").
// Everything here is optional: without hello.challenges / status.staffing /
// status.challenges the sections stay hidden.

import { $, $$, h, esc, fmt, pct, toast } from "./dom.js";
import { fmtDuration } from "./protocol.js";
import { CHALLENGE_COLOR, clockLeft } from "./map.js";
import { roleIcon } from "./staff.js";
import { T } from "./theme.js";

export const CHALLENGE_STATE = {
  open: "Fără răspuns",
  responding: "Personal pe drum",
  working: "În lucru",
  resolved: "Rezolvată",
  failed: "Ratată",
};
const ACTIVE = new Set(["open", "responding", "working"]);
const NEED_KIND = { gate: "Poartă", zone: "Zonă", path: "Alee", medical: "Medical", security: "Securitate" };

export class Dispatch {
  constructor(app) {
    this.app = app;
    this.form = null; // {def, values: {}, place: {...}|null}
    $("#challenge-buttons").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-kind]");
      if (b) this.openForm(b.dataset.kind);
    });
    $("#challenge-list").addEventListener("click", (ev) => this.listClick(ev));
    $("#dispatch-body").addEventListener("click", (ev) => this.tabClick(ev));
  }

  kinds() {
    const k = this.app.state.hello?.challenges;
    return Array.isArray(k) ? k.filter((c) => c && c.kind) : [];
  }

  kind(kind) {
    return this.kinds().find((c) => c.kind === kind) ?? null;
  }

  /** Is there anything dispatcher-related to show? */
  available() {
    const st = this.app.state.status;
    return this.kinds().length > 0 || !!st?.staffing || Array.isArray(st?.challenges);
  }

  onHello() {
    this.form = null;
    const box = $("#challenge-buttons");
    box.innerHTML = "";
    for (const k of this.kinds()) {
      box.append(h("button.btn.ch-btn", { "data-kind": k.kind, title: k.description ?? "" }, k.label ?? k.kind));
    }
    $("#challenge-form").innerHTML = "";
    this.syncVisibility();
  }

  syncVisibility() {
    const st = this.app.state.status;
    const show = this.kinds().length > 0 || (Array.isArray(st?.challenges) && st.challenges.length > 0);
    $("#sec-challenges").classList.toggle("hidden", !show);
    const tab = !!st?.staffing || Array.isArray(st?.challenges) || this.kinds().length > 0;
    $("#tab-dispatch").classList.toggle("hidden", !tab);
    if (!tab && this.app.tab === "dispatch") this.app.setTab("staff");
  }

  onStatus() {
    this.syncVisibility();
    this.renderActive();
    if (this.app.tab === "dispatch") this.renderTab();
  }

  // ------------------------------------------------------------ form

  defaults(def) {
    const v = {};
    for (const f of def.fields ?? []) {
      if (f.type === "place") continue;
      if (f.default !== undefined) v[f.key] = f.default;
      else if (f.type === "number") v[f.key] = f.min ?? 0;
      else if (f.type === "bool") v[f.key] = false;
      else if (f.type === "select") v[f.key] = f.options?.[0]?.value ?? "";
      else if (f.type === "zone") v[f.key] = this.app.state.map?.zones[0]?.id ?? "";
      else if (f.type === "gate") v[f.key] = this.app.state.map?.gates[0]?.id ?? "";
    }
    return v;
  }

  needsPlace(def) {
    return (def.fields ?? []).some((f) => f.type === "place");
  }

  openForm(kind, place = null) {
    const def = this.kind(kind);
    if (!def) return;
    this.form = { def, values: this.defaults(def), place };
    $("#sec-challenges").open = true;
    this.renderForm();
    if (!place && (def.fields ?? []).some((f) => f.type === "place" && f.required !== false)) this.pickPlace();
  }

  closeForm() {
    if (this.app.pick?.kind === "challenge-place") this.app.cancelPick();
    this.form = null;
    this.renderForm();
  }

  pickPlace() {
    this.app.startPick({
      kind: "challenge-place",
      label: `${this.form?.def.label ?? "Provocare"}: click pe hartă pe o poartă, o zonă sau un punct din incintă`,
      onPick: (place) => {
        if (!this.form) return;
        this.form.place = place;
        this.renderForm();
      },
      onCancel: () => this.renderForm(),
    });
    this.renderForm();
  }

  placeText(place) {
    const map = this.app.state.map;
    if (!place) return "";
    if (place.gate) return map?.gateById.get(place.gate)?.name ?? place.gate;
    if (place.zone) return map?.zoneById.get(place.zone)?.name ?? place.zone;
    if (place.at) return `punct ${Math.round(place.at[0])}, ${Math.round(place.at[1])} m`;
    return "";
  }

  renderForm() {
    const box = $("#challenge-form");
    box.innerHTML = "";
    $$("#challenge-buttons .ch-btn").forEach((b) => b.classList.toggle("on", b.dataset.kind === this.form?.def.kind));
    const fm = this.form;
    if (!fm) return;
    const app = this.app;
    const def = fm.def;
    const rows = [];
    for (const f of def.fields ?? []) {
      const label = `${f.label ?? f.key}${f.unit ? ` (${f.unit})` : ""}`;
      if (f.type === "place") {
        const picking = app.pick?.kind === "challenge-place";
        rows.push(h("div.field", null, label,
          h("div.row", null,
            h("span", { class: `place-val ${fm.place ? "" : "dim"}` }, fm.place ? this.placeText(fm.place) : picking ? "click pe hartă…" : "nimic ales"),
            h("button.btn.btn-sm", { on: { click: () => (picking ? app.cancelPick() : this.pickPlace()) } }, picking ? "Anulează" : fm.place ? "Schimbă" : "Alege pe hartă"))));
        continue;
      }
      let input;
      if (f.type === "bool") {
        input = h("input", { type: "checkbox", checked: !!fm.values[f.key] });
        input.addEventListener("change", () => (fm.values[f.key] = input.checked));
        rows.push(h("label.check", null, input, label));
        continue;
      }
      if (f.type === "select" || f.type === "zone" || f.type === "gate") {
        const opts = f.type === "select" ? (f.options ?? []).map((o) => [o.value, o.label ?? o.value])
          : f.type === "zone" ? (app.state.map?.zones ?? []).map((z) => [z.id, z.name])
          : (app.state.map?.gates ?? []).map((g) => [g.id, g.name ?? g.id]);
        input = h("select", null, ...opts.map(([v, l]) => h("option", { value: String(v) }, String(l))));
        input.value = String(fm.values[f.key] ?? "");
        input.addEventListener("change", () => {
          const o = opts.find(([v]) => String(v) === input.value);
          fm.values[f.key] = o ? o[0] : input.value;
        });
      } else {
        input = h("input", { type: "number", min: f.min ?? "", max: f.max ?? "", step: f.step ?? "any", value: fm.values[f.key] ?? "" });
        input.addEventListener("input", () => (fm.values[f.key] = input.value === "" ? null : Number(input.value)));
      }
      rows.push(h("label.field", null, label, input));
    }
    const missing = this.needsPlace(def) && (def.fields ?? []).some((f) => f.type === "place" && f.required !== false) && !fm.place;
    box.append(h("div.subform.ch-form", null,
      h("h4", null, def.label ?? def.kind),
      def.description ? h("div.note", null, def.description) : null,
      ...rows,
      h("div.row-actions", null,
        h("button.btn", { on: { click: () => this.closeForm() } }, "Renunță"),
        h("button.btn.btn-accent", { disabled: missing, on: { click: () => this.submit() } }, "Pornește provocarea")),
    ));
  }

  /** Start a challenge; `place` is {zone}|{gate}|{at}. */
  start(kind, values, place) {
    const msg = { cmd: "challenge", kind };
    for (const [k, v] of Object.entries(values ?? {})) if (v !== null && v !== undefined && v !== "") msg[k] = v;
    Object.assign(msg, place ?? {});
    return this.app.command(msg, { quiet: true }).then((r) => {
      if (!r) return r;
      const id = r.result?.challenge_id;
      toast(`Provocare pornită${id != null ? ` (#${id})` : ""}: ${this.kind(kind)?.label ?? kind}`, "ok");
      return r;
    });
  }

  submit() {
    const fm = this.form;
    if (!fm) return;
    this.start(fm.def.kind, fm.values, fm.place).then((r) => {
      if (r) {
        this.form = null;
        this.renderForm();
      }
    });
  }

  /** From the context menu: start right away with default values at a place. */
  quickStart(kind, place) {
    const def = this.kind(kind);
    if (!def) return;
    const needOther = (def.fields ?? []).some((f) => f.type !== "place" && f.required && f.default === undefined);
    if (needOther) return this.openForm(kind, place);
    return this.start(kind, this.defaults(def), place);
  }

  // ------------------------------------------------------------ active challenges

  challenges() {
    const list = this.app.state.status?.challenges;
    return Array.isArray(list) ? list : [];
  }

  renderActive() {
    const app = this.app;
    const list = this.challenges();
    const box = $("#challenge-list");
    const open = list.filter((c) => ACTIVE.has(c.state)).length;
    const pill = $("#challenge-count");
    pill.textContent = open;
    pill.className = `pill ${open ? "pill-bad" : "pill-dim"}`;
    if (!list.length) {
      box.innerHTML = "";
      return;
    }
    const t = app.state.status?.t ?? 0;
    const sorted = list.slice().sort((a, b) => (ACTIVE.has(b.state) - ACTIVE.has(a.state)) || (b.started_t ?? 0) - (a.started_t ?? 0));
    box.innerHTML = sorted.map((c) => {
      const color = CHALLENGE_COLOR[c.state] ?? T.warn;
      const active = ACTIVE.has(c.state);
      const left = c.deadline_t != null ? c.deadline_t - t : null;
      let when = "";
      if (active && left != null && c.state !== "working") when = `<span class="ch-time ${left < 60 ? "bad" : ""}" title="Timp până la termen (simulat)">${left < 0 ? "depășit " : "încă "}${clockLeft(Math.abs(left))}</span>`;
      else if (c.response_s != null) when = `<span class="ch-time good" title="Timp de răspuns">răspuns în ${fmtDuration(c.response_s)}</span>`;
      const prog = c.state === "working" || c.state === "resolved" ? Math.max(0, Math.min(1, c.progress ?? (c.state === "resolved" ? 1 : 0))) : null;
      const responders = Array.isArray(c.responders) ? c.responders : [];
      const flash = c.id === this.flashCh && performance.now() < (app.focus?.until ?? 0);
      return `<div class="ch-item ${active ? "" : "done"} ${flash ? "flash" : ""}" data-id="${esc(c.id)}" style="border-left-color:${color}">
        <div class="ch-label">${esc(c.label ?? c.kind)}</div>
        <div class="ch-state"><span class="tag" style="color:${color};border-color:${color}">${esc(CHALLENGE_STATE[c.state] ?? c.state)}</span>
          ${c.required != null ? `<span class="ch-num" title="Prezenți / necesari"><b>${fmt(c.present ?? 0)}</b>/${fmt(c.required)} oameni</span>` : ""}${when}</div>
        ${prog != null ? `<div class="bar big"><i style="width:${(prog * 100).toFixed(0)}%;background:${color}"></i></div>` : ""}
        ${c.text ? `<div class="ch-text">${esc(c.text)}</div>` : ""}
        ${responders.length ? `<div class="chips">${responders.map((id) => {
          const r = app.staff.byId.get(id);
          return `<button class="chip" data-agent="${esc(id)}">${roleIcon(r?.role, 12)} ${esc(r?.label ?? `#${id}`)}</button>`;
        }).join("")}</div>` : ""}
        <div class="ch-actions"><button class="btn btn-sm" data-act="show">Arată pe hartă</button>${active ? `<button class="btn btn-sm btn-danger" data-act="clear">Închide</button>` : ""}</div>
      </div>`;
    }).join("");
  }

  listClick(ev) {
    const app = this.app;
    const item = ev.target.closest(".ch-item");
    if (!item) return;
    const id = Number(item.dataset.id);
    const agent = ev.target.closest("[data-agent]");
    if (agent) return app.select({ kind: "agent", id: Number(agent.dataset.agent) }, { center: true });
    const act = ev.target.closest("[data-act]")?.dataset.act;
    if (act === "clear") {
      return app.command({ cmd: "challenge_clear", id }, { quiet: true }).then((r) => r && toast("Provocare închisă", "ok"));
    }
    this.focusChallenge(id);
  }

  focusChallenge(id) {
    const app = this.app;
    const c = this.challenges().find((x) => x.id === id);
    if (!c) return;
    if (c.x != null) {
      app.view.centerOn(c.x, c.y);
      app.focus = { at: [c.x, c.y], until: performance.now() + 5000 };
    }
    app.highlight(c.responders ?? []);
    this.flashCh = id;
    $$("#challenge-list .ch-item").forEach((el) => el.classList.toggle("flash", Number(el.dataset.id) === id));
  }

  // ------------------------------------------------------------ Dispecer tab

  renderTab() {
    const app = this.app;
    const st = app.state.status;
    const sf = st?.staffing;
    const box = $("#dispatch-body");
    let html = "";
    const auto = app.state.settings?.dispatcher ?? sf?.auto;
    const hasSetting = app.state.settingsDefs.some((d) => d.key === "dispatcher");
    if (hasSetting || sf) {
      html += `<div class="disp-state ${auto ? "on" : ""}"><span>Dispecer automat: <b>${auto ? "PORNIT" : "OPRIT"}</b></span>${hasSetting ? `<button class="btn btn-sm" data-act="toggle">${auto ? "Oprește" : "Pornește"}</button>` : ""}</div>`;
    }
    const sc = sf?.score;
    if (sc) {
      const cov = sc.coverage;
      const covCls = cov == null ? "" : cov >= 0.95 ? "good" : cov >= 0.8 ? "warn" : "bad";
      const tile = (k, v, cls = "", title = "") => `<div class="stile" title="${esc(title)}"><div class="k">${k}</div><div class="v ${cls}">${v}</div></div>`;
      html += `<div class="score">
        ${tile("Acoperire", cov == null ? "—" : pct(cov), covCls, "Partea de nevoi acoperite acum")}
        ${tile("Nevoi deschise", fmt(sc.needs_open), sc.needs_open ? "warn" : "good")}
        ${tile("Provocări rezolvate / ratate", `<span class="good">${fmt(sc.challenges_resolved)}</span> / <span class="${sc.challenges_failed ? "bad" : ""}">${fmt(sc.challenges_failed)}</span>`, "", `${fmt(sc.challenges_open)} încă deschise`)}
        ${tile("Răspuns mediu", fmtDuration(sc.avg_response_s))}
        ${tile("Așteptare maximă la porți", fmtDuration(sc.max_gate_wait_s), sc.max_gate_wait_s > 300 ? "bad" : sc.max_gate_wait_s > 120 ? "warn" : "")}
        ${tile("Minute-om lipsă", fmt(sc.uncovered_staff_minutes, 1), "", "Minute simulate în care a lipsit câte un om, de la începutul rulării")}
      </div>`;
    }
    const needs = Array.isArray(sf?.needs) ? sf.needs.slice().sort((a, b) => (b.severity ?? 0) - (a.severity ?? 0)) : null;
    html += `<div class="insp-sec">Nevoi de personal ${needs ? `<span class="pill ${needs.some((n) => n.shortfall > 0) ? "pill-bad" : "pill-dim"}">${fmt(needs.filter((n) => n.shortfall > 0).length)} cu lipsuri</span>` : ""}</div>`;
    if (!needs) html += `<div class="note">Motorul nu trimite încă nevoile de personal (<code>status.staffing</code>).</div>`;
    else if (!needs.length) html += `<div class="empty good">Nu lipsește nimeni nicăieri.</div>`;
    else {
      html += `<div class="needs">${needs.map((n) => {
        const sev = Math.max(0, Math.min(1, n.severity ?? 0));
        const color = sev >= 0.7 ? "var(--bad)" : sev >= 0.4 ? "var(--warn)" : "var(--ok)";
        return `<div class="need ${n.id === this.flashNeed && performance.now() < (app.focus?.until ?? 0) ? "flash" : ""}" data-need="${esc(n.id)}" style="border-left-color:${color}">
          <div class="need-top"><span class="need-label">${esc(n.label ?? n.id)}</span><span class="tag">${esc(NEED_KIND[n.kind] ?? n.kind ?? "")}</span></div>
          ${n.detail ? `<div class="need-detail">${esc(n.detail)}</div>` : ""}
          <div class="need-nums"><span>necesari <b>${fmt(n.required)}</b></span><span>prezenți <b>${fmt(n.present)}</b></span><span>pe drum <b>${fmt(n.en_route)}</b></span><span class="${n.shortfall > 0 ? "bad" : "good"}">lipsesc <b>${fmt(n.shortfall)}</b></span></div>
          <div class="bar"><i style="width:${(sev * 100).toFixed(0)}%;background:${color}"></i></div>
        </div>`;
      }).join("")}</div>`;
    }
    const dec = Array.isArray(sf?.decisions) ? sf.decisions.slice().reverse() : null;
    if (dec) {
      html += `<div class="insp-sec">Deciziile dispecerului</div>`;
      html += dec.length ? `<div class="decisions">${dec.slice(0, 60).map((d) => `<div class="dec" data-staff="${esc((d.staff_ids ?? []).join(","))}" data-need="${esc(d.need_id ?? "")}"><span class="t">${app.localTime(d.t)}</span><span>${esc(d.text)}</span></div>`).join("")}</div>` : `<div class="note">Nicio decizie încă.</div>`;
    }
    box.innerHTML = html;
  }

  tabClick(ev) {
    const app = this.app;
    if (ev.target.closest("[data-act=toggle]")) return app.toggleDispatcher();
    const need = ev.target.closest("[data-need]");
    const dec = ev.target.closest(".dec");
    if (dec) {
      const ids = (dec.dataset.staff || "").split(",").filter(Boolean).map(Number);
      app.highlight(ids);
      if (dec.dataset.need) this.focusNeed(dec.dataset.need);
      else if (ids.length) app.select({ kind: "agent", id: ids[0] }, { center: true, tab: false });
      return;
    }
    if (need) this.focusNeed(need.dataset.need);
  }

  focusNeed(id) {
    const app = this.app;
    const n = (app.state.status?.staffing?.needs ?? []).find((x) => x.id === id);
    const map = app.state.map;
    if (!n || !map) return;
    const ref = String(n.ref ?? "");
    const foc = { until: performance.now() + 6000 };
    let at = null;
    if (ref.startsWith("challenge:")) {
      const c = this.challenges().find((x) => String(x.id) === ref.slice(10));
      if (c?.x != null) at = [c.x, c.y];
    } else if (map.gateById.has(ref)) {
      const g = map.gateById.get(ref);
      at = [g.x, g.y];
    } else if (map.zoneById.has(ref)) {
      foc.zone = ref;
      at = map.zoneById.get(ref).centroid;
    } else if (map.pathById.has(ref)) {
      const p = map.pathById.get(ref);
      foc.path = ref;
      at = [(p.ax + p.bx) / 2, (p.ay + p.by) / 2];
    }
    if (at && !foc.zone && !foc.path) foc.at = at;
    app.focus = foc;
    if (at) app.view.centerOn(at[0], at[1]);
    const staffIds = (app.state.status?.staffing?.staff ?? []).filter((s) => s.need_id === id).map((s) => s.id);
    app.highlight(staffIds);
    this.flashNeed = id;
    $$("#dispatch-body .need").forEach((el) => el.classList.toggle("flash", el.dataset.need === id));
  }
}

