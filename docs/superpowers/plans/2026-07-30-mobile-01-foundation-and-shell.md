# Mobile-First KB — Plan 1: Foundation & Shell Implementation Plan

> **STATUS: **COMPLETE (2026-07-30, merged `5f3e1a4`).** Known limitations: `docs/superpowers/qa/2026-07-30-mobile-qa-report.md` §7.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the knowledge base a working phone layout — safe-area-correct shell, bottom navigation, sheet primitive, and a touch-usable editor — without changing anything on desktop.

**Architecture:** A new token layer (`tokens.css`) and shell layer (`shell.css`) sit in front of the existing stylesheets. A single `viewport.js` service publishes device class and software-keyboard state; every behavioral difference reads from it instead of measuring `window.innerWidth` ad hoc. `app-shell.js` takes ownership of the top bar and a new bottom nav, so `main-focus.js` shrinks to app wiring. The DOM is identical at all sizes — only CSS and a few `viewport`-driven behaviors differ, which is what keeps desktop safe.

**Tech Stack:** Vite 5, vanilla ES modules, Tiptap 2, vitest 2 (+ jsdom, added in Task 1). No framework, no build-step CSS tooling.

**Spec:** `docs/superpowers/specs/2026-07-30-mobile-first-kb-upgrade-design.md` (§2 audit, §3 architecture, §4 navigation, §5 editor row, §6 touch UX).

## Global Constraints

- All work happens in `frontend/`. **No API changes.**
- Breakpoints, exact values: phone `< 640px`, tablet `640–1023px`, desktop `≥ 1024px`. Written as mobile-first `min-width` queries.
- **The DOM is identical at every breakpoint.** No mobile-only template, no `if (isPhone) render(...)` branches that produce different markup for the same view.
- **Desktop must not change.** At `≥ 1024px` the layout, density, keyboard shortcuts and visual result stay as they are today. Verify before every commit.
- UI copy is **German**. Repo artifacts (specs, plans, comments, commit messages) are **English**.
- Touch targets: `--touch-min: 44px`; bottom-nav items `48px`.
- Every input that can receive focus is **≥ 16px** font-size, so iOS never zooms on focus.
- The editor's toolbar dispatches through event delegation on `[data-action]` (`focus-writer.js:431`). Restructuring toolbar markup is safe **only if every `data-action` value is preserved**.
- Commit after every task. Run `npm test` before every commit.

---

## File Structure

| File | Status | Responsibility |
|---|---|---|
| `frontend/vite.config.js` | Modify | Add vitest `environment: 'jsdom'` |
| `frontend/package.json` | Modify | Add `jsdom` devDependency |
| `frontend/src/components/cluster-colors.test.js` | Modify | Fix one stale assertion (pre-existing red) |
| `frontend/src/styles/tokens.css` | Create | Design tokens: colors (moved), safe-area, fluid type, touch sizes, z-index scale |
| `frontend/src/styles/shell.css` | Create | App shell: top bar, bottom nav, view containers, sheet host |
| `frontend/src/services/viewport.js` | Create | Device class + software-keyboard state; single source of truth |
| `frontend/src/services/viewport.test.js` | Create | Pure-function tests for breakpoints and keyboard math |
| `frontend/src/components/sheet.js` | Create | Bottom-sheet / dialog primitive |
| `frontend/src/components/sheet.test.js` | Create | jsdom tests: open, close, Esc, backdrop, focus trap |
| `frontend/src/utils/confirm.js` | Create | Promise-based replacement for `confirm()` |
| `frontend/src/utils/confirm.test.js` | Create | jsdom tests for resolve true/false |
| `frontend/src/components/app-shell.js` | Create | Top bar + bottom nav + view switching |
| `frontend/src/components/app-shell.test.js` | Create | jsdom tests: tab activation, badge, keyboard hiding |
| `frontend/src/styles/main.css` | Modify | Trim dead selectors down to live rules |
| `frontend/src/styles/main-css-liveness.test.js` | Create | Guard: every selector in `main.css` exists in live source |
| `frontend/index.html` | Modify | Meta tags, stylesheet links, shell markup, remove inline `<style>` |
| `frontend/src/main-focus.js` | Modify | Hand top bar / view switching to `app-shell.js` |
| `frontend/src/components/focus-writer.js` | Modify | Toolbar split, format bar, `BubbleMenu` off on phone, async `newSession()` |
| `frontend/src/styles/focus-writer.css` | Modify | Mobile-first toolbar + format bar rules |
| `frontend/src/components/timeline-view.js` | Modify | `confirm()` → `confirmAction()` |
| `frontend/src/components/drawing-modal.js` | Modify | `confirm()` → `confirmAction()` |

---

## Task 1: Green test baseline + jsdom

The suite is **currently red**: `cluster-colors.test.js` asserts `CENTER_COLOR === "#f5f3ff"` but the source says `#e4e4e7` — a stale assertion from an unrelated color change. TDD needs a green starting point, and later tasks need a DOM environment (none is installed today).

**Files:**
- Modify: `frontend/package.json`
- Modify: `frontend/vite.config.js`
- Modify: `frontend/src/components/cluster-colors.test.js:20`

**Interfaces:**
- Consumes: nothing.
- Produces: `npm test` green; `environment: 'jsdom'` available to all later tests, so `document`, `window`, `KeyboardEvent` and `matchMedia` shims exist.

- [ ] **Step 1: Observe the failing baseline**

Run: `cd frontend && npm test`
Expected: `Test Files 1 failed | 5 passed (6)`, `Tests 1 failed | 46 passed (47)`. The failure is `cluster-colors.test.js:20` — `expected '#e4e4e7' to be '#f5f3ff'`.

- [ ] **Step 2: Fix the stale assertion**

The source constant is correct; the test is stale. In `src/components/cluster-colors.test.js:20`:

```js
    expect(CENTER_COLOR).toBe("#e4e4e7");
```

- [ ] **Step 3: Run tests to verify green**

Run: `npm test`
Expected: `Test Files 6 passed (6)`, `Tests 47 passed (47)`.

- [ ] **Step 4: Install jsdom**

Run: `npm install --save-dev jsdom@^25.0.0`

- [ ] **Step 5: Configure the jsdom environment**

In `vite.config.js`, add a `test` block as a sibling of `server` and `build`:

```js
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.js"],
  },
```

- [ ] **Step 6: Write a smoke test proving the DOM environment works**

Create `src/components/dom-env.test.js`:

```js
import { describe, it, expect } from "vitest";

describe("jsdom environment", () => {
  it("provides a document", () => {
    const el = document.createElement("div");
    el.textContent = "ok";
    document.body.appendChild(el);
    expect(document.body.querySelector("div").textContent).toBe("ok");
  });

  it("provides matchMedia", () => {
    expect(typeof window.matchMedia).toBe("function");
  });
});
```

- [ ] **Step 7: Run tests**

Run: `npm test`
Expected: all pass, 7 test files. If `matchMedia` is undefined, jsdom does not implement it — add this shim to the top of the smoke test file **and** note that `viewport.test.js` (Task 3) tests pure functions specifically to avoid depending on it:

```js
if (!window.matchMedia) {
  window.matchMedia = (query) => ({
    matches: false, media: query, onchange: null,
    addEventListener() {}, removeEventListener() {},
    addListener() {}, removeListener() {}, dispatchEvent() { return false; },
  });
}
```

- [ ] **Step 8: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/vite.config.js \
        frontend/src/components/cluster-colors.test.js frontend/src/components/dom-env.test.js
git commit -m "test(frontend): green baseline and jsdom environment for vitest"
```

---

## Task 2: Token layer, safe areas, dynamic viewport height

**Files:**
- Create: `frontend/src/styles/tokens.css`
- Create: `frontend/src/styles/viewport-contract.test.js`
- Modify: `frontend/index.html:12` (viewport meta), `:24` (stylesheet links), `:46` (`.app-container` height)

**Interfaces:**
- Consumes: nothing.
- Produces: CSS custom properties every later task uses — `--safe-t`, `--safe-r`, `--safe-b`, `--safe-l`, `--touch-min`, `--touch-nav`, `--kb-height`, `--z-sheet`, `--z-overlay`, `--z-toast`, `--text-body`, `--text-ui`, `--bottom-nav-h`.

- [ ] **Step 1: Write the failing contract test**

This guards the three things that silently regress and are invisible in unit tests: the viewport meta, `dvh` usage, and the presence of the token set.

Create `src/styles/viewport-contract.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");

