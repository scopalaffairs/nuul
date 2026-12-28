/**
 * canvas-conversation — the ONLY frontend code that knows a canvas is a
 * conversation on the server.
 *
 * Sibling of canvas-store.js, and the same idea one layer out: canvas-store
 * owns the localStorage key, this owns the /api/canvas wire format, and
 * CanvasView owns neither. A board it hands over is `{ camera, cards }` in the
 * view's own vocabulary; what that becomes in the database is decided here and
 * on the server, nowhere in between.
 *
 * Cards travel as IDS AND LAYOUT, never as content. That is deliberate and it
 * is what keeps the copy-vs-reference question open: whether `message_id`
 * names the user's note or a snapshot of it is the server's decision
 * (api/apps/canvas_membership.py), and this module reads the answer off the
 * response's `membership` field rather than assuming one. Sending content
 * would decide it here, by accident, forever.
 *
 * Card order is paint order — index 0 is furthest back — matching the order
 * CanvasView renders its cards in and the order the server stores them in.
 *
 * Connections travel the same way and for the same reason: ids, a relation
 * name and a label, never note content. They are Canvas-LOCAL interpretations
 * — the server stores them inside the board's own document and no code on
 * either side turns them into knowledge-graph edges.
 */
import { t } from "../i18n.js";

/** Everything here fails soft in the same way: the caller gets null (or an
 *  empty list) and shows a toast. A board that cannot reach the server is not
 *  a broken board — it is still on the plane and still in localStorage. */
async function request(url, options = {}) {
  const res = await fetch(url, {
    ...options,
    headers: options.body ? { "Content-Type": "application/json" } : undefined,
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.status === 204 ? null : res.json();
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The Canvas boundary treats foreign or stale Work ids as an unbound board.
 *  It must not propagate arbitrary localStorage or wire values back to the
 *  API, where they would turn a recoverable stale reference into a 400. */
export function normalizeWorkId(workId) {
  return typeof workId === "string" && UUID.test(workId) ? workId.toLowerCase() : null;
}

/** view cards (Map noteId → {x,y,…}) → wire cards. Only the id and the
 *  geometry cross; title and snippet are refetched per card on load, which is
 *  the same path a locally persisted board already takes. */
export function toWireCards(cards) {
  return [...cards].map(([noteId, c], i) => ({
    message_id: noteId,
    x: Math.round(c.x),
    y: Math.round(c.y),
    z: i,
  }));
}

/** wire → the shape CanvasView rebuilds a board from. Unreadable entries are
 *  dropped rather than allowed to throw: one bad card must not cost the board.
 *  Sorted by z so paint order survives a server that reordered them. */
export function fromWireCards(cards) {
  return (Array.isArray(cards) ? cards : [])
    .filter((c) => c && typeof c.message_id === "string"
      && Number.isFinite(Number(c.x)) && Number.isFinite(Number(c.y)))
    .map((c, i) => ({
      noteId: c.message_id,
      x: Number(c.x),
      y: Number(c.y),
      z: Number.isFinite(Number(c.z)) ? Number(c.z) : i,
    }))
    .sort((a, b) => a.z - b.z);
}

/** view connections -> wire connections. Accepts the Map the view holds or a
 *  plain array, so a caller never has to spread one into the other.
 *
 *  The endpoint rename is the point of this function: the view says
 *  `source`/`target`, the API says `source_message_id`/`target_message_id`,
 *  and this module is the only place both vocabularies are in scope — exactly
 *  as it already is for noteId <-> message_id. */
export function toWireConnections(connections) {
  const list = connections instanceof Map ? [...connections.values()] : (connections || []);
  return list.map((c) => ({
    id: c.id,
    source_message_id: c.source,
    target_message_id: c.target,
    relation: c.relation || "relates",
    label: c.label || "",
    created_at: c.createdAt ?? null,
    updated_at: c.updatedAt ?? null,
  }));
}

/** wire -> the shape CanvasView holds. Unreadable rows are dropped rather
 *  than allowed to throw: one bad connection must not cost the board, the
 *  same policy fromWireCards already applies.
 *
 *  Order is NOT normalised and duplicates are NOT collapsed. Two connections
 *  between the same pair are two connections — the model is a multigraph, and
 *  the only place a duplicate is declined is at drag time in the view. */
export function fromWireConnections(rows) {
  return (Array.isArray(rows) ? rows : [])
    .filter((c) => c && typeof c === "object"
      && typeof c.source_message_id === "string"
      && typeof c.target_message_id === "string")
    .map((c) => ({
      id: typeof c.id === "string" && c.id ? c.id : `${c.source_message_id}-${c.target_message_id}`,
      source: c.source_message_id,
      target: c.target_message_id,
      relation: c.relation || "relates",
      label: typeof c.label === "string" ? c.label : "",
      createdAt: c.created_at || null,
      updatedAt: c.updated_at || null,
    }));
}

function toCanvas(body) {
  if (!body || typeof body !== "object") return null;
  return {
    canvasId: body.canvas_id,
    title: body.title || t("canvas.untitledBoard"),
    // Read, never assumed. See the module comment.
    membership: body.membership || null,
    workId: normalizeWorkId(body.work_id),
    camera: body.camera ?? null,
    cards: fromWireCards(body.cards),
    connections: fromWireConnections(body.connections),
  };
}

/** Saved boards, most recently touched first. → [{ canvasId, title, cardCount }] */
export async function listCanvases(apiBase) {
  const rows = await request(`${apiBase}/api/canvas`);
  return (Array.isArray(rows) ? rows : []).map((r) => ({
    canvasId: r.canvas_id,
    title: r.title || t("canvas.untitledBoard"),
    cardCount: Number(r.card_count) || 0,
    membership: r.membership || null,
    workId: normalizeWorkId(r.work_id),
    updatedAt: r.updated_at || null,
  }));
}

export async function loadCanvas(apiBase, canvasId) {
  return toCanvas(await request(`${apiBase}/api/canvas/${encodeURIComponent(canvasId)}`));
}

/**
 * Persist a board. Without `canvasId` this creates a new conversation; with
 * one it replaces that board's arrangement.
 *
 * `membership` is left undefined by default on purpose — the server owns the
 * default, so there is exactly one place the answer lives. The parameter
 * exists so that choosing per-board later needs no change here.
 */
export async function saveCanvas(apiBase, options) {
  const { canvasId = null, title, camera, cards, connections, membership, workId } = options;
  const body = {
    title: title ?? null,
    camera: camera ?? null,
    cards: toWireCards(cards),
    connections: toWireConnections(connections),
  };
  if (membership) body.membership = membership;
  if (Object.hasOwn(options, "workId")) body.work_id = normalizeWorkId(workId);

  const created = !canvasId;
  return toCanvas(await request(
    created ? `${apiBase}/api/canvas` : `${apiBase}/api/canvas/${encodeURIComponent(canvasId)}`,
    { method: created ? "POST" : "PUT", body: JSON.stringify(body) }
  ));
}

/** Delete a saved board. Under reference membership the server deletes no
 *  notes — the board was an arrangement, not a container. */
export async function deleteCanvas(apiBase, canvasId) {
  await request(`${apiBase}/api/canvas/${encodeURIComponent(canvasId)}`, { method: "DELETE" });
  return true;
}
