"""
Agentic Knowledge API - Clean Architecture Implementation

Production-ready FastAPI application with Clean Architecture:
- Domain Layer: Business entities and rules
- Application Layer: Use cases and workflows
- Infrastructure Layer: External services and data persistence
- Presentation Layer: HTTP controllers and DTOs

Phase 1 Implementation: Core message and conversation functionality
with dependency injection and proper error handling.
"""

import logging
from datetime import datetime

# Clean Architecture imports
from config import get_environment_settings
from core.container import configure_container_from_env, container
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from presentation.controllers.conversation_controller import (
    router as conversation_router,
)

# Presentation Layer imports
from presentation.controllers.message_controller import router as message_router
from presentation.controllers.media_controller import router as media_router
from presentation.middleware.error_handler import setup_error_handling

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
    version="2.0.0",  # Phase 1 Clean Architecture
    description="""
    Agentic Knowledge API - Clean Architecture Implementation
    
    ## Features
    - ✅ Clean Architecture with Domain/Application/Infrastructure layers
    - ✅ Dependency Injection with testable components
    - ✅ Comprehensive error handling and logging
    - ✅ Message and conversation management
    - ✅ AI-powered chat with memory and context
    - 🔄 Analytics and clustering (legacy routes - Phase 2 refactor)
    - 🔄 Bulk import functionality (legacy routes - Phase 2 refactor)
    
    ## Architecture
    - **Domain Layer**: Business entities, value objects, and rules
    - **Application Layer**: Use cases orchestrating business workflows
    - **Infrastructure Layer**: Database, external APIs, and technical concerns  
    - **Presentation Layer**: HTTP controllers and request/response handling
    """,
    debug=getattr(settings, "debug", False),
    contact={"name": "Agentic Knowledge System", "email": "support@agentic.dev"},
    license_info={"name": "MIT", "url": "https://opensource.org/licenses/MIT"},
)

# CORS Middleware - Must be added BEFORE error handling middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for development
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],  # Explicitly include OPTIONS
    allow_headers=["*"],  # Allow all headers
)

# Setup comprehensive error handling AFTER CORS
setup_error_handling(app)

logger.info("🏗️  Clean Architecture initialized with dependency injection")

# Include Clean Architecture routers (Phase 1) with /api/v2 prefix
app.include_router(
    message_router,
    prefix="/api/v2",
    tags=["Messages - Clean Architecture v2"]
)
app.include_router(
    conversation_router,
    prefix="/api/v2",
    tags=["Conversations - Clean Architecture v2"]
)
logger.info("✅ Clean Architecture routes enabled at /api/v2/* (new)")
logger.info("✅ Legacy routes remain at /api/* for backward compatibility")

# Include Conversation Intelligence routes (NEW!)
try:
    from routes.analytics.conversation_batch_management import (
        router as conversation_batch_router,
    )
    from routes.analytics.conversation_intelligence import (
        router as conversation_intelligence_router,
    )

    app.include_router(
        conversation_intelligence_router, tags=["Conversation Intelligence - NEW"]
    )
    app.include_router(conversation_batch_router, tags=["Smart Batch Analysis - NEW"])
    logger.info("✅ Conversation Intelligence routes registered")
    logger.info("✅ Smart Batch Management routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Conversation Intelligence not available: {e}")
    logger.info(
        "💡 Install 'openai' package to enable conversation intelligence features"
    )
    # Trigger reload after OpenAI installation

# Include Message Intelligence routes (NEW!)
try:
    from routes.analytics.message_intelligence import (
        router as message_intelligence_router,
    )

    app.include_router(message_intelligence_router, tags=["Message Intelligence - NEW"])
    logger.info("✅ Message Intelligence routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Message Intelligence not available: {e}")

# Include Wellness routes (NEW!)
try:
    from routes.wellness import router as wellness_router
    
    app.include_router(wellness_router, tags=["Wellness Analytics - NEW"])
    logger.info("✅ Wellness Analytics routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Wellness Analytics not available: {e}")

# Include Media routes (NEW!)
try:
    app.include_router(media_router, tags=["Media Storage - NEW"])
    logger.info("✅ Media Storage routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Media Storage not available: {e}")
    logger.info("💡 Install 'boto3' and 'Pillow' packages to enable media features")

# Include Knowledge Graph routes (NEW!)
try:
    from routes.knowledge_graph import router as knowledge_graph_router

    app.include_router(knowledge_graph_router, tags=["Knowledge Graph - NEW"])
    logger.info("✅ Knowledge Graph routes registered")
except ImportError as e:
    logger.warning(f"⚠️ Knowledge Graph not available: {e}")

