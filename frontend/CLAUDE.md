# CLAUDE.md — Frontend (Nuul)

## What this is in one paragraph

A **mobile-first, writing-centred knowledge base**: Vite + vanilla JavaScript,
no framework. `index.html` boots exactly one entry point, **`src/main-focus.js`**,
which builds a Tiptap editor (`components/focus-writer.js`), a Kontext rail
(`components/context-panel.js`) and an app shell with a bottom nav
(`components/app-shell.js`). The shell is a **workspace shell**: Write, Graph,
Timeline and Canvas are *places* listed in `workspaces/registry.js`, and Graph,
Timeline, Canvas, drawing, file import and the lookup card are reached through
`import()` and are not on the boot path. Styling is plain CSS files `<link>`ed
from `index.html`, driven by tokens in `styles/tokens.css`. There is no router,
no state container and no build-time framework — the shell swaps workspaces by
toggling one class.

**Nearly all of `src/` is live.** 45 modules are live; 2 more are unreachable
on purpose. See "Unreachable legacy modules" before assuming a file you found
is wired to anything.

---

## Live modules

Every module reachable from `index.html`, following both static and dynamic
imports. This list is verified by `src/styles/doc-truth.test.js` in both
directions on every `npm test` — a live module missing here fails the suite, and
so does a dead one listed here. Do not edit it by hand without re-running the
walk:

```bash
node --input-type=module -e "
import { walkLiveSources } from './src/styles/live-sources.js';
[...walkLiveSources()].filter(f => f.endsWith('.js')).sort().forEach(f => console.log(f));
"
```

<!-- BEGIN LIVE MODULES -->

**Entry**

| Module | Role |
|---|---|
| `src/main-focus.js` | The application. Wiring, save flow, note loading, keyboard shortcuts, theme switch, view routing. |

**Editor**

