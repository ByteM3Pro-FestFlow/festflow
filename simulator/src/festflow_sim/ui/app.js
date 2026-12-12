// FestFlow simulator control room: wiring of connection, state, map and panels.

import { decodeFrame, localTime, localDate, FLAG, STATE_LABELS } from "./protocol.js";
import { createState, reduce, applyFrame, watchData, targetOf, dataMatches } from "./store.js";
import { Connection } from "./net.js";
import { MapView, COLOR_MODES } from "./map.js";
import { Inspector } from "./inspector.js";
import { Panels } from "./panels.js";
import { $, $$, h, esc, fmt, toast, debounce, typing } from "./dom.js";

const SPEEDS = [1, 10, 30, 72, 180, 720];
const TOOL_LABEL = { select: "Selectare", wave: "Val", direct: "Dirijare", puppet: "Marionetă", staff: "Personal" };
const LAYER_LABEL = {
  dots: "Oameni (puncte)",
  reported: "Poziții raportate de telefon",
  density: "Densitate pe alei",
  heat: "Ocuparea zonelor",
  labels: "Etichete",
  queues: "Cozi la porți",
  route: "Traseul persoanei selectate",
  manual: "Marchează pe cei dirijați manual",
};

const app = {
  state: createState(),
  conn: null,
  view: null,
  inspector: null,
  panels: null,
  sel: null,
  selData: null,
  selError: null,
  selAgentIdx: -1,
  selAgentPos: null,
  highlightIdx: null,
  highlightIds: null,
  tool: "select",
  colorMode: "audience",
  layers: { dots: true, reported: false, density: true, heat: true, labels: true, queues: true, route: true, manual: true },
  interpolate: true,
  fps: 10,
  follow: false,
  puppetDrag: null,
  waves: [],
  tab: "inspect",
  backTab: null,
  fpsMeasured: 0,
  renderFps: 0,
  seriesAll: false,
  forms: {
    wave: { count: 300, ticket: 60, app: 35, dest: "", spread: 120, stay: "", label: "" },
    direct: { target: "agent", action: "goto_zone", zone: "" },
    puppet: { ticket: true, label: "" },
    staff: { mode: "add", role: "", count: 2 },
  },

  // ---------------------------------------------------------------- helpers

  localTime(t, sec = false) {
    const clock = this.state.hello?.clock;
    if (!clock) return t == null ? "—" : `${Math.round(t)} s`;
    return localTime(clock, t, sec);
  },
  stateLabel(s) {
    return STATE_LABELS[s] ?? "—";
  },
  staffRoleName(id) {
    return this.state.hello?.staff_roles?.find((r) => r.id === id)?.name ?? id ?? "";
  },
  zoneName(id) {
    return this.state.map?.zoneById.get(id)?.name ?? id;
  },
  lineupMarkers() {
    const m = (this.state.hello?.lineup ?? []).map((p) => ({ t: p.start_t, label: `${p.name} · ${this.zoneName(p.zone_id)}` }));
    const closing = this.state.hello?.clock?.closing_t;
    if (closing != null) m.push({ t: closing, label: "Închiderea: pleacă toți", kind: "closing" });
    return m;
  },

  /** Send a command; resolves to the reply or null (errors are toasted). */
  async command(obj, { quiet = false } = {}) {
    try {
      const r = await this.conn.request(obj);
      if (!quiet) this.reportOk(obj, r);
      return r;
    } catch (e) {
      if (!e.handled) toast(e.message, "error");
      return null;
    }
  },

  reportOk(obj, r) {
    const res = r?.result ?? {};
    if (obj.cmd === "wave" && res.wave_id != null) {
      this.waves.unshift({ id: res.wave_id, count: obj.count, label: obj.label || `Val #${res.wave_id}`, t: this.state.status?.t });
      toast(`Val #${res.wave_id}: ${fmt(obj.count)} oameni`, "ok");
      if (this.tool === "wave") renderToolPanel();
    } else if (obj.cmd === "direct" && res.affected != null) {
      toast(`${fmt(res.affected)} ${res.affected === 1 ? "persoană dirijată" : "persoane dirijate"}`, "ok");
    } else if (obj.cmd === "staff" && obj.action === "add") {
      toast(`Personal adăugat: ${fmt(obj.count ?? 1)} × ${this.staffRoleName(obj.role)}`, "ok");
    } else if (obj.cmd === "incident" && obj.kind !== "clear") {
      toast("Incident pornit", "ok");
    }
  },

  targetFor(sel, kind = sel?.kind) {
    if (!sel) return null;
    const d = this.selData;
    switch (kind) {
      case "agent": return sel.kind === "agent" ? { agents: [sel.id] } : null;
      case "group":
        if (sel.kind === "group") return { group: sel.id };
        if (sel.kind === "agent" && d?.group_id != null) return { group: d.group_id };
        return null;
      case "wave":
        if (sel.kind === "wave") return { wave: sel.id };
        if (sel.kind === "agent" && d?.wave_id != null) return { wave: d.wave_id };
        if (sel.kind === "group" && d?.wave_id != null) return { wave: d.wave_id };
        return null;
      case "region": return sel.kind === "region" ? { region: { x: sel.x, y: sel.y, r: sel.r } } : null;
      case "zone": return sel.kind === "zone" ? { zone: sel.id } : null;
      default: return null;
    }
  },

  direct(target, action, extra = {}) {
    if (!target) {
      toast("Nu am pe cine dirija: selectează întâi o țintă", "error");
      return null;
    }
    return this.command({ cmd: "direct", target, action, ...extra });
  },

  staffAdd(place) {
    const f = this.forms.staff;
    const role = f.role || this.state.hello?.staff_roles?.[0]?.id;
    if (!role) return toast("Nu există roluri de personal", "error");
    return this.command({ cmd: "staff", action: "add", role, count: Math.max(1, Math.round(+f.count || 1)), ...place });
  },

  // ---------------------------------------------------------------- selection

  select(sel, { center = false, tab = true } = {}) {
    if (sel && sel.kind === "zone" && !this.state.map?.zoneById.has(sel.id)) return;
    const prevTab = this.tab;
    this.sel = sel;
    this.selData = null;
    this.selError = null;
    this.selAgentIdx = -1;
    this.selAgentPos = null;
    this.highlightIds = null;
    this.highlightIdx = null;
    if (!sel || sel.kind !== "agent") this.setFollow(false);
    this.conn.send({ cmd: "watch", target: sel ? targetOf(sel) : null });
    if (sel) {
      const want = sel;
      this.conn.request({ cmd: "inspect", target: targetOf(sel) }).then(
        (r) => {
          if (this.sel !== want) return;
          this.setSelData(r.data);
        },
        (e) => {
          if (this.sel !== want) return;
          this.selError = e.message;
          this.inspector.render();
        },
      );
      if (tab && this.tab !== "inspect") {
        this.backTab = ["zones", "gates"].includes(prevTab) ? prevTab : null;
        setTab("inspect");
      }
      if (center) this.centerOnSelection();
      updateFrameDerived();
    }
    this.inspector.render();
    renderInspectorBack();
    if (this.tool === "direct" || this.tool === "staff") renderToolPanel();
    this.panels.renderZones();
    this.panels.renderGates();
  },

  setSelData(data) {
    if (!data || !dataMatches(this.sel, data)) return;
    const first = !this.selData;
    this.selData = data;
    this.selError = null;
    const ids = [];
    for (const k of ["members", "members_sample", "sample", "queue_sample", "staff_ids", "staff"]) {
      if (Array.isArray(data[k])) ids.push(...data[k]);
    }
    this.highlightIds = ids.length ? new Set(ids) : null;
    updateFrameDerived();
    this.inspector.render();
    if (first && (this.tool === "direct" || this.tool === "staff")) renderToolPanel();
  },

  centerOnSelection() {
    const sel = this.sel;
    const map = this.state.map;
    if (!sel || !map) return;
    let p = null;
    if (sel.kind === "zone") p = map.zoneById.get(sel.id)?.centroid;
    else if (sel.kind === "gate") {
      const g = map.gateById.get(sel.id);
      if (g) p = [g.x, g.y];
    } else if (sel.kind === "path") {
      const q = map.pathById.get(sel.id);
      if (q) p = [(q.ax + q.bx) / 2, (q.ay + q.by) / 2];
    } else if (sel.kind === "region") p = [sel.x, sel.y];
    else if (sel.kind === "agent") p = this.selAgentPos ?? this.selData?.pos;
    else if (sel.kind === "group") p = this.selData?.centroid;
    if (p) this.view.centerOn(p[0], p[1], sel.kind === "agent" ? 4 : null);
  },

  setFollow(v) {
    this.follow = !!v && this.sel?.kind === "agent";
  },

  useTool(name, opts = {}) {
    if (!TOOL_LABEL[name]) name = "select";
    if (name === "direct" && opts.target) this.forms.direct.target = opts.target;
    if (name === "staff" && opts.staffMode) this.forms.staff.mode = opts.staffMode;
    this.tool = name;
    document.body.dataset.tool = name;
    $$("#tool-buttons button").forEach((b) => b.classList.toggle("on", b.dataset.tool === name));
    $("#tool-active").textContent = TOOL_LABEL[name];
    $("#sec-tools").open = true;
    renderToolPanel();
  },

  directNeedsPoint() {
    return this.forms.direct.action === "goto_point";
  },

  requestSeries() {
    if (!this.conn.open || !this.state.hello) return;
    const msg = { cmd: "series" };
    if (!this.seriesAll) msg.keys = this.panels.seriesKeys();
    this.conn.request(msg).catch((e) => {
      if (!this.seriesAll && e.handled) this.seriesAll = true; // server refused the keys: ask for all next time
    });
  },

  // ---------------------------------------------------------------- map callbacks

  onMapClick(hit, ev) {
    const tool = this.tool;
    // places (gate / zone / point) ignore the dots drawn on top of them
    const site = tool === "select" ? hit : this.view.hitTest(...this.view.toScreen(hit.wx, hit.wy), { agents: false });
    const place = () => {
      if (site.kind === "gate") return { gate: site.id };
      if (site.kind === "zone") return { zone: site.id };
      if (site.inSite) return { at: [round1(hit.wx), round1(hit.wy)] };
      return null;
    };
    if (tool === "wave") {
      let where = null;
      if (site.kind === "gate") where = { gate: site.id };
      else if (site.inSite) where = { at: [round1(hit.wx), round1(hit.wy)] };
      if (!where) return toast("Click pe o poartă sau în interiorul perimetrului", "error");
      const f = this.forms.wave;
      const msg = { cmd: "wave", count: clampInt(f.count, 1, 5000), ticket_share: clamp01(+f.ticket / 100), app_share: clamp01(+f.app / 100), ...where };
      if (f.dest) msg.dest = f.dest;
      if (f.spread !== "" && f.spread != null) msg.spread_s = Math.max(0, +f.spread);
      if (f.stay !== "" && f.stay != null) msg.stay_min = Math.max(0, +f.stay);
      if (f.label) msg.label = f.label;
      return this.command(msg);
    }
    if (tool === "puppet") {
      if (hit.kind === "agent" && hit.flags & FLAG.PUPPET) return this.select({ kind: "agent", id: hit.id });
      if (!hit.inSite) return toast("Marioneta se pune în interiorul perimetrului", "error");
      const f = this.forms.puppet;
      const msg = { cmd: "puppet", action: "add", at: [round1(hit.wx), round1(hit.wy)], ticket: !!f.ticket };
      if (f.label) msg.label = f.label;
      return this.command(msg).then((r) => {
        if (r?.result?.id != null) {
          toast(`Marioneta #${r.result.id} adăugată. Trage de ea ca s-o muți.`, "ok");
          this.select({ kind: "agent", id: r.result.id }, { tab: false });
        }
      });
    }
    if (tool === "staff") {
      const p = place();
      if (this.forms.staff.mode === "dispatch") {
        const ids = this.selectedStaffIds();
        if (!ids.length) {
          if (hit.kind === "agent" && hit.flags & FLAG.STAFF) return this.select({ kind: "agent", id: hit.id });
          return toast("Selectează întâi un om din personal (click pe un punct cu inel violet)", "error");
        }
        if (!p) return toast("Click pe o poartă, o zonă sau în perimetru", "error");
        return this.command({ cmd: "staff", action: "dispatch", ids, ...p }).then((r) => r && toast(`Personal trimis (${ids.length})`, "ok"));
      }
      if (!p) return toast("Click pe o poartă, o zonă sau în perimetru", "error");
      return this.staffAdd(p);
    }
    if (tool === "direct") {
      const f = this.forms.direct;
      if (f.action === "goto_point") {
        if (!hit.inSite) return toast("Punctul trebuie să fie în perimetru", "error");
        return this.direct(directTarget(), "goto", { at: [round1(hit.wx), round1(hit.wy)] });
      }
      if (f.action === "goto_zone" && site.kind === "zone" && directTarget()) {
        f.zone = site.id;
        renderToolPanel();
        return this.direct(directTarget(), "goto", { zone: site.id });
      }
    }
    // select (and the fall-through of the other tools)
    if (hit.kind === "none") {
      if (ev?.shiftKey) return;
      return this.select(null);
    }
    this.select({ kind: hit.kind, id: hit.id });
  },

  onRightClick() {
    if (this.tool !== "select") this.useTool("select");
  },

  onRegion(x, y, r) {
    this.select({ kind: "region", x: round1(x), y: round1(y), r: round1(r) });
  },

  lastPuppetSend: 0,
  puppetTimer: null,
  onPuppetMove(id, at, final) {
    const send = () => {
      this.lastPuppetSend = performance.now();
      this.conn.send({ cmd: "puppet", action: "move", id, at: [round1(at[0]), round1(at[1])] });
    };
    clearTimeout(this.puppetTimer);
    const since = performance.now() - this.lastPuppetSend;
    if (final || since >= 66) send();
    else this.puppetTimer = setTimeout(send, 66 - since);
  },

  hoverAt: null,
  onHover(x, y) {
    this.hoverAt = x == null ? null : [x, y];
  },

  selectedStaffIds() {
    if (this.sel?.kind === "agent" && this.selData?.role === "staff") return [this.sel.id];
    return [];
  },

  onClassified() {
    legendDirty = true;
  },
};

