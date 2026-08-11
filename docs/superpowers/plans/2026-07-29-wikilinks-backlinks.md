# Wikilinks & Backlinks Implementation Plan

> **STATUS: **COMPLETE (2026-07, merged `53050a6`)**, plus three regression fixes (`ccd83d8`…`6bbb329`).**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the user create an intentional, permanent link between two notes while writing (`[[` autocomplete → existing `insertBacklink`), make those links queryable as real backlinks, and give the already-built-but-unused suggestion engine a first frontend consumer.

**Architecture:** Everything routes through the existing `kb_edge` table via a new `origin` discriminator column (`'auto' | 'suggested' | 'manual'`). No new schema, no new Tiptap node type — the editor already has a working `insertBacklink(title, id)` method (a `Link` mark with `href="#note/{id}"`) and click-to-navigate; this plan adds a `[[` trigger to reach it, and a save-time step that turns the resulting `#note/{id}` text into a real, queryable `kb_edge` row.

**Tech Stack:** FastAPI + SQLAlchemy (sync engine) + Postgres/pgvector on the backend; Vite + vanilla JS + Tiptap (with `tiptap-markdown`) on the frontend. No new dependencies.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-29-wikilinks-backlinks-design.md` (as amended — the atomic-chip-node approach in the first version was superseded; the amendment is canonical).
- No Clean-Architecture layering. `routes/` call `apps/` service functions directly (`api/CLAUDE.md`).
- Backend tests run inside the Docker stack: `docker compose exec api python -m pytest tests/<file> -v`. Never assume a local Python venv.
- The frontend has no component-test harness for the Tiptap editor (vitest exists but covers nothing editor-related). Frontend verification is manual, via the `claude-in-chrome` browser automation tools against the running dev stack (frontend `http://localhost:5173`, backend `http://localhost:8000` — both from `docker compose up -d`).
- `api/migrations/*.sql` are plain numbered SQL files, not Alembic-managed for `kb_edge` (Alembic only tracks the media vertical). Apply new migrations manually: `docker compose exec -T postgres psql -U agent -d agentic < api/migrations/<file>`.
- Keep all code comments, commit messages, and docs in English (the product/user conversation is German; repo artifacts are English per established convention).
- Do not touch `.claude/settings.local.json` — unrelated, pre-existing local diff.
- Follow existing patterns exactly rather than introducing shared helpers unilaterally — e.g. `context-panel.js` and `main-focus.js` both repeat `const API_BASE = window.location.hostname === "localhost" ? "http://localhost:8000" : "";` per method; keep doing that rather than factoring it out.
- Never create a new CSS file. Every touched frontend file already injects its own styles via JS (`_injectStyles()` in `graph-view.js`, `_injectContextStyles()` in `context-panel.js`) or reuses already-linked classes (`.context-item`, `.item-action-btn`, `.context-section`, `.section-title`). New CSS goes into one of these existing injection points.

---

### Task 1: `kb_edge.origin` column — migration + model

**Files:**
- Create: `api/migrations/005_kb_edge_origin.sql`
- Modify: `api/models.py` (`KBEdge` class, currently lines 104-134)

**Interfaces:**
- Produces: `KBEdge.origin` (str, one of `'auto' | 'suggested' | 'manual'`, default `'auto'`) — every later task reads/writes this column.

- [ ] **Step 1: Write the migration file**

```sql
-- api/migrations/005_kb_edge_origin.sql
-- kb_edge.origin: discriminates who created an edge —
--   'auto'      kb_edge_builder.py (Layer 1 semantic/tag/conversation similarity)
--   'suggested' kb_suggestion_service.py, unconfirmed LLM suggestion
--   'manual'    a wikilink the user typed, or a confirmed suggestion
-- Existing rows backfill from suggestion_metadata; everything else is 'auto'.

ALTER TABLE kb_edge ADD COLUMN IF NOT EXISTS origin VARCHAR(20) NOT NULL DEFAULT 'auto';

UPDATE kb_edge
SET origin = 'suggested'
WHERE suggestion_metadata->>'llm' = 'suggested'
  AND origin = 'auto';

-- Backlinks are queried as (target_id, origin='manual') — index that access path.
CREATE INDEX IF NOT EXISTS idx_kb_edge_target_origin ON kb_edge(target_id, origin);
```

- [ ] **Step 2: Apply it to the running dev database**

Run: `docker compose exec -T postgres psql -U agent -d agentic < api/migrations/005_kb_edge_origin.sql`
Expected: `ALTER TABLE`, `UPDATE 0` (or more, if any suggested edges already exist), `CREATE INDEX` — no errors.

- [ ] **Step 3: Verify the backfill**

Run: `docker compose exec -T postgres psql -U agent -d agentic -c "SELECT origin, COUNT(*) FROM kb_edge GROUP BY origin;"`
Expected: rows only for `auto` and possibly `suggested` (never `manual` yet — nothing creates those until Task 3/Task 5).

- [ ] **Step 4: Add the column to the ORM model**

In `api/models.py`, inside `class KBEdge(Base):` (find the `suggestion_metadata = Column(JSON, default={})` line), add directly below it:

```python
    # Discriminates who created this edge: 'auto' | 'suggested' | 'manual'.
    # Guards in kb_edge_builder.py and kb_suggestion_service.py prevent
    # 'manual' edges from being downgraded when auto/suggestion pipelines
    # recompute the same (source_id, target_id) pair.
    origin = Column(String(20), nullable=False, default="auto")
```

- [ ] **Step 5: Verify the model matches the live schema**

Run: `docker compose exec api python -c "from models import KBEdge; print(KBEdge.__table__.columns.keys())"`
Expected: `origin` appears in the printed column list.

- [ ] **Step 6: Commit**

```bash
git add api/migrations/005_kb_edge_origin.sql api/models.py
git commit -m "feat(api): add kb_edge.origin column (auto/suggested/manual)"
```

---

### Task 2: Guard the auto-builder against downgrading manual edges

**Files:**
- Modify: `api/apps/kb_edge_builder.py:230-260` (inside `_compute_edges_for_message`)
- Test: `api/tests/test_kb_manual_links.py` (new file — created here, extended by later tasks)

**Interfaces:**
- Consumes: `KBEdge.origin` (Task 1).
- Produces: no new public interface — this is a behavior guard on existing upsert logic that Task 3's `sync_manual_links` and Task 5's endpoints depend on staying correct.

- [ ] **Step 1: Write the failing test**

Create `api/tests/test_kb_manual_links.py`:

```python
"""
Integration tests for manual (wikilink) kb_edge links.

Hits the real database, same pattern as test_routes_integration.py.
Run with: docker compose exec api python -m pytest tests/test_kb_manual_links.py -v
"""

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def test_session_id():
    from datetime import datetime
    return f"test_wikilinks_{datetime.utcnow().timestamp()}"


def _create_message(client, session_id, content):
    response = client.post(
        "/api/messages",
        json={"session_id": session_id, "content": content, "role": "user"},
        params={"auto_embed": "false"},
    )
    assert response.status_code == 200
    return uuid.UUID(response.json()["message_id"])


class TestAutoBuilderGuard:
    """The auto edge-builder must never downgrade a manual edge."""

    def test_auto_builder_does_not_downgrade_manual_edge(self, client, test_session_id):
        from models import SessionLocal, KBEdge, Message
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_guard"
        created_ids = []
        try:
            source_id = _create_message(client, session_id, "Guard test source")
            created_ids.append(source_id)
            target_id = _create_message(client, session_id, "Guard test target")
            created_ids.append(target_id)

            db = SessionLocal()
            try:
                # Identical embeddings -> pgvector cosine similarity 1.0, comfortably
                # above the 0.4 min_weight threshold, with no OpenAI call needed.
                fixed_vector = [0.1] * 1536
                db.query(Message).filter(Message.id.in_([source_id, target_id])).update(
                    {"embedding": fixed_vector}, synchronize_session=False
                )
                db.add(KBEdge(
                    source_id=source_id, target_id=target_id,
                    origin="manual", weight=1.0,
                    semantic_weight=0, shared_tag_weight=0, conversation_weight=0,
                ))
                db.commit()

                source_msg = db.query(Message).filter(Message.id == source_id).first()
                builder = KBEdgeBuilder()
                asyncio.run(builder._compute_edges_for_message(db, source_msg))

                edge = db.query(KBEdge).filter(
                    KBEdge.source_id == source_id, KBEdge.target_id == target_id
                ).first()
                assert edge.origin == "manual"
                assert edge.weight == 1.0
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == source_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")
```

