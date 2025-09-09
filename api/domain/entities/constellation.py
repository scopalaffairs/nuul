"""
Constellation Domain Entities for Scopal Net Navigator

Family/system constellation graph entities representing people, events, 
and their interconnected relationships and fields.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any, Union
from uuid import UUID, uuid4
from enum import Enum


class ArchetypeEnum(str, Enum):
    """Canonical archetypes in family constellation work"""
    BRUCHSTELLE = "Bruchstelle"          # Breaking point/fault line
    WAECHTER = "Wächterin"              # Guardian/keeper
    KATALYSATOR = "Katalysator"          # Catalyst
    STILLER_LEHRER = "Stiller Lehrer"    # Silent teacher
    WIDERSTAENDLER = "Widerständler"     # Resister
    BRUECKE = "Brücke"                  # Bridge
    SPIEGEL = "Spiegel"                 # Mirror
    HUETER = "Hüter"                    # Keeper/guardian


class FieldEnum(str, Enum):
    """Canonical fields/energetic patterns"""
    SCHULD = "Schuld"                   # Guilt
    SCHAM = "Scham"                     # Shame
    RUECKZUG = "Rückzug"                # Withdrawal
    SPIEGELUNG = "Spiegelung"           # Mirroring
    TABU = "Tabu"                       # Taboo
    VERLUST = "Verlust"                 # Loss
    INITIATION = "Initiation"           # Initiation
    LOYALITAET = "Loyalität"            # Loyalty
    AUSSCHLUSS = "Ausschluss"           # Exclusion
    VERSTRICKUNG = "Verstrickung"       # Entanglement


class EmotionEnum(str, Enum):
    """Canonical emotional patterns"""
    TRAUER = "Trauer"                   # Grief
    WUT = "Wut"                         # Anger
    ANGST = "Angst"                     # Fear
    AMBIVALENZ = "Ambivalenz"           # Ambivalence
    ZAERTLICHKEIT = "Zärtlichkeit"      # Tenderness
    SCHULD_EMOTION = "Schuldgefühl"     # Guilt feeling
    LEERE = "Leere"                     # Emptiness
    SEHNSUCHT = "Sehnsucht"             # Longing


class RelationTypeEnum(str, Enum):
    """Canonical relationship types"""
    PARENT = "parent"
    CHILD = "child"
    PARTNER = "partner"
    SIBLING = "sibling"
    MENTOR = "mentor"
    ALLY = "ally"
    CUTOFF = "cutoff"
    RIVAL = "rival"
    ADOPTED = "adopted"


@dataclass
class ConstellationRelation:
    """Individual relationship between two people"""
    to: str                             # person_id target
    type: RelationTypeEnum              # relationship type
    intensity: float = 0.0              # intensity 0.0-1.0
    is_reciprocal: bool = True          # whether relation goes both ways
    notes: Optional[str] = None         # additional context

    def __post_init__(self):
        if not 0.0 <= self.intensity <= 1.0:
            raise ValueError("Intensity must be between 0.0 and 1.0")


@dataclass
class ConstellationPerson:
    """Core person entity in constellation graph"""
    id: str                             # unique identifier
    name: str                           # person name
    role: str                           # family/system role
    archetypes: List[ArchetypeEnum] = field(default_factory=list)
    relations: List[ConstellationRelation] = field(default_factory=list)
    fields: List[FieldEnum] = field(default_factory=list)
    quotes: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)

    def __post_init__(self):
        """Enforce business invariants"""
        if not self.name or not self.name.strip():
            raise ValueError("Person name cannot be empty")
        
        if len(self.name) > 100:
            raise ValueError("Person name too long")
        
        # Ensure unique relations (no duplicate to+type combinations)
        seen = set()
        for rel in self.relations:
            key = (rel.to, rel.type)
            if key in seen:
                raise ValueError(f"Duplicate relation to {rel.to} with type {rel.type}")
            seen.add(key)

    def add_relation(self, to: str, relation_type: RelationTypeEnum, intensity: float = 0.5) -> None:
        """Add relationship with validation"""
        # Check for existing relation
        existing = next(
            (r for r in self.relations if r.to == to and r.type == relation_type), 
            None
        )
        if existing:
            # Update existing intensity
            existing.intensity = intensity
        else:
            # Add new relation
            relation = ConstellationRelation(to=to, type=relation_type, intensity=intensity)
            self.relations.append(relation)
        
        self.updated_at = datetime.utcnow()

    def remove_relation(self, to: str, relation_type: RelationTypeEnum) -> bool:
        """Remove specific relationship"""
        initial_count = len(self.relations)
        self.relations = [
            r for r in self.relations 
            if not (r.to == to and r.type == relation_type)
        ]
        
        if len(self.relations) < initial_count:
            self.updated_at = datetime.utcnow()
            return True
        return False

    def get_relations_by_type(self, relation_type: RelationTypeEnum) -> List[ConstellationRelation]:
        """Get all relations of specific type"""
        return [r for r in self.relations if r.type == relation_type]

    def get_high_intensity_relations(self, min_intensity: float = 0.7) -> List[ConstellationRelation]:
        """Get relations above intensity threshold"""
        return [r for r in self.relations if r.intensity >= min_intensity]

    def has_archetype(self, archetype: ArchetypeEnum) -> bool:
        """Check if person has specific archetype"""
        return archetype in self.archetypes

    def has_field(self, field: FieldEnum) -> bool:
        """Check if person carries specific field"""
        return field in self.fields

    def add_archetype(self, archetype: ArchetypeEnum) -> None:
        """Add archetype if not already present"""
        if archetype not in self.archetypes:
            self.archetypes.append(archetype)
            self.updated_at = datetime.utcnow()

    def add_field(self, field: FieldEnum) -> None:
        """Add field if not already present"""
        if field not in self.fields:
            self.fields.append(field)
            self.updated_at = datetime.utcnow()

    def add_quote(self, quote: str) -> None:
        """Add meaningful quote with deduplication"""
        if quote and quote.strip() and quote not in self.quotes:
            self.quotes.append(quote.strip())
            self.updated_at = datetime.utcnow()

    def get_relation_count(self) -> int:
        """Get total number of relationships"""
        return len(self.relations)

    def get_degree_centrality(self, total_people: int) -> float:
        """Calculate degree centrality (0.0-1.0)"""
        if total_people <= 1:
            return 0.0
        return len(self.relations) / (total_people - 1)


@dataclass  
class ConstellationEvent:
    """Event entity representing significant occurrences"""
    id: str                             # unique identifier
    type: str                           # event type/category
    participants: List[str] = field(default_factory=list)  # person_ids
    emotion: List[EmotionEnum] = field(default_factory=list)
    impact: float = 0.0                 # impact score 0.0-1.0
    tags: List[str] = field(default_factory=list)
    archetypes: List[ArchetypeEnum] = field(default_factory=list)  # triggered archetypes
    fields: List[FieldEnum] = field(default_factory=list)  # affected fields
    time: Optional[str] = None          # YYYY|YYYY-MM|YYYY-MM-DD format
    description: Optional[str] = None   # event description
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)

    def __post_init__(self):
        """Enforce business invariants"""
        if not self.type or not self.type.strip():
            raise ValueError("Event type cannot be empty")
        
        if not 0.0 <= self.impact <= 1.0:
            raise ValueError("Impact must be between 0.0 and 1.0")
        
        # Validate time format if provided
        if self.time and not self._validate_time_format(self.time):
            raise ValueError("Time must be in YYYY, YYYY-MM, or YYYY-MM-DD format")

    def _validate_time_format(self, time_str: str) -> bool:
        """Validate time format"""
        import re
        patterns = [
            r'^\d{4}$',                 # YYYY
            r'^\d{4}-\d{2}$',          # YYYY-MM  
            r'^\d{4}-\d{2}-\d{2}$'     # YYYY-MM-DD
        ]
        return any(re.match(pattern, time_str) for pattern in patterns)

    def add_participant(self, person_id: str) -> None:
        """Add participant if not already included"""
        if person_id not in self.participants:
            self.participants.append(person_id)
            self.updated_at = datetime.utcnow()

    def remove_participant(self, person_id: str) -> bool:
        """Remove participant from event"""
        if person_id in self.participants:
            self.participants.remove(person_id)
            self.updated_at = datetime.utcnow()
            return True
        return False

    def has_participant(self, person_id: str) -> bool:
        """Check if person participated in event"""
        return person_id in self.participants

    def has_emotion(self, emotion: EmotionEnum) -> bool:
        """Check if event carries specific emotion"""
        return emotion in self.emotion

    def has_field(self, field: FieldEnum) -> bool:
        """Check if event affects specific field"""
        return field in self.fields

    def add_emotion(self, emotion: EmotionEnum) -> None:
        """Add emotion if not already present"""
        if emotion not in self.emotion:
            self.emotion.append(emotion)
            self.updated_at = datetime.utcnow()

    def add_field(self, field: FieldEnum) -> None:
        """Add affected field if not already present"""
        if field not in self.fields:
            self.fields.append(field)
            self.updated_at = datetime.utcnow()

    def is_high_impact(self) -> bool:
        """Check if event has high impact (>= 0.7)"""
        return self.impact >= 0.7

    def get_participant_count(self) -> int:
        """Get number of participants"""
        return len(self.participants)


@dataclass
class ConstellationGraph:
    """Complete constellation graph containing people and events"""
    people: Dict[str, ConstellationPerson] = field(default_factory=dict)
    events: Dict[str, ConstellationEvent] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)

    def add_person(self, person: ConstellationPerson) -> None:
        """Add person to graph"""
        if person.id in self.people:
            raise ValueError(f"Person {person.id} already exists in graph")
        
        self.people[person.id] = person
        self.updated_at = datetime.utcnow()

    def add_event(self, event: ConstellationEvent) -> None:
        """Add event to graph"""
        if event.id in self.events:
            raise ValueError(f"Event {event.id} already exists in graph")
        
        # Validate all participants exist
        for participant_id in event.participants:
            if participant_id not in self.people:
                raise ValueError(f"Participant {participant_id} not found in graph")
        
        self.events[event.id] = event
        self.updated_at = datetime.utcnow()

    def get_person(self, person_id: str) -> Optional[ConstellationPerson]:
        """Get person by ID"""
        return self.people.get(person_id)

    def get_event(self, event_id: str) -> Optional[ConstellationEvent]:
        """Get event by ID"""
        return self.events.get(event_id)

    def find_people_with_archetype(self, archetype: ArchetypeEnum) -> List[ConstellationPerson]:
        """Find all people with specific archetype"""
        return [p for p in self.people.values() if p.has_archetype(archetype)]

    def find_people_with_field(self, field: FieldEnum) -> List[ConstellationPerson]:
        """Find all people carrying specific field"""
        return [p for p in self.people.values() if p.has_field(field)]

    def find_events_with_high_impact(self, min_impact: float = 0.7) -> List[ConstellationEvent]:
        """Find events with high impact"""
        return [e for e in self.events.values() if e.impact >= min_impact]

    def find_events_with_emotion(self, emotion: EmotionEnum) -> List[ConstellationEvent]:
        """Find events carrying specific emotion"""
        return [e for e in self.events.values() if e.has_emotion(emotion)]

    def get_person_events(self, person_id: str) -> List[ConstellationEvent]:
        """Get all events involving specific person"""
        return [e for e in self.events.values() if e.has_participant(person_id)]

    def get_neighbors(self, person_id: str, min_intensity: float = 0.0) -> List[ConstellationPerson]:
        """Get all people connected to person above intensity threshold"""
        person = self.get_person(person_id)
        if not person:
            return []
        
        neighbor_ids = [
            r.to for r in person.relations 
            if r.intensity >= min_intensity
        ]
        
        return [self.people[pid] for pid in neighbor_ids if pid in self.people]

    def calculate_person_degree_centrality(self, person_id: str) -> float:
        """Calculate degree centrality for person"""
        person = self.get_person(person_id)
        if not person:
            return 0.0
        return person.get_degree_centrality(len(self.people))

    def get_statistics(self) -> Dict[str, Any]:
        """Get graph statistics"""
        return {
            "people_count": len(self.people),
            "events_count": len(self.events),
            "total_relations": sum(len(p.relations) for p in self.people.values()),
            "high_impact_events": len(self.find_events_with_high_impact()),
            "most_connected_person": self._get_most_connected_person(),
            "common_archetypes": self._get_common_archetypes(),
            "common_fields": self._get_common_fields(),
        }

    def _get_most_connected_person(self) -> Optional[str]:
        """Find person with most connections"""
        if not self.people:
            return None
        return max(self.people.values(), key=lambda p: p.get_relation_count()).id

    def _get_common_archetypes(self) -> List[tuple]:
        """Get most common archetypes with counts"""
        from collections import Counter
        all_archetypes = []
        for person in self.people.values():
            all_archetypes.extend(person.archetypes)
        return Counter(all_archetypes).most_common(5)

    def _get_common_fields(self) -> List[tuple]:
        """Get most common fields with counts"""
        from collections import Counter
        all_fields = []
        for person in self.people.values():
            all_fields.extend(person.fields)
        for event in self.events.values():
            all_fields.extend(event.fields)
        return Counter(all_fields).most_common(5)

    def to_dict(self) -> Dict[str, Any]:
        """Convert graph to dictionary format for Scopal Net Navigator"""
        return {
            "people": [
                {
                    "id": person.id,
                    "name": person.name,
                    "role": person.role,
                    "archetypes": [str(a) for a in person.archetypes],
                    "relations": [
                        {
                            "to": rel.to,
                            "type": str(rel.type),
                            "intensity": rel.intensity
                        }
                        for rel in person.relations
                    ],
                    "fields": [str(f) for f in person.fields],
                    "quotes": person.quotes,
                    "tags": person.tags
                }
                for person in self.people.values()
            ],
            "events": [
                {
                    "id": event.id,
                    "type": event.type,
                    "participants": event.participants,
                    "emotion": [str(e) for e in event.emotion],
                    "impact": event.impact,
                    "tags": event.tags,
                    "archetypes": [str(a) for a in event.archetypes],
                    "fields": [str(f) for f in event.fields],
                    "time": event.time
                }
                for event in self.events.values()
            ]
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ConstellationGraph':
        """Create graph from dictionary data"""
        graph = cls()
        
        # Load people
        for person_data in data.get("people", []):
            person = ConstellationPerson(
                id=person_data["id"],
                name=person_data["name"],
                role=person_data["role"],
                archetypes=[ArchetypeEnum(a) for a in person_data.get("archetypes", [])],
                relations=[
                    ConstellationRelation(
                        to=rel["to"],
                        type=RelationTypeEnum(rel["type"]),
                        intensity=rel["intensity"]
                    )
                    for rel in person_data.get("relations", [])
                ],
                fields=[FieldEnum(f) for f in person_data.get("fields", [])],
                quotes=person_data.get("quotes", []),
                tags=person_data.get("tags", [])
            )
            graph.add_person(person)
        
        # Load events  
        for event_data in data.get("events", []):
            event = ConstellationEvent(
                id=event_data["id"],
                type=event_data["type"],
                participants=event_data.get("participants", []),
                emotion=[EmotionEnum(e) for e in event_data.get("emotion", [])],
                impact=event_data.get("impact", 0.0),
                tags=event_data.get("tags", []),
                archetypes=[ArchetypeEnum(a) for a in event_data.get("archetypes", [])],
                fields=[FieldEnum(f) for f in event_data.get("fields", [])],
                time=event_data.get("time")
            )
            graph.add_event(event)
        
        return graph