"""
Unit tests for the central OpenAI gateway (refactor/phase-0).

These pin the behavior-preserving guarantees:
- factories return real SDK client instances,
- with no env override they pass no extra kwargs (SDK defaults unchanged),
- importing/using the gateway does NOT register a circuit breaker (which would
  alter the /health payload guarded by the characterization tests).
"""
import inspect

import openai

from infrastructure import resilience
from infrastructure.external_apis import openai_gateway as gw


def test_factories_return_sdk_clients():
    assert isinstance(gw.get_async_openai(), openai.AsyncOpenAI)
    assert isinstance(gw.get_openai(), openai.OpenAI)


def test_no_env_override_uses_sdk_defaults(monkeypatch):
    monkeypatch.delenv("OPENAI_TIMEOUT_S", raising=False)
    monkeypatch.delenv("OPENAI_MAX_RETRIES", raising=False)
    assert gw._client_kwargs() == {}


def test_env_override_is_applied(monkeypatch):
    monkeypatch.setenv("OPENAI_TIMEOUT_S", "30")
    monkeypatch.setenv("OPENAI_MAX_RETRIES", "5")
    assert gw._client_kwargs() == {"timeout": 30.0, "max_retries": 5}


def test_constructing_clients_does_not_register_breaker():
    # Critical for /health bit-for-bit: building clients must not add a breaker.
    gw.get_async_openai()
    gw.get_openai()
    assert gw.OPENAI_BREAKER_NAME not in resilience.get_all_circuit_breaker_status()


def test_resilient_helpers_are_coroutine_functions():
    # Present and async, but not invoked here (invoking would lazily register the
    # breaker and require network) — existing call sites are not rewired onto them.
    assert inspect.iscoroutinefunction(gw.resilient_chat)
    assert inspect.iscoroutinefunction(gw.resilient_embed)
