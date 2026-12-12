// Staff: role styles (shape + colour), the staff directory (status.staffing when the
// engine sends it, otherwise frames + inspect), and the "Personal" tab.

import { FLAG } from "./protocol.js";
import { esc, fmt } from "./dom.js";
import { STIL } from "./stil.js";

/** Shape first, colour second: the shape alone must tell the role. */
export const ROLE_STYLE = {
  poarta: { shape: "square", color: STIL.staff, letter: "P" },
  securitate: { shape: "diamond", color: STIL.promenade, letter: "S" },
  medical: { shape: "cross", color: STIL.error, letter: "M" },
};
const OTHER_STYLE = { shape: "circle", color: STIL.glow, letter: "" };

export function roleStyle(role) {
  return ROLE_STYLE[role] ?? OTHER_STYLE;
}

export const STAFF_STATE = {
  post: "La post",
  moving: "Spre post",
  patrol: "Patrulează",
  responding: "Răspunde",
  working: "Lucrează",
};
export const STAFF_STATE_CLASS = { post: "ok", moving: "a", patrol: "", responding: "w", working: "s" };

/** Append the outline of a role shape (centre x, y, half-size R) to the current path. */
export function shapePath(ctx, shape, x, y, R) {
  switch (shape) {
    case "square":
      ctx.rect(x - R, y - R, 2 * R, 2 * R);
      break;
    case "diamond": {
      const d = R * 1.3;
      ctx.moveTo(x, y - d);
      ctx.lineTo(x + d, y);
      ctx.lineTo(x, y + d);
      ctx.lineTo(x - d, y);
      ctx.closePath();
      break;
    }
    case "cross": {
      const a = R * 1.15, b = R * 0.42;
      ctx.moveTo(x - b, y - a);
      ctx.lineTo(x + b, y - a);
      ctx.lineTo(x + b, y - b);
      ctx.lineTo(x + a, y - b);
      ctx.lineTo(x + a, y + b);
      ctx.lineTo(x + b, y + b);
      ctx.lineTo(x + b, y + a);
      ctx.lineTo(x - b, y + a);
      ctx.lineTo(x - b, y + b);
      ctx.lineTo(x - a, y + b);
      ctx.lineTo(x - a, y - b);
      ctx.lineTo(x - b, y - b);
      ctx.closePath();
      break;
    }
    default:
      ctx.moveTo(x + R, y);
      ctx.arc(x, y, R, 0, Math.PI * 2);
  }
}

/** The same shapes as inline SVG, for lists and the legend. */
export function roleIcon(role, size = 14) {
  const st = roleStyle(role);
  const c = size / 2, R = size * 0.34;
  let d;
  switch (st.shape) {
    case "square": d = `<rect x="${c - R}" y="${c - R}" width="${2 * R}" height="${2 * R}"/>`; break;
    case "diamond": { const k = R * 1.3; d = `<path d="M${c} ${c - k}L${c + k} ${c}L${c} ${c + k}L${c - k} ${c}Z"/>`; break; }
    case "cross": { const a = R * 1.15, b = R * 0.42; d = `<path d="M${c - b} ${c - a}H${c + b}V${c - b}H${c + a}V${c + b}H${c + b}V${c + a}H${c - b}V${c + b}H${c - a}V${c - b}H${c - b}Z"/>`; break; }
    default: d = `<circle cx="${c}" cy="${c}" r="${R}"/>`;
  }
  return `<svg class="ricon" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true"><g fill="${st.color}" stroke="${STIL.bg}" stroke-width="1.4" paint-order="stroke">${d}</g></svg>`;
}

function postFromInspect(p) {
  if (p == null) return { kind: "patrol" };
  if (p === "promenade") return { kind: "point" };
  return { kind: "?", id: p };
}

/**
 * Everything the page knows about each staff member. With status.staffing it is the
 * engine's list; without it, the ids come from the frame (flag bit 2) and the details
 * from inspect, asked once per person and refreshed while the Personal tab is open.
 */
export class StaffDirectory {
  constructor(app) {
    this.app = app;
    this.info = new Map(); // id -> last inspect data (staff only)
    this.pending = new Set();
    this.queue = [];
    this.rows = [];
    this.byId = new Map();
    this.fromEngine = false;
  }

