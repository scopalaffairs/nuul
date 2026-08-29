# Writer Snapshots and Markdown Compile Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Freeze reproducible Work editions and compile them into validated semantic Markdown.

**Architecture:** A snapshot references one immutable Work structure revision and maps every content node to an exact immutable Note revision. Compile creates a snapshot first, builds a semantic tree from only frozen rows, validates it, and renders Markdown without reading mutable `messages.content`.

**Tech Stack:** PostgreSQL 15, SQLAlchemy 2 sync engine, FastAPI/Pydantic 2, pytest; vanilla JS/Vitest for checkpoint and compile UI.

**Spec:** `docs/superpowers/specs/2026-08-29-knowledge-writer-design.md`

## Global Constraints

- Snapshots are append-only and never updated.
- Snapshot creation and all Note-revision bindings commit atomically.
- Compile reads `message_revisions.content`, never mutable `messages.content`.
- Every compile creates a snapshot before validation/rendering.
- Warnings do not block output; fatal structural or missing-revision errors do.
- `material` and `include_in_compile=false` nodes do not enter output.
- Repeated Note references are preserved and reported as warnings.
- DOCX, PDF and ePub are outside this plan.

---

### Task 1: Persist frozen Work snapshots

**Files:**
- Create: `api/migrations/008_work_snapshots.sql`
- Modify: `api/models.py`
- Modify: `api/tables.sql`
- Create: `api/tests/test_work_snapshots.py`

**Interfaces:**
- Produces `WorkSnapshot` and `WorkSnapshotNote` mappings.

- [ ] **Step 1: Write failing model/schema tests**

```python
def test_snapshot_maps_node_to_exact_note_revision():
    assert models.WorkSnapshot.__tablename__ == "work_snapshots"
    assert models.WorkSnapshotNote.__tablename__ == "work_snapshot_notes"
    assert {c.name for c in models.WorkSnapshotNote.__table__.primary_key} == {"snapshot_id", "node_id"}
```

- [ ] **Step 2: Run and verify missing-class failure**

Run on Pi scratch: `python -m pytest tests/test_work_snapshots.py -q`.

- [ ] **Step 3: Add idempotent migration and ORM classes**

```python
class WorkSnapshot(Base):
    __tablename__ = "work_snapshots"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    work_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    structure_revision_id = Column(UUID(as_uuid=True), nullable=False)
    title = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

class WorkSnapshotNote(Base):
    __tablename__ = "work_snapshot_notes"
    snapshot_id = Column(UUID(as_uuid=True), primary_key=True)
    node_id = Column(UUID(as_uuid=True), primary_key=True)
    note_id = Column(UUID(as_uuid=True), nullable=False)
    note_revision_id = Column(UUID(as_uuid=True), nullable=False)
```

Add indexes for `work_snapshots(work_id, created_at DESC)` and `work_snapshot_notes(note_revision_id)`, plus RESTRICT/CASCADE constraints matching immutable ownership.

- [ ] **Step 4: Apply migration twice and run the test**

Expected: both applications exit 0; test PASS.

- [ ] **Step 5: Commit**

```bash
git add api/migrations/008_work_snapshots.sql api/models.py api/tables.sql api/tests/test_work_snapshots.py
git commit -m "feat(writer): add immutable work snapshots"
```

### Task 2: Create and retrieve reproducible snapshots

**Files:**
- Modify: `api/apps/work_composition.py`
- Modify: `api/schemas.py`
- Modify: `api/routes/works.py`
- Modify: `api/tests/test_work_snapshots.py`
- Modify: `api/tests/test_works_routes.py`

**Interfaces:**
- `create_snapshot(db, work_id, title=None) -> dict`.
- `list_snapshots(db, work_id) -> list[dict]`.
- `get_snapshot(db, work_id, snapshot_id) -> dict`.

- [ ] **Step 1: Add failing atomicity and immutability tests**

