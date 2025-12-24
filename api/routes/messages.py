import asyncio
import json
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx
from apps.classifier import classify_text
from apps.conversational_agent import get_ai_response, get_user_insights
# Clustering imports - pgvector primary, qdrant fallback
def get_clustering_imports():
    from apps.simple_fast_clustering import cluster_with_pgvector
    from apps.dynamic_clustering import auto_cluster_update
    return cluster_with_pgvector, auto_cluster_update
from apps.intelligent_linker import (
    IntelligentMessageLinker,
    enhance_message_with_linking,
)
from decouple import config
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from models import (
    Classification,
    ClassificationTag,
    Conversation,
    Message,
    engine,
    get_db,
)
from schemas import ConversationResponse, MessageCreate, MessageResponse
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/messages")


async def process_classification(message_id: str, content: str):
    """Background task for classification"""
    from models import SessionLocal

    db = SessionLocal()
    try:
        # Get AI classification
        classification_data = await classify_text(content)

        # Store classification
        classification = Classification(
            message_id=uuid.UUID(message_id),
            intent=classification_data.get("intent", "unknown"),
            confidence=classification_data.get("confidence"),
            summary=classification_data.get("summary"),
        )
        db.add(classification)
        db.commit()
        db.refresh(classification)

        # Store tags
        for tag in classification_data.get("tags", []):
            tag_obj = ClassificationTag(classification_id=classification.id, tag=tag)
            db.add(tag_obj)

        db.commit()
        print(f"Classification completed for message {message_id}")

    except Exception as e:
        print(f"Classification processing error: {e}")
        db.rollback()
    finally:
        db.close()


async def extract_insights_with_gpt(
    messages_data: List[Dict], all_tags: List[str]
) -> List[Dict]:
    """
    GPT-powered insight extraction - much more flexible than hard-coded patterns
    """

    if not messages_data:
        return []

    # Prepare data for GPT analysis
    conversation_summary = prepare_conversation_for_analysis(messages_data, all_tags)

    try:
        insights = await call_gpt_for_insights(conversation_summary)
        return format_insights(insights)
    except Exception as e:
        print(f"❌ GPT insight extraction failed: {e}")
        # Fallback to basic pattern recognition
        return extract_basic_insights(messages_data, all_tags)


def prepare_conversation_for_analysis(
    messages_data: List[Dict], all_tags: List[str]
) -> Dict:
    """Prepare conversation data for GPT analysis"""

    # Get recent messages (last 10)
    recent_messages = messages_data[:10]

    # Extract key themes from content
    content_themes = []
    for msg in recent_messages:
        content = msg.get("content", "")
        intent = msg.get("intent", "")

        if content and len(content) > 20:
            content_themes.append(
                {
                    "content": content[:200],  # Truncate for token efficiency
                    "intent": intent,
                    "tags": msg.get("tags", [])[:5],  # Limit tags
                }
            )

    # Frequency analysis of tags
    from collections import Counter

    tag_frequency = Counter(all_tags)
    top_tags = [
        {"tag": tag, "count": count} for tag, count in tag_frequency.most_common(15)
    ]

    return {
        "message_count": len(messages_data),
        "content_themes": content_themes,
        "top_tags": top_tags,
        "unique_tag_count": len(set(all_tags)),
    }


async def call_gpt_for_insights(conversation_summary: Dict) -> List[Dict]:
    """Call GPT to extract insights from conversation data"""

    api_key = config("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY not found")

    # Build intelligent prompt
    prompt = build_insight_prompt(conversation_summary)

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": "gpt-4",  # Use GPT-4 for better reasoning
        "messages": [
            {"role": "system", "content": get_insight_system_prompt()},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.7,  # Creative but focused
        "max_tokens": 1000,
    }

    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://api.openai.com/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=30.0,
        )

        if response.status_code != 200:
            raise Exception(
                f"OpenAI API error: {response.status_code} - {response.text}"
            )

        result = response.json()
        content = result["choices"][0]["message"]["content"]

        # Parse JSON response
        try:
            insights = json.loads(content)
            return (
                insights if isinstance(insights, list) else insights.get("insights", [])
            )
        except json.JSONDecodeError:
            print(f"⚠️ Could not parse GPT response as JSON: {content[:200]}")
            return []


def get_insight_system_prompt() -> str:
    """System prompt for insight extraction"""
    return """Du bist ein intelligenter Knowledge-Analyst, der überraschende Verbindungen und tiefe Einsichten in Gesprächen findet.

Deine Aufgaben:
1. Finde unerwartete Verbindungen zwischen scheinbar unzusammenhängenden Konzepten
2. Erkenne wiederkehrende Themen und Muster
3. Identifiziere tiefere Bedeutungsebenen und Metaphern
4. Entdecke potentielle Erkenntnisse und Aha-Momente

Antworte IMMER als valides JSON Array mit Objekten im Format:
{
  "type": "cross_domain_connection" | "recurring_theme" | "deep_insight" | "metaphorical_connection",
  "concepts": ["konzept1", "konzept2"],
  "connection_type": "kurze beschreibung der verbindung",
  "description": "detaillierte erklärung der erkenntnis",
  "confidence": 0.1-1.0,
  "evidence": "textuelle belege aus dem gespräch"
}

Sei kreativ aber präzise. Finde auch subtile Verbindungen!"""


