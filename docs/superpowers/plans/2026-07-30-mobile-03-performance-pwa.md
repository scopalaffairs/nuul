# Mobile-First KB — Plan 3: Performance, PWA & QA Implementation Plan

> **STATUS: **COMPLETE (2026-07-30, merged `5f3e1a4`).** Known limitations: `docs/superpowers/qa/2026-07-30-mobile-qa-report.md` §7.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring the initial JavaScript payload from 1.4 MB under 700 KB, remove the app's dependency on an internet-reachable CDN, make it installable with an offline shell, run the QA pass that closes the mobile-first work, and restore documentation truth so the three plans' changes are discoverable.

**Architecture:** Rarely-opened surfaces (graph, timeline, drawing, import, lookup) move behind dynamic `import()`. Font Awesome's CDN stylesheet is replaced by a locally built SVG sprite — required because the app is reached over Tailscale, where there may be no route to the public internet, and because a precached shell cannot fetch a remote stylesheet. A workbox service worker precaches the built shell and treats the API as network-first.

**Tech Stack:** Vite 5 (`manualChunks`, dynamic import), `vite-plugin-pwa` + workbox, vitest 2 + jsdom.

**Prerequisites:** Plans 1 and 2 complete and merged. This plan consumes `viewport`, `openSheet` and the token layer.

**Spec:** `docs/superpowers/specs/2026-07-30-mobile-first-kb-upgrade-design.md` (§2.5 performance audit, §2.6 PWA state, §7, §8, §9, §12).

## Global Constraints

- All work happens in `frontend/`. **No API changes.**
- **Desktop must not change** at `≥ 1024px`. Lazy loading may add a skeleton frame; it may not change what any surface looks like once loaded.
- UI copy is **German**; repo artifacts are **English**.
- **Budget: initial JS payload < 700 KB uncompressed** — measured as the entry chunk **plus every chunk the entry statically imports** (transitively), which is what a phone actually downloads before the app runs. Lazily-`import()`ed chunks are excluded.

  > **Metric corrected 2026-08-02.** This originally read "measured as the entry chunk … excluding lazily-loaded chunks", which `manualChunks` alone satisfies without moving a single byte off the boot path: after Task 1 the entry was 434.91 kB (passing) while the real payload was **1,046.80 kB**, because `vendor-tiptap`, `vendor-katex` and `vendor-highlight` are statically imported *and* modulepreloaded from `dist/index.html`. Cross-check any measurement against those modulepreloads. `vendor-d3` is correctly excluded — it is reached only through the lazy views.
- The service worker must **never** cache `POST`, `PUT` or `DELETE`, and must never serve a stale note as if it were fresh.
- Offline note editing is out of scope. Offline means: the shell loads and says so honestly.
- The guard tests from Plans 1 and 2 stay green.
- Commit after every task. Run `npm test` before every commit.

---

## File Structure

| File | Status | Responsibility |
|---|---|---|
| `frontend/src/main-focus.js` | Modify | Lazy-load GraphView and TimelineView |
| `frontend/src/components/focus-writer.js` | Modify | Lazy-load DrawingModal, FileUploadModal, LookupCard; drop katex on phones |
| `frontend/vite.config.js` | Modify | `manualChunks`, `vite-plugin-pwa` |
| `frontend/package.json` | Modify | Remove `force-graph`; add `vite-plugin-pwa` |
| `frontend/src/assets/icons.js` | Create | SVG sprite definition + `icon(name)` helper |
| `frontend/src/assets/icons.test.js` | Create | Guard: every icon used in source exists in the sprite |
| `frontend/index.html` | Modify | Remove the Font Awesome CDN link; inject the sprite; PWA meta |
| `frontend/src/styles/bundle-budget.test.js` | Create | Guard: entry chunk stays under budget |
| `frontend/site.webmanifest` | Modify | Real manifest values |
| `frontend/src/utils/sw-register.js` | Create | Service worker registration + update toast |
| `frontend/public/offline.html` | Create | German offline fallback |
| `docs/superpowers/qa/2026-07-30-mobile-qa-report.md` | Create | Final QA report (deliverable) |
| `frontend/CLAUDE.md` | Modify | Documentation truth pass — entry point, live modules, breakpoints, tokens, deps |
| `docs/CLAUDE.md` | Modify | Two stale blocks: the frontend stack list and the mobile roadmap line |
| `frontend/src/styles/doc-truth.test.js` | Create | Guard: documented module table matches import reachability |

---

## Task 1: Drop `force-graph` and split the heavy surfaces

**Files:**
- Modify: `frontend/package.json`
- Modify: `frontend/src/main-focus.js:11-12`
- Modify: `frontend/src/components/focus-writer.js:33,35,37`
- Create: `frontend/src/styles/bundle-budget.test.js`

**Interfaces:**
- Consumes: `AppShell` (Plan 1) for the loading state.
- Produces: `app._loadGraphView(): Promise<GraphView>` and `app._loadTimelineView(): Promise<TimelineView>` — memoized loaders.

- [ ] **Step 1: Measure the baseline**

Run: `cd frontend && npm run build && ls -l dist/assets/*.js`
Record the entry chunk size. Before this task it is ~1.4 MB.

- [ ] **Step 2: Write the failing budget test**

Create `src/styles/bundle-budget.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readdirSync, statSync, existsSync } from "node:fs";
import { resolve } from "node:path";

const BUDGET_BYTES = 700 * 1024;
const distAssets = resolve(process.cwd(), "dist/assets");

describe("bundle budget", () => {
  it("keeps the entry chunk under 700 KB", () => {
    if (!existsSync(distAssets)) {
      throw new Error("dist/assets missing — run `npm run build` before this test");
    }
    const entries = readdirSync(distAssets).filter((f) => /^main-.*\.js$/.test(f));
    expect(entries.length, "expected exactly one entry chunk").toBe(1);
    const bytes = statSync(resolve(distAssets, entries[0])).size;
    expect(bytes, `entry chunk is ${Math.round(bytes / 1024)} KB`).toBeLessThan(BUDGET_BYTES);
  });
});
```

- [ ] **Step 3: Run it to verify it fails**

Run: `npm run build && npm test src/styles/bundle-budget.test.js`
Expected: FAIL — the entry chunk is around 1400 KB.

- [ ] **Step 4: Remove the unused `force-graph` dependency**

The graph was rewritten to plain d3 SVG; `force-graph` survives only in comments (`main-focus.js:75`, `graph-view.js:10`, `graph-semantics.js:3`).

Run: `grep -rn "from ['\"]force-graph" frontend/src/`
Expected: no output — confirming it is import-free before removal.

Run: `npm uninstall force-graph`

- [ ] **Step 5: Lazy-load GraphView and TimelineView**

In `main-focus.js`, delete the static imports on lines 11-12 and replace eager construction in `init()` with memoized loaders. Both views are only reachable through `_setView`, so nothing else needs to change.

