import asyncio
import uuid
from datetime import datetime

from apps.classifier import classify_text
from apps.conversational_agent import get_ai_response, get_user_insights
from apps.dynamic_clustering import auto_cluster_update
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
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/messages", tags=["messages"])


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


@router.post("", response_model=dict)
async def create_message(message: MessageCreate, db: Session = Depends(get_db)):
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

    # Trigger async classification
    asyncio.create_task(process_classification(str(db_message.id), message.content))

    return {
        "success": True,
        "message_id": str(db_message.id),
        "conversation_id": str(conversation.id),
        "content": db_message.content,
        "created_at": db_message.created_at,
    }


@router.post("/enhanced", response_model=dict)
async def create_message_with_analytics(
    message: MessageCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Enhanced message creation with automatic analytics updates"""

    # Call existing message creation logic
    result = await create_message(message, db)

    # Trigger analytics update in background
    background_tasks.add_task(lambda: asyncio.run(auto_cluster_update()))

    return {**result, "analytics_update": "triggered"}


# Add these new endpoints to your messages.py


@router.post("/chat", response_model=dict)
async def chat_with_ai(
    message: MessageCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Enhanced chat endpoint with AI responses, memory, and RAG
    """

    # 1. Store user message (same as before)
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

    # Store user message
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

    # 2. Get AI response with memory and RAG
    try:
        ai_response_data = await get_ai_response(message.session_id, message.content)

        # Store AI response
        ai_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=ai_response_data["response"],
            message_type="ai_response",
            meta={
                "context_used": ai_response_data.get("context_used", {}),
                "insights_extracted": ai_response_data.get("insights_extracted", []),
                "model": "gpt-4",
                "has_memory": True,
            },
        )
        db.add(ai_message)
        db.commit()
        db.refresh(ai_message)

        # 3. Trigger background classification and clustering
        background_tasks.add_task(
            process_classification, str(user_message.id), message.content
        )
        background_tasks.add_task(lambda: asyncio.run(auto_cluster_update()))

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
        }

    except Exception as e:
        # Fallback: store user message but return error for AI response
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


