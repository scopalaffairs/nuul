import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";

/**
 * The plane/card gesture split, driven through real dispatched events.
 *
 * The bug these guard: _onCardPointerDown called ev.stopPropagation() to "keep
 * d3.zoom out of the gesture", but d3.zoom binds wheel/mousedown/dblclick/
 * touchstart and never pointerdown (d3-zoom/src/zoom.js), so the call was
 * inert. The mousedown from the same press still started a pan; the plane
 * translated by the same delta the card did and the card left the cursor
 * behind at twice its speed. The fix is zoom.filter() — the predicate every
 * d3 handler consults — so these tests dispatch the full event sequence a
 * browser produces rather than calling the handlers directly.
 *
 * Two halves, and the second matters as much as the first: the filter must
 * decline card presses WITHOUT also disowning the gestures that are genuinely
 * the plane's (wheel anywhere, drag on empty space).
 */
describe("canvas gestures against d3.zoom", () => {
  let originalFetch;

  beforeEach(() => {
    originalFetch = globalThis.fetch;
    localStorage.clear();
    document.body.innerHTML = `<div id="host"></div>`;
    globalThis.fetch = vi.fn(() =>
      Promise.resolve({ ok: true, json: () => Promise.resolve({ id: "n1", content: "# T\n\nbody" }) })
    );
  });
  afterEach(() => { globalThis.fetch = originalFetch; });

  const pointer = (type, x, y) => {
    const ev = new Event(type, { bubbles: true, cancelable: true });
    ev.clientX = x; ev.clientY = y; ev.pointerId = 1; ev.button = 0;
    return ev;
  };
  // jsdom rejects the view init ("not of type Window"), so it is patched on
  // after construction — d3's dragDisable reads event.view.
  const mouse = (type, x, y, init = {}) => {
    const ev = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, ...init });
    Object.defineProperty(ev, "view", { value: window, configurable: true });
    return ev;
  };

  const press = (el, x, y) => {
    el.dispatchEvent(pointer("pointerdown", x, y));
    el.dispatchEvent(mouse("mousedown", x, y));
  };
  const move = (x, y) => {
    window.dispatchEvent(pointer("pointermove", x, y));
    window.dispatchEvent(mouse("mousemove", x, y));
  };
  const release = (x, y) => {
    window.dispatchEvent(pointer("pointerup", x, y));
    window.dispatchEvent(mouse("mouseup", x, y));
  };

  async function boardWithOneCard() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._addNote("n1");
    return view;
  }

  it("a card drag does not pan the plane — the card follows the cursor 1:1", async () => {
    const view = await boardWithOneCard();
    const card = view.worldEl.querySelector('.cv-card[data-id="n1"]');
    const start = { x: view.state.cards.get("n1").x, y: view.state.cards.get("n1").y };

    press(card, 100, 100);
    for (let i = 1; i <= 10; i++) move(100 + i * 10, 100);
    release(200, 100);

    const c = view.state.cards.get("n1");
    expect(view.state.camera, "the drag panned the plane (d3.zoom engaged)").toBeNull();
    expect(c.x, "card did not follow the cursor 1:1").toBe(start.x + 100);
    expect(c.y).toBe(start.y);
  });

  it("a press on the remove button neither pans nor drags", async () => {
    const view = await boardWithOneCard();
    const btn = view.worldEl.querySelector('.cv-card[data-id="n1"] .cv-card-remove');

    press(btn, 100, 100);
    move(160, 160);
    release(160, 160);

    expect(view.state.camera, "the remove button panned the plane").toBeNull();
    expect(view._drag, "the remove button opened a card drag").toBeNull();
  });

  // --- the plane still owns what is genuinely the plane's -------------------

  it("dragging empty plane still pans — the filter did not disable panning", async () => {
    const view = await boardWithOneCard();

    press(view.viewportEl, 100, 100);
    move(140, 130);
    release(140, 130);

    expect(view.state.camera, "the plane no longer pans at all").not.toBeNull();
    expect(view.state.camera.x).toBeCloseTo(40, 5);
    expect(view.state.camera.y).toBeCloseTo(30, 5);
  });

  it("the wheel still zooms while the pointer rests over a card", async () => {
    const view = await boardWithOneCard();
    const card = view.worldEl.querySelector('.cv-card[data-id="n1"]');

    card.dispatchEvent(new WheelEvent("wheel", { bubbles: true, cancelable: true, clientX: 100, clientY: 100, deltaY: -100 }));

    expect(view.state.camera, "a wheel over a card was swallowed by the card").not.toBeNull();
    expect(view.state.camera.k, "the wheel did not zoom").toBeGreaterThan(1);
  });

  /**
   * Touch and right-click go through the predicate directly: jsdom has no
   * TouchEvent and synthesising d3's multi-touch gesture state proves nothing
   * about the rule. The rule is what is under test.
   */
  describe("zoom.filter predicate", () => {
    const filterOf = (view) => view.zoom.filter();
    const at = (type, el, extra = {}) => ({ type, target: el, ...extra });

    it("declines a one-finger touch that starts on a card", async () => {
      const view = await boardWithOneCard();
      const card = view.worldEl.querySelector('.cv-card[data-id="n1"]');
      expect(filterOf(view)(at("touchstart", card, { touches: { length: 1 } }))).toBe(false);
    });

    it("allows a pinch even when it starts on a card", async () => {
      const view = await boardWithOneCard();
      const card = view.worldEl.querySelector('.cv-card[data-id="n1"]');
      expect(filterOf(view)(at("touchstart", card, { touches: { length: 2 } }))).toBe(true);
    });

    it("allows a one-finger touch on empty plane", async () => {
      const view = await boardWithOneCard();
      expect(filterOf(view)(at("touchstart", view.viewportEl, { touches: { length: 1 } }))).toBe(true);
    });

    it("keeps d3's own rules: no right-click pan, ctrl+wheel still zooms", async () => {
      const view = await boardWithOneCard();
      const f = filterOf(view);
      expect(f(at("mousedown", view.viewportEl, { button: 2 })), "right-click panned").toBe(false);
      expect(f(at("mousedown", view.viewportEl, { button: 0, ctrlKey: true }))).toBe(false);
      expect(f(at("wheel", view.viewportEl, { ctrlKey: true })), "pinch-zoom was declined").toBe(true);
    });
  });
});