```js
  async _loadGraphView() {
    if (!this._graphViewPromise) {
      this._graphViewPromise = import('./components/graph-view.js').then(({ GraphView }) => {
        const view = new GraphView({
          apiBase: this._apiBase(),
          onOpenNote: (id) => this.loadNote(id),
        });
        view.onClose = () => this._setView('editor');
        this.graphView = view;
        window.graphView = view;
        return view;
      });
    }
    return this._graphViewPromise;
  }

  async _loadTimelineView() {
    if (!this._timelineViewPromise) {
      this._timelineViewPromise = import('./components/timeline-view.js').then(({ TimelineView }) => {
        const view = new TimelineView({
          apiBase: this._apiBase(),
          onOpenNote: (id) => { this.loadNote(id); this._setView('editor'); },
        });
        view.onClose = () => this._setView('editor');
        this.timelineView = view;
        window.timelineView = view;
        return view;
      });
    }
    return this._timelineViewPromise;
  }
```

`_setView` becomes async and awaits the loader:

```js
  async _setView(view) {
    this.shell.setView(view);
    document.querySelector('.app-container')?.setAttribute('data-view-active', view);

    if (view === 'graph') {
      this.timelineView?.hide();
      const graph = await this._loadGraphView();
      graph.show(this.currentEditingNoteId);
    } else if (view === 'timeline') {
      this.graphView?.hide();
      const timeline = await this._loadTimelineView();
      timeline.show();
    } else if (view === 'context') {
      this.graphView?.hide();
      this.timelineView?.hide();
      this.contextPanel?.expand();
    } else {
      this.graphView?.hide();
      this.timelineView?.hide();
      this.focusEditor();
    }
  }
```

The `?.` on `this.graphView` and `this.timelineView` matters — before first use they are `undefined`, which is exactly the point.

- [ ] **Step 6: Lazy-load the editor's modals**

In `focus-writer.js`, delete the static imports of `DrawingModal` (line 33), `FileUploadModal` (35) and `LookupCard` (37). Keep `NoteLinkAutocomplete` (38) static — it is wired into every keystroke.

Find each construction site and make it a memoized async getter, following this shape:

```js
  async _getFileUploadModal() {
    if (!this._fileUploadModal) {
      const { FileUploadModal } = await import("./file-upload-modal.js");
      this._fileUploadModal = new FileUploadModal(/* keep the existing constructor arguments */);
    }
    return this._fileUploadModal;
  }
```

Then make the callers await it — `openFileUpload()` (extracted in Plan 1 Task 8), the `drawing` action and the `lookup` bubble action. Read each construction site first and preserve its arguments exactly; the goal is a deferred import, not a behaviour change.

- [ ] **Step 7: Add `manualChunks`**

In `vite.config.js`, inside `build.rollupOptions`:

```js
      output: {
        manualChunks: {
          "vendor-tiptap": ["@tiptap/core", "@tiptap/starter-kit"],
          "vendor-d3": ["d3"],
          "vendor-katex": ["katex"],
          "vendor-highlight": ["highlight.js", "lowlight"],
        },
      },
```

- [ ] **Step 8: Build and check the budget**

Run: `npm run build && npm test src/styles/bundle-budget.test.js`
Expected: PASS. If it still fails, run `npx vite build --mode production` and inspect which module dominates — the likely remaining offender is katex, handled in Task 2.

- [ ] **Step 9: Verify the lazy paths in the browser**

Run `npm run dev`. Open DevTools → Network, filter JS. Switching to Graph must fetch a new chunk on first use and nothing on the second. Same for Timeline, the drawing tool, the import modal and lookup. Everything must behave identically once loaded.

- [ ] **Step 10: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/package.json frontend/package-lock.json frontend/vite.config.js \
        frontend/src/main-focus.js frontend/src/components/focus-writer.js \
        frontend/src/styles/bundle-budget.test.js
git commit -m "perf(frontend): lazy-load graph, timeline and modals; drop unused force-graph"
```

---

## Task 2: Drop katex on phones

`Mathematics` must be registered when the Tiptap editor is constructed, so it cannot be loaded per math node. Formula entry is not realistic on a phone keyboard, so the phone editor is built without the extension and never pulls katex.

**Files:**
- Modify: `frontend/src/components/focus-writer.js` (the static import at line 19; the `Mathematics.configure` entry at lines 376-377)

**Interfaces:**
- Consumes: `viewport.isPhone()` (Plan 1).
- Produces: nothing consumed later.

- [ ] **Step 1: Make the extension conditional**

Convert the static `Mathematics` import to a dynamic one and register it only off-phone. Because `new Editor({...})` needs the extension list synchronously, load it before constructing:

```js
  async _buildExtensions() {
    const base = [ /* the existing extension list, minus Mathematics */ ];

    if (!viewport.isPhone()) {
      const { default: Mathematics } = await import("@tiptap/extension-mathematics");
      base.push(Mathematics.configure({ katexOptions: { /* keep the existing options */ } }));
    }
    return base;
  }
