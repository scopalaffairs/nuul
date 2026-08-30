"""
Canvas membership — the ONE place that decides what "a note is on a canvas" means.

There is an open product question, and this module exists so that answering it
later costs one class instead of a rewrite:

  REFERENCE  A canvas card points at an existing message. The same note can sit
             on several canvases and in its original conversation at once.
             Editing it anywhere changes the one shared note.

  COPY       Adding a note to a canvas snapshots it into an independent message
             owned by the canvas. Editing the canvas version leaves the
             original alone.

Nothing outside this module may assume either. routes/canvas.py speaks only in
CanvasCard records and calls the strategy; the stored document carries the
strategy's name, so canvases written under one rule keep working when another
is added.

--------------------------------------------------------------------------
WHERE THE EXISTING MODEL FORCES OUR HAND, EXACTLY
--------------------------------------------------------------------------
`messages.conversation_id` is a single scalar column (models.py:57 — UUID,
nullable=False, with an ON DELETE CASCADE FK declared in tables.sql). There is
no message<->conversation link table anywhere in the schema. So:

  * COPY is what the schema expresses natively. A copied message is a normal
    row whose conversation_id IS the canvas. Deleting the canvas cascades the
    copies away, which is the correct behaviour for snapshots.

  * REFERENCE cannot be expressed by the FK at all. Re-pointing a message's
    conversation_id at a canvas would REMOVE it from its source conversation
    and change kb_edge's conversation_weight, which is derived from
    same-conversation membership. Reference membership therefore lives beside
    the FK, as card records in `conversations.meta`, and touches no message row.

That asymmetry is the whole reason for this seam. It is not a preference: a
reference canvas that stored membership in conversation_id would silently
mutate the user's other conversations.

Both strategies produce the same card shape, so the frontend, the stored
document and the API do not change when the decision is made — only which
class runs.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, asdict
from typing import Any, Dict, Iterable, List

from sqlalchemy.orm import Session

from models import Conversation

from apps.canvas_connections import (
    CanvasConnection,
    parse_connections,
    prune_connections,
)

# Bump when the stored shape changes incompatibly. Readers treat an unknown
# version the way canvas-store.js treats a corrupt payload: as no canvas.
CANVAS_DOC_VERSION = 1

# The marker that makes a conversation a canvas. Written into meta["kind"] so a
# canvas is findable without a schema change and without a second table.
CANVAS_KIND = "canvas"


@dataclass
class CanvasCard:
    """One card on the plane. `message_id` is whatever the strategy decided the
    card should point at — the original note under REFERENCE, the snapshot
    under COPY. Everything else is pure layout."""

    message_id: str
    x: float
    y: float
    z: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Any) -> "CanvasCard":
        if not isinstance(raw, dict):
            raise ValueError("card must be an object")
        try:
            message_id = str(uuid.UUID(str(raw["message_id"])))
        except (KeyError, ValueError, AttributeError, TypeError):
            raise ValueError("card.message_id must be a message UUID")
        try:
            x, y = float(raw["x"]), float(raw["y"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("card.x and card.y must be numbers")
        try:
            z = int(raw.get("z", 0) or 0)
        except (TypeError, ValueError):
            raise ValueError("card.z must be an integer")
        return cls(message_id=message_id, x=x, y=y, z=z)


class CanvasMembership:
    """Strategy base. Subclasses decide only what a card's message_id refers to."""

    name: str = ""

    # A strategy stays registered even when it cannot run, so that a board
    # already written under it still resolves to the rule that wrote it rather
    # than being silently reinterpreted under another. `enabled` is what
    # separates "we know this rule" from "you may write new boards with it" —
    # the HTTP layer refuses a disabled rule at the boundary instead of letting
    # attach() raise NotImplementedError into a 500.
    enabled: bool = True

    def attach(self, db: Session, canvas: Conversation, cards: List[CanvasCard]) -> List[CanvasCard]:
        """Called on every write with the cards the client wants on the board.
        Returns the cards as they should be stored — a strategy may rewrite
        message_id (COPY does; REFERENCE does not)."""
        raise NotImplementedError

    def detach(self, db: Session, canvas: Conversation, removed: Iterable[str]) -> None:
        """Called with message_ids that were on the board and no longer are."""
        raise NotImplementedError


class ReferenceMembership(CanvasMembership):
    """Cards point at the user's existing notes. Adding, moving and removing a
    card is pure layout: no message row is created, altered or deleted, and the
    note keeps living in its own conversation.

    This is what CanvasView already does in the browser — removing a card has
    never touched the note (canvas-view.js `_removeCard`, and
    canvas-view.test.js asserts no DELETE is issued) — so it is the default
    here. That is a default, not a decision: see the module docstring."""

    name = "reference"

    def attach(self, db: Session, canvas: Conversation, cards: List[CanvasCard]) -> List[CanvasCard]:
        # Deliberately nothing. The cards already name the notes they mean.
        return list(cards)

    def detach(self, db: Session, canvas: Conversation, removed: Iterable[str]) -> None:
        # Deliberately nothing. A reference canvas never owned the note, so it
        # has no right to delete it.
        return None


