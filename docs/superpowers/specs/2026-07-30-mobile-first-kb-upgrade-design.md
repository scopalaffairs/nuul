# Mobile-First Upgrade for the Knowledge Base — Design

**Date:** 2026-07-30
**Status:** Implemented (2026-07-30, merged `5f3e1a4`; plans mobile-01/02/03)
**Known limitations:** `docs/superpowers/qa/2026-07-30-mobile-qa-report.md` §7 — the
deliberate mobile trade-offs (no katex/lowlight on phone, shell-only offline) are
still accurate; the device matrix in §3 was never run.
**Scope:** `frontend/` only. No API changes.

---

## 1. Goal

Make the knowledge base an excellent phone experience without losing the speed or
information density of the desktop workflow. Phones (portrait first) and tablets become
first-class; desktop behavior is preserved.

The guiding rule where the two conflict: **optimize for usability, not for visual
similarity to desktop.**

---

## 2. Audit

Everything below was verified against the live code on 2026-07-30, not against the
`CLAUDE.md` docs (which describe modules that are no longer reachable).

### 2.1 What is actually live

Entry point is `index.html` → `src/main-focus.js`. A reachability walk from that entry
finds **25 of 63** JS modules under `frontend/src/`. The other 38 are unreachable and are
already tree-shaken out of the bundle.

Live surfaces:

| Surface | Module | Notes |
|---|---|---|
| Focus Writer | `components/focus-writer.js` (1553 L) | Tiptap; 20 toolbar buttons, 7 bubble-menu buttons |
| Kontext rail | `components/context-panel.js` (1428 L) | Sections: Tags, Backlinks, Vorschläge, Nachbarschaft, search results |
| Graph | `components/graph-view.js` | d3-force + SVG, full-screen overlay |
| Timeline | `components/timeline-view.js` | d3 chart + list, full-screen overlay |
| Command palette | `components/command-palette.js` | ⌘K; the app's only search UI |
| Modals | `file-upload-modal`, `drawing-modal`, `lookup-card`, `node-hover-card`, `note-link-autocomplete`, `toast` | |

Live CSS is only what `index.html` `<link>`s: `main.css`, `focus-writer.css`,
`context-panel.css`, `conversation-modal.css`, `tiptap-extensions.css`, `drawing-modal.css`,
`file-upload-modal.css`, `toast.css`. Ten components inject their own `<style>` at runtime.

**Three items in the original request do not exist in the live app** and are therefore out
of scope (see §10):

- **Settings** — `views/memory-settings-view.js` is unreachable. The only live setting is
  the theme switch in the top bar.
- **Memory browsing** — no live surface.
- **Authentication** — no `Authorization` header anywhere in the frontend, and no
  `HTTPBearer` / `OAuth2` / `get_current_user` / `APIKeyHeader` in `api/`. The app is
  unauthenticated, reached over Tailscale (`vite.config.js` `allowedHosts` includes
  `scopallab.taild07e2d.ts.net`).

### 2.2 The existing responsive layer is dead

`main.css`'s entire `RESPONSIVE DESIGN` section (lines ~1296–1410) targets
`.portal-container`, `.meta-rail`, `.conversation-panel`, `.search-panel`, `.status-grid`,
`.content-grid` — **zero** of which appear in any live module or in `index.html`. Of
`main.css`'s 1660 lines, only the `:root` token block and the two theme overrides are
load-bearing.

`styles/styles.css` is never loaded, so its `@import`s of `design-tokens.css` and
`markdown-styles.css` never apply (known gotcha; see the frontend CSS-link memory).

Net effect: **the app has no working mobile layer.** What exists is a scattering of
`@media (max-width: 768px)` blocks in `focus-writer.css`, `context-panel.css`,
`conversation-modal.css`, `tiptap-extensions.css`, `drawing-modal.css` and `toast.css`,
plus two inline blocks in `index.html` — and two more in `main.css` that target dead
selectors.

### 2.3 Layout breaks

