# CLAUDE.md — Frontend (Nuul)

## What this is in one paragraph

A **mobile-first, writing-centred knowledge base**: Vite + vanilla JavaScript,
no framework. `index.html` boots exactly one entry point, **`src/main-focus.js`**,
which builds a Tiptap editor (`components/focus-writer.js`), a Kontext rail
(`components/context-panel.js`) and an app shell with a bottom nav
(`components/app-shell.js`). Graph, timeline, drawing, file import and the
lookup card are reached through `import()` and are not on the boot path. Styling
is plain CSS files `<link>`ed from `index.html`, driven by tokens in
`styles/tokens.css`. There is no router, no state container and no build-time
framework — the shell swaps views by class and `data-view-active`.

**Nearly all of `src/` is live.** 39 modules are live; 2 more are unreachable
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
| `src/components/code-runner.js` | Sandboxed JS (Web Worker) and Python (Pyodide) execution for code blocks. |
| `src/components/toolbar-actions.js` | The single source of truth for toolbar/overflow actions, shared by the desktop toolbar and the phone format bar. |
| `src/components/note-link-autocomplete.js` | The `[[` wikilink dropdown. |
| `src/components/tiptap-video-extension.js` | Video embeds. |
| `src/components/tiptap-audio-extension.js` | Audio embeds. |
| `src/components/tiptap-pdf-extension.js` | PDF embeds. |
| `src/components/tiptap-iframe-extension.js` | iframe embeds. |

**Shell and panels**

| Module | Role |
|---|---|
| `src/components/app-shell.js` | Header, command pill, view segmented control, bottom nav, save state. |
| `src/components/context-panel.js` | Kontext: related notes, search hits, ego-graph, backlinks, Vorschläge. The rail on desktop, a full-screen view on phone. |
| `src/components/sheet.js` | The bottom-sheet primitive every phone menu and confirm uses. |
| `src/components/command-palette.js` | ⌘K / Ctrl+K search and commands. Full-screen on phone. |
| `src/components/conversation-toc.js` | Table of contents for the conversation modal. |
| `src/components/lookup-card.js` | Inline note preview card (lazy). |
| `src/components/node-hover-card.js` | Graph node preview (lazy, via graph-view). |

**Views (all lazy)**

| Module | Role |
|---|---|
| `src/components/graph-view.js` | d3 SVG force graph — pinch/pan/tap on touch, node sheet, collapsed HUD. Mounts into `#view-container` (see "The view pane"). |
| `src/components/timeline-view.js` | d3 histogram + brush, windowed note list, row action sheet. Mounts into `#view-container` (see "The view pane"). |
| `src/components/drawing-modal.js` | Paper.js freehand drawing. |
| `src/components/file-upload-modal.js` | File import. |
| `src/components/graph-semantics.js` | Edge/type labelling shared by graph and panels. |
| `src/components/cluster-colors.js` | Cluster colour assignment. |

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
| `src/utils/sw-register.js` | Service worker registration and the update prompt. |
| `src/assets/icons.js` | `icon(name, opts)` — the local SVG sprite. |
| `src/assets/icon-paths.js` | Generated path data. Do not edit; see `scripts/gen-icons.mjs`. |
| `src/config/app-config.js` | API endpoint map. |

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
| Colour | `--primary-dark`, `--accent-blue`, `--text-primary`, `--panel-rgb`, `--surface-rgb` | Light by default; dark via `prefers-color-scheme` **and** `:root[data-theme="dark"]`. |
| Shadows | `--shadow-subtle`, `--shadow-medium` | Composed from `--shadow-geo-*` + `--shadow-alpha-*`. See "Shadows" below — this split is load-bearing. |
| Blur | `--blur-scrim-sm`, `--blur-scrim`, `--blur-panel`, `--blur-card`, `--blur-glass` | **`none` below 1024px.** Never write a literal `blur()` in a live file. |
| Touch | `--touch-min` (44px), `--touch-nav` (48px), `--text-input-min` | |
| Safe areas | `--safe-t/r/b/l` | `env(safe-area-inset-*)`; `0px` off-device. |
| Keyboard | `--kb-height` | Published by `services/viewport.js` from the VisualViewport API. |
| Layering | `--z-nav`, `--z-rail`, `--z-sheet`, `--z-overlay`, `--z-prompt`, `--z-toast` | Guarded by `z-order-guard.test.js`; raw z-index values are a test failure. |
| Spacing / type / radius / motion | `--space-*`, `--text-*`, `--radius-*`, `--transition-*` | |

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

