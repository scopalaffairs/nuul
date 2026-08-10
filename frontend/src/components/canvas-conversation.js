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
 */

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

function toCanvas(body) {
  if (!body || typeof body !== "object") return null;
  return {
    canvasId: body.canvas_id,
    title: body.title || "Canvas",
    // Read, never assumed. See the module comment.
    membership: body.membership || null,
    camera: body.camera ?? null,
    cards: fromWireCards(body.cards),
  };
}

/** Saved boards, most recently touched first. → [{ canvasId, title, cardCount }] */
export async function listCanvases(apiBase) {
  const rows = await request(`${apiBase}/api/canvas`);
  return (Array.isArray(rows) ? rows : []).map((r) => ({
    canvasId: r.canvas_id,
    title: r.title || "Canvas",
    cardCount: Number(r.card_count) || 0,
    membership: r.membership || null,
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
export async function saveCanvas(apiBase, { canvasId = null, title, camera, cards, membership }) {
  const body = {
    title: title ?? null,
    camera: camera ?? null,
    cards: toWireCards(cards),
  };
  if (membership) body.membership = membership;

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
