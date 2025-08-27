# CLAUDE.md - External API Clients

## 🎯 External APIs Overview

The `external_apis/` directory contains **client implementations** for external services that the Agentic Knowledge System integrates with. These clients provide clean, domain-friendly interfaces to third-party APIs while handling all infrastructure concerns like authentication, rate limiting, error handling, and data transformation.

### Infrastructure Responsibilities

- **API Client Wrappers**: Clean interfaces around third-party APIs
- **Authentication Management**: Secure handling of API keys and tokens
- **Rate Limiting**: Respect external service limits and implement backoff strategies
- **Error Handling**: Convert API errors to domain-appropriate exceptions
- **Data Transformation**: Map external API responses to domain concepts
- **Retry Logic**: Implement resilient communication patterns
- **Monitoring**: Track API usage, latency, and error rates

## 📁 External API Structure

```
external_apis/
├── 🤖 openai_client.py      # OpenAI GPT API client for AI operations
├── 🔍 qdrant_client.py      # Qdrant vector database client
└── 📄 __init__.py           # External API client exports
```

## 🤖 OpenAI Client Implementation

### OpenAIClient (`openai_client.py`)

**Purpose**: Provide a clean, domain-friendly interface to OpenAI's GPT models for classification, conversation, and analysis tasks

**Key Features**:

```python
import asyncio
import logging
from typing import List, Dict, Optional, Any
from dataclasses import dataclass
import openai
from openai import AsyncOpenAI
import tiktoken
import json
from datetime import datetime, timedelta

@dataclass
class ChatMessage:
    """Domain-friendly message representation."""
    role: str  # "user", "assistant", "system"
    content: str
    
@dataclass  
class ClassificationResult:
    """Structured classification response."""
    intent: str
    confidence: float
    summary: str
    tags: List[str]
    reasoning: Optional[str] = None

@dataclass
class ConversationResponse:
    """AI conversation response with metadata."""
    content: str
    model: str
    tokens_used: int
    finish_reason: str
    context_used: Dict[str, Any]

class OpenAIClient:
    """
    Production-ready OpenAI client with comprehensive error handling,
    rate limiting, and domain-specific operations.
    """
    
    def __init__(
        self, 
        api_key: str,
        default_model: str = "gpt-4",
        max_retries: int = 3,
        timeout: float = 30.0
    ):
        self._client = AsyncOpenAI(
            api_key=api_key,
            timeout=timeout,
            max_retries=max_retries
        )
        self._default_model = default_model
        self._encoding = tiktoken.encoding_for_model(default_model)
        
        # Rate limiting state
        self._requests_per_minute = 0
        self._tokens_per_minute = 0
        self._minute_start = datetime.utcnow()
        
        # Monitoring
        self._total_requests = 0
        self._total_tokens = 0
        self._errors_count = 0
        
        logging.info(f"OpenAI client initialized with model: {default_model}")
    
    async def classify_message(
        self, 
        content: str,
        context: Optional[List[ChatMessage]] = None
    ) -> ClassificationResult:
        """
        Classify message content with intent, confidence, and tags.
        
        This method uses a specialized classification prompt to extract:
        - Intent category
        - Confidence score
        - Brief summary
        - Relevant tags
        - Reasoning (optional)
        """
        
        # Prepare classification prompt
        system_prompt = self._build_classification_system_prompt()
        user_prompt = self._build_classification_user_prompt(content, context)
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        try:
            response = await self._make_chat_completion_request(
                messages=messages,
                model=self._default_model,
                temperature=0.1,  # Low temperature for consistent classification
                max_tokens=500
            )
            
            # Parse structured response
            result_text = response.choices[0].message.content
            return self._parse_classification_response(result_text)
            
        except Exception as e:
            self._errors_count += 1
            logging.error(f"Classification failed for content: {content[:100]}...: {e}")
            
            # Return fallback classification
            return ClassificationResult(
                intent="unknown",
                confidence=0.0,
                summary="Classification failed",
                tags=["error"],
                reasoning=f"API error: {str(e)}"
            )
    
    async def generate_conversation_response(
        self,
        messages: List[ChatMessage],
        system_context: Optional[str] = None,
        max_tokens: int = 1000,
        temperature: float = 0.7
    ) -> ConversationResponse:
        """
        Generate AI response for conversation with context management.
        
        Features:
        - Context window management
        - Token counting and optimization
        - Response streaming (if needed)
        - Metadata extraction
        """
        
        # Build conversation messages
        api_messages = self._build_conversation_messages(messages, system_context)
        
        # Check and optimize for context window
        api_messages = await self._optimize_for_context_window(api_messages, max_tokens)
        
        try:
            response = await self._make_chat_completion_request(
                messages=api_messages,
                model=self._default_model,
                temperature=temperature,
                max_tokens=max_tokens
            )
            
            choice = response.choices[0]
            
            return ConversationResponse(
                content=choice.message.content,
                model=response.model,
                tokens_used=response.usage.total_tokens,
                finish_reason=choice.finish_reason,
                context_used={
                    "messages_included": len(api_messages),
                    "system_context": system_context is not None,
                    "context_optimization": "truncation" if len(messages) > len(api_messages) - 1 else "none"
                }
            )
            
        except Exception as e:
            self._errors_count += 1
            logging.error(f"Conversation generation failed: {e}")
            raise OpenAIServiceError(f"Failed to generate response: {str(e)}")
    
    async def extract_insights(
        self, 
        conversation_messages: List[ChatMessage],
        focus_areas: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Extract insights from conversation using specialized prompts.
        
        Analyzes conversation for:
        - Key themes and topics
        - Cross-domain connections
        - Project ideas
        - Learning insights
        - Recurring patterns
        """
        
        system_prompt = self._build_insight_extraction_prompt(focus_areas)
        
        # Prepare conversation for analysis
        conversation_text = self._format_conversation_for_analysis(conversation_messages)
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Analyze this conversation:\n\n{conversation_text}"}
        ]
        
        try:
            response = await self._make_chat_completion_request(
                messages=messages,
                model=self._default_model,
                temperature=0.3,  # Balanced creativity for insights
                max_tokens=800
            )
            
            result_text = response.choices[0].message.content
            return self._parse_insights_response(result_text)
            
        except Exception as e:
            self._errors_count += 1
            logging.error(f"Insight extraction failed: {e}")
            return {
                "themes": [],
                "connections": [],
                "project_ideas": [],
                "error": str(e)
            }
    
    async def suggest_tags(
        self,
        content: str,
        existing_tags: Optional[List[str]] = None,
        max_tags: int = 10
    ) -> List[str]:
        """
        Generate relevant tags for content using AI analysis.
        
        Features:
        - Context-aware tag suggestions
        - Avoids duplicate existing tags
        - Domain-specific tag vocabularies
        - Confidence-based filtering
        """
        
        system_prompt = self._build_tag_suggestion_prompt(existing_tags, max_tags)
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Content to tag:\n\n{content}"}
        ]
        
        try:
            response = await self._make_chat_completion_request(
                messages=messages,
                model=self._default_model,
                temperature=0.4,
                max_tokens=200
            )
            
            result_text = response.choices[0].message.content
            return self._parse_tag_suggestions(result_text, existing_tags or [])
            
        except Exception as e:
            self._errors_count += 1
            logging.error(f"Tag suggestion failed: {e}")
            return []
    
    async def discover_connections(
        self,
        concept: str,
        domains: List[str],
        max_connections: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Discover cross-domain connections for a concept using AI analysis.
        
        Features:
        - Semantic relationship discovery
        - Cross-domain bridging
        - Metaphorical connections
        - Confidence scoring
        """
        
        system_prompt = self._build_connection_discovery_prompt(domains)
        
        user_prompt = f"""
        Analyze the concept: "{concept}"
        
        Find meaningful connections across these domains: {', '.join(domains)}
        
        Return up to {max_connections} connections with explanations and confidence scores.
        """
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        try:
            response = await self._make_chat_completion_request(
                messages=messages,
                model=self._default_model,
                temperature=0.5,
                max_tokens=800
            )
            
            result_text = response.choices[0].message.content
            return self._parse_connection_discoveries(result_text, concept)
            
        except Exception as e:
            self._errors_count += 1
            logging.error(f"Connection discovery failed for concept '{concept}': {e}")
            return []
    
    # Private helper methods
    
    async def _make_chat_completion_request(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 1000
    ) -> Any:
        """Make rate-limited chat completion request with monitoring."""
        
        # Rate limiting check
        await self._check_rate_limits()
        
        # Count tokens for monitoring
        input_tokens = sum(
            len(self._encoding.encode(msg["content"])) 
            for msg in messages
        )
        
        # Make request
        response = await self._client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens
        )
        
        # Update monitoring
        self._total_requests += 1
        self._total_tokens += response.usage.total_tokens
        self._requests_per_minute += 1
        self._tokens_per_minute += response.usage.total_tokens
        
        return response
    
    async def _check_rate_limits(self):
        """Implement rate limiting to respect OpenAI API limits."""
        now = datetime.utcnow()
        
        # Reset counters every minute
        if (now - self._minute_start).total_seconds() >= 60:
            self._requests_per_minute = 0
            self._tokens_per_minute = 0
            self._minute_start = now
        
        # Basic rate limiting (adjust based on your OpenAI plan)
        if self._requests_per_minute >= 50:  # Conservative limit
            sleep_time = 60 - (now - self._minute_start).total_seconds()
            if sleep_time > 0:
                logging.info(f"Rate limit reached, sleeping for {sleep_time}s")
                await asyncio.sleep(sleep_time)
        
        if self._tokens_per_minute >= 40000:  # Conservative token limit
            sleep_time = 60 - (now - self._minute_start).total_seconds()
            if sleep_time > 0:
                logging.info(f"Token limit reached, sleeping for {sleep_time}s")
                await asyncio.sleep(sleep_time)
    
    def get_client_stats(self) -> Dict[str, Any]:
        """Get client usage statistics for monitoring."""
        return {
            "total_requests": self._total_requests,
            "total_tokens": self._total_tokens,
            "error_count": self._errors_count,
            "requests_per_minute": self._requests_per_minute,
            "tokens_per_minute": self._tokens_per_minute,
            "model": self._default_model
        }
    
    # Prompt building methods (implementation details)
    def _build_classification_system_prompt(self) -> str:
        return """You are an AI assistant that classifies messages into intent categories.
        
        Analyze the message and return a JSON response with:
        - intent: category (question, task, idea, reflection, etc.)
        - confidence: score from 0.0 to 1.0
        - summary: brief 1-sentence summary
        - tags: 3-5 relevant tags
        - reasoning: brief explanation of classification
        
        Be accurate and consistent in your classifications."""
```

