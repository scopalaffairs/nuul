"""
Smart Classifier - Context-Aware Classification with Cost Optimization

Best Practices:
1. Content-length-aware prompting
2. Re-classification on significant edits
3. Cost optimization through batching and caching
4. Human-in-the-loop feedback integration
"""

import json
import hashlib
import asyncio
from typing import Any, Dict, Optional, List
from datetime import datetime, timedelta

from config import OPENAI_MODEL

import httpx
from decouple import config

from infrastructure.resilience import (
    retry_with_backoff,
    get_circuit_breaker,
    CircuitBreakerOpenError
)


# Cache for recent classifications (in-memory, could be Redis in production)
_classification_cache = {}
_CACHE_TTL = timedelta(hours=1)


def _get_cache_key(text: str, context: Optional[str] = None) -> str:
    """Generate cache key from text content and optional context"""
    content = f"{text}:{context or ''}"
    return hashlib.md5(content.encode()).hexdigest()


def _get_cached_classification(cache_key: str) -> Optional[Dict]:
    """Get classification from cache if not expired"""
    if cache_key in _classification_cache:
        cached_data, timestamp = _classification_cache[cache_key]
        if datetime.now() - timestamp < _CACHE_TTL:
            return cached_data
        else:
            del _classification_cache[cache_key]
    return None


def _cache_classification(cache_key: str, result: Dict):
    """Store classification in cache"""
    _classification_cache[cache_key] = (result, datetime.now())


def _build_smart_prompt(text: str, context: Optional[Dict] = None) -> str:
    """
    Build context-aware prompt based on text length and type

    Strategy:
    - Short texts (<50 chars): Extract topic/theme, be liberal with tags
    - Medium texts (50-500 chars): Standard classification
    - Long texts (>500 chars): Detailed analysis with hierarchical tags
    - Quotes: Identify source, theme, sentiment
    - Code snippets: Tech stack, purpose, complexity
    """
    text_length = len(text)

    # Detect content type
    is_code = any(keyword in text.lower() for keyword in ['def ', 'function', 'class ', 'import ', 'const ', 'let ', 'var '])
    is_quote = text.startswith('"') and text.endswith('"')
    has_url = 'http://' in text or 'https://' in text

    # Build context-specific prompt
    if text_length < 50:
        # SHORT TEXT PROMPT - More liberal, focus on essence
        return f"""
Du bist ein Experte für semantische Analyse. Analysiere diesen KURZEN Text und extrahiere seinen Kern.

Bei kurzen Texten oder Zitaten:
- Interpretiere den Kontext und die implizite Bedeutung
- Gib hilfreiche, beschreibende Tags (nicht "unklar" oder "interpretationsschwierig")
- Wenn es ein Zitat ist: identifiziere Thema, Stimmung, mögliche Quelle
- Wenn es kryptisch ist: extrahiere mögliche Themen/Metaphern

Beispiele:
- "erst messen, dann bauen" → Tags: ["best-practice", "messen", "entwicklung", "devops", "zitat"]
- "E = mc²" → Tags: ["physik", "einstein", "formel", "energie"]
- "Kaffeepause!" → Tags: ["pause", "alltag", "produktivität"]

Text: "{text}"

Antworte mit JSON:
{{
    "intent": "hauptthema oder zweck",
    "confidence": 0.0-1.0,
    "summary": "prägnante interpretation (nicht 'unklar'!)",
    "tags": ["beschreibend", "thematisch", "hilfreich"],
    "reasoning": "kurze erklärung der interpretation"
}}
"""

    elif is_code:
        # CODE SNIPPET PROMPT
        return f"""
Du bist ein Experte für Code-Analyse. Analysiere diesen Code-Schnipsel.

Fokus:
- Programmiersprache
- Zweck/Funktionalität
- Tech-Stack
- Komplexität
- Patterns/Best-Practices

Code:
```
{text}
```

Antworte mit JSON:
{{
    "intent": "zweck_des_codes",
    "confidence": 0.0-1.0,
    "summary": "was der code macht",
    "tags": ["sprache", "framework", "pattern", "zweck"],
    "tech_stack": ["verwendete technologien"]
}}
"""

    elif is_quote:
        # QUOTE PROMPT
        return f"""
Du bist ein Experte für Zitat-Analyse. Analysiere dieses Zitat.

Fokus:
- Hauptthema/Botschaft
- Tonalität (humor, ernst, inspirierend, etc.)
- Mögliche Quelle/Kontext
- Anwendungsbereich

Zitat: {text}

Antworte mit JSON:
{{
    "intent": "thema_des_zitats",
    "confidence": 0.0-1.0,
    "summary": "kern der botschaft",
    "tags": ["thema", "tonalität", "kontext", "anwendung"],
    "source_hint": "mögliche quelle (person/werk) falls erkennbar"
}}
"""

    elif text_length > 500:
        # LONG TEXT PROMPT - Detailed hierarchical analysis
        return f"""
Du bist ein Experte für Textanalyse. Analysiere diesen ausführlichen Text.

Fokus:
- Hauptthemen und Unterthemen
- Kernaussagen
- Hierarchische Tag-Struktur (allgemein → spezifisch)
- Querverbindungen zu anderen Themen

Text: "{text}"

Antworte mit JSON:
{{
    "intent": "hauptintention",
    "confidence": 0.0-1.0,
    "summary": "zusammenfassung der kernaussagen",
    "tags": ["hauptthema", "unterthema1", "unterthema2", "methode", "kontext"],
    "key_concepts": ["wichtigste konzepte"],
    "related_topics": ["verwandte themen für vernetzung"]
}}
"""

    else:
        # STANDARD PROMPT - Medium-length text
        return f"""
Du bist ein Experte für Textklassifikation. Analysiere diesen Text.

Fokus:
- Hauptthema und Intention
- Hilfreiche, beschreibende Tags (keine Füllwörter wie "unklar")
- Praktischer Nutzen der Klassifikation
- Vernetzungspotential

Text: "{text}"

Antworte mit JSON:
{{
    "intent": "hauptintention",
    "confidence": 0.0-1.0,
    "summary": "prägnante zusammenfassung",
    "tags": ["thema", "kategorie", "typ", "kontext"]
}}
"""


