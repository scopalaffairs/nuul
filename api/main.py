"""
Agentic Knowledge API - Simplified Architecture

Production-ready FastAPI application with pragmatic structure:
- Infrastructure Layer: Database, external services, resilience
- Apps Layer: Business logic modules (analytics, ML, intelligence)
- Routes Layer: FastAPI endpoints with Pydantic validation

Hybrid approach: Simple modules for fast iteration, structured infrastructure for stability.
"""

import importlib
import logging
import os
from datetime import datetime

from config import get_environment_settings
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from websocket_manager import ws_manager

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Get settings
settings = get_environment_settings()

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
    license_info={"name": "AGPL-3.0", "url": "https://www.gnu.org/licenses/agpl-3.0.html"},
)

# CORS Middleware — origins from CORS_ORIGINS env (comma-separated).
# Not "*": with no login, "*" lets any website open in the browser read and
# change the notes. The frontend only needs CORS from localhost:5173 (it calls
# http://localhost:8000 there); anywhere else it goes same-origin through nginx.
_cors_origins = [
    o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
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

# ----------------------------------------------------------------------------
# Declarative router registry. Each entry:
#   (module_path, router_attr, include_router_kwargs, optional)
#
# Required routers (optional=False) are imported eagerly: a broken import now
# FAILS STARTUP LOUDLY instead of silently dropping endpoints as runtime 404s.
# The previous try/except-ImportError wall hid missing routers — e.g. it was
# masking that routes.analytics.duplicates does not exist in this codebase.
#
# optional=True is reserved for routers known to be absent here, so a fresh
# checkout boots with the exact same route surface as production.
# Order, prefixes and tags below are preserved verbatim from the old block.
# ----------------------------------------------------------------------------
_ROUTE_REGISTRY = [
    ("routes.analytics.conversation_intelligence", "router", {"tags": ["Intelligence"]}, False),
    ("routes.analytics.conversation_batch_management", "router", {"tags": ["Intelligence"]}, False),
    ("routes.analytics.message_intelligence", "router", {"tags": ["Intelligence"]}, False),
    ("routes.wellness", "router", {"tags": ["Mindfulness"]}, False),
    ("routes.knowledge_graph", "router", {"tags": ["Knowledge Graph"]}, False),
    ("routes.lookup", "router", {"tags": ["Lookup"]}, False),
    ("routes.kb_suggestions", "router", {"tags": ["Knowledge Graph"]}, False),
    ("routes.memory", "router", {"tags": ["Memory"]}, False),
    ("routes.deep_analysis", "router", {"tags": ["Knowledge Graph"]}, False),
    ("routes.analytics.tags", "router", {"tags": ["Search & Analytics"]}, False),
    ("routes.analytics.stats", "router", {"tags": ["Search & Analytics"]}, False),
    ("routes.analytics.analytics", "router", {"tags": ["Search & Analytics"]}, False),
    ("routes.recall", "router", {"tags": ["Search & Analytics"]}, False),
    ("routes.bulk_import", "router", {"tags": ["Import & Export"]}, False),
    ("routes.uploads", "router", {"tags": ["Uploads"]}, False),
    ("routes.conversations", "router", {"tags": ["Conversations"]}, False),
    ("routes.canvas", "router", {"tags": ["Conversations"]}, False),
    ("routes.works", "router", {"tags": ["Works"]}, False),
    ("routes.interpretations", "router", {"tags": ["Knowledge Graph"]}, False),
    ("routes.messages", "router", {"tags": ["Messages"]}, False),
    ("routes.media", "router", {"prefix": "/api/media", "tags": ["Media"]}, False),
    ("routes.analytics.clusters", "router", {"tags": ["Clustering & Duplicates"]}, False),
    # Known-absent in this codebase; kept optional to preserve the route surface.
    ("routes.analytics.duplicates", "router", {"prefix": "/api/analytics", "tags": ["Clustering & Duplicates"]}, True),
]


def _register_routers(application) -> None:
    for module_path, attr, include_kwargs, optional in _ROUTE_REGISTRY:
        try:
            module = importlib.import_module(module_path)
        except ImportError:
            if optional:
                logger.warning(f"⚠️ Optional router not available: {module_path}")
                continue
            logger.error(f"❌ Required router failed to import: {module_path}")
            raise
        application.include_router(getattr(module, attr), **include_kwargs)
        logger.info(f"✅ Registered router: {module_path}")


_register_routers(app)
logger.info("✅ All routes registered")


# Health check endpoint
@app.get("/health", tags=["System"])
def health_check():
    """
    Comprehensive health check for the API.

    Returns system status, version info, architecture details, and resilience status.
    503 when the database does not answer: the Docker healthcheck calls this with
    `curl -f`, so an outage must not read as healthy. Plain `def` on purpose —
    FastAPI runs it in a worker thread, so a slow database cannot stall the event loop.
    """
    from infrastructure.resilience import get_all_circuit_breaker_status
    from models import engine
    from sqlalchemy import text

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error(f"Health check: database unreachable: {exc}")
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "database": "unreachable",
                "timestamp": datetime.utcnow().isoformat(),
            },
        )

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
            "works": "/api/works",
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
                    SELECT m.id, m.content, m.current_revision_id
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
                                revision_id=row.current_revision_id,
                                intent=classification_data.get("intent", "unknown"),
                                confidence=int(round((classification_data.get("confidence") or 0) * 100)),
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


