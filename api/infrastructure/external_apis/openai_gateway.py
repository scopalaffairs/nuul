"""
Central OpenAI client gateway.

Single construction point for OpenAI SDK clients, replacing the 6 ad-hoc
``OpenAI()`` / ``AsyncOpenAI()`` instantiations previously scattered across
``apps/``. This is the one place where client configuration (API key source,
timeout, retries) is defined.

Behavior preservation (refactor/phase-0 — no functional change):
- The previous call sites constructed bare clients that read ``OPENAI_API_KEY``
  from the environment and used the SDK's default timeout/retry policy. The
  factories below reproduce that exactly: with no env override they pass no
  extra kwargs, so the SDK defaults are unchanged.
- A *fresh* client is returned per call (not a cached singleton), preserving the
  previous client cardinality. Some code paths run under their own event loop
  (``asyncio.run`` inside threads); a shared httpx-backed singleton could be
  rejected across loops. Connection-pool reuse via a singleton is a deliberate
  resource optimization and is intentionally left as a follow-up.

Resilience:
- ``resilient_chat`` / ``resilient_embed`` wrap calls in the shared OpenAI
  circuit breaker for *new* code. The breaker is acquired lazily so importing
  this module or constructing a client does NOT register a breaker — which would
  otherwise change the ``/health`` payload. Existing call sites are not rewired
  onto these helpers in this pass, because that would change failure-path
  behavior (open breaker -> raised error). That is a separate, opt-in change.
"""
import os
from typing import Any

from openai import AsyncOpenAI, OpenAI

from infrastructure.external_apis.embedding_budget import guard_async_client, guard_sync_client
from infrastructure.resilience import get_circuit_breaker

# Name of the shared breaker used by the resilient_* helpers. Registered lazily.
OPENAI_BREAKER_NAME = "openai"


def _client_kwargs() -> dict:
    """Optional client overrides from env.

    Empty by default so the SDK's own defaults (which the previous call sites
    relied on) are used verbatim. Ops can centrally tune timeout/retries via
    ``OPENAI_TIMEOUT_S`` / ``OPENAI_MAX_RETRIES`` without touching code.
    """
    kwargs: dict = {}
    if timeout := os.getenv("OPENAI_TIMEOUT_S"):
        kwargs["timeout"] = float(timeout)
    if max_retries := os.getenv("OPENAI_MAX_RETRIES"):
        kwargs["max_retries"] = int(max_retries)
    return kwargs


def get_async_openai() -> AsyncOpenAI:
    """Construct an AsyncOpenAI client from the central config.

    Equivalent to the previous ``openai.AsyncOpenAI()`` /
    ``AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))`` call sites (the SDK
    reads ``OPENAI_API_KEY`` from the environment by default).
    """
    # embeddings.create is wrapped with the monthly EUR budget cap (embedding_budget.py).
    return guard_async_client(AsyncOpenAI(**_client_kwargs()))


def get_openai() -> OpenAI:
    """Construct a synchronous OpenAI client from the central config."""
    # embeddings.create is wrapped with the monthly EUR budget cap (embedding_budget.py).
    return guard_sync_client(OpenAI(**_client_kwargs()))


async def resilient_chat(**kwargs: Any) -> Any:
    """``chat.completions.create`` wrapped in the shared OpenAI circuit breaker.

    For new code. The breaker is acquired lazily here (not at import) so that
    merely importing this module leaves the circuit-breaker registry — and thus
    the /health payload — unchanged.
    """
    breaker = get_circuit_breaker(OPENAI_BREAKER_NAME)
    client = get_async_openai()
    return await breaker.call_async(lambda: client.chat.completions.create(**kwargs))


async def resilient_embed(
    *, input: Any, model: str = "text-embedding-3-small", **kwargs: Any
) -> Any:
    """``embeddings.create`` wrapped in the shared OpenAI circuit breaker."""
    breaker = get_circuit_breaker(OPENAI_BREAKER_NAME)
    client = get_async_openai()
    return await breaker.call_async(
        lambda: client.embeddings.create(input=input, model=model, **kwargs)
    )
