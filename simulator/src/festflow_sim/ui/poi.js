// Points of interest (hello.map.pois): styles, map layer with decluttering, the
// searchable list in the left panel. Everything is optional: an older engine sends
// no pois and nothing here shows.

import { esc, fmt } from "./dom.js";
import { ROW, standAt, waitLevel } from "./sensors.js";
import { STIL, FONT, drawIcon, icon } from "./stil.js";

/**
 * Quiet grey icons in a dark circle, the same as on the dashboard, so that people and
 * staff stay the brightest thing on the map. `prio`: which ones stay when they do not
 * all fit, most important first (same order as the dashboard).
 */
export const POI_STYLE = {
  medical: { prio: 0, label: "Medical" },
  toilet: { prio: 1, label: "Toalete" },
  activation: { prio: 2, label: "Parteneri" },
  attraction: { prio: 3, label: "Atracții" },
  service: { prio: 4, label: "Servicii" },
  drink: { prio: 5, label: "Băuturi" },
  food: { prio: 6, label: "Mâncare" },
  shop: { prio: 7, label: "Magazine" },
};
const OTHER = { prio: 8, label: "Altele" };
export const POI_ORDER = ["activation", "toilet", "medical", "attraction", "food", "drink", "shop", "service"];

export function poiStyle(cat) {
  return POI_STYLE[cat] ?? OTHER;
}

