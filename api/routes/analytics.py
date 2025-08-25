import asyncio
import json
import os
from datetime import datetime
from typing import Dict

from apps.cluster_quality_metrics import ClusterQualityEvaluator
from apps.dynamic_clustering import DynamicClusteringSystem, auto_cluster_update
from apps.main_analyzer import MainKnowledgeAnalyzer
from apps.quick_analyzer_qdrant import QuickAnalyzerWithQdrant
from apps.semantic_clustering import (
    SemanticConversationClustering,
    run_semantic_conversation_clustering,
)
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from models import engine
from schemas import (
    AnalyticsStatus,
    ClusterInfo,
    ClusterUpdateResponse,
    SearchResponse,
    SearchResult,
)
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


# Ersetze auch die suggest_tags function:


@router.post("/suggest-tags")
async def suggest_tags_for_content(
    content: str = Query(..., description="Content to analyze for tag suggestions"),
    limit: int = Query(5, ge=1, le=20, description="Maximum number of suggestions"),
):
    """Get tag suggestions for given content using database analysis"""
    try:
        print(f"🏷️ Suggesting tags for: {content[:50]}...")

        # Get existing tags from database
        with engine.connect() as conn:
            tag_query = text(
                """
                SELECT 
                    ct.tag,
                    COUNT(*) as usage_count,
                    STRING_AGG(DISTINCT m.content, ' | ') as example_content
                FROM classification_tags ct
                JOIN classifications c ON ct.classification_id = c.id
                JOIN messages m ON c.message_id = m.id
                WHERE ct.tag != 'error' AND ct.tag IS NOT NULL
                GROUP BY ct.tag
                HAVING COUNT(*) > 0
                ORDER BY usage_count DESC
                LIMIT 50
            """
            )

            result = conn.execute(tag_query)
            existing_tags = []

            for row in result:
                existing_tags.append(
                    {
                        "tag": row.tag,
                        "usage_count": row.usage_count,
                        "example": (
                            row.example_content[:100] if row.example_content else ""
                        ),
                    }
                )

        # Simple similarity matching
        content_words = set(content.lower().split())
        suggestions = []

        for tag_data in existing_tags:
            tag = tag_data["tag"]
            tag_words = set(tag.lower().split())

            # Calculate word overlap
            overlap = len(content_words.intersection(tag_words))

            if overlap > 0:
                similarity = overlap / max(len(content_words), len(tag_words))
                confidence = (
                    "high"
                    if similarity > 0.5
                    else "medium" if similarity > 0.2 else "low"
                )

                suggestions.append(
                    {
                        "tag": tag,
                        "similarity": similarity,
                        "confidence": confidence,
                        "usage_count": tag_data["usage_count"],
                        "example": tag_data["example"],
                    }
                )

        # Sort by similarity and limit
        suggestions.sort(
            key=lambda x: (x["similarity"], x["usage_count"]), reverse=True
        )
        suggestions = suggestions[:limit]

        print(f"✅ Generated {len(suggestions)} tag suggestions")

        return {
            "content_preview": content[:100] + "..." if len(content) > 100 else content,
            "suggestions": suggestions,
            "suggestion_count": len(suggestions),
            "total_available_tags": len(existing_tags),
        }

    except Exception as e:
        print(f"Tag suggestion error: {e}")
        import traceback

        traceback.print_exc()

        return {
            "content_preview": content[:100] + "..." if len(content) > 100 else content,
            "suggestions": [],
            "suggestion_count": 0,
            "error": str(e),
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


@router.get("/status", response_model=AnalyticsStatus)
async def get_analytics_status():
    """Get current analytics system status"""
    try:
        # Check database stats
        with engine.connect() as conn:
            stats = {
                "messages": conn.execute(
                    text("SELECT COUNT(*) FROM messages WHERE role = 'user'")
                ).scalar(),
                "conversations": conn.execute(
                    text("SELECT COUNT(*) FROM conversations")
                ).scalar(),
                "classifications": conn.execute(
                    text("SELECT COUNT(*) FROM classifications")
                ).scalar(),
                "tags": conn.execute(
                    text(
                        "SELECT COUNT(*) FROM classification_tags WHERE tag != 'error'"
                    )
                ).scalar(),
                "unique_tags": conn.execute(
                    text(
                        "SELECT COUNT(DISTINCT tag) FROM classification_tags WHERE tag != 'error'"
                    )
                ).scalar(),
            }

        # Check if clustering state exists
        clustering_state_exists = os.path.exists("/tmp/clustering_state.json")
        last_clustering = None

        if clustering_state_exists:
            try:
                with open("/tmp/clustering_state.json", "r") as f:
                    state = json.load(f)
                    last_clustering = state.get("last_update")
            except:
                pass

        return AnalyticsStatus(
            status="healthy",
            message="Analytics system operational",
            timestamp=datetime.utcnow(),
            details={
                **stats,
                "clustering_available": clustering_state_exists,
                "last_clustering": last_clustering,
            },
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analytics status error: {str(e)}")


@router.get("/stats")
async def get_analytics_stats():
    """Grundlegende Analytics Statistiken"""
    try:
        with engine.connect() as conn:
            # Basic counts
            conv_count = conn.execute(
                text("SELECT COUNT(*) FROM conversations")
            ).scalar()
            msg_count = conn.execute(
                text("SELECT COUNT(*) FROM messages WHERE role = 'user'")
            ).scalar()
            class_count = conn.execute(
                text("SELECT COUNT(*) FROM classifications")
            ).scalar()
            tag_count = conn.execute(
                text("SELECT COUNT(*) FROM classification_tags WHERE tag != 'error'")
            ).scalar()
            unique_tags = conn.execute(
                text(
                    "SELECT COUNT(DISTINCT tag) FROM classification_tags WHERE tag != 'error'"
                )
            ).scalar()

            # Recent activity
            recent_messages = conn.execute(
                text(
                    """
                SELECT COUNT(*) FROM messages 
                WHERE created_at > NOW() - INTERVAL '7 days' AND role = 'user'
            """
                )
            ).scalar()

            return {
                "conversations": conv_count,
                "messages": msg_count,
                "classifications": class_count,
                "tags": tag_count,
                "unique_tags": unique_tags,
                "recent_messages_7d": recent_messages,
                "timestamp": datetime.utcnow(),
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Stats error: {str(e)}")


@router.post("/cluster-update", response_model=ClusterUpdateResponse)
async def trigger_cluster_update(
    background_tasks: BackgroundTasks,
    force: bool = Query(False, description="Force update even if not needed"),
):
    """Trigger clustering update (auto-detects if needed or force)"""

    def run_cluster_update():
        """Background task for clustering"""
        try:
            system = DynamicClusteringSystem()

            if force:
                system.last_update = None  # Force update

            result = asyncio.run(system.auto_update_system())

            # Save result for retrieval
            with open("/tmp/last_cluster_result.json", "w") as f:
                json.dump(result, f, default=str)

            return result

        except Exception as e:
            error_result = {
                "updated": False,
                "reason": f"Error: {str(e)}",
                "timestamp": datetime.utcnow().isoformat(),
            }

            with open("/tmp/last_cluster_result.json", "w") as f:
                json.dump(error_result, f)

            return error_result

    # Start background task
    background_tasks.add_task(run_cluster_update)

    return ClusterUpdateResponse(
        updated=True,
        reason="Clustering update started in background",
        timestamp=datetime.utcnow(),
    )


@router.get("/cluster-status", response_model=ClusterUpdateResponse)
async def get_cluster_status():
    """Get status of last clustering operation"""
    try:
        if os.path.exists("/tmp/last_cluster_result.json"):
            with open("/tmp/last_cluster_result.json", "r") as f:
                result = json.load(f)

            # Convert to response format
            cluster_info = []
            if "clusters" in result and result["clusters"]:
                for cluster_id, tags in result["clusters"].items():
                    cluster_info.append(
                        ClusterInfo(
                            cluster_id=int(cluster_id),
                            tags=tags,
                            tag_count=len(tags),
                            total_usage=0,  # Could calculate this
                            avg_usage=0.0,
                        )
                    )

            return ClusterUpdateResponse(
                updated=result.get("updated", False),
                reason=result.get("reason", "Unknown"),
                cluster_count=len(cluster_info),
                new_clusters=cluster_info,
                timestamp=datetime.fromisoformat(
                    result.get("timestamp", datetime.utcnow().isoformat())
                ),
            )
        else:
            return ClusterUpdateResponse(
                updated=False,
                reason="No clustering operation found",
                timestamp=datetime.utcnow(),
            )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cluster status error: {str(e)}")


@router.get("/clusters")
async def get_current_clusters():
    """Get current cluster information"""
    try:
        if os.path.exists("/tmp/clustering_state.json"):
            with open("/tmp/clustering_state.json", "r") as f:
                state = json.load(f)

            clusters_info = []
            for cluster_id, tags in state["clusters"].items():
                clusters_info.append(
                    {
                        "cluster_id": int(cluster_id),
                        "tags": tags,
                        "tag_count": len(tags),
                    }
                )

            return {
                "clusters": clusters_info,
                "cluster_count": len(clusters_info),
                "total_tags": state.get("total_tags", 0),
                "last_update": state.get("last_update"),
                "status": "available",
            }
        else:
            return {
                "clusters": [],
                "cluster_count": 0,
                "total_tags": 0,
                "last_update": None,
                "status": "no_clustering_data",
            }

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Clusters retrieval error: {str(e)}"
        )


@router.post("/suggest-tags")
async def suggest_tags_for_content(
    content: str = Query(..., description="Content to analyze for tag suggestions"),
    limit: int = Query(5, ge=1, le=20, description="Maximum number of suggestions"),
):
    """Get tag suggestions for given content"""
    try:
        # Use quick analyzer for tag suggestions
        analyzer = QuickAnalyzerWithQdrant()

        # Simple TF-IDF based suggestions
        if hasattr(analyzer, "tags_df") and len(analyzer.tags_df) > 0:
            unique_tags = analyzer.tags_df["tag"].unique().tolist()

            # Create simple suggestion based on word overlap
            content_words = set(content.lower().split())
            suggestions = []

            for tag in unique_tags:
                tag_words = set(tag.lower().split())
                overlap = len(content_words.intersection(tag_words))

                if overlap > 0:
                    usage_count = len(analyzer.tags_df[analyzer.tags_df["tag"] == tag])
                    suggestions.append(
                        {
                            "tag": tag,
                            "similarity": overlap
                            / max(len(content_words), len(tag_words)),
                            "confidence": (
                                "high"
                                if overlap >= 2
                                else "medium" if overlap == 1 else "low"
                            ),
                            "usage_count": usage_count,
                        }
                    )

            # Sort by similarity and take top results
            suggestions.sort(key=lambda x: x["similarity"], reverse=True)
            suggestions = suggestions[:limit]

            return {
                "content_preview": (
                    content[:100] + "..." if len(content) > 100 else content
                ),
                "suggestions": suggestions,
                "suggestion_count": len(suggestions),
            }
        else:
            return {
                "content_preview": (
                    content[:100] + "..." if len(content) > 100 else content
                ),
                "suggestions": [],
                "suggestion_count": 0,
                "message": "No existing tags for suggestions",
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Tag suggestion error: {str(e)}")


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


# In routes/analytics.py hinzufügen:
@router.get("/classifications/intent-distribution")
async def get_intent_distribution():
    try:
        with engine.connect() as conn:
            query = text(
                """
                SELECT 
                    c.intent as label,
                    COUNT(*) as count,
                    AVG(c.confidence) as avg_confidence
                FROM classifications c
                JOIN messages m ON c.message_id = m.id
                WHERE c.intent IS NOT NULL 
                  AND c.intent != 'error'
                  AND c.intent != 'unknown'
                GROUP BY c.intent
                ORDER BY count DESC
                LIMIT 10
            """
            )

            result = conn.execute(query)
            distribution = [
                {
                    "label": row.label,
                    "count": row.count,
                    "avg_confidence": float(row.avg_confidence or 0),
                }
                for row in result
            ]

            return {
                "distribution": distribution,
                "total_classified": sum(item["count"] for item in distribution),
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Distribution error: {str(e)}")


@router.post("/semantic-clustering")
async def run_semantic_clustering(background_tasks: BackgroundTasks):
    """Run improved semantic conversation clustering"""

    def run_semantic_clustering_task():
        try:
            result = asyncio.run(run_semantic_conversation_clustering())

            # Save result
            with open("/tmp/semantic_clustering_result.json", "w") as f:
                json.dump(
                    {
                        "timestamp": datetime.utcnow().isoformat(),
                        "result": result,
                        "clustering_type": "semantic_conversation",
                        "success": True,
                    },
                    f,
                    default=str,
                )

            print(f"✅ Semantic clustering completed: {len(result)} clusters created")
            return result

        except Exception as e:
            print(f"❌ Semantic clustering failed: {e}")
            error_result = {
                "success": False,
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat(),
            }

            with open("/tmp/semantic_clustering_result.json", "w") as f:
                json.dump(error_result, f)

            return error_result

    background_tasks.add_task(run_semantic_clustering_task)

    return {
        "status": "started",
        "message": "Semantic conversation clustering started in background",
        "clustering_type": "semantic_conversation",
        "timestamp": datetime.utcnow().isoformat(),
    }


@router.get("/semantic-clustering/status")
async def get_semantic_clustering_status():
    """Get status of semantic clustering operation"""
    try:
        if os.path.exists("/tmp/semantic_clustering_result.json"):
            with open("/tmp/semantic_clustering_result.json", "r") as f:
                result = json.load(f)

            if result.get("success", False):
                clusters = result.get("result", {})
                cluster_info = []

                for cluster_id, cluster_data in clusters.items():
                    if isinstance(cluster_data, dict):
                        cluster_info.append(
                            {
                                "cluster_id": int(cluster_id),
                                "name": cluster_data.get("name", f"Group {cluster_id}"),
                                "conversation_count": cluster_data.get(
                                    "conversation_count", 0
                                ),
                                "total_messages": cluster_data.get("total_messages", 0),
                                "top_tags": cluster_data.get("top_tags", []),
                                "sample_titles": cluster_data.get("sample_titles", []),
                                "last_activity": cluster_data.get("last_activity"),
                            }
                        )

                return {
                    "status": "completed",
                    "success": True,
                    "cluster_count": len(clusters),
                    "clusters": cluster_info,
                    "timestamp": result.get("timestamp"),
                    "clustering_type": "semantic_conversation",
                }
            else:
                return {
                    "status": "failed",
                    "success": False,
                    "error": result.get("error", "Unknown error"),
                    "timestamp": result.get("timestamp"),
                }
        else:
            return {
                "status": "not_found",
                "message": "No semantic clustering operation found",
                "success": False,
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Status check error: {str(e)}")


@router.post("/evaluate-clustering")
async def evaluate_current_clustering():
    """Evaluate quality of current clustering with comprehensive metrics"""
    try:
        # Try to get semantic clustering results first
        semantic_result = None
        if os.path.exists("/tmp/semantic_clustering_result.json"):
            with open("/tmp/semantic_clustering_result.json", "r") as f:
                semantic_data = json.load(f)
                if semantic_data.get("success"):
                    semantic_result = semantic_data.get("result", {})

        # Fallback to traditional clustering
        traditional_result = None
        if os.path.exists("/tmp/clustering_state.json"):
            with open("/tmp/clustering_state.json", "r") as f:
                traditional_data = json.load(f)
                traditional_result = traditional_data.get("clusters", {})

        if not semantic_result and not traditional_result:
            return {
                "status": "no_clustering_data",
                "message": "No clustering data available for evaluation",
            }

        # Initialize evaluator
        evaluator = ClusterQualityEvaluator()

        # Load conversation data for evaluation
        clustering_system = SemanticConversationClustering()
        await clustering_system.load_conversation_data()

        evaluation_results = {}

        # Evaluate semantic clustering if available
        if semantic_result and clustering_system.conversations_df is not None:
            print("📊 Evaluating semantic clustering...")
            embeddings = clustering_system.create_conversation_embeddings()
            semantic_metrics = evaluator.evaluate_cluster_quality(
                semantic_result, embeddings, clustering_system.conversations_df
            )
            evaluation_results["semantic"] = semantic_metrics

        # If we have both methods, compare them
        if (
            semantic_result
            and traditional_result
            and clustering_system.conversations_df is not None
        ):
            # Convert traditional clustering to conversation format for comparison
            traditional_conv_clusters = await _convert_tag_clusters_to_conversations(
                traditional_result
            )

            if traditional_conv_clusters:
                embeddings = clustering_system.create_conversation_embeddings()
                traditional_metrics = evaluator.evaluate_cluster_quality(
                    traditional_conv_clusters,
                    embeddings,
                    clustering_system.conversations_df,
                )
                evaluation_results["traditional"] = traditional_metrics

                # Run comparison
                comparison = evaluator.compare_clustering_methods(
                    {
                        "semantic_conversation": (
                            semantic_result,
                            embeddings,
                            clustering_system.conversations_df,
                        ),
                        "traditional_tags": (
                            traditional_conv_clusters,
                            embeddings,
                            clustering_system.conversations_df,
                        ),
                    }
                )
                evaluation_results["comparison"] = comparison

        return {
            "status": "completed",
            "evaluation_results": evaluation_results,
            "timestamp": datetime.utcnow().isoformat(),
            "recommendation": (
                evaluation_results.get("comparison", {}).get("recommended_method")
                if "comparison" in evaluation_results
                else ("semantic" if "semantic" in evaluation_results else "traditional")
            ),
        }

    except Exception as e:
        print(f"❌ Clustering evaluation failed: {e}")
        import traceback

        traceback.print_exc()

        raise HTTPException(status_code=500, detail=f"Evaluation error: {str(e)}")


async def _convert_tag_clusters_to_conversations(tag_clusters: Dict) -> Dict[int, Dict]:
    """Convert traditional tag-based clusters to conversation format for comparison"""
    try:
        # This is a simplified conversion for comparison purposes
        # In reality, we'd need to map tags back to conversations
        converted_clusters = {}

        for cluster_id, tags in tag_clusters.items():
            if isinstance(tags, list) and tags:
                converted_clusters[int(cluster_id)] = {
                    "conversation_ids": [],  # Would need actual mapping
                    "name": f"Tag Group: {', '.join(tags[:2])}",
                    "conversation_count": len(tags) // 3,  # Rough estimate
                    "total_messages": len(tags) * 2,  # Rough estimate
                    "top_tags": tags[:3],
                    "all_tags": tags,
                    "sample_titles": [],
                    "cluster_type": "traditional_tags",
                }

        return converted_clusters
    except Exception as e:
        print(f"⚠️ Tag cluster conversion failed: {e}")
        return {}


@router.get("/search/semantic")
async def semantic_search_conversations(
    query: str = Query(..., description="Search query"),
    limit: int = Query(10, ge=1, le=30, description="Maximum results"),
):
    """Search conversations using semantic similarity"""
    try:
        clustering_system = SemanticConversationClustering()
        results = await clustering_system.semantic_search_conversations(query, limit)

        return {
            "query": query,
            "results": results,
            "result_count": len(results),
            "search_type": "semantic_conversation",
            "timestamp": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        print(f"❌ Semantic search failed: {e}")
        return {
            "query": query,
            "results": [],
            "result_count": 0,
            "search_type": "semantic_conversation_error",
            "error": str(e),
            "timestamp": datetime.utcnow().isoformat(),
        }
