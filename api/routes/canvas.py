"""
Canvas boards, stored as conversations.

A saved canvas IS a conversation row: `session_id = "canvas_<uuid>"`, the
board's name in `title`, and the arrangement in `meta` (see
apps/canvas_membership.build_doc). No new table, no migration — `conversations`
already has the JSONB column, and reusing it is what makes a canvas show up in
/api/conversations as a first-class thing rather than a private side-store.

This module deliberately knows nothing about whether a card references a note
or owns a copy of one. It moves CanvasCard records between the client and
`meta` and lets apps/canvas_membership decide what the ids mean. If you find
yourself about to write "the note" here, write it there instead.
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from apps.canvas_connections import (
    DEFAULT_RELATION,
    CanvasConnection,
    parse_connections,
)
from apps.interpretations import Invalid, promote_connection
from apps.canvas_membership import (
    CANVAS_KIND,
    DEFAULT_MEMBERSHIP,
    CanvasCard,
    build_doc,
    get_membership,
    membership_names,
    writable_membership_names,
    read_doc,
)
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from models import Conversation, get_db
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/canvas")


# ------------------------------------------------------------------ schemas

class CardIn(BaseModel):
    message_id: str
    x: float
    y: float
    z: int = 0


class CameraIn(BaseModel):
    x: float
    y: float
    k: float


class ConnectionIn(BaseModel):
    """A relation the user drew between two cards. `id` is optional so a
    client may let the server mint one; it is the connection's identity, and
    the server never deduplicates by {source, target} — see
    apps/canvas_connections.py."""

    id: Optional[str] = None
    source_message_id: str
    target_message_id: str
    relation: str = DEFAULT_RELATION
    label: str = ""
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class CanvasWrite(BaseModel):
    title: Optional[str] = None
    camera: Optional[CameraIn] = None
    cards: List[CardIn] = Field(default_factory=list)
    connections: List[ConnectionIn] = Field(default_factory=list)
    # Carried on the wire so the choice is explicit and per-board rather than a
    # server-wide constant someone has to grep for. Unknown values are refused.
    membership: str = DEFAULT_MEMBERSHIP
    work_id: Optional[str] = None


class CanvasResponse(BaseModel):
    canvas_id: str
    session_id: str
    title: str
    membership: str
    work_id: Optional[str] = None
    camera: Optional[Dict[str, float]] = None
    cards: List[Dict[str, Any]] = Field(default_factory=list)
    connections: List[Dict[str, Any]] = Field(default_factory=list)
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class CanvasSummary(BaseModel):
    canvas_id: str
    title: str
    card_count: int
    membership: str
    work_id: Optional[str] = None
    updated_at: Optional[str] = None


# -------------------------------------------------------------------- utils

def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _parse_cards(cards: List[CardIn]) -> List[CanvasCard]:
    try:
        return [CanvasCard.from_dict(c.model_dump()) for c in cards]
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


def _parse_connections(connections: List[ConnectionIn]) -> List[CanvasConnection]:
    """Strict: an unknown relation or a self-edge is a client error, answered
    400 the same way an unknown membership is. The lenient policy belongs to
    the read path, in read_doc."""
    try:
        return parse_connections([c.model_dump() for c in connections], strict=True)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


def _parse_work_id(work_id: Optional[str]) -> Optional[str]:
    if work_id is None:
        return None
    try:
        return str(uuid.UUID(work_id))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="work_id must be a UUID string")


def _resolve_membership(name: Optional[str]):
    try:
        membership = get_membership(name)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"unknown membership '{name}'; expected one of {membership_names()}",
        )
    # A disabled rule is a client error, not a server error: CopyMembership is
    # registered so existing boards still resolve, but attach() raises, and
    # without this guard that surfaced as a 500.
    if not membership.enabled:
        raise HTTPException(
            status_code=400,
            detail=(
                f"membership '{membership.name}' is not enabled; "
                f"expected one of {writable_membership_names()}"
            ),
        )
    return membership


def _load_canvas(canvas_id: str, db: Session) -> Conversation:
    try:
        canvas_uuid = uuid.UUID(canvas_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid canvas ID format")
    conversation = db.query(Conversation).filter(Conversation.id == canvas_uuid).first()
    if not conversation:
        raise HTTPException(status_code=404, detail="Canvas not found")
    if read_doc(conversation) is None:
        # Either not a canvas at all, or a document this version cannot read.
        # Both are 404 for this router: it must never reinterpret a
        # conversation it does not understand.
        raise HTTPException(status_code=404, detail="Canvas not found")
    return conversation


def _respond(conversation: Conversation) -> CanvasResponse:
    doc = read_doc(conversation) or {}
    return CanvasResponse(
        canvas_id=str(conversation.id),
        session_id=conversation.session_id,
        title=conversation.title or "Canvas",
        membership=doc.get("membership", DEFAULT_MEMBERSHIP),
        work_id=doc.get("work_id"),
        camera=doc.get("camera"),
        cards=[c.to_dict() for c in doc.get("cards", [])],
        connections=[c.to_dict() for c in doc.get("connections", [])],
        created_at=_iso(conversation.created_at),
        updated_at=_iso(conversation.updated_at),
    )


def _write_doc(conversation: Conversation, doc: Dict[str, Any]) -> None:
    """meta is mapped as JSON, not JSONB (models.py), so SQLAlchemy does NOT
    track in-place mutation. Merging into a fresh dict and reassigning is what
    makes the write actually reach the database."""
    existing = conversation.meta if isinstance(conversation.meta, dict) else {}
    conversation.meta = {**existing, **doc}


# ------------------------------------------------------------------- routes

@router.post("", response_model=CanvasResponse)
async def create_canvas(payload: CanvasWrite, db: Session = Depends(get_db)):
    """Persist the current board as a NEW conversation.

    The conversation is created directly rather than through POST /api/messages
    (the app's usual find-or-create-by-session_id path), because a canvas needs
    its own container even when it holds no messages of its own — which, under
    reference membership, is always."""
    membership = _resolve_membership(payload.membership)
    cards = _parse_cards(payload.cards)
    connections = _parse_connections(payload.connections)

    conversation = Conversation(
        session_id=f"canvas_{uuid.uuid4()}",
        title=(payload.title or "").strip() or "Canvas",
        meta={},
    )
    db.add(conversation)
    db.flush()          # need conversation.id before a strategy can attach to it

    stored = membership.attach(db, conversation, cards)
    camera = payload.camera.model_dump() if payload.camera else None
    _write_doc(conversation, build_doc(
        membership, camera, stored, connections, _parse_work_id(payload.work_id)
    ))

    db.commit()
    db.refresh(conversation)
    return _respond(conversation)


@router.get("", response_model=List[CanvasSummary])
async def list_canvases(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Saved boards, most recently touched first."""
    rows = (
        db.query(Conversation)
        .filter(Conversation.session_id.like("canvas\\_%", escape="\\"))
        .order_by(Conversation.updated_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    summaries = []
    for conversation in rows:
        doc = read_doc(conversation)
        if doc is None:
            continue        # a canvas_ session we cannot read is not offered
        summaries.append(CanvasSummary(
            canvas_id=str(conversation.id),
            title=conversation.title or "Canvas",
            card_count=len(doc["cards"]),
            membership=doc["membership"],
            work_id=doc.get("work_id"),
            updated_at=_iso(conversation.updated_at),
        ))
    return summaries


@router.get("/{canvas_id}", response_model=CanvasResponse)
async def get_canvas(canvas_id: str, db: Session = Depends(get_db)):
    """The stored arrangement. Card CONTENT is not returned: the client already
    fetches GET /api/messages/{id} per card to render it, and that is the same
    call whether the id names an original note or a snapshot — which is exactly
    the property that keeps the membership decision open."""
    return _respond(_load_canvas(canvas_id, db))


@router.put("/{canvas_id}", response_model=CanvasResponse)
async def update_canvas(canvas_id: str, payload: CanvasWrite, db: Session = Depends(get_db)):
    """Replace a board's arrangement. The card list is authoritative — whatever
    is missing from it has left the board, and the strategy is told so."""
    conversation = _load_canvas(canvas_id, db)
    previous = read_doc(conversation) or {"membership": DEFAULT_MEMBERSHIP, "cards": []}

    # A board keeps the rule it was written under. Rewriting a reference canvas
    # as a copy canvas is a migration, not an edit, and is not one of these.
    if payload.membership and payload.membership != previous["membership"]:
        raise HTTPException(
            status_code=409,
            detail=(f"canvas uses membership '{previous['membership']}'; "
                    f"it cannot be rewritten as '{payload.membership}'"),
        )
    membership = _resolve_membership(previous["membership"])
    cards = _parse_cards(payload.cards)
    connections = _parse_connections(payload.connections)

    removed = {c.message_id for c in previous["cards"]} - {c.message_id for c in cards}
    stored = membership.attach(db, conversation, cards)
    membership.detach(db, conversation, removed)

    if payload.title is not None and payload.title.strip():
        conversation.title = payload.title.strip()
    camera = payload.camera.model_dump() if payload.camera else None
    # build_doc prunes the connections against `stored`, so a card that left
    # the board takes its edges with it without this route knowing what a
    # dangling edge is.
    work_id = (
        _parse_work_id(payload.work_id)
        if "work_id" in payload.model_fields_set
        else previous.get("work_id")
    )
    _write_doc(conversation, build_doc(membership, camera, stored, connections, work_id))
    conversation.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(conversation)
    return _respond(conversation)


class PromoteIn(BaseModel):
    statement: Optional[str] = None


@router.post("/{canvas_id}/connections/{connection_id}/promote", response_model=dict, status_code=201)
async def promote(
    canvas_id: str,
    connection_id: str,
    payload: PromoteIn,
    response: Response,
    db: Session = Depends(get_db),
):
    """Promote a drawn connection to a KB interpretation (201), or return the one
    it was already promoted to (200). The board document is not changed."""
    conversation = _load_canvas(canvas_id, db)
    connection = next(
        (c for c in (read_doc(conversation) or {}).get("connections", []) if c.id == connection_id),
        None,
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        view, created = promote_connection(db, conversation.id, connection, payload.statement)
    except Invalid as err:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(err))
    if not created:
        response.status_code = 200
    return view


@router.delete("/{canvas_id}", response_model=dict)
async def delete_canvas(canvas_id: str, db: Session = Depends(get_db)):
    """Delete the board. Under reference membership the conversation owns no
    messages, so the cascade removes nothing the user wrote — the notes stay
    exactly where they are. Under copy membership the cascade would take the
    snapshots, which is also right, because the canvas owned them."""
    conversation = _load_canvas(canvas_id, db)
    doc = read_doc(conversation) or {}
    membership = _resolve_membership(doc.get("membership"))
    membership.detach(db, conversation, [c.message_id for c in doc.get("cards", [])])
    db.delete(conversation)
    db.commit()
    return {"success": True, "canvas_id": canvas_id, "kind": CANVAS_KIND}
