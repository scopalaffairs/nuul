import asyncio
import json
import os
from datetime import datetime

from apps.dynamic_clustering import DynamicClusteringSystem
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from schemas import ClusterInfo, ClusterUpdateResponse

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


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
