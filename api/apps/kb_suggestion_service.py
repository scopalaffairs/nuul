"""
KB Suggestion Service - "Verwandtes vorschlagen"

discover_candidates() finds up to 12 unlinked notes by meaning, one bounded LLM call picks
and explains up to 5 of them by candidate number. Picks are stored as pending kb_edge rows
with origin 'suggested' until the user confirms or dismisses them.
"""

import asyncio
import json
import math
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from uuid import UUID

from infrastructure.external_apis.openai_gateway import get_async_openai
from config import OPENAI_MODEL
from sqlalchemy.orm import Session

from models import (
    Message,
    KBEdge,
    Classification,
    ClassificationTag,
)
from apps.kb_discovery import MIN_SOURCE_CHARS, Candidate, discover_candidates

# Damping factor for suggested edge weights
SUGGESTION_WEIGHT_DAMPING = 0.85


def _unit(value: float) -> float:
    return min(max(value, 0.0), 1.0)


def _snippet(content: str, limit: int) -> str:
    return " ".join(content.split())[:limit]


class KBSuggestionService:
    """Pick connection suggestions among unlinked candidates and store them as pending edges"""

    def __init__(self, model: str = OPENAI_MODEL, llm_timeout_seconds: float = 30.0):
        """
        Args:
            model: OpenAI model to use (configured via OPENAI_MODEL env var)
        """
        self.model = model
        self.llm_timeout_seconds = llm_timeout_seconds

    async def suggest_connections(
        self,
        db: Session,
        message_id: UUID,
        max_suggestions: int = 5
    ) -> Dict:
        """
        Suggest up to max_suggestions unlinked notes for a message.

        Returns:
            {
                "suggestions": [{target_id, reason, confidence, similarity}, ...],
                "candidates_considered": int,
                "empty_reason": None | "too_short" | "no_candidates" | "declined",
                "source_revision_id": str,
                "tokens_used": int
            }
        """
        message = db.query(Message).filter(Message.id == message_id).first()
        if not message:
            raise ValueError(f"Message {message_id} not found")

        result = {
            "suggestions": [],
            "candidates_considered": 0,
            "empty_reason": None,
            "source_revision_id": str(message.current_revision_id),
            "tokens_used": 0,
        }

        if len((message.content or "").strip()) < MIN_SOURCE_CHARS:
            return {**result, "empty_reason": "too_short"}

        candidates = discover_candidates(db, message_id)
        if not candidates:
            return {**result, "empty_reason": "no_candidates"}

        suggestions, tokens_used = await self._generate_suggestions_llm(
            message=message,
            candidates=candidates,
            tags=self._get_message_tags(db, message_id),
            max_suggestions=max_suggestions
        )

        return {
            **result,
            "suggestions": suggestions,
            "candidates_considered": len(candidates),
            "empty_reason": None if suggestions else "declined",
            "tokens_used": tokens_used,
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
            suggestions: List of {target_id, reason, confidence, similarity}

        Returns:
            List of created edge IDs
        """
        created_edges = []

        for suggestion in suggestions:
            target_id = UUID(suggestion['target_id'])
            reason = suggestion['reason']
            confidence = _unit(suggestion.get('confidence', 0.7))

            # Calculate damped weight (suggested edges get ×0.85)
            base_weight = confidence
            damped_weight = base_weight * SUGGESTION_WEIGHT_DAMPING

            # an edge of any origin or state stays exactly as it is; only a concurrent double click gets here
            if db.query(KBEdge.id).filter(
                KBEdge.source_id == message_id,
                KBEdge.target_id == target_id
            ).first():
                continue

            suggestion_metadata = {
                "llm": "suggested",
                "reason": reason,
                "confidence": confidence,
                "suggested_at": datetime.utcnow().isoformat(),
                "source_revision_id": source_revision_id,
                "target_revision_id": str(db.query(Message.current_revision_id).filter(
                    Message.id == target_id
                ).scalar()),
            }

            new_edge = KBEdge(
                source_id=message_id,
                target_id=target_id,
                origin="suggested",
                weight=damped_weight,
                semantic_weight=suggestion.get('similarity', 0),
                shared_tag_weight=0,
                conversation_weight=0,
                source_revision_id=source_revision_id,
                reasons=[f"LLM: {reason}"],
                suggestion_metadata=suggestion_metadata,
            )
            db.add(new_edge)
            created_edges.append(new_edge)

        db.commit()
        # the id is only assigned on flush, so read it after the commit
        return [edge.id for edge in created_edges]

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

    async def _generate_suggestions_llm(
        self,
        message: Message,
        candidates: List[Candidate],
        tags: List[str],
        max_suggestions: int = 5
    ) -> Tuple[List[Dict], int]:
        """
        Let the model pick and explain candidates by number (single bounded prompt).

        Args:
            message: Source message
            candidates: Unlinked notes found by meaning
            tags: Message tags
            max_suggestions: Max suggestions to generate

        Returns:
            (suggestions, tokens_used)
        """
        candidate_text = "\n".join(
            f"{i}. {_snippet(c.content, 300)}" for i, c in enumerate(candidates, start=1)
        )
        tags_text = ", ".join(tags) if tags else "none"

        prompt = f"""You help a writer find notes in their archive that belong next to the note they are working on.

SOURCE NOTE:
{_snippet(message.content, 500)}

Tags: {tags_text}

CANDIDATE NOTES (found by meaning, none is linked to the source note yet):
{candidate_text}

TASK: Pick at most {max_suggestions} candidates that add something to the source note: a shared idea, a counter position, an earlier or later version of the thought, or an example. Skip candidates that only repeat the source note.

For each pick, provide:
- n: the number of the candidate
- reason: German, at most 12 words, what the candidate adds
- confidence: 0.0-1.0 score

Output ONLY a valid JSON array:
[
  {{"n": 2, "reason": "Frühere Fassung desselben Gedankens", "confidence": 0.85}}
]

If no candidate adds something, return an empty array: []"""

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

            picks = json.loads(content)
            if not isinstance(picks, list):
                raise ValueError("model did not return a JSON array")

            # Map numbers back to candidates. A bad entry is dropped, never a link to a non-candidate.
            suggestions, seen = [], set()
            for pick in picks:
                if not isinstance(pick, dict):
                    continue
                n, reason, confidence = pick.get("n"), pick.get("reason"), pick.get("confidence")
                if (
                    type(n) is not int or not 1 <= n <= len(candidates) or n in seen
                    or not isinstance(reason, str) or not reason.strip()
                    or type(confidence) not in (int, float) or not math.isfinite(confidence)
                ):
                    continue
                seen.add(n)
                suggestions.append({
                    "target_id": candidates[n - 1].id,
                    "reason": reason.strip(),
                    "confidence": _unit(confidence),
                    "similarity": candidates[n - 1].similarity,
                })

            return suggestions[:max_suggestions], response.usage.total_tokens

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
