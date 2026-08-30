# Knowledge Writer Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add immutable Work composition, a lazy Binder in the Write workspace, and explicit Binder/Canvas interoperability without changing Note ownership.

**Architecture:** A stable `works` row points to an append-only `work_revisions` snapshot whose nodes live in `work_revision_nodes`. The frontend loads a Work client/store and Binder only when the user enters project writing. Canvas and Binder exchange explicit commands over callbacks/events; neither persistence model writes the other implicitly.

**Tech Stack:** PostgreSQL 15, synchronous SQLAlchemy 2, FastAPI/Pydantic 2, pytest on the Pi scratch container; Vite 5, vanilla ES modules, Vitest/jsdom, Tiptap 2.

**Spec:** `docs/superpowers/specs/2026-08-29-knowledge-writer-design.md`

## Global Constraints

- Sessions, Notes and Works remain separate identities.
- A Work node references a Note; it never owns or reparents it.
- Work revisions are full immutable structure snapshots and are appended only when the canonical hash changes.
- Every structural write uses `base_revision_id`; stale writes return HTTP 409.
- Canvas movement never changes Binder order; Binder reorder never changes Canvas geometry.
- Removing a Work node or Canvas card never deletes a Note.
- Frontend base styles are phone-first with only 640px and 1024px `min-width` breakpoints.
- All visible icons use the local monochrome SVG system.
- Work UI stays lazy and the existing initial-JS 700 KiB guard remains green.
- Backend tests run from a synced scratch copy on `scopallab`; never test the Pi production checkout directly.

---

## File map

| File | Responsibility |
|---|---|
| `api/migrations/007_work_compositions.sql` | Idempotent Work schema. |
| `api/models.py` | SQLAlchemy mappings for Work tables. |
| `api/tables.sql` | Fresh-install schema parity. |
| `api/schemas.py` | Work request/response contracts. |
| `api/apps/work_composition.py` | Canonicalisation, validation and append-only mutations. |
| `api/routes/works.py` | `/api/works` HTTP controller. |
| `api/main.py` | Required router registration. |
| `api/tests/test_work_composition.py` | Pure/service invariants. |
| `api/tests/test_works_routes.py` | Postgres route contract and no-op/conflict behaviour. |
| `frontend/src/services/work-client.js` | Wire mapping and HTTP errors. |
| `frontend/src/services/work-store.js` | Current Work state and optimistic mutations. |
| `frontend/src/components/work-binder.js` | Accessible Binder UI and explicit commands. |
| `frontend/src/components/work-inspector.js` | Project metadata mode in the existing right rail. |
| `frontend/src/styles/work-binder.css` | Responsive Binder layout. |
| `frontend/src/components/work-binder.test.js` | Binder runtime behaviour. |
| `frontend/src/services/work-client.test.js` | Request/response mapping. |
| `frontend/src/services/work-store.test.js` | No-op, conflict and event behaviour. |
| `frontend/src/main-focus.js` | Lazy Work-mode bootstrap and Note opening. |
| `frontend/src/components/canvas-view.js` | Explicit show/add callbacks only. |
| `frontend/src/components/canvas-conversation.js` | Optional saved-board `workId` mapping. |
| `api/apps/canvas_membership.py`, `api/routes/canvas.py` | Optional `work_id` in Canvas document. |

### Task 1: Persist immutable Work structure

**Files:**
- Create: `api/migrations/007_work_compositions.sql`
- Modify: `api/models.py`
- Modify: `api/tables.sql`
- Test: `api/tests/test_work_composition.py`

**Interfaces:**
- Produces ORM classes `Work`, `WorkRevision`, `WorkRevisionNode`.
- `Work.current_revision_id` is the only mutable structure pointer.

- [ ] **Step 1: Write the schema-characterisation test**

```python
def test_work_model_uses_stable_identity_and_immutable_revision_tables():
    assert models.Work.__tablename__ == "works"
    assert models.WorkRevision.__tablename__ == "work_revisions"
    assert models.WorkRevisionNode.__tablename__ == "work_revision_nodes"
    assert models.Work.current_revision_id.nullable is False
    assert models.WorkRevisionNode.note_id.nullable is True
```

- [ ] **Step 2: Run it and verify the missing classes fail**

Run on the Pi scratch container: `python -m pytest tests/test_work_composition.py -q`  
Expected: FAIL with `AttributeError: module 'models' has no attribute 'Work'`.

