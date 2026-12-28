import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";
import {
  fromWireCards,
  fromWireConnections,
  listCanvases,
  loadCanvas,
  saveCanvas,
  toWireCards,
  toWireConnections,
} from "./canvas-conversation.js";

/**
 * Saving a board as a conversation.
 *
 * The property worth guarding here is not "it calls the endpoint" — it is that
 * the board crosses the wire as IDS AND GEOMETRY and nothing else. The moment
 * note content travels with a card, the copy-vs-reference question has been
 * answered by accident, and answering it later stops being a one-file change.
 * Several of these tests assert an absence for exactly that reason.
 */

let originalFetch;
beforeEach(() => {
  originalFetch = globalThis.fetch;
  localStorage.clear();
  document.body.innerHTML = `<div id="host"></div>`;
});
afterEach(() => { globalThis.fetch = originalFetch; });

const NOTE = { id: "n1", content: "# Erster Titel\n\nEtwas Fließtext." };

/** A server that answers note reads and records every canvas write. */
function fakeApi({ canvases = [], canvasDoc = null } = {}) {
  const calls = [];
  globalThis.fetch = vi.fn((url, opts = {}) => {
    calls.push({ url: String(url), method: opts.method || "GET", body: opts.body ? JSON.parse(opts.body) : null });
    const u = String(url);
    if (u.includes("/api/messages/")) {
      return Promise.resolve({ ok: true, json: () => Promise.resolve(NOTE) });
    }
    if (u.endsWith("/api/canvas") && (opts.method || "GET") === "GET") {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(canvases) });
    }
    if (u.includes("/api/canvas")) {
      const sent = opts.body ? JSON.parse(opts.body) : {};
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(canvasDoc || {
          canvas_id: "c-1",
          title: sent.title || "Canvas",
          membership: "reference",
          camera: sent.camera ?? null,
          cards: sent.cards ?? [],
        }),
      });
    }
    return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
  });
  return calls;
}

// ------------------------------------------------------------ wire mapping

describe("canvas wire mapping", () => {
  it("sends card order as z, so paint order survives the round trip", () => {
    const cards = new Map([
      ["a", { x: 1.4, y: 2.6, title: "A", snippet: "…" }],
      ["b", { x: 3, y: 4, title: "B", snippet: "…" }],
    ]);
    expect(toWireCards(cards)).toEqual([
      { message_id: "a", x: 1, y: 3, z: 0 },
      { message_id: "b", x: 3, y: 4, z: 1 },
    ]);
  });

  it("sends no note content — only the id and where it sits", () => {
    const cards = new Map([["a", { x: 0, y: 0, title: "Geheim", snippet: "Auch geheim" }]]);
    const wire = JSON.stringify(toWireCards(cards));
    expect(wire).not.toContain("Geheim");
    expect(Object.keys(toWireCards(cards)[0]).sort()).toEqual(["message_id", "x", "y", "z"]);
  });

  it("restores cards in z order regardless of the order they arrive in", () => {
    const restored = fromWireCards([
      { message_id: "b", x: 3, y: 4, z: 5 },
      { message_id: "a", x: 1, y: 2, z: 1 },
    ]);
    expect(restored.map((c) => c.noteId)).toEqual(["a", "b"]);
  });

  it("drops an unreadable card rather than the whole board", () => {
    const restored = fromWireCards([
      { message_id: "a", x: 1, y: 2, z: 0 },
      { message_id: "b", x: "over there", y: 2, z: 1 },
      null,
    ]);
    expect(restored.map((c) => c.noteId)).toEqual(["a"]);
  });

  it("survives a response with no cards at all", () => {
    expect(fromWireCards(undefined)).toEqual([]);
  });
});

// ----------------------------------------------------------------- client

