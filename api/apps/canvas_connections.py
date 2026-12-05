"""
Canvas connections — a relation the user drew between two cards on ONE board.

WHAT A CONNECTION IS, AND WHAT IT IS NOT
----------------------------------------------------------------------------
A connection means: "within this brainstorming canvas, I am currently relating
A and B." It is an interpretation local to one conversation. It is NOT an
assertion about the global knowledge graph, and nothing in this module writes
kb_edges.

The boundary is enforced by WHERE the data lives, not by a flag: connections
are stored inside conversations.meta.canvas, so they share the board's blast
radius exactly. Deleting a canvas deletes its interpretations and touches
neither the notes nor kb_edges — the same contract ReferenceMembership.detach
already keeps. There is deliberately no `scope: "canvas"` field; the storage
location is the scope, and a redundant field is one more thing that can
disagree with reality.

THE PROMOTION SEAM
----------------------------------------------------------------------------
`POST /api/canvas/{canvas_id}/connections/{connection_id}/promote` calls
`apps.interpretations.promote_connection`. It records the connection as one
`interpretations` row (kind `interpretation`, author `user`), with both
endpoint notes pinned at their current revisions as `supports` evidence and
`promoted_from_canvas_id` / `promoted_from_connection_id` / `promoted_at` set.
The statement is the request's `statement` or else the connection's `label`.
A repeat returns the existing row. Promotion writes no kb_edge row and does not
change the board document: the connection stays canvas-local and grows no
field, and deleting the board leaves the promoted interpretation in place.

THE MODEL IS A MULTIGRAPH
----------------------------------------------------------------------------
A connection's identity is its `id`. There is NO uniqueness constraint on
{source, target} here or anywhere else on the server. The same two notes may
carry `supports` AND `contrasts`, or two differently labelled readings of the
same pairing — that is ordinary brainstorming, not a data error.

The frontend declines to CREATE a second connection that would be
indistinguishable from an existing one (canvas-connections.js
`effectivelyIdentical`). That is interaction policy about what a drag does. It
must never leak into this module: a client that sends two identical
connections gets two connections back.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

# relation name -> is it directional? `directed` is the single source of truth
# for two things at once: whether the edge draws an arrowhead, and therefore
# whether A->B and B->A are distinguishable at all. One flag, two consumers,
# no chance of the two disagreeing.
RELATION_TYPES: Dict[str, bool] = {
    "relates": False,
    "leads_to": True,
    "contrasts": False,
    "supports": False,
    "questions": False,
}

DEFAULT_RELATION = "relates"
MAX_LABEL_LEN = 280


def relation_names() -> List[str]:
    return sorted(RELATION_TYPES)


def _now_iso() -> str:
    return datetime.utcnow().isoformat()


def _as_message_uuid(value: Any, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise ValueError(f"connection.{field} must be a message UUID")


def _as_iso(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


@dataclass
class CanvasConnection:
    """One relation drawn between two cards. `source_message_id` and
    `target_message_id` name the notes those cards stand for — the board
    already enforces one card per note, so a message id IS the stable
    canvas-local card identity.

    If duplicate cards of one note or copy membership ever land, these
    endpoints need a migration to a synthetic card id. That is the known cost
    of the current choice, recorded here rather than discovered later."""

    id: str
    source_message_id: str
    target_message_id: str
    relation: str = DEFAULT_RELATION
    label: str = ""
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Any, strict: bool = False) -> "CanvasConnection":
        """`strict` selects the write-side policy: an unknown relation is a
        caller error the route turns into a 400. Lenient (the read side)
        coerces it to the default instead, so a document written by a future
        version still shows its edges rather than losing them."""
        if not isinstance(raw, dict):
            raise ValueError("connection must be an object")

        source = _as_message_uuid(raw.get("source_message_id"), "source_message_id")
        target = _as_message_uuid(raw.get("target_message_id"), "target_message_id")
        if source == target:
            raise ValueError("a connection needs two different notes")

        relation = raw.get("relation") or DEFAULT_RELATION
        if relation not in RELATION_TYPES:
            if strict:
                raise ValueError(
                    f"unknown relation '{relation}'; expected one of {relation_names()}"
                )
            relation = DEFAULT_RELATION

        # A connection whose id is missing or unreadable is still a meaningful
        # relation; minting a name for it is strictly better than dropping it.
        try:
            connection_id = str(uuid.UUID(str(raw["id"])))
        except (KeyError, ValueError, AttributeError, TypeError):
            connection_id = str(uuid.uuid4())

        label = str(raw.get("label") or "").strip()[:MAX_LABEL_LEN]

        created_at = _as_iso(raw.get("created_at")) or _now_iso()
        updated_at = _as_iso(raw.get("updated_at")) or created_at

        return cls(
            id=connection_id,
            source_message_id=source,
            target_message_id=target,
            relation=relation,
            label=label,
            created_at=created_at,
            updated_at=updated_at,
        )


def parse_connections(raws: Any, strict: bool = False) -> List[CanvasConnection]:
    """Parse a list of raw connections.

    Lenient mode drops an unreadable entry and keeps the board — the same
    policy CanvasCard.from_dict and canvas-store.js already follow. Strict
    mode propagates the error so the route can answer 400.

    The only thing collapsed here is a REPEATED `id`, because two connections
    sharing an id would make editing and deleting ambiguous. That is identity,
    not pair deduplication: see the module docstring.
    """
    parsed: List[CanvasConnection] = []
    seen_ids = set()
    for raw in raws or []:
        try:
            connection = CanvasConnection.from_dict(raw, strict=strict)
        except ValueError:
            if strict:
                raise
            continue
        if connection.id in seen_ids:
            continue
        seen_ids.add(connection.id)
        parsed.append(connection)
    return parsed


def prune_connections(cards: Iterable[Any], connections: Iterable[CanvasConnection]
                      ) -> List[CanvasConnection]:
    """Drop connections whose endpoints are not on the board.

    The card list is authoritative on every write (update_canvas derives its
    `removed` set from it), so connections obey the same authority or a
    removed card leaves a dangling edge in the stored document.
    """
    on_board = {c.message_id for c in cards}
    return [
        c for c in connections
        if c.source_message_id in on_board and c.target_message_id in on_board
    ]