def build_insight_prompt(conversation_summary: Dict) -> str:
    """Build the analysis prompt for GPT"""

    themes_text = "\n".join(
        [
            f"- {theme['intent']}: {theme['content'][:100]}... (Tags: {', '.join(theme['tags'][:3])})"
            for theme in conversation_summary["content_themes"][:5]
        ]
    )

    tags_text = ", ".join(
        [
            f"{tag['tag']}({tag['count']})"
            for tag in conversation_summary["top_tags"][:10]
        ]
    )

    prompt = f"""Analysiere diese Gesprächsdaten und finde interessante Einsichten:

📊 Übersicht:
- {conversation_summary['message_count']} Nachrichten
- {conversation_summary['unique_tag_count']} einzigartige Tags

🎯 Hauptthemen:
{themes_text}

🏷️ Häufige Tags:
{tags_text}

Finde besonders:
1. Überraschende Verbindungen zwischen verschiedenen Domänen
2. Wiederkehrende Muster die nicht offensichtlich sind  
3. Tiefere psychologische/philosophische Bedeutungen
4. Metaphorische Verbindungen zwischen Konzepten
5. Potentielle Erkenntnisse für persönliche Entwicklung

Antworte als JSON Array mit mindestens 3-7 Insights."""

    return prompt


def format_insights(raw_insights: List[Dict]) -> List[Dict]:
    """Format and validate insights from GPT"""

    formatted_insights = []

    for insight in raw_insights:
        try:
            # Validate and format insight
            formatted_insight = {
                "type": insight.get("type", "unknown_insight"),
                "concepts": insight.get("concepts", [])[:2],  # Limit to 2 concepts
                "connection_type": insight.get("connection_type", "")[
                    :100
                ],  # Limit length
                "description": insight.get("description", "")[:500],  # Limit length
                "confidence": float(insight.get("confidence", 0.5)),
                "evidence": insight.get("evidence", "")[:200],  # Limit length
                "extracted_at": datetime.utcnow().isoformat(),
                "method": "gpt_powered",
            }

            # Only include insights with meaningful content
            if (
                formatted_insight["concepts"]
                and len(formatted_insight["concepts"]) >= 2
                and formatted_insight["connection_type"]
            ):
                formatted_insights.append(formatted_insight)

        except Exception as e:
            print(f"⚠️ Error formatting insight: {e}")
            continue

    return formatted_insights


def extract_basic_insights(
    messages_data: List[Dict], all_tags: List[str]
) -> List[Dict]:
    """Fallback: Basic insight extraction when GPT fails"""

    insights = []

    # Basic theme detection
    from collections import Counter

    tag_counter = Counter(all_tags)

    if len(tag_counter) > 3:
        top_topics = tag_counter.most_common(5)
        insights.append(
            {
                "type": "topic_frequency",
                "concepts": [topic for topic, _ in top_topics[:2]],
                "connection_type": "recurring themes",
                "description": f"Diese Themen kommen häufig vor: {', '.join([t[0] for t in top_topics[:3]])}",
                "confidence": 0.6,
                "evidence": f"Basiert auf {len(all_tags)} Tags",
                "extracted_at": datetime.utcnow().isoformat(),
                "method": "fallback",
            }
        )

    # Basic project detection
    project_keywords = [
        "projekt",
        "project",
        "bauen",
        "build",
        "entwickeln",
        "develop",
        "idee",
        "idea",
    ]

    for msg in messages_data[:5]:  # Check recent messages
        content_lower = msg.get("content", "").lower()
        if any(keyword in content_lower for keyword in project_keywords):
            insights.append(
                {
                    "type": "project_idea",
                    "concepts": ["project", msg.get("intent", "unknown")],
                    "connection_type": "actionable idea",
                    "description": msg.get("content", "")[:200],
                    "confidence": 0.7,
                    "evidence": "Projekt-Sprache erkannt",
                    "extracted_at": datetime.utcnow().isoformat(),
                    "method": "fallback",
                }
            )
            break  # Only one project insight in fallback

    return insights


def extract_insights_from_messages(
    messages_data: List[Dict], all_tags: List[str]
) -> List[Dict]:
    """
    Main insight extraction function - now GPT-powered!
    """
    import asyncio

    try:
        # Use GPT for intelligent insight extraction
        loop = asyncio.get_event_loop()
        return loop.run_until_complete(
            extract_insights_with_gpt(messages_data, all_tags)
        )
    except Exception as e:
        print(f"❌ GPT insight extraction failed: {e}")
        # Fallback to basic pattern recognition
        return extract_basic_insights(messages_data, all_tags)


