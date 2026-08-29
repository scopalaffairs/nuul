# Composite Writer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Edit all Notes below a Binder container as one continuous document while preserving per-Note IDs, revisions, conflicts and autosaves.

**Architecture:** Composite mode is one Tiptap document containing `workSection` block nodes, enabling native selection across boundaries. A reusable Markdown codec parses/serialises individual section content. A save coordinator hashes sections, mirrors duplicate Note references and calls the existing Note PUT only for changed Notes.

**Tech Stack:** Vanilla JS, Tiptap/ProseMirror 2, `tiptap-markdown`, marked, Vitest/jsdom; existing FastAPI Note revision API unchanged.

**Spec:** `docs/superpowers/specs/2026-08-29-knowledge-writer-design.md`

## Global Constraints

- Composite mode never creates a merged Message row.
- Selection, copy and cursor movement cross section boundaries natively.
- One changed Note creates at most one Note revision per save cycle, even when referenced twice.
- Unchanged sections make no request.
- Each PUT carries that Note's loaded `base_revision_id` and the shared edit-session ID.
- A conflict marks only the affected Note; successful sibling saves remain committed.
- A failed flush cancels navigation away.
- Focus mode changes presentation only, never stored content.
- The Composite implementation stays lazy and outside the initial JS closure.

---

## File map

| File | Responsibility |
|---|---|
| `frontend/src/components/editor-extensions.js` | Shared extension factory used by normal editor and codec. |
| `frontend/src/services/markdown-codec.js` | Markdown ↔ Tiptap JSON for one Note. |
| `frontend/src/components/work-section-extension.js` | Composite section schema and boundary rendering. |
| `frontend/src/components/composite-writer.js` | Composite Tiptap instance and section assembly. |
| `frontend/src/services/composite-save-coordinator.js` | Per-Note dirty detection, dedupe and PUT queue. |
| `frontend/src/styles/composite-writer.css` | Section boundaries, conflicts and focus mode. |
| `frontend/src/components/work-binder.js` | Container selection enters Composite mode. |
| `frontend/src/main-focus.js` | Mode transition and flush guard. |

### Task 1: Extract one editor extension factory and Markdown codec

**Files:**
- Create: `frontend/src/components/editor-extensions.js`
- Create: `frontend/src/services/markdown-codec.js`
- Create: `frontend/src/services/markdown-codec.test.js`
- Modify: `frontend/src/components/focus-writer.js`
- Modify: `frontend/src/components/focus-writer-save.test.js`

**Interfaces:**
- `createEditorExtensions({ phone, workSectionExtension = null }) -> Extension[]`.
- `MarkdownCodec.create(options)`, `decode(markdown) -> Promise<object[]>`, `encode(contentJSON) -> string`, `destroy()`.

- [ ] **Step 1: Characterise normal-editor Markdown before refactoring**

```js
it.each([
  ["# Heading\n\nBody", "# Heading\n\nBody"],
  ["- one\n- two", "- one\n- two"],
  ["```js\nconst x = 1\n```", "```js\nconst x = 1\n```"],
])("round-trips supported markdown", async (source, expected) => {
  const codec = await MarkdownCodec.create({ phone: true });
  expect(normalize(await codec.encode(await codec.decode(source)))).toBe(expected);
});
```

- [ ] **Step 2: Run the test and verify `MarkdownCodec` is missing**

Run: `npx vitest run src/services/markdown-codec.test.js --pool=vmThreads`.

- [ ] **Step 3: Extract the exact extension list and implement a reusable off-DOM codec**

Move the existing FocusWriter extension construction without changing order or phone capability flags. `decode` dynamically imports `marked`, parses to HTML, sets the codec Editor content, and returns `editor.getJSON().content || []`. `encode` sets `{type: "doc", content: contentJSON}` and returns `editor.storage.markdown.getMarkdown()`.

- [ ] **Step 4: Run FocusWriter and codec suites**

