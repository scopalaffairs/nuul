# Canvas Connections — design

**Date:** 2026-08-10
**Status:** Implemented (2026-08-11, merged `d72ed69`; 11 tasks, commits `acb04dd`…`9fd8959`)
**Touches:** `frontend/src/components/canvas-*`, `api/routes/canvas.py`, `api/apps/canvas_*`

---

## 1. What this is

A connection on the Canvas means one thing:

> "These two notes are related **in this thinking context**."

Not a dataflow wire, not a typed port, not a KB assertion. The Canvas stays a
fluid brainstorming surface; edges are subordinate to notes, both visually and
architecturally.

This document specifies the connection system end to end: the stored shape, the
rendering, the gesture ownership, and the boundary that keeps a Canvas
interpretation from silently becoming global knowledge.

### Explicitly out of scope

Node execution, typed ports, dataflow, BPMN/UML semantics, Mermaid import or
export, complex edge-routing UI, automatic layout, groups/subgraphs,
AI-generated connections, and any write to `kb_edges`. No new graph or
diagramming dependency: the plane already has `d3` for zoom, and edges are hand
-built SVG in the same spirit as `graph-view.js`.

---

## 2. Where this lands in the existing architecture

The Canvas already has the right seams, and this feature is built to use them
rather than to add a parallel system.

| Existing piece | What it already owns | What connections add |
|---|---|---|
| `canvas-view.js` | the plane, cards, camera, gestures | SVG edge layer, connect gesture, edge selection |
| `canvas-store.js` | the *working* board in localStorage | `connections` in the local layout |
| `canvas-conversation.js` | the `/api/canvas` wire format | connection wire mapping |
| `routes/canvas.py` | canvas-as-conversation CRUD | connection request/response fields |
| `apps/canvas_membership.py` | what "a note is on a canvas" means | carries connections through the doc |
| `apps/canvas_connections.py` *(new)* | — | the connection vocabulary, parsing, pruning, and the KB boundary |

No new table, no migration, no second persistence system. A saved canvas is
still a conversation with `session_id = "canvas_<uuid>"` and its arrangement in
`conversations.meta`.

---

## 3. Data model

### 3.1 Stored document

`conversations.meta.canvas` gains one optional sibling to `cards`:

```json
{
  "kind": "canvas",
  "canvas": {
    "v": 1,
    "membership": "reference",
    "camera": { "x": 0, "y": 0, "k": 1 },
    "cards": [ { "message_id": "…", "x": 0, "y": 0, "z": 0 } ],
    "connections": [
      {
        "id": "…uuid…",
        "source_message_id": "…",
        "target_message_id": "…",
        "relation": "relates",
        "label": "vielleicht dieselbe Vermeidung?",
        "created_at": "2026-08-10T…",
        "updated_at": "2026-08-10T…"
      }
    ]
  }
}
```

### 3.2 `CANVAS_DOC_VERSION` stays at 1

This is deliberate and it has a precedent in this codebase. `canvas-store.js`
added its `canvas` field without bumping `VERSION`, and says why: the field is
optional in both directions, so a document without it reads as a board with no
connections, and a document carrying it stays readable by code that ignores it.

Bumping the version would be the expensive way to say the same thing.
`read_doc` rejects an unknown `v` outright, so a bump would discard **every
board that exists today** on the next load.

### 3.3 Identity: `id`, and only `id`

A connection's identity is its `id`. There is **no uniqueness constraint on
`{source, target}` anywhere in storage, validation, or the API.**

The same two notes may legitimately carry several relations at once —
`supports` *and* `contrasts`, or two differently labelled interpretations of the
same pairing. That is normal brainstorming, not a data error. The model is a
multigraph.

Preventing *accidental* duplicates is interaction policy (§6.4), computed at
drag-release from a pure function the storage layer never calls.

### 3.4 Endpoints are `message_id`

The board already enforces one card per note: `state.cards` is a `Map` keyed by
note id, `_available()` filters out notes already placed, and `_addNote()`
no-ops on a repeat. So `message_id` **is** the stable canvas-local card
identity. Using it means no new concept, no re-keying of saved boards, and
endpoints already shaped like a future `kb_edge`.

**Risk, recorded in the module:** if duplicate cards of one note or copy
membership ever land, edges need a migration to a synthetic card id. Accepted —
a migration for a capability nothing asks for yet is the more expensive bet.

### 3.5 Relation vocabulary

Five values, and one flag that drives both rendering and the duplicate check:

| `relation` | `directed` | Visual |
|---|---|---|
| `relates` *(default)* | no | plain line |
| `leads_to` | **yes** | line with arrow marker |
| `contrasts` | no | dashed line |
| `supports` | no | line with a subtle `+` |
| `questions` | no | line with a subtle `?` |

