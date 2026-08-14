# Workspace Shell Implementation Plan

> **STATUS: COMPLETE** (2026-08-03, merged `f881f6e`; follow-ups `df427c9`, `aefb41a`).
> The `PANELS` finding from the final review was resolved 2026-08-11 (the shell is
> now explicitly single-panel). The note-identity finding remains open — see
> `docs/superpowers/OPEN-FINDINGS.md`.
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the frontend a workspace shell — the shell knows a three-method workspace protocol, a registry knows the concrete workspaces, and adding one costs a descriptor plus a class with zero shell edits.

**Architecture:** A pure-data registry (`src/workspaces/registry.js`) lists workspaces and panels. Every workspace class implements `mount(host)` / `show()` / `hide()`. `main-focus.js` dispatches generically over the registry instead of branching on view ids. A single `#workspace-host` replaces the two view containers, and CSS visibility collapses from six per-id rules to two id-agnostic ones. User state (graph camera and selection, timeline zoom and brush) lives on the workspace instance and survives every switch; staleness is signalled by two `CustomEvent`s on `window`.

**Tech Stack:** Vite 5, vanilla ES modules, no framework. Vitest + jsdom. Plain CSS with tokens in `src/styles/tokens.css`. d3 (lazy) for graph and timeline. Tiptap 2 for the editor.

**Spec:** `docs/superpowers/specs/2026-08-03-workspace-shell-design.md`

## Global Constraints

- **All work happens in `frontend/`.** All paths below are relative to it; all commands run from it.
- **Branch:** `refactor/workspace-shell`, already created off `main` at `5cfe43a`. The spec commit `6e52dd5` is already on it.
- **Mobile-first CSS only.** Base styles are phone. Only `@media (min-width: 640px)` and `@media (min-width: 1024px)` are permitted. A `max-width` query in a live stylesheet fails `viewport-contract.test.js`.
- **No raw `z-index`.** Use `--z-*` tokens. Guarded by `z-order-guard.test.js`.
- **No literal `blur()`.** Use `--blur-*` tokens. Guarded by `phone-compositing.test.js`.
- **Never animate `width`/`height`/`max-height`/`top`/`left`.** Use `transform`. Guarded by `phone-compositing.test.js`.
- **Touch targets stay ≥ 44px** (`--touch-min`) below 1024px. Guarded by `touch-contract.test.js`.
- **A component's CSS must be `<link>`ed from `index.html`.** An `@import` chain that never terminates in a linked sheet never reaches the browser. Guarded by `main-css-liveness.test.js`.
- **UI copy is German.** Labels, `aria-label`s and titles.
- **Icons are inline SVG** via `icon(name)` from `src/assets/icons.js`. Never `<i class="fa-…">`. Guarded by `icons.test.js`.
- **Initial JS payload cap: 700 KB uncompressed** (entry chunk plus transitive static imports; currently 681.11 KiB). Graph, timeline, drawing, file upload, lookup card, katex, lowlight and marked must stay behind `import()`. Guarded by `bundle-budget.test.js`.
- **`frontend/CLAUDE.md`'s live-module table is machine-checked** by `doc-truth.test.js`. New live modules must be added to it (Task 6).
- **Some suites read `dist/`.** Run `npm run build` before `npm test` when a task's verification says so.
- **Full verification command:** `npm run build && npm test`.

---

## File Structure

**Created**

| File | Responsibility |
|---|---|
| `src/workspaces/registry.js` | Pure data: the `WORKSPACES` and `PANELS` lists, plus two lookup helpers. Knows no DOM. |
| `src/workspaces/editor-workspace.js` | Thin adapter making the boot-path editor satisfy the workspace contract. |
| `src/workspaces/workspace-contract.test.js` | Guards the contract and the shell's freedom from id branching. |
| `src/styles/overlay-policy.test.js` | Guards `position: fixed` against an annotated allowlist. |
| `src/styles/shell-scroll.test.js` | Guards that the shell chrome never scrolls. |

**Modified**

| File | Change |
|---|---|
| `index.html` | Two view containers merge into `#workspace-host`; the editor gets `#ws-editor` inside it. |
| `src/styles/tokens.css` | Three header-control tokens. |
| `src/styles/shell.css` | Header controls derive from tokens; per-id view rules become id-agnostic; Kontext retargets to `data-panel-open`. |
| `src/styles/focus-writer.css` | Five `.focus-writer.fullscreen` rules removed. |
| `src/components/focus-writer.js` | Fullscreen removed; `containerId` default follows the rename. |
| `src/components/toolbar-actions.js` | The `fullscreen` overflow entry removed. |
| `src/components/app-shell.js` | Renders tabs from `WORKSPACES`, nav from `WORKSPACES + PANELS`; panels emit `onPanelToggle`. |
| `src/components/graph-view.js` | `mount(host)` extracted from the constructor; `this.state`; camera and selection survive revalidation. |
| `src/components/timeline-view.js` | `mount(host)` extracted from the constructor; `_zoomT`/`_brushRange` move into `this.state`. |
| `src/main-focus.js` | Registry-driven `_setView`/`_mount`; the two `agentic:note-*` events; palette navigation generated from the registry. |
| `src/styles/view-pane-contract.test.js` | Retargeted from `#view-container` to `#workspace-host`. |
| `frontend/CLAUDE.md` | Workspaces and panels documented; live-module table updated. |

---

## Task 1: Remove editor fullscreen

Isolated, and it fixes a live crash. Doing it first keeps Task 6's `position: fixed` allowlist free of feature views.

**Files:**
- Modify: `src/components/focus-writer.js:69`, `:248-250`, `:673-675`, `:1192-1210`
- Modify: `src/components/toolbar-actions.js:52`
- Modify: `src/styles/focus-writer.css:515-531`, `:671-674`, `:752-755`
- Test: `src/components/toolbar-actions.test.js` (existing, no edit — it validates this task)

**Interfaces:**
- Consumes: nothing.
- Produces: `OVERFLOW_ACTIONS` no longer contains `{ id: "fullscreen" }`; `allActionIds()` returns one fewer id. No `.focus-writer.fullscreen` selector exists in any live stylesheet.

**Background:** `toggleFullscreen()` throws. Line 1195 does `fullscreenBtn.querySelector("i")`, but the `<i>` element went away in the Font Awesome → inline-SVG migration, so it returns `null` and line 1201 throws `TypeError: Cannot read properties of null`. Line 1200 adds the class *before* the throw, so the editor does go `position: fixed; inset: 0`, covering the header tabs and the bottom nav, and toggling back throws at the same line. The `⛶` button's `aria-label` and `title` promise "(F11)" but no F11 handler exists anywhere — do not go looking for one to delete.

- [ ] **Step 1: Confirm the existing guard covers this**

`toolbar-actions.test.js:131` parses the `switch` in `focus-writer.js`'s toolbar handler and asserts `allActionIds()` covers every `case`. It will fail if you remove the `case` but not the `OVERFLOW_ACTIONS` entry, or vice versa. Run it now to see it green before you start:

```bash
npm test src/components/toolbar-actions.test.js
```

Expected: PASS (baseline).

- [ ] **Step 2: Remove the overflow action entry**

In `src/components/toolbar-actions.js`, delete this line from `OVERFLOW_ACTIONS`:

```js
  { id: "fullscreen", label: "Vollbild", icon: "⛶" },
```

- [ ] **Step 3: Run the guard to verify it now fails**

```bash
npm test src/components/toolbar-actions.test.js
```

Expected: FAIL on "covers every action the toolbar handler can dispatch" — the `case "fullscreen"` in `focus-writer.js` is now uncovered. This proves the guard is real.

- [ ] **Step 4: Remove the toolbar button**

In `src/components/focus-writer.js`, delete these three lines (currently 248-250), keeping the `<span class="toolbar-divider"></span>` above them:

```js
            <button class="toolbar-btn" data-action="fullscreen" aria-label="Vollbild (F11)" title="Vollbild (F11)">
              ${icon("expand")}
            </button>
```

- [ ] **Step 5: Remove the dispatch case**

In the same file, delete these four lines (currently 672-675):

```js
      // Fullscreen
      case "fullscreen":
        this.toggleFullscreen();
        break;
```

- [ ] **Step 6: Remove the method and the flag**

Delete the whole `toggleFullscreen()` method (currently 1192-1210), and the flag at line 69:

```js
    this.isFullscreen = false;
```

- [ ] **Step 7: Remove the five CSS rules**

In `src/styles/focus-writer.css`, delete the `/* Fullscreen Mode */` comment and its three rules (currently 515-531):

```css
/* Fullscreen Mode */
.focus-writer.fullscreen {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: var(--z-overlay);
  background: var(--primary-dark);
}

.focus-writer.fullscreen .editor-content {
  padding: 3rem 2rem;
}

.focus-writer.fullscreen .focus-writer-editor {
  max-width: 1000px;
}
```

the phone override (currently 671-674):

```css
/* Fullscreen adjustments */
.focus-writer.fullscreen .editor-content {
  padding: 1.5rem 1rem;
}
```

and the tablet override inside the `@media (min-width: 640px)` block (currently 752-755):

```css
  .focus-writer.fullscreen .editor-content {
    padding: 3rem 2rem;
  }
```

- [ ] **Step 8: Verify nothing references fullscreen any more**

```bash
grep -rn "fullscreen\|Vollbild" src/ --include=*.js --include=*.css
```

Expected: no output.

- [ ] **Step 9: Run the full suite**

```bash
npm run build && npm test
```

Expected: PASS. `toolbar-actions.test.js` is green again (both sides removed together), and `bundle-budget.test.js` still passes — the entry chunk got marginally smaller.

- [ ] **Step 10: Commit**