function round1(v) {
  return Math.round(v * 10) / 10;
}
function clamp01(v) {
  return Math.max(0, Math.min(1, Number.isFinite(v) ? v : 0));
}
function clampInt(v, a, b) {
  v = Math.round(+v);
  if (!Number.isFinite(v)) v = a;
  return Math.max(a, Math.min(b, v));
}

// ==================================================================== connection

const wsUrl = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`;
let frameTimes = [];
let legendDirty = true;

app.conn = new Connection(wsUrl, {
  onJson(msg) {
    const kind = reduce(app.state, msg);
    switch (kind) {
      case "hello": onHello(); break;
      case "status": onStatus(); break;
      case "log": app.panels.renderLog(); break;
      case "settings": syncSettings(); break;
      case "series": if (app.tab === "charts") app.panels.renderCharts(); break;
      case "error":
        // inspect/series failures are shown where they belong (inspector, charts)
        if (msg._cmd !== "inspect" && msg._cmd !== "series") toast(msg.message || "Comanda nu a fost aplicată", "error");
        break;
      default: break;
    }
  },
  onBinary(buf) {
    let f;
    try {
      f = decodeFrame(buf);
    } catch (e) {
      console.warn(e.message);
      return;
    }
    const now = performance.now();
    applyFrame(app.state, f, now);
    frameTimes.push(now);
    while (frameTimes.length && now - frameTimes[0] > 2000) frameTimes.shift();
    app.fpsMeasured = frameTimes.length > 1 ? ((frameTimes.length - 1) * 1000) / (now - frameTimes[0]) : 0;
    updateFrameDerived();
  },
  onState(s, conn) {
    const el = $("#conn");
    const txt = $("#conn-text");
    el.className = `conn ${s === "open" ? "conn-ok" : s === "waiting" ? "conn-bad" : "conn-wait"}`;
    if (s === "open") txt.textContent = "Conectat";
    else if (s === "connecting") txt.textContent = "Se conectează…";
    else if (s === "idle") txt.textContent = "Deconectat";
    else if (s === "waiting") {
      const sec = Math.max(1, Math.round((conn.retryAt - Date.now()) / 1000));
      txt.textContent = `Deconectat · reîncerc în ${sec} s`;
    }
    $("#offline").classList.toggle("hidden", s === "open");
    $("#offline-text").textContent = s === "waiting" ? "Reîncerc automat…" : "Se conectează…";
  },
  onClose() {
    app.state.frame = null;
    app.state.prevFrame = null;
  },
});

/** Selected agent index/position and highlighted indices for the current frame. */
function updateFrameDerived() {
  const f = app.state.frame;
  if (!f) return;
  const sel = app.sel;
  app.selAgentIdx = -1;
  if (sel?.kind === "agent") {
    const ids = f.ids;
    for (let i = 0; i < f.n; i++) {
      if (ids[i] === sel.id) {
        app.selAgentIdx = i;
        app.selAgentPos = [f.pos[2 * i] / 10, f.pos[2 * i + 1] / 10];
        break;
      }
    }
  }
  if (app.highlightIds) {
    const out = [];
    const hs = app.highlightIds;
    for (let i = 0; i < f.n; i++) if (hs.has(f.ids[i])) out.push(i);
    app.highlightIdx = out;
  } else app.highlightIdx = null;
}

// ==================================================================== hello / status

function onHello() {
  const st = app.state;
  app.sel = null;
  app.selData = null;
  app.highlightIds = null;
  app.highlightIdx = null;
  app.follow = false;
  app.waves = [];
  app.seriesAll = false;
  app.forms.direct.zone = "";
  app.forms.wave.dest = st.map?.zoneById.has(app.forms.wave.dest) ? app.forms.wave.dest : "";
  app.forms.staff.role = st.hello?.staff_roles?.[0]?.id ?? "";
  app.view.setMap(st.map);
  app.panels.reset();
  app.inspector.render();
  buildSettings();
  buildIncidentForms();
  buildScenarioSelect();
  renderToolPanel();
  legendDirty = true;
  app.conn.send({ cmd: "subscribe", fps: app.fps, reported: app.layers.reported });
  app.requestSeries();
  renderTopbar();
  app.panels.renderTotals();
}

function onStatus() {
  const st = app.state.status;
  renderTopbar();
  app.panels.renderTotals();
  app.panels.renderIncidents();
  if (app.tab === "zones") app.panels.renderZones();
  if (app.tab === "gates") app.panels.renderGates();
  if (app.tab === "system") app.panels.renderSystem();
  const wd = watchData(st.watch);
  if (wd && app.sel) app.setSelData(wd);
  if (app.tool === "puppet") renderPuppetList();
}

// ==================================================================== top bar

function renderTopbar() {
  const st = app.state.status;
  const hello = app.state.hello;
  const t = st?.t;
  if (t != null && hello?.clock) {
    const full = localTime(hello.clock, t, true);
    $("#clock-hm").textContent = full.slice(0, 5);
    $("#clock-s").textContent = full.slice(5);
    $("#clock-date").textContent = localDate(hello.clock, t);
    const end = hello.clock.end_t;
    $("#clock-progress").style.width = end ? `${Math.max(0, Math.min(100, (t / end) * 100))}%` : "0";
  } else if (st?.clock?.local) {
    $("#clock-hm").textContent = st.clock.local;
    $("#clock-s").textContent = "";
  }
  const c = st?.clock ?? {};
  const running = !!c.running;
  const play = $("#btn-play");
  play.textContent = running ? "❚❚" : c.finished ? "■" : "▶ Pornește";
  play.classList.toggle("running", running);
  play.classList.toggle("paused", !running && !c.finished && !!st);
  play.title = c.finished ? "Seara s-a încheiat" : running ? "Oprește (spațiu)" : "Pornește (spațiu)";
  $$("#speeds button").forEach((b) => b.classList.toggle("on", Number(b.dataset.speed) === Number(c.speed)));
  $("#eff-speed").textContent = c.finished ? "gata" : running ? `×${fmt(c.effective_speed ?? c.speed, c.effective_speed < 10 ? 1 : 0)}` : "oprit";
  $("#eff-speed").title = `Viteza cerută ×${c.speed ?? "—"}, efectivă ×${c.effective_speed ?? "—"}`;
  $("#steps").classList.toggle("hidden-soft", running);
  const mode = st?.mode ?? "auto";
  $$("#mode-switch button").forEach((b) => b.classList.toggle("on", b.dataset.mode === mode));
  document.body.classList.toggle("manual", mode === "manual");
  $("#manual-banner").classList.toggle("hidden", mode !== "manual");

  const perf = (p) => (p ? `${esc(p.name)} <span class="dim">${app.localTime(p.start_t)}–${app.localTime(p.end_t)}</span>` : `<span class="dim">—</span>`);
  $("#now-playing").innerHTML = perf(st?.now_playing);
  $("#next-up").innerHTML = perf(st?.next_up);

  const badge = $("#consistency-badge");
  const cons = st?.consistency;
  const sysTab = $("#tab-system");
  if (!cons) {
    badge.className = "badge badge-wait";
    badge.textContent = "VERIFICĂRI —";
    sysTab.classList.remove("alert");
  } else if (cons.ok) {
    const warns = (cons.checks ?? []).filter((x) => !x.ok);
    badge.className = warns.length ? "badge badge-warn" : "badge badge-ok";
    badge.textContent = warns.length ? `⚠ CONSISTENT · ${warns.length} AVERTISMENT${warns.length > 1 ? "E" : ""}` : "✓ CONSISTENT";
    badge.title = (cons.checks ?? []).map((x) => `${x.ok ? "✓" : "⚠"} ${x.label}${x.ok ? "" : `: ${x.detail ?? ""}`}`).join("\n");
    sysTab.classList.remove("alert");
  } else {
    const fails = (cons.checks ?? []).filter((x) => !x.ok && x.severity !== "warn");
    badge.className = "badge badge-fail";
    badge.textContent = `✕ ${fails.length || ""} VERIFICĂRI PICATE`;
    badge.title = fails.map((x) => `✕ ${x.label}: ${x.detail ?? ""}`).join("\n");
    sysTab.classList.add("alert");
  }
}

function buildTopbar() {
  const sp = $("#speeds");
  for (const s of SPEEDS) {
    sp.append(h("button", { "data-speed": s, on: { click: () => app.command({ cmd: "clock", speed: s }, { quiet: true }) } }, `${s}×`));
  }
  $("#btn-play").addEventListener("click", togglePlay);
  $$("#steps button").forEach((b) => b.addEventListener("click", () => app.command({ cmd: "step", seconds: Number(b.dataset.step) }, { quiet: true })));
  $$("#mode-switch button").forEach((b) => b.addEventListener("click", () => {
    const m = b.dataset.mode;
    app.command({ cmd: "mode", mode: m }, { quiet: true }).then((r) => r && toast(m === "manual" ? "Mod manual: scenariul nu mai aduce oameni sau incidente" : "Mod auto: scenariul continuă", "ok"));
  }));
  $("#btn-restart").addEventListener("click", openRestart);
  $("#consistency-badge").addEventListener("click", () => setTab("system"));
}

function togglePlay() {
  const running = !!app.state.status?.clock?.running;
  app.command({ cmd: "clock", running: !running }, { quiet: true });
}

function changeSpeed(dir) {
  const cur = Number(app.state.status?.clock?.speed) || 1;
  let next;
  if (dir > 0) next = SPEEDS.find((s) => s > cur) ?? SPEEDS[SPEEDS.length - 1];
  else next = [...SPEEDS].reverse().find((s) => s < cur) ?? SPEEDS[0];
  app.command({ cmd: "clock", speed: next }, { quiet: true });
}

function buildScenarioSelect() {
  const sel = $("#scenario-select");
  const hello = app.state.hello;
  sel.innerHTML = "";
  for (const s of hello?.scenarios ?? []) sel.append(h("option", { value: s.id, title: s.description ?? "" }, s.name ?? s.id));
  if (hello?.scenario) sel.value = hello.scenario;
}

// ==================================================================== restart dialog

function openRestart() {
  const hello = app.state.hello;
  if (!hello) return toast("Nu sunt conectat la simulator", "error");
  const dlg = $("#restart-dialog");
  const scen = $("#restart-scenario");
  scen.innerHTML = "";
  for (const s of hello.scenarios ?? []) scen.append(h("option", { value: s.id }, s.name ?? s.id));
  scen.value = $("#scenario-select").value || hello.scenario || "";
  const desc = () => ($("#restart-desc").textContent = (hello.scenarios ?? []).find((s) => s.id === scen.value)?.description ?? "");
  scen.onchange = desc;
  desc();
  const box = $("#restart-settings");
  box.innerHTML = "";
  const values = {};
  const changed = new Set();
  const defs = app.state.settingsDefs.filter((s) => !s.live);
  if (!defs.length) box.append(h("div.note", null, "Scenariul nu are setări care se aplică doar la repornire."));
  else box.append(h("div.note", null, "Valorile sunt cele ale rulării de acum. Se trimit doar cele pe care le schimbi aici; restul vin din scenariul ales."));
  let group = null;
  for (const def of defs) {
    if (def.group !== group) {
      group = def.group;
      box.append(h("div.group-title", null, group ?? "Altele"));
    }
    values[def.key] = app.state.settings[def.key] ?? def.value;
    box.append(settingWidget(def, values[def.key], (v) => {
      values[def.key] = v;
      changed.add(def.key);
    }).el);
  }
  dlg.returnValue = "";
  dlg.onclose = () => {
    if (dlg.returnValue !== "ok") return;
    const settings = {};
    for (const k of changed) settings[k] = values[k];
    if ($("#restart-keep-live").checked) {
      // live values the user changed during this run (hello carries the run's starting values)
      for (const def of app.state.settingsDefs) {
        const v = app.state.settings[def.key];
        if (def.live && v !== undefined && v !== def.value) settings[def.key] = v;
      }
    }
    const msg = { cmd: "restart", settings };
    if (scen.value) msg.scenario = scen.value;
    app.command(msg, { quiet: true }).then((r) => r && toast("Rulare nouă pornită", "ok"));
  };
  dlg.showModal();
}

// ==================================================================== settings

const settingInputs = new Map();
const sendSetting = new Map();

/** A widget for one setting definition. onChange(value) gets typed values. */
function settingWidget(def, value, onChange) {
  const help = def.help ? h("div.help", null, def.help) : null;
  if (def.type === "bool") {
    const input = h("input", { type: "checkbox", checked: !!value });
    input.addEventListener("change", () => onChange(input.checked));
    const el = h("label.check", { title: def.help ?? "" }, input, def.label ?? def.key);
    return { el, set: (v) => (input.checked = !!v), input };
  }
  if (def.type === "select") {
    const input = h("select", null, ...(def.options ?? []).map((o) => h("option", { value: String(o.value) }, o.label ?? String(o.value))));
    input.value = String(value);
    input.addEventListener("change", () => {
      const opt = (def.options ?? []).find((o) => String(o.value) === input.value);
      onChange(opt ? opt.value : input.value);
    });
    const el = h("label.field", { title: def.help ?? "" }, def.label ?? def.key, input, help);
    return { el, set: (v) => (input.value = String(v)), input };
  }
  // number
  const step = def.step ?? "any";
  const digits = decimals(def.step);
  const range = def.min != null && def.max != null ? h("input", { type: "range", min: def.min, max: def.max, step }) : null;
  const num = h("input", { type: "number", min: def.min ?? "", max: def.max ?? "", step, style: range ? "width:76px" : "" });
  const set = (v) => {
    if (range && document.activeElement !== range) range.value = v;
    if (document.activeElement !== num) num.value = v == null ? "" : Number(v).toFixed(digits);
  };
  set(value);
  const emit = (v) => {
    if (!Number.isFinite(v)) return;
    if (def.min != null) v = Math.max(def.min, v);
    if (def.max != null) v = Math.min(def.max, v);
    onChange(v);
  };
  range?.addEventListener("input", () => {
    num.value = Number(range.value).toFixed(digits);
    emit(Number(range.value));
  });
  num.addEventListener("change", () => {
    if (range) range.value = num.value;
    emit(Number(num.value));
  });
  const el = h("label.field", { title: def.help ?? "" },
    h("span", null, def.label ?? def.key, def.unit ? h("span.dim", null, ` (${def.unit})`) : null),
    h("div.row", null, range, num),
    help,
  );
  return { el, set, input: num };
}

function decimals(step) {
  if (!step || step === "any") return 2;
  const s = String(step);
  return s.includes(".") ? s.split(".")[1].length : 0;
}

function buildSettings() {
  const box = $("#settings-live");
  box.innerHTML = "";
  settingInputs.clear();
  sendSetting.clear();
  const defs = app.state.settingsDefs;
  const live = defs.filter((d) => d.live);
  const groups = new Map();
  for (const d of live) {
    const g = d.group ?? "Altele";
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(d);
  }
  if (!live.length) box.append(h("div.note", null, "Nicio setare live."));
  for (const [g, list] of groups) {
    box.append(h("div.group-title", null, g));
    for (const def of list) {
      const send = debounce((v) => app.command({ cmd: "set", key: def.key, value: v }, { quiet: true }), 250);
      sendSetting.set(def.key, send);
      const w = settingWidget(def, app.state.settings[def.key] ?? def.value, (v) => {
        app.state.settings[def.key] = v;
        send(v);
      });
      settingInputs.set(def.key, w);
      box.append(w.el);
    }
  }
  const nonLive = defs.length - live.length;
  const note = $("#settings-note");
  note.innerHTML = "";
  if (nonLive) {
    note.append(`${nonLive} ${nonLive === 1 ? "setare se aplică" : "setări se aplică"} doar la repornire. `,
      h("button.btn.btn-sm", { on: { click: openRestart } }, "Configurează și repornește…"));
  }
}

function syncSettings() {
  for (const [k, w] of settingInputs) {
    if (k in app.state.settings && document.activeElement !== w.input) w.set(app.state.settings[k]);
  }
}

// ==================================================================== incidents

function buildIncidentForms() {
  const box = $("#incident-forms");
  box.innerHTML = "";
  const hello = app.state.hello;
  const map = app.state.map;
  const num = (value, min, max, step = 1) => h("input", { type: "number", value, min, max, step });
  const send = (msg) => app.command({ cmd: "incident", ...msg });

  const outMin = num(10, 1, 240);
  box.append(h("div.subform", null, h("h4", null, "Rețea căzută"),
    h("div.inline", null, "minute", outMin,
      h("button.btn.btn-sm", { on: { click: () => send({ kind: "network_outage", duration_s: Math.round(+outMin.value * 60) }) } }, "Pornește"))));

  const perf = h("select", { style: "flex:1;min-width:0" }, ...(hello?.lineup ?? []).map((p) => h("option", { value: p.performance_id }, `${app.localTime(p.start_t)} ${p.name}`)));
  const delMin = num(15, 1, 240);
  box.append(h("div.subform", null, h("h4", null, "Întârziere artist"),
    perf,
    h("div.inline", null, "minute", delMin,
      h("button.btn.btn-sm", { disabled: !(hello?.lineup ?? []).length, on: { click: () => send({ kind: "artist_delay", performance_id: perf.value, delay_s: Math.round(+delMin.value * 60) }) } }, "Întârzie"))));

  const zone = h("select", { style: "flex:1;min-width:0" }, ...(map?.zones ?? []).map((z) => h("option", { value: z.id }, z.name)));
  box.append(h("div.subform", null, h("h4", null, "Evacuare zonă"),
    h("div.inline", null, zone,
      h("button.btn.btn-sm.btn-danger", { on: { click: () => {
        if (confirm(`Evacuezi ${app.zoneName(zone.value)}?`)) send({ kind: "evacuate", zone_id: zone.value });
      } } }, "Evacuează"))));

  const arrMin = num(20, 1, 240);
  box.append(h("div.subform", null, h("h4", null, "Întârziere la sosire"),
    h("div.note", null, "Îi întârzie pe cei aflați încă pe drum."),
    h("div.inline", null, "minute", arrMin,
      h("button.btn.btn-sm", { on: { click: () => send({ kind: "arrival_delay", delay_s: Math.round(+arrMin.value * 60) }) } }, "Întârzie"))));
}

// ==================================================================== tools

function directTarget() {
  const kind = app.forms.direct.target;
  if (kind === "all") return { all: true };
  return app.targetFor(app.sel, kind);
}

function describeTarget(kind) {
  const sel = app.sel;
  const t = kind === "all" ? { all: true } : app.targetFor(sel, kind);
  if (!t) {
    return {
      agent: "selectează o persoană",
      group: "selectează o persoană sau un grup",
      wave: "selectează un val sau pe cineva dintr-un val",
      region: "Shift + trage pe hartă pentru o regiune",
      zone: "selectează o zonă",
    }[kind];
  }
  if (t.all) return "toți cei de pe hartă";
  if (t.agents) return `persoana #${t.agents[0]}`;
  if (t.group != null) return `grupul #${t.group}`;
  if (t.wave != null) return `valul #${t.wave}`;
  if (t.region) return `regiunea r ${Math.round(t.region.r)} m`;
  if (t.zone) return `cei din ${app.zoneName(t.zone)}`;
  return "";
}

