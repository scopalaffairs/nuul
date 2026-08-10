import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";
import { CANVAS_LAYOUT_KEY } from "./canvas-store.js";

/**
 * Edges as the plane actually paints them.
 *
 * The SVG layer lives INSIDE .cv-world, which is the decision these guard: it
 * inherits the camera transform, so a pan or a zoom moves cards and edges
 * together with no recomputation at all. An edge layer mounted as a sibling
 * would need every camera change mirrored into it by hand, and would drift
 * apart from the cards on the first gesture nobody remembered to mirror.
 */
describe("canvas edges", () => {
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
  afterEach(() => { globalThis.fetch = originalFetch; });

  async function boardWithTwoCards() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._addNote("n1", { x: 0, y: 0 });
    await view._addNote("n2", { x: 400, y: 0 });
    return view;
  }

  const connect = (view, over = {}) => view._addConnection({
    source: "n1", target: "n2", relation: "relates", label: "", ...over,
  });

  describe("the layer", () => {
    it("mounts the svg inside the world, so the camera transform is inherited", async () => {
      const view = await boardWithTwoCards();
      const svg = view.worldEl.querySelector("svg.cv-edges");
      expect(svg, "no edge layer inside .cv-world").not.toBeNull();
      expect(svg.parentElement).toBe(view.worldEl);
    });

    it("paints edges behind cards by being the world's first child", async () => {
      const view = await boardWithTwoCards();
      expect(view.worldEl.firstElementChild.tagName.toLowerCase()).toBe("svg");
    });

    it("does not intercept pointer events at the layer level", async () => {
      const view = await boardWithTwoCards();
      const css = [...document.head.querySelectorAll("style")].map((s) => s.textContent).join("");
      expect(css).toMatch(/\.cv-edges\{[^}]*pointer-events:\s*none/);
      expect(css).toMatch(/\.cv-edge-hit\{[^}]*pointer-events:\s*stroke/);
    });
  });

  describe("drawing", () => {
    it("draws one group with a hit path and a visible line per connection", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      const g = view.worldEl.querySelector(`.cv-edge[data-edge-id="${id}"]`);
      expect(g).not.toBeNull();
      expect(g.querySelector(".cv-edge-hit").getAttribute("d")).toBeTruthy();
      expect(g.querySelector(".cv-edge-line").getAttribute("d")).toBeTruthy();
    });

    it("gives the hit path and the line the same geometry", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      const g = view.worldEl.querySelector(`.cv-edge[data-edge-id="${id}"]`);
      expect(g.querySelector(".cv-edge-hit").getAttribute("d"))
        .toBe(g.querySelector(".cv-edge-line").getAttribute("d"));
    });

    it("emits NO text node when there is no label and no glyph", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      const g = view.worldEl.querySelector(`.cv-edge[data-edge-id="${id}"]`);
      expect(g.querySelector(".cv-edge-text")).toBeNull();
    });

    it("emits the label when there is one", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view, { label: "vielleicht dieselbe Vermeidung?" });
      const text = view.worldEl.querySelector(`.cv-edge[data-edge-id="${id}"] .cv-edge-text`);
      expect(text.textContent).toBe("vielleicht dieselbe Vermeidung?");
    });

    it("emits the glyph for supports and questions", async () => {
      const view = await boardWithTwoCards();
      const plus = connect(view, { relation: "supports" });
      expect(view.worldEl.querySelector(`[data-edge-id="${plus}"] .cv-edge-text`).textContent)
        .toBe("+");
    });

    it("prefixes the glyph to the label when both are present", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view, { relation: "questions", label: "wirklich?" });
      expect(view.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-text`).textContent)
        .toBe("? wirklich?");
    });

    it("only leads_to carries the arrow marker", async () => {
      const view = await boardWithTwoCards();
      const arrow = connect(view, { relation: "leads_to" });
      const plain = connect(view, { relation: "contrasts" });
      expect(view.worldEl.querySelector(`[data-edge-id="${arrow}"] .cv-edge-line`)
        .getAttribute("marker-end")).toBeTruthy();
      expect(view.worldEl.querySelector(`[data-edge-id="${plain}"] .cv-edge-line`)
        .getAttribute("marker-end")).toBeFalsy();
    });

    it("only contrasts is dashed", async () => {
      const view = await boardWithTwoCards();
      const dashed = connect(view, { relation: "contrasts" });
      const plain = connect(view, { relation: "relates" });
      expect(view.worldEl.querySelector(`[data-edge-id="${dashed}"] .cv-edge-line`)
        .getAttribute("stroke-dasharray")).toBeTruthy();
      expect(view.worldEl.querySelector(`[data-edge-id="${plain}"] .cv-edge-line`)
        .getAttribute("stroke-dasharray")).toBeFalsy();
    });

    it("skips an edge whose endpoint has no card, without throwing", async () => {
      const view = await boardWithTwoCards();
      connect(view, { target: "ghost-note" });
      expect(() => view._renderEdges()).not.toThrow();
      expect(view.worldEl.querySelectorAll(".cv-edge-line[d]")).toHaveLength(0);
    });
  });

  describe("edges follow their cards", () => {
    it("recomputes geometry when a card is dragged", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      const before = view.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-line`)
        .getAttribute("d");

      view._onCardPointerDown("n2", { clientX: 0, clientY: 0, target: view._cardEl("n2") });
      view._onCardPointerMove("n2", { clientX: 200, clientY: 120 });

      const after = view.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-line`)
        .getAttribute("d");
      expect(after, "the edge did not follow the card").not.toBe(before);
    });

    it("leaves an unrelated edge untouched while one card moves", async () => {
      const view = await boardWithTwoCards();
      await view._addNote("n3", { x: 0, y: 400 });
      const moving = connect(view);
      const other = connect(view, { source: "n3", target: "n2" });
      const otherBefore = view.worldEl.querySelector(`[data-edge-id="${other}"] .cv-edge-line`)
        .getAttribute("d");

      view._onCardPointerDown("n1", { clientX: 0, clientY: 0, target: view._cardEl("n1") });
      view._onCardPointerMove("n1", { clientX: 90, clientY: 0 });

      expect(view.worldEl.querySelector(`[data-edge-id="${moving}"] .cv-edge-line`)
        .getAttribute("d")).toBeTruthy();
      expect(view.worldEl.querySelector(`[data-edge-id="${other}"] .cv-edge-line`)
        .getAttribute("d"), "an edge that touches neither end of the drag was recomputed")
        .toBe(otherBefore);
    });
  });

  describe("parallel edges", () => {
    it("draws two edges between the same pair on different paths", async () => {
      const view = await boardWithTwoCards();
      const a = connect(view, { relation: "supports" });
      const b = connect(view, { relation: "contrasts" });
      const da = view.worldEl.querySelector(`[data-edge-id="${a}"] .cv-edge-line`).getAttribute("d");
      const db = view.worldEl.querySelector(`[data-edge-id="${b}"] .cv-edge-line`).getAttribute("d");
      expect(da, "two parallel edges landed on exactly the same path").not.toBe(db);
      expect(da).toContain("Q");
      expect(db).toContain("Q");
    });

    it("keeps a lone edge perfectly straight", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      expect(view.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-line`).getAttribute("d"))
        .not.toContain("Q");
    });

    it("straightens the survivor when its twin is deleted", async () => {
      const view = await boardWithTwoCards();
      const a = connect(view, { relation: "supports" });
      const b = connect(view, { relation: "contrasts" });
      view._deleteEdge(b);
      expect(view.worldEl.querySelector(`[data-edge-id="${a}"] .cv-edge-line`).getAttribute("d"))
        .not.toContain("Q");
    });
  });

  describe("lifecycle", () => {
    it("removing a card removes the edges that touched it", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      view._removeCard("n2");
      expect(view.state.connections.has(id)).toBe(false);
      expect(view.worldEl.querySelector(`[data-edge-id="${id}"]`)).toBeNull();
    });

    it("removing a card leaves edges between other cards alone", async () => {
      const view = await boardWithTwoCards();
      await view._addNote("n3", { x: 0, y: 400 });
      const keep = connect(view, { source: "n1", target: "n3" });
      connect(view, { source: "n1", target: "n2" });
      view._removeCard("n2");
      expect(view.state.connections.has(keep)).toBe(true);
    });

    it("_deleteEdge removes both the state entry and the group", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      view._deleteEdge(id);
      expect(view.state.connections.size).toBe(0);
      expect(view.worldEl.querySelector(".cv-edge")).toBeNull();
    });

    it("_updateEdge repaints with the new relation and label", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      view._updateEdge(id, { relation: "leads_to", label: "deshalb" });
      const g = view.worldEl.querySelector(`[data-edge-id="${id}"]`);
      expect(g.querySelector(".cv-edge-line").getAttribute("marker-end")).toBeTruthy();
      expect(g.querySelector(".cv-edge-text").textContent).toBe("deshalb");
    });

    it("clearing the board clears the edges", async () => {
      const view = await boardWithTwoCards();
      connect(view);
      view._clearBoard();
      expect(view.state.connections.size).toBe(0);
      expect(view.worldEl.querySelector(".cv-edge")).toBeNull();
    });

    it("the edge layer survives a board clear", async () => {
      const view = await boardWithTwoCards();
      view._clearBoard();
      expect(view.worldEl.querySelector("svg.cv-edges"),
        "replaceChildren took the layer with it").not.toBeNull();
    });
  });

  describe("persistence", () => {
    it("writes connections to the working board", async () => {
      const view = await boardWithTwoCards();
      connect(view, { relation: "leads_to", label: "deshalb" });
      view._flushSave();
      const stored = JSON.parse(localStorage.getItem(CANVAS_LAYOUT_KEY));
      expect(stored.connections).toHaveLength(1);
      expect(stored.connections[0].relation).toBe("leads_to");
    });

    it("restores connections on a fresh mount", async () => {
      const first = await boardWithTwoCards();
      const id = connect(first, { label: "bleibt" });
      first._flushSave();

      document.body.innerHTML = `<div id="host2"></div>`;
      const second = new CanvasView({ onOpenNote: vi.fn() });
      second.mount(document.getElementById("host2"));
      await second._hydration;

      expect(second.state.connections.get(id)?.label).toBe("bleibt");
      expect(second.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-line`)
        .getAttribute("d"), "restored but never drawn").toBeTruthy();
    });

    it("sends connections when the board is saved as a conversation", async () => {
      const view = await boardWithTwoCards();
      connect(view, { relation: "supports", label: "gehört zusammen" });

      const posts = [];
      globalThis.fetch = vi.fn((url, opts) => {
        if (String(url).endsWith("/api/canvas") && opts?.method === "POST") {
          posts.push(JSON.parse(opts.body));
          return Promise.resolve({
            ok: true, status: 200,
            json: () => Promise.resolve({
              canvas_id: "cv1", title: "B", membership: "reference",
              camera: null, cards: [], connections: [],
            }),
          });
        }
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
      });

      await view._persist({ canvasId: null, title: "B" });
      expect(posts[0].connections).toHaveLength(1);
      expect(posts[0].connections[0].source_message_id).toBe("n1");
    });

    it("restores connections when a saved board is reopened", async () => {
      const view = await boardWithTwoCards();
      globalThis.fetch = vi.fn((url) => {
        if (String(url).includes("/api/canvas/")) {
          return Promise.resolve({
            ok: true, status: 200,
            json: () => Promise.resolve({
              canvas_id: "cv1", title: "B", membership: "reference", camera: null,
              cards: [{ message_id: "n1", x: 0, y: 0, z: 0 },
                      { message_id: "n2", x: 400, y: 0, z: 1 }],
              connections: [{
                id: "c1", source_message_id: "n1", target_message_id: "n2",
                relation: "contrasts", label: "aber",
              }],
            }),
          });
        }
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
      });

      await view._openCanvas("cv1");
      expect(view.state.connections.get("c1")?.relation).toBe("contrasts");
      expect(view.worldEl.querySelector('[data-edge-id="c1"] .cv-edge-line')
        .getAttribute("d")).toBeTruthy();
    });
  });
});