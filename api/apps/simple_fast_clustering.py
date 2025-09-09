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
        max_clusters: int = 8,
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
        else:
            return self.max_clusters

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
        
        # Create summary
        result = {
            "success": True,
            "message_count": len(messages),
            "cluster_count": len(clusters),
            "clusters": {},
            "timestamp": datetime.utcnow().isoformat()
        }
        
        for cluster_id, cluster_messages in clusters.items():
            # Sample of content for each cluster
            content_samples = [msg['content'][:100] + "..." if len(msg['content']) > 100 else msg['content'] 
                             for msg in cluster_messages[:3]]
            
            result["clusters"][str(cluster_id)] = {
                "message_count": len(cluster_messages),
                "content_samples": content_samples,
                "message_ids": [msg['id'] for msg in cluster_messages],
                "conversation_ids": list(set(msg['conversation_id'] for msg in cluster_messages))
            }
        
        # Print summary
        self.print_cluster_summary()
        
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