| # | Finding | Location |
|---|---|---|
| L1 | Top bar puts 10 controls (brand, cmd pill, 3-view seg, 3-theme seg, save status, back, forward, Kontext toggle) in one flex row with no `flex-wrap` | `index.html:310-333` |
| L2 | The `@768` fix only stacks the header to a column, which then consumes ~40% of a phone viewport | `index.html:293-303` |
| L3 | `#context-panel-container` is a fixed `width: 380px`; at ≤900px it becomes a stacked `max-height: 45vh` block, leaving the editor half a phone screen | `index.html:263-290` |
| L4 | `height: 100vh` on `.app-container`; 5 further `100vh`/`vh` uses in live CSS. Causes the iOS URL-bar jump; no `dvh` anywhere | `index.html:46`, `main.css`, `conversation-modal.css` |
| L5 | **No `env(safe-area-inset-*)` and no `viewport-fit=cover` anywhere in the codebase** (0 occurrences) | `index.html:12` |
| L6 | Graph HUD: `.gv-stats` bottom-left and `.gv-legend` (max-width 280px, max-height 46vh) bottom-right collide below ~420px | `graph-view.js:_injectStyles` |
| L7 | Timeline toolbar has `input[type=search] { min-width: 190px }` alongside two segmented controls and a close button in one row → overflow | `timeline-view.js:118` |
| L8 | Context rail collapse animates `width` (`transition: width 0.28s`) — layout-thrashing, not compositor-friendly | `index.html:268` |

### 2.4 Touch and interaction

| # | Finding | Location |
|---|---|---|
| T1 | 20 toolbar buttons in one non-wrapping row; `min-width: 36px`, shrinking to **32px** at ≤768px — below the 44px iOS minimum | `focus-writer.js:97-240`, `focus-writer.css:32,617` |
| T2 | Further sub-44px targets: `.tl-item-del` 26×26, `.gv-close`/`.tl-close` 34×34, `.theme-seg button` ~24px | `timeline-view.js:148`, `graph-view.js`, `index.html:197` |
| T3 | Hover-only information with no touch path: graph node/link `mouseenter` → `NodeHoverCard`; timeline `mousemove` → tooltip; context item `mouseenter` → hover card | `graph-view.js:278,299`, `timeline-view.js:420`, `context-panel.js:1245` |
| T4 | **52 `title=""` attributes vs. 9 `aria-label`s.** For icon-only buttons `title` is the only label, and it is invisible on touch | live modules |
| T5 | 79 `:hover` rules (56 in linked CSS, 23 in injected CSS), none guarded by `@media (hover: hover)` → sticky hover states after tap; several apply `transform: translateY(-1px/-2px)` | all live CSS |
| T6 | Tiptap `BubbleMenu` with tippy `placement: 'top'` competes with iOS selection handles and the native callout menu | `focus-writer.js:BubbleMenu.configure` |
| T7 | 4 live `confirm()` calls; native dialogs are jarring on mobile and block automated QA | `main-focus.js:233`, `focus-writer.js:1387`, `timeline-view.js:670`, `drawing-modal.js:167` |
| T8 | `Table.configure({ resizable: true })` — column-drag resize is unusable at touch precision | `focus-writer.js` |
| T9 | No `visualViewport` handling: nothing reacts to the software keyboard | — |

### 2.5 Performance

| # | Finding |
|---|---|
| P1 | **One 1.4 MB JS chunk** (`dist/assets/main-CJC6FOE7.js`), no code splitting. d3 + the full Tiptap extension set + katex + lowlight + paper.js all load eagerly, although Graph, Timeline and Drawing are overlays opened on demand |
| P2 | `force-graph` is a declared dependency but **unused** — the graph was rewritten to plain d3 SVG; only comments still mention it |
| P3 | 61 KB CSS shipped, the majority dead (§2.2) |
| P4 | Font Awesome loads from `cdnjs.cloudflare.com` as a render-blocking `<link>`. **55 distinct icons** are used. On a Tailscale-only network with no internet, and in any offline shell, every icon fails |
| P5 | Timeline list, context search results and palette results all render every row — no virtualization |
| P6 | d3-force simulation runs on the main thread and keeps ticking; node captions render at every zoom level |
| P7 | The save-status `setInterval(…, 5000)` runs forever, including while the tab is hidden (`main-focus.js:542`) |

