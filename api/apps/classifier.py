import json
from typing import Any, Dict

import httpx
from decouple import config


async def classify_text(text: str) -> dict:
    """Call OpenAI API for text classification"""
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

        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=30.0,
            )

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