```bash
git add src/components/focus-writer.js src/components/toolbar-actions.js src/styles/focus-writer.css
git commit -m "fix(frontend): remove the editor's broken fullscreen mode

toggleFullscreen() looked up an <i> element that the inline-SVG icon
migration removed, so it threw a TypeError one line after adding the
.fullscreen class — leaving the editor position:fixed over the header tabs
and the bottom nav, with the toggle back throwing at the same line.

Nothing working is lost. Under the workspace model a single workspace does
not go distraction-free by covering the app; that is shell-level chrome
hiding, and it is deliberately not built here.

The button's \"(F11)\" tooltip promised a shortcut that was never wired."
```

---

## Task 2: Header design tokens

Isolated. Landing it before Task 3 keeps that task's diff to structure.

**Files:**
- Modify: `src/styles/tokens.css` (add to `:root`, and to the existing `@media (min-width: 1024px)` block)
- Modify: `src/styles/shell.css:23-26`, `:33-38`, `:149-155`, `:170-179`
- Test: `src/styles/header-tokens.test.js` (create)

**Interfaces:**
- Consumes: nothing.
- Produces: `--header-control-height`, `--header-control-radius`, `--header-gap` on `:root`. Any later header control derives from them.

**Background — what this fixes.** Three real disagreements exist today: `.header-btn` uses an `8px` radius where `.cmd-pill` and `.view-seg` use `9px`; the desktop block writes `40px` out three separate times (`shell.css:172`, `:177`, `:178`); and the header gap is spelled `0.5rem` (`:16`), `1rem` (`:170`) and `12px` (`:179`) in three places.

`9px` is deliberately off the `--radius-*` scale (4/8/12). The segmented control's track and its buttons must share one radius — see the comment at `shell.css:143-148`, which explains why the track carries no padding — and `9px` is the value that relationship was tuned at. Leave that comment in place.

- [ ] **Step 1: Write the failing test**

Create `src/styles/header-tokens.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * Header controls used to disagree on geometry: .header-btn carried an 8px
 * radius next to .cmd-pill's 9px, the desktop block spelled 40px out three
 * separate times, and the gap was written as 0.5rem, 1rem and 12px in three
 * places. Nothing errors when they drift — the row just looks subtly wrong,
 * which is exactly the class of bug nobody files.
 *
 * Every header control derives from the three tokens instead. A raw px height
 * or radius on one of these selectors is what this test exists to catch.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const stripComments = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "");

const tokens = stripComments(read("src/styles/tokens.css"));
const shell = stripComments(read("src/styles/shell.css"));

const HEADER_CONTROLS = [".cmd-pill", ".view-seg", ".view-seg button", ".header-btn"];

/** Every declaration block in `css` whose selector list contains `selector`
 *  as a whole token (so ".view-seg" does not match ".view-seg button"). */
function blocksFor(css, selector) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css))) {
    const selectors = m[1].split(",").map((s) => s.trim());
    if (selectors.includes(selector)) out.push(m[2]);
  }
  return out;
}

describe("header control tokens", () => {
  it("defines all three tokens on :root", () => {
    for (const token of ["--header-control-height", "--header-control-radius", "--header-gap"]) {
      expect(tokens, `${token} is not defined in tokens.css`).toMatch(
        new RegExp(`${token}\\s*:`)
      );
    }
  });

  it("overrides height and gap at the desktop breakpoint", () => {
    const desktop = /@media\s*\(min-width:\s*1024px\)\s*\{[\s\S]*?\n\}/.exec(tokens);
    expect(desktop, "tokens.css has no @media (min-width: 1024px) block").not.toBeNull();
    expect(desktop[0]).toMatch(/--header-control-height\s*:/);
    expect(desktop[0]).toMatch(/--header-gap\s*:/);
  });

  it("gives every header control its height from the token", () => {
    for (const sel of HEADER_CONTROLS) {
      const blocks = blocksFor(shell, sel);
      expect(blocks.length, `shell.css has no rule for ${sel}`).toBeGreaterThan(0);
      const heights = blocks.join("\n").match(/(?:min-)?height\s*:\s*([^;]+)/g) || [];
      expect(heights.length, `${sel} declares no height at all`).toBeGreaterThan(0);
      for (const decl of heights) {
        expect(
          decl,
          `${sel} declares a raw height ("${decl.trim()}") instead of var(--header-control-height)`
        ).toMatch(/var\(--header-control-height\)/);
      }
    }
  });

  it("gives every header control its radius from the token", () => {
    for (const sel of HEADER_CONTROLS) {
      const radii = blocksFor(shell, sel).join("\n").match(/border-radius\s*:\s*([^;]+)/g) || [];
      for (const decl of radii) {
        expect(
          decl,
          `${sel} declares a raw radius ("${decl.trim()}") instead of var(--header-control-radius)`
        ).toMatch(/var\(--header-control-radius\)/);
      }
    }
  });

  it("spaces the header from the gap token", () => {
    const header = blocksFor(shell, ".app-header").join("\n");
    expect(header).toMatch(/gap\s*:\s*var\(--header-gap\)/);
    const desktopHeader = /@media\s*\(min-width:\s*1024px\)\s*\{[\s\S]*\}/.exec(shell)?.[0] || "";
    expect(
      /\.app-header\s*\{[^}]*gap\s*:\s*(?!var\(--header-gap\))/.test(desktopHeader),
      "the desktop block re-declares .app-header's gap with a literal; override the token instead"
    ).toBe(false);
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

```bash
npm test src/styles/header-tokens.test.js
```

Expected: FAIL on "defines all three tokens on :root" — the tokens do not exist yet.

- [ ] **Step 3: Add the tokens**

In `src/styles/tokens.css`, add to the `:root` block, next to the touch tokens (around line 157):

```css
  /* Header control geometry. Every control in .app-header — the command pill,
     the segmented view tabs, the Kontext toggle and the ⋯ button — derives its
     height, radius and spacing from these three, so a new control cannot
     silently disagree with the row it joins.

     The radius is deliberately off the --radius-* scale (4/8/12). The
     segmented control's track and its buttons must share one radius (see the
     comment on .view-seg in shell.css for why the track carries no padding),
     and 9px is the value that relationship was tuned at. */
  --header-control-height: var(--touch-min);
  --header-control-radius: 9px;
  --header-gap: var(--space-sm);
```

Then in the existing `@media (min-width: 1024px)` block of the same file, add:

```css
  /* A mouse does not need a 44px target, and the desktop header is denser. */
  --header-control-height: 40px;
  --header-gap: var(--space-md);
```

If `tokens.css` has no `@media (min-width: 1024px)` block yet, create one at the end of the file with only those two declarations inside a `:root { … }`.

- [ ] **Step 4: Point the header controls at the tokens**

In `src/styles/shell.css`:

`.app-header` (line 16) — replace `gap: 0.5rem;` with `gap: var(--header-gap);`

`.cmd-pill` (lines 23-26) — replace `height: var(--touch-min);` with `height: var(--header-control-height);` and `border-radius: 9px;` with `border-radius: var(--header-control-radius);`

`.header-btn` (lines 33-38) — replace `min-width: var(--touch-min); min-height: var(--touch-min);` with `min-width: var(--header-control-height); min-height: var(--header-control-height);` and `border-radius: 8px;` with `border-radius: var(--header-control-radius);`

`.view-seg` and `.view-seg button` in the 640px block (lines 149-155) — replace both `border-radius: 9px;` with `border-radius: var(--header-control-radius);`, and `min-height: var(--touch-min);` with `min-height: var(--header-control-height);`

- [ ] **Step 5: Delete the now-redundant desktop overrides**

In the `@media (min-width: 1024px)` block of `shell.css`, these four declarations are now supplied by the token override and must go:

```css
  .app-header { padding: 1rem 1.5rem; gap: 1rem; }   /* keep padding, drop gap */
  .cmd-pill { max-width: 520px; height: 40px; }      /* keep max-width, drop height */
  .view-seg button { min-height: 40px; }             /* delete the whole rule */
  .header-btn { min-width: 40px; min-height: 40px; } /* delete the whole rule */
```

Leave the explanatory comment above them (lines 173-176) but reword its last sentence to say the tokens now enforce it rather than the rules below.

- [ ] **Step 6: Run the test to verify it passes**

```bash
npm test src/styles/header-tokens.test.js
```

Expected: PASS.

- [ ] **Step 7: Run the full suite**

```bash
npm run build && npm test
```

Expected: PASS. Watch `touch-contract.test.js` in particular — `--header-control-height` resolves to `var(--touch-min)` below 1024px, so the 44px minimum is preserved. If that suite fails, the token was hardcoded to `44px` instead of `var(--touch-min)`; use the variable.

- [ ] **Step 8: Commit**

```bash
git add src/styles/tokens.css src/styles/shell.css src/styles/header-tokens.test.js
git commit -m "feat(frontend): derive header control geometry from three tokens

.header-btn carried an 8px radius next to .cmd-pill's 9px, the desktop
block spelled 40px out three separate times, and the header gap was written
as 0.5rem, 1rem and 12px in three places. Every header control now derives
height, radius and spacing from --header-control-height,
--header-control-radius and --header-gap, so the next control added to the
row cannot disagree with it.

header-tokens.test.js fails on a raw height or radius on any of them."
```

---

## Task 3: The registry, the contract and the shell

The core. Everything after depends on it.

**Files:**
- Create: `src/workspaces/registry.js`
- Create: `src/workspaces/editor-workspace.js`
- Modify: `index.html:52-59`
- Modify: `src/components/app-shell.js` (the `VIEWS` const, `_renderHeader`, `_renderNav`, `_attach`, `setContextBadge`)
- Modify: `src/components/context-panel.js` (add `collapse()`)
- Modify: `src/components/graph-view.js` (constructor, add `mount`, rename `gv-on`)
- Modify: `src/components/timeline-view.js` (constructor, add `mount`, rename `tl-on`)
- Modify: `src/main-focus.js:33-34`, `:447-526`
- Modify: `src/styles/shell.css:50-70`
- Modify: `src/styles/view-pane-contract.test.js`
- Test: `src/workspaces/registry.test.js` (create)

**Interfaces:**

- Consumes: nothing from Tasks 1-2.
- Produces, and later tasks depend on these exact names:

```js
// src/workspaces/registry.js
export const WORKSPACES;                 // Array<{id, label, icon, load?}>
export const PANELS;                     // Array<{id, label, icon}>
export function workspaceById(id);       // → descriptor | undefined

