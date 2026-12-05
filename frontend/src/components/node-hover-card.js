/**
 * NodeHoverCard — shared glass hover card for graph nodes.
 *
 * One component, two mounting modes:
 *   - "float": body-mounted, positioned next to an anchor rect (sidebar mini-graph).
 *     Pointer-events off so it never fights the hover target. Esc/scroll hides it.
 *   - "dock":  mounted inside a host element as a fixed HUD panel (3D graph tab,
 *     top-right). Fills on hover, keeps the last node so the view stays calm.
 *
 * Look: frosted glass — translucent panel surface + backdrop blur (Alacritty-style).
 * Content: derived title, classification summary, tags, date/cluster, and the
 * connection to the current note (weight, type, axis, deep explanation).
 */

import { t } from "../i18n.js";

const esc = (s) => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** Strip HTML/markdown noise and derive a human title from note content. */
export function deriveTitle(content, maxLen = 80) {
  const plainAll = String(content || "")
    .replace(/<[^>]*>/g, " ")
    .replace(/\r/g, "");
  // Prefer the first markdown heading
  const heading = plainAll.match(/^\s{0,3}#{1,6}\s+(.+)$/m);
  let line = heading ? heading[1] : "";
  if (!line) {
    // Otherwise the first non-empty line
    line = (plainAll.split("\n").map((l) => l.trim()).find((l) => l.length > 0)) || "";
  }
  line = line
    .replace(/[*_`>#\[\]]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  if (!line) return t("graph.noteFallback");
  return line.length > maxLen ? line.slice(0, maxLen - 1).trimEnd() + "…" : line;
}

/** Short label for on-graph node captions. */
export function shortLabel(content, maxLen = 16) {
  return deriveTitle(content, maxLen);
}

export function formatCardDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  return d.toLocaleDateString("de-DE", { day: "numeric", month: "short", year: "numeric" });
}

const weightColor = (w) => (w >= 0.7 ? "var(--success-color)" : w >= 0.4 ? "var(--accent-blue-light)" : "var(--accent-blue)");

let stylesInjected = false;
/** Shared glass-card base styles (.nhc-card) — also used by LookupCard. */
export function ensureGlassStyles() { injectStyles(); }

function injectStyles() {
  if (stylesInjected) return;
  stylesInjected = true;
  // .nhc-card's background is near-opaque by default and translucent only
  // where the blur actually runs. --blur-card resolves to none below 1024px
  // (tokens.css: backdrop blur is expensive on mid-range Android GPUs), and
  // 0.7 alpha with nothing blurred behind it means graph nodes read straight
  // through the card's text.
  //
  // The @supports block covers the other way to end up without a blur — a
  // browser that does not implement the property at all — and must stay AFTER
  // the min-width rule: the two have equal specificity, so source order is
  // what lets the fallback win on such a browser at desktop width.
  const css = `
  .nhc-card{width:340px;max-width:calc(100vw - 32px);border-radius:var(--radius-lg);padding:14px 16px;
    background:rgba(var(--panel-rgb),0.94);-webkit-backdrop-filter:var(--blur-card);
    backdrop-filter:var(--blur-card);border:1px solid var(--border-subtle);
    box-shadow:var(--shadow-medium);color:var(--text-primary);font-size:var(--text-sm);line-height:var(--line-height-normal);
    text-align:left}
  @media (min-width:1024px){.nhc-card{background:rgba(var(--panel-rgb),0.7)}}
  @supports not ((backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px))){
    .nhc-card{background:rgba(var(--panel-rgb),0.94)}}
  .nhc-float{position:fixed;z-index:var(--z-overlay);pointer-events:none;opacity:0;
    transform:translateY(4px);transition:opacity .14s ease,transform .14s ease}
  .nhc-float.nhc-on{opacity:1;transform:translateY(0)}
  .nhc-dock{position:absolute;top:16px;right:16px;z-index:5}
  .nhc-head{display:flex;align-items:center;gap:8px;margin-bottom:8px;min-height:20px}
  .nhc-dot{width:9px;height:9px;border-radius:var(--radius-pill);flex-shrink:0}
  .nhc-intent{font-size:var(--text-2xs);color:var(--accent-blue-light);background:rgba(var(--accent-rgb),0.16);
    border:1px solid var(--border-subtle);padding:1px 8px;border-radius:var(--radius-pill);
    white-space:nowrap;max-width:130px;overflow:hidden;text-overflow:ellipsis}
  .nhc-meta{font-size:var(--text-2xs);color:var(--text-muted);margin-left:auto;white-space:nowrap}
  .nhc-title{margin:0 0 6px;font-size:var(--text-ui);color:var(--text-primary);line-height:var(--line-height-tight)}
  .nhc-summary{margin:0 0 10px;font-size:var(--text-xs);color:var(--text-secondary);line-height:var(--line-height-normal);
    display:-webkit-box;-webkit-line-clamp:5;-webkit-box-orient:vertical;overflow:hidden}
  .nhc-summary.nhc-fallback{font-style:italic;color:var(--accent-blue-light)}
  .nhc-tags{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}
  .nhc-tag{font-size:var(--text-2xs);color:var(--accent-blue-light);background:rgba(var(--accent-rgb),0.14);
    padding:1px 8px;border-radius:var(--radius-pill);white-space:nowrap}
  .nhc-conn{border-top:1px solid var(--border-subtle);padding-top:10px}
  .nhc-conn-row{display:flex;align-items:center;gap:8px;margin-bottom:6px}
  .nhc-conn-k{font-size:var(--text-2xs);color:var(--text-muted);white-space:nowrap}
  .nhc-conn-type{font-size:var(--text-2xs);color:var(--accent-blue-light);white-space:nowrap}
  .nhc-bar{flex:1;height:4px;border-radius:var(--radius-pill);background:rgba(var(--surface-rgb),0.10);overflow:hidden}
  .nhc-bar > i{display:block;height:100%;border-radius:var(--radius-pill)}
  .nhc-pct{font-size:var(--text-xs);font-variant-numeric:tabular-nums}
  .nhc-axis{font-size:var(--text-2xs);color:var(--text-secondary);margin:0 0 4px}
  .nhc-axis .arrow{color:var(--accent-blue-light)}
  .nhc-expl{margin:0;font-size:var(--text-xs);color:var(--text-secondary);font-style:italic;line-height:var(--line-height-normal);
    display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
  .nhc-hint{margin:10px 0 0;font-size:var(--text-2xs);color:var(--text-muted)}
  .nhc-empty{font-size:var(--text-xs);color:var(--text-muted);font-style:italic;margin:0}`;
  const el = document.createElement("style");
  el.id = "nhc-styles";
  el.textContent = css;
  document.head.appendChild(el);
}

export class NodeHoverCard {
  /**
   * @param {Object} opts
   * @param {"float"|"dock"} opts.mode
   * @param {HTMLElement} [opts.host]   required for dock mode
   * @param {string} [opts.hint]        footer hint text
   * @param {number} [opts.showDelay]   float mode debounce in ms
   */
  constructor({ mode = "float", host = null, hint = "", showDelay = 120 } = {}) {
    injectStyles();
    this.mode = mode;
    this.hint = hint;
    this.showDelay = showDelay;
    this._timer = null;

    this.el = document.createElement("div");
    this.el.className = `nhc-card ${mode === "dock" ? "nhc-dock" : "nhc-float"}`;
    this.el.setAttribute("role", "tooltip");
    this.el.setAttribute("aria-hidden", "true");

    if (mode === "dock") {
      (host || document.body).appendChild(this.el);
      this.el.style.display = "none";
    } else {
      document.body.appendChild(this.el);
      this._onKey = (e) => { if (e.key === "Escape") this.hide(); };
      this._onScroll = () => this.hide();
      window.addEventListener("keydown", this._onKey);
      window.addEventListener("scroll", this._onScroll, true);
    }
  }

  /**
   * @param {Object} data
   *   {title, content, summary, tags, intent, createdAt, accentColor, clusterId,
   *    connection: {weight, type, axis, explanation, reasons, label}}
   * @param {DOMRect} [anchorRect]  required in float mode
   */
  show(data, anchorRect = null) {
    if (this.mode === "float") {
      clearTimeout(this._timer);
      this._timer = setTimeout(() => this._reveal(data, anchorRect), this.showDelay);
    } else {
      this.el.style.display = "block";
      this.el.innerHTML = this._html(data);
      this.el.setAttribute("aria-hidden", "false");
    }
  }

  hide() {
    clearTimeout(this._timer);
    if (this.mode === "float") {
      this.el.classList.remove("nhc-on");
      this.el.setAttribute("aria-hidden", "true");
    }
  }

  /** Dock mode: placeholder before the first hover. */
  setEmpty(text) {
    if (this.mode !== "dock") return;
    this.el.style.display = "block";
    this.el.innerHTML = `<p class="nhc-empty">${esc(text)}</p>`;
    this.el.setAttribute("aria-hidden", "false");
  }

  /** Dock mode: hide the panel entirely (e.g. graph has no data). */
  clear() {
    if (this.mode === "dock") this.el.style.display = "none";
    else this.hide();
  }

  destroy() {
    clearTimeout(this._timer);
    if (this._onKey) window.removeEventListener("keydown", this._onKey);
    if (this._onScroll) window.removeEventListener("scroll", this._onScroll, true);
    this.el.remove();
  }

  _reveal(data, anchorRect) {
    this.el.innerHTML = this._html(data);
    this.el.setAttribute("aria-hidden", "false");
    // Measure before positioning
    this.el.style.left = "-9999px";
    this.el.style.top = "0px";
    this.el.classList.add("nhc-on");
    const { width: w, height: h } = this.el.getBoundingClientRect();
    const vw = window.innerWidth, vh = window.innerHeight, gap = 12;

    let left, top;
    if (anchorRect) {
      // Prefer right of anchor, flip left when tight
      left = anchorRect.right + gap;
      if (left + w > vw - 8) left = anchorRect.left - w - gap;
      if (left < 8) left = Math.min(Math.max(8, anchorRect.left), vw - w - 8);
      top = anchorRect.top + anchorRect.height / 2 - h / 2;
      top = Math.max(8, Math.min(top, vh - h - 8));
    } else {
      left = vw - w - 16;
      top = 16;
    }
    this.el.style.left = `${Math.round(left)}px`;
    this.el.style.top = `${Math.round(top)}px`;
  }

  _html(data) {
    const {
      title, content, summary, tags = [], intent, createdAt,
      accentColor = "var(--accent-blue)", clusterId = null, connection = null,
    } = data || {};

    const shownTitle = title || deriveTitle(content);
    const date = formatCardDate(createdAt);
    const metaBits = [date, clusterId != null ? `Cluster ${clusterId}` : ""].filter(Boolean);

    // Real summary if classified, otherwise a content preview (marked as fallback)
    const plain = String(content || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
    const body = summary
      ? `<p class="nhc-summary">${esc(summary)}</p>`
      : plain
        ? `<p class="nhc-summary nhc-fallback">${esc(plain.slice(0, 220))}</p>`
        : "";

    const tagsHtml = tags.length
      ? `<div class="nhc-tags">${tags.slice(0, 6).map((t) => `<span class="nhc-tag">#${esc(t)}</span>`).join("")}</div>`
      : "";

    let connHtml = "";
    if (connection && (connection.weight != null || connection.explanation || connection.type)) {
      const w = connection.weight || 0;
      const pct = Math.round(w * 100);
      const col = weightColor(w);
      const axis = Array.isArray(connection.axis) && connection.axis.length === 2
        ? `<p class="nhc-axis">${esc(connection.axis[0])} <span class="arrow">→</span> ${esc(connection.axis[1])}</p>`
        : "";
      const expl = connection.explanation
        ? `<p class="nhc-expl">${esc(connection.explanation)}</p>`
        : (connection.reasons && connection.reasons.length
          ? `<p class="nhc-expl">${esc(connection.reasons.join(" · "))}</p>` : "");
      connHtml = `
        <div class="nhc-conn">
          <div class="nhc-conn-row">
            <span class="nhc-conn-k">${esc(connection.label || t("graph.connDefaultLabel"))}</span>
            ${connection.type ? `<span class="nhc-conn-type">${esc(connection.type)}</span>` : ""}
            <span class="nhc-bar"><i style="width:${Math.max(pct, 4)}%;background:${col}"></i></span>
            <span class="nhc-pct" style="color:${col}">${pct}%</span>
          </div>
          ${axis}${expl}
        </div>`;
    }

    return `
      <div class="nhc-head">
        <span class="nhc-dot" style="background:${esc(accentColor)}"></span>
        ${intent ? `<span class="nhc-intent">${esc(intent)}</span>` : ""}
        ${metaBits.length ? `<span class="nhc-meta">${esc(metaBits.join(" · "))}</span>` : ""}
      </div>
      <p class="nhc-title">${esc(shownTitle)}</p>
      ${body}
      ${tagsHtml}
      ${connHtml}
      ${this.hint ? `<p class="nhc-hint">${esc(this.hint)}</p>` : ""}`;
  }
}

export default NodeHoverCard;
