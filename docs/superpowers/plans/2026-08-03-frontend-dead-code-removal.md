# Frontend Dead-Code Removal Implementation Plan

> **STATUS: **COMPLETE (2026-08-03, commits `f7f97b4c`, `f634c7a`, `0c63008`, `7e801c6`, `23f2a0c`).** 49 files removed. `src/wellness-dashboard.js` was kept deliberately.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Delete the 49 frontend files that cannot execute, so reading `frontend/src/` means reading code that runs.

**Architecture:** Pure deletion. No live file changes behaviour — the only edits to live files are one documentation section and one stale comment. Each task re-derives the live set before deleting, so a stale manifest cannot remove something that became live since this plan was written. The existing 277-test guard suite is the safety net, `doc-truth.test.js` in particular.

**Tech Stack:** Node 20, vite 5, vitest 2 (jsdom). No new dependencies.

## Global Constraints

- **Spec:** `docs/superpowers/specs/2026-08-03-frontend-dead-code-removal-design.md`. Read §5 before deleting anything.
- **No backend changes.** Not one file under `api/`. Orphaned API routes are explicitly out of scope.
- **No npm dependency pruning.** `package.json` is not touched.
- **No refactoring of live code.** Deletions only, plus the documentation edits in Task 4.
- **Never delete `frontend/src/styles/live-sources.js`.** It is the reachability walk itself, imported by six guard suites. Deleting it deletes every guard that would catch a mistake.
- **Never delete `frontend/src/wellness-dashboard.js`.** Kept by user decision 2026-08-03.
- **All commands run from `frontend/`** unless stated otherwise.
- **After every task:** `npm run build` succeeds and `npx vitest run` reports **33 passed / 277 passed**. Any other number stops the task.
- **Use `git rm`**, not `rm`. It stages the deletion; do not then run `git add -A`, which would sweep up unrelated local files.

---

## File Structure

No files are created. Deletions are grouped so each commit leaves the tree self-consistent — an HTML page and the entry module it boots go in the same commit, and the canary goes with the stylesheet it links.

| Task | What leaves | Files | Lines |
|---|---|---|---|
| 1 | The old application chain and the two duplicate HTML entries | 12 | 4 994 |
| 2 | Explorers, dashboards, superseded components, services, utilities | 27 | 16 303 |
| 3 | Unlinked stylesheets and the token canary | 10 | 8 086 |
| 4 | Documentation that names the removed files | 0 (2 modified) | — |

---

## Task 1: The old application chain

`src/main.js` is the entry point of the previous application — the one `frontend/CLAUDE.md` described until Plan 3 Task 7 corrected it. Nothing imports it; `index.html` boots `src/main-focus.js`. `index-old.html` is the page that booted it, and `index-focus.html` is a duplicate of `index.html` pointing at the live entry. Neither reaches `dist/`, because vite builds only `index.html`.

**Files:**
- Delete: `frontend/src/main.js`
- Delete: `frontend/src/app.js`
- Delete: `frontend/src/components/lens-router.js`
- Delete: `frontend/src/components/sidebar-panel.js`
- Delete: `frontend/src/components/search-panel.js`
- Delete: `frontend/src/router/url-router.js`
- Delete: `frontend/src/lenses/analytics-lens.js`
- Delete: `frontend/src/views/message-view.js`
- Delete: `frontend/src/views/tag-view.js`
- Delete: `frontend/src/views/memory-settings-view.js`
- Delete: `frontend/index-old.html`
- Delete: `frontend/index-focus.html`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing. Later tasks depend only on the tree being smaller.

- [ ] **Step 1: Confirm every file in this task is still dead**

This is the plan's equivalent of a failing test. It runs before the deletion and must list all twelve paths as unreachable. If it names fewer, something became live since this plan was written — stop and re-read the spec rather than deleting.