// src/workspaces/editor-workspace.js
export class EditorWorkspace {
  constructor({ editor });               // editor: the FocusWriter instance
  mount(host);                           // → void; claims #ws-editor
  show();                                // → void
  hide();                                // → void
}

// Every lazy workspace is constructed with the same two callbacks, so nothing
// in _mount has to know which one it is building:
new Workspace({
  apiBase,
  onOpenNote: (id, { leave = false } = {}) => …,  // leave: also switch to Write
  onLeave: () => …,                               // leave without opening a note
});

// The workspace contract, implemented by EditorWorkspace, GraphView, TimelineView
mount(host)   // build DOM once and append it to host. Called at most once.
show()        // add "is-active" to the root SYNCHRONOUSLY, before any await
hide()        // remove "is-active"; release listeners and observers.
              // NEVER destroy DOM or discard state.

// main-focus.js
this._live;                              // Map<string, workspace instance>
async _mount(id);                        // → instance; memoized per id
async _setView(id);                      // unchanged signature

// AppShell
new AppShell({ onViewChange, onPanelToggle, onCommand })
```

- DOM contract: `#workspace-host` contains one `.workspace` element per mounted workspace; the visible one carries `is-active`. The editor's is `#ws-editor`. Panels are driven by `data-panel-open` on `.app-container`.

- [ ] **Step 1: Write the failing registry test**

Create `src/workspaces/registry.test.js`:

```js
import { describe, it, expect } from "vitest";
import { WORKSPACES, PANELS, workspaceById } from "./registry.js";

/**
 * The registry is DATA. A descriptor that starts describing behaviour — a
 * dependsOn list, an alsoRail flag, a capability bitmask — forces the shell to
 * learn what that field means, which is exactly the coupling the workspace
 * shell exists to remove. This test pins the allowed field set.
 */

const ALLOWED_FIELDS = new Set(["id", "label", "icon", "load"]);

describe("the workspace registry", () => {
  it("lists editor, graph and timeline", () => {
    expect(WORKSPACES.map((w) => w.id)).toEqual(["editor", "graph", "timeline"]);
  });

  it("lists Kontext as a panel, not a workspace", () => {
    expect(PANELS.map((p) => p.id)).toEqual(["context"]);
    expect(WORKSPACES.map((w) => w.id)).not.toContain("context");
  });

  it("gives every entry an id, a German label and an icon", () => {
    for (const entry of [...WORKSPACES, ...PANELS]) {
      expect(entry.id, "missing id").toBeTruthy();
      expect(entry.label, `${entry.id} has no label`).toBeTruthy();
      expect(entry.icon, `${entry.id} has no icon`).toBeTruthy();
    }
  });

  it("uses unique ids across workspaces and panels", () => {
    const ids = [...WORKSPACES, ...PANELS].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("carries no field beyond id, label, icon and load", () => {
    for (const w of WORKSPACES) {
      for (const key of Object.keys(w)) {
        expect(
          ALLOWED_FIELDS.has(key),
          `"${key}" on workspace "${w.id}" makes the descriptor describe behaviour ` +
            `rather than identity. Put it in the workspace class instead.`
        ).toBe(true);
      }
    }
  });

  it("gives every lazy workspace a load() and the boot one none", () => {
    expect(workspaceById("editor").load).toBeUndefined();
    for (const id of ["graph", "timeline"]) {
      expect(typeof workspaceById(id).load, `${id} must be lazy`).toBe("function");
    }
  });

  it("looks entries up by id", () => {
    expect(workspaceById("graph").label).toBe("Graph");
    expect(workspaceById("context"), "panels are not workspaces").toBeUndefined();
    expect(workspaceById("nope")).toBeUndefined();
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

```bash
npm test src/workspaces/registry.test.js
```

Expected: FAIL — `Cannot find module './registry.js'`.

- [ ] **Step 3: Write the registry**

Create `src/workspaces/registry.js`:

```js
/**
 * The workspace registry — pure data.
 *
 * A WORKSPACE is a place: Write, Graph, Timeline, and later Canvas, PDF,
 * Audio, Kanban, Diff. You can *be* there.
 *
 * A PANEL is an instrument that lies over a place: Kontext, and later
 * Inspector, Metadata. You cannot be in it; you use it while you are
 * somewhere. When unsure which you are building, ask: can a user *be* there?
 *
 * These descriptors carry identity only — id, label, icon, and how to load the
 * module. They must never grow behaviour fields. The moment a descriptor says
 * *what a workspace does*, the shell has to learn what that field means, and
 * the coupling this module exists to remove is back. Behaviour belongs in the
 * workspace class, which implements exactly three methods:
 *
 *   mount(host)  build DOM once, append it to host. Called at most once.
 *   show()       add "is-active" to the root, SYNCHRONOUSLY, before any await.
 *   hide()       remove it; release listeners. Never destroy DOM or state.
 *
 * `load` absent means the workspace is on the boot path. Everything else stays
 * behind import() — see the bundle budget in CLAUDE.md.
 */

export const WORKSPACES = [
  { id: "editor", label: "Schreiben", icon: "✎" },
  {
    id: "graph",
    label: "Graph",
    icon: "⟢",
    load: () => import("../components/graph-view.js").then((m) => m.GraphView),
  },
  {
    id: "timeline",
    label: "Timeline",
    icon: "▤",
    load: () => import("../components/timeline-view.js").then((m) => m.TimelineView),
  },
];

export const PANELS = [{ id: "context", label: "Kontext", icon: "⊟" }];

export function workspaceById(id) {
  return WORKSPACES.find((w) => w.id === id);
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
npm test src/workspaces/registry.test.js
```

Expected: PASS.

- [ ] **Step 5: Commit the registry alone**

```bash
git add src/workspaces/registry.js src/workspaces/registry.test.js
git commit -m "feat(frontend): add the workspace registry as pure data

Workspace identity lived in three places at once — the VIEWS array, the
if/else in _setView, and per-id CSS rules — so adding one meant editing all
three, and getting one wrong produced a tab that highlights but shows
nothing, with no error.

The registry is the single list. It carries identity only; registry.test.js
fails on any field beyond id/label/icon/load, because a descriptor that
describes behaviour puts the coupling straight back."
```

- [ ] **Step 6: Give the two lazy views a real `mount(host)`**

Both classes build their DOM in the constructor today. Split that so construction is cheap and mounting is explicit and testable.

In `src/components/graph-view.js`, change the constructor's last two lines from:

```js
    this._injectStyles();
    this._build();
  }
```

to:

```js
    this.host = null;
  }

  /** Workspace contract: build DOM once and append it to `host`.
   *  Split out of the constructor so construction is cheap and the contract
   *  is a method the guard can assert on. */
  mount(host) {
    this.host = host;
    this._injectStyles();
    this._build();
  }
