"""Work composition schema contracts, including real Postgres persistence."""
import os
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import DateTime, create_engine, event, text
from sqlalchemy.orm import sessionmaker

import models
from apps.work_composition import (
    InvalidWork,
    WorkConflict,
    canonical_hash,
    create_work,
    current_work_references,
    get_work,
    list_works,
    replace_work,
    soft_delete_work,
    validate_nodes,
)
from schemas import WorkDocumentInput, WorkNodeInput, WorkReplaceInput


pytestmark = pytest.mark.integration

ADMIN_URL = os.getenv("DATABASE_URL", "postgresql://agent:secret@postgres:5432/agentic")
MIGRATION_PATH = Path(__file__).parents[1] / "migrations" / "007_work_compositions.sql"


def _admin_engine():
    return create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="module")
def work_schema_db():
    """A disposable database: persistence checks never touch app data."""
    try:
        admin = _admin_engine()
        with admin.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as err:  # pragma: no cover - environment dependent
        pytest.skip(f"no database reachable: {err}")

    dbname = f"work_schema_test_{uuid.uuid4().hex[:12]}"
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))

    test_url = ADMIN_URL.rsplit("/", 1)[0] + f"/{dbname}"
    engine = create_engine(test_url)
    try:
        migration_sql = MIGRATION_PATH.read_text()
        with engine.begin() as conn:
            conn.execute(text(migration_sql))
            conn.execute(text(migration_sql))
            # The service deliberately queries only Message identities when it
            # validates Note references. Keep this disposable fixture focused
            # on the Work schema while still exercising that real query.
            conn.execute(text("CREATE TABLE messages (id UUID PRIMARY KEY)"))
        yield sessionmaker(bind=engine, autoflush=False)
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :d"
            ), {"d": dbname})
            conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}"'))
        admin.dispose()


def test_work_model_uses_stable_identity_and_immutable_revision_tables():
    assert models.Work.__tablename__ == "works"
    assert models.WorkRevision.__tablename__ == "work_revisions"
    assert models.WorkRevisionNode.__tablename__ == "work_revision_nodes"
    assert models.Work.current_revision_id.nullable is False
    assert models.WorkRevisionNode.note_id.nullable is True


@pytest.mark.parametrize(
    "model,column_name",
    [
        (models.Work, "created_at"),
        (models.Work, "deleted_at"),
        (models.WorkRevision, "created_at"),
    ],
)
def test_work_timestamp_columns_are_timezone_aware(model, column_name):
    column = getattr(model, column_name).property.columns[0]
    assert isinstance(column.type, DateTime)
    assert column.type.timezone is True


def test_work_revision_cycle_persists_and_reads_back(work_schema_db):
    """The deferred current-revision FK admits an atomic initial structure."""
    work_id, revision_id, node_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db = work_schema_db()
    try:
        db.add(models.Work(id=work_id, current_revision_id=revision_id))
        db.add(models.WorkRevision(
            id=revision_id,
            work_id=work_id,
            title="Research notes",
            work_type="research",
            status="active",
            content_hash="a" * 64,
            change_kind="initial",
        ))
        db.add(models.WorkRevisionNode(
            revision_id=revision_id,
            node_id=node_id,
            position=0,
            kind="section",
        ))
        db.commit()
    finally:
        db.close()

    db = work_schema_db()
    try:
        work = db.query(models.Work).filter(models.Work.id == work_id).one()
        node = db.query(models.WorkRevisionNode).filter(
            models.WorkRevisionNode.revision_id == revision_id,
            models.WorkRevisionNode.node_id == node_id,
        ).one()
        assert work.current_revision_id == revision_id
        assert node.note_id is None
        assert node.metadata_json == {}
    finally:
        db.close()


def test_work_revision_history_may_reuse_an_earlier_content_hash(work_schema_db):
    """The DB permits repeating a hash across a Work's history.

    `replace_work`'s no-op check (below) only compares the incoming hash
    against the *current* revision — it is what actually stops a canonical
    no-op from being persisted as a second revision. There is no DB-level
    uniqueness across a Work's whole history: a real structural change that
    happens to land back on an earlier state (e.g. add a node, then remove
    it) must be a normal new revision, not an IntegrityError.
    """
    work_id, first_revision_id = uuid.uuid4(), uuid.uuid4()
    db = work_schema_db()
    try:
        db.add(models.Work(id=work_id, current_revision_id=first_revision_id))
        db.add(models.WorkRevision(
            id=first_revision_id,
            work_id=work_id,
            title="Research notes",
            work_type="research",
            status="active",
            content_hash="b" * 64,
            change_kind="initial",
        ))
        db.commit()

        db.add(models.WorkRevision(
            id=uuid.uuid4(),
            work_id=work_id,
            parent_revision_id=first_revision_id,
            title="Research notes",
            work_type="research",
            status="active",
            content_hash="b" * 64,
            change_kind="structure",
        ))
        db.commit()

        assert db.query(models.WorkRevision).filter(
            models.WorkRevision.work_id == work_id
        ).count() == 2
    finally:
        db.rollback()
        db.close()