  reset() {
    this.info.clear();
    this.pending.clear();
    this.queue = [];
    this.rows = [];
    this.byId = new Map();
  }

  frameStaffIds() {
    const f = this.app.state.frame;
    const out = [];
    if (!f) return out;
    const a = f.attrs;
    for (let i = 0; i < f.n; i++) if (a[4 * i] & FLAG.STAFF) out.push(f.ids[i]);
    return out;
  }

  /** Learn from an inspect / watch reply about a staff member. */
  learn(d) {
    if (!d || d.kind !== "agent" || d.role !== "staff") return;
    this.info.set(d.id, { ...d, _at: performance.now() });
  }

  ask(id) {
    if (this.pending.has(id) || this.queue.includes(id)) return;
    this.queue.push(id);
    this.pump();
  }

  pump() {
    const conn = this.app.conn;
    while (this.queue.length && this.pending.size < 6 && conn.open) {
      const id = this.queue.shift();
      this.pending.add(id);
      conn.request({ cmd: "inspect", target: { agent: id } }, 6000).then(
        (r) => this.learn(r.data),
        () => this.info.delete(id),
      ).finally(() => {
        this.pending.delete(id);
        this.pump();
      });
    }
  }

  /** Called on every status: rebuild rows, ask for what is missing. */
  update() {
    const app = this.app;
    const staffing = app.state.status?.staffing;
    const engineRows = Array.isArray(staffing?.staff) ? staffing.staff : null;
    this.fromEngine = !!engineRows;
    const now = performance.now();
    let rows;
    if (engineRows) {
      rows = engineRows.map((s) => ({
        id: s.id,
        role: s.role,
        label: s.label ?? `#${s.id}`,
        state: s.state ?? "",
        pinned: !!s.pinned,
        post: s.post ?? null,
        task: s.task ?? "",
        eta_s: s.eta_s ?? null,
        need_id: s.need_id ?? null,
        challenge_id: s.challenge_id ?? null,
      }));
    } else {
      const ids = this.frameStaffIds();
      const present = new Set(ids);
      for (const id of this.info.keys()) if (!present.has(id)) this.info.delete(id);
      const wantFresh = app.tab === "staff";
      let refresh = 0;
      for (const id of ids) {
        const d = this.info.get(id);
        if (!d) this.ask(id);
        else if (wantFresh && now - d._at > 3000 && refresh < 8) {
          refresh++;
          this.ask(id);
        }
      }
      rows = ids.map((id) => {
        const d = this.info.get(id);
        if (!d) return { id, role: null, label: `#${id}`, state: "", pinned: false, post: null, task: "", eta_s: null };
        const post = postFromInspect(d.post);
        if (post.kind === "?") post.kind = app.state.map?.gateById.has(post.id) ? "gate" : "zone";
        return {
          id,
          role: d.staff_role ?? null,
          label: d.label ?? `#${id}`,
          state: d.challenge_id != null ? "responding" : post.kind === "patrol" ? "patrol" : d.at_post ? "post" : "moving",
          pinned: !!d.pinned,
          post,
          task: d.activity ?? "",
          eta_s: null,
          need_id: d.need_id ?? null,
          challenge_id: d.challenge_id ?? null,
        };
      });
    }
    // selected staff on a free point: we need their route for the "heading to" line
    for (const id of app.staffSel) {
      const d = this.info.get(id);
      if (!d || now - d._at > 4000) this.ask(id);
    }
    this.rows = rows;
    this.byId = new Map(rows.map((r) => [r.id, r]));
    for (const id of [...app.staffSel]) if (!this.byId.has(id)) app.staffSel.delete(id);
  }

  role(id) {
    return this.byId.get(id)?.role ?? this.info.get(id)?.staff_role ?? null;
  }

