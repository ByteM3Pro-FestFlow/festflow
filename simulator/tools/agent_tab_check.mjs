// Checks of the Agent tab's logic (`ui/agent.js`); needs no server and no browser.
//
//   node tools/agent_tab_check.mjs
//
// Better / worse / equal for every score row (nulls and zero baselines included), the
// Romanian number and time formats, which moment is in progress at a given time, the
// commands list cut at 30, the link's state, and what the tab renders in each state of
// `status.agent` (PROTOCOL.md, „Agentul de operațiuni”).

import {
  ROWS, MARK, compare, fmtNumber, fmtMinSec, fmtCell, currentMoment, momentState,
  visibleCommands, linkState, renderAgent, OFF_TEXT, NOT_COMPARABLE_TEXT, EMPTY_COMMANDS_TEXT,
} from "../src/festflow_sim/ui/agent.js";

const problems = [];
function check(cond, msg) {
  console.log(cond ? "ok  " : "FAIL", msg);
  if (!cond) problems.push(msg);
}
function eq(got, want, msg) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  check(ok, ok ? msg : `${msg}: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`);
}

const row = (key) => ROWS.find((r) => r.key === key);

// ---------------------------------------------------------------- the rows
eq(ROWS.map((r) => r.key), [
  "coverage_mean", "uncovered_staff_minutes", "max_gate_wait_seconds", "gate_queue_person_minutes",
  "incidents_resolved", "incidents_failed", "mean_response_seconds", "stand_served", "stand_abandoned", "moves",
], "the nine rows of the card, incidents split in resolved and lost");
eq(ROWS.filter((r) => r.better === "higher").map((r) => r.key), ["coverage_mean", "incidents_resolved", "stand_served"],
  "higher is better for coverage, resolved and served");
eq(ROWS.filter((r) => r.better === null).map((r) => r.key), ["moves"], "moves is never marked");

// ---------------------------------------------------------------- better / worse / equal
const cases = [
  ["coverage_mean", 0.95, 0.9, "better"],
  ["coverage_mean", 0.9, 0.95, "worse"],
  ["coverage_mean", 0.9251, 0.9249, "equal"], // the same at what is shown: 92,5 %
  ["uncovered_staff_minutes", 3.0, 10.0, "better"],
  ["uncovered_staff_minutes", 10.04, 10.0, "equal"],
  ["uncovered_staff_minutes", 0, 0, "equal"],
  ["max_gate_wait_seconds", 240, 120, "worse"],
  ["max_gate_wait_seconds", 0, 0, "equal"],
  ["gate_queue_person_minutes", 12.4, 0, "worse"], // a zero baseline
  ["gate_queue_person_minutes", 0, 0, "equal"],
  ["incidents_resolved", 3, 0, "better"],
  ["incidents_resolved", 0, 0, "equal"],
  ["incidents_failed", 1, 0, "worse"],
  ["incidents_failed", 0, 2, "better"],
  ["mean_response_seconds", 80, 95, "better"],
  ["mean_response_seconds", null, 95, null], // no response yet
  ["mean_response_seconds", 80, undefined, null], // the baseline has none yet
  ["mean_response_seconds", null, null, null],
  ["stand_served", 1200, 1100, "better"],
  ["stand_served", null, 1100, null], // hidden: under 10
  ["stand_abandoned", 40, 50, "better"],
  ["stand_abandoned", 0, 0, "equal"],
  ["moves", 30, 10, null],
];
for (const [key, live, ref, want] of cases) eq(compare(row(key), live, ref), want, `${key}: ${live} vs ${ref} -> ${want}`);
eq(MARK, { better: "▲", worse: "▼", equal: "=" }, "the marks");

