"""Interpretations that pin the note revisions they stand on.

Also owns the one staleness rule every reader of derived data uses:
`changed_revisions`.
"""

from typing import Iterable, Set
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


def changed_revisions(db: Session, revision_ids: Iterable) -> Set[UUID]:
    """The subset whose content_hash differs from the hash of their note's current revision."""
    ids = list({str(r) for r in revision_ids if r})
    if not ids:
        return set()
    rows = db.execute(text("""
        SELECT r.id
        FROM message_revisions r
        JOIN messages m ON m.id = r.message_id
        JOIN message_revisions cur ON cur.id = m.current_revision_id
        WHERE r.id = ANY(CAST(:ids AS uuid[])) AND r.content_hash <> cur.content_hash
    """), {"ids": ids})
    return {UUID(str(row.id)) for row in rows}
