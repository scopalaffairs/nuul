"""
Monthly spend cap for OpenAI embeddings.

Why this exists: an exhausted OpenAI balance silently breaks embeddings (the API
embeds in a background task after the POST already returned 200), and a runaway
batch import can burn a month's budget in one go. This module counts embedding
spend per calendar month (Europe/Berlin) and refuses further embedding calls once
the cap is reached.

Enforcement point: ``openai_gateway.get_async_openai()`` / ``get_openai()`` — the
single place every OpenAI client is built — wrap ``client.embeddings.create`` with
``guard_*_client``. Call sites need no changes and cannot bypass the cap.

Configuration (env):
- ``EMBEDDING_BUDGET_EUR``    monthly cap, default 10
- ``EMBEDDING_USD_PER_EUR``   FX used to convert OpenAI's USD prices, default 1.0.
  1.0 is deliberately conservative (USD spend is counted as if it were EUR, so
  the cap trips early rather than late). Set it to ~1.1 for a tighter estimate.

Behavior:
- warn at 80 % of the cap (logged, and ``warn`` in ``status()``)
- block at 100 %: ``EmbeddingBudgetExceeded`` is raised *before* OpenAI is called
- a new month starts at zero
- if the usage store is unreachable the guard fails OPEN and logs an error: the
  cap is a safety net, a DB hiccup must not turn into an embedding outage (the
  OpenAI-side budget limit remains the hard backstop)

Only spend that goes through this API is counted; other services (e.g.
scopal-jarvis) need their own limit.
"""
import logging
import os
import time
from datetime import datetime
from typing import Any, Callable, Optional, Protocol
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

# USD per 1M input tokens (OpenAI list prices).
PRICE_USD_PER_1M_TOKENS = {
    "text-embedding-3-small": 0.02,
    "text-embedding-3-large": 0.13,
    "text-embedding-ada-002": 0.10,
}
# Unknown/new model: assume the most expensive one rather than counting it as free.
_UNKNOWN_MODEL_PRICE = max(PRICE_USD_PER_1M_TOKENS.values())

WARN_FRACTION = 0.8
_TZ = ZoneInfo("Europe/Berlin")
_BLOCK_CACHE_S = 30.0       # once blocked, don't re-read the store on every call
_WARN_LOG_EVERY_S = 600.0


class EmbeddingBudgetExceeded(RuntimeError):
    """Raised instead of calling OpenAI when the monthly embedding cap is reached."""


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        logger.error("embedding budget: invalid %s=%r, using %s", name, os.getenv(name), default)
        return default


def cap_eur() -> float:
    return _env_float("EMBEDDING_BUDGET_EUR", 10.0)


def usd_per_eur() -> float:
    return _env_float("EMBEDDING_USD_PER_EUR", 1.0) or 1.0


def cost_usd(model: Optional[str], tokens: int) -> float:
    price = PRICE_USD_PER_1M_TOKENS.get(model or "", _UNKNOWN_MODEL_PRICE)
    return tokens * price / 1_000_000


class Store(Protocol):
    def get(self, month: str) -> tuple[float, int, int]:
        """(cost_usd, tokens, calls) for a month; zeros if none."""

    def add(self, month: str, usd: float, tokens: int) -> None:
        """Atomically add one call's usage."""