Run: `npx vitest run src/services/markdown-codec.test.js src/components/focus-writer-save.test.js src/editor-phone-config.test.js --pool=vmThreads`  
Expected: PASS with unchanged normal editor output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/editor-extensions.js frontend/src/services/markdown-codec.js frontend/src/services/markdown-codec.test.js frontend/src/components/focus-writer.js frontend/src/components/focus-writer-save.test.js
git commit -m "refactor(writer): share editor markdown codec"
```

### Task 2: Build a single-document Composite editor

**Files:**
- Create: `frontend/src/components/work-section-extension.js`
- Create: `frontend/src/components/work-section-extension.test.js`
- Create: `frontend/src/components/composite-writer.js`
- Create: `frontend/src/components/composite-writer.test.js`

**Interfaces:**
- `WorkSection = Node.create({ name: "workSection", content: "block+" })` with attributes `nodeId`, `noteId`, `title`, `duplicate`.
- `CompositeWriter({ container, codec, onSaveSections, autosaveDelay })` exposes `load(sections)`, `flushAutosave()`, `focusSection(nodeId)`, `destroy()`.

- [ ] **Step 1: Write schema and cross-boundary selection tests**

```js
it("keeps two notes inside one ProseMirror document", async () => {
  await writer.load([section("n1", "m1", "Alpha"), section("n2", "m2", "Beta")]);
  expect(writer.editor.state.doc.childCount).toBe(2);
  expect(writer.editor.state.doc.child(0).type.name).toBe("workSection");
});

it("accepts a text selection spanning two work sections", async () => {
  await writer.load([section("n1", "m1", "Alpha"), section("n2", "m2", "Beta")]);
  writer.editor.commands.setTextSelection({ from: 2, to: writer.editor.state.doc.content.size - 1 });
  expect(writer.editor.state.selection.empty).toBe(false);
  expect(writer.editor.state.selection.$from.index(0)).not.toBe(writer.editor.state.selection.$to.index(0));
});
```

- [ ] **Step 2: Run tests and verify missing extension/editor failures**

Run both new Vitest files with `--pool=vmThreads`.

- [ ] **Step 3: Implement the section node and CompositeWriter**

Render each section as `<section data-node-id data-note-id>` with a non-editable header and editable block content. The header must not become Markdown. `load` decodes every unique Note once, clones decoded JSON for repeated references, and calls one `setContent` transaction with `emitUpdate: false`.

- [ ] **Step 4: Run schema and editor tests**

Expected: PASS, including selection spanning sections.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/work-section-extension.js frontend/src/components/work-section-extension.test.js frontend/src/components/composite-writer.js frontend/src/components/composite-writer.test.js
git commit -m "feat(writer): add continuous multi-note editor"
```

### Task 3: Save changed Notes exactly once

**Files:**
- Create: `frontend/src/services/composite-save-coordinator.js`
- Create: `frontend/src/services/composite-save-coordinator.test.js`
- Modify: `frontend/src/components/composite-writer.js`
- Modify: `frontend/src/components/composite-writer.test.js`

**Interfaces:**
- `CompositeSaveCoordinator({ apiBase, codec, editSessionId })` exposes `load(notes)`, `markDocument(doc)`, `save(doc, saveKind)`, `hasDirtyNotes()`.
- `save` returns `{ saved: string[], conflicts: Map<string, WorkConflictError>, failed: Map<string, Error> }`.

- [ ] **Step 1: Write dirty/dedupe/conflict tests**

```js
it("PUTs only the changed note", async () => {
  coordinator.load([loaded("m1", "r1", "Alpha"), loaded("m2", "r2", "Beta")]);
  const result = await coordinator.save(docWith("m1", "Alpha changed", "m2", "Beta"), "autosave");
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0][0]).toContain("/api/messages/m1");
  expect(JSON.parse(fetch.mock.calls[0][1].body).base_revision_id).toBe("r1");
  expect(result.saved).toEqual(["m1"]);
});

it("saves a duplicated note once and mirrors its content", async () => {
  coordinator.load([loaded("m1", "r1", "Alpha")]);
  await coordinator.save(docWithDuplicate("m1", "Changed"), "checkpoint");
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(contentsFor(doc, "m1")).toEqual(["Changed", "Changed"]);
});
```

- [ ] **Step 2: Run tests and verify missing coordinator failure**

