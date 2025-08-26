from datetime import datetime

# Import configuration and middleware
from config import get_environment_settings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from middleware.error_handlers import setup_error_handlers

# Import route modules
from routes import (
    analytics_router,
    classifications_router,
    clusters_router,
    conversations_router,
    messages_router,
    status_router,
    suggest_tags_router,
)
from routes.bulk_import import router as bulk_import_router

# Get settings
settings = get_environment_settings()

# FastAPI app
app = FastAPI(
    title=settings.api_title,
    version=settings.api_version,
    description=settings.api_description,
    debug=getattr(settings, "debug", False),
)

# Setup error handling
app = setup_error_handlers(app)


# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=settings.cors_allow_methods,
    allow_headers=settings.cors_allow_headers,
)

# Include routers
app.include_router(messages_router)
app.include_router(conversations_router)
app.include_router(analytics_router)
app.include_router(classifications_router)
app.include_router(clusters_router)
app.include_router(suggest_tags_router)
app.include_router(status_router)
app.include_router(bulk_import_router)


# Health check endpoint
@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow(),
        "version": "0.1.0",
    }


# Root endpoint
@app.get("/")
async def root():
    return {
        "message": "Agentic Knowledge API",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/health",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
