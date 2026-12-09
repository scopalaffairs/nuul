import asyncio
import hashlib
import json
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx
from apps.browser_sources import browser_source_info
from apps.interpretations import lock_current_revisions
from apps.smart_classifier import classify_with_context, should_reclassify  # Smart classifier
from apps.note_visibility import INCLUDE_STEPS_DESCRIPTION, visible_as_note
from apps.work_composition import current_work_references
# Clustering imports intentionally absent: clustering is not auto-triggered on
# save. The cache producer is POST /api/analytics/clusters/refresh.
from config import OPENAI_MODEL
from decouple import config
from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query
from models import (
    Classification,
    ClassificationTag,
    Conversation,
    Message,
    MessageRevision,
    engine,
    get_db,
)
from schemas import (
    ConversationResponse,
    MessageCreate,
    MessageResponse,
    MessageRestore,
    MessageUpdate,
)
from sqlalchemy import create_engine, func, text
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/messages")


def _canonical_content(content: str) -> str:
    """Canonicalize transport line endings without rewriting user text."""
    return content.replace("\r\n", "\n").replace("\r", "\n")


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _revision_payload(revision: MessageRevision) -> dict:
    return {
        "id": str(revision.id),
        "message_id": str(revision.message_id),
        "parent_revision_id": (
            str(revision.parent_revision_id) if revision.parent_revision_id else None
        ),
        "content": revision.content,
        "content_hash": revision.content_hash,
        "created_at": revision.created_at,
        "edit_session_id": revision.edit_session_id,
        "save_kind": revision.save_kind,
        "restored_from_revision_id": (
            str(revision.restored_from_revision_id)
            if revision.restored_from_revision_id
            else None
        ),
    }


def _lock_current_revision(db: Session, message_id: str) -> Optional[str]:
    revision_id = lock_current_revisions(db, [message_id]).get(uuid.UUID(message_id))
    return str(revision_id) if revision_id else None