```

and remove `host` from the destructured constructor options plus the `this.host = host;` line above it. Add `onLeave = null` to the destructured options while you are there — Graph accepts it for uniformity and never calls it. Do the identical `mount()` change in `src/components/timeline-view.js` (its `onLeave` handling is Step 7b).

- [ ] **Step 7: Rename the active-state classes**

The shell now owns visibility through one class name. In `src/components/graph-view.js`:

- In `_build()`, change the root's class from `gv-overlay` to `gv-overlay workspace`.
- In the injected CSS, change `.gv-overlay.gv-on{display:flex}` to `.gv-overlay.is-active{display:flex}`.
- In `show()`, change `this.overlay.classList.add("gv-on")` to `.add("is-active")`.
- In `hide()`, change `.remove("gv-on")` to `.remove("is-active")`.

Do the identical change in `src/components/timeline-view.js` (`tl-overlay` / `tl-on`).

Leave `.gv-overlay`/`.tl-overlay` themselves alone — they still carry `position: absolute; inset: 0` and must keep it.

- [ ] **Step 7b: Give TimelineView the `onLeave` callback**

`main-focus.js` currently reaches into the instance after construction (`view.onClose = () => this._setView('editor')`), which the generic `_mount` will not do. Make it a constructor option instead.

In `src/components/timeline-view.js`, change the constructor signature to accept it and drop the post-hoc assignment:

```js
  constructor({ apiBase = "", onOpenNote = null, onLeave = null } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;
    /** Called when Escape leaves the view. Not a close button — the view is
     *  left by picking another tab; Escape is a shortcut for that. */
    this.onClose = onLeave;
```

At line 452, the Escape handler no longer hides itself — `_setView` does that for whichever workspace is leaving:

```js
      this.onClose?.();
```

At the two `onOpenNote` call sites (lines 395 and 919), ask to leave as well, because opening a note from the timeline means "take me there":

```js
      if (item) this.onOpenNote?.(item.dataset.id, { leave: true });
```

```js
    if (choice === "open") this.onOpenNote?.(id, { leave: true });
```

**Do not** make the same change in `graph-view.js`. Its `onOpenNote` stays a plain one-argument call: clicking a node loads the note behind the scenes and re-centres the ego graph on it (`graph-view.js:597`), and switching away would destroy the thing the user is looking at. Graph accepts `onLeave` in its constructor signature for uniformity but does not call it.

- [ ] **Step 8: Write the editor workspace adapter**

Create `src/workspaces/editor-workspace.js`:

```js
/**
 * The editor as a workspace.
 *
 * The editor is the boot core — it is never lazy and its DOM exists before any
 * view switch happens. But it is *treated* identically to Graph and Timeline,
 * because a shell that gives the other workspaces an architecture while
 * keeping the editor a special case leaves the special case at the centre.
 *
 * This adapter is deliberately thin. It owns no state; the FocusWriter does.
 */
export class EditorWorkspace {
  constructor({ editor }) {
    this.editor = editor;
    this.root = null;
  }

  /** #ws-editor already exists in index.html — the FocusWriter mounted into it
   *  during boot, before any workspace switch. `host` is asserted rather than
   *  used so a future move of that element fails loudly here instead of
   *  silently rendering nothing. */
  mount(host) {
    this.root = host.querySelector("#ws-editor");
    if (!this.root) throw new Error("EditorWorkspace: #ws-editor not found in the workspace host");
  }

  show() {
    this.root.classList.add("is-active");
    this.editor?.focus?.();
  }

  hide() {
    this.root.classList.remove("is-active");
  }
}
```

- [ ] **Step 9: Restructure the workspace host in index.html**

Replace the `.editor-area` block (currently lines 52-59) with:

```html
    <div class="editor-area">
      <!-- Every workspace mounts into this one host and is shown by the
           `is-active` class. There is no per-workspace container and no
           per-id CSS rule, which is what lets a new workspace be a registry
           descriptor plus a class and nothing else. -->
      <div id="workspace-host">
        <div class="workspace is-active" id="ws-editor"></div>
      </div>
      <!-- Kontext is a panel, not a workspace: an instrument that lies over
           whichever workspace is current, driven by data-panel-open. -->
      <div id="context-panel-container"></div>
    </div>
```

- [ ] **Step 10: Point the FocusWriter at the renamed container**

In `src/main-focus.js:34`, change `containerId: 'focus-writer-container'` to `containerId: 'ws-editor'`. In `src/components/focus-writer.js:58`, change the default from `"focus-writer-container"` to `"ws-editor"`.

- [ ] **Step 11: Replace the per-id CSS with two rules**

In `src/styles/shell.css`, replace the whole "View area" section (currently lines 49-70) with:

```css
/* ---------- Workspace host ---------- */
/* Every workspace lives here and is shown by `is-active`. Two rules, no ids:
   a new workspace is a registry descriptor plus a class that implements
   mount/show/hide, and nothing in this file changes.

   position: relative is load-bearing. Graph and Timeline position their roots
   `absolute; inset: 0`, and without a containing block here they would resolve
   against the viewport — i.e. go full-screen again, which is the exact overlay
   pattern this architecture removed. */
.editor-area { flex: 1; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }
#workspace-host { position: relative; flex: 1; min-width: 0; min-height: 0; overflow: hidden; }
#workspace-host > .workspace { display: none; }
#workspace-host > .workspace.is-active { display: flex; flex-direction: column; min-height: 0; }

/* Phone: Kontext is a full-bleed panel over the current workspace. Because it
   keys on data-panel-open rather than the active workspace, it now opens over
   Graph and Timeline too, not only over the editor. */
#context-panel-container { display: none; flex: 1; min-height: 0; overflow: hidden; }
[data-panel-open="context"] #context-panel-container { display: block; }
[data-panel-open="context"] #workspace-host { display: none; }
```

Then in the `@media (min-width: 640px)` block, replace the line

```css
  [data-view-active="context"] #focus-writer-container { display: flex; }
```

with

```css
  /* From tablet up Kontext is a rail beside the workspace, not instead of it. */
  [data-panel-open="context"] #workspace-host { display: block; }
```

- [ ] **Step 12: Render the shell from the registry**

In `src/components/app-shell.js`, delete the local `VIEWS` const (lines 11-16) and import instead:

```js
import { WORKSPACES, PANELS } from "../workspaces/registry.js";
```

Change the constructor signature to accept a third callback:

```js
  constructor({ onViewChange = () => {}, onPanelToggle = () => {}, onCommand = () => {} } = {}) {
    this.onViewChange = onViewChange;
    this.onPanelToggle = onPanelToggle;
    this.onCommand = onCommand;
```

In `_renderHeader()`, the segmented control iterates workspaces with no filter — the `.filter((v) => v.id !== "context")` disappears because Kontext is no longer in the list:

```js
      <div class="view-seg" id="viewSeg" role="tablist">
        ${WORKSPACES.map(
          (w) => `<button role="tab" data-view="${w.id}" aria-label="${w.label}">${w.icon} ${w.label}</button>`
        ).join("")}
      </div>
```

In `_renderNav()`, workspaces and panels both get an item, distinguished by attribute:

```js
  _renderNav() {
    this.nav.setAttribute("aria-label", "Hauptnavigation");
    const item = (e, attr) => `
      <button class="nav-item" ${attr}="${e.id}"${e.id === this._view ? ' aria-current="page"' : ""}>
        <span class="nav-icon" aria-hidden="true">${e.icon}</span>
        <span class="nav-label">${e.label}</span>
        ${attr === "data-panel" ? '<span class="nav-badge" hidden>0</span>' : ""}
      </button>`;
    this.nav.innerHTML =
      WORKSPACES.map((w) => item(w, "data-view")).join("") +
      PANELS.map((p) => item(p, "data-panel")).join("");
  }
```

In `_attach()`, route the two kinds of item to the two callbacks:

```js
  _attach() {
    const activate = (e) => {
      const panelBtn = e.target.closest("[data-panel]");
      if (panelBtn) { this.onPanelToggle(panelBtn.dataset.panel); return; }
      const btn = e.target.closest("[data-view]");
      if (!btn) return;
      const view = btn.dataset.view;
      if (view === this._view) return;
      this.setView(view);
      this.onViewChange(view);
    };
    this.nav.addEventListener("click", activate);
    this.header.querySelector("#viewSeg").addEventListener("click", activate);
    this.header.querySelector("#shellMore").addEventListener("click", () => this._openMoreSheet());
  }
```

In `setContextBadge()`, change the selector from `'[data-view="context"] .nav-badge'` to `'[data-panel="context"] .nav-badge'`.

`setView()` is unchanged — it already iterates `[data-view]` generically.

- [ ] **Step 13: Replace the dispatch in main-focus.js**

In `src/main-focus.js`, add the import:

```js
import { WORKSPACES, workspaceById } from './workspaces/registry.js';
import { EditorWorkspace } from './workspaces/editor-workspace.js';
```

Replace `_viewHost()`, `_loadGraphView()`, `_loadTimelineView()` and `_setView()` (currently lines 447-526) with:

```js
  /** The one host every workspace mounts into. */
  _workspaceHost() {
    return document.getElementById('workspace-host');
  }

  /**
   * Build a workspace on first use, then hand back the same instance forever.
   * The promise — not the instance — is memoized, so two switches racing each
   * other during the import share one construction.
   *
   * Nothing here knows which workspace it is building. That is the point: a new
   * one is a registry descriptor plus a class, and this method does not change.
   */
  async _mount(id) {
    if (this._mounting.has(id)) return this._mounting.get(id);

    const descriptor = workspaceById(id);
    if (!descriptor) return null;

    const promise = (async () => {
      let instance;
      if (id === 'editor') {
        instance = new EditorWorkspace({ editor: this.editor });
      } else {
        const Workspace = await descriptor.load();
        instance = new Workspace({
          apiBase: this._apiBase(),
          // Both callbacks are the same for every workspace; each one decides
          // for itself what it wants. Timeline opens a note and leaves; Graph
          // opens one and stays, because clicking a node re-centres the ego
          // graph rather than navigating away. Encoding that difference here
          // would mean branching on the id.
          onOpenNote: (noteId, { leave = false } = {}) => {
            this.loadNote(noteId);
            if (leave) this._setView('editor');
          },
          onLeave: () => this._setView('editor'),
        });
      }
      instance.mount(this._workspaceHost());
      this._live.set(id, instance);
      window[`${id}Workspace`] = instance; // debug handle, not a state store
      return instance;
    })();

    this._mounting.set(id, promise);
    return promise;
  }

  /**
   * Switch workspaces. Async only because a workspace may still be importing;
   * every caller fires and forgets.
   *
   * There is no branch on `id` here, and there must never be one. Passing an id
   * as a value is navigation; comparing it against a literal is coupling, and
   * workspace-contract.test.js fails on the second.
   */
  async _setView(id) {
    this._activeView = id;
    this.shell.setView(id);
    this.root.setAttribute('data-view-active', id);
    this.root.removeAttribute('data-panel-open');

    for (const w of WORKSPACES) if (w.id !== id) this._live.get(w.id)?.hide();

    const ws = await this._mount(id);
    // Guards the await: switching away while a chunk is still in flight must
    // not pop that workspace open on top of the one the user chose instead.
    if (this._activeView !== id) return;
    ws?.show();
  }

  /** Panels lie over the current workspace and never replace it. */
  _togglePanel(id) {
    const open = this.root.getAttribute('data-panel-open') === id;
    if (open) { this.root.removeAttribute('data-panel-open'); this.contextPanel?.collapse(); }
    else { this.root.setAttribute('data-panel-open', id); this.contextPanel?.expand(); }
  }
```

`ContextPanel` has `expand()` and `toggleCollapse()` but **no `collapse()`** — add one in `src/components/context-panel.js`, directly below `expand()` (line 1561), mirroring it exactly. Writing `this.contextPanel?.collapse?.()` instead would have been silent: the panel attribute would clear while the desktop rail stayed open, which is precisely the class of bug the guards in this pass exist for.

```js
  collapse() {
    this.isCollapsed = true;
    try { localStorage.setItem("ctx_rail_collapsed", "1"); } catch (_) {}
    this.applyRailState();
  }
```

Also point the header's Kontext button at the same path, so the button and the nav item cannot disagree. In the `FocusWriterApp` constructor, replace

```js
    document.getElementById('toggleRail')?.addEventListener('click', () => this.contextPanel?.toggleCollapse());
```

with

```js
    document.getElementById('toggleRail')?.addEventListener('click', () => this._togglePanel('context'));
```

The `EditorWorkspace` branch above is the one permitted `id` comparison in the codebase, because it is construction, not behaviour — and it is inside `_mount`, not `_setView`. Task 6's guard scopes itself to `_setView` for exactly this reason.

- [ ] **Step 14: Initialise the new fields and wire the shell**

In the `FocusWriterApp` constructor, add near `this.currentEditingNoteId = null;`:

```js
    this._live = new Map();      // id -> workspace instance
    this._mounting = new Map();  // id -> Promise<instance>
    this._activeView = 'editor';
    this.root = document.querySelector('.app-container');
```

and change the `AppShell` construction to pass the new callback:

```js
    this.shell = new AppShell({
      onViewChange: (view) => this._setView(view),
      onPanelToggle: (id) => this._togglePanel(id),
      onCommand: (id) => this._runShellCommand(id),
    });
```

Then mount the editor workspace immediately after the shell exists, so `#ws-editor` is a live workspace from boot:

```js
    this._mount('editor');
```

- [ ] **Step 15: Retarget the view-pane contract test**

In `src/styles/view-pane-contract.test.js`:

- Replace every `#view-container` with `#workspace-host` (the `index.html` assertion, the `position: relative` assertion).
- Replace the "swaps the editor out for the pane on both view tabs" test — per-id rules no longer exist — with:

```js
  it("shows workspaces by class, with no per-id rule", () => {
    expect(shellCss).toMatch(/#workspace-host\s*>\s*\.workspace\s*\{[^}]*display:\s*none/);
    expect(shellCss).toMatch(/#workspace-host\s*>\s*\.workspace\.is-active\s*\{[^}]*display:\s*flex/);
    for (const id of ["editor", "graph", "timeline"]) {
      expect(
        shellCss,
        `shell.css still has a [data-view-active="${id}"] rule — visibility is the ` +
          `is-active class's job, and a per-id rule is what a new workspace would ` +
          `have to remember to add`
      ).not.toMatch(new RegExp(`\\[data-view-active="${id}"\\]`));
    }
  });
