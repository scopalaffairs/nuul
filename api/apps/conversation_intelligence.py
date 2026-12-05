"""
Conversation-Level Intelligence System

This module provides conversation-level analysis, summarization, and semantic correlation.
It complements the existing message-level classification system with higher-level insights.
"""

import os
import logging
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from uuid import UUID

from infrastructure.external_apis.openai_gateway import get_async_openai
from config import OPENAI_MODEL
from sqlalchemy import text
from models import engine, get_db

logger = logging.getLogger(__name__)


class ConversationIntelligenceService:
    """
    Service for conversation-level analysis using OpenAI GPT-4 and text-embedding-3-small.
    
    Features:
    - Conversation summarization and theme extraction
    - Semantic embedding generation with OpenAI API
    - pgvector-based similarity search
    - Cross-domain connection discovery
    """
    
    def __init__(self):
        self.openai_client = get_async_openai()
        
    async def analyze_conversation(self, conversation_id: UUID) -> Dict:
        """
        Complete conversation analysis pipeline:
        1. Get all messages in conversation
        2. Generate summary and extract themes with GPT-4
        3. Create semantic embedding with text-embedding-3-small
        4. Store results in PostgreSQL
        5. Find similar conversations
        """
        try:
            # Get conversation messages
            messages = await self._get_conversation_messages(conversation_id)
            if not messages:
                return {"error": "No messages found for conversation"}
            
            # Generate summary and themes with GPT-4
            analysis = await self._generate_conversation_analysis(messages)
            
            # Generate embedding for similarity search
            embedding = await self._generate_embedding(analysis["summary"])
            
            # Store in database
            await self._store_conversation_analysis(
                conversation_id=conversation_id,
                summary=analysis["summary"],
                themes=analysis["themes"],
                embedding=embedding
            )
            
            # Find similar conversations (excluding this conversation)
            similar = await self._find_similar_conversations(
                embedding, 
                limit=5, 
                exclude_conversation_id=conversation_id
            )
            
            return {
                "conversation_id": str(conversation_id),
                "summary": analysis["summary"],
                "themes": analysis["themes"],
                "message_count": len(messages),
                "similar_conversations": similar,
                "analyzed_at": datetime.utcnow().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to analyze conversation {conversation_id}: {e}")
            return {"error": str(e)}
    
    async def _get_conversation_messages(self, conversation_id: UUID) -> List[Dict]:
        """Get all messages for a conversation ordered by time."""
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT content, role, created_at
                    FROM messages 
                    WHERE conversation_id = :conv_id 
                    ORDER BY created_at ASC
                """),
                {"conv_id": conversation_id}
            )
            
            return [
                {
                    "content": row.content,
                    "role": row.role,
                    "created_at": row.created_at
                }
                for row in result
            ]
    
    async def _generate_conversation_analysis(self, messages: List[Dict]) -> Dict:
        """Use GPT-4 to analyze conversation and extract themes."""
        
        # Prepare conversation text for analysis
        conversation_text = "\n".join([
            f"{msg['role']}: {msg['content']}" 
            for msg in messages
        ])
        
        # Limit text length for API efficiency (GPT-4 can handle more, but let's be efficient)
        if len(conversation_text) > 8000:
            conversation_text = conversation_text[:8000] + "...[truncated]"
        
        prompt = f"""
Analyze this conversation and provide:

1. A concise summary (2-3 sentences) capturing the main discussion points
2. 3-5 key themes/topics as a Python list

Conversation:
{conversation_text}

Respond in this exact JSON format:
{{
    "summary": "Your summary here...",
    "themes": ["theme1", "theme2", "theme3"]
}}
"""

        try:
            response = await self.openai_client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert conversation analyst. Extract key themes and provide concise summaries."
                    },
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,  # Lower temperature for more consistent results
                max_tokens=500
            )
            
            # Parse JSON response
            import json
            result = json.loads(response.choices[0].message.content)
            
            return {
                "summary": result["summary"],
                "themes": result["themes"][:5]  # Limit to max 5 themes
            }
            
        except Exception as e:
            logger.error(f"GPT-4 analysis failed: {e}")
            # Fallback: basic analysis
            return {
                "summary": f"Conversation with {len(messages)} messages covering various topics.",
                "themes": ["general_discussion"]
            }
    
    async def _generate_embedding(self, text: str) -> List[float]:
        """
        Generate semantic embedding using OpenAI text-embedding-3-small.
        Includes short message filtering for cost optimization.
        """
        # Cost optimization: Skip embedding for very short content
        MIN_CONTENT_LENGTH = 10
        if not text or len(text.strip()) < MIN_CONTENT_LENGTH:
            logger.debug(f"Text too short ({len(text)} chars), returning zero vector (cost optimization)")
            return [0.0] * 1536  # text-embedding-3-small is 1536 dims, not 384

        try:
            response = await self.openai_client.embeddings.create(
                model="text-embedding-3-small",  # 1536 dimensions
                input=text.strip()
            )

            return response.data[0].embedding

        except Exception as e:
            logger.error(f"Embedding generation failed: {e}")
            # Return zero vector as fallback
            return [0.0] * 1536
    
    async def _store_conversation_analysis(
        self, 
        conversation_id: UUID, 
        summary: str, 
        themes: List[str], 
        embedding: List[float]
    ):
        """Store analysis results in PostgreSQL."""
        with engine.connect() as conn:
            conn.execute(
                text("""
                    UPDATE conversations 
                    SET 
                        summary = :summary,
                        themes = :themes,
                        summary_embedding = CAST(:embedding AS vector),
                        analyzed_at = NOW()
                    WHERE id = :conv_id
                """),
                {
                    "conv_id": conversation_id,
                    "summary": summary,
                    "themes": themes,
                    "embedding": embedding
                }
            )
            conn.commit()
    
    async def _find_similar_conversations(
        self, 
        query_embedding: List[float], 
        limit: int = 5,
        min_similarity: float = 0.7,
        exclude_conversation_id: Optional[UUID] = None
    ) -> List[Dict]:
        """Find similar conversations using pgvector cosine similarity."""
        
        with engine.connect() as conn:
            # Build WHERE clause conditionally
            where_clause = "WHERE summary_embedding IS NOT NULL"
            params = {
                "query_embedding": query_embedding,
                "min_similarity": min_similarity,
                "limit": limit
            }
            
            if exclude_conversation_id:
                where_clause += " AND id != :exclude_id"
                params["exclude_id"] = exclude_conversation_id
            
            where_clause += " AND 1 - (summary_embedding <=> CAST(:query_embedding AS vector)) > :min_similarity"
            
            result = conn.execute(
                text(f"""
                    SELECT 
                        id,
                        session_id,
                        title,
                        summary,
                        themes,
                        1 - (summary_embedding <=> CAST(:query_embedding AS vector)) as similarity
                    FROM conversations 
                    {where_clause}
                    ORDER BY summary_embedding <=> CAST(:query_embedding AS vector)
                    LIMIT :limit
                """),
                params
            )
            
            return [
                {
                    "conversation_id": str(row.id),
                    "session_id": row.session_id,
                    "title": row.title,
                    "summary": row.summary,
                    "themes": list(row.themes) if row.themes else [],
                    "similarity": float(row.similarity)
                }
                for row in result
            ]
    
    async def discover_cross_domain_connections(
        self, 
        themes: List[str], 
        limit: int = 10
    ) -> List[Dict]:
        """
        Discover conversations that share themes but might be in different domains.
        This is where the magic happens - finding unexpected connections!
        """
        
        with engine.connect() as conn:
            # Find conversations that share at least one theme
            result = conn.execute(
                text("""
                    WITH query_themes AS (
                        SELECT unnest(CAST(:query_themes AS text[])) AS theme
                    )
                    SELECT 
                        c.id,
                        c.session_id,
                        c.title,
                        c.summary,
                        c.themes,
                        -- Count how many themes overlap using array intersection
                        (
                            SELECT COUNT(*)
                            FROM unnest(c.themes) AS ct(theme)
                            WHERE ct.theme = ANY(CAST(:query_themes AS text[]))
                        ) as theme_overlap
                    FROM conversations c
                    WHERE c.themes IS NOT NULL
                      AND c.themes && CAST(:query_themes AS text[])  -- PostgreSQL array overlap operator
                      AND EXISTS (
                          SELECT 1 FROM unnest(c.themes) AS ct(theme)
                          WHERE ct.theme = ANY(CAST(:query_themes AS text[]))
                      )
                    ORDER BY theme_overlap DESC, c.analyzed_at DESC
                    LIMIT :limit
                """),
                {
                    "query_themes": themes,
                    "limit": limit
                }
            )
            
            connections = []
            for row in result:
                shared_themes = list(set(row.themes) & set(themes)) if row.themes else []
                connections.append({
                    "conversation_id": str(row.id),
                    "session_id": row.session_id,
                    "title": row.title,
                    "summary": row.summary,
                    "themes": list(row.themes) if row.themes else [],
                    "shared_themes": shared_themes,
                    "theme_overlap_count": len(shared_themes)
                })
            
            return connections
    
    async def batch_analyze_unanalyzed_conversations(self, limit: int = 50) -> Dict:
        """
        Batch process conversations that haven't been analyzed yet.
        Perfect for processing existing data.
        """
        
        # Get conversations without analysis
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT id, session_id 
                    FROM conversations 
                    WHERE analyzed_at IS NULL
                    ORDER BY created_at DESC
                    LIMIT :limit
                """),
                {"limit": limit}
            )
            
            unanalyzed = [{"id": row.id, "session_id": row.session_id} for row in result]
        
        results = {
            "total_found": len(unanalyzed),
            "processed": 0,
            "errors": 0,
            "analyses": []
        }
        
        for conv in unanalyzed:
            try:
                analysis = await self.analyze_conversation(conv["id"])
                if "error" not in analysis:
                    results["processed"] += 1
                    results["analyses"].append(analysis)
                else:
                    results["errors"] += 1
                    logger.error(f"Failed to analyze conversation {conv['id']}: {analysis['error']}")
                    
            except Exception as e:
                results["errors"] += 1
                logger.error(f"Exception analyzing conversation {conv['id']}: {e}")
        
        return results


# Convenience function for API routes
async def analyze_single_conversation(conversation_id: UUID) -> Dict:
    """Analyze a single conversation - convenience function."""
    service = ConversationIntelligenceService()
    return await service.analyze_conversation(conversation_id)


async def batch_analyze_conversations(limit: int = 50) -> Dict:
    """Batch analyze unanalyzed conversations - convenience function."""
    service = ConversationIntelligenceService()
    return await service.batch_analyze_unanalyzed_conversations(limit)


async def find_conversation_connections(conversation_id: UUID) -> Dict:
    """Find connections for a specific conversation."""
    service = ConversationIntelligenceService()
    
    # Get the conversation's themes
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT themes 
                FROM conversations 
                WHERE id = :conv_id AND themes IS NOT NULL
            """),
            {"conv_id": conversation_id}
        )
        
        row = result.first()
        if not row or not row.themes:
            return {"error": "Conversation not found or not analyzed"}
        
        themes = list(row.themes)
    
    # Find cross-domain connections
    connections = await service.discover_cross_domain_connections(themes)
    
    return {
        "conversation_id": str(conversation_id),
        "themes": themes,
        "connections": connections,
        "connection_count": len(connections)
    }