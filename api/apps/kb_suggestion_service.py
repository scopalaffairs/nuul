"""
KB Suggestion Service - LLM-light connection suggestions

Single bounded prompt to suggest up to 5 connections with reasons.
SHA256 caching for idempotent, cost-effective suggestions.
"""

import asyncio
import hashlib
import json
import time
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from uuid import UUID

from infrastructure.external_apis.openai_gateway import get_async_openai
from config import OPENAI_MODEL
from sqlalchemy import text
from sqlalchemy.orm import Session

from models import (
    Message,
    KBEdge,
    KBSuggestionCache,
    Classification,
    ClassificationTag,
    get_db
)
from apps.kb_edge_builder import KBEdgeBuilder

# Prompt version for cache invalidation
PROMPT_VERSION = "v1"

# Damping factor for suggested edge weights
SUGGESTION_WEIGHT_DAMPING = 0.85


class KBSuggestionService:
    """Generate LLM-powered connection suggestions with caching"""

    def __init__(self, model: str = OPENAI_MODEL, llm_timeout_seconds: float = 30.0):
        """
        Args:
            model: OpenAI model to use (configured via OPENAI_MODEL env var)
        """
        self.model = model
        self.llm_timeout_seconds = llm_timeout_seconds
        self.builder = KBEdgeBuilder()

    async def suggest_connections(
        self,
        db: Session,
        message_id: UUID,
        force: bool = False,
        k_neighbors: int = 8,
        max_suggestions: int = 5
    ) -> Dict:
        """
        Suggest up to 5 new connections for a message.

        Args:
            db: Database session
            message_id: Message to suggest connections for
            force: Bypass 24h rate limit
            k_neighbors: Number of top neighbors to consider
            max_suggestions: Maximum suggestions to generate

        Returns:
            {
                "suggestions": [...],
                "cached": bool,
                "cache_key": str,
                "rate_limited": bool
            }
        """
        start_time = time.time()

        # Check message exists
        message = db.query(Message).filter(Message.id == message_id).first()
        if not message:
            raise ValueError(f"Message {message_id} not found")

        # Check rate limit (24h unless force=true)
        if not force:
            can_suggest = db.execute(
                text("SELECT can_suggest_for_message(:message_id, :force)"),
                {"message_id": str(message_id), "force": force}
            ).scalar()

            if not can_suggest:
                return {
                    "suggestions": [],
                    "cached": False,
                    "rate_limited": True,
                    "message": "Rate limited: suggestions already generated within 24h. Use force=true to override."
                }

        # Get top-K neighbors
        neighbors = await self.builder.get_related_items(
            db, message_id, k=k_neighbors, min_weight=0.1
        )

        # Get message tags
        tags = self._get_message_tags(db, message_id)

        source_revision_id = str(message.current_revision_id)
        neighbor_revisions = dict(db.query(Message.id, Message.current_revision_id).filter(
            Message.id.in_([UUID(n["id"]) for n in neighbors[:8]])
        ).all())

        # Generate cache key (SHA256 of input)
        cache_key = self._generate_cache_key(
            source_revision_id=source_revision_id,
            neighbors=[
                {"id": n["id"], "revision_id": str(neighbor_revisions.get(UUID(n["id"])))}
                for n in neighbors[:8]
            ],
            tags=tags,
            prompt_version=PROMPT_VERSION
        )

        # Check cache
        cached_entry = db.query(KBSuggestionCache).filter(
            KBSuggestionCache.input_hash == cache_key
        ).first()

        if cached_entry and not force:
            print(f"✅ Cache hit for {message_id} (key: {cache_key[:16]}...)")
            return {
                "suggestions": cached_entry.suggestions,
                "cached": True,
                "cache_key": cache_key,
                "source_revision_id": source_revision_id,
                "rate_limited": False,
                "response_time_ms": int((time.time() - start_time) * 1000)
            }

        # Generate suggestions via LLM
        print(f"🤖 Generating suggestions for {message_id} (cache miss)")
        suggestions, tokens_used = await self._generate_suggestions_llm(
            message=message,
            neighbors=neighbors,
            tags=tags,
            max_suggestions=max_suggestions
        )

        # Store in cache (update if exists, insert if new)
        existing_cache = db.query(KBSuggestionCache).filter(
            KBSuggestionCache.input_hash == cache_key
        ).first()

        if existing_cache:
            # Update existing
            existing_cache.suggestions = suggestions
            existing_cache.tokens_used = tokens_used
            existing_cache.last_suggested_at = datetime.utcnow()
        else:
            # Insert new
            cache_entry = KBSuggestionCache(
                message_id=message_id,
                input_hash=cache_key,
                suggestions=suggestions,
                prompt_version=PROMPT_VERSION,
                model_used=self.model,
                tokens_used=tokens_used,
                last_suggested_at=datetime.utcnow()
            )
            db.add(cache_entry)

        db.commit()

        response_time_ms = int((time.time() - start_time) * 1000)

        print(f"✅ Generated {len(suggestions)} suggestions in {response_time_ms}ms ({tokens_used} tokens)")

        return {
            "suggestions": suggestions,
            "cached": False,
            "cache_key": cache_key,
            "source_revision_id": source_revision_id,
            "rate_limited": False,
            "tokens_used": tokens_used,
            "response_time_ms": response_time_ms
        }

    async def create_suggested_edges(
        self,
        db: Session,
        message_id: UUID,
        suggestions: List[Dict],
        source_revision_id: Optional[str] = None,
    ) -> List[UUID]:
        """
        Create edges from suggestions with damped weights.

        Args:
            db: Database session
            message_id: Source message
            suggestions: List of {target_id, reason, confidence}
            source_revision_id: Revision of the source note the suggestions were made for

        Returns:
            List of created edge IDs
        """
        created_edges = []

        for suggestion in suggestions:
            target_id = UUID(suggestion['target_id'])
            reason = suggestion['reason']
            confidence = suggestion.get('confidence', 0.7)

            # Calculate damped weight (suggested edges get ×0.85)
            base_weight = confidence
            damped_weight = base_weight * SUGGESTION_WEIGHT_DAMPING

            # Check if edge already exists
            existing_edge = db.query(KBEdge).filter(
                KBEdge.source_id == message_id,
                KBEdge.target_id == target_id
            ).first()

            suggestion_metadata = {
                "llm": "suggested",
                "reason": reason,
                "confidence": confidence,
                "suggested_at": datetime.utcnow().isoformat(),
                "source_revision_id": source_revision_id,
            }

            if existing_edge:
                if existing_edge.origin == "manual":
                    continue  # never downgrade a manual link with a suggestion
                if (existing_edge.suggestion_metadata or {}).get("dismissed"):
                    continue  # an assistant suggestion never undoes a user dismissal

                # Merge, so a user's confirmed*/dismissed* keys survive
                existing_edge.suggestion_metadata = {
                    **(existing_edge.suggestion_metadata or {}), **suggestion_metadata
                }
                existing_edge.weight = max(existing_edge.weight, damped_weight)
                existing_edge.reasons.append(f"LLM: {reason}")
            else:
                # Create new suggested edge
                new_edge = KBEdge(
                    source_id=message_id,
                    target_id=target_id,
                    weight=damped_weight,
                    semantic_weight=0,
                    shared_tag_weight=0,
                    conversation_weight=0,
                    source_revision_id=source_revision_id,
                    reasons=[f"LLM: {reason}"],
                    suggestion_metadata=suggestion_metadata,
                )
                db.add(new_edge)
                created_edges.append(new_edge.id)

        db.commit()
        return created_edges

    async def confirm_suggestion(
        self,
        db: Session,
        edge_id: UUID
    ) -> bool:
        """
        Confirm a suggested edge (human-in-the-loop).

        Confirming promotes the edge to origin='manual' at full weight (1.0) —
        a confirmed suggestion is, from this point on, indistinguishable from
        a wikilink the user typed directly: both represent the same thing,
        the user saying "yes, this connection is real."

        Args:
            db: Database session
            edge_id: Edge to confirm

        Returns:
            True if confirmed successfully
        """
        edge = db.query(KBEdge).filter(KBEdge.id == edge_id).first()
        if not edge:
            return False

        # Update metadata (create new dict to trigger SQLAlchemy change detection)
        metadata = dict(edge.suggestion_metadata or {})
        metadata['confirmed'] = True
        metadata['confirmed_at'] = datetime.utcnow().isoformat()

        edge.origin = 'manual'
        edge.weight = 1.0

        edge.suggestion_metadata = metadata  # Assign new dict
        db.flush()  # Ensure change is detected
        db.commit()

        return True

    async def dismiss_suggestion(
        self,
        db: Session,
        edge_id: UUID
    ) -> bool:
        """
        Dismiss a suggested edge.

        Args:
            db: Database session
            edge_id: Edge to dismiss

        Returns:
            True if dismissed successfully
        """
        edge = db.query(KBEdge).filter(KBEdge.id == edge_id).first()
        if not edge:
            return False

        # Mark as dismissed (create new dict to trigger change detection)
        metadata = dict(edge.suggestion_metadata or {})
        metadata['dismissed'] = True
        metadata['dismissed_at'] = datetime.utcnow().isoformat()
        edge.suggestion_metadata = metadata

        db.flush()
        db.commit()
        return True

    async def batch_confirm(
        self,
        db: Session,
        edge_ids: List[UUID]
    ) -> Dict:
        """Batch confirm multiple suggestions"""
        confirmed = []
        for edge_id in edge_ids:
            if await self.confirm_suggestion(db, edge_id):
                confirmed.append(edge_id)

        return {
            "confirmed_count": len(confirmed),
            "confirmed_ids": [str(eid) for eid in confirmed]
        }

    async def batch_dismiss(
        self,
        db: Session,
        edge_ids: List[UUID]
    ) -> Dict:
        """Batch dismiss multiple suggestions"""
        dismissed = []
        for edge_id in edge_ids:
            if await self.dismiss_suggestion(db, edge_id):
                dismissed.append(edge_id)

        return {
            "dismissed_count": len(dismissed),
            "dismissed_ids": [str(eid) for eid in dismissed]
        }

    def _generate_cache_key(
        self,
        source_revision_id: str,
        neighbors: List[Dict],
        tags: List[str],
        prompt_version: str
    ) -> str:
        """
        Generate SHA256 cache key from input.

        Args:
            source_revision_id: Current revision of the source note
            neighbors: Top-K neighbors as {id, revision_id}
            tags: Message tags
            prompt_version: Prompt version for cache invalidation

        Returns:
            SHA256 hash (64 chars)
        """
        # Create deterministic input representation
        input_data = {
            "source_revision_id": source_revision_id,
            "neighbors": neighbors,
            "tags": sorted(tags),  # Sort for determinism
            "prompt_version": prompt_version
        }

        # JSON serialize with sorted keys
        input_json = json.dumps(input_data, sort_keys=True)

        # SHA256 hash
        return hashlib.sha256(input_json.encode()).hexdigest()

    async def _generate_suggestions_llm(
        self,
        message: Message,
        neighbors: List[Dict],
        tags: List[str],
        max_suggestions: int = 5
    ) -> Tuple[List[Dict], int]:
        """
        Generate suggestions via OpenAI (single bounded prompt).

        Args:
            message: Source message
            neighbors: Top-K neighbor data
            tags: Message tags
            max_suggestions: Max suggestions to generate

        Returns:
            (suggestions, tokens_used)
        """
        # Build prompt
        neighbor_text = "\n".join([
            f"{i+1}. [{n['id'][:8]}...] {n['content'][:150]}"
            for i, n in enumerate(neighbors[:8])
        ])

        tags_text = ", ".join(tags) if tags else "none"

        prompt = f"""You are a knowledge graph assistant. Analyze this message and suggest up to {max_suggestions} surprising or insightful connections to other messages.

SOURCE MESSAGE:
{message.content[:500]}

Tags: {tags_text}

TOP RELATED MESSAGES (already connected):
{neighbor_text}

TASK: Suggest up to {max_suggestions} NEW connections that are:
1. Insightful (cross-domain, metaphorical, or non-obvious)
2. Different from the already-connected messages above
3. Based on conceptual similarity, shared themes, or surprising parallels

For each suggestion, provide:
- target_id: ID from the list above (just the first 8 chars before "...")
- reason: Short phrase (5-10 words) explaining the connection
- confidence: 0.0-1.0 score

Output ONLY valid JSON array:
[
  {{"target_id": "abc12345", "reason": "Both explore consciousness paradoxes", "confidence": 0.85}},
  ...
]

If no good suggestions, return empty array: []"""

        # Call OpenAI
        client = None
        try:
            client = get_async_openai()
            response = await asyncio.wait_for(
                client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": "You are a knowledge graph connection suggester. Output only valid JSON."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.7,
                    max_tokens=500
                ),
                timeout=self.llm_timeout_seconds,
            )

            # Parse response
            content = response.choices[0].message.content.strip()

            # Extract JSON (handle markdown code blocks)
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()

            suggestions = json.loads(content)

            # Map short IDs back to full UUIDs
            id_map = {n['id'][:8]: n['id'] for n in neighbors}

            for suggestion in suggestions:
                short_id = suggestion.get('target_id', '')
                if short_id in id_map:
                    suggestion['target_id'] = id_map[short_id]
                else:
                    # Try to find match in neighbors
                    for n in neighbors:
                        if n['id'].startswith(short_id):
                            suggestion['target_id'] = n['id']
                            break

            tokens_used = response.usage.total_tokens

            return suggestions[:max_suggestions], tokens_used

        except asyncio.TimeoutError as e:
            print(f"❌ LLM suggestion timed out after {self.llm_timeout_seconds}s")
            raise TimeoutError("suggestion generation timed out") from e
        except Exception as e:
            print(f"❌ LLM suggestion failed: {e}")
            raise RuntimeError("suggestion generation failed") from e
        finally:
            if client is not None:
                try:
                    await client.close()
                except Exception as close_error:
                    print(f"⚠️ Failed to close LLM suggestion client: {close_error}")

    def _get_message_tags(self, db: Session, message_id: UUID) -> List[str]:
        """Get all tags for a message"""
        tags = db.query(ClassificationTag.tag).join(
            Classification,
            Classification.id == ClassificationTag.classification_id
        ).filter(
            Classification.message_id == message_id
        ).all()

        return [tag[0] for tag in tags]


async def suggest_connections_for_message(
    message_id: UUID,
    force: bool = False,
    create_edges: bool = True
) -> Dict:
    """
    Convenience function to suggest connections.

    Args:
        message_id: Message to suggest for
        force: Bypass 24h rate limit
        create_edges: Automatically create suggested edges

    Returns:
        Suggestion result with metadata
    """
    db = next(get_db())
    service = KBSuggestionService()

    try:
        result = await service.suggest_connections(db, message_id, force=force)

        if create_edges and result.get('suggestions'):
            edge_ids = await service.create_suggested_edges(
                db, message_id, result['suggestions']
            )
            result['edges_created'] = len(edge_ids)
            result['edge_ids'] = [str(eid) for eid in edge_ids]

        return result
    finally:
        db.close()
