"""Browser provenance for search and a shared boundary for interpretive analysis.

A visited URL remains a source even when the note has an annotation. Embeddings
and Layer 1 links remain available; raw history never enters Layer 2 prompts.
"""
from uuid import UUID
from sqlalchemy import text

HISTORY_PROVIDERS = ("brave_history", "chrome_history", "firefox_history", "safari_history")
# Alias m is used by both hourly selection and neighbor selection. COALESCE
# matters: missing metadata must not turn NOT (...) into SQL NULL.
BROWSER_HISTORY_SQL = """(
    COALESCE(m.meta->>'type', '') = 'browsing'
    OR COALESCE(m.meta->>'source', '') IN
        ('brave_history', 'chrome_history', 'firefox_history', 'safari_history')
)"""


def is_browser_history(meta):
    return isinstance(meta, dict) and (
        meta.get("type") == "browsing" or meta.get("source") in HISTORY_PROVIDERS
    )


def browser_source_info(meta, content):
    """Select only provenance fields and annotation text from the full note."""
    if not is_browser_history(meta) or not isinstance(meta.get("url"), str):
        return None
    paragraphs = (content or "").strip().split("\n\n", 1)
    # An annotation entered through the source action follows the original
    # source paragraph. If the owner replaces that paragraph, keep their text.
    annotation = paragraphs[1] if meta["url"] in paragraphs[0] and len(paragraphs) > 1 else ""
    if meta["url"] not in paragraphs[0]:
        annotation = content or ""
    return {
        "kind": "browser_history",
        "title": meta.get("title") if isinstance(meta.get("title"), str) else "Besuchte Quelle",
        "url": meta["url"],
        "visited_at": meta.get("ts") if isinstance(meta.get("ts"), str) else None,
        "provider": meta.get("source") if isinstance(meta.get("source"), str) else None,
        "annotation": annotation.strip()[:400],
    }


def attach_browser_sources(results, connection):
    """One bounded lookup for message results, including legacy search paths."""
    from schemas import BrowserSourceResult
    ids = []
    for result in results:
        try:
            ids.append(str(UUID(result.message_id)))
        except (ValueError, TypeError, AttributeError):
            continue  # Media identifiers are not message UUIDs.
    if not ids:
        return
    rows = connection.execute(text("""
        SELECT id, meta, content FROM messages
        WHERE id = ANY(CAST(:ids AS uuid[]))
    """), {"ids": ids})
    sources = {str(row.id): browser_source_info(row.meta, row.content) for row in rows}
    for result in results:
        source = sources.get(result.message_id)
        if source:
            result.source = BrowserSourceResult(**source)