function field(label, input, extra) {
  return h("label.field", null, label, input, extra);
}

function bindForm(input, obj, key, parse = (v) => v) {
  input.addEventListener(input.type === "checkbox" ? "change" : "input", () => {
    obj[key] = input.type === "checkbox" ? input.checked : parse(input.value);
  });
  return input;
}

function zoneOptions(includeNone, noneLabel = "— fără țintă —") {
  const opts = [];
  if (includeNone) opts.push(h("option", { value: "" }, noneLabel));
  for (const z of app.state.map?.zones ?? []) opts.push(h("option", { value: z.id }, z.name));
  return opts;
}

function renderToolPanel() {
  const box = $("#tool-panel");
  box.innerHTML = "";
  const tool = app.tool;
  const hint = $("#tool-hint");
  if (tool === "select") {
    hint.textContent = "";
    box.append(h("div.note", { html: "Click: inspectează un punct, o zonă, o poartă sau o alee.<br>Shift + trage: inspectează o regiune.<br>Trage: mută harta. Rotița: zoom. Click dreapta sau Esc: înapoi la Selectare." }));
    return;
  }
  if (tool === "wave") {
    const f = app.forms.wave;
    hint.textContent = "Val: click pe o poartă de intrare (vin prin coadă), într-o zonă (apar în zonă) sau pe promenadă (apar pe cea mai apropiată alee). Esc: Selectare.";
    const dest = bindForm(h("select", null, ...zoneOptions(true, "— își aleg singuri —")), f, "dest");
    dest.value = f.dest;
    box.append(h("div.form", null,
      h("div.row2", null,
        field("Oameni", bindForm(h("input", { type: "number", min: 1, max: 5000, step: 50, value: f.count }), f, "count", Number)),
        field("Întindere (s)", bindForm(h("input", { type: "number", min: 0, step: 30, value: f.spread }), f, "spread")),
      ),
      h("div.row2", null,
        field("Cu bilet (%)", bindForm(h("input", { type: "number", min: 0, max: 100, step: 5, value: f.ticket }), f, "ticket", Number)),
        field("Cu aplicație (%)", bindForm(h("input", { type: "number", min: 0, max: 100, step: 5, value: f.app }), f, "app", Number)),
      ),
      h("div.row2", null,
        field("Destinație", dest),
        field("Stau (min)", bindForm(h("input", { type: "number", min: 0, step: 10, value: f.stay, placeholder: "implicit" }), f, "stay")),
      ),
      field("Etichetă", bindForm(h("input", { type: "text", value: f.label, placeholder: "ex. Autocar din București" }), f, "label")),
    ));
    if (app.waves.length) {
      box.append(h("div.group-title", { style: "margin-top:8px" }, "Valuri adăugate"),
        h("div.chips", null, ...app.waves.slice(0, 20).map((w) => h("span.chip", { title: w.label, on: { click: () => app.select({ kind: "wave", id: w.id }) } }, `#${w.id} · ${fmt(w.count)}`))));
    }
    return;
  }
  if (tool === "direct") {
    const f = app.forms.direct;
    const target = bindForm(h("select", null,
      h("option", { value: "agent" }, "Persoana selectată"),
      h("option", { value: "group" }, "Grupul ei"),
      h("option", { value: "wave" }, "Valul selectat"),
      h("option", { value: "region" }, "Regiunea selectată"),
      h("option", { value: "zone" }, "Cei din zona selectată"),
      h("option", { value: "all" }, "Toți"),
    ), f, "target");
    target.value = f.target;
    const action = bindForm(h("select", null,
      h("option", { value: "goto_zone" }, "Mergi într-o zonă"),
      h("option", { value: "goto_point" }, "Mergi la punctul clicat"),
      h("option", { value: "leave" }, "Pleacă acasă"),
      h("option", { value: "release" }, "Eliberează (decid singuri)"),
    ), f, "action");
    action.value = f.action;
    const zone = bindForm(h("select", null, ...zoneOptions(false)), f, "zone");
    if (!f.zone) f.zone = app.state.map?.zones[0]?.id ?? "";
    zone.value = f.zone;
    const tdesc = describeTarget(f.target);
    const ok = !!(f.target === "all" || app.targetFor(app.sel, f.target));
    const go = h("button.btn.btn-accent", { disabled: !ok || f.action === "goto_point", on: { click: () => {
      const t = directTarget();
      if (f.action === "goto_zone") app.direct(t, "goto", { zone: f.zone });
      else if (f.action === "leave") app.direct(t, "leave");
      else if (f.action === "release") app.direct(t, "release");
    } } }, f.action === "goto_point" ? "Click pe hartă" : "Trimite");
    target.addEventListener("change", renderToolPanel);
    action.addEventListener("change", renderToolPanel);
    box.append(h("div.form", null,
      field("Pe cine", target, h("span", { class: ok ? "dim" : "warn" }, tdesc)),
      field("Ce fac", action),
      f.action === "goto_zone" ? field("Zona", zone) : null,
      go,
      h("div.note", null, "Dirijarea se aplică doar vizitatorilor; personalul se trimite din unealta Personal."),
    ));
    hint.textContent = f.action === "goto_point"
      ? `Dirijare: click în incintă ca să trimiți ${tdesc}.`
      : f.action === "goto_zone" ? "Dirijare: alege zona în formular sau click pe o zonă. Celelalte click-uri selectează." : "Dirijare: alege ținta și apasă Trimite.";
    return;
  }
  if (tool === "puppet") {
    const f = app.forms.puppet;
    hint.textContent = "Marionetă: click în incintă pentru una nouă; trage o marionetă (inel roz) ca s-o muți.";
    box.append(h("div.form", null,
      h("label.check", null, bindForm(h("input", { type: "checkbox", checked: f.ticket }), f, "ticket"), "Are bilet"),
      field("Etichetă", bindForm(h("input", { type: "text", value: f.label, placeholder: "ex. Telefonul lui Andrei" }), f, "label")),
      h("div.group-title", null, "Marionete pe hartă"),
      h("div.chips", { id: "puppet-list" }),
    ));
    renderPuppetList();
    return;
  }
  if (tool === "staff") {
    const f = app.forms.staff;
    const roles = app.state.hello?.staff_roles ?? [];
    if (!f.role && roles[0]) f.role = roles[0].id;
    const role = bindForm(h("select", null, ...roles.map((r) => h("option", { value: r.id }, r.name ?? r.id))), f, "role");
    role.value = f.role;
    const seg = h("div.seg", null,
      ...[["add", "Adaugă"], ["dispatch", "Trimite"]].map(([m, l]) => h("button", { class: f.mode === m ? "on" : "", on: { click: () => { f.mode = m; renderToolPanel(); } } }, l)));
    const ids = app.selectedStaffIds();
    box.append(h("div.form", null, seg,
      f.mode === "add"
        ? h("div.row2", null, field("Rol", role), field("Câți", bindForm(h("input", { type: "number", min: 1, max: 200, value: f.count }), f, "count", Number)))
        : h("div.note", null, ids.length ? `Trimiți persoana #${ids[0]} (${app.staffRoleName(app.selData?.staff_role)}). Click pe o poartă, o zonă sau un punct.` : "Selectează un om din personal (inel violet pe hartă), apoi click pe locul unde îl trimiți."),
    ));
    hint.textContent = f.mode === "add"
      ? "Personal: click pe o poartă, o zonă sau un punct din incintă ca să adaugi."
      : "Personal: click pe locul unde trimiți persoana selectată.";
  }
}

