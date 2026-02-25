"""
Simple Fast Clustering mit pgvector - nutzt bereits vorhandene embeddings
Kein Sentence Transformer, kein TF-IDF - nur pure pgvector Power!
"""

import json
import uuid
from datetime import datetime
from typing import Dict, List, Optional, Tuple

# Lazy imports to avoid loading heavy dependencies at startup
def get_numpy():
    import numpy as np
    return np

def get_sqlalchemy():
    from sqlalchemy import create_engine, text
    return create_engine, text


class SimpleFastClustering:
    """
    Ultra-einfaches Clustering basierend auf pgvector embeddings die bereits in der DB sind.
    Nutzt K-means direkt auf den vorhandenen Embeddings.
    """

    def __init__(
        self,
        db_url: str = "postgresql://agent:secret@postgres:5432/agentic",
        min_cluster_size: int = 2,
        max_clusters: int = 30,
    ):
        create_engine, text = get_sqlalchemy()
        self.engine = create_engine(db_url)
        self.min_cluster_size = min_cluster_size
        self.max_clusters = max_clusters
        self.clusters = {}
        
    async def load_messages_with_embeddings(self) -> List[Dict]:
        """Lade alle Messages mit embeddings"""
        np = get_numpy()
        create_engine, text = get_sqlalchemy()
        
        with self.engine.connect() as conn:
            query = """
            SELECT 
                id,
                content,
                conversation_id,
                created_at,
                embedding
            FROM messages 
            WHERE embedding IS NOT NULL 
              AND role = 'user'
              AND LENGTH(content) > 10
            ORDER BY created_at DESC
            """
            
            result = conn.execute(text(query))
            messages = []
            
            for row in result:
                # pgvector gibt embedding als string zurück, konvertieren zu numpy array
                if row.embedding:
                    # String like "[0.1, 0.2, 0.3]" zu numpy array
                    embedding_str = str(row.embedding)
                    if embedding_str.startswith('[') and embedding_str.endswith(']'):
                        try:
                            embedding_values = json.loads(embedding_str)
                            embedding_array = np.array(embedding_values, dtype=np.float32)
                            
                            messages.append({
                                'id': str(row.id),
                                'content': row.content,
                                'conversation_id': str(row.conversation_id),
                                'created_at': row.created_at,
                                'embedding': embedding_array
                            })
                        except (json.JSONDecodeError, ValueError) as e:
                            print(f"Skipping message {row.id}: embedding parsing error: {e}")
                            continue
            
            print(f"📊 Loaded {len(messages)} messages with embeddings")
            return messages

    def simple_kmeans_clustering(self, messages: List[Dict], n_clusters: int) -> Dict[int, List[Dict]]:
        """Super simple K-means clustering auf den embeddings"""
        np = get_numpy()
        
        if len(messages) < n_clusters:
            # Fallback: alle in einen cluster
            return {0: messages}
        
        # Embeddings als Matrix
        embeddings = np.array([msg['embedding'] for msg in messages])
        
        # Simple K-means implementation (ohne sklearn dependency)
        clusters = {}
        
        # Zufällige Zentroide initialisieren
        np.random.seed(42)
        centroids = embeddings[np.random.choice(embeddings.shape[0], n_clusters, replace=False)]
        
        for iteration in range(20):  # Max 20 iterations
            # Assign points to closest centroid
            distances = np.linalg.norm(embeddings[:, np.newaxis] - centroids, axis=2)
            assignments = np.argmin(distances, axis=1)
            
            # Update centroids
            new_centroids = np.zeros_like(centroids)
            for i in range(n_clusters):
                cluster_points = embeddings[assignments == i]
                if len(cluster_points) > 0:
                    new_centroids[i] = np.mean(cluster_points, axis=0)
                else:
                    new_centroids[i] = centroids[i]  # Keep old centroid if no points
            
            # Check convergence
            if np.allclose(centroids, new_centroids, rtol=1e-4):
                break
            centroids = new_centroids
        
        # Group messages by cluster
        for cluster_id in range(n_clusters):
            cluster_messages = [messages[i] for i, assignment in enumerate(assignments) if assignment == cluster_id]
            if cluster_messages:  # Only non-empty clusters
                clusters[cluster_id] = cluster_messages
        
        return clusters

    def calculate_optimal_clusters(self, message_count: int) -> int:
        """Berechne optimale Cluster-Anzahl basierend auf Anzahl Messages"""
        if message_count <= 4:
            return 2
        elif message_count <= 10:
            return 3
        elif message_count <= 20:
            return 4
        elif message_count <= 50:
            return min(6, self.max_clusters)
        elif message_count <= 500:
            return min(12, self.max_clusters)
        elif message_count <= 2000:
            return min(20, self.max_clusters)
        elif message_count <= 10000:
            return min(25, self.max_clusters)
        else:
            return self.max_clusters  # 30 for large corpora

    async def cluster_messages(self) -> Dict[str, any]:
        """Hauptfunktion: Clustere Messages basierend auf embeddings"""
        print("🚀 Simple Fast Clustering mit pgvector embeddings")
        print("=" * 60)
        
        # Load messages
        messages = await self.load_messages_with_embeddings()
        
        if len(messages) < 2:
            print("⚠️ Not enough messages with embeddings for clustering")
            return {
                "success": False,
                "error": "Not enough messages with embeddings",
                "message_count": len(messages)
            }
        
        # Calculate optimal clusters
        n_clusters = self.calculate_optimal_clusters(len(messages))
        print(f"📊 Clustering {len(messages)} messages into {n_clusters} clusters")
        
        # Perform clustering
        clusters = self.simple_kmeans_clustering(messages, n_clusters)
        
        # Store results
        self.clusters = clusters
        
        # Calculate quality metrics
        quality_metrics = self.calculate_quality_metrics(messages, clusters)
        
        # Create summary
        result = {
            "success": True,
            "message_count": len(messages),
            "cluster_count": len(clusters),
            "clusters": {},
            "quality_metrics": quality_metrics,
            "timestamp": datetime.utcnow().isoformat(),
            "method": "pgvector_kmeans"
        }
        
        for cluster_id, cluster_messages in clusters.items():
            # Sample of content for each cluster
            content_samples = [msg['content'][:100] + "..." if len(msg['content']) > 100 else msg['content'] 
                             for msg in cluster_messages[:3]]
            
            result["clusters"][str(cluster_id)] = {
                "message_count": len(cluster_messages),
                "content_samples": content_samples,
                "message_ids": [msg['id'] for msg in cluster_messages],
                "conversation_ids": list(set(msg['conversation_id'] for msg in cluster_messages)),
                "quality_score": quality_metrics["cluster_quality_scores"].get(cluster_id, 0.0)
            }
        
        # Print summary with quality info
        self.print_cluster_summary_with_quality(quality_metrics)
        
        return result

    def print_cluster_summary(self):
        """Print summary of clusters"""
        print(f"\n🏷️  SIMPLE FAST CLUSTERING SUMMARY")
        print("=" * 50)
        
        for cluster_id, messages in self.clusters.items():
            print(f"\n📦 Cluster {cluster_id}: {len(messages)} messages")
            
            # Show unique conversation count
            unique_conversations = set(msg['conversation_id'] for msg in messages)
            print(f"   Conversations: {len(unique_conversations)}")
            
            # Show sample content
            for i, msg in enumerate(messages[:2]):
                content_preview = msg['content'][:60] + "..." if len(msg['content']) > 60 else msg['content']
                print(f"   {i+1}. {content_preview}")
            
            if len(messages) > 2:
                print(f"   ... and {len(messages) - 2} more messages")

    def calculate_quality_metrics(self, messages: List[Dict], clusters: Dict[int, List[Dict]]) -> Dict[str, any]:
        """Calculate cluster quality metrics using silhouette analysis and intra-cluster cohesion"""
        np = get_numpy()
        
        try:
            # Extract embeddings and cluster assignments
            embeddings = np.array([msg['embedding'] for msg in messages])
            n_messages = len(messages)
            
            # Create cluster assignment array
            cluster_assignments = []
            message_to_cluster = {}
            
            for cluster_id, cluster_messages in clusters.items():
                for msg in cluster_messages:
                    msg_index = next(i for i, m in enumerate(messages) if m['id'] == msg['id'])
                    cluster_assignments.append(cluster_id)
                    message_to_cluster[msg_index] = cluster_id
            
            cluster_assignments = np.array(cluster_assignments)
            
            # Calculate intra-cluster distances (cohesion)
            intra_cluster_distances = {}
            cluster_quality_scores = {}
            
            for cluster_id, cluster_messages in clusters.items():
                if len(cluster_messages) < 2:
                    intra_cluster_distances[cluster_id] = 0.0
                    cluster_quality_scores[cluster_id] = 1.0  # Single item clusters are perfect
                    continue
                
                # Get embeddings for this cluster
                cluster_indices = [i for i, m in enumerate(messages) if m['id'] in [cm['id'] for cm in cluster_messages]]
                cluster_embeddings = embeddings[cluster_indices]
                
                # Calculate pairwise distances within cluster
                distances = []
                for i in range(len(cluster_embeddings)):
                    for j in range(i + 1, len(cluster_embeddings)):
                        distance = np.linalg.norm(cluster_embeddings[i] - cluster_embeddings[j])
                        distances.append(distance)
                
                avg_intra_distance = np.mean(distances) if distances else 0.0
                intra_cluster_distances[cluster_id] = avg_intra_distance
                
                # Quality score (lower intra-cluster distance = higher quality)
                # Normalize by cluster size to prevent bias towards small clusters
                size_penalty = 1.0 + (len(cluster_messages) - 2) * 0.1  # Slight penalty for very large clusters
                quality_score = max(0.0, 1.0 - (avg_intra_distance * size_penalty))
                cluster_quality_scores[cluster_id] = min(1.0, quality_score)
            
            # Calculate inter-cluster separation
            inter_cluster_distances = {}
            cluster_ids = list(clusters.keys())
            
            for i, cluster_a in enumerate(cluster_ids):
                for cluster_b in cluster_ids[i + 1:]:
                    # Get centroids
                    cluster_a_indices = [idx for idx, m in enumerate(messages) if m['id'] in [cm['id'] for cm in clusters[cluster_a]]]
                    cluster_b_indices = [idx for idx, m in enumerate(messages) if m['id'] in [cm['id'] for cm in clusters[cluster_b]]]
                    
                    if cluster_a_indices and cluster_b_indices:
                        centroid_a = np.mean(embeddings[cluster_a_indices], axis=0)
                        centroid_b = np.mean(embeddings[cluster_b_indices], axis=0)
                        
                        distance = np.linalg.norm(centroid_a - centroid_b)
                        inter_cluster_distances[f"{cluster_a}-{cluster_b}"] = distance
            
            # Overall quality metrics
            avg_intra_distance = np.mean(list(intra_cluster_distances.values()))
            avg_inter_distance = np.mean(list(inter_cluster_distances.values())) if inter_cluster_distances else 1.0
            
            # Separation ratio (higher is better)
            separation_ratio = avg_inter_distance / avg_intra_distance if avg_intra_distance > 0 else float('inf')
            
            # Overall quality score
            overall_quality = np.mean(list(cluster_quality_scores.values()))
            
            # Cluster size balance
            cluster_sizes = [len(cluster_messages) for cluster_messages in clusters.values()]
            size_std = np.std(cluster_sizes)
            size_balance = 1.0 / (1.0 + size_std)  # Better balance = lower std deviation
            
            # Calculate quality grade
            if overall_quality > 0.8 and separation_ratio > 2.0:
                quality_grade = "Excellent"
            elif overall_quality > 0.6 and separation_ratio > 1.5:
                quality_grade = "Good"
            elif overall_quality > 0.4 and separation_ratio > 1.0:
                quality_grade = "Fair"
            else:
                quality_grade = "Poor"
            
            return {
                "overall_quality_score": float(overall_quality),
                "separation_ratio": float(separation_ratio),
                "size_balance_score": float(size_balance),
                "cluster_quality_scores": {k: float(v) for k, v in cluster_quality_scores.items()},
                "intra_cluster_distances": {k: float(v) for k, v in intra_cluster_distances.items()},
                "avg_intra_distance": float(avg_intra_distance),
                "avg_inter_distance": float(avg_inter_distance),
                "quality_grade": quality_grade,
                "cluster_sizes": cluster_sizes,
                "recommendations": self.generate_recommendations(quality_grade, separation_ratio, size_balance)
            }
            
        except Exception as e:
            print(f"⚠️ Quality metrics calculation failed: {e}")
            return {
                "overall_quality_score": 0.5,
                "separation_ratio": 1.0,
                "size_balance_score": 0.5,
                "cluster_quality_scores": {cid: 0.5 for cid in clusters.keys()},
                "quality_grade": "Unknown",
                "cluster_sizes": [len(messages) for messages in clusters.values()],
                "error": str(e),
                "recommendations": ["Unable to calculate quality metrics"]
            }

    def generate_recommendations(self, quality_grade: str, separation_ratio: float, size_balance: float) -> List[str]:
        """Generate optimization recommendations based on quality metrics"""
        recommendations = []
        
        if quality_grade == "Poor":
            if separation_ratio < 1.0:
                recommendations.append("Consider increasing the number of clusters - current clusters may be too broad")
            if size_balance < 0.3:
                recommendations.append("Cluster sizes are highly imbalanced - consider rebalancing")
            recommendations.append("Overall clustering quality is poor - try different clustering parameters")
        
        elif quality_grade == "Fair":
            if separation_ratio < 1.5:
                recommendations.append("Cluster separation could be improved with more clusters")
            if size_balance < 0.5:
                recommendations.append("Consider improving cluster size balance")
        
        elif quality_grade == "Good":
            recommendations.append("Good clustering quality achieved")
            if separation_ratio > 3.0:
                recommendations.append("Very good cluster separation - consider if clusters could be merged")
        
        else:  # Excellent
            recommendations.append("Excellent clustering quality achieved")
            recommendations.append("Current configuration appears optimal")
        
        return recommendations

    def print_cluster_summary_with_quality(self, quality_metrics: Dict[str, any]):
        """Print enhanced summary with quality metrics"""
        print(f"\n🏷️  ENHANCED CLUSTERING SUMMARY")
        print("=" * 60)
        
        # Print basic cluster info
        for cluster_id, messages in self.clusters.items():
            quality_score = quality_metrics["cluster_quality_scores"].get(cluster_id, 0.0)
            quality_indicator = "🟢" if quality_score > 0.8 else "🟡" if quality_score > 0.6 else "🔴"
            
            print(f"\n{quality_indicator} Cluster {cluster_id}: {len(messages)} messages (Quality: {quality_score:.2f})")
            
            # Show unique conversation count
            unique_conversations = set(msg['conversation_id'] for msg in messages)
            print(f"   Conversations: {len(unique_conversations)}")
            
            # Show sample content
            for i, msg in enumerate(messages[:2]):
                content_preview = msg['content'][:60] + "..." if len(msg['content']) > 60 else msg['content']
                print(f"   {i+1}. {content_preview}")
            
            if len(messages) > 2:
                print(f"   ... and {len(messages) - 2} more messages")
        
        # Print quality metrics
        print(f"\n📊 QUALITY METRICS:")
        print(f"   Overall Quality: {quality_metrics['overall_quality_score']:.2f} ({quality_metrics['quality_grade']})")
        print(f"   Separation Ratio: {quality_metrics['separation_ratio']:.2f}")
        print(f"   Size Balance: {quality_metrics['size_balance_score']:.2f}")
        print(f"   Cluster Sizes: {quality_metrics['cluster_sizes']}")
        
        print(f"\n💡 RECOMMENDATIONS:")
        for rec in quality_metrics['recommendations']:
            print(f"   • {rec}")
        
        print("=" * 60)

    async def search_similar_messages(self, query_text: str, limit: int = 5) -> List[Dict]:
        """Suche ähnliche Messages basierend auf embedding similarity"""
        # This would need query embedding - simplified for now
        # For a real implementation, we'd need to embed the query_text first
        print(f"🔍 Search not implemented yet - would need to embed '{query_text}' first")
        return []

    def get_cluster_info(self, cluster_id: int) -> Optional[Dict]:
        """Get detailed info about a specific cluster"""
        if cluster_id not in self.clusters:
            return None
        
        messages = self.clusters[cluster_id]
        
        return {
            "cluster_id": cluster_id,
            "message_count": len(messages),
            "conversation_count": len(set(msg['conversation_id'] for msg in messages)),
            "date_range": {
                "earliest": min(msg['created_at'] for msg in messages).isoformat(),
                "latest": max(msg['created_at'] for msg in messages).isoformat()
            },
            "messages": [
                {
                    "id": msg['id'],
                    "content": msg['content'][:200] + "..." if len(msg['content']) > 200 else msg['content'],
                    "conversation_id": msg['conversation_id'],
                    "created_at": msg['created_at'].isoformat()
                }
                for msg in messages
            ]
        }

    async def find_closest_messages(self, target_message_id: str, limit: int = 3) -> List[Dict]:
        """Find messages most similar to a target message using embedding distance"""
        np = get_numpy()
        messages = await self.load_messages_with_embeddings()
        
        # Find target message
        target_msg = None
        for msg in messages:
            if msg['id'] == target_message_id:
                target_msg = msg
                break
        
        if not target_msg:
            return []
        
        target_embedding = target_msg['embedding']
        
        # Calculate cosine similarity with all other messages
        similarities = []
        for msg in messages:
            if msg['id'] != target_message_id:
                # Cosine similarity
                dot_product = np.dot(target_embedding, msg['embedding'])
                norm_a = np.linalg.norm(target_embedding)
                norm_b = np.linalg.norm(msg['embedding'])
                similarity = dot_product / (norm_a * norm_b)
                
                similarities.append({
                    "message": msg,
                    "similarity": float(similarity)
                })
        
        # Sort by similarity (highest first)
        similarities.sort(key=lambda x: x['similarity'], reverse=True)
        
        return [
            {
                "id": item["message"]["id"],
                "content": item["message"]["content"],
                "similarity": item["similarity"],
                "conversation_id": item["message"]["conversation_id"]
            }
            for item in similarities[:limit]
        ]

