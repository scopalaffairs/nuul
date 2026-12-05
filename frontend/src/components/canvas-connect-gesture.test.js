import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";

/**
 * The connect gesture, driven through real dispatched events — the same
 * approach canvas-drag.test.js takes, and for the same reason: the bug this
 * subsystem can have is not "the handler computes the wrong number", it is
 * "two gestures both claimed the same press".
 *
 * The ownership rule under test, in one sentence:
 *
 *   the plane owns every press that is not on a card; a card owns its own
 *   presses and decides drag-or-connect at ONE entry point; an edge only ever
 *   interprets a press that turned out to be a tap.
 *
 * That rule is why there is no new stopPropagation() anywhere in the view: the
 * handle sits inside .cv-card, which zoom.filter() already declines.
 */
describe("the connect gesture", () => {
  let originalFetch;

  beforeEach(() => {
    originalFetch = globalThis.fetch;
    localStorage.clear();
    document.body.innerHTML = `<div id="host"></div>`;
    globalThis.fetch = vi.fn((url) =>
      Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ id: String(url).split("/").pop(), content: "# T\n\nbody" }),
      })
    );
  });
  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const pointer = (type, x, y) => {
    const ev = new Event(type, { bubbles: true, cancelable: true });
    ev.clientX = x; ev.clientY = y; ev.pointerId = 1; ev.button = 0;
    return ev;
  };
  const mouse = (type, x, y, init = {}) => {
    const ev = new MouseEvent(type, {
      bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, ...init,
    });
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

  async function board() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._addNote("n1", { x: 0, y: 0 });
    await view._addNote("n2", { x: 400, y: 0 });
    return view;
  }

  const handleOf = (view, id) => view._cardEl(id).querySelector(".cv-conn-handle");

  /** jsdom has no layout, so elementFromPoint answers nothing useful. The
   *  gesture asks the view which card is under the pointer through one
   *  method, and stubbing that method is honest: the geometry it wraps is
   *  browser behaviour, not our logic. */
  const dropOn = (view, noteId) =>
    vi.spyOn(view, "_cardAtPoint").mockReturnValue(noteId);

  describe("the handle", () => {
    it("every card carries exactly one connection handle", async () => {
      const view = await board();
      expect(view.worldEl.querySelectorAll(".cv-card .cv-conn-handle")).toHaveLength(2);
      expect(view._cardEl("n1").querySelectorAll(".cv-conn-handle")).toHaveLength(1);
    });

    it("is a real 44px target with an accessible name", async () => {
      const view = await board();
      const handle = handleOf(view, "n1");
      expect(handle.getAttribute("aria-label")).toBeTruthy();
      const css = [...document.head.querySelectorAll("style")].map((s) => s.textContent).join("");
      expect(css).toMatch(/\.cv-conn-handle\{[^}]*min-width:var\(--touch-min\)/);
      expect(css).toMatch(/\.cv-conn-handle\{[^}]*min-height:var\(--touch-min\)/);
    });

    it("hides itself only where hover exists, so touch can still reach it", async () => {
      await board();
      const css = [...document.head.querySelectorAll("style")].map((s) => s.textContent).join("");
      const guarded = css.match(/@media\s*\(hover:\s*hover\)\s*\{[\s\S]*?opacity:0[\s\S]*?\}/);
      expect(guarded, "the handle is hidden unconditionally — unreachable on touch")
        .not.toBeNull();
    });
  });

  describe("ownership", () => {
    it("a press on the handle opens a connect gesture, not a card drag", async () => {
      const view = await board();
      press(handleOf(view, "n1"), 10, 10);
      expect(view._connect, "the handle did not start a connect").not.toBeNull();
      expect(view._connect.source).toBe("n1");
      expect(view._drag, "the handle started a card drag as well").toBeNull();
      release(10, 10);
    });

    it("a press on the card body still drags the card", async () => {
      const view = await board();
      press(view._cardEl("n1"), 10, 10);
      expect(view._drag).not.toBeNull();
      expect(view._connect).toBeNull();
      release(10, 10);
    });

    it("dragging the handle does not move the card", async () => {
      const view = await board();
      const before = { ...view.state.cards.get("n1") };
      dropOn(view, null);
      press(handleOf(view, "n1"), 10, 10);
      move(120, 90);
      release(120, 90);
      const after = view.state.cards.get("n1");
      expect(after.x).toBe(before.x);
      expect(after.y).toBe(before.y);
    });

    it("dragging the handle does not pan the plane", async () => {
      const view = await board();
      dropOn(view, null);
      press(handleOf(view, "n1"), 10, 10);
      move(120, 90);
      release(120, 90);
      expect(view.state.camera, "the connect drag panned the plane").toBeNull();
    });

    it("the plane still pans from empty space", async () => {
      const view = await board();
      press(view.viewportEl, 100, 100);
      move(140, 130);
      release(140, 130);
      expect(view.state.camera).not.toBeNull();
    });
  });

  describe("creating a connection", () => {
    it("releasing on another card connects the two", async () => {
      const view = await board();
      dropOn(view, "n2");
      press(handleOf(view, "n1"), 10, 10);
      move(300, 10);
      release(300, 10);

      const conns = [...view.state.connections.values()];
      expect(conns).toHaveLength(1);
      expect(conns[0].source).toBe("n1");
      expect(conns[0].target).toBe("n2");
      expect(conns[0].relation, "a fresh drag must not pick a type").toBe("relates");
      expect(conns[0].label).toBe("");
    });

    it("draws a preview while dragging and removes it on release", async () => {
      const view = await board();
      dropOn(view, "n2");
      press(handleOf(view, "n1"), 10, 10);
      move(200, 10);
      expect(view.edgesEl.querySelector(".cv-edge-preview")).not.toBeNull();
      release(200, 10);
      expect(view.edgesEl.querySelector(".cv-edge-preview")).toBeNull();
    });

    it("marks the card under the pointer as a drop target, and unmarks it", async () => {
      const view = await board();
      const spy = dropOn(view, "n2");
      press(handleOf(view, "n1"), 10, 10);
      move(300, 10);
      expect(view._cardEl("n2").classList.contains("is-drop-target")).toBe(true);
      spy.mockReturnValue(null);
      move(320, 200);
      expect(view._cardEl("n2").classList.contains("is-drop-target")).toBe(false);
      release(320, 200);
    });

    it("releasing on the source card cancels", async () => {
      const view = await board();
      dropOn(view, "n1");
      press(handleOf(view, "n1"), 10, 10);
      move(30, 10);
      release(30, 10);
      expect(view.state.connections.size).toBe(0);
    });

    it("Escape mid-drag cancels and clears the preview", async () => {
      const view = await board();
      dropOn(view, "n2");
      press(handleOf(view, "n1"), 10, 10);
      move(200, 10);
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      expect(view._connect).toBeNull();
      expect(view.edgesEl.querySelector(".cv-edge-preview")).toBeNull();
      release(200, 10);
      expect(view.state.connections.size).toBe(0);
    });

    it("a connect gesture never opens the note", async () => {
      const onOpenNote = vi.fn();
      const view = new CanvasView({ onOpenNote });
      view.mount(document.getElementById("host"));
      await view._addNote("n1", { x: 0, y: 0 });
      await view._addNote("n2", { x: 400, y: 0 });
      dropOn(view, "n2");

      press(handleOf(view, "n1"), 10, 10);
      move(300, 10);
      release(300, 10);

      expect(onOpenNote, "the connect gesture opened the note in the editor")
        .not.toHaveBeenCalled();
    });
  });

  describe("the duplicate-drag policy", () => {
    it("a second plain drag between the same pair does not stack a duplicate", async () => {
      const view = await board();
      dropOn(view, "n2");
      view._connectTo("n1", "n2");
      view._connectTo("n1", "n2");
      expect(view.state.connections.size).toBe(1);
    });

    it("collapses in the reverse direction too, because a plain line is symmetric", async () => {
      const view = await board();
      view._connectTo("n1", "n2");
      view._connectTo("n2", "n1");
      expect(view.state.connections.size).toBe(1);
    });

    it("a LABELLED edge never blocks a new plain drag — that is a second reading", async () => {
      const view = await board();
      const first = view._connectTo("n1", "n2");
      view._updateEdge(first, { label: "vielleicht dieselbe Vermeidung?" });
      view._connectTo("n1", "n2");
      expect(view.state.connections.size, "the multigraph was collapsed by policy").toBe(2);
    });

    it("a TYPED edge never blocks a new plain drag", async () => {
      const view = await board();
      const first = view._connectTo("n1", "n2");
      view._updateEdge(first, { relation: "contrasts" });
      view._connectTo("n1", "n2");
      expect(view.state.connections.size).toBe(2);
    });

    it("selects the existing edge instead, so the gesture still does something", async () => {
      const view = await board();
      const first = view._connectTo("n1", "n2");
      const again = view._connectTo("n1", "n2");
      expect(again).toBe(first);
      expect(view._selectedEdgeId).toBe(first);
    });
  });
});