function renderPuppetList() {
  const box = document.getElementById("puppet-list");
  if (!box) return;
  const f = app.state.frame;
  const ids = [];
  if (f) for (let i = 0; i < f.n; i++) if (f.attrs[4 * i] & FLAG.PUPPET) ids.push(f.ids[i]);
  const key = ids.join(",");
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.innerHTML = "";
  if (!ids.length) box.append(h("span.dim", null, "niciuna"));
  for (const id of ids) box.append(h("span.chip", { on: { click: () => app.select({ kind: "agent", id }, { center: true }) } }, `#${id}`));
}

// ==================================================================== tabs, layers, legend

function setTab(name) {
  app.tab = name;
  $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  $$(".tab").forEach((t) => t.classList.toggle("on", t.dataset.tab === name));
  if (name === "zones") app.panels.renderZones();
  if (name === "gates") app.panels.renderGates();
  if (name === "system") app.panels.renderSystem();
  if (name === "log") app.panels.renderLog(true);
  if (name === "charts") {
    app.requestSeries();
    requestAnimationFrame(() => app.panels.renderCharts());
  }
  if (name === "inspect") app.inspector.render();
  if (name !== "inspect") app.backTab = null;
  renderInspectorBack();
}

function renderInspectorBack() {
  const head = document.querySelector("#inspector .insp-head");
  if (!head) return;
  head.querySelector(".back")?.remove();
  if (app.backTab && app.tab === "inspect") {
    const label = app.backTab === "zones" ? "‹ Zone" : "‹ Porți";
    head.prepend(h("button.btn.btn-sm.back", { on: { click: () => setTab(app.backTab) } }, label));
  }
}

