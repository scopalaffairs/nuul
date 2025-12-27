"""
Knowledge Graph Event Hooks

Integrates KB edge building with message/conversation lifecycle events.
Provides incremental updates when new messages are created or embeddings are added.
"""

import asyncio
from uuid import UUID
from typing import Optional

from sqlalchemy.orm import Session

from models import get_db, Message
from apps.kb_edge_builder import KBEdgeBuilder


async def on_message_embedded(message_id: UUID, background: bool = True):
    """
    Hook: Called when a message gets an embedding.

    Triggers incremental edge computation for the new message.

    Args:
        message_id: The message that was embedded
        background: If True, run in background (non-blocking)
    """
    async def _build():
        db = next(get_db())
        builder = KBEdgeBuilder(k=12)

        try:
            await builder.build_edges_incremental(db, message_ids=[message_id])
        finally:
            db.close()

    if background:
        # Fire and forget
        asyncio.create_task(_build())
    else:
        # Wait for completion
        await _build()


async def on_bulk_import_complete(session_id: str):
    """
    Hook: Called when a bulk import completes.

    Triggers batch edge computation for all new messages in the session.

    Args:
        session_id: The session that was imported
    """
    db = next(get_db())
    builder = KBEdgeBuilder(k=12)

    try:
        # Get all messages in this session
        from models import Conversation

        conv = db.query(Conversation).filter(
            Conversation.session_id == session_id
        ).first()

        if conv:
            messages = db.query(Message).filter(
                Message.conversation_id == conv.id,
                Message.embedding.isnot(None)
            ).all()

            message_ids = [msg.id for msg in messages]

            if message_ids:
                await builder.build_edges_incremental(db, message_ids=message_ids)
    finally:
        db.close()


async def trigger_incremental_build():
    """
    Manual trigger for incremental build.

    Builds edges for all messages without edges.
    """
    from apps.kb_edge_builder import build_edges_batch
    return await build_edges_batch()
