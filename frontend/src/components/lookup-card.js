/**
 * LookupCard — interactive glass card for inline word lookups ("Nachschlagen").
 *
 * Select a word in the editor → bubble-menu button → this card appears next to
 * the selection with a condensed dictionary entry (backend cascade: Wikipedia/
 * Wiktionary/DWDS, Brave fallback, LLM condensate — cached per term).
 *
 * "In KB übernehmen" turns the lookup into a lexicon note (session "lexikon"):
 * POST /api/messages auto-embeds + builds edges, so the term becomes part of
 * hybrid search and the knowledge graph. A backlink lands in the current note.
 *
 * Unlike NodeHoverCard this card is interactive (buttons, links) and stays
 * open until dismissed (Esc, ✕, outside click).
 *
 * On phone a pointer-anchored popover has no meaning (no pointer, and the
 * anchor rect is usually a text selection under the software keyboard), so
 * the same lookup flow renders as a sheet instead — see `_showSheet()`. Both
 * paths share the same markup builders (`_loadingHtml` / `_cardHtml`) so the
 * two never drift apart.
 */

import { marked } from "marked";
import DOMPurify from "dompurify";
import toast from "../utils/toast.js";
import viewport from "../services/viewport.js";
import { openSheet } from "./sheet.js";
import { ensureGlassStyles } from "./node-hover-card.js";
import { t } from "../i18n.js";

const API_BASE =
  window.location.hostname === "localhost" ? "http://localhost:8000" : "";

const norm = (t) => String(t || "").trim().toLowerCase().replace(/\s+/g, " ");

let lkcStylesInjected = false;
function injectLookupStyles() {
  if (lkcStylesInjected) return;
  lkcStylesInjected = true;
  const css = `
  .lkc-card{position:fixed;z-index:var(--z-overlay);width:380px;max-width:calc(100vw - 32px);
    pointer-events:auto;opacity:0;transform:translateY(4px);
    transition:opacity .14s ease,transform .14s ease}
  .lkc-card.lkc-on{opacity:1;transform:translateY(0)}
  .lkc-head{display:flex;align-items:center;gap:8px;margin-bottom:8px}
  .lkc-term{font-size:var(--text-ui);color:var(--text-primary);flex:1;min-width:0;
    overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .lkc-kind{font-size:var(--text-2xs);text-transform:uppercase;letter-spacing:var(--tracking-label);color:var(--text-muted);
    border:1px solid var(--border-subtle);padding:1px 7px;border-radius:var(--radius-pill);white-space:nowrap}
  .lkc-kind.web{color:var(--warning-color)}
  .lkc-kind.llm_only{color:var(--error-color)}
  .lkc-close{width:var(--touch-min);height:var(--touch-min);border-radius:var(--radius-sm);background:transparent;flex-shrink:0;
    border:1px solid var(--border-subtle);color:var(--text-muted);font-size:var(--text-xs);cursor:pointer;line-height:1}
  @media (hover:hover){.lkc-close:hover{color:var(--text-primary);background:rgba(var(--surface-rgb),.08)}}
  .lkc-close:active{color:var(--text-primary);background:rgba(var(--surface-rgb),.08)}
  .lkc-body{font-size:var(--text-xs);color:var(--text-secondary);line-height:var(--line-height-normal);max-height:300px;overflow-y:auto}
  .lkc-body p{margin:0 0 8px}
  .lkc-body ul,.lkc-body ol{margin:0 0 8px;padding-left:18px}
  .lkc-body li{margin-bottom:3px}
  .lkc-body strong{color:var(--text-primary)}
  .lkc-loading{display:flex;align-items:center;gap:10px;color:var(--text-muted);font-size:var(--text-xs);
    font-style:italic;padding:6px 0}
  .lkc-spin{width:14px;height:14px;border:2px solid var(--border-subtle);flex-shrink:0;
    border-top-color:var(--accent-blue-light);border-radius:50%;animation:lkcspin .8s linear infinite}
  @keyframes lkcspin{to{transform:rotate(360deg)}}
  .lkc-sources{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
  .lkc-src{font-size:var(--text-2xs);color:var(--accent-blue-light);text-decoration:none;background:rgba(var(--accent-rgb),.12);
    padding:1px 8px;border-radius:var(--radius-pill);white-space:nowrap}
  @media (hover:hover){.lkc-src:hover{background:rgba(var(--accent-rgb),.25)}}
  .lkc-src:active{background:rgba(var(--accent-rgb),.25)}
  .lkc-actions{display:flex;gap:8px;margin-top:10px;padding-top:10px;
    border-top:1px solid var(--border-subtle)}
  .lkc-btn{flex:1;padding:6px 10px;border-radius:var(--radius-md);font-size:var(--text-xs);cursor:pointer;
    background:rgba(var(--surface-rgb),.06);border:1px solid var(--border-subtle);color:var(--text-secondary);
    transition:all .15s;min-height:var(--touch-min)}
  @media (hover:hover){.lkc-btn:hover{background:rgba(var(--surface-rgb),.12)}}
  .lkc-btn:active{background:rgba(var(--surface-rgb),.12)}
  .lkc-btn.primary{background:rgba(var(--accent-rgb),.2);color:var(--accent-blue-light)}
  @media (hover:hover){.lkc-btn.primary:hover{background:rgba(var(--accent-rgb),.35)}}
  .lkc-btn.primary:active{background:rgba(var(--accent-rgb),.35)}
  .lkc-btn:disabled{opacity:.5;cursor:default}
  .lkc-saved{font-size:var(--text-2xs);color:var(--success-color);margin-top:8px}
  @media (min-width:640px){
    .lkc-btn{min-height:auto}
    .lkc-close{width:24px;height:24px}
  }`;
  const el = document.createElement("style");
  el.textContent = css;
  document.head.appendChild(el);
}