function buildLayers() {
  const box = $("#layers");
  for (const [k, label] of Object.entries(LAYER_LABEL)) {
    const input = h("input", { type: "checkbox", checked: app.layers[k] });
    input.addEventListener("change", () => {
      app.layers[k] = input.checked;
      if (k === "reported") app.conn.send({ cmd: "subscribe", fps: app.fps, reported: input.checked });
    });
    box.append(h("label", null, input, label));
  }
  box.append(h("div.sep"));
  const interp = h("input", { type: "checkbox", checked: app.interpolate });
  interp.addEventListener("change", () => (app.interpolate = interp.checked));
  box.append(h("label", null, interp, "Mișcare lină între cadre"));
  const fps = h("select", null, ...[2, 5, 10, 20, 30].map((v) => h("option", { value: v }, `${v} cadre/s`)));
  fps.value = String(app.fps);
  fps.addEventListener("change", () => {
    app.fps = Number(fps.value);
    app.conn.send({ cmd: "subscribe", fps: app.fps, reported: app.layers.reported });
  });
  box.append(h("label", null, "Cadre de la server", fps));
  $("#btn-layers").addEventListener("click", (ev) => {
    ev.stopPropagation();
    box.classList.toggle("hidden");
  });
  document.addEventListener("click", (ev) => {
    if (!box.contains(ev.target) && ev.target !== $("#btn-layers")) box.classList.add("hidden");
  });

  const cm = $("#color-mode");
  for (const [k, v] of Object.entries(COLOR_MODES)) cm.append(h("option", { value: k }, v.label));
  cm.value = app.colorMode;
  cm.addEventListener("change", () => {
    app.colorMode = cm.value;
    app.view.invalidateClasses();
    legendDirty = true;
  });
}