/** Lowercase without diacritics: "Toaletă" -> "toaleta". */
export function fold(s) {
  return String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** The icon as inline SVG for lists, chips and the legend. */
export function poiIcon(cat, size = 16) {
  return icon(POI_STYLE[cat] ? cat : "service", size);
}

/** Category list: hello.map.poi_categories when sent, else derived from the points. */
export function poiCategories(map) {
  const fromHello = map?.poiCategories;
  const counts = new Map();
  for (const p of map?.pois ?? []) counts.set(p.category, (counts.get(p.category) ?? 0) + 1);
  if (Array.isArray(fromHello) && fromHello.length) {
    return fromHello.map((c) => ({ id: c.id, label: c.label ?? poiStyle(c.id).label, count: c.count ?? counts.get(c.id) ?? 0 }));
  }
  const ids = [...counts.keys()].sort((a, b) => POI_ORDER.indexOf(a) - POI_ORDER.indexOf(b));
  return ids.map((id) => ({ id, label: poiStyle(id).label, count: counts.get(id) }));
}

export function categoryLabel(app, cat) {
  return poiCategories(app.state.map).find((c) => c.id === cat)?.label ?? poiStyle(cat).label;
}

// ---------------------------------------------------------------- map layer

/**
 * Draw the points of interest in screen space, under people and staff. The ones that do
 * not fit are hidden and show up as you zoom in; stands with a long line keep their place. Returns what was drawn, for hit testing.
 */
export function drawPois(view) {
  const app = view.app;
  const pois = app.state.map?.pois;
  if (!pois?.length || !app.layers.pois) return [];
  const ctx = view.ctx;
  const s = view.cam.s;
  const W = view.W, H = view.H;
  const size = Math.min(26, Math.max(13, 10 + 5 * s));
  const gap = size + 2;
  const seen = pois
    .filter((p) => !app.poiHidden.has(p.category))
    .map((p) => {
      const [x, y] = view.toScreen(p.x, p.y);
      const at = app.layers.queues ? standAt(app, p.id) : null;
      const line = at ? ["", "warn", "bad"].indexOf(waitLevel(at.row[ROW.wait])) : 0;
      return { p, x, y, line, st: poiStyle(p.category) };
    })
    .filter((m) => m.x > -30 && m.y > -30 && m.x < W + 30 && m.y < H + 30)
    .sort((a, b) => b.line - a.line || a.st.prio - b.st.prio);
  const singles = [];
  for (const m of seen) if (singles.every((q) => Math.abs(q.x - m.x) >= gap || Math.abs(q.y - m.y) >= gap)) singles.push(m);
  for (const { p, x, y } of singles) {
    ctx.beginPath();
    ctx.arc(x, y, size / 2, 0, Math.PI * 2);
    ctx.fillStyle = STIL.surface;
    ctx.fill();
    ctx.lineWidth = 1;
    ctx.strokeStyle = STIL.control;
    ctx.stroke();
    drawIcon(ctx, POI_STYLE[p.category] ? p.category : "service", x, y, size * 0.65, STIL.dim);
  }
  ctx.textBaseline = "middle";
  // labels when zoomed in: partners, toilets, medical and attractions first; no overlaps
  const showAll = s >= 4;
  const showKey = s >= 2.2;
  if (app.layers.labels && (showAll || showKey)) {
    ctx.font = `500 12px ${FONT}`;
    ctx.textAlign = "start";
    ctx.lineJoin = "round";
    const placed = [];
    const cand = singles.filter((m) => showAll || m.st.prio <= 3).sort((a, b) => a.st.prio - b.st.prio);
    for (const m of cand) {
      const text = m.p.name;
      const w = ctx.measureText(text).width;
      const opts = [[m.x + size / 2 + 4, m.y], [m.x - size / 2 - 4 - w, m.y]];
      for (const [lx, ly] of opts) {
        const rect = [lx - 2, ly - 8, lx + w + 2, ly + 8];
        if (placed.some((q) => rect[0] < q[2] && rect[2] > q[0] && rect[1] < q[3] && rect[3] > q[1])) continue;
        placed.push(rect);
        ctx.lineWidth = 3.5;
        ctx.strokeStyle = STIL.bg;
        ctx.strokeText(text, lx, ly);
        ctx.fillStyle = STIL.text;
        ctx.fillText(text, lx, ly);
        break;
      }
    }
  }
  ctx.textAlign = "start";
  return singles.map(({ p, x, y }) => ({ kind: "poi", id: p.id, x, y, r: size / 2 + 4 }));
}

// ---------------------------------------------------------------- left panel list

export class PoiList {
  constructor(app, root) {
    this.app = app;
    this.root = root;
    this.query = "";
    this.cat = "";
    root.addEventListener("input", (ev) => {
      if (ev.target.dataset.k === "q") {
        this.query = ev.target.value;
        this.renderList();
      }
    });
    root.addEventListener("change", (ev) => {
      if (ev.target.dataset.k === "cat") {
        this.cat = ev.target.value;
        this.renderList();
      }
    });
    root.addEventListener("click", (ev) => {
      const row = ev.target.closest("[data-poi]");
      if (row) app.selectPoi(row.dataset.poi, { center: true });
    });
  }

  /** Rebuild the controls (after hello). */
  render() {
    const app = this.app;
    const map = app.state.map;
    const has = !!map?.pois?.length;
    document.getElementById("sec-pois").classList.toggle("hidden", !has);
    if (!has) {
      this.root.innerHTML = "";
      return;
    }
    const cats = poiCategories(map);
    this.root.innerHTML = `<div class="poi-search">
        <input type="search" data-k="q" placeholder="Caută: red bull, toaletă, kfc…" value="${esc(this.query)}" aria-label="Caută un punct de interes">
        <select data-k="cat" aria-label="Categorie"><option value="">Toate (${fmt(map.pois.length)})</option>${cats.map((c) => `<option value="${esc(c.id)}" ${this.cat === c.id ? "selected" : ""}>${esc(c.label)} (${fmt(c.count)})</option>`).join("")}</select>
      </div><div class="poi-list"></div>`;
    this.renderList();
  }

  matches() {
    const map = this.app.state.map;
    const words = fold(this.query).split(/\s+/).filter(Boolean);
    const labels = new Map(poiCategories(map).map((c) => [c.id, fold(c.label)]));
    return (map?.pois ?? []).filter((p) => (!this.cat || p.category === this.cat)
      && words.every((w) => p.search.includes(w) || labels.get(p.category)?.includes(w)));
  }

  renderList() {
    const box = this.root.querySelector(".poi-list");
    if (!box) return;
    const app = this.app;
    const list = this.matches().sort((a, b) => (POI_ORDER.indexOf(a.category) - POI_ORDER.indexOf(b.category)) || a.name.localeCompare(b.name, "ro", { numeric: true }));
    const sel = app.sel?.kind === "poi" ? app.sel.id : null;
    box.innerHTML = list.length
      ? list.slice(0, 200).map((p) => `<button class="poi-row ${p.id === sel ? "sel" : ""}" data-poi="${esc(p.id)}">${poiIcon(p.category, 18)}<span class="poi-name">${esc(p.name)}${p.legend ? ` <span class="dim">${esc(p.legend)}</span>` : ""}</span><span class="poi-zone">${esc(app.poiZoneName(p))}</span></button>`).join("")
      : `<div class="note">Niciun punct nu se potrivește.</div>`;
  }
}
