"""
Knowledge Graph API Routes

Fast, cached endpoints for knowledge graph navigation:
- GET /api/kb/:id/related - Get related items for a message
- GET /api/kb/:id/ego-graph - Get ego graph visualization data
- POST /api/kb/build-edges - Trigger incremental edge computation
"""

from typing import Optional, List
from uuid import UUID
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from models import get_db, Message, KBEdge
from apps.kb_edge_builder import NOT_SUGGESTED, KBEdgeBuilder, build_edges_batch


router = APIRouter(prefix="/api/kb")


# Response Models
class RelatedItem(BaseModel):
    id: str
    content: str
    weight: float
    reasons: List[str]
    created_at: Optional[str]
    needs_review: bool = False
    source_revision_id: Optional[str] = None
    target_revision_id: Optional[str] = None


class RelatedItemsResponse(BaseModel):
    message_id: str
    related_items: List[RelatedItem]
    count: int
    cached: bool
    response_time_ms: int


class GraphNode(BaseModel):
    id: str
    content: str
    created_at: Optional[str]
    depth: int
    cluster_id: Optional[int] = None
    # Classification enrichment for hover cards (best-effort, may be None)
    summary: Optional[str] = None
    intent: Optional[str] = None
    tags: List[str] = Field(default_factory=list)


class GraphEdge(BaseModel):
    source: str
    target: str
    weight: float
    reasons: List[str]
    # Layer 2: Deep LLM analysis (optional)
    connection_type: Optional[str] = None
    deep_explanation: Optional[str] = None
    relationship_axis: Optional[List[str]] = None
    deep_analysis_weight: Optional[float] = None
    origin: str = "auto"
    needs_review: bool = False
    deep_needs_review: Optional[bool] = None


class EgoGraphResponse(BaseModel):
    message_id: str
    nodes: List[GraphNode]
    edges: List[GraphEdge]
    depth: int
    node_count: int
    edge_count: int
    response_time_ms: int


class BuildEdgesRequest(BaseModel):
    message_ids: Optional[List[str]] = Field(None, description="Specific messages to process")
    force: bool = Field(False, description="Force rebuild even if cached")
    k: int = Field(12, description="Number of neighbors per message")


class BuildEdgesResponse(BaseModel):
    messages_processed: int
    edges_created: int
    edges_updated: int
    total_time_ms: int
    avg_time_per_message_ms: int


class ManualLinksRequest(BaseModel):
    target_ids: List[str] = Field(default_factory=list, description="Notes this note should manually link to")


class ManualLinksResponse(BaseModel):
    message_id: str
    added: int
    removed: int


class BacklinkItem(BaseModel):
    id: str
    content: str
    created_at: Optional[str]


class BacklinksResponse(BaseModel):
    message_id: str
    backlinks: List[BacklinkItem]
    count: int


# Endpoints
@router.get("/{message_id}/related", response_model=RelatedItemsResponse)
async def get_related_items(
    message_id: str,
    k: int = Query(12, ge=1, le=50, description="Number of related items"),
    min_weight: float = Query(0.1, ge=0, le=1, description="Minimum weight threshold"),
    db: Session = Depends(get_db)
):
    """
    Get top-K related items for a message (cached, fast).

    This endpoint returns pre-computed relationships from kb_edge table.
    Response time target: <80ms for cached items.

    Args:
        message_id: UUID of the source message
        k: Number of related items to return (default: 12)
        min_weight: Minimum weight threshold (default: 0.1)

    Returns:
        Related items with weights and reasons
    """
    start_time = datetime.now()

    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message_id format")

    # Check if message exists
    message = db.query(Message).filter(Message.id == msg_uuid).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Get related items (from cache)
    builder = KBEdgeBuilder(k=k, min_weight=min_weight)
    related_items = await builder.get_related_items(db, msg_uuid, k, min_weight)

    response_time_ms = int((datetime.now() - start_time).total_seconds() * 1000)

    return RelatedItemsResponse(
        message_id=message_id,
        related_items=related_items,
        count=len(related_items),
        cached=True,  # Always cached from kb_edge
        response_time_ms=response_time_ms
    )


@router.get("/{message_id}/ego-graph", response_model=EgoGraphResponse)
async def get_ego_graph(
    message_id: str,
    depth: int = Query(1, ge=1, le=2, description="Graph depth (1 or 2)"),
    min_weight: float = Query(0.1, ge=0, le=1, description="Minimum edge weight"),
    db: Session = Depends(get_db)
):
    """
    Get ego graph for visualization (node + neighbors up to depth).

    This endpoint returns graph data optimized for D3.js force-directed graphs.
    Only returns the local neighborhood to keep rendering fast.

    Args:
        message_id: UUID of the central node
        depth: How many hops to traverse (1 or 2)
        min_weight: Minimum edge weight to include

    Returns:
        Nodes and edges for graph visualization
    """
    start_time = datetime.now()

    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message_id format")

    # Check if message exists
    message = db.query(Message).filter(Message.id == msg_uuid).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Get ego graph
    builder = KBEdgeBuilder()
    graph = await builder.get_ego_graph(db, msg_uuid, depth, min_weight)

    response_time_ms = int((datetime.now() - start_time).total_seconds() * 1000)

    return EgoGraphResponse(
        message_id=message_id,
        nodes=graph["nodes"],
        edges=graph["edges"],
        depth=depth,
        node_count=len(graph["nodes"]),
        edge_count=len(graph["edges"]),
        response_time_ms=response_time_ms
    )