### The view pane

`.editor-area` holds three siblings: `#focus-writer-container`,
`#view-container` and `#context-panel-container`. `#view-container` is where
**Graph and Timeline mount** — `shell.css` shows it for
`[data-view-active="graph"|"timeline"]` and hides the editor for the same two,
and both views position their root `absolute; inset: 0` inside it (hence its
`position: relative`).

They used to be `position: fixed; inset: 0; z-index: var(--z-overlay)` roots
appended to `document.body`, which covered the header's view tabs and the phone
bottom nav — so each needed its own ✕ to get back, and the tabs could not
switch *between* them. Docking them removes both the close buttons and the
`--z-overlay` layer: a view is left by picking another tab. Consequences worth
knowing:

- The pane's width changes without the window resizing (collapsing the Kontext
  rail). `TimelineView` watches for that with a `ResizeObserver` because its
  chart scales are built from `clientWidth`; `GraphView` does not re-seed its
  simulation, same as it never did on a window resize.
- Neither root carries `--safe-t` any more. The app header owns the top inset;
  `--safe-r`/`--safe-l` stay, the pane is still full-bleed horizontally.
- `TimelineView.onClose` survives for the Escape shortcut only.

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
siblings that are still modulepreloaded. Current: 681.11 KiB.

`bundle-budget.test.js` enforces it, cross-checks the walk against
`index.html`'s modulepreloads, and asserts the boot path is exactly
`main` + `vendor-tiptap`. Anything else on it is a deliberate decision, not an
accident. Surfaces that must stay behind `import()`: graph, timeline, drawing,
file upload, lookup card, katex, lowlight, marked.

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
| `touch-contract.test.js` | 44px targets and hover parity, across stylesheets *and* JS-injected CSS. |
| `viewport-contract.test.js` | Mobile-first only, on the two sanctioned breakpoints, in every `<link>`ed sheet. |
| `phone-compositing.test.js` | No literal `blur()`, no layout-property transitions, no shadow geometry in theme blocks. |
| `z-order-guard.test.js` | Tokenised layering; raw z-index values. |
| `main-css-liveness.test.js` | That the CSS a component needs is actually `<link>`ed. |
| `view-pane-contract.test.js` | That Graph/Timeline stay panes inside `#view-container` (no `document.body`, no `position: fixed`, no close button), and that the phone format bar is hidden ≥640px. |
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
```

Session id is `localStorage.agentic_session_id`; theme is
`localStorage.agentic_theme`; the Kontext rail's collapsed state is
`localStorage.ctx_rail_collapsed`.

### Common traps

- **A component's CSS must be `<link>`ed from `index.html`.** An `@import`
  chain that never terminates in a sheet reachable from an `index.html`
  `<link>` never reaches the browser. Symptom: correct DOM, no styling, "the
  button does nothing".
- **`.context-panel` is not what collapses.** `applyRailState()` toggles
  `collapsed` on `#context-panel-container`; the inner panel is unaffected.
- **Don't add a blur or a raw z-index.** Use `--blur-*` and `--z-*`.
- **Don't animate width/height/max-height/top/left.** Use transform.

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
| `POST` | `/api/media/upload` | File upload |

Valid `search_type`: `hybrid`, `quick`, `lexical`, `qdrant`. Endpoints are
mapped in `src/config/app-config.js`. The API base is chosen at runtime:
`localhost` → `http://localhost:8000`, otherwise same-origin.

---

## Dependencies

**Runtime:** Tiptap 2 (+ ProseMirror), `tiptap-markdown`, `marked` (lazy),
`d3` (lazy), `paper` (lazy), `katex` (lazy, off-phone), `lowlight` +
`highlight.js` (lazy, off-phone), `dompurify`.

**Build:** `vite` 5, `vite-plugin-pwa`, `vitest` + `jsdom`.

`force-graph` was removed in Plan 3 Task 1 — it was a dependency nothing
imported. The graph is hand-rolled d3 SVG in `components/graph-view.js`.

---

## Related documents

- Spec: `docs/superpowers/specs/2026-07-30-mobile-first-kb-upgrade-design.md`
- Plans: `docs/superpowers/plans/2026-07-30-mobile-0{1,2,3}-*.md`
- QA report and known limitations:
  `docs/superpowers/qa/2026-07-30-mobile-qa-report.md`