@router.get("/insights/{session_id}")
async def get_session_insights(session_id: str, limit: int = Query(10, ge=1, le=50)):
    """
    Get extracted insights and non-linear connections for a session
    """
    try:
        insights = await get_user_insights(session_id, limit)

        return {
            "session_id": session_id,
            "insights": insights,
            "insight_count": len(insights),
            "timestamp": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get insights: {str(e)}")


@router.post("/extract-knowledge")
async def extract_knowledge_from_conversation(
    session_id: str = Query(..., description="Session to extract knowledge from"),
    format_type: str = Query("markdown", regex="^(markdown|json|pdf)$"),
):
    """
    Extract knowledge and insights from a conversation as a standalone document
    This is the "non-linear mapping" feature you wanted!
    """
    try:
        # Get conversation with all messages
        with engine.connect() as conn:
            conv_query = text(
                """
                SELECT m.content, m.role, m.created_at, m.meta,
                       c.intent, c.summary,
                       ARRAY_AGG(ct.tag) as tags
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
        insights = await get_user_insights(session_id, 50)

        # Generate knowledge document
        if format_type == "markdown":
            knowledge_doc = _generate_markdown_knowledge_doc(
                messages, insights, session_id
            )
        elif format_type == "json":
            knowledge_doc = _generate_json_knowledge_doc(messages, insights, session_id)
        else:
            raise HTTPException(
                status_code=400, detail="PDF format not yet implemented"
            )

        return {
            "session_id": session_id,
            "format": format_type,
            "document": knowledge_doc,
            "extracted_at": datetime.utcnow().isoformat(),
            "message_count": len(messages),
            "insight_count": len(insights),
        }

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Knowledge extraction failed: {str(e)}"
        )


def _generate_markdown_knowledge_doc(messages, insights, session_id):
    """Generate a markdown document with extracted knowledge"""

    doc_lines = [
        f"# Knowledge Extract: Session {session_id[-8:]}",
        f"*Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}*",
        "",
        "## 🧠 Key Insights & Connections",
        "",
    ]

    # Add insights
    for insight in insights[:10]:
        if insight.get("type") == "cross_domain_connection":
            concepts = insight.get("concepts", [])
            connection = insight.get("connection_type", "")
            doc_lines.extend(
                [
                    f"### 🔗 {concepts[0].title()} ↔ {concepts[1].title()}",
                    f"**Connection Type**: {connection}",
                    f"**Context**: {insight.get('context', '')[:200]}...",
                    "",
                ]
            )
        elif insight.get("type") == "project_idea":
            doc_lines.extend(
                [
                    f"### 💡 Project Idea",
                    f"**Description**: {insight.get('description', '')[:200]}...",
                    f"**AI Suggestion**: {insight.get('ai_suggestion', '')[:200]}...",
                    f"**Tags**: {', '.join(insight.get('tags', []))}",
                    "",
                ]
            )

    # Add conversation themes
    doc_lines.extend(["## 🎯 Conversation Themes", ""])

    # Group messages by intent/theme
    themes = {}
    for msg in messages:
        if msg["role"] == "user" and msg.get("intent"):
            intent = msg["intent"]
            if intent not in themes:
                themes[intent] = []
            themes[intent].append(msg)

    for theme, theme_messages in themes.items():
        doc_lines.extend([f"### {theme.title()}", ""])

        for msg in theme_messages[:3]:  # Top 3 messages per theme
            doc_lines.extend(
                [
                    f"- **{msg['created_at'].strftime('%H:%M')}**: {msg['content'][:150]}...",
                    f"  *Tags: {', '.join(msg.get('tags', [])[:5])}*",
                    "",
                ]
            )

        if len(theme_messages) > 3:
            doc_lines.append(f"  *... and {len(theme_messages) - 3} more messages*")
            doc_lines.append("")

    # Add actionable items
    doc_lines.extend(["## ✅ Actionable Items", ""])

    # Extract action items from AI responses
    action_items = []
    for msg in messages:
        if msg["role"] == "assistant" and msg.get("meta", {}).get("has_memory"):
            content = msg["content"].lower()
            if any(
                word in content
                for word in [
                    "sollte",
                    "könnte",
                    "empfehle",
                    "vorschlag",
                    "nächste schritte",
                ]
            ):
                action_items.append(msg["content"][:200] + "...")

    for i, item in enumerate(action_items[:5], 1):
        doc_lines.append(f"{i}. {item}")
        doc_lines.append("")

    # Add knowledge graph connections
    doc_lines.extend(["## 🕸️ Knowledge Graph", "", "### Connected Concepts"])

    # Extract concept connections
    all_tags = []
    for msg in messages:
        if msg.get("tags"):
            all_tags.extend(msg["tags"])

    from collections import Counter

    tag_counts = Counter(all_tags)

    for tag, count in tag_counts.most_common(10):
        doc_lines.append(f"- **{tag}** ({count} mentions)")

    doc_lines.extend(
        [
            "",
            "---",
            f"*This knowledge extract was automatically generated from {len(messages)} messages.*",
            f"*Non-linear connections identified: {len(insights)}*",
            f"*Session: {session_id}*",
        ]
    )

    return "\n".join(doc_lines)


def _generate_json_knowledge_doc(messages, insights, session_id):
    """Generate a structured JSON knowledge document"""

    # Process themes
    themes = {}
    for msg in messages:
        if msg["role"] == "user" and msg.get("intent"):
            intent = msg["intent"]
            if intent not in themes:
                themes[intent] = {
                    "messages": [],
                    "tag_frequency": {},
                    "message_count": 0,
                }

            themes[intent]["messages"].append(
                {
                    "content": msg["content"],
                    "timestamp": msg["created_at"].isoformat(),
                    "tags": msg.get("tags", []),
                    "summary": msg.get("summary"),
                }
            )
            themes[intent]["message_count"] += 1

            # Count tags
            for tag in msg.get("tags", []):
                themes[intent]["tag_frequency"][tag] = (
                    themes[intent]["tag_frequency"].get(tag, 0) + 1
                )

    # Extract concept network
    from collections import Counter

    all_tags = []
    for msg in messages:
        if msg.get("tags"):
            all_tags.extend(msg["tags"])

    concept_network = {
        "nodes": [
            {"id": tag, "weight": count}
            for tag, count in Counter(all_tags).most_common(20)
        ],
        "connections": [],  # Could be enhanced with co-occurrence analysis
    }

    # Build knowledge document
    knowledge_doc = {
        "metadata": {
            "session_id": session_id,
            "generated_at": datetime.utcnow().isoformat(),
            "message_count": len(messages),
            "insight_count": len(insights),
            "theme_count": len(themes),
        },
        "insights": {
            "cross_domain_connections": [
                insight
                for insight in insights
                if insight.get("type") == "cross_domain_connection"
            ],
            "project_ideas": [
                insight for insight in insights if insight.get("type") == "project_idea"
            ],
            "other_insights": [
                insight
                for insight in insights
                if insight.get("type")
                not in ["cross_domain_connection", "project_idea"]
            ],
        },
        "themes": themes,
        "concept_network": concept_network,
        "timeline": [
            {
                "timestamp": msg["created_at"].isoformat(),
                "role": msg["role"],
                "content_preview": msg["content"][:100],
                "intent": msg.get("intent"),
                "tags": msg.get("tags", []),
            }
            for msg in messages
        ],
        "actionable_items": [
            {
                "extracted_from": msg["content"][:50] + "...",
                "action": msg["content"],
                "timestamp": msg["created_at"].isoformat(),
            }
            for msg in messages
            if msg["role"] == "assistant"
            and any(
                word in msg["content"].lower()
                for word in ["sollte", "könnte", "empfehle", "vorschlag"]
            )
        ][:10],
    }

    return knowledge_doc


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


def extract_insights_from_messages(messages_data, all_tags):
    """
    Extract insights from message data - simplified version for Phase 1
    """
    insights = []

    # 1. Cross-domain connections (non-linear mappings!)
    cross_domain_patterns = [
        (
            ["traum", "träume", "dream"],
            ["machine learning", "ai", "algorithm"],
            "subconscious pattern recognition",
        ),
        (
            ["yoga", "meditation"],
            ["programming", "code", "software"],
            "mindful coding practices",
        ),
        (
            ["art", "kunst", "creative"],
            ["algorithm", "data", "tech"],
            "creative computational methods",
        ),
        (["musik", "music"], ["data", "pattern"], "algorithmic composition"),
        (
            ["philosophy", "philosophie"],
            ["ai", "intelligence"],
            "consciousness modeling",
        ),
        (["nature", "natur"], ["network", "system"], "biomimetic computing"),
        (["startup", "business"], ["ml", "machine learning"], "ai entrepreneurship"),
    ]

    content_text = " ".join([msg["content"].lower() for msg in messages_data])
    tag_text = " ".join(all_tags).lower()
    combined_text = f"{content_text} {tag_text}"

    for domain1_words, domain2_words, connection_type in cross_domain_patterns:
        domain1_found = any(word in combined_text for word in domain1_words)
        domain2_found = any(word in combined_text for word in domain2_words)

        if domain1_found and domain2_found:
            # Find which specific words were found
            found_d1 = [w for w in domain1_words if w in combined_text]
            found_d2 = [w for w in domain2_words if w in combined_text]

            insights.append(
                {
                    "type": "cross_domain_connection",
                    "concepts": [found_d1[0], found_d2[0]],
                    "connection_type": connection_type,
                    "context": next(
                        (
                            msg["content"]
                            for msg in messages_data
                            if any(
                                w in msg["content"].lower() for w in found_d1 + found_d2
                            )
                        ),
                        "Found in conversation context",
                    ),
                    "confidence": 0.8,
                    "extracted_at": datetime.utcnow().isoformat(),
                }
            )

    # 2. Project ideas
    project_indicators = [
        "projekt",
        "project",
        "bauen",
        "build",
        "entwickeln",
        "develop",
        "idee",
        "idea",
        "startup",
    ]

    for msg in messages_data:
        content_lower = msg["content"].lower()
        if any(indicator in content_lower for indicator in project_indicators):
            insights.append(
                {
                    "type": "project_idea",
                    "description": msg["content"],
                    "intent": msg["intent"],
                    "tags": msg["tags"][:5],
                    "extracted_at": (
                        msg["created_at"].isoformat()
                        if msg["created_at"]
                        else datetime.utcnow().isoformat()
                    ),
                    "confidence": 0.9,
                }
            )

    # 3. Learning patterns
    learning_words = [
        "lernen",
        "learn",
        "verstehen",
        "understand",
        "wissen",
        "knowledge",
    ]
    tech_words = ["ai", "ml", "machine learning", "programming", "code", "algorithm"]

    learning_messages = [
        msg
        for msg in messages_data
        if any(word in msg["content"].lower() for word in learning_words)
    ]
    tech_messages = [
        msg
        for msg in messages_data
        if any(word in msg["content"].lower() for word in tech_words)
    ]

    if learning_messages and tech_messages:
        insights.append(
            {
                "type": "learning_pattern",
                "pattern": "technical_learning_focus",
                "description": f"User shows consistent learning interest in technical topics",
                "evidence_count": len(learning_messages) + len(tech_messages),
                "extracted_at": datetime.utcnow().isoformat(),
                "confidence": 0.7,
            }
        )

    # 4. Topic evolution
    from collections import Counter

    tag_counter = Counter(all_tags)

    if len(tag_counter) > 3:
        top_topics = tag_counter.most_common(5)
        insights.append(
            {
                "type": "topic_evolution",
                "dominant_topics": [
                    {"topic": topic, "frequency": freq} for topic, freq in top_topics
                ],
                "topic_diversity": len(tag_counter),
                "extracted_at": datetime.utcnow().isoformat(),
                "confidence": 0.6,
            }
        )

    return insights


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