def _uuid(name):
    return uuid.uuid5(uuid.NAMESPACE_URL, f"nuul-work-test:{name}")


def _node(name, position, *, parent=None, note=None, **overrides):
    values = {
        "node_id": _uuid(name),
        "parent_node_id": _uuid(parent) if parent else None,
        "note_id": _uuid(note) if note else None,
        "position": position,
        "kind": "section",
        "title_override": None,
        "synopsis": None,
        "node_status": "idea",
        "target_words": None,
        "include_in_compile": True,
        "metadata": {},
    }
    values.update(overrides)
    return WorkNodeInput(**values)


def _document(*, title="Essay", nodes=None, **overrides):
    values = {
        "title": title,
        "work_type": "essay",
        "status": "active",
        "nodes": nodes or [],
    }
    values.update(overrides)
    return WorkDocumentInput(**values)


def test_work_input_contracts_reject_invalid_positions_and_apply_defaults():
    document = WorkDocumentInput(title="Draft")
    assert document.work_type == "essay"
    assert document.status == "active"
    assert document.nodes == []

    with pytest.raises(ValidationError):
        _node("bad-position", -1)


def test_canonical_hash_ignores_input_node_order_but_not_sibling_position():
    left = _document(nodes=[_node("b", 1), _node("a", 0)])
    right = _document(nodes=[_node("a", 0), _node("b", 1)])
    assert canonical_hash(left) == canonical_hash(right)

    moved = right.model_copy(deep=True)
    moved.nodes[0].position = 2
    assert canonical_hash(left) != canonical_hash(moved)


def test_canonical_hash_normalises_crlf_and_recursively_sorts_metadata_keys():
    left = _document(
        title="Line one\r\nLine two",
        nodes=[_node(
            "a",
            0,
            synopsis="A\r\nB",
            metadata={"z": {"b": "C\r\nD", "a": 1}, "a": ["E\r\nF"]},
        )],
    )
    right = _document(
        title="Line one\nLine two",
        nodes=[_node(
            "a",
            0,
            synopsis="A\nB",
            metadata={"a": ["E\nF"], "z": {"a": 1, "b": "C\nD"}},
        )],
    )
    assert canonical_hash(left) == canonical_hash(right)


@pytest.mark.parametrize(
    ("nodes", "message"),
    [
        ([_node("a", 0), _node("a", 1)], "duplicate node"),
        ([_node("a", 0, parent="missing")], "missing parent"),
        ([_node("a", 0, parent="b"), _node("b", 0, parent="a")], "cycle"),
        ([_node("a", 0), _node("b", 0)], "sibling position"),
    ],
)
def test_validate_nodes_rejects_invalid_trees(nodes, message):
    with pytest.raises(InvalidWork, match=message):
        validate_nodes(nodes)


def test_create_get_list_replace_noop_conflict_and_soft_delete(work_schema_db):
    db = work_schema_db()
    try:
        created = create_work(db, _document(title="Research\r\nEssay"))
        work_id = uuid.UUID(created["work_id"])
        first_revision_id = uuid.UUID(created["revision_id"])
        assert created["title"] == "Research\nEssay"
        assert created["nodes"] == []
        assert get_work(db, work_id) == created
        assert str(work_id) in {
            item["work_id"] for item in list_works(db, 20, 0)
        }

        unchanged = replace_work(
            db,
            work_id,
            first_revision_id,
            _document(title="Research\nEssay"),
        )
        assert unchanged == {"work": created, "changed": False}
        assert db.query(models.WorkRevision).filter(
            models.WorkRevision.work_id == work_id
        ).count() == 1

        changed = replace_work(
            db,
            work_id,
            first_revision_id,
            _document(title="Revised Essay"),
        )
        assert changed["changed"] is True
        assert changed["work"]["title"] == "Revised Essay"
        assert changed["work"]["revision_id"] != str(first_revision_id)
        current = db.query(models.Work).filter(models.Work.id == work_id).one()
        assert str(current.current_revision_id) == changed["work"]["revision_id"]

        with pytest.raises(WorkConflict) as conflict:
            replace_work(db, work_id, first_revision_id, _document(title="Stale"))
        assert conflict.value.current_revision_id == current.current_revision_id

        assert soft_delete_work(db, work_id) is True
        assert get_work(db, work_id) is None
        assert str(work_id) not in {
            item["work_id"] for item in list_works(db, 20, 0)
        }
        assert soft_delete_work(db, work_id) is False
    finally:
        db.close()


