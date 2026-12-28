/**
 * canvas-connections — the vocabulary, the identity rule and all the geometry
 * behind an edge on the Canvas plane.
 *
 * Pure by construction: no DOM, no fetch, no d3. Everything here is a function
 * of its arguments, which is what lets the geometry be asserted on numbers
 * rather than on a rendered board, and what keeps canvas-view.js from becoming
 * the file that does everything.
 *
 * A connection in this module's vocabulary is:
 *
 *     { id, source, target, relation, label }
 *
 * `source` and `target` are note ids. The wire's source_message_id /
 * target_message_id naming is translated in canvas-conversation.js, the same
 * place noteId <-> message_id is already translated for cards.
 *
 * THE MODEL IS A MULTIGRAPH. Two connections between the same pair are two
 * connections. `effectivelyIdentical` below is the ONE exception and it is
 * interaction policy, not storage truth — see its comment.
 */
import { t } from "../i18n.js";

/** The five relations, and the four facts the rest of the app needs about
 *  each. `directed` is the single source of truth for two things at once:
 *  whether the line draws an arrowhead, and therefore whether A->B and B->A
 *  are distinguishable at all (sameEndpoints). One flag, two consumers. */
export const RELATIONS = {
  relates:   { directed: false, get label() { return t("canvas.relationRelates"); },   mark: "—", glyph: "",  dash: "" },
  leads_to:  { directed: true,  get label() { return t("canvas.relationLeadsTo"); },   mark: "→", glyph: "",  dash: "" },
  contrasts: { directed: false, get label() { return t("canvas.relationContrasts"); }, mark: "⋯", glyph: "",  dash: "6 5" },
  supports:  { directed: false, get label() { return t("canvas.relationSupports"); },  mark: "+", glyph: "+", dash: "" },
  questions: { directed: false, get label() { return t("canvas.relationQuestions"); }, mark: "?", glyph: "?", dash: "" },
};

export const DEFAULT_RELATION = "relates";

/** Mirrors MAX_LABEL_LEN in api/apps/canvas_connections.py. The server also
 *  caps, so this is the courtesy of not sending what will be truncated. */
export const MAX_LABEL_LEN = 280;

/** How far apart parallel edges bow, in world px. */
export const BOW_PX = 22;

/** Unknown relations are coerced, never thrown on: a board written by a
 *  future version must still render. The server refuses unknown relations on
 *  the way IN, which is where a hard error belongs. */
export const relationOf = (name) => (RELATIONS[name] ? name : DEFAULT_RELATION);

export const normalizeLabel = (s) =>
  String(s ?? "").trim().replace(/\s+/g, " ").toLowerCase();

/** Same two notes? Directional relations compare source and target in order,
 *  because an arrow makes A->B and B->A genuinely different pictures.
 *  Undirected ones compare as a set, because they do not. */
export function sameEndpoints(a, b) {
  if (a.source === b.source && a.target === b.target) return true;
  if (RELATIONS[relationOf(a.relation)].directed) return false;
  return a.source === b.target && a.target === b.source;
}

/**
 * Would these two edges be indistinguishable on screen?
 *
 * INTERACTION POLICY ONLY. Storage, the wire format and the server never call
 * this. It exists so that dragging a connector twice between the same two
 * cards selects the plain line already there instead of stacking a second one
 * exactly on top of it. An edge that has been given a type or a label is a
 * distinct interpretation and never blocks a new drag.
 */
export function effectivelyIdentical(a, b) {
  if (relationOf(a.relation) !== relationOf(b.relation)) return false;
  if (normalizeLabel(a.label) !== normalizeLabel(b.label)) return false;
  return sameEndpoints(a, b);
}

/** Order-independent key for the unordered pair {source, target}. A pipe
 *  cannot occur in a uuid, so it cannot be mistaken for part of an id. */
export const pairKey = (a, b) => (a < b ? `${a}|${b}` : `${b}|${a}`);

/**
 * id -> { i, n }: this edge's position among the edges sharing its pair.
 *
 * Sorted by id so a repaint never reshuffles which parallel edge is on which
 * side. Grouping is by UNORDERED pair, so a reversed edge is still parallel to
 * its twin and the two do not land on top of each other.
 *
 * Nothing here is persisted: curvature is derived at render time from the
 * stored list alone, so richer routing later needs no migration.
 */
export function parallelIndex(connections) {
  const groups = new Map();
  for (const c of connections) {
    const key = pairKey(c.source, c.target);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(c);
  }
  const index = new Map();
  for (const group of groups.values()) {
    const ordered = [...group].sort((a, b) => String(a.id).localeCompare(String(b.id)));
    ordered.forEach((c, i) => index.set(c.id, { i, n: ordered.length }));
  }
  return index;
}

/** Perpendicular offset of edge i of n. EXACTLY 0 when n is 1 — the common
 *  case must draw the same straight line a board with no parallel edges has
 *  always drawn. */
export const bowOffset = (i, n) => (i - (n - 1) / 2) * BOW_PX;

export const centerOf = (rect) => ({ x: rect.x + rect.w / 2, y: rect.y + rect.h / 2 });

/** Where the ray from a rect's centre toward (tx, ty) crosses its boundary.
 *  This is what makes an edge attach to the card's edge automatically, at any
 *  angle, as the card moves. */
export function boundaryPoint(rect, tx, ty) {
  const c = centerOf(rect);
  const dx = tx - c.x;
  const dy = ty - c.y;
  if (dx === 0 && dy === 0) return { x: c.x, y: c.y };
  const scaleX = dx === 0 ? Infinity : (rect.w / 2) / Math.abs(dx);
  const scaleY = dy === 0 ? Infinity : (rect.h / 2) / Math.abs(dy);
  const scale = Math.min(scaleX, scaleY);
  return { x: c.x + dx * scale, y: c.y + dy * scale };
}

/** One decimal is well below a device pixel at any zoom this plane allows,
 *  and it keeps a drag from rewriting 17-digit path strings 60 times a second. */
const r1 = (n) => Math.round(n * 10) / 10;

/**
 * The path for one edge, plus the point its label sits at.
 *
 * At offset 0 this is a straight line between the two card boundaries. At a
 * non-zero offset it is a quadratic through a control point pushed
 * perpendicular to the centre line, and the boundary clipping runs along the
 * ray toward that control point so the curve still leaves each card cleanly.
 */
export function edgePath(sourceRect, targetRect, offset = 0) {
  const sc = centerOf(sourceRect);
  const tc = centerOf(targetRect);
  const mx = (sc.x + tc.x) / 2;
  const my = (sc.y + tc.y) / 2;

  const dx = tc.x - sc.x;
  const dy = tc.y - sc.y;
  const len = Math.hypot(dx, dy) || 1;
  const cx = mx + (-dy / len) * offset;
  const cy = my + (dx / len) * offset;

  const a = boundaryPoint(sourceRect, cx, cy);
  const b = boundaryPoint(targetRect, cx, cy);

  if (offset === 0) {
    return {
      d: `M${r1(a.x)},${r1(a.y)}L${r1(b.x)},${r1(b.y)}`,
      mid: { x: r1((a.x + b.x) / 2), y: r1((a.y + b.y) / 2) },
    };
  }
  return {
    d: `M${r1(a.x)},${r1(a.y)}Q${r1(cx)},${r1(cy)} ${r1(b.x)},${r1(b.y)}`,
    // The quadratic's own midpoint (t = 0.5), not the chord's — a label on the
    // chord would sit off the line it belongs to.
    mid: { x: r1((a.x + 2 * cx + b.x) / 4), y: r1((a.y + 2 * cy + b.y) / 4) },
  };
}