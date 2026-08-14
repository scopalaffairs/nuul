# Workspace Shell — Registry, Contract and State

- **Date:** 2026-08-03
- **Status:** Implemented (2026-08-03, merged `f881f6e`; follow-ups `df427c9`, `aefb41a`)
- **Open findings from the final review** (not closed by the merge) are tracked in
  `docs/superpowers/OPEN-FINDINGS.md`.
- **Track:** Frontend UI architecture cleanup, second pass
- **Branch:** `refactor/workspace-shell`, off `main` at `5cfe43a`
- **Behaviour change:** Yes, three intended ones (§9). Everything else must
  look and behave identically before and after.

---

## 1. Context

The first pass (`5cfe43a`) docked Graph and Timeline into `#view-container`
instead of letting them cover the screen as `position: fixed` roots on
`document.body`. That removed their close buttons and made the header's view
tabs the way to leave a view. `view-pane-contract.test.js` guards it.

What that pass did not do is fix *where workspace identity lives*. Right now a
view exists in three places at once:

| Place | File | What it holds |
|---|---|---|
| Tab and nav list | `app-shell.js:11` | `VIEWS` array: id, icon, label |
| Dispatch | `main-focus.js:507-525` | a four-branch `if/else` on the id |
| Visibility | `shell.css:55-70` | per-id rules naming `#view-container` and `#focus-writer-container` |

Adding Canvas means editing all three, and getting one of them wrong produces a
tab that highlights but shows nothing — with no error. That is the actual
obstacle to the stated direction: the application is a **workspace shell**, and
the editor is one workspace among many, not the app with extra screens.

Two adjacent problems surfaced while reading the code and are folded in here
because they are the same subject:

- **`FocusWriter.toggleFullscreen()` (`focus-writer.js:1192`) throws.** It does
  `fullscreenBtn.querySelector("i")`, but the `<i>` element went away in the
  Font Awesome → inline-SVG migration, so the lookup returns `null` and
  `icon.classList.remove(…)` throws a `TypeError` on line 1201. The class is
  added on line 1200, i.e. *before* the throw, so `.focus-writer.fullscreen`
  (`position: fixed; inset: 0`) does take effect — covering the header tabs and
  the bottom nav — and toggling back throws at the same line. The user is stuck
  in a full-screen overlay. Reachable from the toolbar `⛶` button — whose
  `aria-label` and `title` both promise "(F11)", but no F11 key handler exists
  anywhere in the codebase, so the tooltip has always been a lie.
- **A palette command points at deleted code.** `main-focus.js:595` calls
  `window.knowledgeGraphExplorer`, removed in `f634c7a`. It has been falling
  through to a "not available in this view" toast ever since.

## 2. Goals

1. The shell knows a **workspace protocol**; the registry knows concrete
   workspaces. Adding one costs a descriptor plus a class — **zero shell edits**.
2. Switching workspaces is **instant**, and every piece of user state
   (graph camera and selection, timeline zoom, brush and filters) survives it.
3. Header controls derive their geometry from shared tokens instead of five
   hardcoded values.
4. `position: fixed` is enforceably reserved for dialogs, anchored transients
   and notifications — never for a feature view.
5. The Command Palette navigates to every workspace, generated from the same
   registry as the tabs.

## 3. Non-goals (scope fences)

- **No workspace persistence across reloads.** No `localStorage` for the active
  view. Later this is a descriptor field, if it is ever wanted.
- **No router, no deep links.** There is no router today and this pass does not
  introduce one.
- **No Inbox.** It was named as a desired palette command, but no inbox feature
  exists in this codebase. The success criterion is that adding it later costs
  one descriptor and one class.
- **No new event bus.** §6 reuses the `agentic:*` `CustomEvent`-on-`window`
  pattern the app already uses (`main-focus.js:442`).
- **No visual redesign.** Graph and Timeline keep their own headers, toolbars
  and interactions exactly as they are.
- **No backend changes.**

## 4. The two concepts

The distinction that decides every future case:

> A **workspace** is a *place*. Write, Graph, Timeline, and later Canvas, PDF,
> Audio, Kanban, Diff. You can *be* there.
>
> A **panel** is an *instrument that lies over a place*. Kontext, and later
> Inspector, Metadata, AI assistant. You cannot be in it; you use it while you
> are somewhere.

