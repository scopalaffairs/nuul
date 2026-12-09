"""
Knowledge Base Edge Builder - Incremental Top-K Neighbor Computation

Computes and stores pre-computed relationships (edges) between messages based on:
- 70% semantic similarity (vector embeddings)
- 20% shared tags
- 10% same conversation

Design principles:
- Incremental: Only process new/updated messages
- Cached: Store results for fast lookup
- Deterministic: Reproducible weights
- Low-compute: Batch processing with minimal LLM calls
"""

import asyncio
import time
from datetime import datetime, timedelta
from typing import List, Dict, Set, Tuple, Optional
from uuid import UUID

from sqlalchemy import text, select, and_, or_, func
from sqlalchemy.orm import Session

from apps.interpretations import changed_revisions, lock_current_revisions
from models import Message, KBEdge, KBEdgeUpdateLog, Classification, ClassificationTag, get_db


STALE_REASON = "ältere Fassung"

# Pending and dismissed suggestions keep origin 'suggested' (confirm promotes to 'manual'), so every
# reader that presents relationships to the user filters with this.
NOT_SUGGESTED = KBEdge.origin != "suggested"


def _edge_needs_review(edge, changed) -> bool:
    links_notes_not_versions = edge.origin == "manual"
    if links_notes_not_versions:
        return False
    return edge.source_revision_id in changed or edge.target_revision_id in changed


