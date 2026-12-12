// Points of interest (hello.map.pois): styles, map layer with decluttering, the
// searchable list in the left panel. Everything is optional: an older engine sends
// no pois and nothing here shows.

import { esc, fmt } from "./dom.js";

const FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";

/**
 * A dark round badge with a coloured ring and glyph; partners are a filled pink
 * badge. Staff are bright filled shapes with a white outline, so they still win.
 * `dense`: clustered when zoomed out. `prio`: label priority (lower first).
 */
export const POI_STYLE = {
  activation: { color: "#ff4fa3", glyph: "", filled: true, prio: 0, label: "Parteneri" },
  toilet: { color: "#22d3ee", glyph: "WC", prio: 1, label: "Toalete" },
  medical: { color: "#ff6b6b", glyph: "+", prio: 2, label: "Medical" },
  attraction: { color: "#b69cff", glyph: "★", prio: 3, label: "Atracții" },
  service: { color: "#a3b1c2", glyph: "i", dense: true, prio: 4, label: "Servicii" },
  drink: { color: "#facc15", glyph: "B", dense: true, prio: 5, label: "Băuturi" },
  food: { color: "#fb923c", glyph: "M", dense: true, prio: 6, label: "Mâncare" },
  shop: { color: "#34d399", glyph: "€", dense: true, prio: 7, label: "Magazine" },
};
const OTHER = { color: "#cbd5e1", glyph: "•", prio: 8, label: "Altele" };
export const POI_ORDER = ["activation", "toilet", "medical", "attraction", "food", "drink", "shop", "service"];

export function poiStyle(cat) {
  return POI_STYLE[cat] ?? OTHER;
}