class CopyMembership(CanvasMembership):
    """Snapshot semantics — NOT ENABLED. Sketched so the shape of the decision
    is visible and so choosing it later is a code change here and nowhere else.

    `attach` would, for each card whose message_id is not already a snapshot
    owned by this canvas, insert a new Message with conversation_id=canvas.id,
    role/message_type copied, meta carrying {"canvas_origin_message_id": <src>},
    and return the card re-pointed at the new row. `detach` would delete the
    snapshots it owns — safe precisely because it owns them.

    Two things to settle before enabling, both consequences of reusing the
    message table rather than problems with it:
      * create_message's idempotency guard collapses identical content within
        one conversation (routes/messages.py), so two snapshots of equally
        empty notes would merge. Insert directly rather than through that path.
      * snapshots become normal messages: they get embedded, classified and
        edge-built like any note, and will surface in search. Decide whether a
        snapshot should be indexed before turning this on.
    """

    name = "copy"
    enabled = False

    def attach(self, db: Session, canvas: Conversation, cards: List[CanvasCard]) -> List[CanvasCard]:
        raise NotImplementedError(
            "Copy/snapshot canvases are not enabled. See CopyMembership's docstring."
        )

    def detach(self, db: Session, canvas: Conversation, removed: Iterable[str]) -> None:
        raise NotImplementedError(
            "Copy/snapshot canvases are not enabled. See CopyMembership's docstring."
        )


_STRATEGIES = {s.name: s for s in (ReferenceMembership(), CopyMembership())}

DEFAULT_MEMBERSHIP = ReferenceMembership.name


def get_membership(name: str | None) -> CanvasMembership:
    """Resolve a stored/requested strategy name. Unknown names are rejected
    rather than silently defaulted: a canvas written under a rule we do not
    recognise must not be reinterpreted under a different one."""
    resolved = name or DEFAULT_MEMBERSHIP
    if resolved not in _STRATEGIES:
        raise ValueError(f"unknown canvas membership '{resolved}'")
    return _STRATEGIES[resolved]


def membership_names() -> List[str]:
    return sorted(_STRATEGIES)


def writable_membership_names() -> List[str]:
    """Names a client may write a new board under. A registered-but-disabled
    rule (CopyMembership) is readable but not writable."""
    return sorted(n for n, s in _STRATEGIES.items() if s.enabled)


# ---------------------------------------------------------------- document

def build_doc(membership: CanvasMembership, camera: Dict[str, Any] | None,
              cards: List[CanvasCard],
              connections: Iterable[CanvasConnection] = (),
              work_id: str | None = None) -> Dict[str, Any]:
    """The canvas document as it is stored under conversations.meta.

    Cards are stored as a list, and the list order IS the paint order — index
    0 is furthest back. `z` is carried alongside so an explicit re-stack can
    land later without changing the shape.

    `connections` was added after v1 shipped and CANVAS_DOC_VERSION deliberately
    stayed at 1, for the reason canvas-store.js already records for its own
    `canvas` field: the key is optional in both directions, so a document
    without it reads as a board with no connections and a document carrying it
    stays readable by code that ignores it. Bumping the version would instead
    have made read_doc discard every board that exists today.

    Connections are pruned to the card list here because the card list is
    authoritative on every write — see prune_connections."""
    if work_id is not None:
        if not isinstance(work_id, str):
            raise ValueError("work_id must be a UUID string")
        try:
            work_id = str(uuid.UUID(work_id))
        except ValueError as err:
            raise ValueError("work_id must be a UUID string") from err

    return {
        "kind": CANVAS_KIND,
        "canvas": {
            "v": CANVAS_DOC_VERSION,
            "membership": membership.name,
            "work_id": work_id,
            "camera": _clean_camera(camera),
            "cards": [c.to_dict() for c in cards],
            "connections": [
                c.to_dict() for c in prune_connections(cards, list(connections))
            ],
        },
    }


def read_doc(conversation: Conversation) -> Dict[str, Any] | None:
    """The inverse of build_doc, defensively. Returns None for a conversation
    that is not a canvas or whose document we cannot trust — never raises, and
    never half-reads. Same failure policy as canvas-store.js: a corrupt
    document costs the layout, nothing else."""
    meta = conversation.meta if isinstance(conversation.meta, dict) else {}
    if meta.get("kind") != CANVAS_KIND:
        return None
    doc = meta.get("canvas")
    if not isinstance(doc, dict) or doc.get("v") != CANVAS_DOC_VERSION:
        return None
    if doc.get("membership") not in _STRATEGIES:
        return None
    cards: List[CanvasCard] = []
    for raw in doc.get("cards") or []:
        try:
            cards.append(CanvasCard.from_dict(raw))
        except ValueError:
            continue          # drop the unreadable card, keep the board
    # Lenient: an unreadable connection is dropped, an unknown relation is
    # coerced. Pruned again on the way out because a document written by an
    # older build could carry an edge to a card that is no longer on the
    # board, and the view must never be handed one.
    connections = prune_connections(
        cards, parse_connections(doc.get("connections"), strict=False)
    )
    return {
        "membership": doc["membership"],
        "work_id": _read_work_id(doc.get("work_id")),
        "camera": _clean_camera(doc.get("camera")),
        "cards": cards,
        "connections": connections,
    }


def _read_work_id(work_id: Any) -> str | None:
    if not isinstance(work_id, str):
        return None
    try:
        return str(uuid.UUID(work_id))
    except ValueError:
        return None


def _clean_camera(camera: Any) -> Dict[str, float] | None:
    if not isinstance(camera, dict):
        return None
    try:
        return {"x": float(camera["x"]), "y": float(camera["y"]), "k": float(camera["k"])}
    except (KeyError, TypeError, ValueError):
        return None
