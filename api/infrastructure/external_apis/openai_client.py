"""
OpenAI API Client Wrapper

Provides a clean interface to OpenAI API with error handling and resilience.
"""

import logging
from typing import Dict, Any, List, Optional
import httpx
import asyncio
from datetime import datetime

from core.exceptions import ExternalServiceError, RateLimitExceededError


logger = logging.getLogger(__name__)


class OpenAIClient:
    """
    OpenAI API client with comprehensive error handling and resilience patterns.
    """
    
    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1"):
        self.api_key = api_key
        self.base_url = base_url
        self._session = None
        
        # Rate limiting and retry settings
        self.max_retries = 3
        self.base_delay = 1.0
        self.max_delay = 60.0
        
    async def __aenter__(self):
        """Async context manager entry."""
        self._session = httpx.AsyncClient(
            timeout=30.0,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }
        )
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        if self._session:
            await self._session.aclose()
    
    async def chat_completion(
        self,
        messages: List[Dict[str, str]],
        model: str = "gpt-4",
        temperature: float = 0.7,
        max_tokens: int = 1000,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Create a chat completion using OpenAI API.
        
        Args:
            messages: List of message dictionaries
            model: Model to use for completion
            temperature: Sampling temperature
            max_tokens: Maximum tokens in response
            **kwargs: Additional parameters
            
        Returns:
            OpenAI API response
            
        Raises:
            ExternalServiceError: If API call fails
            RateLimitExceededError: If rate limits are exceeded
        """
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            **kwargs
        }
        
        return await self._make_request(
            method="POST",
            endpoint="/chat/completions",
            json_data=payload
        )
    
    async def classify_text(
        self,
        text: str,
        model: str = "gpt-3.5-turbo",
        **kwargs
    ) -> Dict[str, Any]:
        """
        Classify text using OpenAI API.
        
        Args:
            text: Text to classify
            model: Model to use
            **kwargs: Additional parameters
            
        Returns:
            Classification response
        """
        system_prompt = """You are an intelligent text classifier. Analyze the given text and provide:
1. Intent: The primary purpose or intent of the message
2. Confidence: Your confidence level (0-100)
3. Summary: A brief summary of the content
4. Tags: Relevant tags (max 5)

Respond in valid JSON format:
{
  "intent": "string",
  "confidence": number,
  "summary": "string",
  "tags": ["tag1", "tag2", ...]
}"""
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Classify this text: {text}"}
        ]
        
        response = await self.chat_completion(
            messages=messages,
            model=model,
            temperature=0.3,  # Lower temperature for classification
            max_tokens=500,
            **kwargs
        )
        
        # Extract and parse JSON from response
        content = response["choices"][0]["message"]["content"]
        try:
            import json
            return json.loads(content)
        except json.JSONDecodeError:
            logger.warning(f"Failed to parse classification response: {content}")
            return {
                "intent": "unknown",
                "confidence": 50,
                "summary": text[:100],
                "tags": []
            }
    
    async def extract_insights(
        self,
        conversation_data: Dict[str, Any],
        model: str = "gpt-4",
        **kwargs
    ) -> List[Dict[str, Any]]:
        """
        Extract insights from conversation data using OpenAI API.
        
        Args:
            conversation_data: Structured conversation data
            model: Model to use
            **kwargs: Additional parameters
            
        Returns:
            List of extracted insights
        """
        system_prompt = """Du bist ein intelligenter Knowledge-Analyst, der überraschende Verbindungen und tiefe Einsichten in Gesprächen findet.

Deine Aufgaben:
1. Finde unerwartete Verbindungen zwischen scheinbar unzusammenhängenden Konzepten
2. Erkenne wiederkehrende Themen und Muster
3. Identifiziere tiefere Bedeutungsebenen und Metaphern
4. Entdecke potentielle Erkenntnisse und Aha-Momente

Antworte IMMER als valides JSON Array mit Objekten im Format:
{
  "type": "cross_domain_connection" | "recurring_theme" | "deep_insight" | "metaphorical_connection",
  "concepts": ["konzept1", "konzept2"],
  "connection_type": "kurze beschreibung der verbindung",
  "description": "detaillierte erklärung der erkenntnis",
  "confidence": 0.1-1.0,
  "evidence": "textuelle belege aus dem gespräch"
}

Sei kreativ aber präzise. Finde auch subtile Verbindungen!"""
        
        # Prepare conversation summary for analysis
        content_summary = self._prepare_conversation_summary(conversation_data)
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content_summary}
        ]
        
        response = await self.chat_completion(
            messages=messages,
            model=model,
            temperature=0.7,
            max_tokens=1000,
            **kwargs
        )
        
        # Parse insights from response
        content = response["choices"][0]["message"]["content"]
        try:
            import json
            insights = json.loads(content)
            return insights if isinstance(insights, list) else insights.get("insights", [])
        except json.JSONDecodeError:
            logger.warning(f"Failed to parse insights response: {content}")
            return []
    
    def _prepare_conversation_summary(self, conversation_data: Dict[str, Any]) -> str:
        """Prepare conversation data for insight analysis."""
        message_count = conversation_data.get("message_count", 0)
        content_themes = conversation_data.get("content_themes", [])
        top_tags = conversation_data.get("top_tags", [])
        
        themes_text = "\n".join([
            f"- {theme.get('intent', 'unknown')}: {theme.get('content', '')[:100]}... (Tags: {', '.join(theme.get('tags', [])[:3])})"
            for theme in content_themes[:5]
        ])
        
        tags_text = ", ".join([
            f"{tag.get('tag', '')}({tag.get('count', 0)})"
            for tag in top_tags[:10]
        ])
        
        return f"""Analysiere diese Gesprächsdaten und finde interessante Einsichten:

📊 Übersicht:
- {message_count} Nachrichten
- {len(set(tag.get('tag', '') for tag in top_tags))} einzigartige Tags

🎯 Hauptthemen:
{themes_text}

🏷️ Häufige Tags:
{tags_text}

Finde besonders:
1. Überraschende Verbindungen zwischen verschiedenen Domänen
2. Wiederkehrende Muster die nicht offensichtlich sind  
3. Tiefere psychologische/philosophische Bedeutungen
4. Metaphorische Verbindungen zwischen Konzepten
5. Potentielle Erkenntnisse für persönliche Entwicklung

Antworte als JSON Array mit mindestens 3-7 Insights."""
    
    async def _make_request(
        self,
        method: str,
        endpoint: str,
        json_data: Optional[Dict] = None,
        params: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Make a request to OpenAI API with retry logic and error handling.
        """
        url = f"{self.base_url}{endpoint}"
        
        for attempt in range(self.max_retries + 1):
            try:
                if not self._session:
                    raise ExternalServiceError("openai", "request", "Client session not initialized")
                
                if method.upper() == "POST":
                    response = await self._session.post(url, json=json_data, params=params)
                else:
                    response = await self._session.get(url, params=params)
                
                # Handle different status codes
                if response.status_code == 200:
                    return response.json()
                
                elif response.status_code == 429:
                    # Rate limited
                    retry_after = int(response.headers.get("retry-after", 60))
                    logger.warning(f"OpenAI rate limit exceeded, retrying after {retry_after}s")
                    
                    if attempt < self.max_retries:
                        await asyncio.sleep(min(retry_after, self.max_delay))
                        continue
                    else:
                        raise RateLimitExceededError("openai", retry_after)
                
                elif response.status_code in [500, 502, 503, 504]:
                    # Server errors - retry with backoff
                    if attempt < self.max_retries:
                        delay = min(self.base_delay * (2 ** attempt), self.max_delay)
                        logger.warning(f"OpenAI server error {response.status_code}, retrying in {delay}s")
                        await asyncio.sleep(delay)
                        continue
                    else:
                        raise ExternalServiceError(
                            "openai", 
                            endpoint, 
                            f"Server error: {response.status_code}"
                        )
                
                else:
                    # Client errors - don't retry
                    error_text = response.text
                    logger.error(f"OpenAI API error {response.status_code}: {error_text}")
                    raise ExternalServiceError(
                        "openai",
                        endpoint,
                        f"API error {response.status_code}: {error_text}"
                    )
            
            except httpx.RequestError as e:
                # Network errors - retry
                if attempt < self.max_retries:
                    delay = min(self.base_delay * (2 ** attempt), self.max_delay)
                    logger.warning(f"OpenAI network error: {e}, retrying in {delay}s")
                    await asyncio.sleep(delay)
                    continue
                else:
                    raise ExternalServiceError("openai", endpoint, f"Network error: {e}")
        
        # Should not reach here
        raise ExternalServiceError("openai", endpoint, "Max retries exceeded")
    
    def get_health_status(self) -> Dict[str, Any]:
        """Get health status of the OpenAI client."""
        return {
            "service": "openai",
            "status": "configured" if self.api_key else "not_configured",
            "base_url": self.base_url,
            "has_api_key": bool(self.api_key),
            "api_key_prefix": self.api_key[:10] + "..." if self.api_key else None
        }