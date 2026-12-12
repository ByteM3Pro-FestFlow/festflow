// Client state and message reducers. No DOM: also runs under Node.

const LOG_CAP = 1500;

export function createState() {
  return {
    hello: null,
    runId: null,
    map: null,
    status: null,
    settingsDefs: [],
    settings: {},
    log: [],
    logSeqs: new Set(),
    series: null,
    frame: null, // current decoded frame
    prevFrame: null,
    prevIndex: null, // Int32Array: cur index -> prev index, -1 if new
    frameArrival: 0,
    frameInterval: 100,
    frameCount: 0,
    lastError: null,
  };
}

function num(v, d = 0) {
  const n = Number(v);
  return Number.isFinite(n) ? n : d;
}

/** Normalise hello.map into lookup tables used by the renderer and panels. */
export function buildMap(m) {
  const map = {
    id: m?.id ?? "",
    name: m?.name ?? "",
    width: num(m?.width_m, 600),
    height: num(m?.height_m, 500),
    perimeter: m?.perimeter?.polygon ?? [],
    perimeterId: m?.perimeter?.id ?? "perimetru",
    perimeterName: m?.perimeter?.name ?? "Perimetru",
    zones: [],
    zoneById: new Map(),
    zoneByIndex: new Map(),
    gates: [],
    gateById: new Map(),
    nodes: [],
    nodeById: new Map(),
    paths: [],
    pathById: new Map(),
    pois: [],
    poiById: new Map(),
    poiCategories: Array.isArray(m?.poi_categories) ? m.poi_categories.filter((c) => c && c.id) : [],
  };
  (m?.zones ?? []).forEach((z, i) => {
    const poly = z.polygon ?? [];
    const zone = {
      ...z,
      index: z.index ?? i,
      polygon: poly,
      centroid: z.centroid ?? polyCentroid(poly),
      bbox: polyBBox(poly),
    };
    map.zones.push(zone);
    map.zoneById.set(zone.id, zone);
    map.zoneByIndex.set(zone.index, zone);
  });
  for (const g of m?.gates ?? []) {
    map.gates.push(g);
    map.gateById.set(g.id, g);
  }
  for (const n of m?.nodes ?? []) {
    map.nodes.push(n);
    map.nodeById.set(n.id, n);
  }
  for (const g of map.gates) {
    if (!map.nodeById.has(g.id)) map.nodeById.set(g.id, { id: g.id, kind: "gate", x: g.x, y: g.y });
  }
  for (const p of m?.paths ?? []) {
    const a = map.nodeById.get(p.from);
    const b = map.nodeById.get(p.to);
    if (!a || !b) continue;
    const path = { ...p, id: p.id ?? `${p.from}--${p.to}`, ax: a.x, ay: a.y, bx: b.x, by: b.y };
    map.paths.push(path);
    map.pathById.set(path.id, path);
  }
  for (const p of Array.isArray(m?.pois) ? m.pois : []) {
    const x = Number(p?.x), y = Number(p?.y);
    if (!p || p.id == null || !Number.isFinite(x) || !Number.isFinite(y)) continue;
    const poi = { ...p, id: String(p.id), name: String(p.name ?? p.id), category: String(p.category ?? ""), x, y };
    // what the search box matches: name, brand, legend mark, category, without diacritics
    poi.search = [poi.name, p.brand, p.legend, p.legend_section, poi.category]
      .filter(Boolean).join(" ").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    map.pois.push(poi);
    map.poiById.set(poi.id, poi);
  }
  const pts = map.perimeter.length ? map.perimeter : [[0, 0], [map.width, map.height]];
  map.bbox = polyBBox(pts);
  return map;
}

export function polyBBox(poly) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const [x, y] of poly) {
    if (x < x0) x0 = x;
    if (y < y0) y0 = y;
    if (x > x1) x1 = x;
    if (y > y1) y1 = y;
  }
  if (!isFinite(x0)) return [0, 0, 0, 0];
  return [x0, y0, x1, y1];
}

export function polyCentroid(poly) {
  if (!poly.length) return [0, 0];
  let sx = 0, sy = 0;
  for (const [x, y] of poly) { sx += x; sy += y; }
  return [sx / poly.length, sy / poly.length];
}

export function pointInPoly(x, y, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [x1, y1] = poly[i];
    const [x2, y2] = poly[j];
    if ((y1 > y) !== (y2 > y) && x < x1 + ((y - y1) * (x2 - x1)) / (y2 - y1)) inside = !inside;
  }
  return inside;
}

