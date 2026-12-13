// FestFlow simulator control room: wiring of connection, state, map and panels.

import { decodeFrame, localTime, localDate, FLAG, STATE_LABELS } from "./protocol.js";
import { createState, reduce, applyFrame, watchData, targetOf, dataMatches } from "./store.js";
import { Connection } from "./net.js";
import { MapView, COLOR_MODES, CHALLENGE_COLOR } from "./map.js";
import { Inspector } from "./inspector.js";
import { Panels } from "./panels.js";
import { StaffDirectory, StaffPanel, roleStyle, roleIcon, STAFF_STATE } from "./staff.js";
import { Dispatch, CHALLENGE_STATE } from "./dispatch.js";
import { AgentTab } from "./agent.js";
import { ContextMenu, Tooltip } from "./menu.js";
import { pref, setPref } from "./prefs.js";
import { PoiList, poiCategories, poiIcon, poiStyle, categoryLabel } from "./poi.js";
import { ROW as STAND, SensorsPanel, standAt } from "./sensors.js";
import { QueuePopup } from "./standqueue.js";
import { NEARLY_FULL, OVER_CAPACITY, T } from "./theme.js";
import { $, $$, h, esc, fmt, toast, debounce, typing } from "./dom.js";

const SPEEDS = [1, 10, 30, 72, 180, 720];
const TOOL_LABEL = { select: "Selectare", wave: "Val", direct: "Dirijare", puppet: "Marionetă", staff: "Personal" };
const LAYER_LABEL = {
  dots: "Oameni (puncte)",
  reported: "Poziții raportate de telefon",
  density: "Densitate pe alei",
  heat: "Ocuparea zonelor",
  pois: "Puncte de interes",
  labels: "Etichete",
  queues: "Cozi la porți și la standuri",
  route: "Traseul persoanei selectate",
  manual: "Marchează pe cei dirijați manual",
};