## 🔍 Qdrant Client Implementation

### QdrantClientWrapper (`qdrant_client.py`)

**Purpose**: Provide vector database operations for semantic search and embedding storage

**Key Features**:

```python
import asyncio
import logging
from typing import List, Dict, Optional, Any, Tuple
from dataclasses import dataclass
import numpy as np
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance, VectorParams, CreateCollection, PointStruct, 
    Filter, FieldCondition, SearchRequest, UpdateResult
)
from qdrant_client.http.exceptions import ResponseHandlingException

@dataclass
class SearchResult:
    """Semantic search result with metadata."""
    id: str
    score: float
    content: str
    metadata: Dict[str, Any]

@dataclass  
class EmbeddingPoint:
    """Vector point for storage in Qdrant."""
    id: str
    vector: List[float]
    metadata: Dict[str, Any]

class QdrantClientWrapper:
    """
    Production-ready Qdrant client wrapper with error handling,
    connection management, and domain-specific operations.
    """
    
    def __init__(
        self, 
        url: str = "http://localhost:6333",
        timeout: float = 30.0,
        default_collection: str = "agentic_messages"
    ):
        self._client = AsyncQdrantClient(url=url, timeout=timeout)
        self._default_collection = default_collection
        self._connection_verified = False
        
        logging.info(f"Qdrant client initialized for: {url}")
    
    async def verify_connection(self) -> bool:
        """Verify Qdrant connection and collection setup."""
        try:
            # Check if client is responsive
            collections = await self._client.get_collections()
            
            # Check if default collection exists, create if needed
            collection_exists = any(
                col.name == self._default_collection 
                for col in collections.collections
            )
            
            if not collection_exists:
                await self._create_default_collection()
            
            self._connection_verified = True
            logging.info("Qdrant connection verified successfully")
            return True
            
        except Exception as e:
            logging.error(f"Qdrant connection verification failed: {e}")
            return False
    
    async def store_embeddings(
        self, 
        embeddings: List[EmbeddingPoint],
        collection_name: Optional[str] = None
    ) -> bool:
        """Store vector embeddings with metadata."""
        collection = collection_name or self._default_collection
        
        try:
            # Convert to Qdrant points
            points = [
                PointStruct(
                    id=emb.id,
                    vector=emb.vector,
                    payload=emb.metadata
                )
                for emb in embeddings
            ]
            
            # Batch upsert for efficiency
            result = await self._client.upsert(
                collection_name=collection,
                points=points
            )
            
            logging.info(f"Stored {len(embeddings)} embeddings in {collection}")
            return result.status == "completed"
            
        except Exception as e:
            logging.error(f"Failed to store embeddings: {e}")
            return False
    
    async def semantic_search(
        self,
        query_vector: List[float],
        limit: int = 10,
        score_threshold: float = 0.0,
        metadata_filter: Optional[Dict[str, Any]] = None,
        collection_name: Optional[str] = None
    ) -> List[SearchResult]:
        """Perform semantic search using vector similarity."""
        collection = collection_name or self._default_collection
        
        try:
            # Build search request with optional filtering
            search_request = SearchRequest(
                vector=query_vector,
                limit=limit,
                score_threshold=score_threshold,
                with_payload=True,
                with_vectors=False
            )
            
            # Add metadata filtering if specified
            if metadata_filter:
                search_request.filter = self._build_metadata_filter(metadata_filter)
            
            # Execute search
            results = await self._client.search(
                collection_name=collection,
                **search_request.dict()
            )
            
            # Convert to domain objects
            search_results = []
            for result in results:
                search_results.append(SearchResult(
                    id=str(result.id),
                    score=result.score,
                    content=result.payload.get("content", ""),
                    metadata=result.payload
                ))
            
            logging.info(f"Semantic search returned {len(search_results)} results")
            return search_results
            
        except Exception as e:
            logging.error(f"Semantic search failed: {e}")
            return []
    
    async def hybrid_search(
        self,
        query_vector: List[float],
        text_query: Optional[str] = None,
        limit: int = 10,
        vector_weight: float = 0.7,
        text_weight: float = 0.3,
        collection_name: Optional[str] = None
    ) -> List[SearchResult]:
        """
        Perform hybrid search combining vector similarity and text matching.
        
        This combines semantic similarity with keyword matching for better
        search results across different query types.
        """
        collection = collection_name or self._default_collection
        
        try:
            # Get semantic results
            semantic_results = await self.semantic_search(
                query_vector=query_vector,
                limit=limit * 2,  # Get more to combine with text results
                collection_name=collection
            )
            
            # If no text query, return semantic results
            if not text_query:
                return semantic_results[:limit]
            
            # Get text-based results (if collection supports text search)
            text_results = await self._text_search(
                query=text_query,
                limit=limit * 2,
                collection_name=collection
            )
            
            # Combine and re-rank results
            combined_results = self._combine_search_results(
                semantic_results, text_results,
                vector_weight, text_weight
            )
            
            return combined_results[:limit]
            
        except Exception as e:
            logging.error(f"Hybrid search failed: {e}")
            return []
    
    async def get_collection_stats(
        self, 
        collection_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get collection statistics and health information."""
        collection = collection_name or self._default_collection
        
        try:
            collection_info = await self._client.get_collection(collection)
            
            return {
                "name": collection,
                "points_count": collection_info.points_count,
                "segments_count": collection_info.segments_count,
                "vector_size": collection_info.config.params.vectors.size,
                "distance_metric": collection_info.config.params.vectors.distance.value,
                "status": collection_info.status.value,
                "optimizer_status": collection_info.optimizer_status,
                "indexed_vectors_count": collection_info.indexed_vectors_count or 0
            }
            
        except Exception as e:
            logging.error(f"Failed to get collection stats: {e}")
            return {"error": str(e)}
    
    async def delete_points(
        self,
        point_ids: List[str],
        collection_name: Optional[str] = None
    ) -> bool:
        """Delete specific points from collection."""
        collection = collection_name or self._default_collection
        
        try:
            result = await self._client.delete(
                collection_name=collection,
                points_selector=point_ids
            )
            
            logging.info(f"Deleted {len(point_ids)} points from {collection}")
            return result.status == "completed"
            
        except Exception as e:
            logging.error(f"Failed to delete points: {e}")
            return False
    
    # Private helper methods
    
    async def _create_default_collection(self):
        """Create default collection with optimal settings."""
        await self._client.create_collection(
            collection_name=self._default_collection,
            vectors_config=VectorParams(
                size=1536,  # OpenAI embedding size
                distance=Distance.COSINE  # Cosine similarity
            )
        )
        logging.info(f"Created default collection: {self._default_collection}")
    
    def _build_metadata_filter(self, metadata_filter: Dict[str, Any]) -> Filter:
        """Build Qdrant filter from metadata conditions."""
        conditions = []
        
        for key, value in metadata_filter.items():
            if isinstance(value, list):
                # Handle list values with "in" operator
                conditions.append(
                    FieldCondition(key=key, match={"any": value})
                )
            else:
                # Handle single values with exact match
                conditions.append(
                    FieldCondition(key=key, match={"value": value})
                )
        
        return Filter(must=conditions)
    
    async def _text_search(
        self, 
        query: str, 
        limit: int, 
        collection_name: str
    ) -> List[SearchResult]:
        """Perform text-based search within vector collection."""
        # This is a simplified implementation
        # In practice, you might want to use a separate text search index
        # or implement full-text search capabilities in Qdrant
        
        try:
            # Search for points containing query terms in content
            filter_condition = Filter(
                should=[
                    FieldCondition(
                        key="content",
                        match={"text": query}
                    )
                ]
            )
            
            # Use scroll to get points matching text criteria
            results = await self._client.scroll(
                collection_name=collection_name,
                scroll_filter=filter_condition,
                limit=limit,
                with_payload=True,
                with_vectors=False
            )
            
            # Convert to search results (simplified scoring)
            search_results = []
            for point in results[0]:  # results is tuple (points, next_page_offset)
                search_results.append(SearchResult(
                    id=str(point.id),
                    score=0.5,  # Simplified text match score
                    content=point.payload.get("content", ""),
                    metadata=point.payload
                ))
            
            return search_results
            
        except Exception as e:
            logging.error(f"Text search failed: {e}")
            return []
```

