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
RARE_WORDS = 12
# shortcut: only drops text unrelated to anything; an off-topic paragraph still scored 0.54
# in the 2026-11-12 pilot, so "nothing relevant" needs a calibrated cutoff once judged data allows
MIN_SIMILARITY = 0.30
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


def _rare_words(db: Session, paragraph: str) -> List[str]:
    candidates = sorted(set(re.findall(r"[^\W\d_]{5,}", paragraph.lower())) - _common_words())[:80]
    if not candidates:
        return []
    rows = db.execute(text(f"""
        SELECT w, (SELECT count(*) FROM (
            SELECT 1 FROM messages m WHERE {TSV} @@ to_tsquery('simple', w) LIMIT :cap
        ) capped)
        FROM unnest(CAST(:words AS text[])) w
    """), {"words": candidates, "cap": RARE_MAX_MESSAGES + 1})
    # a word used in one message only exists in the note being written
    counts = {word: n for word, n in rows if 2 <= n <= RARE_MAX_MESSAGES}
    return sorted(counts, key=lambda word: (counts[word], word))[:RARE_WORDS]


def _mentions(db: Session, words: List[str]) -> Dict[str, List[str]]:
    rows = db.execute(text(f"""
        SELECT m.id, m.content FROM messages m
        WHERE {TSV} @@ to_tsquery('simple', :q) AND {SCOPE}
        ORDER BY ts_rank_cd({TSV}, to_tsquery('simple', :q)) DESC
        LIMIT 200
    """), {"q": " | ".join(words)})
    found = {}
    for message_id, content in rows:
        tokens = set(re.findall(r"[^\W\d_]+", content.lower()))
        found[str(message_id)] = [word for word in words if word in tokens]
    return {message_id: hit for message_id, hit in found.items() if hit}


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
    pending = _embedder.submit(embed, paragraph)

    db.execute(text("SET LOCAL statement_timeout = 3000"))
    # without this the planner answers a rare-word LIMIT query by scanning every message
    db.execute(text("SET LOCAL enable_seqscan = off"))
    db.execute(text("SET LOCAL hnsw.ef_search = 100"))

    words = _rare_words(db, paragraph)
    mentions = _mentions(db, words) if words else {}
    legs = {"mentions": "ok" if words else "no rare words"}
    similar = {"user": {}, "assistant": {}}
    try:
        vector = "[" + ",".join(map(str, pending.result(timeout=5))) + "]"
        similar = {role: _similar(db, vector, role) for role in similar}
        legs["similar"] = "ok"
    except Exception as exc:
        logger.warning("recall: similar leg failed: %r", exc)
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
        by_mentions = sorted((m for m in hits if m in mentions), key=lambda m: -len(mentions[m]))
        by_similarity = sorted((m for m in hits if m in similar[role]), key=lambda m: -similar[role][m])
        fused = _fuser._rrf_merge(
            [(m, float(len(mentions[m]))) for m in by_mentions],
            [(m, similar[role][m]) for m in by_similarity],
            limit,
        )
        result[key] = [hits[entry["id"]] for entry in fused[:limit]]

    ms = round((time.perf_counter() - started) * 1000)
    logger.info("recall chars=%d own=%d assistant=%d ms=%d legs=%s",
                len(paragraph), len(result["own"]), len(result["assistant"]), ms, legs)
    return {**result, "legs": legs, "rare_words": words, "ms": ms}
