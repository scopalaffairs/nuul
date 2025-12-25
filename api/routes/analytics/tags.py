"""
Tag Analytics API Routes

Provides tag-related analytics and navigation:
- All unique tags across the system
- Most frequently used tags
- Tag co-occurrence (related tags)
- Tag-based search and filtering
"""

from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import text

from models import engine

router = APIRouter(prefix="/api/analytics/tags", tags=["Tag Analytics"])


# ============================================================================
# Pydantic Models
# ============================================================================

class TagInfo(BaseModel):
    """Tag information"""
    tag: str
    count: int
    percentage: Optional[float] = None


class TagCooccurrence(BaseModel):
    """Tag co-occurrence information"""
    tag: str
    cooccurrence_count: int
    total_tag_count: int
    cooccurrence_percentage: float


class TagStatsResponse(BaseModel):
    """Tag statistics"""
    total_tags: int
    unique_tags: int
    average_tags_per_message: float
    most_common_tag: Optional[str] = None


# ============================================================================
# Tag Endpoints
# ============================================================================

@router.get("/all", response_model=List[TagInfo])
async def get_all_tags(
    limit: int = Query(200, ge=1, le=500, description="Maximum tags to return"),
    min_count: int = Query(1, ge=1, description="Minimum tag occurrence count")
):
    """
    Get all unique tags in the system.

    Returns tags sorted by frequency (most common first).
    """
    with engine.connect() as conn:
        # Get total message count for percentage calculation
        total_messages = conn.execute(
            text("SELECT COUNT(DISTINCT message_id) FROM classification_tags")
        ).scalar() or 1

        # Get all tags with counts
        result = conn.execute(
            text("""
                SELECT
                    tag,
                    COUNT(*) as count,
                    ROUND(COUNT(*) * 100.0 / :total_messages, 2) as percentage
                FROM classification_tags
                GROUP BY tag
                HAVING COUNT(*) >= :min_count
                ORDER BY count DESC, tag ASC
                LIMIT :limit
            """),
            {
                "total_messages": total_messages,
                "min_count": min_count,
                "limit": limit
            }
        )

        tags = []
        for row in result:
            tags.append(TagInfo(
                tag=row.tag,
                count=row.count,
                percentage=row.percentage
            ))

        return tags


@router.get("/frequent", response_model=List[TagInfo])
async def get_frequent_tags(
    limit: int = Query(50, ge=1, le=200, description="Number of top tags to return")
):
    """
    Get most frequently used tags.

    Returns top N most common tags.
    """
    with engine.connect() as conn:
        # Get total for percentage
        total = conn.execute(
            text("SELECT COUNT(*) FROM classification_tags")
        ).scalar() or 1

        result = conn.execute(
            text("""
                SELECT
                    tag,
                    COUNT(*) as count,
                    ROUND(COUNT(*) * 100.0 / :total, 2) as percentage
                FROM classification_tags
                GROUP BY tag
                ORDER BY count DESC
                LIMIT :limit
            """),
            {"total": total, "limit": limit}
        )

        tags = []
        for row in result:
            tags.append(TagInfo(
                tag=row.tag,
                count=row.count,
                percentage=row.percentage
            ))

        return tags


@router.get("/cooccurrence/{tag}", response_model=List[TagCooccurrence])
async def get_tag_cooccurrence(
    tag: str,
    limit: int = Query(20, ge=1, le=100, description="Maximum related tags to return"),
    min_cooccurrence: int = Query(2, ge=1, description="Minimum co-occurrence count")
):
    """
    Get tags that frequently appear together with the specified tag.

    This helps discover related topics and concepts.

    Example:
    - Tag "python" might co-occur with "programming", "django", "flask"
    - Tag "ai" might co-occur with "machine-learning", "gpt", "llm"
    """
    with engine.connect() as conn:
        # Get all messages that have this tag
        # Then find other tags that appear in those same messages
        result = conn.execute(
            text("""
                WITH target_messages AS (
                    -- Messages that have the target tag
                    SELECT DISTINCT message_id
                    FROM classification_tags
                    WHERE LOWER(tag) = LOWER(:tag)
                ),
                cooccurring_tags AS (
                    -- Other tags in those messages
                    SELECT
                        ct.tag,
                        COUNT(*) as cooccurrence_count
                    FROM classification_tags ct
                    JOIN target_messages tm ON ct.message_id = tm.message_id
                    WHERE LOWER(ct.tag) != LOWER(:tag)
                    GROUP BY ct.tag
                    HAVING COUNT(*) >= :min_cooccurrence
                ),
                tag_totals AS (
                    -- Total occurrences of each co-occurring tag
                    SELECT
                        tag,
                        COUNT(*) as total_count
                    FROM classification_tags
                    WHERE tag IN (SELECT tag FROM cooccurring_tags)
                    GROUP BY tag
                )
                SELECT
                    co.tag,
                    co.cooccurrence_count,
                    tt.total_count as total_tag_count,
                    ROUND(co.cooccurrence_count * 100.0 / tt.total_count, 2) as cooccurrence_percentage
                FROM cooccurring_tags co
                JOIN tag_totals tt ON co.tag = tt.tag
                ORDER BY co.cooccurrence_count DESC
                LIMIT :limit
            """),
            {
                "tag": tag,
                "min_cooccurrence": min_cooccurrence,
                "limit": limit
            }
        )

        cooccurrences = []
        for row in result:
            cooccurrences.append(TagCooccurrence(
                tag=row.tag,
                cooccurrence_count=row.cooccurrence_count,
                total_tag_count=row.total_tag_count,
                cooccurrence_percentage=row.cooccurrence_percentage
            ))

        return cooccurrences


