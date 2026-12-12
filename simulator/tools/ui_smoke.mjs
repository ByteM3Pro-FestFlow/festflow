// Smoke test for the control-room protocol, using the UI's own decoder and reducers.
//
//   node tools/ui_smoke.mjs [ws://127.0.0.1:8765/ws]
//
// Checks: hello, a status, a binary frame that decodes consistently, one inspect
// round trip (agent if any dots, else the first zone), series, and that the page
// files are served. Exits non-zero on failure.

import { decodeFrame, FLAG } from "../src/festflow_sim/ui/protocol.js";
import { createState, reduce, applyFrame, watchData } from "../src/festflow_sim/ui/store.js";
import { Connection } from "../src/festflow_sim/ui/net.js";

const url = process.argv[2] || "ws://127.0.0.1:8765/ws";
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
  for (const p of ["/", "/app.js", "/style.css", "/protocol.js", "/store.js"]) {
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

  check(seen.unknown.length === 0, `no unknown message types (${seen.unknown.join(", ")})`);
  ok(`log entries received: ${seen.log}`);
  await httpCheck();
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
