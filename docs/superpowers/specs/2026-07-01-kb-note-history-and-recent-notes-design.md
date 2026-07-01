# Note History & Recent Notes — Design

**Date:** 2026-07-01
**Status:** Approved (design), pending implementation plan
**Scope owner files:** `frontend/src/main-focus.js`, `frontend/src/components/command-palette.js`, `api/routes/messages.py`

## Problem

Reported after the [Pi cutover](2026-06-28-pi-data-migration-design.md) went
live and the knowledge base became a daily-use tool over Tailscale: writing a
diary-style entry, then following a "related note" out of curiosity, leaves
no way back. There is also no way to browse what you wrote recently — you
have to already know a search term.

## Root cause

`FocusWriterApp.loadNote(noteId)` (`main-focus.js`) unconditionally overwrites
the editor content and `currentEditingNoteId`. There is no history stack
anywhere in the app. `ContextPanel._openNeighbor(id)`
(`components/context-panel.js`) and `GraphView`'s `onOpenNote` both funnel
into this same `loadNote`, so every related-note click is a one-way,
irreversible navigation.

Separately, the only way to jump to a note is the ⌘K command palette
(`components/command-palette.js`), whose `searchProvider` only fires once the
query is at least 1 character (`_onQuery`, line 164). There is no backend
endpoint that lists messages by recency either — `GET /api/messages/{id}` is
single-item, and `GET /api/conversations` lists conversation containers, not
individual notes.

## Goals

- Clicking a related note (context panel or graph view) must be reversible:
  a Back action returns to the previous note (and a Forward action re-applies
  the undo), matching ordinary browser back/forward semantics.
- Opening the palette with an empty query shows the most recently
  edited/created notes across all sessions, so the user can browse without
  already knowing what they're looking for.

## Non-goals / constraints

- No persistence of history across page reloads (in-memory only, like a
  browser tab — avoids stale references to notes that no longer exist).
- No split-view / multi-pane editing. Navigation still replaces the single
  editor's content, same as today; only the "getting back" part changes.
- No new files for the backend piece — one route added to the existing
  `api/routes/messages.py`, reusing the existing dict-response pattern (no new
  Pydantic schema).
- No change to `GraphView`'s own internal recenter-on-click behavior
  (`_onNode` → `onOpenNote` → `_load`, per the
  [constellation graph design](2026-06-18-constellation-knowledge-graph-design.md));
  it keeps calling `onOpenNote`, which now flows through the history stack
  transparently.

## Design

### 1. Back/Forward history stack (`main-focus.js`)

`FocusWriterApp` gains two arrays, `_backStack` and `_forwardStack` (each
holding note IDs, `null` representing the empty/new-note editor state), plus
a helper:

```
_navigateTo(noteId, { recordHistory = true } = {}) {
  if (recordHistory) {
    this._backStack.push(this._currentHistoryId());
    this._forwardStack = [];
  }
  this._reallyLoad(noteId); // existing fetch + editor.setContent + contextPanel.loadContext
}
```

- `loadNote(noteId)` becomes the public entry point used by context panel,
  graph view, command palette, and search — it always calls
  `_navigateTo(noteId)` (i.e. `recordHistory: true`), pushing the note you're
  leaving onto `_backStack` and clearing `_forwardStack` (standard browser
  semantics: a fresh navigation kills forward history).
- `newNote()` (existing method, clears the editor for a blank note) also
  counts as a navigation: it records the note being left, then sets current
  state to `null`.
- `_goBack()`: if `_backStack` is non-empty, pop it, push the *current* state
  onto `_forwardStack`, then `_navigateTo(popped, { recordHistory: false })`.
- `_goForward()`: symmetric, popping `_forwardStack` and pushing current onto
  `_backStack`.
- Loading `null` means clearing the editor and `currentEditingNoteId`, same as
  today's `newNote()` path.

**UI:** two small header buttons (← / →) next to the existing `toggleRail`
button in the topbar. Disabled (via a `disabled` attribute / class, not
hidden) when the respective stack is empty. Command palette also gets two
entries in the existing `Navigation` group (`_buildCommands()`): "Zurück" /
"Vorwärts", each disabled-aware via the same state check, so keyboard-only
flows work too.

### 2. Recent notes in the ⌘K palette

