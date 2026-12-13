// Smoke test for the control-room protocol, using the UI's own decoder and reducers.
//
//   node tools/ui_smoke.mjs [ws://127.0.0.1:8765/ws] [--agent=full|off]
//
// Checks: hello, a status, a binary frame that decodes consistently, one inspect
// round trip (agent if any dots, else the first zone), staff (flag bit 2 and the
// inspect fields the Personal tab uses), the optional dispatcher / challenges
// messages when the server sends them, the points of interest in hello.map when
// present, series, the Agent tab rendered from status.agent, and that the page files are
// served. `--agent=full` requires the tab's three score columns and one applied and one
// refused command (the mock sends them); `--agent=off` requires the off-state sentence.
// Exits non-zero on failure.

import { decodeFrame, FLAG } from "../src/festflow_sim/ui/protocol.js";
import { createState, reduce, applyFrame, watchData } from "../src/festflow_sim/ui/store.js";
import { Connection } from "../src/festflow_sim/ui/net.js";
import { localTime } from "../src/festflow_sim/ui/protocol.js";
import { renderAgent, visibleCommands, OFF_TEXT } from "../src/festflow_sim/ui/agent.js";

const args = process.argv.slice(2);
const url = args.find((a) => !a.startsWith("--")) || "ws://127.0.0.1:8765/ws";
const expectAgent = (args.find((a) => a.startsWith("--agent=")) ?? "").slice("--agent=".length);
const state = createState();
const seen = { hello: false, status: false, frame: false, log: 0, unknown: [] };
const problems = [];
let done = false;

function fail(msg) {
  problems.push(msg);
  console.error("FAIL", msg);
}
function ok(msg) {
  console.log("ok  ", msg);
}
function check(cond, msg) {
  if (cond) ok(msg);
  else fail(msg);
  return cond;
}

const waiters = [];
function waitFor(pred, what, ms = 8000) {
  return new Promise((resolve, reject) => {
    if (pred()) return resolve();
    const w = { pred, resolve };
    waiters.push(w);
    setTimeout(() => {
      const i = waiters.indexOf(w);
      if (i >= 0) {
        waiters.splice(i, 1);
        reject(new Error(`timeout waiting for ${what}`));
      }
    }, ms);
  });
}
function poke() {
  for (let i = waiters.length - 1; i >= 0; i--) {
    if (waiters[i].pred()) {
      const [w] = waiters.splice(i, 1);
      w.resolve();
    }
  }
}

const conn = new Connection(url, {
  onJson(msg) {
    const kind = reduce(state, msg);
    if (kind === "hello") seen.hello = true;
    else if (kind === "status") seen.status = true;
    else if (kind === "log") seen.log += msg.entries?.length ?? 0;
    else if (kind === "unknown") seen.unknown.push(msg.type);
    poke();
  },
  onBinary(buf) {
    try {
      const f = decodeFrame(buf);
      if (!seen.frame) {
        seen.frame = true;
        seen.firstFrame = f;
      }
      applyFrame(state, f, Date.now());
    } catch (e) {
      fail(`frame decode: ${e.message}`);
    }
    poke();
  },
  onState(s) {
    if (s === "waiting" && !done) fail(`connection to ${url} failed or closed`);
  },
});

async function httpCheck() {
  const base = url.replace(/^ws/, "http").replace(/\/ws$/, "");
  for (const p of ["/", "/app.js", "/style.css", "/protocol.js", "/store.js", "/sensors.js", "/standqueue.js", "/unitview.js", "/theme.js", "/agent.js", "/tokens.css", "/fonts/Inter-Regular.ttf"]) {
    try {
      const r = await fetch(base + p);
      const ct = r.headers.get("content-type") || "";
      check(r.ok, `GET ${p} -> ${r.status} (${ct})`);
      if (p.endsWith(".js") && r.ok && !/javascript/.test(ct)) {
        fail(`GET ${p}: content-type ${ct} (browsers refuse ES modules unless JavaScript)`);
      }
    } catch (e) {
      fail(`GET ${p}: ${e.message}`);
    }
  }
}

