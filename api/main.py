import asyncio
import os
import uuid
from datetime import datetime
from typing import List, Optional

from apps.classifier import classify_text
from apps.knowledge_analyzer import AgenticKnowledgeGraphAnalyzer
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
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


# Analytics endpoints
@app.post("/api/analytics/run-analysis")
async def run_knowledge_analysis(background_tasks: BackgroundTasks):
    """Trigger vollständige Knowledge Graph Analyse"""

    def run_analysis():
        import asyncio

        async def analyze():
            analyzer = AgenticKnowledgeGraphAnalyzer()
            return await analyzer.run_full_analysis()

        return asyncio.run(analyze())

    # Als Background Task ausführen
    background_tasks.add_task(run_analysis)

    return {
        "status": "started",
        "message": "Knowledge graph analysis started in background",
    }


@app.get("/api/analytics/search")
async def semantic_search(query: str, limit: int = 10):
    """Semantische Suche in der Knowledge Base"""

    analyzer = AgenticKnowledgeGraphAnalyzer()

    try:
        # Quick setup ohne full analysis
        await analyzer.load_data_from_db()
        analyzer.setup_qdrant_collection()

        results = analyzer.semantic_search(query, limit=limit)

        return {"query": query, "results": results, "count": len(results)}

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search error: {str(e)}")


@app.get("/api/analytics/suggest-tags")
async def suggest_tags(content: str, n_suggestions: int = 5):
    """Tag-Vorschläge für neuen Content"""

    analyzer = AgenticKnowledgeGraphAnalyzer()

    try:
        await analyzer.load_data_from_db()
        analyzer.setup_qdrant_collection()

        suggestions = analyzer.suggest_tags_for_content(content, n_suggestions)

        return {
            "content": content[:100] + "..." if len(content) > 100 else content,
            "suggestions": suggestions,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Tag suggestion error: {str(e)}")


@app.get("/api/analytics/clusters")
async def get_clusters():
    """Aktuelle Cluster-Informationen abrufen"""

    try:
        # Read from saved analysis report
        import json
        import os

        report_path = "knowledge_analysis_report.json"
        if os.path.exists(report_path):
            with open(report_path, "r", encoding="utf-8") as f:
                report = json.load(f)

            return {
                "tag_clusters": report.get("tag_clusters", {}),
                "content_clusters": report.get("content_clusters", {}),
                "statistics": report.get("cluster_statistics", {}),
                "last_updated": report.get("timestamp"),
            }
        else:
            return {
                "message": "No analysis report found. Run analysis first.",
                "tag_clusters": {},
                "content_clusters": {},
                "statistics": {},
            }

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Cluster retrieval error: {str(e)}"
        )


@app.get("/api/analytics/duplicates")
async def find_duplicates(threshold: float = 0.95):
    """Finde potentielle Duplikate"""

    analyzer = AgenticKnowledgeGraphAnalyzer()

    try:
        await analyzer.load_data_from_db()
        analyzer.setup_qdrant_collection()

        duplicates = analyzer.detect_duplicates(similarity_threshold=threshold)

        return {
            "threshold": threshold,
            "duplicates": duplicates,
            "count": len(duplicates),
        }

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Duplicate detection error: {str(e)}"
        )


@app.get("/api/analytics/stats")
async def get_analytics_stats():
    """Grundlegende Analytics Statistiken"""

    try:
        with engine.connect() as conn:
            # Basic counts
            conv_count = conn.execute(
                text("SELECT COUNT(*) FROM conversations")
            ).scalar()
            msg_count = conn.execute(
                text("SELECT COUNT(*) FROM messages WHERE role = 'user'")
            ).scalar()
            class_count = conn.execute(
                text("SELECT COUNT(*) FROM classifications")
            ).scalar()
            tag_count = conn.execute(
                text("SELECT COUNT(*) FROM classification_tags WHERE tag != 'error'")
            ).scalar()
            unique_tags = conn.execute(
                text(
                    "SELECT COUNT(DISTINCT tag) FROM classification_tags WHERE tag != 'error'"
                )
            ).scalar()

            # Recent activity
            recent_messages = conn.execute(
                text(
                    """
                SELECT COUNT(*) FROM messages 
                WHERE created_at > NOW() - INTERVAL '7 days' AND role = 'user'
            """
                )
            ).scalar()

            return {
                "conversations": conv_count,
                "messages": msg_count,
                "classifications": class_count,
                "tags": tag_count,
                "unique_tags": unique_tags,
                "recent_messages_7d": recent_messages,
                "timestamp": datetime.utcnow(),
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Stats error: {str(e)}")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
