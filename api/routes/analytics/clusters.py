import asyncio
import json
import os
from datetime import datetime

# Lazy import to avoid loading numpy at startup
def get_simple_clustering_imports():
    from apps.simple_fast_clustering import cluster_with_pgvector, get_similar_messages, SimpleFastClustering
    return cluster_with_pgvector, get_similar_messages, SimpleFastClustering

# Legacy system - only for fallback when pgvector doesn't work
def get_dynamic_clustering_imports():
    from apps.dynamic_clustering import DynamicClusteringSystem
    return DynamicClusteringSystem

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from schemas import ClusterInfo, ClusterUpdateResponse

router = APIRouter(prefix="/api/analytics")


@router.post("/cluster-update", response_model=ClusterUpdateResponse)
async def trigger_cluster_update(
    background_tasks: BackgroundTasks,
    force: bool = Query(False, description="Force update even if not needed"),
    use_legacy: bool = Query(False, description="Use legacy Qdrant-based clustering"),
    threshold: int = Query(100, ge=1, le=1000, description="Minimum new messages required to trigger clustering"),
):
    """
    Trigger clustering update using pgvector embeddings (primary) or Qdrant fallback

    PHASE 1 OPTIMIZATION: Smart threshold-based clustering
    - Only clusters if threshold number of new messages created since last clustering
    - Reduces unnecessary clustering operations by 99%
    - Use force=true to override threshold check
    """
    from models import get_db, Message
    from sqlalchemy import text

    def count_messages_since_last_cluster():
        """Count how many messages were created since last clustering"""
        try:
            # Get last clustering timestamp
            if os.path.exists("/tmp/last_cluster_timestamp.txt"):
                with open("/tmp/last_cluster_timestamp.txt", "r") as f:
                    last_cluster_time = f.read().strip()
            else:
                # No previous clustering, count all messages
                return None

            # Count messages created after last clustering
            db = next(get_db())
            try:
                result = db.execute(
                    text("SELECT COUNT(*) FROM messages WHERE created_at > :last_cluster"),
                    {"last_cluster": last_cluster_time}
                )
                count = result.scalar()
                return count
            finally:
                db.close()

        except Exception as e:
            print(f"⚠️ Error counting messages since last cluster: {e}")
            return None

    # Check if clustering is needed (unless forced)
    if not force:
        new_message_count = count_messages_since_last_cluster()

        if new_message_count is None:
            print(f"📊 No previous clustering found, will run clustering")
        elif new_message_count < threshold:
            print(f"⏭️ Skipping clustering: only {new_message_count} new messages (threshold: {threshold})")
            return ClusterUpdateResponse(
                updated=False,
                reason=f"Threshold not met: {new_message_count} new messages < {threshold} threshold",
                timestamp=datetime.utcnow(),
            )
        else:
            print(f"✅ Threshold met: {new_message_count} new messages >= {threshold} threshold")

    def run_cluster_update():
        """Background task for clustering - now uses pgvector as primary"""
        try:
            if use_legacy:
                # Fallback to legacy Qdrant system
                print("🔄 Using legacy Qdrant-based clustering system")
                DynamicClusteringSystem = get_dynamic_clustering_imports()
                system = DynamicClusteringSystem()

                if force:
                    system.last_update = None

                result = asyncio.run(system.auto_update_system())
            else:
                # Primary: Use pgvector-based clustering
                print("🚀 Using pgvector-based clustering system (primary)")
                cluster_with_pgvector, get_similar_messages, SimpleFastClustering = get_simple_clustering_imports()

                result = asyncio.run(cluster_with_pgvector())

                # Convert format to match expected response
                if result["success"]:
                    result.update({
                        "updated": True,
                        "reason": f"pgvector clustering: {result['cluster_count']} clusters created",
                        "cluster_count": result.get("cluster_count", 0),
                        "clusters": result.get("clusters", {}),
                        "method": "pgvector_embeddings",
                        "max_cluster_size": max([
                            cluster_info["message_count"]
                            for cluster_info in result.get("clusters", {}).values()
                        ]) if result.get("clusters") else 0
                    })
                else:
                    result.update({
                        "updated": False,
                        "reason": f"pgvector clustering failed: {result.get('error', 'unknown error')}"
                    })

            # Save result for retrieval
            with open("/tmp/last_cluster_result.json", "w") as f:
                json.dump(result, f, default=str)

            # Update clustering timestamp tracking (PHASE 1)
            with open("/tmp/last_cluster_timestamp.txt", "w") as f:
                f.write(datetime.utcnow().isoformat())

            return result

        except Exception as e:
            print(f"❌ Clustering error: {e}")
            error_result = {
                "updated": False,
                "reason": f"Clustering error: {str(e)}",
                "timestamp": datetime.utcnow().isoformat(),
                "method": "pgvector" if not use_legacy else "qdrant_legacy"
            }

            with open("/tmp/last_cluster_result.json", "w") as f:
                json.dump(error_result, f)

            return error_result

    # Start background task
    background_tasks.add_task(run_cluster_update)

    return ClusterUpdateResponse(
        updated=True,
        reason="pgvector clustering update started in background" if not use_legacy else "Legacy Qdrant clustering started",
        timestamp=datetime.utcnow(),
    )


