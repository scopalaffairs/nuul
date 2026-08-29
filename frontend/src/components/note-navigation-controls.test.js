import { describe, it, expect, vi } from "vitest";
import { FocusWriter, noteNavigationMarkup } from "./focus-writer.js";

describe("note navigation controls", () => {
  it("renders back and forward immediately beside New Session, with no delete button", () => {
    const host = document.createElement("div");
    host.innerHTML = noteNavigationMarkup();
    const actions = [...host.querySelectorAll("[data-action]")].map((button) => button.dataset.action);
    expect(actions).toEqual(["note-back", "note-forward", "new-session"]);
    expect(host.querySelector('[data-action="delete"]')).toBeNull();
    expect(host.querySelector('[data-action="note-back"]').disabled).toBe(true);
    expect(host.querySelector('[data-action="note-forward"]').disabled).toBe(true);
  });

  it("delegates note navigation to the app callbacks", () => {
    const writer = Object.create(FocusWriter.prototype);
    writer.onNavigateBack = vi.fn();
    writer.onNavigateForward = vi.fn();
    writer.handleToolbarAction("note-back");
    writer.handleToolbarAction("note-forward");
    expect(writer.onNavigateBack).toHaveBeenCalledTimes(1);
    expect(writer.onNavigateForward).toHaveBeenCalledTimes(1);
  });

  it("delegates New Session to the app-owned transition", () => {
    const writer = Object.create(FocusWriter.prototype);
    writer.onNewSession = vi.fn();
    writer.handleToolbarAction("new-session");
    expect(writer.onNewSession).toHaveBeenCalledTimes(1);
  });

  it("updates disabled states without rebuilding the toolbar", () => {
    document.body.innerHTML = `<div id="ws-editor">${noteNavigationMarkup()}</div>`;
    const writer = Object.create(FocusWriter.prototype);
    writer.containerId = "ws-editor";
    writer.setNavigationState({ canGoBack: true, canGoForward: false });
    expect(document.querySelector('[data-action="note-back"]').disabled).toBe(false);
    expect(document.querySelector('[data-action="note-forward"]').disabled).toBe(true);
  });
});
