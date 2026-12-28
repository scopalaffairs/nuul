"""
Deep Connection Analyzer - LLM-Driven Knowledge Linking

Discovers non-obvious, metaphorical, and cross-domain connections
that pure vector similarity cannot find.

Vision: "Vom Traum zum Projekt, von der Notiz zum Buch, vom Trauma zur Heilung"

Key Innovation:
- Connection types are DYNAMICALLY DISCOVERED by LLM
- NOT predefined categories
- LLM creates new connection types as it finds meaningful patterns
"""
import asyncio
import json

from config import OPENAI_MODEL
import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from uuid import UUID

from openai import AsyncOpenAI
from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.interpretations import changed_revisions
from models import Message, KBEdge, get_db
from apps.browser_sources import BROWSER_HISTORY_SQL, is_browser_history

logger = logging.getLogger(__name__)


def get_pending_deep_analysis_messages(db, limit=20, skip_ids=()):
    """Hourly candidates, filtering provenance before LIMIT to avoid starvation.

    skip_ids are notes that keep failing; they are dropped before LIMIT for the same reason.
    An unconfirmed suggestion is no edge here: a note it alone queued would be marked analyzed
    with nothing to analyze and skipped once the edge builder gives it real edges.
    """
    return db.execute(text(f"""
        SELECT DISTINCT m.id, m.content, m.created_at
        FROM messages m JOIN kb_edge e ON e.source_id = m.id
        WHERE e.origin <> 'suggested'
          AND m.deep_analyzed_at IS NULL
          AND m.role = 'user'
          AND LENGTH(TRIM(m.content)) >= 20
          AND m.embedding IS NOT NULL
          AND NOT {BROWSER_HISTORY_SQL}
          AND m.id::text != ALL(:skip)
        ORDER BY m.created_at DESC, m.id
        LIMIT :limit
    """), {"limit": limit, "skip": list(skip_ids)}).fetchall()


def revisions_before_analysis(db: Session, message_id: UUID) -> Dict[UUID, UUID]:
    rows = db.execute(text("""
        SELECT m.id, m.current_revision_id FROM messages m
        WHERE m.id = :id OR m.id IN (SELECT target_id FROM kb_edge WHERE source_id = :id)
    """), {"id": str(message_id)})
    return {row.id: row.current_revision_id for row in rows}


def mark_deep_analyzed_if_unchanged(db: Session, message_id: UUID, analyzed_revision_id: UUID) -> None:
    db.query(Message).filter(
        Message.id == message_id,
        Message.current_revision_id == analyzed_revision_id,
    ).update({"deep_analyzed_at": datetime.utcnow()}, synchronize_session=False)
    db.commit()


