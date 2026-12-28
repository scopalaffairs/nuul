from datetime import datetime

from apps.browser_sources import attach_browser_sources
from apps.hybrid_search import hybrid_search
from apps.interpretations import (
    Invalid,
    changed_revisions,
    interpretation_views,
    parse_as_of,
    revisions_at,
)
from apps.note_search import excerpt, query_vector
from apps.note_visibility import INCLUDE_STEPS_DESCRIPTION
from apps.recall import MIN_SIMILARITY
from fastapi import APIRouter, HTTPException, Query
from models import engine, get_db
from schemas import SearchResponse, SearchResult
from sqlalchemy import text

router = APIRouter(prefix="/api/analytics")


def _search_media_ocr(query: str, limit: int = 10, filters: dict = None) -> list:
    """Search media files by OCR text. Returns SearchResult-compatible dicts."""
    from models import Media as MediaModel

    filter_clauses = ["med.ocr_text IS NOT NULL", "med.ocr_text ILIKE :q"]
    params = {"q": f"%{query}%", "lim": limit}

    if filters:
        if filters.get("date_from"):
            filter_clauses.append("med.created_at >= :f_date_from")
            params["f_date_from"] = filters["date_from"]
        if filters.get("date_to"):
            filter_clauses.append("med.created_at <= :f_date_to")
            params["f_date_to"] = filters["date_to"]

    where = " AND ".join(filter_clauses)
    sql = text(f"""
        SELECT med.sha256, med.filename, med.mime, med.ocr_text, med.created_at
        FROM media med
        WHERE {where}
        ORDER BY med.created_at DESC
        LIMIT :lim
    """)

    results = []
    with engine.connect() as conn:
        rows = conn.execute(sql, params).fetchall()
        for i, row in enumerate(rows):
            preview = (row.ocr_text or "")[:400]
            results.append(
                SearchResult(
                    rank=i + 1,
                    score=0.7,
                    type="media",
                    content=f"[{row.mime or 'media'}] {row.filename or row.sha256[:12]}: {preview}",
                    tags=["ocr", row.mime.split("/")[0] if row.mime else "media"],
                    clusters=[],
                    session_id=None,
                    conversation_id=None,
                    message_id=row.sha256,
                    created_at=row.created_at.isoformat() if row.created_at else None,
                )
            )
    return results


def _attach_versions(results: list, as_of) -> tuple:
    """shortcut: as_of matches on today's text, upgrade to a revision index when old wording must be findable
    """
    ids = [r.message_id for r in results if r.type != "media" and r.message_id]
    if not ids:
        return results, []
    db = next(get_db())
    try:
        rows = {str(row.id): row for row in db.execute(text("""
            SELECT m.id, m.role, m.current_revision_id,
                   ARRAY_AGG(c.revision_id::text) FILTER (WHERE c.revision_id IS NOT NULL) AS tag_revisions
            FROM messages m
            LEFT JOIN classifications c ON c.message_id = m.id
            WHERE m.id = ANY(CAST(:ids AS uuid[]))
            GROUP BY m.id, m.role, m.current_revision_id
        """), {"ids": ids})}
        past = revisions_at(db, ids, as_of) if as_of is not None else None
        changed = {str(r) for r in changed_revisions(
            db, [t for row in rows.values() for t in (row.tag_revisions or [])], as_of
        )}
        cited = db.execute(text(
            "SELECT DISTINCT interpretation_id FROM interpretation_evidence "
            "WHERE message_id = ANY(CAST(:ids AS uuid[]))"
        ), {"ids": ids}).scalars().all()
        interpretations = interpretation_views(db, cited, as_of)
    finally:
        db.close()
    kept = []
    for result in results:
        row = rows.get(result.message_id) if result.type != "media" else None
        if row:
            result.revision_id = str(row.current_revision_id)
            result.role = row.role
            result.tags_need_review = any(str(t) in changed for t in (row.tag_revisions or []))
            if past is not None:
                version = past.get(result.message_id)
                if version is None:
                    continue
                role_prefix = "🤖 " if row.role == "assistant" else "👤 "
                result.revision_id = version["id"]
                result.content = f"{role_prefix}{version['content'][:500]}"
                result.excerpt = None  # quotes today's text
        kept.append(result)
    return kept, interpretations


# HYBRID SEARCH ENABLED (North Star Spec)
# Combines lexical (ts_rank_cd) + semantic (pgvector cosine) with RRF merge
# Embedding generation uses OpenAI text-embedding-3-small model


def create_pgvector_semantic_search_query():
    """
    Pure pgvector-based semantic search query for future use
    Requires 'embedding' column of type vector(1536) in messages table
    """
    return text(
        """
        SELECT m.id,
               m.content,
               m.role,
               m.created_at,
               c.intent,
               c.summary,
               ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') AS tags,
               (m.embedding <=> :query_embedding) AS distance
        FROM messages m
        LEFT JOIN classifications c ON c.message_id = m.id
        LEFT JOIN classification_tags ct ON ct.classification_id = c.id
        WHERE m.role = 'user'
          AND m.content IS NOT NULL
          AND LENGTH(m.content) > 10
          AND m.embedding IS NOT NULL
        GROUP BY m.id, m.content, m.role, m.created_at, c.intent, c.summary, m.embedding
        ORDER BY distance ASC
        LIMIT :limit;
    """
    )


