import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { AppShell } from "./app-shell.js";
import { WORKSPACES } from "../workspaces/registry.js";
import { closeAllSheets } from "./sheet.js";

beforeEach(() => {
  document.body.innerHTML = `
    <div class="app-container">
      <header class="app-header" id="appHeader"></header>
      <div class="editor-area"></div>
      <nav class="bottom-nav" id="bottomNav"></nav>
    </div>`;
  document.documentElement.className = "";
});

afterEach(() => closeAllSheets());

describe("AppShell", () => {
  it("renders one nav item per workspace, plus one per panel", () => {
    new AppShell({ onViewChange: () => {} });
    // Six items — five workspaces and Kontext — but Kontext now
    // carries data-panel, because it is an instrument over a place, not a place.
    expect(document.querySelectorAll("#bottomNav .nav-item").length).toBe(6);
    expect([...document.querySelectorAll("#bottomNav [data-view]")].map((i) => i.dataset.view))
      .toEqual(["editor", "graph", "timeline", "canvas", "conversations"]);
    expect([...document.querySelectorAll("#bottomNav [data-panel]")].map((i) => i.dataset.panel))
      .toEqual(["context"]);
  });

  it("renders every workspace's registry icon as a sprite in the tabs and the bottom nav", () => {
    new AppShell({ onViewChange: () => {} });
    for (const w of WORKSPACES) {
      expect(document.querySelector(`#viewSeg [data-view="${w.id}"] .icon-${w.icon}`), `${w.id} tab`).toBeTruthy();
      expect(document.querySelector(`#bottomNav [data-view="${w.id}"] .icon-${w.icon}`), `${w.id} nav item`).toBeTruthy();
    }
  });

  it("names the context instrument Sidebar and renders it as a hamburger", () => {
    new AppShell({ onViewChange: () => {} });
    const phoneButton = document.querySelector('#bottomNav [data-panel="context"]');
    const desktopButton = document.getElementById("toggleRail");
    expect(phoneButton.querySelector(".nav-label").textContent).toBe("Sidebar");
    expect(phoneButton.querySelector(".nav-icon .icon-bars")).toBeTruthy();
    expect(desktopButton.textContent).toContain("Sidebar");
    expect(desktopButton.getAttribute("aria-label")).toContain("Sidebar");
  });

  it("keeps note navigation out of More and puts delete last in a Danger Zone", () => {
    new AppShell({ onViewChange: () => {} });
    document.getElementById("shellMore").click();

    expect(document.querySelector('[data-sheet-item="back"]')).toBeNull();
    expect(document.querySelector('[data-sheet-item="forward"]')).toBeNull();
    const dangerTitle = document.querySelector('[data-sheet-section="Danger Zone"]');
    const deleteItem = document.querySelector('[data-sheet-item="delete"]');
    expect(dangerTitle).toBeTruthy();
    expect(deleteItem.closest(".sheet-section")).toBe(dangerTitle.closest(".sheet-section"));
    expect(document.querySelector(".sheet-body .sheet-section:last-child [data-sheet-item]:last-child"))
      .toBe(deleteItem);
  });

  it("offers Full Focus in More", () => {
    new AppShell({ onViewChange: () => {} });
    document.getElementById("shellMore").click();

    const item = document.querySelector('[data-sheet-item="focus-fullscreen"]');
    expect(item).toBeTruthy();
    expect(item.textContent).toContain("Full Focus");
  });

  it("offers Markdown export in More", () => {
    new AppShell({ onViewChange: () => {} });
    document.getElementById("shellMore").click();

    const item = document.querySelector('[data-sheet-item="export-markdown"]');
    expect(item).toBeTruthy();
    expect(item.textContent).toContain("Als Markdown exportieren");
  });

  it("routes the Full Focus exit control through the shell command boundary", () => {
    const onCommand = vi.fn();
    new AppShell({ onCommand });

    const exit = document.querySelector(".focus-fullscreen-exit");
    expect(exit).toBeTruthy();
    expect(exit.getAttribute("aria-label")).toContain("Full Focus");
    exit.click();

    expect(onCommand).toHaveBeenCalledWith("focus-fullscreen");
  });

  it("flips the theme that is on screen from the header toggle", () => {
    const onCommand = vi.fn();
    new AppShell({ onCommand });
    const toggle = document.getElementById("themeToggle");

    document.documentElement.dataset.theme = "dark";
    toggle.click();
    document.documentElement.dataset.theme = "light";
    toggle.click();

    expect(onCommand.mock.calls).toEqual([["theme-light"], ["theme-dark"]]);
    delete document.documentElement.dataset.theme;
  });

  it("disables delete in More until a saved note is open", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    document.getElementById("shellMore").click();
    expect(document.querySelector('[data-sheet-item="delete"]').disabled).toBe(true);
    closeAllSheets();

    shell.setNoteState({ canDelete: true });
    document.getElementById("shellMore").click();
    expect(document.querySelector('[data-sheet-item="delete"]').disabled).toBe(false);
  });

  it("marks the editor active by default", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    expect(shell.view).toBe("editor");
    expect(document.querySelector('#bottomNav [data-view="editor"]').getAttribute("aria-current")).toBe("page");
  });

  it("emits onViewChange when a nav item is tapped", () => {
    const onViewChange = vi.fn();
    new AppShell({ onViewChange });
    document.querySelector('#bottomNav [data-view="graph"]').click();
    expect(onViewChange).toHaveBeenCalledWith("graph");
  });

  it("moves aria-current with the active view", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.setView("timeline");
    expect(document.querySelector('#bottomNav [data-view="editor"]').hasAttribute("aria-current")).toBe(false);
    expect(document.querySelector('#bottomNav [data-view="timeline"]').getAttribute("aria-current")).toBe("page");
  });

  it("does not re-emit onViewChange for a programmatic setView", () => {
    const onViewChange = vi.fn();
    const shell = new AppShell({ onViewChange });
    shell.setView("graph");
    expect(onViewChange).not.toHaveBeenCalled();
  });

  it("shows a context badge only for a positive count", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    const badge = () => document.querySelector('#bottomNav [data-panel="context"] .nav-badge');
    expect(badge().hidden).toBe(true);
    shell.setContextBadge(3);
    expect(badge().hidden).toBe(false);
    expect(badge().textContent).toBe("3");
    shell.setContextBadge(0);
    expect(badge().hidden).toBe(true);
  });

  it("caps the badge at 99+", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.setContextBadge(140);
    expect(document.querySelector(".nav-badge").textContent).toBe("99+");
  });

  it("hides the nav while the keyboard is open", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.handleKeyboard({ open: true, height: 300 });
    expect(document.getElementById("bottomNav").classList.contains("nav-hidden")).toBe(true);
    shell.handleKeyboard({ open: false, height: 0 });
    expect(document.getElementById("bottomNav").classList.contains("nav-hidden")).toBe(false);
  });

  it("shows the brand in the top bar", () => {
    new AppShell({ onViewChange: () => {} });
    expect(document.querySelector(".shell-title").textContent).toBe("Nuul");
  });

  it("reflects save state on the status element", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.setSaveState("saving", "Speichert…");
    const status = document.querySelector(".save-status");
    expect(status.classList.contains("saving")).toBe(true);
    expect(status.querySelector(".save-text").textContent).toBe("Speichert…");
  });

  describe("setEditorFocused", () => {
    it("hides the nav while the editor is focused", () => {
      const shell = new AppShell({ onViewChange: () => {} });
      expect(document.getElementById("bottomNav").classList.contains("nav-hidden")).toBe(false);
      shell.setEditorFocused(true);
      expect(document.getElementById("bottomNav").classList.contains("nav-hidden")).toBe(true);
    });

    it("restores the nav once the editor blurs and the keyboard is closed", () => {
      const shell = new AppShell({ onViewChange: () => {} });
      shell.setEditorFocused(true);
      shell.setEditorFocused(false);
      expect(document.getElementById("bottomNav").classList.contains("nav-hidden")).toBe(false);
    });

    // This is the actual bug being fixed: the format bar (editor focus) and
    // the bottom nav (keyboard-open) used to be driven by two independent
    // events that each set nav-hidden directly, so whichever fired LAST won
    // — e.g. the keyboard finishing its close animation after the editor
    // blurred could stomp the "hidden" state back to "visible" even though
    // the editor was still mid-transition. Nav visibility must instead be a
    // function of BOTH signals: hidden if either is true, visible only when
    // both are false — no ordering of the two calls may leave the nav
    // visible while the editor is focused, or hidden forever after both
    // clear.
    it("never shows the nav while focused, regardless of call order with handleKeyboard", () => {
      const shell = new AppShell({ onViewChange: () => {} });
      const nav = document.getElementById("bottomNav");

      // Keyboard opens (typing starts), then editor focus event arrives.
      shell.handleKeyboard({ open: true });
      shell.setEditorFocused(true);
      expect(nav.classList.contains("nav-hidden")).toBe(true);

      // Keyboard-close animation finishes AFTER the editor already blurred —
      // a naive "last write wins" implementation would leave nav-hidden
      // alone (already false) or, in the reverse order below, would let the
      // keyboard's stale "closed" event re-show the nav while still focused.
      shell.setEditorFocused(false);
      shell.handleKeyboard({ open: false });
      expect(nav.classList.contains("nav-hidden")).toBe(false);

      // Reverse order: editor focused first, keyboard-open arrives after.
      shell.setEditorFocused(true);
      shell.handleKeyboard({ open: true });
      expect(nav.classList.contains("nav-hidden")).toBe(true);

      // Keyboard reports closed while focus is still held (e.g. external
      // keyboard, or a transient visualViewport blip) — nav must stay
      // hidden because the editor signal alone still demands it.
      shell.handleKeyboard({ open: false });
      expect(nav.classList.contains("nav-hidden")).toBe(true);

      // Only once BOTH signals clear does the nav come back.
      shell.setEditorFocused(false);
      expect(nav.classList.contains("nav-hidden")).toBe(false);
    });
  });
});
