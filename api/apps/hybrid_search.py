"""
Hybrid Search with Reciprocal Rank Fusion (RRF)

Combines lexical (full-text) and semantic (pgvector cosine) search using RRF merge.
Implements the North Star spec for deterministic, low-compute knowledge retrieval.

Key features:
- Lexical: ts_rank_cd with plainto_tsquery
- Semantic: pgvector cosine similarity (1 - distance)
- RRF merge: RRF(d) = Σ 1/(60 + rank_i(d))
- Optional MMR diversity for top-K results
- Deterministic ordering with ID tie-breaks
"""

import hashlib
import time
from typing import List, Dict, Tuple, Optional, Set
from uuid import UUID

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session


class HybridSearchEngine:
    """
    Hybrid search combining lexical and semantic retrieval with RRF fusion.
    """

    def __init__(
        self,
        rrf_k: int = 60,
        min_sim: float = 0.70,
        enable_mmr: bool = False,
        mmr_lambda: float = 0.7
    ):
        """
        Args:
            rrf_k: RRF constant (default 60 from spec)
            min_sim: Minimum cosine similarity threshold
            enable_mmr: Enable MMR diversity post-processing
            mmr_lambda: MMR diversity parameter (0=diverse, 1=relevant)
        """
        self.rrf_k = rrf_k
        self.min_sim = min_sim
        self.enable_mmr = enable_mmr
        self.mmr_lambda = mmr_lambda

    def _build_filter_fragment(self, filters: Optional[Dict]) -> Tuple[str, Dict]:
        """Build SQL WHERE fragment + params from optional filter dict."""
        if not filters:
            return "", {}

        clauses = []
        params: Dict = {}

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
        diversify: bool = False,
        filters: Optional[Dict] = None,
    ) -> List[Dict]:
        """
        Perform hybrid search with RRF merge.

        Args:
            db: Database session
            query: Search query text
            query_embedding: Precomputed query embedding (1536-dim vector)
            limit: Final result limit
            lexical_top_n: Top-N for lexical search
            semantic_top_n: Top-N for semantic search
            diversify: Apply MMR diversity to top results

        Returns:
            List of search results with RRF scores, deterministically ordered
        """
        start_time = time.time()
        filter_sql, filter_params = self._build_filter_fragment(filters)

        # Step 1: Lexical search (ts_rank_cd)
        lexical_results = self._lexical_search(db, query, lexical_top_n, filter_sql, filter_params)
        print(f"  📝 Lexical: {len(lexical_results)} results in {int((time.time() - start_time) * 1000)}ms")

        # Step 2: Semantic search (pgvector cosine)
        semantic_results = []
        if query_embedding:
            sem_start = time.time()
            semantic_results = self._semantic_search(db, query_embedding, semantic_top_n, filter_sql, filter_params)
            print(f"  🧠 Semantic: {len(semantic_results)} results in {int((time.time() - sem_start) * 1000)}ms")

        # Step 3: RRF merge
        merged_results = self._rrf_merge(lexical_results, semantic_results, limit * 3)  # Get more for MMR
        print(f"  🔀 RRF merged: {len(merged_results)} results")

        # Step 4: Optional MMR diversity
        if diversify and self.enable_mmr and query_embedding and len(merged_results) > limit:
            mmr_start = time.time()
            merged_results = self._apply_mmr(merged_results, query_embedding, limit)
            print(f"  🎯 MMR diversity: {limit} results in {int((time.time() - mmr_start) * 1000)}ms")
        else:
            merged_results = merged_results[:limit]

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
    ) -> List[Tuple[UUID, float]]:
        """
        Lexical search using PostgreSQL ts_rank_cd with GIN index.

        Returns:
            List of (message_id, rank_score) tuples, ordered by rank desc
        """
        # NOTE: the tsvector expression MUST match the GIN index
        # `idx_messages_tsv` exactly — to_tsvector('simple', COALESCE(content, ''))
        # — or Postgres falls back to a full seq scan recomputing tsvector for
        # every row (~4s @ 48k rows vs ~280ms via the index).
        query_sql = text(f"""
            SELECT
                m.id,
                ts_rank_cd(
                    to_tsvector('simple', COALESCE(m.content, '')),
                    plainto_tsquery('simple', :query)
                ) AS rank_score
            FROM messages m
            WHERE
                to_tsvector('simple', COALESCE(m.content, '')) @@ plainto_tsquery('simple', :query)
                AND m.content IS NOT NULL
                AND LENGTH(m.content) > 10
                {filter_sql}
            ORDER BY rank_score DESC
            LIMIT :top_n
        """)

        params = {"query": query, "top_n": top_n, **(filter_params or {})}
        result = db.execute(query_sql, params)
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

    def _apply_mmr(
        self,
        results: List[Dict],
        query_embedding: List[float],
        top_k: int
    ) -> List[Dict]:
        """
        Apply Maximal Marginal Relevance (MMR) for diversity.

        MMR = λ * sim(q, d) - (1-λ) * max(sim(d, d'))

        Args:
            results: RRF merged results with embeddings
            query_embedding: Query embedding vector
            top_k: Final number of diverse results

        Returns:
            Diversified top-K results
        """
        # NOTE: This requires fetching embeddings from DB for diversity calculation
        # For now, we'll keep it simple and just return top-K by RRF score
        # Full MMR implementation would require embedding lookup in memory
        return results[:top_k]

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
    diversify: bool = False,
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
        diversify: Apply MMR diversity
        min_sim: Minimum semantic similarity threshold
        filters: Optional dict with keys date_from, date_to, role, session_id, tags

    Returns:
        List of search result dicts with RRF scores
    """
    engine = HybridSearchEngine(min_sim=min_sim, enable_mmr=diversify)
    return engine.search(db, query, query_embedding, limit, diversify=diversify, filters=filters)
