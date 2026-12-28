"""Immutable Work composition and optimistic full-document replacement."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable
from uuid import UUID

from sqlalchemy.orm import Session

from models import Message, Work, WorkRevision, WorkRevisionNode
from schemas import WorkDocumentInput, WorkNodeInput


class InvalidWork(ValueError):
    """The proposed Work document violates a composition invariant."""


class WorkConflict(Exception):
    """The caller attempted to replace a Work from a stale base revision."""

    def __init__(self, current_revision_id: UUID):
        self.current_revision_id = current_revision_id
        super().__init__(f"Work changed; current revision is {current_revision_id}")


def _normalise(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("\r\n", "\n").replace("\r", "\n")
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {key: _normalise(value[key]) for key in sorted(value)}
    if isinstance(value, (list, tuple)):
        return [_normalise(item) for item in value]
    return value


def _as_document(document: WorkDocumentInput | dict[str, Any]) -> WorkDocumentInput:
    if isinstance(document, WorkDocumentInput):
        document = document.model_dump(
            mode="python",
            include=set(WorkDocumentInput.model_fields),
        )
    return WorkDocumentInput.model_validate(document)


def _canonical_document(document: WorkDocumentInput | dict[str, Any]) -> dict[str, Any]:
    raw = _as_document(document).model_dump(mode="python")
    raw["nodes"] = sorted(raw["nodes"], key=lambda node: str(node["node_id"]))
    return _normalise(raw)


def canonical_hash(document: WorkDocumentInput | dict[str, Any]) -> str:
    """Return a stable SHA-256 for a complete Work document.

    Node input order is presentation noise. Stable node identity determines its
    canonical position in the hash document, while each node's sibling
    ``position`` remains part of the hashed content.
    """

    encoded = json.dumps(
        _canonical_document(document),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_nodes(nodes: Iterable[WorkNodeInput]) -> None:
    """Validate identity, parentage and ordering for one outline snapshot."""

    parsed = [
        node if isinstance(node, WorkNodeInput) else WorkNodeInput.model_validate(node)
        for node in nodes
    ]
    by_id: dict[UUID, WorkNodeInput] = {}
    for node in parsed:
        if node.node_id in by_id:
            raise InvalidWork(f"duplicate node id: {node.node_id}")
        by_id[node.node_id] = node

    sibling_positions: set[tuple[UUID | None, int]] = set()
    for node in parsed:
        if node.parent_node_id is not None and node.parent_node_id not in by_id:
            raise InvalidWork(
                f"missing parent {node.parent_node_id} for node {node.node_id}"
            )
        sibling_key = (node.parent_node_id, node.position)
        if sibling_key in sibling_positions:
            raise InvalidWork(
                f"duplicate sibling position {node.position} under {node.parent_node_id}"
            )
        sibling_positions.add(sibling_key)

    state: dict[UUID, int] = {}

    def visit(node_id: UUID) -> None:
        marker = state.get(node_id, 0)
        if marker == 1:
            raise InvalidWork(f"cycle involving node {node_id}")
        if marker == 2:
            return
        state[node_id] = 1
        parent_id = by_id[node_id].parent_node_id
        if parent_id is not None:
            visit(parent_id)
        state[node_id] = 2

    for node_id in by_id:
        visit(node_id)


def _validate_note_ids(
    db: Session,
    nodes: Iterable[WorkNodeInput],
    allowed_missing: set[UUID] | None = None,
) -> set[UUID]:
    note_ids = {node.note_id for node in nodes if node.note_id is not None}
    if not note_ids:
        return set()
    rows = (
        db.query(Message.id)
        .filter(Message.id.in_(note_ids))
        .order_by(Message.id.asc())
        .with_for_update(read=True)
        .all()
    )
    found = {row[0] for row in rows}
    missing = note_ids - found
    newly_missing = sorted(missing - (allowed_missing or set()), key=str)
    if newly_missing:
        raise InvalidWork(
            "missing Note reference(s): "
            + ", ".join(str(note_id) for note_id in newly_missing)
        )
    return missing


def _stored_nodes(document: dict[str, Any], revision_id: UUID) -> list[WorkRevisionNode]:
    return [
        WorkRevisionNode(
            revision_id=revision_id,
            node_id=UUID(node["node_id"]),
            parent_node_id=(UUID(node["parent_node_id"]) if node["parent_node_id"] else None),
            note_id=UUID(node["note_id"]) if node["note_id"] else None,
            position=node["position"],
            kind=node["kind"],
            title_override=node["title_override"],
            synopsis=node["synopsis"],
            node_status=node["node_status"],
            target_words=node["target_words"],
            include_in_compile=node["include_in_compile"],
            metadata_json=node["metadata"],
        )
        for node in document["nodes"]
    ]


def _node_payload(
    node: WorkRevisionNode,
    missing_note_ids: set[UUID] | None = None,
) -> dict[str, Any]:
    return {
        "node_id": str(node.node_id),
        "parent_node_id": str(node.parent_node_id) if node.parent_node_id else None,
        "note_id": str(node.note_id) if node.note_id else None,
        "position": node.position,
        "kind": node.kind,
        "title_override": node.title_override,
        "synopsis": node.synopsis,
        "node_status": node.node_status,
        "target_words": node.target_words,
        "include_in_compile": node.include_in_compile,
        "metadata": node.metadata_json or {},
        "note_missing": bool(
            node.note_id is not None and node.note_id in (missing_note_ids or set())
        ),
    }


def _ordered_node_payloads(
    nodes: Iterable[WorkRevisionNode],
    missing_note_ids: set[UUID] | None = None,
) -> list[dict[str, Any]]:
    children: dict[UUID | None, list[WorkRevisionNode]] = defaultdict(list)
    for node in nodes:
        children[node.parent_node_id].append(node)
    for siblings in children.values():
        siblings.sort(key=lambda item: (item.position, str(item.node_id)))

    ordered: list[dict[str, Any]] = []

    def append_branch(parent_id: UUID | None) -> None:
        for node in children.get(parent_id, []):
            ordered.append(_node_payload(node, missing_note_ids))
            append_branch(node.node_id)

    append_branch(None)
    return ordered


def _load_revision_nodes(db: Session, revision_id: UUID) -> list[WorkRevisionNode]:
    return db.query(WorkRevisionNode).filter(
        WorkRevisionNode.revision_id == revision_id
    ).all()


def _work_payload(
    work: Work,
    revision: WorkRevision,
    nodes: Iterable[WorkRevisionNode],
    missing_note_ids: set[UUID] | None = None,
) -> dict[str, Any]:
    return {
        "work_id": str(work.id),
        "revision_id": str(revision.id),
        "title": revision.title,
        "work_type": revision.work_type,
        "status": revision.status,
        "nodes": _ordered_node_payloads(nodes, missing_note_ids),
    }


def create_work(
    db: Session,
    document: WorkDocumentInput | dict[str, Any],
) -> dict[str, Any]:
    parsed = _as_document(document)
    validate_nodes(parsed.nodes)
    missing_note_ids = _validate_note_ids(db, parsed.nodes)
    canonical = _canonical_document(parsed)

    work_id = uuid.uuid4()
    revision_id = uuid.uuid4()
    work = Work(id=work_id, current_revision_id=revision_id)
    revision = WorkRevision(
        id=revision_id,
        work_id=work_id,
        parent_revision_id=None,
        title=canonical["title"],
        work_type=canonical["work_type"],
        status=canonical["status"],
        content_hash=canonical_hash(parsed),
        change_kind="initial",
    )
    nodes = _stored_nodes(canonical, revision_id)
    db.add(work)
    db.add(revision)
    db.add_all(nodes)
    db.commit()
    return _work_payload(work, revision, nodes, missing_note_ids)


def replace_work(
    db: Session,
    work_id: UUID,
    base_revision_id: UUID,
    document: WorkDocumentInput | dict[str, Any],
) -> dict[str, Any] | None:
    work = (
        db.query(Work)
        .filter(Work.id == work_id, Work.deleted_at.is_(None))
        .with_for_update()
        .one_or_none()
    )
    if work is None:
        return None
    if work.current_revision_id != base_revision_id:
        raise WorkConflict(work.current_revision_id)

    parsed = _as_document(document)
    validate_nodes(parsed.nodes)
    current_revision = db.query(WorkRevision).filter(
        WorkRevision.id == work.current_revision_id
    ).one()
    current_nodes = _load_revision_nodes(db, current_revision.id)
    base_note_ids = {
        node.note_id for node in current_nodes if node.note_id is not None
    }
    missing_note_ids = _validate_note_ids(
        db,
        parsed.nodes,
        allowed_missing=base_note_ids,
    )
    canonical = _canonical_document(parsed)
    content_hash = canonical_hash(parsed)

    if content_hash == current_revision.content_hash:
        return {
            "work": _work_payload(
                work,
                current_revision,
                current_nodes,
                missing_note_ids,
            ),
            "changed": False,
        }

    current_node_document = sorted(
        (
            {
                key: value
                for key, value in _node_payload(node).items()
                if key != "note_missing"
            }
            for node in current_nodes
        ),
        key=lambda node: node["node_id"],
    )
    change_kind = (
        "metadata" if canonical["nodes"] == current_node_document else "structure"
    )
    revision_id = uuid.uuid4()
    revision = WorkRevision(
        id=revision_id,
        work_id=work.id,
        parent_revision_id=current_revision.id,
        title=canonical["title"],
        work_type=canonical["work_type"],
        status=canonical["status"],
        content_hash=content_hash,
        change_kind=change_kind,
    )
    nodes = _stored_nodes(canonical, revision_id)
    db.add(revision)
    db.add_all(nodes)
    db.flush()
    work.current_revision_id = revision.id
    db.commit()
    return {
        "work": _work_payload(work, revision, nodes, missing_note_ids),
        "changed": True,
    }


def get_work(db: Session, work_id: UUID) -> dict[str, Any] | None:
    work = db.query(Work).filter(
        Work.id == work_id,
        Work.deleted_at.is_(None),
    ).one_or_none()
    if work is None:
        return None
    revision = db.query(WorkRevision).filter(
        WorkRevision.id == work.current_revision_id
    ).one()
    nodes = _load_revision_nodes(db, revision.id)
    note_ids = {node.note_id for node in nodes if node.note_id is not None}
    found = {
        row[0]
        for row in db.query(Message.id).filter(Message.id.in_(note_ids)).all()
    } if note_ids else set()
    return _work_payload(work, revision, nodes, note_ids - found)


def current_work_references(db: Session, note_id: UUID) -> list[dict[str, str]]:
    """Return current nodes in live Works that reference one stable Note ID."""

    rows = (
        db.query(Work, WorkRevision, WorkRevisionNode)
        .join(WorkRevision, WorkRevision.id == Work.current_revision_id)
        .join(WorkRevisionNode, WorkRevisionNode.revision_id == WorkRevision.id)
        .filter(
            Work.deleted_at.is_(None),
            WorkRevisionNode.note_id == note_id,
        )
        .order_by(Work.created_at.asc(), Work.id.asc(), WorkRevisionNode.node_id.asc())
        .all()
    )
    return [
        {
            "work_id": str(work.id),
            "work_title": revision.title,
            "node_id": str(node.node_id),
        }
        for work, revision, node in rows
    ]


def list_works(db: Session, limit: int, offset: int) -> list[dict[str, Any]]:
    rows = (
        db.query(Work, WorkRevision)
        .join(WorkRevision, WorkRevision.id == Work.current_revision_id)
        .filter(Work.deleted_at.is_(None))
        .order_by(Work.created_at.desc(), Work.id.desc())
        .limit(limit)
        .offset(offset)
        .all()
    )
    return [
        {
            "work_id": str(work.id),
            "revision_id": str(revision.id),
            "title": revision.title,
            "work_type": revision.work_type,
            "status": revision.status,
        }
        for work, revision in rows
    ]


def soft_delete_work(db: Session, work_id: UUID) -> bool:
    work = (
        db.query(Work)
        .filter(Work.id == work_id, Work.deleted_at.is_(None))
        .with_for_update()
        .one_or_none()
    )
    if work is None:
        return False
    work.deleted_at = datetime.now(timezone.utc)
    db.commit()
    return True
