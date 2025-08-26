import json
import os
from datetime import datetime

from fastapi import APIRouter, HTTPException
from models import engine
from schemas import AnalyticsStatus
from sqlalchemy import text

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/status", response_model=AnalyticsStatus)
async def get_analytics_status():
    """Get current analytics system status"""
    try:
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
