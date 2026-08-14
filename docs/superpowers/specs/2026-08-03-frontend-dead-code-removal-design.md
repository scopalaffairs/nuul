# Refactor Phase 1 — Frontend Dead-Code Removal

- **Date:** 2026-08-03
- **Status:** Implemented (2026-08-03, commits `f7f97b4c`, `f634c7a`, `0c63008`, `7e801c6`, `23f2a0c`)
- **Outcome:** 49 files / ~29,383 lines removed. `src/wellness-dashboard.js` was
  deliberately kept (user decision) and is documented in `frontend/CLAUDE.md`.
- **Track:** Refactor phase-1 ("cut dead ends"), frontend half
- **Branch:** `refactor/frontend-dead-code`, off `main` at `5f3e1a4`
- **Behaviour change:** None intended. Every file removed has zero importers
  reachable from `index.html`. The built output, the 277-test suite and the
  live UI must be identical before and after.

---

## 1. Context

Refactor phase-1 has two halves. The backend half is **done**: the
2026-07-03 dead-end removal pass shipped as PR #19 (`refactor/dead-end-removal`),
and its spec is marked implemented. That pass was backend-only — the plan and
spec contain zero references to `frontend/`.

The frontend half has never been specified. It became actionable only now,
because Plan 3 Task 7 (`49505b1`) built the thing it needs: `walkLiveSources()`
plus a doc-truth guard that fails when the documented module set and actual
reachability disagree. Before that, "which frontend files are dead" was an
opinion. It is now a computation.

That computation says: **69 % of the frontend JavaScript never runs.**

| | Files | Lines |
|---|---|---|
| Live JS (reachable from `index.html`) | 39 | 9 960 |
| Dead JS | 39 | 22 585 |
| Dead CSS | 9 | 7 758 |

The document that described this codebase was rewritten in Task 7 to say so
out loud, including a by-name list of the unreachable modules. This spec is the
follow-up that removal-track work always promised: delete them.

## 2. Goals

1. Remove frontend files that cannot execute, so that reading `frontend/src/`
   means reading code that runs.
2. Leave the built output byte-comparable and the test suite green.
3. Leave no documentation naming a file that no longer exists.

## 3. Non-goals (scope fences)

- **No backend changes.** The removal orphans API routes — `/api/wellness` and
  `/api/memory` have no live frontend callers even today — but deciding which
  of those are "planned" rather than "dead" is a separate judgement with its own
  spec. Untouched here.
- **No npm dependency pruning.** Some packages may become unused; establishing
  that safely is its own pass.
- **No refactoring of live code.** Not one live file changes behaviour. The only
  live-file edits are documentation and one stale comment (§6).
- **No revival work.** Nothing is rewritten, repointed or modernised. Files
  either stay exactly as they are or leave.

## 4. What is removed

**49 files, 29 383 lines.** The manifest is derived, never hand-copied:

```bash
cd frontend && node --input-type=module -e "
import { walkLiveSources } from './src/styles/live-sources.js';
[...walkLiveSources()].filter(f => f.endsWith('.js')).sort().forEach(f => console.log(f));
"
```

### 4.1 JavaScript — 37 files, 21 057 lines

The old application and its shell:
`src/main.js` · `src/app.js` · `src/components/lens-router.js` ·
`src/components/sidebar-panel.js` · `src/components/search-panel.js` ·
`src/router/url-router.js` · `src/lenses/analytics-lens.js` ·
`src/views/message-view.js` · `src/views/tag-view.js` ·
`src/views/memory-settings-view.js`

Explorers and dashboards:
`src/cluster-explorer.js` (2 768) · `src/knowledge-graph-explorer.js` (2 565) ·
`src/dashboard.js` (1 267) · `src/knowledge-graph.js` ·
`src/knowledge-graph-clean.js` · `src/knowledge-graph-kb-integration.js` ·
`src/kb-suggestions.js` · `src/ai-connection-service.js`

Superseded components:
`src/components/conversation-panel.js` · `src/components/conversation-viewer.js` ·
`src/components/related-content-widget.js` · `src/components/rich-text-editor.js` ·
`src/components/media-viewer.js` · `src/components/presigned-image.js` ·
`src/components/tiptap-codeblock-component.js`

Superseded services and utilities:
`src/services/api-service.js` · `src/services/session-context.js` ·
`src/services/state-manager.js` · `src/services/media.js` ·
`src/config/api-base.js` · `src/utils/markdownRenderer.js` ·
`src/utils/dom-utils.js` · `src/utils/error-handler.js` · `src/utils/logger.js` ·
`src/utils/media-hook.js` · `src/utils/tag-renderer.js` ·
`src/utils/token-renderer.js`

### 4.2 Stylesheets — 9 files, 7 758 lines

Every `.css` under `src/styles/` that `index.html` does not `<link>`:
`styles.css` (1 262) · `cluster-explorer.css` (1 759) ·
`conversation-viewer.css` (1 042) · `knowledge-graph-explorer.css` (961) ·
`dashboard-streamlined.css` (711) · `lens-system.css` (648) ·
`markdown-styles.css` (592) · `search-enhancements.css` (460) ·
`design-tokens.css` (323)