```

`init()` becomes async and awaits it before `new Editor(...)`. Its only caller is the constructor (`focus-writer.js:83`), which ignores the return value — change it to `this.init();` and let the promise run, but make every method that touches `this.editor` tolerate it being null for one frame. Simplest safe form: keep a `this.ready = this.init();` promise and have `main-focus.js` await `this.editor.ready` before its first `setContent` call.

- [ ] **Step 2: Verify the split**

Run: `npm run build && ls -l dist/assets/*.js`
Expected: a separate `vendor-katex-*.js` chunk that is **not** referenced by the entry chunk's static imports.

- [ ] **Step 3: Verify behaviour on both**

Desktop: typing `$E = mc^2$` still renders a formula. Phone emulation: the same text stays plain, the editor still saves, and no katex chunk is requested in the Network panel.

Record this in the QA report's limitations section (Task 6): **notes containing math render as plain text on phones.**

- [ ] **Step 4: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/src/components/focus-writer.js
git commit -m "perf(frontend): omit katex from the phone editor bundle"
```

---

## Task 2b: Make the budget metric honest, and take highlight.js off the phone path

Added 2026-08-02 by user decision, after Task 1 revealed that the original entry-chunk metric passes while the real payload is 50% over budget. Two halves: fix the measurement, then take the last easy chunk off the boot path.

**Files:**
- Modify: `frontend/src/styles/bundle-budget.test.js`
- Modify: `frontend/src/components/focus-writer.js`
- Modify: `frontend/docs`-adjacent nothing; this is code + test only.

**Interfaces:**
- Consumes: `viewport.isPhone()` (Plan 1), the same mechanism Task 2 uses for katex.
- Produces: a payload measurement other tasks and the QA report quote.

- [ ] **Step 1: Rewrite the budget test to measure the real payload**

Replace the entry-chunk assertion with a transitive static-import walk starting at the entry chunk: parse `from"./…"` / `import"./…"` specifiers out of each chunk, following them, and sum the unique set. Do **not** follow `import("./…")` — those are the lazy ones, and the distinction is the whole point.

Cross-check the computed set against `dist/index.html`'s `modulepreload` links and fail loudly if they disagree; that is what catches a future change making something render-blocking without anyone noticing.

Keep two constants, and make the difference explicit in the message:

```js
const PAYLOAD_TARGET  = 700 * 1024; // spec §12 — the goal
const PAYLOAD_CEILING = /* achieved + modest headroom */; // enforced ratchet
```

Assert against `PAYLOAD_CEILING` so the suite stays green and cannot regress, and have the test **report** the distance to `PAYLOAD_TARGET` rather than hiding it. Task 1's `deferred surfaces` block stays as-is — it guards a different property.

- [ ] **Step 2: Take lowlight off the phone path**

`focus-writer.js:31` imports `createLowlight` from `lowlight` and `:50-57` imports eight grammars (javascript, python, typescript, css, xml, json, bash, sql). That list is already trimmed, so there is no win in cutting grammars, and the full `highlight.js` import at `markdownRenderer.js:3` is in a **dead** module and already tree-shaken. The whole ~67 kB is lowlight core plus those eight.

Apply Task 2's precedent: a phone keyboard is as unlikely to author a fenced code block as a formula, so register the lowlight-backed code block **only off-phone**, and let phones fall back to StarterKit's plain `CodeBlock`. Code still displays and still saves; it is simply not syntax-highlighted.

**Check feasibility before committing to it.** `createCodeBlockNodeView` (`tiptap-codeblock-nodeview.js`) supplies the copy button and language selector, and may be entangled with the lowlight extension. If the node view cannot be kept on the plain `CodeBlock` without dragging lowlight back in, **fall back** to dynamically importing lowlight + grammars before `new Editor(...)` (exactly as Task 2 does for `Mathematics`). That still removes it from the static/preload path, though the bytes are then fetched on every session rather than none. Say clearly in your report which of the two you did and why.

- [ ] **Step 3: Verify**

Run `npm run build`. Expect `vendor-highlight` to disappear from `dist/index.html`'s modulepreloads and from the entry's static imports. Report entry, payload, and the gap to 700 KB.

Sanity-check the arithmetic: main ≈ 434.9 + tiptap ≈ 286.0 ≈ **720.9 kB**, i.e. still roughly 21 kB over target. That is the expected landing point, not a failure — see Task 6.

- [ ] **Step 4: Falsify and commit**

Prove the payload test fails if a lazy chunk is made static, and if `PAYLOAD_CEILING` is tightened below the achieved value. Note Task 1's lesson: an unused static import is tree-shaken, so a falsification must add a real *use*.

```bash
git add frontend/src/styles/bundle-budget.test.js frontend/src/components/focus-writer.js
git commit -m "perf(frontend): measure the real initial payload, and drop lowlight on phones"
```

---

## Task 3: Replace the Font Awesome CDN with a local SVG sprite

`index.html:21` loads Font Awesome from `cdnjs.cloudflare.com`. It is render-blocking, it fails on a Tailscale network with no internet route, and a precached shell cannot fetch it — so the offline shell would render without any icons.

> **Scope correction 2026-08-02.** Font Awesome is not the only CDN dependency — it is one of **three**, and removing just it would satisfy this plan's original completion criterion ("no request to `cdnjs.cloudflare.com`") while the app still required the public internet. The other two are remote `@import`s at the top of a stylesheet that *is* `<link>`ed from `index.html`, so they are render-blocking too and Vite cannot bundle them:
>
> - `src/styles/tiptap-extensions.css:7` → `https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.css`
> - `src/styles/tiptap-extensions.css:8` → `https://cdn.jsdelivr.net/npm/highlight.js@11.11.1/styles/atom-one-dark.min.css`
>
> Both packages are already direct dependencies (`katex ^0.16.9`, `highlight.js ^11.11.1`) and ship the exact files locally — `katex/dist/katex.min.css` and `highlight.js/styles/atom-one-dark.min.css` — so this is a re-point, not a vendoring exercise. Match the pinned versions.
>
> Consequence if skipped: on Tailscale with no internet route, desktop maths renders **unstyled** (the JS loads, the CSS does not) and code blocks lose their theme. Neither is caught by any existing guard.
>
> **Load them the same way their JS loads**, so this does not undo Tasks 2 and 2b: katex's CSS belongs with the dynamically-imported `Mathematics` extension, and the highlight theme with lowlight — not as an unconditional import that puts ~23 kB of katex CSS back on the phone path the JS no longer touches. A plain static import in `tiptap-extensions.css` would be a regression dressed as a fix.

**Files:**
- Create: `frontend/src/assets/icons.js`
- Create: `frontend/src/assets/icons.test.js`
- Modify: `frontend/index.html:21`
- Modify: every live component using `<i class="fa-solid fa-*">`
- Modify: `frontend/src/styles/tiptap-extensions.css:7-8` (the two remote `@import`s — see the scope correction above)
- Create: a guard asserting the built output references no external origin

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `ICONS: Record<string, string>` — icon name → SVG path data.
  - `icon(name: string, { size?: number, label?: string }): string` — returns an `<svg>` string, `aria-hidden` unless `label` is given.
  - `spriteMarkup(): string` — the `<svg><symbol>…</svg>` block injected once into `<body>`.

- [ ] **Step 1: Inventory the icons actually used**

Run:
```bash
cd frontend && grep -oh 'fa-[a-z0-9-]*' \
  src/main-focus.js src/components/*.js src/utils/toast.js index.html \
  | sort -u | grep -v '^fa-solid$\|^fa-regular$\|^fa-fw$\|^fa-spin$'
```
The grep output is the authoritative list — the sprite must cover every one. It was 55 names when this plan was checked against `ac3c992`; treat any count in this document as stale and trust the command, since Plans 1 and 2 both added icons.

- [ ] **Step 2: Write the failing coverage test**

Create `src/assets/icons.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { ICONS, icon } from "./icons.js";

const SOURCES = [
  "src/main-focus.js",
  "index.html",
  ...readdirSync(resolve(process.cwd(), "src/components"))
    .filter((f) => f.endsWith(".js") && !f.endsWith(".test.js"))
    .map((f) => `src/components/${f}`),
  "src/utils/toast.js",
];

function usedIconNames() {
  const names = new Set();
  for (const file of SOURCES) {
    let src = "";
    try { src = readFileSync(resolve(process.cwd(), file), "utf8"); } catch { continue; }
    for (const m of src.matchAll(/\bfa-([a-z0-9-]+)/g)) {
      if (["solid", "regular", "fw", "spin"].includes(m[1])) continue;
      names.add(m[1]);
    }
  }
  return [...names];
}

describe("icon sprite", () => {
  it("covers every icon still referenced in source", () => {
    const missing = usedIconNames().filter((n) => !ICONS[n]);
    expect(missing, `icons missing from the sprite: ${missing.join(", ")}`).toEqual([]);
  });

  it("renders an accessible svg when given a label", () => {
    const html = icon("trash", { label: "Notiz löschen" });
    expect(html).toContain("<svg");
    expect(html).toContain('aria-label="Notiz löschen"');
    expect(html).not.toContain('aria-hidden="true"');
  });

  it("hides decorative icons from assistive tech", () => {
    expect(icon("trash")).toContain('aria-hidden="true"');
  });

  it("returns an empty string for an unknown icon rather than broken markup", () => {
    expect(icon("does-not-exist")).toBe("");
  });
});
```

- [ ] **Step 3: Run to verify failure**

Run: `npm test src/assets/icons.test.js`
Expected: FAIL — cannot resolve `./icons.js`.

- [ ] **Step 4: Build the sprite module**