```

- Update the `rootClass` loop's regex from `gv-on`/`tl-on` to `is-active` where it appears, and update the header comment's reference to `#view-container`.

- [ ] **Step 16: Fix the app-shell test's context selector**

`src/components/app-shell.test.js` has two tests using `'#bottomNav [data-view="context"] .nav-badge'`. Change both to `'#bottomNav [data-panel="context"] .nav-badge'`. The "renders one nav item per view" count is unchanged — three workspaces plus one panel is still four items — but change its selector to `#bottomNav .nav-item` so it counts items rather than `[data-view]` attributes.

- [ ] **Step 17: Run the full suite**

```bash
npm run build && npm test
```

Expected: PASS. Two failures are likely and both are your own doing:
- `bundle-budget.test.js` failing means `registry.js`'s `import()` calls got hoisted into a static import somewhere — check that `main-focus.js` imports `registry.js` (cheap, data only) but never `graph-view.js` or `timeline-view.js` directly.
- `doc-truth.test.js` failing is expected and is fixed in Task 6, not here. If it is the only failure, proceed.

- [ ] **Step 18: Verify by hand in the browser**

```bash
npm run dev
```

Check, at desktop width: the three tabs switch Write → Graph → Timeline with the header and Kontext rail staying put; the Kontext button still collapses and expands the rail; the bottom nav appears below 640px with four items; on phone, tapping Kontext while Graph is open shows Kontext over the graph (this is new — it previously only worked over the editor).

- [ ] **Step 19: Commit**

```bash
git add index.html src/workspaces src/components/app-shell.js src/components/app-shell.test.js \
        src/components/graph-view.js src/components/timeline-view.js src/main-focus.js \
        src/styles/shell.css src/styles/view-pane-contract.test.js src/components/focus-writer.js \
        src/components/context-panel.js
git commit -m "refactor(frontend): make the shell a workspace shell

_setView was a four-branch if/else over view ids, the tab list was a second
copy of those ids in app-shell.js, and shell.css held a third as per-id
visibility rules. Adding a workspace meant editing all three.

Now: the registry lists workspaces, every workspace implements
mount/show/hide, and _setView iterates. Six per-id CSS rules collapse to two
id-agnostic ones against .workspace/.is-active, and #focus-writer-container
plus #view-container merge into #workspace-host.

The editor gets the same treatment via a thin EditorWorkspace adapter. It is
not lazy — it is the boot core — but a shell that architects Graph and
Timeline while keeping the editor special leaves the special case at the
centre.

Kontext leaves the workspace list and becomes the first panel: an instrument
that lies over a place rather than a place. Because it keys on
data-panel-open instead of the active view, it now opens over Graph and
Timeline too, not only over the editor."
```

---

## Task 4: State preservation

**Files:**
- Modify: `src/components/graph-view.js` (constructor, `show`, `_loadEgo`, the zoom handler, `_setTypeFilter`, `_openNodeSheet`)
- Modify: `src/components/timeline-view.js` (constructor, `show`, and every `_zoomT`/`_brushRange` reference)
- Modify: `src/main-focus.js` (dispatch the two events)
- Test: `src/workspaces/workspace-state.test.js` (create)

**Interfaces:**
- Consumes: `mount`/`show`/`hide` from Task 3.
- Produces:

```js
// GraphView
this.state = { camera: d3.zoomIdentity, selectedId: null, typeFilter: null };
this._stale;                    // boolean
// TimelineView — the EXISTING this.state gains two fields
this.state = { q, tag, intent, dateField, zoomT, brushRange };

// window events dispatched by main-focus.js
"agentic:note-current"          // the note being edited changed
"agentic:note-saved"            // any note was written
```

**Background.** Graph is an ego graph *centred on the current note*, so it goes stale when the current note changes and when anything is saved. Timeline goes stale only on save. Today `GraphView.show()` unconditionally re-runs `_loadEgo()`, discarding camera and selection; `TimelineView.show()` unconditionally refetches. Both must become: show instantly, revalidate only if something invalidated them.

`TimelineView` already has `this.state` — it holds the four filter fields. Extend it; do not create a second object.

- [ ] **Step 1: Write the failing test**