let legendAt = 0;
function renderLegend(now) {
  if (!legendDirty || now - legendAt < 500) return;
  const C = app.view.classes;
  if (!C) return;
  legendDirty = false;
  legendAt = now;
  const rows = [`<div class="title">${esc(COLOR_MODES[app.colorMode]?.label ?? "")} · ${fmt(C.frame.n)} pe hartă</div>`];
  for (let c = C.pal.length - 1; c >= 0; c--) {
    const p = C.pal[c];
    const n = C.counts[c];
    if (!n && app.colorMode === "dest") continue;
    rows.push(`<span class="sw" style="background:${p.color}${n ? "" : ";opacity:.35"}"></span><span${n ? "" : ' class="dim"'}>${esc(p.label)}</span><span class="c">${fmt(n)}</span>`);
  }
  $("#legend").innerHTML = rows.join("");
}

let hoverAt = 0;
function renderHover(now) {
  if (now - hoverAt < 90) return;
  hoverAt = now;
  const el = $("#hover");
  const p = app.hoverAt;
  if (!p || !app.state.map) {
    el.textContent = "";
    return;
  }
  const hit = app.view.hitTest(p[0], p[1]);
  const parts = [`${fmt(hit.wx, 0)}, ${fmt(hit.wy, 0)} m`];
  const f = app.state.frame;
  if (hit.kind === "agent" && f) {
    const i = hit.index;
    const flags = f.attrs[4 * i];
    const role = flags & FLAG.PUPPET ? "marionetă" : flags & FLAG.STAFF ? "personal" : flags & FLAG.TICKET ? "bilet" : "promenadă";
    const z = f.attrs[4 * i + 2];
    const d = f.attrs[4 * i + 3];
    const zn = z === 255 ? "promenadă" : app.state.map.zoneByIndex.get(z)?.name ?? z;
    const dn = d === 255 ? "" : d === 254 ? " → ieșire" : d === 253 ? " → promenadă" : ` → ${app.state.map.zoneByIndex.get(d)?.name ?? d}`;
    parts.push(`#${hit.id} ${role} · ${STATE_LABELS[f.attrs[4 * i + 1]] ?? "?"} · ${zn}${dn}${flags & FLAG.MISMATCH ? " · telefon greșit" : ""}`);
  } else if (hit.kind === "zone") parts.push(app.zoneName(hit.id));
  else if (hit.kind === "gate") parts.push(app.state.map.gateById.get(hit.id)?.name ?? hit.id);
  else if (hit.kind === "path") parts.push(`alee ${hit.id}`);
  else parts.push(hit.inSite ? "promenadă" : "în afară");
  el.textContent = parts.join(" · ");
}

