# Intelligent Message Linking System
# Erweitert deine bestehende Architektur um Obsidian-ähnliche Verlinkungen

import asyncio
import json
import uuid
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, PointStruct, VectorParams
from sentence_transformers import SentenceTransformer
from sqlalchemy import text


class IntelligentMessageLinker:
    """
    Obsidian-ähnliches Verlinkungssystem für Messages
    Nutzt bestehende Qdrant + PostgreSQL Infrastruktur
    """

    def __init__(
        self,
        db_url: str = "postgresql://agent:secret@postgres:5432/agentic",
        qdrant_url: str = "http://qdrant:6333",
    ):
        self.engine = create_engine(db_url)
        self.qdrant_client = QdrantClient(url=qdrant_url)
        self.embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

        # Collections
        self.links_collection = "message_links"
        self.concepts_collection = "extracted_concepts"

        self._setup_link_collections()
        self._setup_link_tables()

    def _setup_link_collections(self):
        """Setup Qdrant collections for linking"""
        try:
            collections = self.qdrant_client.get_collections()
            existing_names = [c.name for c in collections.collections]

            # Links collection - stores relationship vectors
            if self.links_collection not in existing_names:
                self.qdrant_client.create_collection(
                    collection_name=self.links_collection,
                    vectors_config=VectorParams(size=384, distance=Distance.COSINE),
                )

            # Concepts collection - extracted entities/concepts
            if self.concepts_collection not in existing_names:
                self.qdrant_client.create_collection(
                    collection_name=self.concepts_collection,
                    vectors_config=VectorParams(size=384, distance=Distance.COSINE),
                )

        except Exception as e:
            print(f"⚠️ Qdrant collections setup failed: {e}")

    def _setup_link_tables(self):
        """Erweitere PostgreSQL Schema für Links"""
        with self.engine.connect() as conn:
            # Message Links Table - the core of the linking system
            conn.execute(
                text(
                    """
                CREATE TABLE IF NOT EXISTS message_links (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    source_message_id UUID REFERENCES messages(id),
                    target_message_id UUID REFERENCES messages(id),
                    link_type VARCHAR(50) NOT NULL, -- 'semantic', 'temporal', 'conceptual', 'manual'
                    strength FLOAT DEFAULT 0.5, -- 0.0 to 1.0
                    bidirectional BOOLEAN DEFAULT true,
                    reason TEXT, -- Why are these linked?
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    created_by VARCHAR(50) DEFAULT 'system', -- 'system', 'user', 'llm'
                    meta JSONB DEFAULT '{}'
                );
            """
                )
            )

            # Extracted Concepts Table - entities extracted from messages
            conn.execute(
                text(
                    """
                CREATE TABLE IF NOT EXISTS message_concepts (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    message_id UUID REFERENCES messages(id),
                    concept VARCHAR(255) NOT NULL,
                    concept_type VARCHAR(50), -- 'person', 'project', 'technology', 'abstract'
                    confidence FLOAT DEFAULT 0.5,
                    context TEXT, -- Where in the message was this found?
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
            """
                )
            )

            # Concept Relationships - how concepts relate to each other
            conn.execute(
                text(
                    """
                CREATE TABLE IF NOT EXISTS concept_relationships (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    concept_a VARCHAR(255) NOT NULL,
                    concept_b VARCHAR(255) NOT NULL,
                    relationship_type VARCHAR(50), -- 'similar', 'opposite', 'part_of', 'enables'
                    strength FLOAT DEFAULT 0.5,
                    examples TEXT[], -- Array of example message pairs
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
            """
                )
            )

            # Indexes for performance
            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS idx_message_links_source ON message_links(source_message_id);"
                )
            )
            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS idx_message_links_target ON message_links(target_message_id);"
                )
            )
            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS idx_message_concepts_message ON message_concepts(message_id);"
                )
            )
            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS idx_message_concepts_concept ON message_concepts(concept);"
                )
            )

            conn.commit()

    async def analyze_new_message(self, message_id: str, content: str) -> Dict:
        """
        Hauptfunktion: Analysiere neue Message und erstelle Links
        """
        print(f"🔗 Analyzing message {message_id[:8]} for intelligent linking...")

        analysis_result = {
            "message_id": message_id,
            "extracted_concepts": [],
            "semantic_links": [],
            "temporal_links": [],
            "conceptual_links": [],
            "suggestions": [],
        }

        # 1. Extract concepts from message
        concepts = await self._extract_concepts_llm(content)
        analysis_result["extracted_concepts"] = concepts

        # Store concepts
        await self._store_message_concepts(message_id, concepts)

        # 2. Find semantic similarities (using existing Qdrant infrastructure)
        semantic_links = await self._find_semantic_links(message_id, content)
        analysis_result["semantic_links"] = semantic_links

        # 3. Find conceptual links (shared concepts/entities)
        conceptual_links = await self._find_conceptual_links(message_id, concepts)
        analysis_result["conceptual_links"] = conceptual_links

        # 4. Find temporal links (conversation context)
        temporal_links = await self._find_temporal_links(message_id)
        analysis_result["temporal_links"] = temporal_links

        # 5. Store all discovered links
        all_links = semantic_links + conceptual_links + temporal_links
        await self._store_message_links(message_id, all_links)

        # 6. Generate human-readable suggestions
        suggestions = self._generate_link_suggestions(all_links)
        analysis_result["suggestions"] = suggestions

        print(f"✅ Found {len(all_links)} total links for message")
        return analysis_result

    async def _extract_concepts_llm(self, content: str) -> List[Dict]:
        """Use LLM to extract concepts, entities, and themes"""
        from apps.classifier import classify_text  # Reuse existing LLM integration

        concept_prompt = f"""
        Extract key concepts, entities, and themes from this text. Focus on:
        - People, places, organizations
        - Technologies, tools, frameworks
        - Abstract concepts and ideas
        - Project names or initiatives
        - Emotions and psychological states
        
        Return as JSON array of objects with: concept, type, confidence
        
        Text: {content}
        """

        try:
            # Use existing classify_text but with custom prompt
            llm_response = await classify_text(concept_prompt)

            # Parse concepts from response
            concepts = []
            if llm_response.get("tags"):
                for tag in llm_response["tags"]:
                    concepts.append(
                        {
                            "concept": tag,
                            "type": "extracted_tag",
                            "confidence": 0.7,
                            "context": content[:200],
                        }
                    )

            # Also extract from summary
            if llm_response.get("summary"):
                summary_concepts = self._extract_concepts_from_text(
                    llm_response["summary"]
                )
                concepts.extend(summary_concepts)

            return concepts[:10]  # Limit to top 10 concepts

        except Exception as e:
            print(f"⚠️ LLM concept extraction failed: {e}")
            # Fallback: simple keyword extraction
            return self._extract_concepts_fallback(content)

    def _extract_concepts_fallback(self, content: str) -> List[Dict]:
        """Fallback concept extraction without LLM"""
        import re

        concepts = []

        # Simple patterns for different concept types
        patterns = {
            "technology": r"\b(AI|ML|Python|JavaScript|React|API|database|PostgreSQL|Docker|Kubernetes)\b",
            "project": r"\b(app|application|system|platform|tool|project|startup|idea)\b",
            "abstract": r"\b(learning|growth|creativity|innovation|efficiency|optimization)\b",
        }

        for concept_type, pattern in patterns.items():
            matches = re.findall(pattern, content, re.IGNORECASE)
            for match in set(matches):  # Remove duplicates
                concepts.append(
                    {
                        "concept": match.lower(),
                        "type": concept_type,
                        "confidence": 0.6,
                        "context": content[:200],
                    }
                )

        return concepts

    async def _find_semantic_links(self, message_id: str, content: str) -> List[Dict]:
        """Find semantically similar messages using Qdrant"""
        try:
            # Create embedding for current message
            query_vector = self.embedding_model.encode([content])

            # Search in existing agentic knowledge collection
            search_results = self.qdrant_client.search(
                collection_name="agentic_dynamic_knowledge",  # Your existing collection
                query_vector=query_vector[0].tolist(),
                limit=10,
                score_threshold=0.7,  # Only high-similarity matches
                with_payload=True,
            )

            semantic_links = []
            for result in search_results:
                if result.payload.get("type") == "message":
                    target_message_id = result.payload.get("content", "")

                    # Avoid self-links
                    if target_message_id != message_id:
                        semantic_links.append(
                            {
                                "target_message_id": target_message_id,
                                "link_type": "semantic",
                                "strength": float(result.score),
                                "reason": f"Semantic similarity: {result.score:.3f}",
                                "meta": {
                                    "qdrant_score": result.score,
                                    "matched_content": result.payload.get(
                                        "content", ""
                                    )[:200],
                                },
                            }
                        )

            return semantic_links

        except Exception as e:
            print(f"⚠️ Semantic search failed: {e}")
            return []

    async def _find_conceptual_links(
        self, message_id: str, concepts: List[Dict]
    ) -> List[Dict]:
        """Find messages that share concepts/entities"""
        if not concepts:
            return []

        conceptual_links = []
        concept_names = [c["concept"] for c in concepts]

        with self.engine.connect() as conn:
            # Find other messages with shared concepts
            shared_concepts_query = text(
                """
                SELECT DISTINCT 
                    mc.message_id,
                    mc.concept,
                    COUNT(*) as shared_count,
                    STRING_AGG(mc.concept, ', ') as shared_concepts
                FROM message_concepts mc
                WHERE mc.concept = ANY(:concepts) 
                  AND mc.message_id != :message_id
                GROUP BY mc.message_id, mc.concept
                HAVING COUNT(*) >= 1
                ORDER BY shared_count DESC
                LIMIT 15
            """
            )

            result = conn.execute(
                shared_concepts_query,
                {"concepts": concept_names, "message_id": message_id},
            )

            for row in result:
                strength = min(1.0, row.shared_count / len(concept_names))  # Normalize

                conceptual_links.append(
                    {
                        "target_message_id": str(row.message_id),
                        "link_type": "conceptual",
                        "strength": strength,
                        "reason": f"Shared concepts: {row.shared_concepts}",
                        "meta": {
                            "shared_count": row.shared_count,
                            "shared_concepts": row.shared_concepts.split(", "),
                        },
                    }
                )

        return conceptual_links

    async def _find_temporal_links(self, message_id: str) -> List[Dict]:
        """Find temporally related messages (same conversation, recent messages)"""
        temporal_links = []

        with self.engine.connect() as conn:
            # Same conversation links
            conversation_query = text(
                """
                SELECT 
                    other.id as other_message_id,
                    other.content,
                    other.created_at,
                    ABS(EXTRACT(EPOCH FROM (other.created_at - current.created_at))) as time_diff_seconds
                FROM messages current
                JOIN messages other ON current.conversation_id = other.conversation_id
                WHERE current.id = :message_id 
                  AND other.id != :message_id
                  AND ABS(EXTRACT(EPOCH FROM (other.created_at - current.created_at))) < 3600 -- Within 1 hour
                ORDER BY time_diff_seconds ASC
                LIMIT 5
            """
            )

            result = conn.execute(conversation_query, {"message_id": message_id})

            for row in result:
                # Strength decreases with time distance
                time_strength = max(0.3, 1.0 - (row.time_diff_seconds / 3600))

                temporal_links.append(
                    {
                        "target_message_id": str(row.other_message_id),
                        "link_type": "temporal",
                        "strength": time_strength,
                        "reason": f"Same conversation, {int(row.time_diff_seconds/60)} minutes apart",
                        "meta": {
                            "time_diff_seconds": row.time_diff_seconds,
                            "target_content": row.content[:200],
                        },
                    }
                )

        return temporal_links

    async def _store_message_concepts(self, message_id: str, concepts: List[Dict]):
        """Store extracted concepts in database"""
        if not concepts:
            return

        with self.engine.connect() as conn:
            for concept in concepts:
                conn.execute(
                    text(
                        """
                    INSERT INTO message_concepts 
                    (message_id, concept, concept_type, confidence, context, created_at)
                    VALUES (:message_id, :concept, :concept_type, :confidence, :context, NOW())
                """
                    ),
                    {
                        "message_id": message_id,
                        "concept": concept["concept"],
                        "concept_type": concept.get("type", "unknown"),
                        "confidence": concept.get("confidence", 0.5),
                        "context": concept.get("context", "")[:500],
                    },
                )

            conn.commit()

    async def _store_message_links(self, source_message_id: str, links: List[Dict]):
        """Store discovered links in database"""
        if not links:
            return

        with self.engine.connect() as conn:
            for link in links:
                try:
                    conn.execute(
                        text(
                            """
                        INSERT INTO message_links 
                        (source_message_id, target_message_id, link_type, strength, reason, meta, created_at)
                        VALUES (:source_id, :target_id, :link_type, :strength, :reason, :meta, NOW())
                        ON CONFLICT DO NOTHING
                    """
                        ),
                        {
                            "source_id": source_message_id,
                            "target_id": link["target_message_id"],
                            "link_type": link["link_type"],
                            "strength": link["strength"],
                            "reason": link["reason"],
                            "meta": json.dumps(link.get("meta", {})),
                        },
                    )
                except Exception as e:
                    print(f"⚠️ Failed to store link: {e}")
                    continue

            conn.commit()

    def _generate_link_suggestions(self, links: List[Dict]) -> List[str]:
        """Generate human-readable link suggestions"""
        if not links:
            return ["No connections found to existing messages."]

        suggestions = []

        # Group by link type
        by_type = defaultdict(list)
        for link in links:
            by_type[link["link_type"]].append(link)

        if by_type["semantic"]:
            high_semantic = [l for l in by_type["semantic"] if l["strength"] > 0.8]
            if high_semantic:
                suggestions.append(
                    f"🧠 Found {len(high_semantic)} highly similar messages"
                )

        if by_type["conceptual"]:
            strong_conceptual = [
                l for l in by_type["conceptual"] if l["strength"] > 0.6
            ]
            if strong_conceptual:
                suggestions.append(
                    f"🔗 Shares concepts with {len(strong_conceptual)} other messages"
                )

        if by_type["temporal"]:
            suggestions.append(
                f"⏰ Connected to {len(by_type['temporal'])} messages in conversation context"
            )

        return suggestions

    async def get_message_network(self, message_id: str, depth: int = 2) -> Dict:
        """Get the network of links around a message (like Obsidian graph)"""
        network = {"nodes": [], "edges": [], "center_message_id": message_id}

        visited = set()
        to_explore = [(message_id, 0)]  # (message_id, current_depth)

        with self.engine.connect() as conn:
            while to_explore and len(visited) < 50:  # Limit for performance
                current_id, current_depth = to_explore.pop(0)

                if current_id in visited or current_depth > depth:
                    continue

                visited.add(current_id)

                # Get message info
                message_query = text(
                    """
                    SELECT id, content, created_at, role
                    FROM messages 
                    WHERE id = :message_id
                """
                )

                message_result = conn.execute(message_query, {"message_id": current_id})
                message = message_result.fetchone()

                if message:
                    network["nodes"].append(
                        {
                            "id": str(message.id),
                            "content": (
                                message.content[:200] + "..."
                                if len(message.content) > 200
                                else message.content
                            ),
                            "role": message.role,
                            "created_at": message.created_at.isoformat(),
                            "depth": current_depth,
                            "is_center": current_id == message_id,
                        }
                    )

                # Get connected messages
                if current_depth < depth:
                    links_query = text(
                        """
                        SELECT 
                            target_message_id, link_type, strength, reason
                        FROM message_links 
                        WHERE source_message_id = :message_id
                           OR (bidirectional = true AND target_message_id = :message_id)
                        ORDER BY strength DESC
                        LIMIT 10
                    """
                    )

                    links_result = conn.execute(links_query, {"message_id": current_id})

                    for link in links_result:
                        target_id = str(link.target_message_id)

                        # Add edge
                        network["edges"].append(
                            {
                                "source": current_id,
                                "target": target_id,
                                "type": link.link_type,
                                "strength": link.strength,
                                "reason": link.reason,
                            }
                        )

                        # Add to exploration queue
                        if target_id not in visited:
                            to_explore.append((target_id, current_depth + 1))

        return network


# Integration with existing message creation endpoint
async def enhance_message_with_linking(message_id: str, content: str):
    """Function to call after message creation"""
    linker = IntelligentMessageLinker()

    try:
        # Run linking analysis in background
        analysis = await linker.analyze_new_message(message_id, content)

        print(f"🔗 Linking completed for message {message_id[:8]}")
        print(f"   📝 Extracted {len(analysis['extracted_concepts'])} concepts")
        print(f"   🧠 Found {len(analysis['semantic_links'])} semantic links")
        print(f"   🎯 Found {len(analysis['conceptual_links'])} conceptual links")
        print(f"   ⏰ Found {len(analysis['temporal_links'])} temporal links")

        return analysis

    except Exception as e:
        print(f"❌ Message linking failed: {e}")
        return None