### 2.6 PWA state

`site.webmanifest` is a stub: `theme_color` and `background_color` are `#ffffff` on a
dark-first app; no `start_url`, `scope`, `display_override`, maskable icon, or `lang`. No
`apple-mobile-web-app-*` meta, no splash images, no service worker.

### 2.7 Incidental bugs found

- `#globalSearch` does not exist in `index.html`, so `setupGlobalSearch()` returns early,
  the palette command "Suche fokussieren" is a no-op, and `searchByTag()` would throw on
  `this.searchInput.value` (`main-focus.js:332`). Fixed in Phase 2.

---

## 3. Architecture

### 3.1 Breakpoints

Mobile-first `min-width` queries, replacing today's `max-width` overrides.

| Class | Range | Layout |
|---|---|---|
| phone | `< 640px` | single full-screen view + bottom nav |
| tablet | `640–1023px` | top bar with segmented control; Kontext as overlay rail |
| desktop | `≥ 1024px` | today's layout, unchanged |

**The DOM is identical at every size.** Only CSS and a small number of viewport-driven
behaviors differ. This is the constraint that protects the desktop workflow: there is no
parallel mobile template that can drift.

### 3.2 New modules

| File | Responsibility |
|---|---|
| `src/styles/tokens.css` | `:root` tokens extracted from `main.css`, plus safe-area, fluid-type, touch-size and z-index scales. Linked first. |
| `src/styles/shell.css` | App shell: top bar, bottom nav, view containers, sheet host. Replaces the 270-line `<style>` block inlined in `index.html`. |
| `src/services/viewport.js` | Single source of truth for device class and keyboard state. `isPhone()`, `isTablet()`, `isDesktop()`, `onChange(cb)` over `matchMedia`; `keyboardOpen`, `keyboardHeight`, `onKeyboard(cb)` over `visualViewport`. Nothing else reads `window.innerWidth`. |
| `src/components/app-shell.js` | Owns top bar, bottom nav and view switching. Takes over `_setupTopbar`, `_setView` and `_setupThemeSwitch` from `main-focus.js`. |
| `src/components/sheet.js` | One bottom-sheet / dialog primitive. Focus-trapped, `inert` on background, Esc + backdrop close, safe-area aware, `overscroll-behavior: contain`. Used by toolbar overflow, graph legend, node actions, row actions, confirms. |
| `src/utils/confirm.js` | Promise-returning replacement for the 4 `confirm()` calls, built on `sheet.js`. |
| `src/utils/long-press.js` | One long-press recognizer with a movement-cancel threshold. |
| `src/utils/virtual-list.js` | Windowed list rendering for timeline, context results and palette results. |
| `src/assets/icons.svg` | SVG sprite for the 55 icons, replacing the Font Awesome CDN link. |

Each is small and independently testable, which also keeps `main-focus.js` (680 L) and
`focus-writer.js` (1553 L) from growing further.

### 3.3 Viewport, safe areas, typography

- `<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">`
- `100dvh` with a `100vh` fallback for `.app-container` and both overlays.
- Tokens `--safe-t/-r/-b/-l: env(safe-area-inset-*, 0px)`, applied to the top bar, bottom
  nav, overlay headers, graph HUD panels and the toast container.
- Fluid type via `clamp()`. Editor body ≥ 17px on phone; **every** input ≥ 16px so iOS
  never focus-zooms.
- `html, body { overflow-x: hidden }` plus a `min-width: 0` pass on flex children. Wide
  content (tables, code blocks, the timeline chart) gets its own `overflow-x: auto`
  scroller so the page body never scrolls horizontally.
- Exactly one scroll container per view; `overscroll-behavior: contain` on sheets and
  overlays to stop scroll chaining.

---

## 4. Navigation

### Phone