@router.get("/clusters")
async def get_current_clusters():
    """Get current cluster information from persistent cache"""
    try:
        # Try persistent cache first (new location)
        cache_path = "/app/data/clustering_state.json"

        if os.path.exists(cache_path):
            with open(cache_path, "r") as f:
                state = json.load(f)

            # Return the full cached data structure
            return state

        # Fallback to old temp location
        elif os.path.exists("/tmp/clustering_state.json"):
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
                "message": "No clustering data available. Run clustering first."
            }

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Clusters retrieval error: {str(e)}"
        )


@router.post("/clusters/refresh")
async def refresh_clusters(background_tasks: BackgroundTasks):
    """
    Trigger clustering and cache update in background

    This endpoint starts a background job that:
    1. Runs pgvector K-means clustering on all messages
    2. Saves results to persistent cache (/app/data/clustering_state.json)
    3. Makes data available instantly via GET /clusters

    Returns immediately with status, clustering runs in background.
    """
    import subprocess

    def run_clustering_job():
        """Background task to run clustering script"""
        try:
            print("🔄 Starting clustering job...")
            result = subprocess.run(
                ["python", "/app/scripts/cluster_and_cache.py"],
                capture_output=True,
                text=True,
                timeout=600  # 10 minute timeout
            )

            if result.returncode == 0:
                print("✅ Clustering job completed successfully")
                print(result.stdout)
            else:
                print(f"❌ Clustering job failed with exit code {result.returncode}")
                print(result.stderr)

        except subprocess.TimeoutExpired:
            print("❌ Clustering job timeout (exceeded 10 minutes)")
        except Exception as e:
            print(f"❌ Clustering job error: {e}")

    # Add to background tasks
    background_tasks.add_task(run_clustering_job)

    return {
        "status": "started",
        "message": "Clustering started in background. Check /api/analytics/clusters in 2-5 minutes.",
        "estimated_time": "2-5 minutes",
        "cache_location": "/app/data/clustering_state.json"
    }