async def process_classification(
    message_id: str,
    content: str,
    revision_id: str,
    context: Optional[Dict] = None,
):
    """
    Background task for classification using Smart Classifier

    Features:
    - Content-aware prompting (short/long/code/quote)
    - Automatic caching (1h TTL)
    - Better tags for short texts
    """
    from models import SessionLocal

    db = SessionLocal()
    try:
        # Get AI classification using Smart Classifier
        classification_data = await classify_with_context(
            text=content,
            context=context,
            use_cache=True,
            model=OPENAI_MODEL
        )

        if _lock_current_revision(db, message_id) != revision_id:
            print(f"⚠️  Revision changed for {message_id}, skipping stale classification")
            return

        # Store classification
        classification = Classification(
            message_id=uuid.UUID(message_id),
            revision_id=uuid.UUID(revision_id),
            intent=classification_data.get("intent", "unknown"),
            confidence=int(round((classification_data.get("confidence") or 0) * 100)),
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


async def process_reclassification(
    message_id: str,
    original_content: str,
    new_content: str,
    revision_id: str,
    force: bool = False,
):
    """
    Background task for re-classification on message edit

    Cost-optimized strategy:
    - Check if re-classification is needed (should_reclassify)
    - Use cache for unchanged content
    - Only re-classify on significant changes
    """
    from models import SessionLocal

    # Skip if content unchanged
    if original_content == new_content and not force:
        print(f"Content unchanged for message {message_id}, skipping re-classification")
        return

    db = SessionLocal()
    try:
        # Get original classification
        original_classification_obj = db.query(Classification).filter(
            Classification.message_id == uuid.UUID(message_id)
        ).first()

        original_classification = {}
        if original_classification_obj:
            original_classification = {
                "intent": original_classification_obj.intent,
                "confidence": original_classification_obj.confidence,
                "summary": original_classification_obj.summary
            }

        # Check if re-classification is needed (cost optimization)
        if not force and original_classification:
            needs_reclassify = await should_reclassify(
                original_content,
                new_content,
                original_classification
            )

            if not needs_reclassify:
                print(f"Minor edit for message {message_id}, skipping re-classification (cost saved)")
                return

        # Re-classify with Smart Classifier
        print(f"Re-classifying message {message_id} (significant edit detected)")
        classification_data = await classify_with_context(
            text=new_content,
            context=None,
            use_cache=True,
            model=OPENAI_MODEL
        )

        if _lock_current_revision(db, message_id) != revision_id:
            print(f"⚠️  Revision changed for {message_id}, skipping stale re-classification")
            return

        # Update or create classification
        if original_classification_obj:
            # Update existing
            original_classification_obj.revision_id = uuid.UUID(revision_id)
            original_classification_obj.intent = classification_data.get("intent", "unknown")
            original_classification_obj.confidence = int(round((classification_data.get("confidence") or 0) * 100))
            original_classification_obj.summary = classification_data.get("summary")

            # Delete old tags
            db.query(ClassificationTag).filter(
                ClassificationTag.classification_id == original_classification_obj.id
            ).delete()

        else:
            # Create new
            original_classification_obj = Classification(
                message_id=uuid.UUID(message_id),
                revision_id=uuid.UUID(revision_id),
                intent=classification_data.get("intent", "unknown"),
                confidence=int(round((classification_data.get("confidence") or 0) * 100)),
                summary=classification_data.get("summary"),
            )
            db.add(original_classification_obj)
            db.flush()

        # Store new tags
        for tag in classification_data.get("tags", []):
            tag_obj = ClassificationTag(
                classification_id=original_classification_obj.id,
                tag=tag
            )
            db.add(tag_obj)

        db.commit()
        print(f"Re-classification completed for message {message_id}")

    except Exception as e:
        print(f"Re-classification error: {e}")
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
        "model": OPENAI_MODEL,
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


@router.get("/recent", response_model=dict)
async def list_recent_messages(
    limit: int = Query(20, ge=1, le=50, description="Number of recent messages to return"),
    include_steps: bool = Query(False, description=INCLUDE_STEPS_DESCRIPTION),
    db: Session = Depends(get_db),
):
    """
    List the most recently edited/created messages across all sessions,
    for the command palette's "recent notes" view. Tool steps are hidden
    unless include_steps=true.
    """
    query = db.query(Message)
    if not include_steps:
        query = query.filter(visible_as_note())
    messages = (
        query
        .order_by(func.coalesce(Message.updated_at, Message.created_at).desc())
        .limit(limit)
        .all()
    )
    return {
        "results": [
            {
                "message_id": str(m.id),
                "content": m.content,
                "updated_at": (m.updated_at or m.created_at).isoformat(),
                "source": browser_source_info(m.meta, m.content),
            }
            for m in messages
        ]
    }


# ---------------------------------------------------------------------------
# Date browsing (Timeline view)
# NOTE: these routes must stay ABOVE /{message_id}, otherwise "date-histogram"
# and "by-date" would be captured as a message_id path parameter.
# ---------------------------------------------------------------------------

def _timeline_date_expr(date_field: str):
    """Column expression to browse by: created_at, or updated_at with fallback."""
    if date_field == "updated":
        return func.coalesce(Message.updated_at, Message.created_at)
    return Message.created_at


def _timeline_filters(date_expr, start, end, q, tag, intent, include_steps=False):
    """Shared filter list for date-histogram and by-date.

    Tool steps and harness noise (meta.nuul_sync.kind) are left out unless include_steps.
    """
    from sqlalchemy import and_, exists
    from datetime import timedelta

    filters = []
    if not include_steps:
        filters.append(visible_as_note())
    if start:
        filters.append(date_expr >= datetime.fromisoformat(start))
    if end:
        end_dt = datetime.fromisoformat(end)
        if len(end) == 10:  # bare date → make the end day inclusive
            end_dt += timedelta(days=1)
        filters.append(date_expr < end_dt)
    if q:
        filters.append(Message.content.ilike(f"%{q}%"))
    if intent:
        filters.append(
            exists().where(and_(
                Classification.message_id == Message.id,
                Classification.intent == intent,
            ))
        )
    if tag:
        filters.append(
            exists().where(and_(
                Classification.message_id == Message.id,
                ClassificationTag.classification_id == Classification.id,
                ClassificationTag.tag == tag,
            ))
        )
    return filters


@router.get("/date-histogram", response_model=dict)
async def messages_date_histogram(
    start: Optional[str] = Query(None, description="ISO date/datetime, inclusive"),
    end: Optional[str] = Query(None, description="ISO date/datetime, inclusive"),
    granularity: str = Query("day", pattern="^(day|week|month)$"),
    date_field: str = Query("created", pattern="^(created|updated)$"),
    q: Optional[str] = Query(None, description="Substring filter on content"),
    tag: Optional[str] = Query(None, description="Classification tag filter"),
    intent: Optional[str] = Query(None, description="Classification intent filter"),
    include_steps: bool = Query(False, description=INCLUDE_STEPS_DESCRIPTION),
    db: Session = Depends(get_db),
):
    """
    Note counts bucketed by day/week/month for the timeline chart.

    Also returns the overall min/max date under the current non-date filters,
    so the client can size its full zoomable domain.
    """
    date_expr = _timeline_date_expr(date_field)
    filters = _timeline_filters(date_expr, start, end, q, tag, intent, include_steps)

    bucket = func.date_trunc(granularity, date_expr).label("bucket")
    rows = (
        db.query(bucket, func.count(Message.id))
        .filter(*filters)
        .group_by(bucket)
        .order_by(bucket)
        .all()
    )

    # Domain bounds ignore start/end but respect content filters (for "Alles").
    domain_filters = _timeline_filters(date_expr, None, None, q, tag, intent, include_steps)
    min_date, max_date = (
        db.query(func.min(date_expr), func.max(date_expr)).filter(*domain_filters).first()
    )

    return {
        "granularity": granularity,
        "date_field": date_field,
        "buckets": [
            {"date": b.isoformat(), "count": c} for b, c in rows if b is not None
        ],
        "total": sum(c for b, c in rows if b is not None),
        "min_date": min_date.isoformat() if min_date else None,
        "max_date": max_date.isoformat() if max_date else None,
    }


@router.get("/by-date", response_model=dict)
async def list_messages_by_date(
    start: Optional[str] = Query(None, description="ISO date/datetime, inclusive"),
    end: Optional[str] = Query(None, description="ISO date/datetime, inclusive"),
    date_field: str = Query("created", pattern="^(created|updated)$"),
    q: Optional[str] = Query(None, description="Substring filter on content"),
    tag: Optional[str] = Query(None, description="Classification tag filter"),
    intent: Optional[str] = Query(None, description="Classification intent filter"),
    sort: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    include_steps: bool = Query(False, description=INCLUDE_STEPS_DESCRIPTION),
    db: Session = Depends(get_db),
):
    """
    Notes within a date range for the timeline list, newest first by default.
    Includes intent/tags per note (batch-loaded) and a total for pagination.
    """
    date_expr = _timeline_date_expr(date_field)
    filters = _timeline_filters(date_expr, start, end, q, tag, intent, include_steps)

    base = db.query(Message).filter(*filters)
    total = base.with_entities(func.count(Message.id)).scalar() or 0

    order = date_expr.desc() if sort == "desc" else date_expr.asc()
    messages = base.order_by(order).offset(offset).limit(limit).all()

    # Batch-load classifications + tags for this page (avoids N+1).
    ids = [m.id for m in messages]
    intent_by_msg: Dict[str, str] = {}
    tags_by_msg: Dict[str, List[str]] = {}
    if ids:
        classifications = (
            db.query(Classification)
            .filter(Classification.message_id.in_(ids))
            .order_by(Classification.created_at.asc())
            .all()
        )
        cls_to_msg = {}
        for c in classifications:
            cls_to_msg[c.id] = c.message_id
            if c.intent:  # later classifications win
                intent_by_msg[str(c.message_id)] = c.intent
        if cls_to_msg:
            tag_rows = (
                db.query(ClassificationTag)
                .filter(ClassificationTag.classification_id.in_(cls_to_msg.keys()))
                .all()
            )
            for t in tag_rows:
                mid = str(cls_to_msg[t.classification_id])
                bucket_tags = tags_by_msg.setdefault(mid, [])
                if t.tag not in bucket_tags:
                    bucket_tags.append(t.tag)

    def _preview(content: str, max_len: int = 400) -> str:
        return content if len(content) <= max_len else content[:max_len] + "…"

    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "results": [
            {
                "message_id": str(m.id),
                "preview": _preview(m.content or ""),
                "content_length": len(m.content or ""),
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "updated_at": m.updated_at.isoformat() if m.updated_at else None,
                "intent": intent_by_msg.get(str(m.id)),
                "tags": tags_by_msg.get(str(m.id), []),
            }
            for m in messages
        ],
    }