```bash
cd frontend && node --input-type=module -e "
import { walkLiveSources } from './src/styles/live-sources.js';
const live = new Set([...walkLiveSources()].map(f => f.replace(process.cwd()+'/','')));
const task = ['src/main.js','src/app.js','src/components/lens-router.js',
  'src/components/sidebar-panel.js','src/components/search-panel.js',
  'src/router/url-router.js','src/lenses/analytics-lens.js',
  'src/views/message-view.js','src/views/tag-view.js','src/views/memory-settings-view.js'];
const stillLive = task.filter(f => live.has(f));
console.log(stillLive.length ? 'STOP — these are LIVE: ' + stillLive.join(', ')
                             : 'OK — all ' + task.length + ' unreachable');
"
```

Expected: `OK — all 10 unreachable`

- [ ] **Step 2: Confirm the two HTML pages are not build inputs**

```bash
cd frontend && grep -A4 "input:" vite.config.js
```

Expected: the `input` block names `main: "./index.html"` and nothing else. If `index-old.html` or `index-focus.html` appears there, they are build inputs — stop.

- [ ] **Step 3: Delete**

```bash
cd frontend && git rm -q \
  src/main.js \
  src/app.js \
  src/components/lens-router.js \
  src/components/sidebar-panel.js \
  src/components/search-panel.js \
  src/router/url-router.js \
  src/lenses/analytics-lens.js \
  src/views/message-view.js \
  src/views/tag-view.js \
  src/views/memory-settings-view.js \
  index-old.html \
  index-focus.html
```

- [ ] **Step 4: Verify the build and the suite**

```bash
cd frontend && npm run build && npx vitest run
```

Expected: build succeeds; `Test Files 33 passed (33)` and `Tests 277 passed (277)`.

If `doc-truth.test.js` fails with *live but undocumented*, a live module was deleted — restore it with `git checkout HEAD -- <path>` and re-read Step 1.

- [ ] **Step 5: Confirm the empty directories are gone**

`src/router/`, `src/lenses/` and `src/views/` held only deleted files. Git does not track directories, so they disappear on their own; this only checks nothing was left behind.

```bash
cd frontend && ls src/router src/lenses src/views 2>&1 | head -4
```

Expected: "No such file or directory" for all three.

- [ ] **Step 6: Commit**

```bash
git commit -q -m "refactor(frontend): remove the old application chain

src/main.js was the entry point of the previous application — the one
frontend/CLAUDE.md described until Plan 3 Task 7 corrected it. index.html has
booted src/main-focus.js for a long time; nothing imports main.js or anything
below it.

Also removes the two HTML pages that are not build inputs: index-old.html,
which booted main.js, and index-focus.html, a duplicate of index.html pointing
at the live entry. vite builds only index.html, so neither has reached dist/
in any recent build — they were reachable solely through npm run dev, which is
how they survived this long.

12 files, 4,994 lines. Verified against the reachability walk before deletion;
build and all 277 tests green after."
```

---

## Task 2: Explorers, dashboards and superseded modules

The largest group: two explorers of roughly 2 700 lines each, three dashboards, and the component/service/utility layer of the old application. `src/wellness-dashboard.js` is **not** here — it is kept by decision, and after this task it has zero importers.

