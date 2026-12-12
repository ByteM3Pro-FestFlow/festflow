// UI preferences kept in localStorage (layers, colour mode, panel sizes, active tab...).
// Every access is guarded: private windows or a full quota must never break the page.

const KEY = "festflow-sim-ui";

let cache = null;

function load() {
  if (cache) return cache;
  try {
    cache = JSON.parse(localStorage.getItem(KEY) || "{}") || {};
  } catch {
    cache = {};
  }
  if (typeof cache !== "object" || Array.isArray(cache)) cache = {};
  return cache;
}

let timer = null;
function save() {
  clearTimeout(timer);
  timer = setTimeout(() => {
    try {
      localStorage.setItem(KEY, JSON.stringify(cache));
    } catch {
      /* ignore */
    }
  }, 150);
}

export function pref(key, fallback) {
  const v = load()[key];
  return v === undefined ? fallback : v;
}

export function setPref(key, value) {
  load()[key] = value;
  save();
}
