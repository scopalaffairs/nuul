import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import FocusWriterApp from "./main-focus.js";

/**
 * The save-status ticker repaints "Gespeichert · vor 20s" every 5 seconds.
 *
 * Left ungated it is a wakeup every 5 seconds for as long as the tab exists,
 * including hours spent backgrounded on a phone, to repaint a label nobody can
 * see. Nothing about that is visible in the UI, which is why it survived: the
 * only way to notice is to look for it.
 *
 * `_tickSave` is called on the prototype against a stub rather than through a
 * constructed app. Building a FocusWriterApp boots Tiptap, the shell and every
 * panel; the method itself touches only `this._saveTick`, `this._savedAt` and
 * the DOM, so a stub exercises exactly what is under test and nothing else.
 */

function runTicker(self) {
  FocusWriterApp.prototype._tickSave.call(self);
  return self;
}

function saveStatusEl() {
  document.body.innerHTML = `<div id="saveStatus"><span class="save-text">x</span></div>`;
  return document.querySelector(".save-text");
}

let hidden = false;

beforeEach(() => {
  vi.useFakeTimers();
  hidden = false;
  Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
});

afterEach(() => {
  vi.useRealTimers();
  document.body.innerHTML = "";
});

function setHidden(value) {
  hidden = value;
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("save-status ticker", () => {
  it("updates the label while the tab is visible", () => {
    const txt = saveStatusEl();
    runTicker({ _savedAt: Date.now() - 20000 });

    vi.advanceTimersByTime(5000);
    expect(txt.textContent).toBe("Gespeichert · vor 25s");
  });

  it("stops ticking while the tab is hidden", () => {
    const txt = saveStatusEl();
    runTicker({ _savedAt: Date.now() - 20000 });

    setHidden(true);
    txt.textContent = "untouched";
    vi.advanceTimersByTime(60000);
    expect(
      txt.textContent,
      "the ticker kept firing while hidden — that is a wakeup every 5s, forever, " +
        "to repaint a label nobody can see"
    ).toBe("untouched");
  });

  it("catches the label up immediately on return rather than after a tick", () => {
    const txt = saveStatusEl();
    const self = runTicker({ _savedAt: Date.now() - 10000 });

    setHidden(true);
    vi.advanceTimersByTime(120000);
    txt.textContent = "stale";
    setHidden(false);

    // Before any interval fires: `_savedAt` is a timestamp, so the elapsed time
    // is known without the interval having run through it.
    expect(txt.textContent).toBe("Gespeichert · vor 2m");
    expect(self._saveTick, "the interval was not restarted on return").toBeTruthy();
  });

  it("resumes ticking after returning", () => {
    const txt = saveStatusEl();
    runTicker({ _savedAt: Date.now() - 10000 });

    setHidden(true);
    vi.advanceTimersByTime(50000);
    setHidden(false);
    vi.advanceTimersByTime(5000);

    expect(txt.textContent).toBe("Gespeichert · vor 1m");
  });

  /**
   * `_tickSave` runs on every successful save. Binding the visibility listener
   * inside it without a guard would stack one listener per save, so by the
   * fiftieth save a single tab-switch would clear and restart the interval
   * fifty times — and the last restart wins, leaving orphaned intervals from
   * the ones before it.
   */
  it("binds the visibility listener once across many saves", () => {
    saveStatusEl();
    const spy = vi.spyOn(document, "addEventListener");
    const self = { _savedAt: Date.now() };

    for (let i = 0; i < 5; i++) runTicker(self);

    const bound = spy.mock.calls.filter(([type]) => type === "visibilitychange");
    expect(bound).toHaveLength(1);
    spy.mockRestore();
  });

  it("leaves no interval running once hidden, however many saves preceded it", () => {
    const txt = saveStatusEl();
    const self = { _savedAt: Date.now() - 20000 };
    for (let i = 0; i < 5; i++) runTicker(self);

    setHidden(true);
    txt.textContent = "untouched";
    vi.advanceTimersByTime(60000);
    expect(
      txt.textContent,
      "an earlier save's interval outlived the one _tickSave last assigned"
    ).toBe("untouched");
  });
});
