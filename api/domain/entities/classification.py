"""
Classification Domain Entity
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional
from uuid import UUID


@dataclass
class Classification:
    """
    AI classification results for a message.
    
    Represents the intent, confidence, and extracted tags from AI analysis.
    """
    id: UUID
    message_id: UUID
    intent: str
    confidence: Optional[int]
    summary: Optional[str]
    created_at: datetime
    tags: List[str] = field(default_factory=list)

    def __post_init__(self):
        """Enforce business invariants after initialization."""
        if not self.intent or not self.intent.strip():
            raise ValueError("Classification must have a valid intent")
        
        if self.confidence is not None:
            if not (0 <= self.confidence <= 100):
                raise ValueError("Confidence must be between 0 and 100")

    @property
    def is_high_confidence(self) -> bool:
        """Check if classification has high confidence (>80%)."""
        return self.confidence is not None and self.confidence > 80

    @property
    def is_low_confidence(self) -> bool:
        """Check if classification has low confidence (<50%)."""
        return self.confidence is not None and self.confidence < 50

    @property
    def confidence_level(self) -> str:
        """Get human-readable confidence level."""
        if self.confidence is None:
            return "unknown"
        elif self.confidence >= 80:
            return "high"
        elif self.confidence >= 50:
            return "medium"
        else:
            return "low"

    def add_tag(self, tag: str) -> None:
        """
        Add a tag to the classification.
        
        Business rules: Tags must be unique and non-empty.
        """
        if not tag or not tag.strip():
            raise ValueError("Tag cannot be empty")
        
        normalized_tag = tag.strip().lower()
        
        # Prevent duplicate tags (case-insensitive)
        existing_tags_lower = [t.lower() for t in self.tags]
        if normalized_tag not in existing_tags_lower:
            self.tags.append(tag.strip())

    def remove_tag(self, tag: str) -> bool:
        """
        Remove a tag from the classification.
        
        Returns True if tag was found and removed, False otherwise.
        """
        if not tag or not tag.strip():
            return False
        
        # Case-insensitive removal
        tag_lower = tag.strip().lower()
        for i, existing_tag in enumerate(self.tags):
            if existing_tag.lower() == tag_lower:
                self.tags.pop(i)
                return True
        
        return False

    def has_tag(self, tag: str) -> bool:
        """Check if classification has a specific tag (case-insensitive)."""
        if not tag or not tag.strip():
            return False
        
        tag_lower = tag.strip().lower()
        return any(t.lower() == tag_lower for t in self.tags)

    def get_tags(self) -> List[str]:
        """Get a copy of all tags."""
        return self.tags.copy()

    def get_tag_count(self) -> int:
        """Get the number of tags."""
        return len(self.tags)

    def clear_tags(self) -> None:
        """Remove all tags from the classification."""
        self.tags.clear()

    def update_confidence(self, new_confidence: int) -> None:
        """Update confidence score with validation."""
        if not (0 <= new_confidence <= 100):
            raise ValueError("Confidence must be between 0 and 100")
        
        self.confidence = new_confidence

    def update_summary(self, new_summary: str) -> None:
        """Update summary with validation."""
        if new_summary and len(new_summary) > 1000:
            raise ValueError("Summary cannot exceed 1000 characters")
        
        self.summary = new_summary.strip() if new_summary else None

    def is_project_related(self) -> bool:
        """Check if this classification suggests project-related content."""
        project_keywords = ["project", "projekt", "build", "bauen", "develop", "entwickeln", "idea", "idee"]
        
        # Check intent
        intent_lower = self.intent.lower()
        if any(keyword in intent_lower for keyword in project_keywords):
            return True
        
        # Check tags
        return any(self.has_tag(keyword) for keyword in project_keywords)

    def is_technical_content(self) -> bool:
        """Check if this classification suggests technical content."""
        technical_keywords = [
            "programming", "programmierung", "software", "code", "development", 
            "ai", "machine learning", "database", "api", "algorithm"
        ]
        
        # Check intent
        intent_lower = self.intent.lower()
        if any(keyword in intent_lower for keyword in technical_keywords):
            return True
        
        # Check tags
        return any(self.has_tag(keyword) for keyword in technical_keywords)