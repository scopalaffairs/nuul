"""
Message Data Transfer Objects

DTOs for message-related HTTP requests and responses.
"""

from pydantic import BaseModel, Field, validator
from typing import Dict, Any, Optional


class MessageCreateDTO(BaseModel):
    """
    DTO for creating a message.
    
    Handles HTTP request validation and serialization.
    """
    session_id: str = Field(
        ..., 
        min_length=1, 
        max_length=255,
        description="Session identifier for the conversation"
    )
    content: str = Field(
        ..., 
        min_length=1, 
        max_length=10000,
        description="Message content"
    )
    role: str = Field(
        default="user",
        description="Role of the message sender (user, assistant, system)"
    )
    message_type: str = Field(
        default="text",
        description="Type of message (text, ai_response, etc.)"
    )
    meta: Optional[Dict[str, Any]] = Field(
        default_factory=dict,
        description="Additional metadata for the message"
    )

    @validator('session_id')
    def session_id_must_not_be_empty(cls, v):
        if not v or not v.strip():
            raise ValueError('Session ID cannot be empty')
        return v.strip()

    @validator('content')
    def content_must_not_be_empty(cls, v):
        if not v or not v.strip():
            raise ValueError('Message content cannot be empty')
        return v.strip()

    @validator('role')
    def role_must_be_valid(cls, v):
        valid_roles = ['user', 'assistant', 'system']
        if v.lower() not in valid_roles:
            raise ValueError(f'Role must be one of: {valid_roles}')
        return v.lower()

    @validator('message_type')
    def message_type_must_be_valid(cls, v):
        valid_types = ['text', 'ai_response', 'system_notification', 'insight', 'knowledge_extract']
        if v.lower() not in valid_types:
            raise ValueError(f'Message type must be one of: {valid_types}')
        return v.lower()

    class Config:
        schema_extra = {
            "example": {
                "session_id": "user_123",
                "content": "Hello, I want to discuss AI development",
                "role": "user",
                "message_type": "text",
                "meta": {"source": "web_interface"}
            }
        }


class ChatRequestDTO(BaseModel):
    """
    DTO for chat requests with AI.
    
    Backward compatible with legacy message format.
    """
    session_id: str = Field(
        ..., 
        min_length=1, 
        max_length=255,
        description="Session identifier for the conversation"
    )
    content: str = Field(
        ..., 
        min_length=1, 
        max_length=10000,
        description="User message content"
    )
    # Legacy fields for backward compatibility
    role: Optional[str] = Field(
        default="user",
        description="Role of the message sender (legacy field)"
    )
    message_type: Optional[str] = Field(
        default="text", 
        description="Type of message (legacy field)"
    )
    # New chat-specific fields
    include_memory: bool = Field(
        default=True,
        description="Whether to include conversation memory in AI response"
    )
    max_context_messages: int = Field(
        default=10,
        ge=0,
        le=50,
        description="Maximum number of previous messages to include as context"
    )
    meta: Optional[Dict[str, Any]] = Field(
        default_factory=dict,
        description="Additional metadata for the message"
    )

    @validator('session_id')
    def session_id_must_not_be_empty(cls, v):
        if not v or not v.strip():
            raise ValueError('Session ID cannot be empty')
        return v.strip()

    @validator('content')
    def content_must_not_be_empty(cls, v):
        if not v or not v.strip():
            raise ValueError('Message content cannot be empty')
        return v.strip()

    class Config:
        schema_extra = {
            "example": {
                "session_id": "user_123",
                "content": "Can you help me understand machine learning?",
                "include_memory": True,
                "max_context_messages": 10,
                "meta": {"ui_version": "v2.0"}
            }
        }


class MessageResponseDTO(BaseModel):
    """
    DTO for message responses.
    
    Standardizes message data in API responses.
    """
    id: str = Field(..., description="Unique message identifier")
    conversation_id: str = Field(..., description="Conversation identifier")
    role: str = Field(..., description="Message sender role")
    content: str = Field(..., description="Message content")
    message_type: str = Field(..., description="Message type")
    created_at: str = Field(..., description="Creation timestamp (ISO format)")
    meta: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Message metadata")
    classification: Optional[Dict[str, Any]] = Field(None, description="AI classification if available")

    class Config:
        schema_extra = {
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "conversation_id": "550e8400-e29b-41d4-a716-446655440001",
                "role": "user",
                "content": "Hello, I want to learn about AI",
                "message_type": "text",
                "created_at": "2024-01-15T10:30:00Z",
                "meta": {"source": "web_interface"},
                "classification": {
                    "intent": "learning_request",
                    "confidence": 85,
                    "tags": ["ai", "learning", "question"]
                }
            }
        }


class ChatResponseDTO(BaseModel):
    """
    DTO for chat responses.
    
    Contains both user message and AI response data.
    """
    success: bool = Field(..., description="Whether the chat was successful")
    user_message: MessageResponseDTO = Field(..., description="The user's message")
    ai_response: MessageResponseDTO = Field(..., description="The AI's response")
    conversation_id: str = Field(..., description="Conversation identifier")
    context_used: Optional[Dict[str, Any]] = Field(None, description="Context information used by AI")
    requires_background_processing: bool = Field(default=False, description="Whether background tasks were scheduled")
    error: Optional[str] = Field(None, description="Error message if applicable")

    class Config:
        schema_extra = {
            "example": {
                "success": True,
                "user_message": {
                    "id": "msg-123",
                    "conversation_id": "conv-456",
                    "role": "user",
                    "content": "Tell me about machine learning",
                    "message_type": "text",
                    "created_at": "2024-01-15T10:30:00Z",
                    "meta": {}
                },
                "ai_response": {
                    "id": "msg-124",
                    "conversation_id": "conv-456",
                    "role": "assistant",
                    "content": "Machine learning is a subset of artificial intelligence...",
                    "message_type": "ai_response",
                    "created_at": "2024-01-15T10:30:05Z",
                    "meta": {"model": "gpt-4", "tokens_used": 150}
                },
                "conversation_id": "conv-456",
                "context_used": {
                    "recent_messages": 5,
                    "memory_entries": 2
                },
                "requires_background_processing": True
            }
        }