`directed` is the single source of truth for "does this edge draw an
arrowhead", and therefore also for whether `A→B` and `B→A` are visually
distinguishable (§6.4). One flag, two consumers, no chance of disagreement.

A connection is never required to have a type. Every drag produces `relates`.

### 3.6 Invariants

1. **No self-edges.** `source_message_id != target_message_id`. A relation needs
   two notes; a self-loop also renders as a degenerate zero-length path. This is
   not a multiedge restriction.
2. **Endpoints must be on the board.** Connections are pruned to the card list
   on every write. The card list is already authoritative on `PUT`
   (`update_canvas` derives `removed` from it); connections obey the same
   authority or a removed card leaves a dangling edge in the stored doc.
   Enforced server-side in `build_doc`, mirrored in the frontend's
   `_removeCard` so the screen tells the truth immediately.
3. **Labels** are trimmed and capped at 280 characters.

### 3.7 Validation is asymmetric, on purpose

| Direction | Unknown `relation` | Rationale |
|---|---|---|
| **Write** (API) | `400` | Same treatment `membership` already gets. Bad data never lands. |
| **Read** (`read_doc`) | coerce to `relates` | A document written by a future version still shows its edges instead of losing them. |

Unreadable connections are dropped individually, never fatally — the same
policy `CanvasCard.from_dict` and `canvas-store.js` already follow: a corrupt
entry costs that entry, not the board.

---

## 4. Canvas-local interpretation vs. global knowledge

This is the distinction the feature exists to protect. Drawing `A → B` means "in
this brainstorming Canvas I am currently relating A and B". It asserts nothing
about the global knowledge graph.

**How the boundary is enforced, not merely described:**

1. **Storage location is the scope.** Connections live inside `meta.canvas`, so
   they share the board's blast radius exactly. Deleting a canvas deletes its
   interpretations and touches neither the notes nor `kb_edges` — the same
   contract `ReferenceMembership.detach` already keeps.
2. **A file you can point at.** `apps/canvas_connections.py` owns the concept
   and carries the boundary in its docstring.
3. **A test.** Saving, updating and deleting a canvas with connections issues no
   `kb_edges` write.

There is deliberately **no** `scope: "canvas"` field. The storage location is
the scope; a redundant field is one more thing that can disagree with reality.

### The promotion seam

`Promote connection to knowledge` is **not implemented**. What exists is the
shape of the decision:

- Connection fields are deliberately KB-edge-shaped: two message ids, a type, a
  label.
- `apps/canvas_connections.py` documents the signature promotion would take and
  notes that a promoted connection would grow a `promoted_at` field.

Adding promotion later is a new function plus an optional field, not a rewrite.
That is the whole requirement, and implementing more of it now would be
speculation.

---

## 5. Rendering

### 5.1 The layer

An `<svg class="cv-edges">` as the **first child of `.cv-world`**:

- it inherits the camera transform for free — edges pan and zoom with the cards
  because they live in the same transformed layer, and no camera change ever
  triggers a geometry recompute;
- being first in document order, cards paint over it, which is the visual
  subordination the design calls for.

Sized `1px × 1px; overflow: visible`, drawing directly in world coordinates.
There is no viewBox to keep in sync with a pan.

`pointer-events: none` on the `<svg>`, `pointer-events: stroke` on hit paths
only — the layer spans the whole world and must be invisible to every gesture
except a deliberate press on an edge.

### 5.2 Non-scaling strokes

Both the visible line and the hit path use `vector-effect: non-scaling-stroke`.
This does double duty: a 1.5px line stays 1.5px at `k = 0.25` instead of
becoming 0.375 device px and vanishing, and the 18px hit path stays a constant
*device* width instead of shrinking exactly when it is hardest to hit.

### 5.3 Per-edge DOM

```
<g data-edge-id="…">
  <path class="cv-edge-hit"/>      transparent, ~18px non-scaling stroke
  <path class="cv-edge-line"/>     visible; dash array / marker per relation
  <text class="cv-edge-text"/>     ONLY when glyph or label is non-empty
</g>
```

- `leads_to` references one shared `<marker>` in `<defs>`.
- `contrasts` sets a dash array.
- `supports` / `questions` contribute a `+` / `?` glyph that merges into the
  midpoint text when a label is also present.
- **No text node is emitted at all** when there is no glyph and no label, which
  is the common case.
- Label text uses `paint-order: stroke` with a background-token halo so it stays
  readable where it crosses a line — no background rect to position or resize.

### 5.4 Geometry, and parallel edges

