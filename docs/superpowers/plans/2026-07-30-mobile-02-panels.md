# Mobile-First KB — Plan 2: Panels Implementation Plan

> **STATUS: **COMPLETE (2026-07-30, merged `5f3e1a4`).** Known limitations: `docs/superpowers/qa/2026-07-30-mobile-qa-report.md` §7.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the four content surfaces — Kontext, Graph, Timeline and the command palette, plus the import/drawing/lookup modals — genuinely usable by touch, replacing every hover-only affordance with a tap path.

**Architecture:** Each panel keeps its existing rendering code; the mobile work adds a touch entry point beside the existing pointer one and lets CSS decide the layout. Two shared utilities are introduced first (`long-press.js`, `virtual-list.js`) so the same recognizer and the same windowing math serve every panel.

**Tech Stack:** Vite 5, vanilla ES modules, d3 7 (graph + timeline), vitest 2 + jsdom.

**Prerequisite:** Plan 1 (`2026-07-30-mobile-01-foundation-and-shell.md`) is complete and merged. This plan consumes `viewport`, `openSheet`, `confirmAction` and the `--touch-min` / `--safe-*` / `--z-*` tokens it established.

**Spec:** `docs/superpowers/specs/2026-07-30-mobile-first-kb-upgrade-design.md` (§2.4 touch audit, §5 panel table, §6 touch UX).

## Global Constraints

- All work happens in `frontend/`. **No API changes.**
- Breakpoints: phone `< 640px`, tablet `640–1023px`, desktop `≥ 1024px`, mobile-first `min-width` queries.
- **The DOM is identical at every breakpoint.**
- **Desktop must not change** at `≥ 1024px`. Verify before every commit.
- UI copy is **German**; repo artifacts are **English**.
- Touch targets `--touch-min: 44px`.
- **No information may be reachable only by hover.** Every `mouseenter` affordance keeps its pointer behavior and gains an equivalent tap behavior.
- The `touch-contract.test.js` and `main-css-liveness.test.js` guards from Plan 1 must stay green; new stylesheets get added to their file lists.
- Commit after every task. Run `npm test` before every commit.

---

## File Structure

| File | Status | Responsibility |
|---|---|---|
| `frontend/src/utils/long-press.js` | Create | Long-press recognizer with movement cancellation |
| `frontend/src/utils/long-press.test.js` | Create | Pointer-event state machine tests |
| `frontend/src/utils/virtual-list.js` | Create | Windowing math + DOM windowing for long lists |
| `frontend/src/utils/virtual-list.test.js` | Create | Pure windowing tests |
| `frontend/src/components/context-panel.js` | Modify | Collapsible sections, tap cards, badge reporting |
| `frontend/src/styles/context-panel.css` | Modify | Mobile-first, full-view mode |
| `frontend/src/components/graph-view.js` | Modify | Touch gestures, tap info card, HUD chip, hit areas, node cap |
| `frontend/src/components/timeline-view.js` | Modify | Touch brush, row action sheet, toolbar wrap, virtualized list |
| `frontend/src/components/command-palette.js` | Modify | Full-screen on phone, keyboard-aware list |
| `frontend/src/components/file-upload-modal.js` | Modify | Tap-to-pick, drag & drop desktop-only |
| `frontend/src/styles/file-upload-modal.css` | Modify | Full-screen sheet on phone |
| `frontend/src/components/drawing-modal.js` | Modify | 44px tools, full-screen canvas |
| `frontend/src/components/lookup-card.js` | Modify | Sheet on phone, popover on desktop |
| `frontend/src/components/node-hover-card.js` | Modify | Sheet on phone, popover on desktop |

---

## Task 1: `long-press.js` — one recognizer for every panel

**Files:**
- Create: `frontend/src/utils/long-press.js`
- Create: `frontend/src/utils/long-press.test.js`

**Interfaces:**
- Consumes: nothing.
- Produces: `onLongPress(element: HTMLElement, handler: (event: PointerEvent) => void, options?: { delay?: number, moveTolerance?: number, selector?: string }): () => void` — returns an unsubscribe function. When `selector` is given, the handler fires only for descendants matching it (event delegation), and the matched element is available as `event.longPressTarget`.

- [ ] **Step 1: Write the failing tests**

Create `src/utils/long-press.test.js`:

```js
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { onLongPress } from "./long-press.js";

function pointer(type, { x = 0, y = 0, id = 1 } = {}) {
  const e = new Event(type, { bubbles: true });
  e.clientX = x;
  e.clientY = y;
  e.pointerId = id;
  return e;
}

let root;
beforeEach(() => {
  vi.useFakeTimers();
  document.body.innerHTML = `<div id="root"><button class="row" data-id="a">A</button></div>`;
  root = document.getElementById("root");
});
afterEach(() => vi.useRealTimers());

describe("onLongPress", () => {
  it("fires after the delay", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(500);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("does not fire before the delay", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(300);
    expect(handler).not.toHaveBeenCalled();
  });

  it("cancels when the pointer lifts early", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(200);
    root.dispatchEvent(pointer("pointerup"));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });

  it("cancels when the pointer moves past the tolerance — a scroll, not a press", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown", { x: 0, y: 0 }));
    root.dispatchEvent(pointer("pointermove", { x: 0, y: 30 }));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });

  it("tolerates small jitter", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown", { x: 0, y: 0 }));
    root.dispatchEvent(pointer("pointermove", { x: 3, y: 4 }));
    vi.advanceTimersByTime(500);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("cancels on pointercancel", () => {
    const handler = vi.fn();
    onLongPress(root, handler);
    root.dispatchEvent(pointer("pointerdown"));
    root.dispatchEvent(pointer("pointercancel"));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });

  it("respects a delegation selector and exposes the matched element", () => {
    const handler = vi.fn();
    onLongPress(root, handler, { selector: ".row" });
    const row = root.querySelector(".row");
    row.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(500);
    expect(handler).toHaveBeenCalledTimes(1);
    expect(handler.mock.calls[0][0].longPressTarget).toBe(row);
  });

  it("ignores presses outside the selector", () => {
    const handler = vi.fn();
    onLongPress(root, handler, { selector: ".nope" });
    root.querySelector(".row").dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });

  it("stops firing after unsubscribe", () => {
    const handler = vi.fn();
    const off = onLongPress(root, handler);
    off();
    root.dispatchEvent(pointer("pointerdown"));
    vi.advanceTimersByTime(500);
    expect(handler).not.toHaveBeenCalled();
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/utils/long-press.test.js`
Expected: FAIL — cannot resolve `./long-press.js`.

- [ ] **Step 3: Implement**

Create `src/utils/long-press.js`:

```js
/**
 * Long-press recognizer.
 *
 * On touch there is no right-click, so a press-and-hold opens the action menu.
 * The movement tolerance is what separates a press from the start of a scroll —
 * without it, every flick through a list fires a menu.
 */

const DEFAULT_DELAY = 500;
const DEFAULT_MOVE_TOLERANCE = 10;

export function onLongPress(element, handler, { delay = DEFAULT_DELAY, moveTolerance = DEFAULT_MOVE_TOLERANCE, selector = null } = {}) {
  let timer = null;
  let startX = 0;
  let startY = 0;

  const cancel = () => {
    clearTimeout(timer);
    timer = null;
  };

  const onDown = (event) => {
    const target = selector ? event.target.closest?.(selector) : element;
    if (!target) return;
    startX = event.clientX ?? 0;
    startY = event.clientY ?? 0;
    cancel();
    timer = setTimeout(() => {
      timer = null;
      event.longPressTarget = target;
      handler(event);
    }, delay);
  };

  const onMove = (event) => {
    if (!timer) return;
    const dx = (event.clientX ?? 0) - startX;
    const dy = (event.clientY ?? 0) - startY;
    if (Math.hypot(dx, dy) > moveTolerance) cancel();
  };

  element.addEventListener("pointerdown", onDown);
  element.addEventListener("pointermove", onMove);
  element.addEventListener("pointerup", cancel);
  element.addEventListener("pointercancel", cancel);
  element.addEventListener("pointerleave", cancel);

  return () => {
    cancel();
    element.removeEventListener("pointerdown", onDown);
    element.removeEventListener("pointermove", onMove);
    element.removeEventListener("pointerup", cancel);
    element.removeEventListener("pointercancel", cancel);
    element.removeEventListener("pointerleave", cancel);
  };
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test src/utils/long-press.test.js`
Expected: PASS, 9 tests.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/utils/long-press.js frontend/src/utils/long-press.test.js
git commit -m "feat(frontend): long-press recognizer with scroll-aware cancellation"
```

---

## Task 2: `virtual-list.js` — windowed rendering

The timeline pages in 100 rows at a time (`PAGE_SIZE = 100`, `timeline-view.js:28`) and appends via "Mehr laden", so a browsing session easily reaches several hundred DOM rows, each with chips and a button. Windowing keeps that flat.

**Files:**
- Create: `frontend/src/utils/virtual-list.js`
- Create: `frontend/src/utils/virtual-list.test.js`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `windowFor({ scrollTop, viewportHeight, rowHeight, total, overscan }): { start: number, end: number, padTop: number, padBottom: number }` (pure)
  - `class VirtualList` — `new VirtualList({ container, rowHeight, overscan, renderRow: (index) => string })`, methods `setTotal(n)`, `refresh()`, `destroy()`

- [ ] **Step 1: Write the failing tests**

Create `src/utils/virtual-list.test.js`:

```js
import { describe, it, expect } from "vitest";
import { windowFor } from "./virtual-list.js";

const base = { rowHeight: 64, viewportHeight: 640, total: 1000, overscan: 3 };