const DEFAULT_LAYERS = { dots: true, reported: false, density: true, heat: true, pois: true, labels: true, queues: true, route: true, manual: true };
const TABS = ["inspect", "staff", "dispatch", "agent", "zones", "gates", "sensors", "charts", "log", "system"];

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
  colorMode: COLOR_MODES[pref("colorMode")] ? pref("colorMode") : "audience",
  layers: { ...DEFAULT_LAYERS, ...pref("layers", {}) },
  interpolate: pref("interpolate", true),
  fps: pref("fps", 10),
  dotScale: Number(pref("dotScale", 1)) || 1,
  emphStaff: !!pref("emphStaff", false),
  staffSel: new Set(), // staff ticked in the Personal tab (multi-dispatch)
  poiHidden: new Set(pref("poiHidden", [])), // point-of-interest categories switched off
  poiList: null,
  staff: null,
  staffPanel: null,
  dispatch: null,
  menu: null,
  tip: null,
  pick: null, // {kind, label, onPick(place, hit), onCancel?}: the next map click picks a place
  hover: null, // last hit under the mouse
  focus: null, // {at?, zone?, path?, until}: pulsing highlight from the Dispecer tab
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
    if (this.viewOnly) {
      // the controls are hidden; this catches whatever was missed, before the server refuses it
      toast(VIEW_ONLY_TEXT, "error");
      return null;
    }
    try {
      const r = await this.conn.request(obj);
      if (!quiet) this.reportOk(obj, r);
      return r;
    } catch (e) {
      if (!e.handled) toast(e.message, "error");
      return null;
    }
  },

  /** Ask for an activation notification on a real phone. The answer comes in the log,
   *  once the API was asked; for a while after the press it is shown as a toast too. */
  notifyUntil: 0,
  notifyPhone(id) {
    return this.command({ cmd: "puppet", action: "notify", id }, { quiet: true }).then((r) => {
      if (r) this.notifyUntil = performance.now() + 20000;
      return r;
    });
  },
  toastNotifications(entries) {
    if (performance.now() > this.notifyUntil) return;
    for (const e of entries ?? []) if (e?.kind === "notify") toast(e.text, e.level === "error" ? "error" : "ok");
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
      if (tab && this.tab !== "inspect" && !(this.tab === "staff" && sel.kind === "agent")) {
        this.backTab = ["zones", "gates"].includes(prevTab) ? prevTab : null;
        setTab("inspect");
      }
      if (center) this.centerOnSelection();
      updateFrameDerived();
    }
    this.inspector.render();
    this.queuePopup?.sync();
    renderInspectorBack();
    if (this.tool === "direct" || this.tool === "staff") renderToolPanel();
    this.panels.renderZones();
    this.panels.renderGates();
    if (this.tab === "staff") this.staffPanel.render(true);
  },

  selectPoi(id, { center = false, tab = true } = {}) {
    const p = this.state.map?.poiById.get(id);
    if (!p) return;
    // a stand with a queue sensor: its line opens over the map, and the Senzori tab stays
    const stand = standAt(this, id);
    if (stand && this.sensorsPanel) this.sensorsPanel.selected = stand.sensor.id;
    this.select({ kind: "poi", id: p.id, x: p.x, y: p.y, r: 15 }, { center, tab: tab && !(stand && this.tab === "sensors") });
    if (stand && this.tab === "sensors") this.sensorsPanel.render();
    this.poiList?.renderList();
  },

  poiZoneName(p) {
    const map = this.state.map;
    if (!p?.zone_id || p.zone_id === map?.perimeterId) return "promenadă";
    return map?.zoneById.get(p.zone_id)?.name ?? p.zone_id;
  },

  /** A wave with the Val tool's settings at a place. */
  waveAt(where) {
    const f = this.forms.wave;
    const msg = { cmd: "wave", count: clampInt(f.count, 1, 5000), ticket_share: clamp01(+f.ticket / 100), app_share: clamp01(+f.app / 100), ...where };
    if (f.dest) msg.dest = f.dest;
    if (f.spread !== "" && f.spread != null) msg.spread_s = Math.max(0, +f.spread);
    return this.command(msg);
  },

  setPoiHidden(cat, hidden) {
    if (hidden) this.poiHidden.add(cat);
    else this.poiHidden.delete(cat);
    setPref("poiHidden", [...this.poiHidden]);
    renderPoiFilters();
    legendDirty = true;
  },

  /** Ring these agents on the map without changing the selection. */
  highlight(ids) {
    this.highlightIds = ids && ids.length ? new Set(ids) : null;
    updateFrameDerived();
  },

  setTab(name) {
    setTab(name);
  },

  // ---------------------------------------------------------------- picking a place on the map

  startPick(p) {
    this.cancelPick(true);
    this.pick = p;
    document.body.classList.add("picking");
    renderHint();
  },

  cancelPick(silent = false) {
    const p = this.pick;
    if (!p) return;
    this.pick = null;
    document.body.classList.remove("picking");
    if (!silent) p.onCancel?.();
    renderHint();
    if (this.tab === "staff") this.staffPanel.render(true);
  },

  /** {gate}|{zone}|{at} for a map hit, ignoring the people drawn on top. */
  placeAt(hit) {
    const poi = hit.kind === "poi" ? this.state.map?.poiById.get(hit.id) : null;
    if (poi) return { at: [poi.x, poi.y] };
    const site = this.view.hitTest(...this.view.toScreen(hit.wx, hit.wy), { agents: false });
    if (site.kind === "gate") return { gate: site.id };
    if (site.kind === "zone") return { zone: site.id };
    if (site.inSite) return { at: [round1(hit.wx), round1(hit.wy)] };
    return null;
  },

  placeName(place) {
    const map = this.state.map;
    if (!place) return "";
    if (place.gate) return map?.gateById.get(place.gate)?.name ?? place.gate;
    if (place.zone) return map?.zoneById.get(place.zone)?.name ?? place.zone;
    const poi = place.at && map?.pois.find((p) => p.x === place.at[0] && p.y === place.at[1]);
    return poi ? poi.name : "punctul ales";
  },

  // ---------------------------------------------------------------- staff actions

  /** Pick a place on the map and send these staff members there. */
  startStaffDispatch(ids) {
    ids = ids.filter((id) => id != null);
    if (!ids.length) return toast("Selectează întâi oameni din personal", "error");
    this.startPick({
      kind: "staff-dispatch",
      label: `Trimite ${ids.length === 1 ? this.staffLabel(ids[0]) : `${ids.length} oameni din personal`}: click pe o poartă, o zonă sau un punct din incintă`,
      onPick: (place) => this.staffDispatch(ids, place),
    });
    if (this.tab === "staff") this.staffPanel.render(true);
  },

  staffDispatch(ids, place) {
    return this.command({ cmd: "staff", action: "dispatch", ids, ...place }, { quiet: true }).then((r) => {
      if (r) {
        toast(`${ids.length === 1 ? this.staffLabel(ids[0]) : `${ids.length} oameni`} → ${this.placeName(place)}`, "ok");
        // without status.staffing the list and the lines come from inspect: refresh them now
        if (!this.staff.fromEngine) setTimeout(() => ids.forEach((id) => this.staff.ask(id)), 250);
      }
      return r;
    });
  },

  staffRelease(ids) {
    if (!ids.length) return;
    return this.command({ cmd: "staff", action: "release", ids }, { quiet: true }).then((r) => r && toast(`Eliberați: ${ids.length}. Dispecerul îi poate muta.`, "ok"));
  },

  staffLabel(id) {
    return this.staff?.byId.get(id)?.label ?? `#${id}`;
  },

  toggleDispatcher() {
    const cur = !!this.state.settings?.dispatcher;
    return this.command({ cmd: "set", key: "dispatcher", value: !cur }, { quiet: true }).then((r) => {
      if (r) {
        this.state.settings.dispatcher = !cur;
        toast(!cur ? "Dispecerul automat a pornit" : "Dispecerul automat s-a oprit", "ok");
        renderDispatcherToggle();
      }
    });
  },

  setSelData(data) {
    if (!data || !dataMatches(this.sel, data)) return;
    const first = !this.selData;
    this.selData = data;
    this.selError = null;
    this.staff?.learn(data);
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
    else if (sel.kind === "poi") p = [sel.x, sel.y];
    if (p) this.view.centerOn(p[0], p[1], sel.kind === "agent" ? 4 : sel.kind === "poi" ? 3.5 : null);
  },

  setFollow(v) {
    this.follow = !!v && this.sel?.kind === "agent";
  },

  useTool(name, opts = {}) {
    if (!TOOL_LABEL[name] || this.viewOnly || MAP_ONLY) name = "select";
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
    if (this.pick) {
      const place = this.placeAt(hit);
      if (!place) return toast("Click pe o poartă, o zonă sau în interiorul perimetrului", "error");
      const p = this.pick;
      this.pick = null;
      document.body.classList.remove("picking");
      renderHint();
      p.onPick(place, hit);
      if (this.tab === "staff") this.staffPanel.render(true);
      return;
    }
    if (hit.kind === "challenge") return this.dispatch.focusChallenge(hit.id);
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
    if (hit.kind === "poi") return this.selectPoi(hit.id);
    if (hit.kind === "poicluster") {
      // a count badge: zoom in on it until its points separate
      const [wx, wy] = this.view.toWorld(hit.sx, hit.sy);
      this.view.centerOn(wx, wy);
      this.view.cam.s = Math.max(this.view.cam.s * 1.8, 3.2);
      return;
    }
    // select (and the fall-through of the other tools)
    if (hit.kind === "none") {
      if (ev?.shiftKey) return;
      return this.select(null);
    }
    this.select({ kind: hit.kind, id: hit.id });
  },

  onRightClick(hit, ev, x, y) {
    if (this.viewOnly || MAP_ONLY) return; // the menu holds only actions
    if (this.pick) return this.cancelPick();
    openContextMenu(hit, x, y);
  },

  onMapInteract() {
    this.menu?.hide();
  },

  onRegion(x, y, r) {
    this.select({ kind: "region", x: round1(x), y: round1(y), r: round1(r) });
  },

  lastPuppetSend: 0,
  puppetTimer: null,
  onPuppetMove(id, at, final) {
    if (this.viewOnly) return;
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
    if (this.staffSel.size) return [...this.staffSel];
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

// ?doar-harta=1: only the map, its people and the legend, for an <iframe> in the site's pages.
const MAP_ONLY = ["1", "", "da", "true"].includes(new URLSearchParams(location.search).get("doar-harta") ?? "0");
// In a narrow embed the open legend would cover the map: it starts closed, one tap opens it.
const LEGEND_OPEN = !(MAP_ONLY && window.innerWidth < 600);
const VIEW_ONLY_TEXT = "Doar vizualizare. Introdu PIN-ul operatorului pentru control.";

// Relativ la pagină, ca să meargă și când camera de control este servită sub o cale, ca /simulare/.
const wsBase = location.pathname.replace(/[^/]*$/, "");
const wsUrl = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${wsBase}ws`;
let frameTimes = [];
let legendDirty = true;

app.conn = new Connection(wsUrl, {
  onJson(msg) {
    const kind = reduce(app.state, msg);
    switch (kind) {
      case "hello": onHello(); break;
      case "status": onStatus(); break;
      case "log": app.panels.renderLog(); app.toastNotifications(msg.entries); break;
      case "settings": syncSettings(); renderDispatcherToggle(); break;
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

/** Without the operator's PIN the server refuses every change: hide what would be refused. */
function applyAccess() {
  const hello = app.state.hello;
  app.viewOnly = !!hello?.view_only;
  document.body.classList.toggle("view-only", app.viewOnly);
  $("#view-only").classList.toggle("hidden", !app.viewOnly);
  $("#btn-leave-control").classList.toggle("hidden", !hello?.pin_control);
  if (app.viewOnly && app.tool !== "select") app.useTool("select");
}

function leaveControl() {
  document.cookie = `festflow_pin=; Path=${wsBase}; SameSite=Strict; Max-Age=0`;
  location.reload();
}

function onHello() {
  const st = app.state;
  applyAccess();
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
  app.staffSel.clear();
  app.cancelPick(true);
  app.menu.hide();
  app.focus = null;
  app.staff.reset();
  app.view.setMap(st.map);
  app.panels.reset();
  app.inspector.render();
  app.dispatch.onHello();
  if (app.tab === "agent") app.agentTab.render();
  app.poiList.render();
  renderPoiFilters();
  renderDispatcherToggle();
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
  if (app.tab === "sensors") app.sensorsPanel.render();
  else if ($("#sensors-count") && st.sensors) $("#sensors-count").textContent = fmt(st.sensors.sensors);
  app.queuePopup?.sync();
  if (app.tab === "system") app.panels.renderSystem();
  const wd = watchData(st.watch);
  if (wd && app.sel) app.setSelData(wd);
  if (app.tool === "puppet") renderPuppetList();
  app.staff.update();
  const nStaff = app.staff.rows.length;
  $("#staff-count").textContent = nStaff ? String(nStaff) : "";
  if (app.tab === "staff") app.staffPanel.render();
  app.dispatch.onStatus();
  if (app.tab === "agent") app.agentTab.render();
  renderDispatcherToggle();
  if (app.state.status?.staffing || app.state.status?.challenges) legendDirty = true;
}

function renderDispatcherToggle() {
  const btn = $("#dispatcher-toggle");
  const has = app.state.settingsDefs.some((d) => d.key === "dispatcher");
  btn.classList.toggle("hidden", !has);
  if (!has) return;
  const on = !!app.state.settings?.dispatcher;
  btn.classList.toggle("on", on);
  $("#dispatcher-state").textContent = on ? "PORNIT" : "OPRIT";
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
    $("#map-clock").textContent = full.slice(0, 5);
  } else if (st?.clock?.local) {
    $("#clock-hm").textContent = st.clock.local;
    $("#clock-s").textContent = "";
    $("#map-clock").textContent = st.clock.local;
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
  $("#dispatcher-toggle").addEventListener("click", () => app.toggleDispatcher());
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

function renderHint() {
  const el = $("#tool-hint");
  if (app.pick) {
    el.innerHTML = `<b>${esc(app.pick.label)}</b> <span class="k">Esc: anulează</span>`;
    el.className = "tool-hint pick";
    return;
  }
  el.className = `tool-hint ${app.tool === "select" ? "" : "tool"}`;
  el.innerHTML = app.toolHint ? `${app.tool === "select" ? "" : `<b>${esc(TOOL_LABEL[app.tool])}:</b> `}${esc(app.toolHint)}${app.tool === "select" ? "" : ` <span class="k">Esc: înapoi la Selectare</span>`}` : "";
}

function renderToolPanel() {
  renderToolPanelInner();
  renderHint();
}

function renderToolPanelInner() {
  const box = $("#tool-panel");
  box.innerHTML = "";
  const tool = app.tool;
  if (tool === "select") {
    app.toolHint = ""; // the tooltip says what a click does; the map stays clear
    box.append(h("div.note", { html: "Click pe un om, o zonă, o poartă sau o alee: detalii.<br><b>Click dreapta</b>: acțiunile posibile acolo.<br>Shift + trage: o regiune. Trage: mută harta." }));
    return;
  }
  if (tool === "wave") {
    const f = app.forms.wave;
    app.toolHint = "click pe o poartă de intrare (vin prin coadă), într-o zonă (apar în zonă) sau pe promenadă (apar pe cea mai apropiată alee).";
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
    app.toolHint = f.action === "goto_point"
      ? `click în incintă ca să trimiți ${tdesc}.`
      : f.action === "goto_zone" ? "alege zona în formular sau click pe o zonă. Celelalte click-uri selectează." : "alege ținta și apasă Trimite.";
    return;
  }
  if (tool === "puppet") {
    const f = app.forms.puppet;
    app.toolHint = "click în incintă pentru una nouă; trage o marionetă (inel roz) ca s-o muți.";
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
        : h("div.note", { html: ids.length ? `Trimiți <b>${ids.length === 1 ? esc(app.staffLabel(ids[0])) : `${ids.length} oameni`}</b>. Click pe o poartă, o zonă sau un punct.` : "Bifează oameni în fila <b>Personal</b> sau click pe un om din personal (pătrat, romb, cruce), apoi click pe locul unde îl trimiți." }),
    ));
    app.toolHint = f.mode === "add"
      ? `click pe o poartă, o zonă sau un punct din incintă ca să adaugi ${Math.max(1, Math.round(+f.count || 1))} × ${app.staffRoleName(f.role)}.`
      : ids.length ? `click pe locul unde trimiți ${ids.length === 1 ? app.staffLabel(ids[0]) : `cei ${ids.length} selectați`}.` : "click pe un om din personal ca să-l selectezi.";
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
  if (!TABS.includes(name)) name = "inspect";
  if (name === "dispatch" && $("#tab-dispatch").classList.contains("hidden")) name = "staff";
  app.tab = name;
  setPref("tab", name);
  $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  $$(".tab").forEach((t) => t.classList.toggle("on", t.dataset.tab === name));
  if (name === "zones") app.panels.renderZones();
  if (name === "gates") app.panels.renderGates();
  if (name === "sensors") app.sensorsPanel.render();
  if (name === "system") app.panels.renderSystem();
  if (name === "log") app.panels.renderLog(true);
  if (name === "staff") {
    app.staff.update();
    app.staffPanel.render(true);
  }
  if (name === "dispatch") app.dispatch.renderTab();
  if (name === "agent") app.agentTab.render();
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
  const saveLayers = () => setPref("layers", app.layers);
  for (const [k, label] of Object.entries(LAYER_LABEL)) {
    const input = h("input", { type: "checkbox", checked: app.layers[k] });
    input.addEventListener("change", () => {
      app.layers[k] = input.checked;
      saveLayers();
      legendDirty = true;
      if (k === "reported") app.conn.send({ cmd: "subscribe", fps: app.fps, reported: input.checked });
    });
    box.append(h("label", null, input, label));
  }
  box.append(h("div.sep"));
  const interp = h("input", { type: "checkbox", checked: app.interpolate });
  interp.addEventListener("change", () => {
    app.interpolate = interp.checked;
    setPref("interpolate", app.interpolate);
  });
  box.append(h("label", null, interp, "Mișcare lină între cadre"));
  const fps = h("select", null, ...[2, 5, 10, 20, 30].map((v) => h("option", { value: v }, `${v} cadre/s`)));
  fps.value = String(app.fps);
  fps.addEventListener("change", () => {
    app.fps = Number(fps.value);
    setPref("fps", app.fps);
    app.conn.send({ cmd: "subscribe", fps: app.fps, reported: app.layers.reported });
  });
  box.append(h("label", null, "Cadre de la server", fps));
  box.append(h("div.sep"), h("div", { id: "poi-filters" }));
  box.append(h("div.sep"), h("button.btn.btn-sm", { on: { click: resetPrefs } }, "Revino la setările implicite ale paginii"));
  box.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-poi-cat]");
    if (b) app.setPoiHidden(b.dataset.poiCat, !app.poiHidden.has(b.dataset.poiCat));
  });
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
    setPref("colorMode", app.colorMode);
    app.view.invalidateClasses();
    legendDirty = true;
  });

  const ds = $("#dot-size");
  ds.value = String(app.dotScale);
  ds.addEventListener("input", () => {
    app.dotScale = Number(ds.value) || 1;
    setPref("dotScale", app.dotScale);
  });
  $("#btn-emph").addEventListener("click", () => setEmph(!app.emphStaff));
  setEmph(app.emphStaff);
}

/** Category chips in the Straturi popup. */
function renderPoiFilters() {
  const box = document.getElementById("poi-filters");
  if (!box) return;
  const cats = poiCategories(app.state.map);
  box.innerHTML = cats.length
    ? `<div class="lbl">Puncte de interes pe categorii</div><div class="chips">${cats.map((c) => `<button class="chip ${app.poiHidden.has(c.id) ? "" : "on"}" data-poi-cat="${esc(c.id)}">${poiIcon(c.id, 14)} ${esc(c.label)} <b>${fmt(c.count)}</b></button>`).join("")}</div>`
    : "";
}

function setEmph(v) {
  app.emphStaff = !!v;
  setPref("emphStaff", app.emphStaff);
  $("#btn-emph").classList.toggle("on", app.emphStaff);
}

function resetPrefs() {
  try {
    localStorage.removeItem("festflow-sim-ui");
  } catch {
    /* ignore */
  }
  location.reload();
}

// ==================================================================== legend

let legendAt = 0;
function renderLegend(now) {
  if (!legendDirty || now - legendAt < 500) return;
  const C = app.view.classes;
  legendDirty = false;
  legendAt = now;
  const el = $("#legend");
  const open = pref("legendOpen", LEGEND_OPEN);
  const n = C?.frame.n ?? app.state.frame?.n ?? 0;
  const rows = [`<button class="lg-title" data-act="toggle" title="Arată / ascunde legenda">${open ? "▾" : "▸"} Culoare: <b>${esc(COLOR_MODES[app.colorMode]?.label ?? "")}</b> · ${fmt(n)} pe hartă</button>`];
  if (open) {
    if (C && app.layers.dots) {
      const chips = [];
      for (let c = C.pal.length - 1; c >= 0; c--) {
        const p = C.pal[c];
        const cnt = C.counts[c];
        if (app.colorMode === "audience" && (p.label === "Personal" || p.label === "Marionetă")) continue;
        if (!cnt && app.colorMode === "dest") continue;
        chips.push(`<span${cnt ? "" : ' style="opacity:.5"'}><i class="dot" style="background:${p.color}"></i>${esc(p.label)} <b>${fmt(cnt)}</b></span>`);
      }
      rows.push(`<div class="lg-inline">${chips.join("")}</div>`);
    }
    const roles = app.state.hello?.staff_roles ?? [];
    if (roles.length) {
      const counts = new Map();
      for (const r of app.staff.rows) counts.set(r.role, (counts.get(r.role) ?? 0) + 1);
      rows.push(`<div class="lg-sep">Personal: forma arată rolul</div><div class="lg-inline">${roles.map((r) => `<span>${roleIcon(r.id, 16)}${esc(r.name ?? r.id)} <b>${fmt(counts.get(r.id) ?? 0)}</b></span>`).join("")}</div>`);
    }
    const cats = poiCategories(app.state.map);
    if (cats.length && app.layers.pois) {
      rows.push(`<div class="lg-sep" title="Click pe o categorie: o arăți sau o ascunzi">Puncte de interes</div><div class="lg-inline poi-chips">${cats.map((c) => `<button class="lg-poi ${app.poiHidden.has(c.id) ? "off" : ""}" data-poi-cat="${esc(c.id)}" title="${esc(c.label)}: ${fmt(c.count)}">${poiIcon(c.id, 16)}${esc(c.label)} <b>${fmt(c.count)}</b></button>`).join("")}</div>`);
    }
    const bits = [];
    if (app.layers.heat) bits.push(`<span><i class="sq load-low"></i>zonă &lt;${NEARLY_FULL * 100}%</span><span><i class="sq load-high"></i>${NEARLY_FULL * 100}–${OVER_CAPACITY * 100}%</span><span><i class="sq load-full"></i>&gt;${OVER_CAPACITY * 100}%</span>`);
    bits.push(`<span><i class="gate"></i>poartă: nr. = coadă</span>`);
    if (app.layers.queues && app.layers.pois && app.state.status?.sensors) bits.push(`<span><i class="qb"></i>stand: oameni la coadă</span><span><i class="qb warn"></i>peste 5 min</span><span><i class="qb bad"></i>peste 10 min</span>`);
    if (app.layers.density) bits.push(`<span><i class="ln"></i>alee aglomerată</span>`);
    rows.push(`<div class="lg-inline small">${bits.join("")}</div>`);
  }
  el.innerHTML = rows.join("");
  el.classList.toggle("closed", !open);
}

// ==================================================================== hover: tooltip and cursor

let hoverAt = 0;
function renderHover(now) {
  const view = app.view;
  const p = app.hoverAt;
  if (!p || !app.state.map || view.drag || app.menu.open) {
    app.tip.hide();
    if (!p) app.hover = null;
    return;
  }
  if (now - hoverAt < 80) return;
  hoverAt = now;
  const hit = view.hitTest(p[0], p[1]);
  app.hover = hit.kind === "none" ? null : hit;
  const placing = app.pick || ["wave", "puppet", "staff"].includes(app.tool) || (app.tool === "direct" && app.directNeedsPoint());
  view.canvas.style.cursor = placing ? "crosshair" : hit.kind !== "none" ? "pointer" : "grab";
  const tip = describeHit(hit);
  if (!tip) return app.tip.hide();
  if (placing && hit.kind === "none") return app.tip.hide();
  app.tip.show(p[0], p[1], tip.title, tip.lines, tip.accent);
}

function describeHit(hit) {
  const st = app.state.status;
  const map = app.state.map;
  const f = app.state.frame;
  if (hit.kind === "agent" && f) {
    const i = app.view.indexOf(hit.id, hit.index);
    if (i < 0) return null;
    const flags = f.attrs[4 * i];
    const z = f.attrs[4 * i + 2];
    const d = f.attrs[4 * i + 3];
    const zn = z === 255 ? "pe promenadă" : `în ${map.zoneByIndex.get(z)?.name ?? z}`;
    const dn = d === 255 ? "" : d === 254 ? " → spre ieșire" : d === 253 ? " → pe promenadă" : ` → spre ${map.zoneByIndex.get(d)?.name ?? d}`;
    if (flags & FLAG.STAFF) {
      const row = app.staff.byId.get(hit.id);
      const role = row?.role ?? app.staff.role(hit.id);
      const st2 = row?.state ? STAFF_STATE[row.state] ?? row.state : "";
      return {
        title: `${row?.label ?? `#${hit.id}`} · ${app.staffRoleName(role) || "personal"}`,
        lines: [
          [st2, row?.post ? app.staff.postText(row.post) : "", row?.pinned ? "fixat de mână" : ""].filter(Boolean).join(" · ") || `${STATE_LABELS[f.attrs[4 * i + 1]] ?? ""} ${zn}`,
          row?.task || "",
          app.tool === "select" ? "Click: detalii · Click dreapta: trimite" : "",
        ],
        accent: roleStyle(role).color,
      };
    }
    if (flags & FLAG.PUPPET && flags & FLAG.AUTO) return { title: `Telefon real #${hit.id} · merge singur`, lines: [`${STATE_LABELS[f.attrs[4 * i + 1]] ?? ""}, ${zn}`, "Click: unde merge și comutatorul · tras cu mouse-ul, se oprește"], accent: T.brand };
    if (flags & FLAG.PUPPET) return { title: `Marionetă #${hit.id}`, lines: [`telefon mutat cu mouse-ul, ${zn}`, "Unealta Marionetă: trage ca s-o muți"], accent: T.brand };
    return {
      title: `Vizitator #${hit.id} · ${flags & FLAG.TICKET ? "cu bilet" : "promenadă"}${flags & FLAG.APP ? " · aplicație" : ""}`,
      lines: [`${STATE_LABELS[f.attrs[4 * i + 1]] ?? ""}, ${zn}${dn}`, flags & FLAG.MISMATCH ? "telefonul crede că e în altă zonă" : "", flags & FLAG.MANUAL ? "dirijat manual" : ""],
      accent: flags & FLAG.TICKET ? T.ticket : T.promenade,
    };
  }
  if (hit.kind === "gate") {
    const g = map.gateById.get(hit.id);
    const row = st?.gates?.find((x) => x.id === hit.id);
    return {
      title: g?.name ?? hit.id,
      lines: row ? [
        `${row.open === false ? "ÎNCHISĂ" : "deschisă"} · coadă ${fmt(row.queue)} · așteptare ${fmtWait(row.wait_s)}`,
        `${fmt(row.lanes)} culoare${row.staff ? ` (${fmt(row.staff)} de la personal)` : ""} · ${fmt(row.in_5m)} intrări în 5 min`,
      ] : [],
      accent: row?.open === false ? T.bad : T.ok,
    };
  }
  if (hit.kind === "zone") {
    const z = map.zoneById.get(hit.id);
    const row = st?.zones?.find((x) => x.id === hit.id);
    const cap = row?.capacity ?? z?.capacity;
    return {
      title: z?.name ?? hit.id,
      lines: row ? [
        `${fmt(row.people)}${cap ? ` / ${fmt(cap)} (${Math.round((row.people / cap) * 100)}%)` : ""} oameni${row.closed ? " · ÎNCHISĂ" : ""}`,
        `estimat din telefoane: ${fmt(row.estimate)} · ${fmt(row.in_5m)} intră / ${fmt(row.out_5m)} ies în 5 min`,
      ] : [],
    };
  }
  if (hit.kind === "path") {
    const row = st?.paths?.find((x) => x.id === hit.id);
    return {
      title: `Alee ${hit.id.replace("--", " – ")}`,
      lines: row ? [`${fmt(row.n)} oameni · ${fmt(row.density, 2)} pers./m²${row.closed ? " · ÎNCHISĂ" : ""}`, row.speed_factor != null && row.speed_factor < 0.95 ? `se merge cu ${Math.round(row.speed_factor * 100)}% din viteză` : ""] : [],
      accent: row?.closed ? T.bad : null,
    };
  }
  if (hit.kind === "poi") {
    const p = map.poiById.get(hit.id);
    if (!p) return null;
    return {
      title: `${p.name}${p.legend ? ` (${p.legend})` : ""}`,
      lines: [
        [categoryLabel(app, p.category), p.brand && p.brand !== p.name ? p.brand : "", app.poiZoneName(p)].filter(Boolean).join(" · "),
        standLine(standAt(app, p.id)),
        app.tool === "select" ? (standAt(app, p.id) ? "Click: coada și cine e în jur · Click dreapta: acțiuni" : "Click: detalii și cine e în jur · Click dreapta: acțiuni") : "",
      ],
      accent: poiStyle(p.category).color,
    };
  }
  if (hit.kind === "poicluster") {
    const parts = [...hit.counts.entries()].map(([c, n]) => `${n} ${categoryLabel(app, c).toLowerCase()}`);
    let queue = 0, wait = 0;
    for (const id of hit.ids) {
      const at = standAt(app, id);
      if (!at) continue;
      queue += at.row[STAND.queue];
      wait = Math.max(wait, at.row[STAND.wait]);
    }
    return { title: `${hit.ids.length} puncte de interes`, lines: [parts.join(", "), queue ? `${fmt(queue)} la coadă în total · cea mai lungă așteptare ${fmtWait(wait)}` : "", "Click: apropie harta"] };
  }
  if (hit.kind === "challenge") {
    const c = (st?.challenges ?? []).find((x) => x.id === hit.id);
    if (!c) return null;
    return { title: c.label ?? c.kind, lines: [CHALLENGE_STATE[c.state] ?? c.state, c.text ?? ""], accent: CHALLENGE_COLOR[c.state] };
  }
  return null;
}

