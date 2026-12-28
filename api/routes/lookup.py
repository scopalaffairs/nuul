"""
Inline word lookup for the editor ("Nachschlagen").

Cascade (all fetched server-side, in parallel, best-effort):
  1. Wikipedia (de) REST summary  — names, concepts (Newton, Photosynthese, ...)
  2. Wiktionary (de) plain extract — Fremdwörter, rare words
  3. Wiktionary (en) definition API — foreign-language lemmas (serendipity, ...)
  4. DWDS wb/snippet — part of speech + canonical dictionary link (no defs, legal)
  5. Brave Web Search — ONLY as fallback when 1-3 yield nothing and
     BRAVE_API_KEY is set (paid credits, so strictly last resort)

The hits are condensed by the configured OpenAI model into a compact German
dictionary-style card (etymology, meanings, synonyms) and cached in
lookup_cache — every term costs external calls exactly once.

Endpoints:
  GET /api/lookup?term=...&context=...&refresh=false
  GET /api/lookup/terms          — cached terms (for hover-on-highlight)
"""

import json
import os
from datetime import datetime
from typing import Dict, List, Optional
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text

from models import engine
from infrastructure.external_apis.openai_gateway import resilient_chat

router = APIRouter(prefix="/api/lookup")

SOURCE_TIMEOUT = 6.0
UA = {"User-Agent": "agentic-kb/1.0 (personal knowledge base; lookup feature)"}


class LookupResponse(BaseModel):
    term: str
    summary_md: str
    sources: List[Dict]
    source_kind: str
    cached: bool
    kb_message_id: Optional[str] = None
    response_time_ms: int


def _norm(term: str) -> str:
    return " ".join(term.strip().lower().split())


# ---------------------------------------------------------------- sources ---

async def _fetch_wikipedia_de(client: httpx.AsyncClient, term: str) -> Optional[Dict]:
    try:
        r = await client.get(
            f"https://de.wikipedia.org/api/rest_v1/page/summary/{quote(term)}",
            params={"redirect": "true"},
        )
        if r.status_code != 200:
            return None
        d = r.json()
        extract = (d.get("extract") or "").strip()
        if not extract or d.get("type") == "disambiguation":
            return None
        return {
            "kind": "wikipedia_de",
            "title": d.get("title") or term,
            "url": (d.get("content_urls", {}).get("desktop", {}) or {}).get("page", ""),
            "text": extract[:2000],
        }
    except Exception:
        return None


async def _fetch_wiktionary_de(client: httpx.AsyncClient, term: str) -> Optional[Dict]:
    try:
        r = await client.get(
            "https://de.wiktionary.org/w/api.php",
            params={
                "action": "query", "prop": "extracts", "explaintext": 1,
                "format": "json", "redirects": 1, "titles": term,
            },
        )
        if r.status_code != 200:
            return None
        pages = r.json().get("query", {}).get("pages", {})
        for page_id, page in pages.items():
            if page_id == "-1":
                continue
            extract = (page.get("extract") or "").strip()
            if extract:
                return {
                    "kind": "wiktionary_de",
                    "title": page.get("title") or term,
                    "url": f"https://de.wiktionary.org/wiki/{quote(page.get('title') or term)}",
                    "text": extract[:2500],
                }
        return None
    except Exception:
        return None


async def _fetch_wiktionary_en(client: httpx.AsyncClient, term: str) -> Optional[Dict]:
    """English Wiktionary definition API — best coverage for foreign lemmas."""
    try:
        r = await client.get(
            f"https://en.wiktionary.org/api/rest_v1/page/definition/{quote(term.lower())}"
        )
        if r.status_code != 200:
            return None
        data = r.json()
        lines = []
        for lang_defs in data.values():
            for entry in lang_defs:
                lang = entry.get("language", "")
                pos = entry.get("partOfSpeech", "")
                for d in entry.get("definitions", [])[:3]:
                    definition = _strip_html(d.get("definition", ""))
                    if definition:
                        lines.append(f"[{lang}, {pos}] {definition}")
        if not lines:
            return None
        return {
            "kind": "wiktionary_en",
            "title": term,
            "url": f"https://en.wiktionary.org/wiki/{quote(term.lower())}",
            "text": "\n".join(lines[:10])[:2000],
        }
    except Exception:
        return None