- **Top bar** (compact): brand — replaced by the note title while editing — a search pill
  that opens the palette, and a `⋯` button.
- **Bottom nav**, 56px + safe-area inset, four tabs: `✎ Schreiben`, `⟢ Graph`,
  `▤ Timeline`, `⊟ Kontext`. Targets ≥ 48px, active state = filled icon + label,
  `aria-current="page"`. The Kontext tab carries a count badge when context is loaded.
- The `⋯` sheet absorbs what leaves the top bar: theme switch, back/forward, Neue Session,
  Dateien importieren, Notiz löschen, and the save-status text.
- **The bottom nav hides while the software keyboard is open**, driven by
  `viewport.onKeyboard`. Without this, a fixed bottom bar floats mid-screen above the
  keyboard — the detail that decides whether bottom nav works in a writing app.

### Tablet

Top bar keeps the segmented view control; no bottom nav. Kontext overlays as a 320px rail
in portrait and docks in landscape.

### Desktop

Unchanged: same top bar, same 380px docked rail, same keyboard shortcuts.

---

## 5. Panels

| Panel | Phone | Tablet | Desktop |
|---|---|---|---|
| Focus Writer | Full-screen tab. Toolbar reduced to 6 primary actions (undo, bold, italic, list, link, insert) + `⋯` overflow sheet with labeled entries. Format bar docks above the keyboard at `bottom: var(--kb-height)`. `BubbleMenu` **disabled** (T6); the docked bar replaces it. Table resize off (T8). | Full toolbar, wrapping | unchanged |
| Kontext | Own tab, full-screen. Sections collapsible, first section open. After a save, a "Kontext bereit (n)" pill slides up; tapping switches to the tab. | Overlay rail, 320px | 380px docked rail |
| Graph | Full-screen tab. Pinch/pan via existing `d3.zoom` + `touch-action: none`. Tap node → bottom info card with "Öffnen" (the touch path for T3). Legend and stats collapse behind a chip that opens a sheet (fixes L6). Invisible companion circle gives each node a ≥44px hit area. Phone defaults: depth 1, 60-node cap, captions hidden below zoom 0.6. | Overlay, compact HUD | unchanged |
| Timeline | Full-screen tab. Chart 120px with a touch-enabled brush. Virtualized list. Row tap opens the note; a per-row `⋯` opens a sheet holding Löschen — replacing the 26×26 inline delete, which is both too small to hit deliberately and too easy to hit accidentally. Toolbar wraps to two rows (fixes L7). | unchanged | unchanged |
| Command palette | Full-screen sheet, 48px rows, result list resized to the visual viewport so the keyboard never covers it | centered 640px | unchanged |
| Datei-Import | Full-screen sheet; large tap zone opening the native picker. HTML5 drag & drop stays desktop-only. | modal | modal |
| Drawing | Full-screen, lazy-loaded, 44px tools | modal | modal |
| Lookup card / hover card | Bottom sheet on tap | popover | popover |

---

## 6. Touch UX

- `--touch-min: 44px` token enforced on `.toolbar-btn`, `.tl-item-del`, `.gv-close`,
  `.tl-close`, `.theme-seg button`, `.item-action-btn` (fixes T1, T2).
- Every hover-only affordance gains a tap path (T3): graph tap → info card, timeline
  `pointerdown` → tooltip, context item tap → sheet.
- All `:hover` rules wrapped in `@media (hover: hover)`; `translateY` hover lifts dropped
  on touch (T5). `:active` and `:focus-visible` states added wherever hover was the only
  feedback. `-webkit-tap-highlight-color` set deliberately rather than left to the UA.
- `touch-action: manipulation` on buttons (kills the 300ms tap delay);
  `touch-action: none` on the graph SVG so d3 owns the gesture.
- Long-press (`utils/long-press.js`): timeline row and graph node open their action sheet.
- The 52 `title=""` attributes gain matching `aria-label`s (T4); `title` stays for desktop
  tooltips.