**Files:**
- Delete: `frontend/src/cluster-explorer.js`
- Delete: `frontend/src/knowledge-graph-explorer.js`
- Delete: `frontend/src/dashboard.js`
- Delete: `frontend/src/knowledge-graph.js`
- Delete: `frontend/src/knowledge-graph-clean.js`
- Delete: `frontend/src/knowledge-graph-kb-integration.js`
- Delete: `frontend/src/kb-suggestions.js`
- Delete: `frontend/src/ai-connection-service.js`
- Delete: `frontend/src/components/conversation-panel.js`
- Delete: `frontend/src/components/conversation-viewer.js`
- Delete: `frontend/src/components/related-content-widget.js`
- Delete: `frontend/src/components/rich-text-editor.js`
- Delete: `frontend/src/components/media-viewer.js`
- Delete: `frontend/src/components/presigned-image.js`
- Delete: `frontend/src/components/tiptap-codeblock-component.js`
- Delete: `frontend/src/services/api-service.js`
- Delete: `frontend/src/services/session-context.js`
- Delete: `frontend/src/services/state-manager.js`
- Delete: `frontend/src/services/media.js`
- Delete: `frontend/src/config/api-base.js`
- Delete: `frontend/src/utils/markdownRenderer.js`
- Delete: `frontend/src/utils/dom-utils.js`
- Delete: `frontend/src/utils/error-handler.js`
- Delete: `frontend/src/utils/logger.js`
- Delete: `frontend/src/utils/media-hook.js`
- Delete: `frontend/src/utils/tag-renderer.js`
- Delete: `frontend/src/utils/token-renderer.js`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing.

- [ ] **Step 1: Confirm every file in this task is still dead**

```bash
cd frontend && node --input-type=module -e "
import { walkLiveSources } from './src/styles/live-sources.js';
const live = new Set([...walkLiveSources()].map(f => f.replace(process.cwd()+'/','')));
const task = ['src/cluster-explorer.js','src/knowledge-graph-explorer.js','src/dashboard.js',
  'src/knowledge-graph.js','src/knowledge-graph-clean.js','src/knowledge-graph-kb-integration.js',
  'src/kb-suggestions.js','src/ai-connection-service.js','src/components/conversation-panel.js',
  'src/components/conversation-viewer.js','src/components/related-content-widget.js',
  'src/components/rich-text-editor.js','src/components/media-viewer.js',
  'src/components/presigned-image.js','src/components/tiptap-codeblock-component.js',
  'src/services/api-service.js','src/services/session-context.js','src/services/state-manager.js',
  'src/services/media.js','src/config/api-base.js','src/utils/markdownRenderer.js',
  'src/utils/dom-utils.js','src/utils/error-handler.js','src/utils/logger.js',
  'src/utils/media-hook.js','src/utils/tag-renderer.js','src/utils/token-renderer.js'];
const stillLive = task.filter(f => live.has(f));
console.log(stillLive.length ? 'STOP — these are LIVE: ' + stillLive.join(', ')
                             : 'OK — all ' + task.length + ' unreachable');
"
```

Expected: `OK — all 27 unreachable`

- [ ] **Step 2: Confirm wellness-dashboard.js is NOT in the deletion set**

It is the file most likely to be swept up by accident — it sits beside `dashboard.js` and is equally unreachable.

```bash
cd frontend && ls src/wellness-dashboard.js
```

Expected: `src/wellness-dashboard.js` exists. It must still exist after Step 3.

- [ ] **Step 3: Delete**

```bash
cd frontend && git rm -q \
  src/cluster-explorer.js \
  src/knowledge-graph-explorer.js \
  src/dashboard.js \
  src/knowledge-graph.js \
  src/knowledge-graph-clean.js \
  src/knowledge-graph-kb-integration.js \
  src/kb-suggestions.js \
  src/ai-connection-service.js \
  src/components/conversation-panel.js \
  src/components/conversation-viewer.js \
  src/components/related-content-widget.js \
  src/components/rich-text-editor.js \
  src/components/media-viewer.js \
  src/components/presigned-image.js \
  src/components/tiptap-codeblock-component.js \
  src/services/api-service.js \
  src/services/session-context.js \
  src/services/state-manager.js \
  src/services/media.js \
  src/config/api-base.js \
  src/utils/markdownRenderer.js \
  src/utils/dom-utils.js \
  src/utils/error-handler.js \
  src/utils/logger.js \
  src/utils/media-hook.js \
  src/utils/tag-renderer.js \
  src/utils/token-renderer.js
```

- [ ] **Step 4: Verify wellness-dashboard.js survived**

