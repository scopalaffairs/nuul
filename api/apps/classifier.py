import json
from typing import Any, Dict

import httpx
from decouple import config

from infrastructure.resilience import (
    retry_with_backoff,
    get_circuit_breaker,
    CircuitBreakerOpenError
)


# Initialize circuit breaker for OpenAI API calls
openai_circuit_breaker = get_circuit_breaker(
    name="openai_classification",
    failure_threshold=10,      # Open circuit after 10 consecutive failures
    recovery_timeout=60,       # Wait 60s before attempting recovery
    success_threshold=3        # Need 3 successes to close circuit
)


@retry_with_backoff(
    max_retries=3,
    initial_delay=1.0,
    max_delay=10.0,
    exponential_base=2.0,
    exceptions=(httpx.HTTPError, httpx.TimeoutException)
)
async def _call_openai_api(headers: dict, payload: dict) -> httpx.Response:
    """
    Make OpenAI API call with retry logic and circuit breaker.

    This internal function is wrapped with:
    - Retry logic with exponential backoff (3 retries: 1s, 2s, 4s)
    - Circuit breaker to prevent cascading failures
    """
    async def make_request():
        async with httpx.AsyncClient(timeout=30.0) as client:
            return await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers=headers,
                json=payload
            )

    # Wrap with circuit breaker
    return await openai_circuit_breaker.call_async(make_request)


async def classify_text(text: str) -> dict:
    """
    Call OpenAI API for text classification with resilience patterns.

    Features:
    - Retry logic with exponential backoff (3 retries)
    - Circuit breaker to prevent cascading failures
    - Graceful degradation on errors
    """
    try:
        # OpenAI API Konfiguration
        api_key = config("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required in .env file or environment")

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        # Prompt für die Klassifikation
        prompt = f"""
            Analysiere den folgenden Text und klassifiziere ihn.
            Gib das Ergebnis als JSON mit folgender Struktur zurück:
            {{
                "intent": "category_name",
                "confidence": 0.95,
                "summary": "kurze Zusammenfassung des Texts",
                "tags": ["tag1", "tag2", "tag3"]
            }}

            Text zu analysieren: {text}
            """

        payload = {
            "model": "gpt-3.5-turbo",  # oder "gpt-4" je nach Bedarf
            "messages": [
                {
                    "role": "system",
                    "content": "Du bist ein Experte für Textklassifikation. Antworte nur mit gültigem JSON.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.3,
            "max_tokens": 500,
        }

        # Call OpenAI API with retry and circuit breaker
        response = await _call_openai_api(headers, payload)

        if response.status_code == 200:
            openai_response = response.json()

            # OpenAI Antwort extrahieren
            content = openai_response["choices"][0]["message"]["content"]

            try:
                # JSON aus der Antwort parsen
                result = json.loads(content.strip())

                # Validierung der erwarteten Felder
                required_fields = ["intent", "confidence", "summary", "tags"]
                for field in required_fields:
                    if field not in result:
                        result[field] = get_default_value(field)

                return result

            except json.JSONDecodeError:
                # Fallback wenn JSON parsing fehlschlägt
                return {
                    "intent": "parsing_error",
                    "confidence": 0,
                    "summary": f"Could not parse OpenAI response: {content[:100]}...",
                    "tags": ["parsing_error"],
                }
        else:
            error_detail = (
                response.text if response.text else f"HTTP {response.status_code}"
            )
            return {
                "intent": "api_error",
                "confidence": 0,
                "summary": f"OpenAI API error: {error_detail}",
                "tags": ["api_error"],
            }

    except CircuitBreakerOpenError as e:
        # Circuit breaker is open - service is down
        print(f"🔴 Circuit breaker OPEN: {e}")
        return {
            "intent": "circuit_open",
            "confidence": 0,
            "summary": "OpenAI service temporarily unavailable (circuit breaker open)",
            "tags": ["circuit_open", "service_unavailable"],
        }

    except Exception as e:
        print(f"Classification error: {e}")
        return {
            "intent": "error",
            "confidence": 0,
            "summary": f"Error: {str(e)}",
            "tags": ["error"],
        }


def get_default_value(field: str) -> Any:
    """Gibt Standardwerte für fehlende Felder zurück"""
    defaults = {
        "intent": "unknown",
        "confidence": 0.0,
        "summary": "No summary available",
        "tags": [],
    }
    return defaults.get(field, None)