@router.get("/{message_id}", response_model=dict)
async def get_message(
    message_id: str,
    db: Session = Depends(get_db),
):
    """
    Get a specific message by ID

    PHASE 3 OPTIMIZATION: TiddlyWiki Smart Conversion
    - Automatically detects and converts TiddlyWiki format to Markdown
    - Transparent conversion - no breaking changes
    - Original format preserved in database until first edit
    """
    from uuid import UUID
    from utils.tiddlywiki_converter import detect_tiddlywiki_format, tiddlywiki_to_markdown

    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message ID format")

    message = db.query(Message).filter(Message.id == msg_uuid).first()

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    revision = None
    if message.current_revision_id:
        revision = db.query(MessageRevision).filter(
            MessageRevision.id == message.current_revision_id
        ).first()

    # Revisions are authoritative. The message column is retained as a
    # compatibility projection for query paths that have not migrated yet.
    content = revision.content if revision else (message.content or '')

    # PHASE 3: Smart TiddlyWiki conversion
    # Detect and convert TiddlyWiki format to Markdown for editor
    sync_meta = message.meta if isinstance(message.meta,dict) else {}
    is_synced = message.message_type == 'nuul_sync' or isinstance(sync_meta.get('nuul_sync'),dict)
    if not is_synced and detect_tiddlywiki_format(content):
        print(f"🔄 Converting TiddlyWiki format to Markdown for message {message_id}")
        content = tiddlywiki_to_markdown(content)

    return {
        "id": str(message.id),
        "conversation_id": str(message.conversation_id),
        "role": message.role,
        "content": content,  # Converted if TiddlyWiki detected
        "message_type": message.message_type,
        "created_at": message.created_at,
        "updated_at": message.updated_at,
        "meta": message.meta or {},
        "revision_id": str(revision.id) if revision else None,
        "content_hash": revision.content_hash if revision else _content_hash(content),
    }


