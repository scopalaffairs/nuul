import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from models import Classification, ClassificationTag, Conversation, Message, get_db
from schemas import ConversationResponse, MessageResponse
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