- [ ] **Step 3: Add the idempotent SQL migration and matching ORM mappings**

The migration must create `works`, `work_revisions` and `work_revision_nodes`, the unique/index constraints from the spec, `CHECK` constraints for enumerated values, and a deferred `works.current_revision_id -> work_revisions.id` foreign key so the initial identity/revision cycle can commit atomically. Use `JSON`, not `JSONB`, in SQLAlchemy.

```python
class Work(Base):
    __tablename__ = "works"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    current_revision_id = Column(UUID(as_uuid=True), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    deleted_at = Column(DateTime, nullable=True)

class WorkRevision(Base):
    __tablename__ = "work_revisions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    work_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    parent_revision_id = Column(UUID(as_uuid=True), nullable=True)
    title = Column(Text, nullable=False)
    work_type = Column(String(32), nullable=False)
    status = Column(String(32), nullable=False)
    content_hash = Column(String(64), nullable=False)
    change_kind = Column(String(32), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

class WorkRevisionNode(Base):
    __tablename__ = "work_revision_nodes"
    revision_id = Column(UUID(as_uuid=True), primary_key=True)
    node_id = Column(UUID(as_uuid=True), primary_key=True)
    parent_node_id = Column(UUID(as_uuid=True), nullable=True)
    note_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    position = Column(Integer, nullable=False)
    kind = Column(String(32), nullable=False)
    title_override = Column(Text, nullable=True)
    synopsis = Column(Text, nullable=True)
    node_status = Column(String(32), nullable=False, default="idea")
    target_words = Column(Integer, nullable=True)
    include_in_compile = Column(Boolean, nullable=False, default=True)
    metadata_json = Column("metadata", JSON, nullable=False, default=dict)
```

- [ ] **Step 4: Run the model test and migration twice**

Run: `python -m pytest tests/test_work_composition.py -q` and execute `007_work_compositions.sql` twice against the throwaway test database.  
Expected: PASS; both migration runs exit 0.

- [ ] **Step 5: Commit**

```bash
git add api/migrations/007_work_compositions.sql api/models.py api/tables.sql api/tests/test_work_composition.py
git commit -m "feat(writer): add immutable work schema"
```

### Task 2: Implement canonical Work mutations

**Files:**
- Create: `api/apps/work_composition.py`
- Modify: `api/schemas.py`
- Modify: `api/tests/test_work_composition.py`

**Interfaces:**
- Produces `create_work(db, document)`, `replace_work(db, work_id, base_revision_id, document)`, `get_work(db, work_id)`, `list_works(db, limit, offset)`, `soft_delete_work(db, work_id)`.
- `replace_work` returns `{"work": payload, "changed": bool}` and raises `WorkConflict(current_revision_id)` for a stale base.

- [ ] **Step 1: Add failing tests for validation, canonical no-op and conflict**

```python
def test_canonical_hash_ignores_input_node_order_but_not_sibling_position():
    left = document(nodes=[node("b", 1), node("a", 0)])
    right = document(nodes=[node("a", 0), node("b", 1)])
    assert canonical_hash(left) == canonical_hash(right)
    right.nodes[0].position = 2
    assert canonical_hash(left) != canonical_hash(right)

def test_validate_nodes_rejects_cycle():
    with pytest.raises(InvalidWork, match="cycle"):
        validate_nodes([node("a", 0, parent="b"), node("b", 0, parent="a")])

def test_identical_replace_returns_unchanged(db, saved_work):
    result = replace_work(db, saved_work.id, saved_work.revision_id, saved_work.document)
    assert result["changed"] is False
    assert count_revisions(db, saved_work.id) == 1
```

- [ ] **Step 2: Run the tests and verify they fail on missing service functions**

Run: `python -m pytest tests/test_work_composition.py -q`  
Expected: collection FAIL naming `apps.work_composition`.

- [ ] **Step 3: Define Pydantic contracts and implement the service**