class KBEdgeBuilder:
    """Incremental knowledge graph edge builder"""

    def __init__(self, k: int = 15, min_weight: float = 0.4):
        """
        Args:
            k: Number of top neighbors to compute per item (optimized: 15)
            min_weight: Minimum weight threshold for edge storage (optimized: 0.4)

        Optimization Results:
        - K=15, min_weight=0.4 provides best balance
        - Coverage: 82% of messages (14,704)
        - Quality: 0.555 avg edge weight (+30% vs 0.1 threshold)
        - Edges per message: 6.8 (selective, high-quality connections)
        """
        self.k = k
        self.min_weight = min_weight
        self._tag_idf_cache: Optional[Dict[str, float]] = None

    def build_edges_incremental(
        self,
        db: Session,
        message_ids: Optional[List[UUID]] = None,
        force: bool = False
    ) -> Dict:
        """
        Build edges incrementally for new/updated messages.

        Args:
            db: Database session
            message_ids: Specific messages to process (None = all unprocessed)
            force: Force rebuild even if already computed

        Returns:
            Stats about the computation
        """
        start_time = time.time()
        stats = {
            "messages_processed": 0,
            "edges_created": 0,
            "edges_updated": 0,
            "total_time_ms": 0,
            "avg_time_per_message_ms": 0
        }

        # Get messages to process
        if message_ids:
            messages_to_process = db.query(Message).filter(Message.id.in_(message_ids)).all()
            total_to_process = len(messages_to_process)
            print(f"📊 Processing {total_to_process} specific messages (K={self.k})")
        else:
            # Process in batches to avoid memory issues
            batch_size = 100
            messages_to_process = self._get_unprocessed_messages(db, force, limit=batch_size)

            if not messages_to_process:
                print("No messages to process")
                return stats

            # Count total for progress reporting
            total_to_process = db.query(func.count(Message.id)).outerjoin(
                KBEdgeUpdateLog,
                Message.id == KBEdgeUpdateLog.message_id
            ).filter(
                and_(
                    Message.embedding.isnot(None),
                    KBEdgeUpdateLog.message_id.is_(None)
                )
            ).scalar()

            print(f"📊 Processing {total_to_process:,} messages in batches of {batch_size} (K={self.k})")

        # Batch process messages
        for i, message in enumerate(messages_to_process):
            msg_start = time.time()

            edges_created, edges_updated = self._compute_edges_for_message(db, message)

            msg_time_ms = int((time.time() - msg_start) * 1000)

            # Update log
            log_entry = db.query(KBEdgeUpdateLog).filter(
                KBEdgeUpdateLog.message_id == message.id
            ).first()

            if log_entry:
                log_entry.last_computed = datetime.utcnow()
                log_entry.edge_count = edges_created + edges_updated
                log_entry.computation_time_ms = msg_time_ms
            else:
                log_entry = KBEdgeUpdateLog(
                    message_id=message.id,
                    last_computed=datetime.utcnow(),
                    edge_count=edges_created + edges_updated,
                    computation_time_ms=msg_time_ms
                )
                db.add(log_entry)

            db.commit()

            stats["messages_processed"] += 1
            stats["edges_created"] += edges_created
            stats["edges_updated"] += edges_updated

            if (i + 1) % 10 == 0:
                print(f"  Progress: {i + 1}/{len(messages_to_process)} messages")

        stats["total_time_ms"] = int((time.time() - start_time) * 1000)
        stats["avg_time_per_message_ms"] = (
            stats["total_time_ms"] // stats["messages_processed"]
            if stats["messages_processed"] > 0
            else 0
        )

        print(f"✅ Complete: {stats['messages_processed']} messages, "
              f"{stats['edges_created']} edges created, "
              f"{stats['edges_updated']} updated in {stats['total_time_ms']}ms")

        return stats

    def _get_unprocessed_messages(self, db: Session, force: bool, limit: int = 100) -> List[Message]:
        """Get messages that need edge computation (batched)"""
        if force:
            # All messages with embeddings (limited batch)
            return db.query(Message).filter(
                Message.embedding.isnot(None)
            ).limit(limit).all()

        # Messages without log entries - use LEFT JOIN for better performance
        from sqlalchemy.orm import outerjoin
        return db.query(Message).outerjoin(
            KBEdgeUpdateLog,
            Message.id == KBEdgeUpdateLog.message_id
        ).filter(
            and_(
                Message.embedding.isnot(None),
                KBEdgeUpdateLog.message_id.is_(None)
            )
        ).limit(limit).all()

    def _compute_edges_for_message(
        self,
        db: Session,
        message: Message
    ) -> Tuple[int, int]:
        """
        Compute top-K edges for a single message.

        Returns:
            (edges_created, edges_updated)
        """
        if message.embedding is None:
            return 0, 0

        source_revision_id = message.current_revision_id
        locked_revision_id = lock_current_revisions(db, [message.id]).get(message.id)
        if locked_revision_id != source_revision_id:
            db.rollback()
            return 0, 0

        # Get top-K semantic neighbors via pgvector
        semantic_neighbors = self._get_semantic_neighbors(db, message)

        # Get shared tag information
        message_tags = self._get_message_tags(db, message.id)

        # Get conversation info
        message_conv_id = message.conversation_id

        # Build edges with blended weights
        edges_created = 0
        edges_updated = 0

        for neighbor_id, semantic_score, neighbor_revision_id in semantic_neighbors:
            if neighbor_id == message.id:
                continue  # Skip self

            # Compute weight components
            semantic_weight = semantic_score  # Already 0-1 from cosine similarity

            # IDF-weighted shared tag similarity (rare tags count more)
            neighbor_tags = self._get_message_tags(db, neighbor_id)
            shared_tags = message_tags & neighbor_tags
            shared_tag_weight = self._idf_tag_weight(db, message_tags, neighbor_tags)

            # Same conversation weight
            neighbor_msg = db.query(Message).filter(Message.id == neighbor_id).first()
            conversation_weight = 1.0 if neighbor_msg and neighbor_msg.conversation_id == message_conv_id else 0

            # Blended weight: w = 0.7*semantic + 0.2*shared_tag + 0.1*same_conversation
            blended_weight = (
                0.7 * semantic_weight +
                0.2 * shared_tag_weight +
                0.1 * conversation_weight
            )

            if blended_weight < self.min_weight:
                continue

            # Generate reasons
            reasons = []
            if semantic_weight > 0.5:
                reasons.append(f"Similar content (cosine: {semantic_weight:.2f})")
            if shared_tags:
                reasons.append(f"Shared tags: {', '.join(list(shared_tags)[:3])}")
            if conversation_weight > 0:
                reasons.append("Same conversation")

            # Use PostgreSQL UPSERT to handle race conditions
            # This will INSERT or UPDATE atomically
            from sqlalchemy.dialects.postgresql import insert

            stmt = insert(KBEdge).values(
                source_id=message.id,
                target_id=neighbor_id,
                source_revision_id=source_revision_id,
                target_revision_id=neighbor_revision_id,
                weight=blended_weight,
                semantic_weight=semantic_weight,
                shared_tag_weight=shared_tag_weight,
                conversation_weight=conversation_weight,
                reasons=reasons,
                computed_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )

            # On conflict (duplicate source_id, target_id), update instead —
            # unless the existing edge is a manual (wikilink) link, which must
            # never be downgraded by a recompute.
            stmt = stmt.on_conflict_do_update(
                index_elements=['source_id', 'target_id'],
                set_={
                    'weight': blended_weight,
                    'semantic_weight': semantic_weight,
                    'shared_tag_weight': shared_tag_weight,
                    'conversation_weight': conversation_weight,
                    'reasons': reasons,
                    'source_revision_id': stmt.excluded.source_revision_id,
                    'target_revision_id': stmt.excluded.target_revision_id,
                    'updated_at': datetime.utcnow()
                },
                where=(KBEdge.origin != 'manual')
            )

            # Execute the UPSERT
            db.execute(stmt)

            # Note: We count all operations as "updated" since UPSERT handles both cases
            # Distinguishing between insert vs update would require an additional query
            # which defeats the purpose of using UPSERT for concurrency safety
            edges_updated += 1

        db.commit()
        return edges_created, edges_updated

    def _get_semantic_neighbors(
        self,
        db: Session,
        message: Message,
        k: Optional[int] = None
    ) -> List[Tuple[UUID, float, UUID]]:
        """
        Get top-K semantic neighbors using pgvector cosine similarity.

        Returns:
            List of (message_id, similarity_score, current_revision_id) tuples
        """
        if k is None:
            k = self.k

        # pgvector cosine similarity query
        # Note: <=> is cosine distance, we convert to similarity (1 - distance)
        # Use CAST to avoid :: syntax issues with SQLAlchemy parameter binding
        query = text("""
            SELECT
                id,
                1 - (embedding <=> CAST(:target_embedding AS vector)) as similarity,
                current_revision_id
            FROM messages
            WHERE
                embedding IS NOT NULL
                AND id != :message_id
            ORDER BY embedding <=> CAST(:target_embedding AS vector)
            LIMIT :k
        """)

        # Convert numpy array to pgvector format [1.0,2.0,3.0,...]
        import numpy as np
        if isinstance(message.embedding, np.ndarray):
            embedding_list = message.embedding.tolist()
        else:
            embedding_list = message.embedding
        embedding_text = '[' + ','.join(map(str, embedding_list)) + ']'

        result = db.execute(
            query,
            {
                "target_embedding": embedding_text,
                "message_id": str(message.id),
                "k": k
            }
        )

        return [(row[0], row[1], row[2]) for row in result]

    def _get_tag_idf(self, db: Session) -> Dict[str, float]:
        """
        Compute IDF scores for all tags (lazy, cached per instance).

        IDF = log((N+1) / (df+1)) + 1  — smoothed to avoid zero division.
        High-frequency tags like 'dream' get low IDF; rare tags like 'berge' get high IDF.
        """
        if self._tag_idf_cache is not None:
            return self._tag_idf_cache

        import math

        freq_result = db.execute(text("""
            SELECT ct.tag, COUNT(DISTINCT c.message_id) AS doc_freq
            FROM classification_tags ct
            JOIN classifications c ON c.id = ct.classification_id
            GROUP BY ct.tag
        """))

        total = db.execute(text(
            "SELECT COUNT(*) FROM messages WHERE role = 'user' AND embedding IS NOT NULL"
        )).scalar() or 1

        self._tag_idf_cache = {
            row.tag.lower(): math.log((total + 1) / (row.doc_freq + 1)) + 1.0
            for row in freq_result
        }
        return self._tag_idf_cache

    def _idf_tag_weight(self, db: Session, tags_a: Set[str], tags_b: Set[str]) -> float:
        """
        IDF-weighted tag overlap between two messages.

        Shared rare tags (e.g. 'berge', 'schnee') contribute much more than
        ubiquitous tags (e.g. 'dream', 'reflexion').
        """
        shared = tags_a & tags_b
        if not shared or not tags_a:
            return 0.0

        idf = self._get_tag_idf(db)
        shared_score = sum(idf.get(t, 1.0) for t in shared)
        source_score = sum(idf.get(t, 1.0) for t in tags_a)
        return min(shared_score / max(source_score, 1e-9), 1.0)

    def _get_message_tags(self, db: Session, message_id: UUID) -> Set[str]:
        """Get all tags for a message"""
        tags = db.query(ClassificationTag.tag).join(
            Classification,
            Classification.id == ClassificationTag.classification_id
        ).filter(
            Classification.message_id == message_id
        ).all()

        return {tag[0].lower() for tag in tags}

    async def get_related_items(
        self,
        db: Session,
        message_id: UUID,
        k: int = 12,
        min_weight: float = 0.1
    ) -> List[Dict]:
        """
        Get related items for a message (cached from kb_edge).

        Returns:
            List of related items with metadata
        """
        edges = db.query(KBEdge).filter(
            and_(
                KBEdge.source_id == message_id,
                KBEdge.weight >= min_weight,
                NOT_SUGGESTED
            )
        ).order_by(KBEdge.weight.desc()).limit(k).all()
        changed = changed_revisions(
            db, [r for e in edges for r in (e.source_revision_id, e.target_revision_id)]
        )

        # Fetch message details
        related = []
        for edge in edges:
            target_msg = db.query(Message).filter(Message.id == edge.target_id).first()
            if target_msg:
                related.append({
                    "id": str(edge.target_id),
                    "content": target_msg.content[:200],  # Truncate for preview
                    "weight": edge.weight,
                    "reasons": edge.reasons,
                    "created_at": target_msg.created_at.isoformat() if target_msg.created_at else None,
                    "needs_review": _edge_needs_review(edge, changed),
                    "source_revision_id": str(edge.source_revision_id),
                    "target_revision_id": str(edge.target_revision_id),
                })

        return related

    async def get_ego_graph(
        self,
        db: Session,
        message_id: UUID,
        depth: int = 1,
        min_weight: float = 0.1
    ) -> Dict:
        """
        Get ego graph (node + neighbors up to depth).

        Returns:
            {nodes: [...], edges: [...]}
        """
        nodes = {}
        edges = []
        edge_rows = []
        visited = set()
        seen_edge_ids = set()  # dedupe: at depth>=2 an edge's two endpoints can
        # both get processed by the BFS (once via the source_id match, once via
        # the target_id match), which would otherwise append it twice.
        to_process = [(message_id, 0)]  # (id, current_depth)

        while to_process:
            current_id, current_depth = to_process.pop(0)

            if current_id in visited or current_depth > depth:
                continue

            visited.add(current_id)

            # Add node
            msg = db.query(Message).filter(Message.id == current_id).first()
            if msg:
                nodes[str(current_id)] = {
                    "id": str(current_id),
                    # 240 chars so hover cards can derive a title + readable preview
                    "content": msg.content[:240],
                    "created_at": msg.created_at.isoformat() if msg.created_at else None,
                    "depth": current_depth
                }

            # Get edges
            if current_depth < depth:
                msg_edges = db.query(KBEdge).filter(
                    and_(
                        or_(KBEdge.source_id == current_id, KBEdge.target_id == current_id),
                        KBEdge.weight >= min_weight,
                        NOT_SUGGESTED
                    )
                ).all()

                for edge in msg_edges:
                    if edge.id in seen_edge_ids:
                        continue
                    seen_edge_ids.add(edge.id)
                    edge_rows.append(edge)

                    edges.append({
                        "source": str(edge.source_id),
                        "target": str(edge.target_id),
                        "weight": edge.weight,
                        "reasons": edge.reasons,
                        "origin": edge.origin,
                        # Layer 2: Deep LLM analysis
                        "connection_type": edge.connection_type,
                        "deep_explanation": edge.deep_explanation,
                        "relationship_axis": edge.relationship_axis,
                        "deep_analysis_weight": edge.deep_analysis_weight
                    })

                    # Add neighbors to process (traverse to whichever end of
                    # the edge isn't the current node — a manual link is a
                    # single directed row, so the current node may be either
                    # the source or the target of the match above)
                    neighbor_id = edge.target_id if edge.source_id == current_id else edge.source_id
                    if neighbor_id not in visited:
                        to_process.append((neighbor_id, current_depth + 1))

        from apps.cluster_lookup import attach_cluster_ids, get_cluster_map

        changed = changed_revisions(db, [
            r for e in edge_rows for r in (
                e.source_revision_id, e.target_revision_id,
                e.deep_source_revision_id, e.deep_target_revision_id,
            )
        ])
        for edge, row in zip(edge_rows, edges):
            deep_stamps = {edge.deep_source_revision_id, edge.deep_target_revision_id} - {None}
            row["needs_review"] = _edge_needs_review(edge, changed)
            row["deep_needs_review"] = bool(deep_stamps & changed) if deep_stamps else None
            # shortcut: the visible marker rides in `reasons`, which Kontext already renders, because
            # the entry bundle is 30 bytes under budget; switch to a badge on needs_review when it has room
            if row["needs_review"] or row["deep_needs_review"]:
                row["reasons"] = [*(edge.reasons or []), STALE_REASON]

        node_list = list(nodes.values())
        attach_cluster_ids(node_list, get_cluster_map())
        self._attach_classifications(db, node_list)
        return {
            "nodes": node_list,
            "edges": edges
        }

    async def sync_manual_links(
        self,
        db: Session,
        source_id: UUID,
        target_ids: List[UUID]
    ) -> Dict:
        """
        Reconcile manual (wikilink) edges from `source_id` to exactly `target_ids`.

        Upserts a kb_edge row (origin='manual', weight=1.0) for every id in
        target_ids not already a manual edge from this source — promoting an
        existing auto/suggested row in place rather than duplicating it — and
        deletes any existing manual edge from this source whose target has
        fallen out of the set, except one the user confirmed from a suggestion,
        which the note text never held. Self-references are silently dropped.

        Returns:
            {"added": int, "removed": int}
        """
        target_id_set = {tid for tid in target_ids if tid != source_id}

        existing_manual = db.query(KBEdge).filter(
            KBEdge.source_id == source_id,
            KBEdge.origin == "manual"
        ).all()
        existing_by_target = {e.target_id: e for e in existing_manual}

        added = 0
        for target_id in target_id_set:
            if target_id in existing_by_target:
                continue  # already a manual edge, nothing to do

            edge = db.query(KBEdge).filter(
                KBEdge.source_id == source_id,
                KBEdge.target_id == target_id
            ).first()
            if edge:
                edge.origin = "manual"
                edge.weight = 1.0
            else:
                db.add(KBEdge(
                    source_id=source_id,
                    target_id=target_id,
                    origin="manual",
                    weight=1.0,
                    semantic_weight=0,
                    shared_tag_weight=0,
                    conversation_weight=0,
                    reasons=["Manual link"],
                ))
            added += 1

        removed = 0
        for target_id, edge in existing_by_target.items():
            if target_id in target_id_set or (edge.suggestion_metadata or {}).get("confirmed"):
                continue
            db.delete(edge)
            removed += 1

        db.commit()
        return {"added": added, "removed": removed}

    async def get_backlinks(self, db: Session, message_id: UUID) -> List[Dict]:
        """
        Notes that manually link TO `message_id` (reverse of sync_manual_links).

        Returns:
            List of {id, content, created_at}, newest source note first.
        """
        edges = db.query(KBEdge).filter(
            KBEdge.target_id == message_id,
            KBEdge.origin == "manual"
        ).all()

        backlinks = []
        for edge in edges:
            source_msg = db.query(Message).filter(Message.id == edge.source_id).first()
            if source_msg:
                backlinks.append({
                    "id": str(edge.source_id),
                    "content": source_msg.content[:200],
                    "created_at": source_msg.created_at.isoformat() if source_msg.created_at else None,
                })

        backlinks.sort(key=lambda b: b["created_at"] or "", reverse=True)
        return backlinks

    def _attach_classifications(self, db: Session, node_list: List[Dict]) -> None:
        """
        Enrich ego-graph nodes with classification summary/intent/tags.

        One aggregated query for all nodes (not per-node) so the hover cards in
        the frontend get real summaries without extra round-trips.
        """
        if not node_list:
            return

        try:
            ids = [UUID(n["id"]) for n in node_list]
            rows = (
                db.query(
                    Classification.message_id,
                    Classification.summary,
                    Classification.intent,
                    Classification.created_at,
                    func.array_agg(func.distinct(ClassificationTag.tag)).label("tags"),
                )
                .outerjoin(
                    ClassificationTag,
                    ClassificationTag.classification_id == Classification.id,
                )
                .filter(Classification.message_id.in_(ids))
                .group_by(
                    Classification.message_id,
                    Classification.summary,
                    Classification.intent,
                    Classification.created_at,
                )
                .order_by(Classification.message_id, Classification.created_at.desc())
                .all()
            )
        except Exception as e:
            # Enrichment is best-effort: the graph still renders without it.
            print(f"⚠️ Ego-graph classification enrichment failed: {e}")
            rows = []

        newest_by_msg: Dict[str, object] = {}
        for row in rows:
            newest_by_msg.setdefault(str(row.message_id), row)

        for node in node_list:
            row = newest_by_msg.get(node["id"])
            tags = [t for t in (row.tags or []) if t and t != "error"] if row else []
            node["summary"] = row.summary if row else None
            node["intent"] = row.intent if row else None
            node["tags"] = tags[:6]


