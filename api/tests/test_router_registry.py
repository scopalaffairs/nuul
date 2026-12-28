"""
Unit tests for the fail-fast router registry (refactor/phase-0).

Locks in the *intended new behavior*: a broken REQUIRED router crashes startup
loudly, while a known-absent OPTIONAL router is skipped — preserving the exact
route surface while removing the previous silent-swallow of import errors.
"""
import importlib

import pytest
from fastapi import FastAPI

import main


def test_registry_required_optional_split_is_explicit():
    required = {m for (m, _a, _k, opt) in main._ROUTE_REGISTRY if not opt}
    optional = {m for (m, _a, _k, opt) in main._ROUTE_REGISTRY if opt}
    # Everything that loads today is required...
    assert "routes.messages" in required
    assert "routes.works" in required
    assert "routes.media" in required
    assert "routes.analytics.analytics" in required
    # ...and duplicates is the only known-absent module kept optional.
    assert optional == {"routes.analytics.duplicates"}


def test_required_missing_module_fails_fast(monkeypatch):
    app = FastAPI()
    real_import = importlib.import_module

    def fake_import(name, *args, **kwargs):
        if name == "routes.messages":
            raise ImportError("simulated broken required router")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", fake_import)
    monkeypatch.setattr(
        main, "_ROUTE_REGISTRY",
        [("routes.messages", "router", {"tags": ["Messages"]}, False)],
    )
    with pytest.raises(ImportError):
        main._register_routers(app)


def test_optional_missing_module_is_skipped(monkeypatch):
    app = FastAPI()
    baseline_route_count = len(app.routes)
    monkeypatch.setattr(
        main, "_ROUTE_REGISTRY",
        [("routes.analytics.duplicates", "router", {"prefix": "/api/analytics"}, True)],
    )
    # routes.analytics.duplicates genuinely does not exist -> must not raise.
    main._register_routers(app)
    assert len(app.routes) == baseline_route_count  # nothing registered