// ---------------------------------------------------------------- formats
eq(fmtNumber(1234567.5, 1), "1.234.567,5", "thousands with a dot, decimals with a comma");
eq(fmtNumber(0, 0), "0", "zero");
eq(fmtNumber(null), "—", "null is a dash");
eq(fmtMinSec(0), "0:00", "0 s");
eq(fmtMinSec(65), "1:05", "65 s");
eq(fmtMinSec(3725), "62:05", "over an hour stays in minutes");
eq(fmtMinSec(59.6), "1:00", "rounded to the second");
eq(fmtMinSec(null), "—", "null");
eq(fmtCell(row("coverage_mean"), 0.925), "92,5 %", "coverage in percent, decimal comma");
eq(fmtCell(row("coverage_mean"), 1), "100,0 %", "full coverage");
eq(fmtCell(row("uncovered_staff_minutes"), 1234.56), "1.234,6", "person-minutes, one decimal");
eq(fmtCell(row("max_gate_wait_seconds"), 245), "4:05", "the longest wait in min:s");
eq(fmtCell(row("gate_queue_person_minutes"), 12345.4), "12.345", "gate person-minutes, whole");
eq(fmtCell(row("mean_response_seconds"), 95), "95 s", "response time in seconds");
eq(fmtCell(row("mean_response_seconds"), null), "—", "no response yet");
eq(fmtCell(row("stand_served"), null), "sub 10", "a hidden visitor count");
for (const key of ["stand_served", "stand_abandoned"]) {
  eq(fmtCell(row(key), undefined), "sub 10", `${key} left out of the picture (1 to 9): under 10`);
  eq(compare(row(key), undefined, 120), null, `${key} left out: no mark`);
  eq(compare(row(key), 120, undefined), null, `${key} left out of the baseline: no mark`);
}
eq(fmtCell(row("mean_response_seconds"), undefined), "—", "a missing response time is a dash, not „sub 10”");
eq(fmtCell(row("stand_served"), 0), "0", "zero visitors is shown");
eq(fmtCell(row("moves"), 1500), "1.500", "moves");

// ---------------------------------------------------------------- moments
const moments = [
  { id: "a", title: "Deschiderea", text: "", start_t: 0, end_t: 1800 },
  { id: "b", title: "Valul", text: "", start_t: 3600, end_t: 5400 },
  { id: "c", title: "Urgența", text: "", start_t: 5000, end_t: 6000 },
];
eq(currentMoment(moments, 100), 0, "at 100 s the first is in progress");
eq(currentMoment(moments, 1800), -1, "at its end a moment is over");
eq(currentMoment(moments, 2000), -1, "between moments: none");
eq(currentMoment(moments, 5100), 2, "overlapping: the one that started last");
eq(currentMoment([], 100), -1, "no moments");
eq(currentMoment(undefined, 100), -1, "moments missing");
eq(moments.map((m) => momentState(m, 3700)), ["past", "current", "future"], "past, current, future at 3700 s");

// ---------------------------------------------------------------- commands
const many = Array.from({ length: 40 }, (_, i) => ({ seq: i + 1, t: i * 30, issuer: i % 2 ? "agent" : "human", kind: "set_gate_lanes", text: `Comanda ${i + 1}`, status: i % 5 ? "applied" : "refused", code: i % 5 ? null : "unknown_place", decision: null }));
const shown = visibleCommands(many);
eq(shown.length, 30, "the list is cut at 30");
eq([shown[0].seq, shown[29].seq], [40, 11], "newest first, whatever order they came in");
eq(visibleCommands(undefined), [], "no list: nothing");

// ---------------------------------------------------------------- link
eq(linkState({ ok: true, error: null, last_picture_age_s: 0.4 }), { text: "conectat", cls: "good" }, "link ok");
eq(linkState({ ok: false, error: null, last_picture_age_s: 42.3 }), { text: "fără răspuns de 42 s", cls: "bad" }, "no picture for a while");
eq(linkState({ ok: false, error: "Livrarea spre API: refuzat", last_picture_age_s: 2 }), { text: "Livrarea spre API: refuzat", cls: "bad" }, "the error itself");
eq(linkState({ ok: false, error: null, last_picture_age_s: null }), { text: "niciun tablou trimis încă", cls: "warn" }, "before the first picture");

// ---------------------------------------------------------------- units, once
eq(ROWS.filter((r) => r.unit).map((r) => `${r.key}:${r.unit}`), ["max_gate_wait_seconds:min:s"], "only the wait row has its unit in the label; the others carry it in the cells");

