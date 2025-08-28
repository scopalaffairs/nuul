"""
Conversation Intelligence API Routes

Provides endpoints for conversation-level analysis, semantic correlation,
and cross-domain connection discovery.
"""

from fastapi import APIRouter, BackgroundTasks, Query, HTTPException
from typing import Dict, Optional
from uuid import UUID
from datetime import datetime

from apps.conversation_intelligence import (
    analyze_single_conversation,
    batch_analyze_conversations, 
    find_conversation_connections
)

router = APIRouter(prefix="/api/analytics/conversations", tags=["conversation-intelligence"])


@router.post("/analyze/{conversation_id}")
async def analyze_conversation(conversation_id: UUID) -> Dict:
    """
    Analyze a single conversation with GPT-4 to extract:
    - Summary of main discussion points
    - Key themes and topics
    - Semantic embedding for similarity search
    - Similar conversations based on semantic similarity
    
    This creates conversation-level intelligence beyond message-level classification.
    """
    try:
        result = await analyze_single_conversation(conversation_id)
        
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
            
        return {
            "success": True,
            "analysis": result,
            "message": "Conversation analyzed successfully"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")


@router.post("/batch-analyze")
async def batch_analyze(
    background_tasks: BackgroundTasks,
    limit: int = Query(50, ge=1, le=200, description="Number of conversations to analyze")
) -> Dict:
    """
    Batch analyze conversations that haven't been processed yet.
    
    This is perfect for processing existing data. New conversations
    should be analyzed in real-time when they're created.
    
    Runs as background task for better UX.
    """
    
    def run_batch_analysis():
        """Background task to process conversations."""
        import asyncio
        
        async def process():
            result = await batch_analyze_conversations(limit)
            
            # Log results
            print(f"🧠 Batch analysis complete:")
            print(f"   📊 Found: {result['total_found']} unanalyzed conversations")
            print(f"   ✅ Processed: {result['processed']} successfully")
            print(f"   ❌ Errors: {result['errors']}")
            
            # Save detailed results to temp file for inspection
            import json
            with open("/tmp/batch_analysis_result.json", "w") as f:
                json.dump({
                    "timestamp": datetime.utcnow().isoformat(),
                    "result": result
                }, f, indent=2, default=str)
        
        # Run the async function
        asyncio.run(process())
    
    # Start background task
    background_tasks.add_task(run_batch_analysis)
    
    return {
        "status": "started",
        "message": f"Batch analysis of up to {limit} conversations started in background",
        "check_progress": "Monitor logs or check /tmp/batch_analysis_result.json for results",
        "timestamp": datetime.utcnow().isoformat()
    }


@router.get("/connections/{conversation_id}")
async def get_conversation_connections(conversation_id: UUID) -> Dict:
    """
    Find cross-domain connections for a conversation.
    
    This is where the magic happens! Discovers conversations that share
    themes but might be in completely different domains.
    
    Example: "P Diddy Trial" conversation might connect to conversations
    about "Communication Issues", "Psychology", "Family Dynamics" etc.
    """
    try:
        result = await find_conversation_connections(conversation_id)
        
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        
        return {
            "success": True,
            "connections": result,
            "message": f"Found {result['connection_count']} related conversations"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Connection discovery failed: {str(e)}")


@router.get("/similar/{conversation_id}")
async def get_similar_conversations(
    conversation_id: UUID,
    limit: int = Query(5, ge=1, le=20, description="Number of similar conversations to return"),
    min_similarity: float = Query(0.7, ge=0.1, le=1.0, description="Minimum similarity threshold")
) -> Dict:
    """
    Find conversations that are semantically similar using pgvector.
    
    Uses OpenAI embeddings + pgvector cosine similarity to find conversations
    that discuss similar topics, even if they use different words.
    """
    try:
        # Import here to avoid circular dependencies
        from apps.conversation_intelligence import ConversationIntelligenceService
        
        service = ConversationIntelligenceService()
        
        # Get the conversation's embedding
        from models import engine
        from sqlalchemy import text
        
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT summary_embedding 
                    FROM conversations 
                    WHERE id = :conv_id AND summary_embedding IS NOT NULL
                """),
                {"conv_id": conversation_id}
            )
            
            row = result.first()
            if not row:
                raise HTTPException(
                    status_code=404, 
                    detail="Conversation not found or not analyzed yet"
                )
            
            embedding = row.summary_embedding  # pgvector returns vector, keep as-is
        
        # Find similar conversations (excluding the original conversation)
        similar = await service._find_similar_conversations(
            query_embedding=embedding,
            limit=limit,
            min_similarity=min_similarity,
            exclude_conversation_id=conversation_id
        )
        
        return {
            "success": True,
            "conversation_id": str(conversation_id),
            "similar_conversations": similar,
            "count": len(similar),
            "min_similarity": min_similarity
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Similarity search failed: {str(e)}")


@router.get("/themes/popular")
async def get_popular_themes(
    limit: int = Query(20, ge=5, le=100, description="Number of themes to return")
) -> Dict:
    """
    Get most popular themes across all analyzed conversations.
    
    This gives insights into what topics are most discussed.
    """
    try:
        from models import engine
        from sqlalchemy import text
        
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT 
                        theme,
                        COUNT(*) as frequency,
                        COUNT(DISTINCT session_id) as unique_conversations
                    FROM conversations,
                         LATERAL unnest(themes) as theme
                    WHERE themes IS NOT NULL
                    GROUP BY theme
                    ORDER BY frequency DESC
                    LIMIT :limit
                """),
                {"limit": limit}
            )
            
            themes = [
                {
                    "theme": row.theme,
                    "frequency": row.frequency,
                    "unique_conversations": row.unique_conversations
                }
                for row in result
            ]
        
        return {
            "success": True,
            "popular_themes": themes,
            "total_themes": len(themes)
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Theme analysis failed: {str(e)}")


@router.get("/stats")
async def get_conversation_intelligence_stats() -> Dict:
    """
    Get statistics about conversation intelligence system.
    
    Shows how many conversations have been analyzed, distribution of themes, etc.
    """
    try:
        from models import engine
        from sqlalchemy import text
        
        with engine.connect() as conn:
            # Get analysis statistics
            stats_result = conn.execute(
                text("""
                    SELECT 
                        COUNT(*) as total_conversations,
                        COUNT(analyzed_at) as analyzed_conversations,
                        COUNT(summary_embedding) as conversations_with_embeddings,
                        AVG(CARDINALITY(themes)) as avg_themes_per_conversation
                    FROM conversations
                """)
            )
            
            stats = stats_result.first()
            
            # Get theme distribution
            theme_result = conn.execute(
                text("""
                    SELECT COUNT(DISTINCT theme) as unique_themes
                    FROM conversations,
                         LATERAL unnest(themes) as theme
                    WHERE themes IS NOT NULL
                """)
            )
            
            unique_themes = theme_result.scalar() or 0
        
        analysis_coverage = (
            (stats.analyzed_conversations / stats.total_conversations * 100)
            if stats.total_conversations > 0 else 0
        )
        
        return {
            "success": True,
            "statistics": {
                "total_conversations": stats.total_conversations,
                "analyzed_conversations": stats.analyzed_conversations,
                "analysis_coverage_percent": round(analysis_coverage, 2),
                "conversations_with_embeddings": stats.conversations_with_embeddings,
                "unique_themes": unique_themes,
                "average_themes_per_conversation": round(float(stats.avg_themes_per_conversation or 0), 2)
            },
            "system_status": {
                "pgvector_enabled": True,
                "openai_embeddings": "text-embedding-3-small",
                "analysis_model": "gpt-4"
            }
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Stats retrieval failed: {str(e)}")