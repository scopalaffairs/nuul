"""
FastAPI routes for Scopal Net Navigator constellation queries

Provides REST API endpoints for family/system constellation graph navigation
with natural language query interface and structured JSON responses.
"""

import logging
from typing import Dict, List, Optional, Any
from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel, Field

from ..apps.scopal_net_navigator import ScopalNetNavigator, ScopalResponse
from ..domain.entities.constellation import (
    ConstellationGraph, ConstellationPerson, ConstellationEvent,
    ArchetypeEnum, FieldEnum, EmotionEnum, RelationTypeEnum
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/constellation", tags=["constellation"])

# Global navigator instance (in production, this would be dependency-injected)
_navigator_instance: Optional[ScopalNetNavigator] = None


def get_navigator() -> ScopalNetNavigator:
    """Dependency to get or create navigator instance"""
    global _navigator_instance
    if _navigator_instance is None:
        _navigator_instance = ScopalNetNavigator()
    return _navigator_instance


# Pydantic models for API
class ConstellationQueryRequest(BaseModel):
    """Request model for constellation queries"""
    query: str = Field(
        ..., 
        description="Natural language query in German or English",
        example="Zeig mir alle Personen mit Archetype Bruchstelle und Feld Spiegelung"
    )
    session_id: Optional[str] = Field(
        None,
        description="Optional session ID for tracking queries"
    )


class ConstellationQueryResponse(BaseModel):
    """Response model for constellation queries"""
    result: Dict[str, List[Dict[str, Any]]]
    view: Dict[str, Any]
    traces: List[str]
    notes: str
    query_time_ms: Optional[float] = None


class PersonCreateRequest(BaseModel):
    """Request model for creating a person"""
    id: str
    name: str
    role: str
    archetypes: List[str] = []
    fields: List[str] = []
    quotes: List[str] = []
    tags: List[str] = []


class EventCreateRequest(BaseModel):
    """Request model for creating an event"""
    id: str
    type: str
    participants: List[str] = []
    emotion: List[str] = []
    impact: float = Field(0.0, ge=0.0, le=1.0)
    tags: List[str] = []
    archetypes: List[str] = []
    fields: List[str] = []
    time: Optional[str] = None
    description: Optional[str] = None


class RelationCreateRequest(BaseModel):
    """Request model for creating a relationship"""
    from_person_id: str
    to_person_id: str
    relation_type: str
    intensity: float = Field(0.5, ge=0.0, le=1.0)
    is_reciprocal: bool = True


class GraphStatsResponse(BaseModel):
    """Response model for graph statistics"""
    people_count: int
    events_count: int
    total_relations: int
    high_impact_events: int
    most_connected_person: Optional[str]
    common_archetypes: List[tuple]
    common_fields: List[tuple]


@router.post("/query", response_model=ConstellationQueryResponse)
async def query_constellation(
    request: ConstellationQueryRequest,
    navigator: ScopalNetNavigator = Depends(get_navigator)
) -> ConstellationQueryResponse:
    """
    Execute natural language query on constellation graph
    
    Supports queries like:
    - "Zeig mir alle Personen mit Archetype Bruchstelle und Feld Spiegelung"
    - "Daniel: Beziehungen Intensität > 0.7"
    - "Personen, die emotionale Initiation ausgelöst haben"
    """
    try:
        import time
        start_time = time.time()
        
        response = await navigator.query(request.query)
        
        query_time = (time.time() - start_time) * 1000  # Convert to milliseconds
        
        return ConstellationQueryResponse(
            result=response.result,
            view=response.view,
            traces=response.traces,
            notes=response.notes,
            query_time_ms=query_time
        )
    
    except Exception as e:
        logger.error(f"Constellation query error: {e}")
        raise HTTPException(status_code=500, detail=f"Query execution failed: {str(e)}")


@router.get("/status")
async def get_constellation_status(
    navigator: ScopalNetNavigator = Depends(get_navigator)
) -> Dict[str, Any]:
    """Get constellation system status and basic statistics"""
    try:
        # Run onboarding macro to get current state
        status_response = await navigator.onboarding_macro()
        stats = navigator.get_graph_stats()
        
        return {
            "status": "active",
            "graph_loaded": len(navigator.graph.people) > 0,
            "statistics": stats,
            "sample_response": status_response.to_dict()
        }
    
    except Exception as e:
        logger.error(f"Status check error: {e}")
        raise HTTPException(status_code=500, detail=f"Status check failed: {str(e)}")


@router.get("/stats", response_model=GraphStatsResponse)
async def get_graph_statistics(
    navigator: ScopalNetNavigator = Depends(get_navigator)
) -> GraphStatsResponse:
    """Get detailed constellation graph statistics"""
    try:
        stats = navigator.get_graph_stats()
        
        return GraphStatsResponse(**stats)
    
    except Exception as e:
        logger.error(f"Statistics error: {e}")
        raise HTTPException(status_code=500, detail=f"Statistics retrieval failed: {str(e)}")


@router.post("/people")
async def create_person(
    request: PersonCreateRequest,
    navigator: ScopalNetNavigator = Depends(get_navigator)
):
    """Create a new person in the constellation graph"""
    try:
        # Convert string enums to proper enum values
        archetypes = []
        for arch_str in request.archetypes:
            try:
                archetypes.append(ArchetypeEnum(arch_str))
            except ValueError:
                logger.warning(f"Invalid archetype: {arch_str}")
        
        fields = []
        for field_str in request.fields:
            try:
                fields.append(FieldEnum(field_str))
            except ValueError:
                logger.warning(f"Invalid field: {field_str}")
        
        person = ConstellationPerson(
            id=request.id,
            name=request.name,
            role=request.role,
            archetypes=archetypes,
            fields=fields,
            quotes=request.quotes,
            tags=request.tags
        )
        
        navigator.graph.add_person(person)
        
        return {
            "success": True,
            "message": f"Person {request.name} added to constellation",
            "person_id": request.id
        }
    
    except Exception as e:
        logger.error(f"Person creation error: {e}")
        raise HTTPException(status_code=400, detail=f"Person creation failed: {str(e)}")


@router.post("/events")
async def create_event(
    request: EventCreateRequest,
    navigator: ScopalNetNavigator = Depends(get_navigator)
):
    """Create a new event in the constellation graph"""
    try:
        # Convert string enums to proper enum values
        emotions = []
        for emotion_str in request.emotion:
            try:
                emotions.append(EmotionEnum(emotion_str))
            except ValueError:
                logger.warning(f"Invalid emotion: {emotion_str}")
        
        archetypes = []
        for arch_str in request.archetypes:
            try:
                archetypes.append(ArchetypeEnum(arch_str))
            except ValueError:
                logger.warning(f"Invalid archetype: {arch_str}")
        
        fields = []
        for field_str in request.fields:
            try:
                fields.append(FieldEnum(field_str))
            except ValueError:
                logger.warning(f"Invalid field: {field_str}")
        
        event = ConstellationEvent(
            id=request.id,
            type=request.type,
            participants=request.participants,
            emotion=emotions,
            impact=request.impact,
            tags=request.tags,
            archetypes=archetypes,
            fields=fields,
            time=request.time,
            description=request.description
        )
        
        navigator.graph.add_event(event)
        
        return {
            "success": True,
            "message": f"Event {request.type} added to constellation",
            "event_id": request.id
        }
    
    except Exception as e:
        logger.error(f"Event creation error: {e}")
        raise HTTPException(status_code=400, detail=f"Event creation failed: {str(e)}")


@router.post("/relations")
async def create_relation(
    request: RelationCreateRequest,
    navigator: ScopalNetNavigator = Depends(get_navigator)
):
    """Create a relationship between two people"""
    try:
        # Validate relation type
        try:
            relation_type = RelationTypeEnum(request.relation_type)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid relation type: {request.relation_type}")
        
        # Get the from_person
        from_person = navigator.graph.get_person(request.from_person_id)
        if not from_person:
            raise HTTPException(status_code=404, detail=f"Person {request.from_person_id} not found")
        
        # Validate to_person exists
        to_person = navigator.graph.get_person(request.to_person_id)
        if not to_person:
            raise HTTPException(status_code=404, detail=f"Person {request.to_person_id} not found")
        
        # Add relation
        from_person.add_relation(request.to_person_id, relation_type, request.intensity)
        
        # Add reciprocal relation if specified
        if request.is_reciprocal:
            # Determine reciprocal relation type
            reciprocal_type = _get_reciprocal_relation_type(relation_type)
            to_person.add_relation(request.from_person_id, reciprocal_type, request.intensity)
        
        return {
            "success": True,
            "message": f"Relation {relation_type} created between {from_person.name} and {to_person.name}",
            "reciprocal": request.is_reciprocal
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Relation creation error: {e}")
        raise HTTPException(status_code=400, detail=f"Relation creation failed: {str(e)}")


def _get_reciprocal_relation_type(relation_type: RelationTypeEnum) -> RelationTypeEnum:
    """Get the reciprocal relation type"""
    reciprocal_map = {
        RelationTypeEnum.PARENT: RelationTypeEnum.CHILD,
        RelationTypeEnum.CHILD: RelationTypeEnum.PARENT,
        RelationTypeEnum.PARTNER: RelationTypeEnum.PARTNER,
        RelationTypeEnum.SIBLING: RelationTypeEnum.SIBLING,
        RelationTypeEnum.MENTOR: RelationTypeEnum.MENTOR,  # Could be mentee, but not in enum
        RelationTypeEnum.ALLY: RelationTypeEnum.ALLY,
        RelationTypeEnum.CUTOFF: RelationTypeEnum.CUTOFF,
        RelationTypeEnum.RIVAL: RelationTypeEnum.RIVAL,
        RelationTypeEnum.ADOPTED: RelationTypeEnum.ADOPTED,
    }
    return reciprocal_map.get(relation_type, relation_type)


@router.get("/people")
async def list_people(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    archetype: Optional[str] = Query(None, description="Filter by archetype"),
    field: Optional[str] = Query(None, description="Filter by field"),
    navigator: ScopalNetNavigator = Depends(get_navigator)
):
    """List people in constellation with optional filtering"""
    try:
        people_list = list(navigator.graph.people.values())
        
        # Apply filters
        if archetype:
            try:
                arch_enum = ArchetypeEnum(archetype)
                people_list = [p for p in people_list if p.has_archetype(arch_enum)]
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Invalid archetype: {archetype}")
        
        if field:
            try:
                field_enum = FieldEnum(field)
                people_list = [p for p in people_list if p.has_field(field_enum)]
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Invalid field: {field}")
        
        # Apply pagination
        total = len(people_list)
        people_page = people_list[offset:offset + limit]
        
        # Convert to response format
        people_data = [
            {
                "id": p.id,
                "name": p.name,
                "role": p.role,
                "archetypes": [str(a) for a in p.archetypes],
                "fields": [str(f) for f in p.fields],
                "relation_count": len(p.relations),
                "tags": p.tags
            }
            for p in people_page
        ]
        
        return {
            "people": people_data,
            "total": total,
            "offset": offset,
            "limit": limit,
            "has_more": offset + limit < total
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"People listing error: {e}")
        raise HTTPException(status_code=500, detail=f"People listing failed: {str(e)}")


@router.get("/events")
async def list_events(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    min_impact: Optional[float] = Query(None, ge=0.0, le=1.0, description="Minimum impact threshold"),
    emotion: Optional[str] = Query(None, description="Filter by emotion"),
    navigator: ScopalNetNavigator = Depends(get_navigator)
):
    """List events in constellation with optional filtering"""
    try:
        events_list = list(navigator.graph.events.values())
        
        # Apply filters
        if min_impact is not None:
            events_list = [e for e in events_list if e.impact >= min_impact]
        
        if emotion:
            try:
                emotion_enum = EmotionEnum(emotion)
                events_list = [e for e in events_list if e.has_emotion(emotion_enum)]
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Invalid emotion: {emotion}")
        
        # Sort by impact (descending)
        events_list.sort(key=lambda e: e.impact, reverse=True)
        
        # Apply pagination
        total = len(events_list)
        events_page = events_list[offset:offset + limit]
        
        # Convert to response format
        events_data = [
            {
                "id": e.id,
                "type": e.type,
                "impact": e.impact,
                "participants": e.participants,
                "participant_count": len(e.participants),
                "emotion": [str(em) for em in e.emotion],
                "fields": [str(f) for f in e.fields],
                "time": e.time,
                "tags": e.tags
            }
            for e in events_page
        ]
        
        return {
            "events": events_data,
            "total": total,
            "offset": offset,
            "limit": limit,
            "has_more": offset + limit < total
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Events listing error: {e}")
        raise HTTPException(status_code=500, detail=f"Events listing failed: {str(e)}")


@router.get("/export")
async def export_constellation_graph(
    navigator: ScopalNetNavigator = Depends(get_navigator)
):
    """Export the complete constellation graph as JSON"""
    try:
        graph_data = navigator.graph.to_dict()
        
        return {
            "success": True,
            "export_timestamp": navigator.graph.updated_at.isoformat(),
            "statistics": navigator.get_graph_stats(),
            "graph_data": graph_data
        }
    
    except Exception as e:
        logger.error(f"Graph export error: {e}")
        raise HTTPException(status_code=500, detail=f"Graph export failed: {str(e)}")


@router.post("/import")
async def import_constellation_graph(
    graph_data: Dict[str, Any],
    navigator: ScopalNetNavigator = Depends(get_navigator)
):
    """Import constellation graph from JSON data"""
    try:
        # Create new graph from imported data
        new_graph = ConstellationGraph.from_dict(graph_data)
        
        # Replace current graph
        navigator.load_graph(new_graph)
        
        stats = navigator.get_graph_stats()
        
        return {
            "success": True,
            "message": "Constellation graph imported successfully",
            "statistics": stats
        }
    
    except Exception as e:
        logger.error(f"Graph import error: {e}")
        raise HTTPException(status_code=400, detail=f"Graph import failed: {str(e)}")


@router.delete("/clear")
async def clear_constellation_graph(
    confirm: bool = Query(False, description="Set to true to confirm clearing"),
    navigator: ScopalNetNavigator = Depends(get_navigator)
):
    """Clear all data from constellation graph"""
    if not confirm:
        raise HTTPException(status_code=400, detail="Must set confirm=true to clear graph")
    
    try:
        # Replace with empty graph
        navigator.load_graph(ConstellationGraph())
        
        return {
            "success": True,
            "message": "Constellation graph cleared successfully"
        }
    
    except Exception as e:
        logger.error(f"Graph clear error: {e}")
        raise HTTPException(status_code=500, detail=f"Graph clear failed: {str(e)}")


# Health check endpoint
@router.get("/health")
async def health_check():
    """Health check for constellation system"""
    return {
        "status": "healthy",
        "service": "scopal-net-navigator",
        "version": "1.0.0"
    }