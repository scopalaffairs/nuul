"""
Memory Management API Routes

Manages personal AI memory including:
- Persona traits (communication style, personality)
- Preferences (response length, code style, etc.)
- Active projects
- Personal lexicon (terminology, abbreviations)
"""

from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from models import get_db, engine

router = APIRouter(prefix="/api/memory", tags=["Memory Management"])


# ============================================================================
# Pydantic Models
# ============================================================================

class PersonaTrait(BaseModel):
    """User persona trait"""
    id: Optional[int] = None
    session_id: str
    content: str = Field(..., description="Persona trait or communication preference")
    importance: int = Field(5, ge=1, le=10, description="Importance level (1-10)")
    created_at: Optional[datetime] = None


class Preference(BaseModel):
    """User preference"""
    id: Optional[int] = None
    session_id: str
    content: str = Field(..., description="Preference description")
    preference_type: str = Field("like", description="Type: like, dislike, prefer")
    created_at: Optional[datetime] = None


class Project(BaseModel):
    """Active project"""
    session_id: str
    project_name: str = Field(..., max_length=255)
    description: Optional[str] = None
    status: str = Field("active", description="Status: active, paused, completed")
    last_updated: Optional[datetime] = None


class LexiconEntry(BaseModel):
    """Personal terminology"""
    session_id: str
    term: str = Field(..., max_length=255, description="Term or abbreviation")
    definition: str = Field(..., description="Definition or meaning")
    usage_count: int = Field(1, ge=1)
    created_at: Optional[datetime] = None


# ============================================================================
# Persona Endpoints
# ============================================================================

@router.get("/persona/{session_id}", response_model=List[PersonaTrait])
async def get_persona_traits(
    session_id: str,
    db: Session = Depends(get_db)
):
    """
    Get all persona traits for a session.

    Returns user's communication style, personality traits, etc.
    """
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT id, session_id, content, importance, created_at
                FROM memory_persona
                WHERE session_id = :session_id
                ORDER BY importance DESC, created_at DESC
            """),
            {"session_id": session_id}
        )

        traits = []
        for row in result:
            traits.append(PersonaTrait(
                id=row.id,
                session_id=row.session_id,
                content=row.content,
                importance=row.importance,
                created_at=row.created_at
            ))

        return traits


@router.post("/persona", response_model=PersonaTrait)
async def add_persona_trait(
    trait: PersonaTrait,
    db: Session = Depends(get_db)
):
    """
    Add a new persona trait.

    Example traits:
    - "Prefers informal communication (Du, not Sie)"
    - "Direct communicator, values conciseness"
    - "Technical background in software engineering"
    """
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                INSERT INTO memory_persona (session_id, content, importance, created_at)
                VALUES (:session_id, :content, :importance, NOW())
                RETURNING id, session_id, content, importance, created_at
            """),
            {
                "session_id": trait.session_id,
                "content": trait.content,
                "importance": trait.importance
            }
        )
        conn.commit()

        row = result.fetchone()
        return PersonaTrait(
            id=row.id,
            session_id=row.session_id,
            content=row.content,
            importance=row.importance,
            created_at=row.created_at
        )


@router.delete("/persona/{trait_id}")
async def delete_persona_trait(
    trait_id: int,
    db: Session = Depends(get_db)
):
    """Delete a persona trait"""
    with engine.connect() as conn:
        result = conn.execute(
            text("DELETE FROM memory_persona WHERE id = :id RETURNING id"),
            {"id": trait_id}
        )
        conn.commit()

        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Trait not found")

        return {"deleted": trait_id, "status": "success"}


# ============================================================================
# Preferences Endpoints
# ============================================================================

@router.get("/preferences/{session_id}", response_model=List[Preference])
async def get_preferences(
    session_id: str,
    preference_type: Optional[str] = Query(None, description="Filter by type: like, dislike, prefer"),
    db: Session = Depends(get_db)
):
    """
    Get user preferences.

    Example preferences:
    - "Detailed explanations with examples" (type: prefer)
    - "Verbose code with comments" (type: like)
    - "No over-engineering" (type: dislike)
    """
    query = """
        SELECT id, session_id, content, preference_type, created_at
        FROM memory_preferences
        WHERE session_id = :session_id
    """
    params = {"session_id": session_id}

    if preference_type:
        query += " AND preference_type = :preference_type"
        params["preference_type"] = preference_type

    query += " ORDER BY created_at DESC"

    with engine.connect() as conn:
        result = conn.execute(text(query), params)

        preferences = []
        for row in result:
            preferences.append(Preference(
                id=row.id,
                session_id=row.session_id,
                content=row.content,
                preference_type=row.preference_type,
                created_at=row.created_at
            ))

        return preferences


