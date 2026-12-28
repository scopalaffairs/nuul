import uuid
from typing import List, Optional

from apps.conversation_reader import (
    HEAD_CHARS,
    SAMPLES,
    build_items,
    item_index,
    order_key,
    page_window,
    row_kind,
    step_summary,
    steps_summary,
    tool_name,
)
from apps.note_search import excerpt, matching_ids
from apps.note_visibility import STEP_KIND_VALUES
from fastapi import APIRouter, Depends, HTTPException, Query
from models import Classification, ClassificationTag, Conversation, Message, get_db
from schemas import (
    ConversationDialogResponse,
    ConversationOverviewResponse,
    ConversationResponse,
    ConversationStepsResponse,
    MessageResponse,
)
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


def _overview_sql(by_search: bool, by_provider: bool, dialogues_only: bool) -> str:
    # Constant fragments only (no f-string backslashes before Python 3.12, no user input).
    found = "(SELECT h.conversation_id FROM messages h WHERE h.id = ANY(CAST(:matches AS uuid[])))"
    search_filter = f"AND c.id IN {found}" if by_search else ""
    # A search counts only the conversations it found. ANY(ARRAY(...)), not IN: with IN the planner
    # still reads the whole messages table (measured 2026-12-25: 1.4 s against 0.1-0.7 s).
    # shortcut: slower for words in over 1000 conversations (1.6 s to 2.4 s); drop the filter
    # above such a count if that matters.
    count_filter = f"WHERE m.conversation_id = ANY(ARRAY{found})" if by_search else ""
    hit = """LEFT JOIN LATERAL (
    SELECT m.id, m.content FROM messages m
    WHERE m.conversation_id = page.id AND m.id = ANY(CAST(:matches AS uuid[]))
    ORDER BY m.created_at DESC, m.id LIMIT 1
) hit ON TRUE""" if by_search else "LEFT JOIN (SELECT NULL::uuid AS id, NULL AS content) hit ON TRUE"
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
      {search_filter}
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
          FROM messages m
          {count_filter}) t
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
            THEN NULLIF(regexp_replace(rtrim(page.previous, '/'), '^.*/', ''), '') END AS project,
       hit.id AS message_id, hit.content AS hit_content
FROM total LEFT JOIN page ON TRUE
{hit}
ORDER BY page.last_message_at DESC NULLS LAST, page.id DESC
"""


# A plain `def`, not `async def` like its neighbours: FastAPI runs it in a threadpool, so this
# query (it scans the messages table) can never block the API's event loop.
@router.get("/overview", response_model=ConversationOverviewResponse)
def conversations_overview(
    limit: int = Query(50, ge=1, le=100, description="Number of conversations to return"),
    offset: int = Query(0, ge=0, description="Number of conversations to skip"),
    q: Optional[str] = Query(None, description="Search titles and text, same matches as /api/analytics/search"),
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

    With q every conversation that holds a match is listed, notes included, so the list agrees
    with the Timeline and the palette.
    """
    params = {"limit": limit, "offset": offset, "step_kinds": list(STEP_KIND_VALUES)}
    q = (q or "").strip()  # an empty q or provider means "no filter" (an untouched form field)
    if q:
        params["matches"] = matching_ids(db, q)
    if provider:
        params["provider"] = provider
    rows = db.execute(
        text(_overview_sql(bool(q), bool(provider), not (all_ or q))), params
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
                "message_id": str(row["message_id"]) if row["message_id"] else None,
                "excerpt": excerpt(row["hit_content"] or "", q),
            }
            for row in rows
            if row["id"] is not None  # the left join yields one id-less row when the page is empty
        ],
        "total": rows[0]["total"],  # the total row is always there
        "limit": limit,
        "offset": offset,
    }


# --- GET /api/conversations/{id}/dialog and /steps ----------------------------------------------
# The whole conversation is grouped from a content-free projection; content is read afterwards,
# by id, only for what a page shows. `size` (octet_length) is what lets the byte cut be decided
# before any content is loaded. The projection keeps just the three nuul_sync keys the grouping reads.
PREVIEW_CHARS = 2000

_PROJECTION_SQL = text(
    """
SELECT m.id, m.role, m.created_at,
       jsonb_build_object('nuul_sync', jsonb_build_object(
           'kind', m.meta -> 'nuul_sync' -> 'kind',
           'order', m.meta -> 'nuul_sync' -> 'order',
           'agent_id', m.meta -> 'nuul_sync' -> 'agent_id')) AS meta,
       COALESCE(octet_length(m.content), 0) AS size
FROM messages m WHERE m.conversation_id = :cid
"""
)


def _resolve_conversation(db: Session, conversation_id: str):
    """id, title, provider of a conversation by UUID or session_id; 404 when unknown."""
    if "\x00" in conversation_id:  # psycopg2 rejects NUL in a string literal
        raise HTTPException(status_code=404, detail="Conversation not found")
    try:
        where, value = "c.id = :v", str(uuid.UUID(conversation_id))
    except ValueError:
        where, value = "c.session_id = :v", conversation_id
    found = db.execute(
        text(f"SELECT c.id, c.title, {_OVERVIEW_PROVIDER} AS provider FROM conversations c WHERE {where}"),
        {"v": value},
    ).mappings().first()
    if not found:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return found


def _projected_items(db: Session, conversation_id):
    rows = [dict(r) for r in db.execute(_PROJECTION_SQL, {"cid": conversation_id}).mappings()]
    return build_items(rows)


