"""
Qdrant Export API Endpoints

Manual trigger endpoints for pgvector → Qdrant exports.
No automatic mirroring, admin-controlled curation only.
"""

import os
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime, timedelta

from models import get_db
from infrastructure.external_apis.qdrant_client import QdrantClientWrapper
from infrastructure.export_services.qdrant_export_service import (
    QdrantExportService,
    ExportStats,
    export_latest_high_signal_messages,
    refresh_all_curated_exports
)


@lru_cache(maxsize=1)
def _qdrant() -> QdrantClientWrapper:
    """One shared client; the wrapper connects lazily."""
    return QdrantClientWrapper(url=os.getenv("QDRANT_URL", "http://qdrant:6333"))


router = APIRouter(prefix="/qdrant-export", tags=["qdrant-export"])


class ExportRequest(BaseModel):
    """Request to trigger a manual export."""
    export_type: Literal["messages", "reflections", "full_refresh"]
    limit: Optional[int] = Field(None, ge=1, le=10000, description="Max items to export")
    days: Optional[int] = Field(None, ge=1, le=365, description="Export items from last N days")
    background: bool = Field(False, description="Run export in background")


class ExportResponse(BaseModel):
    """Response from export operation."""
    status: str
    message: str
    stats: Optional[dict] = None
    job_id: Optional[str] = None


@router.post("/trigger", response_model=ExportResponse)
async def trigger_export(
    request: ExportRequest,
    background_tasks: BackgroundTasks,
    db = Depends(get_db)
):
    """
    Manually trigger a curated export from pgvector to Qdrant.

    Architecture:
        pgvector (Source of Truth) → Qdrant (Curated Semantic Space)

    Export Types:
        - messages: High-signal user messages
        - reflections: Assistant reflections with insights
        - full_refresh: All curated collections

    No automatic mirroring - manual/scheduled exports only.
    """
    qdrant = _qdrant()
    service = QdrantExportService(qdrant, db)

    if request.background:
        # Run in background
        job_id = f"export_{request.export_type}_{datetime.now().timestamp()}"

        if request.export_type == "messages":
            background_tasks.add_task(
                _export_messages_task,
                qdrant, db, request.days, request.limit
            )
        elif request.export_type == "reflections":
            background_tasks.add_task(
                _export_reflections_task,
                qdrant, db, request.limit or 500
            )
        elif request.export_type == "full_refresh":
            background_tasks.add_task(
                _full_refresh_task,
                qdrant, db
            )

        return ExportResponse(
            status="queued",
            message=f"Export {request.export_type} queued in background",
            job_id=job_id
        )

    # Run synchronously
    try:
        if request.export_type == "messages":
            if request.days:
                since = datetime.now() - timedelta(days=request.days)
                stats = await service.export_high_signal_messages(
                    limit=request.limit,
                    since=since
                )
            else:
                stats = await service.export_high_signal_messages(
                    limit=request.limit or 1000
                )

            return ExportResponse(
                status="completed",
                message=f"Exported {stats.exported_count} high-signal messages",
                stats={
                    "exported": stats.exported_count,
                    "skipped": stats.skipped_count,
                    "errors": stats.error_count,
                    "duration_seconds": stats.duration_seconds
                }
            )

        elif request.export_type == "reflections":
            stats = await service.export_assistant_reflections(
                limit=request.limit or 500
            )

            return ExportResponse(
                status="completed",
                message=f"Exported {stats.exported_count} assistant reflections",
                stats={
                    "exported": stats.exported_count,
                    "skipped": stats.skipped_count,
                    "errors": stats.error_count,
                    "duration_seconds": stats.duration_seconds
                }
            )

        elif request.export_type == "full_refresh":
            results = await refresh_all_curated_exports(qdrant, db)

            total_exported = sum(s.exported_count for s in results.values())
            total_errors = sum(s.error_count for s in results.values())

            return ExportResponse(
                status="completed",
                message=f"Full refresh completed: {total_exported} items exported",
                stats={
                    "total_exported": total_exported,
                    "total_errors": total_errors,
                    "collections": {k: v.exported_count for k, v in results.items()}
                }
            )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}")


@router.get("/status")
async def get_export_status(db = Depends(get_db)):
    """
    Get current status of all Qdrant collections.

    Returns:
        - Collection stats (points count, status)
        - Architecture info
        - Health status
    """
    qdrant = _qdrant()
    service = QdrantExportService(qdrant, db)

    try:
        status = await service.get_export_status()
        return status
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Status check failed: {str(e)}")


@router.get("/collections/{collection_name}")
async def get_collection_info(collection_name: str):
    """
    Get detailed information about a specific Qdrant collection.

    Collections:
        - agentic_dynamic_knowledge: High-signal messages, UI search
        - production_knowledge_clusters: Cluster centers, topic exploration
        - knowledge_graph: Cross-domain concepts (future)
        - conversation_memory: Assistant reflections, context
    """
    qdrant = _qdrant()

    try:
        info = await qdrant.get_collection_info(collection_name)

        if not info:
            raise HTTPException(
                status_code=404,
                detail=f"Collection {collection_name} not found"
            )

        return {
            "collection": collection_name,
            "info": info,
            "purpose": _get_collection_purpose(collection_name)
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get collection info: {str(e)}")


def _get_collection_purpose(collection_name: str) -> dict:
    """Get semantic purpose description for collection."""
    purposes = {
        "agentic_dynamic_knowledge": {
            "role": "General UI Search & Exploration",
            "content": "High-signal user messages with classifications",
            "use_cases": ["Semantic search", "Content discovery", "UI queries"],
            "source": "Curated from pgvector (>50 chars, with tags, quality filter)"
        },
        "production_knowledge_clusters": {
            "role": "Topic & Cluster Exploration",
            "content": "Cluster centers with representative messages",
            "use_cases": ["Topic navigation", "Cluster browsing", "Theme discovery"],
            "source": "Clustering analysis results"
        },
        "knowledge_graph": {
            "role": "Cross-Domain Concept Network",
            "content": "Graph nodes with relationships",
            "use_cases": ["Concept exploration", "Relationship discovery", "Domain bridging"],
            "source": "Graph analysis (future implementation)"
        },
        "conversation_memory": {
            "role": "Assistant Insights & Reflections",
            "content": "Valuable assistant responses with insights",
            "use_cases": ["Conversation context", "Pattern discovery", "Learning insights"],
            "source": "Curated assistant messages (reflection filter)"
        }
    }

    return purposes.get(collection_name, {
        "role": "Unknown",
        "content": "No description available",
        "use_cases": [],
        "source": "Unknown"
    })


# Background task implementations

async def _export_messages_task(qdrant, db, days, limit):
    """Background task for message export."""
    service = QdrantExportService(qdrant, db)

    since = datetime.now() - timedelta(days=days) if days else None
    await service.export_high_signal_messages(
        limit=limit or 1000,
        since=since
    )


async def _export_reflections_task(qdrant, db, limit):
    """Background task for reflections export."""
    service = QdrantExportService(qdrant, db)
    await service.export_assistant_reflections(limit=limit)


async def _full_refresh_task(qdrant, db):
    """Background task for full refresh."""
    await refresh_all_curated_exports(qdrant, db)