export function segDist(px, py, ax, ay, bx, by) {
  const dx = bx - ax, dy = by - ay;
  const l2 = dx * dx + dy * dy;
  let u = l2 > 0 ? ((px - ax) * dx + (py - ay) * dy) / l2 : 0;
  u = Math.max(0, Math.min(1, u));
  return Math.hypot(px - (ax + u * dx), py - (ay + u * dy));
}

/**
 * Apply one JSON message. Returns the message type it was handled as
 * ("hello", "status", ... or "unknown"); never throws on unexpected shapes.
 */
export function reduce(state, msg) {
  if (!msg || typeof msg !== "object") return "unknown";
  switch (msg.type) {
    case "hello": {
      const fresh = createState();
      Object.assign(state, fresh);
      state.hello = msg;
      state.runId = msg.run_id ?? null;
      state.map = buildMap(msg.map);
      state.settingsDefs = Array.isArray(msg.settings) ? msg.settings : [];
      for (const s of state.settingsDefs) state.settings[s.key] = s.value;
      return "hello";
    }
    case "status": {
      if (state.runId != null && msg.run_id != null && msg.run_id !== state.runId) {
        // A status from an older run that raced a restart: ignore.
        return "stale";
      }
      state.status = msg;
      return "status";
    }
    case "log": {
      const entries = Array.isArray(msg.entries) ? msg.entries : [];
      for (const e of entries) {
        if (e == null) continue;
        if (e.seq != null) {
          if (state.logSeqs.has(e.seq)) continue;
          state.logSeqs.add(e.seq);
        }
        state.log.push(e);
      }
      state.log.sort((a, b) => (num(a.seq, 0) - num(b.seq, 0)) || (num(a.t) - num(b.t)));
      if (state.log.length > LOG_CAP) {
        const drop = state.log.splice(0, state.log.length - LOG_CAP);
        for (const e of drop) state.logSeqs.delete(e.seq);
      }
      return "log";
    }
    case "settings": {
      Object.assign(state.settings, msg.values ?? {});
      return "settings";
    }
    case "series": {
      state.series = msg;
      return "series";
    }
    case "inspect":
    case "ok":
    case "error":
      if (msg.type === "error") state.lastError = msg;
      return msg.type;
    default:
      return "unknown";
  }
}

/** Store a decoded frame and build the cur -> prev index used for interpolation. */
export function applyFrame(state, frame, nowMs) {
  const prev = state.frame;
  if (prev && nowMs - state.frameArrival > 5) {
    const dt = nowMs - state.frameArrival;
    // Smoothed estimate of the frame period, clamped to something sane.
    state.frameInterval = Math.max(30, Math.min(1000, state.frameInterval * 0.8 + dt * 0.2));
  }
  state.prevFrame = prev;
  state.frame = frame;
  state.frameArrival = nowMs;
  state.frameCount++;
  const n = frame.n;
  const idx = new Int32Array(n).fill(-1);
  if (prev) {
    const pids = prev.ids;
    const ids = frame.ids;
    let sameOrder = 0;
    const lim = Math.min(n, prev.n);
    for (let i = 0; i < lim; i++) if (ids[i] === pids[i]) { idx[i] = i; sameOrder++; }
    if (sameOrder < n) {
      const m = new Map();
      for (let i = 0; i < prev.n; i++) m.set(pids[i], i);
      for (let i = 0; i < n; i++) {
        if (idx[i] === -1) {
          const j = m.get(ids[i]);
          if (j !== undefined) idx[i] = j;
        }
      }
    }
  }
  state.prevIndex = idx;
  return frame;
}

/** status.watch may be the full inspect message or just its data. */
export function watchData(watch) {
  if (!watch || typeof watch !== "object") return null;
  if (watch.data && typeof watch.data === "object") return watch.data;
  if (watch.kind) return watch;
  return null;
}

/** Protocol target object for a selection. */
export function targetOf(sel) {
  if (!sel) return null;
  switch (sel.kind) {
    case "agent": return { agent: sel.id };
    case "group": return { group: sel.id };
    case "wave": return { wave: sel.id };
    case "zone": return { zone: sel.id };
    case "gate": return { gate: sel.id };
    case "path": return { path: sel.id };
    case "region": return { region: { x: sel.x, y: sel.y, r: sel.r } };
    case "poi": return { region: { x: sel.x, y: sel.y, r: sel.r ?? 15 } };
    default: return null;
  }
}

/** Does an inspect data object belong to the selection? */
export function dataMatches(sel, data) {
  if (!sel || !data) return false;
  if (sel.kind === "poi") return data.kind === "region";
  if (data.kind && data.kind !== sel.kind) return false;
  if (sel.kind === "region") return true;
  if (data.id == null) return true;
  return String(data.id) === String(sel.id);
}