```python
class WorkNodeInput(BaseModel):
    node_id: UUID
    parent_node_id: Optional[UUID] = None
    note_id: Optional[UUID] = None
    position: int = Field(ge=0)
    kind: Literal["section", "chapter", "scene", "sequence", "material", "frontmatter"]
    title_override: Optional[str] = None
    synopsis: Optional[str] = None
    node_status: Literal["idea", "draft", "revision", "done"] = "idea"
    target_words: Optional[int] = Field(default=None, ge=0)
    include_in_compile: bool = True
    metadata: Dict[str, Any] = Field(default_factory=dict)

class WorkDocumentInput(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    work_type: Literal["research", "essay", "book", "film"] = "essay"
    status: Literal["active", "paused", "complete"] = "active"
    nodes: List[WorkNodeInput] = Field(default_factory=list)

class WorkReplaceInput(WorkDocumentInput):
    base_revision_id: UUID
```

Canonical JSON must sort nodes by `node_id`, recursively sort object keys, preserve sibling `position`, normalise CRLF in text, and use SHA-256 UTF-8. `replace_work` must lock the Work row, compare the base pointer, validate every Note ID in one query, compare the hash, append a full revision only on change, then advance the pointer in the same transaction.

- [ ] **Step 4: Run the service suite**

Run: `python -m pytest tests/test_work_composition.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/apps/work_composition.py api/schemas.py api/tests/test_work_composition.py
git commit -m "feat(writer): append validated work revisions"
```

### Task 3: Expose the required Works API

**Files:**
- Create: `api/routes/works.py`
- Create: `api/tests/test_works_routes.py`
- Modify: `api/main.py`
- Modify: `api/routes/messages.py`
- Modify: `api/tests/test_routes_integration.py`
- Modify: `api/tests/test_router_registry.py`

**Interfaces:**
- Produces the first five endpoints plus `GET /api/works/references/note/{note_id}` in spec §4; snapshot/compile endpoints belong to the third plan.
- Message DELETE returns 409 with Work references unless `force=true`; forced deletion leaves the Work node as a dangling reference.

- [ ] **Step 1: Write route tests**

```python
def test_create_get_replace_noop_and_conflict(client, note):
    created = client.post("/api/works", json={"title": "Essay", "work_type": "essay", "nodes": []})
    assert created.status_code == 201
    work = created.json()
    node = {"node_id": str(uuid.uuid4()), "note_id": str(note.id), "parent_node_id": None,
            "position": 0, "kind": "section", "node_status": "draft",
            "include_in_compile": True, "metadata": {}}
    changed = client.put(f"/api/works/{work['work_id']}", json={
        "title": "Essay", "work_type": "essay", "status": "active",
        "base_revision_id": work["revision_id"], "nodes": [node]})
    assert changed.status_code == 200 and changed.json()["changed"] is True
    noop = client.put(f"/api/works/{work['work_id']}", json={**changed.json()["work"],
        "base_revision_id": changed.json()["work"]["revision_id"]})
    assert noop.json()["changed"] is False
    stale = client.put(f"/api/works/{work['work_id']}", json={
        "title": "Stale", "work_type": "essay", "status": "active",
        "base_revision_id": work["revision_id"], "nodes": [node]})
    assert stale.status_code == 409

def test_referenced_note_delete_requires_explicit_force(client, work_with_note):
    blocked = client.delete(f"/api/messages/{work_with_note.note_id}")
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "note_referenced_by_work"
    deleted = client.delete(f"/api/messages/{work_with_note.note_id}?force=true")
    assert deleted.status_code == 200
    work = client.get(f"/api/works/{work_with_note.work_id}").json()
    assert work["nodes"][0]["note_missing"] is True
```

- [ ] **Step 2: Run route and registry tests; verify 404/import failures**

Run: `python -m pytest tests/test_works_routes.py tests/test_router_registry.py -q`.

- [ ] **Step 3: Implement `APIRouter(prefix="/api/works")` and register it as required**

Map `InvalidWork` to 400, malformed UUID to 400, missing/deleted Work to 404, and `WorkConflict` to 409 with `{detail, current_revision_id}`. Return 201 on create. DELETE returns `{success: true, work_id}` and never queries/deletes Message rows. Add `current_work_references(db, note_id)` to the service. The message DELETE route uses it to return 409 unless `force=true`; Work reads annotate absent Notes as `note_missing`. Validation permits missing IDs already present in the base revision but rejects newly introduced missing IDs.

- [ ] **Step 4: Run backend writer tests**

Run: `python -m pytest tests/test_work_composition.py tests/test_works_routes.py tests/test_router_registry.py -q`  
Expected: PASS with no skips in the two writer files.

- [ ] **Step 5: Commit**