# A note whose edge build fails this often is skipped until the next restart.
EDGE_QUEUE_MAX_FAILURES = 3


def get_pending_edge_message_ids(db: Session, limit: int = 100, skip_ids=()) -> List[UUID]:
    """Embedded user notes with no kb_edge_update_log row: the edge queue.

    skip_ids are dropped before LIMIT, so notes that keep failing cannot starve the rest.
    """
    return [row[0] for row in db.execute(text("""
        SELECT m.id FROM messages m
        LEFT JOIN kb_edge_update_log l ON l.message_id = m.id
        WHERE m.role = 'user' AND m.embedding IS NOT NULL AND l.message_id IS NULL
          AND m.id::text != ALL(:skip)
        ORDER BY m.created_at DESC, m.id
        LIMIT :limit
    """), {"limit": limit, "skip": list(skip_ids)})]


def build_pending_edges(db: Session, builder: "KBEdgeBuilder", failures: Dict[str, int], limit: int = 100) -> int:
    """One pass over the edge queue; returns how many notes got their edges built.

    One note per call, so a failing note costs only itself; failures counts attempts per id.
    """
    skip = [i for i, n in failures.items() if n >= EDGE_QUEUE_MAX_FAILURES]
    built = 0
    for message_id in get_pending_edge_message_ids(db, limit=limit, skip_ids=skip):
        try:
            builder.build_edges_incremental(db, message_ids=[message_id])
            failures.pop(str(message_id), None)
            built += 1
        except Exception as e:
            db.rollback()
            failures[str(message_id)] = failures.get(str(message_id), 0) + 1
            print(f"⚠️  Edge build failed for {message_id} "
                  f"(attempt {failures[str(message_id)]}/{EDGE_QUEUE_MAX_FAILURES}): {e}")
    return built


