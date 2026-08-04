/**
 * The canvas layout store — the ONLY code that touches the storage key.
 *
 * It exists as a separate module for two reasons. It is the piece a later
 * backend sync replaces (the swap is this one file, not a hunt through the
 * view), and it is pure enough to unit-test in jsdom without a DOM plane or
 * d3.
 *
 * The failure mode is the design: a corrupt, stale or foreign value under the
 * key must cost the user the layout at most. loadLayout() therefore validates
 * shape rather than trusting JSON.parse, and returns an empty layout on any
 * doubt. Validation lives here, once — not at every read site.
 */

export const CANVAS_LAYOUT_KEY = "agentic_canvas_layout";

const VERSION = 1;

const isNum = (v) => typeof v === "number" && Number.isFinite(v);

function isValidCamera(c) {
  return c === null || (c && isNum(c.x) && isNum(c.y) && isNum(c.k));
}

function isValidCards(cards) {
  if (!cards || typeof cards !== "object" || Array.isArray(cards)) return false;
  return Object.values(cards).every((p) => p && isNum(p.x) && isNum(p.y));
}

/** → { camera: {x,y,k} | null, cards: { [noteId]: {x,y} } }.
 *  Any problem — missing, corrupt, wrong shape, unknown version — returns an
 *  empty layout. Never throws. */
export function loadLayout() {
  try {
    const raw = localStorage.getItem(CANVAS_LAYOUT_KEY);
    if (raw == null) return { camera: null, cards: {} };
    const parsed = JSON.parse(raw);
    if (!parsed || parsed.v !== VERSION) return { camera: null, cards: {} };
    if (!isValidCamera(parsed.camera) || !isValidCards(parsed.cards)) {
      return { camera: null, cards: {} };
    }
    return { camera: parsed.camera, cards: parsed.cards };
  } catch {
    return { camera: null, cards: {} };
  }
}

/** Serializes { camera, cards } under the key. Never throws: a quota or
 *  serialization failure loses the persistence of one gesture, which must not
 *  take the gesture itself down with it — so it warns and swallows. */
export function saveLayout(layout) {
  try {
    localStorage.setItem(
      CANVAS_LAYOUT_KEY,
      JSON.stringify({ v: VERSION, camera: layout.camera ?? null, cards: layout.cards ?? {} })
    );
  } catch (err) {
    console.warn("canvas-store: could not persist layout", err);
  }
}