When unsure which one you are building, ask: **can a user *be* there?**

Kontext is therefore not a workspace, despite having a bottom-nav tab today.
It is the app's first panel. Making that explicit has a concrete payoff — see
§5.3.

## 5. Architecture

### 5.1 The registry is pure data

New module `src/workspaces/registry.js`:

```js
export const WORKSPACES = [
  { id: "editor",   label: "Schreiben", icon: "✎" },
  { id: "graph",    label: "Graph",     icon: "⟢",
    load: () => import("../components/graph-view.js").then(m => m.GraphView) },
  { id: "timeline", label: "Timeline",  icon: "▤",
    load: () => import("../components/timeline-view.js").then(m => m.TimelineView) },
];

export const PANELS = [
  { id: "context", label: "Kontext", icon: "⊟" },
];
```

Four fields, and `load` is optional — its absence means the workspace is on the
boot path. No `dependsOn`, no `alsoRail`, no capability flags. A descriptor that
starts describing behaviour has stopped being data, and the shell would have to
learn what each field means, which is the coupling this whole pass removes.

### 5.2 The Workspace contract is three methods

```js
mount(host)   // build DOM once, append to host. Called at most once.
show()        // add `is-active` to the root, SYNCHRONOUSLY. Then do as you like.
hide()        // remove `is-active`; release listeners and observers.
              // NEVER destroy DOM or discard state.
```

That is the whole contract. Deliberately absent:

- **No `revalidate()`.** Staleness handling is a private detail of the
  workspaces that need it (§6), not an obligation on every future one. A
  contract that grows `restore()`, `cache()`, `sync()`, `hydrate()` ends with
  every workspace inventing its own small world.
- **No `destroy()`.** Nothing tears a workspace down. If that need appears, it
  gets designed then.

**`show()` must add `is-active` before its first `await`.** This is the whole
of "switching feels instantaneous": the DOM is already built, so the switch is
a class toggle. Any refetch happens behind an already-visible workspace.

`main-focus.js` wraps the editor in a thin `EditorWorkspace` adapter
(`show()` → focus the editor, `hide()` → blur) so it satisfies the same contract
as the others. The editor is not lazy — it is the boot core — but it is
**treated identically**. A shell that gives Graph and Timeline an architecture
while keeping the editor a special case leaves the special case at the centre.

### 5.3 State belongs to the instance

> **Workspace state belongs to the workspace instance — not the DOM, and not
> global application state.**

Graph camera, selected node, filters; timeline zoom transform, brush range,
filters. These are *user* state, not UI state: the user put them there and
expects to find them there. Each workspace collects them into one named object:

```js
// GraphWorkspace
this.state = { camera: d3.zoomIdentity, selectedId: null, filters: {…} };

// TimelineWorkspace
this.state = { zoomT: d3.zoomIdentity, brushRange: null, filters: {…} };
```

Today these live as loose instance fields (`_zoomT`, `_brushRange`) or are read
back out of d3 handlers. Neither `window.graphState` nor reading values out of
the DOM is acceptable. `window.graphView` / `window.timelineView` stay as debug
handles — a handle *to* the instance is not a state store.

### 5.4 The shell branches on nothing

```js
async _setView(id) {
  this._activeView = id;
  this.shell.setView(id);
  this.root.setAttribute("data-view-active", id);
  for (const w of WORKSPACES) if (w.id !== id) this._live.get(w.id)?.hide();
  const ws = await this._mount(id);        // memoized per id
  if (this._activeView !== id) return;     // user switched away mid-import
  ws?.show();
}
```

`_mount(id)` memoizes one promise per id, exactly as `_loadGraphView()` does
today, so the second visit fetches nothing. The `_activeView` re-check after the
`await` is carried over verbatim from the current code — it is what stops a slow
chunk from popping open on top of whatever the user chose instead.

`index.html` gets one host. `#focus-writer-container` and `#view-container`
merge into `#workspace-host`, and every workspace root carries `class="workspace"`:

```css
#workspace-host { position: relative; flex: 1; min-height: 0; overflow: hidden; }
#workspace-host > .workspace { display: none; }
#workspace-host > .workspace.is-active { display: flex; }
```