```bash
cd frontend && ls src/wellness-dashboard.js && git status --short src/wellness-dashboard.js
```

Expected: the file exists and `git status` prints nothing for it (unmodified, unstaged).

- [ ] **Step 5: Verify the build and the suite**

```bash
cd frontend && npm run build && npx vitest run
```

Expected: build succeeds; `Test Files 33 passed (33)` and `Tests 277 passed (277)`.

- [ ] **Step 6: Commit**

```bash
git commit -q -m "refactor(frontend): remove the explorers, dashboards and superseded modules

The component, service and utility layer of the old application, plus the two
standalone explorers (~2,700 lines each) and the dashboards. Nothing here is
reachable from index.html.

Notable: src/utils/markdownRenderer.js is the module frontend/CLAUDE.md used to
document as the production markdown renderer. The live path is
tiptap-markdown plus a lazily-imported marked, and has been for some time.

src/wellness-dashboard.js is deliberately NOT removed — it is kept for possible
revival (spec §5.2). Both its importers leave with this commit, so it now has
zero importers: unwired rather than half-wired.

27 files, 16,303 lines. Verified against the reachability walk before deletion;
build and all 277 tests green after."
```

---

## Task 3: Unlinked stylesheets and the token canary

Every `.css` under `src/styles/` that `index.html` does not `<link>`. Verified before writing this plan: none of the ten live stylesheets contains a single `@import`, so no live sheet pulls a dead one.

`canary.html` and `design-tokens.css` go together — the canary links that stylesheet and nothing else. Spec §5.3 has the reasoning: the canary renders 58 tokens of which only 13 exist in the live `tokens.css`, so it validates a parallel vocabulary the product abandoned.

**Files:**
- Delete: `frontend/src/styles/styles.css`
- Delete: `frontend/src/styles/cluster-explorer.css`
- Delete: `frontend/src/styles/conversation-viewer.css`
- Delete: `frontend/src/styles/knowledge-graph-explorer.css`
- Delete: `frontend/src/styles/dashboard-streamlined.css`
- Delete: `frontend/src/styles/lens-system.css`
- Delete: `frontend/src/styles/markdown-styles.css`
- Delete: `frontend/src/styles/search-enhancements.css`
- Delete: `frontend/src/styles/design-tokens.css`
- Delete: `frontend/canary.html`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing.

- [ ] **Step 1: Confirm none of these is linked from index.html**

```bash
cd frontend && node --input-type=module -e "
import { stylesheetsFromIndexHtml } from './src/styles/live-sources.js';
const linked = new Set([...stylesheetsFromIndexHtml()].map(f => f.replace(process.cwd()+'/','')));
const task = ['src/styles/styles.css','src/styles/cluster-explorer.css',
  'src/styles/conversation-viewer.css','src/styles/knowledge-graph-explorer.css',
  'src/styles/dashboard-streamlined.css','src/styles/lens-system.css',
  'src/styles/markdown-styles.css','src/styles/search-enhancements.css',
  'src/styles/design-tokens.css'];
const stillLinked = task.filter(f => linked.has(f));
console.log(stillLinked.length ? 'STOP — still linked: ' + stillLinked.join(', ')
                               : 'OK — all ' + task.length + ' unlinked; live sheets: ' + linked.size);
"
```

Expected: `OK — all 9 unlinked; live sheets: 10`

- [ ] **Step 2: Confirm no live stylesheet @imports one of them**

```bash
cd frontend && grep -l "@import" src/styles/tokens.css src/styles/main.css src/styles/shell.css \
  src/styles/focus-writer.css src/styles/context-panel.css src/styles/conversation-modal.css \
  src/styles/drawing-modal.css src/styles/file-upload-modal.css src/styles/tiptap-extensions.css \
  src/styles/toast.css 2>/dev/null || echo "OK — no @import in any live stylesheet"
```

Expected: `OK — no @import in any live stylesheet`

- [ ] **Step 3: Delete**

