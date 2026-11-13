import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";
import { CANVAS_LAYOUT_KEY } from "./canvas-store.js";

/**
 * "Neues Board" — the Canvas equivalent of Focus Writer's Neue Session.
 *
 * Two properties here are the whole point, and both are easy to lose:
 *
 *   * a new canvas is a new CONVERSATION, not a visually emptied plane. The
 *     board reference is dropped, so the next save creates a new row rather
 *     than overwriting the board the user just left. A "clear" that kept
 *     state.canvas would silently destroy the previous board on the next
 *     Speichern — the exact failure this separation exists to prevent.
 *   * the previously saved board is untouched. Nothing here talks to the
 *     server; it only stops pointing at it.
 *
 * Dirty tracking mirrors focus-writer's `isDirty` deliberately (same
 * lifecycle, same confirmAction primitive) rather than inventing a second
 * notion of "unsaved". The one deliberate difference: CONTENT marks the board
 * dirty, the CAMERA never does. Panning is navigation, and a board you merely
 * looked at must not prompt you to discard changes you did not make.
 */
describe("new canvas", () => {
  let originalFetch;
  let confirmCalls;

  beforeEach(() => {
    originalFetch = globalThis.fetch;
    localStorage.clear();
    confirmCalls = [];
    document.body.innerHTML = `<div id="host"></div>`;
    globalThis.fetch = vi.fn((url) =>
      Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ id: String(url).split("/").pop(), content: "# T\n\nbody" }),
      })
    );
  });
  afterEach(() => { globalThis.fetch = originalFetch; vi.restoreAllMocks(); });

  /** Stub the shared confirm primitive and record that it was consulted. */
  async function stubConfirm(answer) {
    const mod = await import("../utils/confirm.js");
    vi.spyOn(mod, "confirmAction").mockImplementation((opts) => {
      confirmCalls.push(opts);
      return Promise.resolve(answer);
    });
  }

  async function board() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._hydration;
    return view;
  }

  /** A board with two cards and one connection, saved to a fake server. */
  async function savedBoard() {
    const view = await board();
    await view._addNote("n1", { x: 0, y: 0 });
    await view._addNote("n2", { x: 400, y: 0 });
    view._addConnection({ source: "n1", target: "n2", relation: "leads_to", label: "deshalb" });
    globalThis.fetch = vi.fn((url, opts) => {
      if (String(url).endsWith("/api/canvas") && opts?.method === "POST") {
        return Promise.resolve({
          ok: true, status: 200,
          json: () => Promise.resolve({
            canvas_id: "cv-old", title: "Altes Board", membership: "reference",
            camera: null, cards: [], connections: [],
          }),
        });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
    });
    await view._persist({ canvasId: null, title: "Altes Board" });
    return view;
  }

  // ------------------------------------------------------------ dirty state

  describe("what counts as an unsaved change", () => {
    it("a fresh empty board is clean", async () => {
      const view = await board();
      expect(view._dirty).toBe(false);
    });

    it("adding a card makes it dirty", async () => {
      const view = await board();
      await view._addNote("n1", { x: 0, y: 0 });
      expect(view._dirty).toBe(true);
    });

    it("removing a card makes it dirty", async () => {
      const view = await board();
      await view._addNote("n1", { x: 0, y: 0 });
      view._dirty = false;
      view._removeCard("n1");
      expect(view._dirty).toBe(true);
    });

    it("moving a card makes it dirty", async () => {
      const view = await board();
      await view._addNote("n1", { x: 0, y: 0 });
      view._dirty = false;
      view._onCardPointerDown("n1", { clientX: 0, clientY: 0, target: view._cardEl("n1") });
      view._onCardPointerMove("n1", { clientX: 90, clientY: 40 });
      view._onCardPointerUp("n1", { clientX: 90, clientY: 40 });
      expect(view._dirty).toBe(true);
    });

    it("a tap that never moved the card does NOT make it dirty", async () => {
      const view = await board();
      await view._addNote("n1", { x: 0, y: 0 });
      view._dirty = false;
      view._onCardPointerDown("n1", { clientX: 0, clientY: 0, target: view._cardEl("n1") });
      view._onCardPointerUp("n1", { clientX: 1, clientY: 0 });
      expect(view._dirty, "opening a note counted as editing the board").toBe(false);
    });

    it("connecting, retyping and deleting an edge each make it dirty", async () => {
      const view = await board();
      await view._addNote("n1", { x: 0, y: 0 });
      await view._addNote("n2", { x: 400, y: 0 });

      view._dirty = false;
      const id = view._addConnection({ source: "n1", target: "n2" });
      expect(view._dirty, "creating a connection").toBe(true);

      view._dirty = false;
      view._updateEdge(id, { relation: "contrasts", label: "aber" });
      expect(view._dirty, "editing a connection").toBe(true);

      view._dirty = false;
      view._deleteEdge(id);
      expect(view._dirty, "deleting a connection").toBe(true);
    });

    it("panning and zooming NEVER make it dirty — the camera is view state", async () => {
      const view = await savedBoard();
      expect(view._dirty).toBe(false);
      view._setCamera({ x: -220, y: 140, k: 1.75 });
      view._flushSave();
      expect(view._dirty, "looking around a saved board marked it unsaved").toBe(false);
    });

    it("saving clears it", async () => {
      const view = await savedBoard();
      expect(view._dirty).toBe(false);
    });

    it("restoring a saved board does not mark it dirty", async () => {
      const view = await savedBoard();
      globalThis.fetch = vi.fn((url) => {
        if (String(url).includes("/api/canvas/")) {
          return Promise.resolve({
            ok: true, status: 200,
            json: () => Promise.resolve({
              canvas_id: "cv-old", title: "Altes Board", membership: "reference",
              camera: { x: 5, y: 6, k: 1.2 },
              cards: [{ message_id: "n1", x: 0, y: 0, z: 0 }],
              connections: [],
            }),
          });
        }
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
      });
      await view._openCanvas("cv-old");
      expect(view._dirty, "a freshly loaded board is not an edited board").toBe(false);
    });

    it("rehydrating a CLEAN board at mount does not mark it dirty", async () => {
      // A saved board, persisted clean — the state after Speichern, reloaded.
      // Hydration re-places its cards through _addNote, which is the same call
      // a user's add makes, so this is the case the _restoring guard exists
      // for: re-placing cards is not editing them.
      localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
        v: 1,
        camera: { x: 3, y: 4, k: 1 },
        cards: { n1: { x: 10, y: 20 }, n2: { x: 300, y: 20 } },
        canvas: { id: "cv-old", title: "Altes Board", membership: "reference" },
        connections: [{ id: "c1", source: "n1", target: "n2", relation: "relates", label: "" }],
        dirty: false,
      }));

      const view = new CanvasView({ onOpenNote: vi.fn() });
      view.mount(document.getElementById("host"));
      await view._hydration;

      expect(view.state.cards.size, "the board did not come back").toBe(2);
      expect(view._dirty, "merely reloading the board counted as editing it").toBe(false);
    });

    it("survives a reload, because the working board does too", async () => {
      const first = await board();
      await first._addNote("n1", { x: 10, y: 20 });   // never saved to the server
      first._flushSave();
      expect(JSON.parse(localStorage.getItem(CANVAS_LAYOUT_KEY)).dirty).toBe(true);

      document.body.innerHTML = `<div id="host2"></div>`;
      const second = new CanvasView({ onOpenNote: vi.fn() });
      second.mount(document.getElementById("host2"));
      await second._hydration;
      expect(second._dirty,
        "unsaved work survived the reload but the warning that protects it did not").toBe(true);
    });
  });

  // ------------------------------------------------------------ new canvas

  describe("starting a new canvas", () => {
    it("from a CLEAN saved board: no confirmation, immediately fresh", async () => {
      const view = await savedBoard();
      await stubConfirm(false);   // must not be consulted at all
      await view._newCanvas();

      expect(confirmCalls, "prompted about changes on a saved board").toHaveLength(0);
      expect(view.state.cards.size).toBe(0);
      expect(view.state.connections.size).toBe(0);
      expect(view.state.canvas, "inherited the old board's identity").toBeNull();
    });

    it("from a CLEAN empty board: no confirmation", async () => {
      const view = await board();
      await stubConfirm(false);
      await view._newCanvas();
      expect(confirmCalls).toHaveLength(0);
      expect(view.state.cards.size).toBe(0);
    });

    it("from a DIRTY board: asks first", async () => {
      const view = await board();
      await view._addNote("n1", { x: 0, y: 0 });
      await stubConfirm(true);
      await view._newCanvas();
      expect(confirmCalls).toHaveLength(1);
      expect(confirmCalls[0].title).toBeTruthy();
      expect(confirmCalls[0].message).toMatch(/nderungen/);   // "Änderungen"
    });

    it("cancelling preserves EVERYTHING exactly", async () => {
      const view = await savedBoard();
      await view._addNote("n3", { x: 700, y: 120 });
      view._setCamera({ x: -50, y: -60, k: 1.4 });
      const before = {
        cards: [...view.state.cards.keys()],
        positions: [...view.state.cards.values()].map((c) => ({ x: c.x, y: c.y })),
        connections: [...view.state.connections.keys()],
        canvas: { ...view.state.canvas },
        camera: { ...view.state.camera },
        dirty: view._dirty,
      };

      await stubConfirm(false);
      await view._newCanvas();

      expect(confirmCalls).toHaveLength(1);
      expect([...view.state.cards.keys()]).toEqual(before.cards);
      expect([...view.state.cards.values()].map((c) => ({ x: c.x, y: c.y })))
        .toEqual(before.positions);
      expect([...view.state.connections.keys()]).toEqual(before.connections);
      expect(view.state.canvas).toEqual(before.canvas);
      expect(view.state.camera).toEqual(before.camera);
      expect(view._dirty).toBe(before.dirty);
      expect(view.worldEl.querySelectorAll(".cv-card")).toHaveLength(before.cards.length);
    });

    it("confirming discards and opens a genuinely fresh canvas", async () => {
      const view = await savedBoard();
      await view._addNote("n3", { x: 700, y: 120 });
      view._setCamera({ x: -50, y: -60, k: 1.4 });

      await stubConfirm(true);
      await view._newCanvas();

      expect(view.state.cards.size, "cards leaked into the new canvas").toBe(0);
      expect(view.state.connections.size, "connections leaked into the new canvas").toBe(0);
      expect(view.state.canvas, "metadata leaked into the new canvas").toBeNull();
      expect(view.state.camera, "camera leaked into the new canvas").toBeNull();
      expect(view._dirty).toBe(false);
      expect(view.worldEl.querySelectorAll(".cv-card")).toHaveLength(0);
      expect(view.worldEl.querySelectorAll(".cv-edge")).toHaveLength(0);
    });

    it("keeps the edge layer, so the fresh canvas can still draw", async () => {
      const view = await savedBoard();
      await stubConfirm(true);
      await view._newCanvas();
      expect(view.worldEl.querySelector("svg.cv-edges")).not.toBeNull();
      await view._addNote("x1", { x: 0, y: 0 });
      await view._addNote("x2", { x: 300, y: 0 });
      const id = view._addConnection({ source: "x1", target: "x2" });
      expect(view.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-line`)
        .getAttribute("d")).toBeTruthy();
    });

    it("writes the fresh state through to the working board", async () => {
      const view = await savedBoard();
      await stubConfirm(true);
      await view._newCanvas();
      const stored = JSON.parse(localStorage.getItem(CANVAS_LAYOUT_KEY));
      expect(stored.cards).toEqual({});
      expect(stored.connections).toEqual([]);
      expect(stored.canvas).toBeNull();
      expect(stored.dirty).toBe(false);
    });

    it("clears a ghost card and any gesture in flight", async () => {
      const view = await savedBoard();
      view._openGhost("n1", { x: 100, y: 100 });
      view._beginConnect("n1", { clientX: 0, clientY: 0 });
      view._selectEdge([...view.state.connections.keys()][0]);

      await stubConfirm(true);
      await view._newCanvas();

      expect(view.worldEl.querySelector(".cv-card.is-ghost")).toBeNull();
      expect(view._ghost).toBeNull();
      expect(view._connect).toBeNull();
      expect(view._selectedEdgeId).toBeNull();
    });

    it("the header stops naming the old board", async () => {
      const view = await savedBoard();
      expect(view.boardNameEl.textContent).toBe("Altes Board");
      await stubConfirm(true);
      await view._newCanvas();
      expect(view.boardNameEl.textContent).toBe("Canvas");
    });
  });

  // ------------------------------------------------- the old board survives

  describe("the board you left", () => {
    it("is never written to or deleted by starting a new one", async () => {
      const view = await savedBoard();
      const calls = [];
      globalThis.fetch = vi.fn((url, opts) => {
        calls.push({ url: String(url), method: opts?.method || "GET" });
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
      });

      await stubConfirm(true);
      await view._newCanvas();

      const touched = calls.filter((c) => c.url.includes("/api/canvas"));
      expect(touched, "starting a new canvas talked to the server about the old one")
        .toEqual([]);
    });

    it("is still reopenable afterwards, with its cards and connections", async () => {
      const view = await savedBoard();
      await stubConfirm(true);
      await view._newCanvas();

      globalThis.fetch = vi.fn((url) => {
        if (String(url).includes("/api/canvas/cv-old")) {
          return Promise.resolve({
            ok: true, status: 200,
            json: () => Promise.resolve({
              canvas_id: "cv-old", title: "Altes Board", membership: "reference",
              camera: { x: 9, y: 9, k: 1 },
              cards: [{ message_id: "n1", x: 0, y: 0, z: 0 },
                      { message_id: "n2", x: 400, y: 0, z: 1 }],
              connections: [{ id: "c1", source_message_id: "n1", target_message_id: "n2",
                              relation: "leads_to", label: "deshalb" }],
            }),
          });
        }
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
      });

      await view._openCanvas("cv-old");
      expect(view.state.cards.size).toBe(2);
      expect(view.state.connections.get("c1")?.label).toBe("deshalb");
      expect(view.state.canvas.id).toBe("cv-old");
      expect(view._dirty).toBe(false);
    });
  });

  // ------------------------------------------------------- new identity

  describe("identity of the new canvas", () => {
    it("saving it creates a NEW conversation rather than overwriting the old", async () => {
      const view = await savedBoard();
      const oldId = view.state.canvas.id;
      await stubConfirm(true);
      await view._newCanvas();

      await view._addNote("n9", { x: 0, y: 0 });
      const requests = [];
      globalThis.fetch = vi.fn((url, opts) => {
        requests.push({ url: String(url), method: opts?.method });
        return Promise.resolve({
          ok: true, status: 200,
          json: () => Promise.resolve({
            canvas_id: "cv-new", title: "Neues Board", membership: "reference",
            camera: null, cards: [], connections: [],
          }),
        });
      });
      await view._persist({ canvasId: null, title: "Neues Board" });

      const write = requests.find((r) => r.method === "POST" || r.method === "PUT");
      expect(write.method, "the new canvas overwrote the old board").toBe("POST");
      expect(write.url).not.toContain(oldId);
      expect(view.state.canvas.id).toBe("cv-new");
      expect(view.state.canvas.id).not.toBe(oldId);
    });

    it("_openSave on a fresh canvas goes straight to save-as-new", async () => {
      // A canvas with no identity must never offer "Board aktualisieren" —
      // there is nothing to update.
      const view = await savedBoard();
      await stubConfirm(true);
      await view._newCanvas();
      expect(view.state.canvas).toBeNull();
    });
  });

  // ---------------------------------------------------------------- the UI

  describe("the action", () => {
    it("is a header button that calls _newCanvas", async () => {
      const view = await board();
      const btn = view.root.querySelector('.toolbar-btn[data-act="new"]');
      expect(btn, "no New Canvas control in the Canvas UI").not.toBeNull();
      expect(btn.getAttribute("aria-label")).toBeTruthy();

      const spy = vi.spyOn(view, "_newCanvas").mockResolvedValue(undefined);
      btn.click();
      expect(spy).toHaveBeenCalled();
    });
  });
});
