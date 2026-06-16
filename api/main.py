"""
Agentic Knowledge API - Simplified Architecture

Production-ready FastAPI application with pragmatic structure:
- Infrastructure Layer: Database, external services, resilience
- Apps Layer: Business logic modules (analytics, ML, intelligence)
- Routes Layer: FastAPI endpoints with Pydantic validation

Hybrid approach: Simple modules for fast iteration, structured infrastructure for stability.
"""

import logging
from datetime import datetime

from config import get_environment_settings
from core.container import configure_container_from_env
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from websocket_manager import ws_manager

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Get settings
settings = get_environment_settings()

# Configure dependency injection container
configure_container_from_env()

# FastAPI app with enhanced metadata
app = FastAPI(
    title=settings.api_title,
    version="2.0.0",  # Simplified Architecture
    description="""
    Agentic Knowledge API - Pragmatic Hybrid Architecture

    ## Features
    - ✅ Simplified structure for maintainability
    - ✅ Pydantic validation with SQLAlchemy ORM
    - ✅ Comprehensive error handling and logging
    - ✅ Message and conversation management
    - ✅ AI-powered chat with memory and context
    - ✅ Analytics, clustering, and intelligence features
    - ✅ Bulk import functionality

    ## Architecture
    - **Infrastructure**: Database, external APIs, resilience patterns
    - **Apps**: Business logic modules (classifier, clustering, intelligence)
    - **Routes**: FastAPI endpoints with direct business logic calls
    - **Schemas**: Pydantic models for validation
    """,
    debug=getattr(settings, "debug", False),
    contact={"name": "Agentic Knowledge System", "email": "support@agentic.dev"},
    license_info={"name": "MIT", "url": "https://opensource.org/licenses/MIT"},
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for development
    allow_credentials=True,
    allow_methods=[
        "GET",
        "POST",
        "PUT",
        "DELETE",
        "OPTIONS",
    ],  # Explicitly include OPTIONS
    allow_headers=["*"],  # Allow all headers
)

logger.info("️🪶 Kn🦉edge Graph initialized")

# ============================================================================
# ROUTE REGISTRATION
# Tags organized into 8 canonical categories:
# - Messages, Conversations, Search & Analytics, Intelligence,
# - Clustering & Duplicates, Knowledge Graph, Import & Export, System
# ============================================================================

# Intelligence routes
try:
    from routes.analytics.conversation_batch_management import (
        router as conversation_batch_router,
    )
    from routes.analytics.conversation_intelligence import (
        router as conversation_intelligence_router,
    )

    app.include_router(conversation_intelligence_router, tags=["Intelligence"])
    app.include_router(conversation_batch_router, tags=["Intelligence"])
    logger.info("✅ Conversation Intelligence routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Conversation Intelligence not available: {e}")

try:
    from routes.analytics.message_intelligence import (
        router as message_intelligence_router,
    )

    app.include_router(message_intelligence_router, tags=["Intelligence"])
    logger.info("✅ Message Intelligence routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Message Intelligence not available: {e}")

# System routes (Wellness, Memory, Media)
try:
    from routes.wellness import router as wellness_router

    app.include_router(wellness_router, tags=["Mindfulness"])
    logger.info("✅ Wellness routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Wellness not available: {e}")

# Knowledge Graph routes
try:
    from routes.knowledge_graph import router as knowledge_graph_router

    app.include_router(knowledge_graph_router, tags=["Knowledge Graph"])
    logger.info("✅ Knowledge Graph routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Knowledge Graph not available: {e}")

try:
    from routes.kb_suggestions import router as kb_suggestions_router

    app.include_router(kb_suggestions_router, tags=["Knowledge Graph"])
    logger.info("✅ KB Suggestions routes registered")
except ImportError as e:
    logger.warning(f"⚠️ KB Suggestions not available: {e}")

try:
    from routes.memory import router as memory_router

    app.include_router(memory_router, tags=["Memory"])
    logger.info("✅ Memory Management routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Memory Management not available: {e}")

try:
    from routes.deep_analysis import router as deep_analysis_router

    app.include_router(deep_analysis_router, tags=["Knowledge Graph"])
    logger.info("✅ Deep Analysis routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Deep Analysis not available: {e}")

