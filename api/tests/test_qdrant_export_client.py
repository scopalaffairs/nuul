from routes.analytics import qdrant_export


def test_the_qdrant_client_is_shared_and_follows_qdrant_url(monkeypatch):
    monkeypatch.setenv("QDRANT_URL", "http://qdrant-test:6333")
    qdrant_export._qdrant.cache_clear()
    try:
        assert qdrant_export._qdrant() is qdrant_export._qdrant()
        assert qdrant_export._qdrant().url == "http://qdrant-test:6333"
    finally:
        qdrant_export._qdrant.cache_clear()