### 4.3 HTML — 3 files, 568 lines

`index-old.html` (boots the dead `main.js`) · `index-focus.html` (a duplicate
of `index.html` pointing at the live entry) · `canary.html` (see §5.2).

None reach `dist/` — vite builds only `index.html`, and `public/offline.html`
is copied. They are reachable in `npm run dev`, which is how they survived.

## 5. What stays, despite being unreachable

### 5.1 `src/styles/live-sources.js` — the walk is not the app

Unreachable from `index.html` by construction: it is the reachability walk
itself, imported by six guard suites (`doc-truth`, `touch-contract`,
`viewport-contract`, `phone-compositing`, `z-order-guard`,
`main-css-liveness`). A rule of "delete everything the walk calls dead" deletes
the walk and every guard that depends on it.

This is the single most important exception in this document, and the reason
the removal is expressed as an explicit manifest rather than a script that
deletes whatever the walk fails to reach.

### 5.2 `src/wellness-dashboard.js` — kept by decision

Kept at the user's request (2026-08-03) for possible revival. Two honest
consequences, recorded so nobody mistakes the state later:

- Its only two importers (`main.js`, `sidebar-panel.js`) are removed here, so
  it becomes a file with **zero** importers. Not half-wired — unwired.
- It carries a Chart.js CDN reference. That is invisible to
  `external-origins.test.js` because that guard reads `dist/`, and this file
  never reaches `dist/`. Reviving it means dealing with that CDN first.

### 5.3 Considered and rejected: `canary.html` + `design-tokens.css`

The canary was initially kept, then dropped once measured. It links
`design-tokens.css` — a **second** file calling itself "single source of truth",
with 171 tokens in a naming scheme the app abandoned. Of the 58 tokens the
canary renders, **13** exist in the live `tokens.css`; the other 45 are a
parallel vocabulary (`--color-accent-blue` against `--accent-blue`,
`--font-size-base` against `--text-base`, `--space-3xl`, `--shadow-md`).

So the page renders correctly while showing values the product does not use.
Keeping it preserves false assurance, and keeping two files that both claim to
be the single source of truth is precisely the drift this track exists to end.
The live tokens are covered better than a visual page could manage, by
`phone-compositing.test.js`, `viewport-contract.test.js` and
`z-order-guard.test.js`.

Rebuilding the canary against `tokens.css` is legitimate work — 45 references
to remap — and belongs in its own task, not in a removal pass.

## 6. Second-order work

Two live files name the removed files and would become false:

- `frontend/CLAUDE.md` — the "Unreachable legacy modules" section lists them by
  name. It shrinks to the two survivors in §5, with their reason.
- `frontend/src/styles/phone-compositing.test.js` — a header comment names
  `styles.css`, `cluster-explorer.css`, `dashboard-streamlined.css` and
  `knowledge-graph-explorer.css` as dead stylesheets to leave alone. After this
  pass there are no such stylesheets, and the comment must say so instead.

Note what does **not** need changing: the `<!-- BEGIN LIVE MODULES -->` table.
It lists live modules only, and this pass removes none of them — which is
itself a check. If that table needs an edit, something went wrong.

## 7. Verification gate

Run after each commit, before making it:

```bash
cd frontend
npm run build          # must succeed
npx vitest run         # 277 tests, all green
```

`doc-truth.test.js` is the specific guard: it fails if a live module vanished
(named under "live but undocumented") or if the documentation still lists
something removed. `main-css-liveness.test.js` fails if a stylesheet a live
component needs stopped being linked.

Plus, once, at the end: load the app and exercise the writing path — create a
note, save it, open Kontext, switch to Graph and Timeline, open the command
palette. The walk proves nothing imports a file; it cannot prove nothing
*names* one in a runtime string.

## 8. Sequencing

Four commits, so `git bisect` stays useful if something is missed:

1. The old application chain (`main.js`, `app.js`, shell, router, lenses, views).
2. Explorers, dashboards and superseded components.
3. Stylesheets and the three HTML pages.
4. Documentation sync (§6).

## 9. Risks and mitigations

| Risk | Mitigation |
|---|---|
| A file is reached by a runtime string rather than an import | The manual smoke test in §7. This is the one gap the static walk genuinely cannot close. |
| The walk itself is wrong, so a live file is deleted | `doc-truth.test.js` names it immediately; the build fails on a missing import. |
| Deleting the walk and thus every guard | §5.1 — the manifest is explicit, not computed at delete time. |
| Something is wanted back later | Git history. Recovery is `git show`; nothing here is unrecoverable. |
| The pass silently changes live behaviour | Deletions only. No live file is edited except documentation and one comment. |

## 10. Acceptance criteria

1. `npm run build` succeeds; `npx vitest run` is green at 277 tests.
2. `frontend/src/` contains no `.js` file unreachable from `index.html`, except
   the two named in §5.
3. `src/styles/` contains no `.css` file that `index.html` does not link.
4. No documentation or comment names a removed file.
5. The manual smoke test in §7 passes.
6. The live-module table in `frontend/CLAUDE.md` is unchanged — proof that only
   dead code left.
