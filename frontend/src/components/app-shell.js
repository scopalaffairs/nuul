/**
 * AppShell — owns the top bar and the bottom navigation.
 *
 * The same markup serves every breakpoint: CSS decides whether the bottom nav
 * or the top-bar segmented control is visible. main-focus.js keeps the logic
 * for what a view *does*; this class only says which one is current.
 */
import viewport from "../services/viewport.js";
import { openSheet } from "./sheet.js";

const VIEWS = [
  { id: "editor", icon: "✎", label: "Schreiben" },
  { id: "graph", icon: "⟢", label: "Graph" },
  { id: "timeline", icon: "▤", label: "Timeline" },
  { id: "context", icon: "⊟", label: "Kontext" },
];

const BRAND = "Nuul";

export class AppShell {
  constructor({ onViewChange = () => {}, onCommand = () => {} } = {}) {
    this.onViewChange = onViewChange;
    this.onCommand = onCommand;
    this._view = "editor";

    this.header = document.getElementById("appHeader");
    this.nav = document.getElementById("bottomNav");

    // Bottom nav and the phone format bar both dock at the same spot with
    // the same z-index (see focus-writer.css .bubble-menu.format-bar). They
    // used to be driven by two independent signals — the keyboard-open
    // event here, and editor focus/blur in focus-writer.js — so there was a
    // ~100-300ms window where a keystroke opened the keyboard (hiding the
    // nav) before the format bar had appeared, or the editor blurred (bar
    // gone) before the keyboard finished closing (nav still hidden), and the
    // two could each think they "won" the last write to nav-hidden.
    //
    // Fix: nav visibility is a pure function of BOTH signals, tracked here
    // as two booleans and OR-ed together on every change to either one, so
    // there is no "last call wins" race — whichever signal changes last
    // recomputes the same combined result.
    this._keyboardOpen = false;
    this._editorFocused = false;

    this._renderHeader();
    this._renderNav();
    this._attach();

    viewport.onKeyboard((state) => this.handleKeyboard(state));
  }

  get view() { return this._view; }

  _renderHeader() {
    this.header.innerHTML = `
      <div class="shell-title" id="shellTitle">${BRAND}</div>
      <button class="cmd-pill" id="cmdPill" aria-label="Suchen oder Befehl ausführen">
        <span aria-hidden="true">🔎</span>
        <span class="cmd-pill-text">Suchen oder Befehl ausführen…</span>
        <kbd aria-hidden="true">⌘K</kbd>
      </button>
      <div class="view-seg" id="viewSeg" role="tablist">
        ${VIEWS.filter((v) => v.id !== "context")
          .map((v) => `<button role="tab" data-view="${v.id}" aria-label="${v.label}">${v.icon} ${v.label}</button>`)
          .join("")}
      </div>
      <div class="app-header-right">
        <div class="save-status" id="saveStatus"><span class="save-dot"></span><span class="save-text">Bereit</span></div>
        <button id="toggleRail" class="header-btn active" aria-label="Kontext-Leiste ein- oder ausblenden" title="Kontext-Leiste ein/aus">⊟ Kontext</button>
        <button id="shellMore" class="header-btn" aria-label="Weitere Aktionen" title="Weitere Aktionen">⋯</button>
      </div>`;
  }

  _renderNav() {
    this.nav.setAttribute("aria-label", "Hauptnavigation");
    this.nav.innerHTML = VIEWS.map(
      (v) => `
      <button class="nav-item" data-view="${v.id}"${v.id === this._view ? ' aria-current="page"' : ""}>
        <span class="nav-icon" aria-hidden="true">${v.icon}</span>
        <span class="nav-label">${v.label}</span>
        ${v.id === "context" ? '<span class="nav-badge" hidden>0</span>' : ""}
      </button>`
    ).join("");
  }

  _attach() {
    const activate = (e) => {
      const btn = e.target.closest("[data-view]");
      if (!btn) return;
      const view = btn.dataset.view;
      if (view === this._view) return;
      this.setView(view);
      this.onViewChange(view);
    };
    this.nav.addEventListener("click", activate);
    this.header.querySelector("#viewSeg").addEventListener("click", activate);
    this.header.querySelector("#shellMore").addEventListener("click", () => this._openMoreSheet());
  }

  async _openMoreSheet() {
    const choice = await openSheet({
      title: "Aktionen",
      items: [
        { id: "theme-light", icon: "☀️", label: "Helles Design" },
        { id: "theme-system", icon: "🖥️", label: "Systemeinstellung folgen" },
        { id: "theme-dark", icon: "🌙", label: "Dunkles Design" },
        { id: "back", icon: "←", label: "Zurück" },
        { id: "forward", icon: "→", label: "Vorwärts" },
        { id: "new-session", icon: "＋", label: "Neue Session" },
        { id: "import", icon: "⬆", label: "Dateien importieren" },
        { id: "delete", icon: "🗑", label: "Notiz löschen", danger: true },
      ],
    });
    if (choice) this.onCommand(choice);
  }

  setView(view) {
    this._view = view;
    for (const root of [this.nav, this.header.querySelector("#viewSeg")]) {
      root.querySelectorAll("[data-view]").forEach((btn) => {
        const on = btn.dataset.view === view;
        btn.classList.toggle("seg-on", on);
        if (on) btn.setAttribute("aria-current", "page");
        else btn.removeAttribute("aria-current");
      });
    }
  }

  setContextBadge(count) {
    const badge = this.nav.querySelector('[data-view="context"] .nav-badge');
    if (!badge) return;
    badge.hidden = !count;
    badge.textContent = count > 99 ? "99+" : String(count);
  }

  setTitle(text) {
    const el = this.header.querySelector("#shellTitle");
    if (el) el.textContent = text || BRAND;
  }

  setSaveState(state, label) {
    const el = this.header.querySelector("#saveStatus");
    if (!el) return;
    el.classList.remove("saving", "dirty");
    if (state === "saving" || state === "dirty") el.classList.add(state);
    const txt = el.querySelector(".save-text");
    if (txt && label) txt.textContent = label;
  }

  /** Public so the keyboard behaviour is testable without a real visualViewport. */
  handleKeyboard({ open }) {
    this._keyboardOpen = !!open;
    this._updateNavVisibility();
  }

  /**
   * Called from focus-writer.js on the editor's focus/blur. The nav must
   * never be visible while the editor is focused (the phone format bar
   * occupies the same spot) — see the constructor comment for why this is
   * combined with handleKeyboard's signal instead of setting nav-hidden
   * directly.
   */
  setEditorFocused(focused) {
    this._editorFocused = !!focused;
    this._updateNavVisibility();
  }

  _updateNavVisibility() {
    this.nav.classList.toggle("nav-hidden", this._keyboardOpen || this._editorFocused);
  }
}
