/**
 * Hand-rolled "[[" autocomplete for internal note links.
 *
 * Watches the Tiptap editor for a trailing "[[query" immediately before the
 * cursor, shows a small dropdown of matching notes (hybrid search, or recent
 * notes for an empty query), and on selection calls back with (title, id) —
 * the caller is responsible for actually inserting the link
 * (FocusWriter.insertBacklink already does this; see focus-writer.js).
 */
import { deriveTitle } from "./node-hover-card.js";
import { t } from "../i18n.js";

const TRIGGER_RE = /\[\[([^[\]]{0,60})$/;

// /api/analytics/search prepends "🤖 "/"👤 " to `content` for its own display
// purposes (see api/routes/analytics/analytics.py) — that prefix is never
// part of the raw note content deriveTitle() expects, so strip it here
// before deriving a title (deriveTitle itself must stay untouched: its other
// caller, graph-view.js, feeds it raw ego-graph content that never has this
// prefix).
// Note: the `u` flag is required — 🤖/👤 are surrogate-pair code points, and
// without it a plain character class matches only half the pair, leaving a
// dangling stray surrogate (rendered as a tofu glyph) instead of stripping it.
const stripRolePrefix = (s) => String(s || "").replace(/^[🤖👤]\s*/u, "");

export class NoteLinkAutocomplete {
  constructor({ editor, apiBase, onSelect }) {
    this.editor = editor;
    this.apiBase = apiBase || "";
    this.onSelect = onSelect || null;
    this.range = null; // {from, to} of "[[query" to replace on selection
    this.results = [];
    this.activeIndex = 0;
    this._debounceTimer = null;
    this._searchSeq = 0;
    this._onKeydown = this._onKeydown.bind(this);
    this._onDocMousedown = this._onDocMousedown.bind(this);

    this._injectStyles();

    this.el = document.createElement("div");
    this.el.className = "nla-dropdown";
    document.body.appendChild(this.el);
  }

  _injectStyles() {
    if (NoteLinkAutocomplete._stylesInjected) return;
    NoteLinkAutocomplete._stylesInjected = true;
    const style = document.createElement("style");
    style.textContent = `
      .nla-dropdown{position:fixed;z-index:var(--z-overlay);display:none;min-width:220px;max-width:340px;
        max-height:240px;overflow-y:auto;background:var(--primary-medium);
        border:1px solid var(--border-subtle);border-radius:var(--radius-md);
        box-shadow:var(--shadow-medium);padding:4px;font-size:var(--text-sm)}
      .nla-dropdown.on{display:block}
      .nla-item{padding:6px 10px;border-radius:var(--radius-sm);cursor:pointer;color:var(--text-secondary)}
      /* .active is the keyboard/tap selection state and must stay unguarded;
         only the :hover twin moves behind the pointer query, or a tap on a
         suggestion leaves it highlighted after the dropdown's next open. */
      .nla-item.active{background:var(--accent-blue);color:var(--on-accent)}
      @media (hover:hover){.nla-item:hover{background:var(--accent-blue);color:var(--on-accent)}}
      .nla-empty{padding:6px 10px;color:var(--text-muted)}
    `;
    document.head.appendChild(style);
  }

  /** Call from the editor's onUpdate — detects "[[" and drives the dropdown. */
  checkTrigger() {
    const { $from } = this.editor.state.selection;
    const start = Math.max(0, $from.parentOffset - 60);
    const textBefore = $from.parent.textBetween(start, $from.parentOffset, undefined, "￼");
    const match = TRIGGER_RE.exec(textBefore);

    if (!match) {
      this.close();
      return;
    }

    const query = match[1];
    const matchStartOffset = start + match.index;
    const matchStartPos = $from.pos - ($from.parentOffset - matchStartOffset);
    this.range = { from: matchStartPos, to: $from.pos };
    this._search(query);
  }

  async _search(query) {
    clearTimeout(this._debounceTimer);
    const seq = ++this._searchSeq;
    this._debounceTimer = setTimeout(async () => {
      let results = [];
      try {
        const url = query
          ? `${this.apiBase}/api/analytics/search?query=${encodeURIComponent(query)}&search_type=hybrid&limit=8`
          : `${this.apiBase}/api/messages/recent?limit=8`;
        const response = await fetch(url);
        const data = response.ok ? await response.json() : {};
        const rows = data.results || [];
        results = rows.map((r) => ({
          id: r.message_id || r.id,
          title: deriveTitle(stripRolePrefix(r.content), 60),
        }));
      } catch (_) {
        results = [];
      }
      if (seq !== this._searchSeq) return; // a newer search superseded this one
      this.results = results;
      this.activeIndex = 0;
      this._render();
    }, 150);
  }

  _render() {
    if (!this.range) return;

    if (this.results.length === 0) {
      this.el.innerHTML = `<div class="nla-empty">${t("conversations.noMatches")}</div>`;
    } else {
      this.el.innerHTML = this.results
        .map((r, i) => `<div class="nla-item${i === this.activeIndex ? " active" : ""}" data-index="${i}">${this._esc(r.title || t("conversations.note"))}</div>`)
        .join("");
      this.el.querySelectorAll(".nla-item").forEach((elm) => {
        elm.addEventListener("mousedown", (e) => {
          e.preventDefault(); // keep editor selection/focus intact
          this.select(parseInt(elm.dataset.index, 10));
        });
      });
    }

    const coords = this.editor.view.coordsAtPos(this.range.to);
    this.el.style.left = `${coords.left}px`;
    this.el.style.top = `${coords.bottom + 4}px`;
    this.el.classList.add("on");
    document.addEventListener("keydown", this._onKeydown, true);
    document.addEventListener("mousedown", this._onDocMousedown, true);
  }

  _onKeydown(e) {
    if (!this.range) return;
    if (e.key === "Escape") {
      this.close();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      this.activeIndex = Math.min(this.activeIndex + 1, Math.max(this.results.length - 1, 0));
      this._render();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      this.activeIndex = Math.max(this.activeIndex - 1, 0);
      this._render();
    } else if (e.key === "Enter" && this.results.length > 0) {
      e.preventDefault();
      this.select(this.activeIndex);
    }
  }

  _onDocMousedown(e) {
    if (!this.range) return;
    if (this.el.contains(e.target)) return; // click on a dropdown item — its own mousedown listener handles selection
    this.close();
  }

  select(index) {
    const item = this.results[index];
    const range = this.range;
    this.close();
    if (!item || !range) return;

    this.editor.chain().focus().deleteRange(range).run();
    if (this.onSelect) this.onSelect(item.title, item.id);
  }

  close() {
    this.range = null;
    this.results = [];
    this.el.classList.remove("on");
    document.removeEventListener("keydown", this._onKeydown, true);
    document.removeEventListener("mousedown", this._onDocMousedown, true);
  }

  _esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
}