@router.get("/{message_id}/revisions", response_model=dict)
async def get_message_revisions(
    message_id: str,
    db: Session = Depends(get_db),
):
    """Return the immutable snapshot history for a stable note ID."""
    from uuid import UUID

    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message ID format")

    message = db.query(Message).filter(Message.id == msg_uuid).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    revisions = (
        db.query(MessageRevision)
        .filter(MessageRevision.message_id == msg_uuid)
        .order_by(MessageRevision.created_at.desc(), MessageRevision.id.desc())
        .all()
    )
    return {
        "message_id": message_id,
        "current_revision_id": (
            str(message.current_revision_id) if message.current_revision_id else None
        ),
        "revisions": [_revision_payload(revision) for revision in revisions],
    }


@router.post("/{message_id}/revisions/{revision_id}/restore", response_model=dict)
def restore_message_revision(
    message_id: str,
    revision_id: str,
    restore: MessageRestore,
    background_tasks: BackgroundTasks,
    auto_embed: bool = Query(True),
    auto_build_edges: bool = Query(True),
    embed_delay: int = Query(3, ge=0, le=30),
    db: Session = Depends(get_db),
):
    """Restore old content by appending a new revision; never move HEAD back."""
    from datetime import datetime
    from uuid import UUID

    try:
        msg_uuid = UUID(message_id)
        restore_uuid = UUID(revision_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ID format")

    message = (
        db.query(Message)
        .filter(Message.id == msg_uuid)
        .with_for_update()
        .first()
    )
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")
    if restore.base_revision_id != message.current_revision_id:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "revision_conflict",
                "message": "The note changed after history was opened",
                "current_revision_id": str(message.current_revision_id),
            },
        )

    source_revision = db.query(MessageRevision).filter(
        MessageRevision.id == restore_uuid,
        MessageRevision.message_id == msg_uuid,
    ).first()
    if not source_revision:
        raise HTTPException(status_code=404, detail="Revision not found")

    revision = MessageRevision(
        message_id=msg_uuid,
        parent_revision_id=message.current_revision_id,
        content=source_revision.content,
        content_hash=source_revision.content_hash,
        edit_session_id=restore.edit_session_id,
        save_kind="restore",
        restored_from_revision_id=source_revision.id,
    )
    db.add(revision)
    db.flush()
    message.current_revision_id = revision.id
    message.content = source_revision.content
    message.updated_at = datetime.utcnow()
    message.embedding = None
    message.embedded_at = None
    message.deep_analyzed_at = None
    db.commit()

    if auto_embed and message.role == "user":
        background_tasks.add_task(
            process_embedding_with_debounce,
            message_id,
            source_revision.content,
            embed_delay,
            auto_build_edges,
            str(revision.id),
        )

    return {
        "success": True,
        "status": "restored",
        "message_id": message_id,
        "revision_id": str(revision.id),
        "restored_from_revision_id": str(source_revision.id),
        "content": source_revision.content,
        "embedding_scheduled": auto_embed and message.role == "user",
        "edge_building_scheduled": (
            auto_embed and auto_build_edges and message.role == "user"
        ),
    }