Create `src/assets/icons.js`. Take the path data from Font Awesome Free 6.5.1 (`node_modules` is not available for it — copy from the CDN CSS's SVG equivalents, or use the equivalent paths from any MIT/CC-BY 4.0 icon set and record the attribution in a header comment, which Font Awesome Free's licence requires).

```js
/**
 * Local icon sprite.
 *
 * Replaces the Font Awesome CDN stylesheet: it was render-blocking, it fails on
 * a Tailscale network with no internet route, and a precached PWA shell cannot
 * fetch it. Only the icons the app actually uses are included.
 *
 * Icons: Font Awesome Free 6.5.1 — CC BY 4.0 (https://fontawesome.com/license/free)
 */

export const ICONS = {
  // viewBox is 0 0 512 512 for every entry below.
  trash: "M135.2 17.7L128 32 32 32C14.3 32 0 46.3 0 64S14.3 96 32 96l384 0c17.7 0 32-14.3 32-32s-14.3-32-32-32l-96 0-7.2-14.3C315.7 6.8 304.7 0 292.6 0L155.4 0c-12.1 0-23.1 6.8-28.6 17.7zM416 128L32 128 53.2 467c1.6 25.3 22.6 45 47.9 45l245.8 0c25.3 0 46.3-19.7 47.9-45L416 128z",
};

const VIEW_BOX = "0 0 512 512";

export function icon(name, { size = 20, label = "" } = {}) {
  const path = ICONS[name];
  if (!path) return "";
  const a11y = label ? `role="img" aria-label="${label}"` : 'aria-hidden="true"';
  return `<svg class="icon icon-${name}" width="${size}" height="${size}" viewBox="${VIEW_BOX}" fill="currentColor" ${a11y}><path d="${path}"/></svg>`;
}

export function spriteMarkup() {
  const symbols = Object.entries(ICONS)
    .map(([name, path]) => `<symbol id="i-${name}" viewBox="${VIEW_BOX}"><path d="${path}"/></symbol>`)
    .join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" style="display:none">${symbols}</svg>`;
}
```

**Sourcing the remaining 53 path strings.** Do not write path data by hand or from memory — a wrong `d` attribute renders as a silent blob. Fetch each one from the Font Awesome Free 6.5.1 SVG files, which is the same version the CDN link served:

```bash
cd frontend
npm install --no-save @fortawesome/fontawesome-free@6.5.1