def _heads(db: Session, ids, chars: int | None):
    """{str(id): content}, whole (chars=None) or its first `chars` characters, for the given ids."""
    if not ids:
        return {}
    column = "m.content" if chars is None else f"left(m.content, {int(chars)})"
    found = db.execute(
        text(f"SELECT m.id, {column} AS body FROM messages m WHERE m.id = ANY(CAST(:ids AS uuid[]))"),
        {"ids": [str(i) for i in ids]},
    )
    return {str(r.id): r.body or "" for r in found}


@router.get("/{conversation_id}/dialog", response_model=ConversationDialogResponse)
def conversation_dialog(
    conversation_id: str,
    offset: int = Query(0, ge=0, description="First item index; ignored when `before` is given"),
    before: Optional[int] = Query(None, ge=0, description="Page ending right before this item index"),
    limit: int = Query(40, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Chronological dialogue: full turns, tool/thinking/subagent steps collapsed to summaries."""
    conversation = _resolve_conversation(db, conversation_id)
    items = _projected_items(db, conversation["id"])
    lo, hi = page_window(items, before=before, limit=limit) if before is not None else page_window(items, start=offset, limit=limit)
    return _dialog_page(db, conversation, items, lo, hi, limit)


@router.get("/at/{message_id}/dialog", response_model=ConversationDialogResponse)
def conversation_dialog_at(message_id: str, limit: int = Query(40, ge=1, le=100), db: Session = Depends(get_db)):
    """The page of the message's conversation that starts at the item holding the message."""
    try:
        mid = str(uuid.UUID(message_id))
    except ValueError:
        raise HTTPException(status_code=404, detail="Message not found")
    cid = db.execute(text("SELECT conversation_id FROM messages WHERE id = :id"), {"id": mid}).scalar()
    if cid is None:
        raise HTTPException(status_code=404, detail="Message not found")
    conversation = _resolve_conversation(db, str(cid))
    items = _projected_items(db, conversation["id"])
    index = item_index(items, mid)
    if index is None:
        raise HTTPException(status_code=404, detail="Message not found")
    lo, hi = page_window(items, start=index, limit=limit)
    return _dialog_page(db, conversation, items, lo, hi, limit)


def _dialog_page(db: Session, conversation, items: list[dict], lo: int, hi: int, limit: int) -> dict:
    page = items[lo:hi]
    turn_ids = [i["row"]["id"] for i in page if i["type"] == "turn"]
    step_rows = [r for i in page if i["type"] == "steps" for r in i["rows"]]
    # a head is needed for tool_call rows (the tool name) and for the sample rows of each steps item
    head_ids = {r["id"] for r in step_rows if row_kind(r) == "tool_call"}
    head_ids.update(r["id"] for i in page if i["type"] == "steps" for r in sorted(i["rows"], key=order_key)[:SAMPLES])
    contents = _heads(db, turn_ids, None)
    heads = _heads(db, list(head_ids), HEAD_CHARS)

    out = []
    for item in page:
        if item["type"] == "turn":
            row = item["row"]
            out.append({
                "type": "turn", "message_id": str(row["id"]), "role": row["role"], "kind": row_kind(row),
                "created_at": row["created_at"], "content": contents.get(str(row["id"]), ""),
            })
            continue
        rows = item["rows"]
        names = {str(r["id"]): tool_name(heads.get(str(r["id"]))) for r in rows if row_kind(r) == "tool_call"}
        summary = steps_summary(rows, {k: v for k, v in names.items() if v})
        samples = [
            {"kind": row_kind(r), "summary": step_summary(row_kind(r), heads.get(str(r["id"])))}
            for r in sorted(rows, key=order_key)[:SAMPLES]
        ]
        out.append({"type": "steps", **summary, "label": "subagent" if item["agent_id"] else None, "samples": samples})

    return {
        "conversation_id": str(conversation["id"]), "title": conversation["title"],
        "provider": conversation["provider"], "total_items": len(items), "offset": lo, "limit": limit,
        "next_offset": hi if hi < len(items) else None, "items": out,
    }


@router.get("/{conversation_id}/steps", response_model=ConversationStepsResponse)
def conversation_steps(
    conversation_id: str,
    first: str = Query(..., description="Id of a message in the steps group to read"),
    after: Optional[str] = Query(None, description="Cursor: the last message id of the previous page"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """One steps group (a tool run or one subagent) row by row, with a truncated preview."""
    conversation = _resolve_conversation(db, conversation_id)
    group = next(
        (i["rows"] for i in _projected_items(db, conversation["id"])
         if i["type"] == "steps" and any(str(r["id"]) == first for r in i["rows"])),
        None,
    )
    if group is None:
        raise HTTPException(status_code=404, detail="Steps group not found")
    start = 0
    if after is not None:
        position = next((n for n, r in enumerate(group) if str(r["id"]) == after), None)
        if position is None:
            raise HTTPException(status_code=404, detail="Cursor not in this steps group")
        start = position + 1
    page = group[start : start + limit]
    previews = _heads(db, [r["id"] for r in page], PREVIEW_CHARS + 1)  # one extra char tells truncation
    return {
        "items": [
            {
                "message_id": str(r["id"]), "kind": row_kind(r), "role": r["role"], "created_at": r["created_at"],
                "preview": previews.get(str(r["id"]), "")[:PREVIEW_CHARS],
                "truncated": len(previews.get(str(r["id"]), "")) > PREVIEW_CHARS,
            }
            for r in page
        ],
        "next_after": str(page[-1]["id"]) if page and start + limit < len(group) else None,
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