async function run() {
  conn.connect();
  await waitFor(() => seen.hello, "hello");
  const h = state.hello;
  check(h.protocol === 1, `hello.protocol = ${h.protocol}`);
  check(state.map.zones.length > 0, `hello.map: ${state.map.zones.length} zones, ${state.map.gates.length} gates, ${state.map.paths.length} paths, perimeter ${state.map.perimeter.length} pts`);
  check(state.map.paths.length === (h.map.paths?.length ?? 0), "every path resolves to known nodes");
  const badIdx = state.map.zones.filter((z, i) => typeof z.index !== "number");
  check(badIdx.length === 0, "every zone has a numeric index");
  check(!!h.clock?.start_iso, `hello.clock.start_iso = ${h.clock?.start_iso}`);
  check(Array.isArray(h.settings), `hello.settings: ${h.settings?.length} (${h.settings?.filter((s) => s.live).length} live)`);
  for (const s of h.settings ?? []) {
    if (!["number", "bool", "select"].includes(s.type)) fail(`setting ${s.key}: unknown type ${s.type}`);
    if (s.type === "select" && !Array.isArray(s.options)) fail(`setting ${s.key}: select without options`);
  }
  check(Array.isArray(h.scenarios), `hello.scenarios: ${(h.scenarios ?? []).map((s) => s.id).join(", ")}`);
  check(Array.isArray(h.lineup), `hello.lineup: ${h.lineup?.length} performances`);
  check(Array.isArray(h.staff_roles), `hello.staff_roles: ${h.staff_roles?.length}`);

  conn.send({ cmd: "subscribe", fps: 10, reported: true });
  await waitFor(() => seen.status, "status");
  const st = state.status;
  check(typeof st.t === "number", `status.t = ${st.t}`);
  check(!!st.clock && typeof st.clock.running === "boolean", `status.clock running=${st.clock?.running} speed=${st.clock?.speed} local=${st.clock?.local}`);
  check(!!st.totals && typeof st.totals.inside === "number", `status.totals.inside = ${st.totals?.inside}`);
  check(Array.isArray(st.zones), `status.zones: ${st.zones?.length}`);
  check(Array.isArray(st.gates), `status.gates: ${st.gates?.length}`);
  check(!!st.consistency, `status.consistency ok=${st.consistency?.ok} (${st.consistency?.checks?.length} checks)`);
  for (const c of st.consistency?.checks ?? []) if (!c.ok) console.warn("warn consistency check failing:", c.id, c.detail);
  const unknownZones = (st.zones ?? []).filter((z) => !state.map.zoneById.has(z.id));
  check(unknownZones.length === 0, "status.zones ids all known from hello");

  await waitFor(() => seen.frame && state.frame?.hasReported, "a binary frame with reported positions", 6000).catch((e) => {
    if (!seen.frame) throw e;
    fail("subscribe reported:true did not produce frames with bit 0 set");
  });
  const f = state.frame;
  check(f.ids.length === f.n && f.pos.length === 2 * f.n && f.attrs.length === 4 * f.n, `frame n=${f.n}, ${f.bytes} bytes, t=${f.t}`);
  const expected = 16 + 12 * f.n + (f.hasReported ? 4 * f.n : 0);
  check(f.bytes === expected, `frame byte length ${f.bytes} == ${expected}`);
  let badZone = 0, badState = 0, outOfMap = 0;
  const W = state.map.width * 10 + 500, H = state.map.height * 10 + 500;
  for (let i = 0; i < f.n; i++) {
    const zi = f.attrs[4 * i + 2];
    const s = f.attrs[4 * i + 1];
    if (zi !== 255 && !state.map.zoneByIndex.has(zi)) badZone++;
    if (s < 1 || s > 5) badState++;
    const x = f.pos[2 * i], y = f.pos[2 * i + 1];
    if (x < -500 || y < -500 || x > W || y > H) outOfMap++;
  }
  check(badZone === 0, `frame zone indexes known (${badZone} bad)`);
  check(badState === 0, `frame states in 1..5 (${badState} bad)`);
  check(outOfMap === 0, `frame positions inside the map box (${outOfMap} outside)`);
  if (f.hasReported) {
    let withRep = 0;
    for (let i = 0; i < f.n; i++) if (f.reported[2 * i] !== -32768) withRep++;
    ok(`reported positions: ${withRep}/${f.n}`);
  }
  const ticket = Array.from({ length: f.n }, (_, i) => f.attrs[4 * i] & FLAG.TICKET).filter(Boolean).length;
  ok(`ticket holders in frame: ${ticket}/${f.n}`);

  // inspect round trip
  const target = f.n > 0 ? { agent: f.ids[0] } : { zone: state.map.zones[0].id };
  const insp = await conn.request({ cmd: "inspect", target });
  check(insp.type === "inspect" && insp.data && typeof insp.data === "object", `inspect ${JSON.stringify(target)} -> kind=${insp.data?.kind}`);
  if (target.agent != null) check(insp.data.id === target.agent, `inspect agent id matches (${insp.data.id})`);
  const zinsp = await conn.request({ cmd: "inspect", target: { zone: state.map.zones[0].id } });
  check(zinsp.data?.kind === "zone", `inspect zone -> ${zinsp.data?.kind}, people=${zinsp.data?.people}`);

  // watch shows up in the next status
  conn.send({ cmd: "watch", target: { zone: state.map.zones[0].id } });
  const before = state.status;
  await waitFor(() => state.status !== before && state.status?.watch, "status with watch", 4000).catch(() => fail("status.watch not filled after watch"));
  const wd = watchData(state.status?.watch);
  if (wd) check(wd.kind === "zone", `status.watch data kind=${wd.kind}`);
  conn.send({ cmd: "watch", target: null });

  const ser = await conn.request({ cmd: "series" });
  check(ser.type === "series" && Array.isArray(ser.keys) && ser.data, `series: ${ser.keys?.length} keys, step ${ser.step_s}s, ${ser.data?.inside?.length ?? 0} points`);

  // a harmless command that must come back ok
  const okr = await conn.request({ cmd: "subscribe", fps: 10, reported: false });
  check(okr.type === "ok", `subscribe -> ${okr.type}`);
  try {
    await conn.request({ cmd: "definitely-not-a-command" }, 3000);
    console.warn("warn unknown command did not produce an error");
  } catch (e) {
    ok(`unknown command -> error "${e.message}"`);
  }

  agentChecks();
  await staffChecks();
  await dispatcherChecks();
  poiChecks();

  check(seen.unknown.length === 0, `no unknown message types (${seen.unknown.join(", ")})`);
  ok(`log entries received: ${seen.log}`);
  await httpCheck();
}