```python
def test_snapshot_keeps_old_note_revision_after_note_changes(db, work_with_note):
    snap = create_snapshot(db, work_with_note.id, "Submitted")
    frozen = snap["nodes"][0]["note_revision_id"]
    append_note_revision(db, work_with_note.note_id, "new content")
    again = get_snapshot(db, work_with_note.id, snap["snapshot_id"])
    assert again["nodes"][0]["note_revision_id"] == frozen
    assert again["nodes"][0]["content"] == "old content"

def test_snapshot_rolls_back_when_one_note_revision_is_missing(db, broken_work):
    with pytest.raises(InvalidSnapshot, match="revision"):
        create_snapshot(db, broken_work.id)
    assert db.query(WorkSnapshot).count() == 0
```

- [ ] **Step 2: Run tests and verify missing functions/endpoints**

- [ ] **Step 3: Implement one-transaction snapshot binding**

Lock the Work row, read its current structure revision, query all referenced Messages and their `current_revision_id` in one query, require one result for every content node, insert the snapshot and mappings, commit once. Retrieval joins mappings to `message_revisions` and verifies the revision belongs to the mapped Note.

Add POST/GET routes from spec §4. POST returns 201. A snapshot ID belonging to another Work returns 404.

- [ ] **Step 4: Run snapshot and route tests**

Run: `python -m pytest tests/test_work_snapshots.py tests/test_works_routes.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/apps/work_composition.py api/schemas.py api/routes/works.py api/tests/test_work_snapshots.py api/tests/test_works_routes.py
git commit -m "feat(writer): freeze reproducible work editions"
```

### Task 3: Build the semantic compile tree and validator

**Files:**
- Create: `api/apps/work_compile.py`
- Create: `api/tests/test_work_compile.py`

**Interfaces:**
- `build_compile_tree(snapshot: dict) -> list[CompileNode]`.
- `validate_compile_tree(nodes) -> CompileValidation` with `warnings` and `errors` arrays.
- Error/warning shape: `{"code": str, "node_id": str | None, "message": str}`.

- [ ] **Step 1: Write exact validation tests**

```python
def test_material_and_excluded_nodes_are_not_in_compile_tree(snapshot):
    tree = build_compile_tree(snapshot)
    assert [n.title for n in flatten(tree)] == ["Introduction", "Argument"]

def test_duplicate_note_is_warning_not_error(snapshot_with_duplicate):
    result = validate_compile_tree(build_compile_tree(snapshot_with_duplicate))
    assert [w["code"] for w in result.warnings] == ["duplicate_note_reference"]
    assert result.errors == []

def test_missing_frozen_revision_is_fatal(broken_snapshot):
    result = validate_compile_tree(build_compile_tree(broken_snapshot))
    assert result.errors[0]["code"] == "missing_note_revision"
```

- [ ] **Step 2: Run and verify the compile module is missing**

- [ ] **Step 3: Implement deterministic tree construction and validation**

Sort siblings by `(position, node_id)`, preserve container nesting, and include content only from frozen revisions. Emit warning codes `empty_section`, `duplicate_heading`, `unresolved_note_link`, `missing_required_source`, `duplicate_note_reference`. Emit fatal codes `invalid_structure` and `missing_note_revision`. Source requirements apply only when node metadata has `sources_required: true`.

- [ ] **Step 4: Run compile tests**

Expected: PASS with deterministic warning order by outline order then code.

- [ ] **Step 5: Commit**

```bash
git add api/apps/work_compile.py api/tests/test_work_compile.py
git commit -m "feat(writer): validate frozen work editions"
```

### Task 4: Render and expose semantic Markdown compile

**Files:**
- Modify: `api/apps/work_compile.py`
- Modify: `api/routes/works.py`
- Modify: `api/schemas.py`
- Modify: `api/tests/test_work_compile.py`
- Modify: `api/tests/test_works_routes.py`

**Interfaces:**
- `render_markdown(nodes) -> str`.
- `POST /api/works/{work_id}/compile/markdown` returns `{snapshot_id, content, warnings}` or HTTP 422 `{detail, errors, snapshot_id}`.

- [ ] **Step 1: Add exact rendering and route tests**

```python
def test_markdown_uses_outline_depth_and_frozen_content(tree):
    assert render_markdown(tree) == (
        "# Part One\n\n## Introduction\n\nFrozen intro.\n\n"
        "## Argument\n\nFrozen argument.\n"
    )

def test_compile_creates_snapshot_before_returning_warnings(client, work_id):
    response = client.post(f"/api/works/{work_id}/compile/markdown")
    assert response.status_code == 200
    assert response.json()["snapshot_id"]
    assert isinstance(response.json()["warnings"], list)
```