async def _fetch_dwds(client: httpx.AsyncClient, term: str) -> Optional[Dict]:
    """DWDS exposes existence + part of speech + link only (no definitions)."""
    try:
        r = await client.get("https://www.dwds.de/api/wb/snippet/", params={"q": term})
        if r.status_code != 200:
            return None
        entries = [e for e in (r.json() or []) if e.get("url")]
        if not entries:
            return None
        e = entries[0]
        return {
            "kind": "dwds",
            "title": e.get("lemma") or term,
            "url": e.get("url", ""),
            "text": f"DWDS-Eintrag vorhanden. Wortart: {e.get('wortart') or 'unbekannt'}.",
        }
    except Exception:
        return None


async def _fetch_brave(client: httpx.AsyncClient, term: str, context: str) -> List[Dict]:
    api_key = os.getenv("BRAVE_API_KEY", "").strip()
    if not api_key:
        return []
    try:
        q = f'"{term}" Bedeutung' if not context else f'"{term}" {context[:60]}'
        r = await client.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": q, "count": 5, "search_lang": "de"},
            headers={"X-Subscription-Token": api_key, "Accept": "application/json"},
        )
        if r.status_code != 200:
            return []
        hits = (r.json().get("web", {}) or {}).get("results", []) or []
        return [
            {
                "kind": "brave",
                "title": h.get("title", ""),
                "url": h.get("url", ""),
                "text": _strip_html(h.get("description", ""))[:400],
            }
            for h in hits[:5]
            if h.get("url")
        ]
    except Exception:
        return []


def _strip_html(s: str) -> str:
    import re
    return re.sub(r"<[^>]+>", "", s or "").strip()


# ------------------------------------------------------------- condensing ---

CONDENSE_SYSTEM = (
    "Du bist ein präzises deutsches Wörterbuch. Verdichte die gelieferten "
    "Quellen zu einem kompakten Lexikon-Eintrag in Markdown. Struktur: "
    "erste Zeile fett das Lemma mit Herkunft/Etymologie in Klammern, dann "
    "1-2 Sätze Kernbedeutung, dann falls vorhanden eine kurze Liste weiterer "
    "Bedeutungen, zuletzt eine Zeile 'Synonyme: …'. Maximal 120 Wörter. "
    "Erfinde NICHTS, was nicht in den Quellen steht. Wenn die Quellen dünn "
    "sind, schreib einen kürzeren Eintrag. Keine Überschriften, keine Links."
)


async def _condense(term: str, context: str, sources: List[Dict]) -> Optional[str]:
    source_block = "\n\n".join(
        f"--- Quelle ({s['kind']}): {s['title']}\n{s['text']}" for s in sources
    )
    user = f"Begriff: {term}"
    if context:
        user += f"\nSatzkontext: …{context}…"
    user += f"\n\nQuellen:\n{source_block}"
    try:
        resp = await resilient_chat(
            model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            messages=[
                {"role": "system", "content": CONDENSE_SYSTEM},
                {"role": "user", "content": user},
            ],
            max_tokens=400,
            temperature=0.2,
        )
        return (resp.choices[0].message.content or "").strip() or None
    except Exception as e:
        print(f"⚠️ Lookup condense failed: {e}")
        return None


def _fallback_summary(sources: List[Dict]) -> str:
    """No LLM available: stitch the raw snippets together."""
    parts = []
    for s in sources:
        if s["kind"] == "dwds":
            continue
        parts.append(f"**{s['title']}** ({s['kind']}):\n{s['text'][:500]}")
    return "\n\n".join(parts[:3]) or "Keine Informationen gefunden."


# ---------------------------------------------------------------- routes ----

