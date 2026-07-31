import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { onLongPress } from "./long-press.js";

function pointer(type, { x = 0, y = 0, id = 1 } = {}) {
  const e = new Event(type, { bubbles: true });
  e.clientX = x;
  e.clientY = y;
  e.pointerId = id;
  return e;
}

let root;
beforeEach(() => {
  vi.useFakeTimers();
  document.body.innerHTML = `<div id="root"><button class="row" data-id="a">A</button></div>`;
  root = document.getElementById("root");
});
afterEach(() => vi.useRealTimers());

describe("onLongPress", () => {
  it("fires after the delay", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(500);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("does not fire before the delay", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(300);
    expect(handler).not.toHaveBeenCalled();
  });

  it("cancels when the pointer lifts early", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(200);
    root.dispatchEvent(pointer("pointerup"));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });

  it("cancels when the pointer moves past the tolerance — a scroll, not a press", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown", { x: 0, y: 0 }));
    root.dispatchEvent(pointer("pointermove", { x: 0, y: 30 }));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });

  it("tolerates small jitter", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown", { x: 0, y: 0 }));
    root.dispatchEvent(pointer("pointermove", { x: 3, y: 4 }));
    vi.advanceTimersByTime(500);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("cancels on pointercancel", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown"));
    root.dispatchEvent(pointer("pointercancel"));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });

  it("respects a delegation selector and exposes the matched element", () => {
    const handler = vi.fn();
    onLongPress(root, handler, { selector: ".row" });
    const row = root.querySelector(".row");
    row.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(500);
    expect(handler).toHaveBeenCalledTimes(1);
    expect(handler.mock.calls[0][0].longPressTarget).toBe(row);
  });

  it("ignores presses outside the selector", () => {
    const handler = vi.fn();
    onLongPress(root, handler, { selector: ".nope" });
    root.querySelector(".row").dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });

  it("stops firing after unsubscribe", () => {
    const handler = vi.fn();
    const off = onLongPress(root, handler);
    off();
    root.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });
});