// ==================================================================== keyboard

function onKey(ev) {
  if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (ev.key === "Escape") {
    if ($("#restart-dialog").open) return;
    if (app.tool !== "select") app.useTool("select");
    else if (app.sel) app.select(null);
    ev.preventDefault();
    return;
  }
  if (typing(ev)) return;
  if (ev.key === " ") {
    ev.preventDefault();
    togglePlay();
  } else if (ev.key === "+" || ev.key === "=") changeSpeed(1);
  else if (ev.key === "-" || ev.key === "_") changeSpeed(-1);
  else if (ev.key === "f" || ev.key === "F") app.view.fit();
}

// ==================================================================== main loop

let lastFrameAt = 0;
let renderTimes = [];
let infoAt = 0;
function loop(now) {
  try {
    app.view.render(now);
    renderLegend(now);
    renderHover(now);
    renderTimes.push(now);
    while (renderTimes.length && now - renderTimes[0] > 1000) renderTimes.shift();
    app.renderFps = renderTimes.length;
    if (now - infoAt > 500) {
      infoAt = now;
      const f = app.state.frame;
      $("#frame-info").textContent = f ? `${fmt(f.n)} puncte · ${fmt(app.fpsMeasured, 1)} cadre/s · ${app.renderFps} fps` : "";
    }
  } catch (e) {
    if (now - lastFrameAt > 2000) console.error("render failed", e);
    lastFrameAt = now;
  }
  requestAnimationFrame(loop);
}