class PgStore:
    """Postgres-backed usage counter (table ``embedding_usage``, migration 008)."""

    _table_ready = False

    def _engine(self):
        from models import engine  # lazy: models must not be imported at gateway import time

        return engine

    def _ensure_table(self, conn) -> None:
        if PgStore._table_ready:
            return
        from sqlalchemy import text

        conn.execute(text(
            """
            CREATE TABLE IF NOT EXISTS embedding_usage (
                month      TEXT PRIMARY KEY,
                cost_usd   DOUBLE PRECISION NOT NULL DEFAULT 0,
                tokens     BIGINT NOT NULL DEFAULT 0,
                calls      BIGINT NOT NULL DEFAULT 0,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        ))
        PgStore._table_ready = True

    def get(self, month: str) -> tuple[float, int, int]:
        from sqlalchemy import text

        with self._engine().begin() as conn:
            self._ensure_table(conn)
            row = conn.execute(
                text("SELECT cost_usd, tokens, calls FROM embedding_usage WHERE month = :m"),
                {"m": month},
            ).first()
        return (float(row[0]), int(row[1]), int(row[2])) if row else (0.0, 0, 0)

    def add(self, month: str, usd: float, tokens: int) -> None:
        from sqlalchemy import text

        with self._engine().begin() as conn:
            self._ensure_table(conn)
            conn.execute(
                text(
                    """
                    INSERT INTO embedding_usage (month, cost_usd, tokens, calls)
                    VALUES (:m, :usd, :tok, 1)
                    ON CONFLICT (month) DO UPDATE SET
                        cost_usd   = embedding_usage.cost_usd + EXCLUDED.cost_usd,
                        tokens     = embedding_usage.tokens + EXCLUDED.tokens,
                        calls      = embedding_usage.calls + 1,
                        updated_at = NOW()
                    """
                ),
                {"m": month, "usd": usd, "tok": tokens},
            )


class EmbeddingBudget:
    def __init__(self, store: Optional[Store] = None, clock: Optional[Callable[[], datetime]] = None):
        self.store: Store = store or PgStore()
        self._clock = clock or (lambda: datetime.now(_TZ))
        self._blocked_until = 0.0
        self._blocked_month: Optional[str] = None
        self._last_warn = 0.0

    def month(self) -> str:
        return self._clock().strftime("%Y-%m")

    def status(self) -> dict:
        month = self.month()
        usd, tokens, calls = self.store.get(month)
        spent = usd / usd_per_eur()
        cap = cap_eur()
        return {
            "month": month,
            "spent_eur": round(spent, 4),
            "cap_eur": cap,
            "remaining_eur": round(max(cap - spent, 0.0), 4),
            "percent": round(100 * spent / cap, 1) if cap else 100.0,
            "tokens": tokens,
            "calls": calls,
            "warn": spent >= WARN_FRACTION * cap,
            "blocked": spent >= cap,
        }

    def check(self) -> None:
        """Raise EmbeddingBudgetExceeded if this month's cap is used up."""
        month = self.month()
        now = time.monotonic()
        if self._blocked_month == month and now < self._blocked_until:
            raise EmbeddingBudgetExceeded(self._message(month))
        try:
            blocked = self.status()["blocked"]
        except Exception:
            logger.exception("embedding budget: usage store unreadable, allowing call (fail-open)")
            return
        if blocked:
            self._blocked_month, self._blocked_until = month, now + _BLOCK_CACHE_S
            logger.error("EMBEDDING BUDGET EXHAUSTED — %s", self._message(month))
            raise EmbeddingBudgetExceeded(self._message(month))
        self._blocked_month = None

    def _message(self, month: str) -> str:
        return (
            f"monthly embedding budget of EUR {cap_eur():.2f} reached for {month}; "
            "embeddings are paused until next month (raise EMBEDDING_BUDGET_EUR to continue)"
        )

    def record(self, model: Optional[str], tokens: int) -> None:
        try:
            self.store.add(self.month(), cost_usd(model, tokens), tokens)
            s = self.status()
        except Exception:
            logger.exception("embedding budget: could not record usage of %s tokens", tokens)
            return
        if s["warn"] and time.monotonic() - self._last_warn > _WARN_LOG_EVERY_S:
            self._last_warn = time.monotonic()
            logger.warning(
                "EMBEDDING BUDGET %.0f%% used: EUR %.2f of %.2f (%s)",
                s["percent"], s["spent_eur"], s["cap_eur"], s["month"],
            )


_budget: Optional[EmbeddingBudget] = None


def get_budget() -> EmbeddingBudget:
    global _budget
    if _budget is None:
        _budget = EmbeddingBudget()
    return _budget


def _tokens_from(resp: Any, kwargs: dict) -> int:
    usage = getattr(resp, "usage", None)
    tokens = getattr(usage, "total_tokens", None) or getattr(usage, "prompt_tokens", None)
    if tokens:
        return int(tokens)
    # No usage in the response: estimate from input size (~4 chars/token) — never record as free.
    inp = kwargs.get("input", "")
    chars = sum(len(s) for s in inp) if isinstance(inp, (list, tuple)) else len(str(inp))
    return max(1, chars // 4)


def guard_async_client(client: Any, budget: Optional[EmbeddingBudget] = None) -> Any:
    """Wrap ``client.embeddings.create`` (async) with the budget check + usage recording."""
    original = client.embeddings.create

    async def create(*args: Any, **kwargs: Any) -> Any:
        b = budget or get_budget()
        b.check()
        resp = await original(*args, **kwargs)
        b.record(kwargs.get("model"), _tokens_from(resp, kwargs))
        return resp

    create._embedding_budget_guard = True  # type: ignore[attr-defined]
    client.embeddings.create = create
    return client


def guard_sync_client(client: Any, budget: Optional[EmbeddingBudget] = None) -> Any:
    """Same as ``guard_async_client`` for the synchronous SDK client."""
    original = client.embeddings.create

    def create(*args: Any, **kwargs: Any) -> Any:
        b = budget or get_budget()
        b.check()
        resp = original(*args, **kwargs)
        b.record(kwargs.get("model"), _tokens_from(resp, kwargs))
        return resp

    create._embedding_budget_guard = True  # type: ignore[attr-defined]
    client.embeddings.create = create
    return client