```bash
cd frontend && git rm -q \
  src/styles/styles.css \
  src/styles/cluster-explorer.css \
  src/styles/conversation-viewer.css \
  src/styles/knowledge-graph-explorer.css \
  src/styles/dashboard-streamlined.css \
  src/styles/lens-system.css \
  src/styles/markdown-styles.css \
  src/styles/search-enhancements.css \
  src/styles/design-tokens.css \
  canary.html
```

- [ ] **Step 4: Verify the build and the suite**

```bash
cd frontend && npm run build && npx vitest run
```

Expected: build succeeds; `Test Files 33 passed (33)` and `Tests 277 passed (277)`.

`main-css-liveness.test.js` is the guard that matters here: it fails if a live component's stylesheet stopped being linked.

- [ ] **Step 5: Confirm the built CSS is unchanged in substance**

The deleted stylesheets never reached the bundle, so the built CSS should be the same size as before this task. A large drop means something linked was removed.

```bash
cd frontend && ls -la dist/assets/main-*.css
```

Expected: roughly 57–58 kB, the same as before the task. Anything materially smaller stops the task.

- [ ] **Step 6: Commit**

```bash
git commit -q -m "refactor(frontend): remove the unlinked stylesheets and the token canary

Every .css under src/styles/ that index.html does not <link>. None of the ten
live stylesheets contains an @import, so none of these was pulled in
indirectly — checked before deleting.

canary.html goes with design-tokens.css because it links that sheet and nothing
else. The canary was initially kept and then dropped once measured: it renders
58 tokens of which only 13 exist in the live tokens.css. The other 45 are a
parallel vocabulary the product abandoned — --color-accent-blue against
--accent-blue, --font-size-base against --text-base. It rendered correctly
while showing values that do not appear in the app, which is worse than no
canary. The live tokens are covered by phone-compositing, viewport-contract
and z-order-guard.

That also removes the second file calling itself 'single source of truth'.

10 files, 8,086 lines. Build and all 277 tests green after."
```

---

## Task 4: Documentation sync

Two live files name the removed files and are now false. Nothing else in the repo does — verified before writing this plan by scanning every live source for the removed names.

**Files:**
- Modify: `frontend/CLAUDE.md` — the "Unreachable legacy modules" section (starts at the `### Unreachable legacy modules` heading, ends before `## Design system`)
- Modify: `frontend/src/styles/phone-compositing.test.js` — the header comment naming dead stylesheets

**Interfaces:**
- Consumes: nothing.
- Produces: documentation matching the tree.

- [ ] **Step 1: Replace the CLAUDE.md section**

Replace everything from `### Unreachable legacy modules` up to (not including) `## Design system` with:

```markdown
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
```

- [ ] **Step 2: Update the phone-compositing comment**

Replace this paragraph in `frontend/src/styles/phone-compositing.test.js`:

```js
 * Scoped to *live* sources deliberately. Most `backdrop-filter` hits under
 * src/styles/ are in dead stylesheets — styles.css, cluster-explorer.css,
 * dashboard-streamlined.css, knowledge-graph-explorer.css — which no longer
 * reach the browser and must not be edited to satisfy a guard about
 * performance they cannot affect.
```

with:

```js
 * Scoped to *live* sources deliberately. That scoping used to matter a great
 * deal: most `backdrop-filter` hits under src/styles/ were in dead stylesheets
 * that could not affect anything, and editing them to satisfy this guard would
 * have been pure noise. Those stylesheets were removed on 2026-08-03, so every
 * sheet the walk now finds is one the browser actually loads. The scoping
 * stays because it is the correct rule, not because there is currently
 * anything for it to exclude.
```

- [ ] **Step 3: Verify the documentation is true**

```bash
cd frontend && npx vitest run src/styles/doc-truth.test.js src/styles/phone-compositing.test.js
```

Expected: all tests pass. `doc-truth.test.js` proves the live-module table still matches reachability — and it should not have needed an edit in this whole plan, because only dead code left.

