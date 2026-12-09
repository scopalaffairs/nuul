"""Unlinked notes that sound like a given note: the candidate pool for "Verwandtes vorschlagen".

Retrieval is the pgvector search of apps/recall.py over the whole note corpus (recall.SCOPE,
recall.MIN_SIMILARITY, recall.DEPTH per role). A note with any kb_edge to or from the source,
whatever its origin or state, and every note of the source's own conversation never come back.
"""
from dataclasses import dataclass
from typing import List
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.recall import embed, similar

MIN_SOURCE_CHARS = 20
CANDIDATES = 12


@dataclass(frozen=True)
class Candidate:
    id: str
    similarity: float
    content: str


def discover_candidates(db: Session, message_id: UUID, limit: int = CANDIDATES) -> List[Candidate]:
    params = {"id": str(message_id)}
    embedding, content, conversation_id = db.execute(
        text("SELECT embedding::text, content, conversation_id FROM messages WHERE id = :id"), params
    ).one()
    if embedding is None:
        # a synced session has no stored embedding
        try:
            embedding = "[" + ",".join(map(str, embed(content))) + "]"
        except Exception as exc:
            raise RuntimeError("embedding failed") from exc

    # the HNSW scan is filtered by role and scope afterwards, so a wider scan keeps DEPTH reachable
    db.execute(text("SET LOCAL hnsw.ef_search = 100"))
    nearest = {**similar(db, embedding, "user"), **similar(db, embedding, "assistant")}
    linked = {str(row[0]) for row in db.execute(text(
        "SELECT target_id FROM kb_edge WHERE source_id = :id "
        "UNION SELECT source_id FROM kb_edge WHERE target_id = :id"
    ), params)}
    ranked = sorted(nearest.keys() - linked, key=lambda m: -nearest[m])

    rows = db.execute(text("""
        SELECT id, content FROM messages
        WHERE id = ANY(CAST(:ids AS uuid[])) AND conversation_id <> :conversation
        ORDER BY array_position(CAST(:ids AS uuid[]), id) LIMIT :limit
    """), {"ids": ranked, "conversation": conversation_id, "limit": limit})
    return [Candidate(str(message), nearest[str(message)], body) for message, body in rows]