## 🔧 Error Handling and Resilience

### Custom Exception Classes

```python
class ExternalAPIError(Exception):
    """Base exception for external API errors."""
    pass

class OpenAIServiceError(ExternalAPIError):
    """OpenAI API specific errors."""
    pass

class QdrantServiceError(ExternalAPIError):
    """Qdrant service specific errors."""
    pass

class RateLimitExceededError(ExternalAPIError):
    """Rate limit exceeded for external service."""
    pass

class AuthenticationError(ExternalAPIError):
    """Authentication failed for external service."""
    pass
```

### Retry and Circuit Breaker Pattern

```python
import asyncio
from typing import Callable, Any
import random

class CircuitBreaker:
    """Circuit breaker pattern for external API calls."""
    
    def __init__(
        self,
        failure_threshold: int = 5,
        reset_timeout: float = 60.0,
        expected_exception: type = Exception
    ):
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self.expected_exception = expected_exception
        
        self._failure_count = 0
        self._last_failure_time = None
        self._state = "CLOSED"  # CLOSED, OPEN, HALF_OPEN
    
    async def call(self, func: Callable, *args, **kwargs) -> Any:
        """Execute function with circuit breaker protection."""
        
        if self._state == "OPEN":
            if self._should_attempt_reset():
                self._state = "HALF_OPEN"
            else:
                raise ExternalAPIError("Circuit breaker is OPEN")
        
        try:
            result = await func(*args, **kwargs)
            self._on_success()
            return result
            
        except self.expected_exception as e:
            self._on_failure()
            raise
    
    def _should_attempt_reset(self) -> bool:
        """Check if enough time has passed to attempt reset."""
        if self._last_failure_time is None:
            return True
        return (asyncio.get_event_loop().time() - self._last_failure_time) >= self.reset_timeout
    
    def _on_success(self):
        """Handle successful call."""
        self._failure_count = 0
        self._state = "CLOSED"
    
    def _on_failure(self):
        """Handle failed call."""
        self._failure_count += 1
        self._last_failure_time = asyncio.get_event_loop().time()
        
        if self._failure_count >= self.failure_threshold:
            self._state = "OPEN"

async def retry_with_exponential_backoff(
    func: Callable,
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    *args,
    **kwargs
) -> Any:
    """Retry function with exponential backoff."""
    
    for attempt in range(max_retries + 1):
        try:
            return await func(*args, **kwargs)
            
        except Exception as e:
            if attempt == max_retries:
                raise
            
            delay = min(base_delay * (2 ** attempt), max_delay)
            jitter = random.uniform(0, 0.1) * delay  # Add jitter
            await asyncio.sleep(delay + jitter)
            
            logging.warning(f"Attempt {attempt + 1} failed, retrying in {delay:.2f}s: {e}")
```

