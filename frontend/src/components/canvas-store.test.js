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

const EMPTY = { camera: null, cards: {} };

describe("canvas layout store", () => {
  it("round-trips a layout with camera and cards", () => {
    const layout = {
      camera: { x: 12.5, y: -40, k: 1.5 },
      cards: {
        "note-a": { x: 100, y: 200 },
        "note-b": { x: -56, y: 0 },
      },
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
    ]) {
      localStorage.setItem(CANVAS_LAYOUT_KEY, bad);
      expect(loadLayout(), `accepted wrong shape: ${bad}`).toEqual(EMPTY);
    }
  });

  it("accepts a null camera and drops no cards", () => {
    saveLayout({ camera: null, cards: { a: { x: 1, y: 2 } } });
    expect(loadLayout()).toEqual({ camera: null, cards: { a: { x: 1, y: 2 } } });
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