```bash
git add api/routes/works.py api/routes/messages.py api/main.py api/tests/test_works_routes.py api/tests/test_routes_integration.py api/tests/test_router_registry.py
git commit -m "feat(writer): expose works API"
```

### Task 4: Add the frontend Work client and store

**Files:**
- Create: `frontend/src/services/work-client.js`
- Create: `frontend/src/services/work-client.test.js`
- Create: `frontend/src/services/work-store.js`
- Create: `frontend/src/services/work-store.test.js`

**Interfaces:**
- `createWork(apiBase, document)`, `listWorks(apiBase)`, `loadWork(apiBase, id)`, `replaceWork(apiBase, work)`, `deleteWork(apiBase, id)`.
- `WorkStore` exposes `open`, `create`, `mutate`, `removeNode`, `insertNote`, `subscribe`; `mutate` serialises writes and updates its base revision from the response.

- [ ] **Step 1: Write failing client/store tests**

```js
it("sends the current revision as the optimistic base", async () => {
  fetch.mockResolvedValue(ok({ changed: true, work: { work_id: "w", revision_id: "r2", nodes: [] } }));
  await replaceWork("", { workId: "w", revisionId: "r1", title: "Essay", workType: "essay", status: "active", nodes: [] });
  expect(JSON.parse(fetch.mock.calls[0][1].body).base_revision_id).toBe("r1");
});

it("does not notify a structural change for an API no-op", async () => {
  const store = new WorkStore({ client: fakeClient({ changed: false }) });
  const seen = []; store.subscribe((event) => seen.push(event.type));
  await store.mutate((draft) => draft);
  expect(seen).not.toContain("work-changed");
});
```

- [ ] **Step 2: Run tests and verify missing modules fail**

Run: `npx vitest run src/services/work-client.test.js src/services/work-store.test.js --pool=vmThreads`.

- [ ] **Step 3: Implement wire mapping and queued optimistic mutations**

Use camelCase inside the frontend and snake_case only at `work-client.js`. A 409 throws `WorkConflictError` carrying `currentRevisionId`; all other non-2xx responses throw `WorkRequestError(status, detail)`. Clone drafts with `structuredClone`, never mutate subscriber-visible state in place.

- [ ] **Step 4: Run the service tests**

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/services/work-client.js frontend/src/services/work-client.test.js frontend/src/services/work-store.js frontend/src/services/work-store.test.js
git commit -m "feat(writer): add work client and state"
```

### Task 5: Mount a lazy, accessible Binder

**Files:**
- Create: `frontend/src/components/work-binder.js`
- Create: `frontend/src/components/work-binder.test.js`
- Create: `frontend/src/styles/work-binder.css`
- Modify: `frontend/index.html`
- Modify: `frontend/src/main-focus.js`
- Modify: `frontend/src/components/app-shell.js`
- Modify: `frontend/src/styles/doc-truth.test.js`

**Interfaces:**
- `WorkBinder({ store, onOpenNote, onShowOnCanvas, onClose })` with `mount(host)`, `show()`, `hide()`, `selectNode(nodeId)`.
- Main imports Binder through `import("./components/work-binder.js")` only after the user chooses a Work command.

- [ ] **Step 1: Write Binder behaviour tests**

```js
it("removing a node updates only the work store", async () => {
  const store = fakeStore(workWithOneNote());
  const binder = new WorkBinder({ store, onOpenNote: vi.fn(), onShowOnCanvas: vi.fn() });
  binder.mount(document.body); await click('[data-action="remove-node"]');
  expect(store.removeNode).toHaveBeenCalledWith("node-1");
  expect(fetch).not.toHaveBeenCalledWith(expect.stringContaining("/api/messages/"), expect.anything());
});

it("offers keyboard movement beside drag movement", () => {
  expect(document.querySelector('[data-action="move-up"]')).toBeTruthy();
  expect(document.querySelector('[data-action="indent"]')).toBeTruthy();
});
```

- [ ] **Step 2: Run tests and verify the component is absent**

Run: `npx vitest run src/components/work-binder.test.js --pool=vmThreads`.

- [ ] **Step 3: Implement Binder and lazy bootstrap**

Prepend `<aside class="work-binder">` inside `#ws-editor`; do not create a workspace registry entry or a second right panel. Render a semantic tree with `role="tree"`, `role="treeitem"`, `aria-level`, `aria-expanded` and monochrome icons from `assets/icons.js`. One pointer drop calls one `store.mutate`. Keyboard move/indent/outdent use the same pure tree operation.

