import json
import os

from fastapi import APIRouter, BackgroundTasks, HTTPException

router = APIRouter(prefix="/api/analytics")

# shortcut: per-process flag, enough for the single uvicorn worker; use a lock file if workers > 1.
_refresh_running = False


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

    global _refresh_running
    if _refresh_running:
        return {"status": "already_running", "message": "Clustering is already running."}
    _refresh_running = True

    def run_clustering_job():
        """Background task to run clustering script"""
        global _refresh_running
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
        finally:
            _refresh_running = False

    # Add to background tasks
    background_tasks.add_task(run_clustering_job)

    return {
        "status": "started",
        "message": "Clustering started in background. Check /api/analytics/clusters in 2-5 minutes.",
        "estimated_time": "2-5 minutes",
        "cache_location": "/app/data/clustering_state.json"
    }