## 📊 Monitoring and Observability

### API Client Metrics

```python
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List

@dataclass
class APIMetrics:
    """Comprehensive API usage metrics."""
    service_name: str
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    total_tokens: int = 0  # For token-based APIs
    total_latency: float = 0.0
    error_counts: Dict[str, int] = field(default_factory=dict)
    last_request_time: Optional[datetime] = None
    
    @property
    def success_rate(self) -> float:
        if self.total_requests == 0:
            return 0.0
        return self.successful_requests / self.total_requests
    
    @property
    def average_latency(self) -> float:
        if self.total_requests == 0:
            return 0.0
        return self.total_latency / self.total_requests
    
    def record_request(self, success: bool, latency: float, error_type: Optional[str] = None):
        """Record API request metrics."""
        self.total_requests += 1
        self.total_latency += latency
        self.last_request_time = datetime.utcnow()
        
        if success:
            self.successful_requests += 1
        else:
            self.failed_requests += 1
            if error_type:
                self.error_counts[error_type] = self.error_counts.get(error_type, 0) + 1

class APIMetricsCollector:
    """Centralized metrics collection for all external APIs."""
    
    def __init__(self):
        self._metrics: Dict[str, APIMetrics] = {}
    
    def get_metrics(self, service_name: str) -> APIMetrics:
        """Get metrics for specific service."""
        if service_name not in self._metrics:
            self._metrics[service_name] = APIMetrics(service_name)
        return self._metrics[service_name]
    
    def get_all_metrics(self) -> Dict[str, APIMetrics]:
        """Get metrics for all services."""
        return self._metrics.copy()
    
    def reset_metrics(self, service_name: Optional[str] = None):
        """Reset metrics for service or all services."""
        if service_name:
            if service_name in self._metrics:
                del self._metrics[service_name]
        else:
            self._metrics.clear()
```

