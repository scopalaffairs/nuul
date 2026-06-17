import json
import uuid
from datetime import datetime

import numpy as np
import pandas as pd
from apps.ai_clustering import AIClusteringPipeline
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, PointStruct, VectorParams
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sqlalchemy import text

from models import engine as shared_engine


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
        self.engine = shared_engine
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
        Conversation-centric clustering that groups related messages and topics
        """
        print("🧠 Running conversation-centric clustering...")

        # Load data first
        await self.load_current_data()

        if self.tags_df is None or len(self.tags_df) == 0:
            print("⚠️ No tags data available")
            return {}

        unique_tags_list = self.tags_df["tag"].unique().tolist()
        unique_tags_count = len(unique_tags_list)
        message_count = len(self.messages_df) if self.messages_df is not None else 0
        conversation_count = (
            len(self.messages_df["conversation_id"].unique())
            if self.messages_df is not None
            else 0
        )

        print(
            f"📊 Data: {message_count} messages, {conversation_count} conversations, {unique_tags_count} unique tags"
        )

        if unique_tags_count < 2:
            print("⚠️ Not enough unique tags for clustering")
            return {}

        # Try conversation-centric clustering first for better navigation
        self.current_clusters = await self.conversation_aware_clustering(
            unique_tags_list
        )

        if not self.current_clusters and unique_tags_count > 30:
            print("🤖 Fallback to AI clustering pipeline")
            ai_pipeline = AIClusteringPipeline()
            self.current_clusters = await ai_pipeline.intelligent_clustering(
                unique_tags_list
            )
            self.vectorizer = ai_pipeline.vectorizer
        elif not self.current_clusters:
            print("📊 Fallback to enhanced traditional clustering")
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

    async def conversation_aware_clustering(self, unique_tags_list):
        """
        Cluster tags based on conversation co-occurrence and semantic similarity
        """
        print("🗣️ Running conversation-aware clustering...")

        if self.messages_df is None or self.tags_df is None:
            return {}

        try:
            # Build conversation-tag matrix
            conversation_tags = {}
            for _, row in self.tags_df.iterrows():
                conv_id = str(row["conversation_id"])
                tag = row["tag"]

                if conv_id not in conversation_tags:
                    conversation_tags[conv_id] = set()
                conversation_tags[conv_id].add(tag)

            # Calculate tag co-occurrence in conversations
            tag_cooccurrence = {}
            for tag in unique_tags_list:
                tag_cooccurrence[tag] = {}
                for other_tag in unique_tags_list:
                    if tag != other_tag:
                        # Count conversations where both tags appear
                        cooccur_count = 0
                        for conv_tags in conversation_tags.values():
                            if tag in conv_tags and other_tag in conv_tags:
                                cooccur_count += 1
                        tag_cooccurrence[tag][other_tag] = cooccur_count

            # Calculate optimal cluster count
            conversation_count = len(conversation_tags)
            n_clusters = self.calculate_optimal_clusters_conversation_based(
                len(unique_tags_list), conversation_count
            )

            # Group tags by high co-occurrence
            clusters = self.group_tags_by_cooccurrence(
                unique_tags_list, tag_cooccurrence, n_clusters
            )

            print(f"✅ Conversation-aware clustering: {len(clusters)} clusters")
            return clusters

        except Exception as e:
            print(f"❌ Conversation-aware clustering failed: {e}")
            return {}

    def calculate_optimal_clusters_conversation_based(
        self, unique_tags_count, conversation_count
    ):
        """
        Calculate clusters based on both tags and conversations for better navigation
        """
        if conversation_count == 0:
            return self.calculate_optimal_clusters(unique_tags_count)

        # Aim for clusters that represent conversation topics well
        base_clusters = min(conversation_count, 8)  # Max 8 for easy navigation

        # Adjust based on tag density
        if unique_tags_count > conversation_count * 3:
            # Many tags per conversation - increase clusters
            base_clusters = min(base_clusters + 2, 12)
        elif unique_tags_count < conversation_count * 1.5:
            # Few tags per conversation - decrease clusters
            base_clusters = max(base_clusters - 1, 3)

        n_clusters = max(2, min(base_clusters, unique_tags_count))

        print(
            f"📊 Conversation-based clusters: {n_clusters} for {unique_tags_count} tags, {conversation_count} conversations"
        )
        return n_clusters

    def group_tags_by_cooccurrence(
        self, unique_tags_list, tag_cooccurrence, n_clusters
    ):
        """
        Group tags based on conversation co-occurrence patterns
        """
        import random
        from collections import defaultdict

        clusters = defaultdict(list)
        assigned_tags = set()

        # Sort tags by total co-occurrence (most connected first)
        tag_connectivity = {}
        for tag in unique_tags_list:
            total_cooccur = sum(tag_cooccurrence[tag].values())
            tag_connectivity[tag] = total_cooccur

        sorted_tags = sorted(
            unique_tags_list, key=lambda x: tag_connectivity[x], reverse=True
        )

        cluster_id = 0

        # Start with most connected tags as cluster seeds
        for tag in sorted_tags[:n_clusters]:
            if tag not in assigned_tags:
                clusters[cluster_id].append(tag)
                assigned_tags.add(tag)
                cluster_id += 1

        # Assign remaining tags to clusters based on highest co-occurrence
        for tag in sorted_tags:
            if tag not in assigned_tags:
                best_cluster = 0
                best_score = 0

                for cid in range(min(n_clusters, len(clusters))):
                    cluster_tags = clusters[cid]
                    # Calculate average co-occurrence with cluster tags
                    if cluster_tags:
                        cluster_score = sum(
                            tag_cooccurrence[tag].get(ctag, 0) for ctag in cluster_tags
                        ) / len(cluster_tags)

                        if cluster_score > best_score:
                            best_score = cluster_score
                            best_cluster = cid

                clusters[best_cluster].append(tag)
                assigned_tags.add(tag)

        # Convert to regular dict
        final_clusters = {}
        for cid, tags in clusters.items():
            if tags:  # Only include non-empty clusters
                final_clusters[cid] = tags

        return final_clusters

    def calculate_optimal_clusters(self, unique_tags_count):
        """
        Calculate optimal number of clusters with conversation-centric approach
        Focuses on meaningful groupings rather than arbitrary splits
        """
        # Get conversation count to better inform clustering decisions
        conversation_count = 0
        if self.messages_df is not None:
            conversation_count = len(self.messages_df["conversation_id"].unique())

        # Base clusters on conversations and tag semantic similarity
        if unique_tags_count <= 5:
            n_clusters = min(2, unique_tags_count)
        elif unique_tags_count <= 20:
            # Small datasets: cluster around 3-7 main topics
            n_clusters = min(7, max(3, unique_tags_count // 3))
        elif unique_tags_count <= 50:
            # Medium datasets: 5-12 clusters for good navigation
            n_clusters = min(12, max(5, unique_tags_count // 4))
        elif unique_tags_count <= 100:
            # Larger datasets: limit to max 15 clusters for comprehension
            n_clusters = min(15, max(8, unique_tags_count // 6))
        else:
            # Very large datasets: cap at 20 clusters for cognitive load
            n_clusters = min(20, max(12, unique_tags_count // 8))

        # Adjust based on conversation count
        if conversation_count > 0:
            # Don't create more clusters than conversations unless necessary
            conversation_based_limit = min(conversation_count + 2, 15)
            n_clusters = min(n_clusters, conversation_based_limit)

        n_clusters = max(2, min(n_clusters, unique_tags_count))

        print(
            f"📊 Optimal clusters: {n_clusters} for {unique_tags_count} tags, "
            f"{conversation_count} conversations"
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

    async def get_dynamic_graph_nodes(
        self, center_concept=None, depth=2, min_connections=1
    ):
        """
        Generate dynamic graph nodes for conversation/message navigation
        Provides easy graph navigation with related conversations and messages
        """
        print(
            f"🌐 Generating dynamic graph nodes (depth: {depth}, center: {center_concept})"
        )

        await self.load_current_data()

        if self.messages_df is None or self.tags_df is None:
            return {"nodes": [], "edges": []}

        try:
            # Build conversation-message-tag relationships
            nodes = []
            edges = []
            node_id_map = {}

            # Create conversation nodes
            conversation_data = {}
            for _, row in self.messages_df.iterrows():
                conv_id = str(row["conversation_id"])
                if conv_id not in conversation_data:
                    # Get tags for this conversation
                    conv_tags = (
                        self.tags_df[
                            self.tags_df["conversation_id"] == row["conversation_id"]
                        ]["tag"]
                        .unique()
                        .tolist()
                    )

                    # Get message count
                    msg_count = len(
                        self.messages_df[
                            self.messages_df["conversation_id"]
                            == row["conversation_id"]
                        ]
                    )

                    conversation_data[conv_id] = {
                        "tags": conv_tags,
                        "message_count": msg_count,
                        "title": (
                            row["content"][:50] + "..."
                            if len(row["content"]) > 50
                            else row["content"]
                        ),
                    }

            # Filter conversations by relevance to center concept
            relevant_conversations = conversation_data
            if center_concept:
                relevant_conversations = {
                    conv_id: data
                    for conv_id, data in conversation_data.items()
                    if center_concept.lower() in " ".join(data["tags"]).lower()
                    or center_concept.lower() in data["title"].lower()
                }

            # Create conversation nodes
            conv_node_id = 0
            for conv_id, data in relevant_conversations.items():
                node = {
                    "id": f"conv_{conv_node_id}",
                    "type": "conversation",
                    "label": data["title"],
                    "conversation_id": conv_id,
                    "message_count": data["message_count"],
                    "tags": data["tags"][:5],  # Limit tags for UI
                    "size": min(
                        data["message_count"] * 2 + 10, 30
                    ),  # Node size based on message count
                    "cluster_ids": [],
                }

                # Find which clusters this conversation belongs to
                for cluster_id, cluster_tags in self.current_clusters.items():
                    if any(tag in cluster_tags for tag in data["tags"]):
                        node["cluster_ids"].append(int(cluster_id))

                nodes.append(node)
                node_id_map[conv_id] = f"conv_{conv_node_id}"
                conv_node_id += 1

            # Create cluster nodes (represent topic areas)
            for cluster_id, cluster_tags in self.current_clusters.items():
                if cluster_tags:  # Only non-empty clusters
                    # Calculate cluster relevance
                    cluster_relevance = 0
                    if center_concept:
                        cluster_relevance = sum(
                            1
                            for tag in cluster_tags
                            if center_concept.lower() in tag.lower()
                        )

                    # Include cluster if relevant or no center concept specified
                    if (
                        not center_concept
                        or cluster_relevance > 0
                        or len(cluster_tags) >= min_connections
                    ):
                        node = {
                            "id": f"cluster_{cluster_id}",
                            "type": "cluster",
                            "label": f"Topic: {', '.join(cluster_tags[:3])}{'...' if len(cluster_tags) > 3 else ''}",
                            "cluster_id": int(cluster_id),
                            "tags": cluster_tags[:10],  # Limit for UI
                            "tag_count": len(cluster_tags),
                            "size": min(len(cluster_tags) + 15, 40),
                            "relevance": cluster_relevance,
                        }
                        nodes.append(node)

            # Create edges between conversations and clusters
            for node in nodes:
                if node["type"] == "conversation":
                    for cluster_id in node["cluster_ids"]:
                        cluster_node_id = f"cluster_{cluster_id}"
                        if any(n["id"] == cluster_node_id for n in nodes):
                            edges.append(
                                {
                                    "source": node["id"],
                                    "target": cluster_node_id,
                                    "type": "belongs_to",
                                    "strength": 0.8,
                                }
                            )

            # Create edges between related conversations (shared tags/clusters)
            conv_nodes = [n for n in nodes if n["type"] == "conversation"]
            for i, conv1 in enumerate(conv_nodes):
                for conv2 in conv_nodes[i + 1 :]:
                    # Calculate shared tags/clusters
                    shared_tags = set(conv1["tags"]) & set(conv2["tags"])
                    shared_clusters = set(conv1["cluster_ids"]) & set(
                        conv2["cluster_ids"]
                    )

                    if shared_tags or shared_clusters:
                        strength = (len(shared_tags) + len(shared_clusters)) / 10.0
                        strength = min(strength, 1.0)

                        if strength >= 0.3:  # Only strong connections
                            edges.append(
                                {
                                    "source": conv1["id"],
                                    "target": conv2["id"],
                                    "type": "related_topic",
                                    "strength": strength,
                                    "shared_tags": list(shared_tags)[:3],
                                }
                            )

            # Limit nodes for performance (prioritize by relevance)
            if center_concept:
                nodes.sort(key=lambda x: x.get("relevance", 0), reverse=True)
            nodes = nodes[:50]  # Limit for performance

            # Filter edges to only include existing nodes
            node_ids = {n["id"] for n in nodes}
            edges = [
                e for e in edges if e["source"] in node_ids and e["target"] in node_ids
            ]

            print(
                f"✅ Generated {len(nodes)} nodes, {len(edges)} edges for graph navigation"
            )

            return {
                "nodes": nodes,
                "edges": edges,
                "center_concept": center_concept,
                "graph_stats": {
                    "conversation_nodes": len(
                        [n for n in nodes if n["type"] == "conversation"]
                    ),
                    "cluster_nodes": len([n for n in nodes if n["type"] == "cluster"]),
                    "total_edges": len(edges),
                },
            }

        except Exception as e:
            print(f"❌ Dynamic graph generation failed: {e}")
            return {"nodes": [], "edges": []}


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


async def get_conversation_graph_nodes(center_concept=None, depth=2):
    """Generate dynamic graph nodes for conversation navigation"""
    system = DynamicClusteringSystem()
    await system.intelligent_clustering()  # Ensure clusters are loaded
    return await system.get_dynamic_graph_nodes(center_concept, depth)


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