- [ ] **Step 2: Run it to verify it fails**

Run: `docker compose exec api python -m pytest tests/test_kb_manual_links.py -v`
Expected: `test_auto_builder_does_not_downgrade_manual_edge` FAILS at `assert edge.weight == 1.0`. Without the guard, the `ON CONFLICT DO UPDATE` unconditionally overwrites `weight` with the freshly recomputed blended weight (0.7×semantic + 0.2×shared_tag + 0.1×same_conversation) whenever the pair is recomputed — some value less than `1.0` — even though the UPDATE's column list never touches `origin` itself, so `edge.origin` alone would still read `"manual"`.

- [ ] **Step 3: Add the guard**

In `api/apps/kb_edge_builder.py`, inside `_compute_edges_for_message`, find:

```python
            # On conflict (duplicate source_id, target_id), update instead
            stmt = stmt.on_conflict_do_update(
                index_elements=['source_id', 'target_id'],
                set_={
                    'weight': blended_weight,
                    'semantic_weight': semantic_weight,
                    'shared_tag_weight': shared_tag_weight,
                    'conversation_weight': conversation_weight,
                    'reasons': reasons,
                    'updated_at': datetime.utcnow()
                }
            )
```

Replace with (adds a `where=` clause — the update only applies when the existing row is not manual):

```python
            # On conflict (duplicate source_id, target_id), update instead —
            # unless the existing edge is a manual (wikilink) link, which must
            # never be downgraded by a recompute.
            stmt = stmt.on_conflict_do_update(
                index_elements=['source_id', 'target_id'],
                set_={
                    'weight': blended_weight,
                    'semantic_weight': semantic_weight,
                    'shared_tag_weight': shared_tag_weight,
                    'conversation_weight': conversation_weight,
                    'reasons': reasons,
                    'updated_at': datetime.utcnow()
                },
                where=(KBEdge.origin != 'manual')
            )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `docker compose exec api python -m pytest tests/test_kb_manual_links.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add api/apps/kb_edge_builder.py api/tests/test_kb_manual_links.py
