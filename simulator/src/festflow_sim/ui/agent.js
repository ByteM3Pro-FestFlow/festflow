// The Agent tab (PROTOCOL.md, „Agentul de operațiuni: status.agent”): is the operations
// agent connected, what did it or the operator order, did the world accept it, and is the
// evening going better than with the automatic dispatcher alone, or with nobody.
//
// View-only by design: nothing here sends a command, so a view-only connection sees
// exactly what a controlling one sees. Everything but `AgentTab` is pure and runs under
// Node (`tools/agent_tab_check.mjs`, `tools/ui_smoke.mjs`).

import { $, esc, fmt } from "./dom.js";

export const OFF_TEXT = "Fluxul operațional este oprit. Pornește simulatorul cu --publish --operations.";
export const NOT_COMPARABLE_TEXT = "Rularea nu este comparabilă cu reperele: setările diferă de ale scenariului.";
export const EMPTY_COMMANDS_TEXT = "Nicio comandă primită în această rulare.";
export const COMMANDS_MAX = 30;
export const MARK = { better: "▲", worse: "▼", equal: "=" };
const LINK_STALE_S = 30; // as the server's `link.ok`

/** The score's rows: `ScoreTotals` keys, Romanian labels, which way is better. A unit is
 *  said once: in the cells ("92,5 %", "70 s"), or in the label when the cells have none
 *  (the wait, in min:s). `visitors`: a count the picture leaves out between 1 and 9. */
export const ROWS = [
  { key: "coverage_mean", label: "Acoperire medie", better: "higher", kind: "pct" },
  { key: "uncovered_staff_minutes", label: "Minute-om neacoperite", better: "lower", digits: 1 },
  { key: "max_gate_wait_seconds", label: "Cea mai lungă așteptare la porți", unit: "min:s", better: "lower", kind: "minsec" },
  { key: "gate_queue_person_minutes", label: "Minute-om pierdute la intrări", better: "lower", digits: 0 },
  { key: "incidents_resolved", label: "Incidente rezolvate", better: "higher" },
  { key: "incidents_failed", label: "Incidente pierdute", better: "lower" },
  { key: "mean_response_seconds", label: "Timp mediu de răspuns", better: "lower", kind: "seconds" },
  { key: "stand_served", label: "Serviți la standuri", better: "higher", visitors: true },
  { key: "stand_abandoned", label: "Au renunțat la standuri", better: "lower", visitors: true },
  { key: "moves", label: "Mutări de personal", better: null },
];

const MODE_LABEL = { off: "oprit", supervised: "supervizat", autonomous: "autonom" };
const STATUS_LABEL = { off: "oprit", running: "rulează", paused: "în pauză" };
const ISSUER_LABEL = { agent: "agent", human: "om" };

const isNum = (v) => typeof v === "number" && Number.isFinite(v);

/** Romanian number: thousands with a dot, decimals with a comma; "—" for nothing. */
export function fmtNumber(v, digits = 0) {
  return fmt(v, digits);
}

