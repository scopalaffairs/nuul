from apps.quick_analyzer_qdrant import QuickAnalyzerWithQdrant
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.post("/suggest-tags")
async def suggest_tags_for_content(
    content: str = Query(..., description="Content to analyze for tag suggestions"),
    limit: int = Query(5, ge=1, le=20, description="Maximum number of suggestions"),
):
    """Get tag suggestions for given content"""
    try:
        # Use quick analyzer for tag suggestions
        analyzer = QuickAnalyzerWithQdrant()

        # Simple TF-IDF based suggestions
        if hasattr(analyzer, "tags_df") and len(analyzer.tags_df) > 0:
            unique_tags = analyzer.tags_df["tag"].unique().tolist()

            # Create simple suggestion based on word overlap
            content_words = set(content.lower().split())
            suggestions = []

            for tag in unique_tags:
                tag_words = set(tag.lower().split())
                overlap = len(content_words.intersection(tag_words))

                if overlap > 0:
                    usage_count = len(analyzer.tags_df[analyzer.tags_df["tag"] == tag])
                    suggestions.append(
                        {
                            "tag": tag,
                            "similarity": overlap
                            / max(len(content_words), len(tag_words)),
                            "confidence": (
                                "high"
                                if overlap >= 2
                                else "medium" if overlap == 1 else "low"
                            ),
                            "usage_count": usage_count,
                        }
                    )

            # Sort by similarity and take top results
            suggestions.sort(key=lambda x: x["similarity"], reverse=True)
            suggestions = suggestions[:limit]

            return {
                "content_preview": (
                    content[:100] + "..." if len(content) > 100 else content
                ),
                "suggestions": suggestions,
                "suggestion_count": len(suggestions),
            }
        else:
            return {
                "content_preview": (
                    content[:100] + "..." if len(content) > 100 else content
                ),
                "suggestions": [],
                "suggestion_count": 0,
                "message": "No existing tags for suggestions",
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Tag suggestion error: {str(e)}")