Two rules replace six per-id ones. `position: relative` stays load-bearing for
the same reason it is today: both view roots are `position: absolute; inset: 0`
and would otherwise resolve against the viewport, i.e. go full-screen again.

**IDs as data, not as logic branches.** `setView("graph")` and
`data-view-active="graph"` are navigation and are entirely fine. What is not
fine is `if (id === "graph") doSomethingSpecial()`. §8 states how the guard
draws that line.

### 5.5 Kontext becomes a panel

`AppShell` renders header tabs from `WORKSPACES` and the bottom nav from
`WORKSPACES + PANELS`. Kontext's visibility moves from
`[data-view-active="context"]` to `[data-panel-open="context"]`; the
phone-fullscreen / tablet-slide / desktop-flex behaviour is unchanged CSS,
retargeted.

This buys one real improvement: because the panel attribute is independent of
the workspace attribute, Kontext can now open over *any* workspace. On phone
today it can only replace the editor. After this it opens over Graph too.

## 6. Staleness, without magic

Two workspaces show data that can go stale while the user is elsewhere. Graph
is an ego graph *centred on the current note*, so it goes stale when the current
note changes **or** when anything is saved. Timeline goes stale only on save.

Each workspace subscribes itself, in its own constructor, using the pattern the
app already has:

```js
// GraphWorkspace
window.addEventListener("agentic:note-current", () => { this._stale = true; });
window.addEventListener("agentic:note-saved",   () => { this._stale = true; });

// show()
show() {
  this.root.classList.add("is-active");     // synchronous, always
  if (this._stale) { this._stale = false; this._revalidate(); }
}
```

`main-focus.js` dispatches those two events where it already tracks the facts
(`loadNote()` and the save success path). No bus, no registry field, no shell
knowledge of who listens.

`_revalidate()` merges the new data into `this.state` rather than resetting it.
For Timeline that is today's `_reloadAll({ keepView: true })`. For Graph it is
new: re-run `_loadEgo()`, then reapply `state.camera` to the zoom behaviour and
re-mark `state.selectedId` if that node still exists.

Net effect: switching to a workspace nothing has invalidated does **zero**
network work and is a class toggle. Switching to a stale one is visible
immediately and updates underneath.

## 7. Header design tokens

Three tokens in `tokens.css`, phone/tablet values at `:root`, overridden in the
existing `@media (min-width: 1024px)` block:

```css
--header-control-height: var(--touch-min);   /* 44px → 40px at 1024px */
--header-control-radius: 9px;                /* one number, everywhere */
--header-gap: var(--space-sm);               /* 8px  → 16px at 1024px */
```

`.cmd-pill`, `.view-seg`, `.view-seg button`, `.header-btn` and `#toggleRail`
all derive from them. This resolves three current disagreements:
`.header-btn` uses an `8px` radius where its neighbours use `9px`; the desktop
block writes `40px` out three separate times (`shell.css:172,177,178`); and the
header gap is spelled `0.5rem`, `1rem` and `12px` in three places.

`9px` is deliberately off the `--radius-*` scale (4/8/12). The segmented
control's track and its buttons must share one radius — see the comment at
`shell.css:143-150`, which explains why the track carries no padding — and `9px`
is the value that relationship was tuned at. That comment stays; the tokens now
enforce what it describes.

## 8. Guards

Four test files. Each asserts something with no visible symptom when broken.

**`workspace-contract.test.js`** (new)
- Every `WORKSPACES` entry has an `id`, a `label` and an `icon`; ids are unique.
- Every entry either has `load` or is constructed on the boot path.
- Every workspace class exposes `mount`, `show`, `hide`.
- `show()` adds `is-active` before any `await`.
- **The shell branches on no workspace id**: no `if`/`switch`/ternary comparing
  a view id against a literal in `_setView`, `app-shell.js`, or `shell.css`.
  Passing an id *as a value* is explicitly permitted.

**`overlay-policy.test.js`** (new)

> `position: fixed` is reserved for dialogs, anchored transients and
> notifications. No workspace and no feature view is ever `fixed`.

It walks every live CSS source (including JS-injected CSS, via
`walkLiveSources()`), collects each `position: fixed` selector and requires a
matching entry in an annotated allowlist:

| Category | Selectors |
|---|---|
| Dialogs and scrims | `.sheet`, `.sheet-backdrop`, `.cmdp-scrim`, `.toast-prompt-overlay`, drawing / file-upload / conversation modal roots |
| Anchored transients | `.fw-link-chip`, `.nhc-float`, `.lkc-card`, `.nla-dropdown` — all positioned from `getBoundingClientRect()`, where `fixed` is the correct choice |
| Notification | `.toast-container` |
| Keyboard chrome | `.bubble-menu.format-bar` — docks to `--kb-height`; documented exception |
| Decoration | `body::before` |

After §9's fullscreen removal the allowlist contains **no feature view at all**.
An unlisted `fixed` selector fails the suite.

**`shell-scroll.test.js`** (new)
- `.app-container` keeps `height: 100dvh` and `overflow: hidden`.
- `.app-container`, `.app-header`, `#workspace-host` and `.bottom-nav` declare
  no `overflow: auto | scroll`.

What scrolls *inside* a workspace is that workspace's business. A static test
cannot meaningfully count nested scroll regions and this one does not pretend to.

**`view-pane-contract.test.js`** (amended, not deleted)
Its §1 assertions name `#view-container` and the per-id `[data-view-active]`
rules, both of which §5.4 replaces. They are retargeted to `#workspace-host` and
`.workspace.is-active`. Its "no `document.body`", "no `z-index`", "no close
button" and phone-format-bar assertions are unaffected and stay. The header
comment gets the same treatment — it records why the overlay pattern was
abandoned, which is still the reason these tests exist.

## 9. Intended behaviour changes

1. **Editor fullscreen (Vollbild) is removed.** The toolbar `⛶` button, its
   `case "fullscreen"` dispatch, `toggleFullscreen()`, the `isFullscreen` flag,
   the `toolbar-actions.js:52` entry and the five
   `.focus-writer.fullscreen` CSS rules (`focus-writer.css:516,526,530,672,753`)
   all go. It has been throwing since the icon migration, so no working
   behaviour is lost. Under the workspace model, "distraction-free" is a
   shell-level concern — hiding chrome for every workspace — not something one
   workspace does by covering the app. Not built here; §3.
2. **Kontext can open over any workspace on phone**, not only over the editor
   (§5.5).
3. **The palette gains Write and Kontext commands**, and its Graph command
   starts working. Navigation commands are generated from `WORKSPACES` and
   `PANELS`, so a future workspace gets one for free. The dead
   `knowledgeGraphExplorer` command (`main-focus.js:595`) disappears with it.
   Hand-written action commands (save, new note, build edges, re-cluster) are
   untouched.

## 10. Implementation order

Six tasks, cut so each lands green on its own.

| # | Task | Depends on |
|---|---|---|
| 1 | Remove fullscreen (§9.1) | — |
| 2 | Header tokens (§7) | — |
| 3 | Registry, contract, `#workspace-host`, `EditorWorkspace`, Kontext → panel (§5) | — |
| 4 | State preservation in Graph and Timeline (§5.3, §6) | 3 |
| 5 | Palette navigation from the registry (§9.3) | 3 |
| 6 | Guards (§8) and `CLAUDE.md` | 1–5 |

Tasks 1 and 2 are isolated and can land first to shrink task 3's diff.

## 11. Success criteria

- `npm run build && npm test` green, including the four guards in §8.
- Switching Write → Graph → Timeline → Write a second time issues **no network
  requests** and preserves graph camera, graph selection, timeline zoom,
  timeline brush and timeline filters.
- **The architecture test:** adding a workspace requires one `WORKSPACES`
  descriptor and one class implementing `mount`/`show`/`hide`. No edit to
  `app-shell.js`, `shell.css`, `_setView`, `index.html` or the palette.
- The `overlay-policy` allowlist contains no feature view.
- `CLAUDE.md` describes workspaces and panels, and `doc-truth.test.js` passes.

## 12. Related documents

- Previous pass: `docs/superpowers/specs/2026-08-03-frontend-dead-code-removal-design.md`
- Mobile-first upgrade: `docs/superpowers/specs/2026-07-30-mobile-first-kb-upgrade-design.md`
- Frontend guide: `frontend/CLAUDE.md`