/** Staff on the map: flag bit 2 matches totals.staff; inspect has the fields the Personal tab uses. */
async function staffChecks() {
  const f = state.frame;
  const ids = [];
  for (let i = 0; i < f.n; i++) if (f.attrs[4 * i] & FLAG.STAFF) ids.push(f.ids[i]);
  const total = state.status?.totals?.staff;
  if (typeof total === "number") check(ids.length === total, `staff in frame (flag bit 2) = ${ids.length}, totals.staff = ${total}`);
  if (!ids.length) {
    ok("no staff on the map: staff inspect not checked");
    return;
  }
  const roles = new Set((state.hello.staff_roles ?? []).map((r) => r.id));
  const d = (await conn.request({ cmd: "inspect", target: { agent: ids[0] } })).data;
  check(d?.role === "staff", `inspect staff #${ids[0]} -> role=${d?.role}`);
  check(roles.has(d?.staff_role), `staff_role "${d?.staff_role}" is one of hello.staff_roles`);
  check("post" in (d ?? {}) && "at_post" in (d ?? {}), `staff inspect has post=${JSON.stringify(d?.post)} at_post=${d?.at_post}`);
  check(typeof d?.label === "string" && d.label.length > 0, `staff label "${d?.label}"`);
}

/** The Agent tab, opened on the status the server sent: status.agent is always there. */
function agentChecks() {
  const agent = state.status?.agent;
  if (!check(agent && typeof agent === "object", `status.agent present (enabled=${agent?.enabled})`)) return;
  const ctx = { localTime: (t) => localTime(state.hello.clock, t), moments: state.hello.moments, t: state.status.t };
  const html = renderAgent(agent, ctx);
  const text = html.replace(/<[^>]+>/g, " ");
  check(!/<button|<input|<select/.test(html), "the Agent tab has no controls");
  if (agent.enabled !== true) {
    check(text.trim() === OFF_TEXT, `Agent tab, feed off: „${text.trim()}”`);
    if (expectAgent === "full") fail("status.agent is off, --agent=full wanted every part");
    return;
  }
  if (expectAgent === "off") fail("status.agent is on, --agent=off wanted the feed off");
  const l = agent.link ?? {};
  check(typeof agent.run_uid === "string" && agent.run_uid === (state.hello.run_uid ?? agent.run_uid), `status.agent.run_uid = ${agent.run_uid}`);
  check(["pictures_sent", "commands_applied", "commands_refused"].every((k) => Number.isInteger(l[k])) && typeof l.ok === "boolean", `status.agent.link: ${l.pictures_sent} pictures, ${l.commands_applied} applied, ${l.commands_refused} refused, ok=${l.ok}, error=${l.error}`);
  if (agent.backend) check(typeof agent.backend.mode === "string" && typeof agent.backend.status === "string", `status.agent.backend: ${agent.backend.mode} / ${agent.backend.status}`);
  else check(text.includes("fără agent pe server"), "no backend agent: the tab says so");
  const columns = ["Fără dispecer", "Doar dispecer", "Acum"].filter((c) => text.includes(c));
  if (agent.score?.baselines) check(columns.length === 3, `Agent tab: the three score columns (${columns.join(" | ")})`);
  else if (agent.score) check(text.includes("Acum") && columns.length === 1, "Agent tab: only „Acum”, no baselines");
  else ok("status.agent has no score yet");
  if (expectAgent === "full") check(!!agent.score?.baselines, "--agent=full: the score has baselines");
  const listed = visibleCommands(agent.commands);
  const applied = listed.filter((c) => c.status === "applied");
  const refused = listed.filter((c) => c.status === "refused");
  for (const c of [applied[0], refused[0]].filter(Boolean)) {
    const shows = html.includes(c.status === "refused" ? "refuzată" : "aplicată") && (!c.code || html.includes(c.code));
    check(shows, `Agent tab: a${c.status === "refused" ? " refused" : "n applied"} command (${c.issuer}, ${c.kind}${c.code ? `, ${c.code}` : ""}) renders`);
  }
  if (expectAgent === "full") check(applied.length > 0 && refused.length > 0, `--agent=full: one applied and one refused command (${applied.length} / ${refused.length})`);
  if (!listed.length) check(text.includes("Nicio comandă primită"), "Agent tab: the empty commands state");
  if (Array.isArray(state.hello.moments) && state.hello.moments.length) check(text.includes("Momente"), `Agent tab: ${state.hello.moments.length} moments`);
}

