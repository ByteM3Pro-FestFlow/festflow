// Context menu (right click on the map) and the hover tooltip.

import { h } from "./dom.js";

export class ContextMenu {
  constructor(container) {
    this.container = container;
    this.el = h("div.ctx.hidden", { role: "menu" });
    container.append(this.el);
    document.addEventListener("pointerdown", (ev) => {
      if (!this.el.contains(ev.target)) this.hide();
    }, true);
    window.addEventListener("blur", () => this.hide());
  }

  get open() {
    return !this.el.classList.contains("hidden");
  }

  /**
   * items: {label, run, danger?, disabled?, note?} | {sep: true} | {header: "..."}.
   * x, y are relative to the container.
   */
  show(x, y, title, items) {
    const el = this.el;
    el.innerHTML = "";
    if (title) el.append(h("div.ctx-title", null, title));
    for (const it of items) {
      if (!it) continue;
      if (it.sep) {
        el.append(h("div.ctx-sep"));
        continue;
      }
      if (it.header) {
        el.append(h("div.ctx-head", null, it.header));
        continue;
      }
      const b = h(`button.ctx-item${it.danger ? ".danger" : ""}`, { disabled: !!it.disabled, title: it.title ?? "" },
        h("span", null, it.label), it.note ? h("span.ctx-note", null, it.note) : null);
      b.addEventListener("click", () => {
        this.hide();
        it.run?.();
      });
      el.append(b);
    }
    el.classList.remove("hidden");
    const cw = this.container.clientWidth, ch = this.container.clientHeight;
    const w = el.offsetWidth, hh = el.offsetHeight;
    el.style.left = `${Math.max(4, Math.min(x + 2, cw - w - 6))}px`;
    el.style.top = `${Math.max(4, Math.min(y + 2, ch - hh - 6))}px`;
  }

  hide() {
    this.el.classList.add("hidden");
  }
}

export class Tooltip {
  constructor(container) {
    this.container = container;
    this.el = h("div.tip.hidden");
    container.append(this.el);
    this.key = "";
  }

  /** lines: [title, ...details] (strings); null hides. */
  show(x, y, title, lines = [], accent = null) {
    const key = [title, ...lines, accent].join("|");
    if (key !== this.key) {
      this.key = key;
      this.el.innerHTML = "";
      this.el.append(h("div.tip-title", null, title));
      for (const l of lines) if (l) this.el.append(h("div.tip-line", null, l));
      this.el.style.borderLeftColor = accent || "";
    }
    this.el.classList.remove("hidden");
    const cw = this.container.clientWidth, ch = this.container.clientHeight;
    const w = this.el.offsetWidth, hh = this.el.offsetHeight;
    let left = x + 18, top = y + 18;
    if (left + w > cw - 6) left = x - w - 14;
    if (top + hh > ch - 6) top = y - hh - 14;
    this.el.style.left = `${Math.max(4, left)}px`;
    this.el.style.top = `${Math.max(4, top)}px`;
  }

  hide() {
    if (!this.el.classList.contains("hidden")) this.el.classList.add("hidden");
  }
}
