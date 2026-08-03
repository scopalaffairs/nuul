# Mobile-First KB — QA Report

**Branch:** `feature/mobile-impl` · **Date:** 2026-08-03 · **Plans:** 01 foundation & shell, 02 panels, 03 performance & PWA

> **Status: incomplete.** The automated suite, the build metrics and four of the
> six acceptance criteria were verified. The 14-workflow device matrix in
> §3 was **not run** — it needs a physical iPhone over Tailscale, which the
> agent executing Plan 3 has no access to. Every row is marked `— not tested —`
> rather than assumed. Nothing in this report claims a workflow passed on a
> phone; where behaviour was verified in desktop Chrome against the production
> build, it says so.

---

## 1. Automated suite and build

```
 Test Files  32 passed (32)
      Tests  271 passed (271)
   Duration  8.53s
```

```
dist/assets/virtual_pwa-register-C7JP6YGZ.js            1.12 kB │ gzip:   0.60 kB
dist/assets/vendor-mathematics-CGoYSjnn.js              2.41 kB │ gzip:   1.23 kB
dist/assets/workbox-window.prod.es5-BqEJf4Xk.js         5.71 kB │ gzip:   2.34 kB
dist/assets/file-upload-modal-B5O2PyLQ.js               7.29 kB │ gzip:   2.62 kB
dist/assets/graph-view-Df0SLpjj.js                     16.12 kB │ gzip:   5.82 kB
dist/assets/timeline-view-CT6tj6JZ.js                  28.77 kB │ gzip:   9.17 kB
dist/assets/lookup-card-BxBRjZU6.js                    32.10 kB │ gzip:  12.11 kB
dist/assets/marked.esm-DiYRxSLx.js                     39.85 kB │ gzip:  12.30 kB
dist/assets/lowlight-code-block-CXx8jTyU.js            91.30 kB │ gzip:  30.64 kB
dist/assets/vendor-d3-VU-ScAM1.js                      98.07 kB │ gzip:  33.86 kB
dist/assets/vendor-katex-p018AHG0.js                  262.34 kB │ gzip:  77.43 kB
dist/assets/vendor-tiptap-BXyMyAHx.js                 292.84 kB │ gzip:  88.98 kB
dist/assets/drawing-modal-BKvQMBjN.js                 361.01 kB │ gzip: 125.37 kB
dist/assets/main-BzJbPNZM.js                          392.17 kB │ gzip: 142.13 kB
✓ built in 3.90s

PWA v0.20.5
mode      generateSW
precache  46 entries (2016.03 KiB)
```

```
[bundle-budget] initial JS payload 681.11 KiB
  = main-BzJbPNZM.js 395.13 KiB + vendor-tiptap-BXyMyAHx.js 285.98 KiB
  — 18.89 KiB under the 700 KB target (spec §12)
```

---

## 2. Bundle: before and after

| Measure | Before Plan 3 | After | Note |
|---|---|---|---|
| Entry chunk | 434.91 KiB | 395.13 KiB | the metric the old test asserted on |
| **Initial JS payload** | **1,046.80 KiB** | **681.11 KiB** | entry + transitive static imports — what a phone actually downloads |
| Render-blocking CDN requests | 3 | 0 | Font Awesome CSS, katex CSS, highlight.js theme |
| Precache (offline) | — | 2,016 KiB / 46 entries | one-time, on install |

The "before" payload figure is the number the original budget test could not
see. It asserted on the entry chunk alone — a metric `manualChunks` satisfies
by construction, since it relocates bytes into siblings that are still
statically imported and still modulepreloaded. It read 434.91 KiB and passed
while a cold load pulled 1,046.80 KiB. Plan 3 Task 2b replaced it with a
transitive static-import walk cross-checked against `index.html`'s
modulepreloads.