@router.get("/search", response_model=SearchResponse)
def semantic_search(
    query: str = Query(..., description="Search query"),
    limit: int = Query(200, ge=1, le=500, description="Maximum number of results"),
    search_type: str = Query(
        "hybrid", regex="^(hybrid|quick|lexical)$", description="hybrid: words and meaning; quick, lexical: words only"
    ),
    semantic: bool = Query(True, description="Include results by meaning. False skips the embedding call (the palette shows words first)."),
    min_sim: float = Query(MIN_SIMILARITY, ge=0.0, le=1.0, description="Minimum semantic similarity threshold"),
    date_from: str = Query(None, description="Filter: ISO date string (e.g. 2024-01-01)"),
    date_to: str = Query(None, description="Filter: ISO date string (e.g. 2024-12-31)"),
    tags: str = Query(None, description="Filter: comma-separated tag names"),
    role: str = Query(None, regex="^(user|assistant)$", description="Filter: message role"),
    session_id: str = Query(None, description="Filter: specific session ID"),
    as_of: str = Query(None, description="ISO timestamp: show each hit and interpretation as the KB held it then"),
    include_steps: bool = Query(False, description=INCLUDE_STEPS_DESCRIPTION),
):
    """
    Ranked notes for a query. Which notes match is decided in apps/note_search.py and
    apps/hybrid_search.py, shared with the Timeline and Gespräche.
    """
    try:
        as_of_time = parse_as_of(as_of)
    except Invalid as err:
        raise HTTPException(status_code=400, detail=str(err))
    try:
        results = []

        # Build filters dict from optional query params
        active_filters = {}
        if date_from:
            active_filters["date_from"] = date_from
        if date_to:
            # Include the full end day
            active_filters["date_to"] = date_to + "T23:59:59" if "T" not in date_to else date_to
        if tags:
            active_filters["tags"] = [t.strip() for t in tags.split(",") if t.strip()]
        if role:
            active_filters["role"] = role
        if session_id:
            active_filters["session_id"] = session_id
        if include_steps:
            active_filters["include_steps"] = True
        filters = active_filters if active_filters else None

        query_embedding = query_vector(query) if semantic and search_type == "hybrid" else None

        # Run hybrid search with RRF
        db_session = next(get_db())
        try:
            rrf_results = hybrid_search(
                db=db_session,
                query=query,
                query_embedding=query_embedding,
                limit=limit,
                min_sim=min_sim,
                filters=filters,
            )

            # (The ids below already passed the note-visibility filter inside
            # hybrid_search, so this detail lookup by id needs none.)
            #
            # Batch-fetch ALL message details in a single query. Previously
            # this opened a fresh DB connection + ran a query per result
            # (N+1), which scaled linearly with `limit` (~2-3s @ 100 hits).
            # One ANY(uuid[]) query does the same work in ~90ms.
            rrf_ids = [str(rrf_result['id']) for rrf_result in rrf_results]
            rows_by_id = {}
            if rrf_ids:
                with engine.connect() as conn:
                    detail_query = text("""
                        SELECT m.id, m.content, m.role, m.created_at, m.conversation_id,
                               c.intent, c.summary, conv.session_id,
                               ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') as tags
                        FROM messages m
                        LEFT JOIN classifications c ON c.message_id = m.id
                        LEFT JOIN classification_tags ct ON ct.classification_id = c.id
                        LEFT JOIN conversations conv ON conv.id = m.conversation_id
                        WHERE m.id = ANY(CAST(:message_ids AS uuid[]))
                        GROUP BY m.id, m.content, m.role, m.created_at, m.conversation_id, c.intent, c.summary, conv.session_id
                    """)
                    for row in conn.execute(detail_query, {"message_ids": rrf_ids}):
                        rows_by_id[str(row.id)] = row

            # Build SearchResults in RRF rank order (dict lookup preserves order)
            for i, rrf_result in enumerate(rrf_results):
                row = rows_by_id.get(str(rrf_result['id']))
                if not row:
                    continue

                # Clean tags
                clean_tags = []
                if row.tags:
                    clean_tags = [
                        tag for tag in row.tags
                        if tag and tag.strip() and tag != "error"
                    ]

                # Role prefix for clarity
                role_prefix = "🤖 " if row.role == "assistant" else "👤 "
                display_content = f"{role_prefix}{row.content[:500]}"

                results.append(
                    SearchResult(
                        rank=i + 1,
                        score=rrf_result['rrf_score'],
                        type="hybrid_rrf",
                        content=display_content,
                        excerpt=excerpt(row.content, query),
                        tags=clean_tags[:5],
                        clusters=[],
                        session_id=getattr(row, "session_id", None),
                        conversation_id=str(row.conversation_id) if row.conversation_id else None,
                        message_id=str(row.id),
                        created_at=row.created_at.isoformat() if row.created_at else None
                    )
                )

        finally:
            db_session.close()

        results, interpretations = _attach_versions(results, as_of_time)

        # Append media OCR search results
        try:
            media_results = _search_media_ocr(query, limit=10, filters=filters)
            if media_results:
                results.extend(media_results)
                print(f"  📸 Media OCR: {len(media_results)} hits added")
        except Exception as media_err:
            print(f"  ⚠️  Media OCR search failed (non-critical): {media_err}")

        with engine.connect() as conn:
            attach_browser_sources(results, conn)

        print(f"🎯 Search '{query}': {len(results)} results")

        return SearchResponse(
            query=query,
            results=results,
            result_count=len(results),
            search_type="hybrid_rrf_search",
            timestamp=datetime.utcnow(),
            interpretations=interpretations,
            as_of=as_of_time.isoformat() if as_of_time else None,
        )

    except Exception as e:
        print(f"❌ Search system error: {e}")
        import traceback

        traceback.print_exc()

        # Always return something, never crash
        return SearchResponse(
            query=query,
            results=[
                SearchResult(
                    rank=1,
                    score=0.0,
                    type="error",
                    content=f"Search encountered an error: {str(e)[:200]}",
                    tags=["system_error"],
                    clusters=[],
                )
            ],
            result_count=1,
            search_type="error_handler",
            timestamp=datetime.utcnow(),
        )
