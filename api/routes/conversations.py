import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from models import Classification, ClassificationTag, Conversation, Message, get_db
from schemas import ConversationResponse, MessageResponse
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/conversations")


def determine_conversation_source(messages: List[Message]) -> str:
    """
    Determine conversation source based on message types and metadata.
    Priority: message metadata > message_type > fallback to 'direct'
    """
    if not messages:
        return "direct"
    
    # Check message meta sources first (highest priority)
    for message in messages:
        if message.meta and isinstance(message.meta, dict):
            meta_source = message.meta.get('source')
            if meta_source:
                if 'chatgpt' in meta_source.lower():
                    return "chatgpt"
                elif 'bulk' in meta_source.lower() or 'file' in meta_source.lower():
                    return "file"
    
    # Check message types
    message_types = set(msg.message_type for msg in messages if msg.message_type)
    
    if any('chatgpt' in mt.lower() for mt in message_types):
        return "chatgpt"
    elif any(mt in ['bulk_import', 'file_import'] for mt in message_types):
        return "file"
    
    # Default fallback
    return "direct"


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
                    classification=classification_data,
                )
            )
        
        # Determine source from preview messages
        detected_source = determine_conversation_source(messages)
        
        conversation_responses.append(
            ConversationResponse(
                id=str(conversation.id),
                session_id=conversation.session_id,
                title=conversation.title,
                source=detected_source,
                created_at=conversation.created_at,
                updated_at=conversation.updated_at,
                messages=message_responses,  # Preview messages
                message_count=message_count,  # Total count
            )
        )
    
    return conversation_responses


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(conversation_id: str, db: Session = Depends(get_db)):
    """Get conversation with all messages and classifications"""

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

        message_responses.append(
            MessageResponse(
                id=str(message.id),
                conversation_id=str(message.conversation_id),
                role=message.role,
                content=message.content,
                message_type=message.message_type,
                created_at=message.created_at,
                classification=classification_data,
            )
        )

    # Determine correct source from messages
    detected_source = determine_conversation_source(messages)
    
    return ConversationResponse(
        id=str(conversation.id),
        session_id=conversation.session_id,
        title=conversation.title,
        source=detected_source,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=message_responses,
        message_count=len(message_responses),
    )
