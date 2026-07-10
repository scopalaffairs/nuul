import asyncio
import json
import os
from datetime import datetime

from apps.dynamic_clustering import DynamicClusteringSystem
from apps.hybrid_search import hybrid_search
from apps.message_intelligence import MessageIntelligenceService
from fastapi import APIRouter, BackgroundTasks, Query
from infrastructure.cache.embedding_cache import EmbeddingCacheService
from models import engine, get_db
from schemas import SearchResponse, SearchResult
from sqlalchemy import text

router = APIRouter(prefix="/api/analytics")

# Cost optimization constants
MIN_CONTENT_LENGTH = 10  # Skip embedding for very short queries
embedding_cache_service = EmbeddingCacheService(default_ttl_hours=24)

# Reuse one AsyncOpenAI client across searches. Constructing
# MessageIntelligenceService per request threw away the HTTP connection pool,
# adding a fresh TLS handshake (~100-300ms) to every embedding call.
_intelligence_service = None


def _get_intelligence_service() -> MessageIntelligenceService:
    global _intelligence_service
    if _intelligence_service is None:
        _intelligence_service = MessageIntelligenceService()
    return _intelligence_service


def _search_media_ocr(query: str, limit: int = 10, filters: dict = None) -> list:
    """Search media files by OCR text. Returns SearchResult-compatible dicts."""
    from models import Media as MediaModel

    filter_clauses = ["med.ocr_text IS NOT NULL", "med.ocr_text ILIKE :q"]
    params = {"q": f"%{query}%", "lim": limit}

    if filters:
        if filters.get("date_from"):
            filter_clauses.append("med.created_at >= :f_date_from")
            params["f_date_from"] = filters["date_from"]
        if filters.get("date_to"):
            filter_clauses.append("med.created_at <= :f_date_to")
            params["f_date_to"] = filters["date_to"]

    where = " AND ".join(filter_clauses)
    sql = text(f"""
        SELECT med.sha256, med.filename, med.mime, med.ocr_text, med.created_at
        FROM media med
        WHERE {where}
        ORDER BY med.created_at DESC
        LIMIT :lim
    """)

    results = []
    with engine.connect() as conn:
        rows = conn.execute(sql, params).fetchall()
        for i, row in enumerate(rows):
            preview = (row.ocr_text or "")[:400]
            results.append(
                SearchResult(
                    rank=i + 1,
                    score=0.7,
                    type="media",
                    content=f"[{row.mime or 'media'}] {row.filename or row.sha256[:12]}: {preview}",
                    tags=["ocr", row.mime.split("/")[0] if row.mime else "media"],
                    clusters=[],
                    session_id=None,
                    conversation_id=None,
                    message_id=row.sha256,
                    created_at=row.created_at.isoformat() if row.created_at else None,
                )
            )
    return results


# HYBRID SEARCH ENABLED (North Star Spec)
# Combines lexical (ts_rank_cd) + semantic (pgvector cosine) with RRF merge
# Embedding generation uses OpenAI text-embedding-3-small model


def create_pgvector_semantic_search_query():
    """
    Pure pgvector-based semantic search query for future use
    Requires 'embedding' column of type vector(1536) in messages table
    """
    return text(
        """
        SELECT m.id,
               m.content,
               m.role,
               m.created_at,
               c.intent,
               c.summary,
               ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') AS tags,
               (m.embedding <=> :query_embedding) AS distance
        FROM messages m
        LEFT JOIN classifications c ON c.message_id = m.id
        LEFT JOIN classification_tags ct ON ct.classification_id = c.id
        WHERE m.role = 'user'
          AND m.content IS NOT NULL
          AND LENGTH(m.content) > 10
          AND m.embedding IS NOT NULL
        GROUP BY m.id, m.content, m.role, m.created_at, c.intent, c.summary, m.embedding
        ORDER BY distance ASC
        LIMIT :limit;
    """
    )


