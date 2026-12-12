// The shared FestFlow look for canvas drawing: colours from stil/tokens.css, fonts and the
// map icons. Everything in stil/ is written by `node design/build.mjs`; change it in design/.

import { PICTOGRAME } from "./stil/pictograme.js";

const css = getComputedStyle(document.documentElement);
const token = (name) => css.getPropertyValue(`--ff-${name}`).trim();

export const STIL = {
  bg: token("background"),
  surface: token("surface"),
  raised: token("surface-raised"),
  line: token("line"),
  control: token("control"),
  text: token("text"),
  dim: token("text-secondary"),
  brand: token("brand"),
  onBrand: token("on-brand"),
  ticket: token("ticket"),
  promenade: token("promenade"),
  staff: token("staff"),
  neutral: token("forecast"),
  low: token("load-low"),
  high: token("load-high"),
  full: token("load-full"),
  error: token("error"),
  glow: token("glow"),
};

export const FONT = "Inter, system-ui, sans-serif";
export const MONO = "'JetBrains Mono', ui-monospace, monospace";

export function withAlpha(hex, a) {
  if (!hex.startsWith("#") || hex.length !== 7) return hex;
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${Math.max(0, Math.min(1, a)).toFixed(3)})`;
}

const ALMOST_FULL = 0.8;

/** Same thresholds, colours and icons as the dashboard (web/src/lib/incarcare.ts). */
export function loadLevel(load) {
  if (load >= 1) return { icon: "plin", color: STIL.full };
  if (load >= ALMOST_FULL) return { icon: "aproape-plin", color: STIL.high };
  return { icon: "lejer", color: STIL.low };
}

/** 0 for an empty zone, 1 just before it turns gold. */
export const loadIntensity = (load) => Math.min(1, Math.max(0, load / ALMOST_FULL));

/** Inline SVG of a map icon, drawn in the current text colour. */
export function icon(name, size = 16) {
  return `<svg class="ricon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${PICTOGRAME[name] ?? ""}</svg>`;
}

const images = new Map();

/** Draw a map icon centred on (x, y). It shows up once its image is decoded, a frame or two later. */
export function drawIcon(ctx, name, x, y, size, color) {
  const key = `${name}|${color}`;
  let img = images.get(key);
  if (!img) {
    img = new Image();
    img.src = `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="72" height="72" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${PICTOGRAME[name] ?? ""}</svg>`)}`;
    images.set(key, img);
  }
  if (img.complete && img.naturalWidth) ctx.drawImage(img, x - size / 2, y - size / 2, size, size);
}