git commit -m "fix(api): never let the auto edge-builder downgrade a manual kb_edge"
```

---

### Task 3: `sync_manual_links` + `get_backlinks` + `origin` in ego-graph

**Files:**
- Modify: `api/apps/kb_edge_builder.py` (new methods on `KBEdgeBuilder`; edit `get_ego_graph`)
- Test: `api/tests/test_kb_manual_links.py` (append)

**Interfaces:**
- Consumes: `KBEdge.origin` (Task 1); `Message`, `KBEdge`, `get_db` from `models`.
- Produces:
  - `KBEdgeBuilder.sync_manual_links(db: Session, source_id: UUID, target_ids: List[UUID]) -> Dict` returning `{"added": int, "removed": int}` — used by Task 5's `PUT /manual-links` route.
  - `KBEdgeBuilder.get_backlinks(db: Session, message_id: UUID) -> List[Dict]` returning `[{"id": str, "content": str, "created_at": Optional[str]}, ...]` newest first — used by Task 5's `GET /backlinks` route.
  - `get_ego_graph`'s edge dicts now include `"origin"` — used by Task 11 (graph-view manual-edge styling).

- [ ] **Step 1: Write the failing tests**

Append to `api/tests/test_kb_manual_links.py`:

```python
class TestSyncManualLinks:
    """KBEdgeBuilder.sync_manual_links / get_backlinks."""

    def test_add_and_remove(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_sync"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)
            c_id = _create_message(client, session_id, "C")
            created_ids.append(c_id)

            db = SessionLocal()
            builder = KBEdgeBuilder()
            try:
                result = asyncio.run(builder.sync_manual_links(db, a_id, [b_id, c_id]))
                assert result == {"added": 2, "removed": 0}
                edges = db.query(KBEdge).filter(
                    KBEdge.source_id == a_id, KBEdge.origin == "manual"
                ).all()
                assert {e.target_id for e in edges} == {b_id, c_id}
                assert all(e.weight == 1.0 for e in edges)

                # Drop c, keep b -> exactly one removal, none added
                result = asyncio.run(builder.sync_manual_links(db, a_id, [b_id]))
                assert result == {"added": 0, "removed": 1}
                edges = db.query(KBEdge).filter(
                    KBEdge.source_id == a_id, KBEdge.origin == "manual"
                ).all()
                assert {e.target_id for e in edges} == {b_id}

                backlinks = asyncio.run(builder.get_backlinks(db, b_id))
                assert len(backlinks) == 1
                assert backlinks[0]["id"] == str(a_id)
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == a_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_rejects_self_reference(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_self"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "Self-link test")
            created_ids.append(a_id)

            db = SessionLocal()
            builder = KBEdgeBuilder()
            try:
                result = asyncio.run(builder.sync_manual_links(db, a_id, [a_id]))
                assert result == {"added": 0, "removed": 0}
                assert db.query(KBEdge).filter(KBEdge.source_id == a_id).count() == 0
            finally:
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_promotes_existing_auto_edge_instead_of_duplicating(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_promote"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)

            db = SessionLocal()
            builder = KBEdgeBuilder()
            try:
                db.add(KBEdge(
                    source_id=a_id, target_id=b_id, origin="auto", weight=0.55,
                    semantic_weight=0.55, shared_tag_weight=0, conversation_weight=0,
                ))
                db.commit()

                result = asyncio.run(builder.sync_manual_links(db, a_id, [b_id]))
                assert result == {"added": 1, "removed": 0}

                edges = db.query(KBEdge).filter(
                    KBEdge.source_id == a_id, KBEdge.target_id == b_id
                ).all()
                assert len(edges) == 1  # promoted in place, not duplicated
                assert edges[0].origin == "manual"
                assert edges[0].weight == 1.0
                assert edges[0].semantic_weight == 0.55  # untouched
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == a_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec api python -m pytest tests/test_kb_manual_links.py::TestSyncManualLinks -v`
Expected: all 3 FAIL with `AttributeError: 'KBEdgeBuilder' object has no attribute 'sync_manual_links'`

- [ ] **Step 3: Implement the methods**

In `api/apps/kb_edge_builder.py`, add these two methods to `KBEdgeBuilder` (place them after `get_ego_graph`, before `_attach_classifications`):

```python
    async def sync_manual_links(
        self,
        db: Session,
        source_id: UUID,
        target_ids: List[UUID]
    ) -> Dict:
        """
        Reconcile manual (wikilink) edges from `source_id` to exactly `target_ids`.

        Upserts a kb_edge row (origin='manual', weight=1.0) for every id in
        target_ids not already a manual edge from this source — promoting an
        existing auto/suggested row in place rather than duplicating it — and
        deletes any existing manual edge from this source whose target has
        fallen out of the set. Self-references are silently dropped.

        Returns:
            {"added": int, "removed": int}
        """
        target_id_set = {tid for tid in target_ids if tid != source_id}

        existing_manual = db.query(KBEdge).filter(
            KBEdge.source_id == source_id,
            KBEdge.origin == "manual"
        ).all()
        existing_by_target = {e.target_id: e for e in existing_manual}

        added = 0
        for target_id in target_id_set:
            if target_id in existing_by_target:
                continue  # already a manual edge, nothing to do

            edge = db.query(KBEdge).filter(
                KBEdge.source_id == source_id,
                KBEdge.target_id == target_id
            ).first()
            if edge:
                edge.origin = "manual"
                edge.weight = 1.0
            else:
                db.add(KBEdge(
                    source_id=source_id,
                    target_id=target_id,
                    origin="manual",
                    weight=1.0,
                    semantic_weight=0,
                    shared_tag_weight=0,
                    conversation_weight=0,
                    reasons=["Manual link"],
                ))
            added += 1

        removed = 0
        for target_id, edge in existing_by_target.items():
            if target_id not in target_id_set:
                db.delete(edge)
                removed += 1

        db.commit()
        return {"added": added, "removed": removed}

    async def get_backlinks(self, db: Session, message_id: UUID) -> List[Dict]:
        """
        Notes that manually link TO `message_id` (reverse of sync_manual_links).

        Returns:
            List of {id, content, created_at}, newest source note first.
        """
        edges = db.query(KBEdge).filter(
            KBEdge.target_id == message_id,
            KBEdge.origin == "manual"
        ).all()

        backlinks = []
        for edge in edges:
            source_msg = db.query(Message).filter(Message.id == edge.source_id).first()
            if source_msg:
                backlinks.append({
                    "id": str(edge.source_id),
                    "content": source_msg.content[:200],
                    "created_at": source_msg.created_at.isoformat() if source_msg.created_at else None,
                })

        backlinks.sort(key=lambda b: b["created_at"] or "", reverse=True)
        return backlinks
```

- [ ] **Step 4: Add `origin` to the ego-graph edge dict**

In `get_ego_graph`, find the `edges.append({...})` block:

```python
                for edge in msg_edges:
                    edges.append({
                        "source": str(edge.source_id),
                        "target": str(edge.target_id),
                        "weight": edge.weight,
                        "reasons": edge.reasons,
                        # Layer 2: Deep LLM analysis
                        "connection_type": edge.connection_type,
                        "deep_explanation": edge.deep_explanation,
                        "relationship_axis": edge.relationship_axis,
                        "deep_analysis_weight": edge.deep_analysis_weight
                    })
```

Add `"origin": edge.origin,` (any line inside the dict; placing it after `"reasons"` keeps Layer-1 fields grouped):

```python
                for edge in msg_edges:
                    edges.append({
                        "source": str(edge.source_id),
                        "target": str(edge.target_id),
                        "weight": edge.weight,
                        "reasons": edge.reasons,
                        "origin": edge.origin,
                        # Layer 2: Deep LLM analysis
                        "connection_type": edge.connection_type,
                        "deep_explanation": edge.deep_explanation,
                        "relationship_axis": edge.relationship_axis,
                        "deep_analysis_weight": edge.deep_analysis_weight
                    })
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `docker compose exec api python -m pytest tests/test_kb_manual_links.py -v`
Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add api/apps/kb_edge_builder.py api/tests/test_kb_manual_links.py
git commit -m "feat(api): KBEdgeBuilder.sync_manual_links + get_backlinks, origin in ego-graph"
```

---

### Task 4: `kb_suggestion_service` guards + confirm behavior change

**Files:**
- Modify: `api/apps/kb_suggestion_service.py:174-239` (`create_suggested_edges`), `:241-273` (`confirm_suggestion`)
- Test: `api/tests/test_kb_manual_links.py` (append)

**Interfaces:**
- Consumes: `KBEdge.origin` (Task 1).
- Produces: no new public interface — behavior fix on existing methods. `confirm_suggestion`'s contract changes: it now sets `origin='manual'` and restores `weight` to `1.0` (previously: left `origin` untouched, restored `weight` to `metadata['confidence']`).

- [ ] **Step 1: Write the failing tests**

Append to `api/tests/test_kb_manual_links.py`:

```python
class TestSuggestionServiceGuards:
    """kb_suggestion_service must never downgrade a manual edge, and
    confirming a suggestion must promote it to a full-weight manual edge."""

    def test_create_suggested_edges_does_not_downgrade_manual(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_suggestion_service import KBSuggestionService

        session_id = f"{test_session_id}_sugmanual"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)

            db = SessionLocal()
            service = KBSuggestionService()
            try:
                db.add(KBEdge(
                    source_id=a_id, target_id=b_id, origin="manual", weight=1.0,
                    semantic_weight=0, shared_tag_weight=0, conversation_weight=0,
                    reasons=[],
                ))
                db.commit()

                asyncio.run(service.create_suggested_edges(db, a_id, [
                    {"target_id": str(b_id), "reason": "test", "confidence": 0.9}
                ]))

                edge = db.query(KBEdge).filter(
                    KBEdge.source_id == a_id, KBEdge.target_id == b_id
                ).first()
                assert edge.origin == "manual"
                assert edge.weight == 1.0
                assert edge.suggestion_metadata == {}
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == a_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_confirm_suggestion_promotes_to_manual_full_weight(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_suggestion_service import KBSuggestionService

        session_id = f"{test_session_id}_confirm"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)

            db = SessionLocal()
            service = KBSuggestionService()
            try:
                edge = KBEdge(
                    source_id=a_id, target_id=b_id, origin="suggested", weight=0.595,
                    semantic_weight=0, shared_tag_weight=0, conversation_weight=0,
                    reasons=[],
                    suggestion_metadata={"llm": "suggested", "confidence": 0.7, "reason": "test"},
                )
                db.add(edge)
                db.commit()
                db.refresh(edge)
                edge_id = edge.id

                confirmed = asyncio.run(service.confirm_suggestion(db, edge_id))
                assert confirmed is True

                edge = db.query(KBEdge).filter(KBEdge.id == edge_id).first()
                assert edge.origin == "manual"
                assert edge.weight == 1.0
                assert edge.suggestion_metadata["confirmed"] is True
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == a_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec api python -m pytest tests/test_kb_manual_links.py::TestSuggestionServiceGuards -v`
Expected: both FAIL — `test_create_suggested_edges_does_not_downgrade_manual` fails because `edge.weight` becomes `max(1.0, 0.765) == 1.0` (that part happens to pass) but `edge.suggestion_metadata` gets overwritten to the new suggestion dict, so `assert edge.suggestion_metadata == {}` fails. `test_confirm_suggestion_promotes_to_manual_full_weight` fails because `edge.origin` stays `"suggested"` and `edge.weight` becomes `0.7` (from `metadata['confidence']`), not `1.0`.

- [ ] **Step 3: Guard `create_suggested_edges`**

In `api/apps/kb_suggestion_service.py`, find:

```python
            # Check if edge already exists
            existing_edge = db.query(KBEdge).filter(
                KBEdge.source_id == message_id,
                KBEdge.target_id == target_id
            ).first()

            if existing_edge:
                # Update existing edge with suggestion metadata
                existing_edge.suggestion_metadata = {
                    "llm": "suggested",
                    "reason": reason,
                    "confidence": confidence,
                    "suggested_at": datetime.utcnow().isoformat()
                }
                existing_edge.weight = max(existing_edge.weight, damped_weight)
                existing_edge.reasons.append(f"LLM: {reason}")
```

Replace with:

```python
            # Check if edge already exists
            existing_edge = db.query(KBEdge).filter(
                KBEdge.source_id == message_id,
                KBEdge.target_id == target_id
            ).first()

            if existing_edge:
                if existing_edge.origin == "manual":
                    continue  # never downgrade a manual link with a suggestion

                # Update existing edge with suggestion metadata
                existing_edge.suggestion_metadata = {
                    "llm": "suggested",
                    "reason": reason,
                    "confidence": confidence,
                    "suggested_at": datetime.utcnow().isoformat()
                }
                existing_edge.weight = max(existing_edge.weight, damped_weight)
                existing_edge.reasons.append(f"LLM: {reason}")
```

- [ ] **Step 4: Change `confirm_suggestion`'s promotion behavior**

Find:

```python
    async def confirm_suggestion(
        self,
        db: Session,
        edge_id: UUID
    ) -> bool:
        """
        Confirm a suggested edge (human-in-the-loop).

        Args:
            db: Database session
            edge_id: Edge to confirm

        Returns:
            True if confirmed successfully
        """
        edge = db.query(KBEdge).filter(KBEdge.id == edge_id).first()
        if not edge:
            return False

        # Update metadata (create new dict to trigger SQLAlchemy change detection)
        metadata = dict(edge.suggestion_metadata or {})
        metadata['confirmed'] = True
        metadata['confirmed_at'] = datetime.utcnow().isoformat()

        # Restore full weight (remove damping)
        if 'confidence' in metadata:
            edge.weight = metadata['confidence']

        edge.suggestion_metadata = metadata  # Assign new dict
        db.flush()  # Ensure change is detected
        db.commit()

        return True
```

Replace with:

```python
    async def confirm_suggestion(
        self,
        db: Session,
        edge_id: UUID
    ) -> bool:
        """
        Confirm a suggested edge (human-in-the-loop).

        Confirming promotes the edge to origin='manual' at full weight (1.0) —
        a confirmed suggestion is, from this point on, indistinguishable from
        a wikilink the user typed directly: both represent the same thing,
        the user saying "yes, this connection is real."

        Args:
            db: Database session
            edge_id: Edge to confirm

        Returns:
            True if confirmed successfully
        """
        edge = db.query(KBEdge).filter(KBEdge.id == edge_id).first()
        if not edge:
            return False

        # Update metadata (create new dict to trigger SQLAlchemy change detection)
        metadata = dict(edge.suggestion_metadata or {})
        metadata['confirmed'] = True
        metadata['confirmed_at'] = datetime.utcnow().isoformat()

        edge.origin = 'manual'
        edge.weight = 1.0

        edge.suggestion_metadata = metadata  # Assign new dict
        db.flush()  # Ensure change is detected
        db.commit()

        return True
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `docker compose exec api python -m pytest tests/test_kb_manual_links.py -v`
Expected: all PASS (full file so far)

- [ ] **Step 6: Commit**

```bash
git add api/apps/kb_suggestion_service.py api/tests/test_kb_manual_links.py
git commit -m "fix(api): confirm_suggestion promotes to origin=manual at full weight"
```

---

### Task 5: Backend routes — `PUT /manual-links`, `GET /backlinks`, `origin` on `GraphEdge`

**Files:**
- Modify: `api/routes/knowledge_graph.py`
- Test: `api/tests/test_kb_manual_links.py` (append)

**Interfaces:**
- Consumes: `KBEdgeBuilder.sync_manual_links`, `KBEdgeBuilder.get_backlinks` (Task 3).
- Produces:
  - `PUT /api/kb/{message_id}/manual-links` — body `{"target_ids": [str, ...]}` → `{"message_id": str, "added": int, "removed": int}`.
  - `GET /api/kb/{message_id}/backlinks` → `{"message_id": str, "backlinks": [{"id","content","created_at"}], "count": int}`.
  - `GraphEdge.origin: str` (default `"auto"`) — consumed by `frontend/src/components/graph-view.js` in Task 11.

- [ ] **Step 1: Write the failing tests**

Append to `api/tests/test_kb_manual_links.py`:

```python
class TestManualLinksRoutes:
    """PUT /api/kb/{id}/manual-links and GET /api/kb/{id}/backlinks."""

    def test_put_and_get_backlinks_roundtrip(self, client, test_session_id):
        session_id = f"{test_session_id}_routes"
        created_ids = []
        try:
            a_id = str(_create_message(client, session_id, "A"))
            created_ids.append(a_id)
            b_id = str(_create_message(client, session_id, "B"))
            created_ids.append(b_id)

            put_response = client.put(f"/api/kb/{a_id}/manual-links", json={"target_ids": [b_id]})
            assert put_response.status_code == 200
            assert put_response.json()["added"] == 1
            assert put_response.json()["removed"] == 0

            get_response = client.get(f"/api/kb/{b_id}/backlinks")
            assert get_response.status_code == 200
            data = get_response.json()
            assert data["count"] == 1
            assert data["backlinks"][0]["id"] == a_id

            # Removing the link: empty target_ids
            put_response = client.put(f"/api/kb/{a_id}/manual-links", json={"target_ids": []})
            assert put_response.json()["removed"] == 1

            get_response = client.get(f"/api/kb/{b_id}/backlinks")
            assert get_response.json()["count"] == 0
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_invalid_message_id_returns_400(self, client):
        response = client.put("/api/kb/not-a-uuid/manual-links", json={"target_ids": []})
        assert response.status_code == 400

    def test_missing_message_returns_404(self, client):
        response = client.put(f"/api/kb/{uuid.uuid4()}/manual-links", json={"target_ids": []})
        assert response.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec api python -m pytest tests/test_kb_manual_links.py::TestManualLinksRoutes -v`
Expected: all 3 FAIL with 404 (routes don't exist yet)

- [ ] **Step 3: Add the Pydantic models**

In `api/routes/knowledge_graph.py`, find the `BuildEdgesResponse` model block and add these new models directly after it (before `# Endpoints`):

```python
class ManualLinksRequest(BaseModel):
    target_ids: List[str] = Field(default_factory=list, description="Notes this note should manually link to")


class ManualLinksResponse(BaseModel):
    message_id: str
    added: int
    removed: int


class BacklinkItem(BaseModel):
    id: str
    content: str
    created_at: Optional[str]


class BacklinksResponse(BaseModel):
    message_id: str
    backlinks: List[BacklinkItem]
    count: int
```

- [ ] **Step 4: Add `origin` to `GraphEdge`**

Find:

```python
class GraphEdge(BaseModel):
    source: str
    target: str
    weight: float
    reasons: List[str]
    # Layer 2: Deep LLM analysis (optional)
    connection_type: Optional[str] = None
    deep_explanation: Optional[str] = None
    relationship_axis: Optional[List[str]] = None
    deep_analysis_weight: Optional[float] = None
```

Add `origin: str = "auto"` at the end:

```python
class GraphEdge(BaseModel):
    source: str
    target: str
    weight: float
    reasons: List[str]
    # Layer 2: Deep LLM analysis (optional)
    connection_type: Optional[str] = None
    deep_explanation: Optional[str] = None
    relationship_axis: Optional[List[str]] = None
    deep_analysis_weight: Optional[float] = None
    origin: str = "auto"
```

- [ ] **Step 5: Add the two endpoints**

In `api/routes/knowledge_graph.py`, add directly after the existing `get_ego_graph` endpoint (before `@router.get("/galaxy")`):

```python
@router.put("/{message_id}/manual-links", response_model=ManualLinksResponse)
async def sync_manual_links(
    message_id: str,
    request: ManualLinksRequest,
    db: Session = Depends(get_db)
):
    """
    Reconcile this note's manual (wikilink) links to exactly the given set.

    Called once per save with the full current set of "#note/{id}" targets
    found in the note's content — additions are upserted, omissions deleted.
    """
    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message_id format")

    message = db.query(Message).filter(Message.id == msg_uuid).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    try:
        target_uuids = [UUID(tid) for tid in request.target_ids]
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid target_id in list")

    builder = KBEdgeBuilder()
    result = await builder.sync_manual_links(db, msg_uuid, target_uuids)

    return ManualLinksResponse(
        message_id=message_id,
        added=result["added"],
        removed=result["removed"]
    )


@router.get("/{message_id}/backlinks", response_model=BacklinksResponse)
async def get_backlinks(
    message_id: str,
    db: Session = Depends(get_db)
):
    """
    Notes that manually link TO this one — an unweighted "who references me"
    list, distinct from /related (which is weight-ranked and blends all
    edge origins).
    """
    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message_id format")

    message = db.query(Message).filter(Message.id == msg_uuid).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    builder = KBEdgeBuilder()
    backlinks = await builder.get_backlinks(db, msg_uuid)

    return BacklinksResponse(
        message_id=message_id,
        backlinks=backlinks,
        count=len(backlinks)
    )
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `docker compose exec api python -m pytest tests/test_kb_manual_links.py -v`
Expected: all PASS (full file)

- [ ] **Step 7: Commit**

```bash
git add api/routes/knowledge_graph.py api/tests/test_kb_manual_links.py
git commit -m "feat(api): PUT /api/kb/{id}/manual-links and GET /api/kb/{id}/backlinks"
```

---

### Task 6: `[[` autocomplete — new `note-link-autocomplete.js`

**Files:**
- Create: `frontend/src/components/note-link-autocomplete.js`

**Interfaces:**
- Consumes: a Tiptap `editor` instance (`editor.state`, `editor.view`, `editor.chain()`), `GET /api/analytics/search?query=...&search_type=hybrid&limit=8` (existing endpoint), `GET /api/messages/recent?limit=8` (existing endpoint, used when the query is empty).
- Produces: `class NoteLinkAutocomplete` with constructor `{ editor, apiBase, onSelect }` where `onSelect: (title: string, id: string) => void`; public method `checkTrigger()` to be called from the editor's `onUpdate` — consumed by Task 7.

- [ ] **Step 1: Write the file**

```js
/**
 * Hand-rolled "[[" autocomplete for internal note links.
 *
 * Watches the Tiptap editor for a trailing "[[query" immediately before the
 * cursor, shows a small dropdown of matching notes (hybrid search, or recent
 * notes for an empty query), and on selection calls back with (title, id) —
 * the caller is responsible for actually inserting the link
 * (FocusWriter.insertBacklink already does this; see focus-writer.js).
 */
const TRIGGER_RE = /\[\[([^[\]]{0,60})$/;

export class NoteLinkAutocomplete {
  constructor({ editor, apiBase, onSelect }) {
    this.editor = editor;
    this.apiBase = apiBase || "";
    this.onSelect = onSelect || null;
    this.range = null; // {from, to} of "[[query" to replace on selection
    this.results = [];
    this.activeIndex = 0;
    this._debounceTimer = null;
    this._onKeydown = this._onKeydown.bind(this);

    this._injectStyles();

    this.el = document.createElement("div");
    this.el.className = "nla-dropdown";
    document.body.appendChild(this.el);
  }

  _injectStyles() {
    if (NoteLinkAutocomplete._stylesInjected) return;
    NoteLinkAutocomplete._stylesInjected = true;
    const style = document.createElement("style");
    style.textContent = `
      .nla-dropdown{position:fixed;z-index:10000;display:none;min-width:220px;max-width:340px;
        max-height:240px;overflow-y:auto;background:var(--primary-medium);
        border:1px solid var(--border-subtle);border-radius:8px;
        box-shadow:0 8px 24px rgba(0,0,0,0.25);padding:4px;font-size:0.85rem}
      .nla-dropdown.on{display:block}
      .nla-item{padding:6px 10px;border-radius:6px;cursor:pointer;color:var(--text-secondary)}
      .nla-item.active,.nla-item:hover{background:var(--accent-blue);color:#fff}
      .nla-empty{padding:6px 10px;color:var(--text-muted)}
    `;
    document.head.appendChild(style);
  }

  /** Call from the editor's onUpdate — detects "[[" and drives the dropdown. */
  checkTrigger() {
    const { $from } = this.editor.state.selection;
    const start = Math.max(0, $from.parentOffset - 60);
    const textBefore = $from.parent.textBetween(start, $from.parentOffset, undefined, "￼");
    const match = TRIGGER_RE.exec(textBefore);

    if (!match) {
      this.close();
      return;
    }

    const query = match[1];
    const matchStartOffset = start + match.index;
    const matchStartPos = $from.pos - ($from.parentOffset - matchStartOffset);
    this.range = { from: matchStartPos, to: $from.pos };
    this._search(query);
  }

  async _search(query) {
    clearTimeout(this._debounceTimer);
    this._debounceTimer = setTimeout(async () => {
      try {
        const url = query
          ? `${this.apiBase}/api/analytics/search?query=${encodeURIComponent(query)}&search_type=hybrid&limit=8`
          : `${this.apiBase}/api/messages/recent?limit=8`;
        const response = await fetch(url);
        const data = response.ok ? await response.json() : {};
        const rows = data.results || [];
        this.results = rows.map((r) => ({
          id: r.message_id || r.id,
          title: (r.content || "").replace(/\s+/g, " ").trim().slice(0, 60),
        }));
      } catch (_) {
        this.results = [];
      }
      this.activeIndex = 0;
      this._render();
    }, 150);
  }

  _render() {
    if (!this.range) return;

    if (this.results.length === 0) {
      this.el.innerHTML = `<div class="nla-empty">keine Treffer</div>`;
    } else {
      this.el.innerHTML = this.results
        .map((r, i) => `<div class="nla-item${i === this.activeIndex ? " active" : ""}" data-index="${i}">${this._esc(r.title || "Notiz")}</div>`)
        .join("");
      this.el.querySelectorAll(".nla-item").forEach((elm) => {
        elm.addEventListener("mousedown", (e) => {
          e.preventDefault(); // keep editor selection/focus intact
          this.select(parseInt(elm.dataset.index, 10));
        });
      });
    }

    const coords = this.editor.view.coordsAtPos(this.range.to);
    this.el.style.left = `${coords.left}px`;
    this.el.style.top = `${coords.bottom + 4}px`;
    this.el.classList.add("on");
    document.addEventListener("keydown", this._onKeydown, true);
  }

  _onKeydown(e) {
    if (!this.range) return;
    if (e.key === "Escape") {
      this.close();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      this.activeIndex = Math.min(this.activeIndex + 1, Math.max(this.results.length - 1, 0));
      this._render();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      this.activeIndex = Math.max(this.activeIndex - 1, 0);
      this._render();
    } else if (e.key === "Enter" && this.results.length > 0) {
      e.preventDefault();
      this.select(this.activeIndex);
    }
  }

  select(index) {
    const item = this.results[index];
    const range = this.range;
    this.close();
    if (!item || !range) return;

    this.editor.chain().focus().deleteRange(range).run();
    if (this.onSelect) this.onSelect(item.title, item.id);
  }

  close() {
    this.range = null;
    this.results = [];
    this.el.classList.remove("on");
    document.removeEventListener("keydown", this._onKeydown, true);
  }

  _esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
}
```

- [ ] **Step 2: Sanity-check it loads with no syntax errors**

Run: `docker compose exec frontend node --check /app/src/components/note-link-autocomplete.js`
Expected: no output (syntax OK). This is a syntax check only — real behavior is verified in Task 7 once it's wired into the live editor.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/note-link-autocomplete.js
git commit -m "feat(frontend): note-link-autocomplete — hand-rolled [[ trigger dropdown"
```

---

### Task 7: Wire the autocomplete into `focus-writer.js`

**Files:**
- Modify: `frontend/src/components/focus-writer.js` (imports near line 29-37; editor construction ~line 280-388; `onUpdate` callback ~line 377-386)

**Interfaces:**
- Consumes: `NoteLinkAutocomplete` (Task 6); existing `insertBacklink(title, id)` (line 917 today).
- Produces: typing `[[` in the live editor now opens the dropdown and inserts a real backlink on selection — verified by browser automation, not by a new interface other code depends on.

- [ ] **Step 1: Import the new module**

In `frontend/src/components/focus-writer.js`, find the import block (near the top, alongside `import { LookupCard } from "./lookup-card.js";`) and add:

```js
import { NoteLinkAutocomplete } from "./note-link-autocomplete.js";
```

- [ ] **Step 2: Construct it after the editor**

Find (near line 387-390):

```js
      onUpdate: ({ editor }) => {
        this.isDirty = true;
        this.updateSaveIndicator("unsaved");
        this.scheduleAutosave();

        if (this.onContentChange) {
          const markdown = editor.storage.markdown.getMarkdown();
          this.onContentChange(markdown, editor.getText());
        }
      },
    });

    // Setup toolbar actions
    this.setupToolbar();
```

Replace with (adds one line inside `onUpdate`, and constructs the autocomplete right after `this.editor` exists):

```js
      onUpdate: ({ editor }) => {
        this.isDirty = true;
        this.updateSaveIndicator("unsaved");
        this.scheduleAutosave();
        this._noteLinkAutocomplete?.checkTrigger();

        if (this.onContentChange) {
          const markdown = editor.storage.markdown.getMarkdown();
          this.onContentChange(markdown, editor.getText());
        }
      },
    });

    // "[[" autocomplete for internal note links — inserts via the existing
    // insertBacklink(), same as the "⊕ Backlink" button and LookupCard's
    // "In KB übernehmen" flow.
    const API_BASE = window.location.hostname === "localhost"
      ? "http://localhost:8000"
      : "";
    this._noteLinkAutocomplete = new NoteLinkAutocomplete({
      editor: this.editor,
      apiBase: API_BASE,
      onSelect: (title, id) => this.insertBacklink(title, id),
    });

    // Setup toolbar actions
    this.setupToolbar();
```

- [ ] **Step 3: Manually verify in the browser**

Start the stack if it isn't already running: `docker compose up -d`. Then, using the `claude-in-chrome` tools:
1. Navigate to `http://localhost:5173`.
2. Click into the editor, type some text, then type `[[test` (a query that should have at least one match — create a note called/containing "test" first if none exists, via the editor itself, saved beforehand).
3. Verify a dropdown appears below the cursor listing matching notes.
4. Press `ArrowDown` then `Enter` (or click an item) — verify: the typed `[[test` text is replaced by a `🔗 {title}` link at the cursor, and the dropdown closes.
5. Type `[[` with no further characters — verify the dropdown shows recent notes (from `/api/messages/recent`) rather than "keine Treffer".
6. Press `Escape` while the dropdown is open — verify it closes without inserting anything.

Expected: all steps behave as described; check `read_console_messages` for any uncaught errors during the interaction.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/focus-writer.js
git commit -m "feat(frontend): wire [[ autocomplete into the Focus Writer editor"
```

---

### Task 8: Save-time sync — `main-focus.js`

**Files:**
- Modify: `frontend/src/main-focus.js` (`handleSave`, lines 108-200 today)

**Interfaces:**
- Consumes: `PUT /api/kb/{message_id}/manual-links` (Task 5).
- Produces: `FocusWriterApp._syncManualLinks(noteId, content)` — internal, called only from `handleSave`.

- [ ] **Step 1: Add the new method**

In `frontend/src/main-focus.js`, add this method to the `FocusWriterApp` class, directly after `handleSave` (i.e. right before `async deleteCurrentNote()`):

```js
  // Extracts every "#note/{uuid}" link from the saved markdown (inserted via
  // insertBacklink — the "⊕ Backlink" button, LookupCard's save flow, or the
  // new "[[" autocomplete) and syncs them as manual kb_edge rows, so they
  // become real, queryable backlinks instead of just cosmetic links.
  async _syncManualLinks(noteId, content) {
    const idRe = /#note\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/gi;
    const targetIds = [...new Set(
      [...(content || "").matchAll(idRe)].map((m) => m[1].toLowerCase())
    )].filter((id) => id !== noteId);

    try {
      const response = await fetch(`${this._apiBase()}/api/kb/${noteId}/manual-links`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_ids: targetIds }),
      });
      if (!response.ok) {
        console.warn('Manual link sync failed:', response.statusText);
      }
    } catch (error) {
      console.warn('Manual link sync failed:', error);
    }
  }
```

- [ ] **Step 2: Call it from `handleSave`**

Find (inside `handleSave`, after the if/else CREATE-vs-UPDATE branches converge):

```js
      // Update edit state
      this.currentEditingNoteId = noteId;
      this._history.setCurrent(noteId); // keep history in sync even when creating a brand-new note
      this.updateEditIndicator();
      this.editor.setNoteDates(this._noteDates);
      this._setSave('saved');

      // Wait for backend to finish embedding + edge building (WS event),
```

Insert one call between `this._setSave('saved');` and the following comment:

```js
      // Update edit state
      this.currentEditingNoteId = noteId;
      this._history.setCurrent(noteId); // keep history in sync even when creating a brand-new note
      this.updateEditIndicator();
      this.editor.setNoteDates(this._noteDates);
      this._setSave('saved');

      await this._syncManualLinks(noteId, content);

      // Wait for backend to finish embedding + edge building (WS event),
```

- [ ] **Step 3: Manually verify in the browser**

Using `claude-in-chrome`:
1. Create note A, save it (empty content is fine, just needs an id) — note its content/id via the UI.
2. Create note B, type `[[` and the start of A's content, select A from the dropdown (Task 7 flow), save B.
3. Use `read_network_requests` (or the Network tab) to confirm a `PUT /api/kb/{B_id}/manual-links` request fired with `{"target_ids": ["{A_id}"]}` in the body, and returned `200` with `{"added": 1, "removed": 0}`.
4. Delete the inserted link text from B, save again — confirm the same endpoint now fires with `{"target_ids": []}` and returns `{"added": 0, "removed": 1}`.

Expected: both save cycles produce exactly the described request/response.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/main-focus.js
git commit -m "feat(frontend): sync #note/{id} links to manual kb_edge rows on save"
```

---

### Task 9: Kontext panel — Backlinks section

**Files:**
- Modify: `frontend/src/components/context-panel.js`

**Interfaces:**
- Consumes: `GET /api/kb/{message_id}/backlinks` (Task 5).
- Produces: `_renderBacklinksSection` output wired into `render()`; no new public method other code depends on.

- [ ] **Step 1: Add the fetch method**

Add this method next to the existing `fetchRelatedNotes` (same class, right after it):

```js
  async fetchBacklinks(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";
      const response = await fetch(`${API_BASE}/api/kb/${noteId}/backlinks`);
      if (!response.ok) return { backlinks: [] };
      return await response.json();
    } catch (error) {
      console.warn("Backlinks fetch failed:", error);
      return { backlinks: [] };
    }
  }
```

- [ ] **Step 2: Fetch it in `loadContext`**

Find:

```js
      // Parallel requests for better performance
      const [relatedNotes, searchResults, kbRelated, deepConnections, deepStatus] = await Promise.all([
        this.fetchRelatedNotes(noteId),
        Promise.resolve({ results: [] }), // RRF search dropped: related now uses KB cosine edges
        this.fetchKBRelated(noteId),
        this.fetchDeepConnections(noteId),
        this.fetchDeepAnalysisStatus(noteId),
      ]);

      this.contextData = {
        relatedNotes,
        searchResults,
        kbRelated,
        deepConnections,
        deepStatus,
      };
```

Replace with:

```js
      // Parallel requests for better performance
      const [relatedNotes, searchResults, kbRelated, deepConnections, deepStatus, backlinksData] = await Promise.all([
        this.fetchRelatedNotes(noteId),
        Promise.resolve({ results: [] }), // RRF search dropped: related now uses KB cosine edges
        this.fetchKBRelated(noteId),
        this.fetchDeepConnections(noteId),
        this.fetchDeepAnalysisStatus(noteId),
        this.fetchBacklinks(noteId),
      ]);

      this.contextData = {
        relatedNotes,
        searchResults,
        kbRelated,
        deepConnections,
        deepStatus,
        backlinksData,
        suggestions: null, // fetched on demand — see Task 10
      };
```

- [ ] **Step 3: Render the section**

Add this method next to `_renderNeighborhoodGraph`:

```js
  _renderBacklinksSection() {
    const items = (this.contextData?.backlinksData?.backlinks) || [];
    if (items.length === 0) return "";

    const rows = items.map((b) => `
      <div class="context-item note-item" data-id="${b.id}">
        <div class="item-content">
          <p class="item-preview">${this.escapeHtml(this.truncateText(b.content || "", 150))}</p>
        </div>
      </div>
    `).join("");

    return `
      <div class="context-section">
        <h4 class="section-title">⤺ Backlinks (${items.length})</h4>
        <div class="context-items notes">${rows}</div>
      </div>
    `;
  }
```

Then wire it into the main render template. Find:

```js
    content.innerHTML = `
      ${this._relevanceControl()}
      ${this.renderDeepConnectionsSection(deepItems)}
      ${this.renderSection("Verwandte Notizen", notes, "notes")}
      ${this._renderNeighborhoodGraph(kbRelated)}
      ${this.renderSection("Bilder & Medien", images, "images")}
      ${this.renderTags()}
    `;
```

Replace with:

```js
    content.innerHTML = `
      ${this._relevanceControl()}
      ${this.renderDeepConnectionsSection(deepItems)}
      ${this.renderSection("Verwandte Notizen", notes, "notes")}
      ${this._renderNeighborhoodGraph(kbRelated)}
      ${this._renderBacklinksSection()}
      ${this.renderSection("Bilder & Medien", images, "images")}
      ${this.renderTags()}
    `;
```

Note: `.note-item` items already get click-to-navigate for free — `attachEventListeners()` (called right after this template renders, line 411) delegates on `document.querySelectorAll(".note-item")` and reads `item.dataset.id`, calling `this.onItemClick("note", id)`. No new listener wiring needed for this section.

- [ ] **Step 4: Manually verify in the browser**

Using `claude-in-chrome`, continuing from Task 8's verification state (note B links to note A):
1. Open note A (the link *target*).
2. Verify the Kontext panel shows a "⤺ Backlinks (1)" section containing note B's preview text.
3. Click that backlink item — verify it navigates to note B (same as clicking any other related-note item).

Expected: section appears with exactly one entry, click navigates correctly.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/context-panel.js
git commit -m "feat(frontend): Backlinks section in the Kontext panel"
```

---

### Task 10: Kontext panel — Vorschläge (suggestions) section

**Files:**
- Modify: `frontend/src/components/context-panel.js`

**Interfaces:**
- Consumes: `POST /api/kb/{message_id}/suggest-links`, `GET /api/kb/{message_id}/pending-suggestions`, `POST /api/kb/suggestions/confirm`, `POST /api/kb/suggestions/dismiss` (all pre-existing, in `api/routes/kb_suggestions.py` — untouched by this plan).
- Produces: on-demand "Vorschläge" section; no new public method other code depends on.

- [ ] **Step 1: Add the section render + item render methods**

Add next to `_renderBacklinksSection`:

```js
  _renderSuggestionsSection() {
    return `
      <div class="context-section ctx-suggestions-section">
        <h4 class="section-title">✨ Vorschläge</h4>
        <button class="refresh-btn ctx-suggest-btn" id="ctxSuggestBtn">Verwandtes vorschlagen</button>
        <div class="context-items suggestions" id="ctxSuggestionItems">
          ${this._renderSuggestionItems()}
        </div>
      </div>
    `;
  }

  _renderSuggestionItems() {
    const suggestions = this.contextData?.suggestions;
    if (suggestions === null || suggestions === undefined) return "";
    if (suggestions.length === 0) {
      return `<p class="context-hint">Keine offenen Vorschläge.</p>`;
    }
    return suggestions.map((s) => `
      <div class="context-item suggestion-item">
        <div class="item-content">
          <p class="item-preview">${this.escapeHtml(this.truncateText(s.target_content || "", 150))}</p>
          <p class="context-hint">${this.escapeHtml(s.reason || "")}</p>
        </div>
        <div class="item-actions">
          <button class="item-action-btn ctx-confirm-btn" data-edge-id="${s.edge_id}" title="Verknüpfung bestätigen">✓ Bestätigen</button>
          <button class="item-action-btn ctx-dismiss-btn" data-edge-id="${s.edge_id}" title="Vorschlag verwerfen">✕ Verwerfen</button>
        </div>
      </div>
    `).join("");
  }
```

- [ ] **Step 2: Add the action methods**

Add next to `fetchBacklinks`:

```js
  async requestSuggestions() {
    if (!this.currentNoteId) return;
    const API_BASE = window.location.hostname === "localhost" ? "http://localhost:8000" : "";
    const btn = document.getElementById("ctxSuggestBtn");
    if (btn) { btn.disabled = true; btn.textContent = "Suche läuft…"; }

    try {
      await fetch(`${API_BASE}/api/kb/${this.currentNoteId}/suggest-links`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });

      const response = await fetch(`${API_BASE}/api/kb/${this.currentNoteId}/pending-suggestions`);
      const data = response.ok ? await response.json() : { pending_suggestions: [] };
      this.contextData.suggestions = data.pending_suggestions || [];
    } catch (error) {
      console.warn("Suggestions request failed:", error);
      this.contextData.suggestions = this.contextData.suggestions || [];
      toast.error("Vorschläge konnten nicht geladen werden");
    } finally {
      this._rerenderSuggestions();
    }
  }

  async _actOnSuggestion(edgeId, action) {
    const API_BASE = window.location.hostname === "localhost" ? "http://localhost:8000" : "";
    try {
      await fetch(`${API_BASE}/api/kb/suggestions/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ edge_ids: [edgeId] }),
      });
      if (action === "confirm") toast.success("Verknüpfung bestätigt");
      this.contextData.suggestions = (this.contextData.suggestions || []).filter(
        (s) => s.edge_id !== edgeId
      );
      this._rerenderSuggestions();
    } catch (error) {
      console.warn(`Suggestion ${action} failed:`, error);
      toast.error("Aktion fehlgeschlagen");
    }
  }

  _rerenderSuggestions() {
    const el = document.getElementById("ctxSuggestionItems");
    const btn = document.getElementById("ctxSuggestBtn");
    if (btn) { btn.disabled = false; btn.textContent = "Verwandtes vorschlagen"; }
    if (el) {
      el.innerHTML = this._renderSuggestionItems();
      this._attachSuggestionListeners();
    }
  }

  _attachSuggestionListeners() {
    // #ctxSuggestBtn is a PERSISTENT node across _rerenderSuggestions() calls
    // (only #ctxSuggestionItems gets replaced) — a plain addEventListener here
    // stacks a new listener on every rerender, so N rerenders means one click
    // fires N times against the real, LLM-backed /suggest-links endpoint.
    // Found live during Task 10's implementation (48 duplicate calls from ~4
    // clicks) — guard so the button is bound exactly once per DOM lifetime.
    const suggestBtn = document.getElementById("ctxSuggestBtn");
    if (suggestBtn && !suggestBtn.dataset.listenerBound) {
      suggestBtn.addEventListener("click", () => this.requestSuggestions());
      suggestBtn.dataset.listenerBound = "1";
    }
    // .ctx-confirm-btn / .ctx-dismiss-btn are safe without a guard: they live
    // inside #ctxSuggestionItems, whose innerHTML is fully replaced on every
    // render, so old nodes (and their listeners) are always discarded first.
    document.querySelectorAll(".ctx-confirm-btn").forEach((btn) => {
      btn.addEventListener("click", () => this._actOnSuggestion(btn.dataset.edgeId, "confirm"));
    });
    document.querySelectorAll(".ctx-dismiss-btn").forEach((btn) => {
      btn.addEventListener("click", () => this._actOnSuggestion(btn.dataset.edgeId, "dismiss"));
    });
  }
```

- [ ] **Step 3: Wire the section into the template and attach listeners**

Find (as left by Task 9):

```js
    content.innerHTML = `
      ${this._relevanceControl()}
      ${this.renderDeepConnectionsSection(deepItems)}
      ${this.renderSection("Verwandte Notizen", notes, "notes")}
      ${this._renderNeighborhoodGraph(kbRelated)}
      ${this._renderBacklinksSection()}
      ${this.renderSection("Bilder & Medien", images, "images")}
      ${this.renderTags()}
    `;

    this.attachEventListeners();
    this._attachGraphHoverListeners();
    this._applyThreshold();
```

Replace with:

```js
    content.innerHTML = `
      ${this._relevanceControl()}
      ${this.renderDeepConnectionsSection(deepItems)}
      ${this.renderSection("Verwandte Notizen", notes, "notes")}
      ${this._renderNeighborhoodGraph(kbRelated)}
      ${this._renderBacklinksSection()}
      ${this._renderSuggestionsSection()}
      ${this.renderSection("Bilder & Medien", images, "images")}
      ${this.renderTags()}
    `;

    this.attachEventListeners();
    this._attachGraphHoverListeners();
    this._attachSuggestionListeners();
    this._applyThreshold();
```

- [ ] **Step 4: Manually verify in the browser**

Using `claude-in-chrome`:
1. Open any note with at least one existing KB edge (so `/suggest-links` has candidates to consider).
2. In the Kontext panel, find the "✨ Vorschläge" section and click "Verwandtes vorschlagen".
3. Verify the button disables and shows "Suche läuft…", then re-enables with fresh candidate items shown (each with a preview, a reason line, and ✓/✕ buttons) — or, if the 24h rate limit is hit, verify no crash and the section just shows whatever `pending-suggestions` currently has (possibly empty, rendering "Keine offenen Vorschläge.").
4. Click "✓ Bestätigen" on one candidate — verify a success toast appears and the item disappears from the list.
5. Reopen the Graph tab for this note (per Task 11 once done) — verify the confirmed edge now renders with the manual-edge styling.

Expected: all steps behave as described; check `read_network_requests` to confirm the confirm click hit `POST /api/kb/suggestions/confirm` with the right `edge_ids`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/context-panel.js
git commit -m "feat(frontend): Vorschläge section — first frontend consumer of kb_suggestion_service"
```

---

### Task 11: Graph view — distinguish manual edges

**Files:**
- Modify: `frontend/src/components/graph-view.js`

**Interfaces:**
- Consumes: `origin` field on ego-graph edges (Task 3/5).
- Produces: purely visual — no new public interface.

- [ ] **Step 1: Thread `origin` into the link data**

Find (inside `_loadEgo` or wherever edges are mapped to `links`, currently):

```js
    const links = edges.map((e) => {
      const isSemantic = !!e.connection_type;
      return {
        source: e.source, target: e.target, w: e.weight || 0, type: e.connection_type || null,
        color: isSemantic ? (colorOf.get(e.connection_type) || SIMILARITY_COLOR) : SIMILARITY_COLOR,
        isSemantic, axis: e.relationship_axis || null, explanation: e.deep_explanation || "",
        reasons: Array.isArray(e.reasons) ? e.reasons : [],
      };
    });
```

Replace with:

```js
    const links = edges.map((e) => {
      const isSemantic = !!e.connection_type;
      return {
        source: e.source, target: e.target, w: e.weight || 0, type: e.connection_type || null,
        color: isSemantic ? (colorOf.get(e.connection_type) || SIMILARITY_COLOR) : SIMILARITY_COLOR,
        isSemantic, axis: e.relationship_axis || null, explanation: e.deep_explanation || "",
        reasons: Array.isArray(e.reasons) ? e.reasons : [],
        origin: e.origin || "auto",
      };
    });
```

- [ ] **Step 2: Give manual edges a distinct color and width**

Find:

```js
  _linkColor(l) {
    if (this._typeFilter && l.type !== this._typeFilter) return "rgba(var(--surface-rgb),0.08)";
    if (l.isSemantic) return hexToRgba(l.color, 0.75);
    return "rgba(var(--surface-rgb),0.25)";
  }

  _linkWidth(l) {
    if (this._typeFilter && l.type !== this._typeFilter) return 0.5;
    const base = l.isSemantic ? 1 : 0.6;
    return base + (l.w / this._maxW) * (l.isSemantic ? 2 : 1);
  }
```

Replace with (manual edges are checked first, so they always read as bold and full-opacity — deliberately unaffected by the type filter, since a link the user made on purpose stays relevant regardless of which semantic type is currently highlighted; every non-manual edge renders byte-for-byte as before):

```js
  _linkColor(l) {
    if (l.origin === "manual") return "var(--accent-blue-light)";
    if (this._typeFilter && l.type !== this._typeFilter) return "rgba(var(--surface-rgb),0.08)";
    if (l.isSemantic) return hexToRgba(l.color, 0.75);
    return "rgba(var(--surface-rgb),0.25)";
  }

  _linkWidth(l) {
    if (l.origin === "manual") return 2.4;
    if (this._typeFilter && l.type !== this._typeFilter) return 0.5;
    const base = l.isSemantic ? 1 : 0.6;
    return base + (l.w / this._maxW) * (l.isSemantic ? 2 : 1);
  }
```

- [ ] **Step 3: Manually verify in the browser**

Using `claude-in-chrome`, continuing from earlier tasks' state (note B manually links to note A):
1. Open the Correlation/Graph tab centered on note A or B.
2. Verify the edge between A and B renders visibly thicker and in the `--accent-blue-light` color, distinct from any other (auto/similarity-colored) edges in the same graph.
3. Click the legend's type filters (if any semantic types exist) — verify the manual edge stays fully visible while non-matching auto edges dim, per the "always visible" design choice above.

Expected: manual edge visually distinct as described; no regression to existing auto-edge coloring/width when no manual edges are present in a graph.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/graph-view.js
git commit -m "feat(frontend): distinguish manual kb_edges in the 2D graph view"
```

---

### Task 12: End-to-end regression pass

**Files:** none (verification only)

**Interfaces:** none — this task only verifies the integration of Tasks 1-11 together, plus regression-checks the pre-existing features this plan builds on top of.

- [ ] **Step 1: Full backend test suite**

Run: `docker compose exec api python -m pytest tests/test_kb_manual_links.py tests/test_routes_integration.py -v`
Expected: all PASS (the new suite plus the existing cascade-delete test, which exercises the same `kb_edge` table and must still pass unmodified).

- [ ] **Step 2: Full end-to-end wikilink flow in the browser**

Using `claude-in-chrome`:
1. Create note "Alpha" with some distinctive content, save it.
2. Create note "Beta", type `[[Alpha`, select it from the dropdown, save Beta.
3. Open Alpha — verify the "⤺ Backlinks" section shows Beta.
4. Open the Graph tab for Alpha — verify a bold, accent-colored edge to Beta.
5. In Beta, delete the inserted `🔗 Alpha` link text, save again — verify Alpha's backlinks section becomes empty on next load.

- [ ] **Step 3: Regression-check the pre-existing insertion paths**

Using `claude-in-chrome`:
1. In the Kontext panel's "Verwandte Notizen" list for any note, click the existing "⊕ Backlink" button on an item — verify it still inserts a `🔗 {title}` link exactly as before (this plan must not have changed `insertBacklink` itself, only added a new caller and a save-time side effect).
2. Save that note — verify the newly-inserted link now also produces a manual `kb_edge` row (check via `GET /api/kb/{id}/backlinks` on the target note, or the Graph tab's edge styling) — this is the "old backlinks retroactively become real edges" bonus called out in the spec.
3. Use LookupCard's "In KB übernehmen" flow once — verify it still inserts a backlink and navigates correctly, unaffected by this plan.

Expected: both pre-existing flows behave exactly as before this plan, and now additionally produce real `kb_edge` rows on save.

- [ ] **Step 4: Update the spec status**

In `docs/superpowers/specs/2026-07-29-wikilinks-backlinks-design.md`, change `**Status:** Proposed` to `**Status:** Implemented`.

- [ ] **Step 5: Commit**

```bash
git add docs/superpowers/specs/2026-07-29-wikilinks-backlinks-design.md
git commit -m "docs: mark wikilinks & backlinks spec as implemented"
```
