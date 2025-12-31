"""
Qdrant Export Service

Curates and exports high-signal content from pgvector to Qdrant.

Architecture:
- pgvector = Source of Truth (all data, background processing)
- Qdrant = Curated Semantic Space (UI search, exploration)

One-way data flow: pgvector → Qdrant (no reverse dependencies)
"""

import logging
from typing import List, Dict, Any, Optional, Literal
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session
from qdrant_client.http.models import PointStruct

from infrastructure.external_apis.qdrant_client import QdrantClientWrapper
from models import Message, Classification, ClassificationTag

logger = logging.getLogger(__name__)


@dataclass
class ExportStats:
    """Statistics for export operations."""
    collection: str
    exported_count: int
    skipped_count: int
    error_count: int
    duration_seconds: float
    timestamp: datetime


class SemanticFilter:
    """
    Defines what qualifies as "high-signal" content for Qdrant export.

    Qdrant is for exploration and UI search - only quality content.
    pgvector retains everything for completeness.
    """

    @staticmethod
    def is_high_signal_message(message: Message, classification: Optional[Classification] = None, tags: Optional[List[str]] = None) -> bool:
        """
        Determine if a message is high-signal for Qdrant.

        Criteria:
        - User messages (not system noise)
        - Substantial content (>50 chars)
        - Has classification/tags (structured)
        - Not generic greetings/acknowledgments
        """
        if not message.content:
            return False

        # Must be user message
        if message.role != "user":
            return False

        # Minimum content length
        if len(message.content.strip()) < 50:
            return False

        # Filter out generic content
        generic_patterns = [
            "willkommen",
            "hello",
            "hi",
            "ok",
            "thanks",
            "danke"
        ]
        content_lower = message.content.lower()
        if any(pattern in content_lower for pattern in generic_patterns) and len(message.content) < 100:
            return False

        # Prefer messages with classification and tags
        if classification and tags and len(tags) > 0:
            return True

        # Substantial messages without classification still qualify
        if len(message.content) > 200:
            return True

        return False

    @staticmethod
    def is_assistant_reflection(message: Message) -> bool:
        """
        Identify assistant messages that contain valuable reflections.

        For conversation_memory collection.
        """
        if message.role != "assistant":
            return False

        if not message.content or len(message.content) < 100:
            return False

        # Look for reflection indicators
        reflection_keywords = [
            "insight",
            "understanding",
            "pattern",
            "connection",
            "relationship",
            "analysis",
            "summary"
        ]

        content_lower = message.content.lower()
        return any(keyword in content_lower for keyword in reflection_keywords)


