"""Verbatim recall for a paragraph being written.

Two questions, answered apart and reported per hit:
- similar:  what sounds like this paragraph (pgvector, no 0.70 cutoff)
- mentions: where its rare words were used, which reaches messages without an
  embedding and messages that talk about the text without sounding like it

Read-only apart from the embedding budget counter. Returns stored text only.
"""
import logging
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.hybrid_search import HybridSearchEngine
from apps.note_visibility import visible_as_note_sql
from infrastructure.external_apis.openai_gateway import get_openai
from models import engine

logger = logging.getLogger(__name__)

MODEL = "text-embedding-3-small"
PASSAGE_CHARS = 1500
DEPTH = 40
RARE_MAX_MESSAGES = 50
# Measured 2026-11-12: five paragraphs alien to the corpus peaked at 0.45, and 93 of 102 hits
# judged relevant scored 0.45 or more.
# shortcut: a paragraph on a neighbouring topic still passes (a tax control scored 0.54);
# telling "related" from "relevant" needs more judged paragraphs than the seven there are
MIN_SIMILARITY = 0.45
BULK_IMPORT_DAY = 3000

# Synced coding sessions are tool transcripts, not the author's writing memory.
SCOPE = (
    f"{visible_as_note_sql('m')} AND m.role IN ('user', 'assistant') "
    "AND left(COALESCE(m.message_type, ''), 9) <> 'nuul_sync'"
)
TSV = "to_tsvector('simple', COALESCE(m.content, ''))"

_embedder = ThreadPoolExecutor(max_workers=4, thread_name_prefix="recall-embed")
_fuser = HybridSearchEngine()


def embed(paragraph: str) -> List[float]:
    response = get_openai().embeddings.create(model=MODEL, input=paragraph[:6000], timeout=4)
    return response.data[0].embedding


@lru_cache(maxsize=1)
def _common_words() -> frozenset:
    """The words Postgres already tracks as most common in the text index."""
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT most_common_elems::text::text[] FROM pg_stats WHERE tablename = 'idx_messages_tsv' LIMIT 1"
        )).first()
    return frozenset(row[0] if row and row[0] else ())


@lru_cache(maxsize=1)
def _bulk_import_days() -> frozenset:
    """Days that hold a whole import, so their date says when it was imported, not written."""
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT created_at::date FROM messages "
            "WHERE left(COALESCE(message_type, ''), 9) <> 'nuul_sync' "
            "GROUP BY 1 HAVING count(*) > :n"
        ), {"n": BULK_IMPORT_DAY})
        return frozenset(row[0] for row in rows)


def _mentions(db: Session, paragraph: str, source_message_id: Optional[str]):
    """Messages in conversations that keep coming back to the paragraph's rare words.

    One shared word is a coincidence. A conversation that uses the paragraph's rare words
    twice or more (two words, or one word in two messages) is talking about the text.
    Returns the rare words searched and {message_id: words found}, strongest conversation first.
    """
    candidates = sorted(set(re.findall(r"[^\W\d_]{5,}", paragraph.lower())) - _common_words())[:80]
    if not candidates:
        return [], {}
    rows = db.execute(text(f"""
        SELECT w, hit.id, hit.conversation_id
        FROM unnest(CAST(:words AS text[])) w
        CROSS JOIN LATERAL (
            SELECT m.id, m.conversation_id FROM messages m
            WHERE {TSV} @@ to_tsquery('simple', w) AND {SCOPE} LIMIT :cap
        ) hit
    """), {"words": candidates, "cap": RARE_MAX_MESSAGES + 2}).all()
    # the note being written would otherwise vouch for every one of its own words
    rows = [(word, str(message_id), conversation) for word, message_id, conversation in rows
            if str(message_id) != source_message_id]
    spread = Counter(word for word, _, _ in rows)
    rare = sorted((word for word in spread if spread[word] <= RARE_MAX_MESSAGES), key=lambda w: (spread[w], w))
    found, conversation_of, evidence = {}, {}, Counter()
    for word, message_id, conversation in rows:
        if spread[word] <= RARE_MAX_MESSAGES:
            found.setdefault(message_id, []).append(word)
            conversation_of[message_id] = conversation
            evidence[conversation] += 1
    kept = sorted(
        (m for m in found if evidence[conversation_of[m]] >= 2),
        key=lambda m: (-evidence[conversation_of[m]], -len(found[m]), m),
    )
    return rare, {m: sorted(found[m]) for m in kept[:60]}


def _similar(db: Session, vector: str, role: str) -> Dict[str, float]:
    rows = db.execute(text(f"""
        SELECT m.id, 1 - (m.embedding <=> CAST(:e AS vector)) FROM messages m
        WHERE m.embedding IS NOT NULL AND m.role = :role AND {SCOPE}
        ORDER BY m.embedding <=> CAST(:e AS vector) LIMIT :n
    """), {"e": vector, "role": role, "n": DEPTH})
    return {str(message_id): float(sim) for message_id, sim in rows if sim >= MIN_SIMILARITY}