function fmtWait(s) {
  if (s == null) return "—";
  return s < 60 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`;
}

/** The tooltip line of a stand with a queue sensor. */
function standLine(at) {
  if (!at) return "";
  if (!at.row[STAND.open]) return "stand ÎNCHIS";
  const q = at.row[STAND.queue];
  return q ? `${fmt(q)} la coadă · așteptare ${fmtWait(at.row[STAND.wait])}` : "nimeni la coadă";
}

// ==================================================================== context menu

function openContextMenu(hit, x, y) {
  const map = app.state.map;
  const st = app.state.status;
  if (!map) return;
  const items = [];
  let title = "";
  const staffIds = app.selectedStaffIds();
  const roles = app.state.hello?.staff_roles ?? [];
  const place = hit.kind === "gate" ? { gate: hit.id } : hit.kind === "zone" ? { zone: hit.id } : hit.inSite ? { at: [round1(hit.wx), round1(hit.wy)] } : null;
  const pointPlace = hit.inSite ? { at: [round1(hit.wx), round1(hit.wy)] } : null;
  const visitorTarget = app.sel && app.sel.kind !== "zone" && app.sel.kind !== "gate" && app.sel.kind !== "path" && !(app.sel.kind === "agent" && app.selData?.role !== "visitor") ? app.targetFor(app.sel) : null;
  const wave = (where) => app.waveAt(where);
  const placeItems = (pl, waveAt) => {
    const out = [];
    if (staffIds.length) out.push({ label: `Trimite aici ${staffIds.length === 1 ? app.staffLabel(staffIds[0]) : `personalul selectat (${staffIds.length})`}`, run: () => app.staffDispatch(staffIds, pl) });
    if (visitorTarget) out.push({ label: "Trimite aici oamenii selectați", note: describeTarget(app.sel.kind === "agent" ? "agent" : app.sel.kind), run: () => app.direct(visitorTarget, "goto", pl.zone ? { zone: pl.zone } : { at: pl.at ?? pointPlace?.at }) });
    if (waveAt) out.push({ label: `Val de ${fmt(clampInt(app.forms.wave.count, 1, 5000))} oameni aici`, note: "setările din unealta Val", run: () => wave(waveAt) });
    if (roles.length) {
      out.push({ header: "Adaugă personal aici" });
      for (const r of roles) out.push({ label: `+ ${r.name ?? r.id}`, run: () => app.command({ cmd: "staff", action: "add", role: r.id, count: 1, ...pl }, { quiet: true }).then((ok) => ok && toast(`${r.name ?? r.id} adăugat la ${app.placeName(pl)}`, "ok")) });
    }
    const kinds = app.dispatch.kinds().filter((k) => (k.fields ?? []).some((f) => f.type === "place"));
    if (kinds.length) {
      out.push({ header: "Provocare aici" });
      for (const k of kinds) out.push({ label: k.label ?? k.kind, run: () => app.dispatch.quickStart(k.kind, pl) });
    }
    return out;
  };
  const inspect = (sel) => ({ label: "Detalii", run: () => app.select(sel, { tab: true }) });

  if (hit.kind === "poi") {
    const p = map.poiById.get(hit.id);
    const at = { at: [p.x, p.y] };
    title = p.name;
    items.push({ label: "Detalii și cine e în jur", run: () => app.selectPoi(p.id) }, { sep: true }, ...placeItems(at, at));
  } else if (hit.kind === "poicluster") {
    title = `${hit.ids.length} puncte de interes`;
    items.push({ label: "Apropie harta aici", run: () => app.onMapClick(hit) });
  } else if (hit.kind === "challenge") {
    const c = (st?.challenges ?? []).find((q) => q.id === hit.id);
    title = c?.label ?? "Provocare";
    items.push({ label: "Arată responsabilii", run: () => app.dispatch.focusChallenge(hit.id) });
    if (c && ["open", "responding", "working"].includes(c.state)) items.push({ label: "Închide provocarea", danger: true, run: () => app.command({ cmd: "challenge_clear", id: hit.id }, { quiet: true }) });
  } else if (hit.kind === "agent") {
    const f = hit.flags;
    const sel = { kind: "agent", id: hit.id };
    if (f & FLAG.STAFF) {
      const row = app.staff.byId.get(hit.id);
      title = `${row?.label ?? `#${hit.id}`} · ${app.staffRoleName(row?.role ?? app.staff.role(hit.id)) || "personal"}`;
      const ids = app.staffSel.size && app.staffSel.has(hit.id) ? [...app.staffSel] : [hit.id];
      items.push(
        { label: ids.length > 1 ? `Trimite selecția (${ids.length}) la…` : "Trimite la…", note: "apoi click pe hartă", run: () => app.startStaffDispatch(ids) },
        { label: app.staffSel.has(hit.id) ? "Scoate din selecție" : "Adaugă la selecție", run: () => {
          if (app.staffSel.has(hit.id)) app.staffSel.delete(hit.id);
          else app.staffSel.add(hit.id);
          app.staff.update();
          if (app.tab === "staff") app.staffPanel.render(true);
        } },
        inspect(sel),
        { label: "Urmărește", run: () => { app.select(sel, { center: true }); app.setFollow(true); } },
      );
      if (row?.pinned || app.staff.fromEngine) items.push({ label: "Eliberează (dispecerul îl poate muta)", disabled: !row?.pinned, run: () => app.staffRelease([hit.id]) });
      items.push({ sep: true }, { label: "Scoate din tură", danger: true, run: () => app.command({ cmd: "staff", action: "remove", ids: [hit.id] }).then((r) => r && app.sel?.id === hit.id && app.select(null)) });
    } else if (f & FLAG.PUPPET) {
      title = `Marionetă #${hit.id}`;
      items.push(inspect(sel));
      // a real phone is the only puppet without the simulated app; only its bridge removes it
      if (!(f & FLAG.APP)) {
        title = `Telefon real #${hit.id}`;
        items.push({ label: "Notificare de activare", note: "de unde este telefonul", run: () => app.notifyPhone(hit.id) });
      } else items.push({ label: "Șterge marioneta", danger: true, run: () => app.command({ cmd: "puppet", action: "remove", id: hit.id }) });
    } else {
      title = `Vizitator #${hit.id}`;
      const t = { agents: [hit.id] };
      items.push(
        inspect(sel),
        { label: "Urmărește", run: () => { app.select(sel, { center: true }); app.setFollow(true); } },
        { label: "Trimite într-un loc…", note: "apoi click pe hartă", run: () => app.startPick({ kind: "direct", label: `Trimite vizitatorul #${hit.id}: click pe o zonă sau un punct`, onPick: (pl) => pl.gate ? toast("Alege o zonă sau un punct, nu o poartă", "error") : app.direct(t, "goto", pl) }) },
        { label: "Lasă-l să decidă singur", run: () => app.direct(t, "release") },
        { sep: true },
        { label: "Trimite acasă", danger: true, run: () => app.direct(t, "leave") },
      );
    }
  } else if (hit.kind === "gate") {
    const g = map.gateById.get(hit.id);
    const row = st?.gates?.find((q) => q.id === hit.id);
    const open = row ? row.open !== false : true;
    const base = row?.base_lanes ?? row?.lanes ?? 1;
    title = g?.name ?? hit.id;
    items.push(
      { label: open ? "Închide poarta" : "Deschide poarta", danger: open, run: () => app.command({ cmd: "gate", id: hit.id, open: !open }) },
      { label: `Încă un culoar (${base + 1})`, disabled: base >= 40, run: () => app.command({ cmd: "gate", id: hit.id, lanes: base + 1 }) },
      { label: `Un culoar mai puțin (${Math.max(1, base - 1)})`, disabled: base <= 1, run: () => app.command({ cmd: "gate", id: hit.id, lanes: base - 1 }) },
      inspect({ kind: "gate", id: hit.id }),
      { sep: true },
      ...placeItems({ gate: hit.id }, g?.zone_id === map.perimeterId || !g?.zone_id ? { gate: hit.id } : null),
    );
  } else if (hit.kind === "zone") {
    const z = map.zoneById.get(hit.id);
    const row = st?.zones?.find((q) => q.id === hit.id);
    const closed = !!row?.closed;
    title = z?.name ?? hit.id;
    items.push(
      { label: closed ? "Deschide zona" : "Închide zona", danger: !closed, run: () => app.command({ cmd: "zone", id: hit.id, closed: !closed }) },
      { label: "Evacuează zona", danger: true, run: () => confirm(`Evacuezi ${z?.name ?? hit.id}?`) && app.command({ cmd: "incident", kind: "evacuate", zone_id: hit.id }) },
      inspect({ kind: "zone", id: hit.id }),
      { sep: true },
      ...placeItems({ zone: hit.id }, pointPlace),
    );
  } else if (hit.kind === "path") {
    const row = st?.paths?.find((q) => q.id === hit.id);
    const closed = !!row?.closed;
    title = `Alee ${hit.id.replace("--", " – ")}`;
    items.push(
      { label: closed ? "Deschide aleea" : "Închide aleea", danger: !closed, run: () => app.command({ cmd: "path", id: hit.id, closed: !closed }) },
      inspect({ kind: "path", id: hit.id }),
    );
    if (pointPlace) items.push({ sep: true }, ...placeItems(pointPlace, pointPlace));
  } else if (place) {
    title = "Promenadă";
    items.push(
      ...placeItems(place, place),
      { sep: true },
      { label: "Marionetă aici", run: () => app.command({ cmd: "puppet", action: "add", at: place.at, ticket: !!app.forms.puppet.ticket }) },
    );
  } else {
    title = "În afara incintei";
    items.push({ label: "Încadrează harta", run: () => app.view.fit() });
  }
  // a person standing on a gate or in a zone must not hide that place's actions
  if (hit.kind === "agent") {
    const under = app.view.hitTest(x, y, { agents: false });
    if (under.kind === "gate" || under.kind === "zone") {
      const name = under.kind === "gate" ? map.gateById.get(under.id)?.name ?? under.id : map.zoneById.get(under.id)?.name ?? under.id;
      items.push({ sep: true }, { label: `${name}…`, note: `acțiunile ${under.kind === "gate" ? "porții" : "zonei"}`, run: () => setTimeout(() => openContextMenu(under, x, y), 0) });
    }
  }
  // drop a leading/trailing separator
  while (items.length && items[items.length - 1].sep) items.pop();
  app.tip.hide();
  app.menu.show(x, y, title, items);
}