async def process_edge_building(message_id: str, revision_id: Optional[str] = None):
    """
    Background task for building knowledge graph edges after embedding.

    Uses KBEdgeBuilder to compute top-K semantic neighbors and create
    edges with blended weights (70% semantic + 20% tags + 10% conversation).
    """
    from uuid import UUID
    from datetime import datetime
    from apps.kb_edge_builder import KBEdgeBuilder
    from models import SessionLocal, KBEdgeUpdateLog

    db = SessionLocal()
    try:
        msg_uuid = UUID(message_id)
        message = db.query(Message).filter(Message.id == msg_uuid).first()

        if not message:
            print(f"⚠️  Message {message_id} not found, skipping edge building")
            return

        if revision_id and str(message.current_revision_id) != revision_id:
            print(f"⚠️  Revision changed for {message_id}, skipping stale edge build")
            return

        if message.embedding is None:
            print(f"⚠️  Message {message_id} has no embedding, skipping edge building")
            return

        # Build edges using KBEdgeBuilder
        start_time = datetime.now()
        builder = KBEdgeBuilder()
        edges_created, edges_updated = await builder._compute_edges_for_message(db, message)
        computation_time_ms = int((datetime.now() - start_time).total_seconds() * 1000)

        total_edge_count = edges_created + edges_updated

        # Update or create log entry in kb_edge_update_log
        log_entry = db.query(KBEdgeUpdateLog).filter(
            KBEdgeUpdateLog.message_id == msg_uuid
        ).first()

        if log_entry:
            # Update existing log
            log_entry.last_computed = datetime.utcnow()
            log_entry.edge_count = total_edge_count
            log_entry.computation_time_ms = computation_time_ms
        else:
            # Create new log entry
            log_entry = KBEdgeUpdateLog(
                message_id=msg_uuid,
                last_computed=datetime.utcnow(),
                edge_count=total_edge_count,
                computation_time_ms=computation_time_ms
            )
            db.add(log_entry)

        db.commit()

        if edges_created > 0 or edges_updated > 0:
            print(f"✅ Built edges for {message_id}: {edges_created} created, {edges_updated} updated ({computation_time_ms}ms)")
        else:
            print(f"ℹ️  No edges met threshold for {message_id}")

        # Notify frontend that context is ready for this note
        try:
            from websocket_manager import ws_manager
            await ws_manager.broadcast({
                "type": "context_ready",
                "note_id": message_id,
                "session_id": message.session_id,
            })
        except Exception as ws_err:
            print(f"⚠️  WS broadcast failed (non-critical): {ws_err}")

    except Exception as e:
        print(f"❌ Edge building error for {message_id}: {e}")
        import traceback
        traceback.print_exc()
        db.rollback()
    finally:
        db.close()


async def process_embedding_with_debounce(
    message_id: str,
    content: str,
    delay_seconds: int = 3,
    auto_build_edges: bool = True,
    revision_id: Optional[str] = None,
):
    """
    Background task for embedding generation with debouncing.

    Waits `delay_seconds` before generating embedding to avoid
    costly API calls during active editing.

    NEW: Automatically triggers edge building after successful embedding!

    Cost optimization:
    - Debounces rapid edits (wait for user to stop typing)
    - Uses embedding cache (40-60% cost savings)
    - Skips very short content (< 10 chars)
    - Only embeds user messages

    Flow:
    1. Wait for debounce delay
    2. Generate embedding (with cache)
    3. Build knowledge graph edges automatically
    4. Context panel now shows related notes!
    """
    from uuid import UUID
    import asyncio
    from apps.message_intelligence import MessageIntelligenceService
    from models import SessionLocal

    # Wait for user to stop editing
    await asyncio.sleep(delay_seconds)

    # Run the precondition checks on a short-lived session and release its
    # connection BEFORE awaiting anything. embed_message() and
    # process_edge_building() each check out their own connection, so holding
    # this one across them needs two connections per task: with the pool at
    # 10+20, a burst of ~15 messages deadlocks the whole API (every task holds
    # one and waits for a second).
    msg_uuid = UUID(message_id)
    db = SessionLocal()
    try:
        # Verify message still exists and content hasn't changed
        message = db.query(Message).filter(Message.id == msg_uuid).first()

        if not message:
            print(f"⚠️  Message {message_id} not found, skipping embedding")
            return

        if revision_id and str(message.current_revision_id) != revision_id:
            print(f"⚠️  Revision changed for {message_id}, skipping stale embedding")
            return

        # Skip if content changed (user is still editing)
        if message.content != content:
            print(f"⚠️  Content changed for {message_id}, skipping embedding (still editing)")
            return

        # Skip very short content
        if not content or len(content.strip()) < 10:
            print(f"⚠️  Content too short for {message_id}, skipping embedding")
            return
    except Exception as e:
        print(f"❌ Embedding error for {message_id}: {e}")
        db.rollback()
        return
    finally:
        db.close()

    try:
        # Generate embedding using existing service
        service = MessageIntelligenceService()
        result = await service.embed_message(
            msg_uuid,
            force_reembed=False,
            revision_id=UUID(revision_id) if revision_id else None,
        )

        if "error" in result:
            print(f"❌ Embedding failed for {message_id}: {result['error']}")
        elif result.get("status") == "already_embedded":
            print(f"✅ Message {message_id} already embedded, skipped")
            # Still build edges if missing (edge case: embedding exists but edges don't)
            if auto_build_edges:
                await process_edge_building(message_id, revision_id)
        else:
            print(f"✅ Embedded message {message_id} ({result.get('embedding_dimensions', 0)} dims)")

            # NEW: Automatically build edges after successful embedding
            if auto_build_edges:
                print(f"🔗 Building edges for {message_id}...")
                await process_edge_building(message_id, revision_id)

    except Exception as e:
        print(f"❌ Embedding error for {message_id}: {e}")


