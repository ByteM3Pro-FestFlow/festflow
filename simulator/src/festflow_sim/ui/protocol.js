// Protocol constants and the binary frame decoder (see simulator/PROTOCOL.md).
// No DOM here: this module also runs under Node (tools/ui_smoke.mjs).

export const FLAG = {
  TICKET: 1,
  APP: 2,
  STAFF: 4,
  PUPPET: 8,
  MISMATCH: 16,
  MANUAL: 32,
  AUTO: 64, // a real phone's marker walking on its own
};

export const STATE = { QUEUE: 1, WALK: 2, ZONE: 3, LINGER: 4, LEAVE: 5 };

export const STATE_LABELS = {
  0: "Pe drum",
  1: "La coadă",
  2: "Merge",
  3: "În zonă",
  4: "Pe promenadă",
  5: "Pleacă",
  6: "Plecat",
};

export const ZONE_NONE = 255;
export const DEST_EXIT = 254;
export const DEST_PROMENADE = 253;
export const DEST_NONE = 255;
export const NO_REPORT = -32768;

const LITTLE_ENDIAN = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;

/**
 * Decode a positions frame.
 * Returns {t, n, hasReported, ids: Uint32Array, pos: Int16Array (x,y dm interleaved),
 * attrs: Uint8Array (flags,state,zone,dest per agent), reported: Int16Array|null}.
 * Throws an Error with a readable message if the frame is malformed.
 */
export function decodeFrame(input) {
  let buf;
  let base = 0;
  if (input instanceof ArrayBuffer) {
    buf = input;
  } else if (ArrayBuffer.isView(input)) {
    buf = input.buffer;
    base = input.byteOffset;
    const len = input.byteLength;
    if (base % 4 !== 0) {
      // Typed views need alignment: copy into a fresh buffer.
      buf = new Uint8Array(input.buffer, base, len).slice().buffer;
      base = 0;
    } else if (buf.byteLength !== base + len) {
      buf = buf.slice(base, base + len);
      base = 0;
    }
  } else {
    throw new Error("frame: not binary data");
  }
  const total = buf.byteLength - base;
  if (total < 16) throw new Error(`frame: too short (${total} bytes)`);
  const dv = new DataView(buf, base, total);
  const kind = dv.getUint8(0);
  const version = dv.getUint8(1);
  if (kind !== 1) throw new Error(`frame: unknown kind ${kind}`);
  if (version !== 1) throw new Error(`frame: unknown version ${version}`);
  const frameFlags = dv.getUint16(2, true);
  const n = dv.getUint32(4, true);
  const t = dv.getFloat64(8, true);
  const hasReported = (frameFlags & 1) === 1;
  const need = 16 + 12 * n + (hasReported ? 4 * n : 0);
  if (total < need) throw new Error(`frame: ${total} bytes, need ${need} for n=${n}`);

  let ids, pos, attrs, reported = null;
  if (LITTLE_ENDIAN) {
    ids = new Uint32Array(buf, base + 16, n);
    pos = new Int16Array(buf, base + 16 + 4 * n, 2 * n);
    attrs = new Uint8Array(buf, base + 16 + 8 * n, 4 * n);
    if (hasReported) reported = new Int16Array(buf, base + 16 + 12 * n, 2 * n);
  } else {
    ids = new Uint32Array(n);
    pos = new Int16Array(2 * n);
    reported = hasReported ? new Int16Array(2 * n) : null;
    for (let i = 0; i < n; i++) ids[i] = dv.getUint32(16 + 4 * i, true);
    for (let i = 0; i < 2 * n; i++) pos[i] = dv.getInt16(16 + 4 * n + 2 * i, true);
    attrs = new Uint8Array(buf, base + 16 + 8 * n, 4 * n);
    if (hasReported) {
      for (let i = 0; i < 2 * n; i++) reported[i] = dv.getInt16(16 + 12 * n + 2 * i, true);
    }
  }
  return { t, n, hasReported, ids, pos, attrs, reported, bytes: total };
}

/** Simulated seconds -> local "HH:MM" (or "HH:MM:SS"), using hello.clock. */
export function localTime(clock, t, withSeconds = false) {
  if (!clock || t == null || !isFinite(t)) return "—";
  const startMs = Date.parse(clock.start_iso || "");
  const off = Number(clock.tz_offset_s) || 0;
  const ms = (isFinite(startMs) ? startMs : 0) + (t + off) * 1000;
  const d = new Date(ms);
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  if (!withSeconds) return `${hh}:${mm}`;
  return `${hh}:${mm}:${String(d.getUTCSeconds()).padStart(2, "0")}`;
}

/** Simulated seconds -> local date "12.07.2025". */
export function localDate(clock, t) {
  if (!clock) return "";
  const startMs = Date.parse(clock.start_iso || "");
  if (!isFinite(startMs)) return "";
  const d = new Date(startMs + ((t || 0) + (Number(clock.tz_offset_s) || 0)) * 1000);
  return `${String(d.getUTCDate()).padStart(2, "0")}.${String(d.getUTCMonth() + 1).padStart(2, "0")}.${d.getUTCFullYear()}`;
}

export function fmtDuration(s) {
  if (s == null || !isFinite(s)) return "—";
  s = Math.max(0, Math.round(s));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
}