describe("viewport contract", () => {
  it("index.html opts into the safe-area viewport", () => {
    const html = read("index.html");
    expect(html).toMatch(/<meta name="viewport"[^>]*viewport-fit=cover/);
  });

  it("index.html links tokens.css before every other stylesheet", () => {
    const html = read("index.html");
    const links = [...html.matchAll(/<link rel="stylesheet" href="\.\/src\/styles\/([^"]+)"/g)].map((m) => m[1]);
    expect(links[0]).toBe("tokens.css");
  });

  it("tokens.css defines the safe-area and touch tokens", () => {
    const css = read("src/styles/tokens.css");
    for (const token of ["--safe-t", "--safe-r", "--safe-b", "--safe-l", "--touch-min", "--touch-nav", "--kb-height", "--bottom-nav-h"]) {
      expect(css).toContain(token);
    }
  });

  it("no full-height rule uses bare 100vh without a dvh companion", () => {
    for (const file of ["index.html", "src/styles/main.css", "src/styles/conversation-modal.css"]) {
      const src = read(file);
      const lines = src.split("\n");
      lines.forEach((line, i) => {
        if (/height:\s*100vh/.test(line)) {
          const next = lines[i + 1] || "";
          expect(next, `${file}:${i + 1} uses 100vh with no dvh fallback on the following line`).toMatch(/100dvh/);
        }
      });
    }
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `npm test src/styles/viewport-contract.test.js`
Expected: FAIL — no `viewport-fit`, no `tokens.css`, bare `100vh` present.

- [ ] **Step 3: Create the token layer**

Create `src/styles/tokens.css`. The color tokens are **moved verbatim** from `main.css:7-120` (the `:root`, the `@media (prefers-color-scheme: dark)` override, and the `:root[data-theme="dark"]` / `[data-theme="light"]` overrides) — do not restyle them. New tokens are appended.

```css
/* =============================================================================
   DESIGN TOKENS — single source of truth.
   Colour tokens moved verbatim from main.css; mobile tokens are new.
   Must be linked FIRST in index.html.
   ============================================================================= */

/* ---- (1) Move main.css's :root, prefers-color-scheme and [data-theme] blocks
   here unchanged. Cut, do not copy: they must exist in exactly one file. ---- */

:root {
  /* Safe areas — 0px everywhere except notched/home-bar devices */
  --safe-t: env(safe-area-inset-top, 0px);
  --safe-r: env(safe-area-inset-right, 0px);
  --safe-b: env(safe-area-inset-bottom, 0px);
  --safe-l: env(safe-area-inset-left, 0px);

  /* Software keyboard height, published by services/viewport.js */
  --kb-height: 0px;

  /* Touch sizing */
  --touch-min: 44px;
  --touch-nav: 48px;
  --bottom-nav-h: 56px;

  /* Fluid typography. Editor body stays >= 17px on phones; every focusable
     input is >= 16px so iOS never zooms on focus. */
  --text-body: clamp(1.0625rem, 1rem + 0.3vw, 1.125rem);
  --text-ui: clamp(0.875rem, 0.85rem + 0.15vw, 0.9375rem);
  --text-input-min: 1rem;

  /* Z-index scale — replaces the ad-hoc 9000/10000 values scattered today */
  --z-rail: 100;
  --z-nav: 500;
  --z-overlay: 900;
  --z-sheet: 1000;
  --z-toast: 1100;
}
```

- [ ] **Step 4: Move the colour blocks out of main.css**

Cut `main.css` lines 6–120 (the `:root` token block, the `@media (prefers-color-scheme: dark)` override and the `:root[data-theme]` overrides) and paste them into the marked region of `tokens.css`. `main.css` keeps its layout and component rules only.

- [ ] **Step 5: Update `index.html`**

Line 12 — opt into the safe area:

```html
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
```

Line 24 — link tokens first:

```html
  <link rel="stylesheet" href="./src/styles/tokens.css">
  <link rel="stylesheet" href="./src/styles/main.css">
```

In the inline `<style>` block, `.app-container` (line ~46):

```css
    .app-container {
      display: flex;
      flex-direction: column;
      height: 100vh;
      height: 100dvh;
      overflow: hidden;
    }
```

Apply the same two-line `100vh` → `100dvh` pattern to every other full-height rule flagged by the test.

- [ ] **Step 6: Run the contract test**

Run: `npm test src/styles/viewport-contract.test.js`
Expected: PASS.

- [ ] **Step 7: Verify nothing moved visually**

Run: `npm run dev`, open `http://localhost:5173` at desktop width. The theme switch must still work in all three positions (☀️ / 🖥️ / 🌙) — that proves the moved `[data-theme]` blocks still apply. Toggle the OS appearance to confirm the `prefers-color-scheme` path.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/styles/tokens.css frontend/src/styles/main.css \
        frontend/src/styles/viewport-contract.test.js frontend/index.html
git commit -m "feat(frontend): token layer with safe-area, touch and dvh foundations"
```

---

## Task 3: `viewport.js` — device class and keyboard state

**Files:**
- Create: `frontend/src/services/viewport.js`
- Create: `frontend/src/services/viewport.test.js`

**Interfaces:**
- Consumes: `--kb-height` from Task 2.
- Produces — every later task depends on these exact names:
  - `deviceClassFor(width: number): "phone" | "tablet" | "desktop"` (pure)
  - `keyboardHeightFor(windowHeight: number, viewportHeight: number, offsetTop: number): number` (pure)
  - default export `viewport` with: `start(): void`, `deviceClass: string` (getter), `isPhone(): boolean`, `isTablet(): boolean`, `isDesktop(): boolean`, `onChange(cb: (deviceClass) => void): () => void`, `keyboardOpen: boolean` (getter), `keyboardHeight: number` (getter), `onKeyboard(cb: ({open, height}) => void): () => void`

- [ ] **Step 1: Write the failing tests**

Create `src/services/viewport.test.js`. The logic under test is pure so it does not depend on jsdom implementing `matchMedia` or `visualViewport`.

```js
import { describe, it, expect } from "vitest";
import { deviceClassFor, keyboardHeightFor, BREAKPOINTS } from "./viewport.js";

describe("deviceClassFor", () => {
  it("classifies phone widths", () => {
    expect(deviceClassFor(320)).toBe("phone");
    expect(deviceClassFor(390)).toBe("phone");
    expect(deviceClassFor(639)).toBe("phone");
  });

  it("classifies tablet widths", () => {
    expect(deviceClassFor(640)).toBe("tablet");
    expect(deviceClassFor(768)).toBe("tablet");
    expect(deviceClassFor(1023)).toBe("tablet");
  });

  it("classifies desktop widths", () => {
    expect(deviceClassFor(1024)).toBe("desktop");
    expect(deviceClassFor(1440)).toBe("desktop");
  });

  it("exposes the breakpoints the CSS also uses", () => {
    expect(BREAKPOINTS).toEqual({ tablet: 640, desktop: 1024 });
  });
});

describe("keyboardHeightFor", () => {
  it("is zero when the visual viewport fills the window", () => {
    expect(keyboardHeightFor(844, 844, 0)).toBe(0);
  });

  it("is the occluded height when a keyboard is up", () => {
    expect(keyboardHeightFor(844, 500, 0)).toBe(344);
  });

  it("accounts for a scrolled visual viewport", () => {
    expect(keyboardHeightFor(844, 500, 44)).toBe(300);
  });

  it("never returns a negative height", () => {
    expect(keyboardHeightFor(844, 900, 0)).toBe(0);
  });

  it("ignores jitter below the noise floor", () => {
    // Browser chrome shifts of a few px must not read as a keyboard.
    expect(keyboardHeightFor(844, 830, 0)).toBe(0);
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/services/viewport.test.js`
Expected: FAIL — `Failed to resolve import "./viewport.js"`.

- [ ] **Step 3: Implement the service**

Create `src/services/viewport.js`:

```js
/**
 * Viewport service — the single source of truth for device class and software
 * keyboard state. Nothing else in the app may read window.innerWidth directly:
 * one owner means one set of breakpoints, and CSS/JS can never disagree.
 *
 * Breakpoints are duplicated in styles/tokens.css media queries; BREAKPOINTS is
 * exported so a test can assert the two stay in sync.
 */

export const BREAKPOINTS = { tablet: 640, desktop: 1024 };

/** Minimum occlusion (px) counted as a keyboard rather than browser-chrome jitter. */
const KEYBOARD_NOISE_FLOOR = 120;

export function deviceClassFor(width) {
  if (width >= BREAKPOINTS.desktop) return "desktop";
  if (width >= BREAKPOINTS.tablet) return "tablet";
  return "phone";
}

export function keyboardHeightFor(windowHeight, viewportHeight, offsetTop) {
  const occluded = windowHeight - viewportHeight - offsetTop;
  if (occluded < KEYBOARD_NOISE_FLOOR) return 0;
  return Math.round(occluded);
}

class Viewport {
  constructor() {
    this._deviceClass = "desktop";
    this._keyboardHeight = 0;
    this._changeSubs = new Set();
    this._keyboardSubs = new Set();
    this._started = false;
  }

  start() {
    if (this._started) return;
    this._started = true;

    this._syncDeviceClass();
    window.addEventListener("resize", () => this._syncDeviceClass(), { passive: true });
    window.addEventListener("orientationchange", () => this._syncDeviceClass(), { passive: true });

    const vv = window.visualViewport;
    if (vv) {
      const sync = () => this._syncKeyboard();
      vv.addEventListener("resize", sync);
      vv.addEventListener("scroll", sync);
      this._syncKeyboard();
    }
  }

  _syncDeviceClass() {
    const next = deviceClassFor(window.innerWidth);
    if (next === this._deviceClass) return;
    this._deviceClass = next;
    document.documentElement.dataset.device = next;
    this._changeSubs.forEach((cb) => cb(next));
  }

  _syncKeyboard() {
    const vv = window.visualViewport;
    if (!vv) return;
    const next = keyboardHeightFor(window.innerHeight, vv.height, vv.offsetTop);
    if (next === this._keyboardHeight) return;
    this._keyboardHeight = next;
    document.documentElement.style.setProperty("--kb-height", `${next}px`);
    document.documentElement.classList.toggle("kb-open", next > 0);
    const payload = { open: next > 0, height: next };
    this._keyboardSubs.forEach((cb) => cb(payload));
  }

  get deviceClass() { return this._deviceClass; }
  isPhone() { return this._deviceClass === "phone"; }
  isTablet() { return this._deviceClass === "tablet"; }
  isDesktop() { return this._deviceClass === "desktop"; }

  get keyboardHeight() { return this._keyboardHeight; }
  get keyboardOpen() { return this._keyboardHeight > 0; }

  onChange(cb) {
    this._changeSubs.add(cb);
    return () => this._changeSubs.delete(cb);
  }

  onKeyboard(cb) {
    this._keyboardSubs.add(cb);
    return () => this._keyboardSubs.delete(cb);
  }
}

export default new Viewport();
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test src/services/viewport.test.js`
Expected: PASS, 9 tests.

- [ ] **Step 5: Start the service on boot**

In `src/main-focus.js`, add the import beside the others (after line 14) and start it as the first statement of `init()` (before `new FocusWriter(...)`), so `data-device` is set before any component measures anything:

```js
import viewport from './services/viewport.js';
```

```js
  async init() {
    viewport.start();
    console.log('🚀 Initializing Focus Writer App...');
```

- [ ] **Step 6: Verify in the browser**

Run `npm run dev`, open DevTools, and check `document.documentElement.dataset.device` is `desktop`. Switch to device emulation (iPhone 14) and confirm it becomes `phone`. Focus the editor on the emulated device and confirm `--kb-height` stays `0px` (emulation has no real keyboard — the real check happens on device in Task 10).

- [ ] **Step 7: Commit**

```bash
git add frontend/src/services/viewport.js frontend/src/services/viewport.test.js frontend/src/main-focus.js
git commit -m "feat(frontend): viewport service for device class and keyboard state"
```

---

## Task 4: `sheet.js` — the bottom-sheet primitive

Used by the `⋯` menu, the toolbar overflow, graph/timeline action menus, and `confirm.js`. One implementation, so focus trapping and safe-area handling are correct in exactly one place.

**Files:**
- Create: `frontend/src/components/sheet.js`
- Create: `frontend/src/components/sheet.test.js`

**Interfaces:**
- Consumes: `--safe-b`, `--z-sheet` (Task 2).
- Produces:
  - `openSheet({ title?: string, items?: Array<{id: string, label: string, icon?: string, danger?: boolean, disabled?: boolean}>, content?: HTMLElement, dismissible?: boolean }): Promise<string | null>` — resolves with the chosen item's `id`, or `null` when dismissed.
  - `closeAllSheets(): void`

- [ ] **Step 1: Write the failing tests**

Create `src/components/sheet.test.js`:

```js
import { describe, it, expect, afterEach } from "vitest";
import { openSheet, closeAllSheets } from "./sheet.js";

afterEach(() => {
  closeAllSheets();
  document.body.innerHTML = "";
});

const sheetEl = () => document.querySelector(".sheet");

describe("openSheet", () => {
  it("renders a titled sheet with its items", async () => {
    openSheet({ title: "Aktionen", items: [{ id: "del", label: "Löschen" }] });
    expect(sheetEl()).toBeTruthy();
    expect(sheetEl().textContent).toContain("Aktionen");
    expect(sheetEl().textContent).toContain("Löschen");
  });

  it("resolves with the id of the tapped item", async () => {
    const result = openSheet({ items: [{ id: "del", label: "Löschen" }] });
    document.querySelector('[data-sheet-item="del"]').click();
    await expect(result).resolves.toBe("del");
  });

  it("resolves null when the backdrop is tapped", async () => {
    const result = openSheet({ items: [{ id: "a", label: "A" }] });
    document.querySelector(".sheet-backdrop").click();
    await expect(result).resolves.toBeNull();
  });

  it("resolves null on Escape", async () => {
    const result = openSheet({ items: [{ id: "a", label: "A" }] });
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await expect(result).resolves.toBeNull();
  });

  it("ignores backdrop and Escape when not dismissible", async () => {
    let settled = false;
    const result = openSheet({ items: [{ id: "a", label: "A" }], dismissible: false });
    result.then(() => { settled = true; });
    document.querySelector(".sheet-backdrop").click();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await Promise.resolve();
    expect(settled).toBe(false);
    document.querySelector('[data-sheet-item="a"]').click();
    await expect(result).resolves.toBe("a");
  });

  it("does not resolve for a disabled item", async () => {
    let settled = false;
    const result = openSheet({ items: [{ id: "a", label: "A", disabled: true }] });
    result.then(() => { settled = true; });
    document.querySelector('[data-sheet-item="a"]').click();
    await Promise.resolve();
    expect(settled).toBe(false);
  });

  it("removes the sheet from the DOM once resolved", async () => {
    const result = openSheet({ items: [{ id: "a", label: "A" }] });
    document.querySelector('[data-sheet-item="a"]').click();
    await result;
    expect(sheetEl()).toBeNull();
  });

  it("marks the sheet as a modal dialog for assistive tech", () => {
    openSheet({ title: "Aktionen", items: [{ id: "a", label: "A" }] });
    expect(sheetEl().getAttribute("role")).toBe("dialog");
    expect(sheetEl().getAttribute("aria-modal")).toBe("true");
  });

  it("moves focus into the sheet", () => {
    openSheet({ items: [{ id: "a", label: "A" }] });
    expect(document.activeElement.dataset.sheetItem).toBe("a");
  });

  it("restores focus to the opener when closed", async () => {
    const opener = document.createElement("button");
    document.body.appendChild(opener);
    opener.focus();
    const result = openSheet({ items: [{ id: "a", label: "A" }] });
    document.querySelector('[data-sheet-item="a"]').click();
    await result;
    expect(document.activeElement).toBe(opener);
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/components/sheet.test.js`
Expected: FAIL — cannot resolve `./sheet.js`.

- [ ] **Step 3: Implement the sheet**

Create `src/components/sheet.js`:

```js
/**
 * Sheet — the one modal surface for phone-sized interaction.
 *
 * Everything that would be a hover menu, a right-click menu or a native
 * confirm() on desktop becomes a sheet on touch. Centralised so focus trapping,
 * safe-area padding and scroll locking are correct in exactly one place.
 *
 * Styles live in styles/shell.css (.sheet, .sheet-backdrop, .sheet-item).
 */

const openSheets = new Set();

function trapFocus(root, event) {
  const focusable = root.querySelectorAll(
    'button:not([disabled]), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
  );
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

export function openSheet({ title = "", items = [], content = null, dismissible = true } = {}) {
  const opener = document.activeElement;

  const backdrop = document.createElement("div");
  backdrop.className = "sheet-backdrop";

  const sheet = document.createElement("div");
  sheet.className = "sheet";
  sheet.setAttribute("role", "dialog");
  sheet.setAttribute("aria-modal", "true");
  if (title) sheet.setAttribute("aria-label", title);

  const head = title
    ? `<div class="sheet-head"><span class="sheet-grip" aria-hidden="true"></span><h2 class="sheet-title">${title}</h2></div>`
    : `<div class="sheet-head"><span class="sheet-grip" aria-hidden="true"></span></div>`;

  const list = items
    .map(
      (item) => `
      <button class="sheet-item${item.danger ? " danger" : ""}" data-sheet-item="${item.id}"${item.disabled ? " disabled" : ""}>
        ${item.icon ? `<span class="sheet-item-icon" aria-hidden="true">${item.icon}</span>` : ""}
        <span class="sheet-item-label">${item.label}</span>
      </button>`
    )
    .join("");

  sheet.innerHTML = `${head}<div class="sheet-body">${list}</div>`;
  if (content) sheet.querySelector(".sheet-body").appendChild(content);

  document.body.appendChild(backdrop);
  document.body.appendChild(sheet);
  document.body.classList.add("sheet-open");

  // Next frame so the transform transition actually runs.
  requestAnimationFrame(() => sheet.classList.add("sheet-on"));

  const handle = { backdrop, sheet, resolve: null, onKeydown: null };
  openSheets.add(handle);

  return new Promise((resolve) => {
    let done = false;
    const settle = (value) => {
      if (done) return;
      done = true;
      document.removeEventListener("keydown", handle.onKeydown, true);
      backdrop.remove();
      sheet.remove();
      openSheets.delete(handle);
      if (!openSheets.size) document.body.classList.remove("sheet-open");
      if (opener && typeof opener.focus === "function") opener.focus();
      resolve(value);
    };
    handle.resolve = settle;

    sheet.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-sheet-item]");
      if (!btn || btn.disabled) return;
      settle(btn.dataset.sheetItem);
    });

    if (dismissible) backdrop.addEventListener("click", () => settle(null));

    handle.onKeydown = (e) => {
      if (e.key === "Escape" && dismissible) {
        e.preventDefault();
        settle(null);
      } else if (e.key === "Tab") {
        trapFocus(sheet, e);
      }
    };
    document.addEventListener("keydown", handle.onKeydown, true);

    const firstItem = sheet.querySelector("[data-sheet-item]:not([disabled])");
    (firstItem || sheet).focus?.();
  });
}

export function closeAllSheets() {
  [...openSheets].forEach((h) => h.resolve?.(null));
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test src/components/sheet.test.js`
Expected: PASS, 10 tests. If the focus tests fail, jsdom needs the item to be focusable — the `<button>` element already is; confirm `firstItem.focus()` is reached and that no `disabled` attribute is on the first item.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/sheet.js frontend/src/components/sheet.test.js
git commit -m "feat(frontend): sheet primitive for touch-first modal interaction"
```

---

## Task 5: `confirm.js` and the removal of native dialogs

Native `confirm()` is jarring on mobile, cannot be styled or localised consistently, and blocks browser automation — which makes the QA pass in Plan 3 impossible.

**Files:**
- Create: `frontend/src/utils/confirm.js`
- Create: `frontend/src/utils/confirm.test.js`
- Modify: `frontend/src/main-focus.js:233`
- Modify: `frontend/src/components/focus-writer.js:1387` (and make `newSession()` async)
- Modify: `frontend/src/components/timeline-view.js:670`
- Modify: `frontend/src/components/drawing-modal.js:167`

**Interfaces:**
- Consumes: `openSheet` (Task 4).
- Produces: `confirmAction({ title, message, confirmLabel?, cancelLabel?, danger? }): Promise<boolean>`

- [ ] **Step 1: Write the failing tests**

Create `src/utils/confirm.test.js`:

```js
import { describe, it, expect, afterEach } from "vitest";
import { confirmAction } from "./confirm.js";
import { closeAllSheets } from "../components/sheet.js";

afterEach(() => {
  closeAllSheets();
  document.body.innerHTML = "";
});

describe("confirmAction", () => {
  it("shows the title and message", () => {
    confirmAction({ title: "Notiz löschen?", message: "Kann nicht rückgängig gemacht werden." });
    const text = document.querySelector(".sheet").textContent;
    expect(text).toContain("Notiz löschen?");
    expect(text).toContain("Kann nicht rückgängig gemacht werden.");
  });

  it("resolves true when confirmed", async () => {
    const result = confirmAction({ title: "X", message: "Y" });
    document.querySelector('[data-sheet-item="confirm"]').click();
    await expect(result).resolves.toBe(true);
  });

  it("resolves false when cancelled", async () => {
    const result = confirmAction({ title: "X", message: "Y" });
    document.querySelector('[data-sheet-item="cancel"]').click();
    await expect(result).resolves.toBe(false);
  });

  it("resolves false when dismissed with Escape", async () => {
    const result = confirmAction({ title: "X", message: "Y" });
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await expect(result).resolves.toBe(false);
  });

  it("uses German defaults for the buttons", () => {
    confirmAction({ title: "X", message: "Y" });
    expect(document.querySelector('[data-sheet-item="confirm"]').textContent).toContain("Löschen");
    expect(document.querySelector('[data-sheet-item="cancel"]').textContent).toContain("Abbrechen");
  });

  it("honours custom labels", () => {
    confirmAction({ title: "X", message: "Y", confirmLabel: "Fortfahren", cancelLabel: "Zurück" });
    expect(document.querySelector('[data-sheet-item="confirm"]').textContent).toContain("Fortfahren");
    expect(document.querySelector('[data-sheet-item="cancel"]').textContent).toContain("Zurück");
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/utils/confirm.test.js`
Expected: FAIL — cannot resolve `./confirm.js`.

- [ ] **Step 3: Implement**

Create `src/utils/confirm.js`:

```js
/**
 * confirmAction — replaces window.confirm().
 *
 * Native dialogs are unstyleable, look wrong inside an installed PWA, and block
 * browser automation (which the QA pass needs). This renders the same decision
 * as a sheet.
 */
import { openSheet } from "../components/sheet.js";

export async function confirmAction({
  title,
  message = "",
  confirmLabel = "Löschen",
  cancelLabel = "Abbrechen",
  danger = true,
} = {}) {
  const body = document.createElement("p");
  body.className = "sheet-message";
  body.textContent = message;

  const choice = await openSheet({
    title,
    content: body,
    items: [
      { id: "confirm", label: confirmLabel, danger },
      { id: "cancel", label: cancelLabel },
    ],
  });

  return choice === "confirm";
}
```

Note: `openSheet` appends `content` after the items, so the message renders below the buttons in DOM order. Fix by giving `.sheet-message` `order: -1` in `shell.css` (Task 7) — the tests only assert text presence, and visual order is set in CSS.

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test src/utils/confirm.test.js`
Expected: PASS, 6 tests.

- [ ] **Step 5: Replace call site 1 — `main-focus.js:233`**

```js
    if (!(await confirmAction({
      title: 'Notiz löschen?',
      message: 'Diese Notiz wird endgültig gelöscht. Das kann nicht rückgängig gemacht werden.',
    }))) return;
```

Add `import { confirmAction } from './utils/confirm.js';` to the import block.

- [ ] **Step 6: Replace call site 2 — `focus-writer.js:1387`**

`newSession()` becomes async:

```js
  async newSession() {
    if (this.isDirty) {
      const proceed = await confirmAction({
        title: "Ungespeicherte Änderungen",
        message: "Trotzdem neue Session öffnen? Die Änderungen gehen verloren.",
        confirmLabel: "Neue Session",
        danger: false,
      });
      if (!proceed) return;
    }
```

Add the import. Its only caller is the `new-session` branch of the toolbar delegation at `focus-writer.js:431` — that handler ignores the return value, so no other change is needed.

- [ ] **Step 7: Replace call site 3 — `timeline-view.js:670`**

`_deleteItem` is already `async`:

```js
  async _deleteItem(id) {
    if (!(await confirmAction({
      title: "Notiz löschen?",
      message: "Diese Notiz wird endgültig gelöscht. Das kann nicht rückgängig gemacht werden.",
    }))) return;
```

- [ ] **Step 8: Replace call site 4 — `drawing-modal.js:167`**

Make the click listener async:

```js
      btn.addEventListener("click", async (e) => {
        const tool = e.currentTarget.dataset.tool;

        if (tool === "clear") {
          if (await confirmAction({
            title: "Zeichnung löschen?",
            message: "Alle Striche werden entfernt.",
            confirmLabel: "Löschen",
          })) {
```

- [ ] **Step 9: Verify no native dialogs remain in live code**

Run: `grep -rn "confirm(" frontend/src/main-focus.js frontend/src/components/focus-writer.js frontend/src/components/timeline-view.js frontend/src/components/drawing-modal.js | grep -v confirmAction`
Expected: no output.

- [ ] **Step 10: Run the full suite and commit**

Run: `npm test`
Expected: all pass.

```bash
git add frontend/src/utils/confirm.js frontend/src/utils/confirm.test.js \
        frontend/src/main-focus.js frontend/src/components/focus-writer.js \
        frontend/src/components/timeline-view.js frontend/src/components/drawing-modal.js
git commit -m "feat(frontend): replace native confirm() with the sheet-based confirmAction"
```

---

## Task 6: Trim `main.css` to live rules

`main.css` is 1660 lines; its entire RESPONSIVE section targets `.portal-container`, `.meta-rail`, `.conversation-panel`, `.search-panel`, `.status-grid` and `.content-grid`, none of which exist in any live module. Trimming it by hand is risky, so the trim is driven by a test that knows what "live" means.

**Files:**
- Create: `frontend/src/styles/main-css-liveness.test.js`
- Modify: `frontend/src/styles/main.css`

**Interfaces:**
- Consumes: nothing.
- Produces: a much smaller `main.css`; the liveness test stays in the suite as a regression guard against new dead CSS.

- [ ] **Step 1: Write the failing liveness test**

Create `src/styles/main-css-liveness.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { resolve, join } from "node:path";

/** Modules reachable from index.html -> src/main-focus.js, plus index.html itself. */
const LIVE_SOURCES = [
  "index.html",
  "src/main-focus.js",
  "src/components/focus-writer.js",
  "src/components/context-panel.js",
  "src/components/graph-view.js",
  "src/components/timeline-view.js",
  "src/components/command-palette.js",
  "src/components/node-hover-card.js",
  "src/components/lookup-card.js",
  "src/components/note-link-autocomplete.js",
  "src/components/drawing-modal.js",
  "src/components/file-upload-modal.js",
  "src/components/code-runner.js",
  "src/components/conversation-toc.js",
  "src/components/tiptap-codeblock-nodeview.js",
  "src/components/app-shell.js",
  "src/components/sheet.js",
  "src/utils/toast.js",
  "src/utils/confirm.js",
];

/** Classes produced by Tiptap/ProseMirror or third-party libs, not by our source. */
const EXTERNAL_CLASS_ALLOWLIST = [
  "ProseMirror", "tiptap", "is-editor-empty", "is-empty",
  "hljs", "katex", "tableWrapper", "column-resize-handle", "selectedCell",
];

function liveText() {
  return LIVE_SOURCES.map((p) => {
    try { return readFileSync(resolve(process.cwd(), p), "utf8"); } catch { return ""; }
  }).join("\n");
}

/** Every class name used as a selector in the stylesheet. */
function classSelectorsIn(css) {
  const withoutComments = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const names = new Set();
  for (const match of withoutComments.matchAll(/\.(-?[_a-zA-Z][\w-]*)/g)) names.add(match[1]);
  return [...names];
}

describe("main.css contains no dead selectors", () => {
  it("every class it styles appears in a live source file", () => {
    const css = readFileSync(resolve(process.cwd(), "src/styles/main.css"), "utf8");
    const live = liveText();
    const dead = classSelectorsIn(css).filter(
      (cls) => !EXTERNAL_CLASS_ALLOWLIST.includes(cls) && !live.includes(cls)
    );
    expect(dead, `dead selectors in main.css: ${dead.join(", ")}`).toEqual([]);
  });
});
```

- [ ] **Step 2: Run it to see the dead list**

Run: `npm test src/styles/main-css-liveness.test.js`
Expected: FAIL, printing every dead class. Keep this output — it is the work list for Step 3.

- [ ] **Step 3: Delete the dead rules**

Work through the printed list and delete each rule block whose selector is dead, including the `@media (max-width: 1279px)`, `(max-width: 768px)` and `(max-width: 480px)` blocks that only contain dead selectors. Keep:
- the reset/base rules (`*`, `body`, `html`, element selectors),
- `@media (prefers-reduced-motion: reduce)` and `@media (prefers-contrast: high)` — these still apply to live elements,
- anything whose class the test reports as live.

Do not delete by section header — delete by rule, guided by the test output.

- [ ] **Step 4: Run the test until green**

Run: `npm test src/styles/main-css-liveness.test.js`
Expected: PASS.

- [ ] **Step 5: Verify the app is visually unchanged**

Run `npm run dev`. At desktop width compare against `git stash`-ed original if needed: editor, toolbar, context rail, graph overlay, timeline overlay, toasts, command palette. Any regression means a selector was live through a path the allowlist missed — restore that rule and add the source file to `LIVE_SOURCES`.

- [ ] **Step 6: Record the size win**

Run: `wc -l frontend/src/styles/main.css`
Note the before (1660) and after counts in the commit message.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/styles/main.css frontend/src/styles/main-css-liveness.test.js
git commit -m "refactor(frontend): trim main.css to live rules, guarded by a liveness test"
```

---

## Task 7: `shell.css` + `app-shell.js` — top bar and bottom nav

**Files:**
- Create: `frontend/src/styles/shell.css`
- Create: `frontend/src/components/app-shell.js`
- Create: `frontend/src/components/app-shell.test.js`
- Modify: `frontend/index.html` (shell markup; remove the inline `<style>` block)

**Interfaces:**
- Consumes: `viewport` (Task 3), `openSheet` (Task 4), tokens (Task 2).
- Produces:
  - `class AppShell` with constructor `new AppShell({ onViewChange: (view: "editor"|"graph"|"timeline"|"context") => void, onCommand: (id: string) => void })`
  - methods: `setView(view): void`, `get view: string`, `setContextBadge(count: number): void`, `setTitle(text: string): void`, `setSaveState(state: "saved"|"saving"|"dirty", label: string): void`
  - `onCommand` ids emitted by the `⋯` sheet: `"theme-light" | "theme-system" | "theme-dark" | "back" | "forward" | "new-session" | "import" | "delete"`

- [ ] **Step 1: Write the failing tests**

Create `src/components/app-shell.test.js`:

```js
import { describe, it, expect, beforeEach, vi } from "vitest";
import { AppShell } from "./app-shell.js";

beforeEach(() => {
  document.body.innerHTML = `
    <div class="app-container">
      <header class="app-header" id="appHeader"></header>
      <div class="editor-area"></div>
      <nav class="bottom-nav" id="bottomNav"></nav>
    </div>`;
  document.documentElement.className = "";
});

describe("AppShell", () => {
  it("renders one nav item per view", () => {
    new AppShell({ onViewChange: () => {} });
    const items = document.querySelectorAll("#bottomNav [data-view]");
    expect([...items].map((i) => i.dataset.view)).toEqual(["editor", "graph", "timeline", "context"]);
  });

  it("marks the editor active by default", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    expect(shell.view).toBe("editor");
    expect(document.querySelector('#bottomNav [data-view="editor"]').getAttribute("aria-current")).toBe("page");
  });

  it("emits onViewChange when a nav item is tapped", () => {
    const onViewChange = vi.fn();
    new AppShell({ onViewChange });
    document.querySelector('#bottomNav [data-view="graph"]').click();
    expect(onViewChange).toHaveBeenCalledWith("graph");
  });

  it("moves aria-current with the active view", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.setView("timeline");
    expect(document.querySelector('#bottomNav [data-view="editor"]').hasAttribute("aria-current")).toBe(false);
    expect(document.querySelector('#bottomNav [data-view="timeline"]').getAttribute("aria-current")).toBe("page");
  });

  it("does not re-emit onViewChange for a programmatic setView", () => {
    const onViewChange = vi.fn();
    const shell = new AppShell({ onViewChange });
    shell.setView("graph");
    expect(onViewChange).not.toHaveBeenCalled();
  });

  it("shows a context badge only for a positive count", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    const badge = () => document.querySelector('#bottomNav [data-view="context"] .nav-badge');
    expect(badge().hidden).toBe(true);
    shell.setContextBadge(3);
    expect(badge().hidden).toBe(false);
    expect(badge().textContent).toBe("3");
    shell.setContextBadge(0);
    expect(badge().hidden).toBe(true);
  });

  it("caps the badge at 99+", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.setContextBadge(140);
    expect(document.querySelector(".nav-badge").textContent).toBe("99+");
  });

  it("hides the nav while the keyboard is open", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.handleKeyboard({ open: true, height: 300 });
    expect(document.getElementById("bottomNav").classList.contains("nav-hidden")).toBe(true);
    shell.handleKeyboard({ open: false, height: 0 });
    expect(document.getElementById("bottomNav").classList.contains("nav-hidden")).toBe(false);
  });

  it("puts the note title in the top bar and falls back to the brand", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.setTitle("Meine Notiz");
    expect(document.querySelector(".shell-title").textContent).toBe("Meine Notiz");
    shell.setTitle("");
    expect(document.querySelector(".shell-title").textContent).toBe("Nuul");
  });

  it("reflects save state on the status element", () => {
    const shell = new AppShell({ onViewChange: () => {} });
    shell.setSaveState("saving", "Speichert…");
    const status = document.querySelector(".save-status");
    expect(status.classList.contains("saving")).toBe(true);
    expect(status.querySelector(".save-text").textContent).toBe("Speichert…");
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/components/app-shell.test.js`
Expected: FAIL — cannot resolve `./app-shell.js`.

- [ ] **Step 3: Implement `app-shell.js`**

Create `src/components/app-shell.js`:

```js
/**
 * AppShell — owns the top bar and the bottom navigation.
 *
 * The same markup serves every breakpoint: CSS decides whether the bottom nav
 * or the top-bar segmented control is visible. main-focus.js keeps the logic
 * for what a view *does*; this class only says which one is current.
 */
import viewport from "../services/viewport.js";
import { openSheet } from "./sheet.js";

const VIEWS = [
  { id: "editor", icon: "✎", label: "Schreiben" },
  { id: "graph", icon: "⟢", label: "Graph" },
  { id: "timeline", icon: "▤", label: "Timeline" },
  { id: "context", icon: "⊟", label: "Kontext" },
];

const BRAND = "Nuul";

export class AppShell {
  constructor({ onViewChange = () => {}, onCommand = () => {} } = {}) {
    this.onViewChange = onViewChange;
    this.onCommand = onCommand;
    this._view = "editor";

    this.header = document.getElementById("appHeader");
    this.nav = document.getElementById("bottomNav");

    this._renderHeader();
    this._renderNav();
    this._attach();

    viewport.onKeyboard((state) => this.handleKeyboard(state));
  }

  get view() { return this._view; }

  _renderHeader() {
    this.header.innerHTML = `
      <div class="shell-title" id="shellTitle">${BRAND}</div>
      <button class="cmd-pill" id="cmdPill" aria-label="Suchen oder Befehl ausführen">
        <span aria-hidden="true">🔎</span>
        <span class="cmd-pill-text">Suchen oder Befehl ausführen…</span>
        <kbd aria-hidden="true">⌘K</kbd>
      </button>
      <div class="view-seg" id="viewSeg" role="tablist">
        ${VIEWS.filter((v) => v.id !== "context")
          .map((v) => `<button role="tab" data-view="${v.id}" aria-label="${v.label}">${v.icon} ${v.label}</button>`)
          .join("")}
      </div>
      <div class="app-header-right">
        <div class="save-status" id="saveStatus"><span class="save-dot"></span><span class="save-text">Bereit</span></div>
        <button id="toggleRail" class="header-btn active" aria-label="Kontext-Leiste ein- oder ausblenden" title="Kontext-Leiste ein/aus">⊟ Kontext</button>
        <button id="shellMore" class="header-btn" aria-label="Weitere Aktionen" title="Weitere Aktionen">⋯</button>
      </div>`;
  }

  _renderNav() {
    this.nav.setAttribute("aria-label", "Hauptnavigation");
    this.nav.innerHTML = VIEWS.map(
      (v) => `
      <button class="nav-item" data-view="${v.id}"${v.id === this._view ? ' aria-current="page"' : ""}>
        <span class="nav-icon" aria-hidden="true">${v.icon}</span>
        <span class="nav-label">${v.label}</span>
        ${v.id === "context" ? '<span class="nav-badge" hidden>0</span>' : ""}
      </button>`
    ).join("");
  }

  _attach() {
    const activate = (e) => {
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

  async _openMoreSheet() {
    const choice = await openSheet({
      title: "Aktionen",
      items: [
        { id: "theme-light", icon: "☀️", label: "Helles Design" },
        { id: "theme-system", icon: "🖥️", label: "Systemeinstellung folgen" },
        { id: "theme-dark", icon: "🌙", label: "Dunkles Design" },
        { id: "back", icon: "←", label: "Zurück" },
        { id: "forward", icon: "→", label: "Vorwärts" },
        { id: "new-session", icon: "＋", label: "Neue Session" },
        { id: "import", icon: "⬆", label: "Dateien importieren" },
        { id: "delete", icon: "🗑", label: "Notiz löschen", danger: true },
      ],
    });
    if (choice) this.onCommand(choice);
  }

  setView(view) {
    this._view = view;
    for (const root of [this.nav, this.header.querySelector("#viewSeg")]) {
      root.querySelectorAll("[data-view]").forEach((btn) => {
        const on = btn.dataset.view === view;
        btn.classList.toggle("seg-on", on);
        if (on) btn.setAttribute("aria-current", "page");
        else btn.removeAttribute("aria-current");
      });
    }
  }

  setContextBadge(count) {
    const badge = this.nav.querySelector('[data-view="context"] .nav-badge');
    if (!badge) return;
    badge.hidden = !count;
    badge.textContent = count > 99 ? "99+" : String(count);
  }

  setTitle(text) {
    const el = this.header.querySelector("#shellTitle");
    if (el) el.textContent = text || BRAND;
  }

  setSaveState(state, label) {
    const el = this.header.querySelector("#saveStatus");
    if (!el) return;
    el.classList.remove("saving", "dirty");
    if (state === "saving" || state === "dirty") el.classList.add(state);
    const txt = el.querySelector(".save-text");
    if (txt && label) txt.textContent = label;
  }

  /** Public so the keyboard behaviour is testable without a real visualViewport. */
  handleKeyboard({ open }) {
    this.nav.classList.toggle("nav-hidden", !!open);
  }
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test src/components/app-shell.test.js`
Expected: PASS, 11 tests.

- [ ] **Step 5: Write `shell.css`**

Create `src/styles/shell.css`. It is mobile-first: base rules are the phone layout, `min-width` queries add tablet and desktop.

```css
/* =============================================================================
   APP SHELL — top bar, bottom nav, view containers, sheets.
   Mobile-first: base = phone, min-width queries add tablet/desktop.
   Replaces the inline <style> block that used to live in index.html.
   ============================================================================= */

body { margin: 0; padding: 0; background: var(--primary-dark); color: var(--text-primary);
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif; }

html, body { overflow-x: hidden; }

.app-container { display: flex; flex-direction: column; height: 100vh; height: 100dvh; overflow: hidden; }

/* ---------- Top bar ---------- */
.app-header {
  display: flex; align-items: center; gap: 0.5rem; flex-shrink: 0;
  padding: calc(0.5rem + var(--safe-t)) calc(0.75rem + var(--safe-r)) 0.5rem calc(0.75rem + var(--safe-l));
  background: rgba(var(--surface-rgb), 0.02);
  border-bottom: 1px solid rgba(var(--surface-rgb), 0.06);
}
.shell-title { font-weight: 800; font-size: 1.05rem; letter-spacing: -0.02em; color: var(--text-primary);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 40vw; }
.cmd-pill { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px;
  height: var(--touch-min); padding: 0 12px; border-radius: 9px;
  background: rgba(var(--surface-rgb), 0.05); border: 1px solid rgba(var(--surface-rgb), 0.1);
  color: var(--text-muted); font-size: var(--text-input-min); cursor: text; }
.cmd-pill-text { flex: 1; text-align: left; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cmd-pill kbd { display: none; }

/* Phone: the segmented control, rail toggle and save status live in the bottom
   nav or the ⋯ sheet instead. */
.view-seg, .app-header-right .save-status, #toggleRail { display: none; }
.header-btn { min-width: var(--touch-min); min-height: var(--touch-min);
  display: inline-flex; align-items: center; justify-content: center;
  padding: 0 0.75rem; border-radius: 8px; background: rgba(var(--accent-rgb), 0.1);
  border: 1px solid rgba(var(--accent-rgb), 0.3); color: var(--accent-blue);
  font-size: var(--text-ui); font-weight: 600; cursor: pointer; white-space: nowrap;
  touch-action: manipulation; }
.header-btn:disabled { opacity: 0.35; cursor: not-allowed; }

/* ---------- View area ---------- */
.editor-area { flex: 1; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }
#focus-writer-container { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }

/* Phone: Kontext is a view, shown only when its tab is active. */
#context-panel-container { display: none; flex: 1; min-height: 0; overflow: hidden; }
[data-view-active="context"] #context-panel-container { display: block; }
[data-view-active="context"] #focus-writer-container { display: none; }

/* ---------- Bottom nav ---------- */
.bottom-nav {
  display: flex; flex-shrink: 0; z-index: var(--z-nav);
  height: calc(var(--bottom-nav-h) + var(--safe-b));
  padding-bottom: var(--safe-b);
  background: rgba(var(--panel-rgb), 0.98);
  border-top: 1px solid var(--border-subtle);
  transition: transform 0.18s cubic-bezier(0.4, 0, 0.2, 1);
}
.bottom-nav.nav-hidden { transform: translateY(100%); height: 0; padding: 0; border: 0; overflow: hidden; }
.nav-item { position: relative; flex: 1; min-height: var(--touch-nav);
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px;
  background: none; border: 0; color: var(--text-muted); cursor: pointer;
  touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
.nav-item[aria-current="page"] { color: var(--accent-blue); }
.nav-icon { font-size: 20px; line-height: 1; }
.nav-label { font-size: 11px; font-weight: 600; }
.nav-badge { position: absolute; top: 4px; right: calc(50% - 22px);
  min-width: 18px; height: 18px; padding: 0 5px; border-radius: 99px;
  background: var(--accent-blue); color: #fff; font-size: 10px; font-weight: 700;
  display: flex; align-items: center; justify-content: center; }
.nav-badge[hidden] { display: none; }

/* ---------- Sheets ---------- */
.sheet-backdrop { position: fixed; inset: 0; z-index: var(--z-sheet);
  background: rgba(0, 0, 0, 0.45); }
.sheet { position: fixed; left: 0; right: 0; bottom: 0; z-index: calc(var(--z-sheet) + 1);
  display: flex; flex-direction: column;
  max-height: 85dvh; overflow-y: auto; overscroll-behavior: contain;
  padding: 0 calc(0.75rem + var(--safe-r)) calc(0.75rem + var(--safe-b)) calc(0.75rem + var(--safe-l));
  background: var(--primary-medium);
  border-top-left-radius: 16px; border-top-right-radius: 16px;
  box-shadow: 0 -8px 32px rgba(0, 0, 0, 0.3);
  transform: translateY(100%); transition: transform 0.2s cubic-bezier(0.4, 0, 0.2, 1); }
.sheet.sheet-on { transform: translateY(0); }
.sheet-head { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 8px 0 4px; }
.sheet-grip { width: 36px; height: 4px; border-radius: 99px; background: rgba(var(--surface-rgb), 0.2); }
.sheet-title { margin: 0; font-size: var(--text-ui); font-weight: 700; color: var(--text-primary); }
.sheet-body { display: flex; flex-direction: column; gap: 4px; padding: 8px 0; }
.sheet-message { order: -1; margin: 0 0 8px; color: var(--text-secondary); font-size: var(--text-ui); text-align: center; }
.sheet-item { display: flex; align-items: center; gap: 12px;
  min-height: var(--touch-min); padding: 0 12px; border-radius: 10px;
  background: rgba(var(--surface-rgb), 0.04); border: 0;
  color: var(--text-primary); font-size: var(--text-input-min); text-align: left;
  cursor: pointer; touch-action: manipulation; }
.sheet-item.danger { color: #f87171; }
.sheet-item:disabled { opacity: 0.35; cursor: not-allowed; }
.sheet-item-icon { width: 22px; text-align: center; }
body.sheet-open { overflow: hidden; }

/* ---------- Tablet ---------- */
@media (min-width: 640px) {
  .bottom-nav { display: none; }
  .view-seg { display: flex; background: rgba(var(--surface-rgb), 0.05);
    border: 1px solid rgba(var(--surface-rgb), 0.1); border-radius: 9px; padding: 3px; gap: 2px; }
  .view-seg button { min-height: var(--touch-min); padding: 0 12px; border-radius: 7px;
    font-size: var(--text-ui); font-weight: 600; color: var(--text-muted);
    background: transparent; border: none; cursor: pointer; }
  .view-seg button.seg-on { background: var(--accent-blue); color: #fff; }
  #toggleRail { display: inline-flex; }
  .cmd-pill kbd { display: inline-block; font-family: "SF Mono", Monaco, monospace; font-size: 11px;
    background: rgba(var(--surface-rgb), 0.08); border: 1px solid rgba(var(--surface-rgb), 0.12);
    border-radius: 5px; padding: 1px 6px; color: var(--text-secondary); }

  .editor-area { flex-direction: row; }
  #context-panel-container { display: block; position: absolute; right: 0; top: 0; bottom: 0;
    width: 320px; z-index: var(--z-rail); transform: translateX(100%);
    transition: transform 0.2s cubic-bezier(0.4, 0, 0.2, 1); background: var(--primary-dark); }
  #context-panel-container:not(.collapsed) { transform: translateX(0); }
  [data-view-active="context"] #focus-writer-container { display: flex; }
}

/* ---------- Desktop: today's layout ---------- */
@media (min-width: 1024px) {
  .app-header { padding: 1rem 1.5rem; gap: 1rem; }
  .shell-title { font-size: 1.15rem; max-width: none; }
  .cmd-pill { max-width: 520px; height: 40px; }
  .app-header-right { display: flex; align-items: center; gap: 12px; }
  .app-header-right .save-status { display: flex; align-items: center; gap: 7px;
    font-size: 0.8rem; color: var(--text-muted); white-space: nowrap; }
  .save-status .save-dot { width: 7px; height: 7px; border-radius: 99px;
    background: #22c55e; box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.18); }
  .save-status.saving .save-dot { background: #f59e0b; box-shadow: 0 0 0 3px rgba(245, 158, 11, 0.18); }
  .save-status.dirty .save-dot { background: var(--text-muted); box-shadow: none; }

  #context-panel-container { position: static; width: 380px; transform: none;
    flex-shrink: 0; height: 100%; transition: none; }
  #context-panel-container.collapsed { width: 0; overflow: hidden; }
}

/* Hover styling only where a real pointer exists — otherwise taps leave
   sticky hover states on touch devices. */
@media (hover: hover) {
  .cmd-pill:hover { background: rgba(var(--surface-rgb), 0.08); border-color: rgba(var(--surface-rgb), 0.18); }
  .header-btn:hover { background: rgba(var(--accent-rgb), 0.2); border-color: rgba(var(--accent-rgb), 0.5); }
  .nav-item:hover { color: var(--text-primary); }
  .sheet-item:hover { background: rgba(var(--surface-rgb), 0.08); }
  .view-seg button:not(.seg-on):hover { color: var(--text-primary); background: rgba(var(--surface-rgb), 0.06); }
}
```

- [ ] **Step 6: Rewrite the `index.html` body and head**

Delete the entire inline `<style>` block (lines 33–304) and link `shell.css` after `main.css`. Replace the `<body>` content:

```html
<body>
  <div class="app-container" data-view-active="editor">
    <header class="app-header" id="appHeader"></header>

    <div class="editor-area">
      <div id="focus-writer-container"></div>
      <div id="context-panel-container"></div>
    </div>

    <nav class="bottom-nav" id="bottomNav"></nav>
  </div>

  <script type="module" src="./src/main-focus.js"></script>
</body>
```

The header and nav are now rendered by `AppShell`. Keep the inline theme `<script>` at the top of `<head>` — it prevents the first-paint flash and must stay synchronous.

- [ ] **Step 7: Run the full suite**

Run: `npm test`
Expected: all pass. `viewport-contract.test.js` still requires `tokens.css` first — confirm the link order is `tokens.css`, `main.css`, `shell.css`, then the component sheets.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/styles/shell.css frontend/src/components/app-shell.js \
        frontend/src/components/app-shell.test.js frontend/index.html
git commit -m "feat(frontend): app shell with bottom navigation and sheet styling"
```

---

## Task 8: Wire `AppShell` into `main-focus.js`

The shell renders but nothing is connected yet: view switching, theme, history and save status still run through the old `_setupTopbar` code, which now queries elements that `AppShell` owns.

**Files:**
- Modify: `frontend/src/main-focus.js` (`init`, `_setupTopbar`, `_setView`, `_setupThemeSwitch`, `_setSave`, `_updateNavButtons`, `updateEditIndicator`, `setupGlobalSearch`)

**Interfaces:**
- Consumes: `AppShell` (Task 7), `viewport` (Task 3), `confirmAction` (Task 5).
- Produces: `window.app.shell` — the live `AppShell` instance, used by Plan 2 for badge updates.

- [ ] **Step 1: Construct the shell in `init()`**

Replace the `this._setupTopbar();` call (line 94) with shell construction. Keep `_setView` as the behavior owner; `AppShell` only reports intent.

```js
    this.shell = new AppShell({
      onViewChange: (view) => this._setView(view),
      onCommand: (id) => this._runShellCommand(id),
    });
    window.appShell = this.shell;

    document.getElementById('cmdPill')?.addEventListener('click', () => this.commandPalette?.open());
    document.getElementById('toggleRail')?.addEventListener('click', () => this.contextPanel?.toggleCollapse());
    this._setupThemeSwitch();
```

Add `import { AppShell } from './components/app-shell.js';`.

Note the ordering constraint: `AppShell` renders `#cmdPill` and `#toggleRail`, so those listeners must be attached **after** the constructor. The old listener on line 71 for `toggleRail` runs before the header exists — delete it.

- [ ] **Step 2: Route shell commands**

Add the method:

```js
  _runShellCommand(id) {
    switch (id) {
      case 'theme-light': return this._applyTheme('light');
      case 'theme-system': return this._applyTheme('system');
      case 'theme-dark': return this._applyTheme('dark');
      case 'back': return this._goBack();
      case 'forward': return this._goForward();
      case 'new-session': return this.editor.newSession();
      case 'import': return this.editor.openFileUpload();
      case 'delete': return this.deleteCurrentNote();
    }
  }
```

Check the exact name of the file-upload entry point in `focus-writer.js` — it is the handler behind `data-action="upload-files"` (see the delegation at `focus-writer.js:431`). If that branch calls an inline closure rather than a method, extract it to `openFileUpload()` first so both the toolbar and the sheet can call it.

- [ ] **Step 2b: Rework the theme switch**

`_setupThemeSwitch` (line 477) queries `#themeSeg`, which no longer exists. Split it: `_applyTheme(mode)` keeps the body of the old `applyTheme` closure minus the `themeSeg` button-class loop; `_setupThemeSwitch()` shrinks to reading `localStorage` and calling `_applyTheme(current)` plus the `matchMedia` follow listener.

```js
  _applyTheme(mode) {
    if (mode === 'light' || mode === 'dark') {
      document.documentElement.setAttribute('data-theme', mode);
      localStorage.setItem('agentic_theme', mode);
    } else {
      document.documentElement.removeAttribute('data-theme');
      localStorage.removeItem('agentic_theme');
    }
    window.dispatchEvent(new CustomEvent('agentic:themechange', { detail: { mode } }));
  }

  _setupThemeSwitch() {
    this._applyTheme(localStorage.getItem('agentic_theme') || 'system');
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      if (!document.documentElement.hasAttribute('data-theme')) {
        window.dispatchEvent(new CustomEvent('agentic:themechange', { detail: { mode: 'system' } }));
      }
    });
  }
```

- [ ] **Step 3: Make `_setView` drive the container attribute**

`_setView` (line 506) toggles `seg-on` classes itself; that is now the shell's job. Rewrite:

```js
  _setView(view) {
    this.shell.setView(view);
    document.querySelector('.app-container')?.setAttribute('data-view-active', view);

    if (view === 'graph') {
      this.timelineView?.hide();
      this.graphView?.show(this.currentEditingNoteId);
    } else if (view === 'timeline') {
      this.graphView?.hide();
      this.timelineView?.show();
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

`contextPanel.expand()` does not exist yet. Add it to `context-panel.js` next to `toggleCollapse()` (line 1405). The collapse flag is named **`isCollapsed`** and is mirrored into `localStorage` under `ctx_rail_collapsed`, so `expand()` must write both to stay consistent with `toggleCollapse()`:

```js
  expand() {
    this.isCollapsed = false;
    try { localStorage.setItem("ctx_rail_collapsed", "0"); } catch (_) {}
    this.applyRailState();
  }
```

- [ ] **Step 4: Route save status and title through the shell**

In `_setSave` (line 522), replace the direct DOM writes with `this.shell.setSaveState(...)`:

```js
  _setSave(state) {
    if (state === 'saving') {
      this.shell.setSaveState('saving', 'Speichert…');
    } else if (state === 'dirty') {
      this.shell.setSaveState('dirty', 'Ungespeichert');
    } else {
      this._savedAt = Date.now();
      this.shell.setSaveState('saved', 'Gespeichert · gerade eben');
      this._tickSave();
    }
  }
```

In `updateEditIndicator` (line 425), replace the `.app-title` innerHTML write — that element no longer exists — with `this.shell.setTitle(...)`:

```js
  updateEditIndicator() {
    const deleteBtn = document.querySelector('[data-action="delete"]');
    if (deleteBtn) deleteBtn.disabled = !this.currentEditingNoteId;
    this.shell.setTitle(this.currentEditingNoteId ? '✏️ Notiz' : '');
  }
```

- [ ] **Step 5: Remove the dead search wiring**

`setupGlobalSearch()` (line 336) binds `#globalSearch`, which has never existed in `index.html`. It returns early, so `focusSearch()` is a silent no-op and `searchByTag()` throws on `this.searchInput.value`. Delete `setupGlobalSearch()`, delete its call in `init()`, delete the `this.searchInput` field, and point both remaining users at the palette:

```js
  focusSearch() {
    this.commandPalette?.open();
  }

  async searchByTag(tag) {
    this.performSearch(`#${tag}`);
  }
```

- [ ] **Step 6: Remove `_setupTopbar` and `_updateNavButtons`**

Delete `_setupTopbar()` (line 461). `_updateNavButtons()` (line 324) writes to `#navBack`/`#navForward`, which the shell no longer renders — delete the method and its three call sites in `_applyNote`, `_goBack` and `_goForward`. History remains reachable through the `⋯` sheet and the palette.

- [ ] **Step 7: Verify the desktop app end to end**

Run `npm run dev` at desktop width and confirm: view switching via the segmented control; ⌘K palette; Kontext toggle; theme switching through the `⋯` sheet in all three positions with a reload in between; save status transitions on edit and save; note load from the context panel.

- [ ] **Step 8: Verify the phone layout**

In device emulation (iPhone 14, 390×844): bottom nav visible with four items; the segmented control, rail toggle and save status hidden; tapping each tab switches views; no horizontal scroll; the top bar sits below the notch.

- [ ] **Step 9: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/src/main-focus.js frontend/src/components/context-panel.js
git commit -m "feat(frontend): route view switching, theme and save state through AppShell"
```

---

## Task 9: Editor toolbar — 6 primary actions plus an overflow sheet

20 buttons in one non-wrapping row shrink to 32px on phones. Because the toolbar dispatches through delegation on `[data-action]` (`focus-writer.js:431`), the markup can be regrouped freely **as long as every `data-action` value survives**.

**Files:**
- Modify: `frontend/src/components/focus-writer.js` (toolbar template ~lines 92–245; add `_openToolbarOverflow`)
- Modify: `frontend/src/styles/focus-writer.css`
- Create: `frontend/src/components/toolbar-actions.js`
- Create: `frontend/src/components/toolbar-actions.test.js`

**Interfaces:**
- Consumes: `openSheet` (Task 4), `viewport` (Task 3).
- Produces:
  - `PRIMARY_ACTIONS: string[]` — the six `data-action` values kept in the phone toolbar.
  - `OVERFLOW_ACTIONS: Array<{ id: string, label: string, icon: string }>` — everything else, for the sheet.
  - `allActionIds(): string[]` — union, used by the parity test.

- [ ] **Step 1: Write the failing parity test**

The one thing that must never break: no action may be lost in the regrouping.

Create `src/components/toolbar-actions.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { PRIMARY_ACTIONS, OVERFLOW_ACTIONS, allActionIds } from "./toolbar-actions.js";

/** Every data-action the editor's delegation handler can dispatch. */
function actionsHandledBySource() {
  const src = readFileSync(resolve(process.cwd(), "src/components/focus-writer.js"), "utf8");
  const body = src.slice(src.indexOf("const action = btn.dataset.action;"));
  return [...body.matchAll(/case\s+"([a-z0-9-]+)":/g)].map((m) => m[1]);
}

describe("toolbar action inventory", () => {
  it("keeps exactly six primary actions", () => {
    expect(PRIMARY_ACTIONS).toHaveLength(6);
  });

  it("never lists an action in both groups", () => {
    const overflow = OVERFLOW_ACTIONS.map((a) => a.id);
    expect(PRIMARY_ACTIONS.filter((id) => overflow.includes(id))).toEqual([]);
  });

  it("gives every overflow entry a German label", () => {
    for (const action of OVERFLOW_ACTIONS) {
      expect(action.label, `${action.id} has no label`).toBeTruthy();
      expect(action.label).not.toMatch(/^[a-z-]+$/);
    }
  });

  it("covers every action the editor can dispatch", () => {
    const handled = actionsHandledBySource();
    const covered = allActionIds();
    const missing = handled.filter((id) => !covered.includes(id));
    expect(missing, `actions reachable in focus-writer.js but unreachable from the UI: ${missing.join(", ")}`).toEqual([]);
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/components/toolbar-actions.test.js`
Expected: FAIL — cannot resolve `./toolbar-actions.js`.

- [ ] **Step 3: Read the real action list**

Run: `grep -n 'data-action="' frontend/src/components/focus-writer.js | grep -o 'data-action="[a-z0-9-]*"' | sort -u`

This is the authoritative inventory. The list below must match it; if the source has an action not shown here, add it to `OVERFLOW_ACTIONS` with a German label.

- [ ] **Step 4: Create the inventory module**

Create `src/components/toolbar-actions.js`:

```js
/**
 * Toolbar action inventory.
 *
 * The phone toolbar shows six actions; everything else moves into an overflow
 * sheet. Kept in its own module so a test can prove no action from
 * focus-writer.js's delegation handler becomes unreachable.
 */

export const PRIMARY_ACTIONS = ["undo", "bold", "italic", "bullet-list", "link", "save"];

export const OVERFLOW_ACTIONS = [
  { id: "redo", label: "Wiederholen", icon: "↷" },
  { id: "underline", label: "Unterstrichen", icon: "U" },
  { id: "strike", label: "Durchgestrichen", icon: "S" },
  { id: "ordered-list", label: "Nummerierte Liste", icon: "1." },
  { id: "task-list", label: "Aufgabenliste", icon: "☑" },
  { id: "align-left", label: "Linksbündig", icon: "⬅" },
  { id: "align-center", label: "Zentriert", icon: "↔" },
  { id: "align-right", label: "Rechtsbündig", icon: "➡" },
  { id: "image", label: "Bild einfügen", icon: "🖼" },
  { id: "table", label: "Tabelle einfügen", icon: "▦" },
  { id: "code-block", label: "Codeblock", icon: "</>" },
  { id: "upload-files", label: "Dateien importieren", icon: "⬆" },
  { id: "new-session", label: "Neue Session", icon: "＋" },
  { id: "fullscreen", label: "Vollbild", icon: "⛶" },
  { id: "delete", label: "Notiz löschen", icon: "🗑" },
];

export function allActionIds() {
  return [...PRIMARY_ACTIONS, ...OVERFLOW_ACTIONS.map((a) => a.id)];
}
```

- [ ] **Step 5: Run the parity test and reconcile**

Run: `npm test src/components/toolbar-actions.test.js`
Expected: PASS. If "covers every action" fails, the listed ids are the ones the real source dispatches but this module omits — add each with a German label. Do not delete cases from `focus-writer.js` to make the test pass.

- [ ] **Step 6: Add the overflow entry point to `focus-writer.js`**

Add the imports and a method that reuses the existing delegation by synthesising a click on the real button — that way the overflow sheet and the toolbar cannot drift apart in behaviour:

```js
import { openSheet } from "./sheet.js";
import { OVERFLOW_ACTIONS } from "./toolbar-actions.js";
```

```js
  async _openToolbarOverflow() {
    const items = OVERFLOW_ACTIONS.map((a) => ({
      id: a.id,
      icon: a.icon,
      label: a.label,
      danger: a.id === "delete",
      disabled: a.id === "delete" && !this.currentNoteId,
    }));
    const choice = await openSheet({ title: "Werkzeuge", items });
    if (!choice) return;
    this.handleToolbarAction(choice);
  }
```

The delegation block at `focus-writer.js:431-435` currently reads the action and switches inline. Extract that switch body into `handleToolbarAction(action)` and have the listener call it, so both entry points share one implementation:

```js
    toolbar.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn) return;
      this.handleToolbarAction(btn.dataset.action);
    });
```

- [ ] **Step 7: Add the overflow button to the toolbar markup**

Keep the full desktop toolbar exactly as it is and append one more button to `.toolbar-right`. CSS decides which buttons are visible per breakpoint — the DOM stays identical, per the global constraints.

```html
            <button class="toolbar-btn toolbar-overflow" data-action="overflow" aria-label="Weitere Werkzeuge" title="Weitere Werkzeuge">
              <i class="fa-solid fa-ellipsis"></i>
            </button>
```

Add the case to `handleToolbarAction`:

```js
      case "overflow":
        this._openToolbarOverflow();
        break;
```

`overflow` belongs in neither group: it is chrome, not an editing action, so putting it in `PRIMARY_ACTIONS` would miscount the six, and putting it in `OVERFLOW_ACTIONS` would list the sheet inside itself. Exempt it in the parity test instead — add this constant to `toolbar-actions.test.js` and filter it out of `actionsHandledBySource()`:

```js
/** Toolbar chrome, not an editing action — must not appear in either group. */
const CHROME_ACTIONS = ["overflow"];
```

```js
  return [...body.matchAll(/case\s+"([a-z0-9-]+)":/g)]
    .map((m) => m[1])
    .filter((id) => !CHROME_ACTIONS.includes(id));
```

- [ ] **Step 8: Add the mobile-first toolbar CSS**

In `focus-writer.css`, replace the existing `@media (max-width: 768px)` block (line 599) with mobile-first rules:

```css
/* Phone: six primary actions plus the overflow button. Everything else is in
   the DOM but hidden — the sheet reaches it through the same delegation. */
.editor-toolbar { padding: 0.5rem 0.75rem; gap: 0.25rem; }
.toolbar-btn { min-width: var(--touch-min); min-height: var(--touch-min);
  touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
.toolbar-divider { display: none; }

.editor-toolbar [data-action] { display: none; }
.editor-toolbar [data-action="undo"],
.editor-toolbar [data-action="bold"],
.editor-toolbar [data-action="italic"],
.editor-toolbar [data-action="bullet-list"],
.editor-toolbar [data-action="link"],
.editor-toolbar [data-action="save"],
.editor-toolbar [data-action="overflow"] { display: inline-flex; }

.editor-content { padding: 1rem; }
.focus-writer-editor { font-size: var(--text-body); }

@media (min-width: 640px) {
  .editor-toolbar { padding: 0.75rem 1rem; gap: 0.5rem; }
  .editor-toolbar [data-action] { display: inline-flex; }
  .editor-toolbar [data-action="overflow"] { display: none; }
  .toolbar-divider { display: block; }
}
```

Guard the remaining `:hover` rules in this file with `@media (hover: hover)`; in particular remove `transform: translateY(-1px/-2px)` from the touch path.

- [ ] **Step 9: Verify both layouts**

Phone emulation: exactly seven visible toolbar buttons, each ≥44px, no horizontal scroll; the `⋯` sheet lists every remaining tool; picking "Vollbild" and "Codeblock" performs the same action as the desktop button. Desktop: the toolbar is unchanged and the overflow button is hidden.

- [ ] **Step 10: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/src/components/toolbar-actions.js frontend/src/components/toolbar-actions.test.js \
        frontend/src/components/focus-writer.js frontend/src/styles/focus-writer.css
git commit -m "feat(frontend): compact editor toolbar with an overflow sheet on phones"
```

---

## Task 10: Keyboard-aware format bar

On a phone the six-button toolbar sits at the top of the editor, far from the thumbs and often scrolled away. Tiptap's `BubbleMenu` cannot fill the gap: on iOS it competes with the native selection handles and callout menu. A bar docked above the keyboard replaces it.

**Files:**
- Modify: `frontend/src/components/focus-writer.js` (`BubbleMenu` registration, `init`)
- Modify: `frontend/src/styles/focus-writer.css`

**Interfaces:**
- Consumes: `viewport.onKeyboard`, `--kb-height` (Tasks 2–3), `PRIMARY_ACTIONS` (Task 9).
- Produces: nothing consumed by later tasks.

- [ ] **Step 1: Register `BubbleMenu` only off-phone**

In the extension list (`focus-writer.js`, the `BubbleMenu.configure({...})` entry), make registration conditional. Tiptap extensions are fixed at construction time, so this is decided once, at editor creation:

```js
        ...(viewport.isPhone()
          ? []
          : [
              BubbleMenu.configure({
                element: this.bubbleMenuElement,
                tippyOptions: { duration: 100, placement: "top" },
              }),
            ]),
```

Add `import viewport from "../services/viewport.js";`. Because `viewport.start()` runs first in `main-focus.js:init()` (Task 3, Step 5), `isPhone()` is already accurate here.

- [ ] **Step 2: Give the bubble-menu element a second role**

The `#bubbleMenu` element (built at `focus-writer.js:246-270`) already holds seven formatting buttons wired through the same delegation. On phones, reuse it as the docked bar instead of a floating popover — add the class in `init()` after the container render:

```js
    if (viewport.isPhone()) {
      this.bubbleMenuElement?.classList.add("format-bar");
    }
```

- [ ] **Step 3: Style the docked bar**

In `focus-writer.css`:

```css
/* Phone: the bubble menu becomes a bar docked above the software keyboard.
   --kb-height is published by services/viewport.js; it is 0 when the keyboard
   is closed, which parks the bar just above the bottom nav. */
.bubble-menu.format-bar {
  position: fixed;
  left: 0; right: 0;
  bottom: calc(var(--kb-height) + var(--safe-b));
  z-index: var(--z-nav);
  display: flex;
  gap: 4px;
  padding: 6px calc(8px + var(--safe-l)) 6px calc(8px + var(--safe-r));
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
  background: rgba(var(--panel-rgb), 0.98);
  border-top: 1px solid var(--border-subtle);
  transform: none;
}
.bubble-menu.format-bar .bubble-btn {
  min-width: var(--touch-min);
  min-height: var(--touch-min);
  flex-shrink: 0;
  touch-action: manipulation;
}
/* Only while the editor has focus — otherwise it covers the bottom nav. */
.bubble-menu.format-bar:not(.format-bar-on) { display: none; }
```

- [ ] **Step 4: Toggle the bar with editor focus**

In `init()`, after the Tiptap editor is constructed:

```js
    if (viewport.isPhone()) {
      const bar = this.bubbleMenuElement;
      this.editor.on("focus", () => bar?.classList.add("format-bar-on"));
      this.editor.on("blur", () => {
        // Delay so a tap on the bar itself does not blur-then-hide before the
        // click lands.
        setTimeout(() => {
          if (!bar?.contains(document.activeElement)) bar?.classList.remove("format-bar-on");
        }, 150);
      });
    }
```

- [ ] **Step 5: Keep the caret visible**

Long notes scroll the caret under the keyboard. Add to `init()`:

```js
    if (viewport.isPhone()) {
      this.editor.on("selectionUpdate", () => {
        clearTimeout(this._caretScrollTimer);
        this._caretScrollTimer = setTimeout(() => {
          const sel = window.getSelection();
          if (!sel || !sel.rangeCount) return;
          const rect = sel.getRangeAt(0).getBoundingClientRect();
          if (!rect || (!rect.top && !rect.height)) return;
          const safeBottom = window.innerHeight - viewport.keyboardHeight - 96;
          if (rect.bottom > safeBottom) {
            document.querySelector(".editor-content")?.scrollBy({ top: rect.bottom - safeBottom, behavior: "smooth" });
          }
        }, 80);
      });
    }
```

- [ ] **Step 6: Disable table column resizing on phones**

`Table.configure({ resizable: true })` gives a drag handle a few pixels wide — unusable by touch and easy to trigger accidentally while scrolling:

```js
        Table.configure({ resizable: !viewport.isPhone() }),
```

- [ ] **Step 7: Set input hints**

On the command pill's input inside `command-palette.js` and any other text input, add `inputmode`, `enterkeyhint`, `autocapitalize="off"`, `autocorrect="off"` and confirm the font-size is `var(--text-input-min)` (16px) so iOS does not zoom on focus.

- [ ] **Step 8: Verify on a real device**

Emulation cannot produce a software keyboard, so this step requires a phone. Serve over Tailscale (`npm run dev` is already reachable at `scopallab.taild07e2d.ts.net:5173`; `vite.config.js:allowedHosts` covers it) and check: focusing the editor raises the bar directly above the keyboard; the bottom nav hides; typing near the bottom keeps the caret visible; dismissing the keyboard restores the nav; the bar disappears when the editor loses focus.

- [ ] **Step 9: Verify desktop is untouched**

At desktop width the floating `BubbleMenu` still appears on text selection, and no `.format-bar` class is applied.

- [ ] **Step 10: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/src/components/focus-writer.js frontend/src/styles/focus-writer.css \
        frontend/src/components/command-palette.js
git commit -m "feat(frontend): keyboard-docked format bar replacing the bubble menu on phones"
```

---

## Task 11: Touch-target and hover sweep for the shell surfaces

The last pass over the surfaces this plan touched. Panel-specific sweeps for graph, timeline and context happen in Plan 2.

**Files:**
- Modify: `frontend/src/styles/shell.css`, `frontend/src/styles/focus-writer.css`, `frontend/src/styles/toast.css`, `frontend/src/styles/context-panel.css`
- Create: `frontend/src/styles/touch-contract.test.js`

**Interfaces:**
- Consumes: `--touch-min` (Task 2).
- Produces: a guard test that fails when a new interactive rule ships without a touch minimum.

- [ ] **Step 1: Write the failing guard test**

Create `src/styles/touch-contract.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const SHEETS = ["shell.css", "focus-writer.css", "toast.css", "context-panel.css"];
const read = (f) => readFileSync(resolve(process.cwd(), "src/styles", f), "utf8");

describe("touch contract", () => {
  it("declares no interactive element smaller than the touch minimum", () => {
    const offenders = [];
    for (const file of SHEETS) {
      const css = read(file).replace(/\/\*[\s\S]*?\*\//g, "");
      for (const match of css.matchAll(/(min-width|min-height|width|height):\s*(\d+)px/g)) {
        const px = Number(match[2]);
        // Only flag values that look like a control box, not icons or borders.
        if (px >= 20 && px < 44) offenders.push(`${file}: ${match[0]}`);
      }
    }
    expect(offenders, `sub-44px control sizes: ${offenders.join(" | ")}`).toEqual([]);
  });

  it("guards every hover rule behind a hover media query", () => {
    for (const file of SHEETS) {
      const css = read(file).replace(/\/\*[\s\S]*?\*\//g, "");
      const hoverBlocks = [...css.matchAll(/@media[^{]*\(hover:\s*hover\)[^{]*\{/g)];
      const totalHovers = (css.match(/:hover/g) || []).length;
      if (totalHovers === 0) continue;
      expect(hoverBlocks.length, `${file} uses :hover but has no (hover: hover) guard`).toBeGreaterThan(0);
    }
  });
});
```

- [ ] **Step 2: Run to see the offenders**

Run: `npm test src/styles/touch-contract.test.js`
Expected: FAIL, listing every sub-44px control size and each unguarded stylesheet. This is the work list.

- [ ] **Step 3: Raise the offending sizes**

Replace each flagged control size with `var(--touch-min)` on phones, restoring the compact value inside `@media (min-width: 1024px)` so desktop density is unchanged. Where the flagged value is a decorative box rather than a control (an icon slot, an avatar, a colour swatch), either raise the containing button instead or drop the rule below 20px — do not weaken the test threshold.

- [ ] **Step 4: Move hover rules behind the guard**

In each stylesheet, gather the `:hover` rules into a trailing `@media (hover: hover) { … }` block. Add the matching `:active` state for touch feedback wherever hover was the only response:

```css
.toolbar-btn:active { background: rgba(var(--surface-rgb), 0.12); }
.nav-item:active { opacity: 0.7; }
.sheet-item:active { background: rgba(var(--surface-rgb), 0.12); }
```

- [ ] **Step 5: Lift the toast container above the bottom nav**

`toast.css:6-14` pins the container to `top: 1rem; right: 1rem`, which on a phone lands under the notch. Make it bottom-anchored on phones and keep it top-right from tablet up:

```css
.toast-container {
  position: fixed;
  z-index: var(--z-toast);
  display: flex; flex-direction: column; gap: 0.75rem;
  pointer-events: none;
  left: calc(0.75rem + var(--safe-l));
  right: calc(0.75rem + var(--safe-r));
  bottom: calc(var(--bottom-nav-h) + var(--safe-b) + 0.75rem);
  top: auto;
}

@media (min-width: 640px) {
  .toast-container {
    left: auto; bottom: auto;
    top: calc(1rem + var(--safe-t));
    right: calc(1rem + var(--safe-r));
  }
}
```

- [ ] **Step 6: Add `aria-label` to icon-only controls in these files**

Every `title="…"` on a button with no text content gets a matching `aria-label` with the same German string. `title` stays for desktop tooltips. Scope for this task: `focus-writer.js` toolbar and bubble menu, `app-shell.js` (already done), `sheet.js` (already done). The remaining files are covered in Plan 2.

Run to find them: `grep -n 'title="' frontend/src/components/focus-writer.js | grep -v aria-label`

- [ ] **Step 7: Run the guard test until green**

Run: `npm test src/styles/touch-contract.test.js`
Expected: PASS.

- [ ] **Step 8: Full verification pass**

Phone emulation at 320px, 360px and 390px: no horizontal page scroll anywhere; every control ≥44px; toasts sit above the bottom nav; no sticky hover after tapping. Desktop at 1440px: unchanged density, hover states still work.

- [ ] **Step 9: Run the full suite and commit**

Run: `npm test`
Expected: all pass.

```bash
git add frontend/src/styles/
git commit -m "feat(frontend): touch targets, hover guards and safe-area toasts for the shell"
```

---

## Plan 1 completion criteria

- [ ] `npm test` green, including the four new guard tests (viewport contract, main.css liveness, toolbar parity, touch contract).
- [ ] Phone (390×844): bottom nav works, editor writable, format bar tracks the keyboard, no horizontal scroll, nothing under the notch or home indicator.
- [ ] Tablet (768×1024): segmented control visible, no bottom nav, Kontext slides over.
- [ ] Desktop (1440×900): layout, density, shortcuts and visuals identical to `main` before this plan.
- [ ] No `confirm()` remains in live code.

**Next:** `docs/superpowers/plans/2026-07-30-mobile-02-panels.md` (Kontext, Graph, Timeline, palette and modals).