/** Seconds as minutes and seconds, "4:05"; an hour and more stays in minutes. */
export function fmtMinSec(s) {
  if (!isNum(s)) return "—";
  const total = Math.max(0, Math.round(s));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

/** A value as the row shows it; the number it is compared at is the one shown. */
function shown(row, v) {
  if (!isNum(v)) return null;
  if (row.kind === "pct") return Math.round(v * 1000) / 10;
  if (row.kind === "minsec" || row.kind === "seconds") return Math.round(v);
  const d = row.digits ?? 0;
  return Math.round(v * 10 ** d) / 10 ** d;
}

export function fmtCell(row, v) {
  // A visitor count between 1 and 9 is left out of the picture, or null here.
  if (!isNum(v)) return row.visitors && v == null ? "sub 10" : "—";
  if (row.kind === "pct") return `${fmtNumber(v * 100, 1)} %`;
  if (row.kind === "minsec") return fmtMinSec(v);
  if (row.kind === "seconds") return `${fmtNumber(Math.round(v))} s`;
  return fmtNumber(v, row.digits ?? 0);
}

/** "better", "worse" or "equal" for `live` against `ref` at what is shown; null when
 *  either has no figure or the row is not marked. */
export function compare(row, live, ref) {
  if (!row?.better) return null;
  const a = shown(row, live);
  const b = shown(row, ref);
  if (a === null || b === null) return null;
  if (a === b) return "equal";
  return (a > b) === (row.better === "higher") ? "better" : "worse";
}

/** The index of the moment in progress at `t` (the one that started last), or -1. */
export function currentMoment(moments, t) {
  if (!Array.isArray(moments) || !isNum(t)) return -1;
  let found = -1;
  moments.forEach((m, i) => {
    if (m && m.start_t <= t && t < m.end_t && (found < 0 || m.start_t >= moments[found].start_t)) found = i;
  });
  return found;
}

export function momentState(m, t) {
  if (!isNum(t)) return "future";
  if (t >= m.end_t) return "past";
  if (t >= m.start_t) return "current";
  return "future";
}

/** Newest first, at most 30. */
export function visibleCommands(list) {
  if (!Array.isArray(list)) return [];
  return list.filter((c) => c && typeof c === "object").slice().sort((a, b) => (b.seq ?? 0) - (a.seq ?? 0)).slice(0, COMMANDS_MAX);
}

/** The link's state in one phrase, with its colour class. */
export function linkState(link) {
  if (!link) return { text: "—", cls: "dim" };
  if (link.error) return { text: String(link.error), cls: "bad" };
  const age = link.last_picture_age_s;
  if (!isNum(age)) return { text: "niciun tablou trimis încă", cls: "warn" };
  if (!link.ok || age > LINK_STALE_S) return { text: `fără răspuns de ${Math.round(age)} s`, cls: "bad" };
  return { text: "conectat", cls: "good" };
}

// ---------------------------------------------------------------- rendering

function header(agent) {
  const b = agent.backend;
  let chips;
  if (b && typeof b === "object") {
    const status = String(b.status ?? "");
    const statusCls = status === "running" ? "ok" : status === "paused" ? "w" : "";
    chips = [
      `<span class="tag a" title="Modul agentului pe backend">${esc(MODE_LABEL[b.mode] ?? b.mode ?? "—")}</span>`,
      `<span class="tag ${statusCls}" title="Starea agentului pe backend">${esc(STATUS_LABEL[status] ?? status)}</span>`,
      b.available === false ? `<span class="tag w" title="Agentul nu este configurat pe backend">neconfigurat</span>` : "",
    ].join("");
  } else {
    chips = `<span class="tag" title="Backend-ul nu are încă agentul (404)">fără agent pe server</span>`;
  }
  const link = linkState(agent.link);
  const l = agent.link ?? {};
  const title = `Tablouri primite: ${fmtNumber(l.pictures_sent)} · comenzi aplicate: ${fmtNumber(l.commands_applied)}, refuzate: ${fmtNumber(l.commands_refused)}`;
  let html = `<div class="agent-head"><h3>Agent</h3><span class="agent-chips">${chips}</span><span class="agent-link ${link.cls}" title="${esc(title)}">${esc(link.text)}</span></div>`;
  if (b?.status === "paused" && b.paused_reason) html += `<div class="note agent-why">În pauză: ${esc(b.paused_reason)}</div>`;
  return html;
}

function scoreTable(score) {
  if (!score || typeof score !== "object") return `<div class="note">Niciun tablou construit încă.</div>`;
  const live = score.live ?? {};
  const base = score.baselines;
  const off = base?.no_dispatcher;
  const only = base?.dispatcher_only;
  const three = !!(off && only);
  let html = `<table class="tbl agent-score"><colgroup><col class="c-label">${three ? `<col><col>` : ""}<col class="c-now"></colgroup><thead><tr><th></th>`;
  if (three) html += `<th title="Aceeași seară, fără dispecer și fără agent">Fără dispecer</th><th title="Aceeași seară, doar cu dispecerul automat">Doar dispecer</th>`;
  html += `<th title="Rularea de acum">Acum</th></tr></thead><tbody>`;
  for (const row of ROWS) {
    const unit = row.unit ? ` <span class="unit">(${esc(row.unit)})</span>` : "";
    html += `<tr><td>${esc(row.label)}${unit}</td>`;
    if (three) html += `<td>${fmtCell(row, off[row.key])}</td><td>${fmtCell(row, only[row.key])}</td>`;
    let mark = "";
    if (three) {
      const c = compare(row, live[row.key], only[row.key]);
      if (c) {
        const cls = c === "better" ? "good" : c === "worse" ? "bad" : "dim";
        const word = c === "better" ? "mai bine" : c === "worse" ? "mai rău" : "la fel";
        mark = `<span class="mark ${cls}" title="${word} decât doar cu dispecerul">${MARK[c]}</span>`;
      }
    }
    html += `<td class="now">${fmtCell(row, live[row.key])}${mark}</td></tr>`;
  }
  html += `</tbody></table>`;
  if (!three) html += `<div class="note">${esc(NOT_COMPARABLE_TEXT)}</div>`;
  const now = score.now;
  if (now) {
    const tile = (k, v) => `<div class="stile"><div class="k">${k}</div><div class="v">${v}</div></div>`;
    html += `<div class="agent-now">
      ${tile("Acoperire acum", isNum(now.coverage) ? `${fmtNumber(now.coverage * 100, 0)} %` : "—")}
      ${tile("Posturi descoperite", fmtNumber(now.needs_open))}
      ${tile("Oameni lipsă", fmtNumber(now.staff_shortfall))}
      ${tile("Incidente deschise", fmtNumber(now.incidents_open))}
    </div>`;
  }
  return html;
}

function commandsList(commands, ctx) {
  const list = visibleCommands(commands);
  let html = `<div class="insp-sec">Decizii aplicate lumii <span class="pill pill-dim">${fmtNumber(list.length)}</span></div>`;
  if (!list.length) return html + `<div class="empty">${esc(EMPTY_COMMANDS_TEXT)}</div>`;
  html += `<div class="agent-cmds">`;
  for (const c of list) {
    const issuer = c.issuer === "human" ? "human" : "agent";
    const refused = c.status !== "applied";
    const outcome = refused
      ? `<span class="bad agent-out">refuzată${c.code ? ` · <code>${esc(c.code)}</code>` : ""}</span>`
      : `<span class="dim agent-out">aplicată</span>`;
    const title = [c.kind, c.decision ? `decizia ${c.decision}` : ""].filter(Boolean).join(" · ");
    html += `<div class="agent-cmd${refused ? " refused" : ""}" title="${esc(title)}"><span class="t">${esc(ctx.localTime(c.t))}</span><span class="issuer issuer-${issuer}">${ISSUER_LABEL[issuer]}</span><span class="text">${esc(c.text)}</span>${outcome}</div>`;
  }
  return html + `</div>`;
}

function momentsList(moments, ctx) {
  if (!Array.isArray(moments) || !moments.length) return "";
  const ordered = moments.filter((m) => m && isNum(m.start_t)).slice().sort((a, b) => a.start_t - b.start_t);
  const current = ordered[currentMoment(ordered, ctx.t)];
  let html = `<div class="insp-sec">Momente</div><div class="agent-moments">`;
  for (const m of ordered) {
    const state = m === current ? "current" : momentState(m, ctx.t) === "past" ? "past" : "future";
    html += `<div class="agent-moment is-${state}"><span class="t">${esc(ctx.localTime(m.start_t))}–${esc(ctx.localTime(m.end_t))}</span><span><b>${esc(m.title ?? m.id ?? "")}</b>${m.text ? `<span class="dim"> · ${esc(m.text)}</span>` : ""}</span></div>`;
  }
  return html + `</div>`;
}

/** The whole tab as HTML, from `status.agent`; `ctx`: {localTime(t), moments, t}. */
export function renderAgent(agent, ctx) {
  if (!agent || agent.enabled !== true) return `<div class="empty agent-off">${esc(OFF_TEXT)}</div>`;
  return `<div class="agent">${header(agent)}<div class="insp-sec">Scor</div>${scoreTable(agent.score)}${commandsList(agent.commands, ctx)}${momentsList(ctx.moments, ctx)}</div>`;
}

export class AgentTab {
  constructor(app) {
    this.app = app;
  }

  render() {
    const app = this.app;
    const st = app.state.status;
    const html = renderAgent(st?.agent, { localTime: (t) => app.localTime(t), moments: app.state.hello?.moments, t: st?.t });
    if (html === this.last) return; // once a second: touch the page only when it changed
    this.last = html;
    $("#agent-body").innerHTML = html;
  }
}