@router.put("/{message_id}", response_model=dict)
# Sync on purpose, like every route that takes a row lock: an async route would
# wait for the lock on the event loop, which the lock holder needs to commit.
def update_message(
    message_id: str,
    background_tasks: BackgroundTasks,
    update: MessageUpdate = Body(...),
    auto_classify: bool = Query(False, description="Automatically classify message content (costs money!)"),
    force_reclassify: bool = Query(False, description="Force re-classification even for minor edits"),
    auto_embed: bool = Query(True, description="Automatically generate pgvector embedding after save"),
    auto_build_edges: bool = Query(True, description="Automatically build knowledge graph edges after embedding"),
    embed_delay: int = Query(3, ge=0, le=30, description="Debounce delay in seconds before embedding"),
    db: Session = Depends(get_db),
):
    """
    Update message content with smart re-classification and automatic embedding

    COST OPTIMIZATION: Classification is now OPT-IN (auto_classify=False by default)
    - Classification uses gpt-4o-mini ($0.15 input / $0.60 output per 1M tokens)
    - Only enable if you need intent/tags for this specific message
    - Embeddings are cheap and always recommended (auto_embed=True by default)

    NEW: Automatic pgvector embedding + edge building (fully automated!)
    - Waits `embed_delay` seconds after save to avoid API calls during editing
    - Uses embedding cache for cost optimization (40-60% savings)
    - Automatically builds knowledge graph edges after embedding
    - Context panel shows related notes immediately after save!
    """
    from uuid import UUID

    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message ID format")

    message = (
        db.query(Message)
        .filter(Message.id == msg_uuid)
        .with_for_update()
        .first()
    )

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    current_revision = db.query(MessageRevision).filter(
        MessageRevision.id == message.current_revision_id
    ).first()
    if not current_revision:
        raise HTTPException(status_code=500, detail="Current revision is missing")

    content = _canonical_content(update.content)
    content_hash = _content_hash(content)
    original_content = current_revision.content

    # Autosave is intentionally allowed to call this endpoint repeatedly.
    # An identical payload is not an edit: keep the original timestamp and do
    # not enqueue classification, embedding, or edge work.
    if content_hash == current_revision.content_hash:
        db.rollback()  # drop the row lock now, not at dependency teardown
        return {
            "success": True,
            "status": "unchanged",
            "message_id": str(message.id),
            "revision_id": str(current_revision.id),
            "content": message.content,
            "updated": False,
            "classification_triggered": False,
            "embedding_scheduled": False,
            "edge_building_scheduled": False,
            "embedding_delay_seconds": 0,
        }

    if update.base_revision_id and update.base_revision_id != current_revision.id:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "revision_conflict",
                "message": "The note changed after this editor loaded it",
                "current_revision_id": str(current_revision.id),
            },
        )

    # Append an immutable snapshot and advance the stable note's HEAD in the
    # same transaction. Older revision rows are never updated.
    from datetime import datetime
    revision = MessageRevision(
        message_id=message.id,
        parent_revision_id=current_revision.id,
        content=content,
        content_hash=content_hash,
        edit_session_id=update.edit_session_id,
        save_kind=update.save_kind,
        restored_from_revision_id=update.restored_from_revision_id,
    )
    db.add(revision)
    db.flush()
    message.content = content
    message.current_revision_id = revision.id
    message.updated_at = datetime.utcnow()
    # Derived data belongs to the old snapshot until the new revision has
    # been processed. Clearing the compatibility projection prevents the
    # existing service from treating a stale embedding as current.
    message.embedding = None
    message.embedded_at = None
    message.deep_analyzed_at = None
    db.commit()
    db.refresh(message)

    # COST OPTIMIZATION: Only classify if explicitly requested (auto_classify=False by default)
    if auto_classify:
        background_tasks.add_task(
            process_reclassification,
            str(message.id),
            original_content,
            content,
            str(revision.id),
            force_reclassify,
        )

    # NEW: Trigger automatic embedding generation with debouncing + edge building
    if auto_embed and message.role == "user":
        background_tasks.add_task(
            process_embedding_with_debounce,
            str(message.id),
            content,
            embed_delay,
            auto_build_edges,  # Pass through to embedding function
            str(revision.id),
        )

    return {
        "success": True,
        "status": "updated",
        "message_id": str(message.id),
        "revision_id": str(revision.id),
        "content": message.content,
        "updated": True,
        "classification_triggered": auto_classify,
        "embedding_scheduled": auto_embed and message.role == "user",
        "edge_building_scheduled": auto_embed and auto_build_edges and message.role == "user",
        "embedding_delay_seconds": embed_delay if auto_embed else 0
    }