// ==================================================================== keyboard

function onKey(ev) {
  if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (ev.key === "Escape") {
    if ($("#restart-dialog").open) return;
    if (app.menu.open) app.menu.hide();
    else if (app.pick) app.cancelPick();
    else if (app.tool !== "select") app.useTool("select");
    else if (app.sel) app.select(null);
    else if (app.staffSel.size) {
      app.staffSel.clear();
      if (app.tab === "staff") app.staffPanel.render(true);
    }
    ev.preventDefault();
    return;
  }
  if (typing(ev)) return;
  const control = !app.viewOnly && !MAP_ONLY;
  if (ev.key === " ") {
    ev.preventDefault();
    if (control) togglePlay();
  } else if (ev.key === "+" || ev.key === "=") {
    if (control) changeSpeed(1);
  } else if (ev.key === "-" || ev.key === "_") {
    if (control) changeSpeed(-1);
  } else if (ev.key === "f" || ev.key === "F") app.view.fit();
  else if (ev.key === "p" || ev.key === "P") setEmph(!app.emphStaff);
}

// ==================================================================== panels: collapse, resize, sections

function setSide(side, hidden) {
  document.body.classList.toggle(`hide-${side}`, hidden);
  setPref(`hide-${side}`, hidden);
  const btn = $(`#toggle-${side}`);
  btn.textContent = side === "left" ? (hidden ? "›" : "‹") : hidden ? "‹" : "›";
  if (side === "right" && !hidden && app.tab === "charts") requestAnimationFrame(() => app.panels.renderCharts());
}