describe("canvas conversation client", () => {
  it("creating a board POSTs; updating one PUTs to its id", async () => {
    const calls = fakeApi();
    const cards = new Map([["a", { x: 1, y: 2 }]]);

    await saveCanvas("", { canvasId: null, title: "Neu", camera: null, cards });
    await saveCanvas("", { canvasId: "c-1", title: "Neu", camera: null, cards });

    const writes = calls.filter((c) => c.url.includes("/api/canvas"));
    expect(writes[0]).toMatchObject({ url: "/api/canvas", method: "POST" });
    expect(writes[1]).toMatchObject({ url: "/api/canvas/c-1", method: "PUT" });
  });

  it("does not send a membership unless one was asked for — the server owns the default", async () => {
    const calls = fakeApi();
    await saveCanvas("", { canvasId: null, title: "Neu", camera: null, cards: new Map() });
    expect(calls.at(-1).body).not.toHaveProperty("membership");

    await saveCanvas("", { canvasId: null, title: "Neu", camera: null, cards: new Map(), membership: "copy" });
    expect(calls.at(-1).body.membership).toBe("copy");
  });

  it("reports the membership the server used rather than assuming one", async () => {
    fakeApi({ canvasDoc: { canvas_id: "c-9", title: "B", membership: "copy", camera: null, cards: [] } });
    const saved = await saveCanvas("", { canvasId: null, title: "B", camera: null, cards: new Map() });
    expect(saved.membership).toBe("copy");
  });

  it("round-trips an optional board work id without putting it on cards", async () => {
    const calls = fakeApi({
      canvasDoc: {
        canvas_id: "c-9", title: "B", membership: "reference",
        work_id: "c0a8012e-7f04-4da4-9ad7-9cab885a7f16", camera: null, cards: [],
      },
    });
    const saved = await saveCanvas("", {
      canvasId: null, title: "B", camera: null, cards: new Map(),
      workId: "c0a8012e-7f04-4da4-9ad7-9cab885a7f16",
    });

    expect(calls.at(-1).body.work_id).toBe("c0a8012e-7f04-4da4-9ad7-9cab885a7f16");
    expect(saved.workId).toBe("c0a8012e-7f04-4da4-9ad7-9cab885a7f16");
    expect(calls.at(-1).body.cards).toEqual([]);
  });

  it("sends an explicit null work id to clear a saved board binding", async () => {
    const calls = fakeApi({
      canvasDoc: { canvas_id: "c-9", title: "B", membership: "reference", work_id: null, camera: null, cards: [] },
    });

    const saved = await saveCanvas("", {
      canvasId: "c-9", title: "B", camera: null, cards: new Map(), workId: null,
    });

    expect(calls.at(-1).body).toHaveProperty("work_id", null);
    expect(saved.workId).toBeNull();
  });

  it("normalizes an invalid work id from the canvas wire to null", async () => {
    fakeApi({
      canvasDoc: { canvas_id: "c-9", title: "B", membership: "reference", work_id: "not-a-uuid", camera: null, cards: [] },
    });

    const saved = await saveCanvas("", { canvasId: null, title: "B", camera: null, cards: new Map() });

    expect(saved.workId).toBeNull();
  });

  it("maps a listing into the view's vocabulary", async () => {
    fakeApi({ canvases: [{ canvas_id: "c-1", title: "Board", card_count: 3, membership: "reference" }] });
    expect(await listCanvases("")).toEqual([
      { canvasId: "c-1", title: "Board", cardCount: 3, membership: "reference", workId: null, updatedAt: null },
    ]);
  });

  it("surfaces a failed load as a rejection rather than an empty board", async () => {
    globalThis.fetch = vi.fn(() => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) }));
    await expect(loadCanvas("", "c-1")).rejects.toThrow();
  });
});

// ------------------------------------------------------------------- view

