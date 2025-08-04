import asyncio
import uuid
from datetime import datetime

from apps.classifier import classify_text
from apps.dynamic_clustering import auto_cluster_update
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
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
