"""
Domain and Application Exceptions

Centralized exception hierarchy for the application.
"""

from typing import Any, Optional


class DomainError(Exception):
    """
    Base exception for all domain-related errors.
    
    These represent violations of business rules or domain invariants.
    """
    
    def __init__(self, message: str, details: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(DomainError):
    """Raised when domain validation fails."""
    pass


class BusinessRuleViolationError(DomainError):
    """Raised when a business rule is violated."""
    pass


# Entity-specific exceptions
class ConversationError(DomainError):
    """Base exception for conversation-related errors."""
    pass


class ConversationNotFoundError(ConversationError):
    """Raised when a requested conversation cannot be found."""
    
    def __init__(self, identifier: str, identifier_type: str = "id"):
        super().__init__(
            f"Conversation not found with {identifier_type}: {identifier}",
            {"identifier": identifier, "identifier_type": identifier_type}
        )


class ConversationAlreadyExistsError(ConversationError):
    """Raised when attempting to create a conversation that already exists."""
    
    def __init__(self, session_id: str):
        super().__init__(
            f"Conversation already exists with session_id: {session_id}",
            {"session_id": session_id}
        )


class MessageError(DomainError):
    """Base exception for message-related errors."""
    pass


class MessageNotFoundError(MessageError):
    """Raised when a requested message cannot be found."""
    
    def __init__(self, message_id: str):
        super().__init__(
            f"Message not found with id: {message_id}",
            {"message_id": message_id}
        )


class MessageValidationError(MessageError, ValidationError):
    """Raised when message validation fails."""
    pass


class ClassificationError(DomainError):
    """Base exception for classification-related errors."""
    pass


class ClassificationNotFoundError(ClassificationError):
    """Raised when a requested classification cannot be found."""
    
    def __init__(self, classification_id: str):
        super().__init__(
            f"Classification not found with id: {classification_id}",
            {"classification_id": classification_id}
        )


class ClassificationAlreadyExistsError(ClassificationError):
    """Raised when attempting to classify a message that's already classified."""
    
    def __init__(self, message_id: str):
        super().__init__(
            f"Message {message_id} is already classified",
            {"message_id": message_id}
        )


class MediaError(DomainError):
    """Base exception for media-related errors."""
    pass


class MediaNotFoundError(MediaError):
    """Raised when a requested media item cannot be found."""
    
    def __init__(self, identifier: str, identifier_type: str = "id"):
        super().__init__(
            f"Media not found with {identifier_type}: {identifier}",
            {"identifier": identifier, "identifier_type": identifier_type}
        )


class MediaValidationError(MediaError, ValidationError):
    """Raised when media validation fails."""
    pass


# Application layer exceptions
class ApplicationError(Exception):
    """
    Base exception for application layer errors.
    
    These represent errors in use case execution or application flow.
    """
    
    def __init__(self, message: str, details: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class UseCaseError(ApplicationError):
    """Base exception for use case execution errors."""
    pass


class ExternalServiceError(ApplicationError):
    """Raised when an external service (OpenAI, Qdrant, etc.) fails."""
    
    def __init__(self, service_name: str, operation: str, reason: str):
        super().__init__(
            f"{service_name} service failed during {operation}: {reason}",
            {
                "service": service_name,
                "operation": operation,
                "reason": reason
            }
        )


class RateLimitExceededError(ExternalServiceError):
    """Raised when external service rate limits are exceeded."""
    
    def __init__(self, service_name: str, retry_after: Optional[int] = None):
        super().__init__(service_name, "rate_limited", "Rate limit exceeded")
        self.retry_after = retry_after


class ConfigurationError(ApplicationError):
    """Raised when application configuration is invalid."""
    
    def __init__(self, setting_name: str, reason: str):
        super().__init__(
            f"Configuration error for {setting_name}: {reason}",
            {"setting": setting_name, "reason": reason}
        )


# Infrastructure exceptions
class InfrastructureError(Exception):
    """
    Base exception for infrastructure layer errors.
    
    These represent errors in external systems or technical infrastructure.
    """
    
    def __init__(self, message: str, details: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class DatabaseError(InfrastructureError):
    """Raised when database operations fail."""
    pass


class ExternalAPIError(InfrastructureError):
    """Raised when external API calls fail."""
    
    def __init__(self, api_name: str, status_code: int, response_text: str):
        super().__init__(
            f"{api_name} API error: {status_code}",
            {
                "api_name": api_name,
                "status_code": status_code,
                "response": response_text
            }
        )


class NetworkError(InfrastructureError):
    """Raised when network connectivity issues occur."""
    pass


class RepositoryError(InfrastructureError):
    """Raised when repository operations fail."""
    pass


# Presentation layer exceptions
class PresentationError(Exception):
    """
    Base exception for presentation layer errors.
    
    These are typically converted to appropriate HTTP status codes.
    """
    
    def __init__(self, message: str, status_code: int = 500, details: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class AuthorizationError(PresentationError):
    """Raised when user is not authorized for an operation."""
    
    def __init__(self, operation: str):
        super().__init__(
            f"Not authorized to perform operation: {operation}",
            status_code=403,
            details={"operation": operation}
        )


class RequestValidationError(PresentationError):
    """Raised when request validation fails."""
    
    def __init__(self, field_name: str, reason: str):
        super().__init__(
            f"Invalid {field_name}: {reason}",
            status_code=400,
            details={"field": field_name, "reason": reason}
        )


# Utility functions for exception handling
def is_domain_error(exception: Exception) -> bool:
    """Check if an exception is a domain-related error."""
    return isinstance(exception, DomainError)


def is_application_error(exception: Exception) -> bool:
    """Check if an exception is an application-related error."""
    return isinstance(exception, ApplicationError)


def is_infrastructure_error(exception: Exception) -> bool:
    """Check if an exception is an infrastructure-related error."""
    return isinstance(exception, InfrastructureError)


def get_error_details(exception: Exception) -> dict:
    """Extract error details from any exception."""
    details = {
        "type": type(exception).__name__,
        "message": str(exception)
    }
    
    # Add specific details if available
    if hasattr(exception, "details"):
        details.update(exception.details)
    
    return details