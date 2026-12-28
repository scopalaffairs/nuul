"""The one answer to "which messages match this query?".

The palette (/api/analytics/search), the Timeline (/api/messages/by-date, /date-histogram) and
Gespräche (/api/conversations/overview) all use it, so they find the same notes: every word
anywhere in the text or the title, or the note's id (hybrid_search.lexical_ids), plus the notes
closest in meaning.
"""
import logging
from functools import lru_cache
from typing import List, Optional

from sqlalchemy.orm import Session

from apps.hybrid_search import HybridSearchEngine, id_prefix, lexical_ids, search_words
from apps.recall import MIN_SIMILARITY, _embedder, embed

logger = logging.getLogger(__name__)

MIN_SEMANTIC_CHARS = 10  # main-focus.js skips its second request below the same length
NEAREST = 50
TITLE_CHARS = 100  # result rows already show this much of the start
EXCERPT_CHARS = 200
EXCERPT_LEAD = 30  # the Timeline shows one cut-off line, the word must be in it

_engine = HybridSearchEngine(min_sim=MIN_SIMILARITY)


@lru_cache(maxsize=256)
def _embed(query: str) -> List[float]:
    return embed(query)


def query_vector(query: str) -> Optional[List[float]]:
    """Embedding of a query, or None when it is too short, an id, or the service does not answer."""
    query = query.strip()
    if len(query) < MIN_SEMANTIC_CHARS or id_prefix(query):
        return None
    try:
        return _embedder.submit(_embed, query).result(timeout=5)
    except Exception as exc:
        logger.warning("search: no embedding, words only: %r", exc)
        return None


def matching_ids(db: Session, query: str, include_steps: bool = False) -> List[str]:
    ids = lexical_ids(db, query, include_steps)
    vector = query_vector(query)
    if vector:
        visible, params = _engine._build_filter_fragment({"include_steps": include_steps})
        ids |= {message_id for message_id, _ in _engine._semantic_search(db, vector, NEAREST, visible, params)}
    return [str(message_id) for message_id in ids]


def excerpt(content: str, query: str) -> Optional[str]:
    """The passage around the longest query word found below the visible start, else None."""
    lowered = content.lower()
    for word in sorted(search_words(query), key=len, reverse=True):
        at = lowered.find(word.lower(), TITLE_CHARS)
        if at >= 0:
            start = at - EXCERPT_LEAD  # never negative, see TITLE_CHARS
            end = start + EXCERPT_CHARS
            passage = " ".join(content[start:end].split())
            return f"…{passage}{'…' if end < len(content) else ''}"
    return None