Geometry is a pure function in `canvas-connections.js` with zero DOM
dependency, so it unit-tests without jsdom and keeps `canvas-view.js` (already
723 lines) from becoming the file that does everything.

Base case: a centre-to-centre ray clipped at each card's rect boundary, so the
edge attaches to the card *boundary* automatically as cards move.

**Parallel edges bow, and this ships now.** Because the model permits
multiedges from day one (§3.3), a user can create two edges between the same
pair immediately — so straight-line overlap is a live bug, not a future one.
Edges sharing an unordered pair are collected, sorted by `id` for stability, and
each is bowed perpendicular to the centre line by:

```
offset(i, n) = (i - (n - 1) / 2) * BOW_PX
```

At `n = 1` the offset is exactly 0 and the path is the same straight line as a
single-edge board draws today — no visual change in the common case. With an
offset the path becomes a quadratic curve through the offset control point, and
boundary clipping runs along the ray toward that control point.

Curvature is **derived at render time from nothing but the stored list**. No
ordering, index, or offset is ever persisted, so richer routing later needs no
persistence migration.

### 5.5 Card geometry

`_cardRect(noteId)` returns `{ x, y, w: CARD_W, h }` where `h` is the measured
`offsetHeight` (cards are auto-height) with a constant fallback for jsdom.

Edges recompute only for the card being moved — `_onCardPointerMove` already
owns that write, and touching only the affected edges keeps a drag on the
compositor.

---

## 6. Interaction

### 6.1 The ownership rule

One sentence, and everything below follows from it:

> **The plane owns every press that is not on a card. A card owns its own
> presses and decides drag-or-connect at the single entry point that already
> exists. An edge only ever interprets a press that turned out to be a tap.**

This yields exactly one new branch and **zero new `stopPropagation()` calls**.

### 6.2 The handle

One subtle handle per card — never four directional ports, never typed sockets.

- Inside `.cv-card`, so `zoom.filter()` already declines presses on it. **d3
  needs no change.**
- `opacity: 0` **inside `@media (hover: hover)` only.** On touch there is no
  hover, so the handle stays faintly visible rather than unreachable.
  `touch-contract.test.js` requires every `:hover` to be inside that guard, and
  it sweeps JS-injected CSS too.
- A 44px hit area around a 10px visible dot. The 10px dot sits below the
  guard's 20–44px flag range; the 44px target satisfies it.

### 6.3 The connect gesture

`_onCardPointerDown` gains a first line: if the press is on `.cv-conn-handle`,
begin a connect gesture; otherwise begin a card drag. The gesture then rides the
**existing** window `pointermove`/`pointerup` listeners, gated by `this._connect`
exactly as card dragging is gated by `this._drag` — inert when null, symmetric
with what is already there.

While connecting: a preview path follows the pointer in world coordinates, and
the card under the pointer (`elementFromPoint`) gets `.is-drop-target`.

| Release on | Result |
|---|---|
| another card | create the connection (or select per §6.4) |
| empty space | ghost card (§7) |
| the source card | cancel |
| `Escape` mid-drag | cancel |

### 6.4 Duplicate drags are interaction policy, not data truth

`effectivelyIdentical(a, b)` is a pure function in `canvas-connections.js` that
**storage and the API never call**:

```
sameEndpoints(a, b) = directed(a.relation)
                        ? a.source === b.source && a.target === b.target
                        : unordered match
effectivelyIdentical(a, b) = a.relation === b.relation
                          && normalize(a.label) === normalize(b.label)
                          && sameEndpoints(a, b)
```

At drag-release, if the connection the drag would produce (always `relates`
with an empty label) is effectively identical to one already on the board, the
existing edge is **selected** instead of stacking an indistinguishable
duplicate. The gesture still does something useful, and re-drawing becomes the
way to reach an existing edge.

Consequences, both intended:

- A plain re-drag between A and B collapses **in either direction**, because
  `relates` is undirected and therefore visually symmetric.
- An edge that has been given a type or a label **never** blocks a new drag. The
  second interpretation is a real one.

### 6.5 Edge selection

**Edges never touch `zoom.filter()`.** Pressing an edge and dragging still pans
the plane, exactly as today; the edge selects on `click` only when the pointer
moved less than `DRAG_THRESHOLD_PX` — the same tap-vs-drag threshold cards
already use.

Excluding edges from the filter instead would have quietly broken panning
wherever lines cross empty space, which on a dense board is most of it.

### 6.6 Edge controls

Click selects the edge (highlight) **and** opens a bottom sheet via the existing
`openSheet` primitive — the same primitive every phone menu and confirm in this
app already uses. No floating toolbar, no inspector, no new chrome.