function bindPanels() {
  const root = document.documentElement;
  const lw = pref("left-w"), rw = pref("right-w");
  if (lw) root.style.setProperty("--left-w", `${lw}px`);
  if (rw) root.style.setProperty("--right-w", `${rw}px`);
  setSide("left", !!pref("hide-left", false));
  setSide("right", !!pref("hide-right", false));
  $("#toggle-left").addEventListener("click", () => setSide("left", !document.body.classList.contains("hide-left")));
  $("#toggle-right").addEventListener("click", () => setSide("right", !document.body.classList.contains("hide-right")));
  for (const side of ["left", "right"]) {
    const handle = $(`#resize-${side}`);
    handle.addEventListener("pointerdown", (ev) => {
      ev.preventDefault();
      handle.setPointerCapture(ev.pointerId);
      const x0 = ev.clientX;
      const w0 = $(`#${side}`).getBoundingClientRect().width;
      const move = (e) => {
        const dx = e.clientX - x0;
        const w = Math.round(Math.max(220, Math.min(window.innerWidth * 0.45, side === "left" ? w0 + dx : w0 - dx)));
        root.style.setProperty(`--${side}-w`, `${w}px`);
        setPref(`${side}-w`, w);
      };
      const up = () => {
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", up);
        if (app.tab === "charts") app.panels.renderCharts();
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", up);
    });
  }
  const secs = pref("sections", {});
  for (const d of $$("#left details.sec")) {
    if (d.id in secs) d.open = !!secs[d.id];
    d.addEventListener("toggle", () => {
      const cur = pref("sections", {});
      cur[d.id] = d.open;
      setPref("sections", cur);
    });
  }
  $("#legend").addEventListener("click", (ev) => {
    const chip = ev.target.closest("[data-poi-cat]");
    if (chip) {
      app.setPoiHidden(chip.dataset.poiCat, !app.poiHidden.has(chip.dataset.poiCat));
      legendAt = 0;
      return;
    }
    if (!ev.target.closest("[data-act=toggle]")) return;
    setPref("legendOpen", !pref("legendOpen", LEGEND_OPEN));
    legendDirty = true;
    legendAt = 0;
  });
}

// ==================================================================== main loop

let lastFrameAt = 0;
let renderTimes = [];
let infoAt = 0;
function loop(now) {
  try {
    app.view.render(now);
    app.queuePopup.place();
    app.queuePopup.tick();
    renderLegend(now);
    renderHover(now);
    renderTimes.push(now);
    while (renderTimes.length && now - renderTimes[0] > 1000) renderTimes.shift();
    app.renderFps = renderTimes.length;
    if (now - infoAt > 500) {
      infoAt = now;
      const f = app.state.frame;
      $("#frame-info").textContent = f ? `${fmt(f.n)} puncte · ${fmt(app.fpsMeasured, 1)} cadre/s · ${app.renderFps} fps · desen ${fmt(app.view.renderMs, 1)} ms` : "";
    }
  } catch (e) {
    if (now - lastFrameAt > 2000) console.error("render failed", e);
    lastFrameAt = now;
  }
  requestAnimationFrame(loop);
}

function init() {
  document.body.classList.toggle("map-only", MAP_ONLY);
  $("#btn-leave-control").addEventListener("click", leaveControl);
  app.view = new MapView($("#map"), app);
  app.afterInspectorBuild = renderInspectorBack;
  app.inspector = new Inspector($("#inspector"), app);
  app.panels = new Panels(app);
  app.staff = new StaffDirectory(app);
  app.staffPanel = new StaffPanel(app, $("#staff-panel"));
  app.dispatch = new Dispatch(app);
  app.agentTab = new AgentTab(app);
  app.poiList = new PoiList(app, $("#poi-panel"));
  app.sensorsPanel = new SensorsPanel(app, $("#sensors-panel"));
  app.mapOnly = MAP_ONLY;
  app.queuePopup = new QueuePopup(app, $("#center"));
  app.menu = new ContextMenu($("#center"));
  app.tip = new Tooltip($("#center"));
  buildTopbar();
  buildLayers();
  bindPanels();
  $$("#tool-buttons button").forEach((b) => b.addEventListener("click", () => app.useTool(b.dataset.tool)));
  $$("#tabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
  $("#btn-fit").addEventListener("click", () => app.view.fit());
  $("#btn-zoom-in").addEventListener("click", () => app.view.zoomBy(1.4));
  $("#btn-zoom-out").addEventListener("click", () => app.view.zoomBy(1 / 1.4));
  window.addEventListener("keydown", onKey);
  window.addEventListener("resize", () => {
    if (app.tab === "charts") app.panels.renderCharts();
  });
  setTab(pref("tab", "inspect"));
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
