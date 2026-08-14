# Canvas Workspace — Spatial Note Board

- **Date:** 2026-08-04
- **Status:** Implemented (2026-08-04, commits `dce1bea`…`a65b934`)
- **Note:** the "one localStorage key is the swap point for a later backend sync"
  premise in this spec was **not** how persistence ended up. The canvas-connections
  work (2026-08-10) added a second layer instead: `canvas-store.js` keeps the
  *working* board in localStorage, while `canvas-conversation.js` saves boards as
  conversations. See `frontend/CLAUDE.md` → "Canvas boards".
- **Track:** Workspace shell, first new workspace after the shell refactor
- **Branch:** `main` at `f881f6e`
- **Behaviour change:** Additive only. No existing workspace, shell file or
  style changes behaviour.

---

## 1. Context

The workspace shell (`f881f6e`) turned the app into a registry-driven shell:
adding a workspace costs one descriptor in `src/workspaces/registry.js` plus
one class implementing `mount(host)` / `show(noteId)` / `hide()`. The registry
header names the candidates for the first real addition: **Canvas, PDF, Audio,
Kanban, Diff**. This increment builds exactly one of them.

The repository documents no preference among the five, so the choice falls to
the stated fallback rule: the candidate with the lowest integration risk — no
backend work required, no new vendor bundle. The data situation, checked
against the API source, decides it:

| Candidate | What its core feature needs | What the API actually offers | Verdict |
|---|---|---|---|
| **PDF** | A list of the library's PDFs, plus rendering | `api/routes/media.py` has **no list endpoint** — every route is per-`sha256`. Note-content scanning is unreliable: `by-date` returns a 400-char `preview`, not the body (`messages.py:765`). Real rendering would add pdf.js as a vendor chunk. | Backend + vendor |
| **Audio** | A list of the library's audio files | Same discovery problem as PDF: no media listing, truncated previews. The player itself would be native `<audio>`, but there is nothing reliable to point it at. | Backend |
| **Kanban** | Moving a card must change something on the note | The only writable field is content: `PUT /api/messages/{id}` takes `content` and nothing else (`messages.py:994`). Tags and intents are classification-pipeline output with no manual write path. A Kanban whose cards cannot move is a grouped list — Timeline already is one. | Backend |
| **Diff** | Two versions of a note | No version or revision storage exists anywhere in the API or the models. Diffing two *different* notes is possible client-side but answers a question nobody is asking. | Backend |
| **Canvas** | Notes, and a place to store card positions | Notes are fully covered: `GET /api/messages/recent`, `/api/analytics/search`, `/api/messages/{id}`. Positions are pure view state and fit `localStorage` — client-only by nature. Pan/zoom comes from `d3`, already a lazy dependency shared with Graph and Timeline. | **None** |

**Decision: Canvas.** It is the only candidate whose minimal useful form needs
zero backend changes and zero new dependencies, and it is genuinely useful in a
writing-centred knowledge base: a place to lay related notes next to each other
spatially — the arrangement itself is information the graph's force layout
cannot hold still.

## 2. Goals

1. A **Canvas workspace**: an infinite, pannable/zoomable plane holding note
   cards the user placed there.
2. Cards are added explicitly (current note, or picked via search), dragged
   freely, opened in the editor, and removed from the board without touching
   the note itself.
3. **Layout survives everything**: camera and card positions live in
   `this.state`, survive tab switches for free (the contract's `hide()` never
   tears down), and survive reloads via one `localStorage` key.
4. The architecture claim is proven for real: tab, bottom-nav item, palette
   command and pane appear **without one line of change** to `app-shell.js`,
   `shell.css`, `_setView`, `index.html` or the palette commands.
5. Lazy by construction: `load()` behind `import()`, never on the boot path.

## 3. Non-goals (scope fences)

- **No backend sync of the layout.** `localStorage` is the whole store. A
  server-side canvas is a later increment with its own spec; the persistence
  module is isolated precisely so that swap stays cheap (§5.3).
- **No edges, arrows or connectors between cards.** The Graph workspace already
  shows relationships; Canvas is for arrangement.
- **No free text, sticky notes, shapes or images on the plane.** Cards are
  notes, nothing else.