# Print `name: "path",` for every icon the app uses, ready to paste into ICONS.
grep -oh 'fa-[a-z0-9-]*' src/main-focus.js src/components/*.js src/utils/toast.js index.html \
  | sort -u | sed 's/^fa-//' | grep -vE '^(solid|regular|fw|spin)$' \
  | while read -r name; do
      for style in solid regular; do
        f="node_modules/@fortawesome/fontawesome-free/svgs/$style/$name.svg"
        [ -f "$f" ] || continue
        d=$(grep -o 'd="[^"]*"' "$f" | head -1 | sed 's/^d="//; s/"$//')
        printf '  "%s": "%s",\n' "$name" "$d"
        break
      done
    done > /tmp/icons-generated.txt

npm uninstall @fortawesome/fontawesome-free
```

Paste the generated lines into `ICONS`. Any name the loop printed nothing for does not exist under that exact name in Free 6.5.1 — check whether the source uses an alias (`fa-times` is an alias of `xmark`, `fa-sync` of `arrows-rotate`, `fa-file-alt` of `file-lines`) and add an `ICONS` entry under **the name the source actually uses**, since that is what the coverage test checks.

Run the test after each batch; it names exactly which icons are still missing.

- [ ] **Step 5: Run until the coverage test passes**

Run: `npm test src/assets/icons.test.js`
Expected: PASS, 4 tests.

- [ ] **Step 6: Replace the markup**

Remove the CDN link at `index.html:21`. Then replace every `<i class="fa-solid fa-NAME"></i>` with `${icon("NAME")}` in the template literals that produce it, importing `icon` in each component. Where the `<i>` sits inside a button that has a `title`, pass the same string as `label` so the icon carries the accessible name.

**`toast.js` is not template-literal markup — convert it by hand.** It is the one
listed source that builds icons imperatively, so the mechanical swap above does
not apply. Three distinct sites:

- `show()` — `icon.className = \`fa-solid ${iconMap[newType] || iconMap.info}\``
- `action()` — `createElement('i')` then `icon.className = \`fa-solid ${options.icon || iconMap[type]}\``
- `action()`'s close button — `close.innerHTML = '<i class="fa-solid fa-xmark"></i>'`

Both methods share an `iconMap` keyed by toast type (`success`/`error`/`warning`/
`info`/`loading`) whose values are Font Awesome class fragments. Rewrite the map
to hold bare sprite names (`circle-check`, `circle-xmark`,
`triangle-exclamation`, `circle-info`, `spinner`) and build the element with
`icon(name)`, e.g. `el.innerHTML = icon(iconMap[type] || iconMap.info)` — or have
the map return the `icon()` output directly. Note `loading` currently maps to
`'fa-spinner fa-spin'`, two classes: the spin half becomes the `.icon-spin` class
below, so that entry needs both the sprite name and the extra class. The `icon`
option on `action()` is public API — it accepts a Font Awesome class today, so
change it to accept a sprite name. Checked at `ac3c992`: there is exactly one
caller, `context-panel.js:420`, and it does **not** pass `icon`, so the option
can be redefined without touching any call site. Re-run
`grep -rn 'toast\.action' frontend/src/` to confirm that still holds.

Verify none remain: `grep -rn 'fa-solid\|fa-regular' frontend/src/ frontend/index.html` → no output in live files. `fa-spin` was used for loading states; replace it with a CSS class `.icon-spin { animation: spin 1s linear infinite; }` in `shell.css`, guarded by `@media (prefers-reduced-motion: no-preference)`.

- [ ] **Step 7: Add the sprite CSS**

In `shell.css`:

```css
.icon { display: inline-block; vertical-align: -0.15em; flex-shrink: 0; }
@media (min-width: 1024px) { .icon { width: 16px; height: 16px; } }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: no-preference) { .icon-spin { animation: spin 1s linear infinite; } }
```

Icons are 20px on phone (the `icon()` default) and 16px on desktop, matching the spec's icon-sizing rule.

- [ ] **Step 8: Verify**

Every previously iconed control still shows its icon, with no network request to `cdnjs.cloudflare.com` in the Network panel. Check the editor toolbar, timeline rows, context panel buttons, drawing tools and toasts.

- [ ] **Step 9: Build, check the budget, commit**

Run: `npm run build && npm test`

```bash
git add frontend/src/assets/ frontend/index.html frontend/src/components/ frontend/src/styles/shell.css
git commit -m "perf(frontend): replace the Font Awesome CDN with a local SVG sprite"
```

---

## Task 4: Runtime performance fixes

**Files:**
- Modify: `frontend/src/main-focus.js` (`_tickSave` at line 492, called from `:488`)
- Modify: `frontend/src/styles/shell.css`, `frontend/src/styles/context-panel.css`

**Interfaces:**
- Consumes: `viewport` (Plan 1).
- Produces: nothing consumed later.

- [ ] **Step 1: Pause the save-status ticker when hidden**

`_tickSave` starts a 5-second `setInterval` that never stops, including while the tab is backgrounded — on a phone that is a wakeup every 5 seconds forever. Gate it:

```js
  _tickSave() {
    clearInterval(this._saveTick);
    const tick = () => {
      const el = document.getElementById('saveStatus');
      if (!el || el.classList.contains('saving') || el.classList.contains('dirty') || !this._savedAt) return;
      const txt = el.querySelector('.save-text');
      if (!txt) return;
      const s = Math.floor((Date.now() - this._savedAt) / 1000);
      txt.textContent =
        s < 5 ? 'Gespeichert · gerade eben' : s < 60 ? `Gespeichert · vor ${s}s` : `Gespeichert · vor ${Math.floor(s / 60)}m`;
    };
    this._saveTick = setInterval(tick, 5000);

    if (!this._visibilityBound) {
      this._visibilityBound = true;
      document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
          clearInterval(this._saveTick);
        } else if (this._savedAt) {
          tick();
          this._saveTick = setInterval(tick, 5000);
        }
      });
    }
  }
```

- [ ] **Step 2: Drop backdrop-filter on phones**

`backdrop-filter: blur()` is expensive on mid-range Android GPUs. The job is to **restrict blurs that already exist** to desktop — never to add one.

**Corrected premise (checked at `eb6dd96`).** An earlier draft of this step showed adding a desktop-only blur to `.sheet`. That was wrong twice over: `shell.css` contains **no** `backdrop-filter` at all, so `.sheet` has never had one, and adding it would change desktop appearance — violating this plan's own "Desktop must not change at ≥ 1024px" constraint. Do not add blurs anywhere.

**The real scope is ~14 live sites, not the two originally named.** Derive the current list rather than trusting this one:

```bash
cd frontend && grep -rn 'backdrop-filter' src/styles/*.css src/components/*.js | grep -v test
```

then keep only files in the live set (use `walkLiveSources()` / `stylesheetsFromIndexHtml()` from `src/styles/live-sources.js` — most `backdrop-filter` hits in `src/styles/` are in dead stylesheets like `styles.css`, `cluster-explorer.css`, `dashboard-streamlined.css` and `knowledge-graph-explorer.css`, which must be left alone).

Live sites at the time of writing: `conversation-modal.css:28`, `file-upload-modal.css:13`, `drawing-modal.css:32`, `focus-writer.css:335,401,491`, `toast.css:46,129`, `command-palette.js:83`, `focus-writer.js:744-745`, `graph-view.js:88` (`.gv-panel`), `node-hover-card.js:61-62`, `timeline-view.js:240`.

For each, wrap the existing declaration so the blur applies only at `min-width: 1024px`, leaving the phone rule with its solid/translucent background and no filter. The desktop rendering must stay **bit-identical** — same blur radius, same `-webkit-` pairing, same `saturate()` where present.

Two details not to lose:
- `node-hover-card.js:65` already ships an `@supports not ((backdrop-filter: …) or (-webkit-backdrop-filter: …))` fallback. Preserve it; do not let the media-query wrapper strand it.
- `focus-writer.js:744-745` and `graph-view.js:88` set `-webkit-backdrop-filter` on a separate line from `backdrop-filter`. Move both, or you will ship the blur to iOS phones only — the exact platform the step exists to protect.

- [ ] **Step 3: Soften shadows on phones**

The `0 8px 32px` glass shadows read as muddy on a small screen and cost paint time. In `tokens.css`:

```css
:root {
  --shadow-subtle: 0 2px 8px rgba(0, 0, 0, 0.10);
  --shadow-medium: 0 4px 16px rgba(0, 0, 0, 0.14);
}

@media (min-width: 1024px) {
  :root {
    --shadow-subtle: 0 4px 20px rgba(0, 0, 0, 0.08);
    --shadow-medium: 0 8px 32px rgba(0, 0, 0, 0.12);
  }
}
```

The desktop values must match today's exactly — copy them from the current `tokens.css` (moved there in Plan 1 Task 2) including the dark-theme overrides, so desktop is bit-identical.

**The snippet above is incomplete — these tokens are defined in THREE places, not one** (checked at `eb6dd96`):

| Site | Selector | Values |
|---|---|---|
| `tokens.css:34-35` | `:root` (light) | `0 4px 20px /.08`, `0 8px 32px /.12` |
| `tokens.css:98-99` | inside `@media (prefers-color-scheme: dark)` | `…/.3`, `…/.4` |
| `tokens.css:121-122` | `[data-theme="dark"]` | `…/.3`, `…/.4` |

A `@media (min-width: 1024px) { :root { … } }` block that only restores the light values will be **overridden in dark mode**: `[data-theme="dark"]` and `:root` have equal specificity (0,1,0), so source order decides, and the `[data-theme="dark"]` block at `:121` comes later in the file. Dark-theme desktop would silently keep the softened phone shadows.

So: soften in all three places, and restore at `min-width: 1024px` in all three — or restructure so the desktop restore is the last writer for each theme. Whichever you choose, verify by reading the computed value of `--shadow-medium` at 1440px in **all three** states (light, `prefers-color-scheme: dark`, explicit `[data-theme="dark"]`) and confirm each matches its pre-change value exactly. This is the kind of cascade interaction that has produced defects on every plan of this branch.

- [ ] **Step 4: Standardise transitions**

Replace any transition on `width`, `height`, `max-height`, `top` or `left` in `shell.css` and `context-panel.css` with a `transform` equivalent at 150–200ms. The context rail's collapse already uses `transform` after Plan 1 Task 7; check the panels touched in Plan 2 for stragglers.

- [ ] **Step 5: Density and hierarchy check (spec §8)**

The mobile work spread `--touch-min` across many controls, each paired with a `@media (min-width: 1024px)` rule restoring the compact value. Confirm the two densities are both coherent rather than each being a pile of local overrides:

- Phone at 390px: vertical rhythm is even — no control sits tighter than 8px from its neighbour, and no two adjacent controls have visibly different heights.
- Desktop at 1440px: side-by-side against `git stash`-ed `main`, control heights, paddings and gaps are identical.
- Icons are 20px on phone and 16px on desktop everywhere (Task 3, Step 7).

Any control that looks wrong at one width is a missing or over-broad breakpoint rule, not a reason to change the token.

- [ ] **Step 6: Verify performance**

DevTools → Performance, phone emulation with 4× CPU throttling: scrolling a 200-row timeline stays above 50 fps; opening a sheet does not drop frames; the background tab produces no periodic activity after 30 seconds.

- [ ] **Step 7: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/src/main-focus.js frontend/src/styles/ frontend/src/components/graph-view.js
git commit -m "perf(frontend): pause background timers and lighten phone compositing"
```

---

## Task 5: PWA — manifest, iOS meta, service worker

**Files:**
- Modify: `frontend/site.webmanifest`
- Modify: `frontend/index.html` (head)
- Modify: `frontend/vite.config.js`, `frontend/package.json`
- Create: `frontend/src/utils/sw-register.js`
- Create: `frontend/public/offline.html`
- Create: `frontend/src/utils/pwa-manifest.test.js`

**Interfaces:**
- Consumes: `toast` (`src/utils/toast.js`).
- Produces: `registerServiceWorker(): void` — called once from `main-focus.js`.

- [ ] **Step 1: Write the failing manifest test**

Create `src/utils/pwa-manifest.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const manifest = JSON.parse(readFileSync(resolve(process.cwd(), "site.webmanifest"), "utf8"));
const html = readFileSync(resolve(process.cwd(), "index.html"), "utf8");

describe("web app manifest", () => {
  it("declares a scope and start_url so the installed app opens at the root", () => {
    expect(manifest.start_url).toBe("/");
    expect(manifest.scope).toBe("/");
  });

  it("uses the app's dark chrome, not white", () => {
    expect(manifest.theme_color).toBe("#18181b");
    expect(manifest.background_color).toBe("#18181b");
  });

  it("declares standalone display", () => {
    expect(manifest.display).toBe("standalone");
  });

  it("declares German as the app language", () => {
    expect(manifest.lang).toBe("de");
  });

  it("ships a maskable icon so Android does not letterbox it", () => {
    const maskable = manifest.icons.filter((i) => (i.purpose || "").includes("maskable"));
    expect(maskable.length).toBeGreaterThan(0);
    expect(maskable.some((i) => i.sizes === "512x512")).toBe(true);
  });
});

describe("iOS installability meta", () => {
  it("declares the standalone capability and title", () => {
    expect(html).toMatch(/name="apple-mobile-web-app-capable"\s+content="yes"/);
    expect(html).toMatch(/name="apple-mobile-web-app-title"/);
  });

  it("uses a translucent status bar so the app paints under it", () => {
    expect(html).toMatch(/name="apple-mobile-web-app-status-bar-style"\s+content="black-translucent"/);
  });

  it("declares theme-color for both schemes", () => {
    expect(html).toMatch(/name="theme-color"[^>]*prefers-color-scheme:\s*light/);
    expect(html).toMatch(/name="theme-color"[^>]*prefers-color-scheme:\s*dark/);
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/utils/pwa-manifest.test.js`
Expected: FAIL on most assertions — the current manifest is a stub with white colours, no `start_url`, no `scope`, no `lang` and no maskable icon. Note that `display: "standalone"` is *already* present, so that one assertion passes at baseline; a partial failure here is correct, not a broken test.

- [ ] **Step 3: Write the real manifest**

Replace `site.webmanifest`:

```json
{
  "name": "Nuul — Knowledge Base",
  "short_name": "Nuul",
  "description": "Schreibzentrierte Wissensdatenbank mit Graph und Timeline",
  "lang": "de",
  "start_url": "/",
  "scope": "/",
  "display": "standalone",
  "display_override": ["standalone"],
  "orientation": "any",
  "theme_color": "#18181b",
  "background_color": "#18181b",
  "categories": ["productivity", "utilities"],
  "icons": [
    { "src": "/android-chrome-192x192.png", "sizes": "192x192", "type": "image/png", "purpose": "any" },
    { "src": "/android-chrome-512x512.png", "sizes": "512x512", "type": "image/png", "purpose": "any" },
    { "src": "/maskable-512x512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable" }
  ]
}
```

Create `maskable-512x512.png`: the existing 512 icon re-exported with the artwork scaled to ~80% inside a `#18181b` field, so Android's circular mask never crops it. Any image editor works; place it next to the other icons at `frontend/`.

- [ ] **Step 4: Add the iOS and theme-color meta**

In `index.html`, after the manifest link:

```html
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <meta name="apple-mobile-web-app-title" content="Nuul">
  <meta name="theme-color" content="#fafafa" media="(prefers-color-scheme: light)">
  <meta name="theme-color" content="#18181b" media="(prefers-color-scheme: dark)">
```

`black-translucent` is what lets the app paint under the status bar — which only looks right because the safe-area insets from Plan 1 Task 2 are already in place.

- [ ] **Step 5: Run the manifest test**

Run: `npm test src/utils/pwa-manifest.test.js`
Expected: PASS, 8 tests.

- [ ] **Step 6: Add the offline fallback**

Create `frontend/public/offline.html` — a self-contained page with no external references, since by definition nothing else can load:

```html
<!DOCTYPE html>
<html lang="de">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
  <title>Nuul — offline</title>
  <style>
    body { margin: 0; min-height: 100dvh; display: flex; align-items: center; justify-content: center;
      background: #18181b; color: #fafafa; font-family: -apple-system, BlinkMacSystemFont, sans-serif;
      padding: 2rem; text-align: center; }
    h1 { font-size: 1.25rem; margin: 0 0 0.5rem; }
    p { color: #a1a1aa; margin: 0 0 1.5rem; max-width: 32ch; line-height: 1.5; }
    button { min-height: 44px; padding: 0 1.25rem; border-radius: 8px; border: 1px solid #3f3f46;
      background: #27272a; color: #fafafa; font-size: 1rem; }
  </style>
</head>
<body>
  <div>
    <h1>Keine Verbindung</h1>
    <p>Nuul braucht eine Verbindung zum Server, um Notizen zu laden und zu speichern.</p>
    <button onclick="location.reload()">Erneut versuchen</button>
  </div>
</body>
</html>
```

- [ ] **Step 7: Configure the service worker**

Run: `npm install --save-dev vite-plugin-pwa@^0.20.0`

In `vite.config.js`:

```js
import { VitePWA } from "vite-plugin-pwa";
```

```js
  plugins: [
    VitePWA({
      registerType: "prompt",
      injectRegister: null, // we register manually, to control the update toast
      manifest: false,      // site.webmanifest is maintained by hand and linked from index.html
      workbox: {
        globPatterns: ["**/*.{js,css,html,svg,png,ico,webmanifest}"],
        navigateFallback: "/offline.html",
        navigateFallbackDenylist: [/^\/api\//],
        runtimeCaching: [
          {
            // Notes and search results: always try the network first, fall back
            // to the last response only if the network is unreachable.
            urlPattern: ({ url, request }) => url.pathname.startsWith("/api/") && request.method === "GET",
            handler: "NetworkFirst",
            options: {
              cacheName: "api-get",
              networkTimeoutSeconds: 3,
              expiration: { maxEntries: 100, maxAgeSeconds: 60 * 60 * 24 },
            },
          },
        ],
      },
    }),
  ],
