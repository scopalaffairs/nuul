/**
 * CommandPalette - global ⌘K / Ctrl+K palette
 *
 * Self-contained: injects its own DOM + styles, owns its keyboard handling.
 * Generic by design — the host app passes in `commands` and an optional async
 * `searchProvider(query, onPartial)` for dynamic results (e.g. jump-to-note),
 * plus an optional async `recentProvider()` for a default list shown when the
 * palette opens with an empty query (e.g. recently edited notes).
 *
 * Command shape: { id?, icon?, title, hint?, group?, run:()=>void }
 * searchProvider(query, onPartial, signal) -> Promise<Array<command>>
 *   onPartial(commands) may be called 0+ times before the promise resolves to
 *   stream early results (e.g. fast lexical hits) while slower ones load. The
 *   final resolved array replaces any partials. `signal` aborts when a later
 *   keystroke supersedes this search — pass it to any `fetch()` so an
 *   abandoned search stops competing with the one that replaced it.
 * recentProvider() -> Promise<Array<command>>
 *   Called once each time the palette opens with an empty query. Its result
 *   is rendered ahead of the static commands (see `dynamicFirst` in _render).
 */

import { icon } from "../assets/icons.js";
import { t } from "../i18n.js";

let stylesInjected = false;

// Notes are searched by substring on the server. Its trigram index only helps
// from three characters on; one or two characters scan every message (about
// 12 s on the Pi), and aborting the request does not stop that query.
const MIN_NOTE_SEARCH_CHARS = 3;

export class CommandPalette {
  constructor({ commands = [], searchProvider = null, recentProvider = null } = {}) {
    this.commands = commands;
    this.searchProvider = searchProvider;
    this.recentProvider = recentProvider;
    this.filtered = [];
    this.selected = 0;
    this.open_ = false;
    this._searchToken = 0;
    this._debounce = null;
    this._searching = false;
    // The in-flight search's AbortController. The staleness token already
    // stops a superseded search's result from being rendered, but it never
    // stopped the request itself — every keystroke's fetch ran to completion
    // server-side regardless, and a burst of typing could leave a dozen
    // abandoned searches competing for the same backend. Aborting the
    // previous request when a new one starts fixes that at the source.
    this._searchAbort = null;

    this._injectStyles();
    this._buildDOM();
    this._bindGlobalKeys();
  }

  setCommands(commands) {
    this.commands = commands;
  }

  isOpen() {
    return this.open_;
  }

  open() {
    if (this.open_) return;
    this.open_ = true;
    this.scrim.classList.add("cmdp-on");
    this.input.value = "";
    this._setSearching(false);
    this._render("");
    if (this.recentProvider) {
      // Reuse the search-staleness token: any keystroke bumps it via
      // _onQuery, so a slow recentProvider() can never clobber live results.
      const token = ++this._searchToken;
      Promise.resolve(this.recentProvider()).then((recent) => {
        if (token !== this._searchToken || !this.open_) return;
        this._render("", recent || [], { dynamicFirst: true });
      }).catch(() => {});
    }
    // focus after paint so the caret lands correctly
    requestAnimationFrame(() => this.input.focus());
  }

  close() {
    if (!this.open_) return;
    this.open_ = false;
    this.scrim.classList.remove("cmdp-on");
    this._searchAbort?.abort();
    this._searchAbort = null;
  }

  toggle() {
    this.open_ ? this.close() : this.open();
  }

  // ---------- internal ----------

