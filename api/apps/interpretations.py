"""Interpretations that pin the note revisions they stand on.

A statement (claim, interpretation, decision, proposal) cites notes through
evidence rows. Each row pins the revision that was current when it was added
and is never rewritten: a review retires it and, on "still supports", appends
a new pin. Status, pin state, support and current_decision are derived at read
time. `changed_revisions` is the one staleness rule every reader of derived
data uses.
"""

from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Set
from uuid import UUID

from models import Interpretation, InterpretationEvidence, Message, MessageRevision
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

KINDS = {"claim", "interpretation", "decision", "proposal"}
AUTHORS = {"user", "assistant"}
STANCES = {"supports", "contradicts"}
VERDICT_REASON = {"still_supports": "repinned", "no_longer_supports": "no_longer_supports"}
EXCERPT = 500
COPY_DEPTH = 8


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


class Conflict(Exception):
    def __init__(self, detail):
        super().__init__(detail)
        self.detail = detail


def parse_as_of(value: Optional[str]) -> Optional[datetime]:
    """ISO string -> naive UTC, the form every revision and pin timestamp is written in."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise Invalid("as_of must be an ISO 8601 timestamp")
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def changed_revisions(
    db: Session, revision_ids: Iterable, as_of: Optional[datetime] = None
) -> Set[UUID]:
    """The subset whose content_hash differs from the hash of their note's current revision.

    With `as_of`, "current" is the newest revision created at or before it.
    """
    ids = list({str(r) for r in revision_ids if r})
    if not ids:
        return set()
    if as_of is None:
        current = """JOIN messages m ON m.id = r.message_id
                     JOIN message_revisions cur ON cur.id = m.current_revision_id"""
    else:
        current = """JOIN LATERAL (
                         SELECT c.content_hash FROM message_revisions c
                         WHERE c.message_id = r.message_id AND c.created_at <= :as_of
                         ORDER BY c.created_at DESC LIMIT 1
                     ) cur ON true"""
    rows = db.execute(text(f"""
        SELECT r.id FROM message_revisions r
        {current}
        WHERE r.id = ANY(CAST(:ids AS uuid[])) AND r.content_hash <> cur.content_hash
    """), {"ids": ids, "as_of": as_of})
    return {UUID(str(row.id)) for row in rows}


def revisions_at(db: Session, message_ids: Iterable, as_of: Optional[datetime] = None) -> Dict[str, dict]:
    """message id -> {id, content} of its revision current at `as_of` (now when None)."""
    ids = list({str(m) for m in message_ids if m})
    if not ids:
        return {}
    if as_of is None:
        sql = """SELECT m.id AS message_id, r.id, r.content FROM messages m
                 JOIN message_revisions r ON r.id = m.current_revision_id
                 WHERE m.id = ANY(CAST(:ids AS uuid[]))"""
    else:
        sql = """SELECT DISTINCT ON (r.message_id) r.message_id, r.id, r.content
                 FROM message_revisions r
                 WHERE r.message_id = ANY(CAST(:ids AS uuid[])) AND r.created_at <= :as_of
                 ORDER BY r.message_id, r.created_at DESC"""
    rows = db.execute(text(sql), {"ids": ids, "as_of": as_of})
    return {str(row.message_id): {"id": str(row.id), "content": row.content} for row in rows}


def _origins(db: Session, message_ids: List[str]) -> Dict[str, str]:
    """Follow meta.copy_of to its root (depth-capped, cycle-safe). Unlinked notes are their own origin."""
    parent: Dict[str, Optional[str]] = {}
    current = {m: m for m in message_ids}
    seen = {m: {m} for m in message_ids}
    for _ in range(COPY_DEPTH):
        missing = {c for c in current.values() if c not in parent}
        if missing:
            for row in db.query(Message.id, Message.meta).filter(Message.id.in_(missing)):
                parent[str(row.id)] = (row.meta or {}).get("copy_of")
            for c in missing:
                parent.setdefault(c, None)
        moved = False
        for m, c in current.items():
            p = parent.get(c)
            if p and p not in seen[m]:
                current[m] = p
                seen[m].add(p)
                moved = True
        if not moved:
            break
    return current


def _stated_at(message: Optional[Message]):
    if message is None:
        return None, "unknown"
    original = (message.meta or {}).get("original_create_time")
    if original:
        return str(original), "original_create_time"
    if message.message_type == "text" and message.created_at:
        return message.created_at.isoformat(), "authored"
    return None, "unknown"


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _status(live: List[dict]) -> str:
    if not live:
        return "no_evidence"
    if any(e["state"] != "current" for e in live):
        return "needs_review"
    if any(e["stance"] == "contradicts" for e in live):
        return "contradictory"
    return "supported"


def interpretation_views(db: Session, ids: Iterable, as_of: Optional[datetime] = None) -> List[dict]:
    """Views of the given rows as they stood at `as_of` (now when None); rows created later are omitted."""
    ids = list({str(i) for i in ids})
    if not ids:
        return []
    query = db.query(Interpretation).filter(Interpretation.id.in_(ids))
    if as_of is not None:
        query = query.filter(Interpretation.created_at <= as_of)
    rows = query.order_by(Interpretation.created_at, Interpretation.id).all()
    if not rows:
        return []
    row_ids = [r.id for r in rows]

    replacements = db.query(Interpretation.id, Interpretation.replaces_id).filter(
        Interpretation.replaces_id.in_(row_ids)
    )
    if as_of is not None:
        replacements = replacements.filter(Interpretation.created_at <= as_of)
    replaced_by: Dict = {}
    for rid, replaces in replacements.order_by(Interpretation.created_at, Interpretation.id):
        replaced_by[replaces] = rid  # newest wins

    pins_query = db.query(InterpretationEvidence).filter(
        InterpretationEvidence.interpretation_id.in_(row_ids)
    )
    if as_of is not None:
        pins_query = pins_query.filter(InterpretationEvidence.added_at <= as_of)
    pins = pins_query.order_by(InterpretationEvidence.added_at, InterpretationEvidence.id).all()

    message_ids = {p.message_id for p in pins}
    messages = {m.id: m for m in db.query(Message).filter(Message.id.in_(message_ids))} if pins else {}
    pinned = {
        r.id: r for r in db.query(MessageRevision.id, MessageRevision.content).filter(
            MessageRevision.id.in_({p.revision_id for p in pins if p.revision_id})
        )
    } if pins else {}
    current = revisions_at(db, message_ids, as_of)
    changed = changed_revisions(db, [p.revision_id for p in pins], as_of)
    origins = _origins(db, [str(m) for m in message_ids if m in messages])

    def pin_view(p: InterpretationEvidence) -> dict:
        message = messages.get(p.message_id)
        if p.revision_id is None or message is None:
            state = "source_deleted"
        else:
            state = "changed_since" if p.revision_id in changed else "current"
        stated_at, basis = _stated_at(message if p.revision_id else None)
        cur = current.get(str(p.message_id)) if message else None
        view = {
            "id": str(p.id),
            "message_id": str(p.message_id),
            "stance": p.stance,
            "state": state,
            "pinned_revision_id": str(p.revision_id) if p.revision_id else None,
            "pinned_excerpt": pinned[p.revision_id].content[:EXCERPT] if p.revision_id in pinned else None,
            "current_revision_id": cur["id"] if cur else None,
            "current_excerpt": cur["content"][:EXCERPT] if cur else None,
            "role": message.role if message and p.revision_id else None,
            "stated_at": stated_at,
            "stated_at_basis": basis,
            "added_at": _iso(p.added_at),
        }
        return view

    def is_live(p: InterpretationEvidence) -> bool:
        return p.retired_at is None or (as_of is not None and p.retired_at > as_of)

    views = []
    for row in rows:
        own = [p for p in pins if p.interpretation_id == row.id]
        live = [pin_view(p) for p in own if is_live(p)]
        retired = [
            {**pin_view(p), "retired_at": _iso(p.retired_at), "retire_reason": p.retire_reason}
            for p in own if not is_live(p)
        ]
        groups: Dict[str, List[str]] = {}
        for e in live:
            if e["stance"] == "supports" and e["state"] == "current":
                groups.setdefault(origins[e["message_id"]], []).append(e["message_id"])
        replacer = replaced_by.get(row.id)
        views.append({
            "id": str(row.id),
            "kind": row.kind,
            "statement": row.statement,
            "author": row.author,
            "status": _status(live),
            "replaces_id": str(row.replaces_id) if row.replaces_id else None,
            "replaced_by_id": str(replacer) if replacer else None,
            "current_decision": row.kind == "decision" and replacer is None,
            "promoted_from": {
                "canvas_id": str(row.promoted_from_canvas_id),
                "connection_id": row.promoted_from_connection_id,
                "promoted_at": _iso(row.promoted_at),
            } if row.promoted_at else None,
            "created_at": _iso(row.created_at),
            "as_of": _iso(as_of),
            "evidence": live,
            "retired": retired,
            "support": {
                "documents": sum(len(m) for m in groups.values()),
                "independent": len(groups),
                "groups": [
                    {"origin_message_id": origin, "message_ids": sorted(members)}
                    for origin, members in sorted(groups.items())
                ],
            },
        })
    return views


def get_view(db: Session, interpretation_id: UUID, as_of: Optional[datetime] = None) -> dict:
    views = interpretation_views(db, [interpretation_id], as_of)
    if not views:
        raise NotFound("Interpretation not found")
    return views[0]


def _uuid(value, what: str) -> UUID:
    try:
        return UUID(str(value))
    except ValueError:
        raise Invalid(f"Invalid {what}")


def _pin_notes(db: Session, interpretation_id: UUID, evidence: List[dict]) -> None:
    """Append one live pin per cited note at its current revision."""
    message_ids = [_uuid(e.get("message_id"), "message_id") for e in evidence]
    if len(set(message_ids)) != len(message_ids):
        raise Invalid("The same note is cited twice")
    if any(e.get("stance") not in STANCES for e in evidence):
        raise Invalid(f"stance must be one of {sorted(STANCES)}")
    notes = {
        m.id: m for m in db.query(Message).filter(Message.id.in_(message_ids)).with_for_update()
    } if message_ids else {}
    now = datetime.utcnow()
    for message_id, e in zip(message_ids, evidence):
        note = notes.get(message_id)
        if note is None:
            raise Invalid(f"Unknown note {message_id}")
        supplied = e.get("revision_id")
        if supplied and _uuid(supplied, "revision_id") != note.current_revision_id:
            raise Conflict({
                "code": "revision_moved",
                "current_revision_id": str(note.current_revision_id),
            })
        db.add(InterpretationEvidence(
            interpretation_id=interpretation_id, message_id=message_id,
            revision_id=note.current_revision_id, stance=e["stance"], added_at=now,
        ))


def create_interpretation(
    db: Session,
    *,
    statement: str,
    kind: str,
    author: str = "user",
    evidence: List[dict] = (),
    replaces_id=None,
    promoted_from_canvas_id: Optional[UUID] = None,
    promoted_from_connection_id: Optional[str] = None,
) -> Interpretation:
    """Insert the statement and its pins in the caller's transaction; the caller commits."""
    if not statement or not statement.strip():
        raise Invalid("statement must not be empty")
    if kind not in KINDS:
        raise Invalid(f"kind must be one of {sorted(KINDS)}")
    if author not in AUTHORS:
        raise Invalid(f"author must be one of {sorted(AUTHORS)}")
    if kind == "decision" and author != "user":
        raise Invalid("Only the user records a decision")
    if replaces_id is not None:
        replaced = db.query(Interpretation).filter(
            Interpretation.id == _uuid(replaces_id, "replaces_id")
        ).first()
        if replaced is None:
            raise Invalid("Unknown replaces_id")
        if kind != "decision" or replaced.kind != "decision":
            raise Invalid("Only a decision replaces a decision")
    now = datetime.utcnow()
    row = Interpretation(
        kind=kind, statement=statement, author=author,
        replaces_id=_uuid(replaces_id, "replaces_id") if replaces_id is not None else None,
        promoted_from_canvas_id=promoted_from_canvas_id,
        promoted_from_connection_id=promoted_from_connection_id,
        promoted_at=now if promoted_from_canvas_id else None,
        created_at=now,
    )
    db.add(row)
    db.flush()
    _pin_notes(db, row.id, list(evidence))
    return row


