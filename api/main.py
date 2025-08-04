import asyncio
import os
import uuid
from datetime import datetime
from typing import List, Optional

from apps.classifier import classify_text
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import JSON, Column, DateTime, Integer, String, Text, create_engine
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import Session, sessionmaker

# Database setup
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://agent:secret@postgres:5432/agentic"
)
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# Models
class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(String(255), unique=True, nullable=False)
    title = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    meta = Column(JSON, default={})


class Message(Base):
    __tablename__ = "messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(UUID(as_uuid=True), nullable=False)
    role = Column(String(50), nullable=False)
    content = Column(Text, nullable=False)
    message_type = Column(String(100), default="text")
    created_at = Column(DateTime, default=datetime.utcnow)
    meta = Column(JSON, default={})


class Classification(Base):
    __tablename__ = "classifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id = Column(UUID(as_uuid=True), nullable=False)
    intent = Column(String(255))
    confidence = Column(Integer)
    summary = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class ClassificationTag(Base):
    __tablename__ = "classification_tags"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    classification_id = Column(UUID(as_uuid=True), nullable=False)
    tag = Column(String(255), nullable=False)


# Pydantic models
class MessageCreate(BaseModel):
    session_id: str
    content: str
    role: str = "user"
    message_type: str = "text"
    meta: Optional[dict] = {}


class ClassificationCreate(BaseModel):
    intent: str
    confidence: Optional[int] = None
    summary: Optional[str] = None
    tags: List[str] = []


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    message_type: str
    created_at: datetime
    classification: Optional[dict] = None


class ConversationResponse(BaseModel):
    id: str
    session_id: str
    title: Optional[str]
    created_at: datetime
    updated_at: datetime
    messages: List[MessageResponse]
    message_count: int


# FastAPI app
app = FastAPI(title="Agentic Knowledge API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# API Routes
@app.post("/api/messages", response_model=dict)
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


async def process_classification(message_id: str, content: str):
    """Background task for classification"""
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


@app.get("/api/conversations/{conversation_id}", response_model=ConversationResponse)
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


@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.utcnow()}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