**Backend — `GET /api/messages/recent`** (new handler in
`api/routes/messages.py`, alongside the existing `POST ""` / `GET /{id}` /
`PUT /{id}`):

```python
@router.get("/recent", response_model=dict)
async def list_recent_messages(
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
):
    messages = (
        db.query(Message)
        .order_by(func.coalesce(Message.updated_at, Message.created_at).desc())
        .limit(limit)
        .all()
    )
    return {
        "results": [
            {
                "message_id": str(m.id),
                "content": m.content,
                "updated_at": (m.updated_at or m.created_at).isoformat(),
            }
            for m in messages
        ]
    }
```

Same response shape (`{ results: [...] }`) as `/api/analytics/search`, so the
frontend mapping code is nearly identical to the existing search-to-command
mapper.

**Frontend — `command-palette.js`:** `CommandPalette` gains an optional
`recentProvider` constructor option (sibling to `searchProvider`). In `open()`
(currently: reset input, `_setSearching(false)`, `_render("")`), if
`recentProvider` is set and the input is empty, call it once and render the
result as a new group, e.g. **"Zuletzt bearbeitet"**, ahead of the static
`Navigation`/`Aktionen` groups. As soon as the user types anything, the
existing `_onQuery` path takes over exactly as today — no interaction between
the two providers, they're mutually exclusive per palette-open lifecycle.

**Frontend — `main-focus.js`:** new `_recentNotes()` method (sibling of
`_searchNotes()`), fetches `/api/messages/recent?limit=20`, maps to the same
command shape (`{ group: 'Zuletzt bearbeitet', icon: '🕐', title: preview,
run: () => this.loadNote(id) }`). Passed to `CommandPalette` as
`recentProvider` at construction (next to the existing `searchProvider`).
Because it calls the shared `loadNote()`, opening a recent note automatically
participates in the back/forward stack from part 1 — no separate wiring.

## Data flow

```
Palette open (⌘K), query empty
  └─ recentProvider() → GET /api/messages/recent?limit=20
       └─ render group "Zuletzt bearbeitet" → click → loadNote(id)
                                                          └─ _navigateTo(id)
                                                               ├─ push previous state → _backStack
                                                               ├─ clear _forwardStack
                                                               └─ fetch note, editor.setContent, contextPanel.loadContext

Related-note click (context panel / graph view)
  └─ onItemClick('note', id) / onOpenNote(id) → loadNote(id) → same _navigateTo path

Back button / palette "Zurück"
  └─ _goBack() → pop _backStack → push current → _forwardStack → _navigateTo(prev, recordHistory:false)
```

## Error handling

- `/api/messages/recent` fetch failure in `_recentNotes()` → return `[]`
  (same `catch (_) { return []; }` pattern as `_searchNotes`); palette falls
  back to showing only static commands, never breaks.
- `_goBack()` / `_goForward()` on an empty stack are no-ops (buttons are
  disabled, but guard defensively in case a command-palette entry is invoked
  via keyboard while stale).
- If a note ID from history no longer exists (deleted between navigations),
  `loadNote`'s existing `if (!response.ok) return;` guard already handles it
  silently — no new failure mode introduced.

## Testing / verification

- **Manual (primary):** save a note → click a related note in the context
  panel → click Back → verify the original note's content reloads. Click
  Forward → verify it returns to the related note. Repeat via the graph view.
- **Recent notes:** open ⌘K with empty input → verify "Zuletzt bearbeitet"
  group appears before typing; save a new note → reopen palette → verify it's
  now at the top of that group.
- **Backend:** `curl "http://localhost:8000/api/messages/recent?limit=5"` →
  verify ordering (`updated_at` if present else `created_at`, descending) and
  response shape.
- **Regression guard:** typing in the palette still shows the existing
  lexical → hybrid search results (part 2 doesn't touch `_onQuery`); other
  view switching (Editor/Clusters/Graph) unaffected, no shared files beyond
  the three listed above touched.

## Risks

- **History stack growth:** unbounded array growth in a very long session is
  negligible (note IDs are short strings; sessions are days, not months of
  continuous uptime) — no cap needed.
- **`updated_at` nullability:** the `Message.updated_at` column has no
  insert-time default (only `onupdate`), so freshly created, never-edited
  notes rely on `created_at` via `COALESCE` — already accounted for in the
  query above.