def generate_markdown_knowledge_doc(messages, insights, session_id):
    """Generate a markdown document with extracted knowledge"""

    doc_lines = [
        f"# 🧠 Knowledge Extract: Session {session_id[-8:]}",
        f"*Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC*",
        "",
        "## ✨ Key Insights & Connections",
        "",
    ]

    # Add insights by type
    connection_insights = [
        i for i in insights if i.get("type") == "cross_domain_connection"
    ]
    project_insights = [i for i in insights if i.get("type") == "project_idea"]
    other_insights = [
        i
        for i in insights
        if i.get("type") not in ["cross_domain_connection", "project_idea"]
    ]

    if connection_insights:
        doc_lines.extend(["### 🔗 Non-Linear Connections", ""])
        for insight in connection_insights:
            concepts = insight.get("concepts", [])
            connection = insight.get("connection_type", "")
            doc_lines.extend(
                [
                    f"**{concepts[0].title()} ↔ {concepts[1].title()}**",
                    f"- Connection: {connection}",
                    f"- Context: {insight.get('context', '')[:150]}...",
                    "",
                ]
            )

    if project_insights:
        doc_lines.extend(["### 💡 Project Ideas", ""])
        for insight in project_insights[:5]:
            doc_lines.extend(
                [
                    f"**{insight.get('intent', 'Project').title()}**",
                    f"- Description: {insight.get('description', '')[:200]}...",
                    f"- Tags: {', '.join(insight.get('tags', [])[:3])}",
                    "",
                ]
            )

    # Add conversation summary
    doc_lines.extend(["## 📊 Conversation Overview", ""])

    user_messages = [m for m in messages if m["role"] == "user"]
    ai_messages = [m for m in messages if m["role"] == "assistant"]

    doc_lines.extend(
        [
            f"- **Total Messages**: {len(messages)}",
            f"- **User Messages**: {len(user_messages)}",
            f"- **AI Responses**: {len(ai_messages)}",
            f"- **Insights Extracted**: {len(insights)}",
            f"- **Session ID**: `{session_id}`",
            "",
            "---",
            f"*This knowledge extract was automatically generated by Scopal OS*",
        ]
    )

    return "\n".join(doc_lines)


def generate_json_knowledge_doc(messages, insights, session_id):
    """Generate a structured JSON knowledge document"""

    return {
        "metadata": {
            "session_id": session_id,
            "generated_at": datetime.utcnow().isoformat(),
            "message_count": len(messages),
            "insight_count": len(insights),
        },
        "insights": {
            "cross_domain_connections": [
                i for i in insights if i.get("type") == "cross_domain_connection"
            ],
            "project_ideas": [i for i in insights if i.get("type") == "project_idea"],
            "other_insights": [
                i
                for i in insights
                if i.get("type") not in ["cross_domain_connection", "project_idea"]
            ],
        },
        "conversation_summary": {
            "total_messages": len(messages),
            "user_messages": len([m for m in messages if m["role"] == "user"]),
            "ai_responses": len([m for m in messages if m["role"] == "assistant"]),
            "date_range": {
                "first_message": (
                    messages[0]["created_at"].isoformat() if messages else None
                ),
                "last_message": (
                    messages[-1]["created_at"].isoformat() if messages else None
                ),
            },
        },
        "messages": [
            {
                "role": msg["role"],
                "content": (
                    msg["content"][:200] + "..."
                    if len(msg["content"]) > 200
                    else msg["content"]
                ),
                "timestamp": (
                    msg["created_at"].isoformat() if msg["created_at"] else None
                ),
                "intent": msg.get("intent"),
                "tags": msg.get("tags", [])[:5],
            }
            for msg in messages
        ],
    }


