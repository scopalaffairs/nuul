import asyncio
import json
import os
from datetime import datetime

from apps.dynamic_clustering import DynamicClusteringSystem
# Lazy import to avoid loading numpy at startup
def get_simple_clustering_imports():
    from apps.simple_fast_clustering import cluster_with_pgvector, get_similar_messages, SimpleFastClustering
    return cluster_with_pgvector, get_similar_messages, SimpleFastClustering
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from schemas import ClusterInfo, ClusterUpdateResponse

router = APIRouter(prefix="/api/analytics")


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
