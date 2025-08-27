"""
Qdrant Vector Database Client Wrapper

Provides a clean interface to Qdrant with error handling and resilience.
"""

import logging
from typing import Dict, Any, List, Optional
from uuid import uuid4

from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct
from qdrant_client.http import exceptions as qdrant_exceptions

from core.exceptions import ExternalServiceError


logger = logging.getLogger(__name__)


class QdrantClientWrapper:
    """
    Qdrant client wrapper with comprehensive error handling.
    """
    
    def __init__(self, url: str = "http://qdrant:6333"):
        self.url = url
        self._client = None
        
    def _get_client(self) -> QdrantClient:
        """Get or create Qdrant client."""
        if not self._client:
            self._client = QdrantClient(url=self.url)
        return self._client
    
    async def create_collection(
        self,
        collection_name: str,
        vector_size: int = 384,
        distance: Distance = Distance.COSINE
    ) -> bool:
        """
        Create a collection in Qdrant.
        
        Args:
            collection_name: Name of the collection
            vector_size: Dimension of vectors
            distance: Distance metric to use
            
        Returns:
            True if created successfully
            
        Raises:
            ExternalServiceError: If creation fails
        """
        try:
            client = self._get_client()
            
            # Check if collection already exists
            try:
                collections = client.get_collections()
                existing_names = [c.name for c in collections.collections]
                
                if collection_name in existing_names:
                    logger.info(f"Collection {collection_name} already exists")
                    return True
                    
            except Exception:
                # If we can't check, try to create anyway
                pass
            
            # Create collection
            client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=vector_size, distance=distance)
            )
            
            logger.info(f"✅ Created Qdrant collection: {collection_name}")
            return True
            
        except qdrant_exceptions.UnexpectedResponse as e:
            logger.error(f"Qdrant API error creating collection {collection_name}: {e}")
            raise ExternalServiceError("qdrant", "create_collection", str(e))
        except Exception as e:
            logger.error(f"Failed to create collection {collection_name}: {e}")
            raise ExternalServiceError("qdrant", "create_collection", str(e))
    
    async def upsert_points(
        self,
        collection_name: str,
        points: List[PointStruct]
    ) -> bool:
        """
        Upsert points into a collection.
        
        Args:
            collection_name: Name of the collection
            points: List of points to upsert
            
        Returns:
            True if successful
            
        Raises:
            ExternalServiceError: If upsert fails
        """
        try:
            if not points:
                return True
                
            client = self._get_client()
            client.upsert(collection_name=collection_name, points=points)
            
            logger.debug(f"✅ Upserted {len(points)} points to {collection_name}")
            return True
            
        except qdrant_exceptions.UnexpectedResponse as e:
            logger.error(f"Qdrant API error upserting to {collection_name}: {e}")
            raise ExternalServiceError("qdrant", "upsert", str(e))
        except Exception as e:
            logger.error(f"Failed to upsert points to {collection_name}: {e}")
            raise ExternalServiceError("qdrant", "upsert", str(e))
    
    async def search(
        self,
        collection_name: str,
        query_vector: List[float],
        limit: int = 10,
        score_threshold: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        """
        Search for similar vectors.
        
        Args:
            collection_name: Name of the collection
            query_vector: Query vector
            limit: Maximum number of results
            score_threshold: Minimum similarity score
            
        Returns:
            List of search results
            
        Raises:
            ExternalServiceError: If search fails
        """
        try:
            client = self._get_client()
            
            search_results = client.search(
                collection_name=collection_name,
                query_vector=query_vector,
                limit=limit,
                score_threshold=score_threshold,
                with_payload=True,
                with_vectors=False
            )
            
            # Convert to standard format
            results = []
            for result in search_results:
                results.append({
                    "id": result.id,
                    "score": result.score,
                    "payload": result.payload or {}
                })
            
            logger.debug(f"✅ Found {len(results)} results in {collection_name}")
            return results
            
        except qdrant_exceptions.UnexpectedResponse as e:
            logger.error(f"Qdrant API error searching {collection_name}: {e}")
            raise ExternalServiceError("qdrant", "search", str(e))
        except Exception as e:
            logger.error(f"Failed to search {collection_name}: {e}")
            raise ExternalServiceError("qdrant", "search", str(e))
    
    async def delete_collection(self, collection_name: str) -> bool:
        """
        Delete a collection.
        
        Args:
            collection_name: Name of collection to delete
            
        Returns:
            True if deleted successfully
        """
        try:
            client = self._get_client()
            client.delete_collection(collection_name=collection_name)
            
            logger.info(f"✅ Deleted Qdrant collection: {collection_name}")
            return True
            
        except qdrant_exceptions.UnexpectedResponse as e:
            logger.error(f"Qdrant API error deleting collection {collection_name}: {e}")
            raise ExternalServiceError("qdrant", "delete_collection", str(e))
        except Exception as e:
            logger.error(f"Failed to delete collection {collection_name}: {e}")
            raise ExternalServiceError("qdrant", "delete_collection", str(e))
    
    async def get_collection_info(self, collection_name: str) -> Optional[Dict[str, Any]]:
        """
        Get information about a collection.
        
        Args:
            collection_name: Name of the collection
            
        Returns:
            Collection information or None if not found
        """
        try:
            client = self._get_client()
            collection_info = client.get_collection(collection_name=collection_name)
            
            return {
                "name": collection_name,
                "points_count": collection_info.points_count,
                "vectors_count": collection_info.vectors_count,
                "status": collection_info.status.value if collection_info.status else "unknown",
                "config": {
                    "vector_size": collection_info.config.params.vectors.size if collection_info.config else None,
                    "distance": collection_info.config.params.vectors.distance.value if collection_info.config else None
                }
            }
            
        except qdrant_exceptions.UnexpectedResponse:
            # Collection doesn't exist
            return None
        except Exception as e:
            logger.error(f"Failed to get info for collection {collection_name}: {e}")
            return None
    
    async def list_collections(self) -> List[str]:
        """
        List all collections.
        
        Returns:
            List of collection names
        """
        try:
            client = self._get_client()
            collections = client.get_collections()
            
            return [c.name for c in collections.collections]
            
        except Exception as e:
            logger.error(f"Failed to list collections: {e}")
            raise ExternalServiceError("qdrant", "list_collections", str(e))
    
    def create_point(
        self,
        vector: List[float],
        payload: Dict[str, Any],
        point_id: Optional[str] = None
    ) -> PointStruct:
        """
        Create a point structure for upsert operations.
        
        Args:
            vector: Vector data
            payload: Associated payload
            point_id: Optional point ID (generates one if not provided)
            
        Returns:
            PointStruct for upsert
        """
        return PointStruct(
            id=point_id or str(uuid4()),
            vector=vector,
            payload=payload
        )
    
    async def health_check(self) -> Dict[str, Any]:
        """
        Perform a health check on Qdrant.
        
        Returns:
            Health status information
        """
        try:
            client = self._get_client()
            
            # Try to get collections (basic connectivity test)
            collections = client.get_collections()
            
            return {
                "service": "qdrant",
                "status": "healthy",
                "url": self.url,
                "collections_count": len(collections.collections),
                "collections": [c.name for c in collections.collections[:10]]  # Limit for brevity
            }
            
        except Exception as e:
            return {
                "service": "qdrant",
                "status": "unhealthy",
                "url": self.url,
                "error": str(e)
            }
    
    def get_client_info(self) -> Dict[str, Any]:
        """Get client configuration information."""
        return {
            "service": "qdrant",
            "url": self.url,
            "client_configured": self._client is not None
        }