Add `work-binder.css` as a linked stylesheet; it may be small CSS on the boot path, while its JS remains deferred. Phone shows a sheet; tablet uses a drawer; desktop uses a 280px collapsible rail. FocusWriter remains usable with no Work selected.

- [ ] **Step 4: Run Binder, guard and full frontend verification**

Run: `npm run build` then `node --no-experimental-webstorage node_modules/vitest/vitest.mjs run --pool=vmThreads`.  
Expected: 597 existing tests plus new tests pass; initial JS stays under 700 KiB.

- [ ] **Step 5: Commit**

```bash
git add frontend/index.html frontend/src/main-focus.js frontend/src/components/app-shell.js frontend/src/components/work-binder.js frontend/src/components/work-binder.test.js frontend/src/styles/work-binder.css frontend/src/styles/doc-truth.test.js
git commit -m "feat(writer): add lazy project binder"
```

### Task 6: Add a Work Inspector mode to the existing right rail

**Files:**
- Create: `frontend/src/components/work-inspector.js`
- Create: `frontend/src/components/work-inspector.test.js`
- Modify: `frontend/src/components/context-panel.js`
- Modify: `frontend/src/components/context-panel.test.js`
- Modify: `frontend/src/main-focus.js`
- Modify: `frontend/src/styles/context-panel.css`
- Modify: `frontend/src/note-open-save.test.js`

**Interfaces:**
- `WorkInspector({ store })` exposes `mount(container)`, `showNode(nodeId)`, `showWork()`, `hide()`.
- Main owns `setRightInstrument("context" | "work-node" | "work-overview")`; only one instrument is visible in `#context-panel-container`.

- [ ] **Step 1: Write failing exclusivity and metadata tests**

```js
it("shows Work metadata without rendering Knowledge context underneath", () => {
  inspector.showNode("node-1");
  expect(container.querySelector('.work-inspector:not([hidden])')).toBeTruthy();
  expect(container.querySelector('.context-panel')).toHaveAttribute('hidden');
});

it("saves synopsis and status through one Work mutation", async () => {
  inspector.showNode("node-1");
  input('[name="synopsis"]', "Core argument");
  change('[name="node-status"]', "revision");
  await click('[data-action="save-node-metadata"]');
  expect(store.mutate).toHaveBeenCalledTimes(1);
});

it("warns with Work names before forcing deletion of a referenced note", async () => {
  fetch.mockResolvedValueOnce(conflict({ code: "note_referenced_by_work", references: [{ work_title: "Essay" }] }));
  fetch.mockResolvedValueOnce(ok({ deleted: "note-1" }));
  confirmAction.mockResolvedValue(true);
  await app.deleteCurrentNote();
  expect(confirmAction).toHaveBeenCalledWith(expect.objectContaining({ message: expect.stringContaining("Essay") }));
  expect(fetch.mock.calls[1][0]).toContain("force=true");
});
```

- [ ] **Step 2: Run Inspector and Context tests; verify missing component failure**

Run: `npx vitest run src/components/work-inspector.test.js src/components/context-panel.test.js --pool=vmThreads`.

- [ ] **Step 3: Implement explicit instrument switching**

Mount both instruments into the existing right-panel container and toggle `hidden`; do not add a second `PANELS` registry entry or permit simultaneous rails. Render and edit `titleOverride`, `synopsis`, `nodeStatus`, `kind`, `targetWords`, and `includeInCompile`. Selection of a Work node chooses Work Inspector; selection of an unbound Note chooses Knowledge Context. Provide visible tabs to switch deliberately when a Work Note has both. Extend `deleteCurrentNote` so a `note_referenced_by_work` 409 opens a second confirmation naming the Works and retries only with `?force=true`; cancellation leaves both Note and Work untouched.

- [ ] **Step 4: Run focused and full frontend tests**