# Search & Analytics routes
try:
    from routes.analytics.tags import router as tags_router

    app.include_router(tags_router, tags=["Search & Analytics"])
    logger.info("✅ Tag Analytics routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Tag Analytics not available: {e}")

try:
    from routes.analytics.stats import router as stats_router

    app.include_router(stats_router, tags=["Search & Analytics"])
    logger.info("✅ Statistics routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Statistics not available: {e}")

# Core routes (Messages, Conversations, Analytics/Search)
try:
    from routes.analytics.analytics import router as analytics_router
    from routes.bulk_import import router as bulk_import_router
    from routes.conversations import router as conversations_router
    from routes.messages import router as messages_router

    app.include_router(analytics_router, tags=["Search & Analytics"])
    app.include_router(bulk_import_router, tags=["Import & Export"])
    app.include_router(conversations_router, tags=["Conversations"])
    app.include_router(messages_router, tags=["Messages"])
    logger.info("✅ Core routes registered (Messages, Conversations, Analytics)")
except ImportError as e:
    logger.warning(f"⚠️ Core routes not available: {e}")

# NOTE: clusters_router removed - use /api/analytics/clustering/* instead

# Import & Export routes
try:
    from routes.analytics.qdrant_export import router as qdrant_export_router

    app.include_router(
        qdrant_export_router, prefix="/api/analytics", tags=["Import & Export"]
    )
    logger.info("✅ Qdrant Export routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Qdrant Export routes not available: {e}")

# Media routes
try:
    from routes.media import router as media_router

    app.include_router(media_router, prefix="/api/media", tags=["Media"])
    logger.info("✅ Media routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Media routes not available: {e}")

# Clustering & Duplicates routes
try:
    from routes.analytics.clusters import router as clusters_router

    # Note: clusters.py already sets prefix="/api/analytics" on its router
    app.include_router(clusters_router, tags=["Clustering & Duplicates"])
    logger.info("✅ Clustering routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Clustering routes not available: {e}")

try:
    from routes.analytics.duplicates import router as duplicates_router

    app.include_router(
        duplicates_router, prefix="/api/analytics", tags=["Clustering & Duplicates"]
    )
    logger.info("✅ Duplicate Detection routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Duplicate Detection routes not available: {e}")

logger.info("✅ All routes registered")


# Health check endpoint
@app.get("/health", tags=["System"])
async def health_check():
    """
    Comprehensive health check for the API.

    Returns system status, version info, architecture details, and resilience status.
    """
    from infrastructure.resilience import get_all_circuit_breaker_status

    # Get circuit breaker status
    circuit_breakers = get_all_circuit_breaker_status()

    # Determine overall health based on circuit breaker state
    overall_status = "healthy"
    if any(cb["state"] == "open" for cb in circuit_breakers.values()):
        overall_status = "degraded"

    return {
        "status": overall_status,
        "timestamp": datetime.utcnow().isoformat(),
        "version": "2.0.0",
        "architecture": "Simplified Hybrid Architecture",
        "layers": {
            "infrastructure": "✅ Database, External APIs, Resilience",
            "apps": "✅ Business Logic Modules (Classifier, Clustering, Intelligence)",
            "routes": "✅ FastAPI Endpoints with Pydantic Validation",
        },
        "components": {
            "database": "✅ PostgreSQL + pgvector",
            "error_handling": "✅ Comprehensive exception handling",
            "logging": "✅ Structured logging",
            "validation": "✅ Pydantic schemas",
        },
        "resilience": {
            "circuit_breakers": circuit_breakers,
            "retry_logic": "✅ Exponential backoff (3 retries: 1s, 2s, 4s)",
            "timeout_handling": "✅ 30s timeout on external API calls",
        },
    }