- Keyboard handling (T9): `viewport.js` publishes `--kb-height`; the format bar sits above
  it, the caret is scrolled into view on selection change, and inputs get `inputmode`,
  `enterkeyhint`, `autocapitalize` and `autocorrect`.
- `prefers-reduced-motion` — the existing block in `main.css` is extended to cover every
  new animation.

---

## 7. Performance

Budget: TTI < 2.5s on a mid-range phone over LAN/Tailscale; interaction response < 100ms.

- **Code splitting** (P1): `GraphView`, `TimelineView`, `DrawingModal`, `FileUploadModal`
  and `LookupCard` move to dynamic `import()` on first use, with a skeleton while loading.
  Expected initial chunk: **1.4 MB → ~500–600 KB**.
- **Drop `force-graph`** (P2) — verified unused.
- `manualChunks`: `vendor-tiptap`, `vendor-d3`, `vendor-katex`, `vendor-highlight`.
- **`Mathematics`/katex is omitted on phone.** Tiptap extensions must be registered at
  editor construction, so katex cannot be lazy-loaded per math node; the phone editor is
  built without the extension, keeping katex out of that path entirely. Desktop and tablet
  keep it. Trade-off: a note containing `$…$` math renders as plain text on phone.
- **Trim `main.css`** (P3) selector-by-selector against the live DOM, never by whole
  section: ~50 KB dead → ~12 KB.
- **Replace the Font Awesome CDN link with an inline SVG sprite** (P4) for the 55 icons in
  use. Required for the offline shell and for Tailscale-without-internet, not cosmetic.
- **Virtualize** (P5) timeline list, context search results, palette results via
  `utils/virtual-list.js` (~30-row window plus spacers).
- **Graph** (P6): stop the simulation at `alphaMin` instead of idling, batch ticks through
  `requestAnimationFrame`, skip captions below zoom 0.6 on phone.
- **Pause the save-status interval on `visibilitychange`** (P7).
- Drop `backdrop-filter: blur()` on phone in favor of a solid `--panel` background —
  expensive on mid-range Android; keep it behind `@supports` for desktop.
- Animate `transform`, never `width` (fixes L8).

---

## 8. Visual polish

Identity is preserved: same monochrome palette, same accent, same light/dark tokens, same
radius scale.

- A `--density` axis: phone gets a larger vertical rhythm for tap comfort; **desktop
  density is unchanged**.
- Icon sizing normalized: 20px on phone, 16px on desktop.
- Shadows softened on phone (the `0 8px 32px` glass shadows read as muddy on a small
  screen and cost paint time).
- Transitions standardized to 150–200ms on `transform`/`opacity` only.
- Hierarchy: on phone the note title moves into the top bar, so the editor surface itself
  carries no chrome besides the format bar.

---

## 9. PWA

Installable shell with a network-first data strategy. Offline note editing is an explicit
non-goal.

- **Manifest:** `start_url: "/"`, `scope: "/"`, `display: "standalone"`,
  `display_override: ["standalone"]`, `theme_color: "#18181b"`,
  `background_color: "#18181b"`, `lang: "de"`, `orientation: "any"`, existing 192/512 icons
  plus a 512 `maskable` icon.
- **iOS:** `apple-mobile-web-app-capable`, `apple-mobile-web-app-status-bar-style:
  black-translucent`, `apple-mobile-web-app-title`, existing `apple-touch-icon`, and
  generated splash images for the iPhone sizes in use.
- `<meta name="theme-color">` with `media="(prefers-color-scheme: …)"` variants.
- **Service worker** via `vite-plugin-pwa` (workbox), added as a dev dependency:
  - precache the built shell assets (JS/CSS/icon sprite/fonts);
  - `NetworkFirst` for `GET /api/**` with a 3s timeout and a short-lived cache;
  - `POST`/`PUT`/`DELETE` never cached and never queued;
  - German offline fallback page;
  - `registerType: 'prompt'` surfacing "Neue Version verfügbar — neu laden" as a toast,
    so a stale shell is never served silently.

---

## 10. Out of scope

Named in the original request but not buildable or not appropriate here:

