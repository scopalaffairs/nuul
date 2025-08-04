import uuid

from fastapi import APIRouter, Depends, HTTPException
from models import Classification, ClassificationTag, Conversation, Message, get_db
from schemas import ConversationResponse, MessageResponse
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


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
        .order_by(Message.created_at)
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

    return ConversationResponse(
        id=str(conversation.id),
        session_id=conversation.session_id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=message_responses,
        message_count=len(message_responses),
    )