Expected: one visible right instrument at every breakpoint; full suite PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/work-inspector.js frontend/src/components/work-inspector.test.js frontend/src/components/context-panel.js frontend/src/components/context-panel.test.js frontend/src/main-focus.js frontend/src/styles/context-panel.css frontend/src/note-open-save.test.js
git commit -m "feat(writer): add work inspector mode"
```

### Task 7: Connect Binder and Canvas explicitly

**Files:**
- Modify: `api/apps/canvas_membership.py`
- Modify: `api/routes/canvas.py`
- Modify: `api/tests/test_canvas_membership.py`
- Modify: `api/tests/test_canvas_routes.py`
- Modify: `frontend/src/components/canvas-conversation.js`
- Modify: `frontend/src/components/canvas-conversation.test.js`
- Modify: `frontend/src/components/canvas-view.js`
- Modify: `frontend/src/components/canvas-view.test.js`
- Modify: `frontend/src/main-focus.js`
- Modify: `frontend/src/components/work-binder.test.js`

**Interfaces:**
- Canvas wire gains optional `work_id`/frontend `workId` at the board level only.
- CanvasView constructor gains `onAddNoteToWork(noteId)` and public `showNote(noteId)`; neither mutates Work itself.

- [ ] **Step 1: Add failing independence tests**

```python
def test_canvas_move_preserves_optional_work_id(client, saved_canvas):
    body = saved_canvas(work_id=WORK_ID)
    moved = client.put(f"/api/canvas/{body['canvas_id']}", json={**body, "camera": {"x": 4, "y": 5, "k": 1}})
    assert moved.json()["work_id"] == WORK_ID
```

```js
it("moving a canvas card never calls the work endpoint", async () => {
  const view = mountedCanvas({ onAddNoteToWork: vi.fn() });
  await dragCard(view, "note-1", 80, 40);
  expect(fetch.mock.calls.some(([url]) => String(url).includes("/api/works"))).toBe(false);
});
```

- [ ] **Step 2: Run the focused backend/frontend tests and verify failure**

Run the Canvas pytest files on the Pi scratch container and the two Vitest files locally.

- [ ] **Step 3: Extend the Canvas document and explicit UI commands**

`build_doc(..., work_id=None)` validates UUID strings and stores `work_id` beside `membership`. `read_doc` returns it or `None`; create/update/list/get responses map it. Existing documents without it remain valid at document version 1.

Binder “Auf Canvas zeigen” switches to Canvas and calls `showNote`; Canvas card action “Zum Werk hinzufügen” calls the injected callback, which delegates to `WorkStore.insertNote`. Do not dispatch an add event from pointer movement or card hydration.

- [ ] **Step 4: Run complete Canvas and writer foundation verification**

Backend: `python -m pytest tests/test_work_composition.py tests/test_works_routes.py tests/test_canvas_membership.py tests/test_canvas_routes.py tests/test_router_registry.py -q`.  
Frontend: build, then all Vitest tests with `--pool=vmThreads`.

- [ ] **Step 5: Commit**

```bash
git add api/apps/canvas_membership.py api/routes/canvas.py api/tests/test_canvas_membership.py api/tests/test_canvas_routes.py frontend/src/components/canvas-conversation.js frontend/src/components/canvas-conversation.test.js frontend/src/components/canvas-view.js frontend/src/components/canvas-view.test.js frontend/src/main-focus.js frontend/src/components/work-binder.test.js
git commit -m "feat(writer): link works and canvas explicitly"
```

### Task 8: Final foundation verification and documentation

**Files:**
- Modify: `api/CLAUDE.md`
- Modify: `api/routes/CLAUDE.md`
- Modify: `frontend/CLAUDE.md`
- Modify: `docs/CLAUDE.md`

- [ ] **Step 1: Update the guarded inventories and contracts**

Document Works as versioned Note-reference compositions, the required route, Binder as Write-workspace navigation, the optional Canvas `work_id`, and the exact verification commands. Do not describe Composite or Compile as implemented.

- [ ] **Step 2: Run migration dry-run against a throwaway database**

Apply migrations 001–007, run 007 again, create/replace/delete a Work through HTTP, and verify `messages` and `message_revisions` row counts are unchanged by node removal and Work deletion.

- [ ] **Step 3: Run the full gates**

Backend scratch container: `python -m pytest tests/ -q`.  
Frontend: `npm run build` then the full Vitest command from Task 5.  
Expected: zero failures and no Writer/Canvas integration skips.

- [ ] **Step 4: Commit**

```bash
git add api/CLAUDE.md api/routes/CLAUDE.md frontend/CLAUDE.md docs/CLAUDE.md
git commit -m "docs(writer): document work composition foundation"
```