const POI_CATEGORIES = new Set(["toilet", "food", "drink", "shop", "activation", "attraction", "service", "medical"]);

/** hello.map.pois and hello.map.poi_categories: optional, checked when present. */
function poiChecks() {
  const m = state.hello.map;
  if (!Array.isArray(m.pois)) {
    ok("no hello.map.pois (layer hidden)");
    return;
  }
  const ids = new Set();
  const places = new Set([state.map.perimeterId, ...state.map.zones.map((z) => z.id)]);
  const [x0, y0, x1, y1] = state.map.bbox;
  let bad = 0;
  for (const p of m.pois) {
    const problems = [];
    if (!p.id || ids.has(p.id)) problems.push("id missing or repeated");
    ids.add(p.id);
    if (!p.name) problems.push("no name");
    if (!POI_CATEGORIES.has(p.category)) problems.push(`category ${p.category}`);
    if (typeof p.x !== "number" || typeof p.y !== "number" || p.x < x0 - 1 || p.x > x1 + 1 || p.y < y0 - 1 || p.y > y1 + 1) problems.push(`position ${p.x}, ${p.y} outside the map`);
    if (p.zone_id != null && !places.has(p.zone_id)) problems.push(`zone_id ${p.zone_id} unknown`);
    if (problems.length) {
      bad++;
      if (bad <= 5) fail(`poi ${p.id}: ${problems.join(", ")}`);
    }
  }
  check(bad === 0, `hello.map.pois: ${m.pois.length} points, ids unique, categories known, positions on the map (${bad} bad)`);
  check(state.map.pois.length === m.pois.length, `every point of interest reaches the page (${state.map.pois.length})`);
  if (Array.isArray(m.poi_categories)) {
    const counts = new Map();
    for (const p of m.pois) counts.set(p.category, (counts.get(p.category) ?? 0) + 1);
    const wrong = m.poi_categories.filter((c) => !POI_CATEGORIES.has(c.id) || !c.label || c.count !== (counts.get(c.id) ?? 0));
    check(wrong.length === 0, `hello.map.poi_categories: ${m.poi_categories.map((c) => `${c.id} ${c.count}`).join(", ")} (counts match the points)`);
  } else ok("no hello.map.poi_categories (labels from the page)");
  for (const q of ["red bull", "toaleta", "kfc"]) {
    const n = state.map.pois.filter((p) => q.split(" ").every((w) => p.search.includes(w))).length;
    check(n > 0, `search "${q}" finds ${n} point(s)`);
  }
}

const FIELD_TYPES = new Set(["number", "bool", "select", "zone", "gate", "place"]);
const STAFF_STATES = new Set(["post", "moving", "patrol", "responding", "working"]);
const CHALLENGE_STATES = new Set(["open", "responding", "working", "resolved", "failed"]);