  _injectStyles() {
    if (stylesInjected) return;
    stylesInjected = true;
    const css = `
    .cmdp-scrim{position:fixed;inset:0;background:var(--scrim);backdrop-filter:var(--blur-scrim-sm);
      z-index:var(--z-overlay);display:none;align-items:flex-start;justify-content:center}
    .cmdp-scrim.cmdp-on{display:flex;animation:cmdpFade .15s ease}
    .cmdp{margin-top:0;width:100%;height:100dvh;max-height:100dvh;background:rgba(var(--panel-rgb),.98);
      border:1px solid var(--border-subtle);border-radius:0;
      box-shadow:var(--shadow-medium);overflow:hidden;animation:cmdpRise .18s cubic-bezier(.4,0,.2,1);
      display:flex;flex-direction:column;
      padding-top:var(--safe-t);padding-bottom:calc(var(--kb-height) + var(--safe-b))}
    .cmdp-input-row{display:flex;align-items:center;gap:12px;padding:15px 18px;border-bottom:1px solid var(--border-subtle);flex-shrink:0}
    .cmdp-input-row .cmdp-mag{font-size:var(--text-base);opacity:.6}
    .cmdp-input{flex:1;background:none;border:none;outline:none;color:var(--text-primary);
      font-size:var(--text-input-min,16px);font-family:inherit}
    .cmdp-input::placeholder{color:var(--text-muted)}
    .cmdp-list{flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:8px}
    .cmdp-group{font-size:var(--text-2xs);text-transform:uppercase;letter-spacing:var(--tracking-label);
      color:var(--text-muted);padding:10px 12px 5px}
    .cmdp-item{display:flex;align-items:center;gap:12px;padding:9px 12px;border-radius:var(--radius-md);cursor:pointer;
      min-height:var(--touch-min)}
    .cmdp-item.cmdp-sel{background:var(--accent-blue);color:var(--on-accent)}
    .cmdp-ico{width:30px;height:30px;border-radius:var(--radius-md);background:rgba(var(--surface-rgb),.08);
      display:flex;align-items:center;justify-content:center;font-size:var(--text-ui);flex-shrink:0}
    .cmdp-item.cmdp-sel .cmdp-ico{background:color-mix(in srgb, var(--on-accent) 20%, transparent)}
    .cmdp-text{flex:1;min-width:0}
    .cmdp-subtitle{display:block;font-size:var(--text-sm);color:var(--text-muted);overflow-wrap:anywhere}
    .cmdp-item.cmdp-sel .cmdp-subtitle{color:color-mix(in srgb, var(--on-accent) 85%, transparent)}
    .cmdp-title{display:block;font-size:var(--text-ui);color:var(--text-primary);flex:1;
      white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .cmdp-item.cmdp-sel .cmdp-title{color:var(--on-accent)}
    .cmdp-hint{font-size:var(--text-2xs);color:var(--text-muted);margin-left:auto;flex-shrink:0}
    .cmdp-item.cmdp-sel .cmdp-hint{color:color-mix(in srgb, var(--on-accent) 85%, transparent)}
    .cmdp-empty{padding:24px 12px;text-align:center;color:var(--text-muted);font-size:var(--text-sm)}
    .cmdp-spin{display:inline-block;width:14px;height:14px;vertical-align:-2px;
      border:2px solid var(--border-subtle);border-top-color:var(--accent-blue);border-radius:50%;
      animation:cmdpSpin .6s linear infinite}
    .cmdp-empty .cmdp-spin{margin-right:8px}
    @keyframes cmdpSpin{to{transform:rotate(360deg)}}
    .cmdp-foot{display:none;gap:16px;padding:9px 16px;border-top:1px solid var(--border-subtle);
      font-size:var(--text-2xs);color:var(--text-muted);flex-shrink:0}
    .cmdp-foot kbd{font-family:var(--font-mono);font-size:var(--text-2xs);background:rgba(var(--surface-rgb),.08);
      border:1px solid var(--border-subtle);border-radius:var(--radius-sm);padding:1px 5px}
    @keyframes cmdpFade{from{opacity:0}to{opacity:1}}
    @keyframes cmdpRise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
    @media (min-width:640px){
      .cmdp{margin-top:11vh;width:min(640px,92vw);height:auto;max-height:none;border-radius:var(--radius-lg);
        padding-top:0;padding-bottom:0}
      .cmdp-list{max-height:54vh}
      .cmdp-item{min-height:auto}
      .cmdp-foot{display:flex}
    }`;
    const el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
  }

  _buildDOM() {
    this.scrim = document.createElement("div");
    this.scrim.className = "cmdp-scrim";
    this.scrim.innerHTML = `
      <div class="cmdp" role="dialog" aria-label="${t("shell.commandPaletteAriaLabel")}">
        <div class="cmdp-input-row">
          <span class="cmdp-mag" aria-hidden="true">⌕</span>
          <input class="cmdp-input" type="text" placeholder="${t("shell.commandPalettePlaceholder")}"
            inputmode="search" enterkeyhint="search" autocapitalize="off" autocorrect="off" spellcheck="false" />
        </div>
        <div class="cmdp-list"></div>
        <div class="cmdp-foot">
          <span><kbd>↑</kbd><kbd>↓</kbd> ${t("shell.navigate")}</span>
          <span><kbd>↵</kbd> ${t("shell.execute")}</span>
          <span><kbd>esc</kbd> ${t("shell.close")}</span>
        </div>
      </div>`;
    document.body.appendChild(this.scrim);

    this.input = this.scrim.querySelector(".cmdp-input");
    this.list = this.scrim.querySelector(".cmdp-list");
    this.mag = this.scrim.querySelector(".cmdp-mag");

    this.scrim.addEventListener("click", (e) => {
      if (e.target === this.scrim) this.close();
    });
    this.input.addEventListener("input", (e) => this._onQuery(e.target.value));
  }