function init() {
  app.view = new MapView($("#map"), app);
  app.afterInspectorBuild = renderInspectorBack;
  app.inspector = new Inspector($("#inspector"), app);
  app.panels = new Panels(app);
  buildTopbar();
  buildLayers();
  $$("#tool-buttons button").forEach((b) => b.addEventListener("click", () => app.useTool(b.dataset.tool)));
  $$("#tabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
  $("#btn-fit").addEventListener("click", () => app.view.fit());
  $("#btn-zoom-in").addEventListener("click", () => app.view.zoomBy(1.4));
  $("#btn-zoom-out").addEventListener("click", () => app.view.zoomBy(1 / 1.4));
  $("#toggle-left").addEventListener("click", () => {
    document.body.classList.toggle("hide-left");
    $("#toggle-left").textContent = document.body.classList.contains("hide-left") ? "›" : "‹";
  });
  $("#toggle-right").addEventListener("click", () => {
    document.body.classList.toggle("hide-right");
    $("#toggle-right").textContent = document.body.classList.contains("hide-right") ? "‹" : "›";
    if (!document.body.classList.contains("hide-right") && app.tab === "charts") requestAnimationFrame(() => app.panels.renderCharts());
  });
  window.addEventListener("keydown", onKey);
  window.addEventListener("resize", () => {
    if (app.tab === "charts") app.panels.renderCharts();
  });
  setTab("inspect");
  app.useTool("select");
  app.conn.connect();
  setInterval(() => {
    if (app.conn.open) app.requestSeries();
  }, 5000);
  setInterval(() => {
    if (app.conn.state === "waiting") app.conn.h.onState("waiting", app.conn);
  }, 1000);
  requestAnimationFrame(loop);
  window.festflow = app; // for debugging from the console
}

init();