describe("CanvasView saving and reopening a board", () => {
  async function boardWith(ids) {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    for (const id of ids) await view._addNote(id);
    return view;
  }

  it("saving records the board it became, and remembers it locally", async () => {
    fakeApi();
    const view = await boardWith(["n1", "n2"]);
    await view._persist({ canvasId: null, title: "Mein Board" });

    expect(view.state.canvas).toEqual({ id: "c-1", title: "Mein Board", membership: "reference", workId: null });
    expect(view.boardNameEl.textContent).toBe("Mein Board");
    expect(JSON.parse(localStorage.getItem("agentic_canvas_layout")).canvas.id).toBe("c-1");
  });

  it("saving sends every card on the board, in order", async () => {
    const calls = fakeApi();
    const view = await boardWith(["n1", "n2", "n3"]);
    await view._persist({ canvasId: null, title: "Board" });

    const post = calls.find((c) => c.method === "POST");
    expect(post.body.cards.map((c) => c.message_id)).toEqual(["n1", "n2", "n3"]);
    expect(post.body.cards.map((c) => c.z)).toEqual([0, 1, 2]);
  });

  it("saving a board never writes to a note", async () => {
    const calls = fakeApi();
    const view = await boardWith(["n1"]);
    await view._persist({ canvasId: null, title: "Board" });

    const noteWrites = calls.filter((c) => c.url.includes("/api/messages/") && c.method !== "GET");
    expect(noteWrites, "saving a board wrote to a note").toEqual([]);
  });

  it("reopening a board replaces the plane instead of merging into it", async () => {
    fakeApi({
      canvasDoc: {
        canvas_id: "c-2", title: "Anderes Board", membership: "reference",
        camera: { x: 5, y: 6, k: 1.25 },
        cards: [{ message_id: "n9", x: 70, y: 80, z: 0 }],
      },
    });
    const view = await boardWith(["n1", "n2"]);
    await view._openCanvas("c-2");

    expect([...view.state.cards.keys()], "the old board's cards survived the switch").toEqual(["n9"]);
    expect(view.worldEl.querySelectorAll(".cv-card").length).toBe(1);
    expect(view.state.cards.get("n9")).toMatchObject({ x: 70, y: 80 });
    expect(view.state.camera).toEqual({ x: 5, y: 6, k: 1.25 });
    expect(view.state.canvas).toEqual({ id: "c-2", title: "Anderes Board", membership: "reference", workId: null });
  });

  it("reopening the same board twice does not duplicate its notes", async () => {
    fakeApi({
      canvasDoc: {
        canvas_id: "c-2", title: "Board", membership: "reference", camera: null,
        cards: [{ message_id: "n1", x: 10, y: 20, z: 0 }, { message_id: "n2", x: 30, y: 40, z: 1 }],
      },
    });
    const view = await boardWith([]);
    await view._openCanvas("c-2");
    await view._openCanvas("c-2");

    expect(view.state.cards.size).toBe(2);
    expect(view.worldEl.querySelectorAll('.cv-card[data-id="n1"]').length).toBe(1);
  });

  it("reopening restores stored card order as paint order", async () => {
    fakeApi({
      canvasDoc: {
        canvas_id: "c-3", title: "Board", membership: "reference", camera: null,
        cards: [{ message_id: "b", x: 0, y: 0, z: 1 }, { message_id: "a", x: 0, y: 0, z: 0 }],
      },
    });
    const view = await boardWith([]);
    await view._openCanvas("c-3");
    const painted = [...view.worldEl.querySelectorAll(".cv-card")].map((el) => el.dataset.id);
    expect(painted).toEqual(["a", "b"]);
  });

  it("a board that fails to load leaves the current plane untouched", async () => {
    fakeApi();
    const view = await boardWith(["n1"]);
    globalThis.fetch = vi.fn(() => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) }));
    await view._openCanvas("c-nope");

    expect([...view.state.cards.keys()], "a failed load emptied the board").toEqual(["n1"]);
  });

  it("deleting the open board drops the reference but keeps the cards on the plane", async () => {
    fakeApi();
    const view = await boardWith(["n1"]);
    await view._persist({ canvasId: null, title: "Board" });

    // confirmAction opens a sheet synchronously, so the button is there to
    // press before the delete promise settles — drive it the way a user would.
    const done = view._deleteBoard({ canvasId: "c-1", title: "Board" });
    document.querySelector('[data-sheet-item="confirm"]').click();
    await done;

    expect(view.state.canvas).toBeNull();
    expect([...view.state.cards.keys()], "deleting a board removed its cards").toEqual(["n1"]);
  });
});