- **No multiple boards.** One board per browser profile.
- **No minimap, no alignment guides, no multi-select, no marquee.**
- **No changes to existing workspaces**, the shell, or the editor. Adding the
  canvas descriptor to existing *guard lists* in test files is part of the
  increment, not a refactor.
- **No new dependencies.** `d3` is imported the same way `graph-view.js`
  imports it; Vite already splits it into a shared lazy chunk.

## 4. Contract fit

Canvas is a **workspace** by the deciding question — you can *be* there; it is
a place, not an instrument over one. It therefore gets a `WORKSPACES`
descriptor and nothing else:

```js
{
  id: "canvas",
  label: "Canvas",
  icon: "⬚",
  load: () => import("../components/canvas-view.js").then((m) => m.CanvasView),
},
```

The class satisfies the contract exactly, the way Graph and Timeline do:

| Method | Canvas behaviour |
|---|---|
| `mount(host)` | Builds plane, toolbar and picker sheet host once; appends a `.workspace` root to `host`. Injects its CSS from the module (the lazy-surface pattern — no `index.html` edit). |
| `show(noteId)` | Adds `is-active` **synchronously, before any await**. Applies `state.camera` to the zoom behaviour, marks the current note's card if it is on the board, revalidates only if `_stale`. |
| `hide()` | Removes `is-active`, releases the listeners it owns. Destroys no DOM and no state — camera, positions and loaded card content all survive. |

`noteId` means "the note currently open in the editor": Canvas highlights that
card if present and otherwise ignores it. It never moves the camera — the
camera is user state, and a workspace that recentres itself on every visit
discards the arrangement the user built.

Constructor signature matches the other lazy workspaces —
`{ apiBase, onOpenNote, onLeave }` — so `_mount` stays generic. Opening a card
calls `onOpenNote(id, { leave: true })`: reading a note happens in the editor.

## 5. Design

### 5.1 Plane and camera

An `absolute; inset: 0` root inside `#workspace-host` (the host's
`position: relative` exists for exactly this), containing one transformed
world `<div>` that holds the cards. `d3.zoom` on the root provides wheel-zoom,
drag-pan and pinch; the current transform is kept in `this.state.camera` and
reapplied in `show()`. Cards are plain absolutely-positioned DOM at integer
coordinates inside the world div — no SVG, no canvas element, no rendering
loop. Dragging a card is a pointer-gesture on the card that writes world
coordinates back into `state` and, debounced, into the store.

### 5.2 Cards

A card shows the note's first line as title, a short plain-text snippet and an
open affordance; long-press (the existing `utils/long-press.js`) or a dedicated
handle starts the drag so that tap stays "open". Content comes from
`GET /api/messages/{id}` at add time and is cached on the instance. Removing a
card deletes its position entry — the note is untouched.

Adding: a toolbar button "Notiz hinzufügen" opens the existing sheet primitive
(`components/sheet.js`) with a search field (`/api/analytics/search`,
`search_type=quick`) and, before the first keystroke, `GET
/api/messages/recent`. Notes already on the board are excluded from the
results. "Aktuelle Notiz" is offered as the first row when a note is open.

### 5.3 Persistence — one isolated module

`src/components/canvas-store.js` is the only code that touches the storage
key. It exists as a separate module for one reason: it is the piece a later
backend sync replaces, and it is pure enough to unit-test in jsdom without a
DOM plane or d3.

```js
const KEY = "agentic_canvas_layout"; // { v: 1, camera: {x,y,k} | null, cards: { [noteId]: {x,y} } }
loadLayout()              // → parsed object; corrupt JSON or wrong shape → empty layout, never throws
saveLayout(layout)        // debounced by the caller; quota/serialization errors are swallowed with a console.warn
```

A corrupt or stale value must never cost the user the board — `loadLayout`
returning an empty layout is the designed failure mode, and it is tested.

### 5.4 State and staleness

```js
this.state = {
  camera: null,          // last d3 zoom transform {x, y, k}
  cards: new Map(),      // noteId → { x, y, title, snippet }
};
```

