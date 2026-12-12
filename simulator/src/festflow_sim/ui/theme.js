// The common FestFlow theme, for everything the page draws from JavaScript (the map
// canvas, the charts, the icons). No colour is written in the scripts: each one is read
// here, once, from the `--ff-*` variables of `tokens.css`, the copy of
// `design/generated/tokens.css`. `style.css` uses the same variables for the rest.
//
// One colour, one meaning, as in the panel and in the iPhone app: pink is "cu bilet",
// the selected thing and the main action; light blue is the promenade; violet is the
// staff; green, gold and red are how full something is (and fine / warning / wrong).

function read(name) {
  if (typeof document === "undefined") return ""; // imported from Node, by the tools
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function channels(color) {
  const m = /^#([0-9a-f]{6})$/i.exec(color ?? "");
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [n >> 16, (n >> 8) & 255, n & 255];
}

const hex2 = (v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0");

/** `color` at opacity `a` (0–1). */
export function alpha(color, a) {
  const c = channels(color);
  return c ? `#${c.map(hex2).join("")}${hex2(Math.max(0, Math.min(1, a)) * 255)}` : color;
}

/** `share` (0–1) of `a` over `b`, like `color-mix(in srgb, a share, b)`. */
export function mix(a, b, share) {
  const ca = channels(a);
  const cb = channels(b);
  if (!ca || !cb) return a;
  return `#${ca.map((v, i) => hex2(v * share + cb[i] * (1 - share))).join("")}`;
}

const token = (name) => read(`--ff-${name}`);

const background = token("background");
const surface = token("surface");
const raised = token("surface-raised");
const text = token("text");
const secondary = token("text-secondary");
const low = token("load-low");
const high = token("load-high");
const full = token("load-full");

export const T = {
  bg: background,
  surface,
  raised,
  raised2: mix(text, raised, 0.05),
  line: token("line"),
  control: token("control"),
  text,
  dim: secondary,
  faint: mix(secondary, surface, 0.82),
  brand: token("brand"),
  onBrand: token("on-brand"),
  ticket: token("ticket"),
  promenade: token("promenade"),
  staff: token("staff"),
  forecast: token("forecast"),
  corrected: token("corrected"),
  glow: token("glow"),
  ok: low,
  warn: high,
  bad: full,
  error: token("error"),
  /** The dark edge that keeps a mark or a label readable over the crowd. */
  halo: alpha(background, 0.9),
  /** Text and glyphs on a full colour. */
  onFill: background,
};

export const FONT = read("--font") || "sans-serif";
export const MONO = read("--mono") || "monospace";

// How full a zone is, with the panel's thresholds. Display only.
export const NEARLY_FULL = 0.8; // "Aproape plin"
export const OVER_CAPACITY = 1; // "Peste capacitate"

/** "" below 80 %, "warn" from 80 %, "bad" from 100 %. */
export function loadLevel(ratio) {
  return ratio >= OVER_CAPACITY ? "bad" : ratio >= NEARLY_FULL ? "warn" : "";
}

/** The colour of a load level: green, gold, red. */
export function loadColor(ratio) {
  return ratio >= OVER_CAPACITY ? T.bad : ratio >= NEARLY_FULL ? T.warn : T.ok;
}