```

Workbox does not cache non-GET requests, and the `request.method === "GET"` predicate makes that explicit — writes always go to the network or fail loudly.

- [ ] **Step 8: Register with an update prompt**

Create `src/utils/sw-register.js`:

```js
/**
 * Service worker registration.
 *
 * registerType is "prompt", not "autoUpdate": a knowledge base silently
 * swapping its shell under an open editor is worse than asking. The toast is
 * the only path to activating a new version.
 */
import toast from "./toast.js";

export function registerServiceWorker() {
  if (!import.meta.env.PROD) return;

  import("virtual:pwa-register").then(({ registerSW }) => {
    const updateSW = registerSW({
      onNeedRefresh() {
        toast.action("Eine neue Version ist verfügbar.", {
          type: "info",
          title: "Update bereit",
          duration: 0,
          actions: [
            { label: "Neu laden", primary: true, onClick: () => updateSW(true) },
          ],
        });
      },
      onOfflineReady() {
        toast.success("Nuul ist offline startbereit");
      },
    });
  });
}
```

**Use `toast.action()`, not `toast.info()`.** The convenience methods have the
signature `info(message, duration = 3000)` — a *number* as the second argument,
not an options object — and there is no top-level `onClick` anywhere in
`toast.js`. Passing `{ duration: 0, onClick }` to `info()` would coerce: the
`duration > 0` check is false for an object so the toast happens to persist, but
`onClick` is silently dropped and the toast is untappable. Since this toast is
the only path to activating a new version, that would ship a PWA that can never
update.

The real rich-toast API is `action(message, options)` at `src/utils/toast.js:76`:
`{ type, title, icon, duration, actions: [{ label, primary, onClick(handle) }] }`.
It returns a `handle` with `.remove()`; `duration = 0` is its default and means
persistent; an action's `onClick` may return `true` to keep the toast open.
Read the method before using it and do not invent options it does not accept.

Call it once at the end of `main-focus.js`'s `init()`:

```js
    registerServiceWorker();