export class LookupCard {
  constructor({ onSavedToKb = null } = {}) {
    ensureGlassStyles();
    injectLookupStyles();
    this.onSavedToKb = onSavedToKb;
    this.current = null; // last lookup payload
    this._hoverTimer = null;
    this._sheetRoot = null; // the sheet's content element while one is open on phone

    this.el = document.createElement("div");
    this.el.className = "nhc-card lkc-card";
    this.el.setAttribute("role", "dialog");
    this.el.style.display = "none";
    document.body.appendChild(this.el);

    // Known cached terms → instant hover cards on <mark> elements
    this.knownTerms = new Set();
    this._loadKnownTerms();

    this._onKey = (e) => { if (e.key === "Escape") this.hide(); };
    this._onDocClick = (e) => {
      if (this.el.style.display !== "none" && !this.el.contains(e.target)) this.hide();
    };
    window.addEventListener("keydown", this._onKey);
    document.addEventListener("mousedown", this._onDocClick);
  }

  async _loadKnownTerms() {
    try {
      const res = await fetch(`${API_BASE}/api/lookup/terms`);
      if (res.ok) {
        const data = await res.json();
        this.knownTerms = new Set(data.terms || []);
      }
    } catch (_) { /* offline — hover feature simply stays off */ }
  }

  isKnown(term) { return this.knownTerms.has(norm(term)); }

  /**
   * Main entry: look up a term. On desktop it appears next to `anchorRect` as
   * a floating popover; on phone (read at call time, not once at
   * construction — the device class can change between calls) a pointer
   * anchor has no meaning, so it opens as a sheet instead.
   */
  async show(term, { anchorRect = null, context = "" } = {}) {
    term = String(term || "").trim();
    if (term.length < 2) return;
    this.current = null;

    if (viewport.isPhone()) {
      return this._showSheet(term, context);
    }

    this.el.innerHTML = this._loadingHtml(term);
    this._wireRoot(this.el);
    this._position(anchorRect);

    try {
      const data = await this._fetchLookup(term, context);
      this.current = { ...data, context };
      this.knownTerms.add(norm(term));
      this._render(data, this.el);
      this._position(anchorRect); // re-clamp with real height
    } catch (err) {
      this.el.querySelector(".lkc-loading").outerHTML =
        `<p class="lkc-body" style="color:var(--error-color)">${t("widgets.lookupFailed", { message: this._esc(err.message) })}</p>`;
    }
  }

  /** Phone path — same fetch/markup as `show()`, presented as a sheet. */
  async _showSheet(term, context) {
    const body = document.createElement("div");
    body.innerHTML = this._loadingHtml(term, { sheet: true });
    this._sheetRoot = body;
    this._wireRoot(body, { sheet: true });

    openSheet({ content: body, items: [] }).then(() => {
      if (this._sheetRoot === body) this._sheetRoot = null;
    });

    try {
      const data = await this._fetchLookup(term, context);
      this.current = { ...data, context };
      this.knownTerms.add(norm(term));
      if (this._sheetRoot === body) this._render(data, body);
    } catch (err) {
      if (this._sheetRoot !== body) return; // sheet already dismissed
      const loading = body.querySelector(".lkc-loading");
      if (loading) {
        loading.outerHTML =
          `<p class="lkc-body" style="color:var(--error-color)">${t("widgets.lookupFailed", { message: this._esc(err.message) })}</p>`;
      }
    }
  }