@router.post("/run-analysis")
async def run_knowledge_analysis(background_tasks: BackgroundTasks):
    """Trigger knowledge analysis using available systems"""

    def run_analysis():
        try:
            # Use dynamic clustering system for analysis
            system = DynamicClusteringSystem()
            result = asyncio.run(system.auto_update_system())

            # Save analysis result
            with open("/tmp/analysis_result.json", "w") as f:
                json.dump(
                    {
                        "timestamp": datetime.utcnow().isoformat(),
                        "result": result,
                        "analysis_type": "dynamic_clustering",
                    },
                    f,
                    default=str,
                )

            return result

        except Exception as e:
            print(f"Analysis error: {e}")
            error_result = {
                "success": False,
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat(),
            }

            with open("/tmp/analysis_result.json", "w") as f:
                json.dump(error_result, f)

            return error_result

    # Run as background task
    background_tasks.add_task(run_analysis)

    return {
        "status": "started",
        "message": "Knowledge analysis started in background",
        "analysis_type": "dynamic_clustering",
        "timestamp": datetime.utcnow().isoformat(),
    }


@router.get("/search", response_model=SearchResponse)
async def semantic_search(
    query: str = Query(..., description="Search query"),
    limit: int = Query(200, ge=1, le=500, description="Maximum number of results"),
    search_type: str = Query(
        "hybrid", regex="^(hybrid|quick|lexical|qdrant)$", description="Search method: hybrid (RRF), quick (lexical-only), lexical (legacy), qdrant (vector DB)"
    ),
    diversify: bool = Query(False, description="Apply MMR diversity to results"),
    semantic: bool = Query(True, description="Include semantic (embedding) results. False = fast lexical-only path that skips the embedding API call (~300ms vs ~3.5s cold). Used for progressive 'lexical-first' UX."),
    min_sim: float = Query(0.70, ge=0.0, le=1.0, description="Minimum semantic similarity threshold"),
    date_from: str = Query(None, description="Filter: ISO date string (e.g. 2024-01-01)"),
    date_to: str = Query(None, description="Filter: ISO date string (e.g. 2024-12-31)"),
    tags: str = Query(None, description="Filter: comma-separated tag names"),
    role: str = Query(None, regex="^(user|assistant)$", description="Filter: message role"),
    session_id: str = Query(None, description="Filter: specific session ID"),
):
    """
    Multi-Modal Search (North Star Spec - T1)

    Search types:
    - hybrid: Lexical + semantic (pgvector) with RRF merge
    - quick: Lexical-only PostgreSQL full-text
    - lexical: Legacy lexical search
    - qdrant: Pure vector search using Qdrant (14k high-signal messages)

    Performance target: P95 < 120ms @ 10k items
    """
    try:
        results = []
        search_method = search_type

        # Build filters dict from optional query params
        active_filters = {}
        if date_from:
            active_filters["date_from"] = date_from
        if date_to:
            # Include the full end day
            active_filters["date_to"] = date_to + "T23:59:59" if "T" not in date_to else date_to
        if tags:
            active_filters["tags"] = [t.strip() for t in tags.split(",") if t.strip()]
        if role:
            active_filters["role"] = role
        if session_id:
            active_filters["session_id"] = session_id
        filters = active_filters if active_filters else None

        print(
            f"🔍 Search: '{query}' | method={search_type} | limit={limit} | diversify={diversify} | min_sim={min_sim}"
            + (f" | filters={list(filters.keys())}" if filters else "")
        )

        # Qdrant Vector Search
        if search_type == "qdrant":
            print(f"🔍 Qdrant vector search for: '{query}'")

            try:
                # Generate query embedding
                db_session = next(get_db())
                try:
                    async def create_embedding(text: str, **kwargs):
                        intelligence_service = _get_intelligence_service()
                        response = await intelligence_service.openai_client.embeddings.create(
                            model="text-embedding-3-small",
                            input=text.strip()
                        )
                        import numpy as np
                        return np.array(response.data[0].embedding)

                    query_embedding = await embedding_cache_service.get_or_create_embedding(
                        db=db_session,
                        content=query.strip(),
                        embedding_function=create_embedding
                    )

                    query_embedding_list = query_embedding.tolist() if hasattr(query_embedding, 'tolist') else query_embedding
                    print(f"  ✅ Query embedding ready ({len(query_embedding_list)} dims)")
                finally:
                    db_session.close()

                # Search Qdrant
                from infrastructure.external_apis.qdrant_client import QdrantClientWrapper
                qdrant = QdrantClientWrapper(url=os.getenv("QDRANT_URL", "http://qdrant:6333"))

                qdrant_results = await qdrant.search(
                    collection_name="agentic_dynamic_knowledge",
                    query_vector=query_embedding_list,
                    limit=limit,
                    score_threshold=min_sim if min_sim > 0 else None
                )

                print(f"  📊 Qdrant returned {len(qdrant_results)} results")

                # Convert Qdrant results to SearchResult format
                for i, hit in enumerate(qdrant_results):
                    payload = hit.get('payload', {})

                    # Add role emoji
                    role = payload.get('role', 'user')
                    role_prefix = "🤖 " if role == "assistant" else "👤 "

                    results.append(
                        SearchResult(
                            rank=i + 1,
                            score=hit.get('score', 0.0),
                            type="qdrant_vector",
                            content=role_prefix + payload.get('content', '')[:500],
                            tags=payload.get('tags', [])[:5],
                            clusters=[],
                            session_id=None,
                            conversation_id=payload.get('conversation_id'),
                            message_id=str(hit.get('id')),
                            created_at=payload.get('created_at')
                        )
                    )

                search_method = "qdrant_vector_search"
                print(f"✅ Qdrant search returned {len(results)} results")

            except Exception as e:
                print(f"  ❌ Qdrant search failed: {e}")
                import traceback
                traceback.print_exc()

        # Hybrid Search with RRF (North Star T1)
        if search_type == "hybrid":
            # Generate query embedding for semantic search
            query_embedding = None

            # Skip embedding when caller opts out (fast lexical-first path) or
            # for very short queries (cost optimization). hybrid_search() with a
            # None embedding runs lexical-only and returns in ~300ms instead of
            # blocking ~3.5s on a cold embedding API call.
            if not semantic:
                print("  ⏩ semantic=false → lexical-only fast path (skipping embedding)")
                query_embedding = None
            elif len(query.strip()) < MIN_CONTENT_LENGTH:
                print(f"  ⏩ Query too short ({len(query)} chars), skipping embedding (cost optimization)")
                query_embedding = None
            else:
                try:
                    # Use embedding cache to avoid duplicate API calls
                    db_session = next(get_db())
                    try:
                        async def create_embedding(text: str, **kwargs):
                            """Wrapper for OpenAI embedding API"""
                            intelligence_service = _get_intelligence_service()
                            response = await intelligence_service.openai_client.embeddings.create(
                                model="text-embedding-3-small",
                                input=text.strip()
                            )
                            import numpy as np
                            return np.array(response.data[0].embedding)

                        # Get or create embedding (cached)
                        query_embedding = await embedding_cache_service.get_or_create_embedding(
                            db=db_session,
                            content=query.strip(),
                            embedding_function=create_embedding
                        )

                        # Convert numpy array to list for database query
                        query_embedding = query_embedding.tolist() if hasattr(query_embedding, 'tolist') else query_embedding
                        print(f"  ✅ Query embedding ready ({len(query_embedding)} dims, cached)")
                    finally:
                        db_session.close()
                except Exception as e:
                    print(f"  ⚠️  Embedding generation failed: {e}, falling back to lexical-only")
                    query_embedding = None

            # Run hybrid search with RRF
            db_session = next(get_db())
            try:
                rrf_results = hybrid_search(
                    db=db_session,
                    query=query,
                    query_embedding=query_embedding,
                    limit=limit,
                    diversify=diversify,
                    min_sim=min_sim,
                    filters=filters,
                )

                # Batch-fetch ALL message details in a single query. Previously
                # this opened a fresh DB connection + ran a query per result
                # (N+1), which scaled linearly with `limit` (~2-3s @ 100 hits).
                # One ANY(uuid[]) query does the same work in ~90ms.
                rrf_ids = [str(rrf_result['id']) for rrf_result in rrf_results]
                rows_by_id = {}
                if rrf_ids:
                    with engine.connect() as conn:
                        detail_query = text("""
                            SELECT m.id, m.content, m.role, m.created_at, m.conversation_id,
                                   c.intent, c.summary, conv.session_id,
                                   ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') as tags
                            FROM messages m
                            LEFT JOIN classifications c ON c.message_id = m.id
                            LEFT JOIN classification_tags ct ON ct.classification_id = c.id
                            LEFT JOIN conversations conv ON conv.id = m.conversation_id
                            WHERE m.id = ANY(CAST(:message_ids AS uuid[]))
                            GROUP BY m.id, m.content, m.role, m.created_at, m.conversation_id, c.intent, c.summary, conv.session_id
                        """)
                        for row in conn.execute(detail_query, {"message_ids": rrf_ids}):
                            rows_by_id[str(row.id)] = row

                # Build SearchResults in RRF rank order (dict lookup preserves order)
                for i, rrf_result in enumerate(rrf_results):
                    row = rows_by_id.get(str(rrf_result['id']))
                    if not row:
                        continue

                    # Clean tags
                    clean_tags = []
                    if row.tags:
                        clean_tags = [
                            tag for tag in row.tags
                            if tag and tag.strip() and tag != "error"
                        ]

                    # Role prefix for clarity
                    role_prefix = "🤖 " if row.role == "assistant" else "👤 "
                    display_content = f"{role_prefix}{row.content[:500]}"

                    results.append(
                        SearchResult(
                            rank=i + 1,
                            score=rrf_result['rrf_score'],
                            type="hybrid_rrf",
                            content=display_content,
                            tags=clean_tags[:5],
                            clusters=[],
                            session_id=getattr(row, "session_id", None),
                            conversation_id=str(row.conversation_id) if row.conversation_id else None,
                            message_id=str(row.id),
                            created_at=row.created_at.isoformat() if row.created_at else None
                        )
                    )

                search_method = "hybrid_rrf_search"
                print(f"✅ Hybrid RRF search returned {len(results)} results")

            finally:
                db_session.close()

        # Enhanced database search - ALL CONTENT SOURCES
        if not results:
            print(
                "🔍 Running ENHANCED global search (all messages, titles, tags, metadata)..."
            )
            with engine.connect() as conn:
                # COMPREHENSIVE SEARCH: All data sources with relevance ranking
                enhanced_search_query = text(
                    """
                    WITH search_results AS (
                        SELECT DISTINCT
                            m.id,
                            LEFT(m.content, 500) as content,
                            m.role,
                            m.created_at,
                            m.conversation_id,  -- Added for frontend navigation
                            c.intent,
                            c.summary,
                            conv.session_id,
                            conv.title,
                            c.id as classification_id,
                            CASE 
                                -- Exact matches get highest priority
                                WHEN m.content ILIKE :exact_pattern THEN 
                                    CASE WHEN conv.session_id LIKE 'bulk_import%' THEN 105 ELSE 100 END
                                WHEN COALESCE(conv.title, '') ILIKE :exact_pattern THEN 98
                                WHEN COALESCE(c.summary, '') ILIKE :exact_pattern THEN 95
                                WHEN COALESCE(c.intent, '') ILIKE :exact_pattern THEN 90
                                
                                -- Word boundary matches
                                WHEN m.content ~* :word_regex THEN 
                                    CASE WHEN conv.session_id LIKE 'bulk_import%' THEN 90 ELSE 85 END
                                WHEN COALESCE(conv.title, '') ~* :word_regex THEN 83
                                WHEN COALESCE(c.summary, '') ~* :word_regex THEN 80
                                
                                -- Substring matches
                                WHEN m.content ILIKE :query_pattern THEN 
                                    CASE WHEN conv.session_id LIKE 'bulk_import%' THEN 70 ELSE 60 END
                                -- ERROR-RESILIENT: hashtag-agnostic content search (e.g., "chatgpt" finds "#chatGPT")
                                WHEN m.content ILIKE :query_no_hash_pattern AND :query_no_hash_pattern != :query_pattern THEN 
                                    CASE WHEN conv.session_id LIKE 'bulk_import%' THEN 68 ELSE 58 END
                                WHEN COALESCE(conv.title, '') ILIKE :query_pattern THEN 58
                                WHEN COALESCE(c.summary, '') ILIKE :query_pattern THEN 55
                                WHEN COALESCE(c.intent, '') ILIKE :query_pattern THEN 50
                                
                                -- File title/source_file matches (high priority for bulk imports)
                                WHEN COALESCE(m.meta->>'source_file', '') ILIKE :exact_pattern THEN 
                                    CASE WHEN conv.session_id LIKE 'bulk_import%' THEN 95 ELSE 85 END
                                -- ERROR-RESILIENT: filename without extension (e.g., "volvo" → "Volvo.md")
                                WHEN COALESCE(m.meta->>'source_file', '') ILIKE :filename_pattern THEN 
                                    CASE WHEN conv.session_id LIKE 'bulk_import%' THEN 88 ELSE 78 END
                                WHEN COALESCE(m.meta->>'source_file', '') ILIKE :query_pattern THEN 
                                    CASE WHEN conv.session_id LIKE 'bulk_import%' THEN 85 ELSE 75 END
                                    
                                -- Metadata JSON search (general)
                                WHEN COALESCE(m.meta::text, '') ILIKE :query_pattern THEN 40
                                WHEN COALESCE(conv.meta::text, '') ILIKE :query_pattern THEN 38
                                
                                ELSE 30
                            END as relevance_score
                        FROM messages m
                        LEFT JOIN classifications c ON c.message_id = m.id
                        LEFT JOIN conversations conv ON conv.id = m.conversation_id
                        WHERE m.role IN ('user', 'assistant')  -- INCLUDE ALL MESSAGES
                          AND m.content IS NOT NULL
                          AND LENGTH(m.content) > 5  -- Relaxed length requirement
                          AND (
                            -- Message content
                            m.content ILIKE :query_pattern
                            -- ERROR-RESILIENT: hashtag-agnostic content search
                            OR (m.content ILIKE :query_no_hash_pattern AND :query_no_hash_pattern != :query_pattern)
                            -- Classification data
                            OR COALESCE(c.summary, '') ILIKE :query_pattern  
                            OR COALESCE(c.intent, '') ILIKE :query_pattern
                            -- Conversation titles
                            OR COALESCE(conv.title, '') ILIKE :query_pattern
                            -- Tags (separate check)
                            OR EXISTS(SELECT 1 FROM classification_tags ct WHERE ct.classification_id = c.id AND ct.tag ILIKE :query_pattern)
                            -- File source/title from metadata (KEY ADDITION!)
                            OR COALESCE(m.meta->>'source_file', '') ILIKE :exact_pattern
                            OR COALESCE(m.meta->>'source_file', '') ILIKE :filename_pattern
                            OR COALESCE(m.meta->>'source_file', '') ILIKE :query_pattern
                            -- Metadata JSON fields (general)
                            OR COALESCE(m.meta::text, '') ILIKE :query_pattern
                            OR COALESCE(conv.meta::text, '') ILIKE :query_pattern
                          )
                    )
                    SELECT 
                        sr.*,
                        ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL) as tags
                    FROM search_results sr
                    LEFT JOIN classification_tags ct ON ct.classification_id = sr.classification_id
                    GROUP BY sr.id, sr.content, sr.role, sr.created_at, sr.conversation_id, sr.intent, sr.summary, sr.session_id, sr.title, sr.classification_id, sr.relevance_score
                    ORDER BY sr.relevance_score DESC, sr.created_at DESC
                    LIMIT :limit
                """
                )

                # Create different pattern types for better relevance
                exact_pattern = query  # Exact match
                word_regex = rf"\b{query}\b"  # Word boundary regex
                word_pattern = f"% {query} %"  # Word boundary match
                query_pattern = f"%{query}%"  # General substring

                # ERROR-RESILIENT PATTERNS for better UX
                # Remove hashtag for content matching
                query_no_hash = query.lstrip("#")
                query_no_hash_pattern = f"%{query_no_hash}%"

                # Filename without extension matching (e.g., "volvo" matches "Volvo.md")
                filename_pattern = (
                    f"%{query}.md%" if not query.endswith(".md") else query_pattern
                )

                result = conn.execute(
                    enhanced_search_query,
                    {
                        "exact_pattern": exact_pattern,
                        "word_regex": word_regex,
                        "word_pattern": word_pattern,
                        "query_pattern": query_pattern,
                        "query_no_hash_pattern": query_no_hash_pattern,
                        "filename_pattern": filename_pattern,
                        "limit": limit,
                    },
                )

                db_results = result.fetchall()
                print(f"📊 Database found {len(db_results)} text search results")

                # Process enhanced search results with all metadata
                for i, row in enumerate(db_results):
                    # Use database relevance score (0-100) converted to 0-1 scale
                    db_relevance = getattr(row, "relevance_score", 50)
                    score = min(db_relevance / 100.0, 1.0)

                    # Ensure minimum reasonable score
                    score = max(score, 0.3)

                    # Clean up tags from the query result
                    clean_tags = []
                    if hasattr(row, "tags") and row.tags:
                        clean_tags = [
                            tag
                            for tag in row.tags
                            if tag and tag.strip() and tag != "error"
                        ]

                    # Add role indicator to content for clarity
                    role_prefix = "🤖 " if row.role == "assistant" else "👤 "
                    display_content = f"{role_prefix}{row.content}"

                    results.append(
                        SearchResult(
                            rank=i + 1,
                            score=score,
                            type=f"{row.role}_match",
                            content=display_content,  # Already limited to 500 chars in SQL
                            tags=clean_tags[:5],  # Include tags from enhanced search
                            clusters=[],
                            session_id=getattr(row, "session_id", None),
                            conversation_id=(
                                str(getattr(row, "conversation_id", None))
                                if getattr(row, "conversation_id", None)
                                else None
                            ),
                            message_id=str(row.id),
                            created_at=(
                                row.created_at.isoformat() if row.created_at else None
                            ),
                        )
                    )

                search_method = "enhanced_global_search"
                print(f"✅ Relevance search processed {len(results)} results")

        # DISABLED: Dynamic clustering is too slow with 34k tags
        if search_type == "dynamic" and len(results) > 0:
            print("⚠️ Dynamic clustering disabled for performance - too many tags (34k)")
            # Continue with fast database results only

        # Sort results by similarity score (highest first)
        results.sort(key=lambda x: x.score, reverse=True)

        # Limit final results
        results = results[:limit]

        # If no results, try a broader search
        if len(results) == 0:
            print("🔍 No specific matches, trying broader search...")

            with engine.connect() as conn:
                broad_query = text(
                    """
                    SELECT m.id, m.content, m.role, m.created_at, m.conversation_id, c.intent, conv.session_id,
                           ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') as tags
                    FROM messages m
                    LEFT JOIN classifications c ON c.message_id = m.id
                    LEFT JOIN classification_tags ct ON ct.classification_id = c.id
                    LEFT JOIN conversations conv ON conv.id = m.conversation_id
                    WHERE m.role IN ('user', 'assistant') AND m.content IS NOT NULL
                    GROUP BY m.id, m.content, m.role, m.created_at, m.conversation_id, c.intent, conv.session_id
                    ORDER BY m.created_at DESC
                    LIMIT :limit
                """
                )

                result = conn.execute(broad_query, {"limit": min(limit, 5)})

                for i, row in enumerate(result):
                    clean_tags = []
                    if row.tags:
                        clean_tags = [
                            tag
                            for tag in row.tags
                            if tag and tag.strip() and tag != "error"
                        ]

                    # Add role indicator for broad search too
                    role_prefix = "🤖 " if row.role == "assistant" else "👤 "
                    display_content = f"{role_prefix}{(row.content[:300] + '...' if len(row.content) > 300 else row.content)}"

                    results.append(
                        SearchResult(
                            rank=i + 1,
                            score=0.2,
                            type="recent_message",
                            content=display_content,
                            tags=clean_tags[:5],
                            clusters=[],
                            session_id=getattr(row, "session_id", None),
                            conversation_id=(
                                str(getattr(row, "conversation_id", None))
                                if getattr(row, "conversation_id", None)
                                else None
                            ),
                            message_id=(
                                str(getattr(row, "id", None))
                                if getattr(row, "id", None)
                                else None
                            ),
                            created_at=(
                                row.created_at.isoformat() if row.created_at else None
                            ),
                        )
                    )

                search_method = "broad_fallback"
                print(f"📋 Broad search returned {len(results)} recent messages")

        # Append media OCR search results
        try:
            media_results = _search_media_ocr(query, limit=10, filters=filters)
            if media_results:
                results.extend(media_results)
                print(f"  📸 Media OCR: {len(media_results)} hits added")
        except Exception as media_err:
            print(f"  ⚠️  Media OCR search failed (non-critical): {media_err}")

        print(f"🎯 Final search result: {len(results)} items via {search_method}")

        return SearchResponse(
            query=query,
            results=results,
            result_count=len(results),
            search_type=search_method,
            timestamp=datetime.utcnow(),
        )

    except Exception as e:
        print(f"❌ Search system error: {e}")
        import traceback

        traceback.print_exc()

        # Always return something, never crash
        return SearchResponse(
            query=query,
            results=[
                SearchResult(
                    rank=1,
                    score=0.0,
                    type="error",
                    content=f"Search encountered an error: {str(e)[:200]}",
                    tags=["system_error"],
                    clusters=[],
                )
            ],
            result_count=1,
            search_type="error_handler",
            timestamp=datetime.utcnow(),
        )


