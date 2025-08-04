import asyncio
import json
import os
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from apps.classifier import classify_text
from apps.dynamic_clustering import (
    DynamicClusteringSystem,
    auto_cluster_update,
    search_with_clusters,
)
from apps.main_analyzer import MainKnowledgeAnalyzer
from apps.quick_analyzer_qdrant import QuickAnalyzerWithQdrant
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query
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
            analyzer = MainKnowledgeAnalyzer()
            return await analyzer.run_full_analysis()

        return asyncio.run(analyze())

    # Als Background Task ausführen
    background_tasks.add_task(run_analysis)

    return {
        "status": "started",
        "message": "Knowledge graph analysis started in background",
    }


@app.get("/api/analytics/search")
async def semantic_search(
    query: str = Query(..., description="Search query"),
    limit: int = Query(10, ge=1, le=50, description="Maximum number of results"),
    search_type: str = Query(
        "quick", regex="^(quick|dynamic)$", description="Search method"
    ),
):
    """Semantic search through knowledge base"""

    try:
        if search_type == "dynamic":
            # Use dynamic clustering search
            from apps.dynamic_clustering import DynamicClusteringSystem

            system = DynamicClusteringSystem()

            # Load current clustering state if available
            if os.path.exists("/tmp/clustering_state.json"):
                with open("/tmp/clustering_state.json", "r") as f:
                    state = json.load(f)
                    system.current_clusters = {
                        int(k): v for k, v in state["clusters"].items()
                    }
                    system.last_update = datetime.fromisoformat(state["last_update"])

            # Run search
            results = await system.smart_search_with_clusters(query, limit)
            search_method = "dynamic"

        else:  # quick (default)
            # Use quick analyzer
            from apps.quick_analyzer_qdrant import QuickAnalyzerWithQdrant

            analyzer = QuickAnalyzerWithQdrant()

            # Load data and search
            await analyzer.load_data_from_db()
            results = analyzer.find_similar_messages(query, limit)
            search_method = "quick"

        # Ensure results is a list
        if results is None:
            results = []

        # Format response
        return {
            "query": query,
            "results": results,
            "result_count": len(results),
            "search_type": search_method,
            "timestamp": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        import traceback

        print(f"Search error: {e}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Search error: {str(e)}")


@app.get("/api/analytics/suggest-tags")
async def suggest_tags(content: str, n_suggestions: int = 5):
    """Tag-Vorschläge für neuen Content"""

    analyzer = MainKnowledgeAnalyzer()

    try:
        # await analyzer.load_data_from_db()
        # analyzer.setup_qdrant_collection()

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

    analyzer = MainKnowledgeAnalyzer()

    try:
        # await analyzer.load_data_from_db()
        # analyzer.setup_qdrant_collection()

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


# Pydantic Models für API Responses
class AnalyticsStatus(BaseModel):
    status: str
    message: str
    timestamp: datetime
    details: Optional[Dict[str, Any]] = None


class ClusterInfo(BaseModel):
    cluster_id: int
    tags: List[str]
    tag_count: int
    total_usage: int
    avg_usage: float


class SearchResult(BaseModel):
    rank: int
    score: float
    type: str
    content: str
    tags: List[str]
    clusters: Optional[List[int]] = None


class SearchResponse(BaseModel):
    query: str
    results: List[SearchResult]
    result_count: int
    search_type: str
    timestamp: datetime


class ClusterUpdateResponse(BaseModel):
    updated: bool
    reason: str
    cluster_count: Optional[int] = None
    new_clusters: Optional[List[ClusterInfo]] = None
    timestamp: datetime


# Analytics Endpoints


@app.get("/api/analytics/status", response_model=AnalyticsStatus)
async def get_analytics_status():
    """Get current analytics system status"""
    try:
        # Check database stats
        with engine.connect() as conn:
            stats = {
                "messages": conn.execute(
                    text("SELECT COUNT(*) FROM messages WHERE role = 'user'")
                ).scalar(),
                "conversations": conn.execute(
                    text("SELECT COUNT(*) FROM conversations")
                ).scalar(),
                "classifications": conn.execute(
                    text("SELECT COUNT(*) FROM classifications")
                ).scalar(),
                "tags": conn.execute(
                    text(
                        "SELECT COUNT(*) FROM classification_tags WHERE tag != 'error'"
                    )
                ).scalar(),
                "unique_tags": conn.execute(
                    text(
                        "SELECT COUNT(DISTINCT tag) FROM classification_tags WHERE tag != 'error'"
                    )
                ).scalar(),
            }

        # Check if clustering state exists
        clustering_state_exists = os.path.exists("/tmp/clustering_state.json")
        last_clustering = None

        if clustering_state_exists:
            try:
                with open("/tmp/clustering_state.json", "r") as f:
                    state = json.load(f)
                    last_clustering = state.get("last_update")
            except:
                pass

        return AnalyticsStatus(
            status="healthy",
            message="Analytics system operational",
            timestamp=datetime.utcnow(),
            details={
                **stats,
                "clustering_available": clustering_state_exists,
                "last_clustering": last_clustering,
            },
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analytics status error: {str(e)}")


@app.post("/api/analytics/cluster-update", response_model=ClusterUpdateResponse)
async def trigger_cluster_update(
    background_tasks: BackgroundTasks,
    force: bool = Query(False, description="Force update even if not needed"),
):
    """Trigger clustering update (auto-detects if needed or force)"""

    def run_cluster_update():
        """Background task for clustering"""
        try:
            system = DynamicClusteringSystem()

            if force:
                system.last_update = None  # Force update

            result = asyncio.run(system.auto_update_system())

            # Save result for retrieval
            with open("/tmp/last_cluster_result.json", "w") as f:
                json.dump(result, f, default=str)

            return result

        except Exception as e:
            error_result = {
                "updated": False,
                "reason": f"Error: {str(e)}",
                "timestamp": datetime.utcnow().isoformat(),
            }

            with open("/tmp/last_cluster_result.json", "w") as f:
                json.dump(error_result, f)

            return error_result

    # Start background task
    background_tasks.add_task(run_cluster_update)

    return ClusterUpdateResponse(
        updated=True,
        reason="Clustering update started in background",
        timestamp=datetime.utcnow(),
    )


@app.get("/api/analytics/cluster-status", response_model=ClusterUpdateResponse)
async def get_cluster_status():
    """Get status of last clustering operation"""
    try:
        if os.path.exists("/tmp/last_cluster_result.json"):
            with open("/tmp/last_cluster_result.json", "r") as f:
                result = json.load(f)

            # Convert to response format
            cluster_info = []
            if "clusters" in result and result["clusters"]:
                for cluster_id, tags in result["clusters"].items():
                    cluster_info.append(
                        ClusterInfo(
                            cluster_id=int(cluster_id),
                            tags=tags,
                            tag_count=len(tags),
                            total_usage=0,  # Could calculate this
                            avg_usage=0.0,
                        )
                    )

            return ClusterUpdateResponse(
                updated=result.get("updated", False),
                reason=result.get("reason", "Unknown"),
                cluster_count=len(cluster_info),
                new_clusters=cluster_info,
                timestamp=datetime.fromisoformat(
                    result.get("timestamp", datetime.utcnow().isoformat())
                ),
            )
        else:
            return ClusterUpdateResponse(
                updated=False,
                reason="No clustering operation found",
                timestamp=datetime.utcnow(),
            )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cluster status error: {str(e)}")


@app.get("/api/analytics/search", response_model=SearchResponse)
async def semantic_search(
    query: str = Query(..., description="Search query"),
    limit: int = Query(10, ge=1, le=50, description="Maximum number of results"),
    search_type: str = Query(
        "auto", regex="^(auto|quick|dynamic)$", description="Search method"
    ),
):
    """Semantic search through knowledge base"""
    try:
        if search_type == "dynamic":
            # Use dynamic clustering search
            system = DynamicClusteringSystem()

            # Load current clustering state
            if os.path.exists("/tmp/clustering_state.json"):
                with open("/tmp/clustering_state.json", "r") as f:
                    state = json.load(f)
                    system.current_clusters = {
                        int(k): v for k, v in state["clusters"].items()
                    }
                    system.last_update = datetime.fromisoformat(state["last_update"])

            results = await system.smart_search_with_clusters(query, limit)
            search_method = "dynamic"

        elif search_type == "quick":
            # Use MainKnowledgeAnalyzer with quick mode
            from apps.main_analyzer import MainKnowledgeAnalyzer

            analyzer = MainKnowledgeAnalyzer(use_premium=False)
            results = await analyzer.semantic_search(query, limit)
            search_method = "quick"

        else:  # auto
            # Use MainKnowledgeAnalyzer with auto-detection
            from apps.main_analyzer import MainKnowledgeAnalyzer

            analyzer = MainKnowledgeAnalyzer(use_premium=True)
            results = await analyzer.semantic_search(query, limit)
            search_method = "auto"

        # Convert results to response format
        search_results = []

        # Handle different result formats
        if isinstance(results, list):
            for i, result in enumerate(results):
                if isinstance(result, dict):
                    search_results.append(
                        SearchResult(
                            rank=result.get("rank", i + 1),
                            score=result.get("score", result.get("similarity", 0.0)),
                            type=result.get("type", "message"),
                            content=result.get("content", ""),
                            tags=result.get("tags", []),
                            clusters=result.get("clusters", []),
                        )
                    )
                else:
                    # Handle simple result format
                    search_results.append(
                        SearchResult(
                            rank=i + 1,
                            score=0.0,
                            type="message",
                            content=str(result)[:200],
                            tags=[],
                            clusters=[],
                        )
                    )

        return SearchResponse(
            query=query,
            results=search_results,
            result_count=len(search_results),
            search_type=search_method,
            timestamp=datetime.utcnow(),
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search error: {str(e)}")


@app.get("/api/analytics/clusters")
async def get_current_clusters():
    """Get current cluster information"""
    try:
        if os.path.exists("/tmp/clustering_state.json"):
            with open("/tmp/clustering_state.json", "r") as f:
                state = json.load(f)

            clusters_info = []
            for cluster_id, tags in state["clusters"].items():
                clusters_info.append(
                    {
                        "cluster_id": int(cluster_id),
                        "tags": tags,
                        "tag_count": len(tags),
                    }
                )

            return {
                "clusters": clusters_info,
                "cluster_count": len(clusters_info),
                "total_tags": state.get("total_tags", 0),
                "last_update": state.get("last_update"),
                "status": "available",
            }
        else:
            return {
                "clusters": [],
                "cluster_count": 0,
                "total_tags": 0,
                "last_update": None,
                "status": "no_clustering_data",
            }

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Clusters retrieval error: {str(e)}"
        )


@app.post("/api/analytics/suggest-tags")
async def suggest_tags_for_content(
    content: str = Query(..., description="Content to analyze for tag suggestions"),
    limit: int = Query(5, ge=1, le=20, description="Maximum number of suggestions"),
):
    """Get tag suggestions for given content"""
    try:
        # Use quick analyzer for tag suggestions
        analyzer = QuickAnalyzerWithQdrant()
        # await analyzer.load_data_from_db()

        # Simple TF-IDF based suggestions
        if len(analyzer.tags_df) > 0:
            unique_tags = analyzer.tags_df["tag"].unique().tolist()

            # Create simple suggestion based on word overlap
            content_words = set(content.lower().split())
            suggestions = []

            for tag in unique_tags:
                tag_words = set(tag.lower().split())
                overlap = len(content_words.intersection(tag_words))

                if overlap > 0:
                    usage_count = len(analyzer.tags_df[analyzer.tags_df["tag"] == tag])
                    suggestions.append(
                        {
                            "tag": tag,
                            "similarity": overlap
                            / max(len(content_words), len(tag_words)),
                            "confidence": (
                                "high"
                                if overlap >= 2
                                else "medium" if overlap == 1 else "low"
                            ),
                            "usage_count": usage_count,
                        }
                    )

            # Sort by similarity and take top results
            suggestions.sort(key=lambda x: x["similarity"], reverse=True)
            suggestions = suggestions[:limit]

            return {
                "content_preview": (
                    content[:100] + "..." if len(content) > 100 else content
                ),
                "suggestions": suggestions,
                "suggestion_count": len(suggestions),
            }
        else:
            return {
                "content_preview": (
                    content[:100] + "..." if len(content) > 100 else content
                ),
                "suggestions": [],
                "suggestion_count": 0,
                "message": "No existing tags for suggestions",
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Tag suggestion error: {str(e)}")


# Webhook endpoint for automatic clustering after message creation
@app.post("/api/analytics/auto-update-hook")
async def auto_update_hook(background_tasks: BackgroundTasks):
    """Webhook to trigger automatic clustering check after new messages"""

    def check_and_update():
        try:
            # Only update if significant changes
            system = DynamicClusteringSystem()
            result = asyncio.run(system.auto_update_system())

            with open("/tmp/auto_update_log.json", "w") as f:
                json.dump(
                    {"timestamp": datetime.utcnow().isoformat(), "result": result},
                    f,
                    default=str,
                )

        except Exception as e:
            with open("/tmp/auto_update_log.json", "w") as f:
                json.dump(
                    {"timestamp": datetime.utcnow().isoformat(), "error": str(e)}, f
                )

    background_tasks.add_task(check_and_update)

    return {"status": "auto_update_triggered", "timestamp": datetime.utcnow()}


# Enhanced create_message endpoint with auto-clustering
@app.post("/api/messages/enhanced", response_model=dict)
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


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
