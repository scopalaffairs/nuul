import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import FocusWriterApp from "./main-focus.js";
import viewport from "./services/viewport.js";

let app;
let fullscreenElement;
let originalRequestFullscreen;
let originalExitFullscreen;

beforeEach(() => {
  document.body.innerHTML = `
    <div class="app-container" data-panel-open="context">
      <header class="app-header"></header>
      <div id="workspace-host"></div>
      <div id="context-panel-container"></div>
      <nav class="bottom-nav"></nav>
    </div>`;
  fullscreenElement = null;
  Object.defineProperty(document, "fullscreenElement", {
    configurable: true,
    get: () => fullscreenElement,
  });
  originalRequestFullscreen = document.documentElement.requestFullscreen;
  originalExitFullscreen = document.exitFullscreen;
  document.documentElement.requestFullscreen = vi.fn(async () => {});
  document.exitFullscreen = vi.fn(async () => {});

  app = Object.create(FocusWriterApp.prototype);
  app.root = document.querySelector(".app-container");
  app._setView = vi.fn(async () => {});
  app.editor = { focus: vi.fn() };
});

afterEach(() => {
  if (app?._focusFullscreenChangeHandler) {
    document.removeEventListener("fullscreenchange", app._focusFullscreenChangeHandler);
  }
  document.documentElement.requestFullscreen = originalRequestFullscreen;
  document.exitFullscreen = originalExitFullscreen;
  delete document.fullscreenElement;
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

describe("Full Focus fullscreen", () => {
  it("requests real browser fullscreen and returns to the writing workspace", async () => {
    await app._toggleFocusFullscreen();

    expect(app._setView).toHaveBeenCalledWith("editor");
    expect(document.documentElement.requestFullscreen).toHaveBeenCalledOnce();
    expect(app.root.hasAttribute("data-focus-fullscreen")).toBe(false);
  });

  it("derives focus chrome from fullscreenchange and restores it after Escape", () => {
    app._setupFocusFullscreen();
    fullscreenElement = document.documentElement;
    document.dispatchEvent(new Event("fullscreenchange"));

    expect(app.root.getAttribute("data-focus-fullscreen")).toBe("true");
    expect(app.root.getAttribute("data-panel-open")).toBe("context");

    fullscreenElement = null;
    document.dispatchEvent(new Event("fullscreenchange"));

    expect(app.root.hasAttribute("data-focus-fullscreen")).toBe(false);
    expect(app.root.getAttribute("data-panel-open")).toBe("context");
    expect(app.editor.focus).toHaveBeenCalledOnce();
  });

  it("uses the native exit path while Full Focus is active", async () => {
    fullscreenElement = document.documentElement;

    await app._toggleFocusFullscreen();

    expect(document.exitFullscreen).toHaveBeenCalledOnce();
    expect(document.documentElement.requestFullscreen).not.toHaveBeenCalled();
  });

  it("restores the real phone workspace and Sidebar state after Escape", async () => {
    vi.spyOn(viewport, "isPhone").mockReturnValue(true);
    const shown = [];
    app._activeView = "graph";
    app.currentEditingNoteId = "note-1";
    app.shell = { setView: vi.fn() };
    app._live = new Map([
      ["graph", { hide: vi.fn() }],
      ["editor", { hide: vi.fn() }],
    ]);
    app._mount = vi.fn(async (id) => ({ show: () => shown.push(id) }));
    app._setView = FocusWriterApp.prototype._setView.bind(app);
    app._setupFocusFullscreen();

    await app._toggleFocusFullscreen();
    expect(app.root.hasAttribute("data-panel-open")).toBe(false);

    fullscreenElement = document.documentElement;
    document.dispatchEvent(new Event("fullscreenchange"));
    fullscreenElement = null;
    document.dispatchEvent(new Event("fullscreenchange"));
    await vi.waitFor(() => expect(app._activeView).toBe("graph"));

    expect(app.root.getAttribute("data-panel-open")).toBe("context");
    expect(app.shell.setView).toHaveBeenLastCalledWith("graph");
    expect(shown).toContain("graph");
  });

  it("rolls back workspace and Sidebar state when fullscreen permission is denied", async () => {
    app._activeView = "canvas";
    app._setView = vi.fn((id) => {
      app._activeView = id;
      app.root.removeAttribute("data-panel-open");
    });
    document.documentElement.requestFullscreen.mockRejectedValueOnce(new Error("denied"));

    await app._toggleFocusFullscreen();

    expect(app._setView.mock.calls.map(([id]) => id)).toEqual(["editor", "canvas"]);
    expect(app.root.getAttribute("data-panel-open")).toBe("context");
  });

  it("ignores a second toggle while a fullscreen transition is pending", async () => {
    let finishRequest;
    document.documentElement.requestFullscreen.mockImplementationOnce(
      () => new Promise((resolve) => { finishRequest = resolve; })
    );

    const first = app._toggleFocusFullscreen();
    const second = app._toggleFocusFullscreen();

    expect(document.documentElement.requestFullscreen).toHaveBeenCalledOnce();
    finishRequest();
    await Promise.all([first, second]);
  });
});