Create `src/workspaces/workspace-state.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * "Switching tabs feels instantaneous" is a property with no failing symptom:
 * a workspace that refetches on every show still works, it just costs a round
 * trip and silently drops the camera the user placed. Both regressed exactly
 * that way before — GraphView.show() called _loadEgo() unconditionally.
 *
 * Two rules, both source-level because there is no way to observe them at
 * runtime in jsdom without a d3 canvas and a live API:
 *
 * 1. show() adds is-active before its first await. That IS the instant switch.
 * 2. User state lives in one named `state` object on the instance — not in
 *    loose fields, not in the DOM, not on window.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const stripComments = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

/** Body of `name`'s method declaration, braces counted. */
function methodBody(src, name) {
  const head = new RegExp(`(?:async\\s+)?${name}\\s*\\([^)]*\\)\\s*\\{`).exec(src);
  if (!head) throw new Error(`no ${name}() found`);
  const open = src.indexOf("{", head.index);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === "{") depth++;
    else if (src[i] === "}" && --depth === 0) return src.slice(open + 1, i);
  }
  throw new Error(`unbalanced braces in ${name}()`);
}

const VIEWS = [
  ["src/components/graph-view.js", "GraphView"],
  ["src/components/timeline-view.js", "TimelineView"],
];

describe("workspaces show instantly and keep their own state", () => {
  for (const [file, name] of VIEWS) {
    describe(name, () => {
      const src = stripComments(read(file));

      it("adds is-active before its first await", () => {
        const body = methodBody(src, "show");
        const activate = body.indexOf('classList.add("is-active")');
        expect(activate, "show() never adds is-active").toBeGreaterThan(-1);
        const firstAwait = body.indexOf("await");
        if (firstAwait > -1) {
          expect(
            activate,
            "show() awaits before revealing the workspace, so the switch waits on the " +
              "network instead of being a class toggle"
          ).toBeLessThan(firstAwait);
        }
      });

      it("revalidates only when something invalidated it", () => {
        const body = methodBody(src, "show");
        expect(
          body,
          "show() must gate its refetch on the stale flag — an unconditional reload " +
            "is a round trip on every single tab switch"
        ).toMatch(/this\._stale/);
      });

      it("subscribes itself to its own staleness signals", () => {
        expect(
          src,
          `${name} must decide for itself what invalidates it. A dependsOn field in the ` +
            `registry would make the shell responsible for knowing.`
        ).toMatch(/addEventListener\(\s*["']agentic:note-/);
      });

      it("keeps user state in one named state object", () => {
        expect(src).toMatch(/this\.state\s*=\s*\{/);
      });

      it("keeps no user state on window", () => {
        expect(
          src,
          "window is a debug handle for the instance, never a state store"
        ).not.toMatch(/window\.\w*[Ss]tate\s*=/);
      });
    });
  }

  it("GraphView tracks camera, selection and filter", () => {
    const src = read("src/components/graph-view.js");
    for (const key of ["camera", "selectedId", "typeFilter"]) {
      expect(src, `GraphView.state has no ${key}`).toMatch(new RegExp(`state\\.${key}`));
    }
  });

  it("TimelineView tracks zoom and brush in the same state object", () => {
    const src = read("src/components/timeline-view.js");
    for (const key of ["zoomT", "brushRange"]) {
      expect(src, `TimelineView.state has no ${key}`).toMatch(new RegExp(`state\\.${key}`));
    }
    expect(
      src,
      "_zoomT/_brushRange are loose fields; fold them into the existing this.state"
    ).not.toMatch(/this\._zoomT|this\._brushRange/);
  });

  it("main-focus dispatches both staleness events", () => {
    const src = read("src/main-focus.js");
    expect(src).toMatch(/agentic:note-current/);
    expect(src).toMatch(/agentic:note-saved/);
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

```bash
npm test src/workspaces/workspace-state.test.js
```

Expected: FAIL — `show()` has no `_stale` gate in either view.

- [ ] **Step 3: Dispatch the two events from main-focus.js**

In `src/main-focus.js`, add a helper next to `_apiBase()`:

```js
  /** Staleness signals. Workspaces subscribe to these themselves; nothing here
   *  knows or cares who is listening, which is what keeps the registry data. */
  _signal(name) {
    window.dispatchEvent(new CustomEvent(`agentic:${name}`));
  }
```

Call `this._signal('note-current')` at both places that assign `this.currentEditingNoteId` (currently lines 160, 289) and at the one that clears it (line 265). Call `this._signal('note-saved')` immediately after the successful save's `this._setSave('saved')` (line 164).

- [ ] **Step 4: Give GraphView its state and its subscription**

In `src/components/graph-view.js`, replace the constructor fields `this.centerId = null; this._typeFilter = null;` with:

```js
    /** User state — the camera the user placed, the node they picked, the edge
     *  type they filtered to. It survives every workspace switch, which is why
     *  it lives on the instance and not in the DOM or a global. */
    this.state = { camera: null, selectedId: null, typeFilter: null };
    this.centerId = null;
    this._stale = false;

    // The ego graph is centred on the current note, so it goes stale both when
    // that note changes and when anything is written. It subscribes itself:
    // a dependsOn field in the registry would make the shell responsible for
    // knowing what invalidates a graph.
    for (const ev of ["agentic:note-current", "agentic:note-saved"]) {
      window.addEventListener(ev, () => { this._stale = true; });
    }
```

Replace every remaining `this._typeFilter` with `this.state.typeFilter` (lines 419, 426, 492, 527, 533, and the reset inside `_loadEgo`).

In the zoom handler inside `mount()`, record the camera:

```js
    this.zoom = d3.zoom().scaleExtent([0.15, 4]).on("zoom", (ev) => {
      this.viewport.attr("transform", ev.transform);
      this.state.camera = ev.transform;
    });
```

In `_openNodeSheet(node)`, record the selection as its first statement:

```js
    this.state.selectedId = node.id;
```

- [ ] **Step 5: Make GraphView.show() instant**

Replace `show()` with:

```js
  async show(noteId) {
    this.overlay.classList.add("is-active");   // synchronous — this IS the switch

    if (!noteId) {
      this._showHint("Keine Notiz geöffnet — öffne oder speichere zuerst eine Notiz.");
      this._hidePanels();
      return;
    }

    // Already showing this note's neighbourhood and nothing has invalidated it:
    // no network, no re-layout, camera and selection exactly where they were.
    if (this.centerId === noteId && !this._stale) return;

    this._stale = false;
    await this._loadEgo(noteId);
    this._restoreCamera();
  }

  /** Put the user's camera back after a reload replaced the SVG contents.
   *  A fresh graph with no camera yet keeps _loadEgo's own centering. */
  _restoreCamera() {
    if (!this.state.camera) return;
    this.svg.call(this.zoom.transform, this.state.camera);
  }
```

In `_loadEgo()`, change the filter reset from `this._typeFilter = null;` to `this.state.typeFilter = null;` and leave everything else alone.

- [ ] **Step 6: Fold TimelineView's loose fields into state**

In `src/components/timeline-view.js`, extend the existing state object and add the subscription:

```js
    // Filters, plus the two view fields that used to be loose (_zoomT,
    // _brushRange). All of it is user state: it survives every workspace
    // switch, so it lives in one named object on the instance.
    this.state = {
      q: "", tag: "", intent: "", dateField: "created",
      zoomT: d3.zoomIdentity,
      brushRange: null,   // [Date, Date] explicit selection, or null
    };
    this._stale = false;

    // The timeline lists notes by date, so a write invalidates it. Which note
    // is being edited does not.
    window.addEventListener("agentic:note-saved", () => { this._stale = true; });
```

Delete the two old field initialisations (`this._brushRange = null;`, `this._zoomT = d3.zoomIdentity;`) and their comments, then replace every `this._brushRange` with `this.state.brushRange` and every `this._zoomT` with `this.state.zoomT` throughout the file (`_brushRange` at lines 601, 656, 670, 702, 704, 706, 711, 744, 753, 763; `_zoomT` wherever it appears, including the `keepView` reset at line 545).

- [ ] **Step 7: Make TimelineView.show() instant**

Replace `show()` with:

```js
  async show() {
    this.overlay.classList.add("is-active");   // synchronous — this IS the switch
    document.addEventListener("keydown", this._escHandler);
    window.addEventListener("resize", this._resizeHandler);
    this._paneObserver?.observe(this.chartEl);

    if (!this._loadedOnce) {
      this._loadedOnce = true;
      this._stale = false;
      this._loadFacets();                        // fire-and-forget
      await this._reloadAll({ keepView: false });
      return;
    }

    // Nothing was written while we were away: no round trip, and the zoom and
    // brush the user left behind are still on screen.
    if (!this._stale) return;
    this._stale = false;
    await this._reloadAll({ keepView: true });
  }
```

- [ ] **Step 8: Run the test to verify it passes**

```bash
npm test src/workspaces/workspace-state.test.js
```

Expected: PASS.

- [ ] **Step 9: Run the existing timeline suite**

```bash
npm test src/components/timeline-view.test.js
```

Expected: PASS. If it fails on `_brushRange` or `_zoomT`, the test reads those fields directly — update it to `state.brushRange` / `state.zoomT`; the rename is the point of the task, not a regression.

- [ ] **Step 10: Verify instant switching by hand**

```bash
npm run dev
```

With DevTools' Network tab open and filtered to `Fetch/XHR`: open a note, switch to Graph, pan and zoom the graph and tap a node, switch to Timeline, drag a brush selection, switch back to Graph. **Expected: no new requests on the second visit to either**, the graph camera and node selection are exactly where you left them, and the timeline brush is unchanged. Then save an edit in Write and switch to Timeline — that one *does* refetch, and the brush survives it.

- [ ] **Step 11: Run the full suite and commit**

```bash
npm run build && npm test
git add src/components/graph-view.js src/components/timeline-view.js src/main-focus.js \
        src/workspaces/workspace-state.test.js src/components/timeline-view.test.js
git commit -m "feat(frontend): preserve workspace state across switches

GraphView.show() re-ran _loadEgo() every time, so the camera the user placed
and the node they picked were discarded on every visit. TimelineView.show()
refetched unconditionally.

Both now add is-active synchronously — that is the whole of \"switching feels
instantaneous\" — and refetch only when something actually invalidated them.
Each subscribes itself to the agentic:note-* events it cares about: graph to
both, timeline to saves only. The shell dispatches and knows no listeners,
so the registry stays data.

User state moves into one named state object per instance. TimelineView's
_zoomT and _brushRange were loose fields beside a this.state that already
held the filters; they join it."
```

---

## Task 5: Palette navigation from the registry

**Files:**
- Modify: `src/main-focus.js:587-603` (`_buildCommands`)
- Test: `src/workspaces/palette-navigation.test.js` (create)

**Interfaces:**
- Consumes: `WORKSPACES`, `PANELS` from Task 3; `_setView`, `_togglePanel` from Task 3.
- Produces: nothing later tasks depend on.

**Background.** `main-focus.js:595` calls `window.knowledgeGraphExplorer`, deleted in `f634c7a` — it has been falling through to a "not available" toast ever since. There is no Write command and no Kontext command. Generating navigation from the registry fixes all three at once and means a future workspace gets a palette command for free.

- [ ] **Step 1: Write the failing test**

Create `src/workspaces/palette-navigation.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { WORKSPACES, PANELS } from "./registry.js";

/**
 * The Command Palette is meant to become the primary way to move around, with
 * tabs as convenient secondary navigation. That only holds if a new workspace
 * appears in the palette without anyone remembering to add it — which means
 * the commands are generated from the registry, not hand-listed.
 *
 * The hand-listed version rotted exactly as predicted: its Graph entry pointed
 * at window.knowledgeGraphExplorer for months after f634c7a deleted it.
 */

const src = readFileSync(resolve(process.cwd(), "src/main-focus.js"), "utf8");

describe("palette navigation", () => {
  it("generates a command per workspace instead of listing them", () => {
    expect(
      src,
      "_buildCommands must map over WORKSPACES — a hand-written entry per workspace " +
        "is what left a command pointing at deleted code"
    ).toMatch(/WORKSPACES\.map\(/);
  });

  it("generates a command per panel", () => {
    expect(src).toMatch(/PANELS\.map\(/);
  });

  it("references no deleted global", () => {
    expect(
      src,
      "knowledgeGraphExplorer was deleted in f634c7a; the command that calls it has " +
        "been falling through to a toast ever since"
    ).not.toMatch(/knowledgeGraphExplorer/);
  });

  it("covers every registry entry once the generators run", () => {
    // The generated titles are the registry labels, so the registry is the
    // whole inventory. This asserts the inventory is what we think it is,
    // which is what makes the two .map assertions above meaningful.
    expect(WORKSPACES.map((w) => w.label)).toEqual(["Schreiben", "Graph", "Timeline"]);
    expect(PANELS.map((p) => p.label)).toEqual(["Kontext"]);
  });

  it("keeps the hand-written action commands", () => {
    for (const title of ["Neue Notiz", "Notiz speichern"]) {
      expect(src, `the "${title}" action command went missing`).toContain(title);
    }
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

```bash
npm test src/workspaces/palette-navigation.test.js
```

Expected: FAIL on "generates a command per workspace" and on "references no deleted global".

- [ ] **Step 3: Generate the navigation commands**

In `src/main-focus.js`, add `PANELS` to the registry import from Task 3, then replace the seven hand-written `group: 'Navigation'` entries in `_buildCommands()` with:

```js
  // Static commands for the palette. Navigation is generated from the registry,
  // so a new workspace gets its command the same way it gets its tab — by
  // existing. The hand-written version's Graph entry pointed at a global that
  // f634c7a deleted, and nothing noticed for months.
  _buildCommands() {
    return [
      ...WORKSPACES.map((w) => ({
        group: 'Navigation', icon: w.icon, title: w.label, run: () => this._setView(w.id),
      })),
      ...PANELS.map((p) => ({
        group: 'Navigation', icon: p.icon, title: `${p.label} ein/aus`, run: () => this._togglePanel(p.id),
      })),
      { group: 'Navigation', icon: '🔎', title: 'Suche fokussieren', run: () => this.focusSearch() },
      { group: 'Navigation', icon: '←', title: 'Zurück', run: () => this._goBack() },
      { group: 'Navigation', icon: '→', title: 'Vorwärts', run: () => this._goForward() },
      { group: 'Aktionen', icon: '＋', title: 'Neue Notiz', hint: '⌘N', run: () => this.newNote() },
      { group: 'Aktionen', icon: '💾', title: 'Notiz speichern', hint: '⌘S', run: () => this.saveNote() },
      { group: 'Aktionen', icon: '🧩', title: 'KB-Edges für aktuelle Notiz bauen', run: () => this._buildEdgesForCurrent() },
      { group: 'Aktionen', icon: '🔄', title: 'Clustering neu berechnen', run: () => this._refreshClustering() },
    ];
  }
```

The old `'Editor fokussieren'` entry is gone: `Schreiben` is generated and does strictly more (it switches to the workspace *and* focuses, via `EditorWorkspace.show()`). The old `'Kontext-Leiste ein/aus'` entry is replaced by the generated panel command. If `toast` is now unused in `main-focus.js`, remove its import — `bundle-budget.test.js` will not catch a dead import, but a linter will and a reader certainly does.

- [ ] **Step 4: Run the test to verify it passes**

```bash
npm test src/workspaces/palette-navigation.test.js
```

Expected: PASS.

- [ ] **Step 5: Verify by hand**

```bash
npm run dev
```

Press `⌘K`. Under **Navigation** you should see: Schreiben, Graph, Timeline, Kontext ein/aus, Suche fokussieren, Zurück, Vorwärts. Run **Graph** — it must open the Graph workspace, not show a "not available" toast. Run **Schreiben** — it must switch back and put the caret in the editor.

- [ ] **Step 6: Run the full suite and commit**

```bash
npm run build && npm test
git add src/main-focus.js src/workspaces/palette-navigation.test.js
git commit -m "feat(frontend): generate palette navigation from the registry

The hand-written navigation list had rotted: its Graph command called
window.knowledgeGraphExplorer, deleted in f634c7a, and had been falling
through to a \"not available\" toast ever since. There was no command to
reach Write, and none to reach Kontext.

Navigation commands are now mapped from WORKSPACES and PANELS, so a new
workspace gets its palette entry the same way it gets its tab — by existing.
Hand-written action commands are untouched."
```

---

## Task 6: Guards and documentation

**Files:**
- Create: `src/workspaces/workspace-contract.test.js`
- Create: `src/styles/overlay-policy.test.js`
- Create: `src/styles/shell-scroll.test.js`
- Modify: `frontend/CLAUDE.md`

**Interfaces:**
- Consumes: everything from Tasks 1-5.
- Produces: nothing.

- [ ] **Step 1: Write the contract guard**

Create `src/workspaces/workspace-contract.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { WORKSPACES } from "./registry.js";

/**
 * The architecture test. Everything else in this pass is in service of one
 * claim: adding a workspace costs a registry descriptor and a class, and
 * touches no shell file. Nothing errors when that stops being true — the shell
 * just quietly grows a second place that has to know about workspaces, which is
 * the state this refactor started from.
 *
 * The line this draws: IDs as data are fine. `setView("graph")` is navigation,
 * `data-view-active="graph"` is state. What is not fine is `if (id === "graph")`
 * in the shell — that is a behaviour branch, and every one of them is a place a
 * new workspace has to be remembered.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const stripComments = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

const mainFocus = stripComments(read("src/main-focus.js"));
const appShell = stripComments(read("src/components/app-shell.js"));
const shellCss = stripComments(read("src/styles/shell.css"));

const WORKSPACE_IDS = WORKSPACES.map((w) => w.id);

/** Body of `name`'s method declaration, braces counted. */
function methodBody(src, name) {
  const head = new RegExp(`(?:async\\s+)?${name}\\s*\\([^)]*\\)\\s*\\{`).exec(src);
  if (!head) throw new Error(`no ${name}() found`);
  const open = src.indexOf("{", head.index);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === "{") depth++;
    else if (src[i] === "}" && --depth === 0) return src.slice(open + 1, i);
  }
  throw new Error(`unbalanced braces in ${name}()`);
}

describe("the workspace contract", () => {
  it("gives every workspace class mount, show and hide", async () => {
    for (const w of WORKSPACES) {
      // Resolve through the descriptor's own load(), never by rebuilding a
      // path from the id — a convention the registry does not enforce would
      // make this guard pass or fail for the wrong reason.
      const Cls = w.load ? await w.load() : (await import("./editor-workspace.js")).EditorWorkspace;
      expect(Cls, `${w.id} resolves to no class`).toBeTruthy();
      for (const method of ["mount", "show", "hide"]) {
        expect(
          typeof Cls.prototype[method],
          `${w.id} does not implement ${method}() — the contract is exactly these three`
        ).toBe("function");
      }
    }
  });

  it("never destroys DOM or state in hide()", async () => {
    for (const [file, name] of [
      ["src/components/graph-view.js", "GraphView"],
      ["src/components/timeline-view.js", "TimelineView"],
      ["src/workspaces/editor-workspace.js", "EditorWorkspace"],
    ]) {
      const body = methodBody(stripComments(read(file)), "hide");
      for (const forbidden of ["remove()", "innerHTML", "removeChild", "= null"]) {
        expect(
          body.includes(forbidden),
          `${name}.hide() contains "${forbidden}". hide() means "not visible right now"; ` +
            `tearing anything down is what made switching slow and lossy.`
        ).toBe(false);
      }
    }
  });
});

describe("the shell branches on no workspace id", () => {
  it("_setView compares no id against a literal", () => {
    const body = methodBody(mainFocus, "_setView");
    for (const id of WORKSPACE_IDS) {
      expect(
        new RegExp(`===\\s*["']${id}["']|["']${id}["']\\s*===`).test(body),
        `_setView compares against "${id}". Passing an id as a value is navigation; ` +
          `comparing it is a behaviour branch, and every branch is a place the next ` +
          `workspace has to be remembered. Dispatch over the registry instead.`
      ).toBe(false);
    }
  });

  it("app-shell.js names no workspace", () => {
    for (const id of WORKSPACE_IDS) {
      expect(
        new RegExp(`["']${id}["']`).test(appShell),
        `app-shell.js mentions "${id}" — it renders from WORKSPACES and needs no ` +
          `knowledge of which workspaces exist`
      ).toBe(false);
    }
  });

  it("shell.css has no per-workspace rule", () => {
    for (const id of WORKSPACE_IDS) {
      expect(
        shellCss.includes(`[data-view-active="${id}"]`),
        `shell.css styles "${id}" specifically. Visibility belongs to .workspace/.is-active; ` +
          `a per-id rule is a third place a new workspace has to be added.`
      ).toBe(false);
    }
  });
});
```

- [ ] **Step 2: Run it**

```bash
npm test src/workspaces/workspace-contract.test.js
```

Expected: PASS if Tasks 3-4 were done right. A failure here is a real finding — fix the source, not the test. The one place an id comparison is legitimate is `_mount`'s `if (id === 'editor')` construction branch, and this guard scopes itself to `_setView` precisely so that stays legal.

- [ ] **Step 3: Write the overlay policy guard**

Create `src/styles/overlay-policy.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources } from "./live-sources.js";

/**
 * The architectural rule:
 *
 *   position: fixed is reserved for dialogs, anchored transients and
 *   notifications. No workspace and no feature view is ever fixed.
 *
 * Graph and Timeline were both `position: fixed; inset: 0` roots on
 * document.body once. They covered the header tabs and the bottom nav, so each
 * needed its own ✕ to escape and the tabs could not switch between them. The
 * editor's fullscreen mode did the same thing and additionally threw on the way
 * out, stranding the user in it.
 *
 * Nothing errors when a view drifts back to fixed. It just swallows the shell
 * again. So every fixed selector must be listed here with a reason, and a new
 * one fails until someone writes down why it is not a view.
 */

const ALLOWED = {
  // Dialogs and their scrims — the one thing fixed is actually for.
  ".sheet": "bottom-sheet dialog",
  ".sheet-backdrop": "bottom-sheet scrim",
  ".cmdp-scrim": "command palette scrim",
  ".cmdp-panel": "command palette dialog",
  ".toast-prompt-overlay": "service-worker update prompt, a dialog",
  ".drawing-modal": "dialog",
  ".file-upload-modal": "dialog",
  ".conversation-modal": "dialog",

  // Anchored transients: positioned from getBoundingClientRect(), so the
  // viewport IS their coordinate space. fixed is correct here, not a shortcut.
  ".fw-link-chip": "anchored to a link's client rect",
  ".nhc-float": "anchored to a graph node's client rect",
  ".lkc-card": "anchored to a wikilink's client rect",
  ".nla-dropdown": "anchored to the caret's client rect",

  // Notifications.
  ".toast-container": "toasts, viewport-anchored by definition",

  // Keyboard chrome: docks to --kb-height, published by services/viewport.js
  // from the VisualViewport API. Documented exception — it is chrome, not a
  // view, and it cannot dock to anything but the viewport.
  ".bubble-menu.format-bar": "phone format bar, docked above the software keyboard",

  // Decoration.
  "body::before": "background pattern",
};

/** Every selector in `css` whose block declares position: fixed. */
function fixedSelectors(css) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css))) {
    if (!/position\s*:\s*fixed/.test(m[2])) continue;
    for (const sel of m[1].split(",")) {
      const clean = sel.replace(/\/\*[\s\S]*?\*\//g, "").trim();
      if (clean && !clean.startsWith("@")) out.push(clean);
    }
  }
  return out;
}

