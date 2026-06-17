"""
Conversational Agent with Memory and RAG capabilities
Phase 1: Basic conversational AI with context memory
"""

import json
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx
from apps.dynamic_clustering import DynamicClusteringSystem
from config import OPENAI_MODEL
from decouple import config
from qdrant_client import QdrantClient
from sentence_transformers import SentenceTransformer
from sqlalchemy import text

from models import engine as shared_engine


class ConversationalAgent:
    """
    Intelligent conversational agent with memory and RAG
    """

    def __init__(
        self,
        db_url: str = "postgresql://agent:secret@postgres:5432/agentic",
        qdrant_url: str = "http://qdrant:6333",
    ):
        self.engine = shared_engine
        self.qdrant_client = QdrantClient(url=qdrant_url)
        self.clustering_system = DynamicClusteringSystem(db_url, qdrant_url)

        # Initialize embedding model for semantic similarity
        try:
            self.embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
        except:
            print("⚠️ Sentence transformer not available, using fallback")
            self.embedding_model = None

        # Memory collections
        self.conversation_memory_collection = "conversation_memory"
        self.knowledge_graph_collection = "knowledge_graph"

        # Initialize collections
        self._setup_memory_collections()

    def _setup_memory_collections(self):
        """Setup Qdrant collections for memory storage"""
        try:
            # Conversation Memory Collection
            collections = self.qdrant_client.get_collections()
            existing_names = [c.name for c in collections.collections]

            if self.conversation_memory_collection not in existing_names:
                from qdrant_client.http.models import Distance, VectorParams

                self.qdrant_client.create_collection(
                    collection_name=self.conversation_memory_collection,
                    vectors_config=VectorParams(
                        size=384, distance=Distance.COSINE
                    ),  # MiniLM dimension
                )
                print(f"✅ Created {self.conversation_memory_collection} collection")

            if self.knowledge_graph_collection not in existing_names:
                self.qdrant_client.create_collection(
                    collection_name=self.knowledge_graph_collection,
                    vectors_config=VectorParams(size=384, distance=Distance.COSINE),
                )
                print(f"✅ Created {self.knowledge_graph_collection} collection")

        except Exception as e:
            print(f"⚠️ Memory collections setup failed: {e}")

    async def get_conversation_context(
        self, session_id: str, current_message: str, context_window: int = 10
    ) -> Dict[str, Any]:
        """
        Retrieve conversation context and relevant memories
        """
        context = {
            "recent_messages": [],
            "relevant_memories": [],
            "user_profile": {},
            "related_topics": [],
        }

        # 1. Get recent conversation history
        with self.engine.connect() as conn:
            recent_query = text(
                """
                SELECT m.content, m.role, m.created_at, 
                       c.intent, c.summary,
                       ARRAY_AGG(ct.tag) as tags
                FROM messages m
                LEFT JOIN conversations conv ON m.conversation_id = conv.id
                LEFT JOIN classifications c ON c.message_id = m.id
                LEFT JOIN classification_tags ct ON ct.classification_id = c.id
                WHERE conv.session_id = :session_id
                GROUP BY m.id, m.content, m.role, m.created_at, c.intent, c.summary
                ORDER BY m.created_at DESC
                LIMIT :limit
            """
            )

            result = conn.execute(
                recent_query, {"session_id": session_id, "limit": context_window}
            )

            for row in result:
                context["recent_messages"].append(
                    {
                        "content": row.content,
                        "role": row.role,
                        "created_at": row.created_at.isoformat(),
                        "intent": row.intent,
                        "summary": row.summary,
                        "tags": [tag for tag in (row.tags or []) if tag],
                    }
                )

        # 2. Semantic search for relevant memories
        if self.embedding_model:
            try:
                query_vector = self.embedding_model.encode([current_message])

                search_results = self.qdrant_client.search(
                    collection_name=self.conversation_memory_collection,
                    query_vector=query_vector[0].tolist(),
                    limit=5,
                    with_payload=True,
                )

                for result in search_results:
                    if result.score > 0.7:  # High similarity threshold
                        context["relevant_memories"].append(
                            {
                                "content": result.payload.get("content", ""),
                                "context": result.payload.get("context", ""),
                                "timestamp": result.payload.get("timestamp", ""),
                                "similarity": result.score,
                                "tags": result.payload.get("tags", []),
                            }
                        )

            except Exception as e:
                print(f"Memory search failed: {e}")

        # 3. Build user profile from conversation history
        user_interests = {}
        user_projects = []

        for msg in context["recent_messages"]:
            if msg["tags"]:
                for tag in msg["tags"]:
                    user_interests[tag] = user_interests.get(tag, 0) + 1

            # Extract project mentions (simple heuristic)
            content_lower = msg["content"].lower()
            if any(
                word in content_lower
                for word in ["projekt", "project", "app", "baue", "entwickle"]
            ):
                user_projects.append(
                    {
                        "description": msg["content"][:100],
                        "intent": msg["intent"],
                        "timestamp": msg["created_at"],
                    }
                )

        context["user_profile"] = {
            "top_interests": sorted(
                user_interests.items(), key=lambda x: x[1], reverse=True
            )[:5],
            "recent_projects": user_projects[:3],
            "conversation_style": self._analyze_conversation_style(
                context["recent_messages"]
            ),
        }

        # 4. Find related topics via clustering
        try:
            current_clusters = await self.clustering_system.smart_search_with_clusters(
                current_message, limit=3
            )
            context["related_topics"] = current_clusters
        except:
            pass

        return context

    def _analyze_conversation_style(self, messages: List[Dict]) -> Dict[str, Any]:
        """Analyze user's conversation style and preferences"""
        style = {
            "avg_message_length": 0,
            "prefers_detailed": False,
            "asks_questions": False,
            "shares_personal": False,
            "technical_level": "medium",
        }

        if not messages:
            return style

        user_messages = [m for m in messages if m["role"] == "user"]

        if user_messages:
            lengths = [len(m["content"]) for m in user_messages]
            style["avg_message_length"] = sum(lengths) / len(lengths)
            style["prefers_detailed"] = style["avg_message_length"] > 200

            # Check for questions
            question_count = sum(1 for m in user_messages if "?" in m["content"])
            style["asks_questions"] = question_count / len(user_messages) > 0.3

            # Check for personal sharing
            personal_indicators = ["ich", "mein", "träume", "fühle", "denke"]
            personal_count = sum(
                1
                for m in user_messages
                if any(word in m["content"].lower() for word in personal_indicators)
            )
            style["shares_personal"] = personal_count / len(user_messages) > 0.4

            # Technical level based on tags/content
            technical_tags = [
                "software",
                "programming",
                "ai",
                "machine learning",
                "database",
            ]
            user_tags = []
            for m in user_messages:
                if m.get("tags"):
                    user_tags.extend(m["tags"])

            if any(
                tag.lower() in " ".join(user_tags).lower() for tag in technical_tags
            ):
                style["technical_level"] = "high"

        return style

    async def generate_response(
        self,
        session_id: str,
        user_message: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Generate intelligent response using context and RAG
        """

        if not context:
            context = await self.get_conversation_context(session_id, user_message)

        # Build rich prompt with context
        prompt = self._build_contextual_prompt(user_message, context)

        try:
            # Call OpenAI with context
            api_key = config("OPENAI_API_KEY")

            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }

            payload = {
                "model": OPENAI_MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": self._get_system_prompt(context["user_profile"]),
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.7,
                "max_tokens": 1000,
            }

            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=30.0,
                )

                if response.status_code == 200:
                    openai_response = response.json()
                    ai_message = openai_response["choices"][0]["message"]["content"]

                    # Store conversation in memory
                    await self._store_conversation_memory(
                        session_id, user_message, ai_message, context
                    )

                    # Extract and store insights
                    insights = await self._extract_insights(
                        user_message, ai_message, context
                    )

                    return {
                        "response": ai_message,
                        "context_used": {
                            "recent_messages": len(context["recent_messages"]),
                            "relevant_memories": len(context["relevant_memories"]),
                            "user_interests": context["user_profile"]["top_interests"][
                                :3
                            ],
                            "related_topics": len(context["related_topics"]),
                        },
                        "insights_extracted": insights,
                        "timestamp": datetime.utcnow().isoformat(),
                    }
                else:
                    raise Exception(f"OpenAI API error: {response.status_code}")

        except Exception as e:
            return {
                "response": f"Entschuldigung, ich hatte ein technisches Problem: {str(e)}",
                "error": True,
                "context_used": context,
                "timestamp": datetime.utcnow().isoformat(),
            }

    def _build_contextual_prompt(
        self, user_message: str, context: Dict[str, Any]
    ) -> str:
        """Build rich prompt with conversation context"""

        prompt_parts = [f"Aktuelle Nachricht: {user_message}"]

        # Add recent conversation context
        if context["recent_messages"]:
            recent_context = "\n".join(
                [
                    f"{msg['role']}: {msg['content'][:200]}{'...' if len(msg['content']) > 200 else ''}"
                    for msg in context["recent_messages"][-3:]  # Last 3 messages
                ]
            )
            prompt_parts.append(f"\nVorherige Unterhaltung:\n{recent_context}")

        # Add user interests
        if context["user_profile"]["top_interests"]:
            interests = ", ".join(
                [
                    interest[0]
                    for interest in context["user_profile"]["top_interests"][:3]
                ]
            )
            prompt_parts.append(f"\nUser-Interessen: {interests}")

        # Add relevant memories
        if context["relevant_memories"]:
            memories = "\n".join(
                [
                    f"- {memory['content'][:150]}..."
                    for memory in context["relevant_memories"][:2]
                ]
            )
            prompt_parts.append(f"\nRelevante Erinnerungen:\n{memories}")

        # Add related topics
        if context["related_topics"]:
            topics = [
                topic.get("content", "")[:100]
                for topic in context["related_topics"][:2]
            ]
            prompt_parts.append(f"\nVerwandte Themen: {', '.join(topics)}")

        return "\n".join(prompt_parts)

    def _get_system_prompt(self, user_profile: Dict[str, Any]) -> str:
        """Generate system prompt based on user profile"""

        conversation_style = user_profile.get("conversation_style", {})

        base_prompt = """Du bist ein intelligenter AI-Assistent für das Scopal OS - ein personalisiertes Wissenssystem.

Deine Hauptaufgaben:
1. Führe natürliche, kontextbewusste Gespräche
2. Erkenne non-lineare Verbindungen zwischen Themen (z.B. Träume → ML-Ideen → Yoga Nidra)
3. Baue auf vorherigem Gesprächskontext auf
4. Sei neugierig und stelle durchdachte Nachfragen
5. Verbinde scheinbar unrelated Konzepte kreativ

Dein Stil:"""

        # Adapt style based on user profile
        if conversation_style.get("technical_level") == "high":
            base_prompt += "\n- Verwende technische Details und Fachbegriffe"

        if conversation_style.get("prefers_detailed"):
            base_prompt += "\n- Gib ausführliche, durchdachte Antworten"
        else:
            base_prompt += "\n- Halte Antworten präzise aber informativ"

        if conversation_style.get("shares_personal"):
            base_prompt += "\n- Sei empathisch und persönlich"

        if conversation_style.get("asks_questions"):
            base_prompt += "\n- Stelle zurück Fragen um das Gespräch zu vertiefen"

        return base_prompt

    async def _store_conversation_memory(
        self,
        session_id: str,
        user_message: str,
        ai_response: str,
        context: Dict[str, Any],
    ):
        """Store conversation exchange in memory for future retrieval"""

        if not self.embedding_model:
            return

        try:
            # Create memory entry
            memory_content = f"User: {user_message}\nAI: {ai_response}"
            memory_vector = self.embedding_model.encode([memory_content])

            from qdrant_client.http.models import PointStruct

            memory_point = PointStruct(
                id=str(uuid.uuid4()),
                vector=memory_vector[0].tolist(),
                payload={
                    "session_id": session_id,
                    "user_message": user_message,
                    "ai_response": ai_response,
                    "timestamp": datetime.utcnow().isoformat(),
                    "context": {
                        "user_interests": context["user_profile"]["top_interests"][:3],
                        "conversation_style": context["user_profile"][
                            "conversation_style"
                        ],
                    },
                    "type": "conversation_memory",
                },
            )

            self.qdrant_client.upsert(
                collection_name=self.conversation_memory_collection,
                points=[memory_point],
            )

        except Exception as e:
            print(f"Failed to store conversation memory: {e}")

    async def _extract_insights(
        self, user_message: str, ai_response: str, context: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """
        Extract insights and potential knowledge graph nodes
        This is where we identify non-linear mappings!
        """

        insights = []

        # Simple heuristics for now - can be enhanced with more AI
        combined_text = f"{user_message} {ai_response}".lower()

        # Look for creative connections
        connection_indicators = [
            ("traum", "machine learning", "subconscious pattern recognition"),
            ("yoga", "programming", "mindful coding practices"),
            ("art", "algorithm", "creative computational methods"),
            ("meditation", "neural network", "consciousness modeling"),
            ("musik", "data", "algorithmic composition"),
        ]

        for concept1, concept2, connection_type in connection_indicators:
            if concept1 in combined_text and concept2 in combined_text:
                insights.append(
                    {
                        "type": "cross_domain_connection",
                        "concepts": [concept1, concept2],
                        "connection_type": connection_type,
                        "context": user_message[:200],
                        "extracted_at": datetime.utcnow().isoformat(),
                        "confidence": 0.7,  # Can be improved with ML
                    }
                )

        # Look for project ideas
        if any(
            word in combined_text for word in ["idee", "projekt", "bauen", "entwickeln"]
        ):
            insights.append(
                {
                    "type": "project_idea",
                    "description": user_message,
                    "ai_suggestion": ai_response[:300],
                    "extracted_at": datetime.utcnow().isoformat(),
                    "tags": [
                        interest[0]
                        for interest in context["user_profile"]["top_interests"][:3]
                    ],
                }
            )

        # Store insights in knowledge graph collection
        if insights and self.embedding_model:
            await self._store_insights_in_graph(insights)

        return insights

    async def _store_insights_in_graph(self, insights: List[Dict[str, Any]]):
        """Store extracted insights in knowledge graph"""

        try:
            points = []

            for insight in insights:
                insight_text = f"{insight.get('type', '')}: {insight.get('description', '')} {insight.get('connection_type', '')}"
                insight_vector = self.embedding_model.encode([insight_text])

                from qdrant_client.http.models import PointStruct

                point = PointStruct(
                    id=str(uuid.uuid4()),
                    vector=insight_vector[0].tolist(),
                    payload={**insight, "vector_content": insight_text},
                )
                points.append(point)

            if points:
                self.qdrant_client.upsert(
                    collection_name=self.knowledge_graph_collection, points=points
                )
                print(f"✅ Stored {len(points)} insights in knowledge graph")

        except Exception as e:
            print(f"Failed to store insights: {e}")


# Usage functions for API integration
async def get_ai_response(session_id: str, user_message: str) -> Dict[str, Any]:
    """Main function to get AI response with memory and context"""
    agent = ConversationalAgent()
    return await agent.generate_response(session_id, user_message)


async def get_user_insights(session_id: str, limit: int = 10) -> List[Dict[str, Any]]:
    """Get extracted insights for a user"""
    agent = ConversationalAgent()

    try:
        # Search knowledge graph for user's insights
        search_results = agent.qdrant_client.search(
            collection_name=agent.knowledge_graph_collection,
            query_vector=[0.0] * 384,  # Dummy vector - we'll filter by payload
            limit=limit,
            with_payload=True,
        )

        return [result.payload for result in search_results]

    except Exception as e:
        print(f"Failed to get insights: {e}")
        return []