## 🧪 Testing External API Clients

### Mock Client Implementations

```python
class MockOpenAIClient(OpenAIClient):
    """Mock OpenAI client for testing."""
    
    def __init__(self):
        # Don't call super().__init__() to avoid API key requirement
        self._responses = {}
        self._call_count = 0
    
    def set_mock_response(self, method: str, response: Any):
        """Set predefined response for testing."""
        self._responses[method] = response
    
    async def classify_message(self, content: str, context=None) -> ClassificationResult:
        self._call_count += 1
        
        if "classify_message" in self._responses:
            return self._responses["classify_message"]
        
        # Default mock response
        return ClassificationResult(
            intent="test_intent",
            confidence=0.8,
            summary="Mock classification",
            tags=["test", "mock"]
        )

# Usage in tests
@pytest.mark.asyncio
async def test_message_classification():
    mock_client = MockOpenAIClient()
    mock_client.set_mock_response("classify_message", ClassificationResult(
        intent="question",
        confidence=0.9,
        summary="User asking about AI",
        tags=["ai", "question"]
    ))
    
    result = await mock_client.classify_message("What is artificial intelligence?")
    
    assert result.intent == "question"
    assert result.confidence == 0.9
    assert "ai" in result.tags
```

---

**🌐 Integration Note**: External API clients serve as the boundary between your domain and third-party services. They should provide clean, domain-appropriate interfaces while handling all the complexity of authentication, rate limiting, error handling, and data transformation. Focus on resilience, observability, and testability to ensure your system remains reliable even when external services have issues.