import { describe, it, expect, beforeEach, vi } from "vitest";
import { AppShell } from "./app-shell.js";

beforeEach(() => {
  document.body.innerHTML = `
    <div class="app-container">
      <header class="app-header" id="appHeader"></header>
      <div class="editor-area"></div>
      <nav class="bottom-nav" id="bottomNav"></nav>
    </div>`;
  document.documentElement.className = "";
});

describe("AppShell", () => {
  it("renders one nav item per view", () => {
    new AppShell({ onViewChange: () => {} });
    const items = document.querySelectorAll("#bottomNav [data-view]");
    expect([...items].map((i) => i.dataset.view)).toEqual(["editor", "graph", "timeline", "context"]);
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
    const badge = () => document.querySelector('#bottomNav [data-view="context"] .nav-badge');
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

  it("puts the note title in the top bar and falls back to the brand", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.setTitle("Meine Notiz");
    expect(document.querySelector(".shell-title").textContent).toBe("Meine Notiz");
    shell.setTitle("");
    expect(document.querySelector(".shell-title").textContent).toBe("Nuul");
  });

  it("reflects save state on the status element", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.setSaveState("saving", "Speichert…");
    const status = document.querySelector(".save-status");
    expect(status.classList.contains("saving")).toBe(true);
    expect(status.querySelector(".save-text").textContent).toBe("Speichert…");
  });
});
