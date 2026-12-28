"""
Message-Level Intelligence System

Extends the conversation-level system to provide message-level embeddings and analysis.
This enables much more granular and accurate semantic search and connections.
"""

import asyncio
import os
import logging
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from uuid import UUID

from infrastructure.external_apis.openai_gateway import get_async_openai
import tiktoken
import numpy as np
from sqlalchemy import text
from models import engine, get_db

logger = logging.getLogger(__name__)


class MessageIntelligenceService:
    """
    Service for message-level semantic analysis using OpenAI embeddings.
    
    This complements conversation-level analysis by providing:
    - Individual message embeddings for precise similarity search
    - Message-level semantic clustering 
    - Fine-grained cross-domain connections
    - Better handling of topic transitions within conversations
    """
    
    def __init__(self):
        self.openai_client = get_async_openai()
        
    def _current_revision_row(self, message_id: UUID, revision_id: Optional[UUID]):
        with engine.connect() as conn:
            return conn.execute(
                text("""
                        SELECT m.id, r.id AS revision_id, r.content, m.role,
                               m.created_at, r.embedding
                        FROM messages m
                        JOIN message_revisions r ON r.id = m.current_revision_id
                        WHERE m.id = :message_id
                          AND (
                              CAST(:revision_id AS UUID) IS NULL
                              OR r.id = CAST(:revision_id AS UUID)
                          )
                    """),
                {"message_id": message_id, "revision_id": revision_id},
            ).first()

    def _store_embedding(self, message_id: UUID, embedded_revision_id: UUID, embedding: List[float]) -> None:
        with engine.connect() as conn:
            conn.execute(
                text("""
                    UPDATE message_revisions r
                    SET embedding = :embedding,
                        embedded_at = NOW()
                    FROM messages m
                    WHERE r.id = :revision_id
                      AND m.id = :message_id
                      AND m.current_revision_id = r.id
                """),
                {
                    "message_id": message_id,
                    "revision_id": embedded_revision_id,
                    "embedding": embedding  # pgvector expects raw list, not str()
                }
            )
            conn.execute(
                text("""
                    UPDATE messages m
                    SET embedding = r.embedding,
                        embedded_at = r.embedded_at
                    FROM message_revisions r
                    WHERE m.id = :message_id
                      AND r.id = :revision_id
                      AND m.current_revision_id = r.id
                """),
                {"message_id": message_id, "revision_id": embedded_revision_id},
            )
            conn.commit()

    async def embed_message(
        self,
        message_id: UUID,
        force_reembed: bool = False,
        revision_id: Optional[UUID] = None,
    ) -> Dict:
        """
        Generate semantic embedding for a single message.
        
        Args:
            message_id: UUID of the message to embed
            force_reembed: Re-embed even if already exists
            
        Returns:
            Dict with success status and embedding info
        """
        try:
            # The DB reads and writes run in a thread: blocking calls on the event
            # loop stall every request, and the UPDATE can wait on a save's row lock.
            row = await asyncio.to_thread(self._current_revision_row, message_id, revision_id)
            if not row:
                return {"error": f"Message {message_id} or current revision not found"}

            # Skip if already embedded and not forcing
            if row.embedding is not None and not force_reembed:
                return {
                    "message_id": str(message_id),
                    "revision_id": str(row.revision_id),
                    "status": "already_embedded",
                    "embedding_dimensions": len(row.embedding) if row.embedding else 0
                }

            # Only embed substantial content
            if not row.content or len(row.content.strip()) < 10:
                return {"error": "Message content too short to embed"}

            content = row.content.strip()
            embedded_revision_id = row.revision_id

            # Generate embedding with OpenAI
            embedding = await self._generate_message_embedding(content)

            if not embedding:
                return {"error": "Failed to generate embedding"}

            await asyncio.to_thread(self._store_embedding, message_id, embedded_revision_id, embedding)

            return {
                "message_id": str(message_id),
                "revision_id": str(embedded_revision_id),
                "status": "embedded",
                "embedding_dimensions": len(embedding),
                "content_preview": content[:100] + "..." if len(content) > 100 else content
            }
            
        except Exception as e:
            logger.error(f"Failed to embed message {message_id}: {e}")
            return {"error": str(e)}
    
    async def batch_embed_messages(
        self, 
        limit: int = 100, 
        strategy: str = "unembedded_user_messages"
    ) -> Dict:
        """
        Batch embed messages using different strategies.
        
        Strategies:
        - unembedded_user_messages: User messages without embeddings
        - high_activity_conversations: Messages from conversations with many messages
        - recent_messages: Recent user messages
        - random_sampling: Random sample for diversity
        """
        
        strategy_queries = {
            "unembedded_user_messages": """
                SELECT id, content, created_at
                FROM messages 
                WHERE role = 'user'
                  AND embedding IS NULL
                  AND content IS NOT NULL
                  AND LENGTH(TRIM(content)) >= 10
                ORDER BY created_at DESC
                LIMIT :limit
            """,
            
            "high_activity_conversations": """
                SELECT m.id, m.content, m.created_at
                FROM messages m
                JOIN (
                    SELECT conversation_id, COUNT(*) as msg_count
                    FROM messages
                    GROUP BY conversation_id
                    HAVING COUNT(*) > 5
                ) conv_stats ON m.conversation_id = conv_stats.conversation_id
                WHERE m.role = 'user'
                  AND m.embedding IS NULL
                  AND m.content IS NOT NULL
                  AND LENGTH(TRIM(m.content)) >= 10
                ORDER BY conv_stats.msg_count DESC, m.created_at DESC
                LIMIT :limit
            """,
            
            "recent_messages": """
                SELECT id, content, created_at
                FROM messages 
                WHERE role = 'user'
                  AND embedding IS NULL
                  AND content IS NOT NULL
                  AND LENGTH(TRIM(content)) >= 10
                  AND created_at >= NOW() - INTERVAL '30 days'
                ORDER BY created_at DESC
                LIMIT :limit
            """,
            
            "random_sampling": """
                SELECT id, content, created_at
                FROM messages 
                WHERE role = 'user'
                  AND embedding IS NULL
                  AND content IS NOT NULL
                  AND LENGTH(TRIM(content)) >= 10
                ORDER BY RANDOM()
                LIMIT :limit
            """
        }
        
        query = strategy_queries.get(strategy, strategy_queries["unembedded_user_messages"])
        
        # Get messages to embed
        with engine.connect() as conn:
            result = conn.execute(text(query), {"limit": limit})
            messages = [
                {
                    "id": row.id, 
                    "content": row.content,
                    "created_at": row.created_at
                } 
                for row in result
            ]
        
        if not messages:
            return {
                "strategy": strategy,
                "total_found": 0,
                "processed": 0,
                "errors": 0,
                "message": "No messages found matching criteria"
            }
        
        # Batch process embeddings
        results = {
            "strategy": strategy,
            "total_found": len(messages),
            "processed": 0,
            "errors": 0,
            "embedded_messages": []
        }
        
        for msg in messages:
            try:
                result = await self.embed_message(msg["id"])
                
                if "error" not in result:
                    results["processed"] += 1
                    results["embedded_messages"].append({
                        "message_id": str(msg["id"]),
                        "content_preview": result.get("content_preview", ""),
                        "embedding_dimensions": result.get("embedding_dimensions", 0)
                    })
                else:
                    results["errors"] += 1
                    logger.error(f"Failed to embed message {msg['id']}: {result['error']}")
                    
            except Exception as e:
                results["errors"] += 1
                logger.error(f"Exception embedding message {msg['id']}: {e}")
        
        return results
    
    async def find_similar_messages(
        self, 
        message_id: UUID, 
        limit: int = 10,
        min_similarity: float = 0.7,
        exclude_same_conversation: bool = True
    ) -> List[Dict]:
        """
        Find messages with similar semantic content using pgvector similarity.
        
        This is where the magic happens - finding messages that discuss similar
        topics even if they use completely different words!
        """
        
        # Get the source message and its embedding
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT m.id, m.content, m.embedding, m.conversation_id
                    FROM messages m
                    WHERE m.id = :message_id AND m.embedding IS NOT NULL
                """),
                {"message_id": message_id}
            )
            
            source_row = result.first()
            if not source_row or not source_row.embedding:
                return []
            
            source_embedding = source_row.embedding  # pgvector returns proper vector, keep as-is
            source_conversation_id = source_row.conversation_id
        
        # Find similar messages
        similarity_query = """
            SELECT 
                m.id,
                m.content,
                m.role,
                m.created_at,
                m.conversation_id,
                c.session_id,
                1 - (m.embedding <=> :query_embedding) as similarity
            FROM messages m
            LEFT JOIN conversations c ON m.conversation_id = c.id
            WHERE m.embedding IS NOT NULL
              AND m.id != :source_message_id
              AND m.role = 'user'  -- Focus on user messages
              AND 1 - (m.embedding <=> :query_embedding) > :min_similarity
        """
        
        params = {
            "query_embedding": source_embedding,  # Use raw embedding data
            "source_message_id": message_id,
            "min_similarity": min_similarity
        }
        
        if exclude_same_conversation:
            similarity_query += " AND m.conversation_id != :source_conversation_id"
            params["source_conversation_id"] = source_conversation_id
        
        similarity_query += """
            ORDER BY m.embedding <=> :query_embedding
            LIMIT :limit
        """
        params["limit"] = limit
        
        with engine.connect() as conn:
            result = conn.execute(text(similarity_query), params)
            
            similar_messages = []
            for row in result:
                similar_messages.append({
                    "message_id": str(row.id),
                    "content": row.content[:200] + "..." if len(row.content) > 200 else row.content,
                    "similarity": float(row.similarity),
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                    "conversation_id": str(row.conversation_id),
                    "session_id": row.session_id,
                    "same_conversation": row.conversation_id == source_conversation_id
                })
            
            return similar_messages
    
    async def semantic_message_search(
        self, 
        query: str, 
        limit: int = 20,
        min_similarity: float = 0.6
    ) -> List[Dict]:
        """
        Search messages semantically using natural language query.
        
        Much more powerful than keyword search - understands meaning and context!
        """
        
        # Generate embedding for the search query
        query_embedding = await self._generate_message_embedding(query)
        
        if not query_embedding:
            return []
        
        # Search for semantically similar messages
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT 
                        m.id,
                        m.content,
                        m.role,
                        m.created_at,
                        m.conversation_id,
                        c.session_id,
                        c.title,
                        1 - (m.embedding <=> CAST(:query_embedding AS vector)) as similarity
                    FROM messages m
                    LEFT JOIN conversations c ON m.conversation_id = c.id
                    WHERE m.embedding IS NOT NULL
                      AND m.role = 'user'
                      AND 1 - (m.embedding <=> CAST(:query_embedding AS vector)) > :min_similarity
                    ORDER BY m.embedding <=> CAST(:query_embedding AS vector)
                    LIMIT :limit
                """),
                {
                    "query_embedding": str(query_embedding),  # Convert to string for PostgreSQL
                    "min_similarity": min_similarity,
                    "limit": limit
                }
            )
            
            search_results = []
            for row in result:
                search_results.append({
                    "message_id": str(row.id),
                    "content": row.content,
                    "similarity": float(row.similarity),
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                    "conversation_id": str(row.conversation_id),
                    "session_id": row.session_id,
                    "conversation_title": row.title,
                    "match_type": "semantic_embedding"
                })
            
            return search_results
    
    async def discover_message_clusters(
        self, 
        min_cluster_size: int = 5,
        similarity_threshold: float = 0.8
    ) -> Dict:
        """
        Discover natural clusters of similar messages using embedding similarity.
        
        This can reveal topics and themes that emerge naturally from the data
        without predefined categories.
        """
        
        # This is a simplified clustering approach
        # For production, you might want to use more sophisticated clustering algorithms
        
        with engine.connect() as conn:
            # Get all embedded messages
            result = conn.execute(
                text("""
                    SELECT id, content, embedding, created_at
                    FROM messages 
                    WHERE embedding IS NOT NULL
                      AND role = 'user'
                      AND LENGTH(TRIM(content)) >= 20
                    ORDER BY created_at DESC
                    LIMIT 1000  -- Limit for performance
                """)
            )
            
            messages = list(result)
        
        if len(messages) < min_cluster_size:
            return {"error": "Not enough embedded messages for clustering"}
        
        # Simple clustering: find groups of highly similar messages
        clusters = []
        used_message_ids = set()
        
        for i, msg in enumerate(messages):
            if str(msg.id) in used_message_ids:
                continue
                
            # Find similar messages to this one
            with engine.connect() as conn:
                similar_result = conn.execute(
                    text("""
                        SELECT id, content, 1 - (embedding <=> CAST(:msg_embedding AS vector)) as similarity
                        FROM messages
                        WHERE embedding IS NOT NULL
                          AND id != :msg_id
                          AND role = 'user'
                          AND 1 - (embedding <=> CAST(:msg_embedding AS vector)) > :threshold
                        ORDER BY embedding <=> CAST(:msg_embedding AS vector)
                        LIMIT 20
                    """),
                    {
                        "msg_embedding": str(msg.embedding),  # Convert to string for CAST
                        "msg_id": msg.id,
                        "threshold": similarity_threshold
                    }
                )
                
                similar_messages = list(similar_result)
            
            if len(similar_messages) >= min_cluster_size - 1:  # -1 because we include the source message
                cluster = {
                    "cluster_id": f"cluster_{len(clusters)}",
                    "center_message": {
                        "id": str(msg.id),
                        "content": msg.content[:200] + "..." if len(msg.content) > 200 else msg.content
                    },
                    "similar_messages": [
                        {
                            "id": str(sim_msg.id),
                            "content": sim_msg.content[:100] + "..." if len(sim_msg.content) > 100 else sim_msg.content,
                            "similarity": float(sim_msg.similarity)
                        }
                        for sim_msg in similar_messages[:10]  # Top 10 most similar
                    ],
                    "cluster_size": len(similar_messages) + 1
                }
                
                clusters.append(cluster)
                used_message_ids.add(str(msg.id))
                used_message_ids.update(str(sim_msg.id) for sim_msg in similar_messages)
        
        return {
            "total_messages_analyzed": len(messages),
            "clusters_found": len(clusters),
            "similarity_threshold": similarity_threshold,
            "min_cluster_size": min_cluster_size,
            "clusters": clusters[:10]  # Return top 10 clusters
        }
    
    async def get_message_embedding_stats(self) -> Dict:
        """Get statistics about message embeddings in the system."""
        
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT 
                        COUNT(*) as total_messages,
                        COUNT(CASE WHEN role = 'user' THEN 1 END) as user_messages,
                        COUNT(embedding) as messages_with_embeddings,
                        COUNT(CASE WHEN role = 'user' AND embedding IS NOT NULL THEN 1 END) as user_messages_embedded,
                        COUNT(CASE WHEN embedded_at >= NOW() - INTERVAL '24 hours' THEN 1 END) as embedded_last_24h,
                        COUNT(CASE WHEN embedded_at >= NOW() - INTERVAL '1 hour' THEN 1 END) as embedded_last_hour
                    FROM messages
                """)
            ).first()
        
        user_embed_percentage = 0
        if result.user_messages > 0:
            user_embed_percentage = (result.user_messages_embedded / result.user_messages) * 100
        
        return {
            "total_messages": result.total_messages,
            "user_messages": result.user_messages,
            "messages_with_embeddings": result.messages_with_embeddings,
            "user_messages_embedded": result.user_messages_embedded,
            "user_embedding_coverage_percent": round(user_embed_percentage, 2),
            "embedded_last_24h": result.embedded_last_24h,
            "embedded_last_hour": result.embedded_last_hour,
            "embedding_model": "text-embedding-3-small",
            "embedding_dimensions": 1536
        }
    
    def _count_tokens(self, text: str) -> int:
        """Count tokens in text using tiktoken."""
        try:
            # text-embedding-3-small uses cl100k_base encoding (same as GPT-4)
            encoding = tiktoken.get_encoding("cl100k_base")
            return len(encoding.encode(text))
        except Exception as e:
            logger.warning(f"Token counting failed, using character estimate: {e}")
            # Fallback: rough estimate (1 token ≈ 4 characters)
            return len(text) // 4

    def _chunk_text(self, text: str, max_tokens: int = 6000) -> List[str]:
        """
        Split text into chunks that fit within token limits.

        Args:
            text: Text to chunk
            max_tokens: Maximum tokens per chunk (default 6000, leaving margin below 8192)

        Returns:
            List of text chunks
        """
        # Check if text fits in one chunk
        total_tokens = self._count_tokens(text)
        if total_tokens <= max_tokens:
            return [text]

        # Split by paragraphs first (better semantic boundaries)
        paragraphs = text.split('\n\n')

        chunks = []
        current_chunk = []
        current_tokens = 0

        for para in paragraphs:
            para_tokens = self._count_tokens(para)

            # If single paragraph exceeds limit, split by sentences
            if para_tokens > max_tokens:
                sentences = para.split('. ')
                for sentence in sentences:
                    sentence_tokens = self._count_tokens(sentence)

                    if current_tokens + sentence_tokens > max_tokens:
                        # Save current chunk and start new one
                        if current_chunk:
                            chunks.append('\n\n'.join(current_chunk))
                        current_chunk = [sentence]
                        current_tokens = sentence_tokens
                    else:
                        current_chunk.append(sentence)
                        current_tokens += sentence_tokens
            else:
                # Check if adding this paragraph exceeds limit
                if current_tokens + para_tokens > max_tokens:
                    # Save current chunk and start new one
                    if current_chunk:
                        chunks.append('\n\n'.join(current_chunk))
                    current_chunk = [para]
                    current_tokens = para_tokens
                else:
                    current_chunk.append(para)
                    current_tokens += para_tokens

        # Add final chunk
        if current_chunk:
            chunks.append('\n\n'.join(current_chunk))

        logger.info(f"Split {total_tokens} tokens into {len(chunks)} chunks")
        return chunks

    async def _generate_message_embedding(self, text: str) -> Optional[List[float]]:
        """
        Generate embedding for message text using OpenAI.
        Handles large messages by chunking and averaging embeddings.
        """
        try:
            # Clean and prepare text
            clean_text = text.strip()
            if len(clean_text) < 5:
                return None

            # Check if text needs chunking
            token_count = self._count_tokens(clean_text)

            if token_count <= 6000:
                # Single chunk - process normally
                response = await self.openai_client.embeddings.create(
                    model="text-embedding-3-small",  # 1536 dimensions
                    input=clean_text
                )
                return response.data[0].embedding
            else:
                # Multiple chunks - chunk and average
                logger.info(f"Message has {token_count} tokens, chunking for embedding")
                chunks = self._chunk_text(clean_text, max_tokens=6000)

                # Generate embedding for each chunk
                chunk_embeddings = []
                for i, chunk in enumerate(chunks):
                    try:
                        response = await self.openai_client.embeddings.create(
                            model="text-embedding-3-small",
                            input=chunk
                        )
                        chunk_embeddings.append(response.data[0].embedding)
                        logger.debug(f"Embedded chunk {i+1}/{len(chunks)}")
                    except Exception as e:
                        logger.error(f"Failed to embed chunk {i+1}: {e}")
                        continue

                if not chunk_embeddings:
                    logger.error("Failed to embed any chunks")
                    return None

                # Average the embeddings
                avg_embedding = np.mean(chunk_embeddings, axis=0).tolist()
                logger.info(f"Averaged {len(chunk_embeddings)} chunk embeddings")
                return avg_embedding

        except Exception as e:
            logger.error(f"Message embedding generation failed: {e}")
            return None


# Convenience functions for API routes
async def embed_single_message(message_id: UUID) -> Dict:
    """Embed a single message - convenience function."""
    service = MessageIntelligenceService()
    return await service.embed_message(message_id)


async def batch_embed_user_messages(limit: int = 100, strategy: str = "unembedded_user_messages") -> Dict:
    """Batch embed user messages - convenience function."""
    service = MessageIntelligenceService()
    return await service.batch_embed_messages(limit, strategy)


async def search_messages_semantically(query: str, limit: int = 20, min_similarity: float = 0.6) -> List[Dict]:
    """Semantic message search - convenience function."""
    service = MessageIntelligenceService()
    return await service.semantic_message_search(query, limit, min_similarity)


async def find_message_similarities(message_id: UUID, limit: int = 10, min_similarity: float = 0.7, exclude_same_conversation: bool = True) -> List[Dict]:
    """Find similar messages - convenience function."""
    service = MessageIntelligenceService()
    return await service.find_similar_messages(message_id, limit, min_similarity, exclude_same_conversation)
