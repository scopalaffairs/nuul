"""
Analytics Statistics API Routes

Provides comprehensive system statistics:
- Message and conversation counts
- Tag statistics
- Classification distribution
- Recent activity metrics

NOTE (refactor/phase-1 pilot): this module is the first migrated to the async
engine. Endpoints use `Depends(get_async_db)` + `await db.execute(...)` instead
of the synchronous `engine.connect()`, so they no longer block the event loop.
SQL and response shapes are unchanged.

Bug fixes (were pre-existing 500s, unrelated to the async migration):
- GET /overview: `tagged_messages` now LEFT JOINs classification_tags to
  classifications for `message_id` (classification_tags has no such column).
- GET /confidence-distribution: the confidence bucket is computed in a subquery
  so GROUP BY / ORDER BY can reference it as a real column (Postgres rejects an
  output alias used inside an expression).
"""

from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Query, Depends
from pydantic import BaseModel
from sqlalchemy import text, func
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.db_async import get_async_db

router = APIRouter(prefix="/api/analytics/stats")


# ============================================================================
# Pydantic Models
# ============================================================================

class OverviewStats(BaseModel):
    """Comprehensive system statistics"""
    # Message stats
    total_messages: int
    recent_messages_7d: int
    user_messages: int
    assistant_messages: int

    # Conversation stats
    total_conversations: int
    bulk_imported: int
    active_conversations_7d: int

    # Tag stats
    unique_tags: int
    total_tags: int
    average_tags_per_message: float
    most_common_tag: Optional[str] = None

    # Classification stats
    total_classifications: int
    classified_percentage: float
    average_confidence: float

    # Timestamp
    generated_at: str


class IntentDistribution(BaseModel):
    """Intent classification distribution"""
    intent: str
    count: int
    percentage: float


# ============================================================================
# Statistics Endpoints
# ============================================================================

@router.get("/overview", response_model=OverviewStats)
async def get_overview_statistics(db: AsyncSession = Depends(get_async_db)):
    """
    Get comprehensive system statistics.

    Returns:
    - Message counts (total, recent, by role)
    - Conversation counts (total, imported, active)
    - Tag statistics (unique, total, averages)
    - Classification metrics
    """
    # Message statistics
    message_stats = (await db.execute(
        text("""
            SELECT
                COUNT(*) as total_messages,
                COUNT(*) FILTER (WHERE role = 'user') as user_messages,
                COUNT(*) FILTER (WHERE role = 'assistant') as assistant_messages,
                COUNT(*) FILTER (WHERE created_at >= NOW() - INTERVAL '7 days') as recent_7d
            FROM messages
        """)
    )).fetchone()

    # Conversation statistics
    conversation_stats = (await db.execute(
        text("""
            SELECT
                COUNT(*) as total_conversations,
                COUNT(*) FILTER (WHERE session_id LIKE 'import_%') as bulk_imported,
                COUNT(*) FILTER (WHERE updated_at >= NOW() - INTERVAL '7 days') as active_7d
            FROM conversations
        """)
    )).fetchone()

    # Tag statistics
    tag_stats = (await db.execute(
        text("""
            SELECT
                COUNT(DISTINCT ct.tag) as unique_tags,
                COUNT(*) as total_tags,
                COUNT(DISTINCT c.message_id) as tagged_messages
            FROM classification_tags ct
            LEFT JOIN classifications c ON c.id = ct.classification_id
        """)
    )).fetchone()

    # Most common tag
    most_common_tag = (await db.execute(
        text("""
            SELECT tag
            FROM classification_tags
            GROUP BY tag
            ORDER BY COUNT(*) DESC
            LIMIT 1
        """)
    )).fetchone()

    # Classification statistics
    classification_stats = (await db.execute(
        text("""
            SELECT
                COUNT(*) as total_classifications,
                AVG(confidence) as avg_confidence
            FROM classifications
        """)
    )).fetchone()

    # Calculate metrics
    total_messages = message_stats.total_messages or 0
    classified_count = classification_stats.total_classifications or 0
    classified_percentage = (classified_count / total_messages * 100) if total_messages > 0 else 0

    tagged_messages = tag_stats.tagged_messages or 1  # Avoid division by zero
    average_tags_per_message = (tag_stats.total_tags or 0) / tagged_messages

    return OverviewStats(
        # Messages
        total_messages=total_messages,
        recent_messages_7d=message_stats.recent_7d or 0,
        user_messages=message_stats.user_messages or 0,
        assistant_messages=message_stats.assistant_messages or 0,

        # Conversations
        total_conversations=conversation_stats.total_conversations or 0,
        bulk_imported=conversation_stats.bulk_imported or 0,
        active_conversations_7d=conversation_stats.active_7d or 0,

        # Tags
        unique_tags=tag_stats.unique_tags or 0,
        total_tags=tag_stats.total_tags or 0,
        average_tags_per_message=round(average_tags_per_message, 2),
        most_common_tag=most_common_tag.tag if most_common_tag else None,

        # Classifications
        total_classifications=classified_count,
        classified_percentage=round(classified_percentage, 2),
        average_confidence=round(classification_stats.avg_confidence or 0, 2),

        # Metadata
        generated_at=datetime.utcnow().isoformat()
    )


