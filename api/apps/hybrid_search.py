"""
Hybrid Search with Reciprocal Rank Fusion (RRF)

Combines lexical (full-text) and semantic (pgvector cosine) search using RRF merge.
Implements the North Star spec for deterministic, low-compute knowledge retrieval.

Key features:
- Lexical: lexical_ids() decides what matches, ts_rank_cd orders it
- Semantic: pgvector cosine similarity (1 - distance)
- RRF merge: RRF(d) = Σ 1/(60 + rank_i(d))
- Deterministic ordering with ID tie-breaks
"""

import hashlib
import re
import time
from typing import List, Dict, Tuple, Optional, Set
from uuid import UUID

import numpy as np
from apps.note_visibility import visible_as_note_sql
from sqlalchemy import text
from sqlalchemy.orm import Session

# Must match the GIN index idx_messages_tsv exactly, or Postgres scans every row.
TSV = "to_tsvector('simple', COALESCE(m.content, ''))"
# Notes and chats, not synced coding sessions. Must match idx_messages_own_text_trgm (migration 009).
OWN_TEXT = "left(COALESCE(m.message_type, ''), 9) <> 'nuul_sync'"
KEYWORDS = 8  # a longer query is a paragraph (the context panel sends one), not search words
COMMON_HITS = 3000  # bounds the texts one search reads, see lexical_ids
RANK_POOL = 150  # ts_rank_cd re-parses the text of every row it orders (~5 ms each on the Pi)
FIRST_ID, LAST_ID = str(UUID(int=0)), str(UUID(int=2**128 - 1))


def search_words(query: str) -> List[str]:
    """The words as typed, without a leading #, the punctuation around them, or a lone dash."""
    words = (w.strip(".,;:!?\"'()„“”»«") or w for w in query.split())
    words = list(dict.fromkeys(w.lstrip("#") or w for w in words))
    return [w for w in words if _stems(w)] or words


def id_prefix(query: str) -> Optional[str]:
    """The query as a message id or the start of one, at least its first 8 characters; else None."""
    prefix = " ".join(search_words(query)).lower()
    filled = prefix + FIRST_ID[len(prefix):]
    return prefix if len(prefix) >= 8 and re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", filled) else None


def _stems(query: str) -> List[str]:
    return re.findall(r"[^\W_]+", query.lower())


def _prefix_tsquery(query: str) -> str:
    """Every word, at the start of a word; one or two letters ("KI") only as a whole word."""
    return " & ".join(s if len(s) < 3 else f"{s}:*" for s in _stems(query))


