import asyncio
import json
import os
from datetime import datetime

from apps.dynamic_clustering import DynamicClusteringSystem
from fastapi import APIRouter, BackgroundTasks, Query
from models import engine
from schemas import SearchResponse, SearchResult
from sqlalchemy import text
from qdrant_client import QdrantClient
from sentence_transformers import SentenceTransformer

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


async def semantic_search_with_qdrant(query: str, limit: int = 10):
    """
    Performs semantic search using Qdrant with embeddings
    Returns message IDs and similarity scores for database lookup
    """
    try:
        # Initialize embedding model and Qdrant client
        embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
        qdrant_client = QdrantClient(url=os.getenv("QDRANT_URL", "http://qdrant:6333"))
        
        # Generate query embedding
        query_embedding = embedding_model.encode([query])[0].tolist()
        
        # Search in Qdrant collections for messages
        # Try different collections that might contain messages
        collections_to_search = ["messages", "conversation_memory", "tfidf_messages"]
        
        all_results = []
        
        for collection in collections_to_search:
            try:
                # Check if collection exists
                collections = qdrant_client.get_collections()
                existing_names = [c.name for c in collections.collections]
                
                if collection not in existing_names:
                    continue
                
                # Search in collection
                search_results = qdrant_client.search(
                    collection_name=collection,
                    query_vector=query_embedding,
                    limit=limit * 2,  # Get more results to filter duplicates
                    score_threshold=0.3  # Minimum similarity threshold
                )
                
                for result in search_results:
                    # Extract message ID from payload
                    payload = result.payload
                    message_id = payload.get("message_id") or payload.get("id")
                    
                    if message_id:
                        all_results.append({
                            "message_id": str(message_id),
                            "score": float(result.score),
                            "collection": collection,
                            "payload": payload
                        })
                        
            except Exception as e:
                print(f"⚠️ Error searching collection {collection}: {e}")
                continue
        
        # Remove duplicates and sort by score
        seen_ids = set()
        unique_results = []
        
        for result in sorted(all_results, key=lambda x: x["score"], reverse=True):
            if result["message_id"] not in seen_ids:
                seen_ids.add(result["message_id"])
                unique_results.append(result)
                
        return unique_results[:limit]
        
    except Exception as e:
        print(f"❌ Semantic search with Qdrant failed: {e}")
        return []


def create_pgvector_semantic_search_query():
    """
    Pure pgvector-based semantic search query for future use
    Requires 'embedding' column of type vector(1536) in messages table
    """
    return text("""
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
    """)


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

        # SKIP slow vector search for now - direct database search
        print("⚡ Using fast database search (vector search disabled for performance)")
        vector_results = []
        
        if vector_results:
            print(f"🎯 Qdrant found {len(vector_results)} semantic results")
            
            # Get message IDs for database lookup
            message_ids = [r["message_id"] for r in vector_results]
            
            with engine.connect() as conn:
                # Create SQL query with message IDs and preserve similarity scores
                placeholders = ", ".join([f":id_{i}" for i in range(len(message_ids))])
                semantic_query = text(f"""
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
                """)
                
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
                            tag for tag in row.tags 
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
        
        # Fast database search (skip vector search for performance)
        if not results:
            print("⚡ Running optimized database search...")
            with engine.connect() as conn:
                # RELEVANCE-OPTIMIZED: Better relevance ranking
                fast_search_query = text(
                    """
                    SELECT DISTINCT
                        m.id,
                        LEFT(m.content, 500) as content,  -- Limit content length
                        m.role,
                        m.created_at,
                        c.intent,
                        c.summary,
                        CASE 
                            WHEN m.content ILIKE :exact_pattern THEN 100
                            WHEN c.summary ILIKE :exact_pattern THEN 95
                            WHEN c.intent ILIKE :exact_pattern THEN 90
                            WHEN m.content ~* :word_regex THEN 85  -- Word boundary regex
                            WHEN c.summary ILIKE :word_pattern THEN 80
                            WHEN m.content ILIKE :query_pattern THEN 50
                            ELSE 30
                        END as relevance_score
                    FROM messages m
                    LEFT JOIN classifications c ON c.message_id = m.id
                    WHERE m.role = 'user'
                      AND m.content IS NOT NULL
                      AND LENGTH(m.content) > 10
                      AND (
                        m.content ILIKE :query_pattern
                        OR COALESCE(c.summary, '') ILIKE :query_pattern  
                        OR COALESCE(c.intent, '') ILIKE :query_pattern
                      )
                    ORDER BY relevance_score DESC, m.created_at DESC
                    LIMIT :limit
                """
                )

                # Create different pattern types for better relevance
                exact_pattern = query  # Exact match
                word_regex = fr'\b{query}\b'  # Word boundary regex
                word_pattern = f"% {query} %"  # Word boundary match
                query_pattern = f"%{query}%"  # General substring
                
                result = conn.execute(
                    fast_search_query, {
                        "exact_pattern": exact_pattern,
                        "word_regex": word_regex,
                        "word_pattern": word_pattern, 
                        "query_pattern": query_pattern,
                        "limit": limit
                    }
                )

                db_results = result.fetchall()
                print(f"📊 Database found {len(db_results)} text search results")

                # Process results using database-calculated relevance scores
                for i, row in enumerate(db_results):
                    # Use database relevance score (0-100) converted to 0-1 scale
                    db_relevance = getattr(row, 'relevance_score', 50)
                    score = min(db_relevance / 100.0, 1.0)
                    
                    # Ensure minimum reasonable score
                    score = max(score, 0.3)

                    results.append(
                        SearchResult(
                            rank=i + 1,
                            score=score,
                            type="relevance_match",
                            content=row.content,  # Already limited to 500 chars in SQL
                            tags=[],  # Skip tags for performance
                            clusters=[],
                        )
                    )

                search_method = "relevance_optimized_search"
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
                    SELECT m.content, m.role, m.created_at, c.intent,
                           ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') as tags
                    FROM messages m
                    LEFT JOIN classifications c ON c.message_id = m.id
                    LEFT JOIN classification_tags ct ON ct.classification_id = c.id
                    WHERE m.role = 'user' AND m.content IS NOT NULL
                    GROUP BY m.id, m.content, m.role, m.created_at, c.intent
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

                    results.append(
                        SearchResult(
                            rank=i + 1,
                            score=0.2,
                            type="recent_message",
                            content=(
                                row.content[:300] + "..."
                                if len(row.content) > 300
                                else row.content
                            ),
                            tags=clean_tags[:5],
                            clusters=[],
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