  _bindGlobalKeys() {
    document.addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        this.toggle();
        return;
      }
      if (!this.open_) return;
      if (e.key === "Escape") {
        e.preventDefault();
        this.close();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        this.selected = Math.min(this.selected + 1, this.filtered.length - 1);
        this._highlight();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        this.selected = Math.max(this.selected - 1, 0);
        this._highlight();
      } else if (e.key === "Enter") {
        e.preventDefault();
        this._run(this.selected);
      }
    });
  }

  _onQuery(q) {
    const willSearch = this.searchProvider && q.trim().length >= MIN_NOTE_SEARCH_CHARS;
    // Flip the loading state BEFORE rendering so the empty state shows
    // "Suche läuft…" instead of "Keine Treffer" while results are in flight.
    this._setSearching(willSearch);
    this._render(q);
    if (!willSearch) {
      clearTimeout(this._debounce);
      return;
    }
    clearTimeout(this._debounce);
    const token = ++this._searchToken;
    this._debounce = setTimeout(async () => {
      // Abort whatever the previous keystroke's search was still doing —
      // the staleness token below only guards rendering, not the request.
      this._searchAbort?.abort();
      const controller = new AbortController();
      this._searchAbort = controller;
      // Stream early (lexical) results without clearing the spinner — the
      // slower semantic pass replaces them when the promise resolves.
      const onPartial = (partial) => {
        if (token !== this._searchToken || !this.open_) return; // stale
        this._render(q, partial || []);
      };
      try {
        const dynamic = await this.searchProvider(q.trim(), onPartial, controller.signal);
        if (token !== this._searchToken || !this.open_) return; // stale
        this._setSearching(false);
        this._render(q, dynamic || []);
      } catch (_) {
        // ignore search errors in palette, but clear the spinner
        if (token === this._searchToken) {
          this._setSearching(false);
          this._render(q);
        }
      }
    }, 180);
  }

  _setSearching(on) {
    this._searching = on;
    if (this.mag) this.mag.innerHTML = on ? '<span class="cmdp-spin"></span>' : "⌕";
  }

  _matches(q) {
    q = q.toLowerCase().trim();
    if (!q) return this.commands;
    return this.commands.filter((c) =>
      `${c.title} ${c.group || ""} ${c.hint || ""}`.toLowerCase().includes(q)
    );
  }

  _render(q, dynamic = [], { dynamicFirst = false } = {}) {
    const statics = this._matches(q);
    this.filtered = dynamicFirst ? [...dynamic, ...statics] : [...statics, ...dynamic];
    this.selected = 0;

    if (this.filtered.length === 0) {
      const tooShort =
        this.searchProvider && q.trim().length > 0 && q.trim().length < MIN_NOTE_SEARCH_CHARS;
      this.list.innerHTML = this._searching
        ? `<div class="cmdp-empty"><span class="cmdp-spin"></span>${t("shell.searchLoading")}</div>`
        : tooShort
          ? `<div class="cmdp-empty">${t("shell.minSearchChars", { minChars: MIN_NOTE_SEARCH_CHARS })}</div>`
          : `<div class="cmdp-empty">${t("shell.noResultsFor", { query: this._esc(q) })}</div>`;
      return;
    }

    let html = "";
    let lastGroup = null;
    this.filtered.forEach((c, i) => {
      const group = c.group || t("shell.defaultGroup");
      if (group !== lastGroup) {
        html += `<div class="cmdp-group">${this._esc(group)}</div>`;
        lastGroup = group;
      }
      html += `
        <div class="cmdp-item${i === 0 ? " cmdp-sel" : ""}" data-i="${i}">
          <span class="cmdp-ico">${c.iconName ? icon(c.iconName) : this._esc(c.icon || "•")}</span>
          <span class="cmdp-text"><span class="cmdp-title">${this._esc(c.title)}</span>${c.subtitle ? `<span class="cmdp-subtitle">${this._esc(c.subtitle)}</span>` : ""}</span>
          ${c.hint ? `<span class="cmdp-hint">${this._esc(c.hint)}</span>` : ""}
        </div>`;
    });
    this.list.innerHTML = html;

    this.list.querySelectorAll(".cmdp-item").forEach((el) => {
      const i = +el.dataset.i;
      el.addEventListener("click", () => this._run(i));
      el.addEventListener("mousemove", () => {
        if (this.selected !== i) {
          this.selected = i;
          this._highlight();
        }
      });
    });
  }

  _highlight() {
    this.list.querySelectorAll(".cmdp-item").forEach((el) => {
      el.classList.toggle("cmdp-sel", +el.dataset.i === this.selected);
    });
    const sel = this.list.querySelector(".cmdp-item.cmdp-sel");
    if (sel) sel.scrollIntoView({ block: "nearest" });
  }

  _run(i) {
    const cmd = this.filtered[i];
    if (!cmd) return;
    this.close();
    try {
      cmd.run && cmd.run();
    } catch (err) {
      console.error("Command failed:", err);
    }
  }

  _esc(text) {
    const d = document.createElement("div");
    d.textContent = text == null ? "" : String(text);
    return d.innerHTML;
  }
}

export default CommandPalette;
