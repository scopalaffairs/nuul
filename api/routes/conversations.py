import uuid
from typing import List, Optional

from apps.note_visibility import STEP_KIND_VALUES
from fastapi import APIRouter, Depends, HTTPException, Query
from models import Classification, ClassificationTag, Conversation, Message, get_db
from schemas import ConversationOverviewResponse, ConversationResponse, MessageResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/conversations")


def _source_sequence(message):
    meta = message.meta if isinstance(message.meta,dict) else {}
    source = meta.get('nuul_sync')
    order = source.get('order') if isinstance(source,dict) else None
    return order if type(order) is int and order >= 0 else 2**63-1




@router.get("", response_model=List[ConversationResponse])
async def list_conversations(
    limit: int = Query(50, ge=1, le=100, description="Number of conversations to return"),
    offset: int = Query(0, ge=0, description="Number of conversations to skip"),
    session_id: Optional[str] = Query(None, description="Filter by session_id"),
    db: Session = Depends(get_db)
):
    """List conversations with optional filtering"""
    
    query = db.query(Conversation)
    
    # Filter by session_id if provided
    if session_id:
        query = query.filter(Conversation.session_id.like(f"%{session_id}%"))
    
    # Order by most recent first and apply pagination
    conversations = (
        query.order_by(Conversation.updated_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    
    # Convert each conversation to response format
    conversation_responses = []
    
    for conversation in conversations:
        # Get messages count for each conversation
        message_count = (
            db.query(Message)
            .filter(Message.conversation_id == conversation.id)
            .count()
        )
        
        # Get a sample of messages for preview (first 3 messages)
        messages = (
            db.query(Message)
            .filter(Message.conversation_id == conversation.id)
            .order_by(Message.created_at, Message.id)  # Use ID as secondary sort for deterministic ordering
            .limit(3)
            .all()
        )
        
        message_responses = []
        for message in messages:
            # Get classification for each message
            classification = (
                db.query(Classification)
                .filter(Classification.message_id == message.id)
                .first()
            )
            
            classification_data = None
            if classification:
                # Get tags
                tags = (
                    db.query(ClassificationTag)
                    .filter(ClassificationTag.classification_id == classification.id)
                    .all()
                )
                
                classification_data = {
                    "intent": classification.intent,
                    "confidence": classification.confidence,
                    "summary": classification.summary,
                    "tags": [tag.tag for tag in tags],
                }
            
            message_responses.append(
                MessageResponse(
                    id=str(message.id),
                    conversation_id=str(message.conversation_id),
                    role=message.role,
                    content=message.content,
                    message_type=message.message_type,
                    created_at=message.created_at,
                    updated_at=message.updated_at,
                    classification=classification_data,
                    meta=message.meta if isinstance(message.meta,dict) else None,
                )
            )
        
        conversation_responses.append(
            ConversationResponse(
                id=str(conversation.id),
                session_id=conversation.session_id,
                title=conversation.title,
                created_at=conversation.created_at,
                updated_at=conversation.updated_at,
                messages=message_responses,  # Preview messages
                message_count=message_count,  # Total count
            )
        )
    
    return conversation_responses


# --- GET /api/conversations/overview ----------------------------------------------------------
# Lean list for the "Gespraeche" workspace: ONE aggregate SQL, no per-row queries (the route above
# is N+1). The SQL text is assembled from constants only; user input only ever travels as a bind.
#
# Per message: kind = meta.nuul_sync.kind (NULL for missing, JSON null or ''), so a web import or a
# note has no kind and counts by role. A message with no kind and a role other than user/assistant
# counts in none of human / assistant / steps (only in message_count); an unknown kind likewise.
_OVERVIEW_PROVIDER = """COALESCE(NULLIF(c.meta -> 'nuul_sync' ->> 'provider', ''),
                CASE WHEN starts_with(c.session_id, 'chatgpt_') THEN 'chatgpt'
                     WHEN starts_with(c.session_id, 'llm_import_claude_') THEN 'claude'
                     ELSE 'other' END)"""
_OVERVIEW_IS_TURN = (
    "(t.kind IN ('human', 'assistant') OR (t.kind IS NULL AND t.role IN ('user', 'assistant')))"
)


def _overview_sql(by_title: bool, by_provider: bool, dialogues_only: bool) -> str:
    # Constant fragments only (no f-string backslashes before Python 3.12, no user input).
    title_filter = r"AND c.title ILIKE :title_pattern ESCAPE '\'" if by_title else ""
    provider_filter = f"AND {_OVERVIEW_PROVIDER} = :provider" if by_provider else ""
    dialogue_filter = "WHERE agg.human > 0 AND agg.assistant > 0" if dialogues_only else ""
    # The paged rows are left-joined to the total, so an offset past the end still reports it.
    return f"""
WITH conv AS (
    SELECT c.id, c.title, c.created_at,
           {_OVERVIEW_PROVIDER} AS provider,
           c.meta -> 'nuul_title' ->> 'previous' AS previous
    FROM conversations c
    WHERE TRUE
      {title_filter}
      {provider_filter}
),
agg AS MATERIALIZED (
    -- aggregated over messages alone (no join): the planner then scans in parallel and aggregates
    -- partially per worker; joined to conv first it sorts all 200k message rows (3x the cost)
    SELECT t.conversation_id,
           count(*) AS message_count,
           count(*) FILTER (WHERE t.kind = 'human' OR (t.kind IS NULL AND t.role = 'user')) AS human,
           count(*) FILTER (WHERE t.kind = 'assistant' OR (t.kind IS NULL AND t.role = 'assistant')) AS assistant,
           count(*) FILTER (WHERE t.kind = ANY(:step_kinds)) AS steps,
           max(t.created_at) FILTER (WHERE {_OVERVIEW_IS_TURN}) AS last_turn_at
    FROM (SELECT m.conversation_id, m.role, m.created_at,
                 NULLIF(m.meta -> 'nuul_sync' ->> 'kind', '') AS kind
          FROM messages m) t
    GROUP BY t.conversation_id
),
listed AS (
    SELECT conv.id, conv.title, conv.created_at, conv.provider, conv.previous,
           COALESCE(agg.message_count, 0) AS message_count,
           COALESCE(agg.human, 0) AS human,
           COALESCE(agg.assistant, 0) AS assistant,
           COALESCE(agg.steps, 0) AS steps,
           COALESCE(agg.last_turn_at, conv.created_at) AS last_message_at
    FROM conv LEFT JOIN agg ON agg.conversation_id = conv.id
    {dialogue_filter}
),
total AS (SELECT count(*) AS total FROM listed),
page AS (
    SELECT * FROM listed
    ORDER BY last_message_at DESC NULLS LAST, id DESC
    LIMIT :limit OFFSET :offset
)
SELECT total.total, page.id, page.title, page.provider, page.created_at AS started_at,
       page.last_message_at, page.message_count, page.human, page.assistant, page.steps,
       CASE WHEN starts_with(page.previous, '/')
            THEN NULLIF(regexp_replace(rtrim(page.previous, '/'), '^.*/', ''), '') END AS project
FROM total LEFT JOIN page ON TRUE
ORDER BY page.last_message_at DESC NULLS LAST, page.id DESC
"""


def _like_literal(value: str) -> str:
    """Escape LIKE wildcards (and the escape character itself) so `value` matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# A plain `def`, not `async def` like its neighbours: FastAPI runs it in a threadpool, so this
# query (it scans the messages table) can never block the API's event loop.
@router.get("/overview", response_model=ConversationOverviewResponse)
def conversations_overview(
    limit: int = Query(50, ge=1, le=100, description="Number of conversations to return"),
    offset: int = Query(0, ge=0, description="Number of conversations to skip"),
    q: Optional[str] = Query(None, description="Case-insensitive title match; % _ and \\ match literally"),
    provider: Optional[str] = Query(None, description="Exact provider, e.g. claude_code, codex, chatgpt, claude, other"),
    all_: bool = Query(
        False, alias="all",
        description="Also list conversations without a human and an assistant turn (notes, boards, empty shells)",
    ),
    db: Session = Depends(get_db),
):
    """
    Lean conversation list: counts per conversation, newest real turn first.

    By default only dialogues (at least one human and one assistant turn). Sorted by the newest
    human/assistant message (fallback: the conversation's created_at), ties by id, never by
    updated_at, which every sync bumps.
    """
    params = {"limit": limit, "offset": offset, "step_kinds": list(STEP_KIND_VALUES)}
    if q:  # an empty q or provider means "no filter" (an untouched form field)
        params["title_pattern"] = f"%{_like_literal(q)}%"
    if provider:
        params["provider"] = provider
    rows = db.execute(
        text(_overview_sql(bool(q), bool(provider), not all_)), params
    ).mappings().all()
    return {
        "items": [
            {
                "id": str(row["id"]),
                "title": row["title"],
                "provider": row["provider"],
                "project": row["project"],
                "started_at": row["started_at"],
                "last_message_at": row["last_message_at"],
                "counts": {"human": row["human"], "assistant": row["assistant"], "steps": row["steps"]},
                "message_count": row["message_count"],
            }
            for row in rows
            if row["id"] is not None  # the left join yields one id-less row when the page is empty
        ],
        "total": rows[0]["total"],  # the total row is always there
        "limit": limit,
        "offset": offset,
    }


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(conversation_id: str, db: Session = Depends(get_db)):
    """
    Get conversation with all messages and classifications

    PHASE 3 OPTIMIZATION: TiddlyWiki Smart Conversion
    - Automatically converts TiddlyWiki format messages to Markdown
    """
    from utils.tiddlywiki_converter import detect_tiddlywiki_format, tiddlywiki_to_markdown

    # Try UUID first, then session_id
    try:
        conv_uuid = uuid.UUID(conversation_id)
        conversation = (
            db.query(Conversation).filter(Conversation.id == conv_uuid).first()
        )
    except ValueError:
        conversation = (
            db.query(Conversation)
            .filter(Conversation.session_id == conversation_id)
            .first()
        )

    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Get messages with classifications
    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at, Message.id)  # Proper chronological ordering
        .all()
    )

    # Stable source order breaks equal-timestamp ties; UUID order is unrelated
    # to tool-call/result order. Older notes retain their timestamp/UUID order.
    messages.sort(key=lambda m:(m.created_at,_source_sequence(m),str(m.id)))
    message_responses = []
    for message in messages:
        # Get classification
        classification = (
            db.query(Classification)
            .filter(Classification.message_id == message.id)
            .first()
        )

        classification_data = None
        if classification:
            # Get tags
            tags = (
                db.query(ClassificationTag)
                .filter(ClassificationTag.classification_id == classification.id)
                .all()
            )

            classification_data = {
                "intent": classification.intent,
                "confidence": classification.confidence,
                "summary": classification.summary,
                "tags": [tag.tag for tag in tags],
            }

        # PHASE 3: Smart TiddlyWiki conversion
        content = message.content or ''
        sync_meta = message.meta if isinstance(message.meta,dict) else {}
        is_synced = message.message_type == 'nuul_sync' or isinstance(sync_meta.get('nuul_sync'),dict)
        if not is_synced and detect_tiddlywiki_format(content):
            content = tiddlywiki_to_markdown(content)

        message_responses.append(
            MessageResponse(
                id=str(message.id),
                conversation_id=str(message.conversation_id),
                role=message.role,
                content=content,  # Converted if TiddlyWiki detected
                message_type=message.message_type,
                created_at=message.created_at,
                updated_at=message.updated_at,
                classification=classification_data,
                meta=message.meta if isinstance(message.meta,dict) else None,
            )
        )

    return ConversationResponse(
        id=str(conversation.id),
        session_id=conversation.session_id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=message_responses,
        message_count=len(message_responses),
    )