  async _fetchLookup(term, context, { refresh = false } = {}) {
    const params = new URLSearchParams({ term, context: context || "" });
    if (refresh) params.set("refresh", "true");
    const res = await fetch(`${API_BASE}/api/lookup?${params}`);
    if (!res.ok) throw new Error(`API ${res.status}`);
    return res.json();
  }

  /** Debounced hover variant — only fires for already-cached terms. */
  showForHover(term, anchorRect) {
    if (!this.isKnown(term)) return;
    clearTimeout(this._hoverTimer);
    this._hoverTimer = setTimeout(() => this.show(term, { anchorRect }), 350);
  }

  cancelHover() { clearTimeout(this._hoverTimer); }

  /** Hides the desktop floating card. The phone sheet dismisses itself via
   *  its own backdrop/Escape/`[data-sheet-item]` handling — see `_loadingHtml`
   *  / `_cardHtml`'s sheet variant of the close button. */
  hide() {
    clearTimeout(this._hoverTimer);
    this.el.classList.remove("lkc-on");
    this.el.style.display = "none";
  }

  destroy() {
    window.removeEventListener("keydown", this._onKey);
    document.removeEventListener("mousedown", this._onDocClick);
    this.el.remove();
  }

  // ------------------------------------------------------------ internals --

  /** Loading placeholder shown immediately, before the lookup resolves.
   *  Shared by the float and sheet paths — see the class docstring. */
  _loadingHtml(term, { sheet = false } = {}) {
    const closeAttrs = sheet
      ? `data-sheet-item="dismiss" aria-label="${t("widgets.close")}"`
      : `aria-label="${t("widgets.close")}"`;
    return `
      <div class="lkc-head">
        <span class="lkc-term">${this._esc(term)}</span>
        <button class="lkc-close" ${closeAttrs}>✕</button>
      </div>
      <div class="lkc-loading"><span class="lkc-spin"></span>${t("widgets.lookingUp")}</div>`;
  }

  /** Loaded-card markup. Shared by the float and sheet paths — see the class
   *  docstring. In sheet mode the close button carries `data-sheet-item`
   *  instead of relying on a click listener: sheet.js already resolves the
   *  sheet for any `[data-sheet-item]` button inside it. */
  _cardHtml(data, { sheet = false } = {}) {
    const kindLabel = {
      dictionary: t("widgets.sourceKindDictionary"),
      web: t("widgets.sourceKindWeb"),
      llm_only: t("widgets.sourceKindLlmOnly"),
    }[data.source_kind] || data.source_kind;
    const html = DOMPurify.sanitize(marked.parse(data.summary_md || ""));
    const sources = (data.sources || [])
      .filter((s) => s.url)
      .map((s) => `<a class="lkc-src" href="${this._esc(s.url)}" target="_blank" rel="noopener">${this._esc(s.title || s.kind)}</a>`)
      .join("");
    const alreadySaved = !!data.kb_message_id;
    const closeAttrs = sheet
      ? `data-sheet-item="dismiss" aria-label="${t("widgets.close")}"`
      : `aria-label="${t("widgets.close")}"`;

    return `
      <div class="lkc-head">
        <span class="lkc-term">${this._esc(data.term)}</span>
        <span class="lkc-kind ${this._esc(data.source_kind)}">${this._esc(kindLabel)}</span>
        <button class="lkc-close" ${closeAttrs}>✕</button>
      </div>
      <div class="lkc-body">${html}</div>
      ${sources ? `<div class="lkc-sources">${sources}</div>` : ""}
      <div class="lkc-actions">
        <button class="lkc-btn primary" id="lkcSaveKb" ${alreadySaved ? "disabled" : ""}>
          ${alreadySaved ? t("widgets.savedToKbButton") : t("widgets.saveToKbButton")}
        </button>
        <button class="lkc-btn" id="lkcRefresh" title="${t("widgets.refreshLookupTitle")}" aria-label="${t("widgets.refreshLookupTitle")}">↻</button>
      </div>
      ${alreadySaved ? `<p class="lkc-saved">${t("widgets.alreadySavedToKb")}</p>` : ""}`;
  }