class QdrantExportService:
    """
    Service for curating and exporting content from pgvector to Qdrant.

    One-way flow: pgvector → Qdrant
    No reverse dependencies, no automatic mirroring.
    """

    def __init__(self, qdrant_client: QdrantClientWrapper, db_session: Session):
        self.qdrant = qdrant_client
        self.db = db_session
        self.filter = SemanticFilter()

    async def export_high_signal_messages(
        self,
        collection: str = "agentic_dynamic_knowledge",
        limit: Optional[int] = None,
        since: Optional[datetime] = None
    ) -> ExportStats:
        """
        Export high-signal user messages to Qdrant.

        Collection: agentic_dynamic_knowledge
        Purpose: General semantic search, exploration, UI queries

        Args:
            collection: Target Qdrant collection
            limit: Max messages to export (None = all qualifying)
            since: Only export messages created after this timestamp
        """
        start_time = datetime.now()
        exported = 0
        skipped = 0
        errors = 0

        logger.info(f"🚀 Starting high-signal message export to {collection}")

        try:
            # Query messages with embeddings (pgvector has them)
            query = self.db.query(Message).filter(
                Message.embedding.isnot(None),
                Message.role == "user"
            )

            if since:
                query = query.filter(Message.created_at >= since)

            if limit:
                query = query.limit(limit * 3)  # Over-fetch to account for filtering

            messages = query.all()
            logger.info(f"📊 Found {len(messages)} messages with embeddings")

            # Get classifications for filtering
            message_ids = [m.id for m in messages]
            classifications = {
                c.message_id: c
                for c in self.db.query(Classification).filter(
                    Classification.message_id.in_(message_ids)
                ).all()
            }

            # Get tags for each classification
            classification_ids = [c.id for c in classifications.values()]
            tags_by_classification = {}
            if classification_ids:
                tag_records = self.db.query(ClassificationTag).filter(
                    ClassificationTag.classification_id.in_(classification_ids)
                ).all()
                for tag_record in tag_records:
                    if tag_record.classification_id not in tags_by_classification:
                        tags_by_classification[tag_record.classification_id] = []
                    tags_by_classification[tag_record.classification_id].append(tag_record.tag)

            # Filter and prepare points
            points = []
            for message in messages:
                classification = classifications.get(message.id)
                tags = tags_by_classification.get(classification.id, []) if classification else []

                # Apply semantic filter
                if not self.filter.is_high_signal_message(message, classification, tags):
                    skipped += 1
                    continue

                # Convert pgvector embedding to list
                embedding = list(message.embedding) if message.embedding is not None else None
                if embedding is None:
                    skipped += 1
                    continue

                # Create Qdrant point
                point = PointStruct(
                    id=str(message.id),
                    vector=embedding,
                    payload={
                        "content": message.content,
                        "conversation_id": str(message.conversation_id),
                        "role": message.role,
                        "message_type": message.message_type,
                        "created_at": message.created_at.isoformat(),
                        "tags": tags,
                        "intent": classification.intent if classification else None,
                        "confidence": classification.confidence if classification else None,
                        "type": "high_signal_message",
                        "source": "pgvector_curated_export",
                        "export_timestamp": datetime.now().isoformat()
                    }
                )
                points.append(point)

                if limit and len(points) >= limit:
                    break

            # Batch export to Qdrant (in chunks to avoid timeout)
            if points:
                logger.info(f"📤 Exporting {len(points)} high-signal messages to Qdrant")

                # Process in batches of 500 to avoid timeouts
                batch_size = 500
                total_points = len(points)

                for i in range(0, total_points, batch_size):
                    batch = points[i:i + batch_size]
                    batch_num = i // batch_size + 1
                    total_batches = (total_points + batch_size - 1) // batch_size

                    logger.info(f"📦 Batch {batch_num}/{total_batches}: Upserting {len(batch)} points...")
                    success = await self.qdrant.upsert_points(collection, batch)

                    if success:
                        exported += len(batch)
                    else:
                        errors += len(batch)
                        logger.error(f"❌ Batch {batch_num} failed")

                if errors == 0:
                    logger.info(f"✅ Successfully exported {exported} messages")
                else:
                    logger.warning(f"⚠️  Exported {exported}, failed {errors}")
            else:
                logger.warning("⚠️  No qualifying messages found for export")

        except Exception as e:
            logger.error(f"❌ Export error: {e}")
            errors += 1

        duration = (datetime.now() - start_time).total_seconds()

        return ExportStats(
            collection=collection,
            exported_count=exported,
            skipped_count=skipped,
            error_count=errors,
            duration_seconds=duration,
            timestamp=datetime.now()
        )

    async def export_cluster_centers(
        self,
        collection: str = "production_knowledge_clusters",
        cluster_data: List[Dict[str, Any]] = None
    ) -> ExportStats:
        """
        Export cluster centers to Qdrant.

        Collection: production_knowledge_clusters
        Purpose: Topic exploration, cluster-based navigation

        Args:
            collection: Target Qdrant collection
            cluster_data: Pre-computed cluster centers with embeddings
        """
        start_time = datetime.now()
        exported = 0
        errors = 0

        logger.info(f"🎯 Exporting cluster centers to {collection}")

        try:
            if not cluster_data:
                logger.warning("⚠️  No cluster data provided")
                return ExportStats(
                    collection=collection,
                    exported_count=0,
                    skipped_count=0,
                    error_count=0,
                    duration_seconds=0,
                    timestamp=datetime.now()
                )

            points = []
            for cluster in cluster_data:
                if "embedding" not in cluster or "cluster_id" not in cluster:
                    continue

                point = PointStruct(
                    id=f"cluster_{cluster['cluster_id']}",
                    vector=cluster["embedding"],
                    payload={
                        "cluster_id": cluster["cluster_id"],
                        "cluster_label": cluster.get("label", f"Cluster {cluster['cluster_id']}"),
                        "size": cluster.get("size", 0),
                        "top_terms": cluster.get("top_terms", []),
                        "representative_messages": cluster.get("representative_messages", []),
                        "type": "cluster_center",
                        "source": "clustering_analysis",
                        "export_timestamp": datetime.now().isoformat()
                    }
                )
                points.append(point)

            if points:
                success = await self.qdrant.upsert_points(collection, points)
                if success:
                    exported = len(points)
                    logger.info(f"✅ Exported {exported} cluster centers")
                else:
                    errors = len(points)

        except Exception as e:
            logger.error(f"❌ Cluster export error: {e}")
            errors += 1

        duration = (datetime.now() - start_time).total_seconds()

        return ExportStats(
            collection=collection,
            exported_count=exported,
            skipped_count=0,
            error_count=errors,
            duration_seconds=duration,
            timestamp=datetime.now()
        )

    async def export_assistant_reflections(
        self,
        collection: str = "conversation_memory",
        limit: Optional[int] = None
    ) -> ExportStats:
        """
        Export valuable assistant reflections to Qdrant.

        Collection: conversation_memory
        Purpose: Conversation context, assistant insights, patterns

        Args:
            collection: Target Qdrant collection
            limit: Max reflections to export
        """
        start_time = datetime.now()
        exported = 0
        skipped = 0
        errors = 0

        logger.info(f"💭 Exporting assistant reflections to {collection}")

        try:
            # Query assistant messages with embeddings
            query = self.db.query(Message).filter(
                Message.embedding.isnot(None),
                Message.role == "assistant"
            ).order_by(Message.created_at.desc())

            if limit:
                query = query.limit(limit * 2)  # Over-fetch for filtering

            messages = query.all()

            points = []
            for message in messages:
                # Apply reflection filter
                if not self.filter.is_assistant_reflection(message):
                    skipped += 1
                    continue

                embedding = list(message.embedding) if message.embedding is not None else None
                if embedding is None:
                    skipped += 1
                    continue

                point = PointStruct(
                    id=str(message.id),
                    vector=embedding,
                    payload={
                        "content": message.content,
                        "conversation_id": str(message.conversation_id),
                        "created_at": message.created_at.isoformat(),
                        "type": "assistant_reflection",
                        "source": "pgvector_curated_export",
                        "export_timestamp": datetime.now().isoformat()
                    }
                )
                points.append(point)

                if limit and len(points) >= limit:
                    break

            # Batch export to Qdrant (in chunks to avoid timeout)
            if points:
                logger.info(f"📤 Exporting {len(points)} assistant reflections to Qdrant")

                # Process in batches of 500 to avoid timeouts
                batch_size = 500
                total_points = len(points)

                for i in range(0, total_points, batch_size):
                    batch = points[i:i + batch_size]
                    batch_num = i // batch_size + 1
                    total_batches = (total_points + batch_size - 1) // batch_size

                    logger.info(f"📦 Batch {batch_num}/{total_batches}: Upserting {len(batch)} points...")
                    success = await self.qdrant.upsert_points(collection, batch)

                    if success:
                        exported += len(batch)
                    else:
                        errors += len(batch)
                        logger.error(f"❌ Batch {batch_num} failed")

                if errors == 0:
                    logger.info(f"✅ Successfully exported {exported} reflections")
                else:
                    logger.warning(f"⚠️  Exported {exported}, failed {errors}")

        except Exception as e:
            logger.error(f"❌ Reflection export error: {e}")
            errors += 1

        duration = (datetime.now() - start_time).total_seconds()

        return ExportStats(
            collection=collection,
            exported_count=exported,
            skipped_count=skipped,
            error_count=errors,
            duration_seconds=duration,
            timestamp=datetime.now()
        )

    async def export_knowledge_graph_nodes(
        self,
        collection: str = "knowledge_graph",
        nodes: List[Dict[str, Any]] = None
    ) -> ExportStats:
        """
        Export knowledge graph nodes with embeddings to Qdrant.

        Collection: knowledge_graph
        Purpose: Cross-domain concept exploration, relationship discovery

        Args:
            collection: Target Qdrant collection
            nodes: Graph nodes with embeddings and metadata
        """
        start_time = datetime.now()
        exported = 0
        errors = 0

        logger.info(f"🕸️  Exporting knowledge graph nodes to {collection}")

        try:
            if not nodes:
                logger.warning("⚠️  No graph nodes provided")
                return ExportStats(
                    collection=collection,
                    exported_count=0,
                    skipped_count=0,
                    error_count=0,
                    duration_seconds=0,
                    timestamp=datetime.now()
                )

            points = []
            for node in nodes:
                if "embedding" not in node or "node_id" not in node:
                    continue

                point = PointStruct(
                    id=str(node["node_id"]),
                    vector=node["embedding"],
                    payload={
                        "node_id": str(node["node_id"]),
                        "label": node.get("label", ""),
                        "concept": node.get("concept", ""),
                        "domain": node.get("domain", ""),
                        "connections": node.get("connections", []),
                        "importance": node.get("importance", 0.5),
                        "type": "knowledge_graph_node",
                        "source": "graph_analysis",
                        "export_timestamp": datetime.now().isoformat()
                    }
                )
                points.append(point)

            if points:
                success = await self.qdrant.upsert_points(collection, points)
                if success:
                    exported = len(points)
                    logger.info(f"✅ Exported {exported} graph nodes")
                else:
                    errors = len(points)

        except Exception as e:
            logger.error(f"❌ Graph export error: {e}")
            errors += 1

        duration = (datetime.now() - start_time).total_seconds()

        return ExportStats(
            collection=collection,
            exported_count=exported,
            skipped_count=0,
            error_count=errors,
            duration_seconds=duration,
            timestamp=datetime.now()
        )

    async def get_export_status(self) -> Dict[str, Any]:
        """
        Get current status of all Qdrant collections.

        Returns collection stats, last export info, health.
        """
        collections = [
            "agentic_dynamic_knowledge",
            "production_knowledge_clusters",
            "knowledge_graph",
            "conversation_memory"
        ]

        status = {}
        for collection_name in collections:
            try:
                info = await self.qdrant.get_collection_info(collection_name)
                status[collection_name] = {
                    "exists": info is not None,
                    "points_count": info.get("points_count", 0) if info else 0,
                    "status": info.get("status", "unknown") if info else "not_created"
                }
            except Exception as e:
                status[collection_name] = {
                    "exists": False,
                    "error": str(e)
                }

        return {
            "collections": status,
            "timestamp": datetime.now().isoformat(),
            "architecture": "pgvector → Qdrant (one-way curated export)"
        }


# Convenience functions for common exports

async def export_latest_high_signal_messages(
    qdrant_client: QdrantClientWrapper,
    db_session: Session,
    days: int = 7,
    limit: int = 1000
) -> ExportStats:
    """
    Export recent high-signal messages.

    Typical usage: Weekly/daily curation batch.
    """
    service = QdrantExportService(qdrant_client, db_session)
    since = datetime.now() - timedelta(days=days)

    return await service.export_high_signal_messages(
        collection="agentic_dynamic_knowledge",
        limit=limit,
        since=since
    )


async def refresh_all_curated_exports(
    qdrant_client: QdrantClientWrapper,
    db_session: Session
) -> Dict[str, ExportStats]:
    """
    Full refresh of all curated Qdrant collections.

    Use sparingly - typically for initial setup or major updates.
    """
    service = QdrantExportService(qdrant_client, db_session)

    results = {}

    # 1. High-signal messages
    logger.info("📊 Exporting high-signal messages...")
    results["high_signal"] = await service.export_high_signal_messages(limit=5000)

    # 2. Assistant reflections
    logger.info("💭 Exporting assistant reflections...")
    results["reflections"] = await service.export_assistant_reflections(limit=500)

    logger.info("✅ Export refresh complete")
    return results
