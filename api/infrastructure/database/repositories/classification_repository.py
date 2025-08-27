"""
SQLAlchemy Classification Repository Implementation
"""

import logging
from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy import text, and_

from domain.entities.classification import Classification
from domain.repositories.classification_repository import ClassificationRepository
from infrastructure.database.session import DatabaseSessionManager
from models import Classification as ClassificationModel, ClassificationTag as ClassificationTagModel


logger = logging.getLogger(__name__)


class SQLClassificationRepository(ClassificationRepository):
    """
    SQLAlchemy implementation of the classification repository.
    """
    
    def __init__(self, session_factory: sessionmaker):
        self._session_manager = DatabaseSessionManager(session_factory)
    
    async def get_by_id(self, classification_id: UUID) -> Optional[Classification]:
        """Retrieve a classification by its unique identifier."""
        try:
            with self._session_manager.session_scope() as session:
                db_classification = session.query(ClassificationModel).filter(
                    ClassificationModel.id == classification_id
                ).first()
                
                if not db_classification:
                    return None
                
                return await self._to_domain_entity(db_classification, session)
                
        except Exception as e:
            logger.error(f"Failed to get classification by ID {classification_id}: {e}")
            raise
    
    async def get_by_message_id(self, message_id: UUID) -> Optional[Classification]:
        """Retrieve classification for a specific message."""
        try:
            with self._session_manager.session_scope() as session:
                db_classification = session.query(ClassificationModel).filter(
                    ClassificationModel.message_id == message_id
                ).first()
                
                if not db_classification:
                    return None
                
                return await self._to_domain_entity(db_classification, session)
                
        except Exception as e:
            logger.error(f"Failed to get classification by message_id {message_id}: {e}")
            raise
    
    async def create(self, classification: Classification) -> Classification:
        """Persist a new classification."""
        try:
            with self._session_manager.session_scope() as session:
                # Create classification record
                db_classification = ClassificationModel(
                    id=classification.id,
                    message_id=classification.message_id,
                    intent=classification.intent,
                    confidence=classification.confidence,
                    summary=classification.summary,
                    created_at=classification.created_at
                )
                
                session.add(db_classification)
                session.flush()  # Get the ID
                
                # Create tag records
                for tag in classification.get_tags():
                    db_tag = ClassificationTagModel(
                        classification_id=db_classification.id,
                        tag=tag
                    )
                    session.add(db_tag)
                
                session.flush()
                
                return await self._to_domain_entity(db_classification, session)
                
        except Exception as e:
            logger.error(f"Failed to create classification: {e}")
            raise
    
    async def update(self, classification: Classification) -> Classification:
        """Update an existing classification."""
        try:
            with self._session_manager.session_scope() as session:
                db_classification = session.query(ClassificationModel).filter(
                    ClassificationModel.id == classification.id
                ).first()
                
                if not db_classification:
                    from core.exceptions import ClassificationNotFoundError
                    raise ClassificationNotFoundError(str(classification.id))
                
                # Update classification fields
                db_classification.intent = classification.intent
                db_classification.confidence = classification.confidence
                db_classification.summary = classification.summary
                
                # Update tags - delete old ones and create new ones
                session.query(ClassificationTagModel).filter(
                    ClassificationTagModel.classification_id == classification.id
                ).delete()
                
                for tag in classification.get_tags():
                    db_tag = ClassificationTagModel(
                        classification_id=classification.id,
                        tag=tag
                    )
                    session.add(db_tag)
                
                session.flush()
                
                return await self._to_domain_entity(db_classification, session)
                
        except Exception as e:
            logger.error(f"Failed to update classification {classification.id}: {e}")
            raise
    
    async def delete(self, classification_id: UUID) -> bool:
        """Delete a classification by ID."""
        try:
            with self._session_manager.session_scope() as session:
                # Delete tags first (foreign key constraint)
                session.query(ClassificationTagModel).filter(
                    ClassificationTagModel.classification_id == classification_id
                ).delete()
                
                # Delete classification
                result = session.query(ClassificationModel).filter(
                    ClassificationModel.id == classification_id
                ).delete()
                
                return result > 0
                
        except Exception as e:
            logger.error(f"Failed to delete classification {classification_id}: {e}")
            raise
    
    async def get_classifications_by_session_id(
        self, 
        session_id: str,
        limit: Optional[int] = None
    ) -> List[Classification]:
        """Get all classifications for messages in a session."""
        try:
            with self._session_manager.session_scope() as session:
                query = session.execute(
                    text("""
                        SELECT c.*
                        FROM classifications c
                        JOIN messages m ON c.message_id = m.id
                        JOIN conversations conv ON m.conversation_id = conv.id
                        WHERE conv.session_id = :session_id
                        ORDER BY c.created_at DESC
                        """ + (f" LIMIT {limit}" if limit else "")),
                    {"session_id": session_id}
                ).fetchall()
                
                classifications = []
                for row in query:
                    # Convert to classification model
                    db_classification = ClassificationModel(
                        id=row.id,
                        message_id=row.message_id,
                        intent=row.intent,
                        confidence=row.confidence,
                        summary=row.summary,
                        created_at=row.created_at
                    )
                    
                    classification = await self._to_domain_entity(db_classification, session)
                    classifications.append(classification)
                
                return classifications
                
        except Exception as e:
            logger.error(f"Failed to get classifications for session {session_id}: {e}")
            raise
    
    async def get_classifications_by_intent(
        self, 
        intent: str,
        limit: int = 50
    ) -> List[Classification]:
        """Get classifications with a specific intent."""
        try:
            with self._session_manager.session_scope() as session:
                db_classifications = session.query(ClassificationModel).filter(
                    ClassificationModel.intent == intent
                ).order_by(ClassificationModel.created_at.desc()).limit(limit).all()
                
                classifications = []
                for db_classification in db_classifications:
                    classification = await self._to_domain_entity(db_classification, session)
                    classifications.append(classification)
                
                return classifications
                
        except Exception as e:
            logger.error(f"Failed to get classifications with intent {intent}: {e}")
            raise
    
    async def get_high_confidence_classifications(
        self, 
        min_confidence: int = 80,
        limit: int = 100
    ) -> List[Classification]:
        """Get classifications with high confidence scores."""
        try:
            with self._session_manager.session_scope() as session:
                db_classifications = session.query(ClassificationModel).filter(
                    ClassificationModel.confidence >= min_confidence
                ).order_by(ClassificationModel.confidence.desc()).limit(limit).all()
                
                classifications = []
                for db_classification in db_classifications:
                    classification = await self._to_domain_entity(db_classification, session)
                    classifications.append(classification)
                
                return classifications
                
        except Exception as e:
            logger.error(f"Failed to get high confidence classifications: {e}")
            raise
    
    async def get_low_confidence_classifications(
        self, 
        max_confidence: int = 50,
        limit: int = 100
    ) -> List[Classification]:
        """Get classifications with low confidence scores for review."""
        try:
            with self._session_manager.session_scope() as session:
                db_classifications = session.query(ClassificationModel).filter(
                    ClassificationModel.confidence <= max_confidence
                ).order_by(ClassificationModel.confidence.asc()).limit(limit).all()
                
                classifications = []
                for db_classification in db_classifications:
                    classification = await self._to_domain_entity(db_classification, session)
                    classifications.append(classification)
                
                return classifications
                
        except Exception as e:
            logger.error(f"Failed to get low confidence classifications: {e}")
            raise
    
    async def get_all_tags(self) -> List[str]:
        """Get all unique tags across all classifications."""
        try:
            with self._session_manager.session_scope() as session:
                result = session.query(ClassificationTagModel.tag).distinct().all()
                return [row.tag for row in result]
                
        except Exception as e:
            logger.error(f"Failed to get all tags: {e}")
            raise
    
    async def get_tag_frequency(self) -> dict[str, int]:
        """Get frequency count for all tags."""
        try:
            with self._session_manager.session_scope() as session:
                result = session.execute(
                    text("""
                        SELECT tag, COUNT(*) as count
                        FROM classification_tags
                        GROUP BY tag
                        ORDER BY count DESC
                    """)
                ).fetchall()
                
                return {row.tag: row.count for row in result}
                
        except Exception as e:
            logger.error(f"Failed to get tag frequency: {e}")
            raise
    
    async def get_classifications_with_tag(
        self, 
        tag: str,
        limit: int = 50
    ) -> List[Classification]:
        """Get classifications that include a specific tag."""
        try:
            with self._session_manager.session_scope() as session:
                query = session.execute(
                    text("""
                        SELECT c.*
                        FROM classifications c
                        JOIN classification_tags ct ON c.id = ct.classification_id
                        WHERE ct.tag = :tag
                        ORDER BY c.created_at DESC
                        LIMIT :limit
                    """),
                    {"tag": tag, "limit": limit}
                ).fetchall()
                
                classifications = []
                for row in query:
                    db_classification = ClassificationModel(
                        id=row.id,
                        message_id=row.message_id,
                        intent=row.intent,
                        confidence=row.confidence,
                        summary=row.summary,
                        created_at=row.created_at
                    )
                    
                    classification = await self._to_domain_entity(db_classification, session)
                    classifications.append(classification)
                
                return classifications
                
        except Exception as e:
            logger.error(f"Failed to get classifications with tag {tag}: {e}")
            raise
    
    async def bulk_create(self, classifications: List[Classification]) -> List[Classification]:
        """Create multiple classifications in a single operation."""
        try:
            with self._session_manager.session_scope() as session:
                created_classifications = []
                
                for classification in classifications:
                    # Create classification record
                    db_classification = ClassificationModel(
                        id=classification.id,
                        message_id=classification.message_id,
                        intent=classification.intent,
                        confidence=classification.confidence,
                        summary=classification.summary,
                        created_at=classification.created_at
                    )
                    session.add(db_classification)
                
                session.flush()  # Get IDs
                
                # Create all tag records
                for classification in classifications:
                    for tag in classification.get_tags():
                        db_tag = ClassificationTagModel(
                            classification_id=classification.id,
                            tag=tag
                        )
                        session.add(db_tag)
                
                session.flush()
                
                # Convert back to domain entities
                for classification in classifications:
                    db_classification = session.query(ClassificationModel).filter(
                        ClassificationModel.id == classification.id
                    ).first()
                    
                    domain_classification = await self._to_domain_entity(db_classification, session)
                    created_classifications.append(domain_classification)
                
                return created_classifications
                
        except Exception as e:
            logger.error(f"Failed to bulk create classifications: {e}")
            raise
    
    async def get_classification_stats(self) -> dict:
        """Get overall classification statistics."""
        try:
            with self._session_manager.session_scope() as session:
                # Total count
                total_count = session.query(ClassificationModel).count()
                
                # Confidence distribution
                confidence_stats = session.execute(
                    text("""
                        SELECT 
                            COUNT(*) FILTER (WHERE confidence >= 80) as high_confidence,
                            COUNT(*) FILTER (WHERE confidence >= 50 AND confidence < 80) as medium_confidence,
                            COUNT(*) FILTER (WHERE confidence < 50) as low_confidence,
                            AVG(confidence) as avg_confidence
                        FROM classifications
                        WHERE confidence IS NOT NULL
                    """)
                ).fetchone()
                
                # Top intents
                top_intents = session.execute(
                    text("""
                        SELECT intent, COUNT(*) as count
                        FROM classifications
                        GROUP BY intent
                        ORDER BY count DESC
                        LIMIT 10
                    """)
                ).fetchall()
                
                # Total unique tags
                tag_count = session.query(ClassificationTagModel.tag).distinct().count()
                
                return {
                    "total_classifications": total_count,
                    "confidence_distribution": {
                        "high": confidence_stats.high_confidence or 0,
                        "medium": confidence_stats.medium_confidence or 0,
                        "low": confidence_stats.low_confidence or 0,
                        "average": float(confidence_stats.avg_confidence or 0)
                    },
                    "top_intents": [
                        {"intent": row.intent, "count": row.count} 
                        for row in top_intents
                    ],
                    "unique_tags": tag_count,
                    "generated_at": datetime.utcnow().isoformat()
                }
                
        except Exception as e:
            logger.error(f"Failed to get classification stats: {e}")
            raise
    
    async def search_classifications(
        self, 
        query: str,
        search_summary: bool = True,
        search_tags: bool = True,
        limit: int = 20
    ) -> List[Classification]:
        """Search classifications by content."""
        try:
            with self._session_manager.session_scope() as session:
                conditions = []
                
                if search_summary:
                    conditions.append(ClassificationModel.summary.ilike(f"%{query}%"))
                
                if search_tags:
                    # Join with tags table for tag search
                    tag_condition = session.query(ClassificationModel).join(
                        ClassificationTagModel
                    ).filter(ClassificationTagModel.tag.ilike(f"%{query}%"))
                    conditions.append(ClassificationModel.id.in_(tag_condition.subquery()))
                
                if not conditions:
                    return []
                
                from sqlalchemy import or_
                db_classifications = session.query(ClassificationModel).filter(
                    or_(*conditions)
                ).order_by(ClassificationModel.created_at.desc()).limit(limit).all()
                
                classifications = []
                for db_classification in db_classifications:
                    classification = await self._to_domain_entity(db_classification, session)
                    classifications.append(classification)
                
                return classifications
                
        except Exception as e:
            logger.error(f"Failed to search classifications with query '{query}': {e}")
            raise
    
    async def _to_domain_entity(self, db_classification: ClassificationModel, session: Session) -> Classification:
        """Convert SQLAlchemy model to domain entity."""
        # Get tags for this classification
        db_tags = session.query(ClassificationTagModel).filter(
            ClassificationTagModel.classification_id == db_classification.id
        ).all()
        
        tags = [tag.tag for tag in db_tags]
        
        # Create domain entity
        classification = Classification(
            id=db_classification.id,
            message_id=db_classification.message_id,
            intent=db_classification.intent,
            confidence=db_classification.confidence,
            summary=db_classification.summary,
            created_at=db_classification.created_at,
            tags=tags
        )
        
        return classification