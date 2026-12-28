"""Regression: the embedding background task must not pin a DB connection
while it awaits embedding / edge building.

2026-10-01: a burst of 30 POST /api/messages left 30 tasks each holding the
outer SessionLocal() transaction while embed_message() asked the pool for a
second connection. Pool is 10+20=30, so every task waited on a connection
none of them would release -> the API hung until restarted.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

import models
from apps import message_intelligence
from routes import messages as messages_routes


class _FakeSession:
    def __init__(self, message):
        self.closed = False
        self._message = message

    def query(self, *_a, **_k):
        q = MagicMock()
        q.filter.return_value.first.return_value = self._message
        return q

    def rollback(self):
        pass

    def close(self):
        self.closed = True


@pytest.mark.asyncio
async def test_session_is_closed_before_embedding_and_edge_building(monkeypatch):
    mid, rid = uuid4(), uuid4()
    content = "a long enough browsing history entry"
    message = SimpleNamespace(id=mid, content=content, current_revision_id=rid)
    session = _FakeSession(message)
    monkeypatch.setattr(models, "SessionLocal", lambda: session)

    held_during = {}

    async def fake_embed(self, *_a, **_k):
        held_during["embed"] = not session.closed
        return {"embedding_dimensions": 1536}

    async def fake_edges(*_a, **_k):
        held_during["edges"] = not session.closed

    monkeypatch.setattr(message_intelligence.MessageIntelligenceService, "embed_message", fake_embed)
    monkeypatch.setattr(messages_routes, "process_edge_building", fake_edges)

    await messages_routes.process_embedding_with_debounce(
        str(mid), content, delay_seconds=0, auto_build_edges=True, revision_id=str(rid)
    )

    assert held_during == {"embed": False, "edges": False}, (
        "outer DB session still open while embedding/edge building ran: "
        f"{held_during}"
    )
    assert session.closed


@pytest.mark.asyncio
async def test_session_closed_when_precondition_skips(monkeypatch):
    mid = uuid4()
    session = _FakeSession(None)  # message not found
    monkeypatch.setattr(models, "SessionLocal", lambda: session)

    await messages_routes.process_embedding_with_debounce(str(mid), "x" * 20, delay_seconds=0)

    assert session.closed


# --- request-scoped session ------------------------------------------------
# FastAPI 0.104 runs yield-dependency teardown (get_db's db.close()) only AFTER
# background tasks finish. create_message schedules a task that sleeps 5s and
# then needs its own connections, so the request session must be released by
# the handler itself or every in-flight message pins one pool connection.

def _create_message_db():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    db.query.return_value.filter.return_value.filter.return_value.first.return_value = None
    db.query.return_value.filter.return_value.one.return_value = SimpleNamespace(id=uuid4())
    return db


@pytest.mark.asyncio
async def test_create_message_releases_request_session_before_returning():
    from fastapi import BackgroundTasks
    from schemas import MessageCreate

    db = _create_message_db()
    await messages_routes.create_message(
        message=MessageCreate(session_id="s", content="long enough content here", role="user"),
        background_tasks=BackgroundTasks(),
        auto_classify=False, auto_embed=True, auto_build_edges=True, embed_delay=5,
        db=db,
    )
    db.close.assert_called()
