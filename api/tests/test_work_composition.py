"""Work composition schema contracts, including real Postgres persistence."""
import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import models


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


def test_work_revision_rejects_duplicate_canonical_hash_for_one_work(work_schema_db):
    """A canonical no-op cannot be persisted as a second revision."""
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
        with pytest.raises(IntegrityError):
            db.commit()
    finally:
        db.rollback()
        db.close()
