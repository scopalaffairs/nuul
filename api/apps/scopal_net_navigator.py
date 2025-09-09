"""
Scopal Net Navigator - Analytic-Poetic Family Constellation Graph Navigator

A sophisticated system for querying, filtering, and narrating family/system
constellation graphs with precision and felt sense. Implements the complete
Scopal Net Navigator specification with DSL parsing and structured responses.
"""

import re
import logging
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from enum import Enum

from ..domain.entities.constellation import (
    ConstellationGraph, ConstellationPerson, ConstellationEvent,
    ArchetypeEnum, FieldEnum, EmotionEnum, RelationTypeEnum
)

logger = logging.getLogger(__name__)


class QueryOperator(str, Enum):
    """Query operators for predicates"""
    EQUALS = "="
    GREATER = ">"
    GREATER_EQUAL = ">="
    LESS = "<"
    LESS_EQUAL = "<="
    IN = "in"
    CONTAINS = "contains"
    INCLUDES_ANY = "includesAny"


class SortOrder(str, Enum):
    """Sort order options"""
    ASC = "asc"
    DESC = "desc"


class SortBy(str, Enum):
    """Sort by options"""
    IMPACT = "impact"
    INTENSITY = "intensity"
    DEGREE = "degree"
    TIME = "time"
    NAME = "name"


@dataclass
class QueryPredicate:
    """Individual query predicate"""
    key: str
    op: QueryOperator
    val: Any

    def matches(self, obj: Any) -> bool:
        """Check if object matches this predicate"""
        try:
            if hasattr(obj, self.key):
                attr_value = getattr(obj, self.key)
            elif isinstance(obj, dict):
                attr_value = obj.get(self.key)
            else:
                return False

            return self._apply_operator(attr_value)
        except Exception as e:
            logger.warning(f"Predicate matching error: {e}")
            return False

    def _apply_operator(self, attr_value: Any) -> bool:
        """Apply the operator comparison"""
        if self.op == QueryOperator.EQUALS:
            return attr_value == self.val
        elif self.op == QueryOperator.GREATER:
            return float(attr_value) > float(self.val)
        elif self.op == QueryOperator.GREATER_EQUAL:
            return float(attr_value) >= float(self.val)
        elif self.op == QueryOperator.LESS:
            return float(attr_value) < float(self.val)
        elif self.op == QueryOperator.LESS_EQUAL:
            return float(attr_value) <= float(self.val)
        elif self.op == QueryOperator.IN:
            return attr_value in self.val
        elif self.op == QueryOperator.CONTAINS:
            if isinstance(attr_value, list):
                return self.val in attr_value
            elif isinstance(attr_value, str):
                return self.val in attr_value
            return False
        elif self.op == QueryOperator.INCLUDES_ANY:
            if isinstance(attr_value, list) and isinstance(self.val, list):
                return any(item in attr_value for item in self.val)
            return False
        return False


@dataclass
class QueryFilter:
    """Complete query filter with multiple predicates"""
    kind: str  # "people", "events", "relations"
    predicates: List[QueryPredicate]

    def matches(self, obj: Any) -> Tuple[bool, float, List[str]]:
        """
        Check if object matches filter
        Returns: (matches, match_score, why_list)
        """
        if not self.predicates:
            return True, 1.0, []

        matched_predicates = []
        why_reasons = []

        for pred in self.predicates:
            if pred.matches(obj):
                matched_predicates.append(pred)
                why_reasons.append(f"{pred.key}:{pred.op.value}:{pred.val}")

        match_score = len(matched_predicates) / len(self.predicates)
        matches = match_score > 0  # At least one predicate must match

        return matches, match_score, why_reasons