  _render(data, root = this.el) {
    const sheet = root !== this.el;
    root.innerHTML = this._cardHtml(data, { sheet });
    this._wireRoot(root, { sheet });
  }

  async _refresh(anchorRect, root = this.el) {
    if (!this.current) return;
    const { term, context } = this.current;
    const bodyEl = root.querySelector(".lkc-body");
    if (bodyEl) {
      bodyEl.innerHTML = `<div class="lkc-loading"><span class="lkc-spin"></span>${t("widgets.lookingUpAgain")}</div>`;
    }
    try {
      const data = await this._fetchLookup(term, context, { refresh: true });
      this.current = { ...data, context };
      this._render(data, root);
      if (root === this.el) this._position(anchorRect);
    } catch (err) {
      toast.error(t("widgets.lookupRefreshFailed", { message: err.message }));
    }
  }

  /**
   * Save the lookup as a lexicon note. POST /api/messages auto-embeds and
   * auto-builds KB edges server-side — that is what makes the term searchable.
   */
  async _saveToKb(root = this.el) {
    if (!this.current) return;
    const btn = root.querySelector("#lkcSaveKb");
    if (btn) { btn.disabled = true; btn.textContent = t("widgets.savingToKb"); }

    const { term, summary_md, sources } = this.current;
    const sourceLines = (sources || [])
      .filter((s) => s.url)
      .map((s) => `- [${s.title || s.kind}](${s.url})`)
      .join("\n");
    const content =
      `# ${term}\n\n${summary_md}\n\n` +
      (sourceLines ? `---\n\nQuellen:\n${sourceLines}\n` : "") +
      `\n#lexikon`;

    try {
      const res = await fetch(`${API_BASE}/api/messages?auto_classify=true`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: "lexikon", content, role: "user" }),
      });
      if (!res.ok) throw new Error(`API ${res.status}`);
      const data = await res.json();
      const messageId = data.message_id || data.id;

      // Remember in the cache (card shows "✓ In KB" from now on)
      fetch(`${API_BASE}/api/lookup/mark-saved`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ term, message_id: messageId }),
      }).catch(() => {});

      this.current.kb_message_id = messageId;
      if (btn) { btn.textContent = t("widgets.savedToKbButton"); }
      toast.success(t("widgets.savedToKbToast", { term }));

      if (this.onSavedToKb) this.onSavedToKb(term, messageId);
    } catch (err) {
      if (btn) { btn.disabled = false; btn.textContent = t("widgets.saveToKbButton"); }
      toast.error(t("widgets.saveToKbFailed", { message: err.message }));
    }
  }

  _position(anchorRect) {
    this.el.style.display = "block";
    // measure
    this.el.style.left = "-9999px";
    this.el.style.top = "0px";
    requestAnimationFrame(() => {
      const { width: w, height: h } = this.el.getBoundingClientRect();
      const vw = window.innerWidth, vh = window.innerHeight, gap = 10;
      let left, top;
      if (anchorRect) {
        left = anchorRect.left + anchorRect.width / 2 - w / 2;
        top = anchorRect.bottom + gap;
        if (top + h > vh - 8) top = anchorRect.top - h - gap; // flip above
        left = Math.max(8, Math.min(left, vw - w - 8));
        top = Math.max(8, Math.min(top, vh - h - 8));
      } else {
        left = (vw - w) / 2;
        top = Math.max(8, vh * 0.2);
      }
      this.el.style.left = `${Math.round(left)}px`;
      this.el.style.top = `${Math.round(top)}px`;
      this.el.classList.add("lkc-on");
    });
  }

  /** Wires the close/save/refresh buttons for whichever root currently holds
   *  the card markup — `this.el` in float mode, or the sheet's content
   *  element in sheet mode. In sheet mode the close button is NOT wired here:
   *  it carries `data-sheet-item`, which sheet.js's own delegated listener
   *  already resolves. */
  _wireRoot(root, { sheet = false } = {}) {
    if (!sheet) {
      root.querySelector(".lkc-close")?.addEventListener("click", () => this.hide());
    }
    root.querySelector("#lkcSaveKb")?.addEventListener("click", () => this._saveToKb(root));
    root.querySelector("#lkcRefresh")?.addEventListener("click", () => {
      const rect = root.getBoundingClientRect();
      this._refresh(rect, root);
    });
  }

  _esc(s) {
    const div = document.createElement("div");
    div.textContent = String(s == null ? "" : s);
    return div.innerHTML;
  }
}

export default LookupCard;
