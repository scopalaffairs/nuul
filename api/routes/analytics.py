import asyncio
import json
import os
from datetime import datetime

from apps.dynamic_clustering import DynamicClusteringSystem, auto_cluster_update
from apps.main_analyzer import MainKnowledgeAnalyzer
from apps.quick_analyzer_qdrant import QuickAnalyzerWithQdrant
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
    """Trigger vollständige Knowledge Graph Analyse"""

    def run_analysis():
        import asyncio

        async def analyze():
            analyzer = MainKnowledgeAnalyzer()
            return await analyzer.run_full_analysis()

        return asyncio.run(analyze())

    # Als Background Task ausführen
    background_tasks.add_task(run_analysis)

    return {
        "status": "started",
        "message": "Knowledge graph analysis started in background",
    }


@router.get("/search", response_model=SearchResponse)
async def semantic_search(
    query: str = Query(..., description="Search query"),
    limit: int = Query(10, ge=1, le=50, description="Maximum number of results"),
    search_type: str = Query(
        "auto", regex="^(auto|quick|dynamic)$", description="Search method"
    ),
):
    """Semantic search through knowledge base"""
    try:
        if search_type == "dynamic":
            # Use dynamic clustering search
            system = DynamicClusteringSystem()

            # Load current clustering state
            if os.path.exists("/tmp/clustering_state.json"):
                with open("/tmp/clustering_state.json", "r") as f:
                    state = json.load(f)
                    system.current_clusters = {
                        int(k): v for k, v in state["clusters"].items()
                    }
                    system.last_update = datetime.fromisoformat(state["last_update"])

            results = await system.smart_search_with_clusters(query, limit)
            search_method = "dynamic"

        elif search_type == "quick":
            # Use MainKnowledgeAnalyzer with quick mode
            analyzer = MainKnowledgeAnalyzer(use_premium=False)
            results = await analyzer.semantic_search(query, limit)
            search_method = "quick"

        else:  # auto
            # Use MainKnowledgeAnalyzer with auto-detection
            analyzer = MainKnowledgeAnalyzer(use_premium=True)
            results = await analyzer.semantic_search(query, limit)
            search_method = "auto"

        # Convert results to response format
        search_results = []

        # Handle different result formats
        if isinstance(results, list):
            for i, result in enumerate(results):
                if isinstance(result, dict):
                    search_results.append(
                        SearchResult(
                            rank=result.get("rank", i + 1),
                            score=result.get("score", result.get("similarity", 0.0)),
                            type=result.get("type", "message"),
                            content=result.get("content", ""),
                            tags=result.get("tags", []),
                            clusters=result.get("clusters", []),
                        )
                    )
                else:
                    # Handle simple result format
                    search_results.append(
                        SearchResult(
                            rank=i + 1,
                            score=0.0,
                            type="message",
                            content=str(result)[:200],
                            tags=[],
                            clusters=[],
                        )
                    )

        return SearchResponse(
            query=query,
            results=search_results,
            result_count=len(search_results),
            search_type=search_method,
            timestamp=datetime.utcnow(),
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search error: {str(e)}")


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