@router.get("/top-themes")
async def get_top_themes(
    limit: int = Query(3, ge=1, le=10, description="Number of top themes")
):
    """
    Analytics "Top Themes" from neighbor graph (T8).

    Extracts top themes from kb_edge graph by analyzing:
    - Most connected messages (high edge count)
    - Shared tags across neighbors
    - Semantic cluster analysis

    Returns 3 tiles that link to filtered search.
    """
    try:
        with engine.connect() as conn:
            # Get top themes from neighbor graph
            result = conn.execute(
                text("""
                    WITH edge_stats AS (
                        SELECT
                            e.source_id,
                            COUNT(*) as neighbor_count,
                            AVG(e.weight) as avg_weight
                        FROM kb_edge e
                        GROUP BY e.source_id
                        HAVING COUNT(*) >= 3
                        ORDER BY neighbor_count DESC, avg_weight DESC
                        LIMIT 50
                    ),
                    theme_extraction AS (
                        SELECT
                            ct.tag as theme,
                            COUNT(DISTINCT es.source_id) as message_count,
                            AVG(es.neighbor_count) as avg_connectivity
                        FROM edge_stats es
                        JOIN messages m ON m.id = es.source_id
                        JOIN classifications c ON c.message_id = m.id
                        JOIN classification_tags ct ON ct.classification_id = c.id
                        WHERE ct.tag IS NOT NULL AND ct.tag != 'error'
                        GROUP BY ct.tag
                        HAVING COUNT(DISTINCT es.source_id) >= 2
                    )
                    SELECT
                        theme,
                        message_count,
                        ROUND(avg_connectivity::numeric, 2) as avg_connectivity
                    FROM theme_extraction
                    ORDER BY message_count DESC, avg_connectivity DESC
                    LIMIT :limit
                """),
                {"limit": limit}
            )

            themes = []
            for row in result:
                themes.append({
                    "theme": row.theme,
                    "message_count": row.message_count,
                    "avg_connectivity": float(row.avg_connectivity),
                    "search_link": f"/api/analytics/search?query={row.theme}&limit=20"
                })

            return {
                "success": True,
                "themes": themes,
                "count": len(themes),
                "timestamp": datetime.utcnow().isoformat()
            }

    except Exception as e:
        print(f"❌ Top themes extraction failed: {e}")
        return {
            "success": False,
            "themes": [],
            "count": 0,
            "error": str(e)
        }


@router.post("/auto-update-hook")
async def auto_update_hook(background_tasks: BackgroundTasks):
    """Webhook to trigger automatic clustering check after new messages"""

    def check_and_update():
        try:
            # Only update if significant changes
            system = DynamicClusteringSystem()
            result = asyncio.run(system.auto_update_system())

            with open("/tmp/auto_update_log.json", "w") as f:
                json.dump(
                    {"timestamp": datetime.utcnow().isoformat(), "result": result},
                    f,
                    default=str,
                )

        except Exception as e:
            with open("/tmp/auto_update_log.json", "w") as f:
                json.dump(
                    {"timestamp": datetime.utcnow().isoformat(), "error": str(e)}, f
                )

    background_tasks.add_task(check_and_update)

    return {"status": "auto_update_triggered", "timestamp": datetime.utcnow()}