# Include KB Suggestions routes (NEW!)
try:
    from routes.kb_suggestions import router as kb_suggestions_router

    app.include_router(kb_suggestions_router, tags=["KB Suggestions - NEW"])
    logger.info("✅ KB Suggestions routes registered")
except ImportError as e:
    logger.warning(f"⚠️ KB Suggestions not available: {e}")

# Include Memory Management routes (NEW!)
try:
    from routes.memory import router as memory_router

    app.include_router(memory_router, tags=["Memory Management - NEW"])
    logger.info("✅ Memory Management routes registered")
    logger.info("   → Persona, Preferences, Projects, Lexicon")
except ImportError as e:
    logger.warning(f"⚠️ Memory Management not available: {e}")

# Include Deep Analysis routes (PHASE 2!)
try:
    from routes.deep_analysis import router as deep_analysis_router

    app.include_router(deep_analysis_router, tags=["Deep Analysis Layer 2 - PHASE 2"])
    logger.info("✅ Deep Analysis Layer 2 routes registered")
    logger.info("   → Discover: dream→project, trauma→healing, chaos→clarity")
except ImportError as e:
    logger.warning(f"⚠️ Deep Analysis not available: {e}")

# Include Tag Analytics routes (NEW!)
try:
    from routes.analytics.tags import router as tags_router

    app.include_router(tags_router, tags=["Tag Analytics - NEW"])
    logger.info("✅ Tag Analytics routes registered")
    logger.info("   → All tags, frequent tags, co-occurrence, tag cloud")
except ImportError as e:
    logger.warning(f"⚠️ Tag Analytics not available: {e}")

# Include Statistics routes (NEW!)
try:
    from routes.analytics.stats import router as stats_router

    app.include_router(stats_router, tags=["Statistics - NEW"])
    logger.info("✅ Statistics routes registered")
    logger.info("   → Overview, intent distribution, confidence metrics, activity timeline")
except ImportError as e:
    logger.warning(f"⚠️ Statistics not available: {e}")

# Include Analytics routes (Legacy - needed for search functionality)
try:
    from routes.analytics.analytics import router as analytics_router
    from routes.analytics.clusters import router as clusters_router
    from routes.bulk_import import router as bulk_import_router
    from routes.conversations import router as legacy_conversations_router
    from routes.messages import router as legacy_messages_router

    app.include_router(analytics_router, tags=["Analytics - Legacy"])
    app.include_router(clusters_router, tags=["Clusters - Legacy"])
    app.include_router(bulk_import_router, tags=["Bulk Import - Legacy"])
    app.include_router(legacy_conversations_router, tags=["Conversations - Legacy"])
    app.include_router(legacy_messages_router, tags=["Messages - Legacy"])
    logger.info("✅ Legacy routes registered (Analytics, Clusters, Bulk Import, etc.)")
except ImportError as e:
    logger.warning(f"⚠️ Legacy routes not available: {e}")

logger.info("✅ All routes registered (Phase 2 refactor planned)")