`state` is the single source of truth; the store is only its serialization.
Staleness follows the established two-event pattern: the constructor
subscribes to `agentic:note-saved` (a saved note's card content may be stale)
and `agentic:note-current` (the highlight target changed), each setting
`this._stale = true`; `show()` revalidates only when flagged — a re-fetch of
the affected card bodies, never a rebuild. A visit with nothing invalidated is
a class toggle and zero network.

## 6. Guards

All new or extended guards follow the house style: a header comment recording
*why* the guard exists, and every assertion non-vacuous.

1. **`workspace-contract.test.js` — extended.** The contract sweep (methods,
   `show()` synchronous reveal, boot-workspace derivation) already iterates
   `WORKSPACES`, so it covers Canvas the moment the descriptor exists. The
   `hide()` teardown list, which names files explicitly, gains
   `canvas-view.js` — that is the list's whole point: naming the file is opting
   into the guard.
2. **`workspace-state.test.js` — extended.** Its `VIEWS` list gains Canvas, so
   the reveal-before-await, stale-gated revalidation, self-subscription and
   single-`state`-object rules apply to it. A Canvas-specific assertion checks
   `state.camera` and `state.cards` by name, mirroring the Graph/Timeline
   ones.
3. **`canvas-store.test.js` — new, runtime.** jsdom provides `localStorage`;
   no source-level proxy is needed. Round-trip save/load; corrupt JSON → empty
   layout; unknown shape → empty layout; `saveLayout` never throws. Non-vacuous
   because it asserts parsed values, not absence of errors.
4. **Automatic coverage.** `overlay-policy`, `touch-contract`,
   `viewport-contract`, `z-order-guard` and friends walk live sources including
   JS-injected CSS, so the module's styles are guarded the day they exist. The
   `doc-truth` table gains both new modules (§7).

No guard may be weakened to land a task. If an assertion turns out to be wrong,
the spec is amended first.

## 7. Docs

`frontend/CLAUDE.md`: the live-modules table gains `canvas-view.js` (lazy
surfaces — a workspace) and `canvas-store.js`, and the "later Canvas, …"
sentence in the workspaces section drops Canvas from the future list. The
bundle-discipline paragraph's lazy list gains the canvas. `doc-truth.test.js`
verifies the table in both directions; it is run, not trusted.

## 8. Implementation order

Cut so each task lands green on its own, test first, one commit each:

| # | Task | Depends on |
|---|---|---|
| 1 | Guards extended (`workspace-contract`, `workspace-state`) + registry descriptor + minimal `CanvasView` skeleton (mount/show/hide, empty plane, injected CSS) | — |
| 2 | `canvas-store.js` + `canvas-store.test.js` | — |
| 3 | Plane and camera: d3 zoom, `state.camera`, restore on `show()` | 1 |
| 4 | Cards: add (current/search/recent via sheet), render, drag, remove, open; positions through the store | 2, 3 |
| 5 | Staleness (`note-saved`, `note-current`), CLAUDE.md, final sweep | 4 |

Task 1 alone is the architecture proof: after it, tab, bottom-nav item,
palette command and an (empty) pane exist with zero shell edits, and the full
suite stays green.

## 9. Success criteria

- `npm run build && npm test` green.
- **The architecture test, for real:** the diff of the whole increment touches
  no line of `app-shell.js`, `shell.css`, `_setView`, `index.html` or the
  palette commands, yet Canvas appears in tabs, bottom nav and palette and its
  pane mounts.
- Canvas is behind `import()`; `bundle-budget.test.js` still passes and the
  boot path is unchanged.
- Place cards, zoom, switch to Graph and back: no network request, camera and
  positions identical. Reload: board restored from `localStorage`.
- Corrupting `agentic_canvas_layout` costs the user nothing but the layout.
- `hide()` teardown guard covers `canvas-view.js`; all guards non-vacuous.
- Working tree clean: spec, plan, guards and implementation committed.

## 10. Related documents

- Workspace shell spec: `docs/superpowers/specs/2026-08-03-workspace-shell-design.md`
- Frontend guide: `frontend/CLAUDE.md`
- Plan: `docs/superpowers/plans/2026-08-04-canvas-workspace.md` (to be written)