- [ ] **Step 2: Run tests and verify route/render failures**

- [ ] **Step 3: Implement rendering and the compile transaction boundary**

Create the snapshot first, then build/validate/render exclusively from it. Container titles become headings by included tree depth, capped at Markdown H6. A content Note whose first heading equals its effective section title has that first heading removed to prevent duplication. Finish output with exactly one newline.

- [ ] **Step 4: Run compile and Works route suites**

Expected: PASS for output, warnings and HTTP 422 fatal errors.

- [ ] **Step 5: Commit**

```bash
git add api/apps/work_compile.py api/routes/works.py api/schemas.py api/tests/test_work_compile.py api/tests/test_works_routes.py
git commit -m "feat(writer): compile frozen works to markdown"
```

### Task 5: Add checkpoint and compile UI

**Files:**
- Modify: `frontend/src/services/work-client.js`
- Modify: `frontend/src/services/work-client.test.js`
- Create: `frontend/src/components/work-overview.js`
- Create: `frontend/src/components/work-overview.test.js`
- Modify: `frontend/src/components/work-binder.js`
- Modify: `frontend/src/main-focus.js`
- Modify: `frontend/src/styles/work-binder.css`

**Interfaces:**
- Client adds `createWorkSnapshot`, `listWorkSnapshots`, `compileWorkMarkdown`.
- `WorkOverview({ store, client, onDownload })` exposes `show(workId)`, `hide()`.

- [ ] **Step 1: Write client and UI tests**

```js
it("flushes the active writer before checkpointing", async () => {
  await overview.createCheckpoint("Submitted");
  expect(activeWriter.flushAutosave).toHaveBeenCalledBefore(client.createWorkSnapshot);
});

it("shows warnings and still downloads successful markdown", async () => {
  client.compileWorkMarkdown.mockResolvedValue({ snapshotId: "s1", content: "# Essay\n", warnings: [{ code: "empty_section", message: "Empty" }] });
  await overview.compileMarkdown();
  expect(screen.textContent).toContain("Empty");
  expect(onDownload).toHaveBeenCalledWith("Essay.md", "# Essay\n", "text/markdown");
});
```

- [ ] **Step 2: Run and verify missing UI/client methods**

- [ ] **Step 3: Implement Work Overview and safe download**

Flush the active single/composite writer before both actions. Show snapshot title/time and revision count. Use a Blob/Object URL for Markdown, revoke it after click, and sanitise the filename to `[A-Za-z0-9._ -]`. Render warnings as text, never `innerHTML`.

- [ ] **Step 4: Run focused and full frontend verification**

Run new tests, then build and the complete Vitest suite with `--pool=vmThreads`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/services/work-client.js frontend/src/services/work-client.test.js frontend/src/components/work-overview.js frontend/src/components/work-overview.test.js frontend/src/components/work-binder.js frontend/src/main-focus.js frontend/src/styles/work-binder.css
git commit -m "feat(writer): checkpoint and compile works"
```

### Task 6: Reproducibility verification and documentation

**Files:**
- Modify: `api/CLAUDE.md`
- Modify: `api/routes/CLAUDE.md`
- Modify: `frontend/CLAUDE.md`
- Modify: `docs/CLAUDE.md`

- [ ] **Step 1: Add a database-level reproducibility test**

Create a Work snapshot, edit and restore its Note twice, reorder the live Work, then compile the original snapshot through `render_markdown(build_compile_tree(get_snapshot(...)))`. Assert byte-for-byte equality with the content captured before the edits.

- [ ] **Step 2: Apply migration 008 twice to a throwaway database and run all backend tests**

Expected: idempotent migration; full pytest suite green.

- [ ] **Step 3: Run full frontend verification and a browser smoke**

Checkpoint, change a Note, compile the live Work, download Markdown, and verify the checkpoint preview still displays the old Note revision while the new compile contains the new revision.

- [ ] **Step 4: Document the snapshot and compile contracts and commit**

```bash
git add api/CLAUDE.md api/routes/CLAUDE.md frontend/CLAUDE.md docs/CLAUDE.md api/tests/test_work_snapshots.py
git commit -m "docs(writer): document reproducible compile"
```