@router.delete("/{message_id}", response_model=dict)
def delete_message(
    message_id: str,
    force: bool = Query(False, description="Delete even when live Works reference the Note"),
    db: Session = Depends(get_db),
):
    """
    Permanently delete a message.

    classifications/tags, kb_edge (both directions), kb_edge_update_log, and
    kb_suggestion_cache all carry ON DELETE CASCADE foreign keys to messages
    (see migrations/001_create_kb_edge.sql, 002_create_suggestion_cache.sql),
    so Postgres removes them automatically. The parent conversation and the
    content-hash-keyed embedding_cache are untouched.
    """
    from uuid import UUID

    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message ID format")

    message = (
        db.query(Message)
        .filter(Message.id == msg_uuid)
        .with_for_update()
        .first()
    )
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    references = current_work_references(db, msg_uuid)
    if references and not force:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": "note_referenced_by_work",
                "message": "The note is referenced by one or more Works",
                "references": references,
            },
        )

    db.delete(message)
    db.commit()

    return {"deleted": message_id, "status": "success"}


def _release_request_session(db: Session) -> None:
    """Return the request's DB connection to the pool before the response goes out.

    FastAPI 0.104 runs yield-dependency teardown (get_db's db.close()) only
    AFTER background tasks complete. The embedding task sleeps for the debounce
    delay and then checks out its own connections, so without this every
    in-flight message pins one pool connection for the whole delay + embedding:
    ~30 messages inside a few seconds exhaust the 10+20 pool and the API
    deadlocks (the tasks wait on connections that only they would release).
    Session.close() is idempotent, so get_db's later close() is harmless.
    """
    db.close()