def _passage(content: str, words: List[str]) -> str:
    if len(content) <= PASSAGE_CHARS:
        return content
    lowered = content.lower()
    first = min((at for at in (lowered.find(word) for word in words) if at >= 0), default=0)
    start = max(0, first - PASSAGE_CHARS // 3)
    return content[start:start + PASSAGE_CHARS]


def _letters(value: str) -> str:
    return re.sub(r"\W+", "", value.lower())


def recall(db: Session, paragraph: str, source_message_id: Optional[str] = None, limit: int = 10) -> Dict:
    started = time.perf_counter()
    ms = {}

    def lap(name: str, since: float) -> None:
        ms[name] = round((time.perf_counter() - since) * 1000)

    pending = _embedder.submit(embed, paragraph)
    db.execute(text("SET LOCAL statement_timeout = 3000"))
    db.execute(text("SET LOCAL hnsw.ef_search = 100"))

    legs = {}
    words, mentions = [], {}
    similar = {"user": {}, "assistant": {}}
    # Each leg runs in a savepoint: a failed query must not take the other leg down with it.
    try:
        with db.begin_nested():
            # without this the planner answers a rare-word LIMIT query by scanning every message
            db.execute(text("SET LOCAL enable_seqscan = off"))
            since = time.perf_counter()
            words, mentions = _mentions(db, paragraph, source_message_id)
            lap("mentions", since)
            db.execute(text("SET LOCAL enable_seqscan = on"))
        legs["mentions"] = "ok" if words else "no rare words"
    except Exception as exc:
        logger.warning("recall: mentions leg failed: %r", exc)
        words, mentions = [], {}
        legs["mentions"] = f"failed: {type(exc).__name__}"
    try:
        since = time.perf_counter()
        vector = "[" + ",".join(map(str, pending.result(timeout=5))) + "]"
        lap("embed_wait", since)
        since = time.perf_counter()
        with db.begin_nested():
            similar = {role: _similar(db, vector, role) for role in similar}
        lap("similar", since)
        legs["similar"] = "ok"
    except Exception as exc:
        logger.warning("recall: similar leg failed: %r", exc)
        similar = {"user": {}, "assistant": {}}
        legs["similar"] = f"failed: {type(exc).__name__}"

    wanted = set(mentions) | set(similar["user"]) | set(similar["assistant"])
    rows = db.execute(text("""
        SELECT m.id, m.conversation_id, m.role, m.content, m.created_at::date,
               split_part(c.session_id, '_', 1), c.title
        FROM messages m LEFT JOIN conversations c ON c.id = m.conversation_id
        WHERE m.id = ANY(CAST(:ids AS uuid[]))
    """), {"ids": list(wanted)}).all() if wanted else []

    probe = _letters(paragraph)[:60]
    bulk_days = _bulk_import_days()
    by_role = {"user": {}, "assistant": {}}
    for message_id, conversation_id, role, content, day, family, title in rows:
        message_id = str(message_id)
        if message_id == source_message_id or (len(probe) >= 20 and probe in _letters(content)):
            continue
        passage = _passage(content, mentions.get(message_id, []))
        by_role[role][message_id] = {
            "message_id": message_id,
            "conversation_id": str(conversation_id) if conversation_id else None,
            "role": role,
            "family": family,
            "title": title,
            "date": day.isoformat() if day else None,
            "date_reliable": day not in bulk_days,
            "passage": passage,
            "truncated": len(passage) < len(content),
            "similarity": similar[role].get(message_id),
            "words": mentions.get(message_id, []),
        }

    result = {}
    for role, key in (("user", "own"), ("assistant", "assistant")):
        hits = by_role[role]
        by_mentions = [m for m in mentions if m in hits]
        by_similarity = sorted((m for m in hits if m in similar[role]), key=lambda m: -similar[role][m])
        fused = _fuser._rrf_merge(
            [(m, 1.0) for m in by_mentions],
            [(m, similar[role][m]) for m in by_similarity],
            len(hits),
        )
        # RRF scores tie between the legs' equal ranks; the passage that sounds alike goes first
        fused.sort(key=lambda entry: (-entry["rrf_score"], entry["semantic_rank"] is None))
        result[key] = [hits[entry["id"]] for entry in fused[:limit]]

    lap("total", started)
    logger.info("recall chars=%d own=%d assistant=%d ms=%s legs=%s",
                len(paragraph), len(result["own"]), len(result["assistant"]), ms, legs)
    return {**result, "legs": legs, "rare_words": words, "ms": ms}
