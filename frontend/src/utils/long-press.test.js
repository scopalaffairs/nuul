import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { onLongPress } from "./long-press.js";

// jsdom has no PointerEvent constructor, so pointer events are faked. Real
// pointer events always carry a pointerType; "touch" is the default here
// because that is the gesture the recognizer exists for.
function pointer(type, { x = 0, y = 0, id = 1, pointerType = "touch" } = {}) {
  const e = new Event(type, { bubbles: true });
  e.clientX = x;
  e.clientY = y;
  e.pointerId = id;
  e.pointerType = pointerType;
  return e;
}

const clickOn = (el) =>
  el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));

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

/**
 * A long press must consume the tap it grew out of. Touch pointers get
 * implicit pointer capture to the pointerdown target, so the compatibility
 * click that follows the finger-lift lands on the pressed element — and both
 * consumers bind a click to exactly that element (context-panel's
 * .ctx-graph-node carries an inline onclick=, timeline-view delegates click on
 * .tl-item). Unsuppressed, one hold performs two actions.
 *
 * Every test here dispatches either the click or a following pointerdown, so
 * each leaves the (document-level) suppressor disarmed for the next test.
 */
describe("onLongPress click suppression", () => {
  let row;
  let onRowClick;
  beforeEach(() => {
    row = root.querySelector(".row");
    onRowClick = vi.fn();
    row.addEventListener("click", onRowClick);
  });

  it("swallows the compatibility click that follows a touch long-press", () => {
    onLongPress(root, vi.fn(), { selector: ".row" });
    row.dispatchEvent(pointer("pointerdown", { pointerType: "touch" }));
    vi.advanceTimersByTime(500);
    row.dispatchEvent(pointer("pointerup", { pointerType: "touch" }));
    clickOn(row);
    expect(onRowClick, "the pressed row's own click handler ran after a long press").not.toHaveBeenCalled();
  });

  it("defeats an inline onclick handler on the pressed element, not just delegated listeners", () => {
    // context-panel renders each graph node with onclick="…_openNeighbor(…)".
    // An event handler content attribute registers a BUBBLE-phase listener on
    // the target element, which is exactly what el.onclick = fn registers —
    // jsdom does not compile the attribute form (no runScripts), so the
    // equivalent IDL form stands in for it. Capture-phase stopPropagation at
    // document means the event never reaches the target at all.
    const inline = vi.fn();
    row.onclick = inline;
    onLongPress(root, vi.fn(), { selector: ".row" });
    row.dispatchEvent(pointer("pointerdown", { pointerType: "touch" }));
    vi.advanceTimersByTime(500);
    row.dispatchEvent(pointer("pointerup", { pointerType: "touch" }));
    clickOn(row);
    expect(inline).not.toHaveBeenCalled();
    row.onclick = null;
  });

  it("does not swallow a click when no long press fired", () => {
    onLongPress(root, vi.fn(), { selector: ".row" });
    row.dispatchEvent(pointer("pointerdown", { pointerType: "touch" }));
    vi.advanceTimersByTime(200); // released before the delay — an ordinary tap
    row.dispatchEvent(pointer("pointerup", { pointerType: "touch" }));
    clickOn(row);
    expect(onRowClick).toHaveBeenCalledTimes(1);
  });

  it("does not swallow the click after a MOUSE long press — there is no compatibility click to eat", () => {
    // Desktop path that works today: holding the button >500ms on a row fires
    // the handler, the consumer bails out via viewport.isPhone(), and the
    // click still opens the note.
    const handler = vi.fn();
    onLongPress(root, handler, { selector: ".row" });
    row.dispatchEvent(pointer("pointerdown", { pointerType: "mouse" }));
    vi.advanceTimersByTime(500);
    expect(handler).toHaveBeenCalledTimes(1); // the press really did fire
    row.dispatchEvent(pointer("pointerup", { pointerType: "mouse" }));
    clickOn(row);
    expect(onRowClick).toHaveBeenCalledTimes(1);
  });

  it("disarms on the next pointerdown, so a deliberate tap is not eaten when the UA suppressed the click", () => {
    // iOS commonly suppresses the compatibility click when the hold starts a
    // callout/selection. The blocker must not survive into the user's next
    // tap — which is why it disarms on pointerdown as well as on click, with
    // no timer.
    onLongPress(root, vi.fn(), { selector: ".row" });
    row.dispatchEvent(pointer("pointerdown", { pointerType: "touch" }));
    vi.advanceTimersByTime(500);
    row.dispatchEvent(pointer("pointerup", { pointerType: "touch" }));
    // No compatibility click arrives. The user taps something else instead:
    const other = document.createElement("button");
    document.body.appendChild(other);
    const onOther = vi.fn();
    other.addEventListener("click", onOther);
    other.dispatchEvent(pointer("pointerdown", { pointerType: "touch" }));
    clickOn(other);
    expect(onOther, "the blocker outlived its gesture and ate a deliberate tap").toHaveBeenCalledTimes(1);
  });

  it("swallows only one click, then stops interfering", () => {
    onLongPress(root, vi.fn(), { selector: ".row" });
    row.dispatchEvent(pointer("pointerdown", { pointerType: "touch" }));
    vi.advanceTimersByTime(500);
    row.dispatchEvent(pointer("pointerup", { pointerType: "touch" }));
    clickOn(row); // eaten
    clickOn(row); // a genuine second tap's click
    expect(onRowClick).toHaveBeenCalledTimes(1);
  });
});