def test_replace_work_may_revert_to_an_earlier_non_current_revisions_state(
    work_schema_db,
):
    """Reverting content to match an earlier (non-current) revision works.

    revision A (empty) -> revision B (one node) -> revision C (empty again,
    matching A's canonical hash exactly). The no-op check in `replace_work`
    only compares against the *current* revision (B), so C is a real
    structural change and must persist as a normal new revision rather than
    raising IntegrityError against the old over-strict unique constraint.
    """
    db = work_schema_db()
    try:
        created = create_work(db, _document(title="Revert test"))
        work_id = uuid.UUID(created["work_id"])
        revision_a = uuid.UUID(created["revision_id"])

        added = replace_work(
            db,
            work_id,
            revision_a,
            _document(title="Revert test", nodes=[_node("a", 0)]),
        )
        assert added["changed"] is True
        revision_b = uuid.UUID(added["work"]["revision_id"])

        removed = replace_work(
            db,
            work_id,
            revision_b,
            _document(title="Revert test", nodes=[]),
        )
        assert removed["changed"] is True
        revision_c = uuid.UUID(removed["work"]["revision_id"])
        assert revision_c not in (revision_a, revision_b)
        assert removed["work"]["nodes"] == []

        assert db.query(models.WorkRevision).filter(
            models.WorkRevision.work_id == work_id
        ).count() == 3

        current = db.query(models.Work).filter(models.Work.id == work_id).one()
        assert current.current_revision_id == revision_c
    finally:
        db.close()


def test_replace_work_may_revert_a_sibling_move_back_to_an_earlier_state(
    work_schema_db,
):
    """Moving a node down, then back up, must not raise IntegrityError.

    The resulting canonical content (and hash) after the second move is
    identical to the pre-move state, but not the current (post-first-move)
    revision, exercising the same non-current-hash-reuse path as the
    add/remove case above via `position` instead of node presence.
    """
    db = work_schema_db()
    try:
        created = create_work(
            db,
            _document(title="Move test", nodes=[_node("a", 0), _node("b", 1)]),
        )
        work_id = uuid.UUID(created["work_id"])
        revision_a = uuid.UUID(created["revision_id"])

        moved_down = replace_work(
            db,
            work_id,
            revision_a,
            _document(title="Move test", nodes=[_node("a", 1), _node("b", 0)]),
        )
        assert moved_down["changed"] is True
        revision_b = uuid.UUID(moved_down["work"]["revision_id"])

        moved_back = replace_work(
            db,
            work_id,
            revision_b,
            _document(title="Move test", nodes=[_node("a", 0), _node("b", 1)]),
        )
        assert moved_back["changed"] is True
        revision_c = uuid.UUID(moved_back["work"]["revision_id"])
        assert revision_c not in (revision_a, revision_b)

        assert db.query(models.WorkRevision).filter(
            models.WorkRevision.work_id == work_id
        ).count() == 3
    finally:
        db.close()


def test_work_timestamps_remain_current_utc_in_a_non_utc_session(work_schema_db):
    """Naive Work defaults must not be interpreted in the session time zone."""
    db = work_schema_db()
    try:
        db.execute(text("SET TIME ZONE 'America/Los_Angeles'"))
        created = create_work(db, _document(title="Timezone-safe Work"))
        work_id = uuid.UUID(created["work_id"])
        initial_revision_id = uuid.UUID(created["revision_id"])

        changed = replace_work(
            db,
            work_id,
            initial_revision_id,
            _document(title="Timezone-safe Work revised"),
        )
        assert changed["changed"] is True
        assert soft_delete_work(db, work_id) is True

        offsets = db.execute(
            text("""
                SELECT
                    EXTRACT(EPOCH FROM works.created_at - CURRENT_TIMESTAMP),
                    EXTRACT(EPOCH FROM initial_revision.created_at - CURRENT_TIMESTAMP),
                    EXTRACT(EPOCH FROM current_revision.created_at - CURRENT_TIMESTAMP),
                    EXTRACT(EPOCH FROM works.deleted_at - CURRENT_TIMESTAMP)
                FROM works
                JOIN work_revisions AS initial_revision
                    ON initial_revision.id = :initial_revision_id
                JOIN work_revisions AS current_revision
                    ON current_revision.id = works.current_revision_id
                WHERE works.id = :work_id
            """),
            {"work_id": work_id, "initial_revision_id": initial_revision_id},
        ).one()
        assert all(abs(float(offset)) < 60 for offset in offsets)
    finally:
        db.close()