- [ ] **Step 3: Implement canonical per-section hashes and a serial save queue**

Group nodes by `noteId`. If duplicate copies differ, the section touched by the transaction is authoritative and is mirrored into siblings before save. POST no new Notes. PUT `/api/messages/{noteId}` with `{content, base_revision_id, edit_session_id, save_kind}`. Update the loaded revision/hash only from successful responses. Convert HTTP 409 to a conflict map without reverting successful siblings.

- [ ] **Step 4: Run coordinator and Composite suites**

Expected: PASS for unchanged, one-changed, duplicate, 409 and 500 cases.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/services/composite-save-coordinator.js frontend/src/services/composite-save-coordinator.test.js frontend/src/components/composite-writer.js frontend/src/components/composite-writer.test.js
git commit -m "feat(writer): save composite sections independently"
```

### Task 4: Integrate Binder selection, transitions and Focus mode

**Files:**
- Modify: `frontend/src/components/work-binder.js`
- Modify: `frontend/src/components/work-binder.test.js`
- Modify: `frontend/src/main-focus.js`
- Create: `frontend/src/composite-note-transition.test.js`
- Create: `frontend/src/styles/composite-writer.css`
- Modify: `frontend/index.html`
- Modify: `frontend/src/components/app-shell.js`

**Interfaces:**
- Binder invokes `onOpenComposite(nodeId)` for structural containers.
- App keeps exactly one active writer mode: `single` or `composite`.
- `setFocusMode("off" | "paragraph" | "typewriter")` writes presentation state to `.app-container[data-focus-mode]`.

- [ ] **Step 1: Write transition and focus tests**

```js
it("refuses to leave composite mode when a dirty section cannot save", async () => {
  app.compositeWriter.flushAutosave.mockRejectedValue(new Error("save failed"));
  await app.loadNote("other-note");
  expect(app.currentEditingNoteId).not.toBe("other-note");
  expect(app.writerMode).toBe("composite");
});

it("focus mode hides chrome without changing editor JSON", () => {
  const before = app.compositeWriter.editor.getJSON();
  app.setFocusMode("paragraph");
  expect(app.root.dataset.focusMode).toBe("paragraph");
  expect(app.compositeWriter.editor.getJSON()).toEqual(before);
});
```

- [ ] **Step 2: Run tests and verify missing mode integration**

- [ ] **Step 3: Wire lazy Composite mode and presentation-only focus**

Import `composite-writer.js` only on the first container selection. Hide, do not destroy, the single-note FocusWriter while Composite is active. Any transition calls the active writer's `flushAutosave` first. Add Binder and command-palette controls for Focus off/paragraph/typewriter. Paragraph focus uses ProseMirror selection decorations; typewriter mode scrolls the selection centre into the editor viewport.

- [ ] **Step 4: Run full frontend build and suite**

Run `npm run build`, then all Vitest tests with `--pool=vmThreads`. Verify initial JS remains below 700 KiB and Composite ships as a deferred chunk.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/work-binder.js frontend/src/components/work-binder.test.js frontend/src/main-focus.js frontend/src/composite-note-transition.test.js frontend/src/styles/composite-writer.css frontend/index.html frontend/src/components/app-shell.js
git commit -m "feat(writer): integrate composite and focus modes"
```

### Task 5: Document and manually verify Composite writing

**Files:**
- Modify: `frontend/CLAUDE.md`
- Modify: `docs/CLAUDE.md`

- [ ] **Step 1: Document the single-document/per-Note-save boundary**

Record the lazy chunk, `workSection` schema, save coordinator, duplicate-note rule, conflict behaviour and active-writer transition guard.

- [ ] **Step 2: Run a browser smoke against a throwaway Work**

Open a Work with three Notes including one duplicate reference. Select the parent, type across a section boundary, save, reload and verify only changed Notes gained revisions. Force a stale revision in one Note, edit two Notes, and verify the non-conflicting Note saves while the conflict remains visibly dirty.

- [ ] **Step 3: Run final frontend verification and commit**

```bash
git add frontend/CLAUDE.md docs/CLAUDE.md
git commit -m "docs(writer): document composite editing"
```