| Module | Role |
|---|---|
| `src/components/focus-writer.js` | Tiptap editor: toolbar, autosave, markdown in/out, drag & drop. Builds its extension list asynchronously — see "Phone-conditional editor" below. |
| `src/components/editor-phone-config.js` | The one place that decides what the phone editor does without: `loadMathematics`, `loadLowlight`, table resizing, the bubble-menu class. Read once per Editor. |
| `src/components/mathematics-extension.js` | katex-backed formulas + katex's stylesheet, behind `import()`. Off-phone only. |
| `src/components/lowlight-code-block.js` | Syntax-highlighted code block + the highlight.js theme, behind `import()`. Off-phone only. |
| `src/components/tiptap-codeblock-nodeview.js` | Code block chrome: language selector, copy, Run. Used on phone too, attached to the plain `CodeBlock`. |
| `src/components/mermaid-diagram.js` | Mermaid source to SVG (`renderMermaid`) and ```` ```mermaid ```` blocks in rendered HTML to diagrams (`renderMermaidBlocks`, used by the Gespräche reader). `mermaid` is reached only through `import()` on the first diagram; a block that does not parse stays as code. The Writer's code block calls it for `mermaid` blocks and draws the diagram under the source. `showDiagram(box, svg)` wraps a diagram in a scroll view with zoom buttons (−, +, 100 %/Einpassen; ctrl+wheel and a two-finger pinch too) that show only while it is shrunk to the column or zoomed. |
| `src/components/code-runner.js` | Sandboxed JS (Web Worker) and Python (Pyodide) execution for code blocks. |
| `src/components/toolbar-actions.js` | The single source of truth for toolbar/overflow actions, shared by the desktop toolbar and the phone format bar. |
| `src/components/note-link-autocomplete.js` | The `[[` wikilink dropdown. |
| `src/components/tiptap-video-extension.js` | Video embeds. |
| `src/components/tiptap-audio-extension.js` | Audio embeds. |
| `src/components/tiptap-pdf-extension.js` | PDF embeds; loaded during asynchronous editor setup. |
| `src/components/tiptap-iframe-extension.js` | iframe embeds; loaded during asynchronous editor setup. |
| `src/components/browser-source-preview.js` | Lazy iframe source view for browser-history notes, outside the editable document. Retains the original URL, supports hiding/unloading the frame, and reconstructs Street View embeds from panorama/camera parameters. |

**Workspaces**

| Module | Role |
|---|---|
| `src/workspaces/registry.js` | The workspace and panel lists. Pure data — identity only, never behaviour. |
| `src/workspaces/editor-workspace.js` | Adapter making the boot-path editor satisfy the workspace contract. |

**Shell and panels**

| Module | Role |
|---|---|
| `src/components/app-shell.js` | Header, command pill, workspace segmented control, bottom nav, save state. Renders both navigations from `WORKSPACES`/`PANELS` and names no workspace itself. |
| `src/components/context-panel.js` | Kontext: related notes, search hits, ego-graph, backlinks, Vorschläge. Suggestion failures stay retryable and surface the server error instead of looking like an empty success. The rail on desktop, a full-screen view on phone. |
| `src/components/sheet.js` | The bottom-sheet primitive every phone menu and confirm uses. |
| `src/components/command-palette.js` | ⌘K / Ctrl+K search and commands. Full-screen on phone. |
| `src/components/conversation-render.js` | Pure HTML builders for the paged `/dialog` items (turns, collapsed steps rows), escape-first. Used by the Gespräche workspace, the only reader of conversations. |
| `src/components/lookup-card.js` | Inline note preview card (lazy). |
| `src/components/recall-panel.js` | Erinnert (lazy, behind the bubble menu's "Erinnern" button): for the marked paragraph, verbatim earlier passages from `POST /api/recall`, own text before assistant text, each with the reason it was found. Renders inside the Kontext instrument above the per-note associations and never writes generated text; "Zitieren" inserts the stored passage as a quote with a `#note/{id}` link. |
| `src/components/node-hover-card.js` | Graph node preview (lazy, via graph-view). |

**Lazy surfaces**

| Module | Role |
|---|---|
| `src/components/graph-view.js` | d3 SVG force graph — pinch/pan/tap on touch, node sheet, collapsed HUD. A workspace: mounts into `#workspace-host` (see "Workspaces and panels"). |
| `src/components/timeline-view.js` | d3 histogram + brush, windowed note list, row action sheet. A workspace: mounts into `#workspace-host` (see "Workspaces and panels"). |
| `src/components/conversations-view.js` | Gespräche: paged conversation list (title and content search, provider, "Alle") and a chronological reader with tool steps collapsed, fetched lazily. `show(noteId, target)` with `{ messageId }` opens at that message (`GET /api/conversations/at/{id}/dialog`), highlights it and pages both ways; every turn has "Im Writer öffnen". The Writer reaches it through `handleContextItemClick("conversation", messageId)`. A workspace: mounts into `#workspace-host`. Styled by `src/styles/conversations.css`. |
| `src/components/canvas-view.js` | Spatial note board — d3 zoom plane, draggable cards. A workspace: mounts into `#workspace-host` (see "Workspaces and panels"). |
| `src/components/canvas-store.js` | The only code touching the `agentic_canvas_layout` localStorage key; shape-validating, never throwing. Holds the *working* board, plus a reference to the saved board it came from. |
| `src/components/canvas-conversation.js` | The only code that knows a saved canvas is a conversation — owns the `/api/canvas` wire format. Cards cross as ids and geometry, never content; see "Canvas boards" below. |
| `src/components/canvas-connections.js` | The relation vocabulary and all edge geometry — boundary clipping, parallel bowing, path building. Pure: no DOM, no fetch, no d3. Also owns `effectivelyIdentical`, the duplicate-drag policy that is *not* a storage rule. |
| `src/components/drawing-modal.js` | Paper.js freehand drawing. |
| `src/components/file-upload-modal.js` | File import. |
| `src/components/graph-semantics.js` | Edge/type labelling shared by graph and panels. |
| `src/components/cluster-colors.js` | Cluster colour assignment. |

**Writer (lazy, behind an explicit Work command)**

| Module | Role |
|---|---|
| `src/components/work-binder.js` | The Binder: accessible outline tree (`role="tree"`) for the Work open in `main-focus.js`, with explicit actions for a new Work Note, the current Note and a section. Pointer drag and keyboard move/indent/outdent both funnel through one pure tree operation and one `store.mutate` call. Prepended inside `#ws-editor`, not a second workspace or a second right panel. |
| `src/components/work-inspector.js` | The Work Inspector: the right rail's second instrument (alongside Kontext), for a selected Work node's metadata — `titleOverride`, `synopsis`, `nodeStatus`, `kind`, `targetWords`, `includeInCompile`. Only one right-rail instrument is ever visible; see "Workspaces and panels" below. |
| `src/services/work-client.js` | Wire mapping for `/api/works/*` — camelCase in, snake_case at the HTTP boundary only. A 409 throws `WorkConflictError` (carries `currentRevisionId`); other non-2xx throws `WorkRequestError`. |
| `src/services/work-store.js` | Current Work state and serialized optimistic mutations (`open`, `create`, `mutate`, `removeNode`, `insertNote`, `insertContainer`, `subscribe`). `mutate` clones with `structuredClone`, replays the server's response, and fires `work-changed` only when the API reports a real structural change — not on a canonical no-op. |

**Services**

| Module | Role |
|---|---|
| `src/services/viewport.js` | **The single source of truth for device class.** `BREAKPOINTS`, `isPhone()/isTablet()/isDesktop()`, keyboard height publishing. |
| `src/services/note-history.js` | Back/forward stack for note navigation. |
| `src/services/ws-service.js` | WebSocket; `context_ready` gates the Kontext load after a save. |

**Utilities**

| Module | Role |
|---|---|
| `src/utils/toast.js` | Toasts, including the rich `action()` form with buttons. |
| `src/utils/confirm.js` | Sheet-based confirm, replacing `confirm()`. |
| `src/utils/long-press.js` | Long-press gesture; consumes the tap it grew out of. |
| `src/utils/virtual-list.js` | Windowed list rendering for the timeline. |
| `src/utils/graph-node-cap.js` | Node-count cap for the graph. |
| `src/utils/has-savable-content.js` | Whether the editor holds anything worth saving. |
| `src/utils/note-search-result.js` | Lazy source-aware search titles: own annotation, source, visit time; no RRF percentage. |
| `src/utils/browser-source-url.js` | HTTP(S) source guard: rejects loopback, unspecified local addresses, credentials and non-web URLs; Tailnet hosts remain eligible. Derives a Maps embed without replacing the source URL. |
| `src/utils/export-markdown.js` | Filename derivation and download for "Als Markdown exportieren". |
| `src/utils/note-markdown.js` | Note markdown to HTML (lazy, owns `marked`): a lone indented line is text, not code. |
| `src/utils/session-id.js` | **The one rule for session identity.** Daily default vs explicit new session; see "Session identity" below. |
| `src/utils/sw-register.js` | Service worker registration and the update prompt. |
| `src/assets/icons.js` | `icon(name, opts)` — the local SVG sprite. |
| `src/assets/icon-paths.js` | Generated path data. Do not edit; see `scripts/gen-icons.mjs`. |
| `src/config/app-config.js` | `resolveApiBase()` — the API origin, and nothing else worth reading. |

<!-- END LIVE MODULES -->

### Unreachable legacy modules

Two files remain in the tree without being reachable from `index.html`. Both
are deliberate; everything else unreachable was removed on 2026-08-03 (see
`docs/superpowers/specs/2026-08-03-frontend-dead-code-removal-design.md`).

| File | Why it stays |
|---|---|
| `src/styles/live-sources.js` | It **is** the reachability walk, imported by six guard suites. Unreachable from `index.html` by construction — deleting it would delete every guard that catches a mistake. |
| `src/wellness-dashboard.js` | Kept for possible revival. It has **zero** importers — unwired, not half-wired. It also carries a Chart.js CDN reference that `external-origins.test.js` cannot see, because that guard reads `dist/` and this file never reaches `dist/`. Reviving it means dealing with the CDN first. |

Anything else you find under `src/` is live. If that stops being true,
`doc-truth.test.js` fails.

---

## Design system

**`src/styles/tokens.css` is the source of truth.** Do not restate the palette
here — a duplicated palette is exactly what rotted in the previous version of
this file. The token groups are:

| Group | Examples | Note |
|---|---|---|
| Colour | `--primary-dark`, `--accent-blue`, `--text-primary`, `--panel-rgb`, `--surface-rgb`, `--success-color`, `--error-color`, `--warning-color`, `--on-accent`, `--scrim`, `--code-bg` | Light by default; dark via `prefers-color-scheme` **and** `:root[data-theme="dark"]`. No hex or `rgb()` outside `tokens.css`: a status colour is its token (a tint is `color-mix(in srgb, var(--error-color) 16%, transparent)`), text on an accent fill is `--on-accent`, a dimming backdrop is `--scrim`. Colours that are data stay in one named table each (`cluster-colors.js`, `graph-semantics.js`, `TEXT_COLORS`, `PAPER`, `TERM`), listed in `surface-tokens.test.js`. A resting line is `1px solid var(--border-subtle)`; an accent or status line marks a state only (focus, hover, selected, active, drag-over, error), and 2px or more is for focus, selection and blockquote or callout bars. |
| Shadows | `--shadow-subtle`, `--shadow-medium` | Only a layer that floats above the page has one: palette, dialog, sheet, dropdown, popover, toast, hover card. Buttons, cards, rows, inputs and hover states have none. A focus or status ring (`0 0 0 Npx colour`) is not a shadow. Composed from `--shadow-geo-*` + `--shadow-alpha-*`, see "Shadows" below — this split is load-bearing. |
| Blur | `--blur-scrim-sm`, `--blur-scrim`, `--blur-panel`, `--blur-card`, `--blur-glass` | **`none` below 1024px.** Never write a literal `blur()` in a live file. |
| Touch | `--touch-min` (44px), `--touch-nav` (48px), `--text-input-min` | |
| Safe areas | `--safe-t/r/b/l` | `env(safe-area-inset-*)`; `0px` off-device. |
| Keyboard | `--kb-height` | Published by `services/viewport.js` from the VisualViewport API. |
| Header controls | `--header-control-height`, `--header-control-radius`, `--header-gap` | The one geometry every header control reads — `.cmd-pill`, `.view-seg` and its tabs, `.header-btn`. 44px on phone/tablet, 40px from 1024px up. `header-tokens.test.js` fails on a hard-coded height in the header. A control is outlined or filled, not both: toolbar and header buttons are plain at rest (transparent, no visible border) and show `--surface-glass-hover` on hover. |
| Layering | `--z-nav`, `--z-rail`, `--z-sheet`, `--z-overlay`, `--z-prompt`, `--z-toast` | Guarded by `z-order-guard.test.js`; raw z-index values are a test failure. |
| Type | `--font-ui`, `--font-display`, `--font-reading`, `--font-mono`, `--text-2xs`…`--text-3xl`, `--line-height-*`, `--tracking-label`, `--tracking-ui` | The UI is Neue Haas Grotesk Display Pro 55 Roman, one licensed cut served from `public/fonts/` and declared in `tokens.css`, with Arial as fallback; reading text and headings are Georgia. Only weights 400 and 700 exist (the UI face has no bold, the browser synthesises it): chrome is 400, headings are 400 (`main.css` resets them), 700 is content emphasis only. Chrome inherits `--font-ui` from `body`; `--font-display` is for content headings, the conversation title and the wordmark; `--font-reading` is only the editor body and `.conv-turn-body`. `body` carries `--tracking-ui` because the display cut is tight at UI sizes; the reading and display rules reset it to `normal`. `type-tokens.test.js` fails on a literal font family, a weight other than 400/700, a literal size, line height or tracking. `--text-2xs` (11px) is the floor for any text; `em`/`%` sizes follow their parent. One role, one size across every panel: row title `--text-ui`, row meta and form label `--text-xs`, section label `--text-xs` uppercase with `--tracking-label`, panel title `--text-lg` with `--line-height-tight`, text action inside a panel body `--text-ui`; a small button inside a row stays `--text-xs`. `type-roles.test.js` names the selectors of each role. |
| Spacing / radius / motion | `--space-*`, `--radius-sm`, `--radius-md`, `--radius-lg`, `--radius-pill`, `--transition-*` | Three radius steps (4, 8, 12px) and a pill. A radius is a step, `--header-control-radius`, `0` or `50%`, never a pixel value. |

### Shadows

`--shadow-subtle` and `--shadow-medium` are assembled from a *geometry* token
and an *alpha* token rather than written out per theme. That is not tidiness:
the desktop restore is one `@media (min-width: 1024px) { :root { … } }` rule,
and both dark-theme blocks (`:root[data-theme="dark"]`,
`:root:not([data-theme="light"])`) out-specify a bare `:root` — (0,2,0) against
(0,1,0). A restore that set the composed values directly would be silently
ignored in dark mode, leaving dark desktop on the phone's tighter shadow.

So: **theme blocks set alpha only, the viewport rule sets geometry only.** They
never compete. `phone-compositing.test.js` fails if a shadow declaration
reappears in a theme block.

---

## Responsive strategy — mobile-first

Base styles are **phone**. Larger classes are added with `min-width`. A
`max-width` query in a live stylesheet is a test failure
(`viewport-contract.test.js`), because mixing the two produced an overlap band
where "phone" and "tablet" rules both applied.

```css
/* base = phone */
@media (min-width: 640px)  { /* tablet  */ }
@media (min-width: 1024px) { /* desktop */ }
```

Only those two breakpoints are permitted, and they must match
`services/viewport.js`:

```js
export const BREAKPOINTS = { tablet: 640, desktop: 1024 };
// deviceClassFor(width) → "phone" | "tablet" | "desktop"
```

`viewport.js` is the single source of truth for device class in JS; the CSS
breakpoints are asserted to agree with it. What differs by class:

| | Phone (<640) | Tablet (640–1023) | Desktop (≥1024) |
|---|---|---|---|
| Kontext | full-screen view | sliding rail (transform) | static 380px rail (flex-basis) |
| Navigation | bottom nav | bottom nav | header only |
| Icons | 20px | 20px | 16px |
| Blur | none | none | full |
| Editor | no katex, no lowlight, no table resize | full | full |
| Header controls | in bottom nav / ⋯ sheet | all 44px | all 40px |

### Workspaces and panels

Two kinds of surface, and the difference decides where your code goes.

A **workspace** is a *place*: Write, Graph, Timeline, Canvas, and later PDF,
Audio, Kanban, Diff. You can *be* there. A **panel** is an *instrument* that
lies over a place: Kontext today, later Inspector or Metadata. You cannot be in
it; you use it while you are somewhere. When you are unsure which you are
building, ask whether a user can *be* there. Panels are driven by
`data-panel-open` on `.app-container` and never replace the workspace under
them — from 640px up Kontext is a rail *beside* it.

The bar under the app header is one shared thing, `.workspace-bar` with
`-title` and `-sub` in `main.css`: one height, edges that match `.app-header`,
plain buttons. A workspace renders it and adds no geometry of its own
(`workspace-bar.test.js`).

Both lists live in **`src/workspaces/registry.js`** as pure data:
`{ id, label, icon, load? }`, where `icon` is the name of a sprite icon in
`assets/icons.js`, not a glyph. The header tabs, the bottom nav, the palette and
the bar title of Graph, Timeline and Canvas all render it with `icon()`;
`registry.test.js` fails on a name the sprite does not have. Descriptors carry
identity only. The moment one
grows a behaviour field the shell has to learn what that field means, and the
coupling the registry exists to remove is back. `registry.test.js` fails on it.

`.editor-area` holds two siblings: **`#workspace-host`** and
`#context-panel-container`. Every workspace mounts into the host, and the
visible one carries **`.is-active`** — two rules in `shell.css`, no ids:

```css
#workspace-host > .workspace            { display: none; }
#workspace-host > .workspace.is-active  { display: flex; height: 100%; }
```

`#workspace-host` is `position: relative` because Graph and Timeline position
their roots `absolute; inset: 0`; without a containing block they would resolve
against the viewport, i.e. go full-screen again.

**The contract is exactly three methods**, and a class that implements them is
a workspace:

| Method | Meaning |
|---|---|
| `mount(host)` | Build DOM once and append it to `host`. Called at most once. |
| `show(noteId)` | Add `is-active` to the root **synchronously, before any `await`**. `noteId` is the note currently being edited, or null. |
| `hide()` | Remove `is-active`; release listeners. **Never destroy DOM or state.** |

The shell hands the *same* `noteId` to every workspace and each decides what it
means — Graph centres its ego graph on it, the editor and the timeline ignore
it. That is the pattern throughout: hand everyone the same thing rather than
branch on which one this is. **State lives on the instance** (`this.state`:
graph camera and selection, timeline zoom, brush and filters), which is what
makes `hide()` cheap and a return trip lossless.

Staleness is **two events**, not a shell call: `agentic:note-current` and
`agentic:note-saved`, dispatched by `main-focus.js`'s `_signal()`. Each
workspace subscribes to them itself and re-arms its own `_stale` flag — a
failed load re-arms it too, so the next visit retries instead of showing an
empty chart. Nothing in the shell knows who is listening, which is what keeps
the registry data.

**Adding a workspace is a descriptor plus a class.** No edit to `app-shell.js`,
`shell.css`, `_setView`, `index.html` or `_buildCommands`: the tabs, the bottom
nav and the palette's Navigation group all render from `WORKSPACES`, and
visibility is the `is-active` class. `workspace-contract.test.js` is that claim
written down — it fails if the shell compares a workspace id against a literal,
or if `hide()` tears anything down.

Graph and Timeline used to be `position: fixed; inset: 0;
z-index: var(--z-overlay)` roots appended to `document.body`, which covered the
header's tabs and the phone bottom nav — so each needed its own ✕ to get back,
and the tabs could not switch *between* them. Docking them removes both the
close buttons and the `--z-overlay` layer: a workspace is left by picking
another tab. `overlay-policy.test.js` keeps `position: fixed` reserved for
dialogs, anchored transients and notifications so none of them can drift back.
Consequences worth knowing:

- The pane's width changes without the window resizing (collapsing the Kontext
  rail). `TimelineView` watches for that with a `ResizeObserver` because its
  chart scales are built from `clientWidth`; `GraphView` does not re-seed its
  simulation, same as it never did on a window resize.
- Neither root carries `--safe-t` any more. The app header owns the top inset;
  `--safe-r`/`--safe-l` stay, the pane is still full-bleed horizontally.
- `TimelineView.onClose` survives for the Escape shortcut only.
- The shell itself never scrolls — `.app-container` is `100dvh; overflow:
  hidden` and only the active workspace scrolls inside its own pane
  (`shell-scroll.test.js`).
- `data-view-active` on `.app-container` is a **write-only debug/test hook**.
  `_setView` writes the active id there; no CSS rule and no JS branch reads it
  back. It stays because it is the one place the current workspace is legible
  from DevTools or an end-to-end driver, and it costs one generic line that
  never grows when a workspace is added. `view-pane-contract.test.js` fails if
  a stylesheet starts selecting on it.

### Canvas boards, and the decision that is deliberately still open

Canvas persists in two places, and they answer different questions.
`canvas-store.js` holds the **working** board in localStorage — where the plane
is right now, restored on reload, no server involved. `canvas-conversation.js`
saves a board as a **conversation**: `session_id = "canvas_<uuid>"`, the name in
`title`, and the arrangement in `conversations.meta`. No new table, no
migration; a saved board therefore shows up in `/api/conversations` as a
first-class thing rather than hiding in a private store.

**Copy vs. membership is NOT decided.** Two readings are live: a card either
*references* the user's note (edit it anywhere, it changes everywhere) or owns
an independent *snapshot* of it. The whole subsystem is arranged so picking one
later is a small change, and the rule is:

> A card crosses the wire as **`{ message_id, x, y, z }`** and nothing else.

Send note *content* with a card and the question is answered by accident —
copies exist, and undoing that means a migration. The decision itself lives in
**`api/apps/canvas_membership.py`** (`ReferenceMembership`, and `CopyMembership`
sketched but disabled); every stored board records which rule wrote it, so the
two can coexist. The frontend never assumes: it reads `membership` off the
response and stores it. `d3`-side, nothing knows about this at all.

One constraint is worth knowing because it looks like a free choice and is not:
`messages.conversation_id` is a single scalar column with no link table, so a
message belongs to exactly one conversation. Copy semantics are what the schema
expresses natively; reference semantics *cannot* be expressed by that FK —
re-pointing it would pull the note out of its own conversation — which is why
reference membership lives beside it, in `meta`. That asymmetry is the reason
the seam exists, and it is documented at length in the Python module.

#### Connections

A connection means "these two notes are related **in this thinking context**".
It is a Canvas-local interpretation and **never** a knowledge-graph edge:
connections are stored inside the board's own `meta.canvas` document, so
deleting a board deletes its interpretations and touches neither the notes nor
`kb_edge`. `api/apps/canvas_connections.py` owns that boundary. The backend can
promote a connection to a knowledge-base statement
(`POST /api/canvas/{canvas_id}/connections/{connection_id}/promote`), but no
frontend action calls it yet. A test asserts that a saved-then-deleted board
writes nothing to `kb_edge`.

**The model is a multigraph.** A connection's identity is its `id`; nothing on
either side dedupes by `{source, target}`, because the same two notes may
legitimately carry `supports` *and* `contrasts`, or two differently labelled
readings. The one duplicate check in the system is `effectivelyIdentical` in
`canvas-connections.js`, and it is *interaction* policy: a plain re-drag
between an already-plainly-connected pair selects the existing edge instead of
stacking an invisible copy, while a typed or labelled edge never blocks a new
one.

Endpoints are `message_id`s, which works because the board already enforces one
card per note (`state.cards` is keyed by note id, `_available()` filters, and
`_addNote` no-ops on a repeat). Duplicate cards or copy membership would need a
migration to a synthetic card id — recorded in
`api/apps/canvas_connections.py`, not left to be discovered.

Rendering is an SVG layer that is the **first child of `.cv-world`**: it
inherits the camera transform, so a pan or a zoom moves cards and edges
together with no recomputation, and cards paint over it by document order
rather than by a z-index. Strokes use `vector-effect: non-scaling-stroke`, so
the 1.5px line survives `k = 0.25` and the 18px hitbox stays a constant device
width. Parallel edges bow apart by an offset derived at render time from the
stored set alone — a lone edge is exactly straight, and richer routing later
needs no migration.

Gesture ownership, stated once: **the plane owns every press that is not on a
card; a card owns its own presses and decides drag-or-connect at the single
entry point in `_onCardPointerDown`; an edge only ever interprets a press that
turned out to be a tap.** Edges are deliberately *not* excluded from
`zoom.filter()` — pressing a line and dragging still pans, which is what keeps
panning alive on a board where lines cross most of the empty space. There is no
`stopPropagation()` anywhere in the connection code.

Dragging a connector into empty space paints a **ghost card**: no note exists
until the user types a title, because `POST /api/messages` collapses
byte-identical content within a conversation and returns the existing
`message_id` — a placeholder-first flow would give two ghosts one card and a
self-edge.

### Work composition: Binder, Work Inspector, and the Canvas handshake

A **Work** is a versioned, Note-referencing outline — the foundation for
writing a project (essay, book, film) out of existing Notes, backed by
`/api/works` (`api/routes/works.py`, `api/apps/work_composition.py`). It is
a *composition* on top of Notes, not a fourth workspace: Sessions, Notes and
Works stay separate identities, and a Work node references a Note by ID —
it never owns, copies or reparents it. **Composite** (assembling multiple
Works) and **Compile** (Markdown export) are separate, not-yet-started
plans; nothing below implements either.

**Getting there is deliberately lazy.** Choosing the "Work" command (palette
or the Write workspace) is the only path in — `main-focus.js`'s
`_chooseAndOpenWork()` is the sole caller of
`import("./components/work-binder.js")`,
`import("./components/work-inspector.js")`,
`import("./services/work-store.js")` and
`import("./services/work-client.js")`. `doc-truth.test.js`'s
`"keeps Writer JavaScript behind the explicit Work command"` check fails on
a static import of any of the four from `main-focus.js`, which is what keeps
them off the boot path and out of the 700 KiB budget (see "Bundle
discipline").

**Binder** (`work-binder.js`) is Write-workspace navigation, not a
workspace of its own: it is prepended as `<aside class="work-binder">`
*inside* `#ws-editor`, beside the editor, not a `#workspace-host` entry and
not a second right panel. It renders the current Work's outline as a
semantic tree (`role="tree"`/`role="treeitem"`/`aria-level`/`aria-expanded`)
with monochrome icons from `assets/icons.js`. It is an outline for reviewing
and sorting a long Work, so a row is **one line**: 32px from 1024px,
`--touch-min` below, no resting background or card, the accent tint on the
selected row only. A node with children, or without a note, is a section
header (muted, uppercase, caret, count of everything below it) and collapses;
the collapsed set is a `Set` of node ids on the instance, not persisted, and
`aria-expanded` follows it. **Actions exist only on the selected row**, as icon
buttons: "In Abschnitt verschieben" (a sheet listing Oberste Ebene and every
container except the node's parent and own branch), "Auf Canvas zeigen" (a node
with a live Note only) and "Aus Werk entfernen". There are no move, indent or
outdent buttons.

Every structural move, whether a pointer drop, a key or the section sheet,
goes through the one pure `moveWorkNode(draft, nodeId, operation,
targetNodeId)` (`up`, `down`, `indent`, `outdent`, `before`, `into`) and
exactly one `store.mutate` call, never a direct fetch, so removing a node from
the Binder updates only the Work store and **never** calls `/api/messages/*`.
The row is the focus target with a roving tabindex, and the keys are the
WAI-ARIA tree keys: Up/Down/Home/End move the selection through visible rows,
Right opens a container or enters it, Left closes it or climbs to the parent,
Enter opens the Note as a click does, Delete and Backspace remove (the trash
button's path; a section with entries asks first), Alt+Up/Down move among
siblings, Alt+Left/Right outdent and indent, M opens the section sheet. Tab is
left to the browser: a key people use to move around must not save a structural
change. While one move or removal is being saved, further ones are ignored,
because the store shows a change only once the server answers. Arrowing selects
without opening a Note. The shell of the Binder is built once and only rows whose markup
changed are re-parsed, so focus and scroll survive the store's re-render. At
1024px and up a one-line footer lists the keys.

`commonTitleSuffix` is display only: a trailing ` - X`, ` – X`, ` — X` or
` | X` that ends more than half of three or more siblings is hidden in their
rows (browser-saved Notes all end in the site name). The full title stays in the
row's `title`/`aria-label` and in the stored `titleOverride`. Selecting a Binder
node routes through `loadNote` to open it in the editor and switches the right
rail to Work Inspector. The Binder's three explicit actions create a new Note
for this Work, insert the Note already open in the editor, or create a
container section. A newly created Note is attached exactly once after its
first successful save; leaving it before that save cancels the pending
attachment. Opening a replacement Work is transactional from the UI's
perspective: if loading the replacement fails, the current Work and its Binder
remain open.

**Work Inspector** (`work-inspector.js`) is the right rail's second
instrument, mounted beside — not replacing — `context-panel.js` inside the
existing `#context-panel-container`. `main-focus.js` owns
`setRightInstrument("context" | "work-node" | "work-overview")`; exactly one
instrument is visible at a time (the other carries `hidden`), so a Work Note
gets visible tabs to switch deliberately between Kontext and Work metadata
rather than both stacking. It edits `titleOverride`, `synopsis`,
`nodeStatus`, `kind`, `targetWords` and `includeInCompile` through one
`store.mutate` call per save.

**Deleting a Note that a Work references** is a second confirmation, not a
silent block: `DELETE /api/messages/{id}` returns 409
`{"detail": {"code": "note_referenced_by_work", "references": [...]}}` with
the referencing Works' titles; `main-focus.js`'s `deleteCurrentNote` shows
them in a confirm sheet and retries only with `?force=true` on explicit
confirmation. Cancelling leaves both the Note and every Work untouched. A
forced delete leaves the Work node in place as a dangling reference — the
next load of that Work marks the node `noteMissing: true` rather than
erroring or silently dropping it.

**Canvas's link to Work runs through Notes, not through the board itself.**
A Canvas board may carry an optional board-level `workId` (mapped from the
wire's `work_id`; see `api/routes/CLAUDE.md` → "Canvas Routes") — a plumbed,
tested seam with no UI action that currently sets it. Binder's "Auf Canvas
zeigen" switches to the Canvas workspace and calls its public
`showNote(noteId)`; a Canvas card's "Zum Werk hinzufügen" calls the
`onAddNoteToWork(noteId, title)` callback the shell injects, which delegates to
the Binder's `addNote` (and warns when no Work is open). The button is visible
only on a hovered card, a card with focus inside, or the selected card
(`.is-current`, the note open in the editor or the one "Auf Canvas zeigen"
focused). It is hidden by opacity, not `display: none`, so it stays in the tab
order and the card keeps its height (the edges are drawn to it). On a device
without hover it is always visible: a tap on a card opens the note and leaves
Canvas, so a button that needed a selected card first would cost a round trip. It adds that Note as a node inside the open Work,
the only mutation a Canvas gesture is allowed to make, and it never touches
the board's own `workId`. Grep `frontend/src` for `workId` to confirm: every
writer of that field is a `normalizeWorkId(...)` round-trip of a value
already read back from the server or localStorage, never a fresh
assignment. Neither direction is implicit: dragging a card, opening a
board, or a `CanvasView` hydration never dispatches a Work mutation on its
own, and moving a card on Canvas never reorders the Binder (nor the
reverse) — the two projections stay independent, matching the pattern for
copy-vs-reference membership above.

### Session identity

Notes are grouped into a **session**, stored under `localStorage.agentic_session_id`.
Two formats, and the difference is meaningful:

| Form | When | Meaning |
|---|---|---|
| `focus_YYYY-MM-DD` | the default, minted on first write of the day | "today's notes" |
| `focus_<epoch-ms>` | the "Neue Session" button | "a second thread, started deliberately" |

**All of this lives in `utils/session-id.js` and nowhere else.** It was extracted
on 2026-08-11 because the rule had been duplicated: `main-focus.js` created a
missing id in the daily form while `focus-writer.js` created it as a timestamp,
both writing the same key. On a browser with no stored id, whichever save path
fired first decided how that day's notes were grouped — a silent split that only
shows up later, when a day's notes are not where you expect them.

A session is *not* the same thing as a conversation id on the wire: a saved
Canvas board is its own conversation (`canvas_<uuid>`) and never uses this key.

### Phone-conditional editor

Tiptap fixes an Editor's extension list at construction, so anything
viewport-dependent is decided once, before `new Editor()`, in
`editor-phone-config.js`. A tablet rotated to phone width mid-session keeps
what it booted with. Two features are dropped on phone — katex and lowlight —
because each costs more than a phone keyboard is likely to use. Consequences,
recorded in the QA report: `$…$` stays literal and code blocks are
uncoloured on phone. Both still save correctly.

The third decision is `#bubbleMenu`: docked format bar on phone
(`.format-bar`), floating Tiptap popover above it. "Keeps what it booted with"
is visible here — a phone-width boot that is then widened still carries
`.format-bar`, and the bar used to stay pinned across the bottom of the desktop
window for the rest of the session. `focus-writer.css` therefore hides
`.bubble-menu.format-bar` from 640px up: CSS is the only signal that tracks the
*current* width. Such a session has no bubble menu at all until it reloads,
because the extension was never registered for it — accepted, and preferable to
an undismissable bar over the editor.

---

## Icons

Icons are inline SVG from **`src/assets/icons.js`**, not a webfont. The Font
Awesome CDN stylesheet was removed in Plan 3 Task 3: it was render-blocking,
unreachable on a Tailscale network with no internet route, and unfetchable from
a precached offline shell.

```js
import { icon } from "../assets/icons.js";
el.innerHTML = `<button aria-label="Löschen">${icon("trash")}</button>`;
```

- Decorative by default (`aria-hidden`). Pass `label` only when the icon *is*
  the control's accessible name — most buttons here already carry `aria-label`,
  and labelling both announces twice.
- `size` is the **height**; width follows the glyph's aspect ratio. Passing
  `size` explicitly also pins it against the desktop 16px rule.
- Writing `<i class="fa-solid fa-…">` now renders **nothing**, and
  `icons.test.js` fails on it.
- To add an icon: add the name to `scripts/icon-names.txt`, then
  `npm i --no-save @fortawesome/fontawesome-free@6.5.1 && node scripts/gen-icons.mjs && npm uninstall @fortawesome/fontawesome-free`.

---

## PWA

Installable, with a precached shell. Configured in `vite.config.js` via
`vite-plugin-pwa` (generateSW), registered by `src/utils/sw-register.js`.

- **Updates are prompted, never silent** (`registerType: "prompt"`). The toast
  is the *only* path to activating a new version, which is why it uses
  `toast.action()` — `toast.info()` takes a number, not an options object, and
  would silently drop the button.
- **`navigateFallback` is not what makes the shell work offline.** Workbox
  matches routes in registration order and precaching comes first, so `/`
  resolves to the precached `index.html`. The fallback catches only a path the
  app does not have.
- API GETs are `NetworkFirst` with a 3s timeout; writes are never cached.
- PWA icons live in **`public/`**. Vite does not rewrite paths inside a
  `.webmanifest`, so an icon at the project root is copied nowhere and resolves
  to `index.html` at runtime. `pwa-manifest.test.js` asserts against `dist`.

---

## Bundle discipline

The initial JS payload is capped at **700 KB uncompressed** (spec §12),
measured as the entry chunk **plus its transitive static imports** — not the
entry chunk alone, which `manualChunks` can satisfy by moving bytes into
siblings that are still modulepreloaded. Current: 697.36 KiB.

`bundle-budget.test.js` enforces it, cross-checks the walk against
`index.html`'s modulepreloads, and asserts the boot path is exactly
`main` + `vendor-tiptap`. Anything else on it is a deliberate decision, not an
accident. Surfaces that must stay behind `import()`: graph, timeline, canvas,
drawing, file upload, lookup card, katex, lowlight, marked, mermaid, and the four
Writer modules (`work-binder.js`, `work-inspector.js`, `work-client.js`,
`work-store.js`) — see "Work composition" above.

---

## Testing

`npm test` runs vitest (jsdom). **The suite is not optional** — a large part of
it guards properties that nothing else can see.

```bash
npm test                                 # everything
npm test src/styles/bundle-budget.test.js
npm run build && npm test                # dist-reading tests need a build first
```

Several suites read `dist/`, so run `npm run build` first or they fail with
"dist missing".

### Guard tests, and why deleting one is a mistake

These assert things that are invisible in the UI and produce no error when
broken. Each exists because the property it protects had already silently
regressed:

| Guard | Protects |
|---|---|
| `bundle-budget.test.js` | The real boot payload. Its predecessor read 434.91 KiB and passed while a cold load pulled 1,046.80 KiB. |
| `external-origins.test.js` | No external origin in the built output. Three render-blocking CDN references lived here for months. |
| `type-tokens.test.js` | Every font family, weight, size, line height and letter spacing in a linked sheet or live JS comes from `tokens.css`. Before it: ten font stacks, 36 literal sizes, 50 weights. |
| `type-roles.test.js` | That one role has one value in every panel: the same row title, row meta, section label, panel title and panel action selectors in Kontext, Inspector, Gespräche, Timeline and Canvas set the same token. Before it: a row title was 13px, 15px or 16px depending on the panel, and a text action in Kontext was as large as the panel title above it. |
| `surface-tokens.test.js` | Every shadow, radius, line and colour in a linked sheet or live JS comes from `tokens.css`, and a shadow means the layer floats. Before it: 35 shadow declarations of 14 values, 121 literal radii, the same status colours written thirty times. It also pins the Canvas card to the middle radius and the subtle resting line, with an accent line only on a state class. |
| `workspace-bar.test.js` | That Graph, Timeline, Canvas and the Writer render the one `.workspace-bar` from `main.css`, and that no workspace declares its own height, padding or bottom line on a head or toolbar. A bar button's text label is hidden below 640px and adds no height, so a labelled button is as tall as the icon-only ones. |
| `touch-contract.test.js` | 44px targets and hover parity, across stylesheets *and* JS-injected CSS. |
| `viewport-contract.test.js` | Mobile-first only, on the two sanctioned breakpoints, in every `<link>`ed sheet. |
| `phone-compositing.test.js` | No literal `blur()`, no layout-property transitions, no shadow geometry in theme blocks. |
| `z-order-guard.test.js` | Tokenised layering; raw z-index values. |
| `main-css-liveness.test.js` | A reachability sanity check plus a dead-selector scan of `main.css`. **It does not verify the `<link>` set** — see the trap below; that gap is real and currently unguarded. |
| `shell-css-classes.test.js` | That the class names `shell.css` selects on are the ones the shell actually renders. |
| `shell-desktop-rail-flex.test.js` | That the desktop Kontext rail stays a `flex-basis` rail rather than drifting back to a transform. |
| `workspace-revalidation.test.js` | That a failed load re-arms `_stale`, so the next visit retries instead of showing an empty chart. |
| `view-pane-contract.test.js` | That Graph/Timeline/**Canvas** stay panes inside `#workspace-host` (no `document.body`, no `position: fixed`, no close button, no per-id CSS rule), and that the phone format bar is hidden ≥640px. Canvas is checked separately because it builds `this.root`, not `this.overlay`. |
| `workspace-contract.test.js` | That the shell branches on no workspace id, and that `hide()` destroys nothing. The architecture claim itself. |
| `overlay-policy.test.js` | That `position: fixed` stays reserved for dialogs, anchored transients and notifications. |
| `shell-scroll.test.js` | That the shell chrome never scrolls. |
| `header-tokens.test.js` | That header controls derive their geometry from the three tokens. |
| `workspace-state.test.js` | That `show()` reveals before it awaits, and that user state lives on the instance. |
| `registry.test.js` | That registry descriptors carry identity only. |
| `doc-truth.test.js` | That this file's module table matches reachability. |
| `icons.test.js` | Every `icon("…")` name resolves; no `fa-` class returns. |
| `pwa-manifest.test.js` | Manifest correctness, against `dist`. |
| `sw-register.test.js` | That the update prompt exists and its button works. |

If one of these looks pointless, read its header comment before deleting it —
each records the specific failure it was written for.

---

## Development

```bash
docker-compose up -d          # full stack
npm run dev                   # vite dev server, :5173
npm run build                 # production build + service worker
npm run preview               # serve dist, :4173
npm test
```

No service worker runs in dev (`sw-register.js` returns early outside PROD):
precaching in front of an unbundled module graph that changes on every save is
worse than useless.

### Debugging

```js
window.app            // FocusWriterApp
window.focusWriter    // the editor
window.contextPanel   // Kontext
window.appShell       // shell
window.commandPalette

// One handle per mounted workspace, named `${id}Workspace` — so a workspace
// that has never been visited simply is not there yet. A debug handle only;
// state lives on the instance, not here.
window.editorWorkspace, window.graphWorkspace, window.timelineWorkspace, window.canvasWorkspace
```

Which workspace is current also reads off the DOM:
`document.querySelector(".app-container").dataset.viewActive`. That attribute
exists for exactly this and is deliberately never read by the app itself.

Session id is `localStorage.agentic_session_id`; theme is
`localStorage.agentic_theme`; the Kontext rail's collapsed state is
`localStorage.ctx_rail_collapsed`; the Canvas working board is
`localStorage.agentic_canvas_layout`.

### Common traps

- **A component's CSS must be `<link>`ed from `index.html`.** An `@import`
  chain that never terminates in a sheet reachable from an `index.html`
  `<link>` never reaches the browser. Symptom: correct DOM, no styling, "the
  button does nothing". Ten sheets are linked today; nothing enforces that, so
  check by eye when adding one (`main-css-liveness.test.js` does *not* cover it,
  despite what this file used to imply).
- **Canvas is the one exception, on purpose.** `canvas-view.js` injects its own
  `<style>` element instead of shipping a linked sheet, because Canvas is
  lazily `import()`ed and a linked sheet would put its CSS on the boot path for
  everyone who never opens it. If you add a workspace behind `import()`, follow
  Canvas; if you add anything on the boot path, follow the `<link>` rule.
  `touch-contract.test.js` reads JS-injected CSS as well as stylesheets, so the
  touch guarantees still apply to it.
- **`.context-panel` is not what collapses.** `applyRailState()` toggles
  `collapsed` on `#context-panel-container`; the inner panel is unaffected.
- **Don't add a blur or a raw z-index.** Use `--blur-*` and `--z-*`.
- **Don't animate width/height/max-height/top/left.** Use transform.
- **Don't branch on a workspace id in the shell.** Passing one as a value is
  navigation; comparing it against a literal is a place the next workspace has
  to be remembered. `workspace-contract.test.js` fails on it.
- **Don't reach for `position: fixed` for a view.** It is for dialogs, anchored
  transients and notifications. A view goes inside `#workspace-host`.

---

## Backend integration

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/messages` | Create note (returns `message_id`) |
| `PUT` | `/api/messages/{id}` | Update note (not PATCH) |
| `DELETE` | `/api/messages/{id}` | Delete note |
| `GET` | `/api/messages/{id}` | Load note |
| `GET` | `/api/messages/date-histogram`, `/api/messages/by-date` | Timeline |
| `PUT` | `/api/kb/{id}/manual-links` | Sync `#note/{uuid}` links to kb_edges |
| `GET` | `/api/kb/{id}/backlinks`, `/related`, `/ego-graph` | Kontext |
| `GET` | `/api/analytics/search?query=…&search_type=hybrid` | Search |
| `POST` | `/api/canvas` | Save the board as a new conversation |
| `GET` | `/api/canvas` | List saved boards |
| `GET` | `/api/canvas/{id}` | Reopen a board (ids + layout; card content is fetched per note) |
| `PUT` | `/api/canvas/{id}` | Replace a board's arrangement |
| `DELETE` | `/api/canvas/{id}` | Delete a board — never the notes on it |
| `POST` | `/api/media/upload` | File upload |
| `POST` | `/api/works` | Create a Work |
| `GET` | `/api/works` | List current Works |
| `GET` | `/api/works/{id}` | Load a Work (current revision + node tree) |
| `PUT` | `/api/works/{id}` | Full-document replace; requires `base_revision_id`, 409 on stale |
| `DELETE` | `/api/works/{id}` | Soft-delete a Work — never touches the Notes it references |
| `GET` | `/api/works/references/note/{note_id}` | Live Works referencing one Note (delete-confirmation warning) |

Valid `search_type`: `hybrid`, `quick`, `lexical`.

**There is no endpoint map.** Modules write their paths inline; the only shared
thing is the API *origin*, and it must be resolved the same way everywhere:
`localhost` → `http://localhost:8000`, anything else → same-origin (empty
string). Most modules inline that ternary; `file-upload-modal.js` gets it from
`resolveApiBase()` in `src/config/app-config.js`.

That file used to carry a constant `baseUrl: "http://localhost:8000"` plus a
map of endpoints nothing read — three of whose entries pointed at
`/api/analytics/stats`, which does not exist. The constant meant **file import
posted to localhost from every host**, so on the Pi the request left the device
and went nowhere with no error at the call site. If you add a module that needs
the base, use `resolveApiBase()`; `app-config.test.js` guards it.

---

## Dependencies

**Runtime:** Tiptap 2 (+ ProseMirror), `tiptap-markdown`, `marked` (lazy),
`d3` (lazy), `p5.brush` (lazy, standalone/WebGL2 build — no p5.js), `katex` (lazy, off-phone), `mermaid` (lazy, first diagram only; kept out of the PWA precache), `lowlight` +
`highlight.js` (lazy, off-phone), `dompurify`, `tus-js-client` (lazy,
`file-upload-modal.js`).

**Build:** `vite` 5, `vite-plugin-pwa`, `vitest` + `jsdom`.

`force-graph` was removed in Plan 3 Task 1 — it was a dependency nothing
imported. The graph is hand-rolled d3 SVG in `components/graph-view.js`.

---

## Related documents

- Spec: `docs/superpowers/specs/2026-07-30-mobile-first-kb-upgrade-design.md`
- Plans: `docs/superpowers/plans/2026-07-30-mobile-0{1,2,3}-*.md`
- QA report and known limitations:
  `docs/superpowers/qa/2026-07-30-mobile-qa-report.md`

## Browser history source preview

Opening a note with `meta.type = "browsing"` lazy-loads a source preview inside
the writer scroll area. The iframe is adjacent to Tiptap, not part of its saved
markdown. The original `meta.url`, visit timestamp and note content are untouched.
Annotations remain ordinary searchable note text. Clear, note changes and hide
unload the previous frame.

Only absolute HTTP(S) URLs without credentials are framed. `localhost` and its
subdomains, 127/8, IPv6 loopback, IPv4-mapped loopback and unspecified addresses
are rejected before assigning `src`. Public and Tailnet URLs are allowed;
source-side frame restrictions, cookies and mixed-content rules still apply.
Blocked sources retain an explicit original link. Street View gets a derived
Google share/embed URL carrying the original panorama ID and camera parameters.
Other sources use the original URL. The embed format is a best-effort adapter;
the original remains available if Google changes it.

There is no proxy, credential injection, vault or persisted browser session.
The iframe stays sandboxed and cannot navigate the parent window.

Search and recent-note palette entries expose source provenance and the actual visit
via the optional `source` response field. Own annotation text comes from the full
note, even when the original URL exceeds the ordinary search preview length.
“Gedanken notieren” unloads the source frame and focuses a paragraph at the end of
the same Tiptap document; it never creates a second editor or replaces the source.

The Deep Analysis status response includes `eligible`; false hides the action
for a browser source. Older responses without this field keep existing behavior.