// ---------------------------------------------------------------- rendering
const ctx = { localTime: (t) => `T${t}`, moments, t: 3700 };
const totals = (k) => ({ coverage_mean: 0.9 + k, uncovered_staff_minutes: 10 - 20 * k, max_gate_wait_seconds: 120, gate_queue_person_minutes: 300, incidents_resolved: 2, incidents_failed: 1, stand_served: 900, stand_abandoned: 40, entered: 4000, moves: 12 });
const full = {
  enabled: true, run_uid: "abc",
  link: { pictures_sent: 3, last_picture_age_s: 0.5, commands_applied: 1, commands_refused: 1, ok: true, error: null },
  backend: { mode: "autonomous", status: "running", available: true, paused_reason: null },
  commands: [
    { seq: 2, t: 600, issuer: "human", kind: "set_gate_lanes", text: "Poarta X: refuzat", status: "refused", code: "unknown_place", decision: "1234abcd" },
    { seq: 1, t: 300, issuer: "agent", kind: "set_gate_lanes", text: "Acces rapid Vest: 3 culoare de bază", status: "applied", code: null, decision: null },
  ],
  score: {
    now: { coverage: 0.8, needs_open: 2, staff_shortfall: 3, incidents_open: 1 },
    live: totals(0.05),
    baselines: { no_dispatcher: totals(-0.2), dispatcher_only: totals(0) },
  },
};
const html = renderAgent(full, ctx);
for (const s of ["Fără dispecer", "Doar dispecer", "Acum", "autonom", "rulează", "conectat", "Acces rapid Vest", "unknown_place", "refuzată", "agent", "om", "T600", "Acoperire acum", "Posturi descoperite", "Oameni lipsă", "Incidente deschise", "Valul"]) {
  check(html.includes(s), `full render shows „${s}”`);
}
check((html.match(/class="mark good"/g) ?? []).length >= 2, "better marks in the good colour");
check(html.includes("is-current") && html.includes("is-past"), "the current moment highlighted, the past dimmed");
check(!/<button|<input|<select|data-act/.test(html), "the tab has no controls");

const off = renderAgent({ enabled: false }, ctx);
eq(off.replace(/<[^>]+>/g, "").trim(), OFF_TEXT, "feed off: one sentence and nothing else");
eq(OFF_TEXT, "Fluxul operațional este oprit. Pornește simulatorul cu --publish --operations.", "the off sentence");
eq(renderAgent(undefined, ctx).replace(/<[^>]+>/g, "").trim(), OFF_TEXT, "an old server without status.agent: as off");

const bare = renderAgent({ ...full, backend: undefined, commands: [], score: { now: full.score.now, live: full.score.live } }, { ...ctx, moments: undefined });
check(bare.includes("fără agent pe server"), "no backend agent: said so");
check(bare.includes(NOT_COMPARABLE_TEXT), "no baselines: says why");
check(!bare.includes("Fără dispecer") && !bare.includes("Doar dispecer") && bare.includes("Acum"), "no baselines: only „Acum”");
check(bare.includes(EMPTY_COMMANDS_TEXT), "no commands: the empty state");
check(!bare.includes("Momente"), "no moments: no section");
check(!/class="mark/.test(bare), "no baselines: no marks");

const paused = renderAgent({ ...full, backend: { mode: "supervised", status: "paused", available: true, paused_reason: "Modelul nu răspunde." } }, ctx);
check(paused.includes("supervizat") && paused.includes("în pauză") && paused.includes("Modelul nu răspunde."), "paused: mode, status and why");
const odd = renderAgent({ ...full, backend: { mode: "experimental", status: "thinking", available: false, paused_reason: null } }, ctx);
check(odd.includes("experimental") && odd.includes("thinking"), "unknown values are shown as text");
const evil = renderAgent({ ...full, commands: [{ ...full.commands[0], text: "<img src=x onerror=1>" }] }, ctx);
check(!evil.includes("<img"), "command text is escaped");
const { stand_served: _s, stand_abandoned: _a, ...withoutSmall } = totals(0);
const absent = renderAgent({ ...full, score: { ...full.score, live: { ...full.score.live, stand_served: undefined }, baselines: { no_dispatcher: withoutSmall, dispatcher_only: { ...withoutSmall, stand_served: null } } } }, ctx);
const servedRow = absent.split("<tr>").find((r) => r.includes("Serviți la standuri")) ?? "";
check((servedRow.match(/sub 10/g) ?? []).length === 3 && !servedRow.includes("mark"), "visitor counts left out or null: „sub 10” in all three columns, no mark");
const abandonedRow = absent.split("<tr>").find((r) => r.includes("Au renunțat la standuri")) ?? "";
check((abandonedRow.match(/sub 10/g) ?? []).length === 2 && !abandonedRow.includes("mark"), "left out of both baselines: „sub 10” there, no mark");
const tiles = renderAgent({ ...full, score: { ...full.score, now: { ...full.score.now, coverage: 1 } } }, ctx);
check(tiles.includes(">100 %<") && !tiles.includes(">100,0 %<"), "the instant coverage tile in whole percent: „100 %”");
check(!/\(%\)|\(s\)/.test(html), "no „(%)” or „(s)” in the labels: the cells carry the unit");
check(html.includes("(min:s)"), "the wait row keeps „(min:s)”");
const noScore = renderAgent({ ...full, score: undefined }, ctx);
check(noScore.includes("Niciun tablou construit încă"), "no picture yet: said so");

if (problems.length) {
  console.error(`\n${problems.length} problem(s)`);
  process.exit(1);
}
console.log("\nall good");
