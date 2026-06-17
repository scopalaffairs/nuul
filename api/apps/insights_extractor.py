"""
Insights v1 - Bounded, Deterministic JSON Extraction (North Star T6)

Extract structured insights: key_points, entities, actions, summary_100.
Heuristics first, LLM fallback (1 call max, <4k tokens).
Cache by content hash (SHA256).

Target: Valid JSON schema, avg tokens <200.
"""

import hashlib
import json
import re
from typing import Dict, List, Optional
from datetime import datetime

from config import OPENAI_MODEL

from infrastructure.external_apis.openai_gateway import get_async_openai
from sqlalchemy import text
from sqlalchemy.orm import Session


class InsightsExtractor:
    """Extract structured insights with heuristic + LLM fallback"""

    def __init__(self):
        self.openai_client = get_async_openai()

    async def extract(
        self,
        content: str,
        message_id: str,
        db: Session,
        force: bool = False
    ) -> Dict:
        """
        Extract insights with caching.

        Args:
            content: Message content
            message_id: Message UUID (for cache key)
            db: Database session
            force: Bypass cache

        Returns:
            {
                "key_points": [...],
                "entities": [...],
                "actions": [...],
                "summary_100": str,
                "method": "heuristic" | "llm",
                "cached": bool,
                "tokens_used": int
            }
        """
        # Generate cache key
        cache_key = self._cache_key(content)

        # Check cache
        if not force:
            cached = await self._get_cached(db, cache_key)
            if cached:
                cached['cached'] = True
                return cached

        # Try heuristic extraction first
        insights = self._heuristic_extract(content)

        # Fallback to LLM if heuristics insufficient
        if self._needs_llm_fallback(insights, content):
            insights = await self._llm_extract(content)
            insights['method'] = 'llm'
        else:
            insights['method'] = 'heuristic'
            insights['tokens_used'] = 0

        # Cache result
        insights['cached'] = False
        await self._cache_result(db, cache_key, message_id, insights)

        return insights

    def _heuristic_extract(self, content: str) -> Dict:
        """
        Extract insights using regex/heuristics.
        Fast, deterministic, zero tokens.
        """
        # Key points: sentences with markers (important, key, note, etc.)
        key_markers = r'(?i)(important|key|note|remember|critical|must|should|todo|action)'
        key_sents = [
            s.strip() for s in re.split(r'[.!?]\s+', content)
            if re.search(key_markers, s) and len(s) > 20
        ][:3]

        # Entities: capitalized words/phrases (NER-lite)
        entities = list(set(re.findall(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b', content)))[:10]

        # Actions: verbs in imperative/infinitive
        action_patterns = r'(?i)\b(to\s+\w+|will\s+\w+|should\s+\w+|need\s+to\s+\w+|must\s+\w+)'
        actions = list(set(re.findall(action_patterns, content)))[:5]

        # Summary: first 100 chars
        summary_100 = content[:97] + '...' if len(content) > 100 else content

        return {
            'key_points': key_sents,
            'entities': entities,
            'actions': actions,
            'summary_100': summary_100
        }

    def _needs_llm_fallback(self, insights: Dict, content: str) -> bool:
        """Check if heuristics are insufficient"""
        # If heuristics found enough, skip LLM
        if len(insights['key_points']) >= 2 and len(insights['entities']) >= 3:
            return False

        # If content is too short, heuristics are enough
        if len(content) < 200:
            return False

        # If content is too long, skip LLM (over 4k tokens ~ 16k chars)
        if len(content) > 15000:
            return False

        return True

    async def _llm_extract(self, content: str) -> Dict:
        """
        LLM extraction (bounded prompt, single call).
        Max 4k tokens input, ~200 tokens output.
        """
        # Truncate to 4k tokens (~16k chars)
        truncated = content[:15000]

        prompt = f"""Extract insights from this text as JSON:

Text: {truncated}

Return JSON with:
- key_points: array of 2-3 main points (strings)
- entities: array of 5-10 named entities (people, places, concepts)
- actions: array of 3-5 action items or tasks mentioned
- summary_100: one-sentence summary (max 100 chars)

JSON only, no explanation:"""

        try:
            response = await self.openai_client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=300,
                response_format={"type": "json_object"}
            )

            result = json.loads(response.choices[0].message.content)
            tokens_used = response.usage.total_tokens

            # Validate schema
            validated = {
                'key_points': result.get('key_points', [])[:3],
                'entities': result.get('entities', [])[:10],
                'actions': result.get('actions', [])[:5],
                'summary_100': result.get('summary_100', '')[:100],
                'tokens_used': tokens_used
            }

            return validated

        except Exception as e:
            print(f"❌ LLM extraction failed: {e}")
            # Fallback to heuristics
            heuristic = self._heuristic_extract(content)
            heuristic['tokens_used'] = 0
            heuristic['error'] = str(e)
            return heuristic

    def _cache_key(self, content: str) -> str:
        """SHA256 hash of content"""
        return hashlib.sha256(content.encode()).hexdigest()

    async def _get_cached(self, db: Session, cache_key: str) -> Optional[Dict]:
        """Retrieve from cache"""
        try:
            result = db.execute(
                text("""
                    SELECT insights, tokens_used, method, created_at
                    FROM insights_cache
                    WHERE cache_key = :cache_key
                    AND created_at > NOW() - INTERVAL '30 days'
                """),
                {"cache_key": cache_key}
            ).first()

            if result:
                return {
                    **result.insights,
                    'tokens_used': result.tokens_used,
                    'method': result.method
                }
        except:
            pass
        return None

    async def _cache_result(self, db: Session, cache_key: str, message_id: str, insights: Dict):
        """Store in cache"""
        try:
            db.execute(
                text("""
                    INSERT INTO insights_cache (cache_key, message_id, insights, tokens_used, method, created_at)
                    VALUES (:cache_key, :message_id, :insights, :tokens_used, :method, NOW())
                    ON CONFLICT (cache_key) DO UPDATE
                    SET insights = EXCLUDED.insights,
                        tokens_used = EXCLUDED.tokens_used,
                        method = EXCLUDED.method,
                        created_at = NOW()
                """),
                {
                    "cache_key": cache_key,
                    "message_id": message_id,
                    "insights": json.dumps({
                        'key_points': insights['key_points'],
                        'entities': insights['entities'],
                        'actions': insights['actions'],
                        'summary_100': insights['summary_100']
                    }),
                    "tokens_used": insights.get('tokens_used', 0),
                    "method": insights.get('method', 'heuristic')
                }
            )
            db.commit()
        except Exception as e:
            print(f"⚠️  Cache write failed: {e}")
            db.rollback()


# Convenience function
async def extract_insights(
    db: Session,
    content: str,
    message_id: str,
    force: bool = False
) -> Dict:
    """Extract insights with caching"""
    extractor = InsightsExtractor()
    return await extractor.extract(content, message_id, db, force)
