# Canvas Workspace Implementation Plan

> **STATUS: **COMPLETE (2026-08-04, commits `dce1bea`…`a65b934`).** Note: this plan's "one localStorage key is the swap point for a later backend sync" premise is no longer how persistence works — the connections work added a second layer. See `frontend/CLAUDE.md` → "Canvas boards".**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** Implement task-by-task. Every task lands green on its own, test first, one commit per task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the first genuinely new workspace after the shell refactor — Canvas, a spatial board of note cards — as exactly one registry descriptor plus one class, proving the shell's architecture claim for real.

**Architecture:** `CanvasView` (`src/components/canvas-view.js`) implements `mount(host)` / `show(noteId)` / `hide()` like Graph and Timeline: an `absolute; inset: 0` root inside `#workspace-host`, styles injected from the module, pan/zoom via `d3.zoom` (already a lazy dependency), camera and cards in `this.state`. Layout persistence is one `localStorage` key, isolated in `src/components/canvas-store.js` — the swap point for a later backend sync. Staleness is the established two-event pattern (`agentic:note-saved`, `agentic:note-current`), self-subscribed.

**Tech Stack:** Vite 5, vanilla ES modules, Vitest + jsdom, d3 (lazy), `localStorage`. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-08-04-canvas-workspace-design.md`

## Global Constraints

- **All work happens in `frontend/`.** Paths below are relative to it; commands run from it. Spec/plan live in `../docs/superpowers/`.
- **No shell edits.** `app-shell.js`, `shell.css`, `_setView` in `main-focus.js`, `index.html` and the palette commands stay untouched. Extending *guard lists in test files* is part of the increment.
- **Mobile-first CSS only.** Base = phone; only `@media (min-width: 640px)` and `(min-width: 1024px)`. Guarded by `viewport-contract.test.js`.
- **No raw `z-index`, no literal `blur()`, no animating `top`/`left`/`width`/`height`.** Cards move via `transform`. Guards: `z-order-guard`, `phone-compositing`.
- **Touch targets ≥ 44px** (`--touch-min`) below 1024px. Guarded by `touch-contract.test.js` — it reads JS-injected CSS too.
- **No `position: fixed`** anywhere in the module. Guarded by `overlay-policy.test.js`.
- **UI copy is German.** Labels, `aria-label`s, hints.
- **`hide()` never tears down.** No `remove()`, `innerHTML`, `removeChild`, `= null` in its body — `workspace-contract.test.js` reads it as text.
- **`show()` adds `is-active` synchronously, before any `await`** and gates refetches on `this._stale`. Guarded by `workspace-state.test.js`.
- **Initial JS payload cap: 700 KB** uncompressed; boot path stays exactly `main + vendor-tiptap`. `canvas-view` must be its own lazy chunk, reached only via `import()`. Guarded by `bundle-budget.test.js`.
- **Some suites read `dist/`.** Verification is always `npm run build && npm test`.
- **Commit style:** `type(frontend): lowercase imperative`, body explains the why.

---

## File Structure

**Created**

| File | Responsibility |
|---|---|
| `src/components/canvas-view.js` | The workspace: plane, camera, cards, picker, staleness. Injects its own CSS. |
| `src/components/canvas-store.js` | The only code touching the `agentic_canvas_layout` localStorage key. Shape-validating, never throwing. |
| `src/components/canvas-store.test.js` | Runtime tests (jsdom localStorage): round-trip, corrupt JSON, wrong shape, save never throws. |

**Modified**

| File | Change |
|---|---|
| `src/workspaces/registry.js` | One `WORKSPACES` descriptor; header comment drops Canvas from the "later" list. |
| `src/workspaces/workspace-contract.test.js` | `hide()` teardown list gains `canvas-view.js`. |
| `src/workspaces/workspace-state.test.js` | `VIEWS` gains Canvas; new Canvas-specific state-keys test. |
| `src/workspaces/workspace-revalidation.test.js` | fakeCanvas cases: failed revalidation re-arms `_stale` (Task 5). |
| `src/workspaces/registry.test.js` | Id list and lazy-id list gain `canvas`. |
| `src/components/app-shell.test.js` | Nav renders 5 items; `data-view` list gains `canvas`. |
| `src/workspaces/palette-navigation.test.js` | Label inventory gains `Canvas`. |
| `src/styles/bundle-budget.test.js` | `LAZY_MODULES` gains `canvas-view`. |
| `frontend/CLAUDE.md` | Live-module table +2, live count 41→43, lazy list, "later" lists drop Canvas, debug handle. |

---

## Task 1: Guards extended + registry descriptor + CanvasView skeleton

This task alone is the architecture proof: after it, tab, bottom-nav item, palette command and an (empty) pane exist with zero shell edits.

**Files:**
- Test: the six guard files listed above (all but `workspace-revalidation.test.js`)
- Modify: `src/workspaces/registry.js`
- Create: `src/components/canvas-view.js`

**Interfaces:**
- `CanvasView` constructor: `{ apiBase = "", onOpenNote = null, onLeave = null } = {}` — identical to Graph/Timeline so `_mount` stays generic.
- `this.state = { camera: null, cards: new Map() }` — camera as `{ x, y, k }`, cards as `noteId → { x, y, title, snippet }`.
- `show(noteId)`: adds `is-active` synchronously; stores `this._currentNoteId = noteId`; gates on `this._stale`.
- Constructor self-subscribes to `agentic:note-current` and `agentic:note-saved`, each setting `this._stale = true`, written out as literals (the guard greps for them).

- [ ] **Step 1: Extend the guards (red first)**

  - `workspace-contract.test.js`: add `["src/components/canvas-view.js", "CanvasView"]` to the `hide()` teardown list.
  - `workspace-state.test.js`: add `["src/components/canvas-view.js", "CanvasView"]` to `VIEWS`; add a test "CanvasView tracks camera and cards in the same state object" asserting `state\.camera` and `state\.cards` appear, mirroring the Graph/Timeline ones.
  - `registry.test.js`: id list → `["editor", "graph", "timeline", "canvas"]`; lazy-load test loops `["graph", "timeline", "canvas"]`.
  - `app-shell.test.js`: nav item count 4 → 5; `data-view` list gains `"canvas"`.
  - `palette-navigation.test.js`: labels → `["Schreiben", "Graph", "Timeline", "Canvas"]`.
  - `bundle-budget.test.js`: `LAZY_MODULES` gains `"canvas-view"`.

  Run `npm test` — expect failures naming the missing `canvas-view.js` / descriptor. (bundle-budget needs a build; it can stay red until Step 4.)

- [ ] **Step 2: The descriptor**

  In `registry.js`, appended after Timeline:

  ```js
  {
    id: "canvas",
    label: "Canvas",
    icon: "⬚",
    load: () => import("../components/canvas-view.js").then((m) => m.CanvasView),
  },
  ```

  Header comment: drop Canvas from the "later" enumeration in both places.

- [ ] **Step 3: The skeleton**

  `src/components/canvas-view.js`, modelled on `graph-view.js`'s mount/style-injection pattern:

  - `mount(host)`: `this.host = host; this._injectStyles(); this._build();`
  - `_build()`: root `div.cv-root.workspace` (`class="cv-root workspace"` — the `workspace` class is what shell.css's two rules key on), containing a head row (title "⬚ Canvas", an add button `aria-label="Notiz hinzufügen"` — wired in Task 4) and a viewport div. Appended to `host`.
  - `_injectStyles()`: module-level `stylesInjected` flag; base (phone) styles only; no fixed positioning, no raw z-index, no blur literals, card motion via `transform`.
  - `show(noteId)`: `this.root.classList.add("is-active")` first; then `this._currentNoteId = noteId`; then `if (this._stale) { this._stale = false; this._revalidate(); }`. `_revalidate()` is a deliberate stub here — Task 5 fills it; the *gate* is what the guard pins.
  - `hide()`: `classList.remove("is-active")` and nothing else yet.
  - Constructor: `this.state = { camera: null, cards: new Map() }`, `this._stale = false`, the two self-subscriptions (comment explaining why literals, copied in spirit from graph-view).

- [ ] **Step 4: Verify and commit**

  ```bash
  npm run build && npm test
  ```

  Expected: PASS, including bundle-budget (`canvas-view` is its own lazy chunk, entry still `main + vendor-tiptap`).

  Commit: `feat(frontend): add canvas workspace skeleton behind the registry` — body: proves the architecture claim (descriptor + class, zero shell edits); guards extended to hold it.

---

## Task 2: canvas-store.js + runtime tests

**Files:**
- Test: `src/components/canvas-store.test.js` (new, first)
- Create: `src/components/canvas-store.js`

**Interfaces:**

```js
const KEY = "agentic_canvas_layout";
// Stored shape: { v: 1, camera: { x, y, k } | null, cards: { [noteId]: { x, y } } }
export function loadLayout()   // → { camera, cards }; any problem → { camera: null, cards: {} }
export function saveLayout(layout) // JSON.stringify under KEY; throws never (quota, serialization) — console.warn instead
```

- [ ] **Step 1: Write the tests (red)**

  jsdom provides `localStorage`; clear it in `beforeEach`. Cases:
  1. Round-trip: save a layout with camera and two cards, load it back, deep-equal.
  2. Empty key → `{ camera: null, cards: {} }`.
  3. Corrupt JSON (`localStorage.setItem(KEY, "{not json")`) → empty layout, no throw. The comment records why: a corrupt value must never cost the user the board — losing the layout is the designed failure mode, crashing the workspace is not.
  4. Valid JSON, wrong shape (`{"foo": 1}`, `cards` not an object, card without numeric `x`/`y`) → empty layout.
  5. `saveLayout` with a circular structure → does not throw (warns).
  6. Anti-vacuous: case 1 asserts parsed *values* (exact coordinates), not mere absence of errors.

- [ ] **Step 2: Implement the store**

  Validation lives in `loadLayout`, not at every read site: version check, `camera` null-or-`{x,y,k}`-numbers, `cards` a plain object whose values are `{x,y}` numbers; unknown `v` → empty (a future v2 migrates here, not in the view).

- [ ] **Step 3: Verify and commit**

  `npm test src/components/canvas-store.test.js` then full `npm test`.

  Commit: `feat(frontend): add canvas layout store` — body: one isolated module owns the storage key so a later backend sync swaps one file; corruption costs the layout, never the board.

---

## Task 3: Plane and camera

**Files:**
- Modify: `src/components/canvas-view.js`
- Test: `src/components/canvas-view.test.js` (new) + `workspace-state.test.js` (one assertion)

**Interfaces:**
- `d3.zoom().scaleExtent([0.25, 2.5])` on the viewport div; the zoom handler writes `ev.transform` into `state.camera` (`{x, y, k}`) and applies it to the world div as `transform: translate(xpx, ypx) scale(k)`.
- `mount()` loads the persisted layout once via `loadLayout()` and seeds `state.camera` / `state.cards`.
- `show()` re-applies `state.camera` (via `this.zoom.transform`, like `GraphView._restoreCamera`) so a browser-zoom-independent restore is exact.
- Camera persists: zoom-end (debounced ~300ms) calls `saveLayout`.

- [ ] **Step 1: Tests (red)**

  `canvas-view.test.js` (runtime, jsdom — d3.zoom attaches listeners fine in jsdom; no gesture simulation needed):
  1. "restores the persisted camera on mount": seed `localStorage` with a layout `{ camera: {x: 12, y: -40, k: 1.5} }`, construct + mount, assert `state.camera` deep-equals it.
  2. "applies the camera to the world element": after mount, the world div's `style.transform` contains `translate(12px, -40px) scale(1.5)` (assert the three numbers; exact string is brittle).
  3. "show() re-applies the camera": mutate `state.camera`, call `show(null)`, assert the world transform follows. This is the property "camera survives a switch" in its smallest executable form.
  4. Anti-vacuous note in the header comment: these run the real class against jsdom, not a source grep, because the failure mode (camera lost on switch) has no visible symptom until a user notices their arrangement moved.

  `workspace-state.test.js`: in the Canvas block, assert `show`'s body or a `_restoreCamera`-style method references `state.camera` (source-level, mirroring the existing style).

- [ ] **Step 2: Implement**

  Viewport div (receives the zoom) + world div (receives the transform), `touch-action: none` on the viewport so touch gestures reach d3 instead of scrolling the pane. Zoom writes state and applies immediately; persistence is debounced. `dblclick.zoom` disabled (double-click is reserved for a later "add here").

  Pitfall to respect: `d3.zoom` on the viewport means wheel/pinch/drag on *empty plane* pans/zooms; Task 4's card drag must `stopPropagation()` on pointerdown or every card drag would also pan.

- [ ] **Step 3: Verify and commit**

  `npm run build && npm test`.

  Commit: `feat(frontend): add canvas plane with a persistent camera` — body: camera is user state; it lives in `state`, survives switches for free, and survives reloads through the store.

---

## Task 4: Note cards — add, drag, open, remove

**Files:**
- Modify: `src/components/canvas-view.js`
- Test: `src/components/canvas-view.test.js` (extended)

**Interfaces:**
- Card: absolutely positioned div inside the world div at integer world coords; shows title (first content line, markdown stripped — local helper in the spirit of timeline's `firstLine`), a short snippet, and a remove button (`aria-label="Vom Board entfernen"`).
- Add: toolbar button → `openSheet({ title: "Notiz hinzufügen", content })` with a search input and a results container; before the first keystroke it lists `GET /api/messages/recent` (limit 20); typing queries `GET /api/analytics/search?query=…&limit=12&semantic=false` (the palette's proven fast lexical path — no embedding call, no cost). Result rows carry `data-sheet-item="<noteId>"` so the sheet's own delegation resolves the pick. First row is "Aktuelle Notiz" when `_currentNoteId` is set and not yet on the board. Notes already on the board are filtered out.
- New cards land at the viewport centre in world coordinates (converted through the current camera), nudged by a small cascade offset per unpositioned card.
- Open: tap/click without drag → `onOpenNote?.(id, { leave: true })` (reading happens in the editor).
- Drag: `pointerdown` on the card (`stopPropagation` — see Task 3 pitfall), 4px movement threshold; beyond it, move updates `state.cards.get(id)` and the card's transform; on pointerup after a real drag, debounced `saveLayout`. Below the threshold it was a tap → open.
- Remove: updates `state` and the store; the note itself is never touched.
- Content: `GET /api/messages/{id}` at add time; cached in `state.cards`.
- All card motion via `transform`; the remove button meets `--touch-min`.

- [ ] **Step 1: Tests (red)**

  Runtime, real class, `fetch` mocked (`okJson` helper as in `workspace-revalidation.test.js`):
  1. "adding a note puts a card in state and the DOM": `_addNote("n1")` with a mocked note body → `state.cards.get("n1")` has title/snippet and numeric x/y; a `.cv-card[data-id="n1"]` element exists showing the title.
  2. "positions persist": after add, the debounced save has written the card's coords under the storage key (flush the debounce by calling the save directly if the timer is injectable — keep the debounce delay a named constant so the test can stub `setTimeout` via vi.useFakeTimers, or expose `_saveNow()`; prefer the constant + fake timers, no test-only API).
  3. "remove deletes the card and keeps the note": `_removeCard("n1")` → gone from state, DOM and store; no DELETE request was issued (assert the fetch mock saw only GETs).
  4. "duplicate adds are refused": adding `n1` twice leaves one card (and the picker filters it — covered by the state assertion).
  5. Drag logic without gestures: call the pointer handlers directly (`_onCardPointerDown/Move/Up` with `{ clientX, clientY, pointerId, target }` stand-ins) — below threshold opens (assert `onOpenNote` called with `{ leave: true }`), above threshold moves (assert state coords changed and `onOpenNote` NOT called).

- [ ] **Step 2: Implement**

  Keep the sheet content a plain DOM node (input + results div); the search input wires `input` → debounced fetch → re-render rows. Errors render a row of muted text, never throw — the sheet must always be dismissible.

- [ ] **Step 3: Verify and commit**

  `npm run build && npm test`.

  Commit: `feat(frontend): add draggable note cards to the canvas` — body: cards are the workspace's whole content; gestures distinguish tap (open) from drag (arrange) because both live on the same surface.

---

## Task 5: Staleness, docs, final sweep

**Files:**
- Modify: `src/components/canvas-view.js` (`_revalidate`)
- Test: `src/workspaces/workspace-revalidation.test.js` (fakeCanvas cases)
- Modify: `frontend/CLAUDE.md`

**Interfaces:**
- `agentic:note-saved` → `_stale = true`; on the next `show()`, `_revalidate()` refetches the bodies of the notes on the board (one GET per card, `Promise.allSettled`) and updates titles/snippets in place. All-failed → `_stale = true` again (the recovery the revalidation guard exists for). Positions are never touched by a revalidation.
- `agentic:note-current` → no network: `show()` marks the matching card `.is-current` (and clears the old one). The camera does not move.
- CLAUDE.md: live-module table gains both modules (canvas-view under "Lazy surfaces" as a workspace; canvas-store alongside it); "41 modules are live" → 43; the two "later Canvas, PDF, Audio, Kanban, Diff" sentences drop Canvas; the bundle-discipline lazy list gains the canvas; the debugging section gains `window.canvasWorkspace`.

- [ ] **Step 1: Tests (red)**

  In `workspace-revalidation.test.js`, a `fakeCanvas()` in the established style (real prototype methods, minimal fake state), three cases mirroring TimelineView's:
  1. Failed revalidation (fetch rejects) → `_stale` stays `true`; next `show()` retries.
  2. Successful revalidation → `_stale` false; a second `show()` issues no fetch.
  3. Invalidation arriving while the refetch is in flight is kept (set `_stale` mid-flight, assert still true after).

- [ ] **Step 2: Implement `_revalidate` + the current-note highlight**

- [ ] **Step 3: CLAUDE.md, then the doc-truth walk**

  ```bash
  node --input-type=module -e "
  import { walkLiveSources } from './src/styles/live-sources.js';
  [...walkLiveSources()].filter(f => f.endsWith('.js')).sort().forEach(f => console.log(f));
  "
  ```

  Confirm the table matches reality before running the suite — doc-truth checks both directions.

- [ ] **Step 4: Full verification and commits**

  `npm run build && npm test` — all green, including the two dist-reading budget suites.

  Commits:
  1. `feat(frontend): revalidate canvas cards on save` — body: the stale-gate recovery pattern, applied to card content; positions never refetch.
  2. `docs(frontend): document the canvas workspace` — body: doc-truth verifies the table in both directions; the count and the "later" lists were the rot-prone spots.

---

## Definition of done (mirrors the spec)

- `npm run build && npm test` green.
- The increment's diff touches no line of `app-shell.js`, `shell.css`, `_setView`, `index.html` or the palette commands — yet Canvas appears in tabs, bottom nav and palette, and its pane mounts.
- `bundle-budget.test.js` passes; boot path still `main + vendor-tiptap`.
- Camera and layout survive tab switches with zero network, and reloads via `localStorage`; a corrupt layout key costs nothing but the layout.
- Working tree clean; spec, plan, guards and implementation committed.
