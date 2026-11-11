"""Monthly embedding spend cap (EMBEDDING_BUDGET_EUR, default 10).

The cap is enforced where every OpenAI client is built (openai_gateway), so no
call site can bypass it. State lives in a store (Postgres in production); these
tests use an in-memory one.
"""
import asyncio
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from infrastructure.external_apis import embedding_budget as eb

BERLIN = ZoneInfo("Europe/Berlin")


class MemStore:
    def __init__(self):
        self.rows = {}  # month -> [usd, tokens, calls]
        self.fail = False

    def get(self, month):
        if self.fail:
            raise RuntimeError("db down")
        usd, tokens, calls = self.rows.get(month, [0.0, 0, 0])
        return usd, tokens, calls

    def add(self, month, usd, tokens):
        if self.fail:
            raise RuntimeError("db down")
        row = self.rows.setdefault(month, [0.0, 0, 0])
        row[0] += usd
        row[1] += tokens
        row[2] += 1


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BUDGET_EUR", "10")
    monkeypatch.delenv("EMBEDDING_USD_PER_EUR", raising=False)


def _budget(store=None, now=datetime(2026, 10, 15, 12, 0, tzinfo=BERLIN)):
    return eb.EmbeddingBudget(store=store or MemStore(), clock=lambda: now)


def test_cost_uses_model_price_and_is_conservative_for_unknown_models():
    assert eb.cost_usd("text-embedding-3-small", 1_000_000) == pytest.approx(0.02)
    assert eb.cost_usd("text-embedding-3-large", 1_000_000) == pytest.approx(0.13)
    # unknown model -> priced like the most expensive known one
    assert eb.cost_usd("some-future-model", 1_000_000) == pytest.approx(0.13)


def test_record_accumulates_and_status_reports_eur():
    b = _budget()
    b.record("text-embedding-3-large", 10_000_000)  # $1.30
    s = b.status()
    assert s["month"] == "2026-10"
    assert s["spent_eur"] == pytest.approx(1.30)
    assert s["cap_eur"] == 10.0
    assert s["remaining_eur"] == pytest.approx(8.70)
    assert s["tokens"] == 10_000_000 and s["calls"] == 1
    assert s["blocked"] is False and s["warn"] is False


def test_warns_at_80_percent_and_blocks_at_100_percent():
    b = _budget()
    b.record("text-embedding-3-large", 62_000_000)  # $8.06 -> 80.6 %
    assert b.status()["warn"] is True and b.status()["blocked"] is False
    b.check()  # still allowed

    b.record("text-embedding-3-large", 16_000_000)  # +$2.08 -> over 10
    assert b.status()["blocked"] is True
    with pytest.raises(eb.EmbeddingBudgetExceeded) as exc:
        b.check()
    assert "10.00" in str(exc.value) and "2026-10" in str(exc.value)


def test_budget_resets_on_new_month():
    store = MemStore()
    store.rows["2026-10"] = [50.0, 1, 1]  # October blown
    november = datetime(2026, 11, 1, 0, 5, tzinfo=BERLIN)
    b = _budget(store, now=november)
    b.check()  # no raise
    assert b.status()["month"] == "2026-11" and b.status()["spent_eur"] == 0


def test_cap_and_fx_are_configurable(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BUDGET_EUR", "1")
    monkeypatch.setenv("EMBEDDING_USD_PER_EUR", "2")  # $2 == EUR 1
    b = _budget()
    b.record("text-embedding-3-large", 15_400_000)  # $2.002 -> EUR 1.001
    assert b.status()["blocked"] is True


def test_store_errors_fail_open_but_loudly(caplog):
    store = MemStore()
    store.fail = True
    b = _budget(store)
    b.check()  # must not raise: a DB hiccup must not become an outage
    b.record("text-embedding-3-small", 100)  # must not raise either
    assert any("budget" in r.message.lower() for r in caplog.records)


class _FakeEmbeddings:
    def __init__(self, tokens):
        self.calls = 0
        self.tokens = tokens

    async def create(self, **kwargs):
        self.calls += 1
        return SimpleNamespace(usage=SimpleNamespace(total_tokens=self.tokens, prompt_tokens=self.tokens))


def test_guarded_client_blocks_before_calling_openai_and_records_usage():
    store = MemStore()
    b = _budget(store)
    emb = _FakeEmbeddings(tokens=1000)
    client = SimpleNamespace(embeddings=emb)
    eb.guard_async_client(client, budget=b)

    asyncio.run(client.embeddings.create(model="text-embedding-3-small", input="hi"))
    assert emb.calls == 1
    assert store.rows["2026-10"][1] == 1000  # usage recorded

    store.rows["2026-10"][0] = 1000.0  # now over cap
    with pytest.raises(eb.EmbeddingBudgetExceeded):
        asyncio.run(client.embeddings.create(model="text-embedding-3-small", input="hi"))
    assert emb.calls == 1  # OpenAI was NOT called


def test_guarded_client_estimates_tokens_when_usage_is_missing():
    store = MemStore()
    b = _budget(store)

    class NoUsage:
        async def create(self, **kwargs):
            return SimpleNamespace(usage=None)

    client = SimpleNamespace(embeddings=NoUsage())
    eb.guard_async_client(client, budget=b)
    asyncio.run(client.embeddings.create(model="text-embedding-3-small", input="x" * 4000))
    assert store.rows["2026-10"][1] == 1000  # ~chars/4, never recorded as free


def test_gateway_factories_return_guarded_clients(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    from infrastructure.external_apis import openai_gateway as gw

    for client in (gw.get_async_openai(), gw.get_openai()):
        assert getattr(client.embeddings.create, "_embedding_budget_guard", False)
        # resource is cached, so the patch survives repeated attribute access
        assert client.embeddings is client.embeddings