```

- [ ] **Step 9: Verify installability**

Run: `npm run build && npm run preview`. In Chrome DevTools → Application: Manifest shows no errors, the maskable icon previews correctly in the circle mask, and Service Workers shows one activated worker. Run a Lighthouse PWA audit — installability must pass.

Then: go offline in DevTools and reload. The shell must load and the offline page must appear for a cold navigation. Come back online, deploy a change, reload — the update toast must appear rather than a silent swap.

- [ ] **Step 10: Verify on the iPhone**

Over Tailscale: Safari → Share → "Zum Home-Bildschirm". Launch from the home screen and confirm there is no browser chrome, the status bar is translucent over the app's own header, and the icon and title are correct.

- [ ] **Step 11: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/site.webmanifest frontend/maskable-512x512.png frontend/index.html \
        frontend/vite.config.js frontend/package.json frontend/package-lock.json \
        frontend/public/offline.html frontend/src/utils/sw-register.js \
        frontend/src/utils/pwa-manifest.test.js frontend/src/main-focus.js
git commit -m "feat(frontend): installable PWA with network-first API and prompted updates"
```

---

## Task 6: QA pass and report

**Files:**
- Create: `docs/superpowers/qa/2026-07-30-mobile-qa-report.md`
- Modify: whatever the pass turns up

**Interfaces:**
- Consumes: everything.
- Produces: the QA report deliverable and the final limitations list.

- [ ] **Step 1: Run the automated suite and the build**

Run: `npm test && npm run build && npm test src/styles/bundle-budget.test.js`
Record the exact output — the report quotes it rather than summarising it.

- [ ] **Step 2: Walk the workflow matrix on a real iPhone**

Serve over Tailscale. For each row, record pass/fail plus a note:

| Workflow | Steps |
|---|---|
| Create note | Type, wait for autosave, confirm "Gespeichert", reload, confirm it persisted |
| Edit note | Open from Kontext, change text, save, confirm the update |
| Delete note | `⋯` → Notiz löschen → confirm sheet → gone from the timeline |
| Wikilinks | Type `[[`, pick a note from the autocomplete with the keyboard up, save, confirm the backlink appears |
| Search | ⌘K equivalent (search pill) → type → results visible above the keyboard → open a result |
| Kontext | After save: badge count, all five sections, collapse/expand, long-press a card |
| Graph | Tab → pinch, pan, tap a node, open a note, legend chip |
| Timeline | Tab → brush a range, filter, long-press a row, delete, load more |
| Import | `⋯` → Dateien importieren → picker → upload → note contains the file |
| Drawing | Toolbar → draw with a finger → insert into the note |
| Theme | `⋯` → each of the three modes, reload between each |
| PWA | Install to home screen, launch, go offline, reload |
| Rotation | Rotate in each of the four views |
| Keyboard | Focus editor, confirm the format bar tracks and the nav hides |

- [ ] **Step 3: Check the acceptance criteria**

From the spec §12:
1. No horizontal page scroll at 320, 360, 390, 414, 768, 1024, 1440px.
2. Every interactive target ≥ 44px on phone, ≥ 48px in the bottom nav.
3. No information reachable only by hover.
4. Nothing clipped by notch, home indicator or keyboard.
5. Initial JS payload < 700 KB — **report this one honestly; it is expected to miss.** Quote the entry chunk, the full payload (entry + statically-imported chunks), and the gap to 700 KB. Do not quote the entry chunk alone as if it were the payload: after Task 1 that would have read "434.91 kB, passes" while a phone actually downloaded 1,046.80 kB. Expected landing point after Tasks 2 and 2b is ~721 kB, i.e. ~21 kB over. State what remains on the boot path (the entry plus `vendor-tiptap`) and why removing more would require trimming the entry itself or swapping a dependency.
6. Desktop layout, shortcuts and density unchanged.

For (1), measure rather than eyeball, in the console at each width:
```js
document.documentElement.scrollWidth <= document.documentElement.clientWidth
```

For (6), compare against `git stash`-ed `main` side by side at 1440px.

- [ ] **Step 4: Fix what the pass finds**

Each fix is its own commit, referencing the workflow it repairs. Re-run the affected workflow after each.

- [ ] **Step 5: Write the report**

Create `docs/superpowers/qa/2026-07-30-mobile-qa-report.md` with: the device matrix actually tested (model, OS, browser versions), the workflow table with results, before/after bundle sizes, the acceptance-criteria checklist, every issue found with its fix commit, and a **Remaining limitations** section. Seed it with the limitations already known:

- Math (`$…$`) renders as plain text on phones — katex is excluded from the phone bundle (Plan 3 Task 2).
- Offline means the shell loads and reports no connection; notes cannot be read or written offline (spec §10.5).
- Virtualized timeline pages (>150 rows) lose the day separators (Plan 2 Task 5).
- HTML5 drag & drop is desktop-only; phones use the native file picker (Plan 2 Task 6).
- Settings, memory browsing and authentication have no live surface and were not built (spec §10).
- Table column resizing is disabled on phones (Plan 1 Task 10).

- [ ] **Step 6: Commit**

```bash
git add docs/superpowers/qa/2026-07-30-mobile-qa-report.md
git commit -m "docs(qa): mobile-first upgrade QA report and remaining limitations"
```

---

## Task 7: Documentation truth pass

`frontend/CLAUDE.md` describes an application that no longer exists. It was
raised during Plan 1 (2026-07-31) and deferred; Plans 1–3 have each made it
worse, and Task 1 and Task 3 of this plan invalidate two more of its sections.
This task runs **last** so it documents the post-QA final state.

Measured against `walkLiveSources()` at the time of writing: **18 modules
documented as live are dead**, and **31 live modules are undocumented** —
including `src/main-focus.js`, the actual entry point, which the file never
mentions. Every module it lists under `src/` root (`app.js`, `main.js`,
`dashboard.js`, `cluster-explorer.js`, `knowledge-graph-explorer.js`,
`ai-connection-service.js`) is unreachable, as are both documented services
(`api-service.js`, `session-context.js`) and `utils/markdownRenderer.js`.

