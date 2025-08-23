# Dynamic Clustering System - speichere als: api/apps/dynamic_clustering.py

import asyncio
import json
import uuid
from collections import Counter
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from apps.ai_clustering import AIClusteringPipeline
from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.http.models import Distance, PointStruct, VectorParams
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sqlalchemy import create_engine, text


class DynamicClusteringSystem:
    """
    Automatisches Clustering-System das sich bei neuen Daten anpasst
    """

    def __init__(
        self,
        db_url: str = "postgresql://agent:secret@postgres:5432/agentic",
        qdrant_url: str = "http://qdrant:6333",
    ):

        self.engine = create_engine(db_url)
        self.qdrant_client = QdrantClient(url=qdrant_url)
        self.collection_name = "agentic_dynamic_knowledge"

        # Clustering state
        self.last_update = None
        self.current_clusters = {}
        self.vectorizer = None

        # Thresholds für Re-clustering
        self.min_new_messages = 5  # Re-cluster bei 5+ neuen Messages
        self.min_new_tags = 3  # Re-cluster bei 3+ neuen Tags

    async def check_for_updates(self):
        """
        Prüfe ob neue Daten seit letztem Clustering vorhanden sind
        """
        with self.engine.connect() as conn:
            # Letzte Message Zeit
            latest_message = conn.execute(
                text(
                    """
                SELECT MAX(created_at) FROM messages WHERE role = 'user'
            """
                )
            ).scalar()

            # Wenn noch nie geclustert wurde
            if self.last_update is None:
                return True, "Initial clustering needed"

            # Neue Messages seit letztem Update
            new_messages = conn.execute(
                text(
                    """
                SELECT COUNT(*) FROM messages 
                WHERE role = 'user' AND created_at > %s
            """
                ),
                (self.last_update,),
            ).scalar()

            # Neue Tags seit letztem Update
            new_tags = conn.execute(
                text(
                    """
                SELECT COUNT(DISTINCT ct.tag) FROM classification_tags ct
                JOIN classifications c ON ct.classification_id = c.id
                JOIN messages m ON c.message_id = m.id
                WHERE m.created_at > %s AND ct.tag != 'error'
            """
                ),
                (self.last_update,),
            ).scalar()

            print(
                f"Since last update: {new_messages} new messages, {new_tags} new unique tags"
            )

            # Entscheide ob Re-clustering nötig
            needs_update = (
                new_messages >= self.min_new_messages or new_tags >= self.min_new_tags
            )

            reason = f"{new_messages} new messages, {new_tags} new tags"
            return needs_update, reason

    async def intelligent_clustering(self):
        """
        Intelligentes Clustering das sich an Datengröße anpasst
        """
        print("🧠 Running intelligent clustering...")

        await self.load_current_data()
        unique_tags_list = self.tags_df["tag"].unique().tolist()

        # Hybrid approach: TF-IDF + AI refinement
        if len(unique_tags_list) > 100:
            print("🤖 Large dataset - using AI clustering pipeline")
            ai_pipeline = AIClusteringPipeline()
            self.current_clusters = await ai_pipeline.intelligent_clustering(
                unique_tags_list
            )
        else:
            print("📊 Small dataset - using enhanced traditional clustering")
            self.current_clusters = await self.enhanced_traditional_clustering(
                unique_tags_list
            )

        await self.update_qdrant_collection()
        message_count = len(self.messages_df)

        # # Adaptive Cluster-Anzahl
        if unique_tags <= 10:
            n_clusters = min(3, unique_tags)
        elif unique_tags <= 30:
            n_clusters = min(6, unique_tags // 4)
        elif unique_tags <= 50:
            n_clusters = min(8, unique_tags // 5)
        else:
            n_clusters = min(250, max(8, unique_tags // 3))

        # Minimum 2 clusters
        n_clusters = max(2, n_clusters)

        print(f"📊 Data: {message_count} messages, {unique_tags} unique tags")
        print(f"🎯 Using {n_clusters} clusters")

        # Setup vectorizer basierend auf Datenmenge
        max_features = min(1500, max(500, message_count * 10))

        self.vectorizer = TfidfVectorizer(
            max_features=max_features,
            stop_words="english",
            ngram_range=(1, 2),
            min_df=1,
            max_df=0.9,
            lowercase=True,
        )

        # Clustering mit aktuellen Daten
        unique_tags_list = self.tags_df["tag"].unique().tolist()

        if len(unique_tags_list) >= n_clusters:
            tag_vectors = self.vectorizer.fit_transform(unique_tags_list)

            kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
            cluster_labels = kmeans.fit_predict(tag_vectors)

            # Speichere neue Cluster (convert numpy types to native Python)
            self.current_clusters = {}
            for tag, cluster_id in zip(unique_tags_list, cluster_labels):
                # Convert numpy.int32 to regular Python int
                cluster_id = int(cluster_id)
                if cluster_id not in self.current_clusters:
                    self.current_clusters[cluster_id] = []
                self.current_clusters[cluster_id].append(tag)

            # Update Qdrant mit neuen Vectors
            await self.update_qdrant_collection()

            # Speichere Clustering-State
            self.last_update = datetime.utcnow()
            await self.save_clustering_state()

            print(f"✅ Created {len(self.current_clusters)} clusters")
            self.print_cluster_summary()

        else:
            print(
                f"⚠️  Not enough tags ({len(unique_tags_list)}) for {n_clusters} clusters"
            )

        return self.current_clusters

    async def load_current_data(self):
        """Load all current data from database"""
        with self.engine.connect() as conn:
            # Messages
            messages_query = """
            SELECT id, conversation_id, role, content, message_type, created_at
            FROM messages 
            WHERE role = 'user' AND content IS NOT NULL AND LENGTH(content) > 10
            ORDER BY created_at DESC
            """
            self.messages_df = pd.read_sql(messages_query, conn)

            # Clean data
            self.messages_df = self.messages_df[
                ~self.messages_df["content"].str.contains(
                    "Willkommen! Teilen Sie", na=False
                )
            ]
            self.messages_df = self.messages_df.drop_duplicates(
                subset=["content"], keep="first"
            )

            # Tags
            tags_query = """
            SELECT 
                ct.tag,
                c.message_id,
                m.conversation_id,
                m.content as message_content
            FROM classification_tags ct
            JOIN classifications c ON ct.classification_id = c.id
            JOIN messages m ON c.message_id = m.id
            WHERE ct.tag != 'error'
            """
            self.tags_df = pd.read_sql(tags_query, conn)

    async def update_qdrant_collection(self):
        """Update Qdrant collection mit neuen Clustern"""
        print("🔄 Updating Qdrant collection...")

        try:
            # Delete existing collection
            collections = self.qdrant_client.get_collections()
            if any(c.name == self.collection_name for c in collections.collections):
                self.qdrant_client.delete_collection(self.collection_name)

            # Create new collection
            vector_dim = self.vectorizer.transform(["test"]).shape[1]
            self.qdrant_client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=vector_dim, distance=Distance.COSINE),
            )

            # Store all current data with cluster info
            await self.store_clustered_data()

        except Exception as e:
            print(f"Qdrant update error: {e}")

    async def store_clustered_data(self):
        """Store data in Qdrant mit Cluster-Informationen"""
        points = []

        # Store messages with their cluster info
        message_texts = self.messages_df["content"].tolist()
        if message_texts:
            message_vectors = self.vectorizer.transform(message_texts)

            for i, (_, message) in enumerate(self.messages_df.iterrows()):
                # Get tags and their clusters for this message
                message_tags = self.tags_df[
                    self.tags_df["message_id"] == message["id"]
                ]["tag"].tolist()

                # Find which clusters these tags belong to
                message_clusters = []
                for tag in message_tags:
                    for cluster_id, cluster_tags in self.current_clusters.items():
                        if tag in cluster_tags:
                            message_clusters.append(int(cluster_id))  # Ensure int type

                message_clusters = list(set(message_clusters))  # Remove duplicates

                vector = message_vectors[i].toarray().flatten()

                point = PointStruct(
                    id=str(message["id"]),
                    vector=vector.tolist(),
                    payload={
                        "content": message["content"],
                        "conversation_id": str(message["conversation_id"]),
                        "tags": message_tags,
                        "clusters": message_clusters,
                        "cluster_count": len(message_clusters),
                        "type": "message",
                        "updated_at": datetime.utcnow().isoformat(),
                    },
                )
                points.append(point)

        # Store tags with cluster info
        for cluster_id, cluster_tags in self.current_clusters.items():
            for tag in cluster_tags:
                tag_usage = len(self.tags_df[self.tags_df["tag"] == tag])

                # Get tag vector
                tag_vector = self.vectorizer.transform([tag]).toarray().flatten()

                # Ensure cluster_id is int for UUID generation
                cluster_id_int = int(cluster_id)
                tag_id = str(
                    uuid.uuid5(uuid.NAMESPACE_DNS, f"tag_{tag}_{cluster_id_int}")
                )

                point = PointStruct(
                    id=tag_id,
                    vector=tag_vector.tolist(),
                    payload={
                        "tag": tag,
                        "cluster_id": cluster_id_int,  # Use int
                        "cluster_size": len(cluster_tags),
                        "usage_count": int(tag_usage),  # Ensure int
                        "cluster_tags": cluster_tags,
                        "type": "tag",
                        "updated_at": datetime.utcnow().isoformat(),
                    },
                )
                points.append(point)

        # Upload to Qdrant
        if points:
            batch_size = 50
            for i in range(0, len(points), batch_size):
                batch_points = points[i : i + batch_size]
                self.qdrant_client.upsert(
                    collection_name=self.collection_name, points=batch_points
                )

            print(f"✅ Stored {len(points)} points in Qdrant")

    def print_cluster_summary(self):
        """Print summary of current clusters"""
        print(f"\n🏷️  DYNAMIC CLUSTER SUMMARY")
        print("=" * 50)

        for cluster_id, tags in self.current_clusters.items():
            # Calculate cluster statistics
            usage_stats = []
            for tag in tags:
                usage = len(self.tags_df[self.tags_df["tag"] == tag])
                usage_stats.append(usage)

            total_usage = sum(usage_stats)
            avg_usage = total_usage / len(tags) if tags else 0

            print(f"\n📁 Cluster {cluster_id}: {len(tags)} tags")
            print(f"   Total usage: {total_usage}, Avg: {avg_usage:.1f}")

            # Show top tags
            tag_usage_pairs = list(zip(tags, usage_stats))
            tag_usage_pairs.sort(key=lambda x: x[1], reverse=True)

            top_tags = [f"{tag}({usage})" for tag, usage in tag_usage_pairs[:5]]
            print(f"   Top tags: {', '.join(top_tags)}")

    async def save_clustering_state(self):
        """Save clustering state to database for persistence"""
        # Convert all numpy types to native Python types for JSON serialization
        serializable_clusters = {}
        for cluster_id, tags in self.current_clusters.items():
            serializable_clusters[str(int(cluster_id))] = tags

        clustering_state = {
            "last_update": self.last_update.isoformat(),
            "clusters": serializable_clusters,
            "cluster_count": int(len(self.current_clusters)),
            "total_tags": int(
                sum(len(tags) for tags in self.current_clusters.values())
            ),
        }

        # Save to a simple JSON file for now
        # You could also save this to a database table
        with open("/tmp/clustering_state.json", "w") as f:
            json.dump(clustering_state, f, indent=2)

        print(f"💾 Saved clustering state: {len(self.current_clusters)} clusters")

    async def smart_search_with_clusters(self, query: str, limit: int = 10):
        """Search that considers cluster information"""
        print(f"\n🔍 Smart cluster-aware search: '{query}'")

        if not self.vectorizer:
            print("No vectorizer available - run clustering first")
            return []

        # Create query vector
        query_vector = self.vectorizer.transform([query]).toarray().flatten()

        # Search in Qdrant
        try:
            search_results = self.qdrant_client.search(
                collection_name=self.collection_name,
                query_vector=query_vector.tolist(),
                limit=limit,
                with_payload=True,
            )

            results = []
            for i, result in enumerate(search_results):
                payload = result.payload

                result_data = {
                    "rank": i + 1,
                    "score": result.score,
                    "type": payload.get("type"),
                    "content": payload.get("content", payload.get("tag", "")),
                    "tags": payload.get("tags", []),
                    "clusters": payload.get("clusters", [payload.get("cluster_id")]),
                    "cluster_info": payload.get("cluster_tags", []),
                }
                results.append(result_data)

                print(
                    f"   {i+1}. Score: {result.score:.3f} | Type: {result_data['type']}"
                )
                if payload.get("type") == "message":
                    print(f"      Content: {payload.get('content', '')[:80]}...")
                    print(f"      Tags: {', '.join(payload.get('tags', [])[:3])}")
                    print(f"      Clusters: {payload.get('clusters', [])}")
                elif payload.get("type") == "tag":
                    print(
                        f"      Tag: {payload.get('tag')} (Cluster {payload.get('cluster_id')})"
                    )
                    print(
                        f"      Cluster: {', '.join(payload.get('cluster_tags', [])[:4])}"
                    )
                print()

            return results

        except Exception as e:
            print(f"Search error: {e}")
            return []

    async def auto_update_system(self):
        """
        Hauptfunktion: Prüfe auf Updates und clustere bei Bedarf neu
        """
        print("🔄 DYNAMIC CLUSTERING AUTO-UPDATE")
        print("=" * 50)

        # Check if update needed
        needs_update, reason = await self.check_for_updates()

        if needs_update:
            print(f"🚀 Update needed: {reason}")
            await self.intelligent_clustering()

            return {
                "updated": True,
                "reason": reason,
                "clusters": self.current_clusters,
                "timestamp": datetime.utcnow().isoformat(),
            }
        else:
            print("✅ No update needed - clusters are current")
            return {
                "updated": False,
                "reason": reason,
                "last_update": (
                    self.last_update.isoformat() if self.last_update else None
                ),
            }


# Usage functions
async def auto_cluster_update():
    """Auto-update clustering basierend auf neuen Daten"""
    system = DynamicClusteringSystem()
    return await system.auto_update_system()


async def search_with_clusters(query: str, limit: int = 10):
    """Search mit Cluster-Kontext"""
    system = DynamicClusteringSystem()
    # Load current state first
    await system.intelligent_clustering()
    return await system.smart_search_with_clusters(query, limit)


# Test
async def main():
    system = DynamicClusteringSystem()

    # Force initial clustering
    system.last_update = None
    result = await system.auto_update_system()

    # Test search
    if result["updated"]:
        print("\n" + "=" * 50)
        print("TESTING CLUSTER-AWARE SEARCH")
        print("=" * 50)

        test_queries = ["Gedanken", "Restaurant", "Software"]
        for query in test_queries:
            await system.smart_search_with_clusters(query, limit=3)

    return result


# asyncio.run(main())
