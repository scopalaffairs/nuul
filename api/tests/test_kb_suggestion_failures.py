import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from unittest.mock import AsyncMock

from apps import kb_suggestion_service as suggestion_module
from apps.kb_discovery import Candidate
from apps.kb_suggestion_service import KBSuggestionService
from routes import kb_suggestions as suggestion_routes


def _completion(content="[]"):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(total_tokens=7),
    )


@pytest.mark.asyncio
async def test_llm_generation_uses_async_openai_client(monkeypatch):
    target_id = str(uuid4())

    class AsyncCompletions:
        async def create(self, **_kwargs):
            await asyncio.sleep(0)
            return _completion(json.dumps([{
                "n": 1,
                "reason": "Shared concern",
                "confidence": 0.8,
            }]))

    client = SimpleNamespace(chat=SimpleNamespace(completions=AsyncCompletions()))
    client.close = AsyncMock()
    monkeypatch.setattr(suggestion_module, "get_async_openai", lambda: client, raising=False)
    service = KBSuggestionService()

    suggestions, tokens = await service._generate_suggestions_llm(
        message=SimpleNamespace(content="Source"),
        candidates=[Candidate(target_id, 0.7, "Neighbor")],
        tags=[],
    )

    assert suggestions == [{
        "target_id": target_id,
        "reason": "Shared concern",
        "confidence": 0.8,
        "similarity": 0.7,
    }]
    assert tokens == 7
    client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_llm_generation_has_a_bounded_deadline(monkeypatch):
    class NeverCompletes:
        async def create(self, **_kwargs):
            await asyncio.Event().wait()

    client = SimpleNamespace(chat=SimpleNamespace(completions=NeverCompletes()))
    client.close = AsyncMock()
    monkeypatch.setattr(suggestion_module, "get_async_openai", lambda: client, raising=False)
    service = KBSuggestionService(llm_timeout_seconds=0.01)

    with pytest.raises(TimeoutError, match="suggestion generation timed out"):
        await service._generate_suggestions_llm(
            message=SimpleNamespace(content="Source"),
            candidates=[Candidate(str(uuid4()), 0.7, "Neighbor")],
            tags=[],
        )
    client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_llm_generation_closes_client_after_upstream_failure(monkeypatch):
    class Fails:
        async def create(self, **_kwargs):
            raise ConnectionError("offline")

    client = SimpleNamespace(chat=SimpleNamespace(completions=Fails()), close=AsyncMock())
    monkeypatch.setattr(suggestion_module, "get_async_openai", lambda: client, raising=False)
    service = KBSuggestionService()

    with pytest.raises(RuntimeError, match="suggestion generation failed"):
        await service._generate_suggestions_llm(
            message=SimpleNamespace(content="Source"),
            candidates=[Candidate(str(uuid4()), 0.7, "Neighbor")],
            tags=[],
        )
    client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_suggest_links_translates_timeout_to_gateway_timeout(monkeypatch):
    class ExistingMessageQuery:
        def filter(self, *_args):
            return self

        def first(self):
            return object()

    class FakeDB:
        def query(self, *_args):
            return ExistingMessageQuery()

    class TimedOutService:
        async def suggest_connections(self, *_args, **_kwargs):
            raise TimeoutError("suggestion generation timed out")

    monkeypatch.setattr(suggestion_routes, "KBSuggestionService", TimedOutService)

    with pytest.raises(HTTPException) as error:
        await suggestion_routes.suggest_links(
            str(uuid4()),
            suggestion_routes.SuggestLinksRequest(),
            FakeDB(),
        )

    assert error.value.status_code == 504
    assert error.value.detail == "Suggestion generation timed out"


@pytest.mark.asyncio
async def test_suggest_links_translates_upstream_failure_to_bad_gateway(monkeypatch):
    class ExistingMessageQuery:
        def filter(self, *_args):
            return self

        def first(self):
            return object()

    class FakeDB:
        def query(self, *_args):
            return ExistingMessageQuery()

    class FailedService:
        async def suggest_connections(self, *_args, **_kwargs):
            raise RuntimeError("upstream failed")

    monkeypatch.setattr(suggestion_routes, "KBSuggestionService", FailedService)

    with pytest.raises(HTTPException) as error:
        await suggestion_routes.suggest_links(
            str(uuid4()),
            suggestion_routes.SuggestLinksRequest(),
            FakeDB(),
        )

    assert error.value.status_code == 502
    assert error.value.detail == "Suggestion generation failed"