1. **Settings panel** — no live surface (`views/memory-settings-view.js` is unreachable).
   The theme switch moves into the `⋯` sheet. Building a settings panel is a feature, not
   a mobile adaptation.
2. **Memory browsing** — no live surface.
3. **Authentication** — none exists in the frontend or the API. Nothing to make
   responsive; adding auth is a separate security decision.
4. **Deleting the 38 unreachable JS modules** — they already cost 0 bytes in the bundle,
   and dead-end removal belongs to the existing refactor track, which reviews deletions
   separately. Only *shipped* dead weight (`main.css` rules, the `force-graph` dep, the FA
   CDN link) is touched here.
5. **Offline note editing / write queue** — needs conflict handling against autosave and
   the backend embed/edge pipeline. A project of its own.
6. **A draggable Kontext sheet with snap points.** Kontext is a tab instead. The sheet
   feels more native but fights inner scrolling and costs substantial gesture code for a
   panel that is read, not manipulated. Deliberate YAGNI.

---

## 11. Implementation phases

Each phase is one reviewable commit that leaves the app working, desktop included.

| # | Phase | Contents |
|---|---|---|
| 1 | Foundation | `tokens.css`, `viewport.js`, `viewport-fit=cover`, `dvh`, safe-area tokens, `main.css` trim. No visual change on desktop. |
| 2 | Shell | `app-shell.js`, `shell.css`, bottom nav, top-bar compaction, `sheet.js`, `confirm.js`, `⋯` sheet. Fixes the dead `#globalSearch` wiring (§2.7). |
| 3 | Editor | Toolbar → 6 + overflow sheet, docked format bar, `BubbleMenu` off on phone, keyboard handling, touch targets. |
| 4 | Kontext | Tab mode, collapsible sections, "Kontext bereit" pill, tap-instead-of-hover cards. |
| 5 | Graph | Touch gestures, tap info card, HUD chip + sheet, hit areas, node caps. |
| 6 | Timeline | Touch brush, virtualized list, row action sheet, toolbar wrap. |
| 7 | Palette & modals | Full-screen palette, import/drawing/lookup sheets. |
| 8 | Performance | Code splitting, drop `force-graph`, `manualChunks`, icon sprite, virtualization, graph/interval fixes. |
| 9 | PWA | Manifest, iOS meta + splash, service worker, update toast. |
| 10 | Polish & QA | Density/icon/shadow pass, `@media (hover: hover)` sweep, `aria-label` sweep, QA fixes. |

**Highest regression risk:** Phase 2 touches `main-focus.js` and `focus-writer.js`. The
change is behavior-preserving by design, and desktop is verified before each commit lands.

---

## 12. QA plan

**Devices:** iPhone Safari portrait + landscape (primary), iPad Safari, Android Chrome,
plus a desktop Chrome/Firefox/Safari regression pass.

**Workflows:** create note (autosave + explicit save), edit existing note, delete note,
`[[` wikilink autocomplete on the touch keyboard, search via palette, Kontext sections
(Tags / Backlinks / Vorschläge / Nachbarschaft), graph tap + pinch + open-note, timeline
brush + open + delete, file import, drawing insert, theme switch, PWA install, offline
shell, rotation, keyboard open/close, safe-area rendering on a notched device.

**Method:** Chrome DevTools device emulation for the sweep, then a real-device pass over
Tailscale. Pure logic — the viewport service, long-press recognizer, virtual-list windowing
math — gets `vitest` unit tests alongside the existing suite. No e2e framework exists in
this repo and none is added.

**Cannot be tested:** authentication, settings, memory browsing — none exist (§10).

**Acceptance criteria**

1. No horizontal page scroll at 320, 360, 390, 414, 768, 1024, 1440px.
2. Every interactive target ≥ 44px on phone (≥ 48px in the bottom nav).
3. No information reachable only by hover.
4. Nothing clipped by a notch, home indicator, or the software keyboard.
5. Initial JS chunk < 700 KB uncompressed.
6. Desktop layout, shortcuts and density unchanged — verified per commit.