# Enhanced Health check endpoint
@app.get("/health", tags=["System"])
async def health_check():
    """
    Comprehensive health check for the Clean Architecture API.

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
        "architecture": "Clean Architecture - Phase 1",
        "features": {
            "domain_layer": "✅ Entities, Value Objects, Business Rules",
            "application_layer": "✅ Use Cases, Command/Query Handlers",
            "infrastructure_layer": "🔄 Database, External APIs (Phase 2)",
            "presentation_layer": "✅ Controllers, DTOs, Error Handling",
        },
        "components": {
            "dependency_injection": "✅ Container configured",
            "error_handling": "✅ Global exception handling",
            "logging": "✅ Structured logging",
            "validation": "✅ Pydantic DTOs",
        },
        "resilience": {
            "circuit_breakers": circuit_breakers,
            "retry_logic": "✅ Exponential backoff (3 retries: 1s, 2s, 4s)",
            "timeout_handling": "✅ 30s timeout on external API calls"
        }
    }


# Enhanced Root endpoint
@app.get("/", tags=["System"])
async def root():
    """
    API root with Clean Architecture information.
    """
    return {
        "message": "Agentic Knowledge API - Clean Architecture",
        "version": "2.0.0",
        "phase": "Phase 1 - Core Refactoring Complete",
        "architecture": {
            "pattern": "Clean Architecture",
            "layers": ["Domain", "Application", "Infrastructure", "Presentation"],
            "benefits": [
                "Testable business logic",
                "Framework independence",
                "Database independence",
                "External service independence",
            ],
        },
        "endpoints": {
            "docs": "/docs",
            "health": "/health",
            "v2_messages": "/api/v2/messages (Clean Architecture)",
            "v2_conversations": "/api/v2/conversations (Clean Architecture)",
            "legacy_messages": "/api/messages (Legacy - backward compatibility)",
            "legacy_analytics": "/api/analytics/* (Legacy)",
        },
        "next_phase": {
            "phase": "Phase 2",
            "scope": "Service extraction, resilience patterns, infrastructure implementations",
        },
    }


# Background task: Batch classification
async def batch_classify_unclassified_messages():
    """
    Background task that runs every 5 minutes to classify unclassified messages.
    Cost optimization: Batch processing reduces per-message overhead.
    """
    import asyncio
    from sqlalchemy import text
    from models import get_db
    from apps.classifier import classify_text, openai_circuit_breaker
    from models import Classification, ClassificationTag
    from infrastructure.resilience import CircuitBreakerOpenError
    import uuid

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
                query = text("""
                    SELECT m.id, m.content
                    FROM messages m
                    LEFT JOIN classifications c ON c.message_id = m.id
                    WHERE c.id IS NULL
                        AND m.role = 'user'
                        AND LENGTH(TRIM(m.content)) >= 10
                    LIMIT 50
                """)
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
                                summary=classification_data.get("summary", "")
                            )
                            db.add(classification)
                            db.commit()
                            db.refresh(classification)

                            # Store tags
                            for tag in classification_data.get("tags", []):
                                tag_obj = ClassificationTag(
                                    classification_id=classification.id,
                                    tag=tag
                                )
                                db.add(tag_obj)

                            db.commit()
                            successful += 1

                        except Exception as e:
                            failed += 1
                            logger.error(f"Classification failed for message {row.id}: {e}")
                            db.rollback()

                            # Stop batch if error rate is too high (>50%)
                            total_processed = successful + failed
                            if total_processed >= 10 and (failed / total_processed) > 0.5:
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
    from sqlalchemy import text
    from models import get_db, Message
    from apps.deep_connection_analyzer import DeepConnectionAnalyzer
    from apps.message_intelligence import MessageIntelligenceService

    # Initialize deep analyzer
    intelligence_service = MessageIntelligenceService()
    deep_analyzer = DeepConnectionAnalyzer(
        openai_client=intelligence_service.openai_client,
        model="gpt-4o-mini",  # Cost-effective for batch processing
        min_cosine_threshold=0.2,
        min_confidence_threshold=0.6
    )

    while True:
        try:
            await asyncio.sleep(3600)  # 1 hour

            db = next(get_db())
            try:
                # Find messages needing deep analysis
                # Priority: Messages with KB edges but no deep analysis yet
                query = text("""
                    SELECT DISTINCT m.id, m.content, m.created_at
                    FROM messages m
                    JOIN kb_edge e ON e.source_id = m.id
                    WHERE m.deep_analyzed_at IS NULL
                        AND m.role = 'user'
                        AND LENGTH(TRIM(m.content)) >= 20
                        AND m.embedding IS NOT NULL
                    ORDER BY m.created_at DESC
                    LIMIT 20
                """)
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
                            deep_connections = await deep_analyzer.analyze_message_batch(
                                message_id=message_id,
                                top_k=15,
                                db=db
                            )

                            if deep_connections:
                                # Update KB edges with deep analysis
                                updated_count = await deep_analyzer.update_kb_edges_with_deep_analysis(
                                    message_id=message_id,
                                    deep_connections=deep_connections,
                                    db=db
                                )

                                logger.info(
                                    f"  ✅ Message {message_id}: "
                                    f"{len(deep_connections)} deep connections, "
                                    f"{updated_count} edges updated"
                                )

                            # Mark as analyzed
                            message = db.query(Message).filter(Message.id == message_id).first()
                            if message:
                                message.deep_analyzed_at = datetime.utcnow()
                                db.commit()

                        except Exception as e:
                            logger.error(f"Deep analysis failed for message {row.id}: {e}")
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
    logger.info("📋 Clean Architecture - Phase 1 Implementation")
    logger.info("🏗️  Domain Layer: Business entities and rules ✅")
    logger.info("⚙️  Application Layer: Use cases and workflows ✅")
    logger.info("🌐 Presentation Layer: Controllers and DTOs ✅")
    logger.info("🔧 Infrastructure Layer: Contracts defined (Phase 2) 🔄")

    # Start background tasks
    import asyncio
    asyncio.create_task(batch_classify_unclassified_messages())
    logger.info("🏷️ Background task started: Batch classification (every 5 min)")

    asyncio.create_task(batch_deep_analyze_messages())
    logger.info("🧠 Background task started: Deep analysis Layer 2 (hourly)")
    logger.info("   → Discovers: dream→project, trauma→healing, chaos→clarity")

    logger.info("✨ API ready for requests!")


# Application shutdown event
@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on application shutdown."""
    logger.info("🛑 Agentic Knowledge API shutting down...")
    logger.info("👋 Clean Architecture shutdown complete")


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