/** Optional parts of the protocol: checked only when the server sends them. */
async function dispatcherChecks() {
  const h = state.hello;
  const st = state.status;
  const disp = (h.settings ?? []).find((s) => s.key === "dispatcher");
  if (disp) check(disp.type === "bool" && disp.live === true, `setting dispatcher: type=${disp.type} live=${disp.live}`);
  else ok("no dispatcher setting (toggle hidden)");

  if (Array.isArray(h.challenges)) {
    check(h.challenges.length > 0, `hello.challenges: ${h.challenges.map((c) => c.kind).join(", ")}`);
    for (const c of h.challenges) {
      if (!c.kind || !c.label || !Array.isArray(c.fields)) fail(`challenge ${JSON.stringify(c).slice(0, 80)}: needs kind, label, fields`);
      for (const fl of c.fields ?? []) {
        if (!fl.key || !FIELD_TYPES.has(fl.type)) fail(`challenge ${c.kind} field ${fl.key}: unknown type ${fl.type}`);
        if (fl.type === "select" && !Array.isArray(fl.options)) fail(`challenge ${c.kind} field ${fl.key}: select without options`);
      }
    }
  } else ok("no hello.challenges (challenge section hidden)");

  const sf = st.staffing;
  if (sf) {
    check(Array.isArray(sf.staff) && Array.isArray(sf.needs), `status.staffing: ${sf.staff?.length} staff, ${sf.needs?.length} needs, ${sf.decisions?.length ?? 0} decisions`);
    const frameIds = new Set();
    const f = state.frame;
    for (let i = 0; i < f.n; i++) if (f.attrs[4 * i] & FLAG.STAFF) frameIds.add(f.ids[i]);
    const bad = (sf.staff ?? []).filter((s) => !STAFF_STATES.has(s.state) || s.post == null || typeof s.post.kind !== "string");
    check(bad.length === 0, `staffing.staff states and posts well formed (${bad.length} bad)`);
    const missing = (sf.staff ?? []).filter((s) => !frameIds.has(s.id)).length;
    if (missing) console.warn(`warn ${missing} staffing.staff ids not in the last frame (frames and status are not in lockstep)`);
    const needBad = (sf.needs ?? []).filter((n) => n.shortfall !== Math.max(0, n.required - n.present - n.en_route));
    check(needBad.length === 0, `needs: shortfall = max(0, required − present − en_route) (${needBad.length} bad)`);
    if (sf.score) check(typeof sf.score.coverage === "number", `staffing.score.coverage = ${sf.score.coverage}`);
  } else ok("no status.staffing (Personal tab uses frames + inspect)");

  if (Array.isArray(st.challenges)) {
    const bad = st.challenges.filter((c) => !CHALLENGE_STATES.has(c.state) || typeof c.x !== "number" || typeof c.y !== "number");
    check(bad.length === 0, `status.challenges: ${st.challenges.length}, states and x/y well formed (${bad.length} bad)`);
  } else ok("no status.challenges");

  // start a challenge, see it in a status, clear it
  const kind = (h.challenges ?? []).find((c) => (c.fields ?? []).every((fl) => fl.type !== "gate" && fl.type !== "zone" && fl.type !== "select"));
  if (kind) {
    const msg = { cmd: "challenge", kind: kind.kind };
    for (const fl of kind.fields ?? []) {
      if (fl.type === "place") msg.zone = state.map.zones[0].id;
      else if (fl.default !== undefined) msg[fl.key] = fl.default;
    }
    const r = await conn.request(msg);
    const id = r.result?.challenge_id;
    check(r.type === "ok" && id != null, `challenge ${kind.kind} -> challenge_id ${id}`);
    await waitFor(() => (state.status?.challenges ?? []).some((c) => c.id === id), `challenge #${id} in status.challenges`, 4000).then(
      () => ok(`challenge #${id} shows up in status.challenges`),
      (e) => fail(e.message),
    );
    const c = await conn.request({ cmd: "challenge_clear", id });
    check(c.type === "ok", `challenge_clear #${id} -> ${c.type}`);
  }
  if (sf?.staff?.length) {
    const rel = await conn.request({ cmd: "staff", action: "release", ids: [sf.staff[0].id] });
    check(rel.type === "ok", `staff release -> ${rel.type}`);
  }
}

const hard = setTimeout(() => {
  fail("overall timeout");
  finish();
}, 30000);

function finish() {
  done = true;
  clearTimeout(hard);
  conn.close();
  if (problems.length) {
    console.error(`\n${problems.length} problem(s)`);
    process.exit(1);
  }
  console.log("\nall good");
  process.exit(0);
}

run().then(finish, (e) => {
  fail(e.message);
  finish();
});