def _like(value: str) -> str:
    """`%value%` with LIKE wildcards (and the escape character itself) taken literally."""
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def lexical_ids(db: Session, query: str, include_steps: bool = False) -> Set[UUID]:
    """Ids of the messages that contain every word of `query`, anywhere in the text.

    Words match from their start; in notes and chats also inside longer words ("Zahl" in
    "Quersummenzahl"), unless COMMON_HITS messages already match. A conversation whose title has
    all the words counts as its first message. An id, or the start of one, also finds its message.
    Tags, summaries and file names are only asked when nothing else answers.
    """
    words = search_words(query)
    if not words:
        return set()
    stems = _stems(query)
    plain = all(w.isalnum() for w in words)
    notes = "m.role IN ('user', 'assistant')"
    if not include_steps:
        notes += f" AND {visible_as_note_sql('m')}"

    def ids(sql: str, params: Dict) -> Set[UUID]:
        return {row[0] for row in db.execute(text(sql), params)}

    if plain or len(words) > KEYWORDS:
        found = ids(
            f"SELECT m.id FROM messages m WHERE {TSV} @@ to_tsquery('simple', :ts) AND {notes}",
            {"ts": _prefix_tsquery(query)},
        )
    else:
        # "C++", "z.B.", "a_b": the text index ignores the punctuation, so look at the text itself.
        # shortcut: only the newest COMMON_HITS candidates; reading all of them took over 8 s.
        # MATERIALIZED, or the planner walks created_at and parses every text on the way.
        found = ids(
            f"""
            WITH hits AS MATERIALIZED (
                SELECT m.id, m.created_at FROM messages m
                WHERE {TSV} @@ plainto_tsquery('simple', :query) AND {notes}
            )
            SELECT m.id FROM messages m
            JOIN (SELECT id FROM hits ORDER BY created_at DESC LIMIT {COMMON_HITS}) newest ON newest.id = m.id
            WHERE {' AND '.join(f'lower(m.content) LIKE :w{i}' for i in range(len(words)))}
            """,
            {"query": query, **{f"w{i}": _like(word.lower()) for i, word in enumerate(words)}},
        )
    if len(words) > KEYWORDS:
        return found

    # Inside words. The trigram index needs three letters; three-letter words inside others are noise.
    # shortcut: LIKE on three spellings is 7x faster than ILIKE but misses mixed case inside a
    # word; add a lower(content) index when that is needed.
    longest = max(map(len, stems), default=0)
    if len(found) < COMMON_HITS and longest >= (4 if plain else 3):
        clauses, params = [OWN_TEXT, notes], {}
        for i, word in enumerate(words):
            if word.isalnum():
                forms = {word.lower(), word.upper(), word[0].upper() + word[1:].lower()}
                names = {f"w{i}_{n}": _like(form) for n, form in enumerate(sorted(forms))}
                clauses.append("(" + " OR ".join(f"m.content LIKE :{name}" for name in names) + ")")
                params.update(names)
            else:
                clauses.append(f"m.content ILIKE :w{i}")
                params[f"w{i}"] = _like(word)
        found |= ids(f"SELECT m.id FROM messages m WHERE {' AND '.join(clauses)}", params)

    found |= ids(
        f"""
        SELECT DISTINCT ON (m.conversation_id) m.id
        FROM messages m JOIN conversations c ON c.id = m.conversation_id
        WHERE c.title <> 'New Conversation'
          AND {' AND '.join(f'c.title ILIKE :w{i}' for i in range(len(words)))} AND {notes}
        ORDER BY m.conversation_id, m.created_at, m.id
        """,
        {f"w{i}": _like(word) for i, word in enumerate(words)},
    )
    prefix = id_prefix(query)
    if prefix:
        found |= ids(
            f"SELECT m.id FROM messages m WHERE m.id BETWEEN CAST(:lo AS uuid) AND CAST(:hi AS uuid) AND {notes}",
            {"lo": prefix + FIRST_ID[len(prefix):], "hi": prefix + LAST_ID[len(prefix):]},
        )
    return found or ids(
        f"""
        SELECT m.id FROM messages m WHERE {notes} AND m.id IN (
            SELECT c.message_id FROM classifications c WHERE c.summary ILIKE :p OR c.intent ILIKE :p
            UNION
            SELECT c.message_id FROM classifications c
            JOIN classification_tags ct ON ct.classification_id = c.id WHERE ct.tag ILIKE :p
            UNION
            SELECT id FROM messages WHERE meta->>'source_file' ILIKE :p
        )
        """,
        {"p": _like(" ".join(words))},
    )