def review_evidence(db: Session, interpretation_id: UUID, evidence_id: UUID, verdict: str) -> dict:
    """Retire a pin; on still_supports append a pin at the note's current revision. Idempotent per verdict."""
    if verdict not in VERDICT_REASON:
        raise Invalid(f"verdict must be one of {sorted(VERDICT_REASON)}")
    pin = db.query(InterpretationEvidence).filter(
        InterpretationEvidence.id == evidence_id,
        InterpretationEvidence.interpretation_id == interpretation_id,
    ).with_for_update().first()
    if pin is None:
        raise NotFound("Evidence not found")
    reason = VERDICT_REASON[verdict]
    if pin.retired_at is not None:
        if pin.retire_reason != reason:
            raise Conflict({"code": "already_reviewed", "retire_reason": pin.retire_reason})
        return get_view(db, interpretation_id)
    note = None
    if verdict == "still_supports":
        note = db.query(Message).filter(Message.id == pin.message_id).with_for_update().first()
        if pin.revision_id is None or note is None:
            raise Conflict({"code": "source_deleted"})
    pin.retired_at = datetime.utcnow()
    pin.retire_reason = reason
    db.flush()
    if note is not None:
        db.add(InterpretationEvidence(
            interpretation_id=interpretation_id, message_id=pin.message_id,
            revision_id=note.current_revision_id, stance=pin.stance, added_at=pin.retired_at,
        ))
    db.commit()
    return get_view(db, interpretation_id)


def promote_connection(db: Session, canvas_id: UUID, connection, statement: Optional[str] = None):
    """Record a drawn Canvas connection as a KB interpretation. Returns (view, created).

    Writes one interpretations row with both endpoint notes pinned; never the board
    document and never kb_edge. A repeat returns the existing row.
    """
    def existing():
        return db.query(Interpretation.id).filter(
            Interpretation.promoted_from_canvas_id == canvas_id,
            Interpretation.promoted_from_connection_id == connection.id,
        ).scalar()

    found = existing()
    if found:
        return get_view(db, found), False
    statement = (statement or "").strip() or connection.label
    if not statement:
        raise Invalid("statement is required when the connection has no label")
    try:
        row = create_interpretation(
            db, statement=statement, kind="interpretation", author="user",
            evidence=[
                {"message_id": connection.source_message_id, "stance": "supports"},
                {"message_id": connection.target_message_id, "stance": "supports"},
            ],
            promoted_from_canvas_id=canvas_id,
            promoted_from_connection_id=connection.id,
        )
        db.commit()
    except IntegrityError:
        db.rollback()  # a concurrent promotion of the same connection won the unique index
        return get_view(db, existing()), False
    return get_view(db, row.id), True