@dataclass
class ScopalResponse:
    """Canonical Scopal Net Navigator response format"""
    result: Dict[str, List[Dict]]
    view: Dict[str, Any]
    traces: List[str]
    notes: str

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization"""
        return {
            "result": self.result,
            "view": self.view,
            "traces": self.traces,
            "notes": self.notes
        }


class DSLParser:
    """Mini-DSL parser for Scopal Net Navigator queries"""

    def __init__(self):
        self.trace_steps = []

    def parse_natural_language(self, query: str) -> List[str]:
        """
        Parse natural language query into DSL steps
        Returns list of DSL command strings
        """
        self.trace_steps = []
        query = query.lower().strip()

        # German -> English mappings
        german_mappings = {
            'zeig': 'show',
            'alle': 'all',
            'personen': 'people',
            'mit': 'with',
            'und': 'and',
            'archety': 'archetype',
            'feld': 'field',
            'beziehung': 'relation',
            'intensität': 'intensity',
            'ereignis': 'event',
            'emotion': 'emotion',
            'auslös': 'trigger',
            'initiation': 'initiation'
        }

        # Apply mappings
        for german, english in german_mappings.items():
            query = query.replace(german, english)

        # Parse different query patterns
        dsl_commands = []

        # Pattern 1: Archetype + Field combination
        archetype_field_pattern = r'archetype.*?(\w+).*?field.*?(\w+)|field.*?(\w+).*?archetype.*?(\w+)'
        match = re.search(archetype_field_pattern, query)
        if match:
            archetype = match.group(1) or match.group(4)
            field = match.group(2) or match.group(3)
            
            archetype_norm = self._normalize_archetype(archetype)
            field_norm = self._normalize_field(field)
            
            dsl_cmd = f'people where archetypes contains "{archetype_norm}" and fields include ["{field_norm}"]'
            dsl_commands.append(dsl_cmd)
            self.trace_steps.append(dsl_cmd)

        # Pattern 2: Name + intensity threshold  
        name_intensity_pattern = r'(\w+).*?intensity.*?>.*?(\d+\.?\d*)'
        match = re.search(name_intensity_pattern, query)
        if match:
            name = match.group(1).title()
            intensity = float(match.group(2))
            
            dsl_cmd = f'people where name="{name}"; neighbors depth 1 relmin={intensity}'
            dsl_commands.append(dsl_cmd)
            self.trace_steps.append(dsl_cmd)

        # Pattern 3: Event triggers (initiation, emotion)
        if 'initiation' in query and ('trigger' in query or 'auslös' in query):
            dsl_cmd = 'events where (tags contains "Initiation" or fields include ["Initiation"]) and impact > 0.5; traverse events→people; rank by impact desc'
            dsl_commands.append(dsl_cmd)
            self.trace_steps.append(dsl_cmd)

        # Pattern 4: High impact events
        if 'high' in query and 'impact' in query:
            dsl_cmd = 'events where impact > 0.7; rank by impact desc'
            dsl_commands.append(dsl_cmd)
            self.trace_steps.append(dsl_cmd)

        # Default fallback
        if not dsl_commands:
            # Assume looking for people with any mentioned attributes
            dsl_cmd = 'people; project [id,name,archetypes,fields]; rank by degree desc'
            dsl_commands.append(dsl_cmd)
            self.trace_steps.append(f'assumed intent: {dsl_cmd}')

        return dsl_commands

    def _normalize_archetype(self, archetype: str) -> str:
        """Normalize archetype names"""
        mapping = {
            'bruchstelle': 'Bruchstelle',
            'katalysator': 'Katalysator',
            'wächterin': 'Wächterin',
            'spiegel': 'Spiegel',
            'brücke': 'Brücke'
        }
        return mapping.get(archetype.lower(), archetype.title())

    def _normalize_field(self, field: str) -> str:
        """Normalize field names"""
        mapping = {
            'spiegelung': 'Spiegelung',
            'verlust': 'Verlust',
            'schuld': 'Schuld',
            'scham': 'Scham',
            'tabu': 'Tabu',
            'initiation': 'Initiation'
        }
        return mapping.get(field.lower(), field.title())


class ScopalNetNavigator:
    """
    Core Scopal Net Navigator - Analytic-Poetic Family Constellation Graph Navigator
    
    Implements the complete specification with query parsing, filtering,
    and structured response generation.
    """

    def __init__(self, graph: Optional[ConstellationGraph] = None):
        self.graph = graph or ConstellationGraph()
        self.dsl_parser = DSLParser()
        
    async def query(self, natural_language_query: str) -> ScopalResponse:
        """
        Main query interface - accepts natural language and returns structured response
        """
        try:
            # Parse natural language to DSL
            dsl_commands = self.dsl_parser.parse_natural_language(natural_language_query)
            
            # Execute DSL commands
            result_people = []
            result_events = []
            
            for dsl_cmd in dsl_commands:
                people, events = await self._execute_dsl_command(dsl_cmd)
                result_people.extend(people)
                result_events.extend(events)

            # Remove duplicates
            result_people = self._deduplicate_results(result_people)
            result_events = self._deduplicate_results(result_events)

            # Generate view hints
            view_hints = self._generate_view_hints(natural_language_query, result_people, result_events)
            
            # Generate human-readable notes
            notes = self._generate_notes(result_people, result_events, natural_language_query)

            return ScopalResponse(
                result={
                    "people": result_people,
                    "events": result_events
                },
                view=view_hints,
                traces=self.dsl_parser.trace_steps,
                notes=notes
            )

        except Exception as e:
            logger.error(f"Query execution error: {e}")
            return self._error_response(str(e))

    async def _execute_dsl_command(self, dsl_cmd: str) -> Tuple[List[Dict], List[Dict]]:
        """Execute individual DSL command"""
        
        # Parse the DSL command
        if 'people where' in dsl_cmd:
            return await self._filter_people(dsl_cmd)
        elif 'events where' in dsl_cmd:
            return await self._filter_events(dsl_cmd)
        elif 'neighbors' in dsl_cmd:
            return await self._get_neighbors(dsl_cmd)
        else:
            # Default: return all people
            people_dict = [self._person_to_result_dict(p) for p in self.graph.people.values()]
            return people_dict, []

    async def _filter_people(self, dsl_cmd: str) -> Tuple[List[Dict], List[Dict]]:
        """Filter people based on DSL command"""
        
        # Extract filter conditions
        filter_obj = self._parse_people_filter(dsl_cmd)
        
        matching_people = []
        for person in self.graph.people.values():
            matches, match_score, why_list = filter_obj.matches(person)
            if matches:
                person_dict = self._person_to_result_dict(person)
                person_dict["matchScore"] = match_score
                person_dict["why"] = why_list
                matching_people.append(person_dict)

        # Sort if specified
        if 'rank by' in dsl_cmd:
            matching_people = self._sort_results(matching_people, dsl_cmd)

        return matching_people, []

    async def _filter_events(self, dsl_cmd: str) -> Tuple[List[Dict], List[Dict]]:
        """Filter events based on DSL command"""
        
        filter_obj = self._parse_events_filter(dsl_cmd)
        
        matching_events = []
        for event in self.graph.events.values():
            matches, match_score, why_list = filter_obj.matches(event)
            if matches:
                event_dict = self._event_to_result_dict(event)
                event_dict["matchScore"] = match_score
                event_dict["why"] = why_list
                matching_events.append(event_dict)

        # Sort if specified
        if 'rank by' in dsl_cmd:
            matching_events = self._sort_results(matching_events, dsl_cmd)

        # If traverse events→people specified
        if 'traverse events→people' in dsl_cmd:
            people_from_events = []
            for event_dict in matching_events:
                event = self.graph.get_event(event_dict["id"])
                if event:
                    for participant_id in event.participants:
                        person = self.graph.get_person(participant_id)
                        if person:
                            people_from_events.append(self._person_to_result_dict(person))
            
            return self._deduplicate_results(people_from_events), matching_events

        return [], matching_events

    async def _get_neighbors(self, dsl_cmd: str) -> Tuple[List[Dict], List[Dict]]:
        """Get neighbors of specified person"""
        
        # Extract person name and intensity threshold
        name_match = re.search(r'name="(\w+)"', dsl_cmd)
        intensity_match = re.search(r'relmin=([\d.]+)', dsl_cmd)
        
        if not name_match:
            return [], []
            
        name = name_match.group(1)
        min_intensity = float(intensity_match.group(1)) if intensity_match else 0.0

        # Find person
        target_person = None
        for person in self.graph.people.values():
            if person.name.lower() == name.lower():
                target_person = person
                break

        if not target_person:
            return [], []

        # Get neighbors
        neighbors = self.graph.get_neighbors(target_person.id, min_intensity)
        neighbor_dicts = [self._person_to_result_dict(p) for p in neighbors]

        # Include the target person with their relations
        target_dict = self._person_to_result_dict(target_person)
        target_dict["relations"] = [
            {
                "to": rel.to,
                "type": str(rel.type),
                "intensity": rel.intensity
            }
            for rel in target_person.relations
            if rel.intensity >= min_intensity
        ]

        return [target_dict] + neighbor_dicts, []

    def _parse_people_filter(self, dsl_cmd: str) -> QueryFilter:
        """Parse people filter from DSL command"""
        predicates = []
        
        # Extract archetype conditions
        archetype_match = re.search(r'archetypes contains "(\w+)"', dsl_cmd)
        if archetype_match:
            archetype = archetype_match.group(1)
            predicates.append(QueryPredicate("archetypes", QueryOperator.CONTAINS, archetype))

        # Extract field conditions
        field_match = re.search(r'fields include \["(\w+)"\]', dsl_cmd)
        if field_match:
            field = field_match.group(1)
            predicates.append(QueryPredicate("fields", QueryOperator.INCLUDES_ANY, [field]))

        # Extract name conditions
        name_match = re.search(r'name="(\w+)"', dsl_cmd)
        if name_match:
            name = name_match.group(1)
            predicates.append(QueryPredicate("name", QueryOperator.EQUALS, name))

        return QueryFilter("people", predicates)

    def _parse_events_filter(self, dsl_cmd: str) -> QueryFilter:
        """Parse events filter from DSL command"""
        predicates = []
        
        # Extract tag conditions
        tag_match = re.search(r'tags contains "(\w+)"', dsl_cmd)
        if tag_match:
            tag = tag_match.group(1)
            predicates.append(QueryPredicate("tags", QueryOperator.CONTAINS, tag))

        # Extract field conditions
        field_match = re.search(r'fields include \["(\w+)"\]', dsl_cmd)
        if field_match:
            field = field_match.group(1)
            predicates.append(QueryPredicate("fields", QueryOperator.INCLUDES_ANY, [field]))

        # Extract impact conditions
        impact_match = re.search(r'impact > ([\d.]+)', dsl_cmd)
        if impact_match:
            impact = float(impact_match.group(1))
            predicates.append(QueryPredicate("impact", QueryOperator.GREATER, impact))

        return QueryFilter("events", predicates)

    def _person_to_result_dict(self, person: ConstellationPerson) -> Dict[str, Any]:
        """Convert person entity to result dictionary"""
        return {
            "id": person.id,
            "name": person.name,
            "role": person.role,
            "archetypes": [str(a) for a in person.archetypes],
            "fields": [str(f) for f in person.fields],
            "tags": person.tags,
            "quotes": person.quotes
        }

    def _event_to_result_dict(self, event: ConstellationEvent) -> Dict[str, Any]:
        """Convert event entity to result dictionary"""
        return {
            "id": event.id,
            "type": event.type,
            "impact": event.impact,
            "participants": event.participants,
            "emotion": [str(e) for e in event.emotion],
            "fields": [str(f) for f in event.fields],
            "tags": event.tags,
            "time": event.time
        }

    def _sort_results(self, results: List[Dict], dsl_cmd: str) -> List[Dict]:
        """Sort results based on DSL command"""
        
        if 'rank by impact' in dsl_cmd:
            results.sort(key=lambda x: x.get("impact", 0), reverse='desc' in dsl_cmd)
        elif 'rank by intensity' in dsl_cmd:
            results.sort(key=lambda x: x.get("intensity", 0), reverse='desc' in dsl_cmd)
        elif 'rank by degree' in dsl_cmd:
            # Calculate degree for each result
            for result in results:
                person = self.graph.get_person(result["id"])
                if person:
                    result["degree"] = len(person.relations)
                else:
                    result["degree"] = 0
            results.sort(key=lambda x: x.get("degree", 0), reverse='desc' in dsl_cmd)

        return results

    def _deduplicate_results(self, results: List[Dict]) -> List[Dict]:
        """Remove duplicate results by ID"""
        seen = set()
        unique_results = []
        for result in results:
            if result["id"] not in seen:
                seen.add(result["id"])
                unique_results.append(result)
        return unique_results

    def _generate_view_hints(self, query: str, people: List[Dict], events: List[Dict]) -> Dict[str, Any]:
        """Generate view configuration hints for frontend"""
        
        view = {
            "highlight": {},
            "layout": "force",
            "focus": [],
            "hover": []
        }

        # Extract highlight hints from query
        if "spiegelung" in query.lower():
            view["highlight"]["fields"] = ["Spiegelung"]
        
        if "bruchstelle" in query.lower():
            view["highlight"]["archetypes"] = ["Bruchstelle"]
        
        if "intensität" in query.lower() or "intensity" in query.lower():
            intensity_match = re.search(r'(\d+\.?\d*)', query)
            if intensity_match:
                min_intensity = float(intensity_match.group(1))
                view["highlight"]["relations"] = {"minIntensity": min_intensity}

        # Set focus on mentioned persons
        name_match = re.search(r'(\w+)', query)
        if name_match:
            potential_name = name_match.group(1).title()
            for person in people:
                if person["name"] == potential_name:
                    view["focus"] = [f"person:{person['id']}"]
                    break

        # Generate hover hints for high-impact events
        for event in events:
            if event.get("impact", 0) > 0.7:
                hover_chips = []
                if "fields" in event:
                    hover_chips.extend(event["fields"])
                if "tags" in event:
                    hover_chips.extend(event["tags"])
                
                if hover_chips:
                    view["hover"].append({
                        "id": f"event:{event['id']}",
                        "chips": hover_chips[:4]  # Limit to 4 chips
                    })

        return view

    def _generate_notes(self, people: List[Dict], events: List[Dict], query: str) -> str:
        """Generate concise human-readable synthesis (≤180 words)"""
        
        if not people and not events:
            return "Keine Übereinstimmungen gefunden. Systemfeld möglicherweise leer oder Query zu spezifisch."
        
        notes_parts = []
        
        # Summarize people findings
        if people:
            person_names = [p["name"] for p in people[:3]]  # Top 3
            if "bruchstelle" in query.lower() and "spiegelung" in query.lower():
                notes_parts.append(f"Bruchstellen mit Spiegelungsfeld: {', '.join(person_names)}")
            else:
                notes_parts.append(f"Zentrale Personen: {', '.join(person_names)}")
            
            if len(people) > 3:
                notes_parts.append(f"({len(people)} gesamt)")

        # Summarize events
        if events:
            high_impact = [e for e in events if e.get("impact", 0) > 0.7]
            if high_impact:
                notes_parts.append(f"{len(high_impact)} hochwirksame Ereignisse identifiziert")

        # Add suggestion for next steps
        if people and not events:
            notes_parts.append("Nächster Schritt: Traverse zu auslösenden Ereignissen")
        elif events and not people:
            notes_parts.append("Nächster Schritt: Traverse zu beteiligten Personen")
        elif people and events:
            notes_parts.append("Systemdynamik erfasst - bereit für Tiefenanalyse")

        return ". ".join(notes_parts) + "."

    def _error_response(self, error_message: str) -> ScopalResponse:
        """Generate error response in canonical format"""
        return ScopalResponse(
            result={"people": [], "events": []},
            view={"highlight": {}, "layout": "force", "focus": [], "hover": []},
            traces=[f"ERROR: {error_message}"],
            notes="Systemfehler aufgetreten. Bitte Query überprüfen oder System-Administrator kontaktieren."
        )

    async def onboarding_macro(self) -> ScopalResponse:
        """Onboarding macro for initial system status"""
        
        stats = self.graph.get_statistics()
        
        # Get top people by degree centrality
        top_people = []
        for person in self.graph.people.values():
            degree = len(person.relations)
            top_people.append((person, degree))
        
        top_people.sort(key=lambda x: x[1], reverse=True)
        top_people = top_people[:3]

        # Get high-impact events
        high_impact_events = self.graph.find_events_with_high_impact(0.7)[:3]

        result_people = [self._person_to_result_dict(p[0]) for p in top_people]
        result_events = [self._event_to_result_dict(e) for e in high_impact_events]

        # Focus on most connected person
        focus_ids = []
        if result_people:
            focus_ids = [f"person:{result_people[0]['id']}"]

        notes = f"Systemkonstellation geladen: {stats['people_count']} Personen, {stats['events_count']} Ereignisse. Bereit für Feldnavigation."

        return ScopalResponse(
            result={
                "people": result_people,
                "events": result_events
            },
            view={
                "highlight": {},
                "layout": "force",
                "focus": focus_ids,
                "hover": []
            },
            traces=["onboarding_macro() executed", f"graph_stats: {stats}"],
            notes=notes
        )

    def load_graph(self, graph: ConstellationGraph) -> None:
        """Load constellation graph data"""
        self.graph = graph

    def get_graph_stats(self) -> Dict[str, Any]:
        """Get current graph statistics"""
        return self.graph.get_statistics()