**Scope discipline:** this is a documentation task. Do **not** delete the dead
modules — that is a separate refactor-track concern (`refactor/dead-end-removal`)
with its own risk profile. Document what is true, including that the dead code
exists and is unreachable.

**Files:**
- Modify: `frontend/CLAUDE.md`
- Modify: `docs/CLAUDE.md` (two narrowly scoped blocks only)
- Create: `frontend/src/styles/doc-truth.test.js`

**Interfaces:**
- Consumes: `walkLiveSources()` from `src/styles/live-sources.js` (Plan 2).
- Produces: nothing consumed later.

- [ ] **Step 1: Regenerate the live-module list**

Do not hand-copy the list above — it was measured before Tasks 1–6 and Task 1
converts several static imports to dynamic ones. Regenerate:

```bash
cd frontend && node --input-type=module -e "
import { walkLiveSources } from './src/styles/live-sources.js';
[...walkLiveSources()].filter(f => f.endsWith('.js')).sort().forEach(f => console.log(f));
"
```

`walkLiveSources()` already follows dynamic `import()` (`live-sources.js:55`), so
the surfaces Task 1 made lazy stay correctly classified as live. Confirm
`graph-view.js` and `timeline-view.js` are still in the output — if lazy-loading
dropped them, the walk regressed and that is a Task 1 bug, not a doc problem.

- [ ] **Step 2: Write the failing doc-truth guard**

Create `src/styles/doc-truth.test.js`. It pins the one thing that actually rots:
the correspondence between the documented module table and reachability. Follow
the falsifiability policy — prove it fails before moving on.

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources } from "./live-sources.js";

/** Modules listed between the BEGIN/END markers in frontend/CLAUDE.md. */
function documentedModules() {
  const md = readFileSync(resolve(process.cwd(), "CLAUDE.md"), "utf8");
  const block = md.match(
    /<!-- BEGIN LIVE MODULES -->([\s\S]*?)<!-- END LIVE MODULES -->/
  );
  if (!block) throw new Error("CLAUDE.md is missing the LIVE MODULES markers");
  return [...block[1].matchAll(/`(src\/[^`]+\.js)`/g)].map((m) => m[1]);
}

describe("frontend/CLAUDE.md documents the live module set", () => {
  const live = [...walkLiveSources()].filter((f) => f.endsWith(".js")).sort();

  it("documents every live module", () => {
    const documented = new Set(documentedModules());
    const missing = live.filter((f) => !documented.has(f));
    expect(missing, `live but undocumented: ${missing.join(", ")}`).toEqual([]);
  });

  it("documents no module that is actually dead", () => {
    const liveSet = new Set(live);
    const phantom = documentedModules().filter((f) => !liveSet.has(f));
    expect(phantom, `documented but unreachable: ${phantom.join(", ")}`).toEqual([]);
  });
});
```

- [ ] **Step 3: Run to verify failure**

Run: `npm test src/styles/doc-truth.test.js`
Expected: FAIL — CLAUDE.md has no markers yet, so `documentedModules()` throws
with the named error. Add the markers around an empty table and re-run: now both
assertions fail, naming ~31 undocumented modules.

- [ ] **Step 4: Rewrite `frontend/CLAUDE.md`**

Correct at minimum:

- **Entry point.** `index.html` boots `src/main-focus.js`. The "Main Application
  (`src/main.js`)" section is wrong — `main.js` is dead. So is `app.js`.
- **Directory structure.** Replace the tree with the regenerated live set inside
  the `<!-- BEGIN LIVE MODULES -->` / `<!-- END LIVE MODULES -->` markers, each
  path in backticks so the guard can parse it. Add a short "Unreachable legacy
  modules" section naming the dead files as dead, so nobody rediscovers them and
  assumes they are live.
- **Responsive strategy.** The "Desktop First Approach" block with
  `max-width: 1024px / 768px / 480px` is now backwards. Plans 1–3 are mobile-first
  on `min-width: 1024px`; document the token layer (`--touch-min`, `--touch-nav`,
  `--safe-*`, the `--z-*` scale including `--z-prompt`) and the phone/tablet/
  desktop classes from `services/viewport.js`.
- **Colour palette.** The `--primary-dark` / `--accent-blue` block does not match
  `tokens.css`. Either reproduce the real tokens or point at `tokens.css` as the
  source of truth — the latter is preferable, since a duplicated palette is what
  rotted in the first place.
- **Dependencies.** `force-graph` is gone (Task 1); the graph is plain d3 SVG.
  Font Awesome's CDN is gone (Task 3) — icons come from `src/assets/icons.js`.
  `vite-plugin-pwa` is new (Task 5).
- **Services.** `api-service.js` and `session-context.js` are dead. The live ones
  are `viewport.js`, `note-history.js` and `ws-service.js`.
- **Testing strategy.** The file claims frontend testing is manual. There are now
  ~25 vitest files including the guard suite; document `npm test` and explain the
  guard tests' purpose, since a future reader deleting a "pointless" CSS
  assertion is exactly the failure they exist to prevent.

- [ ] **Step 5: Fix the two stale blocks in `docs/CLAUDE.md`**

Narrow scope — do not restructure the backend document:

- The "Frontend (Modern JavaScript + D3)" stack block lists `Force-Graph 1.43.5`.
  Remove it; add the PWA toolchain.
- "Mobile Interface: PWA or React Native implementation" sits under **Advanced
  Features ⏳ (Planned, unscheduled)**. It is now built — move it to implemented
  and point at the spec and QA report.

- [ ] **Step 6: Falsify the guard**

Delete one path from the documented table, run the test, observe it named in the
`live but undocumented` failure. Then add a `` `src/main.js` `` line, run again,
observe it named in `documented but unreachable`. Revert both. Record the
transcripts — a guard that cannot fail is worse than no guard, and this branch
has shipped four of them.

- [ ] **Step 7: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/CLAUDE.md docs/CLAUDE.md frontend/src/styles/doc-truth.test.js
git commit -m "docs(frontend): restore documentation truth and guard it against drift"
```

---

## Plan 3 completion criteria

- [ ] `npm test` green, including the bundle budget, icon coverage, manifest and doc-truth tests.
- [ ] Initial JS payload measured as entry + statically-imported chunks, with the gap to the 700 KB target stated explicitly rather than met by redefinition; graph, timeline, drawing, import and lookup each load on demand.
- [ ] **No request to any external origin anywhere in the app** — not merely none to `cdnjs.cloudflare.com`. Verify by grepping the built output, not the source: `grep -rn 'https\?://' frontend/dist/ | grep -v -E 'schema|w3\.org|localhost'` should return nothing that is a fetchable asset. There were three CDN references at the start of this plan (one `<link>`, two CSS `@import`s); a criterion naming only one of them would pass while the app still needed the internet.
- [ ] Installable on iOS and Android; offline navigation reaches the German fallback; updates are prompted, never silent.
- [ ] QA report written, with every found issue either fixed or listed as a limitation.
- [ ] Desktop verified unchanged at 1440px.
- [ ] `frontend/CLAUDE.md` describes the app that exists: correct entry point, a live-module table the doc-truth guard verifies, mobile-first breakpoints, and no reference to `force-graph` or the Font Awesome CDN.
