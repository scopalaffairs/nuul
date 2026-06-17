"""
Centroid-Based Classification v2 (North Star T5)

Fast, deterministic classification using running centroids with LLM fallback.

Key features:
- Fixed label set (curated taxonomy)
- Centroid vectors updated via EMA when confirmed
- Cosine similarity to centroids for instant classification
- LLM zero-shot fallback when margin < 0.25
- Target: >90% agreement, P95 < 30ms (no LLM), < 2s (fallback)
"""

import asyncio
import json

from config import OPENAI_MODEL
import time
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from uuid import UUID

import numpy as np
from infrastructure.external_apis.openai_gateway import get_async_openai
from sqlalchemy import text
from sqlalchemy.orm import Session

from models import Message, engine


# Fixed label set (curated)
LABEL_TAXONOMY = {
    "work": "Professional work, career, jobs, projects, tasks",
    "personal": "Personal life, relationships, family, friends",
    "learning": "Education, courses, tutorials, study, knowledge acquisition",
    "health": "Physical health, exercise, nutrition, wellness, medical",
    "creative": "Art, music, writing, design, creative projects",
    "technical": "Programming, software, engineering, technical topics",
    "philosophical": "Philosophy, ethics, existential questions, deep thinking",
    "emotional": "Emotions, mental health, psychology, self-reflection",
    "business": "Entrepreneurship, startups, business strategy, finance",
    "social": "Social interactions, community, networking, events",
    "travel": "Travel, places, exploration, geography, culture",
    "entertainment": "Movies, games, books, media consumption",
    "planning": "Goal setting, planning, organization, productivity",
    "problem_solving": "Debugging, troubleshooting, finding solutions",
    "question": "Questions, inquiries, seeking information",
    "statement": "Statements, declarations, expressing opinions",
    "other": "Miscellaneous, uncategorized, general content"
}

# EMA smoothing factor for centroid updates
EMA_ALPHA = 0.15  # Weight for new samples (0.15 = 15% new, 85% old)

# Margin threshold for LLM fallback
FALLBACK_MARGIN_THRESHOLD = 0.25


