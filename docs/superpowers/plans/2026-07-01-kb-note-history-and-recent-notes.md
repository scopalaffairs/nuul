# Note History & Recent Notes Implementation Plan

> **STATUS: **COMPLETE (2026-07, PR #17, commits `eea056e`…`80620c0`).****
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make related-note navigation reversible (back/forward) and let the user browse recently edited notes from the ⌘K palette without typing a search term.

**Architecture:** Two independent, additive features on top of the existing Focus Writer app (`frontend/src/main-focus.js`), a vanilla-JS class with no framework/router. (1) A pure in-memory `NoteHistory` stack class drives two new header buttons and two new palette commands. (2) A new `GET /api/messages/recent` FastAPI endpoint feeds a new `recentProvider` hook on the existing `CommandPalette`, shown when the palette opens with an empty query.

**Tech Stack:** FastAPI + SQLAlchemy (sync engine) on the backend; Vite + vanilla JS + Vitest on the frontend. No new dependencies.

## Global Constraints

- No persistence of history across page reloads — in-memory only (avoids stale references to deleted notes).
- No split-view / multi-pane editing — navigation still replaces the single editor's content; only "getting back" changes.
- No new backend files — one route added to the existing `api/routes/messages.py`, reusing the existing dict-response pattern (no new Pydantic schema).
- No change to `GraphView`'s public contract (`onOpenNote` callback signature) — it keeps calling `loadNote(id)` unchanged.
- New endpoint response shape mirrors `/api/analytics/search`: `{ "results": [ { "message_id": ..., ... } ] }`.
- `GET /api/messages/recent` **must** be registered before `GET /api/messages/{message_id}` in the router — FastAPI matches routes in registration order, and `{message_id}` would otherwise swallow the literal path `/recent` (its handler does `UUID(message_id)` and raises 400 on a non-UUID string).

---

### Task 1: Backend — `GET /api/messages/recent` endpoint

**Files:**
- Modify: `api/routes/messages.py:25` (import), insert new route before `api/routes/messages.py:591`
- Test: `api/tests/test_routes_integration.py` (append new test class)

**Interfaces:**
- Produces: `GET /api/messages/recent?limit=<1-50, default 20>` → `{ "results": [ { "message_id": str, "content": str, "updated_at": str (ISO8601) }, ... ] }`, ordered by `COALESCE(updated_at, created_at)` descending.

**Prerequisite:** the Docker stack must be running for the integration test: `docker compose up -d`.

- [ ] **Step 1: Write the failing integration tests**

Append to `api/tests/test_routes_integration.py` (this file already has module-scoped `client` and `test_session_id` fixtures at the top — reuse them):

```python
class TestIntegrationRecentMessages:
    """Integration tests for GET /api/messages/recent."""

    def test_recent_includes_newly_created_message(self, client, test_session_id):
        create_response = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "Recent-notes integration test message",
            "role": "user",
        })
        assert create_response.status_code == 200
        message_id = create_response.json()["message"]["id"]

        response = client.get("/api/messages/recent?limit=50")
        assert response.status_code == 200
        data = response.json()
        assert "results" in data
        ids = [r["message_id"] for r in data["results"]]
        assert message_id in ids

    def test_recent_respects_limit(self, client):
        response = client.get("/api/messages/recent?limit=3")
        assert response.status_code == 200
        assert len(response.json()["results"]) <= 3

    def test_recent_orders_most_recent_first(self, client, test_session_id):
        first_id = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "Older of the two ordering-test messages",
            "role": "user",
        }).json()["message"]["id"]

        second_id = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "Newer of the two ordering-test messages",
            "role": "user",
        }).json()["message"]["id"]

        response = client.get("/api/messages/recent?limit=50")
        ids = [r["message_id"] for r in response.json()["results"]]
        assert ids.index(second_id) < ids.index(first_id)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose exec api python -m pytest tests/test_routes_integration.py -v -k TestIntegrationRecentMessages`
Expected: FAIL — `404 Not Found` (or a UUID-parse `400`) because the route doesn't exist yet.

- [ ] **Step 3: Add `func` to the sqlalchemy import**

In `api/routes/messages.py`, line 25:

```python
from sqlalchemy import create_engine, text
```

becomes:

```python
from sqlalchemy import create_engine, func, text
```

- [ ] **Step 4: Add the endpoint**

In `api/routes/messages.py`, insert immediately before the `@router.get("/{message_id}", response_model=dict)` line (currently line 591), i.e. right after the previous handler's closing `}` and the two blank lines that precede that decorator:

```python
@router.get("/recent", response_model=dict)
async def list_recent_messages(
    limit: int = Query(20, ge=1, le=50, description="Number of recent messages to return"),
    db: Session = Depends(get_db),
):
    """
    List the most recently edited/created messages across all sessions,
    for the command palette's "recent notes" view.
    """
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

This must land **before** `@router.get("/{message_id}", ...)` in the file — confirm with `grep -n '@router.get' api/routes/messages.py` that `/recent` appears above `/{message_id}`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `docker compose exec api python -m pytest tests/test_routes_integration.py -v -k TestIntegrationRecentMessages`
Expected: PASS (3 passed)

- [ ] **Step 6: Commit**

```bash
git add api/routes/messages.py api/tests/test_routes_integration.py
git commit -m "feat(api): add GET /api/messages/recent for recent-notes lookup"
```

---

### Task 2: Frontend — pure `NoteHistory` back/forward stack + unit tests

**Files:**
- Create: `frontend/src/services/note-history.js`
- Test: `frontend/src/services/note-history.test.js`

**Interfaces:**
- Produces: `class NoteHistory` with `constructor(initial = null)`, `current()`, `canGoBack()`, `canGoForward()`, `navigate(id)`, `setCurrent(id)`, `goBack()`, `goForward()`. `goBack()`/`goForward()` return the new current id, or `undefined` if there's nothing to move to. `id` may be `null` (represents the blank/new-note editor state).

- [ ] **Step 1: Write the failing test file**

Create `frontend/src/services/note-history.test.js`:

```javascript
import { describe, it, expect } from "vitest";
import { NoteHistory } from "./note-history.js";

describe("NoteHistory", () => {
  it("starts with the given initial id and no back/forward", () => {
    const h = new NoteHistory("a");
    expect(h.current()).toBe("a");
    expect(h.canGoBack()).toBe(false);
    expect(h.canGoForward()).toBe(false);
  });

  it("defaults to a null initial id", () => {
    const h = new NoteHistory();
    expect(h.current()).toBeNull();
  });

  it("navigate() pushes the previous current onto back and clears forward", () => {
    const h = new NoteHistory("a");
    h.navigate("b");
    expect(h.current()).toBe("b");
    expect(h.canGoBack()).toBe(true);
    expect(h.canGoForward()).toBe(false);
  });

  it("navigate() after a goBack clears the forward stack (new navigation kills redo)", () => {
    const h = new NoteHistory("a");
    h.navigate("b");
    h.goBack();
    expect(h.canGoForward()).toBe(true);
    h.navigate("c");
    expect(h.canGoForward()).toBe(false);
    expect(h.current()).toBe("c");
  });

  it("goBack() moves to the previous id and enables goForward()", () => {
    const h = new NoteHistory("a");
    h.navigate("b");
    const result = h.goBack();
    expect(result).toBe("a");
    expect(h.current()).toBe("a");
    expect(h.canGoBack()).toBe(false);
    expect(h.canGoForward()).toBe(true);
  });

  it("goBack() is a no-op returning undefined when there's nothing to go back to", () => {
    const h = new NoteHistory("a");
    expect(h.goBack()).toBeUndefined();
    expect(h.current()).toBe("a");
  });

  it("goForward() redoes a goBack", () => {
    const h = new NoteHistory("a");
    h.navigate("b");
    h.goBack();
    const result = h.goForward();
    expect(result).toBe("b");
    expect(h.current()).toBe("b");
    expect(h.canGoForward()).toBe(false);
    expect(h.canGoBack()).toBe(true);
  });

  it("goForward() is a no-op returning undefined when there's nothing to redo", () => {
    const h = new NoteHistory("a");
    expect(h.goForward()).toBeUndefined();
  });

  it("setCurrent() replaces the current id without touching back/forward stacks", () => {
    const h = new NoteHistory(null);
    h.setCurrent("new-id-after-save");
    expect(h.current()).toBe("new-id-after-save");
    expect(h.canGoBack()).toBe(false);
    expect(h.canGoForward()).toBe(false);
  });

  it("supports null as a valid history entry (the blank/new-note state)", () => {
    const h = new NoteHistory(null);
    h.navigate("a");
    const back = h.goBack();
    expect(back).toBeNull();
    expect(h.current()).toBeNull();
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx vitest run src/services/note-history.test.js`
Expected: FAIL — cannot find module `./note-history.js`

- [ ] **Step 3: Write the implementation**

Create `frontend/src/services/note-history.js`:

```javascript
/**
 * Pure back/forward history for note navigation. No DOM — safe to unit test
 * in plain node. `id` may be `null`, representing the blank/new-note state.
 */
export class NoteHistory {
  constructor(initial = null) {
    this._current = initial;
    this._back = [];
    this._forward = [];
  }

  current() {
    return this._current;
  }

  canGoBack() {
    return this._back.length > 0;
  }

  canGoForward() {
    return this._forward.length > 0;
  }

  /** Record a navigation to `id`. Clears forward history (new-navigation semantics). */
  navigate(id) {
    this._back.push(this._current);
    this._forward = [];
    this._current = id;
  }

  /** Replace the current entry in place without recording a navigation
   *  (e.g. once a brand-new note gets its id back from a save). */
  setCurrent(id) {
    this._current = id;
  }

  /** Move one entry back. Returns the new current id, or undefined if there's nothing to go back to. */
  goBack() {
    if (!this.canGoBack()) return undefined;
    this._forward.push(this._current);
    this._current = this._back.pop();
    return this._current;
  }

  /** Move one entry forward. Returns the new current id, or undefined if there's nothing to redo. */
  goForward() {
    if (!this.canGoForward()) return undefined;
    this._back.push(this._current);
    this._current = this._forward.pop();
    return this._current;
  }
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npx vitest run src/services/note-history.test.js`
Expected: PASS (10 tests)

- [ ] **Step 5: Run the full frontend test suite to check for regressions**

Run: `cd frontend && npm test`
Expected: PASS (all test files, 24 tests total: 14 pre-existing + 10 new)

- [ ] **Step 6: Commit**

```bash
git add frontend/src/services/note-history.js frontend/src/services/note-history.test.js
git commit -m "feat(frontend): add pure NoteHistory back/forward stack"
```

---

### Task 3: Frontend — wire back/forward navigation into the Focus Writer app

**Files:**
- Modify: `frontend/index.html:280-283` (header buttons), `frontend/index.html` styles (`.header-btn.active` block, currently around line 238-241)
- Modify: `frontend/src/main-focus.js` (import, constructor, `handleSave`, `handleContextItemClick`/`loadNote`, `newNote`, `_setupTopbar`, `_buildCommands`)

**Interfaces:**
- Consumes: `NoteHistory` from Task 2 (`frontend/src/services/note-history.js`).
- Produces: `FocusWriterApp.loadNote(noteId)` (unchanged public signature, now records history), `FocusWriterApp._goBack()`, `FocusWriterApp._goForward()`, `FocusWriterApp._updateNavButtons()`, `FocusWriterApp._applyNote(noteId)` (internal — loads a note or clears the editor without touching history).

- [ ] **Step 1: Add the header buttons to `index.html`**

In `frontend/index.html`, in the `<style>` block, right after the existing `.header-btn.active { ... }` rule:

```css
    .header-btn.active {
      background: rgba(59, 130, 246, 0.2);
      border-color: rgba(59, 130, 246, 0.5);
    }
```

add:

```css
    .header-btn:disabled {
      opacity: 0.35;
      cursor: not-allowed;
    }
```

Then, in the body, replace:

```html
      <div class="app-header-right">
        <div class="save-status" id="saveStatus"><span class="save-dot"></span><span class="save-text">Bereit</span></div>
        <button id="toggleRail" class="header-btn active" title="Kontext-Leiste ein/aus">⊟ Kontext</button>
      </div>
```

with:

```html
      <div class="app-header-right">
        <div class="save-status" id="saveStatus"><span class="save-dot"></span><span class="save-text">Bereit</span></div>
        <button id="navBack" class="header-btn" title="Zurück" disabled>←</button>
        <button id="navForward" class="header-btn" title="Vorwärts" disabled>→</button>
        <button id="toggleRail" class="header-btn active" title="Kontext-Leiste ein/aus">⊟ Kontext</button>
      </div>
```

Both buttons start `disabled` — correct, since there's no history yet on a fresh load.

- [ ] **Step 2: Import `NoteHistory` and initialize it in the constructor**

In `frontend/src/main-focus.js`, add to the top import block (after the existing `import toast from './utils/toast.js';`):

```javascript
import { NoteHistory } from './services/note-history.js';
```

Then in the constructor:

```javascript
  constructor() {
    this.editor = null;
    this.contextPanel = null;
    this.clusterViz = null;
    this.searchInput = null;
    this.currentEditingNoteId = null; // Track which note we're editing

    this.init();
  }
```

becomes:

```javascript
  constructor() {
    this.editor = null;
    this.contextPanel = null;
    this.clusterViz = null;
    this.searchInput = null;
    this.currentEditingNoteId = null; // Track which note we're editing
    this._history = new NoteHistory(null); // Back/forward stack for note navigation

    this.init();
  }
```

- [ ] **Step 3: Keep history in sync when a save creates or updates the current note**

In `handleSave`, find:

```javascript
      // Update edit state
      this.currentEditingNoteId = noteId;
      this.updateEditIndicator();
      this._setSave('saved');
```

and change to:

```javascript
      // Update edit state
      this.currentEditingNoteId = noteId;
      this._history.setCurrent(noteId); // keep history in sync even when creating a brand-new note
      this.updateEditIndicator();
      this._setSave('saved');
```

- [ ] **Step 4: Route `loadNote` through history and split out `_applyNote`**

Replace the entire `handleContextItemClick`/`loadNote` block:

```javascript
  handleContextItemClick(type, id) {
    console.log(`Clicked ${type}:`, id);

    if (type === 'note') {
      this.loadNote(id);
    } else if (type === 'tag') {
      this.searchByTag(id);
    }
  }

  async loadNote(noteId) {
    try {
      const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:8000'
        : '';

      const response = await fetch(`${API_BASE}/api/messages/${noteId}`);
      if (!response.ok) return;

      const note = await response.json();

      // Load content into editor
      this.editor.setContent(note.content || '');

      // Set edit mode
      this.currentEditingNoteId = noteId;
      this.updateEditIndicator();

      // Load context
      this.contextPanel.loadContext(noteId);

      console.log(`📝 Loaded note ${noteId} for editing`);

    } catch (error) {
      console.error('Failed to load note:', error);
    }
  }
```

with:

```javascript
  handleContextItemClick(type, id) {
    console.log(`Clicked ${type}:`, id);

    if (type === 'note') {
      this.loadNote(id);
    } else if (type === 'tag') {
      this.searchByTag(id);
    }
  }

  // Public entry point for jumping to a note (context panel, graph view,
  // command palette). Always records the navigation in the back/forward
  // history stack — see _goBack()/_goForward().
  async loadNote(noteId) {
    this._history.navigate(noteId);
    await this._applyNote(noteId);
  }

  // Loads `noteId` into the editor without touching history. Used by
  // loadNote() (after recording history) and by _goBack()/_goForward()
  // (which manage history themselves).
  async _applyNote(noteId) {
    if (noteId === null) {
      this.editor.clear();
      this.contextPanel.clear();
      this.currentEditingNoteId = null;
      this.updateEditIndicator();
      this._updateNavButtons();
      return;
    }

    try {
      const response = await fetch(`${this._apiBase()}/api/messages/${noteId}`);
      if (!response.ok) return;

      const note = await response.json();

      // Load content into editor
      this.editor.setContent(note.content || '');

      // Set edit mode
      this.currentEditingNoteId = noteId;
      this.updateEditIndicator();

      // Load context
      this.contextPanel.loadContext(noteId);

      this._updateNavButtons();

      console.log(`📝 Loaded note ${noteId} for editing`);

    } catch (error) {
      console.error('Failed to load note:', error);
    }
  }

  async _goBack() {
    if (!this._history.canGoBack()) return;
    const noteId = this._history.goBack();
    await this._applyNote(noteId);
  }

  async _goForward() {
    if (!this._history.canGoForward()) return;
    const noteId = this._history.goForward();
    await this._applyNote(noteId);
  }

  _updateNavButtons() {
    const back = document.getElementById('navBack');
    const forward = document.getElementById('navForward');
    if (back) back.disabled = !this._history.canGoBack();
    if (forward) forward.disabled = !this._history.canGoForward();
  }
```

(Note: this also folds in the existing `_apiBase()` helper instead of the inline-duplicated `API_BASE` computation, matching how `_searchNotes` and `_buildEdgesForCurrent` already do it.)

- [ ] **Step 5: Make `newNote()` a history-aware navigation to the blank state**

Replace:

```javascript
  // Public API
  newNote() {
    this.editor.clear();
    this.contextPanel.clear();
    this.currentEditingNoteId = null;
    this.updateEditIndicator();
    this.editor.focus();
    console.log('📄 Neue Notiz erstellen');
  }
```

with:

```javascript
  // Public API
  newNote() {
    this._history.navigate(null);
    this._applyNote(null);
    this.editor.focus();
    console.log('📄 Neue Notiz erstellen');
  }
```

- [ ] **Step 6: Wire the header buttons**

In `_setupTopbar`, find:

```javascript
  _setupTopbar() {
    document.getElementById('cmdPill')?.addEventListener('click', () => this.commandPalette?.open());
    const seg = document.getElementById('viewSeg');
    seg?.querySelectorAll('button').forEach((b) =>
      b.addEventListener('click', () => this._setView(b.dataset.view))
    );
  }
```

and change to:

```javascript
  _setupTopbar() {
    document.getElementById('cmdPill')?.addEventListener('click', () => this.commandPalette?.open());
    const seg = document.getElementById('viewSeg');
    seg?.querySelectorAll('button').forEach((b) =>
      b.addEventListener('click', () => this._setView(b.dataset.view))
    );
    document.getElementById('navBack')?.addEventListener('click', () => this._goBack());
    document.getElementById('navForward')?.addEventListener('click', () => this._goForward());
  }
```

- [ ] **Step 7: Add palette commands for keyboard-only back/forward**

In `_buildCommands`, find the `Navigation` group's `'Kontext-Leiste ein/aus'` line:

```javascript
      { group: 'Navigation', icon: '⊟', title: 'Kontext-Leiste ein/aus', run: () => this.contextPanel?.toggleCollapse() },
      { group: 'Navigation', icon: '⟢', title: 'Graph-Explorer öffnen', run: () =>
```

and insert two new entries between them:

```javascript
      { group: 'Navigation', icon: '⊟', title: 'Kontext-Leiste ein/aus', run: () => this.contextPanel?.toggleCollapse() },
      { group: 'Navigation', icon: '←', title: 'Zurück', run: () => this._goBack() },
      { group: 'Navigation', icon: '→', title: 'Vorwärts', run: () => this._goForward() },
      { group: 'Navigation', icon: '⟢', title: 'Graph-Explorer öffnen', run: () =>
```

- [ ] **Step 8: Validate the module graph builds**

Run: `cd frontend && npm run build`
Expected: build succeeds with no errors (this catches import typos / syntax errors; it does not execute the app).

- [ ] **Step 9: Run the frontend test suite (regression check — no test touches these DOM-heavy files, but confirms nothing else broke)**

Run: `cd frontend && npm test`
Expected: PASS (24 tests, unchanged from Task 2)

- [ ] **Step 10: Manual verification**

Start the stack (`docker compose up -d` or `npm run dev` in `frontend/`), open the app, and verify:
1. Save a note, click a related note in the context panel → editor loads the related note.
2. Click the ← button in the header → editor reloads the original note; ← is now disabled (nothing further back), → is enabled.
3. Click → → editor returns to the related note.
4. Repeat the related-note click via the Graph tab (⟢) — same back/forward behavior.
5. `⌘K` → "Zurück" / "Vorwärts" commands behave the same as the header buttons.
6. Fresh page load → both buttons are disabled.

- [ ] **Step 11: Commit**

```bash
git add frontend/index.html frontend/src/main-focus.js
git commit -m "feat(frontend): reversible related-note navigation via back/forward stack"
```

---

### Task 4: Frontend — recent notes in the ⌘K palette

**Files:**
- Modify: `frontend/src/components/command-palette.js` (doc comment, constructor, `open()`, `_render`)
- Modify: `frontend/src/main-focus.js` (new `_recentNotes()` method, pass `recentProvider` to `CommandPalette`)

**Interfaces:**
- Consumes: `GET /api/messages/recent` from Task 1.
- Produces: `CommandPalette` constructor option `recentProvider: () => Promise<Array<command>>`, called once each time the palette opens with an empty query; `CommandPalette._render(q, dynamic, { dynamicFirst })` (new third parameter, default-compatible with all existing call sites).

- [ ] **Step 1: Extend the `CommandPalette` doc comment and constructor**

In `frontend/src/components/command-palette.js`, replace the header comment:

```javascript
/**
 * CommandPalette - global ⌘K / Ctrl+K palette
 *
 * Self-contained: injects its own DOM + styles, owns its keyboard handling.
 * Generic by design — the host app passes in `commands` and an optional async
 * `searchProvider(query, onPartial)` for dynamic results (e.g. jump-to-note).
 *
 * Command shape: { id?, icon?, title, hint?, group?, run:()=>void }
 * searchProvider(query, onPartial) -> Promise<Array<command>>
 *   onPartial(commands) may be called 0+ times before the promise resolves to
 *   stream early results (e.g. fast lexical hits) while slower ones load. The
 *   final resolved array replaces any partials.
 */
```

with:

```javascript
/**
 * CommandPalette - global ⌘K / Ctrl+K palette
 *
 * Self-contained: injects its own DOM + styles, owns its keyboard handling.
 * Generic by design — the host app passes in `commands` and an optional async
 * `searchProvider(query, onPartial)` for dynamic results (e.g. jump-to-note),
 * plus an optional async `recentProvider()` for a default list shown when the
 * palette opens with an empty query (e.g. recently edited notes).
 *
 * Command shape: { id?, icon?, title, hint?, group?, run:()=>void }
 * searchProvider(query, onPartial) -> Promise<Array<command>>
 *   onPartial(commands) may be called 0+ times before the promise resolves to
 *   stream early results (e.g. fast lexical hits) while slower ones load. The
 *   final resolved array replaces any partials.
 * recentProvider() -> Promise<Array<command>>
 *   Called once each time the palette opens with an empty query. Its result
 *   is rendered ahead of the static commands (see `dynamicFirst` in _render).
 */
```

Then replace the constructor:

```javascript
  constructor({ commands = [], searchProvider = null } = {}) {
    this.commands = commands;
    this.searchProvider = searchProvider;
    this.filtered = [];
```

with:

```javascript
  constructor({ commands = [], searchProvider = null, recentProvider = null } = {}) {
    this.commands = commands;
    this.searchProvider = searchProvider;
    this.recentProvider = recentProvider;
    this.filtered = [];
```

- [ ] **Step 2: Fetch and render recent items when the palette opens**

Replace `open()`:

```javascript
  open() {
    if (this.open_) return;
    this.open_ = true;
    this.scrim.classList.add("cmdp-on");
    this.input.value = "";
    this._setSearching(false);
    this._render("");
    // focus after paint so the caret lands correctly
    requestAnimationFrame(() => this.input.focus());
  }
```

with:

```javascript
  open() {
    if (this.open_) return;
    this.open_ = true;
    this.scrim.classList.add("cmdp-on");
    this.input.value = "";
    this._setSearching(false);
    this._render("");
    if (this.recentProvider) {
      // Reuse the search-staleness token: any keystroke bumps it via
      // _onQuery, so a slow recentProvider() can never clobber live results.
      const token = ++this._searchToken;
      Promise.resolve(this.recentProvider()).then((recent) => {
        if (token !== this._searchToken || !this.open_) return;
        this._render("", recent || [], { dynamicFirst: true });
      }).catch(() => {});
    }
    // focus after paint so the caret lands correctly
    requestAnimationFrame(() => this.input.focus());
  }
```

- [ ] **Step 3: Support rendering dynamic results ahead of static commands**

Replace:

```javascript
  _render(q, dynamic = []) {
    const statics = this._matches(q);
    this.filtered = [...statics, ...dynamic];
    this.selected = 0;
```

with:

```javascript
  _render(q, dynamic = [], { dynamicFirst = false } = {}) {
    const statics = this._matches(q);
    this.filtered = dynamicFirst ? [...dynamic, ...statics] : [...statics, ...dynamic];
    this.selected = 0;
```

All existing call sites (`_onQuery`'s three `this._render(...)` calls) omit the third argument, so they keep today's `statics` → `dynamic` order unchanged.

- [ ] **Step 4: Add `_recentNotes()` and wire it into the palette**

In `frontend/src/main-focus.js`, in the constructor's `CommandPalette` setup, replace:

```javascript
    this.commandPalette = new CommandPalette({
      commands: this._buildCommands(),
      searchProvider: (q) => this._searchNotes(q),
    });
```

with:

```javascript
    this.commandPalette = new CommandPalette({
      commands: this._buildCommands(),
      searchProvider: (q) => this._searchNotes(q),
      recentProvider: () => this._recentNotes(),
    });
```

Then add a new method right after `_searchNotes` ends (its closing `}` is immediately followed by `async _buildEdgesForCurrent()`):

```javascript
  // Palette's default view when opened with an empty query: recently
  // edited/created notes across all sessions.
  async _recentNotes() {
    try {
      const res = await fetch(`${this._apiBase()}/api/messages/recent?limit=20`);
      if (!res.ok) return [];
      const data = await res.json();
      return (data.results || []).map((r) => {
        const id = r.message_id || r.id;
        const preview = (r.content || '').replace(/\s+/g, ' ').trim().slice(0, 60);
        return {
          group: 'Zuletzt bearbeitet',
          icon: '🕐',
          title: preview || `Notiz ${id}`,
          run: () => this.loadNote(id),
        };
      });
    } catch (_) {
      return [];
    }
  }
```

- [ ] **Step 5: Validate the module graph builds**

Run: `cd frontend && npm run build`
Expected: build succeeds with no errors.

- [ ] **Step 6: Run the frontend test suite (regression check)**

Run: `cd frontend && npm test`
Expected: PASS (24 tests, unchanged)

- [ ] **Step 7: Manual verification**

With the stack running:
1. Open ⌘K with an empty query → a "Zuletzt bearbeitet" group appears above the static "Navigation"/"Aktionen" groups, listing recently edited notes.
2. Save a new note → reopen ⌘K → the new note is at (or near) the top of "Zuletzt bearbeitet".
3. Click a "Zuletzt bearbeitet" entry → it loads via `loadNote`, and the ← button in the header becomes enabled (confirms it participates in the Task 3 history stack).
4. Start typing in the palette → the "Zuletzt bearbeitet" group is replaced by normal search results, exactly as before this change.
5. `curl "http://localhost:8000/api/messages/recent?limit=5"` → returns `{"results": [...]}` with 5 items, `updated_at` descending.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/components/command-palette.js frontend/src/main-focus.js
git commit -m "feat(frontend): show recently edited notes when the palette opens empty"
```

---

### Task 5: Update the design spec status

**Files:**
- Modify: `docs/superpowers/specs/2026-07-01-kb-note-history-and-recent-notes-design.md:2` (status line)

- [ ] **Step 1: Mark the spec implemented**

Change:

```markdown
**Status:** Approved (design), pending implementation plan
```

to:

```markdown
**Status:** Implemented
```

- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/specs/2026-07-01-kb-note-history-and-recent-notes-design.md
git commit -m "docs: mark note-history/recent-notes spec as implemented"
```