describe("position: fixed is reserved for dialogs, transients and notifications", () => {
  const found = new Map(); // selector -> file

  for (const file of walkLiveSources()) {
    if (!/\.(css|js)$/.test(file)) continue;
    const src = readFileSync(resolve(process.cwd(), file), "utf8");
    for (const sel of fixedSelectors(src)) if (!found.has(sel)) found.set(sel, file);
  }

  it("found some, so the walk is actually reading files", () => {
    expect(found.size, "no position: fixed anywhere — the source walk is broken").toBeGreaterThan(3);
  });

  it("lists every fixed selector in the allowlist with a reason", () => {
    const unlisted = [...found].filter(([sel]) => !(sel in ALLOWED));
    expect(
      unlisted,
      "unlisted position: fixed selector(s). If this is a dialog, an anchored " +
        "transient or a notification, add it to ALLOWED with a reason. If it is a " +
        "workspace or a feature view, it belongs inside #workspace-host instead — " +
        "that is the rule this guard exists for.\n" +
        unlisted.map(([sel, file]) => `  ${sel}  (${file})`).join("\n")
    ).toEqual([]);
  });

  it("allows no feature view", () => {
    for (const sel of Object.keys(ALLOWED)) {
      for (const banned of [".gv-overlay", ".tl-overlay", ".focus-writer", ".workspace"]) {
        expect(
          sel.startsWith(banned),
          `"${sel}" is a workspace root. A workspace fills a pane inside the shell; ` +
            `it never layers over it.`
        ).toBe(false);
      }
    }
  });
});
```

- [ ] **Step 4: Run it and reconcile the allowlist**

```bash
npm test src/styles/overlay-policy.test.js
```

Expected: likely FAIL on the first run with a list of selectors whose exact spelling differs from the guesses above (the modal roots in particular — check `drawing-modal.css:6`, `file-upload-modal.css:9`, `conversation-modal.css:12`, and `command-palette.js:83` for their real class names). Correct the `ALLOWED` keys to match, keeping one honest reason per entry. **Do not** add `.gv-overlay`, `.tl-overlay` or anything under `.workspace` — if one of those appears, a workspace has drifted back to fixed and the source is what needs fixing.

- [ ] **Step 5: Write the shell scroll guard**

Create `src/styles/shell-scroll.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * The shell never scrolls; only the active workspace does. A scrolling shell
 * produces the worst version of this UI — the header scrolls away, the bottom
 * nav drifts, and on iOS the whole page rubber-bands under the keyboard. It has
 * no failing symptom in a test run, only in a hand.
 *
 * What scrolls INSIDE a workspace is that workspace's business. A static test
 * cannot meaningfully count nested scroll regions and this one does not try.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const shell = read("src/styles/shell.css").replace(/\/\*[\s\S]*?\*\//g, "");

const CHROME = [".app-container", ".app-header", "#workspace-host", ".bottom-nav"];

function blocksFor(css, selector) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css))) {
    if (m[1].split(",").map((s) => s.trim()).includes(selector)) out.push(m[2]);
  }
  return out;
}

