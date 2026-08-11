import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";

/**
 * "One thought produces the next": drag a connector into empty space and the
 * next note is already waiting for a title, connected to the one it came from.
 *
 * The property most worth guarding is the ORDER. POST /api/messages collapses
 * byte-identical content within a conversation and returns the EXISTING id
 * (routes/messages.py, the importer idempotency guard). A flow that created
 * the note first, with placeholder content, would hand the second ghost the
 * first ghost's id — one card where there should be two, and a self-edge.
 * So: nothing is created until there is text, and the text is the content.
 */
describe("ghost card", () => {
  let originalFetch;
  let posted;

  beforeEach(() => {
    originalFetch = globalThis.fetch;
    localStorage.clear();
    localStorage.setItem("agentic_session_id", "focus_test");
    document.body.innerHTML = `<div id="host"></div>`;
    posted = [];
    globalThis.fetch = vi.fn((url, opts) => {
      if (String(url).endsWith("/api/messages") && opts?.method === "POST") {
        posted.push(JSON.parse(opts.body));
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({ success: true, message_id: `new-${posted.length}` }),
        });
      }
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve({
          id: String(url).split("/").pop(), content: "# T\n\nbody",
        }),
      });
    });
  });
  afterEach(() => { globalThis.fetch = originalFetch; vi.restoreAllMocks(); });

  async function board() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._addNote("n1", { x: 0, y: 0 });
    return view;
  }

  const ghostInput = (view) => view.worldEl.querySelector(".cv-card.is-ghost .cv-ghost-input");
  const type = (view, text) => { ghostInput(view).value = text; };
  const key = (view, k) => ghostInput(view).dispatchEvent(
    new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })
  );

  describe("appearing", () => {
    it("a drag into empty space paints a ghost at the drop point", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      const ghost = view.worldEl.querySelector(".cv-card.is-ghost");
      expect(ghost).not.toBeNull();
      expect(ghost.style.transform).toContain("300");
      expect(ghost.style.transform).toContain("120");
    });

    it("focuses the input immediately", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      expect(document.activeElement).toBe(ghostInput(view));
    });

    it("creates NOTHING until there is text", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      expect(posted).toHaveLength(0);
      expect(view.state.cards.size).toBe(1);
      expect(view.state.connections.size).toBe(0);
    });

    it("is not a drop target for the gesture that spawned it", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      const ghost = view.worldEl.querySelector(".cv-card.is-ghost");
      expect(ghost.dataset.id, "the ghost pretends to be a real card").toBeFalsy();
    });

    it("only one ghost exists at a time", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      view._openGhost("n1", { x: 500, y: 200 });
      expect(view.worldEl.querySelectorAll(".cv-card.is-ghost")).toHaveLength(1);
    });
  });

  describe("committing", () => {
    it("Enter creates the note from the typed text and connects it", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "der nächste Gedanke");
      key(view, "Enter");
      await view._ghostWork;

      expect(posted).toHaveLength(1);
      expect(posted[0].content).toBe("der nächste Gedanke");
      expect(posted[0].session_id).toBe("focus_test");
      expect(view.state.cards.has("new-1")).toBe(true);

      const [conn] = [...view.state.connections.values()];
      expect(conn.source).toBe("n1");
      expect(conn.target).toBe("new-1");
      expect(conn.relation).toBe("relates");
    });

    it("places the new card where the ghost was", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "hier");
      key(view, "Enter");
      await view._ghostWork;
      expect(view.state.cards.get("new-1")).toMatchObject({ x: 300, y: 120 });
    });

    it("removes the ghost once the real card exists", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "hier");
      key(view, "Enter");
      await view._ghostWork;
      expect(view.worldEl.querySelector(".cv-card.is-ghost")).toBeNull();
    });

    it("blur with text commits too", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "beim Wegklicken");
      ghostInput(view).dispatchEvent(new FocusEvent("blur", { bubbles: true }));
      await view._ghostWork;
      expect(posted).toHaveLength(1);
    });

    it("Enter followed by blur creates exactly ONE note", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      const input = ghostInput(view);
      input.value = "einmal";
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      input.dispatchEvent(new FocusEvent("blur", { bubbles: true }));
      await view._ghostWork;
      expect(posted, "the commit ran twice").toHaveLength(1);
    });
  });

  describe("discarding", () => {
    it("Escape discards the ghost and creates nothing", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "doch nicht");
      key(view, "Escape");
      expect(view.worldEl.querySelector(".cv-card.is-ghost")).toBeNull();
      expect(posted).toHaveLength(0);
      expect(view.state.connections.size).toBe(0);
    });

    it("blur with an empty input discards", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      ghostInput(view).dispatchEvent(new FocusEvent("blur", { bubbles: true }));
      await view._ghostWork;
      expect(posted).toHaveLength(0);
      expect(view.worldEl.querySelector(".cv-card.is-ghost")).toBeNull();
    });

    it("whitespace alone is not text", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "    ");
      key(view, "Enter");
      await view._ghostWork;
      expect(posted).toHaveLength(0);
    });
  });

  describe("the idempotency guard", () => {
    it("draws only the edge when the server returns a note already on the board", async () => {
      const view = await board();
      // The guard's real behaviour: identical content in one conversation
      // returns the EXISTING message_id.
      globalThis.fetch = vi.fn((url, opts) => {
        if (String(url).endsWith("/api/messages") && opts?.method === "POST") {
          return Promise.resolve({
            ok: true,
            json: () => Promise.resolve({ success: true, message_id: "n1", duplicate: true }),
          });
        }
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
      });

      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "genau derselbe Text");
      key(view, "Enter");
      await view._ghostWork;

      expect(view.state.cards.size, "a duplicate id was added as a second card").toBe(1);
      expect(view.state.connections.size,
        "a note that collapsed onto its own source produced a self-edge").toBe(0);
    });
  });

  describe("failure", () => {
    it("keeps the typed text on the plane when the POST fails", async () => {
      const view = await board();
      globalThis.fetch = vi.fn(() => Promise.resolve({ ok: false, status: 500 }));
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "geht nicht verloren");
      key(view, "Enter");
      await view._ghostWork;

      expect(view.worldEl.querySelector(".cv-card.is-ghost"),
        "the ghost vanished and took the user's text with it").not.toBeNull();
      expect(ghostInput(view).value).toBe("geht nicht verloren");
      expect(view.state.cards.size).toBe(1);
    });
  });
});