The sheet carries: a free-text label input, the five relation types with the
current one marked, and Löschen. `Delete`/`Backspace` also removes the selected
edge, guarded against firing while focus is in an input, textarea or
contenteditable, and against firing when the Canvas root is not `is-active`.

Free relation text matters more than the type vocabulary and is placed first in
the sheet accordingly.

---

## 7. Create from connection (§6 of the brief)

Drag a connector from a note into empty space → one thought produces the next.

1. Release on empty canvas paints a **ghost card** at that point with a focused
   input. **No note exists yet.**
2. `Enter`, or blur with text, `POST`s `{ session_id, content, role: "user" }`
   to `/api/messages` — `session_id` from `agentic_session_id`, the same source
   the editor uses — then adds the real card and the connection.
3. `Escape`, or blur while empty, discards the ghost. Nothing created, no
   orphan, no edge.

**Why ghost-first is load-bearing:** creating the note first with placeholder
content walks straight into `create_message`'s idempotency guard, which returns
the **existing** `message_id` for identical content within one conversation
(`routes/messages.py`). Two "Neue Notiz" ghosts would collapse into one card and
a self-edge. Deriving the content from what the user typed *before* the POST
avoids this by construction.

Defence in depth: if the POST returns an id already on the board anyway, the
ghost is discarded and only the connection is drawn.

This is the first note authoring outside the editor. It is deliberately
title-only — the body still belongs to the editor.

---

## 8. Files

### Backend

| File | Change |
|---|---|
| `api/apps/canvas_connections.py` | **new** — vocabulary, `CanvasConnection`, parsing, pruning, KB boundary + promotion seam docs. Deliberately has **no** duplicate check: that is frontend interaction policy (§6.4). |
| `api/apps/canvas_membership.py` | `build_doc` / `read_doc` carry and prune connections |
| `api/routes/canvas.py` | `ConnectionIn`, `CanvasWrite.connections`, `CanvasResponse.connections`, `_parse_connections` |
| `api/tests/test_canvas_connections.py` | **new** |
| `api/tests/test_canvas_routes.py` | round-trip, pruning, multiedge, no-KB-write |

### Frontend

| File | Change |
|---|---|
| `frontend/src/components/canvas-connections.js` | **new** — vocabulary, pure geometry, bowing, `effectivelyIdentical` |
| `frontend/src/components/canvas-view.js` | SVG layer, handle, connect gesture, edge selection + sheet, ghost card |
| `frontend/src/components/canvas-store.js` | `connections` in the local layout, shape-validated |
| `frontend/src/components/canvas-conversation.js` | `toWireConnections` / `fromWireConnections` |
| `frontend/src/components/canvas-connections.test.js` | **new** — geometry, bowing, vocabulary, identity |
| `frontend/src/components/canvas-connect-gesture.test.js` | **new** — gesture isolation, real dispatched events, in the style of `canvas-drag.test.js` |
| `frontend/CLAUDE.md` | module table + Canvas boards section |

**`frontend/CLAUDE.md` is not optional.** `doc-truth.test.js` verifies the
module table against reachability in both directions and fails the moment a
live module is missing from it.

---

## 9. Validation

Functional, in order:

1. connect two notes
2. move either note — the edge follows and stays attached to the boundaries
3. save the Canvas
4. reopen it — the edge is restored with its type and label
5. change the relation type
6. add and edit a free label
7. delete an edge
8. two edges between the same pair render bowed, not overlapping
9. a plain re-drag between an already-plainly-connected pair selects rather than
   duplicates
10. drag into empty space → new note, focused, connected
11. Escape on a ghost creates nothing
12. the existing single-search → add-note workflow still works
13. card dragging still works; the plane still pans and zooms
14. Canvas conversation persistence is not broken

Suites: `npm test` (frontend, including the guard suites — `doc-truth`,
`touch-contract`, `viewport-contract`, `z-order-guard`, `bundle-budget` after a
build), `npm run build`, and `docker compose exec api python -m pytest` for the
backend.

---

## 10. Risks and TODOs

| Risk | Disposition |
|---|---|
| Edges key on `message_id` | Correct today (one note = one card, enforced in two places). Duplicate cards or copy membership would need a migration. Written into the module. |
| Ghost cards are the first note authoring outside the editor | Title-only by design; the body belongs to the editor. |
| A board saved with connections, reopened by an older build, loses them on the next save | Unavoidable without a version bump, and cheaper than discarding every existing board. |
| Bowing is `id`-sorted | Stable, but the visual order of parallel edges is not user-controllable. Acceptable; richer routing is a render-time change with no migration. |
| Promotion to KB | Not implemented. Seam documented; deliberately not built on speculation. |
