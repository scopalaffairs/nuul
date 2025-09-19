import asyncio
import json
import os
from datetime import datetime

from apps.dynamic_clustering import DynamicClusteringSystem
from fastapi import APIRouter, BackgroundTasks, Query
from models import engine
from schemas import SearchResponse, SearchResult
from sqlalchemy import text

# Semantic search dependencies disabled for performance
# from qdrant_client import QdrantClient
# from sentence_transformers import SentenceTransformer

router = APIRouter(prefix="/api/analytics")


# SEMANTIC SEARCH DISABLED FOR PERFORMANCE
# Semantic search with Qdrant was too slow for local development
# and caused the entire API to hang during SentenceTransformer model downloads.
# All search now uses fast database queries only.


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
    limit: int = Query(10, ge=1, le=50, description="Maximum number of results"),
    search_type: str = Query(
        "quick", regex="^(quick|dynamic)$", description="Search method"
    ),
):
    """Fast semantic search through knowledge base - PERFORMANCE OPTIMIZED"""
    try:
        results = []
        search_method = "fast_database_search"

        print(
            f"🔍 Searching for: '{query}' with method: {search_type} (limit: {limit})"
        )

        # DISABLE semantic search for performance - use only database search
        print("⚡ Using fast database search only (semantic search disabled)")
        vector_results = []

        if vector_results:
            print(f"🎯 Qdrant found {len(vector_results)} semantic results")

            # Get message IDs for database lookup
            message_ids = [r["message_id"] for r in vector_results]

            with engine.connect() as conn:
                # Create SQL query with message IDs and preserve similarity scores
                placeholders = ", ".join([f":id_{i}" for i in range(len(message_ids))])
                semantic_query = text(
                    f"""
                    SELECT DISTINCT
                        m.id,
                        m.content,
                        m.role,
                        m.created_at,
                        c.intent,
                        c.summary,
                        ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') as tags
                    FROM messages m
                    LEFT JOIN classifications c ON c.message_id = m.id
                    LEFT JOIN classification_tags ct ON ct.classification_id = c.id
                    WHERE m.id::text IN ({placeholders})
                      AND m.role = 'user'
                      AND m.content IS NOT NULL
                      AND LENGTH(m.content) > 10
                    GROUP BY m.id, m.content, m.role, m.created_at, c.intent, c.summary
                """
                )

                # Create parameters dict for message IDs
                params = {f"id_{i}": message_ids[i] for i in range(len(message_ids))}

                result = conn.execute(semantic_query, params)
                db_results = result.fetchall()

                # Create a score lookup dict
                score_lookup = {r["message_id"]: r["score"] for r in vector_results}

                # Process results with Qdrant similarity scores
                for row in db_results:
                    message_id = str(row.id)
                    similarity_score = score_lookup.get(message_id, 0.5)

                    # Clean up tags
                    clean_tags = []
                    if row.tags:
                        clean_tags = [
                            tag
                            for tag in row.tags
                            if tag and tag.strip() and tag != "error"
                        ]

                    results.append(
                        SearchResult(
                            rank=len(results) + 1,
                            score=similarity_score,  # Use Qdrant similarity score
                            type="semantic_match",
                            content=row.content,
                            tags=clean_tags[:5],
                            clusters=[],
                        )
                    )

                search_method = "qdrant_semantic_search"
                print(f"✅ Semantic search processed {len(results)} results")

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