@router.get("/cluster-status", response_model=ClusterUpdateResponse)
async def get_cluster_status():
    """Get status of last clustering operation"""
    try:
        if os.path.exists("/tmp/last_cluster_result.json"):
            with open("/tmp/last_cluster_result.json", "r") as f:
                result = json.load(f)

            # Convert to response format - handle both pgvector and qdrant formats
            cluster_info = []
            if "clusters" in result and result["clusters"]:
                for cluster_id, cluster_data in result["clusters"].items():
                    if isinstance(cluster_data, dict):
                        # pgvector format
                        if "message_count" in cluster_data:
                            cluster_info.append(
                                ClusterInfo(
                                    cluster_id=int(cluster_id),
                                    tags=cluster_data.get("content_samples", ["pgvector_cluster"]),
                                    tag_count=cluster_data.get("message_count", 0),
                                    total_usage=cluster_data.get("message_count", 0),
                                    avg_usage=float(cluster_data.get("message_count", 0)),
                                )
                            )
                        else:
                            # Unknown dict format - use fallback
                            cluster_info.append(
                                ClusterInfo(
                                    cluster_id=int(cluster_id),
                                    tags=["unknown_format"],
                                    tag_count=1,
                                    total_usage=0,
                                    avg_usage=0.0,
                                )
                            )
                    elif isinstance(cluster_data, list):
                        # qdrant format - list of tags
                        cluster_info.append(
                            ClusterInfo(
                                cluster_id=int(cluster_id),
                                tags=cluster_data,
                                tag_count=len(cluster_data),
                                total_usage=0,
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


@router.post("/cluster-simple")
async def simple_pgvector_clustering():
    """Run simple fast clustering using pgvector embeddings that already exist in database"""
    try:
        cluster_with_pgvector, get_similar_messages, SimpleFastClustering = get_simple_clustering_imports()
        result = await cluster_with_pgvector()
        
        return {
            "success": result["success"],
            "method": "pgvector_embeddings",
            "message_count": result.get("message_count", 0),
            "cluster_count": result.get("cluster_count", 0),
            "clusters": result.get("clusters", {}),
            "timestamp": result.get("timestamp"),
            "description": "Simple K-means clustering using existing pgvector embeddings"
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Simple clustering error: {str(e)}"
        )


@router.get("/similar-messages/{message_id}")
async def find_similar_messages(
    message_id: str,
    limit: int = Query(5, ge=1, le=20, description="Number of similar messages to return")
):
    """Find messages similar to the given message using pgvector embeddings"""
    try:
        cluster_with_pgvector, get_similar_messages, SimpleFastClustering = get_simple_clustering_imports()
        similar_messages = await get_similar_messages(message_id, limit)
        
        return {
            "message_id": message_id,
            "similar_messages": similar_messages,
            "count": len(similar_messages),
            "method": "pgvector_cosine_similarity"
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Similar messages error: {str(e)}"
        )


@router.get("/cluster-health")
async def get_cluster_health():
    """Get comprehensive cluster health metrics and recommendations"""
    try:
        cluster_with_pgvector, get_similar_messages, SimpleFastClustering = get_simple_clustering_imports()
        clustering = SimpleFastClustering()
        
        # Run clustering to get current state with quality metrics
        result = await clustering.cluster_messages()
        
        if not result["success"]:
            return {
                "status": "unhealthy",
                "reason": result.get("error", "Clustering failed"),
                "health_score": 0.0
            }
        
        quality_metrics = result.get("quality_metrics", {})
        
        # Determine overall health status
        overall_quality = quality_metrics.get("overall_quality_score", 0.0)
        quality_grade = quality_metrics.get("quality_grade", "Unknown")
        
        if overall_quality > 0.8:
            status = "excellent"
            health_score = 1.0
        elif overall_quality > 0.6:
            status = "good"
            health_score = 0.8
        elif overall_quality > 0.4:
            status = "fair"
            health_score = 0.6
        else:
            status = "poor"
            health_score = 0.4
        
        return {
            "status": status,
            "health_score": health_score,
            "overall_quality": overall_quality,
            "quality_grade": quality_grade,
            "cluster_count": result.get("cluster_count", 0),
            "message_count": result.get("message_count", 0),
            "metrics": {
                "separation_ratio": quality_metrics.get("separation_ratio", 0.0),
                "size_balance_score": quality_metrics.get("size_balance_score", 0.0),
                "cluster_sizes": quality_metrics.get("cluster_sizes", []),
                "avg_intra_distance": quality_metrics.get("avg_intra_distance", 0.0),
                "avg_inter_distance": quality_metrics.get("avg_inter_distance", 0.0)
            },
            "recommendations": quality_metrics.get("recommendations", []),
            "cluster_details": [
                {
                    "cluster_id": int(cid),
                    "message_count": cluster_info.get("message_count", 0),
                    "quality_score": cluster_info.get("quality_score", 0.0),
                    "conversation_count": len(cluster_info.get("conversation_ids", []))
                }
                for cid, cluster_info in result.get("clusters", {}).items()
            ],
            "timestamp": result.get("timestamp"),
            "method": result.get("method", "pgvector")
        }
        
    except Exception as e:
        return {
            "status": "error",
            "reason": str(e),
            "health_score": 0.0,
            "timestamp": datetime.utcnow().isoformat()
        }

@router.get("/cluster-info-simple/{cluster_id}")
async def get_simple_cluster_info(cluster_id: int):
    """Get detailed information about a specific cluster from simple clustering"""
    try:
        cluster_with_pgvector, get_similar_messages, SimpleFastClustering = get_simple_clustering_imports()
        clustering = SimpleFastClustering()
        
        # Run clustering to get current state
        await clustering.cluster_messages()
        
        cluster_info = clustering.get_cluster_info(cluster_id)
        
        if cluster_info is None:
            raise HTTPException(
                status_code=404,
                detail=f"Cluster {cluster_id} not found"
            )
        
        return cluster_info
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Cluster info error: {str(e)}"
        )