class HybridSearchEngine:
    """
    Hybrid search combining lexical and semantic retrieval with RRF fusion.
    """

    def __init__(
        self,
        rrf_k: int = 60,
        min_sim: float = 0.70,
    ):
        """
        Args:
            rrf_k: RRF constant (default 60 from spec)
            min_sim: Minimum cosine similarity threshold
        """
        self.rrf_k = rrf_k
        self.min_sim = min_sim

    def _build_filter_fragment(self, filters: Optional[Dict]) -> Tuple[str, Dict]:
        """Build SQL WHERE fragment + params from optional filter dict.

        Used by BOTH sub-queries (lexical and pgvector), so a rule added here covers both.
        Tool steps and harness noise (meta.nuul_sync.kind) are hidden unless the dict
        carries include_steps=True; that applies even when no other filter is set.
        """
        filters = filters or {}
        clauses = []
        params: Dict = {}

        if not filters.get("include_steps"):
            clauses.append(visible_as_note_sql("m"))

        if filters.get("date_from"):
            clauses.append("m.created_at >= :f_date_from")
            params["f_date_from"] = filters["date_from"]

        if filters.get("date_to"):
            clauses.append("m.created_at <= :f_date_to")
            params["f_date_to"] = filters["date_to"]

        if filters.get("role") and filters["role"] in ("user", "assistant"):
            clauses.append("m.role = :f_role")
            params["f_role"] = filters["role"]

        if filters.get("session_id"):
            clauses.append("""
                EXISTS (
                    SELECT 1 FROM conversations conv_f
                    WHERE conv_f.id = m.conversation_id
                    AND conv_f.session_id = :f_session_id
                )
            """)
            params["f_session_id"] = filters["session_id"]

        if filters.get("tags"):
            tag_list = [t.strip() for t in filters["tags"] if t.strip()]
            if tag_list:
                tag_conds = " OR ".join(
                    f"ct_f.tag ILIKE :f_tag_{i}" for i in range(len(tag_list))
                )
                params.update({f"f_tag_{i}": f"%{tag}%" for i, tag in enumerate(tag_list)})
                clauses.append(f"""
                    EXISTS (
                        SELECT 1 FROM classifications c_f
                        JOIN classification_tags ct_f ON ct_f.classification_id = c_f.id
                        WHERE c_f.message_id = m.id AND ({tag_conds})
                    )
                """)

        if not clauses:
            return "", {}

        return " AND " + " AND ".join(clauses), params

    def search(
        self,
        db: Session,
        query: str,
        query_embedding: Optional[List[float]] = None,
        limit: int = 20,
        lexical_top_n: int = 50,
        semantic_top_n: int = 50,
        filters: Optional[Dict] = None,
    ) -> List[Dict]:
        """
        Perform hybrid search with RRF merge.

        Args:
            db: Database session
            query: Search query text
            query_embedding: Precomputed query embedding (1536-dim vector)
            limit: Final result limit
            lexical_top_n: Top-N for lexical search (at least `limit`)
            semantic_top_n: Top-N for semantic search

        Returns:
            List of search results with RRF scores, deterministically ordered
        """
        start_time = time.time()
        filter_sql, filter_params = self._build_filter_fragment(filters)

        # Step 1: Lexical search (ts_rank_cd)
        include_steps = bool((filters or {}).get("include_steps"))
        lexical_results = self._lexical_search(
            db, query, max(limit, lexical_top_n), filter_sql, filter_params, include_steps
        )
        print(f"  📝 Lexical: {len(lexical_results)} results in {int((time.time() - start_time) * 1000)}ms")

        # Step 2: Semantic search (pgvector cosine)
        semantic_results = []
        if query_embedding:
            sem_start = time.time()
            semantic_results = self._semantic_search(db, query_embedding, semantic_top_n, filter_sql, filter_params)
            print(f"  🧠 Semantic: {len(semantic_results)} results in {int((time.time() - sem_start) * 1000)}ms")

        # Step 3: RRF merge
        merged_results = self._rrf_merge(lexical_results, semantic_results, limit)
        print(f"  🔀 RRF merged: {len(merged_results)} results")

        total_time_ms = int((time.time() - start_time) * 1000)
        print(f"  ⏱️  Total search time: {total_time_ms}ms")

        return merged_results

    def _lexical_search(
        self,
        db: Session,
        query: str,
        top_n: int,
        filter_sql: str = "",
        filter_params: Optional[Dict] = None,
        include_steps: bool = False,
    ) -> List[Tuple[UUID, float]]:
        """
        Order what lexical_ids() matched: the message whose id was typed, then own notes and
        chats before synced coding sessions, newest first, then by ts_rank_cd within that pool.

        Returns:
            List of (message_id, rank_score) tuples, ordered by rank desc
        """
        ids = lexical_ids(db, query, include_steps)
        if not ids:
            return []
        query_sql = text(f"""
            WITH pool AS MATERIALIZED (
                SELECT m.id, m.content, m.created_at,
                       NOT ({OWN_TEXT}) AS synced,
                       starts_with(CAST(m.id AS text), CAST(:id_prefix AS text)) AS by_id
                FROM messages m
                WHERE m.id = ANY(CAST(:ids AS uuid[]))
                    {filter_sql}
                ORDER BY by_id DESC, synced, m.created_at DESC, m.id
                LIMIT :pool
            )
            SELECT m.id, ts_rank_cd({TSV}, to_tsquery('simple', :ts)) AS rank_score
            FROM pool m
            ORDER BY m.by_id DESC, rank_score DESC, m.synced, m.created_at DESC, m.id
            LIMIT :top_n
        """)
        result = db.execute(query_sql, {
            "ids": [str(i) for i in ids], "ts": _prefix_tsquery(query), "id_prefix": id_prefix(query),
            "pool": max(top_n, RANK_POOL), "top_n": top_n, **(filter_params or {}),
        })
        return [(row[0], float(row[1])) for row in result]

    def _semantic_search(
        self,
        db: Session,
        query_embedding: List[float],
        top_n: int,
        filter_sql: str = "",
        filter_params: Optional[Dict] = None,
    ) -> List[Tuple[UUID, float]]:
        """
        Semantic search using pgvector cosine similarity.

        Returns:
            List of (message_id, similarity_score) tuples, ordered by similarity desc
        """
        embedding_text = '[' + ','.join(map(str, query_embedding)) + ']'

        # HNSW returns at most ef_search candidates per scan (default 40).
        # top_n is 50 and the WHERE clauses post-filter, so raise it — otherwise
        # the index scan silently returns fewer rows than LIMIT asks for.
        # SET LOCAL is transaction-scoped; harmless no-op guard for DBs without
        # pgvector's GUC (e.g. tests against plain Postgres).
        try:
            db.execute(text("SET LOCAL hnsw.ef_search = 100"))
        except Exception:
            pass

        query_sql = text(f"""
            SELECT
                m.id,
                1 - (m.embedding <=> CAST(:query_embedding AS vector)) AS similarity
            FROM messages m
            WHERE
                m.embedding IS NOT NULL
                AND m.content IS NOT NULL
                AND LENGTH(m.content) > 10
                {filter_sql}
            ORDER BY m.embedding <=> CAST(:query_embedding AS vector)
            LIMIT :top_n
        """)

        params = {"query_embedding": embedding_text, "top_n": top_n, **(filter_params or {})}
        result = db.execute(query_sql, params)

        return [
            (row[0], float(row[1]))
            for row in result
            if float(row[1]) >= self.min_sim
        ]

    def _rrf_merge(
        self,
        lexical_results: List[Tuple[UUID, float]],
        semantic_results: List[Tuple[UUID, float]],
        top_k: int
    ) -> List[Dict]:
        """
        Merge lexical and semantic results using Reciprocal Rank Fusion.

        RRF formula: RRF(d) = Σ 1/(k + rank_i(d))

        Returns:
            List of dicts with {id, rrf_score, lexical_rank, semantic_rank, lexical_score, semantic_score}
        """
        # Create rank maps
        lexical_ranks = {doc_id: rank + 1 for rank, (doc_id, _) in enumerate(lexical_results)}
        semantic_ranks = {doc_id: rank + 1 for rank, (doc_id, _) in enumerate(semantic_results)}

        # Create score maps for transparency
        lexical_scores = {doc_id: score for doc_id, score in lexical_results}
        semantic_scores = {doc_id: score for doc_id, score in semantic_results}

        # Get all unique document IDs
        all_doc_ids = set(lexical_ranks.keys()) | set(semantic_ranks.keys())

        # Compute RRF scores
        rrf_results = []
        for doc_id in all_doc_ids:
            rrf_score = 0.0

            if doc_id in lexical_ranks:
                rrf_score += 1.0 / (self.rrf_k + lexical_ranks[doc_id])

            if doc_id in semantic_ranks:
                rrf_score += 1.0 / (self.rrf_k + semantic_ranks[doc_id])

            rrf_results.append({
                'id': doc_id,
                'rrf_score': rrf_score,
                'lexical_rank': lexical_ranks.get(doc_id),
                'semantic_rank': semantic_ranks.get(doc_id),
                'lexical_score': lexical_scores.get(doc_id),
                'semantic_score': semantic_scores.get(doc_id, 0.0)
            })

        # Sort by RRF score (desc), then by ID for deterministic ordering
        rrf_results.sort(key=lambda x: (-x['rrf_score'], str(x['id'])))

        return rrf_results[:top_k]

    def compute_query_hash(self, query: str, query_embedding: Optional[List[float]] = None) -> str:
        """
        Compute deterministic hash of query for caching.

        Args:
            query: Query text
            query_embedding: Optional embedding vector

        Returns:
            SHA256 hash hex string
        """
        hash_input = query.lower().strip()

        if query_embedding:
            # Include first/last few embedding dimensions for uniqueness
            emb_sample = query_embedding[:10] + query_embedding[-10:]
            emb_str = ','.join(f"{x:.6f}" for x in emb_sample)
            hash_input += f"|{emb_str}"

        return hashlib.sha256(hash_input.encode()).hexdigest()


# Convenience function for routes
def hybrid_search(
    db: Session,
    query: str,
    query_embedding: Optional[List[float]] = None,
    limit: int = 20,
    min_sim: float = 0.70,
    filters: Optional[Dict] = None,
) -> List[Dict]:
    """
    Convenience function for hybrid search.

    Args:
        db: Database session
        query: Search query text
        query_embedding: Optional precomputed query embedding
        limit: Maximum results to return
        min_sim: Minimum semantic similarity threshold
        filters: Optional dict with keys date_from, date_to, role, session_id, tags,
            include_steps (True = do not hide tool steps; see apps.note_visibility)

    Returns:
        List of search result dicts with RRF scores
    """
    engine = HybridSearchEngine(min_sim=min_sim)
    return engine.search(db, query, query_embedding, limit, filters=filters)
