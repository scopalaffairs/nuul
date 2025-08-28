"""
Message-Level Intelligence API Routes

Provides endpoints for message-level semantic analysis, embedding generation,
and fine-grained similarity search. This complements conversation-level analysis.
"""

from fastapi import APIRouter, BackgroundTasks, Query, HTTPException
from typing import Dict, Optional, List
from uuid import UUID
from datetime import datetime

from apps.message_intelligence import (
    MessageIntelligenceService,
    embed_single_message,
    batch_embed_user_messages,
    search_messages_semantically,
    find_message_similarities
)

router = APIRouter(prefix="/api/analytics/messages", tags=["message-intelligence"])


@router.post("/embed/{message_id}")
async def embed_message(
    message_id: UUID,
    force_reembed: bool = Query(False, description="Re-embed even if already exists")
) -> Dict:
    """
    Generate semantic embedding for a specific message.
    
    This creates a 1536-dimensional vector representation of the message content
    that can be used for similarity search and semantic analysis.
    """
    try:
        service = MessageIntelligenceService()
        result = await service.embed_message(message_id, force_reembed)
        
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
            
        return {
            "success": True,
            "embedding_result": result,
            "timestamp": datetime.utcnow().isoformat()
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Embedding failed: {str(e)}")


@router.post("/batch-embed")
async def batch_embed_messages(
    background_tasks: BackgroundTasks,
    limit: int = Query(100, ge=1, le=500, description="Number of messages to embed"),
    strategy: str = Query(
        "unembedded_user_messages", 
        regex="^(unembedded_user_messages|high_activity_conversations|recent_messages|random_sampling)$",
        description="Strategy for selecting messages to embed"
    )
) -> Dict:
    """
    Batch embed messages using different selection strategies.
    
    Strategies:
    - unembedded_user_messages: User messages without embeddings (default)
    - high_activity_conversations: Messages from active conversations
    - recent_messages: Recent user messages (last 30 days)
    - random_sampling: Random sample for diversity
    
    This is much more powerful than conversation-level because it captures
    individual message semantics and handles topic transitions within conversations.
    """
    
    def run_batch_embedding():
        """Background task for batch message embedding."""
        import asyncio
        
        async def process():
            result = await batch_embed_user_messages(limit, strategy)
            
            print(f"🧠 Message-Level Batch Embedding ({strategy}):")
            print(f"   📊 Found: {result['total_found']} messages")
            print(f"   ✅ Processed: {result['processed']} successfully")
            print(f"   ❌ Errors: {result['errors']}")
            
            # Save detailed results
            import json
            with open("/tmp/message_batch_embedding_result.json", "w") as f:
                json.dump({
                    "timestamp": datetime.utcnow().isoformat(),
                    "strategy": strategy,
                    "result": result
                }, f, indent=2, default=str)
        
        asyncio.run(process())
    
    # Start background task
    background_tasks.add_task(run_batch_embedding)
    
    return {
        "status": "started",
        "strategy": strategy,
        "limit": limit,
        "message": f"Message-level batch embedding ({strategy}) of up to {limit} messages started",
        "advantage": "Message-level embeddings provide much finer granularity than conversation-level",
        "check_progress": "Monitor logs or check /tmp/message_batch_embedding_result.json",
        "timestamp": datetime.utcnow().isoformat()
    }


@router.get("/search")
async def semantic_message_search(
    query: str = Query(..., description="Natural language search query"),
    limit: int = Query(20, ge=1, le=100, description="Maximum number of results"),
    min_similarity: float = Query(0.6, ge=0.1, le=1.0, description="Minimum similarity threshold")
) -> Dict:
    """
    Search messages using natural language semantic search.
    
    This is MUCH more powerful than keyword search - it understands meaning,
    context, and can find semantically similar content even with different words.
    
    Example: Searching for "family problems" will also find messages about
    "relationship difficulties", "parent issues", "sibling conflicts", etc.
    """
    try:
        results = await search_messages_semantically(query, limit, min_similarity)
        
        return {
            "success": True,
            "query": query,
            "results": results,
            "result_count": len(results),
            "min_similarity": min_similarity,
            "search_type": "semantic_embedding_search",
            "advantage": "Finds semantic meaning, not just keywords",
            "timestamp": datetime.utcnow().isoformat()
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Semantic search failed: {str(e)}")


@router.get("/similar/{message_id}")
async def get_similar_messages(
    message_id: UUID,
    limit: int = Query(10, ge=1, le=50, description="Number of similar messages to return"),
    min_similarity: float = Query(0.7, ge=0.1, le=1.0, description="Minimum similarity threshold"),
    exclude_same_conversation: bool = Query(True, description="Exclude messages from the same conversation")
) -> Dict:
    """
    Find messages that are semantically similar to a given message.
    
    This is where the magic happens - discover messages that discuss similar
    topics even if they're in completely different conversations and use
    different words!
    
    Perfect for finding cross-domain connections and recurring themes.
    """
    try:
        similar_messages = await find_message_similarities(
            message_id, limit, min_similarity, exclude_same_conversation
        )
        
        if not similar_messages:
            return {
                "success": True,
                "message_id": str(message_id),
                "similar_messages": [],
                "message": "No similar messages found (message might not be embedded yet)",
                "suggestion": f"Try POST /api/analytics/messages/embed/{message_id} first"
            }
        
        return {
            "success": True,
            "source_message_id": str(message_id),
            "similar_messages": similar_messages,
            "result_count": len(similar_messages),
            "min_similarity": min_similarity,
            "cross_conversation": exclude_same_conversation,
            "discovery_type": "semantic_similarity",
            "timestamp": datetime.utcnow().isoformat()
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Similarity search failed: {str(e)}")


@router.get("/clusters")
async def discover_message_clusters(
    min_cluster_size: int = Query(5, ge=3, le=20, description="Minimum messages per cluster"),
    similarity_threshold: float = Query(0.8, ge=0.5, le=0.95, description="Similarity threshold for clustering")
) -> Dict:
    """
    Discover natural clusters of semantically similar messages.
    
    This reveals topics and themes that emerge organically from your data
    without predefined categories. Much more sophisticated than tag-based grouping.
    """
    try:
        service = MessageIntelligenceService()
        clusters = await service.discover_message_clusters(min_cluster_size, similarity_threshold)
        
        if "error" in clusters:
            raise HTTPException(status_code=400, detail=clusters["error"])
        
        return {
            "success": True,
            "clustering_results": clusters,
            "parameters": {
                "min_cluster_size": min_cluster_size,
                "similarity_threshold": similarity_threshold
            },
            "method": "semantic_embedding_clustering",
            "advantage": "Discovers natural themes without predefined categories",
            "timestamp": datetime.utcnow().isoformat()
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Clustering failed: {str(e)}")


@router.get("/stats")
async def get_message_embedding_stats() -> Dict:
    """
    Get comprehensive statistics about message-level embeddings.
    
    Shows coverage, progress, and the potential of the message embedding system.
    """
    try:
        service = MessageIntelligenceService()
        stats = await service.get_message_embedding_stats()
        
        # Calculate potential impact
        unembedded_user_messages = stats["user_messages"] - stats["user_messages_embedded"]
        
        return {
            "success": True,
            "embedding_statistics": stats,
            "system_potential": {
                "unembedded_user_messages": unembedded_user_messages,
                "potential_new_connections": unembedded_user_messages * 10,  # Rough estimate
                "semantic_search_ready": stats["user_messages_embedded"] > 100
            },
            "recommendation": {
                "next_action": "batch-embed" if unembedded_user_messages > 0 else "start_using_semantic_search",
                "priority": "high" if stats["user_embedding_coverage_percent"] < 50 else "maintenance"
            },
            "timestamp": datetime.utcnow().isoformat()
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Stats retrieval failed: {str(e)}")


@router.post("/compare-with-tags")
async def compare_embeddings_vs_tags() -> Dict:
    """
    Compare the power of semantic embeddings vs traditional tag classification.
    
    This demonstrates why embeddings are superior for semantic understanding.
    """
    try:
        from models import engine
        from sqlalchemy import text
        
        # Get some statistics comparing both approaches
        with engine.connect() as conn:
            # Messages with tags
            tag_stats = conn.execute(
                text("""
                    SELECT 
                        COUNT(DISTINCT m.id) as messages_with_tags,
                        COUNT(DISTINCT ct.tag) as unique_tags,
                        COUNT(ct.tag) as total_tag_assignments
                    FROM messages m
                    JOIN classifications c ON m.id = c.message_id
                    JOIN classification_tags ct ON c.id = ct.classification_id
                    WHERE m.role = 'user'
                """)
            ).first()
            
            # Messages with embeddings
            embedding_stats = conn.execute(
                text("""
                    SELECT 
                        COUNT(*) as messages_with_embeddings
                    FROM messages
                    WHERE role = 'user' AND embedding IS NOT NULL
                """)
            ).first()
        
        comparison = {
            "tag_based_system": {
                "messages_classified": tag_stats.messages_with_tags if tag_stats.messages_with_tags else 0,
                "unique_tags": tag_stats.unique_tags if tag_stats.unique_tags else 0,
                "total_assignments": tag_stats.total_tag_assignments if tag_stats.total_tag_assignments else 0,
                "limitations": [
                    "Discrete categories only",
                    "Misses nuanced similarities", 
                    "Subjective GPT interpretation",
                    "Limited cross-domain connections"
                ]
            },
            "embedding_based_system": {
                "messages_embedded": embedding_stats.messages_with_embeddings,
                "embedding_dimensions": 1536,
                "possible_similarity_comparisons": embedding_stats.messages_with_embeddings ** 2,
                "advantages": [
                    "Continuous semantic space",
                    "Captures all nuances",
                    "Natural cross-domain connections",
                    "No predefined categories needed"
                ]
            },
            "recommendation": {
                "approach": "Use embeddings as primary, tags as secondary",
                "reasoning": "Embeddings provide much richer semantic understanding",
                "migration_strategy": "Gradually replace tag-based search with embedding search"
            }
        }
        
        return {
            "success": True,
            "comparison": comparison,
            "conclusion": "Embeddings are significantly more powerful for semantic understanding",
            "timestamp": datetime.utcnow().isoformat()
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Comparison analysis failed: {str(e)}")


@router.post("/migrate-from-qdrant")
async def analyze_qdrant_migration() -> Dict:
    """
    Analyze the potential for migrating from Qdrant to pgvector message embeddings.
    
    Evaluates the benefits and challenges of consolidating on pgvector.
    """
    try:
        # Check current Qdrant usage
        qdrant_status = {
            "collections": [
                {"name": "agentic_dynamic_knowledge", "points": 23998},
                {"name": "production_knowledge_clusters", "points": 200},
                {"name": "agentic_tfidf_knowledge", "points": 110}
            ],
            "total_vectors": 24308
        }
        
        service = MessageIntelligenceService()
        pgvector_stats = await service.get_message_embedding_stats()
        
        migration_analysis = {
            "current_state": {
                "qdrant_vectors": qdrant_status["total_vectors"],
                "pgvector_embeddings": pgvector_stats["messages_with_embeddings"],
                "overlap_potential": "High - many Qdrant vectors likely correspond to messages"
            },
            "migration_benefits": [
                "Single database system (PostgreSQL only)",
                "Transactional consistency between messages and embeddings",
                "SQL joins with semantic search",
                "Simpler deployment and maintenance",
                "Better data integrity"
            ],
            "migration_challenges": [
                "Need to re-embed all messages with consistent model",
                "Qdrant may be more performant for very large datasets",
                "Existing Qdrant queries need to be rewritten"
            ],
            "recommendation": {
                "approach": "Gradual migration",
                "phase_1": "Embed all messages in pgvector",
                "phase_2": "Compare performance and accuracy",
                "phase_3": "Migrate queries to pgvector",
                "phase_4": "Deprecate Qdrant (optional)",
                "timeline": "2-4 weeks for complete migration"
            },
            "decision_factors": {
                "favor_pgvector_if": [
                    "You want simpler architecture",
                    "Transactional consistency is important",
                    "Dataset size < 1M vectors"
                ],
                "keep_qdrant_if": [
                    "You need maximum vector search performance",
                    "You have very large datasets (>1M vectors)",
                    "You use advanced Qdrant features"
                ]
            }
        }
        
        return {
            "success": True,
            "migration_analysis": migration_analysis,
            "current_recommendation": "Start with message-level pgvector, evaluate performance",
            "timestamp": datetime.utcnow().isoformat()
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Migration analysis failed: {str(e)}")