describe("the shell never scrolls", () => {
  it("gives .app-container a viewport height and hides its overflow", () => {
    const decls = blocksFor(shell, ".app-container").join("\n");
    expect(decls, ".app-container must be exactly one viewport tall").toMatch(/height:\s*100dvh/);
    expect(decls, ".app-container must not scroll").toMatch(/overflow:\s*hidden/);
  });

  it("lets no shell chrome declare a scroll", () => {
    for (const sel of CHROME) {
      const decls = blocksFor(shell, sel).join("\n");
      const scrolls = decls.match(/overflow(-[xy])?\s*:\s*(auto|scroll)/g) || [];
      expect(
        scrolls,
        `${sel} declares ${scrolls.join(", ")}. Only the active workspace scrolls; ` +
          `a scrolling shell takes the header and the bottom nav with it.`
      ).toEqual([]);
    }
  });

  it("keeps #workspace-host clipping its workspaces", () => {
    const decls = blocksFor(shell, "#workspace-host").join("\n");
    expect(
      decls,
      "#workspace-host must clip — a workspace taller than the pane would otherwise " +
        "push the bottom nav off screen instead of scrolling inside itself"
    ).toMatch(/overflow:\s*hidden/);
  });
});
```

- [ ] **Step 6: Run both new style guards**

```bash
npm test src/styles/overlay-policy.test.js src/styles/shell-scroll.test.js
```

Expected: PASS.

- [ ] **Step 7: Update CLAUDE.md**

In `frontend/CLAUDE.md`:

Rewrite the **"The view pane"** section under "Responsive strategy" as **"Workspaces and panels"**, covering: the place/instrument distinction; `#workspace-host` with `.workspace` / `.is-active`; the three-method contract; that state lives on the instance; that staleness is two `agentic:note-*` events each workspace subscribes to itself; and that adding a workspace is a descriptor plus a class. Keep the existing paragraph about `ResizeObserver` and `TimelineView.onClose` — both are still true.

Add to the **Live modules** table, in a new "Workspaces" group:

| Module | Role |
|---|---|
| `src/workspaces/registry.js` | The workspace and panel lists. Pure data — identity only, never behaviour. |
| `src/workspaces/editor-workspace.js` | Adapter making the boot-path editor satisfy the workspace contract. |

Regenerate rather than hand-edit if the walk disagrees:

```bash
node --input-type=module -e "
import { walkLiveSources } from './src/styles/live-sources.js';
[...walkLiveSources()].filter(f => f.endsWith('.js')).sort().forEach(f => console.log(f));
"
```

Add to the **Guard tests** table:

| Guard | Protects |
|---|---|
| `workspace-contract.test.js` | That the shell branches on no workspace id, and that hide() destroys nothing. The architecture claim itself. |
| `overlay-policy.test.js` | That `position: fixed` stays reserved for dialogs, anchored transients and notifications. |
| `shell-scroll.test.js` | That the shell chrome never scrolls. |
| `header-tokens.test.js` | That header controls derive their geometry from the three tokens. |
| `workspace-state.test.js` | That `show()` reveals before it awaits, and that user state lives on the instance. |
| `registry.test.js` | That registry descriptors carry identity only. |

In **Design system**, add `--header-control-height`, `--header-control-radius`, `--header-gap` to the token group table.

In **Common traps**, add:

```markdown
- **Don't branch on a workspace id in the shell.** Passing one as a value is
  navigation; comparing it against a literal is a place the next workspace has
  to be remembered. `workspace-contract.test.js` fails on it.
- **Don't reach for `position: fixed` for a view.** It is for dialogs, anchored
  transients and notifications. A view goes inside `#workspace-host`.
```

Remove the reference to the editor's fullscreen mode if the file mentions it.

- [ ] **Step 8: Run the whole suite**

```bash
npm run build && npm test
```

Expected: PASS, including `doc-truth.test.js` — which was allowed to fail from Task 3 until now.

- [ ] **Step 9: Verify the architecture claim by hand**

This is the deliverable. Temporarily add a fourth workspace and confirm nothing else needs touching:

```bash
cat > /tmp/scratch-workspace.js <<'EOF'
export class ScratchView {
  constructor() { this.root = null; }
  mount(host) {
    this.root = document.createElement("div");
    this.root.className = "workspace";
    this.root.style.cssText = "align-items:center;justify-content:center;color:var(--text-muted)";
    this.root.textContent = "Scratch workspace";
    host.appendChild(this.root);
  }
  show() { this.root.classList.add("is-active"); }
  hide() { this.root.classList.remove("is-active"); }
}
EOF
cp /tmp/scratch-workspace.js src/components/scratch-view.js
```

Add one descriptor to `WORKSPACES` in `registry.js`:

```js
  { id: "scratch", label: "Scratch", icon: "▢",
    load: () => import("../components/scratch-view.js").then((m) => m.ScratchView) },
```

Then `npm run dev`. **Expected: a fourth tab, a fourth bottom-nav item and a fourth palette command all appear, and the workspace shows — with no edit to `app-shell.js`, `shell.css`, `_setView`, `index.html` or `_buildCommands`.** If any of those needed touching, that is the finding this whole plan was for; fix it before continuing.

Then revert both:

```bash
rm src/components/scratch-view.js
git checkout src/workspaces/registry.js
```

- [ ] **Step 10: Final verification and commit**

```bash
npm run build && npm test
git status   # confirm scratch-view.js and the scratch descriptor are gone
git add src/workspaces/workspace-contract.test.js src/styles/overlay-policy.test.js \
        src/styles/shell-scroll.test.js CLAUDE.md
git commit -m "test(frontend): guard the workspace shell, and document it

Three properties with no failing symptom, each of which had already
regressed once:

workspace-contract.test.js is the architecture claim itself — the shell
branches on no workspace id, and hide() destroys nothing. It draws the line
where it belongs: ids as data are navigation, ids in a comparison are a place
the next workspace has to be remembered.

overlay-policy.test.js holds position:fixed to dialogs, anchored transients
and notifications, each listed with a reason. Graph, Timeline and the editor's
fullscreen mode were all full-screen fixed overlays over the shell at some
point; none can drift back silently now.

shell-scroll.test.js keeps the header and bottom nav out of the scroll.

CLAUDE.md documents workspaces vs panels, the three-method contract, and the
staleness events."
```

---

## Verification Summary

After Task 6 the following must all hold:

- `npm run build && npm test` is green.
- Switching Write → Graph → Timeline → Write a second time issues **no network requests**, and preserves graph camera, graph selection, timeline zoom, timeline brush and timeline filters.
- Adding a workspace requires one `WORKSPACES` descriptor and one class implementing `mount`/`show`/`hide` — verified by hand in Task 6 Step 9.
- The `overlay-policy` allowlist contains no feature view.
- `⌘K` → **Graph** opens the Graph workspace instead of showing a "not available" toast.
- The `⛶` toolbar button is gone and nothing throws.