@router.post("/preferences", response_model=Preference)
async def add_preference(
    preference: Preference,
    db: Session = Depends(get_db)
):
    """Add a new preference"""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                INSERT INTO memory_preferences (session_id, content, preference_type, created_at)
                VALUES (:session_id, :content, :preference_type, NOW())
                RETURNING id, session_id, content, preference_type, created_at
            """),
            {
                "session_id": preference.session_id,
                "content": preference.content,
                "preference_type": preference.preference_type
            }
        )
        conn.commit()

        row = result.fetchone()
        return Preference(
            id=row.id,
            session_id=row.session_id,
            content=row.content,
            preference_type=row.preference_type,
            created_at=row.created_at
        )


@router.delete("/preferences/{preference_id}")
async def delete_preference(
    preference_id: int,
    db: Session = Depends(get_db)
):
    """Delete a preference"""
    with engine.connect() as conn:
        result = conn.execute(
            text("DELETE FROM memory_preferences WHERE id = :id RETURNING id"),
            {"id": preference_id}
        )
        conn.commit()

        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Preference not found")

        return {"deleted": preference_id, "status": "success"}


# ============================================================================
# Projects Endpoints
# ============================================================================

@router.get("/projects/{session_id}", response_model=List[Project])
async def get_projects(
    session_id: str,
    status: Optional[str] = Query(None, description="Filter by status: active, paused, completed"),
    db: Session = Depends(get_db)
):
    """
    Get active projects for a session.

    Example projects:
    - "Agentic Knowledge System refactor"
    - "TiddlyWiki-like non-linear workflow"
    """
    query = """
        SELECT session_id, project_name, description, status, last_updated
        FROM memory_projects
        WHERE session_id = :session_id
    """
    params = {"session_id": session_id}

    if status:
        query += " AND status = :status"
        params["status"] = status

    query += " ORDER BY last_updated DESC"

    with engine.connect() as conn:
        result = conn.execute(text(query), params)

        projects = []
        for row in result:
            projects.append(Project(
                session_id=row.session_id,
                project_name=row.project_name,
                description=row.description,
                status=row.status,
                last_updated=row.last_updated
            ))

        return projects


@router.post("/projects", response_model=Project)
async def add_project(
    project: Project,
    db: Session = Depends(get_db)
):
    """Add a new project"""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                INSERT INTO memory_projects (session_id, project_name, description, status, last_updated)
                VALUES (:session_id, :project_name, :description, :status, NOW())
                RETURNING session_id, project_name, description, status, last_updated
            """),
            {
                "session_id": project.session_id,
                "project_name": project.project_name,
                "description": project.description,
                "status": project.status
            }
        )
        conn.commit()

        row = result.fetchone()
        return Project(
            session_id=row.session_id,
            project_name=row.project_name,
            description=row.description,
            status=row.status,
            last_updated=row.last_updated
        )


@router.put("/projects/{session_id}/{project_name}")
async def update_project(
    session_id: str,
    project_name: str,
    project: Project,
    db: Session = Depends(get_db)
):
    """Update an existing project"""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                UPDATE memory_projects
                SET description = :description,
                    status = :status,
                    last_updated = NOW()
                WHERE session_id = :session_id AND project_name = :project_name
                RETURNING session_id, project_name, description, status, last_updated
            """),
            {
                "session_id": session_id,
                "project_name": project_name,
                "description": project.description,
                "status": project.status
            }
        )
        conn.commit()

        row = result.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found")

        return Project(
            session_id=row.session_id,
            project_name=row.project_name,
            description=row.description,
            status=row.status,
            last_updated=row.last_updated
        )


@router.delete("/projects/{session_id}/{project_name}")
async def delete_project(
    session_id: str,
    project_name: str,
    db: Session = Depends(get_db)
):
    """Delete a project"""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                DELETE FROM memory_projects
                WHERE session_id = :session_id AND project_name = :project_name
                RETURNING project_name
            """),
            {"session_id": session_id, "project_name": project_name}
        )
        conn.commit()

        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Project not found")

        return {"deleted": project_name, "status": "success"}


# ============================================================================
# Lexicon Endpoints
# ============================================================================

