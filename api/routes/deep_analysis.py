"""
Deep Analysis API - Manual Trigger & Status

Allows manual triggering of Layer 2 deep analysis and checking status.
"""
import logging
from datetime import datetime
from typing import Optional
from uuid import UUID

from config import OPENAI_MODEL
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.browser_sources import is_browser_history
from apps.deep_connection_analyzer import (
    DeepConnectionAnalyzer,
    mark_deep_analyzed_if_unchanged,
    revisions_before_analysis,
)
from apps.interpretations import changed_revisions
from apps.message_intelligence import MessageIntelligenceService
from models import Message, get_db

router = APIRouter(prefix="/api/deep-analysis")
logger = logging.getLogger(__name__)


class DeepAnalysisResponse(BaseModel):
    """Response model for deep analysis"""
    status: str
    message: str
    message_id: Optional[str] = None
    connections_found: Optional[int] = None
    edges_updated: Optional[int] = None


@router.post("/analyze/{message_id}", response_model=DeepAnalysisResponse)
async def trigger_deep_analysis(
    message_id: UUID,
    background_tasks: BackgroundTasks,
    top_k: int = Query(15, ge=5, le=50, description="Number of candidates to analyze"),
    db: Session = Depends(get_db)
):
    """
    Manually trigger Layer 2 deep analysis for a specific message

    This analyzes top-K candidates and discovers deep connections like:
    - dream → project
    - trauma → healing
    - chaos → clarity
    - confusion → understanding

    Args:
        message_id: Message to analyze
        top_k: Number of top candidates to deep-analyze
        db: Database session

    Returns:
        Status of analysis trigger
    """
    # Verify message exists
    message = db.query(Message).filter(Message.id == message_id).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    if is_browser_history(message.meta):
        raise HTTPException(
            status_code=409,
            detail="Browser-History bleibt eine Quelle und wird nicht persönlich interpretiert. Eigene Gedanken können als eigenständige Notiz analysiert werden.",
        )

    # Check if message has KB edges (Layer 1 must be done first)
    edges_query = text("""
        SELECT COUNT(*) as edge_count
        FROM kb_edge
        WHERE source_id = :message_id
            AND origin <> 'suggested'
    """)
    edge_count = db.execute(edges_query, {"message_id": str(message_id)}).fetchone()[0]

    if edge_count == 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "Message has no KB edges. Run Layer 1 analysis first: "
                "POST /api/kb/build-edges"
            )
        )

    # Trigger deep analysis in background
    async def run_deep_analysis():
        intelligence_service = MessageIntelligenceService()
        deep_analyzer = DeepConnectionAnalyzer(
            openai_client=intelligence_service.openai_client,
            model=OPENAI_MODEL,
            min_cosine_threshold=0.2,
            min_confidence_threshold=0.6
        )

        db_session = next(get_db())
        try:
            revisions = revisions_before_analysis(db_session, message_id)
            # Perform deep analysis
            deep_connections = await deep_analyzer.analyze_message_batch(
                message_id=message_id,
                top_k=top_k,
                db=db_session
            )

            if deep_connections:
                # Update KB edges
                updated_count = await deep_analyzer.update_kb_edges_with_deep_analysis(
                    message_id=message_id,
                    deep_connections=deep_connections,
                    db=db_session,
                    revisions=revisions,
                )

                mark_deep_analyzed_if_unchanged(db_session, message_id, revisions[message_id])

                logger.info(
                    f"✅ Deep analysis completed: {len(deep_connections)} connections, "
                    f"{updated_count} edges updated"
                )
            else:
                logger.info("No deep connections found")

        except Exception as e:
            logger.error(f"Deep analysis failed: {e}")
        finally:
            db_session.close()

    background_tasks.add_task(run_deep_analysis)

    return DeepAnalysisResponse(
        status="triggered",
        message=f"Deep analysis started for message {message_id} (analyzing top-{top_k} candidates)",
        message_id=str(message_id)
    )


@router.get("/status/{message_id}")
async def get_deep_analysis_status(
    message_id: UUID,
    db: Session = Depends(get_db)
):
    """
    Check deep analysis status for a message

    Returns:
        Status information including deep connections found
    """
    message = db.query(Message).filter(Message.id == message_id).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Check if analyzed
    is_analyzed = message.deep_analyzed_at is not None

    # Count deep connections (origin 'suggested' = unconfirmed suggestion, not a connection yet)
    deep_edges_query = text("""
        SELECT
            COUNT(*) as deep_connection_count,
            ARRAY_AGG(DISTINCT connection_type) FILTER (WHERE connection_type IS NOT NULL) as connection_types
        FROM kb_edge
        WHERE source_id = :message_id
            AND origin <> 'suggested'
            AND deep_analysis_weight IS NOT NULL
            AND deep_analysis_weight > 0
    """)
    result = db.execute(deep_edges_query, {"message_id": str(message_id)}).fetchone()

    return {
        "message_id": str(message_id),
        "is_analyzed": is_analyzed,
        "eligible": not is_browser_history(message.meta),
        "analyzed_at": message.deep_analyzed_at.isoformat() if message.deep_analyzed_at else None,
        "deep_connections_count": result.deep_connection_count or 0,
        "connection_types": result.connection_types or [],
        "status": "analyzed" if is_analyzed else "not_analyzed"
    }


@router.get("/connections/{message_id}")
async def get_deep_connections(
    message_id: UUID,
    db: Session = Depends(get_db)
):
    """
    Get all deep connections for a message

    Returns detailed information about Layer 2 connections including:
    - Connection types (dynamically discovered)
    - Relationship axes (e.g., ["dream", "project"])
    - Explanations
    - Confidence scores
    """
    # Get deep connections (origin 'suggested' = unconfirmed suggestion, not a connection yet)
    query = text("""
        SELECT
            e.target_id,
            e.connection_type,
            e.relationship_axis,
            e.deep_explanation,
            e.deep_analysis_weight,
            e.weight as final_weight,
            e.semantic_weight,
            e.deep_source_revision_id,
            e.deep_target_revision_id,
            m.content as target_content,
            m.created_at as target_created_at
        FROM kb_edge e
        JOIN messages m ON m.id = e.target_id
        WHERE e.source_id = :message_id
            AND e.origin <> 'suggested'
            AND e.deep_analysis_weight IS NOT NULL
            AND e.deep_analysis_weight > 0
        ORDER BY e.deep_analysis_weight DESC
    """)

    results = db.execute(query, {"message_id": str(message_id)}).fetchall()
    changed = {str(r) for r in changed_revisions(
        db, [r for row in results for r in (row.deep_source_revision_id, row.deep_target_revision_id)]
    )}

    connections = []
    for row in results:
        stamps = [str(r) for r in (row.deep_source_revision_id, row.deep_target_revision_id) if r]
        connections.append({
            "needs_review": any(r in changed for r in stamps) if stamps else None,
            "target_id": str(row.target_id),
            "target_content_preview": row.target_content[:200] if row.target_content else "",
            "target_created_at": row.target_created_at.isoformat() if row.target_created_at else None,
            "connection_type": row.connection_type,
            "relationship_axis": row.relationship_axis,
            "explanation": row.deep_explanation,
            "deep_weight": row.deep_analysis_weight,
            "final_weight": row.final_weight,
            "base_cosine_similarity": row.semantic_weight
        })

    return {
        "message_id": str(message_id),
        "deep_connections": connections,
        "total_count": len(connections)
    }