@router.post("", response_model=dict)
async def create_message(
    message: MessageCreate,
    background_tasks: BackgroundTasks,
    auto_classify: bool = Query(False, description="Automatically classify message content (costs money!)"),
    auto_embed: bool = Query(True, description="Automatically generate pgvector embedding after creation"),
    auto_build_edges: bool = Query(True, description="Automatically build knowledge graph edges after embedding"),
    embed_delay: int = Query(5, ge=0, le=30, description="Debounce delay in seconds before embedding"),
    db: Session = Depends(get_db),
):
    """
    Create new message with optional classification

    COST OPTIMIZATION: Classification is now OPT-IN (auto_classify=False by default)
    - Classification uses gpt-4o-mini ($0.15 input / $0.60 output per 1M tokens)
    - Only enable if you need intent/tags for this specific message
    - Embeddings are cheap and always recommended (auto_embed=True by default)

    NEW: Automatic pgvector embedding + edge building (fully automated!)
    - Generates embeddings for user messages to enable semantic search
    - Uses 5 second delay by default (slightly longer than updates to ensure content is final)
    - Automatically builds knowledge graph edges after embedding
    - Context panel shows related notes immediately after creation!
    """

    copy_of = (message.meta or {}).get("copy_of")
    if copy_of is not None:
        try:
            origin_id = uuid.UUID(str(copy_of))
        except ValueError:
            origin_id = None
        if origin_id is None or not db.query(Message.id).filter(Message.id == origin_id).first():
            raise HTTPException(status_code=400, detail="meta.copy_of must name an existing note")
        message.meta = {**message.meta, "copy_of": str(origin_id)}

    # Find or create conversation
    conversation = (
        db.query(Conversation)
        .filter(Conversation.session_id == message.session_id)
        .first()
    )

    if not conversation:
        conversation = Conversation(
            session_id=message.session_id,
            title=(message.title or "").strip() or "New Conversation",
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    # Idempotency guard: importers/sync routines (e.g. browser-history sync)
    # can resend overlapping data on re-runs. An exact content match within
    # the same conversation is treated as the same entry rather than a new
    # message, since real distinct messages are essentially never byte-identical.
    existing_message = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .filter(Message.content == message.content)
        .first()
    )
    if existing_message:
        existing_revision_id = existing_message.current_revision_id
        response = {
            "success": True,
            "message_id": str(existing_message.id),
            "revision_id": (
                str(existing_revision_id) if existing_revision_id else None
            ),
            "conversation_id": str(conversation.id),
            "content": existing_message.content,
            "created_at": existing_message.created_at,
            "duplicate": True,
            "classification_triggered": False,
            "embedding_scheduled": False,
            "edge_building_scheduled": False,
            "embedding_delay_seconds": 0,
        }
        _release_request_session(db)
        return response

    # Create the stable note shell and its first immutable snapshot in one
    # transaction. Explicit IDs avoid a circular insert dependency between
    # Message.current_revision_id and MessageRevision.message_id.
    canonical_content = _canonical_content(message.content)
    message_id = uuid.uuid4()
    revision_id = uuid.uuid4()
    db_message = Message(
        id=message_id,
        conversation_id=conversation.id,
        role=message.role,
        content=canonical_content,
        message_type=message.message_type,
        meta=message.meta,
        current_revision_id=revision_id,
    )
    db.add(db_message)
    db.flush()
    # Migration 006's insert trigger creates the initial revision for every
    # producer, including legacy bulk imports and direct SQL ingestion.
    initial_revision = db.query(MessageRevision).filter(
        MessageRevision.id == revision_id
    ).one()
    db.commit()
    db.refresh(db_message)

    # COST OPTIMIZATION: Only classify if explicitly requested (auto_classify=False by default)
    if auto_classify:
        background_tasks.add_task(
            process_classification, str(db_message.id), message.content, str(initial_revision.id)
        )

    # NEW: Trigger automatic embedding generation + edge building for user messages
    if auto_embed and message.role == "user":
        background_tasks.add_task(
            process_embedding_with_debounce,
            str(db_message.id),
            message.content,
            embed_delay,
            auto_build_edges,  # Pass through to embedding function
            str(initial_revision.id),
        )

    # Clustering is deliberately NOT triggered per save — it was the dominant
    # cost and latency source on this path. Rebuild the cluster cache explicitly
    # via POST /api/analytics/clusters/refresh (it takes no parameters).

    response = {
        "success": True,
        "message_id": str(db_message.id),
        "revision_id": str(initial_revision.id),
        "conversation_id": str(conversation.id),
        "content": db_message.content,
        "created_at": db_message.created_at,
        "classification_triggered": auto_classify,
        "embedding_scheduled": auto_embed and message.role == "user",
        "edge_building_scheduled": auto_embed and auto_build_edges and message.role == "user",
        "embedding_delay_seconds": embed_delay if auto_embed else 0
    }
    _release_request_session(db)
    return response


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


@router.post("/chat", response_model=dict)
async def chat_with_ai(
    message: MessageCreate,
    background_tasks: BackgroundTasks,
    auto_classify: bool = Query(False, description="Automatically classify user message (costs money!)"),
    db: Session = Depends(get_db),
):
    """
    Enhanced chat endpoint with AI responses, memory, and RAG

    COST OPTIMIZATION: Classification is now OPT-IN (auto_classify=False by default)
    - Classification uses gpt-4o-mini ($0.15 input / $0.60 output per 1M tokens)
    - Only enable if you need intent/tags for user messages
    - Chat responses use GPT-4 which already costs more, so skip extra classification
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
            "model": OPENAI_MODEL,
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
                "model": OPENAI_MODEL,
                "has_memory": memory_enabled,
                "memory_prelude_used": len(memory_prelude_text) > 0
            },
        )
        db.add(ai_message)
        db.commit()
        db.refresh(ai_message)

        # 3. COST OPTIMIZATION: Only classify if explicitly requested (auto_classify=False by default)
        if auto_classify:
            background_tasks.add_task(
                process_classification, str(user_message.id), message.content,
                str(user_message.current_revision_id),
            )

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