@router.get("", response_model=LookupResponse)
@router.get("/", response_model=LookupResponse, include_in_schema=False)
async def lookup(
    term: str = Query(..., min_length=2, max_length=80),
    context: str = Query("", max_length=300, description="Umgebender Satz zur Disambiguierung"),
    refresh: bool = Query(False, description="Cache umgehen und neu nachschlagen"),
):
    start = datetime.now()
    term = term.strip()
    norm = _norm(term)
    if not norm:
        raise HTTPException(status_code=400, detail="Leerer Begriff")

    # 1) Cache
    if not refresh:
        with engine.connect() as conn:
            row = conn.execute(
                text("""
                    UPDATE lookup_cache
                    SET hit_count = hit_count + 1, last_accessed_at = NOW()
                    WHERE term_norm = :n
                    RETURNING term, summary_md, sources, source_kind, kb_message_id
                """),
                {"n": norm},
            ).first()
            conn.commit()
        if row:
            return LookupResponse(
                term=row.term,
                summary_md=row.summary_md,
                sources=row.sources or [],
                source_kind=row.source_kind,
                cached=True,
                kb_message_id=str(row.kb_message_id) if row.kb_message_id else None,
                response_time_ms=int((datetime.now() - start).total_seconds() * 1000),
            )

    # 2) Dictionary cascade (parallel)
    import asyncio
    async with httpx.AsyncClient(timeout=SOURCE_TIMEOUT, headers=UA, follow_redirects=True) as client:
        wiki, wikt_de, wikt_en, dwds = await asyncio.gather(
            _fetch_wikipedia_de(client, term),
            _fetch_wiktionary_de(client, term),
            _fetch_wiktionary_en(client, term),
            _fetch_dwds(client, term),
        )
        content_sources = [s for s in (wiki, wikt_de, wikt_en) if s]
        source_kind = "dictionary"

        # 3) Brave fallback — only when the free sources came up empty
        if not content_sources:
            brave_hits = await _fetch_brave(client, term, context)
            if brave_hits:
                content_sources = brave_hits
                source_kind = "web"

    all_sources = content_sources + ([dwds] if dwds else [])

    # 4) Condense
    if content_sources:
        summary = await _condense(term, context, all_sources) or _fallback_summary(all_sources)
    else:
        summary = await _condense(
            term, context,
            [{"kind": "none", "title": term, "text": "Keine externen Quellen gefunden. Antworte nur, wenn du den Begriff sicher kennst, sonst sage das ehrlich."}],
        ) or "Keine Informationen gefunden."
        source_kind = "llm_only"

    sources_meta = [{"title": s["title"], "url": s["url"], "kind": s["kind"]} for s in all_sources]

    # 5) Cache write (upsert — refresh overwrites)
    with engine.connect() as conn:
        conn.execute(
            text("""
                INSERT INTO lookup_cache (term, term_norm, summary_md, sources, source_kind, model_used)
                VALUES (:term, :norm, :summary, CAST(:sources AS jsonb), :kind, :model)
                ON CONFLICT (term_norm) DO UPDATE SET
                    summary_md = EXCLUDED.summary_md,
                    sources = EXCLUDED.sources,
                    source_kind = EXCLUDED.source_kind,
                    model_used = EXCLUDED.model_used,
                    last_accessed_at = NOW()
            """),
            {
                "term": term, "norm": norm, "summary": summary,
                "sources": json.dumps(sources_meta), "kind": source_kind,
                "model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            },
        )
        conn.commit()

    return LookupResponse(
        term=term,
        summary_md=summary,
        sources=sources_meta,
        source_kind=source_kind,
        cached=False,
        kb_message_id=None,
        response_time_ms=int((datetime.now() - start).total_seconds() * 1000),
    )


@router.get("/terms")
async def cached_terms(limit: int = Query(1000, ge=1, le=5000)):
    """All cached terms — the editor uses this for instant hover-on-highlight."""
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT term_norm FROM lookup_cache ORDER BY last_accessed_at DESC LIMIT :l"),
            {"l": limit},
        ).fetchall()
    return {"terms": [r.term_norm for r in rows]}


class MarkSavedRequest(BaseModel):
    term: str
    message_id: str


@router.post("/mark-saved")
async def mark_saved(req: MarkSavedRequest):
    """Remember which KB note a lookup was saved to (idempotent)."""
    with engine.connect() as conn:
        conn.execute(
            text("UPDATE lookup_cache SET kb_message_id = CAST(:mid AS uuid) WHERE term_norm = :n"),
            {"mid": req.message_id, "n": _norm(req.term)},
        )
        conn.commit()
    return {"ok": True}