What is left on the boot path is `main` + `vendor-tiptap`, and nothing else —
asserted, not assumed (`bundle-budget.test.js`, "is the entry plus
vendor-tiptap, and nothing else"). Going lower means trimming the entry itself
or swapping a dependency: `prosemirror-*` and `@tiptap/core` are the editor,
and the entry's own largest passengers are `prosemirror-tables` (71.8 kB),
`linkifyjs` (59.8 kB) and `entities` (66 kB via markdown-it), none of which can
be deferred without losing content fidelity on notes that already use them.

---

## 3. Workflow matrix — NOT RUN

Requires: iPhone, Safari, served over Tailscale. Record model, iOS version and
Safari version when running.

| Workflow | Result | Note |
|---|---|---|
| Create note | — not tested — | |
| Edit note | — not tested — | |
| Delete note | — not tested — | |
| Wikilinks (`[[` with keyboard up) | — not tested — | |
| Search (pill → results above keyboard) | — not tested — | |
| Kontext (badge, five sections, long-press) | — not tested — | |
| Graph (pinch, pan, tap node, legend) | — not tested — | |
| Timeline (brush, filter, long-press, load more) | — not tested — | |
| Import (picker → upload) | — not tested — | |
| Drawing (finger → insert) | — not tested — | |
| Theme (three modes, reload between) | — not tested — | |
| PWA (install, launch, offline, reload) | — not tested — | see §4 for what *was* verified in Chrome |
| Rotation (four views) | — not tested — | |
| Keyboard (format bar tracks, nav hides) | — not tested — | |

---

## 4. Acceptance criteria (spec §12)

### 1. No horizontal page scroll — **PASS**

Measured, not eyeballed: `document.documentElement.scrollWidth <= clientWidth`
against the production build at each width, in a same-origin iframe sized to
the target viewport.

| Width | scrollWidth | clientWidth | Result |
|---|---|---|---|
| 320 | 320 | 320 | pass |
| 360 | 360 | 360 | pass |
| 390 | 390 | 390 | pass |
| 414 | 414 | 414 | pass |
| 768 | 768 | 768 | pass |
| 1024 | 1024 | 1024 | pass |
| 1440 | 1440 | 1440 | pass |

### 2. Touch targets ≥ 44px on phone, ≥ 48px in the bottom nav — **PASS after one fix**

Swept every visible `button, a, [role=button], input, select, textarea,
.nav-item, .toolbar-btn` at each width and measured computed heights.

At 320–414px the sweep found exactly two controls under 44px, both belonging to
the toast: `.toast-action-btn` at 29px and `.toast-close` at 18px. Both were
sized purely by padding, which is why `touch-contract.test.js` never saw them —
that sweep reads *declared* px values and these rules declared none.

It mattered more than a toast usually would: `sw-register.js`'s "Neu laden" is
the only way an installed PWA takes an update, and the ✕ is the only way to
dismiss a deliberately-persistent prompt. Fixed in `c138b3e`; re-measured at
44px on phone and unchanged at 29px/18px on desktop.

No `.nav-item` was ever under 48px, at any width.

**Tablet gap, not a criterion failure.** At 768px (tablet band, 640–1023px)
22 controls compute under 44px — `.toolbar-btn` at 38px, and at ≥1024px at
34px. The criterion says "on phone", and 640px+ is where the compact desktop
sizing begins, so this is within spec as written. It is recorded here because a
tablet is still a touch device and the spec may simply not have considered it.
See Limitations.

### 3. No information reachable only by hover — **PASS (static guard)**

`touch-contract.test.js` asserts that every hover rule in every live stylesheet
*and* every live style-injecting module sits behind a `@media (hover: hover)`
query ("guards every hover rule behind a hover media query", and its injected-CSS
twin). Plan 2 additionally gave the panels tap-equivalents for hover-only
affordances (`29875b6`, `ac3c992`, `0d48174`).

Not verified on a device: that each tap-equivalent is *discoverable*, which a
static guard cannot express.

### 4. Nothing clipped by notch, home indicator or keyboard — **NOT VERIFIED**

Needs the device. The tokens are in place (`--safe-t/r/b/l` from
`env(safe-area-inset-*)`, `--kb-height` published by `services/viewport.js`) and
`viewport-contract.test.js` asserts they are defined and used, but the
insets only resolve to non-zero on real hardware — in every environment
available here they are `0px`, so a clipping bug is invisible by construction.

### 5. Initial JS payload < 700 KB — **PASS**

**681.11 KiB**, 18.89 KiB under target.

Reported honestly, per the plan's instruction: this is the *payload*, not the
entry chunk. The entry chunk alone is 395.13 KiB and quoting that figure would
overstate the result by 286 KiB. The plan expected to miss this criterion by
~21 KiB; it does not, for two reasons found during execution:

- Deferring lowlight also removed `@tiptap/extension-code-block-lowlight`'s
  inlined copy of the highlight.js engine, and dropping the `vendor-highlight`
  manual chunk took rollup's shared CommonJS interop helper off the boot path
  with it (Task 2b).
- Task 3's icon sprite then pushed the payload 18.70 KiB *over*. Rather than
  raise the ceiling, `marked` (38 KiB) moved behind `import()` in
  `setContent()` — nothing on the boot path calls it, and its one caller is
  already awaiting `GET /api/messages/{id}`.

The enforced ceiling is the spec target itself, not "achieved + headroom".

### 6. Desktop layout, shortcuts and density unchanged — **PASS with one caveat**

Verified by computed value rather than by eye, at 1432px in all three theme
states (system-default, explicit light, explicit dark):

| Token | Value at desktop | Matches pre-change |
|---|---|---|
| `--shadow-subtle` (light) | `0 4px 20px rgba(0,0,0,.08)` | yes |
| `--shadow-medium` (light) | `0 8px 32px rgba(0,0,0,.12)` | yes |
| `--shadow-subtle` (dark) | `0 4px 20px rgba(0,0,0,.3)` | yes |
| `--shadow-medium` (dark) | `0 8px 32px rgba(0,0,0,.4)` | yes |
| `--blur-glass` | `blur(20px)` | yes |
| `--blur-card` | `blur(14px) saturate(1.2)` | yes |

**Caveat: icons are no longer the same rendering.** Task 3 replaced the Font
Awesome webfont with an inline SVG sprite. Metrics match — 16px on desktop,
same glyphs, same Font Awesome Free 6.5.1 path data — but a rasterised SVG
path and a hinted webfont glyph do not antialias identically at 16px. Anyone
diffing screenshots against `main` should expect sub-pixel differences on every
icon and should not read them as a layout regression.

A side-by-side against a `git stash`-ed `main` at 1440px was **not** performed;
the evidence above is computed-value comparison plus the desktop-restore guards
in `shell-desktop-rail-flex.test.js`, `viewport-contract.test.js` and
`phone-compositing.test.js`.

---

## 5. PWA — verified in desktop Chrome against the production build

Not a substitute for §3's install-on-iPhone row, but these are facts rather
than expectations:

| Check | Result |
|---|---|
| Manifest icons resolve | all three serve real PNGs (10 038 / 20 068 / 22 879 bytes, `image/png`) |
| Service worker | activated, 46 entries precached |
| Cold load with **the server stopped** | full app shell renders |
| Lazy chunk offline | `graph-view` loads from precache |
| API GET offline | fails loudly (`TypeError`), no silent stale success |
| Unknown path | `offline.html`, with a "Zur Startseite" action |
| New build deployed | exactly one update prompt after four update checks |
| "Neu laden" pressed | entry chunk swapped, page reloaded on the new build |

---

## 6. Issues found and fixed during Plan 3

| Issue | Where found | Fix |
|---|---|---|
| Budget test measured the entry chunk, not the payload — passed at 434.91 KiB while a cold load pulled 1,046.80 KiB | Task 2b | `95b6c33` |
| Manifest named three icons that never reached the build; requesting one returned `index.html` (200, `text/html`) | Task 5, browser | `4daee76` |
| `onNeedRefresh` fires on every update check, so persistent update prompts stacked | Task 5, browser | `4daee76` |
| `@supports not (backdrop-filter)` does not fire when the blur is merely *configured off*, leaving phone panels at 0.7 opacity with nothing blurred behind them | Task 4 | `3ddb011` |
| Shadow restore at `min-width: 1024px` would have been silently ignored in dark mode — both theme blocks out-specify a bare `:root` | Task 4 | `3ddb011` |
| `.context-panel` kept a `collapsed` class from initial render that `applyRailState()` never removes — latent clipping bug | Task 4 | `3ddb011` |
| Toast controls at 29px/18px on phone, below the touch minimum | Task 6 sweep | `c138b3e` |
| `external-origins` `@import` guard used `\s+`, so it passed against a build that really did carry a remote `@import` | Task 3, falsification | `3933e14` |
| The origin guard never read `sw.js` or `workbox-*.js` — emitted to the dist root, not `dist/assets` | Task 7, running the plan's own criterion | `c875994` |
| The plan's completion-criteria grep filters whole *lines*, so on minified JS it hid Pyodide's CDN URL behind an unrelated `localhost` on the same line | Task 7 | `c875994` |

---

## 7. Remaining limitations

- **Math renders as plain text on phones.** katex is excluded from the phone
  bundle (Plan 3 Task 2), so `$…$` in an existing note stays literal there.
  Desktop is unaffected.
- **Code blocks are not syntax-highlighted on phones.** Same trade, one file
  over (Plan 3 Task 2b): the plain `CodeBlock` is registered instead, with the
  same node view. Code still parses, edits, serialises and saves.
- **Offline means the shell loads, not that notes do.** The precache covers the
  app; `GET /api/…` falls back to a cached response only if one exists from
  this session, and writes always require the network.
- **Virtualized timeline pages (>150 rows) lose the day separators** (Plan 2
  Task 5).
- **HTML5 drag & drop is desktop-only**; phones use the native file picker
  (Plan 2 Task 6).
- **Table column resizing is disabled on phones** (Plan 1 Task 10).
- **Settings, memory browsing and authentication have no live surface** and
  were not built (spec §10).
- **Pyodide is still fetched from `cdn.jsdelivr.net`** — ~10 MB, only when the
  user presses Run on a Python code block. It is the one remaining external
  origin, allowlisted with its reason in `external-origins.test.js`; offline it
  fails with a message and every other code-block feature still works.
- **Tablet controls (640–1023px) are below the 44px touch minimum** — 38px
  toolbar buttons. Within the criterion as written ("on phone"), but a tablet
  is a touch device; worth a decision rather than silence.
- **KaTeX ships only `woff2` in the precache.** The `.ttf`/`.woff` variants
  (800 kB between them) are excluded; every browser that can run this app reads
  woff2.

---

## 8. What still needs a device

1. The whole of §3.
2. Acceptance criterion 4 — safe-area insets resolve to `0px` everywhere else,
   so notch/home-indicator/keyboard clipping cannot be seen without hardware.
3. Lighthouse PWA installability audit.
4. Frame-rate profiling under 4× CPU throttling (Plan 3 Task 4 Step 6):
   200-row timeline scroll above 50 fps, sheet open without dropped frames.
5. The density comparison against a `git stash`-ed `main` at 1440px (Task 4
   Step 5).