class DeepConnectionAnalyzer:
    """
    Layer 2 Analysis: Discovers deep conceptual relationships using LLM

    Examples of discovered connection types:
    - aspiration_to_action: Dream journal → Project plan
    - wound_to_recovery: Trauma reflection → Healing practice
    - concept_to_implementation: Abstract idea → Concrete code
    - question_to_answer: Early confusion → Later understanding
    - problem_to_solution: Bug report → Fix implementation
    - inspiration_to_creation: Idea spark → Finished work
    - chaos_to_clarity: Confused thoughts → Clear framework
    - fear_to_courage: Initial hesitation → Bold action

    NOTE: These are examples. LLM discovers new types organically.
    """

    def __init__(
        self,
        openai_client: AsyncOpenAI,
        model: str = OPENAI_MODEL,
        min_cosine_threshold: float = 0.2,
        min_confidence_threshold: float = 0.6
    ):
        """
        Initialize deep connection analyzer

        Args:
            openai_client: Async OpenAI client
            model: LLM model to use (gpt-4o-mini recommended for cost)
            min_cosine_threshold: Minimum Layer 1 similarity to analyze
            min_confidence_threshold: Minimum confidence for connection
        """
        self.openai_client = openai_client
        self.model = model
        self.min_cosine_threshold = min_cosine_threshold
        self.min_confidence_threshold = min_confidence_threshold

    async def analyze_deep_connection(
        self,
        source_message: Message,
        target_message: Message,
        cosine_similarity: float,
        db: Session
    ) -> Optional[Dict]:
        """
        Analyze deep connection between two messages using LLM

        Args:
            source_message: Source message
            target_message: Target message
            cosine_similarity: Layer 1 cosine similarity score
            db: Database session for context lookup

        Returns:
            Connection analysis dict or None if no deep connection found
        """
        if is_browser_history(source_message.meta) or is_browser_history(target_message.meta):
            return None

        # Skip if cosine similarity is too low (no point analyzing)
        if cosine_similarity < self.min_cosine_threshold:
            logger.debug(
                f"Skipping deep analysis: cosine too low "
                f"({cosine_similarity:.3f} < {self.min_cosine_threshold})"
            )
            return None

        # Get additional context (tags, conversation info)
        source_context = await self._get_message_context(source_message, db)
        target_context = await self._get_message_context(target_message, db)

        # Build prompt for LLM
        prompt = self._build_analysis_prompt(
            source_message=source_message,
            target_message=target_message,
            source_context=source_context,
            target_context=target_context,
            cosine_similarity=cosine_similarity
        )

        try:
            # Call LLM for deep analysis
            response = await self.openai_client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are an expert at discovering deep, non-obvious "
                            "connections between ideas, conversations, and knowledge. "
                            "You find metaphorical, developmental, cross-domain, and "
                            "temporal relationships that simple vector similarity misses."
                        )
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                temperature=0.3,  # Lower temperature for consistent analysis
                response_format={"type": "json_object"}
            )

            # Parse response
            result = json.loads(response.choices[0].message.content)

            # Validate result
            if not result.get("has_deep_connection"):
                logger.debug("LLM found no deep connection")
                return None

            confidence = result.get("confidence", 0.0)
            if confidence < self.min_confidence_threshold:
                logger.debug(
                    f"Confidence too low: {confidence:.2f} < {self.min_confidence_threshold}"
                )
                return None

            # Add metadata
            result["cosine_similarity"] = cosine_similarity
            result["analyzed_at"] = datetime.utcnow().isoformat()
            result["model_used"] = self.model

            logger.info(
                f"🧠 Deep connection found: {result['connection_type']} "
                f"(confidence: {confidence:.2f})"
            )

            return result

        except Exception as e:
            logger.error(f"Deep analysis failed: {e}")
            return None

    def _build_analysis_prompt(
        self,
        source_message: Message,
        target_message: Message,
        source_context: Dict,
        target_context: Dict,
        cosine_similarity: float
    ) -> str:
        """
        Build LLM prompt for connection analysis

        The prompt encourages dynamic connection type discovery
        """
        # Time delta for temporal analysis
        time_delta = None
        if source_message.created_at and target_message.created_at:
            delta = target_message.created_at - source_message.created_at
            time_delta = f"{delta.days} days" if delta.days > 0 else "same day"

        prompt = f"""Analyze the deep relationship between these two pieces of content from the SAME PERSON's knowledge base.

IMPORTANT CONTEXT:
- These are messages from ONE individual person (the knowledge base owner)
- They may be user messages OR AI assistant responses in conversations
- This is a personal knowledge graph tracking ONE person's journey, ideas, and development over time
- Avoid referring to "users" plural - this is ONE person's intellectual/emotional evolution

**SOURCE CONTENT** (created {source_message.created_at}):
Role: {source_message.role}
{source_message.content[:800]}

Context:
- Tags: {source_context.get('tags', [])}
- Intent: {source_context.get('intent', 'unknown')}
- Summary: {source_context.get('summary', 'N/A')}

**TARGET CONTENT** (created {target_message.created_at}):
Role: {target_message.role}
{target_message.content[:800]}

Context:
- Tags: {target_context.get('tags', [])}
- Intent: {target_context.get('intent', 'unknown')}
- Summary: {target_context.get('summary', 'N/A')}

**METADATA:**
- Time gap: {time_delta or 'unknown'}
- Vector similarity: {cosine_similarity:.3f} (Layer 1)

**YOUR TASK:**
Discover if there's a DEEP connection that goes beyond surface similarity in THIS PERSON'S knowledge journey.

Remember: This is ONE person's intellectual/emotional evolution. Analyze how their thoughts, questions, projects, and understanding develop over time.

Look for:
1. **Personal Developmental relationships**: Early stage → Later development
   - Personal dream/aspiration → Concrete project action
   - Encountered problem → Discovered/implemented solution
   - Initial confusion → Later clarity/understanding
   - Expressed fear/hesitation → Demonstrated courage/action

2. **Personal Transformational arcs**: This person's journey of change
   - Trauma/difficulty → Healing/processing
   - Chaotic thoughts → Organized framework
   - Asked question → Found/internalized answer
   - Struggled with concept → Achieved mastery

3. **Cross-domain parallels**: How this person connects different areas
   - Abstract concept they learned → Their concrete implementation
   - Theory they studied → Their practice
   - Inspiration they received → Their creation
   - What they learned → What they taught/explained

4. **Temporal evolution**: How THIS PERSON'S ideas/feelings evolved
   - Their initial thought → Their refined insight
   - Their raw emotion → Their processed understanding
   - Their observation → Their action

5. **ANY OTHER deep pattern you discover IN THIS PERSON'S JOURNEY**
   - DON'T limit yourself to these examples
   - CREATE NEW connection types as you find meaningful patterns
   - Focus on THEIR personal growth, evolution, and knowledge development

Return JSON:
{{
    "has_deep_connection": true/false,
    "connection_type": "descriptive_name_in_snake_case",
    "confidence": 0.0-1.0,
    "explanation": "Why these are deeply connected beyond surface similarity (2-3 sentences)",
    "relationship_axis": ["from_state", "to_state"],
    "suggested_weight_boost": 0.0-0.3,
    "connection_category": "developmental|transformational|cross_domain|temporal|metaphorical|other",
    "discovered_pattern": "Brief description if this is a new pattern type you identified"
}}

**IMPORTANT:**
- Only return has_deep_connection=true if there's MEANINGFUL depth beyond vectors
- Remember: This is ONE person's knowledge base - refer to "this person", "their journey", never "users" plural
- Be creative with connection_type - don't force into predefined categories
- If you discover a unique pattern, use a NEW connection_type name
- Confidence should reflect how certain you are about this connection
- suggested_weight_boost: how much to increase the base cosine similarity (0.0-0.3)
- Focus on PERSONAL EVOLUTION: How did this person's thinking/understanding/work develop over time?
"""

        return prompt

    async def _get_message_context(
        self,
        message: Message,
        db: Session
    ) -> Dict:
        """Get additional context for a message (tags, classification)"""
        try:
            query = text("""
                SELECT
                    c.intent,
                    c.summary,
                    ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL) as tags
                FROM messages m
                LEFT JOIN classifications c ON c.message_id = m.id
                LEFT JOIN classification_tags ct ON ct.classification_id = c.id
                WHERE m.id = :message_id
                GROUP BY m.id, c.intent, c.summary
            """)

            result = db.execute(query, {"message_id": str(message.id)}).fetchone()

            if result:
                return {
                    "intent": result.intent,
                    "summary": result.summary,
                    "tags": result.tags or []
                }
            else:
                return {"intent": None, "summary": None, "tags": []}

        except Exception as e:
            logger.error(f"Failed to get message context: {e}")
            return {"intent": None, "summary": None, "tags": []}

    async def analyze_message_batch(
        self,
        message_id: UUID,
        top_k: int = 20,
        db: Session = None
    ) -> List[Dict]:
        """
        Analyze top-K cosine candidates for deep connections

        Args:
            message_id: Source message ID
            top_k: Number of top candidates to analyze
            db: Database session

        Returns:
            List of deep connections found
        """
        if db is None:
            db = next(get_db())

        logger.info(f"🧠 Deep analyzing message {message_id} (top-{top_k} candidates)")

        try:
            # Get source message
            source_message = db.query(Message).filter(Message.id == message_id).first()
            if not source_message:
                logger.error(f"Message {message_id} not found")
                return []

            if is_browser_history(source_message.meta):
                return []

            # Filter history before LIMIT; it must not displace eligible neighbors.
            candidates_query = text(f"""
                SELECT
                    e.target_id,
                    e.semantic_weight as cosine_similarity,
                    m.content,
                    m.created_at
                FROM kb_edge e
                JOIN messages m ON m.id = e.target_id
                WHERE e.source_id = :message_id
                    AND e.origin <> 'suggested'
                    AND e.semantic_weight >= :min_threshold
                    AND NOT {BROWSER_HISTORY_SQL}
                ORDER BY e.semantic_weight DESC
                LIMIT :top_k
            """)

            candidates = db.execute(candidates_query, {
                "message_id": str(message_id),
                "min_threshold": self.min_cosine_threshold,
                "top_k": top_k
            }).fetchall()

            if not candidates:
                logger.info(f"No candidates found for message {message_id}")
                return []

            logger.info(f"Found {len(candidates)} candidates to analyze")

            # Analyze each candidate
            deep_connections = []
            for row in candidates:
                target_message = db.query(Message).filter(
                    Message.id == row.target_id
                ).first()

                if not target_message:
                    continue

                # Perform deep analysis
                analysis = await self.analyze_deep_connection(
                    source_message=source_message,
                    target_message=target_message,
                    cosine_similarity=row.cosine_similarity,
                    db=db
                )

                if analysis:
                    analysis["target_id"] = str(target_message.id)
                    deep_connections.append(analysis)

                # Small delay to avoid rate limits
                await asyncio.sleep(0.5)

            logger.info(
                f"✅ Deep analysis complete: {len(deep_connections)}/{len(candidates)} "
                f"deep connections found"
            )

            return deep_connections

        except Exception as e:
            logger.error(f"Batch deep analysis failed: {e}")
            return []

    async def update_kb_edges_with_deep_analysis(
        self,
        message_id: UUID,
        deep_connections: List[Dict],
        db: Session,
        revisions: Dict[UUID, UUID],
    ) -> int:
        """
        Update KB edges with deep analysis results

        Args:
            message_id: Source message ID
            deep_connections: List of deep connection analysis results
            db: Database session

        Returns:
            Number of edges updated
        """
        updated_count = 0

        try:
            for conn in deep_connections:
                target_id = UUID(conn["target_id"])

                # Find existing edge
                edge = db.query(KBEdge).filter(
                    KBEdge.source_id == message_id,
                    KBEdge.target_id == target_id
                ).first()

                if not edge:
                    logger.warning(f"Edge not found: {message_id} -> {target_id}")
                    continue

                source_revision_id = revisions[message_id]
                target_revision_id = revisions.get(target_id)
                if target_revision_id is None:
                    continue
                changed = changed_revisions(db, [
                    source_revision_id, target_revision_id,
                    edge.deep_source_revision_id, edge.deep_target_revision_id,
                ])
                stored_is_for_current_text = (
                    edge.deep_source_revision_id is not None
                    and edge.deep_target_revision_id is not None
                    and not changed & {edge.deep_source_revision_id, edge.deep_target_revision_id}
                )
                incoming_is_for_older_text = bool(changed & {source_revision_id, target_revision_id})
                if stored_is_for_current_text and incoming_is_for_older_text:
                    continue

                # Update with deep analysis
                edge.deep_source_revision_id = source_revision_id
                edge.deep_target_revision_id = target_revision_id
                edge.deep_analysis_weight = conn.get("suggested_weight_boost", 0.0)
                edge.connection_type = conn.get("connection_type")
                edge.relationship_axis = conn.get("relationship_axis")
                edge.deep_explanation = conn.get("explanation")

                # Recalculate final weight (base + deep boost)
                base_weight = (
                    0.7 * edge.semantic_weight +
                    0.2 * edge.shared_tag_weight +
                    0.1 * edge.conversation_weight
                )
                edge.weight = min(1.0, base_weight + edge.deep_analysis_weight)

                edge.updated_at = datetime.utcnow()

                updated_count += 1

            db.commit()
            logger.info(f"✅ Updated {updated_count} KB edges with deep analysis")

        except Exception as e:
            logger.error(f"Failed to update KB edges: {e}")
            db.rollback()

        return updated_count