# A note whose deep analysis fails this often is skipped until the next restart.
_DEEP_ANALYSIS_MAX_FAILURES = 3


# Background task: Deep connection analysis (Layer 2)
async def batch_deep_analyze_messages():
    """
    Background task that runs hourly to perform deep LLM analysis on messages.
    Layer 2: Discovers non-obvious connections (dream→project, trauma→healing).
    """
    import asyncio
    from datetime import datetime

    from apps.deep_connection_analyzer import (
        DeepConnectionAnalyzer,
        get_pending_deep_analysis_messages,
        mark_deep_analyzed_if_unchanged,
        revisions_before_analysis,
    )
    from apps.message_intelligence import MessageIntelligenceService
    from models import Message, get_db

    # Initialize deep analyzer
    intelligence_service = MessageIntelligenceService()
    deep_analyzer = DeepConnectionAnalyzer(
        openai_client=intelligence_service.openai_client,
        model="gpt-4o-mini",  # Cost-effective for batch processing
        min_cosine_threshold=0.35,  # COST: raised 0.2->0.35 so only stronger candidate pairs hit the API
        min_confidence_threshold=0.6,
    )

    failures = {}  # message id -> failed attempts since this process started

    while True:
        try:
            await asyncio.sleep(3600)  # 1 hour

            db = next(get_db())
            try:
                skip = [i for i, n in failures.items() if n >= _DEEP_ANALYSIS_MAX_FAILURES]
                messages_to_analyze = get_pending_deep_analysis_messages(db, skip_ids=skip)

                if messages_to_analyze:
                    logger.info(
                        f"🧠 Deep analyzing {len(messages_to_analyze)} messages "
                        f"(Layer 2: dream→project, trauma→healing)"
                    )

                    for row in messages_to_analyze:
                        try:
                            message_id = row.id
                            revisions = revisions_before_analysis(db, message_id)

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
                                    revisions=revisions,
                                )

                                logger.info(
                                    f"  ✅ Message {message_id}: "
                                    f"{len(deep_connections)} deep connections, "
                                    f"{updated_count} edges updated"
                                )

                            mark_deep_analyzed_if_unchanged(db, message_id, revisions[message_id])
                            failures.pop(str(message_id), None)

                        except Exception as e:
                            failures[str(row.id)] = failures.get(str(row.id), 0) + 1
                            logger.error(
                                f"Deep analysis failed for message {row.id} "
                                f"(attempt {failures[str(row.id)]}/{_DEEP_ANALYSIS_MAX_FAILURES}): {e}"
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


# Background task: drain the edge queue (embedded notes whose edges were never built)
def _drain_edge_queue(builder, failures) -> int:
    from apps.kb_edge_builder import build_pending_edges
    from models import get_db

    db = next(get_db())
    try:
        return build_pending_edges(db, builder, failures)
    finally:
        db.close()


async def batch_build_pending_edges():
    """Hourly: edges are otherwise built only right after a live embedding, so imports
    and backfilled embeddings never got any."""
    import asyncio

    from apps.kb_edge_builder import KBEdgeBuilder

    # The drain runs in a thread: up to 100 notes of locks and vector searches
    # would otherwise hold the event loop, and with it every request.
    builder = KBEdgeBuilder()
    failures = {}  # message id -> failed attempts since this process started

    while True:
        try:
            await asyncio.sleep(3600)  # 1 hour
            built = await asyncio.to_thread(_drain_edge_queue, builder, failures)
            if built:
                logger.info(f"🔗 Edge queue: built edges for {built} notes")
        except Exception as e:
            logger.error(f"Edge queue background task error: {e}")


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
    asyncio.create_task(batch_build_pending_edges())
    logger.info("🔗 Background task started: Edge queue (hourly)")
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
