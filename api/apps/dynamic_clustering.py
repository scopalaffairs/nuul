# Dynamic Clustering System - Complete Fixed Version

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
    Verhindert Mega-Cluster durch intelligente AI-Pipeline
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
        self.messages_df = None
        self.tags_df = None

        # Thresholds für Re-clustering
        self.min_new_messages = 5
        self.min_new_tags = 3

    async def check_for_updates(self):
        """
        Prüfe ob neue Daten seit letztem Clustering vorhanden sind
        """
        with self.engine.connect() as conn:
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
            if not self.messages_df.empty:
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

    async def intelligent_clustering(self):
        """
        Intelligentes Clustering das Mega-Cluster verhindert
        """
        print("🧠 Running intelligent clustering...")

        # Load data first
        await self.load_current_data()

        if self.tags_df is None or len(self.tags_df) == 0:
            print("⚠️ No tags data available")
            return {}

        unique_tags_list = self.tags_df["tag"].unique().tolist()
        unique_tags_count = len(unique_tags_list)
        message_count = len(self.messages_df) if self.messages_df is not None else 0

        print(f"📊 Data: {message_count} messages, {unique_tags_count} unique tags")

        if unique_tags_count < 2:
            print("⚠️ Not enough unique tags for clustering")
            return {}

        # Choose clustering approach - ALWAYS use AI pipeline for better results
        if unique_tags_count > 50:  # Lower threshold for AI pipeline
            print("🤖 Using AI clustering pipeline to prevent mega-clusters")
            ai_pipeline = AIClusteringPipeline()
            self.current_clusters = await ai_pipeline.intelligent_clustering(
                unique_tags_list
            )
            # Use the vectorizer from AI pipeline
            self.vectorizer = ai_pipeline.vectorizer
        else:
            print("📊 Small dataset - using enhanced traditional clustering")
            self.current_clusters = await self.enhanced_traditional_clustering(
                unique_tags_list
            )

        if self.current_clusters:
            # Update Qdrant with new clusters
            await self.update_qdrant_collection()

            # Update timestamp and save state
            self.last_update = datetime.utcnow()
            await self.save_clustering_state()

            print(f"✅ Created {len(self.current_clusters)} clusters")
            self.print_cluster_summary()
        else:
            print("❌ Clustering failed - no clusters created")

        return self.current_clusters

    async def enhanced_traditional_clustering(self, unique_tags_list):
        """
        Enhanced traditional clustering for smaller datasets with mega-cluster prevention
        """
        print("📊 Running enhanced traditional clustering...")

        if len(unique_tags_list) < 2:
            return {0: unique_tags_list}

        # Calculate optimal clusters to prevent mega-clusters
        n_clusters = self.calculate_optimal_clusters(len(unique_tags_list))

        # Setup vectorizer with optimized parameters
        max_features = min(1500, max(500, len(self.messages_df) * 10))

        self.vectorizer = TfidfVectorizer(
            max_features=max_features,
            stop_words="english",
            ngram_range=(1, 2),
            min_df=1,
            max_df=0.8,  # Prevent common terms from dominating
            lowercase=True,
            norm="l2",
        )

        # Create tag vectors
        tag_vectors = self.vectorizer.fit_transform(unique_tags_list)

        # Try multiple clustering attempts to find best distribution
        best_clusters = None
        best_max_size = float("inf")

        for attempt in range(3):
            try:
                kmeans = KMeans(
                    n_clusters=n_clusters,
                    random_state=42 + attempt,
                    n_init=15,
                    max_iter=300,
                )
                cluster_labels = kmeans.fit_predict(tag_vectors)

                # Create cluster dictionary
                clusters = {}
                for tag, cluster_id in zip(unique_tags_list, cluster_labels):
                    cluster_id = int(cluster_id)
                    if cluster_id not in clusters:
                        clusters[cluster_id] = []
                    clusters[cluster_id].append(tag)

                # Check for mega-clusters
                max_cluster_size = max(len(tags) for tags in clusters.values())

                print(
                    f"   Attempt {attempt + 1}: max cluster size = {max_cluster_size}"
                )

                if max_cluster_size < best_max_size:
                    best_clusters = clusters
                    best_max_size = max_cluster_size

            except Exception as e:
                print(f"   Clustering attempt {attempt + 1} failed: {e}")

        if best_clusters is None:
            # Fallback: distribute evenly
            print("⚠️ All clustering attempts failed, using even distribution")
            best_clusters = {}
            for i, tag in enumerate(unique_tags_list):
                cluster_id = i % n_clusters
                if cluster_id not in best_clusters:
                    best_clusters[cluster_id] = []
                best_clusters[cluster_id].append(tag)

        # Final check: break up any remaining mega-clusters
        best_clusters = self.force_break_mega_clusters(best_clusters, max_size=50)

        print(
            f"✅ Enhanced traditional clustering: {len(best_clusters)} clusters, "
            f"max size: {max(len(tags) for tags in best_clusters.values())}"
        )

        return best_clusters

    def calculate_optimal_clusters(self, unique_tags_count):
        """
        Calculate optimal number of clusters to prevent mega-clusters
        """
        if unique_tags_count <= 10:
            n_clusters = min(5, max(2, unique_tags_count // 2))
        elif unique_tags_count <= 50:
            n_clusters = min(10, max(3, unique_tags_count // 3))
        elif unique_tags_count <= 200:
            n_clusters = min(20, max(8, unique_tags_count // 4))
        else:
            n_clusters = min(30, max(15, unique_tags_count // 5))

        n_clusters = max(2, min(n_clusters, unique_tags_count))
        print(
            f"📊 Optimal clusters calculated: {n_clusters} for {unique_tags_count} tags"
        )
        return n_clusters

    def force_break_mega_clusters(self, clusters, max_size=50):
        """
        Force break any clusters that are still too large
        """
        new_clusters = {}
        next_id = 0

        for cluster_id, tags in clusters.items():
            if len(tags) <= max_size:
                new_clusters[next_id] = tags
                next_id += 1
            else:
                print(f"🔨 Force breaking mega-cluster with {len(tags)} tags")
                # Split into chunks
                chunk_size = max_size
                for i in range(0, len(tags), chunk_size):
                    chunk = tags[i : i + chunk_size]
                    new_clusters[next_id] = chunk
                    next_id += 1

        return new_clusters

    async def update_qdrant_collection(self):
        """Update Qdrant collection mit neuen Clustern"""
        print("🔄 Updating Qdrant collection...")

        if not self.vectorizer:
            print("❌ No vectorizer available")
            return

        try:
            # Delete existing collection if it exists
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
        if self.messages_df is not None and len(self.messages_df) > 0:
            message_texts = self.messages_df["content"].tolist()
            if message_texts:
                try:
                    message_vectors = self.vectorizer.transform(message_texts)

                    for i, (_, message) in enumerate(self.messages_df.iterrows()):
                        # Get tags and their clusters for this message
                        message_tags = self.tags_df[
                            self.tags_df["message_id"] == message["id"]
                        ]["tag"].tolist()

                        # Find which clusters these tags belong to
                        message_clusters = []
                        for tag in message_tags:
                            for (
                                cluster_id,
                                cluster_tags,
                            ) in self.current_clusters.items():
                                if tag in cluster_tags:
                                    message_clusters.append(int(cluster_id))

                        message_clusters = list(set(message_clusters))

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
                except Exception as e:
                    print(f"Error processing messages for Qdrant: {e}")

        # Store tags with cluster info
        try:
            for cluster_id, cluster_tags in self.current_clusters.items():
                for tag in cluster_tags:
                    tag_usage = len(self.tags_df[self.tags_df["tag"] == tag])

                    # Get tag vector
                    tag_vector = self.vectorizer.transform([tag]).toarray().flatten()

                    cluster_id_int = int(cluster_id)
                    tag_id = str(
                        uuid.uuid5(uuid.NAMESPACE_DNS, f"tag_{tag}_{cluster_id_int}")
                    )

                    point = PointStruct(
                        id=tag_id,
                        vector=tag_vector.tolist(),
                        payload={
                            "tag": tag,
                            "cluster_id": cluster_id_int,
                            "cluster_size": len(cluster_tags),
                            "usage_count": int(tag_usage),
                            "cluster_tags": cluster_tags,
                            "type": "tag",
                            "updated_at": datetime.utcnow().isoformat(),
                        },
                    )
                    points.append(point)
        except Exception as e:
            print(f"Error processing tags for Qdrant: {e}")

        # Upload to Qdrant in batches
        if points:
            try:
                batch_size = 50
                for i in range(0, len(points), batch_size):
                    batch_points = points[i : i + batch_size]
                    self.qdrant_client.upsert(
                        collection_name=self.collection_name, points=batch_points
                    )

                print(f"✅ Stored {len(points)} points in Qdrant")
            except Exception as e:
                print(f"Error uploading to Qdrant: {e}")

    def print_cluster_summary(self):
        """Print summary of current clusters with mega-cluster detection"""
        print(f"\n🏷️  DYNAMIC CLUSTER SUMMARY")
        print("=" * 50)

        cluster_sizes = []
        mega_clusters = []

        for cluster_id, tags in self.current_clusters.items():
            cluster_size = len(tags)
            cluster_sizes.append(cluster_size)

            if cluster_size > 100:  # Flag potential mega-clusters
                mega_clusters.append((cluster_id, cluster_size))

            # Calculate cluster statistics
            usage_stats = []
            for tag in tags:
                usage = len(self.tags_df[self.tags_df["tag"] == tag])
                usage_stats.append(usage)

            total_usage = sum(usage_stats)
            avg_usage = total_usage / len(tags) if tags else 0

            # Color coding for cluster sizes
            if cluster_size > 100:
                size_indicator = "🚨 MEGA"
            elif cluster_size > 50:
                size_indicator = "⚠️  LARGE"
            elif cluster_size > 20:
                size_indicator = "📦 MEDIUM"
            else:
                size_indicator = "📁 SMALL"

            print(f"\n{size_indicator} Cluster {cluster_id}: {cluster_size} tags")
            print(f"   Total usage: {total_usage}, Avg: {avg_usage:.1f}")

            # Show top tags
            tag_usage_pairs = list(zip(tags, usage_stats))
            tag_usage_pairs.sort(key=lambda x: x[1], reverse=True)

            top_tags = [f"{tag}({usage})" for tag, usage in tag_usage_pairs[:5]]
            print(f"   Top tags: {', '.join(top_tags)}")

        # Summary statistics
        print(f"\n📈 CLUSTER STATISTICS:")
        print(f"   Total clusters: {len(self.current_clusters)}")
        print(f"   Average cluster size: {np.mean(cluster_sizes):.1f}")
        print(f"   Max cluster size: {max(cluster_sizes) if cluster_sizes else 0}")
        print(f"   Min cluster size: {min(cluster_sizes) if cluster_sizes else 0}")

        if mega_clusters:
            print(f"   🚨 MEGA-CLUSTERS DETECTED: {len(mega_clusters)}")
            for cluster_id, size in mega_clusters:
                print(f"      Cluster {cluster_id}: {size} tags")
        else:
            print(f"   ✅ No mega-clusters detected!")

    async def save_clustering_state(self):
        """Save clustering state with additional metadata"""
        serializable_clusters = {}
        for cluster_id, tags in self.current_clusters.items():
            serializable_clusters[str(int(cluster_id))] = tags

        # Calculate cluster statistics
        cluster_sizes = [len(tags) for tags in self.current_clusters.values()]

        clustering_state = {
            "last_update": self.last_update.isoformat() if self.last_update else None,
            "clusters": serializable_clusters,
            "cluster_count": int(len(self.current_clusters)),
            "total_tags": int(
                sum(len(tags) for tags in self.current_clusters.values())
            ),
            "max_cluster_size": int(max(cluster_sizes)) if cluster_sizes else 0,
            "avg_cluster_size": float(np.mean(cluster_sizes)) if cluster_sizes else 0,
            "mega_clusters_count": int(sum(1 for size in cluster_sizes if size > 100)),
            "clustering_quality": (
                "good"
                if not any(size > 100 for size in cluster_sizes)
                else "needs_attention"
            ),
        }

        try:
            with open("/tmp/clustering_state.json", "w") as f:
                json.dump(clustering_state, f, indent=2)
            print(
                f"💾 Saved clustering state: {len(self.current_clusters)} clusters, "
                f"quality: {clustering_state['clustering_quality']}"
            )
        except Exception as e:
            print(f"⚠️ Could not save clustering state: {e}")

    async def smart_search_with_clusters(self, query: str, limit: int = 10):
        """Search that considers cluster information"""
        print(f"\n🔍 Smart cluster-aware search: '{query}'")

        if not self.vectorizer:
            print("No vectorizer available - run clustering first")
            return []

        # Create query vector
        try:
            query_vector = self.vectorizer.transform([query]).toarray().flatten()
        except Exception as e:
            print(f"Error creating query vector: {e}")
            return []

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
            clusters = await self.intelligent_clustering()

            # Calculate quality metrics
            if clusters:
                cluster_sizes = [len(tags) for tags in clusters.values()]
                quality_score = (
                    "excellent"
                    if max(cluster_sizes) <= 25
                    else (
                        "good"
                        if max(cluster_sizes) <= 50
                        else "fair" if max(cluster_sizes) <= 100 else "poor"
                    )
                )
            else:
                quality_score = "failed"

            return {
                "updated": True,
                "reason": reason,
                "clusters": clusters,
                "cluster_count": len(clusters),
                "max_cluster_size": (
                    max([len(tags) for tags in clusters.values()]) if clusters else 0
                ),
                "quality_score": quality_score,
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

    async def analyze_clustering_health(self):
        """
        Analyze the health of current clustering and suggest improvements
        """
        if not self.current_clusters:
            return {
                "status": "no_clusters",
                "message": "No clusters available for analysis",
            }

        cluster_sizes = [len(tags) for tags in self.current_clusters.values()]

        analysis = {
            "total_clusters": len(self.current_clusters),
            "total_tags": sum(cluster_sizes),
            "avg_cluster_size": np.mean(cluster_sizes),
            "max_cluster_size": max(cluster_sizes),
            "min_cluster_size": min(cluster_sizes),
            "mega_clusters": sum(1 for size in cluster_sizes if size > 100),
            "large_clusters": sum(1 for size in cluster_sizes if 50 < size <= 100),
            "medium_clusters": sum(1 for size in cluster_sizes if 20 < size <= 50),
            "small_clusters": sum(1 for size in cluster_sizes if size <= 20),
        }

        # Health assessment
        if analysis["mega_clusters"] > 0:
            analysis["health"] = "poor"
            analysis["recommendation"] = (
                "Immediate re-clustering needed to break up mega-clusters"
            )
        elif analysis["large_clusters"] > len(self.current_clusters) * 0.3:
            analysis["health"] = "fair"
            analysis["recommendation"] = (
                "Consider re-clustering to better distribute tags"
            )
        elif analysis["max_cluster_size"] <= 50:
            analysis["health"] = "good"
            analysis["recommendation"] = "Clustering is well-balanced"
        else:
            analysis["health"] = "excellent"
            analysis["recommendation"] = "Optimal clustering achieved"

        return analysis


# Usage functions
async def auto_cluster_update():
    """Auto-update clustering basierend auf neuen Daten"""
    system = DynamicClusteringSystem()
    return await system.auto_update_system()


async def analyze_cluster_health():
    """Analyze current clustering health"""
    system = DynamicClusteringSystem()
    await system.load_current_data()
    return await system.analyze_clustering_health()


async def search_with_clusters(query: str, limit: int = 10):
    """Search mit Cluster-Kontext"""
    system = DynamicClusteringSystem()
    await system.intelligent_clustering()
    return await system.smart_search_with_clusters(query, limit)


async def force_reclustering():
    """Force complete re-clustering"""
    system = DynamicClusteringSystem()
    system.last_update = None  # Force update
    return await system.auto_update_system()


# Test function
async def main():
    """
    Test function that demonstrates the anti-mega-cluster functionality
    """
    system = DynamicClusteringSystem()

    print("🧪 TESTING DYNAMIC CLUSTERING SYSTEM")
    print("=" * 60)

    # Force initial clustering
    system.last_update = None
    result = await system.auto_update_system()

    # Analyze clustering health
    health_analysis = await system.analyze_clustering_health()
    print(f"\n📊 CLUSTERING HEALTH ANALYSIS:")
    print(f"   Status: {health_analysis.get('health', 'unknown')}")
    print(f"   Recommendation: {health_analysis.get('recommendation', 'none')}")
    print(f"   Mega-clusters: {health_analysis.get('mega_clusters', 0)}")

    # Test search if clustering was successful
    if result["updated"] and result.get("cluster_count", 0) > 0:
        print("\n" + "=" * 50)
        print("TESTING CLUSTER-AWARE SEARCH")
        print("=" * 50)

        test_queries = ["Gedanken", "Restaurant", "Software", "Health", "Travel"]
        for query in test_queries:
            await system.smart_search_with_clusters(query, limit=3)

    return result


# Uncomment to run the test
# if __name__ == "__main__":
#     result = asyncio.run(main())
#     print(f"\n🎯 FINAL RESULT: {result}")