# Convenience functions
async def cluster_with_pgvector():
    """Main clustering function"""
    clustering = SimpleFastClustering()
    return await clustering.cluster_messages()

async def get_similar_messages(message_id: str, limit: int = 3):
    """Find similar messages to given message"""
    clustering = SimpleFastClustering()
    return await clustering.find_closest_messages(message_id, limit)

# Test function
async def test_simple_clustering():
    """Test the simple clustering"""
    print("🧪 Testing Simple Fast Clustering")
    print("=" * 40)
    
    clustering = SimpleFastClustering()
    result = await clustering.cluster_messages()
    
    if result["success"]:
        print(f"\n✅ Clustering successful!")
        print(f"📊 Processed: {result['message_count']} messages")
        print(f"🏷️ Created: {result['cluster_count']} clusters")
        
        # Test similarity search if we have clusters
        if result['cluster_count'] > 0:
            # Get first message from first cluster
            first_cluster_messages = list(result['clusters'].values())[0]['message_ids']
            if first_cluster_messages:
                print(f"\n🔍 Testing similarity search for message: {first_cluster_messages[0]}")
                similar = await clustering.find_closest_messages(first_cluster_messages[0], 3)
                for sim in similar:
                    print(f"   Similarity: {sim['similarity']:.3f} - {sim['content'][:50]}...")
    else:
        print(f"❌ Clustering failed: {result.get('error', 'Unknown error')}")
    
    return result

if __name__ == "__main__":
    import asyncio
    result = asyncio.run(test_simple_clustering())
    print(f"\n🎯 Final result: {result}")