def test_replace_work_ignores_request_base_revision_id_in_canonical_content(work_schema_db):
    """A validated HTTP replace body is still identical document content."""
    db = work_schema_db()
    try:
        created = create_work(db, _document(title="Request body no-op"))
        work_id = uuid.UUID(created["work_id"])
        revision_id = uuid.UUID(created["revision_id"])

        result = replace_work(
            db,
            work_id,
            revision_id,
            WorkReplaceInput(
                base_revision_id=revision_id,
                title="Request body no-op",
            ),
        )

        assert result["changed"] is False
        assert db.query(models.WorkRevision).filter(
            models.WorkRevision.work_id == work_id
        ).count() == 1
    finally:
        db.close()


def test_create_validates_all_note_ids_in_one_query(work_schema_db):
    note_ids = [_uuid("note-one"), _uuid("note-two")]
    db = work_schema_db()
    try:
        db.execute(
            text("INSERT INTO messages (id) VALUES (:first), (:second)"),
            {"first": note_ids[0], "second": note_ids[1]},
        )
        db.commit()
        note_selects = []

        def capture_note_select(_conn, _cursor, statement, _params, _context, _many):
            if "FROM messages" in statement:
                note_selects.append(statement)

        event.listen(db.bind, "before_cursor_execute", capture_note_select)
        try:
            created = create_work(
                db,
                _document(nodes=[
                    _node("one", 0, note="note-one"),
                    _node("two", 1, note="note-two"),
                ]),
            )
        finally:
            event.remove(db.bind, "before_cursor_execute", capture_note_select)

        assert len(note_selects) == 1
        assert {node["note_id"] for node in created["nodes"]} == {
            str(note_id) for note_id in note_ids
        }

        with pytest.raises(InvalidWork, match="missing Note"):
            create_work(
                db,
                _document(title="Missing", nodes=[_node("missing-note", 0, note="absent")]),
            )
    finally:
        db.close()


def test_dangling_note_reads_are_annotated_and_base_reference_remains_editable(
    work_schema_db,
):
    note_id = _uuid("eventually-deleted-note")
    node = _node("dangling-node", 0, note="eventually-deleted-note")
    db = work_schema_db()
    try:
        db.execute(text("INSERT INTO messages (id) VALUES (:note_id)"), {"note_id": note_id})
        db.commit()
        created = create_work(
            db,
            _document(title="Dangling-safe Essay", nodes=[node]),
        )
        work_id = uuid.UUID(created["work_id"])
        first_revision_id = uuid.UUID(created["revision_id"])

        present = get_work(db, work_id)
        assert present["nodes"][0]["note_missing"] is False
        assert current_work_references(db, note_id) == [
            {
                "work_id": str(work_id),
                "work_title": "Dangling-safe Essay",
                "node_id": str(node.node_id),
            }
        ]

        db.execute(text("DELETE FROM messages WHERE id = :note_id"), {"note_id": note_id})
        db.commit()
        dangling = get_work(db, work_id)
        assert dangling["nodes"][0]["note_missing"] is True

        changed_node = node.model_copy(deep=True)
        changed_node.metadata = {"reordered": True}
        changed = replace_work(
            db,
            work_id,
            first_revision_id,
            _document(title="Dangling-safe Essay", nodes=[changed_node]),
        )
        assert changed["changed"] is True
        assert changed["work"]["nodes"][0]["note_missing"] is True

        with pytest.raises(InvalidWork, match="missing Note"):
            replace_work(
                db,
                work_id,
                uuid.UUID(changed["work"]["revision_id"]),
                _document(
                    title="Dangling-safe Essay",
                    nodes=[changed_node, _node("new-node", 1, note="never-existed")],
                ),
            )

        assert soft_delete_work(db, work_id) is True
        assert current_work_references(db, note_id) == []
    finally:
        db.close()
