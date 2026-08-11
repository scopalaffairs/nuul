import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";

/**
 * Edge controls: select, retype, label, delete.
 *
 * Two properties here are easy to lose and invisible when lost:
 *
 *   * an edge press must NOT be excluded from d3.zoom. Pressing a line and
 *     dragging still pans the plane; the edge only claims a press that turned
 *     out to be a tap. Excluding edges from the filter would kill panning
 *     wherever lines cross empty space, which on a full board is most of it.
 *   * the label is committed however the sheet is left. Dismissing a sheet is
 *     not "cancel" in this app — the boards sheet and the save sheet both read
 *     their input after the sheet is gone.
 */
describe("edge controls", () => {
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
  afterEach(() => { globalThis.fetch = originalFetch; vi.restoreAllMocks(); });

  async function boardWithEdge() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._addNote("n1", { x: 0, y: 0 });
    await view._addNote("n2", { x: 400, y: 0 });
    const id = view._addConnection({ source: "n1", target: "n2" });
    return { view, id, hit: view.edgesEl.querySelector(`[data-edge-id="${id}"] .cv-edge-hit`) };
  }

  const pointer = (type, x, y) => {
    const ev = new Event(type, { bubbles: true, cancelable: true });
    ev.clientX = x; ev.clientY = y; ev.pointerId = 1; ev.button = 0;
    return ev;
  };
  const clickAt = (el, downAt, upAt) => {
    el.dispatchEvent(pointer("pointerdown", downAt[0], downAt[1]));
    const click = new MouseEvent("click", {
      bubbles: true, cancelable: true, clientX: upAt[0], clientY: upAt[1],
    });
    el.dispatchEvent(click);
  };

  describe("selection", () => {
    it("a tap on an edge selects it", async () => {
      const { view, id, hit } = await boardWithEdge();
      const sheet = vi.spyOn(view, "_openEdgeSheet").mockResolvedValue(undefined);
      clickAt(hit, [100, 100], [101, 100]);
      expect(view._selectedEdgeId).toBe(id);
      expect(view.edgesEl.querySelector(".cv-edge").classList.contains("is-selected")).toBe(true);
      expect(sheet).toHaveBeenCalledWith(id);
    });

    it("a DRAG that started on an edge does not select it — that was a pan", async () => {
      const { view, hit } = await boardWithEdge();
      vi.spyOn(view, "_openEdgeSheet").mockResolvedValue(undefined);
      clickAt(hit, [100, 100], [180, 160]);
      expect(view._selectedEdgeId).toBeNull();
    });

    it("edges are not excluded from the zoom filter, so the plane still pans", async () => {
      const { view, hit } = await boardWithEdge();
      expect(view.zoom.filter()({ type: "mousedown", target: hit, button: 0 }),
        "excluding edges from the filter kills panning wherever lines cross").toBe(true);
    });

    it("tapping empty plane deselects", async () => {
      const { view, hit } = await boardWithEdge();
      vi.spyOn(view, "_openEdgeSheet").mockResolvedValue(undefined);
      clickAt(hit, [100, 100], [100, 100]);
      clickAt(view.worldEl, [300, 300], [300, 300]);
      expect(view._selectedEdgeId).toBeNull();
    });

    it("selecting an edge does not open a note", async () => {
      const onOpenNote = vi.fn();
      const view = new CanvasView({ onOpenNote });
      view.mount(document.getElementById("host"));
      await view._addNote("n1", { x: 0, y: 0 });
      await view._addNote("n2", { x: 400, y: 0 });
      const id = view._addConnection({ source: "n1", target: "n2" });
      vi.spyOn(view, "_openEdgeSheet").mockResolvedValue(undefined);
      clickAt(view.edgesEl.querySelector(`[data-edge-id="${id}"] .cv-edge-hit`), [10, 10], [10, 10]);
      expect(onOpenNote).not.toHaveBeenCalled();
    });
  });

  describe("keyboard", () => {
    const keydown = (key, target = document.body) => {
      const ev = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
      target.dispatchEvent(ev);
      return ev;
    };

    it("Delete removes the selected edge", async () => {
      const { view, id } = await boardWithEdge();
      view.show(null);
      view._selectEdge(id);
      keydown("Delete");
      expect(view.state.connections.size).toBe(0);
    });

    it("Backspace removes it too", async () => {
      const { view, id } = await boardWithEdge();
      view.show(null);
      view._selectEdge(id);
      keydown("Backspace");
      expect(view.state.connections.size).toBe(0);
    });

    it("does nothing while typing in an input", async () => {
      const { view, id } = await boardWithEdge();
      view.show(null);
      view._selectEdge(id);
      const input = document.createElement("input");
      document.body.appendChild(input);
      keydown("Backspace", input);
      expect(view.state.connections.size, "Backspace in a text field deleted an edge").toBe(1);
    });

    it("does nothing while the canvas is not the active workspace", async () => {
      const { view, id } = await boardWithEdge();
      view.hide();
      view._selectEdge(id);
      keydown("Delete");
      expect(view.state.connections.size).toBe(1);
    });

    it("does nothing when no edge is selected", async () => {
      const { view } = await boardWithEdge();
      view.show(null);
      view._selectEdge(null);
      keydown("Delete");
      expect(view.state.connections.size).toBe(1);
    });
  });

  describe("the sheet", () => {
    /** openSheet is mocked at module level: what matters is the CONTENT the
     *  view hands it and what the view does with the answer, not the sheet's
     *  own animation, which shell.css and sheet.js already own. */
    async function openWith(view, id, { answer = null, type } = {}) {
      const sheetModule = await import("./sheet.js");
      let captured = null;
      vi.spyOn(sheetModule, "openSheet").mockImplementation(({ content }) => {
        captured = content;
        if (type !== undefined) content.querySelector(".cv-edge-label").value = type;
        return Promise.resolve(answer);
      });
      await view._openEdgeSheet(id);
      return captured;
    }

    it("offers all five relations and a free-text field", async () => {
      const { view, id } = await boardWithEdge();
      const content = await openWith(view, id);
      expect(content.querySelector(".cv-edge-label")).not.toBeNull();
      for (const relation of ["relates", "leads_to", "contrasts", "supports", "questions"]) {
        expect(content.querySelector(`[data-sheet-item="rel:${relation}"]`),
          `no row for ${relation}`).not.toBeNull();
      }
      expect(content.querySelector('[data-sheet-item="del"]')).not.toBeNull();
    });

    it("puts the free text FIRST — it matters more than the vocabulary", async () => {
      const { view, id } = await boardWithEdge();
      const content = await openWith(view, id);
      const first = content.querySelector(".cv-edge-label, [data-sheet-item]");
      expect(first.classList.contains("cv-edge-label")).toBe(true);
    });

    it("changes the relation type", async () => {
      const { view, id } = await boardWithEdge();
      await openWith(view, id, { answer: "rel:contrasts" });
      expect(view.state.connections.get(id).relation).toBe("contrasts");
    });

    it("commits the label even when the sheet is dismissed", async () => {
      const { view, id } = await boardWithEdge();
      await openWith(view, id, { answer: null, type: "vielleicht dieselbe Vermeidung?" });
      expect(view.state.connections.get(id).label).toBe("vielleicht dieselbe Vermeidung?");
    });

    it("keeps the current relation when only the label changed", async () => {
      const { view, id } = await boardWithEdge();
      view._updateEdge(id, { relation: "supports" });
      await openWith(view, id, { answer: null, type: "trotzdem" });
      expect(view.state.connections.get(id).relation).toBe("supports");
    });

    it("deletes the edge", async () => {
      const { view, id } = await boardWithEdge();
      await openWith(view, id, { answer: "del" });
      expect(view.state.connections.has(id)).toBe(false);
    });

    it("caps an overlong label", async () => {
      const { view, id } = await boardWithEdge();
      await openWith(view, id, { answer: null, type: "x".repeat(400) });
      expect(view.state.connections.get(id).label).toHaveLength(280);
    });

    it("does nothing for an edge deleted while the sheet was open", async () => {
      const { view, id } = await boardWithEdge();
      const sheetModule = await import("./sheet.js");
      vi.spyOn(sheetModule, "openSheet").mockImplementation(() => {
        view._deleteEdge(id);
        return Promise.resolve("rel:contrasts");
      });
      await expect(view._openEdgeSheet(id)).resolves.toBeUndefined();
      expect(view.state.connections.size).toBe(0);
    });
  });
});