@router.get("/search")
async def search_tags(
    query: str = Query(..., min_length=1, description="Tag search query"),
    limit: int = Query(50, ge=1, le=200)
):
    """
    Search for tags by partial name match.

    Case-insensitive search with LIKE matching.
    """
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT
                    tag,
                    COUNT(*) as count
                FROM classification_tags
                WHERE LOWER(tag) LIKE LOWER(:query)
                GROUP BY tag
                ORDER BY count DESC, tag ASC
                LIMIT :limit
            """),
            {"query": f"%{query}%", "limit": limit}
        )

        tags = []
        for row in result:
            tags.append({
                "tag": row.tag,
                "count": row.count
            })

        return {"query": query, "results": tags}


@router.get("/stats", response_model=TagStatsResponse)
async def get_tag_statistics():
    """
    Get overall tag statistics.

    Returns:
    - Total number of tag assignments
    - Number of unique tags
    - Average tags per message
    - Most common tag
    """
    with engine.connect() as conn:
        # Get tag statistics
        stats = conn.execute(
            text("""
                SELECT
                    COUNT(*) as total_tags,
                    COUNT(DISTINCT tag) as unique_tags,
                    COUNT(DISTINCT message_id) as tagged_messages
                FROM classification_tags
            """)
        ).fetchone()

        # Get most common tag
        most_common = conn.execute(
            text("""
                SELECT tag
                FROM classification_tags
                GROUP BY tag
                ORDER BY COUNT(*) DESC
                LIMIT 1
            """)
        ).fetchone()

        avg_tags = stats.total_tags / stats.tagged_messages if stats.tagged_messages > 0 else 0

        return TagStatsResponse(
            total_tags=stats.total_tags,
            unique_tags=stats.unique_tags,
            average_tags_per_message=round(avg_tags, 2),
            most_common_tag=most_common.tag if most_common else None
        )


@router.get("/messages/{tag}")
async def get_messages_by_tag(
    tag: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0)
):
    """
    Get all messages that have a specific tag.

    Returns message IDs and basic info for tag-filtered views.
    """
    with engine.connect() as conn:
        # Get total count
        total = conn.execute(
            text("""
                SELECT COUNT(DISTINCT ct.message_id)
                FROM classification_tags ct
                WHERE LOWER(ct.tag) = LOWER(:tag)
            """),
            {"tag": tag}
        ).scalar()

        # Get messages
        result = conn.execute(
            text("""
                SELECT DISTINCT
                    m.id,
                    m.content,
                    m.role,
                    m.created_at,
                    c.intent,
                    c.confidence
                FROM classification_tags ct
                JOIN messages m ON ct.message_id = m.id
                LEFT JOIN classifications c ON c.message_id = m.id
                WHERE LOWER(ct.tag) = LOWER(:tag)
                ORDER BY m.created_at DESC
                LIMIT :limit
                OFFSET :offset
            """),
            {"tag": tag, "limit": limit, "offset": offset}
        )

        messages = []
        for row in result:
            messages.append({
                "id": str(row.id),
                "content": row.content,
                "role": row.role,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "classification": {
                    "intent": row.intent,
                    "confidence": row.confidence
                } if row.intent else None
            })

        return {
            "tag": tag,
            "total": total,
            "limit": limit,
            "offset": offset,
            "messages": messages
        }


@router.get("/cloud")
async def get_tag_cloud(
    max_tags: int = Query(100, ge=10, le=500, description="Maximum tags in cloud"),
    min_count: int = Query(2, ge=1, description="Minimum tag occurrences")
):
    """
    Get tag cloud data for visualization.

    Returns tags with their counts and relative sizes for tag cloud rendering.
    """
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                WITH tag_counts AS (
                    SELECT
                        tag,
                        COUNT(*) as count
                    FROM classification_tags
                    GROUP BY tag
                    HAVING COUNT(*) >= :min_count
                ),
                tag_stats AS (
                    SELECT
                        MAX(count) as max_count,
                        MIN(count) as min_count
                    FROM tag_counts
                )
                SELECT
                    tc.tag,
                    tc.count,
                    -- Normalize to 1-10 scale for rendering
                    CASE
                        WHEN ts.max_count = ts.min_count THEN 5
                        ELSE ROUND(1 + 9 * (tc.count - ts.min_count)::float / (ts.max_count - ts.min_count), 1)
                    END as size
                FROM tag_counts tc
                CROSS JOIN tag_stats ts
                ORDER BY tc.count DESC
                LIMIT :max_tags
            """),
            {"min_count": min_count, "max_tags": max_tags}
        )

        tags = []
        for row in result:
            tags.append({
                "tag": row.tag,
                "count": row.count,
                "size": float(row.size)
            })

        return {
            "tags": tags,
            "total_tags": len(tags)
        }
