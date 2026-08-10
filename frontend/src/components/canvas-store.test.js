import { describe, it, expect, beforeEach, vi } from "vitest";
import { loadLayout, saveLayout, CANVAS_LAYOUT_KEY } from "./canvas-store.js";

/**
 * The layout store is the one module that touches the canvas's localStorage
 * key. Its failure mode is the design: a corrupt or stale value must cost the
 * user the layout at most — never the workspace. A loadLayout that throws
 * would take the whole board down on every visit, with no way for the user to
 * repair it short of clearing site data.
 *
 * These are runtime tests, not source greps: jsdom provides a real
 * localStorage, and the property that matters (never throws, always returns a
 * usable shape) is only visible by executing the code. Non-vacuous because
 * the round-trip case asserts parsed values — exact coordinates — not the
 * mere absence of errors.
 */

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

const EMPTY = { camera: null, cards: {}, canvas: null, connections: [], dirty: false };

describe("canvas layout store", () => {
  it("round-trips a layout with camera and cards", () => {
    const layout = {
      camera: { x: 12.5, y: -40, k: 1.5 },
      cards: {
        "note-a": { x: 100, y: 200 },
        "note-b": { x: -56, y: 0 },
      },
      canvas: null,
      connections: [],
      dirty: false,
    };
    saveLayout(layout);
    expect(loadLayout()).toEqual(layout);
    // The exact coordinates are the assertion — a store that loses precision
    // or keys would pass a mere "does not throw" check.
    expect(loadLayout().cards["note-b"]).toEqual({ x: -56, y: 0 });
  });

  it("returns an empty layout when nothing was ever saved", () => {
    expect(loadLayout()).toEqual(EMPTY);
  });

  it("returns an empty layout on corrupt JSON, without throwing", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, "{not json");
    expect(() => loadLayout()).not.toThrow();
    expect(loadLayout()).toEqual(EMPTY);
  });

  it("returns an empty layout on valid JSON with the wrong shape", () => {
    for (const bad of [
      JSON.stringify({ foo: 1 }),                                  // no cards at all
      JSON.stringify({ v: 1, cards: [1, 2] }),                     // cards not an object
      JSON.stringify({ v: 1, cards: { a: { x: "10", y: 5 } } }),   // non-numeric coord
      JSON.stringify({ v: 1, cards: { a: { x: 10 } } }),           // missing coord
      JSON.stringify({ v: 99, cards: {} }),                        // unknown version
      JSON.stringify({ v: 1, camera: { x: "0", y: 0, k: 1 }, cards: {} }), // bad camera
      JSON.stringify({ v: 1, cards: {}, canvas: { title: "no id" } }),     // bad canvas ref
      JSON.stringify({ v: 1, cards: {}, canvas: "board-7" }),              // canvas not an object
    ]) {
      localStorage.setItem(CANVAS_LAYOUT_KEY, bad);
      expect(loadLayout(), `accepted wrong shape: ${bad}`).toEqual(EMPTY);
    }
  });

  it("accepts a null camera and drops no cards", () => {
    saveLayout({ camera: null, cards: { a: { x: 1, y: 2 } } });
    expect(loadLayout()).toEqual({
      camera: null, cards: { a: { x: 1, y: 2 } }, canvas: null, connections: [], dirty: false,
    });
  });

  it("remembers which saved board the plane is showing", () => {
    const canvas = { id: "c-1", title: "Mein Board", membership: "reference" };
    saveLayout({ camera: null, cards: {}, canvas });
    expect(loadLayout().canvas).toEqual(canvas);
  });

  /**
   * The `canvas` field was added without bumping VERSION, which is only safe
   * if it is genuinely optional in both directions. A v1 payload written
   * before the field existed must still load as a board — bumping instead
   * would have silently discarded every existing board on every device.
   */
  it("reads a pre-existing v1 payload that predates the canvas field", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
      v: 1, camera: { x: 1, y: 2, k: 1 }, cards: { a: { x: 3, y: 4 } },
    }));
    expect(loadLayout()).toEqual({
      camera: { x: 1, y: 2, k: 1 }, cards: { a: { x: 3, y: 4 } }, canvas: null,
      connections: [], dirty: false,
    });
  });

  it("saveLayout never throws — not even on unserializable input", () => {
    // The circularity must be inside camera/cards: saveLayout wraps them in a
    // fresh envelope, so a circular top-level argument never reaches stringify.
    const cards = {};
    cards.loop = cards;
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    expect(() => saveLayout({ camera: null, cards })).not.toThrow();
    expect(warn, "a swallowed save failure should at least be audible").toHaveBeenCalled();
  });
});

describe("canvas layout store — connections", () => {
  /**
   * Connections ride in the same payload as the arrangement, under an
   * UNCHANGED version. Bumping it would discard every working board on every
   * device on the next load, and the field is optional in both directions
   * instead — exactly the argument the `canvas` field already records above.
   */
  const conn = (over = {}) => ({
    id: "c1", source: "note-a", target: "note-b", relation: "relates", label: "", ...over,
  });

  it("round-trips connections with their relation and label", () => {
    const layout = {
      camera: null,
      cards: { "note-a": { x: 0, y: 0 }, "note-b": { x: 300, y: 0 } },
      canvas: null,
      connections: [conn({ relation: "leads_to", label: "deshalb" })],
    };
    saveLayout(layout);
    const back = loadLayout();
    expect(back.connections).toHaveLength(1);
    expect(back.connections[0].relation).toBe("leads_to");
    expect(back.connections[0].label).toBe("deshalb");
    expect(back.connections[0].source).toBe("note-a");
  });

  it("keeps several connections between the same pair — the model is a multigraph", () => {
    saveLayout({
      camera: null, cards: {}, canvas: null,
      connections: [conn({ id: "c1", relation: "supports" }),
                    conn({ id: "c2", relation: "contrasts" })],
    });
    expect(loadLayout().connections).toHaveLength(2);
  });

  it("reads a payload written before connections existed as a board with none", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
      v: 1, camera: null, cards: { "note-a": { x: 1, y: 2 } }, canvas: null,
    }));
    const back = loadLayout();
    expect(back.connections).toEqual([]);
    expect(back.cards["note-a"], "the rest of the board was lost").toEqual({ x: 1, y: 2 });
  });

  it("returns an empty layout when connections are the wrong shape entirely", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
      v: 1, camera: null, cards: {}, canvas: null, connections: "nope",
    }));
    expect(loadLayout()).toEqual(EMPTY);
  });

  it("returns an empty layout when a connection is missing an endpoint", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
      v: 1, camera: null, cards: {}, canvas: null,
      connections: [{ id: "c1", source: "note-a", relation: "relates", label: "" }],
    }));
    expect(loadLayout()).toEqual(EMPTY);
  });

  it("never throws on a hostile connections value", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
      v: 1, camera: null, cards: {}, canvas: null, connections: [null, 7, []],
    }));
    expect(() => loadLayout()).not.toThrow();
    expect(loadLayout()).toEqual(EMPTY);
  });

  it("saving without a connections key stores an empty list rather than undefined", () => {
    saveLayout({ camera: null, cards: {}, canvas: null });
    expect(loadLayout().connections).toEqual([]);
  });
});