class CentroidClassifier:
    """Fast classification using centroid vectors"""

    def __init__(self, db: Session):
        """
        Args:
            db: Database session for centroid storage
        """
        self.db = db
        self.centroids = {}  # label -> embedding vector
        self.label_counts = {}  # label -> count of samples
        self.openai_client = get_async_openai()

        # Load centroids from database
        self._load_centroids()

    def _load_centroids(self):
        """Load centroid vectors from database"""
        try:
            result = self.db.execute(text("""
                SELECT label, centroid, sample_count
                FROM classification_centroids
                WHERE active = true
            """))

            for row in result:
                self.centroids[row.label] = np.array(row.centroid)
                self.label_counts[row.label] = row.sample_count

            print(f"📊 Loaded {len(self.centroids)} centroids")
        except Exception as e:
            print(f"⚠️  Failed to load centroids: {e}")
            # Initialize empty centroids
            for label in LABEL_TAXONOMY.keys():
                self.centroids[label] = None
                self.label_counts[label] = 0

    async def classify(
        self,
        message_id: UUID,
        content: str,
        embedding: Optional[np.ndarray] = None,
        use_fallback: bool = True
    ) -> Dict:
        """
        Classify a message using centroid similarity.

        Args:
            message_id: Message UUID
            content: Message content text
            embedding: Precomputed embedding (if None, will generate)
            use_fallback: Use LLM fallback if margin < threshold

        Returns:
            {
                "label": str,
                "confidence": float,
                "margin": float,
                "method": "centroid" | "llm_fallback",
                "response_time_ms": int,
                "top_3_labels": [(label, score), ...]
            }
        """
        start_time = time.time()

        # Get embedding
        if embedding is None:
            embedding = await self._get_or_generate_embedding(message_id, content)

        if embedding is None:
            return {
                "label": "other",
                "confidence": 0.0,
                "margin": 0.0,
                "method": "error",
                "error": "Failed to generate embedding"
            }

        # Compute cosine similarities to all centroids
        similarities = {}
        for label, centroid in self.centroids.items():
            if centroid is not None and len(centroid) > 0:
                sim = self._cosine_similarity(embedding, centroid)
                similarities[label] = sim
            else:
                similarities[label] = 0.0

        # Sort by similarity
        sorted_labels = sorted(similarities.items(), key=lambda x: -x[1])

        if len(sorted_labels) < 2:
            # Not enough centroids, use fallback
            if use_fallback:
                return await self._llm_fallback(content, start_time)
            else:
                return {
                    "label": "other",
                    "confidence": 0.0,
                    "margin": 0.0,
                    "method": "insufficient_centroids"
                }

        top_label, top_score = sorted_labels[0]
        second_label, second_score = sorted_labels[1]
        margin = top_score - second_score

        # Check if margin is sufficient
        if margin < FALLBACK_MARGIN_THRESHOLD and use_fallback:
            print(f"  🤖 Low margin ({margin:.3f}), using LLM fallback")
            return await self._llm_fallback(content, start_time)

        # Centroid classification successful
        response_time_ms = int((time.time() - start_time) * 1000)

        return {
            "label": top_label,
            "confidence": float(top_score),
            "margin": float(margin),
            "method": "centroid",
            "response_time_ms": response_time_ms,
            "top_3_labels": [(label, float(score)) for label, score in sorted_labels[:3]]
        }

    async def _llm_fallback(self, content: str, start_time: float) -> Dict:
        """
        LLM zero-shot classification fallback.

        Args:
            content: Message content
            start_time: Start time for timing

        Returns:
            Classification result
        """
        try:
            # Prepare labels and descriptions
            labels_desc = "\n".join([
                f"- {label}: {desc}"
                for label, desc in LABEL_TAXONOMY.items()
            ])

            prompt = f"""Classify the following message into ONE of these categories:

{labels_desc}

Message: "{content[:1000]}"

Respond with ONLY the category name (e.g., "work", "technical", "question", etc.)."""

            response = await self.openai_client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=10
            )

            predicted_label = response.choices[0].message.content.strip().lower()

            # Validate label
            if predicted_label not in LABEL_TAXONOMY:
                predicted_label = "other"

            response_time_ms = int((time.time() - start_time) * 1000)

            return {
                "label": predicted_label,
                "confidence": 0.8,  # Default confidence for LLM
                "margin": 0.0,  # No margin for LLM
                "method": "llm_fallback",
                "response_time_ms": response_time_ms
            }

        except Exception as e:
            print(f"❌ LLM fallback failed: {e}")
            response_time_ms = int((time.time() - start_time) * 1000)
            return {
                "label": "other",
                "confidence": 0.0,
                "margin": 0.0,
                "method": "error",
                "error": str(e),
                "response_time_ms": response_time_ms
            }

    async def confirm_and_update_centroid(
        self,
        message_id: UUID,
        confirmed_label: str,
        embedding: Optional[np.ndarray] = None
    ) -> Dict:
        """
        User confirms a label → update centroid via EMA.

        Args:
            message_id: Message UUID
            confirmed_label: User-confirmed label
            embedding: Message embedding

        Returns:
            Update result
        """
        if confirmed_label not in LABEL_TAXONOMY:
            return {"error": f"Invalid label: {confirmed_label}"}

        # Get embedding
        if embedding is None:
            message = self.db.query(Message).filter(Message.id == message_id).first()
            if not message or message.embedding is None:
                return {"error": "Message embedding not found"}
            embedding = np.array(message.embedding)

        # Update centroid using EMA
        current_centroid = self.centroids.get(confirmed_label)
        current_count = self.label_counts.get(confirmed_label, 0)

        if current_centroid is None or current_count == 0:
            # First sample for this label
            new_centroid = embedding
            new_count = 1
        else:
            # EMA update: new = α * sample + (1-α) * old
            new_centroid = EMA_ALPHA * embedding + (1 - EMA_ALPHA) * current_centroid
            new_count = current_count + 1

        # Normalize
        new_centroid = new_centroid / np.linalg.norm(new_centroid)

        # Update in-memory
        self.centroids[confirmed_label] = new_centroid
        self.label_counts[confirmed_label] = new_count

        # Persist to database
        try:
            self.db.execute(text("""
                INSERT INTO classification_centroids (label, centroid, sample_count, updated_at)
                VALUES (:label, :centroid, :sample_count, NOW())
                ON CONFLICT (label)
                DO UPDATE SET
                    centroid = EXCLUDED.centroid,
                    sample_count = EXCLUDED.sample_count,
                    updated_at = NOW()
            """), {
                "label": confirmed_label,
                "centroid": new_centroid.tolist(),
                "sample_count": new_count
            })
            self.db.commit()

            return {
                "label": confirmed_label,
                "sample_count": new_count,
                "updated": True
            }

        except Exception as e:
            print(f"❌ Failed to persist centroid: {e}")
            self.db.rollback()
            return {"error": str(e)}

    async def _get_or_generate_embedding(
        self,
        message_id: UUID,
        content: str
    ) -> Optional[np.ndarray]:
        """Get embedding from database or generate new one"""
        # Try to get from database
        message = self.db.query(Message).filter(Message.id == message_id).first()
        if message and message.embedding is not None:
            return np.array(message.embedding)

        # Generate new embedding
        try:
            response = await self.openai_client.embeddings.create(
                model="text-embedding-3-small",
                input=content[:8000]  # Truncate long content
            )
            return np.array(response.data[0].embedding)
        except Exception as e:
            print(f"❌ Embedding generation failed: {e}")
            return None

    @staticmethod
    def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
        """Compute cosine similarity between two vectors"""
        return np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-8)


# Convenience function
async def classify_message_centroid(
    db: Session,
    message_id: UUID,
    content: str,
    embedding: Optional[np.ndarray] = None
) -> Dict:
    """
    Classify a message using centroid classifier.

    Args:
        db: Database session
        message_id: Message UUID
        content: Message content
        embedding: Optional precomputed embedding

    Returns:
        Classification result
    """
    classifier = CentroidClassifier(db)
    return await classifier.classify(message_id, content, embedding)