  /** Where a staff member is heading, in map metres, or null. */
  dest(id) {
    const app = this.app;
    const map = app.state.map;
    const row = this.byId.get(id);
    const ch = row?.challenge_id != null ? (app.state.status?.challenges ?? []).find((c) => c.id === row.challenge_id) : null;
    if (ch && ch.x != null) return [ch.x, ch.y];
    const post = row?.post;
    if (post?.kind === "gate") {
      const g = map?.gateById.get(post.id);
      if (g) return [g.x, g.y];
    }
    if (post?.kind === "zone") {
      const z = map?.zoneById.get(post.id);
      if (z) return z.centroid;
    }
    const d = app.sel?.kind === "agent" && app.sel.id === id && app.selData?.route ? app.selData : this.info.get(id);
    const r = d?.route;
    if (Array.isArray(r) && r.length > 1) return r[r.length - 1];
    if (Array.isArray(post?.at)) return post.at;
    return null;
  }

  postText(post) {
    const map = this.app.state.map;
    if (!post) return "—";
    if (post.kind === "gate") return map?.gateById.get(post.id)?.name ?? post.id ?? "poartă";
    if (post.kind === "zone") return map?.zoneById.get(post.id)?.name ?? post.id ?? "zonă";
    if (post.kind === "point") return "punct pe alei";
    if (post.kind === "patrol") return "patrulă";
    return post.id ?? "—";
  }
}

// ---------------------------------------------------------------- Personal tab

const SORTS = {
  label: (a, b) => a.label.localeCompare(b.label, "ro", { numeric: true }),
  role: (a, b) => String(a.role).localeCompare(String(b.role)) || a.label.localeCompare(b.label, "ro", { numeric: true }),
  state: (a, b) => String(a.state).localeCompare(String(b.state)) || a.label.localeCompare(b.label, "ro", { numeric: true }),
  eta: (a, b) => (a.eta_s ?? 1e9) - (b.eta_s ?? 1e9),
};

export class StaffPanel {
  constructor(app, root) {
    this.app = app;
    this.root = root;
    this.filterRole = "";
    this.filterState = "";
    this.sort = "role";
    root.addEventListener("click", (ev) => this.onClick(ev));
    root.addEventListener("change", (ev) => this.onChange(ev));
  }

  visibleRows() {
    const rows = this.app.staff.rows.filter((r) => (!this.filterRole || r.role === this.filterRole) && (!this.filterState || r.state === this.filterState));
    return rows.sort(SORTS[this.sort] ?? SORTS.role);
  }