/** Lowercase without diacritics: "Toaletă" -> "toaleta". */
export function fold(s) {
  return String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** The glyph shown inside the badge (partners: their legend letter or brand initial). */
export function poiGlyph(p) {
  const st = poiStyle(p.category);
  if (p.category === "activation") return String(p.legend || p.brand || p.name || "?").slice(0, 2).toUpperCase();
  return st.glyph;
}

/** The badge as inline SVG for lists, chips and the legend. */
export function poiIcon(cat, size = 16, glyph = null) {
  const st = poiStyle(cat);
  const g = glyph ?? (cat === "activation" ? "U" : st.glyph);
  const r = size / 2 - 1.2;
  const fill = st.filled ? st.color : "#0b1118";
  const txt = st.filled ? "#12060c" : st.color;
  const fs = g.length > 1 ? size * 0.42 : size * 0.6;
  return `<svg class="ricon" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="${fill}" stroke="${st.filled ? "#05070a" : st.color}" stroke-width="1.6"/><text x="50%" y="54%" text-anchor="middle" dominant-baseline="middle" font-size="${fs}" font-weight="800" font-family="system-ui, sans-serif" fill="${txt}">${esc(g)}</text></svg>`;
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
 * Draw the points of interest in screen space, under people and staff. Returns what
 * was drawn ({kind: "poi"|"poicluster", ...}) for hit testing.
 */
export function drawPois(view, now) {
  const app = view.app;
  const map = app.state.map;
  const pois = map?.pois;
  if (!pois?.length || !app.layers.pois) return [];
  const ctx = view.ctx;
  const s = view.cam.s;
  const hidden = app.poiHidden;
  const W = view.W, H = view.H;
  const R = 6.5;
  const clusterBelow = 3; // px per metre: under this, dense categories group per cell
  const cell = s < 1.8 ? 56 : 44;
  const minis = [];
  const out = [];
  const singles = [];
  const buckets = new Map();
  for (const p of pois) {
    if (hidden.has(p.category)) continue;
    const [x, y] = view.toScreen(p.x, p.y);
    if (x < -30 || y < -30 || x > W + 30 || y > H + 30) continue;
    const st = poiStyle(p.category);
    if (st.dense && s < clusterBelow) {
      const key = `${Math.floor(x / cell)}:${Math.floor(y / cell)}`;
      let b = buckets.get(key);
      if (!b) buckets.set(key, (b = { list: [], sx: 0, sy: 0 }));
      b.list.push(p);
      b.sx += x;
      b.sy += y;
    } else singles.push({ p, x, y, st });
  }
  // clusters: a count badge; a cluster of one is just its marker
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const b of buckets.values()) {
    if (b.list.length === 1) {
      const p = b.list[0];
      minis.push({ p, x: b.sx, y: b.sy, st: poiStyle(p.category) });
      continue;
    }
    const x = b.sx / b.list.length, y = b.sy / b.list.length;
    const counts = new Map();
    for (const p of b.list) counts.set(p.category, (counts.get(p.category) ?? 0) + 1);
    const top = [...counts.entries()].sort((a, c) => c[1] - a[1])[0][0];
    const text = String(b.list.length);
    ctx.font = `700 10.5px ${FONT}`;
    const w = Math.max(17, ctx.measureText(text).width + 9), h = 15;
    pill(ctx, x - w / 2, y - h / 2, w, h, 7.5);
    ctx.fillStyle = "rgba(11,17,24,0.9)";
    ctx.fill();
    ctx.lineWidth = 1.6;
    ctx.strokeStyle = poiStyle(top).color;
    ctx.stroke();
    ctx.fillStyle = "#c9d4e2";
    ctx.fillText(text, x, y + 0.5);
    out.push({ kind: "poicluster", key: `${Math.round(x)}:${Math.round(y)}`, ids: b.list.map((p) => p.id), counts, x, y, r: w / 2 + 3 });
  }
  for (const m of minis) {
    ctx.beginPath();
    ctx.arc(m.x, m.y, 4.2, 0, Math.PI * 2);
    ctx.fillStyle = "#0b1118";
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = m.st.color;
    ctx.stroke();
    out.push({ kind: "poi", id: m.p.id, x: m.x, y: m.y, r: 9 });
  }
  // single markers, least important first so partners and toilets end on top
  singles.sort((a, b) => b.st.prio - a.st.prio);
  for (const m of singles) {
    const { p, x, y, st } = m;
    const r = st.filled ? R + 1 : R;
    ctx.beginPath();
    ctx.arc(x, y, r + 1.8, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(4,6,10,0.85)";
    ctx.fill();
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = st.filled ? st.color : "#0b1118";
    ctx.fill();
    if (!st.filled) {
      ctx.lineWidth = 1.8;
      ctx.strokeStyle = st.color;
      ctx.stroke();
    }
    const g = poiGlyph(p);
    ctx.font = `800 ${g.length > 1 ? 7 : 9}px ${FONT}`;
    ctx.fillStyle = st.filled ? "#12060c" : st.color;
    ctx.fillText(g, x, y + 0.5);
    out.push({ kind: "poi", id: p.id, x, y, r: r + 5 });
  }
  // labels when zoomed in: partners, toilets, medical and attractions first; no overlaps
  const showAll = s >= 4;
  const showKey = s >= 2.2;
  if (app.layers.labels && (showAll || showKey)) {
    ctx.font = `600 12px ${FONT}`;
    ctx.textAlign = "start";
    ctx.lineJoin = "round";
    const placed = [];
    const cand = singles.filter((m) => showAll || m.st.prio <= 3).sort((a, b) => a.st.prio - b.st.prio);
    for (const m of cand) {
      const text = m.p.name;
      const w = ctx.measureText(text).width;
      const opts = [[m.x + 10, m.y], [m.x - 10 - w, m.y]];
      for (const [lx, ly] of opts) {
        const rect = [lx - 2, ly - 8, lx + w + 2, ly + 8];
        if (placed.some((q) => rect[0] < q[2] && rect[2] > q[0] && rect[1] < q[3] && rect[3] > q[1])) continue;
        placed.push(rect);
        ctx.lineWidth = 3.5;
        ctx.strokeStyle = "rgba(4,6,10,0.9)";
        ctx.strokeText(text, lx, ly);
        ctx.fillStyle = m.st.filled ? "#ffc2e0" : "#d6dee8";
        ctx.fillText(text, lx, ly);
        break;
      }
    }
  }
  ctx.textAlign = "start";
  return out;
}

function pill(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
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
      ? list.slice(0, 200).map((p) => `<button class="poi-row ${p.id === sel ? "sel" : ""}" data-poi="${esc(p.id)}">${poiIcon(p.category, 18, poiGlyph(p))}<span class="poi-name">${esc(p.name)}${p.legend ? ` <span class="dim">${esc(p.legend)}</span>` : ""}</span><span class="poi-zone">${esc(app.poiZoneName(p))}</span></button>`).join("")
      : `<div class="note">Niciun punct nu se potrivește.</div>`;
  }
}