# Root endpoint
@app.get("/", tags=["System"])
async def root():
    """
    API root with architecture information.
    """
    return {
        "message": "Agentic Knowledge API - Simplified Hybrid Architecture",
        "version": "2.0.0",
        "philosophy": "Pragmatic over Purist",
        "architecture": {
            "pattern": "Hybrid - Simple modules for speed, structured infrastructure for stability",
            "layers": ["Infrastructure", "Apps", "Routes"],
            "benefits": [
                "Fast iteration on ML/analytics features",
                "Maintainable and understandable code",
                "Production-grade resilience patterns",
                "Minimal overhead, maximum clarity",
            ],
        },
        "endpoints": {
            "docs": "/docs",
            "health": "/health",
            "messages": "/api/messages",
            "conversations": "/api/conversations",
            "analytics": "/api/analytics/*",
            "bulk_import": "/api/bulk-import/*",
        },
    }


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint for real-time push events.
    Clients receive events like context_ready after note processing finishes.
    """
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()  # keep-alive / client pings
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


# Background task: Batch classification
async def batch_classify_unclassified_messages():
    """
    Background task that runs every 5 minutes to classify unclassified messages.
    Cost optimization: Batch processing reduces per-message overhead.
    """
    import asyncio
    import uuid

    from apps.classifier import classify_text, openai_circuit_breaker
    from infrastructure.resilience import CircuitBreakerOpenError
    from models import Classification, ClassificationTag, get_db
    from sqlalchemy import text

    while True:
        try:
            await asyncio.sleep(300)  # 5 minutes

            # Check circuit breaker status before starting batch
            circuit_status = openai_circuit_breaker.get_status()
            if circuit_status["state"] == "open":
                logger.warning(
                    f"⚠️  Skipping batch classification: Circuit breaker is OPEN "
                    f"({circuit_status['failure_count']} failures). "
                    f"Will retry in next cycle."
                )
                continue

            db = next(get_db())
            try:
                # Find unclassified messages
                query = text(
                    """
                    SELECT m.id, m.content
                    FROM messages m
                    LEFT JOIN classifications c ON c.message_id = m.id
                    WHERE c.id IS NULL
                        AND m.role = 'user'
                        AND LENGTH(TRIM(m.content)) >= 10
                    LIMIT 50
                """
                )
                result = db.execute(query)
                unclassified = result.fetchall()

                if unclassified:
                    logger.info(f"🏷️  Batch classifying {len(unclassified)} messages...")

                    successful = 0
                    failed = 0
                    circuit_broken = False

                    for row in unclassified:
                        try:
                            # Classify message
                            classification_data = await classify_text(row.content)

                            # Check if classification failed due to circuit breaker
                            if classification_data.get("intent") == "circuit_open":
                                circuit_broken = True
                                logger.warning(
                                    f"🔴 Circuit breaker opened during batch processing. "
                                    f"Stopping batch after {successful} successful, {failed} failed."
                                )
                                break

                            # Store classification
                            classification = Classification(
                                message_id=uuid.UUID(str(row.id)),
                                intent=classification_data.get("intent", "unknown"),
                                confidence=classification_data.get("confidence", 0),
                                summary=classification_data.get("summary", ""),
                            )
                            db.add(classification)
                            db.commit()
                            db.refresh(classification)

                            # Store tags
                            for tag in classification_data.get("tags", []):
                                tag_obj = ClassificationTag(
                                    classification_id=classification.id, tag=tag
                                )
                                db.add(tag_obj)

                            db.commit()
                            successful += 1

                        except Exception as e:
                            failed += 1
                            logger.error(
                                f"Classification failed for message {row.id}: {e}"
                            )
                            db.rollback()

                            # Stop batch if error rate is too high (>50%)
                            total_processed = successful + failed
                            if (
                                total_processed >= 10
                                and (failed / total_processed) > 0.5
                            ):
                                logger.error(
                                    f"⚠️  High error rate detected ({failed}/{total_processed}). "
                                    f"Stopping batch processing."
                                )
                                break

                    # Log completion summary
                    if circuit_broken:
                        logger.info(
                            f"⚠️  Batch classification paused: Circuit breaker opened. "
                            f"Processed {successful} successfully, {failed} failed."
                        )
                    else:
                        logger.info(
                            f"✅ Batch classification completed: "
                            f"{successful} successful, {failed} failed out of {len(unclassified)} messages"
                        )

            finally:
                db.close()

        except Exception as e:
            logger.error(f"Batch classification error: {e}")


# Background task: Deep connection analysis (Layer 2)
async def batch_deep_analyze_messages():
    """
    Background task that runs hourly to perform deep LLM analysis on messages.
    Layer 2: Discovers non-obvious connections (dream→project, trauma→healing).
    """
    import asyncio
    from datetime import datetime

    from apps.deep_connection_analyzer import DeepConnectionAnalyzer
    from apps.message_intelligence import MessageIntelligenceService
    from models import Message, get_db
    from sqlalchemy import text

    # Initialize deep analyzer
    intelligence_service = MessageIntelligenceService()
    deep_analyzer = DeepConnectionAnalyzer(
        openai_client=intelligence_service.openai_client,
        model="gpt-4o-mini",  # Cost-effective for batch processing
        min_cosine_threshold=0.35,  # COST: raised 0.2->0.35 so only stronger candidate pairs hit the API
        min_confidence_threshold=0.6,
    )

    while True:
        try:
            await asyncio.sleep(3600)  # 1 hour

            db = next(get_db())
            try:
                # Find messages needing deep analysis
                # Priority: Messages with KB edges but no deep analysis yet
                query = text(
                    """
                    SELECT DISTINCT m.id, m.content, m.created_at
                    FROM messages m
                    JOIN kb_edge e ON e.source_id = m.id
                    WHERE m.deep_analyzed_at IS NULL
                        AND m.role = 'user'
                        AND LENGTH(TRIM(m.content)) >= 20
                        AND m.embedding IS NOT NULL
                    ORDER BY m.created_at DESC
                    LIMIT 20
                """
                )
                result = db.execute(query)
                messages_to_analyze = result.fetchall()

                if messages_to_analyze:
                    logger.info(
                        f"🧠 Deep analyzing {len(messages_to_analyze)} messages "
                        f"(Layer 2: dream→project, trauma→healing)"
                    )

                    for row in messages_to_analyze:
                        try:
                            message_id = row.id

                            # Perform deep analysis on top-K candidates
                            deep_connections = (
                                await deep_analyzer.analyze_message_batch(
                                    message_id=message_id, top_k=5, db=db  # COST: top_k 15->5 (~-67% deep-analysis LLM calls)
                                )
                            )

                            if deep_connections:
                                # Update KB edges with deep analysis
                                updated_count = await deep_analyzer.update_kb_edges_with_deep_analysis(
                                    message_id=message_id,
                                    deep_connections=deep_connections,
                                    db=db,
                                )

                                logger.info(
                                    f"  ✅ Message {message_id}: "
                                    f"{len(deep_connections)} deep connections, "
                                    f"{updated_count} edges updated"
                                )

                            # Mark as analyzed
                            message = (
                                db.query(Message)
                                .filter(Message.id == message_id)
                                .first()
                            )
                            if message:
                                message.deep_analyzed_at = datetime.utcnow()
                                db.commit()

                        except Exception as e:
                            logger.error(
                                f"Deep analysis failed for message {row.id}: {e}"
                            )
                            db.rollback()

                    logger.info(
                        f"✅ Deep analysis batch completed: "
                        f"{len(messages_to_analyze)} messages analyzed"
                    )
                else:
                    logger.debug("No messages needing deep analysis")

            finally:
                db.close()

        except Exception as e:
            logger.error(f"Deep analysis background task error: {e}")


# Application startup event
@app.on_event("startup")
async def startup_event():
    """Initialize application on startup."""
    logger.info("🚀 Agentic Knowledge API starting up...")

    # Start background tasks
    import asyncio

    # COST OPTIMIZATION: Disabled automatic batch classification (was running every 5 min!)
    # This was classifying 50 messages every 5 minutes = 600/hour = 14,400/day
    # Re-enable only if you need automatic classification of old messages
    # asyncio.create_task(batch_classify_unclassified_messages())
    # logger.info("🏷️ Background task started: Batch classification (every 5 min)")
    logger.info(
        "💰 COST SAVINGS: Automatic batch classification DISABLED (use auto_classify=True to classify manually)"
    )

    asyncio.create_task(batch_deep_analyze_messages())
    logger.info("🧠 Background task started: Deep analysis Layer 2 (hourly)")
    logger.info("✨ API ready for requests!")


# Application shutdown event
@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on application shutdown."""
    logger.info("🛑 Agentic Knowledge API shutting down...")
    logger.info("👋 Shutdown complete")


if __name__ == "__main__":
    import uvicorn

    logger.info("🎯 Starting Agentic Knowledge API in development mode")
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="info",
        access_log=True,
        reload=True,  # Development mode
    )