  render(force = false) {
    const ae = document.activeElement;
    // rebuilding would close an open dropdown under the user's cursor
    if (!force && ae && ae.tagName === "SELECT" && this.root.contains(ae)) return;
    const app = this.app;
    const dir = app.staff;
    const roles = app.state.hello?.staff_roles ?? [];
    const all = dir.rows;
    const rows = this.visibleRows();
    const sel = app.staffSel;
    const counts = new Map();
    for (const r of all) counts.set(r.role, (counts.get(r.role) ?? 0) + 1);
    const states = [...new Set(all.map((r) => r.state).filter(Boolean))];
    const selAgent = app.sel?.kind === "agent" ? app.sel.id : null;
    const picking = app.pick?.kind === "staff-dispatch";
    let html = `<div class="staff-filters">
      <button class="chip ${this.filterRole ? "" : "on"}" data-role="">Toți <b>${fmt(all.length)}</b></button>
      ${roles.map((r) => `<button class="chip ${this.filterRole === r.id ? "on" : ""}" data-role="${esc(r.id)}">${roleIcon(r.id)} ${esc(r.name ?? r.id)} <b>${fmt(counts.get(r.id) ?? 0)}</b></button>`).join("")}
      </div>
      <div class="staff-tools">
        <select data-k="state" title="Filtrează după stare"><option value="">Orice stare</option>${states.map((s) => `<option value="${esc(s)}" ${this.filterState === s ? "selected" : ""}>${esc(STAFF_STATE[s] ?? s)}</option>`).join("")}</select>
        <select data-k="sort" title="Ordonează">${[["role", "după rol"], ["label", "după nume"], ["state", "după stare"], ["eta", "după sosire"]].map(([k, l]) => `<option value="${k}" ${this.sort === k ? "selected" : ""}>Ordonează ${l}</option>`).join("")}</select>
      </div>
      <div class="staff-bar ${sel.size ? "on" : ""}">
        <label class="check"><input type="checkbox" data-act="all" ${rows.length && rows.every((r) => sel.has(r.id)) ? "checked" : ""}> <span>${sel.size ? `<b>${fmt(sel.size)}</b> selectați` : "Selectează"}</span></label>
        <button class="btn btn-accent" data-act="send" ${sel.size ? "" : "disabled"} title="Apoi click pe hartă: poartă, zonă sau punct">${picking ? "Click pe hartă…" : "Trimite la…"}</button>
        ${dir.fromEngine ? `<button class="btn" data-act="release" ${sel.size ? "" : "disabled"} title="Dispecerul îi poate muta din nou">Eliberează</button>` : ""}
        ${sel.size ? `<button class="btn btn-ghost" data-act="clear" title="Golește selecția">✕</button>` : ""}
      </div>`;
    if (!all.length) {
      html += `<div class="empty">Nu e nimeni din personal pe hartă.<br>Adaugă din unealta <b>Personal</b> sau din meniul de click dreapta.</div>`;
    }
    html += `<div class="staff-list">`;
    for (const r of rows) {
      const st = STAFF_STATE[r.state] ?? r.state ?? "";
      const cls = STAFF_STATE_CLASS[r.state] ?? "";
      html += `<div class="srow ${sel.has(r.id) ? "picked" : ""} ${selAgent === r.id ? "sel" : ""}" data-id="${r.id}">
        <input type="checkbox" data-act="pick" ${sel.has(r.id) ? "checked" : ""} title="Adaugă la selecție">
        <div class="srow-main">
          <div class="srow-top">${roleIcon(r.role, 16)}<b>${esc(r.label)}</b>${r.pinned ? `<span class="pin" title="Fixat de mână: dispecerul nu îl mută">fixat</span>` : ""}${st ? `<span class="tag ${cls}">${esc(st)}</span>` : ""}${r.eta_s != null ? `<span class="eta">${fmtEta(r.eta_s)}</span>` : ""}</div>
          <div class="srow-sub"><span class="post">${esc(dir.postText(r.post))}</span>${r.task && r.task !== st ? ` · ${esc(r.task)}` : ""}</div>
        </div>
      </div>`;
    }
    html += `</div>`;
    if (!dir.fromEngine && all.length) html += `<div class="note">Detaliile vin din inspecția fiecărui om (motorul nu trimite încă <code>status.staffing</code>).</div>`;
    this.root.innerHTML = html;
  }

  onClick(ev) {
    const app = this.app;
    const roleBtn = ev.target.closest("[data-role]");
    if (roleBtn) {
      this.filterRole = roleBtn.dataset.role;
      return this.render(true);
    }
    const act = ev.target.closest("[data-act]")?.dataset.act;
    if (act === "send") return app.startStaffDispatch([...app.staffSel]);
    if (act === "release") return app.staffRelease([...app.staffSel]);
    if (act === "clear") {
      app.staffSel.clear();
      return this.render(true);
    }
    if (act === "pick" || act === "all") return; // handled by change
    const row = ev.target.closest(".srow");
    if (row) {
      const id = Number(row.dataset.id);
      app.select({ kind: "agent", id }, { center: true, tab: false });
      app.setFollow(true);
      this.render(true);
    }
  }

  onChange(ev) {
    const app = this.app;
    const t = ev.target;
    if (t.dataset.k === "state") this.filterState = t.value;
    else if (t.dataset.k === "sort") this.sort = t.value;
    else if (t.dataset.act === "pick") {
      const id = Number(t.closest(".srow").dataset.id);
      if (t.checked) app.staffSel.add(id);
      else app.staffSel.delete(id);
      app.staff.update();
    } else if (t.dataset.act === "all") {
      const rows = this.visibleRows();
      if (t.checked) rows.forEach((r) => app.staffSel.add(r.id));
      else rows.forEach((r) => app.staffSel.delete(r.id));
    }
    this.render(true);
  }
}

export function fmtEta(s) {
  if (s == null || !isFinite(s)) return "";
  s = Math.max(0, Math.round(s));
  if (s < 60) return `${s} s`;
  return `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}
