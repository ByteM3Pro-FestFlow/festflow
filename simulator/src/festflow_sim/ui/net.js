// WebSocket connection with auto-reconnect and request/response matching.
// Works in the browser and in Node 22 (global WebSocket).

export class Connection {
  constructor(url, handlers = {}) {
    this.url = url;
    this.h = handlers; // onOpen, onClose, onJson, onBinary, onState
    this.ws = null;
    this.req = 0;
    this.pending = new Map();
    this.backoff = 500;
    this.timer = null;
    this.closedByUser = false;
    this.state = "idle"; // idle | connecting | open | waiting
    this.retryAt = 0;
  }

  setState(s) {
    this.state = s;
    this.h.onState?.(s, this);
  }

  connect() {
    clearTimeout(this.timer);
    this.closedByUser = false;
    this.setState("connecting");
    let ws;
    try {
      ws = new WebSocket(this.url);
    } catch (e) {
      this.scheduleReconnect();
      return;
    }
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onopen = () => {
      this.backoff = 500;
      this.setState("open");
      this.h.onOpen?.();
    };
    ws.onmessage = (ev) => {
      const d = ev.data;
      if (typeof d === "string") {
        let msg;
        try {
          msg = JSON.parse(d);
        } catch {
          return;
        }
        this.resolvePending(msg);
        try {
          this.h.onJson?.(msg);
        } catch (e) {
          console.error("message handler failed", msg?.type, e);
        }
      } else {
        try {
          this.h.onBinary?.(d);
        } catch (e) {
          console.error("frame handler failed", e);
        }
      }
    };
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.ws = null;
      for (const [, p] of this.pending) {
        clearTimeout(p.timer);
        p.reject(new Error("Conexiune pierdută"));
      }
      this.pending.clear();
      this.h.onClose?.();
      if (!this.closedByUser) this.scheduleReconnect();
      else this.setState("idle");
    };
    ws.onerror = () => {
      /* onclose follows */
    };
  }

  scheduleReconnect() {
    clearTimeout(this.timer);
    const wait = this.backoff;
    this.backoff = Math.min(this.backoff * 2, 8000);
    this.retryAt = Date.now() + wait;
    this.setState("waiting");
    this.timer = setTimeout(() => this.connect(), wait);
  }

  close() {
    this.closedByUser = true;
    clearTimeout(this.timer);
    this.ws?.close();
  }

  get open() {
    return this.ws && this.ws.readyState === 1;
  }

  resolvePending(msg) {
    if (msg == null || msg.req == null) return;
    const p = this.pending.get(msg.req);
    if (!p) return;
    this.pending.delete(msg.req);
    clearTimeout(p.timer);
    Object.defineProperty(msg, "_cmd", { value: p.cmd, enumerable: false });
    if (msg.type === "error") {
      const err = new Error(msg.message || "Eroare");
      err.handled = true;
      p.reject(err);
    } else p.resolve(msg);
  }

  /** Fire and forget. Returns false if not connected. */
  send(obj) {
    if (!this.open) return false;
    this.ws.send(JSON.stringify(obj));
    return true;
  }

  /** Send with a req id; resolves with the reply (inspect/series/ok), rejects on error. */
  request(obj, timeoutMs = 8000) {
    return new Promise((resolve, reject) => {
      if (!this.open) {
        reject(new Error("Fără conexiune la simulator"));
        return;
      }
      const req = ++this.req;
      const timer = setTimeout(() => {
        this.pending.delete(req);
        reject(new Error(`Fără răspuns la „${obj.cmd}”`));
      }, timeoutMs);
      this.pending.set(req, { resolve, reject, timer, cmd: obj.cmd });
      this.ws.send(JSON.stringify({ ...obj, req }));
    });
  }

  isPending(req) {
    return this.pending.has(req);
  }
}
