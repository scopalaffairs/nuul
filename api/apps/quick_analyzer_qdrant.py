# Quick Analyzer mit Qdrant - speichere als: api/apps/quick_analyzer_qdrant.py

import asyncio
import json
from collections import Counter

import numpy as np
import pandas as pd

# Qdrant imports
from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.http.models import Distance, PointStruct, VectorParams
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import create_engine, text


class QuickAnalyzerWithQdrant:
    """
    Quick TF-IDF Analyzer mit Qdrant Vector Storage
    Nutzt TF-IDF Vectors statt Sentence-Transformers
    """

    def __init__(
        self,
        db_url: str = "postgresql://agent:secret@postgres:5432/agentic",
        qdrant_url: str = "http://qdrant:6333",
    ):

        self.engine = create_engine(db_url)

        # Qdrant client
        self.qdrant_client = QdrantClient(url=qdrant_url)
        self.collection_name = "agentic_tfidf_knowledge"

        # TF-IDF Vectorizer
        self.vectorizer = TfidfVectorizer(
            max_features=1000,  # Kleinere Dimension für TF-IDF
            stop_words="english",
            ngram_range=(1, 2),
            min_df=1,
            max_df=0.9,
            lowercase=True,
        )

        # Data storage
        self.messages_df = None
        self.tags_df = None
        self.tfidf_vectors = None

    def setup_qdrant_collection(self):
        """Setup Qdrant collection für TF-IDF vectors"""
        try:
            # Check if collection exists
            collections = self.qdrant_client.get_collections()
            collection_exists = any(
                c.name == self.collection_name for c in collections.collections
            )

            if collection_exists:
                # Delete existing collection to recreate with correct dimension
                self.qdrant_client.delete_collection(self.collection_name)
                print(f"Deleted existing collection: {self.collection_name}")

            # We'll create collection after we know the TF-IDF dimension
            print(f"Will create Qdrant collection: {self.collection_name}")

        except Exception as e:
            print(f"Qdrant setup error: {e}")

    async def load_data_from_db(self):
        """Load data from PostgreSQL"""
        print("Loading data from PostgreSQL...")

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
            print(f"Before cleaning: {len(self.messages_df)} messages")

            self.messages_df = self.messages_df[
                ~self.messages_df["content"].str.contains(
                    "Willkommen! Teilen Sie", na=False
                )
            ]
            self.messages_df = self.messages_df.drop_duplicates(
                subset=["content"], keep="first"
            )

            print(f"After cleaning: {len(self.messages_df)} messages")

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

        print(f"Loaded {len(self.messages_df)} messages and {len(self.tags_df)} tags")

    def create_tfidf_vectors_and_store(self):
        """Create TF-IDF vectors and store in Qdrant"""
        if len(self.messages_df) == 0:
            print("No messages to vectorize")
            return

        print("Creating TF-IDF vectors...")

        # Create TF-IDF vectors for all messages
        message_texts = self.messages_df["content"].tolist()
        self.tfidf_vectors = self.vectorizer.fit_transform(message_texts)

        # Get vector dimension
        vector_dim = self.tfidf_vectors.shape[1]
        print(f"TF-IDF dimension: {vector_dim}")

        # Create Qdrant collection with correct dimension
        try:
            self.qdrant_client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=vector_dim, distance=Distance.COSINE),
            )
            print(f"Created Qdrant collection: {self.collection_name}")
        except Exception as e:
            print(f"Collection creation error: {e}")
            return

        # Store message vectors in Qdrant
        points = []
        for i, (_, message) in enumerate(self.messages_df.iterrows()):
            # Get tags for this message
            message_tags = self.tags_df[self.tags_df["message_id"] == message["id"]][
                "tag"
            ].tolist()

            # Convert sparse TF-IDF vector to dense
            vector = self.tfidf_vectors[i].toarray().flatten()

            point = PointStruct(
                id=str(message["id"]),
                vector=vector.tolist(),
                payload={
                    "content": message["content"],
                    "conversation_id": str(message["conversation_id"]),
                    "role": message["role"],
                    "message_type": message["message_type"],
                    "created_at": message["created_at"].isoformat(),
                    "tags": message_tags,
                    "type": "message",
                    "vector_type": "tfidf",
                },
            )
            points.append(point)

        # Batch upload to Qdrant
        if points:
            batch_size = 50
            for i in range(0, len(points), batch_size):
                batch_points = points[i : i + batch_size]
                self.qdrant_client.upsert(
                    collection_name=self.collection_name, points=batch_points
                )
                print(
                    f"Uploaded batch {i//batch_size + 1}/{(len(points)-1)//batch_size + 1}"
                )

            print(f"Stored {len(points)} TF-IDF vectors in Qdrant")

        # Also store tag vectors
        self._store_tag_vectors()

    def _store_tag_vectors(self):
        """Store tag vectors in Qdrant"""
        unique_tags = self.tags_df["tag"].unique().tolist()
        if not unique_tags:
            return

        print("Storing tag vectors...")

        # Create TF-IDF vectors for tags
        tag_vectors = self.vectorizer.transform(unique_tags)

        tag_points = []
        for i, tag in enumerate(unique_tags):
            # Usage stats
            tag_usage = len(self.tags_df[self.tags_df["tag"] == tag])
            tag_conversations = (
                self.tags_df[self.tags_df["tag"] == tag]["conversation_id"]
                .unique()
                .tolist()
            )

            # Convert sparse vector to dense
            vector = tag_vectors[i].toarray().flatten()

            # Create clean point ID (UUID-compatible)
            import uuid

            tag_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"tag_{tag}"))

            point = PointStruct(
                id=tag_id,  # Use UUID instead of string with special chars
                vector=vector.tolist(),
                payload={
                    "tag": tag,
                    "usage_count": tag_usage,
                    "conversations": [str(c) for c in tag_conversations],
                    "type": "tag",
                    "vector_type": "tfidf",
                    "original_tag": tag,  # Keep original for reference
                },
            )
            tag_points.append(point)

        self.qdrant_client.upsert(
            collection_name=self.collection_name, points=tag_points
        )
        print(f"Stored {len(tag_points)} tag vectors in Qdrant")

    def semantic_search_qdrant(
        self, query: str, limit: int = 10, score_threshold: float = 0.0
    ):
        """Search using Qdrant with TF-IDF vectors"""
        print(f"\n🔍 Qdrant TF-IDF search for: '{query}'")

        # Create TF-IDF vector for query
        query_vector = self.vectorizer.transform([query])
        query_vector_dense = query_vector.toarray().flatten()

        # Search in Qdrant
        try:
            search_results = self.qdrant_client.search(
                collection_name=self.collection_name,
                query_vector=query_vector_dense.tolist(),
                limit=limit,
                score_threshold=score_threshold,
                with_payload=True,
            )

            print(f"Found {len(search_results)} results")

            results = []
            for i, result in enumerate(search_results):
                payload = result.payload

                result_data = {
                    "rank": i + 1,
                    "score": result.score,
                    "type": payload.get("type", "unknown"),
                    "content": payload.get("content", payload.get("tag", "")),
                    "tags": payload.get("tags", []),
                    "vector_type": payload.get("vector_type", "unknown"),
                }
                results.append(result_data)

                print(f"   {i+1}. Score: {result.score:.3f}")
                if payload.get("type") == "message":
                    print(f"      Content: {payload.get('content', '')[:100]}...")
                    if payload.get("tags"):
                        print(f"      Tags: {', '.join(payload.get('tags', [])[:3])}")
                elif payload.get("type") == "tag":
                    print(f"      Tag: {payload.get('tag')}")
                    print(f"      Usage: {payload.get('usage_count', 0)} times")
                print()

            return results

        except Exception as e:
            print(f"Qdrant search error: {e}")
            return []

    def analyze_tag_clusters(self, n_clusters: int = None):
        """Tag clustering (same as before)"""
        print("Analyzing tag clusters...")

        unique_tags = self.tags_df["tag"].unique()
        if len(unique_tags) < 2:
            return {}

        if n_clusters is None:
            n_clusters = min(8, max(3, len(unique_tags) // 6))

        # Use same vectorizer as for storage
        tag_vectors = self.vectorizer.transform(unique_tags)

        kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
        cluster_labels = kmeans.fit_predict(tag_vectors)

        tag_clusters = {}
        for tag, cluster_id in zip(unique_tags, cluster_labels):
            if cluster_id not in tag_clusters:
                tag_clusters[cluster_id] = []
            tag_clusters[cluster_id].append(tag)

        # Print results
        print(f"\n🏷️  TAG CLUSTERS ({n_clusters} clusters)")
        print("=" * 50)

        for cluster_id, tags in tag_clusters.items():
            usage_stats = [
                len(self.tags_df[self.tags_df["tag"] == tag]) for tag in tags
            ]
            total_usage = sum(usage_stats)

            print(f"\nCluster {cluster_id}: {len(tags)} tags (usage: {total_usage})")

            tag_usage_pairs = list(zip(tags, usage_stats))
            tag_usage_pairs.sort(key=lambda x: x[1], reverse=True)

            top_tags = [f"{tag}({usage})" for tag, usage in tag_usage_pairs[:6]]
            print(f"Tags: {', '.join(top_tags)}")

        return tag_clusters

    async def run_full_analysis(self):
        """Run complete analysis with Qdrant storage"""
        print("🚀 Quick TF-IDF Analysis with Qdrant Storage")
        print("=" * 60)

        # 1. Load data
        await self.load_data_from_db()

        if len(self.messages_df) == 0:
            print("No data to analyze")
            return {}

        # 2. Setup Qdrant
        self.setup_qdrant_collection()

        # 3. Create and store vectors
        self.create_tfidf_vectors_and_store()

        # 4. Tag clustering
        tag_clusters = self.analyze_tag_clusters()

        # 5. Test Qdrant search
        print("\n" + "=" * 60)
        print("🔍 TESTING QDRANT TF-IDF SEARCH")
        print("=" * 60)

        if len(self.tags_df) > 0:
            popular_tags = self.tags_df["tag"].value_counts().head(3).index.tolist()
            test_queries = popular_tags[:2] + ["Software Development", "Creative Ideas"]
        else:
            test_queries = ["Software", "Ideas", "Projects"]

        search_results = {}
        for query in test_queries[:3]:
            results = self.semantic_search_qdrant(query, limit=5)
            search_results[query] = results

        print("\n" + "=" * 60)
        print("✅ ANALYSIS WITH QDRANT COMPLETE!")
        print("=" * 60)

        summary = {
            "messages": len(self.messages_df),
            "tags": len(self.tags_df),
            "unique_tags": (
                len(self.tags_df["tag"].unique()) if len(self.tags_df) > 0 else 0
            ),
            "tag_clusters": len(tag_clusters),
            "qdrant_collection": self.collection_name,
            "vector_type": "tfidf",
        }

        print("Summary:")
        for key, value in summary.items():
            print(f"  {key}: {value}")

        return {
            "tag_clusters": tag_clusters,
            "search_results": search_results,
            "summary": summary,
        }


# Usage:
async def main():
    analyzer = QuickAnalyzerWithQdrant()
    return await analyzer.run_full_analysis()


# Test: asyncio.run(main())