describe("connections on the wire", () => {
  /**
   * This module is the ONLY place that knows the wire calls an endpoint
   * `source_message_id` while the view calls it `source` — the same
   * translation it already performs for noteId <-> message_id. Keeping the
   * two vocabularies apart is what lets the view stay readable and the API
   * stay explicit.
   */
  const wireRow = (over = {}) => ({
    id: "c1",
    source_message_id: "note-a",
    target_message_id: "note-b",
    relation: "relates",
    label: "",
    created_at: "2026-08-10T00:00:00",
    updated_at: "2026-08-10T00:00:00",
    ...over,
  });

  it("toWireConnections renames the endpoints and keeps type and label", () => {
    const [row] = toWireConnections([
      { id: "c1", source: "note-a", target: "note-b", relation: "leads_to", label: "deshalb" },
    ]);
    expect(row.source_message_id).toBe("note-a");
    expect(row.target_message_id).toBe("note-b");
    expect(row.relation).toBe("leads_to");
    expect(row.label).toBe("deshalb");
    expect(row.source, "the view's vocabulary leaked onto the wire").toBeUndefined();
  });

  it("toWireConnections accepts the Map the view actually holds", () => {
    const map = new Map([["c1", {
      id: "c1", source: "note-a", target: "note-b", relation: "relates", label: "",
    }]]);
    expect(toWireConnections(map)).toHaveLength(1);
  });

  it("fromWireConnections renames back", () => {
    const [conn] = fromWireConnections([wireRow({ relation: "contrasts", label: "aber" })]);
    expect(conn.source).toBe("note-a");
    expect(conn.target).toBe("note-b");
    expect(conn.relation).toBe("contrasts");
    expect(conn.label).toBe("aber");
    expect(conn.createdAt).toBe("2026-08-10T00:00:00");
  });

  it("keeps two connections between the same pair", () => {
    const rows = fromWireConnections([
      wireRow({ id: "c1", relation: "supports" }),
      wireRow({ id: "c2", relation: "contrasts" }),
    ]);
    expect(rows).toHaveLength(2);
  });

  it("drops an unreadable row rather than the whole board", () => {
    expect(fromWireConnections([null, wireRow(), { id: "x" }, "nope"])).toHaveLength(1);
  });

  it("returns an empty list for a response with no connections key", () => {
    expect(fromWireConnections(undefined)).toEqual([]);
  });

  it("defaults a missing relation to relates rather than dropping the edge", () => {
    const [conn] = fromWireConnections([wireRow({ relation: undefined })]);
    expect(conn.relation).toBe("relates");
  });

  it("saveCanvas sends connections in the body", async () => {
    const fetchMock = vi.fn(() => Promise.resolve({
      ok: true, status: 200,
      json: () => Promise.resolve({ canvas_id: "cv1", title: "B", membership: "reference",
                                    camera: null, cards: [], connections: [] }),
    }));
    globalThis.fetch = fetchMock;

    await saveCanvas("", {
      canvasId: null, title: "B", camera: null,
      cards: new Map([["note-a", { x: 0, y: 0 }]]),
      connections: new Map([["c1", {
        id: "c1", source: "note-a", target: "note-b", relation: "relates", label: "",
      }]]),
    });

    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.connections).toHaveLength(1);
    expect(body.connections[0].source_message_id).toBe("note-a");
  });

  it("saveCanvas sends an empty list when the caller passes no connections", async () => {
    const fetchMock = vi.fn(() => Promise.resolve({
      ok: true, status: 200,
      json: () => Promise.resolve({ canvas_id: "cv1", title: "B", membership: "reference",
                                    camera: null, cards: [], connections: [] }),
    }));
    globalThis.fetch = fetchMock;
    await saveCanvas("", { canvasId: null, title: "B", camera: null, cards: new Map() });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).connections).toEqual([]);
  });

  it("loadCanvas surfaces connections in the view's vocabulary", async () => {
    globalThis.fetch = vi.fn(() => Promise.resolve({
      ok: true, status: 200,
      json: () => Promise.resolve({
        canvas_id: "cv1", title: "B", membership: "reference", camera: null,
        cards: [{ message_id: "note-a", x: 0, y: 0, z: 0 }],
        connections: [wireRow()],
      }),
    }));
    const board = await loadCanvas("", "cv1");
    expect(board.connections).toHaveLength(1);
    expect(board.connections[0].target).toBe("note-b");
  });
});