@router.get("/intent-distribution")
async def get_intent_distribution(
    limit: int = Query(10, ge=1, le=50, description="Maximum intents to return"),
    db: AsyncSession = Depends(get_async_db),
):
    """
    Get classification intent distribution.

    Returns the most common classification intents with counts and percentages.
    """
    # Get total for percentage calculation
    total = (await db.execute(
        text("SELECT COUNT(*) FROM classifications")
    )).scalar() or 1

    # Get intent distribution
    result = await db.execute(
        text("""
            SELECT
                intent,
                COUNT(*) as count,
                ROUND(COUNT(*) * 100.0 / :total, 2) as percentage
            FROM classifications
            WHERE intent IS NOT NULL
            GROUP BY intent
            ORDER BY count DESC
            LIMIT :limit
        """),
        {"total": total, "limit": limit}
    )

    distribution = []
    for row in result:
        distribution.append({
            "intent": row.intent,
            "count": row.count,
            "percentage": row.percentage
        })

    return {
        "intents": distribution,
        "total_classifications": total,
        "generated_at": datetime.utcnow().isoformat()
    }


@router.get("/confidence-distribution")
async def get_confidence_distribution(db: AsyncSession = Depends(get_async_db)):
    """
    Get classification confidence score distribution.

    Returns confidence levels grouped into ranges:
    - High: 80-100%
    - Medium: 50-79%
    - Low: 0-49%
    """
    result = await db.execute(
        text("""
            SELECT
                confidence_level,
                COUNT(*) as count,
                ROUND(AVG(confidence), 2) as avg_confidence
            FROM (
                SELECT
                    CASE
                        WHEN confidence >= 80 THEN 'high'
                        WHEN confidence >= 50 THEN 'medium'
                        ELSE 'low'
                    END as confidence_level,
                    confidence
                FROM classifications
                WHERE confidence IS NOT NULL
            ) sub
            GROUP BY confidence_level
            ORDER BY
                CASE confidence_level
                    WHEN 'high' THEN 1
                    WHEN 'medium' THEN 2
                    ELSE 3
                END
        """)
    )

    distribution = []
    total = 0
    for row in result:
        count = row.count
        total += count
        distribution.append({
            "level": row.confidence_level,
            "count": count,
            "average_confidence": row.avg_confidence
        })

    # Add percentages
    for item in distribution:
        item["percentage"] = round(item["count"] / total * 100, 2) if total > 0 else 0

    return {
        "distribution": distribution,
        "total_classifications": total,
        "generated_at": datetime.utcnow().isoformat()
    }


@router.get("/activity-timeline")
async def get_activity_timeline(
    days: int = Query(30, ge=1, le=365, description="Number of days to include"),
    db: AsyncSession = Depends(get_async_db),
):
    """
    Get message activity timeline.

    Returns daily message counts for the specified time period.
    """
    result = await db.execute(
        text("""
            SELECT
                DATE(created_at) as date,
                COUNT(*) as message_count,
                COUNT(*) FILTER (WHERE role = 'user') as user_messages,
                COUNT(*) FILTER (WHERE role = 'assistant') as assistant_messages
            FROM messages
            WHERE created_at >= NOW() - (:days * INTERVAL '1 day')
            GROUP BY DATE(created_at)
            ORDER BY date DESC
            LIMIT :days
        """),
        {"days": days}
    )

    timeline = []
    for row in result:
        timeline.append({
            "date": row.date.isoformat(),
            "total": row.message_count,
            "user": row.user_messages,
            "assistant": row.assistant_messages
        })

    return {
        "timeline": timeline,
        "days": days,
        "generated_at": datetime.utcnow().isoformat()
    }
