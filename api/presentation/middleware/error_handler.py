"""
Error Handling Middleware

Centralized error handling for the presentation layer.
"""

import logging
import traceback
from datetime import datetime
from typing import Dict, Any
from uuid import uuid4

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exception_handlers import http_exception_handler

from core.exceptions import (
    DomainError, ApplicationError, InfrastructureError,
    ValidationError, ConversationNotFoundError, MessageNotFoundError,
    ExternalServiceError, ConfigurationError
)


logger = logging.getLogger(__name__)


class ErrorResponse:
    """Standardized error response format."""
    
    def __init__(
        self, 
        error: str, 
        status_code: int, 
        error_id: str = None,
        details: Dict[str, Any] = None,
        timestamp: str = None
    ):
        self.error = error
        self.status_code = status_code
        self.error_id = error_id or str(uuid4())
        self.details = details or {}
        self.timestamp = timestamp or datetime.utcnow().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON response."""
        return {
            "error": self.error,
            "error_id": self.error_id,
            "timestamp": self.timestamp,
            "status_code": self.status_code,
            **self.details
        }


def handle_domain_error(error: Exception) -> ErrorResponse:
    """
    Handle domain layer errors.
    
    Convert domain exceptions to appropriate HTTP responses.
    """
    if isinstance(error, ValidationError):
        return ErrorResponse(
            error=str(error),
            status_code=400,
            details={"error_type": "validation_error"}
        )
    
    elif isinstance(error, ConversationNotFoundError):
        return ErrorResponse(
            error=str(error),
            status_code=404,
            details={"error_type": "not_found", "resource": "conversation"}
        )
    
    elif isinstance(error, MessageNotFoundError):
        return ErrorResponse(
            error=str(error),
            status_code=404,
            details={"error_type": "not_found", "resource": "message"}
        )
    
    elif isinstance(error, DomainError):
        return ErrorResponse(
            error=str(error),
            status_code=400,
            details={"error_type": "domain_error"}
        )
    
    else:
        # Unknown domain error
        logger.error(f"Unknown domain error: {error}", exc_info=True)
        return ErrorResponse(
            error="A domain error occurred",
            status_code=500,
            details={"error_type": "unknown_domain_error"}
        )


def handle_application_error(error: Exception) -> ErrorResponse:
    """
    Handle application layer errors.
    
    Convert application exceptions to appropriate HTTP responses.
    """
    if isinstance(error, ExternalServiceError):
        return ErrorResponse(
            error="External service temporarily unavailable",
            status_code=503,
            details={
                "error_type": "service_unavailable",
                "service": getattr(error, 'details', {}).get('service', 'unknown'),
                "retry_after": 30
            }
        )
    
    elif isinstance(error, ConfigurationError):
        return ErrorResponse(
            error="Service configuration error",
            status_code=500,
            details={"error_type": "configuration_error"}
        )
    
    elif isinstance(error, ApplicationError):
        return ErrorResponse(
            error=str(error),
            status_code=500,
            details={"error_type": "application_error"}
        )
    
    else:
        # Unknown application error
        logger.error(f"Unknown application error: {error}", exc_info=True)
        return ErrorResponse(
            error="An application error occurred",
            status_code=500,
            details={"error_type": "unknown_application_error"}
        )


def handle_infrastructure_error(error: Exception) -> ErrorResponse:
    """
    Handle infrastructure layer errors.
    
    Convert infrastructure exceptions to appropriate HTTP responses.
    """
    if isinstance(error, InfrastructureError):
        return ErrorResponse(
            error="Service temporarily unavailable",
            status_code=503,
            details={
                "error_type": "infrastructure_error",
                "retry_after": 30
            }
        )
    else:
        # Unknown infrastructure error
        logger.error(f"Unknown infrastructure error: {error}", exc_info=True)
        return ErrorResponse(
            error="Service temporarily unavailable",
            status_code=503,
            details={"error_type": "unknown_infrastructure_error"}
        )


def create_error_handler():
    """Create a global error handler for the FastAPI application."""
    
    async def global_exception_handler(request: Request, exc: Exception):
        """
        Global exception handler that converts all exceptions to appropriate HTTP responses.
        """
        # Generate correlation ID for request tracking
        correlation_id = str(uuid4())
        
        # Log the error with context
        logger.error(
            f"Request failed: {request.method} {request.url} - Correlation ID: {correlation_id}",
            exc_info=True,
            extra={
                "correlation_id": correlation_id,
                "method": request.method,
                "url": str(request.url),
                "error_type": type(exc).__name__
            }
        )
        
        # Handle different error types
        if isinstance(exc, DomainError):
            error_response = handle_domain_error(exc)
        elif isinstance(exc, ApplicationError):
            error_response = handle_application_error(exc)
        elif isinstance(exc, InfrastructureError):
            error_response = handle_infrastructure_error(exc)
        elif isinstance(exc, HTTPException):
            # FastAPI HTTP exceptions - pass through
            return await http_exception_handler(request, exc)
        else:
            # Unexpected error
            logger.error(f"Unexpected error: {exc}", exc_info=True)
            error_response = ErrorResponse(
                error="An unexpected error occurred",
                status_code=500,
                details={"error_type": "unexpected_error"}
            )
        
        # Add correlation ID to response
        error_response.details["correlation_id"] = correlation_id
        
        return JSONResponse(
            status_code=error_response.status_code,
            content=error_response.to_dict()
        )
    
    return global_exception_handler


def create_http_exception_handler():
    """Create handler for HTTP exceptions with consistent formatting."""
    
    async def http_exception_handler_impl(request: Request, exc: HTTPException):
        """Handle HTTP exceptions with consistent error format."""
        correlation_id = str(uuid4())
        
        error_response = ErrorResponse(
            error=exc.detail,
            status_code=exc.status_code,
            details={
                "error_type": "http_error",
                "correlation_id": correlation_id
            }
        )
        
        # Log non-client errors (5xx)
        if exc.status_code >= 500:
            logger.error(
                f"HTTP {exc.status_code}: {request.method} {request.url} - {exc.detail}",
                extra={
                    "correlation_id": correlation_id,
                    "status_code": exc.status_code,
                    "method": request.method,
                    "url": str(request.url)
                }
            )
        
        return JSONResponse(
            status_code=error_response.status_code,
            content=error_response.to_dict()
        )
    
    return http_exception_handler_impl


def setup_error_handling(app):
    """
    Setup error handling for a FastAPI application.
    
    Args:
        app: FastAPI application instance
        
    Returns:
        Configured FastAPI application
    """
    # Add global exception handler
    app.add_exception_handler(Exception, create_error_handler())
    
    # Override default HTTP exception handler
    app.add_exception_handler(HTTPException, create_http_exception_handler())
    
    return app