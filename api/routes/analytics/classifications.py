from fastapi import APIRouter, HTTPException
from models import engine
from sqlalchemy import text

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/classifications/intent-distribution")
async def get_intent_distribution():
    try:
        with engine.connect() as conn:
            query = text(
                """
                SELECT 
                    c.intent as label,
                    COUNT(*) as count,
                    AVG(c.confidence) as avg_confidence
                FROM classifications c
                JOIN messages m ON c.message_id = m.id
                WHERE c.intent IS NOT NULL 
                  AND c.intent != 'error'
                  AND c.intent != 'unknown'
                GROUP BY c.intent
                ORDER BY count DESC
                LIMIT 10
            """
            )

            result = conn.execute(query)
            distribution = [
                {
                    "label": row.label,
                    "count": row.count,
                    "avg_confidence": float(row.avg_confidence or 0),
                }
                for row in result
            ]

            return {
                "distribution": distribution,
                "total_classified": sum(item["count"] for item in distribution),
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Distribution error: {str(e)}")