@router.put("/{message_id}/manual-links", response_model=ManualLinksResponse)
async def sync_manual_links(
    message_id: str,
    request: ManualLinksRequest,
    db: Session = Depends(get_db)
):
    """
    Reconcile this note's manual (wikilink) links to exactly the given set.

    Called once per save with the full current set of "#note/{id}" targets
    found in the note's content — additions are upserted, omissions deleted.
    """
    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message_id format")

    message = db.query(Message).filter(Message.id == msg_uuid).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    try:
        target_uuids = [UUID(tid) for tid in request.target_ids]
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid target_id in list")

    builder = KBEdgeBuilder()
    result = await builder.sync_manual_links(db, msg_uuid, target_uuids)

    return ManualLinksResponse(
        message_id=message_id,
        added=result["added"],
        removed=result["removed"]
    )


@router.get("/{message_id}/backlinks", response_model=BacklinksResponse)
async def get_backlinks(
    message_id: str,
    db: Session = Depends(get_db)
):
    """
    Notes that manually link TO this one — an unweighted "who references me"
    list, distinct from /related (which is weight-ranked and blends all
    edge origins).
    """
    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message_id format")

    message = db.query(Message).filter(Message.id == msg_uuid).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    builder = KBEdgeBuilder()
    backlinks = await builder.get_backlinks(db, msg_uuid)

    return BacklinksResponse(
        message_id=message_id,
        backlinks=backlinks,
        count=len(backlinks)
    )


@router.get("/galaxy")
async def get_galaxy(
    per_cluster: int = Query(50, ge=1, le=500, description="Top-degree nodes per cluster"),
    min_weight: float = Query(0.3, ge=0.0, le=1.0, description="Minimum edge weight"),
    max_edges: int = Query(5000, ge=1, le=50000, description="Hard cap on returned edges"),
    db: Session = Depends(get_db),
):
    """Sampled global cluster-graph for the 'Galaxie' view.

    Returns per-cluster top-degree nodes, weight-thresholded edges among them,
    and cluster metadata. `clustered` is False when no clustering cache exists.
    """
    from uuid import UUID
    from sqlalchemy import func
    from apps.cluster_lookup import get_cluster_map, get_clusters
    from apps.galaxy_graph import select_top_k_per_cluster, filter_edges_within

    cluster_map = get_cluster_map()
    if not cluster_map:
        return {"nodes": [], "edges": [], "clusters": [], "clustered": False}

    # Degree per message from kb_edge, both endpoints.
    degree = {}
    for col in (KBEdge.source_id, KBEdge.target_id):
        for mid, cnt in db.query(col, func.count()).filter(NOT_SUGGESTED).group_by(col).all():
            degree[str(mid)] = degree.get(str(mid), 0) + cnt

    selected = select_top_k_per_cluster(cluster_map, degree, per_cluster)
    if not selected:
        return {"nodes": [], "edges": [], "clusters": [], "clustered": True}

    sel_uuids = [UUID(s) for s in selected]
    msgs = db.query(Message).filter(Message.id.in_(sel_uuids)).all()
    nodes = [{
        "id": str(m.id),
        "content": (m.content or "")[:100],
        "cluster_id": cluster_map.get(str(m.id)),
        "degree": degree.get(str(m.id), 0),
    } for m in msgs]

    raw_edges = [{
        "source": str(e.source_id),
        "target": str(e.target_id),
        "weight": e.weight,
    } for e in db.query(KBEdge).filter(
        KBEdge.source_id.in_(sel_uuids),
        KBEdge.target_id.in_(sel_uuids),
        KBEdge.weight >= min_weight,
        NOT_SUGGESTED,
    ).all()]
    edges = filter_edges_within(raw_edges, selected, min_weight, max_edges)

    present = {n["cluster_id"] for n in nodes}
    clusters = [c for c in get_clusters() if c["cluster_id"] in present]
    return {"nodes": nodes, "edges": edges, "clusters": clusters, "clustered": True}


@router.post("/build-edges", response_model=BuildEdgesResponse)
async def build_edges(
    request: BuildEdgesRequest,
    db: Session = Depends(get_db)
):
    """
    Trigger incremental edge computation (batch job).

    This endpoint processes new/updated messages and computes their top-K neighbors.
    It's designed to be run periodically or triggered after bulk imports.

    Target performance: <3min for 1000 messages.

    Args:
        message_ids: Optional list of specific messages to process
        force: Force rebuild even if already computed
        k: Number of neighbors per message

    Returns:
        Statistics about the computation
    """
    message_uuids = None
    if request.message_ids:
        try:
            message_uuids = [UUID(mid) for mid in request.message_ids]
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid message_id in list")

    stats = await build_edges_batch(
        message_ids=message_uuids,
        force=request.force,
        k=request.k
    )

    return BuildEdgesResponse(**stats)


@router.get("/stats")
async def get_kb_stats(db: Session = Depends(get_db)):
    """
    Get knowledge graph statistics.

    Returns:
        Overall stats about edges, coverage, etc.
    """
    from sqlalchemy import text

    # Total edges
    edge_count = db.execute(text("SELECT COUNT(*) FROM kb_edge")).scalar()

    # Messages with edges
    messages_with_edges = db.execute(
        text("SELECT COUNT(DISTINCT source_id) FROM kb_edge")
    ).scalar()

    # Total messages with embeddings
    total_embedded = db.execute(
        text("SELECT COUNT(*) FROM messages WHERE embedding IS NOT NULL")
    ).scalar()

    # Average edges per message
    avg_edges = db.execute(
        text("SELECT AVG(edge_count) FROM kb_edge_update_log")
    ).scalar() or 0

    # Coverage percentage
    coverage_pct = (
        (messages_with_edges / total_embedded * 100)
        if total_embedded > 0
        else 0
    )

    return {
        "total_edges": edge_count,
        "messages_with_edges": messages_with_edges,
        "total_embedded_messages": total_embedded,
        "coverage_percentage": round(coverage_pct, 2),
        "avg_edges_per_message": round(avg_edges, 2)
    }
