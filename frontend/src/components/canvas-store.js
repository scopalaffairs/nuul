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

/** Which saved board (a conversation, see canvas-conversation.js) the working
 *  plane is currently showing, or null for an unsaved board. */
function isValidCanvasRef(c) {
  return c == null || (typeof c === "object" && !Array.isArray(c) && typeof c.id === "string");
}

/** Connections are a LIST, not a map keyed by id: the view holds them in a
 *  Map whose insertion order is meaningful, and an object round-trip would
 *  lose that for nothing.
 *
 *  Only the shape is checked, never the relation name. The store must not
 *  learn the vocabulary — a value it does not recognise is the view's problem
 *  to coerce (canvas-connections.js `relationOf`), and a store that rejected
 *  an unknown relation would throw away a whole board written by a newer
 *  build. */
function isValidConnections(connections) {
  if (connections === undefined) return true;   // written before connections existed
  if (!Array.isArray(connections)) return false;
  return connections.every((c) =>
    c && typeof c === "object" && !Array.isArray(c)
    && typeof c.id === "string"
    && typeof c.source === "string"
    && typeof c.target === "string");
}

const EMPTY = () => ({ camera: null, cards: {}, canvas: null, connections: [], dirty: false });

/** → { camera: {x,y,k} | null, cards: { [noteId]: {x,y} }, canvas: {id,title} | null }.
 *  Any problem — missing, corrupt, wrong shape, unknown version — returns an
 *  empty layout. Never throws.
 *
 *  `canvas` was added after v1 shipped and VERSION deliberately stayed at 1:
 *  the field is optional in both directions, so a v1 payload reads as an
 *  unsaved board and a payload carrying it is still readable by code that
 *  ignores it. Bumping the version would have been the expensive way to say
 *  the same thing — every existing board on every device would have been
 *  discarded as "unknown version" on the next load.
 *
 *  `connections` was added the same way and for the same reason: the key is
 *  optional in both directions, so a payload written before connections
 *  existed reads as a board with none. */
export function loadLayout() {
  try {
    const raw = localStorage.getItem(CANVAS_LAYOUT_KEY);
    if (raw == null) return EMPTY();
    const parsed = JSON.parse(raw);
    if (!parsed || parsed.v !== VERSION) return EMPTY();
    if (!isValidCamera(parsed.camera) || !isValidCards(parsed.cards)
        || !isValidCanvasRef(parsed.canvas) || !isValidConnections(parsed.connections)) {
      return EMPTY();
    }
    return {
      camera: parsed.camera,
      cards: parsed.cards,
      canvas: parsed.canvas ?? null,
      connections: parsed.connections ?? [],
      // Whether the working board has content changes the server has not seen.
      // Persisted because the board itself survives a reload, so the warning
      // that protects unsaved work has to survive with it (canvas-view.js
      // `_dirty`). Anything non-boolean reads as clean.
      dirty: parsed.dirty === true,
    };
  } catch {
    return EMPTY();
  }
}

/** Serializes { camera, cards } under the key. Never throws: a quota or
 *  serialization failure loses the persistence of one gesture, which must not
 *  take the gesture itself down with it — so it warns and swallows. */
export function saveLayout(layout) {
  try {
    localStorage.setItem(
      CANVAS_LAYOUT_KEY,
      JSON.stringify({
        v: VERSION,
        camera: layout.camera ?? null,
        cards: layout.cards ?? {},
        canvas: layout.canvas ?? null,
        connections: layout.connections ?? [],
        dirty: layout.dirty === true,
      })
    );
  } catch (err) {
    console.warn("canvas-store: could not persist layout", err);
  }
}
