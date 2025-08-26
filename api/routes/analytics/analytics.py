import asyncio
import json
import os
from datetime import datetime

from apps.dynamic_clustering import DynamicClusteringSystem
from fastapi import APIRouter, BackgroundTasks, Query
from models import engine
from schemas import SearchResponse, SearchResult
from sqlalchemy import text

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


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
    """Semantic search through knowledge base - WORKING VERSION"""
    try:
        results = []
        search_method = "database_fallback"

        print(
            f"🔍 Searching for: '{query}' with method: {search_type} (limit: {limit})"
        )

        # Always start with database search - it's reliable
        with engine.connect() as conn:
            # Simple but effective search query
            base_search_query = text(
                """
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
                WHERE m.role = 'user'
                  AND m.content IS NOT NULL
                  AND LENGTH(m.content) > 10
                  AND (
                    LOWER(m.content) LIKE LOWER(:query_pattern)
                    OR LOWER(COALESCE(c.summary, '')) LIKE LOWER(:query_pattern)  
                    OR LOWER(COALESCE(c.intent, '')) LIKE LOWER(:query_pattern)
                    OR EXISTS (
                        SELECT 1 FROM classification_tags ct2 
                        WHERE ct2.classification_id = c.id 
                        AND LOWER(ct2.tag) LIKE LOWER(:query_pattern)
                    )
                  )
                GROUP BY m.id, m.content, m.role, m.created_at, c.intent, c.summary
                ORDER BY m.created_at DESC
                LIMIT :limit
            """
            )

            query_pattern = f"%{query.lower()}%"
            result = conn.execute(
                base_search_query, {"query_pattern": query_pattern, "limit": limit}
            )

            db_results = result.fetchall()
            print(f"📊 Database found {len(db_results)} raw results")

            # Process results and calculate relevance scores
            for i, row in enumerate(db_results):
                # Calculate relevance score
                content_lower = row.content.lower()
                query_lower = query.lower()

                score = 0.3  # Base score
                if query_lower in content_lower:
                    score = 0.9
                elif any(word in content_lower for word in query_lower.split()):
                    score = 0.7

                # Boost score for tag matches
                if row.tags:
                    tag_text = " ".join(row.tags).lower()
                    if query_lower in tag_text:
                        score += 0.2

                # Boost score for intent/summary matches
                if row.intent and query_lower in row.intent.lower():
                    score += 0.1
                if row.summary and query_lower in row.summary.lower():
                    score += 0.1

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
                        rank=i + 1,
                        score=min(score, 1.0),  # Cap at 1.0
                        type="message",
                        content=(
                            row.content
                            # [:300] + "..."
                            # if len(row.content) > 300
                            # else row.content
                        ),
                        tags=clean_tags[:5],
                        clusters=[],
                    )
                )

            search_method = "database_text_search"
            print(f"✅ Database search processed {len(results)} results")

        # Try dynamic clustering if requested and we have results
        if search_type == "dynamic" and len(results) > 0:
            try:
                print("🔄 Attempting dynamic clustering search...")

                # Try to use dynamic clustering system
                from apps.dynamic_clustering import DynamicClusteringSystem

                system = DynamicClusteringSystem()

                # Load current clustering state if exists
                import os

                if os.path.exists("/tmp/clustering_state.json"):
                    with open("/tmp/clustering_state.json", "r") as f:
                        state = json.load(f)
                        system.current_clusters = {
                            int(k): v for k, v in state["clusters"].items()
                        }
                        system.last_update = datetime.fromisoformat(
                            state["last_update"]
                        )
                    print("📁 Loaded clustering state")

                # Try cluster search
                cluster_results = await system.smart_search_with_clusters(query, limit)

                if cluster_results and len(cluster_results) > 0:
                    print(
                        f"🧠 Dynamic clustering found {len(cluster_results)} additional results"
                    )

                    # Add cluster results (but avoid duplicates)
                    existing_content = {r.content[:100] for r in results}

                    for cluster_result in cluster_results:
                        if isinstance(cluster_result, dict):
                            content = cluster_result.get("content", "")[:100]
                            if content not in existing_content:
                                results.append(
                                    SearchResult(
                                        rank=len(results) + 1,
                                        score=cluster_result.get("score", 0.6),
                                        type="cluster_result",
                                        content=cluster_result.get("content", "")[:300],
                                        tags=cluster_result.get("tags", [])[:5],
                                        clusters=cluster_result.get("clusters", []),
                                    )
                                )

                    search_method = "database+dynamic_clustering"

            except Exception as cluster_error:
                print(f"⚠️ Dynamic clustering failed: {cluster_error}")
                # Continue with database results

        # Sort results by score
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
