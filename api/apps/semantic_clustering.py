# Semantic Conversation Clustering - Improved Solution
# Addresses the poor clustering results with semantic similarity

import asyncio
import json
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional

import numpy as np
import pandas as pd
from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.http.models import Distance, PointStruct, VectorParams
from sklearn.cluster import KMeans, DBSCAN
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import create_engine, text
from sentence_transformers import SentenceTransformer


class SemanticConversationClustering:
    """
    Advanced semantic clustering system focused on conversation-level grouping
    for better navigation and semantic coherence
    """

    def __init__(
        self,
        db_url: str = "postgresql://agent:secret@postgres:5432/agentic",
        qdrant_url: str = "http://qdrant:6333",
    ):
        self.engine = create_engine(db_url)
        self.qdrant_client = QdrantClient(url=qdrant_url)
        self.collection_name = "semantic_conversations"
        
        # Initialize semantic model (lightweight but effective)
        try:
            self.semantic_model = SentenceTransformer('all-MiniLM-L6-v2')
            self.use_semantic = True
            print("✅ Semantic model loaded successfully")
        except Exception as e:
            print(f"⚠️ Semantic model failed to load: {e}, using TF-IDF fallback")
            self.use_semantic = False
            
        # Clustering state
        self.conversations_df = None
        self.messages_df = None
        self.tags_df = None
        self.current_clusters = {}
        self.conversation_embeddings = None
        self.last_update = None

    async def load_conversation_data(self):
        """Load and prepare conversation-centric data"""
        with self.engine.connect() as conn:
            # Load conversations with aggregated data
            conversation_query = """
            SELECT 
                m.conversation_id,
                COUNT(DISTINCT m.id) as message_count,
                STRING_AGG(DISTINCT m.content, ' ') as full_text,
                ARRAY_AGG(DISTINCT ct.tag) FILTER (WHERE ct.tag IS NOT NULL AND ct.tag != 'error') as tags,
                MAX(m.created_at) as last_activity,
                MIN(m.created_at) as first_activity
            FROM messages m
            LEFT JOIN classifications c ON c.message_id = m.id  
            LEFT JOIN classification_tags ct ON ct.classification_id = c.id
            WHERE m.role = 'user' AND m.content IS NOT NULL AND LENGTH(m.content) > 10
            GROUP BY m.conversation_id
            HAVING COUNT(DISTINCT m.id) >= 2  -- At least 2 messages for meaningful conversations
            ORDER BY last_activity DESC
            """
            
            self.conversations_df = pd.read_sql(conversation_query, conn)
            
            if self.conversations_df.empty:
                print("⚠️ No substantial conversations found")
                return False
                
            # Clean and prepare data
            self.conversations_df['tags'] = self.conversations_df['tags'].apply(
                lambda x: [tag for tag in (x or []) if tag and tag != 'error'] if x else []
            )
            
            # Create conversation titles from first 50 chars
            self.conversations_df['title'] = self.conversations_df['full_text'].apply(
                lambda x: (x[:50] + "...") if len(x) > 50 else x
            )
            
            print(f"📊 Loaded {len(self.conversations_df)} conversations for clustering")
            return True

    def create_conversation_embeddings(self) -> np.ndarray:
        """Create semantic embeddings for conversations"""
        if not self.use_semantic:
            return self._create_tfidf_embeddings()
            
        try:
            # Prepare texts for embedding
            texts = []
            for _, conv in self.conversations_df.iterrows():
                # Combine conversation text with tags for better semantic representation
                text = conv['full_text']
                if conv['tags']:
                    tag_text = ' '.join(conv['tags'])
                    text = f"{text} {tag_text}"
                texts.append(text)
            
            print("🧠 Creating semantic embeddings...")
            embeddings = self.semantic_model.encode(texts, show_progress_bar=True)
            
            print(f"✅ Created {embeddings.shape[0]}x{embeddings.shape[1]} semantic embeddings")
            return embeddings
            
        except Exception as e:
            print(f"❌ Semantic embedding failed: {e}, falling back to TF-IDF")
            return self._create_tfidf_embeddings()

    def _create_tfidf_embeddings(self) -> np.ndarray:
        """Fallback TF-IDF embeddings"""
        texts = []
        for _, conv in self.conversations_df.iterrows():
            text = conv['full_text']
            if conv['tags']:
                text = f"{text} {' '.join(conv['tags'])}"
            texts.append(text)
            
        vectorizer = TfidfVectorizer(
            max_features=500,
            stop_words='english',
            ngram_range=(1, 2),
            min_df=1,
            max_df=0.8
        )
        
        embeddings = vectorizer.fit_transform(texts).toarray()
        print(f"✅ Created {embeddings.shape[0]}x{embeddings.shape[1]} TF-IDF embeddings")
        return embeddings

    def calculate_optimal_conversation_clusters(self, n_conversations: int) -> int:
        """
        Calculate optimal number of clusters for conversation-level grouping
        Aims for meaningful conversation groups, not tag fragments
        """
        # Conservative approach for better semantic groupings
        if n_conversations <= 5:
            return min(2, n_conversations)
        elif n_conversations <= 15:
            return min(5, max(3, n_conversations // 3))
        elif n_conversations <= 50:
            return min(8, max(4, n_conversations // 6))  # Fewer, larger clusters
        elif n_conversations <= 100:
            return min(12, max(6, n_conversations // 8))
        else:
            return min(15, max(8, n_conversations // 10))  # Cap at 15 for navigation

    def semantic_conversation_clustering(self, embeddings: np.ndarray) -> Dict[int, List[str]]:
        """
        Main semantic clustering method using conversation embeddings
        """
        n_conversations = len(self.conversations_df)
        n_clusters = self.calculate_optimal_conversation_clusters(n_conversations)
        
        print(f"🎯 Clustering {n_conversations} conversations into {n_clusters} semantic groups")
        
        # Try multiple clustering approaches
        best_clusters = None
        best_score = -1
        
        clustering_methods = [
            ("kmeans", lambda: self._kmeans_clustering(embeddings, n_clusters)),
            ("dbscan", lambda: self._dbscan_clustering(embeddings)),
        ]
        
        for method_name, method_func in clustering_methods:
            try:
                print(f"  🔄 Trying {method_name} clustering...")
                clusters = method_func()
                
                if clusters and len(clusters) > 1:
                    # Evaluate clustering quality
                    labels = self._clusters_to_labels(clusters, n_conversations)
                    if len(set(labels)) > 1:
                        score = silhouette_score(embeddings, labels)
                        print(f"     Silhouette score: {score:.3f}")
                        
                        if score > best_score:
                            best_clusters = clusters
                            best_score = score
                            print(f"     ✅ New best clustering method: {method_name}")
                    
            except Exception as e:
                print(f"     ❌ {method_name} failed: {e}")
                
        if best_clusters is None:
            print("⚠️ All clustering methods failed, using simple grouping")
            best_clusters = self._simple_grouping(n_clusters)
            
        return best_clusters

    def _kmeans_clustering(self, embeddings: np.ndarray, n_clusters: int) -> Dict[int, List[str]]:
        """K-means clustering with multiple attempts"""
        best_clusters = None
        best_inertia = float('inf')
        
        for random_state in [42, 123, 456]:
            kmeans = KMeans(
                n_clusters=n_clusters, 
                random_state=random_state,
                n_init=20,
                max_iter=300
            )
            
            labels = kmeans.fit_predict(embeddings)
            
            if kmeans.inertia_ < best_inertia:
                best_inertia = kmeans.inertia_
                best_clusters = self._labels_to_clusters(labels)
                
        return best_clusters

    def _dbscan_clustering(self, embeddings: np.ndarray) -> Dict[int, List[str]]:
        """DBSCAN clustering for automatic cluster detection"""
        # Calculate appropriate eps based on embedding space
        distances = []
        for i in range(min(100, len(embeddings))):
            for j in range(i+1, min(100, len(embeddings))):
                dist = np.linalg.norm(embeddings[i] - embeddings[j])
                distances.append(dist)
                
        eps = np.percentile(distances, 75)  # Use 75th percentile as eps
        min_samples = max(2, len(embeddings) // 20)  # Adaptive min_samples
        
        dbscan = DBSCAN(eps=eps, min_samples=min_samples)
        labels = dbscan.fit_predict(embeddings)
        
        # Convert DBSCAN labels (including -1 for noise) to cluster format
        clusters = defaultdict(list)
        for i, label in enumerate(labels):
            if label != -1:  # Ignore noise points
                clusters[label].append(str(self.conversations_df.iloc[i]['conversation_id']))
                
        # Handle noise points by creating individual clusters
        noise_cluster_id = max(clusters.keys()) + 1 if clusters else 0
        for i, label in enumerate(labels):
            if label == -1:
                clusters[noise_cluster_id] = [str(self.conversations_df.iloc[i]['conversation_id'])]
                noise_cluster_id += 1
                
        return dict(clusters)

    def _labels_to_clusters(self, labels: np.ndarray) -> Dict[int, List[str]]:
        """Convert cluster labels to conversation ID groups"""
        clusters = defaultdict(list)
        for i, label in enumerate(labels):
            conv_id = str(self.conversations_df.iloc[i]['conversation_id'])
            clusters[label].append(conv_id)
        return dict(clusters)

    def _clusters_to_labels(self, clusters: Dict[int, List[str]], n_conversations: int) -> List[int]:
        """Convert cluster format back to labels for evaluation"""
        labels = [-1] * n_conversations
        conv_to_idx = {
            str(self.conversations_df.iloc[i]['conversation_id']): i 
            for i in range(n_conversations)
        }
        
        for cluster_id, conv_ids in clusters.items():
            for conv_id in conv_ids:
                if conv_id in conv_to_idx:
                    labels[conv_to_idx[conv_id]] = cluster_id
                    
        return labels

    def _simple_grouping(self, n_clusters: int) -> Dict[int, List[str]]:
        """Simple fallback grouping by conversation activity"""
        clusters = defaultdict(list)
        conversations = self.conversations_df.sort_values('last_activity', ascending=False)
        
        for i, (_, conv) in enumerate(conversations.iterrows()):
            cluster_id = i % n_clusters
            clusters[cluster_id].append(str(conv['conversation_id']))
            
        return dict(clusters)

    def enhance_clusters_with_metadata(self, clusters: Dict[int, List[str]]) -> Dict[int, Dict]:
        """
        Enhance clusters with semantic metadata for better UI presentation
        """
        enhanced_clusters = {}
        
        for cluster_id, conv_ids in clusters.items():
            # Get conversations in this cluster
            cluster_conversations = self.conversations_df[
                self.conversations_df['conversation_id'].astype(str).isin(conv_ids)
            ]
            
            # Aggregate cluster metadata
            all_tags = []
            total_messages = 0
            recent_activity = None
            sample_titles = []
            
            for _, conv in cluster_conversations.iterrows():
                if conv['tags']:
                    all_tags.extend(conv['tags'])
                total_messages += conv['message_count']
                sample_titles.append(conv['title'])
                
                if recent_activity is None or conv['last_activity'] > recent_activity:
                    recent_activity = conv['last_activity']
            
            # Find most common tags for cluster naming
            tag_counts = Counter(all_tags)
            top_tags = [tag for tag, count in tag_counts.most_common(3)]
            
            # Generate cluster name
            if top_tags:
                cluster_name = f"{', '.join(top_tags[:2])}"
                if len(top_tags) > 2:
                    cluster_name += "..."
            else:
                cluster_name = f"Conversation Group {cluster_id + 1}"
            
            enhanced_clusters[cluster_id] = {
                'conversation_ids': conv_ids,
                'name': cluster_name,
                'conversation_count': len(conv_ids),
                'total_messages': total_messages,
                'top_tags': top_tags,
                'all_tags': list(set(all_tags)),
                'sample_titles': sample_titles[:3],
                'last_activity': recent_activity.isoformat() if recent_activity else None,
                'cluster_type': 'semantic_conversation'
            }
            
        return enhanced_clusters

    async def run_semantic_clustering(self) -> Dict[int, Dict]:
        """
        Main method to run the complete semantic clustering pipeline
        """
        print("🚀 Starting semantic conversation clustering...")
        
        # Load data
        success = await self.load_conversation_data()
        if not success:
            return {}
        
        # Create embeddings
        self.conversation_embeddings = self.create_conversation_embeddings()
        
        # Run clustering
        raw_clusters = self.semantic_conversation_clustering(self.conversation_embeddings)
        
        # Enhance with metadata
        enhanced_clusters = self.enhance_clusters_with_metadata(raw_clusters)
        
        # Store results
        await self.store_clustering_results(enhanced_clusters)
        
        self.current_clusters = enhanced_clusters
        self.last_update = datetime.utcnow()
        
        # Print summary
        self.print_clustering_summary()
        
        return enhanced_clusters

    async def store_clustering_results(self, clusters: Dict[int, Dict]):
        """Store clustering results in Qdrant for search"""
        try:
            # Create or recreate collection
            collections = self.qdrant_client.get_collections()
            if any(c.name == self.collection_name for c in collections.collections):
                self.qdrant_client.delete_collection(self.collection_name)
            
            vector_dim = self.conversation_embeddings.shape[1]
            self.qdrant_client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=vector_dim, distance=Distance.COSINE),
            )
            
            # Store conversation embeddings with cluster info
            points = []
            conv_to_idx = {
                str(self.conversations_df.iloc[i]['conversation_id']): i 
                for i in range(len(self.conversations_df))
            }
            
            for cluster_id, cluster_info in clusters.items():
                for conv_id in cluster_info['conversation_ids']:
                    if conv_id in conv_to_idx:
                        idx = conv_to_idx[conv_id]
                        conv_data = self.conversations_df.iloc[idx]
                        
                        point = PointStruct(
                            id=str(uuid.uuid4()),
                            vector=self.conversation_embeddings[idx].tolist(),
                            payload={
                                'conversation_id': conv_id,
                                'cluster_id': cluster_id,
                                'cluster_name': cluster_info['name'],
                                'title': conv_data['title'],
                                'tags': conv_data['tags'],
                                'message_count': int(conv_data['message_count']),
                                'type': 'conversation',
                                'last_activity': conv_data['last_activity'].isoformat(),
                                'updated_at': datetime.utcnow().isoformat()
                            }
                        )
                        points.append(point)
            
            # Upload in batches
            batch_size = 50
            for i in range(0, len(points), batch_size):
                batch = points[i:i + batch_size]
                self.qdrant_client.upsert(
                    collection_name=self.collection_name,
                    points=batch
                )
            
            print(f"✅ Stored {len(points)} conversation embeddings in Qdrant")
            
        except Exception as e:
            print(f"❌ Failed to store in Qdrant: {e}")

    def print_clustering_summary(self):
        """Print summary of semantic clustering results"""
        if not self.current_clusters:
            return
            
        print(f"\n🎯 SEMANTIC CONVERSATION CLUSTERING SUMMARY")
        print("=" * 60)
        
        total_conversations = sum(
            cluster['conversation_count'] for cluster in self.current_clusters.values()
        )
        
        print(f"Total conversations clustered: {total_conversations}")
        print(f"Number of semantic groups: {len(self.current_clusters)}")
        print(f"Average conversations per group: {total_conversations / len(self.current_clusters):.1f}")
        
        print(f"\n📊 CLUSTER DETAILS:")
        for cluster_id, cluster in self.current_clusters.items():
            print(f"\n🗂️  Group {cluster_id}: '{cluster['name']}'")
            print(f"   Conversations: {cluster['conversation_count']}")
            print(f"   Total messages: {cluster['total_messages']}")
            print(f"   Key topics: {', '.join(cluster['top_tags'][:3])}")
            print(f"   Sample: {cluster['sample_titles'][0] if cluster['sample_titles'] else 'N/A'}")

    async def semantic_search_conversations(self, query: str, limit: int = 10) -> List[Dict]:
        """
        Search conversations using semantic similarity
        """
        if not self.use_semantic or self.conversation_embeddings is None:
            return []
            
        try:
            # Create query embedding
            query_embedding = self.semantic_model.encode([query])
            
            # Search in Qdrant
            search_results = self.qdrant_client.search(
                collection_name=self.collection_name,
                query_vector=query_embedding[0].tolist(),
                limit=limit,
                with_payload=True
            )
            
            results = []
            for result in search_results:
                payload = result.payload
                results.append({
                    'conversation_id': payload['conversation_id'],
                    'cluster_name': payload['cluster_name'],
                    'title': payload['title'],
                    'tags': payload['tags'],
                    'message_count': payload['message_count'],
                    'similarity_score': result.score,
                    'type': 'semantic_conversation'
                })
                
            print(f"🔍 Semantic search found {len(results)} relevant conversations")
            return results
            
        except Exception as e:
            print(f"❌ Semantic search failed: {e}")
            return []


# Usage functions for integration
async def run_semantic_conversation_clustering():
    """Run semantic conversation clustering"""
    system = SemanticConversationClustering()
    return await system.run_semantic_clustering()


async def search_conversations_semantically(query: str, limit: int = 10):
    """Search conversations using semantic similarity"""
    system = SemanticConversationClustering()
    await system.load_conversation_data()
    system.conversation_embeddings = system.create_conversation_embeddings()
    return await system.semantic_search_conversations(query, limit)