- [ ] **Step 4: Confirm nothing else names a removed file**

```bash
cd /Users/mother/projects/apps/agentic && grep -rn "cluster-explorer\|knowledge-graph-explorer\|markdownRenderer\|api-service\|session-context\|design-tokens\|lens-router\|url-router\|sidebar-panel" \
  frontend/src frontend/index.html frontend/CLAUDE.md 2>/dev/null | grep -v "\.test\.js:" | head
```

Expected: no output. Matches inside `*.test.js` are excluded because a guard may legitimately quote a removed name in prose explaining what it guards against; read any such match and judge it.

- [ ] **Step 5: Full suite and build**

```bash
cd frontend && npm run build && npx vitest run
```

Expected: build succeeds; `Test Files 33 passed (33)` and `Tests 277 passed (277)`.

- [ ] **Step 6: Commit**

```bash
git add frontend/CLAUDE.md frontend/src/styles/phone-compositing.test.js
git commit -q -m "docs(frontend): sync documentation with the removed dead code

The 'Unreachable legacy modules' list named 38 files that no longer exist. It
now names the two that remain, each with the reason it stays — live-sources.js
because it is the walk itself, wellness-dashboard.js by decision, with its
zero-importer state and its invisible CDN reference recorded so a future
reviver is not surprised.

phone-compositing.test.js's header explained that its live-only scoping existed
because dead stylesheets were full of backdrop-filter. Those stylesheets are
gone; the comment now says the scoping is kept as the correct rule rather than
because it currently excludes anything."
```

---

## Task 5: Manual smoke test

The static walk proves nothing *imports* a removed file. It cannot prove nothing *names* one in a runtime string — a `fetch("/src/…")`, a dynamically built path. That gap is the one real risk in this plan (spec §9), and only running the app closes it.

A scan for the removed names across live source found nothing before this plan was written, so this is a backstop rather than an expectation of failure.

**Files:** none.

**Interfaces:**
- Consumes: the completed removal.
- Produces: the evidence for spec §10 criterion 5.

- [ ] **Step 1: Serve the production build**

```bash
cd frontend && npm run build && npx vite preview --port 4173 --strictPort
```

- [ ] **Step 2: Exercise the writing path**

Open `http://localhost:4173/` and confirm, with the browser console visible:

1. The editor renders, with icons in the toolbar.
2. Typing works; the save indicator moves to "Gespeichert" (needs the API — run against the Pi, or accept a save error and check only that the editor and toolbar behave).
3. The Kontext panel opens and closes.
4. Switching to Graph loads the graph view.
5. Switching to Timeline loads the timeline.
6. ⌘K opens the command palette.
7. **The console shows no 404 and no "Failed to fetch dynamically imported module".**

Point 7 is the actual test. The rest is there to make the app fetch its lazy chunks so that a missing one would show up.

- [ ] **Step 3: Record the result**

If everything passes, note it in the commit message of the final task or in the branch's merge commit. If something 404s, the named path tells you which removed file was referenced by string — restore just that file with `git checkout <task-commit>~1 -- <path>` and record why it had to stay.

- [ ] **Step 4: Stop the preview server**

```bash
pkill -f "vite preview --port 4173"
```

---

## Done criteria (whole plan)

- [ ] `npm run build` succeeds and `npx vitest run` reports 33 files / 277 tests passing.
- [ ] `frontend/src/` contains no `.js` unreachable from `index.html` except `src/styles/live-sources.js` and `src/wellness-dashboard.js`.
- [ ] `src/styles/` contains no `.css` that `index.html` does not link.
- [ ] No documentation or comment names a removed file.
- [ ] The `<!-- BEGIN LIVE MODULES -->` table in `frontend/CLAUDE.md` is byte-identical to before the plan — the proof that only dead code left.
- [ ] The manual smoke test passes with a clean console.
