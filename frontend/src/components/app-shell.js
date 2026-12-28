/**
 * AppShell — owns the top bar and the bottom navigation.
 *
 * The same markup serves every breakpoint: CSS decides whether the bottom nav
 * or the top-bar segmented control is visible. main-focus.js keeps the logic
 * for what a view *does*; this class only says which one is current.
 */
import viewport from "../services/viewport.js";
import { openSheet } from "./sheet.js";
import { WORKSPACES, PANELS } from "../workspaces/registry.js";
import { icon } from "../assets/icons.js";
import { t } from "../i18n.js";

const BRAND = "Nuul";

export class AppShell {
  constructor({ onViewChange = () => {}, onPanelToggle = () => {}, onCommand = () => {} } = {}) {
    this.onViewChange = onViewChange;
    this.onPanelToggle = onPanelToggle;
    this.onCommand = onCommand;
    // The default view is "whichever workspace the registry lists first", not a
    // literal. A literal here is the same coupling the tabs and the bottom nav
    // shed by rendering from WORKSPACES: one more place that has to be edited
    // when the set of workspaces changes. workspace-contract.test.js fails on
    // any workspace id appearing in this file.
    this._view = WORKSPACES[0].id;
    this._canDelete = false;

    this.header = document.getElementById("appHeader");
    this.nav = document.getElementById("bottomNav");
    this.root = this.header?.closest(".app-container") || null;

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
    this._renderFocusExit();
    this._attach();

    viewport.onKeyboard((state) => this.handleKeyboard(state));
  }

  get view() { return this._view; }

  _renderHeader() {
    this.header.innerHTML = `
      <div class="shell-title" id="shellTitle">${BRAND}</div>
      <button class="cmd-pill" id="cmdPill" aria-label="${t("shell.cmdPillAriaLabel")}">
        <span class="mono-symbol" aria-hidden="true">⌕</span>
        <span class="cmd-pill-text">${t("shell.cmdPillPlaceholder")}</span>
        <kbd aria-hidden="true">⌘K</kbd>
      </button>
      <div class="view-seg" id="viewSeg" role="tablist">
        ${WORKSPACES.map(
          (w) => `<button role="tab" data-view="${w.id}" aria-label="${w.label}">${icon(w.icon)} ${w.label}</button>`
        ).join("")}
      </div>
      <div class="app-header-right">
        <div class="save-status" id="saveStatus"><span class="save-dot"></span><span class="save-text">${t("shell.saveStatusReady")}</span></div>
        <button id="toggleRail" class="header-btn active" aria-label="${t("shell.toggleSidebarAriaLabel")}" title="${t("shell.toggleSidebarTitle")}"><span aria-hidden="true">☰</span> ${t("shell.sidebarLabel")}</button>
        <button id="themeToggle" class="header-btn" aria-label="${t("shell.themeToggleAriaLabel")}" title="${t("shell.themeToggleTitle")}"><span aria-hidden="true">◐</span></button>
        <button id="shellMore" class="header-btn" aria-label="${t("shell.moreActions")}" title="${t("shell.moreActions")}">⋯</button>
      </div>`;
  }

  _renderNav() {
    this.nav.setAttribute("aria-label", t("shell.mainNavAriaLabel"));
    const item = (e, attr) => `
      <button class="nav-item" ${attr}="${e.id}"${e.id === this._view ? ' aria-current="page"' : ""}>
        <span class="nav-icon" aria-hidden="true">${icon(e.icon)}</span>
        <span class="nav-label">${e.label}</span>
        ${attr === "data-panel" ? '<span class="nav-badge" hidden>0</span>' : ""}
      </button>`;
    this.nav.innerHTML =
      WORKSPACES.map((w) => item(w, "data-view")).join("") +
      PANELS.map((p) => item(p, "data-panel")).join("");
  }

  _renderFocusExit() {
    if (!this.root) return;
    this.focusExit = document.createElement("button");
    this.focusExit.className = "focus-fullscreen-exit";
    this.focusExit.type = "button";
    this.focusExit.setAttribute("aria-label", t("shell.focusExitAriaLabel"));
    this.focusExit.title = t("shell.focusExitTitle");
    this.focusExit.innerHTML = icon("compress");
    this.root.appendChild(this.focusExit);
  }

  _attach() {
    const activate = (e) => {
      const panelBtn = e.target.closest("[data-panel]");
      if (panelBtn) { this.onPanelToggle(panelBtn.dataset.panel); return; }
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
    this.header.querySelector("#themeToggle").addEventListener("click", () => {
      // The effective theme, so the first click always flips what is on screen, also in "system" mode.
      const dark = (document.documentElement.dataset.theme
        || (window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark";
      this.onCommand(dark ? "theme-light" : "theme-dark");
    });
    this.focusExit?.addEventListener("click", () => this.onCommand("focus-fullscreen"));
  }

  async _openMoreSheet() {
    const choice = await openSheet({
      title: t("shell.moreSheetTitle"),
      items: [
        { id: "work", iconName: "folder-open", label: t("shell.openWork"), section: t("shell.sectionWork") },
        { id: "focus-fullscreen", iconName: "expand", label: t("shell.focusFullscreen"), section: t("shell.sectionDisplay") },
        { id: "theme-light", icon: "☼", label: t("shell.themeLight"), section: t("shell.sectionDisplay") },
        { id: "theme-system", icon: "◐", label: t("shell.themeSystem"), section: t("shell.sectionDisplay") },
        { id: "theme-dark", icon: "●", label: t("shell.themeDark"), section: t("shell.sectionDisplay") },
        { id: "new-session", iconName: "file-circle-plus", label: t("shell.newSession"), section: t("shell.sectionNote") },
        { id: "import", iconName: "file-arrow-up", label: t("shell.importFiles"), section: t("shell.sectionNote") },
        { id: "export-markdown", iconName: "file-arrow-down", label: t("shell.exportMarkdown"), section: t("shell.sectionNote") },
        { id: "history", iconName: "rotate-left", label: t("shell.versionHistory"), section: t("shell.sectionNote") },
        { id: "delete", iconName: "trash", label: t("shell.deleteNote"), section: "Danger Zone", danger: true, disabled: !this._canDelete },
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
    // Derived from the descriptor rather than written as a literal, so the
    // selector cannot drift from the id the nav actually rendered. This is
    // still single-panel by design — see the PANELS comment in registry.js.
    const badge = this.nav.querySelector(
      `[data-panel="${PANELS[0].id}"] .nav-badge`
    );
    if (!badge) return;
    badge.hidden = !count;
    badge.textContent = count > 99 ? "99+" : String(count);
  }

  setSaveState(state, label) {
    const el = this.header.querySelector("#saveStatus");
    if (!el) return;
    el.classList.remove("saving", "dirty");
    if (state === "saving" || state === "dirty") el.classList.add(state);
    const txt = el.querySelector(".save-text");
    if (txt && label) txt.textContent = label;
  }

  setNoteState({ canDelete = false } = {}) {
    this._canDelete = !!canDelete;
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
