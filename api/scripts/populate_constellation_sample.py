#!/usr/bin/env python3
"""
Constellation Sample Data Population Script

Creates sample family constellation data to demonstrate the Scopal Net Navigator system.
Includes people, events, and relationships with realistic family system dynamics.
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import Dict, List
import sys
import os

# Add parent directory to path to import from api
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from domain.entities.constellation import (
    ConstellationGraph, ConstellationPerson, ConstellationEvent, ConstellationRelation,
    ArchetypeEnum, FieldEnum, EmotionEnum, RelationTypeEnum
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ConstellationSampleData:
    """Generate comprehensive sample family constellation data"""
    
    def __init__(self):
        self.graph = ConstellationGraph()
        
    def create_sample_family(self) -> ConstellationGraph:
        """Create a multi-generational family constellation with complex dynamics"""
        
        # Create people with archetypes and fields
        people_data = [
            # Generation 1 (Grandparents)
            {
                "id": "grandfather_karl",
                "name": "Karl",
                "role": "Großvater",
                "archetypes": [ArchetypeEnum.STILLER_LEHRER, ArchetypeEnum.WIDERSTAENDLER],
                "fields": [FieldEnum.VERLUST, FieldEnum.LOYALITAET, FieldEnum.VERSTRICKUNG],
                "quotes": [
                    "Ein Mann muss stark sein, egal was passiert",
                    "Die Familie geht vor allem anderen"
                ],
                "tags": ["traditionell", "verschlossen", "loyalitaet"]
            },
            {
                "id": "grandmother_anna",
                "name": "Anna",
                "role": "Großmutter",
                "archetypes": [ArchetypeEnum.WAECHTER, ArchetypeEnum.HUETER],
                "fields": [FieldEnum.SCHAM, FieldEnum.TABU, FieldEnum.SCHULD],
                "quotes": [
                    "Über gewisse Dinge spricht man nicht",
                    "Ich habe alles für meine Kinder getan"
                ],
                "tags": ["geheimnisvoll", "aufopferung", "kontrolle"]
            },
            
            # Generation 2 (Parents)
            {
                "id": "father_daniel",
                "name": "Daniel", 
                "role": "Vater",
                "archetypes": [ArchetypeEnum.BRUCHSTELLE, ArchetypeEnum.KATALYSATOR],
                "fields": [FieldEnum.SPIEGELUNG, FieldEnum.VERLUST, FieldEnum.AMBIVALENZ],
                "quotes": [
                    "Ich will es anders machen als mein Vater",
                    "Manchmal fühle ich mich zwischen den Welten gefangen"
                ],
                "tags": ["zerrissen", "ambivalent", "transformation"]
            },
            {
                "id": "mother_sabine",
                "name": "Sabine",
                "role": "Mutter", 
                "archetypes": [ArchetypeEnum.BRUECKE, ArchetypeEnum.SPIEGEL],
                "fields": [FieldEnum.SPIEGELUNG, FieldEnum.INITIATION, FieldEnum.ZÄRTLICHKEIT],
                "quotes": [
                    "Ich versuche die Familie zusammenzuhalten",
                    "Jeder verdient Verständnis und Liebe"
                ],
                "tags": ["verbindend", "empathisch", "vermittlung"]
            },
            
            # Generation 2b (Uncle/Aunt)
            {
                "id": "uncle_roland",
                "name": "Roland",
                "role": "Onkel",
                "archetypes": [ArchetypeEnum.WIDERSTAENDLER, ArchetypeEnum.BRUCHSTELLE],
                "fields": [FieldEnum.AUSSCHLUSS, FieldEnum.VERSTRICKUNG, FieldEnum.WUT],
                "quotes": [
                    "Niemand versteht mich in dieser Familie",
                    "Ich gehe meinen eigenen Weg"
                ],
                "tags": ["rebellisch", "ausgeschlossen", "eigenständig"]
            },
            
            # Generation 3 (Children)
            {
                "id": "son_max",
                "name": "Max",
                "role": "Sohn",
                "archetypes": [ArchetypeEnum.STILLER_LEHRER, ArchetypeEnum.KATALYSATOR],
                "fields": [FieldEnum.INITIATION, FieldEnum.SPIEGELUNG, FieldEnum.LOYALITAET],
                "quotes": [
                    "Ich spüre die Familiengeschichte in mir",
                    "Es ist Zeit für einen neuen Weg"
                ],
                "tags": ["sensitiv", "bewusst", "transformation"]
            },
            {
                "id": "daughter_lisa",
                "name": "Lisa",
                "role": "Tochter",
                "archetypes": [ArchetypeEnum.WAECHTER, ArchetypeEnum.BRUECKE],
                "fields": [FieldEnum.RÜCKZUG, FieldEnum.SCHAM, FieldEnum.SICHERHEIT],
                "quotes": [
                    "Ich passe auf alle auf",
                    "Harmonie ist mir sehr wichtig"
                ],
                "tags": ["beschützend", "harmonisch", "verantwortung"]
            },
            
            # Extended family
            {
                "id": "cousin_erik",
                "name": "Erik",
                "role": "Cousin",
                "archetypes": [ArchetypeEnum.WIDERSTAENDLER],
                "fields": [FieldEnum.AUSSCHLUSS, FieldEnum.REBELLION],
                "quotes": [
                    "Die Familie ist mir zu eng",
                    "Ich brauche meine Freiheit"
                ],
                "tags": ["freiheitsdrang", "distanz", "unabhängig"]
            }
        ]
        
        # Create people
        for person_data in people_data:
            person = ConstellationPerson(
                id=person_data["id"],
                name=person_data["name"],
                role=person_data["role"],
                archetypes=person_data["archetypes"],
                fields=person_data["fields"],
                quotes=person_data["quotes"],
                tags=person_data["tags"]
            )
            self.graph.add_person(person)
            
        # Create relationships with intensities
        relationships = [
            # Marital relationships (high intensity)
            ("grandfather_karl", "grandmother_anna", RelationTypeEnum.PARTNER, 0.8),
            ("father_daniel", "mother_sabine", RelationTypeEnum.PARTNER, 0.9),
            
            # Parent-child relationships (varying intensities)
            ("grandfather_karl", "father_daniel", RelationTypeEnum.PARENT, 0.6),  # Complex relationship
            ("grandfather_karl", "uncle_roland", RelationTypeEnum.PARENT, 0.4),   # Strained relationship
            ("grandmother_anna", "father_daniel", RelationTypeEnum.PARENT, 0.7),
            ("grandmother_anna", "uncle_roland", RelationTypeEnum.PARENT, 0.5),
            
            ("father_daniel", "son_max", RelationTypeEnum.PARENT, 0.8),
            ("father_daniel", "daughter_lisa", RelationTypeEnum.PARENT, 0.9),
            ("mother_sabine", "son_max", RelationTypeEnum.PARENT, 0.9),
            ("mother_sabine", "daughter_lisa", RelationTypeEnum.PARENT, 0.8),
            
            # Sibling relationships
            ("father_daniel", "uncle_roland", RelationTypeEnum.SIBLING, 0.5),  # Tense relationship
            ("son_max", "daughter_lisa", RelationTypeEnum.SIBLING, 0.8),
            ("son_max", "cousin_erik", RelationTypeEnum.ALLY, 0.6),  # Cousin relationship as ally
            
            # Special relationships
            ("grandmother_anna", "daughter_lisa", RelationTypeEnum.MENTOR, 0.7),  # Special bond
            ("uncle_roland", "son_max", RelationTypeEnum.MENTOR, 0.6),  # Understanding between outcasts
            
            # Cutoff relationships
            ("uncle_roland", "grandfather_karl", RelationTypeEnum.CUTOFF, 0.9),  # High intensity cutoff
        ]
        
        # Add relationships
        for from_id, to_id, rel_type, intensity in relationships:
            from_person = self.graph.get_person(from_id)
            if from_person:
                from_person.add_relation(to_id, rel_type, intensity)
                
        # Create significant events
        events_data = [
            {
                "id": "war_trauma_1945",
                "type": "Kriegstrauma",
                "participants": ["grandfather_karl"],
                "emotion": [EmotionEnum.TRAUER, EmotionEnum.ANGST],
                "impact": 0.95,
                "tags": ["trauma", "krieg", "verlust"],
                "archetypes": [ArchetypeEnum.BRUCHSTELLE],
                "fields": [FieldEnum.VERLUST, FieldEnum.TABU, FieldEnum.VERSTRICKUNG],
                "time": "1945",
                "description": "Kriegserfahrungen, die nie besprochen wurden"
            },
            {
                "id": "stillbirth_1960",
                "type": "Totgeburt",
                "participants": ["grandfather_karl", "grandmother_anna"],
                "emotion": [EmotionEnum.TRAUER, EmotionEnum.SCHULD_EMOTION, EmotionEnum.SCHAM],
                "impact": 0.9,
                "tags": ["verlust", "tabu", "unausgesprochen"],
                "archetypes": [],
                "fields": [FieldEnum.VERLUST, FieldEnum.TABU, FieldEnum.SCHULD, FieldEnum.SCHAM],
                "time": "1960",
                "description": "Ein verlorenes Kind, über das niemals gesprochen wurde"
            },
            {
                "id": "fathers_breakdown_1985",
                "type": "Zusammenbruch",
                "participants": ["father_daniel"],
                "emotion": [EmotionEnum.ANGST, EmotionEnum.AMBIVALENZ, EmotionEnum.LEERE],
                "impact": 0.8,
                "tags": ["krise", "transformation", "wendepunkt"],
                "archetypes": [ArchetypeEnum.KATALYSATOR],
                "fields": [FieldEnum.SPIEGELUNG, FieldEnum.INITIATION],
                "time": "1985",
                "description": "Daniels emotionaler Zusammenbruch führt zu Familientherapie"
            },
            {
                "id": "rolands_exclusion_1990",
                "type": "Familienzwist",
                "participants": ["uncle_roland", "grandfather_karl", "grandmother_anna"],
                "emotion": [EmotionEnum.WUT, EmotionEnum.TRAUER],
                "impact": 0.85,
                "tags": ["konflikt", "ausschluss", "trennung"],
                "archetypes": [ArchetypeEnum.WIDERSTAENDLER],
                "fields": [FieldEnum.AUSSCHLUSS, FieldEnum.VERSTRICKUNG],
                "time": "1990",
                "description": "Roland wird aus der Familie ausgeschlossen nach Konflikt"
            },
            {
                "id": "maxs_initiation_2020",
                "type": "Bewusstwerdung",
                "participants": ["son_max", "mother_sabine"],
                "emotion": [EmotionEnum.ZAERTLICHKEIT, EmotionEnum.AMBIVALENZ],
                "impact": 0.7,
                "tags": ["heilung", "bewusstsein", "transformation"],
                "archetypes": [ArchetypeEnum.STILLER_LEHRER],
                "fields": [FieldEnum.INITIATION, FieldEnum.SPIEGELUNG],
                "time": "2020",
                "description": "Max beginnt die Familiengeschichte zu verstehen und zu heilen"
            },
            {
                "id": "family_constellation_2023",
                "type": "Familienaufstellung",
                "participants": ["father_daniel", "mother_sabine", "son_max", "daughter_lisa"],
                "emotion": [EmotionEnum.ZAERTLICHKEIT, EmotionEnum.TRAUER, EmotionEnum.AMBIVALENZ],
                "impact": 0.75,
                "tags": ["heilung", "integration", "bewusstsein"],
                "archetypes": [ArchetypeEnum.KATALYSATOR, ArchetypeEnum.BRUECKE],
                "fields": [FieldEnum.INITIATION, FieldEnum.SPIEGELUNG, FieldEnum.INTEGRATION],
                "time": "2023",
                "description": "Erste gemeinsame Aufstellungsarbeit der Kernfamilie"
            }
        ]
        
        # Add events
        for event_data in events_data:
            event = ConstellationEvent(
                id=event_data["id"],
                type=event_data["type"],
                participants=event_data["participants"],
                emotion=event_data["emotion"],
                impact=event_data["impact"],
                tags=event_data["tags"],
                archetypes=event_data["archetypes"],
                fields=event_data["fields"],
                time=event_data["time"],
                description=event_data["description"]
            )
            self.graph.add_event(event)
            
        return self.graph
    
    def export_to_file(self, filename: str = "constellation_sample.json"):
        """Export the constellation graph to JSON file"""
        data = self.graph.to_dict()
        
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            
        logger.info(f"Constellation data exported to {filename}")
        return filename
    
    def get_statistics(self) -> Dict:
        """Get sample data statistics"""
        return self.graph.get_statistics()


async def populate_sample_data():
    """Main function to create and export sample constellation data"""
    
    logger.info("Creating sample family constellation data...")
    
    # Create sample data
    sample_generator = ConstellationSampleData()
    graph = sample_generator.create_sample_family()
    
    # Export to file
    filename = sample_generator.export_to_file()
    
    # Show statistics
    stats = sample_generator.get_statistics()
    logger.info(f"Sample data statistics:")
    for key, value in stats.items():
        logger.info(f"  {key}: {value}")
    
    # Test some queries to verify data structure
    logger.info("\nTesting sample queries:")
    
    # Find Bruchstellen with Spiegelung field
    bruchstellen = graph.find_people_with_archetype(ArchetypeEnum.BRUCHSTELLE)
    spiegelung_people = graph.find_people_with_field(FieldEnum.SPIEGELUNG)
    
    bruchstelle_spiegelung = [
        p for p in bruchstellen 
        if any(f == FieldEnum.SPIEGELUNG for f in p.fields)
    ]
    
    logger.info(f"Bruchstellen mit Spiegelungsfeld: {[p.name for p in bruchstelle_spiegelung]}")
    
    # High impact events
    high_impact_events = graph.find_events_with_high_impact(0.8)
    logger.info(f"High impact events: {[e.type for e in high_impact_events]}")
    
    # Daniel's high-intensity relationships
    daniel = graph.get_person("father_daniel")
    if daniel:
        high_intensity_rels = daniel.get_high_intensity_relations(0.7)
        logger.info(f"Daniel's high-intensity relationships: {len(high_intensity_rels)}")
    
    logger.info(f"\n✅ Sample constellation data created successfully!")
    logger.info(f"📁 Data saved to: {filename}")
    logger.info(f"🔬 Ready for Scopal Net Navigator testing!")
    
    return graph, filename


if __name__ == "__main__":
    # Run the population script
    asyncio.run(populate_sample_data())