describe("windowFor", () => {
  it("starts at zero when unscrolled", () => {
    const w = windowFor({ ...base, scrollTop: 0 });
    expect(w.start).toBe(0);
    expect(w.padTop).toBe(0);
  });

  it("renders the viewport plus overscan", () => {
    const w = windowFor({ ...base, scrollTop: 0 });
    // 640 / 64 = 10 visible, + 3 overscan below
    expect(w.end).toBe(13);
  });

  it("moves the window as it scrolls", () => {
    const w = windowFor({ ...base, scrollTop: 640 });
    expect(w.start).toBe(7); // 10 - 3 overscan
    expect(w.padTop).toBe(7 * 64);
  });

  it("never starts before zero", () => {
    const w = windowFor({ ...base, scrollTop: 64 });
    expect(w.start).toBe(0);
    expect(w.padTop).toBe(0);
  });

  it("never ends past the total", () => {
    const w = windowFor({ ...base, scrollTop: 1000 * 64 });
    expect(w.end).toBe(1000);
    expect(w.padBottom).toBe(0);
  });

  it("keeps padTop + rendered + padBottom equal to the full height", () => {
    const w = windowFor({ ...base, scrollTop: 3200 });
    const rendered = (w.end - w.start) * base.rowHeight;
    expect(w.padTop + rendered + w.padBottom).toBe(base.total * base.rowHeight);
  });

  it("renders everything when the total fits the viewport", () => {
    const w = windowFor({ ...base, total: 5, scrollTop: 0 });
    expect(w.start).toBe(0);
    expect(w.end).toBe(5);
    expect(w.padBottom).toBe(0);
  });

  it("handles an empty list", () => {
    const w = windowFor({ ...base, total: 0, scrollTop: 0 });
    expect(w).toEqual({ start: 0, end: 0, padTop: 0, padBottom: 0 });
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/utils/virtual-list.test.js`
Expected: FAIL — cannot resolve `./virtual-list.js`.

- [ ] **Step 3: Implement**

Create `src/utils/virtual-list.js`:

```js
/**
 * Windowed list rendering.
 *
 * The windowing math is a pure function so it can be tested without layout;
 * VirtualList is the thin DOM wrapper around it. Assumes uniform row height —
 * true for the timeline rows, and the reason rowHeight is a required option
 * rather than measured.
 */

export function windowFor({ scrollTop, viewportHeight, rowHeight, total, overscan = 3 }) {
  if (!total) return { start: 0, end: 0, padTop: 0, padBottom: 0 };

  const visible = Math.ceil(viewportHeight / rowHeight);
  const rawStart = Math.floor(scrollTop / rowHeight) - overscan;
  const start = Math.max(0, rawStart);
  const end = Math.min(total, start + visible + overscan * 2);

  return {
    start,
    end,
    padTop: start * rowHeight,
    padBottom: (total - end) * rowHeight,
  };
}

export class VirtualList {
  constructor({ container, rowHeight, overscan = 3, renderRow }) {
    this.container = container;
    this.rowHeight = rowHeight;
    this.overscan = overscan;
    this.renderRow = renderRow;
    this.total = 0;
    this._frame = null;

    this._onScroll = () => {
      if (this._frame) return;
      this._frame = requestAnimationFrame(() => {
        this._frame = null;
        this.refresh();
      });
    };
    this.container.addEventListener("scroll", this._onScroll, { passive: true });
  }

  setTotal(total) {
    this.total = total;
    this.refresh();
  }

  refresh() {
    const { start, end, padTop, padBottom } = windowFor({
      scrollTop: this.container.scrollTop,
      viewportHeight: this.container.clientHeight || 640,
      rowHeight: this.rowHeight,
      total: this.total,
      overscan: this.overscan,
    });

    const rows = [];
    for (let i = start; i < end; i++) rows.push(this.renderRow(i));

    this.container.innerHTML =
      `<div style="height:${padTop}px"></div>` +
      rows.join("") +
      `<div style="height:${padBottom}px"></div>`;
  }

  destroy() {
    cancelAnimationFrame(this._frame);
    this.container.removeEventListener("scroll", this._onScroll);
  }
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `npm test src/utils/virtual-list.test.js`
Expected: PASS, 8 tests.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/utils/virtual-list.js frontend/src/utils/virtual-list.test.js
git commit -m "feat(frontend): windowed list rendering utility"
```

---

## Task 3: Kontext panel as a phone view

**Files:**
- Modify: `frontend/src/components/context-panel.js` (header render ~line 44, hover-card wiring ~line 1245, add `itemCount()`)
- Modify: `frontend/src/styles/context-panel.css`

**Interfaces:**
- Consumes: `viewport`, `openSheet` (Plan 1).
- Produces: `contextPanel.itemCount(): number` — the total number of result items currently rendered, consumed by `main-focus.js` to drive `shell.setContextBadge()`.

- [ ] **Step 1: Add the item count and wire the badge**

In `context-panel.js`, add a method that reads the already-populated `this.contextData`:

```js
  /** Total renderable items across all sections — drives the bottom-nav badge. */
  itemCount() {
    const d = this.contextData || {};
    return (
      (d.relatedNotes?.items?.length || 0) +
      (d.searchResults?.results?.length || 0) +
      (d.kbRelated?.nodes?.length || 0) +
      (d.backlinks?.items?.length || 0) +
      (d.suggestions?.length || 0)
    );
  }
```

Verify each property path against the real assignments in `render()` — `main-focus.js:385-389` sets `searchResults`, `relatedNotes` and `kbRelated`; the backlinks and suggestions sections (`context-panel.js:1132`, `:1141`) hold theirs. Correct any name that does not match; the badge must never read `undefined`.

In `main-focus.js`, after every `this.contextPanel.loadContext(noteId)` call (there are two: `handleSave` and `_applyNote`), add:

```js
      this.shell.setContextBadge(this.contextPanel.itemCount());
```

and reset it in `_applyNote`'s `noteId === null` branch with `this.shell.setContextBadge(0);`.

- [ ] **Step 2: Make sections collapsible**

Section headers are rendered as `<h4 class="section-title">` in five places (`context-panel.js:633, 650, 828, 1132, 1141`). Convert them to buttons so they are operable by tap and by keyboard. Add a helper near the top of the class and use it at all five sites:

```js
  _sectionHead(title, key, openByDefault = false) {
    const open = this._openSections?.has(key) ?? openByDefault;
    return `<button class="section-title" data-section="${key}" aria-expanded="${open}">
      <span class="section-caret" aria-hidden="true">${open ? "▾" : "▸"}</span>${title}
    </button>`;
  }
```

Initialise `this._openSections = new Set(["related"]);` in the constructor — only the first section starts open on a phone. Add one delegated listener in the panel's setup:

```js
    container.addEventListener("click", (e) => {
      const head = e.target.closest("[data-section]");
      if (!head) return;
      const key = head.dataset.section;
      if (this._openSections.has(key)) this._openSections.delete(key);
      else this._openSections.add(key);
      this.render();
    });
```

- [ ] **Step 3: Give the hover cards a tap path**

`context-panel.js:1245` attaches `mouseenter` → `this._hoverCard.show(...)` and `:1272` `mouseleave` → `hide()`. Keep both for pointer devices and add a long-press path for touch:

```js
import { onLongPress } from "../utils/long-press.js";
import viewport from "../services/viewport.js";
```

At the same place the hover listeners are attached:

```js
      if (viewport.isPhone()) {
        onLongPress(el, () => this._openItemSheet(el), { });
      } else {
        el.addEventListener("mouseenter", () => { /* existing body */ });
        el.addEventListener("mouseleave", () => this._hoverCard.hide());
      }
```

Add the sheet:

```js
  async _openItemSheet(el) {
    const messageId = el.dataset.messageId || el.querySelector("[data-message-id]")?.dataset.messageId;
    if (!messageId) return;
    const choice = await openSheet({
      title: "Notiz",
      items: [
        { id: "open", icon: "↗", label: "Notiz öffnen" },
        { id: "backlink", icon: "⊕", label: "Als Backlink einfügen" },
      ],
    });
    if (choice === "open") this.onItemClick?.("note", messageId);
    if (choice === "backlink") this._insertBacklink(messageId);
  }
```

`_insertBacklink` already exists — it is called from the inline `onclick` at `context-panel.js:700`. Confirm its exact name and signature there and match it.

- [ ] **Step 4: Mobile-first CSS**

In `context-panel.css`, replace the `@media (max-width: 768px)` block (line 402) with mobile-first rules and make the panel fill the view on phones:

```css
/* Phone: Kontext is a full view, not a rail. */
.context-panel { padding: 1rem calc(1rem + var(--safe-r)) calc(1rem + var(--safe-b)) calc(1rem + var(--safe-l));
  height: 100%; max-height: none; overflow-y: auto; overscroll-behavior: contain;
  border-left: none; border-radius: 0; box-sizing: border-box; }

.section-title { display: flex; align-items: center; gap: 8px; width: 100%;
  min-height: var(--touch-min); padding: 0; background: none; border: 0;
  color: var(--text-primary); font-size: var(--text-ui); font-weight: 700;
  text-align: left; cursor: pointer; touch-action: manipulation; }
.section-title[aria-expanded="false"] + * { display: none; }
.section-caret { width: 12px; }

.context-items.images { grid-template-columns: repeat(auto-fill, minmax(100px, 1fr)); }
.context-items.connections { grid-template-columns: 1fr; }
.item-action-btn { min-width: var(--touch-min); min-height: var(--touch-min); touch-action: manipulation; }
.refresh-btn { min-width: var(--touch-min); min-height: var(--touch-min); }

@media (min-width: 640px) {
  .context-items.connections { grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); }
}

@media (min-width: 1024px) {
  /* Desktop density: restore the compact controls. */
  .item-action-btn { min-width: 28px; min-height: 28px; }
  .refresh-btn { min-width: 28px; min-height: 28px; }
  .section-title { min-height: auto; }
  .section-title[aria-expanded="false"] + * { display: block; }
}
```

The last rule matters: **sections never collapse on desktop**, so the desktop rail keeps its full information density.

- [ ] **Step 5: Add `aria-label` to the icon-only buttons**

`context-panel.js` has `title=""` on `#triggerDeepAnalysis`, `#refreshContext`, `.ctx-backlink-btn`, `.view-conversation-btn`, `.view-note-btn`, `.ctx-confirm-btn`, `.ctx-dismiss-btn`. Add a matching `aria-label` with the same German text to each.

- [ ] **Step 6: Verify**

Phone: the Kontext tab fills the screen; the badge shows the item count after a save; section headers toggle; long-pressing an item opens the sheet and both entries work; no horizontal scroll. Desktop: rail is unchanged, all sections expanded, hover cards still appear.

- [ ] **Step 7: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/src/components/context-panel.js frontend/src/styles/context-panel.css frontend/src/main-focus.js
git commit -m "feat(frontend): Kontext panel as a full phone view with tap-reachable cards"
```

---

## Task 4: Graph — touch gestures, tap info card, collapsed HUD

**Files:**
- Modify: `frontend/src/components/graph-view.js` (`_injectStyles`, `_build`, node rendering ~line 288-305, `_onHoverNode` ~368, `_onNode` ~466)

**Interfaces:**
- Consumes: `viewport`, `openSheet` (Plan 1).
- Produces: nothing consumed later.

- [ ] **Step 1: Give nodes a touch-sized hit area**

Node radius comes from `_nodeRadius(d)` and is far below 44px at normal zoom. Add an invisible companion circle inside the same node group so the visual size is unchanged but the target is not. In the node-enter selection (where `circle` and `text` are appended), append the hit circle **first** so it sits behind:

```js
    nodeEnter.append("circle")
      .attr("class", "gv-hit")
      .attr("r", 22)
      .attr("fill", "transparent")
      .attr("pointer-events", "all");
```

Add to the injected CSS: `.gv-node .gv-hit{cursor:pointer}`.

- [ ] **Step 2: Let d3 own the gestures**

In `_injectStyles`, add `touch-action:none` to the SVG so the browser does not steal pan/zoom from `d3.zoom`, and remove the `cursor:grab` on touch:

```css
    .gv-svg{width:100%;height:100%;display:block;cursor:grab;touch-action:none}
```

`d3.zoom()` already handles pinch and two-finger pan; `dblclick.zoom` is disabled at `graph-view.js:118` and stays that way.

- [ ] **Step 3: Replace hover with tap on phones**

`_onHoverNode(n)` (line 368) fills the HUD; `_onNode(d)` (line 466) opens the note. On a phone, opening a note on a single tap is too destructive for exploration — a tap should reveal, and opening should be explicit. Change the node bindings:

```js
    this._nodeEls
      .on("click", (ev, d) => {
        if (viewport.isPhone()) this._openNodeSheet(d);
        else this._onNode(d);
      })
      .call(this._dragBehavior());

    if (!viewport.isPhone()) {
      this._nodeEls
        .on("mouseenter", (ev, d) => this._onHoverNode(d))
        .on("mouseleave", () => this._onHoverNode(null));
    }
```

Apply the same treatment to the link binding at line 278 (`mouseenter` → `_onHoverLink`), guarded by `!viewport.isPhone()`.

Add the sheet, reusing `_onHoverNode` so the HUD still fills with the tapped node's detail:

```js
  async _openNodeSheet(node) {
    this._onHoverNode(node);
    const choice = await openSheet({
      title: deriveTitle(node.content) || "Notiz",
      items: [
        { id: "open", icon: "↗", label: "Notiz öffnen" },
        { id: "center", icon: "⊙", label: "Hier zentrieren" },
      ],
    });
    if (choice === "open") this._onNode(node);
    if (choice === "center") this.show(node.id);
  }
```

`deriveTitle` is already imported at `graph-view.js:24`. Verify `_onNode(node)` opens rather than recenters — read it at line 466 and match the call to what it actually does.

- [ ] **Step 4: Collapse the HUD behind a chip on phones**

`.gv-stats` (bottom-left) and `.gv-legend` (bottom-right, 280px wide, 46vh tall) overlap below ~420px. Add a chip that opens both in a sheet, and hide the panels on phones. In `_build`'s `innerHTML`, after the two panels:

```html
        <button class="gv-chip" id="gvChip" aria-label="Legende und Statistik">⊙ Legende</button>
```

Injected CSS additions:

```css
    .gv-chip{position:absolute;right:calc(12px + var(--safe-r));bottom:calc(12px + var(--safe-b));
      min-height:var(--touch-min);padding:0 14px;border-radius:99px;z-index:4;
      background:rgba(var(--panel-rgb),.92);border:1px solid var(--border-subtle);
      color:var(--text-secondary);font-size:13px;cursor:pointer;touch-action:manipulation}
    @media (min-width:640px){.gv-chip{display:none}}
    @media (max-width:639px){.gv-stats,.gv-legend{display:none !important}}
```

Wire it in `_build`:

```js
    this.overlay.querySelector("#gvChip").addEventListener("click", () => this._openHudSheet());
```

```js
  async _openHudSheet() {
    const body = document.createElement("div");
    body.className = "gv-hud-sheet";
    body.innerHTML = this.statsEl.innerHTML + this.legendEl.innerHTML;
    await openSheet({ title: "Legende & Statistik", content: body, items: [] });
  }
```

Legend rows filter by connection type when clicked. Inside the sheet those clicks no longer reach the legend's own handler — attach the same handler to `body` before opening, reusing whatever `_bindLegend`-style method exists in the file (find it by searching for `gv-legend-row` click wiring) so filtering keeps working from the sheet.

- [ ] **Step 5: Inset the header for the safe area**

```css
    .gv-head{...;padding:calc(14px + var(--safe-t)) calc(18px + var(--safe-r)) 14px calc(18px + var(--safe-l))}
    .gv-close{width:var(--touch-min);height:var(--touch-min)}
```

- [ ] **Step 6: Cap the graph on phones**

A dense ego graph on a 390px screen is unreadable and costs simulation time. Where the ego-graph fetch builds its URL, request depth 1 on phones, and cap the rendered node count:

```js
    const depth = viewport.isPhone() ? 1 : 2;
    const maxNodes = viewport.isPhone() ? 60 : Infinity;
```

Apply `maxNodes` by keeping the highest-weight nodes after the fetch — sort by the same weight field `_maxW` is derived from (find its assignment in the file) and slice, then drop edges whose endpoints were removed. Read the existing fetch and normalisation code before writing this so the field names match.

- [ ] **Step 7: Stop the simulation when it settles**

At line ~309 the sim restarts with `sim.alpha(0.25).on("tick", …)`. d3 cools to `alphaMin` (default 0.001) and stops on its own, but the tick handler keeps re-rendering during the tail. Add an explicit end so the phone's GPU goes idle:

```js
    sim.alpha(0.25).on("tick", () => this._tick()).on("end", () => this._tick()).restart();
```

- [ ] **Step 8: Verify**

Phone: pinch zooms, one-finger drag pans, tapping a node opens the sheet with the HUD filled, "Notiz öffnen" loads the note, "Hier zentrieren" recenters, the legend chip opens the sheet and filtering still works, nothing sits under the notch. Desktop: hover HUD, click-to-open and the docked panels are all unchanged.

- [ ] **Step 9: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/src/components/graph-view.js
git commit -m "feat(frontend): touch gestures, node sheet and collapsed HUD for the graph"
```

---

## Task 5: Timeline — touch brush, row actions, virtualized list

**Files:**
- Modify: `frontend/src/components/timeline-view.js` (injected CSS ~line 100-150, toolbar ~line 186, list render ~line 640-668, `_deleteItem` ~line 669)

**Interfaces:**
- Consumes: `viewport`, `openSheet`, `confirmAction` (Plan 1), `VirtualList` (Task 2), `onLongPress` (Task 1).
- Produces: nothing consumed later.

- [ ] **Step 1: Wrap the toolbar and shrink the chart on phones**

The toolbar packs a search input with `min-width: 190px` (line 118) beside two segmented controls. In the injected CSS:

```css
    .tl-toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
    .tl-toolbar input[type=search]{min-width:0;flex:1 1 100%;height:var(--touch-min);font-size:16px}
    .tl-head{padding:calc(14px + var(--safe-t)) calc(18px + var(--safe-r)) 14px calc(18px + var(--safe-l))}
    .tl-close{width:var(--touch-min);height:var(--touch-min)}
    .tl-chart svg{height:120px}
    @media (min-width:640px){
      .tl-toolbar input[type=search]{flex:0 1 auto;min-width:190px}
      .tl-chart svg{height:190px}
    }
```

`font-size: 16px` on the search input is required — anything smaller makes iOS zoom the page on focus.

- [ ] **Step 2: Make the brush touch-capable**

The chart binds `mousemove.tt` / `mouseleave.tt` for the tooltip (line 420) and a d3 brush for range selection. Add pointer equivalents so a finger produces the same tooltip:

```js
      .on("pointerdown.tt", (e) => this._showTooltip(e))
      .on("pointermove.tt", (e) => this._showTooltip(e))
      .on("pointerup.tt", () => this._hideTooltip());
```

Keep the existing mouse handlers for desktop. Add `touch-action:none` to `.tl-chart svg` in the injected CSS so the brush drag is not read as a page scroll.

`dblclick` resets to the "all" preset (line 436) — unreachable by touch. Add a visible reset control to the toolbar instead:

```html
        <button class="tl-btn" id="tlReset" aria-label="Zeitraum zurücksetzen">⟲ Alle</button>
```

```js
    $("tlReset").addEventListener("click", () => this._applyPreset("all"));
```

- [ ] **Step 3: Replace the inline delete with a row action sheet**

The 26×26 `.tl-item-del` (line 148) is both under the touch minimum and dangerously placed inside a tappable row. On phones remove it from the row and reach delete through long-press instead.

In the row template (line 651-661), make the delete button conditional and give the row an accessible name:

```js
          ${viewport.isPhone() ? "" : `<button class="tl-item-del" data-del-id="${esc(r.message_id)}" aria-label="Notiz löschen" title="Notiz löschen">
            <i class="fa-solid fa-trash"></i>
          </button>`}
```

After the list renders (inside `_renderListShell`, or immediately after it is called), attach the recognizer once per render:

```js
    if (viewport.isPhone()) {
      this._offLongPress?.();
      this._offLongPress = onLongPress(this.listEl, (e) => this._openRowSheet(e.longPressTarget), { selector: ".tl-item" });
    }
```

```js
  async _openRowSheet(row) {
    const id = row?.dataset?.id;
    if (!id) return;
    const choice = await openSheet({
      title: "Notiz",
      items: [
        { id: "open", icon: "↗", label: "Notiz öffnen" },
        { id: "delete", icon: "🗑", label: "Notiz löschen", danger: true },
      ],
    });
    if (choice === "open") this.onOpenNote?.(id);
    if (choice === "delete") await this._deleteItem(id);
  }
```

`this.listEl` must be the stable scroll container that `_renderListShell` writes into — read that method and use the element it targets, not a fresh query, so the recognizer survives re-renders.

`_deleteItem` already awaits `confirmAction` after Plan 1 Task 5, so the destructive path keeps its confirmation.

- [ ] **Step 4: Raise the remaining targets**

```css
    .tl-item{min-height:var(--touch-min);touch-action:manipulation}
    .tl-item-del{width:var(--touch-min);height:var(--touch-min)}
    .tl-more{min-height:var(--touch-min);width:100%}
    .tl-seg button{min-height:var(--touch-min)}
    @media (min-width:1024px){
      .tl-item-del{width:26px;height:26px}
      .tl-seg button{min-height:auto}
    }
```

- [ ] **Step 5: Virtualize once the list gets long**

Rows are built as an HTML string array and injected in one go (line 667). Keep that path for short lists and switch to windowing past a threshold, so the common case stays simple:

```js
const VIRTUALIZE_ABOVE = 150;
const ROW_HEIGHT = 72; // matches .tl-item min-height + padding; keep in sync with the CSS
```

Extract the per-row template into `_rowHtml(r)` (the body of the existing loop) so both paths render identical markup, then:

```js
    if (this._results.length > VIRTUALIZE_ABOVE) {
      this._virtual = this._virtual || new VirtualList({
        container: this.listEl,
        rowHeight: ROW_HEIGHT,
        renderRow: (i) => this._rowHtml(this._results[i]),
      });
      this._virtual.setTotal(this._results.length);
    } else {
      this._virtual?.destroy();
      this._virtual = null;
      this._renderListShell(parts.join(""));
    }
```

Note the trade-off to record in the commit message: the windowed path drops the `.tl-day` date separators, because they break the uniform row height the windowing math assumes. Keep separators in the non-virtualized path — which is what a normal session sees.

- [ ] **Step 6: Verify**

Phone: toolbar wraps without overflow, search does not zoom the page on focus, the chart brush responds to a finger, "⟲ Alle" resets the range, long-pressing a row opens the sheet, delete asks for confirmation, loading 200+ rows stays smooth. Desktop: unchanged, including the inline delete button and dblclick-to-reset.

- [ ] **Step 7: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/src/components/timeline-view.js
git commit -m "feat(frontend): touch brush, row action sheet and windowed list for the timeline"
```

---

## Task 6: Command palette, import, drawing and lookup on phones

**Files:**
- Modify: `frontend/src/components/command-palette.js` (injected CSS ~line 86-115)
- Modify: `frontend/src/components/file-upload-modal.js` (~line 119 drag wiring), `frontend/src/styles/file-upload-modal.css`
- Modify: `frontend/src/components/drawing-modal.js`, `frontend/src/styles/drawing-modal.css`
- Modify: `frontend/src/components/lookup-card.js`, `frontend/src/components/node-hover-card.js`

**Interfaces:**
- Consumes: `viewport` (Plan 1).
- Produces: nothing consumed later.

- [ ] **Step 1: Make the palette full-screen and keyboard-aware**

`.cmdp` is `margin-top: 11vh; width: min(640px, 92vw)` (line 86) — on a phone the keyboard covers the results. Replace with mobile-first rules in the injected CSS:

```css
    .cmdp{margin-top:0;width:100%;height:100dvh;max-height:100dvh;border-radius:0;
      display:flex;flex-direction:column;
      padding-top:var(--safe-t);
      padding-bottom:calc(var(--kb-height) + var(--safe-b))}
    .cmdp-list{flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain}
    .cmdp-row{min-height:var(--touch-min)}
    .cmdp-foot{display:none}
    @media (min-width:640px){
      .cmdp{margin-top:11vh;width:min(640px,92vw);height:auto;max-height:70vh;border-radius:12px;
        padding-bottom:0}
      .cmdp-foot{display:flex}
    }
```

`--kb-height` is published by `viewport.js`, so the list shrinks as the keyboard opens rather than being covered by it. The footer with keyboard hints is desktop-only — those shortcuts do not exist on a phone.

Confirm the real class names (`.cmdp-list`, `.cmdp-row`) against the file before writing; the injected CSS at line 86-115 is the authority.

Set the search input's font-size to `16px` and add `enterkeyhint="search"`, `autocapitalize="off"`, `autocorrect="off"`, `inputmode="search"`.

- [ ] **Step 2: Import modal — tap to pick, drag & drop desktop-only**

`file-upload-modal.js:119` binds `dragover`/`drop` on the dropzone. HTML5 drag & drop does not exist on iOS Safari, so the dropzone must be a large tap target that opens the native picker. Guard the drag wiring and make the zone tappable:

```js
    if (!viewport.isPhone()) {
      this.dropzone.addEventListener("dragover", this._onDragOver);
      this.dropzone.addEventListener("dragleave", this._onDragLeave);
      this.dropzone.addEventListener("drop", this._onDrop);
    }
    this.dropzone.addEventListener("click", () => this.fileInput?.click());
```

Use the real handler and input field names from the file. Change the dropzone's German copy on phones from "Dateien hierher ziehen" to "Tippen, um Dateien auszuwählen".

In `file-upload-modal.css` — which has **no** media queries today — make the modal a full-screen sheet on phones:

```css
.fum-modal { position: fixed; inset: 0; width: 100%; max-width: none; border-radius: 0;
  padding: calc(1rem + var(--safe-t)) calc(1rem + var(--safe-r)) calc(1rem + var(--safe-b)) calc(1rem + var(--safe-l));
  overflow-y: auto; overscroll-behavior: contain; }
.fum-dropzone { min-height: 160px; touch-action: manipulation; }

@media (min-width: 640px) {
  .fum-modal { position: relative; inset: auto; max-width: 560px; border-radius: 12px; }
}
```

Match `.fum-modal` / `.fum-dropzone` to the real class names in that stylesheet.

- [ ] **Step 3: Drawing modal — full-screen canvas, 44px tools**

In `drawing-modal.css`:

```css
.drawing-modal { inset: 0; width: 100%; height: 100dvh; max-width: none; border-radius: 0;
  padding-top: var(--safe-t); padding-bottom: var(--safe-b); }
.tool-btn { min-width: var(--touch-min); min-height: var(--touch-min); touch-action: manipulation; }
.drawing-canvas { touch-action: none; }

@media (min-width: 640px) {
  .drawing-modal { inset: auto; width: auto; height: auto; max-width: 900px; border-radius: 12px; }
}
```

`touch-action: none` on the canvas is what lets paper.js receive the stroke instead of the page scrolling. Match the class names to the file.

- [ ] **Step 4: Lookup and hover cards become sheets on phones**

Both position themselves as popovers near a pointer, which has no meaning on touch. In each component's show path:

```js
    if (viewport.isPhone()) {
      const body = document.createElement("div");
      body.innerHTML = /* the same inner HTML the popover renders */;
      return openSheet({ title: /* existing card title */, content: body, items: [] });
    }
```

Read each file's render method and reuse its existing markup builder rather than duplicating the template — if the markup is built inline, extract it to a `_cardHtml()` method first and call it from both paths.

- [ ] **Step 5: Verify**

Phone: ⌘K palette fills the screen and the list shrinks above the keyboard; tapping the import dropzone opens the native picker; drawing works with a finger and the page does not scroll under the stroke; lookup opens as a sheet. Desktop: palette is the centered 640px panel with its footer, drag & drop works, cards are popovers.

- [ ] **Step 6: Run the suite and commit**

Run: `npm test`

```bash
git add frontend/src/components/command-palette.js frontend/src/components/file-upload-modal.js \
        frontend/src/styles/file-upload-modal.css frontend/src/components/drawing-modal.js \
        frontend/src/styles/drawing-modal.css frontend/src/components/lookup-card.js \
        frontend/src/components/node-hover-card.js
git commit -m "feat(frontend): full-screen palette and touch-first modals on phones"
```

---

## Task 7: Hover-parity and `aria-label` sweep for the panels

**Files:**
- Modify: `frontend/src/components/graph-view.js`, `timeline-view.js`, `command-palette.js`, `lookup-card.js`, `node-hover-card.js`, `file-upload-modal.js`, `drawing-modal.js`
- Modify: `frontend/src/styles/touch-contract.test.js` (extend coverage to the injected CSS)

**Interfaces:**
- Consumes: the Plan 1 guard test.
- Produces: a guard that also covers CSS injected at runtime, which the Plan 1 version could not see.

- [ ] **Step 1: Extend the guard test to injected CSS**

The panels inject their styles from JS, so the Plan 1 test — which reads `src/styles/*.css` — never inspected them. Add a second describe block to `src/styles/touch-contract.test.js`:

```js
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const INJECTORS = [
  "src/components/graph-view.js",
  "src/components/timeline-view.js",
  "src/components/command-palette.js",
  "src/components/lookup-card.js",
  "src/components/node-hover-card.js",
];

describe("touch contract — runtime-injected CSS", () => {
  it("guards hover rules behind a hover media query", () => {
    for (const file of INJECTORS) {
      const src = readFileSync(resolve(process.cwd(), file), "utf8");
      if (!src.includes(":hover")) continue;
      expect(src, `${file} injects :hover rules with no (hover: hover) guard`).toMatch(/hover:\s*hover/);
    }
  });

  it("labels every icon-only button", () => {
    const offenders = [];
    for (const file of [...INJECTORS, "src/components/file-upload-modal.js", "src/components/drawing-modal.js"]) {
      const src = readFileSync(resolve(process.cwd(), file), "utf8");
      for (const match of src.matchAll(/<button[^>]*>/g)) {
        const tag = match[0];
        if (tag.includes("title=") && !tag.includes("aria-label")) offenders.push(`${file}: ${tag.slice(0, 80)}`);
      }
    }
    expect(offenders, `buttons with title but no aria-label: ${offenders.join(" | ")}`).toEqual([]);
  });
});
```

- [ ] **Step 2: Run to see the offenders**

Run: `npm test src/styles/touch-contract.test.js`
Expected: FAIL, listing each unguarded injector and each unlabeled button. This is the work list.

- [ ] **Step 3: Guard the injected hover rules**

In each injector's CSS template string, move the `:hover` rules into a `@media (hover:hover){…}` block and add `:active` feedback where hover was the only response. Example for `graph-view.js`:

```css
    @media (hover:hover){
      .gv-close:hover{background:rgba(var(--surface-rgb),.12);color:var(--text-primary)}
      .gv-legend-row:hover{background:rgba(var(--surface-rgb),.06)}
    }
    .gv-legend-row:active{background:rgba(var(--surface-rgb),.10)}
```

- [ ] **Step 4: Label the icon-only buttons**

Add `aria-label` with the same German string as each `title`. Do not remove the `title` — it is still the desktop tooltip.

- [ ] **Step 5: Run until green**

Run: `npm test src/styles/touch-contract.test.js`
Expected: PASS.

- [ ] **Step 6: Full-suite run and commit**

Run: `npm test`

```bash
git add frontend/src/components/ frontend/src/styles/touch-contract.test.js
git commit -m "feat(frontend): hover parity and accessible labels across the panels"
```

---

## Plan 2 completion criteria

- [ ] `npm test` green, including the extended touch contract.
- [ ] No affordance in any panel is reachable only by hover — verified by tapping every interactive element on a real phone.
- [ ] Kontext, Graph and Timeline each work full-screen on a 390px viewport with no horizontal scroll and nothing under the notch or home indicator.
- [ ] The palette's result list stays visible with the keyboard open.
- [ ] Desktop unchanged at 1440px: hover HUD, popovers, drag & drop, inline timeline delete, expanded context sections.

**Next:** `docs/superpowers/plans/2026-07-30-mobile-03-performance-pwa.md`.