@router.post("", response_model=dict)
async def create_message(
    message: MessageCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Create new message and trigger classification"""

    # Find or create conversation
    conversation = (
        db.query(Conversation)
        .filter(Conversation.session_id == message.session_id)
        .first()
    )

    if not conversation:
        conversation = Conversation(
            session_id=message.session_id, title="New Conversation"
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    # Create message
    db_message = Message(
        conversation_id=conversation.id,
        role=message.role,
        content=message.content,
        message_type=message.message_type,
        meta=message.meta,
    )
    db.add(db_message)
    db.commit()
    db.refresh(db_message)

    # Trigger async classification (FIXED: use background_tasks instead of asyncio.create_task)
    background_tasks.add_task(process_classification, str(db_message.id), message.content)

    # Trigger analytics update in background - use pgvector clustering
    def run_pgvector_clustering():
        try:
            cluster_with_pgvector, auto_cluster_update = get_clustering_imports()
            # Use pgvector clustering first, fallback to qdrant if needed
            result = asyncio.run(cluster_with_pgvector())
            print(f"✅ pgvector clustering completed: {result.get('cluster_count', 0)} clusters")
            return result
        except Exception as e:
            print(f"⚠️ pgvector clustering failed: {e}, trying fallback...")
            # Fallback to legacy qdrant system if pgvector fails
            try:
                cluster_with_pgvector, auto_cluster_update = get_clustering_imports()
                return asyncio.run(auto_cluster_update())
            except Exception as e2:
                print(f"❌ Both clustering methods failed: {e2}")

    background_tasks.add_task(run_pgvector_clustering)

    return {
        "success": True,
        "message_id": str(db_message.id),
        "conversation_id": str(conversation.id),
        "content": db_message.content,
        "created_at": db_message.created_at,
        "analytics_update": "triggered",
    }


@router.post("/extract-knowledge")
async def extract_knowledge_from_conversation(
    session_id: str = Query(..., description="Session to extract knowledge from"),
    format_type: str = Query(
        "markdown", regex="^(markdown|json)$", description="Output format"
    ),
):
    """
    Extract knowledge and insights from a conversation as a standalone document
    """
    try:
        # Get conversation with all messages
        with engine.connect() as conn:
            conv_query = text(
                """
                SELECT m.content, m.role, m.created_at, m.meta,
                       c.intent, c.summary,
                       ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') as tags
                FROM messages m
                LEFT JOIN conversations conv ON m.conversation_id = conv.id
                LEFT JOIN classifications c ON c.message_id = m.id
                LEFT JOIN classification_tags ct ON ct.classification_id = c.id
                WHERE conv.session_id = :session_id
                GROUP BY m.id, m.content, m.role, m.created_at, m.meta, c.intent, c.summary
                ORDER BY m.created_at ASC
            """
            )

            result = conn.execute(conv_query, {"session_id": session_id})
            messages = []

            for row in result:
                messages.append(
                    {
                        "content": row.content,
                        "role": row.role,
                        "created_at": row.created_at,
                        "meta": row.meta or {},
                        "intent": row.intent,
                        "summary": row.summary,
                        "tags": [tag for tag in (row.tags or []) if tag],
                    }
                )

        if not messages:
            raise HTTPException(status_code=404, detail="No conversation found")

        # Get insights
        user_messages = [msg for msg in messages if msg["role"] == "user"]
        all_tags = []
        for msg in user_messages:
            all_tags.extend(msg.get("tags", []))

        insights = extract_insights_from_messages(user_messages, all_tags)

        # Generate knowledge document
        if format_type == "markdown":
            knowledge_doc = generate_markdown_knowledge_doc(
                messages, insights, session_id
            )
        else:  # json
            knowledge_doc = generate_json_knowledge_doc(messages, insights, session_id)

        return {
            "session_id": session_id,
            "format": format_type,
            "document": knowledge_doc,
            "extracted_at": datetime.utcnow().isoformat(),
            "message_count": len(messages),
            "insight_count": len(insights),
        }

    except Exception as e:
        print(f"Knowledge extraction error: {e}")
        import traceback

        traceback.print_exc()
        raise HTTPException(
            status_code=500, detail=f"Knowledge extraction failed: {str(e)}"
        )


@router.get("/insights/{session_id}")
async def get_session_insights(
    session_id: str,
    limit: int = Query(10, ge=1, le=50, description="Maximum number of insights"),
):
    """
    Get extracted insights and non-linear connections for a session
    """
    try:
        insights = []

        # Get conversation data
        with engine.connect() as conn:
            # Get all messages with classifications for this session
            insight_query = text(
                """
                SELECT 
                    m.content,
                    m.role,
                    m.created_at,
                    c.intent,
                    c.summary,
                    ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') as tags
                FROM messages m
                LEFT JOIN conversations conv ON m.conversation_id = conv.id
                LEFT JOIN classifications c ON c.message_id = m.id
                LEFT JOIN classification_tags ct ON ct.classification_id = c.id
                WHERE conv.session_id = :session_id
                  AND m.role = 'user'
                  AND m.content IS NOT NULL
                GROUP BY m.id, m.content, m.role, m.created_at, c.intent, c.summary
                ORDER BY m.created_at DESC
                LIMIT :limit
            """
            )

            result = conn.execute(
                insight_query,
                {"session_id": session_id, "limit": limit * 2},  # Get more to analyze
            )

            messages_data = []
            all_tags = []

            for row in result:
                tags = [tag for tag in (row.tags or []) if tag and tag.strip()]
                all_tags.extend(tags)

                messages_data.append(
                    {
                        "content": row.content,
                        "intent": row.intent,
                        "summary": row.summary,
                        "tags": tags,
                        "created_at": row.created_at,
                    }
                )

        # Generate insights from the data
        insights = extract_insights_from_messages(messages_data, all_tags)

        return {
            "session_id": session_id,
            "insights": insights[:limit],
            "insight_count": len(insights),
            "timestamp": datetime.utcnow().isoformat(),
            "total_messages_analyzed": len(messages_data),
        }

    except Exception as e:
        print(f"Insight extraction error: {e}")
        import traceback

        traceback.print_exc()

        return {
            "session_id": session_id,
            "insights": [],
            "insight_count": 0,
            "timestamp": datetime.utcnow().isoformat(),
            "error": str(e),
        }


@router.get("/links/{message_id}")
async def get_message_links(
    message_id: str,
    include_network: bool = Query(False, description="Include full network graph"),
    depth: int = Query(2, ge=1, le=3, description="Network depth for graph"),
):
    """Get all links for a specific message"""

    try:
        with engine.connect() as conn:
            # Get direct links
            links_query = text(
                """
                SELECT 
                    ml.id,
                    ml.target_message_id,
                    ml.link_type,
                    ml.strength,
                    ml.reason,
                    ml.bidirectional,
                    ml.created_by,
                    ml.meta,
                    target_msg.content as target_content,
                    target_msg.created_at as target_created_at,
                    target_msg.role as target_role
                FROM message_links ml
                JOIN messages target_msg ON ml.target_message_id = target_msg.id
                WHERE ml.source_message_id = :message_id
                   OR (ml.bidirectional = true AND ml.target_message_id = :message_id)
                ORDER BY ml.strength DESC
            """
            )

            result = conn.execute(links_query, {"message_id": message_id})

            links = []
            for row in result:
                links.append(
                    {
                        "link_id": str(row.id),
                        "target_message_id": str(row.target_message_id),
                        "link_type": row.link_type,
                        "strength": row.strength,
                        "reason": row.reason,
                        "bidirectional": row.bidirectional,
                        "created_by": row.created_by,
                        "target_preview": (
                            row.target_content[:150] + "..."
                            if len(row.target_content) > 150
                            else row.target_content
                        ),
                        "target_role": row.target_role,
                        "target_created_at": row.target_created_at.isoformat(),
                        "meta": row.meta,
                    }
                )

            response_data = {
                "message_id": message_id,
                "links": links,
                "link_count": len(links),
            }

            # Include network graph if requested
            if include_network:
                from apps.intelligent_linker import IntelligentMessageLinker

                linker = IntelligentMessageLinker()
                network = await linker.get_message_network(message_id, depth)
                response_data["network"] = network

            return response_data

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get links: {str(e)}")


@router.post("/links")
async def create_manual_link(
    source_message_id: str = Query(..., description="Source message ID"),
    target_message_id: str = Query(..., description="Target message ID"),
    link_type: str = Query("manual", description="Type of link"),
    reason: str = Query(None, description="Reason for linking"),
    strength: float = Query(0.8, ge=0.0, le=1.0, description="Link strength"),
):
    """Create manual link between messages"""

    try:
        link_id = str(uuid.uuid4())

        with engine.connect() as conn:
            # Verify both messages exist
            verify_query = text(
                """
                SELECT COUNT(*) FROM messages 
                WHERE id IN (:source_id, :target_id)
            """
            )

            count = conn.execute(
                verify_query,
                {"source_id": source_message_id, "target_id": target_message_id},
            ).scalar()

            if count != 2:
                raise HTTPException(
                    status_code=404, detail="One or both messages not found"
                )

            # Create manual link
            conn.execute(
                text(
                    """
                INSERT INTO message_links 
                (id, source_message_id, target_message_id, link_type, strength, reason, created_by, created_at)
                VALUES (:link_id, :source_id, :target_id, :link_type, :strength, :reason, 'user', NOW())
            """
                ),
                {
                    "link_id": link_id,
                    "source_id": source_message_id,
                    "target_id": target_message_id,
                    "link_type": link_type,
                    "strength": strength,
                    "reason": reason or f"Manual {link_type} link",
                },
            )

            conn.commit()

        return {
            "link_id": link_id,
            "source_message_id": source_message_id,
            "target_message_id": target_message_id,
            "link_type": link_type,
            "strength": strength,
            "created": "success",
        }

    except HTTPException:
        # Re-raise HTTP exceptions (like 404)
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create link: {str(e)}")


@router.delete("/links/{link_id}")
async def delete_message_link(link_id: str):
    """Delete a message link"""

    try:
        with engine.connect() as conn:
            result = conn.execute(
                text(
                    """
                DELETE FROM message_links 
                WHERE id = :link_id
                RETURNING id
            """
                ),
                {"link_id": link_id},
            )

            if result.rowcount == 0:
                raise HTTPException(status_code=404, detail="Link not found")

            conn.commit()

        return {"deleted": link_id, "status": "success"}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete link: {str(e)}")


@router.get("/network/{message_id}")
async def get_message_network_graph(
    message_id: str,
    depth: int = Query(2, ge=1, le=4, description="Network traversal depth"),
    min_strength: float = Query(
        0.3, ge=0.0, le=1.0, description="Minimum link strength"
    ),
):
    """Get network graph for message (Obsidian-style)"""

    try:
        from apps.intelligent_linker import IntelligentMessageLinker

        linker = IntelligentMessageLinker()
        network = await linker.get_message_network(message_id, depth)

        # Filter by minimum strength
        filtered_edges = [
            edge for edge in network["edges"] if edge["strength"] >= min_strength
        ]

        # Remove nodes that have no connections after filtering
        connected_node_ids = set()
        for edge in filtered_edges:
            connected_node_ids.add(edge["source"])
            connected_node_ids.add(edge["target"])

        filtered_nodes = [
            node
            for node in network["nodes"]
            if node["id"] in connected_node_ids or node["is_center"]
        ]

        return {
            "center_message_id": message_id,
            "nodes": filtered_nodes,
            "edges": filtered_edges,
            "stats": {
                "total_nodes": len(filtered_nodes),
                "total_edges": len(filtered_edges),
                "depth": depth,
                "min_strength": min_strength,
            },
        }

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to generate network: {str(e)}"
        )


@router.get("/concepts/{message_id}")
async def get_message_concepts(message_id: str):
    """Get extracted concepts for a message"""

    try:
        with engine.connect() as conn:
            concepts_query = text(
                """
                SELECT concept, concept_type, confidence, context, created_at
                FROM message_concepts 
                WHERE message_id = :message_id
                ORDER BY confidence DESC, concept
            """
            )

            result = conn.execute(concepts_query, {"message_id": message_id})

            concepts = []
            for row in result:
                concepts.append(
                    {
                        "concept": row.concept,
                        "type": row.concept_type,
                        "confidence": row.confidence,
                        "context": row.context,
                        "created_at": row.created_at.isoformat(),
                    }
                )

            return {
                "message_id": message_id,
                "concepts": concepts,
                "concept_count": len(concepts),
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get concepts: {str(e)}")


@router.get("/similar/{message_id}")
async def find_similar_messages(
    message_id: str,
    limit: int = Query(10, ge=1, le=50, description="Maximum results"),
    min_similarity: float = Query(
        0.5, ge=0.0, le=1.0, description="Minimum similarity score"
    ),
    include_content: bool = Query(False, description="Include full message content"),
):
    """Find messages similar to the given message"""

    try:
        # Get the message content first
        with engine.connect() as conn:
            message_query = text(
                """
                SELECT content FROM messages WHERE id = :message_id
            """
            )

            result = conn.execute(message_query, {"message_id": message_id})
            message = result.fetchone()

            if not message:
                raise HTTPException(status_code=404, detail="Message not found")

        # Use the intelligent linker to find semantic links
        from apps.intelligent_linker import IntelligentMessageLinker

        linker = IntelligentMessageLinker()
        semantic_links = await linker._find_semantic_links(message_id, message.content)

        # Filter and format results
        similar_messages = []
        for link in semantic_links:
            if link["strength"] >= min_similarity:
                message_data = {
                    "message_id": link["target_message_id"],
                    "similarity_score": link["strength"],
                    "link_reason": link["reason"],
                }

                if include_content:
                    message_data["content"] = link["meta"].get("matched_content", "")
                else:
                    content_preview = link["meta"].get("matched_content", "")
                    message_data["content_preview"] = (
                        content_preview[:200] + "..."
                        if len(content_preview) > 200
                        else content_preview
                    )

                similar_messages.append(message_data)

        # Sort by similarity and limit
        similar_messages.sort(key=lambda x: x["similarity_score"], reverse=True)
        similar_messages = similar_messages[:limit]

        return {
            "source_message_id": message_id,
            "similar_messages": similar_messages,
            "result_count": len(similar_messages),
            "min_similarity": min_similarity,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to find similar messages: {str(e)}"
        )


@router.post("/analyze-links/{session_id}")
async def analyze_all_session_links(
    session_id: str,
    background_tasks: BackgroundTasks,
    force_relink: bool = Query(
        False, description="Force re-analysis of existing links"
    ),
):
    """Analyze and create links for all messages in a session"""

    async def analyze_session_linking():
        try:
            from apps.intelligent_linker import IntelligentMessageLinker

            linker = IntelligentMessageLinker()

            with engine.connect() as conn:
                # Get all user messages in session
                messages_query = text(
                    """
                    SELECT m.id, m.content 
                    FROM messages m
                    JOIN conversations c ON m.conversation_id = c.id
                    WHERE c.session_id = :session_id 
                      AND m.role = 'user'
                      AND LENGTH(m.content) > 20
                    ORDER BY m.created_at ASC
                """
                )

                result = conn.execute(messages_query, {"session_id": session_id})
                messages = result.fetchall()

                print(
                    f"🔗 Analyzing links for {len(messages)} messages in session {session_id}"
                )

                total_links_created = 0

                for i, message in enumerate(messages, 1):
                    try:
                        print(
                            f"   Processing {i}/{len(messages)}: {str(message.id)[:8]}"
                        )

                        # Skip if already has links (unless force_relink)
                        if not force_relink:
                            existing_links = conn.execute(
                                text(
                                    """
                                SELECT COUNT(*) FROM message_links 
                                WHERE source_message_id = :msg_id
                            """
                                ),
                                {"msg_id": message.id},
                            ).scalar()

                            if existing_links > 0:
                                print(
                                    f"     Skipping (already has {existing_links} links)"
                                )
                                continue

                        # Analyze and create links
                        analysis = await linker.analyze_new_message(
                            str(message.id), message.content
                        )

                        link_count = (
                            len(analysis.get("semantic_links", []))
                            + len(analysis.get("conceptual_links", []))
                            + len(analysis.get("temporal_links", []))
                        )

                        total_links_created += link_count
                        print(f"     Created {link_count} links")

                        # Small delay to avoid overwhelming the system
                        await asyncio.sleep(0.5)

                    except Exception as e:
                        print(f"     ❌ Error processing message {message.id}: {e}")
                        continue

                print(
                    f"✅ Session analysis completed: {total_links_created} total links created"
                )

                # Save analysis result
                with open(f"/tmp/linking_analysis_{session_id}.json", "w") as f:
                    json.dump(
                        {
                            "session_id": session_id,
                            "messages_analyzed": len(messages),
                            "total_links_created": total_links_created,
                            "completed_at": datetime.utcnow().isoformat(),
                        },
                        f,
                    )

        except Exception as e:
            print(f"❌ Session linking analysis failed: {e}")

    # Start background analysis
    background_tasks.add_task(analyze_session_linking)

    return {
        "session_id": session_id,
        "status": "analysis_started",
        "message": f"Link analysis started for session {session_id}",
        "force_relink": force_relink,
    }


@router.get("/stats/links")
async def get_linking_stats():
    """Get overall linking statistics"""

    try:
        with engine.connect() as conn:
            stats_query = text(
                """
                SELECT 
                    COUNT(DISTINCT source_message_id) as messages_with_links,
                    COUNT(*) as total_links,
                    AVG(strength) as avg_strength,
                    COUNT(*) FILTER (WHERE link_type = 'semantic') as semantic_links,
                    COUNT(*) FILTER (WHERE link_type = 'conceptual') as conceptual_links,
                    COUNT(*) FILTER (WHERE link_type = 'temporal') as temporal_links,
                    COUNT(*) FILTER (WHERE link_type = 'manual') as manual_links,
                    COUNT(*) FILTER (WHERE created_by = 'system') as system_links,
                    COUNT(*) FILTER (WHERE created_by = 'user') as user_links
                FROM message_links
            """
            )

            result = conn.execute(stats_query)
            stats = result.fetchone()

            concepts_query = text(
                """
                SELECT 
                    COUNT(DISTINCT message_id) as messages_with_concepts,
                    COUNT(*) as total_concepts,
                    COUNT(DISTINCT concept) as unique_concepts,
                    AVG(confidence) as avg_confidence
                FROM message_concepts
            """
            )

            concepts_result = conn.execute(concepts_query)
            concepts_stats = concepts_result.fetchone()

            # Get total messages for percentage calculations
            total_messages = conn.execute(
                text(
                    """
                SELECT COUNT(*) FROM messages WHERE role = 'user'
            """
                )
            ).scalar()

            return {
                "linking_stats": {
                    "total_messages": total_messages,
                    "messages_with_links": stats.messages_with_links or 0,
                    "link_coverage_percent": round(
                        (stats.messages_with_links or 0) / max(total_messages, 1) * 100,
                        1,
                    ),
                    "total_links": stats.total_links or 0,
                    "average_strength": round(stats.avg_strength or 0, 3),
                    "links_by_type": {
                        "semantic": stats.semantic_links or 0,
                        "conceptual": stats.conceptual_links or 0,
                        "temporal": stats.temporal_links or 0,
                        "manual": stats.manual_links or 0,
                    },
                    "links_by_creator": {
                        "system": stats.system_links or 0,
                        "user": stats.user_links or 0,
                    },
                },
                "concept_stats": {
                    "messages_with_concepts": concepts_stats.messages_with_concepts
                    or 0,
                    "total_concepts": concepts_stats.total_concepts or 0,
                    "unique_concepts": concepts_stats.unique_concepts or 0,
                    "average_confidence": round(concepts_stats.avg_confidence or 0, 3),
                },
                "generated_at": datetime.utcnow().isoformat(),
            }

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get linking stats: {str(e)}"
        )


@router.post("/chat", response_model=dict)
async def chat_with_ai(
    message: MessageCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Enhanced chat endpoint with AI responses, memory, RAG, and intelligent linking
    """

    # 1. Create message and conversation
    conversation = (
        db.query(Conversation)
        .filter(Conversation.session_id == message.session_id)
        .first()
    )

    if not conversation:
        conversation = Conversation(
            session_id=message.session_id,
            title=(
                message.content[:50] + "..."
                if len(message.content) > 50
                else message.content
            ),
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    user_message = Message(
        conversation_id=conversation.id,
        role=message.role,
        content=message.content,
        message_type=message.message_type,
        meta=message.meta,
    )
    db.add(user_message)
    db.commit()
    db.refresh(user_message)

    # 2. Memory Prelude (T7) - Fetch personalization context
    memory_enabled = message.meta.get("enable_memory", True) if message.meta else True
    memory_prelude_text = ""

    if memory_enabled:
        try:
            from apps.memory_prelude import MemoryPrelude
            memory = MemoryPrelude(db, message.session_id)
            memory_prelude_text = await memory.compose(enabled=True)
        except Exception as e:
            print(f"⚠️  Memory prelude failed: {e}")
            memory_prelude_text = ""

    # 3. Get AI response with memory prelude
    try:
        import httpx
        from decouple import config

        # Simple OpenAI API call with memory prelude
        api_key = config("OPENAI_API_KEY", default=None)
        if not api_key:
            raise Exception("OpenAI API key not configured")

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        # Build messages with memory prelude
        messages = []
        if memory_prelude_text:
            messages.append({"role": "system", "content": memory_prelude_text})
        messages.append({"role": "user", "content": message.content})

        payload = {
            "model": "gpt-4",
            "messages": messages,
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

        if response.status_code != 200:
            raise Exception(f"OpenAI API error: {response.status_code}")

        result = response.json()
        ai_response_content = result["choices"][0]["message"]["content"]

        ai_response_data = {
            "response": ai_response_content,
            "context_used": {
                "memory_enabled": memory_enabled,
                "memory_prelude_length": len(memory_prelude_text)
            },
            "insights_extracted": []
        }

        ai_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=ai_response_data["response"],
            message_type="ai_response",
            meta={
                "context_used": ai_response_data.get("context_used", {}),
                "insights_extracted": ai_response_data.get("insights_extracted", []),
                "model": "gpt-4",
                "has_memory": memory_enabled,
                "memory_prelude_used": len(memory_prelude_text) > 0
            },
        )
        db.add(ai_message)
        db.commit()
        db.refresh(ai_message)

        # 3. Intelligent linking for user message
        async def enhance_message_with_linking_task():
            try:
                from apps.intelligent_linker import enhance_message_with_linking

                await enhance_message_with_linking(
                    str(user_message.id), message.content
                )
            except Exception as e:
                print(f"⚠️ Linking failed: {e}")

        background_tasks.add_task(enhance_message_with_linking_task)

        # 4. Background classification and clustering
        background_tasks.add_task(
            process_classification, str(user_message.id), message.content
        )
        # Use the same clustering function defined above
        def run_clustering_for_chat():
            try:
                cluster_with_pgvector, auto_cluster_update = get_clustering_imports()
                result = asyncio.run(cluster_with_pgvector())
                print(f"✅ pgvector clustering completed: {result.get('cluster_count', 0)} clusters")
                return result
            except Exception as e:
                print(f"⚠️ pgvector clustering failed: {e}, trying fallback...")
                try:
                    cluster_with_pgvector, auto_cluster_update = get_clustering_imports()
                    return asyncio.run(auto_cluster_update())
                except Exception as e2:
                    print(f"❌ Both clustering methods failed: {e2}")
        
        background_tasks.add_task(run_clustering_for_chat)

        return {
            "success": True,
            "user_message": {
                "id": str(user_message.id),
                "content": user_message.content,
                "created_at": user_message.created_at.isoformat(),
            },
            "ai_response": {
                "id": str(ai_message.id),
                "content": ai_message.content,
                "created_at": ai_message.created_at.isoformat(),
                "context_used": ai_response_data.get("context_used", {}),
                "insights_extracted": len(
                    ai_response_data.get("insights_extracted", [])
                ),
            },
            "conversation_id": str(conversation.id),
            "linking_enabled": True,  # Indicate linking is active
        }

    except Exception as e:
        return {
            "success": False,
            "user_message": {
                "id": str(user_message.id),
                "content": user_message.content,
                "created_at": user_message.created_at.isoformat(),
            },
            "ai_response": {
                "content": f"Entschuldigung, ich hatte ein technisches Problem: {str(e)}",
                "error": True,
            },
            "conversation_id": str(conversation.id),
        }


async def bulk_analyze_links(session_prefix: str):
    """Analyze links for bulk imported sessions"""

    from apps.intelligent_linker import IntelligentMessageLinker

    linker = IntelligentMessageLinker()

    with engine.connect() as conn:
        # Find all sessions matching prefix
        sessions_query = text(
            """
            SELECT DISTINCT c.session_id, COUNT(m.id) as message_count
            FROM conversations c
            JOIN messages m ON c.id = m.conversation_id
            WHERE c.session_id LIKE :session_pattern
              AND m.role = 'user'
            GROUP BY c.session_id
            ORDER BY message_count DESC
        """
        )

        result = conn.execute(sessions_query, {"session_pattern": f"{session_prefix}%"})
        sessions = result.fetchall()

        print(f"🔗 Found {len(sessions)} sessions to analyze for linking")

        total_analyzed = 0
        total_links = 0

        for session in sessions:
            try:
                print(
                    f"   Analyzing session {session.session_id} ({session.message_count} messages)"
                )

                # Get messages for this session
                messages_query = text(
                    """
                    SELECT m.id, m.content
                    FROM messages m
                    JOIN conversations c ON m.conversation_id = c.id
                    WHERE c.session_id = :session_id
                      AND m.role = 'user'
                      AND LENGTH(m.content) > 20
                    ORDER BY m.created_at ASC
                """
                )

                msg_result = conn.execute(
                    messages_query, {"session_id": session.session_id}
                )
                messages = msg_result.fetchall()

                session_links = 0

                for message in messages:
                    try:
                        analysis = await linker.analyze_new_message(
                            str(message.id), message.content
                        )

                        link_count = (
                            len(analysis.get("semantic_links", []))
                            + len(analysis.get("conceptual_links", []))
                            + len(analysis.get("temporal_links", []))
                        )

                        session_links += link_count

                    except Exception as e:
                        print(f"     Error processing message: {e}")
                        continue

                total_analyzed += len(messages)
                total_links += session_links

                print(
                    f"     ✅ {session_links} links created for {len(messages)} messages"
                )

            except Exception as e:
                print(f"     ❌ Session analysis failed: {e}")
                continue

        print(f"\n🎯 Bulk linking completed:")
        print(f"   📊 Sessions analyzed: {len(sessions)}")
        print(f"   📝 Messages analyzed: {total_analyzed}")
        print(f"   🔗 Total links created: {total_links}")

        return {
            "sessions_analyzed": len(sessions),
            "messages_analyzed": total_analyzed,
            "total_links_created": total_links,
        }
