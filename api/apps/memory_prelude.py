"""
Chat Memory Layer - Personalization Kernel (North Star T7)

Before sending user message, fetch top memories:
- Persona (3): Who am I?
- Preferences (3): What do I like/dislike?
- Active projects (3): What am I working on?
- Lexicon (≤10): My terminology/jargon

Compose fixed system prelude (<1k tokens). Toggle on/off.
"""

from typing import Dict, List, Optional
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


class MemoryPrelude:
    """Compose personalized system prelude from memory"""

    def __init__(self, db: Session, session_id: str):
        self.db = db
        self.session_id = session_id

    async def compose(self, enabled: bool = True) -> str:
        """
        Compose system prelude from memories.

        Args:
            enabled: Toggle memory prelude on/off

        Returns:
            System prelude text (<1k tokens)
        """
        if not enabled:
            return ""

        # Fetch memories
        persona = await self._get_persona_memories(limit=3)
        preferences = await self._get_preference_memories(limit=3)
        projects = await self._get_active_projects(limit=3)
        lexicon = await self._get_lexicon(limit=10)

        # Compose prelude
        sections = []

        if persona:
            sections.append("## Your Persona\n" + "\n".join(f"- {p}" for p in persona))

        if preferences:
            sections.append("## Your Preferences\n" + "\n".join(f"- {p}" for p in preferences))

        if projects:
            sections.append("## Active Projects\n" + "\n".join(f"- {p}" for p in projects))

        if lexicon:
            sections.append("## Your Lexicon\n" + "\n".join(f"- **{k}**: {v}" for k, v in lexicon))

        if not sections:
            return ""

        prelude = "# Personalization Context\n\n" + "\n\n".join(sections)

        # Truncate to 1k tokens (~4k chars)
        if len(prelude) > 4000:
            prelude = prelude[:3997] + "..."

        return prelude

    async def _get_persona_memories(self, limit: int = 3) -> List[str]:
        """Fetch persona memories (who am I?)"""
        try:
            result = self.db.execute(
                text("""
                    SELECT content, importance
                    FROM memory_persona
                    WHERE session_id = :session_id OR session_id IS NULL
                    ORDER BY importance DESC, created_at DESC
                    LIMIT :limit
                """),
                {"session_id": self.session_id, "limit": limit}
            )
            return [row.content for row in result]
        except:
            return []

    async def _get_preference_memories(self, limit: int = 3) -> List[str]:
        """Fetch preferences (likes/dislikes)"""
        try:
            result = self.db.execute(
                text("""
                    SELECT content, preference_type
                    FROM memory_preferences
                    WHERE session_id = :session_id OR session_id IS NULL
                    ORDER BY created_at DESC
                    LIMIT :limit
                """),
                {"session_id": self.session_id, "limit": limit}
            )
            return [f"{row.preference_type}: {row.content}" for row in result]
        except:
            return []

    async def _get_active_projects(self, limit: int = 3) -> List[str]:
        """Fetch active projects"""
        try:
            result = self.db.execute(
                text("""
                    SELECT project_name, status, description
                    FROM memory_projects
                    WHERE (session_id = :session_id OR session_id IS NULL)
                      AND status IN ('active', 'in_progress')
                    ORDER BY last_updated DESC
                    LIMIT :limit
                """),
                {"session_id": self.session_id, "limit": limit}
            )
            return [
                f"**{row.project_name}** ({row.status}): {row.description[:100]}"
                for row in result
            ]
        except:
            return []

    async def _get_lexicon(self, limit: int = 10) -> List[tuple]:
        """Fetch user's terminology/jargon"""
        try:
            result = self.db.execute(
                text("""
                    SELECT term, definition
                    FROM memory_lexicon
                    WHERE session_id = :session_id OR session_id IS NULL
                    ORDER BY usage_count DESC, created_at DESC
                    LIMIT :limit
                """),
                {"session_id": self.session_id, "limit": limit}
            )
            return [(row.term, row.definition) for row in result]
        except:
            return []


# CRUD operations for memory management

async def add_persona_memory(
    db: Session,
    session_id: str,
    content: str,
    importance: int = 5
) -> Dict:
    """Add persona memory"""
    try:
        db.execute(
            text("""
                INSERT INTO memory_persona (session_id, content, importance, created_at)
                VALUES (:session_id, :content, :importance, NOW())
            """),
            {"session_id": session_id, "content": content, "importance": importance}
        )
        db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        return {"error": str(e)}


async def add_preference_memory(
    db: Session,
    session_id: str,
    content: str,
    preference_type: str = "like"
) -> Dict:
    """Add preference memory"""
    try:
        db.execute(
            text("""
                INSERT INTO memory_preferences (session_id, content, preference_type, created_at)
                VALUES (:session_id, :content, :preference_type, NOW())
            """),
            {"session_id": session_id, "content": content, "preference_type": preference_type}
        )
        db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        return {"error": str(e)}


async def add_project_memory(
    db: Session,
    session_id: str,
    project_name: str,
    description: str,
    status: str = "active"
) -> Dict:
    """Add/update project memory"""
    try:
        db.execute(
            text("""
                INSERT INTO memory_projects (session_id, project_name, description, status, last_updated)
                VALUES (:session_id, :project_name, :description, :status, NOW())
                ON CONFLICT (session_id, project_name)
                DO UPDATE SET
                    description = EXCLUDED.description,
                    status = EXCLUDED.status,
                    last_updated = NOW()
            """),
            {
                "session_id": session_id,
                "project_name": project_name,
                "description": description,
                "status": status
            }
        )
        db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        return {"error": str(e)}


async def add_lexicon_term(
    db: Session,
    session_id: str,
    term: str,
    definition: str
) -> Dict:
    """Add/update lexicon term"""
    try:
        db.execute(
            text("""
                INSERT INTO memory_lexicon (session_id, term, definition, usage_count, created_at)
                VALUES (:session_id, :term, :definition, 1, NOW())
                ON CONFLICT (session_id, term)
                DO UPDATE SET
                    definition = EXCLUDED.definition,
                    usage_count = memory_lexicon.usage_count + 1
            """),
            {"session_id": session_id, "term": term, "definition": definition}
        )
        db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        return {"error": str(e)}