@router.get("/lexicon/{session_id}", response_model=List[LexiconEntry])
async def get_lexicon(
    session_id: str,
    db: Session = Depends(get_db)
):
    """
    Get personal lexicon (terminology and abbreviations).

    Example entries:
    - Term: "CA", Definition: "Clean Architecture"
    - Term: "vibe coding", Definition: "Collaborative coding with AI"
    """
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT session_id, term, definition, usage_count, created_at
                FROM memory_lexicon
                WHERE session_id = :session_id
                ORDER BY usage_count DESC, created_at DESC
            """),
            {"session_id": session_id}
        )

        entries = []
        for row in result:
            entries.append(LexiconEntry(
                session_id=row.session_id,
                term=row.term,
                definition=row.definition,
                usage_count=row.usage_count,
                created_at=row.created_at
            ))

        return entries


@router.post("/lexicon", response_model=LexiconEntry)
async def add_lexicon_entry(
    entry: LexiconEntry,
    db: Session = Depends(get_db)
):
    """Add a new term to the lexicon"""
    with engine.connect() as conn:
        # Check if term already exists
        check = conn.execute(
            text("""
                SELECT term FROM memory_lexicon
                WHERE session_id = :session_id AND term = :term
            """),
            {"session_id": entry.session_id, "term": entry.term}
        )

        if check.fetchone():
            raise HTTPException(status_code=409, detail="Term already exists")

        result = conn.execute(
            text("""
                INSERT INTO memory_lexicon (session_id, term, definition, usage_count, created_at)
                VALUES (:session_id, :term, :definition, :usage_count, NOW())
                RETURNING session_id, term, definition, usage_count, created_at
            """),
            {
                "session_id": entry.session_id,
                "term": entry.term,
                "definition": entry.definition,
                "usage_count": entry.usage_count
            }
        )
        conn.commit()

        row = result.fetchone()
        return LexiconEntry(
            session_id=row.session_id,
            term=row.term,
            definition=row.definition,
            usage_count=row.usage_count,
            created_at=row.created_at
        )


@router.put("/lexicon/{session_id}/{term}")
async def update_lexicon_entry(
    session_id: str,
    term: str,
    entry: LexiconEntry,
    db: Session = Depends(get_db)
):
    """Update a lexicon entry"""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                UPDATE memory_lexicon
                SET definition = :definition,
                    usage_count = :usage_count
                WHERE session_id = :session_id AND term = :term
                RETURNING session_id, term, definition, usage_count, created_at
            """),
            {
                "session_id": session_id,
                "term": term,
                "definition": entry.definition,
                "usage_count": entry.usage_count
            }
        )
        conn.commit()

        row = result.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Term not found")

        return LexiconEntry(
            session_id=row.session_id,
            term=row.term,
            definition=row.definition,
            usage_count=row.usage_count,
            created_at=row.created_at
        )


@router.delete("/lexicon/{session_id}/{term}")
async def delete_lexicon_entry(
    session_id: str,
    term: str,
    db: Session = Depends(get_db)
):
    """Delete a lexicon entry"""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                DELETE FROM memory_lexicon
                WHERE session_id = :session_id AND term = :term
                RETURNING term
            """),
            {"session_id": session_id, "term": term}
        )
        conn.commit()

        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Term not found")

        return {"deleted": term, "status": "success"}


# ============================================================================
# Memory Summary Endpoint
# ============================================================================

@router.get("/summary/{session_id}")
async def get_memory_summary(
    session_id: str,
    db: Session = Depends(get_db)
):
    """
    Get a complete memory summary for a session.

    Returns counts and highlights from all memory categories.
    """
    with engine.connect() as conn:
        # Count persona traits
        persona_count = conn.execute(
            text("SELECT COUNT(*) FROM memory_persona WHERE session_id = :session_id"),
            {"session_id": session_id}
        ).scalar()

        # Count preferences
        preferences_count = conn.execute(
            text("SELECT COUNT(*) FROM memory_preferences WHERE session_id = :session_id"),
            {"session_id": session_id}
        ).scalar()

        # Count projects
        projects_count = conn.execute(
            text("SELECT COUNT(*) FROM memory_projects WHERE session_id = :session_id"),
            {"session_id": session_id}
        ).scalar()

        # Count lexicon entries
        lexicon_count = conn.execute(
            text("SELECT COUNT(*) FROM memory_lexicon WHERE session_id = :session_id"),
            {"session_id": session_id}
        ).scalar()

        # Get top persona traits
        top_traits = conn.execute(
            text("""
                SELECT content FROM memory_persona
                WHERE session_id = :session_id
                ORDER BY importance DESC
                LIMIT 3
            """),
            {"session_id": session_id}
        )

        return {
            "session_id": session_id,
            "counts": {
                "persona_traits": persona_count,
                "preferences": preferences_count,
                "active_projects": projects_count,
                "lexicon_entries": lexicon_count
            },
            "top_persona_traits": [row[0] for row in top_traits],
            "memory_populated": (persona_count + preferences_count + projects_count + lexicon_count) > 0
        }