async def build_edges_batch(
    message_ids: Optional[List[UUID]] = None,
    force: bool = False,
    k: int = 12
):
    """
    Convenience function to build edges in batch.

    Usage:
        await build_edges_batch()  # Process all unprocessed
        await build_edges_batch(force=True)  # Rebuild all
        await build_edges_batch(message_ids=[uuid1, uuid2])  # Specific messages
    """
    def build():
        db = next(get_db())
        try:
            return KBEdgeBuilder(k=k).build_edges_incremental(db, message_ids, force)
        finally:
            db.close()

    # Blocking DB work and row locks: in a thread, never on the event loop.
    return await asyncio.to_thread(build)


if __name__ == "__main__":
    # CLI usage for batch processing
    import sys

    async def main():
        if len(sys.argv) > 1 and sys.argv[1] == "--force":
            print("🔄 Force rebuilding all edges...")
            stats = await build_edges_batch(force=True)
        else:
            print("🔄 Building edges for unprocessed messages...")
            stats = await build_edges_batch()

        print(f"\n📊 Final Stats:")
        print(f"  Messages: {stats['messages_processed']}")
        print(f"  Edges Created: {stats['edges_created']}")
        print(f"  Edges Updated: {stats['edges_updated']}")
        print(f"  Total Time: {stats['total_time_ms']}ms")
        print(f"  Avg per Message: {stats['avg_time_per_message_ms']}ms")

    asyncio.run(main())