async def classify_with_context(
    text: str,
    context: Optional[Dict] = None,
    use_cache: bool = True,
    model: str = OPENAI_MODEL
) -> Dict:
    """
    Smart classification with context awareness and cost optimization

    Args:
        text: Text to classify
        context: Optional context (session_id, previous_tags, user_preferences, etc.)
        use_cache: Whether to use classification cache
        model: OpenAI model to use (gpt-4o-mini, gpt-3.5-turbo or gpt-4)

    Returns:
        Classification result with enhanced metadata
    """

    # Check cache first
    if use_cache:
        cache_key = _get_cache_key(text, str(context) if context else None)
        cached = _get_cached_classification(cache_key)
        if cached:
            cached['from_cache'] = True
            return cached

    try:
        api_key = config("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required")

        # Build smart, context-aware prompt
        prompt = _build_smart_prompt(text, context)

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "Du bist ein Experte für semantische Textanalyse. Antworte NUR mit gültigem JSON.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.3,  # Low temperature for consistent results
            "max_tokens": 500,
            # Force valid JSON output. Without this the model wraps JSON in
            # markdown fences / prose on long or code-heavy content, which made
            # json.loads() fail (~40% "parsing_error"). The system prompt already
            # contains the word "JSON" as required by this mode.
            "response_format": {"type": "json_object"},
        }

        # Call OpenAI API
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers=headers,
                json=payload
            )

        if response.status_code == 200:
            openai_response = response.json()
            content = openai_response["choices"][0]["message"]["content"]

            try:
                result = json.loads(content.strip())

                # Add metadata
                result['from_cache'] = False
                result['model_used'] = model
                result['text_length'] = len(text)
                result['prompt_type'] = _detect_prompt_type(text)

                # Cache successful result
                if use_cache:
                    _cache_classification(cache_key, result)

                return result

            except json.JSONDecodeError:
                return {
                    "intent": "parsing_error",
                    "confidence": 0,
                    "summary": f"Could not parse response: {content[:100]}",
                    "tags": ["parsing_error"],
                    "from_cache": False
                }
        else:
            return {
                "intent": "api_error",
                "confidence": 0,
                "summary": f"API error: {response.status_code}",
                "tags": ["api_error"],
                "from_cache": False
            }

    except Exception as e:
        print(f"Smart classification error: {e}")
        return {
            "intent": "error",
            "confidence": 0,
            "summary": f"Error: {str(e)}",
            "tags": ["error"],
            "from_cache": False
        }


def _detect_prompt_type(text: str) -> str:
    """Detect which prompt type was used"""
    length = len(text)
    if length < 50:
        return "short_text"
    elif length > 500:
        return "long_text"
    elif 'def ' in text or 'function' in text:
        return "code"
    elif text.startswith('"') and text.endswith('"'):
        return "quote"
    else:
        return "standard"


async def should_reclassify(
    original_text: str,
    edited_text: str,
    original_classification: Dict
) -> bool:
    """
    Determine if re-classification is needed after edit

    Cost-optimization strategy:
    - Skip if text change < 20%
    - Skip if only formatting changed
    - Skip if confidence was high (>80, 0-100 scale) and change is minor
    - Always re-classify if text doubled/halved in size
    """
    if original_text == edited_text:
        return False

    # Calculate text similarity
    original_len = len(original_text)
    edited_len = len(edited_text)

    # Significant size change
    if edited_len < original_len * 0.5 or edited_len > original_len * 2:
        return True

    # Calculate character-level change
    change_ratio = abs(edited_len - original_len) / max(original_len, 1)

    # High confidence + minor change = skip
    if original_classification.get('confidence', 0) > 80 and change_ratio < 0.2:
        return False

    # Moderate change
    if change_ratio > 0.3:
        return True

    # Word-level change check
    original_words = set(original_text.lower().split())
    edited_words = set(edited_text.lower().split())

    words_changed = len(original_words.symmetric_difference(edited_words))
    total_words = len(original_words.union(edited_words))

    word_change_ratio = words_changed / max(total_words, 1)

    # More than 30% words changed
    return word_change_ratio > 0.3


# Batch classification for cost optimization
async def batch_classify(
    texts: list[str],
    batch_size: int = 20,
    model: str = OPENAI_MODEL
) -> list[Dict]:
    """
    Batch classify multiple texts efficiently

    Strategy:
    - Process in batches to reduce API calls
    - Use parallel requests within batch
    - Share cache across batch
    """
    results = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i:i+batch_size]

        # Process batch in parallel
        batch_results = await asyncio.gather(*[
            classify_with_context(text, use_cache=True, model=model)
            for text in batch
        ])

        results.extend(batch_results)

    return results
