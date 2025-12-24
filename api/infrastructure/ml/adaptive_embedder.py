"""
Adaptive Embedder - Resource-Aware Embedding Generation

Automatically chooses between local SentenceTransformer (GPU/strong CPU)
and OpenAI API (cloud) based on available resources.

Cost optimization:
- GPU/strong system → Free local embeddings
- Weak system → OpenAI API ($0.02/1M tokens)
"""
import asyncio
import logging
from typing import List, Optional, Union

import numpy as np

from .resource_detector import ResourceDetector

logger = logging.getLogger(__name__)


class AdaptiveEmbedder:
    """
    Resource-aware embedding generator that adapts to system capabilities
    """

    def __init__(
        self,
        openai_client=None,
        model_name: str = "all-MiniLM-L6-v2",
        openai_model: str = "text-embedding-3-small",
        force_mode: Optional[str] = None
    ):
        """
        Initialize adaptive embedder

        Args:
            openai_client: OpenAI client instance (required for cloud mode)
            model_name: Local SentenceTransformer model name
            openai_model: OpenAI embedding model
            force_mode: Force "local" or "cloud" mode (None = auto-detect)
        """
        self.openai_client = openai_client
        self.model_name = model_name
        self.openai_model = openai_model
        self.force_mode = force_mode

        self._local_model = None
        self._mode = None
        self._initialized = False

    async def initialize(self):
        """
        Initialize embedder based on available resources

        This should be called once at startup
        """
        if self._initialized:
            logger.debug("AdaptiveEmbedder already initialized")
            return

        logger.info("🔧 Initializing AdaptiveEmbedder...")

        # Detect resources
        resources = ResourceDetector.detect_resources()

        # Determine mode
        if self.force_mode:
            self._mode = self.force_mode
            logger.info(f"🎯 Forced mode: {self._mode.upper()}")
        else:
            self._mode = resources["recommended_mode"]
            logger.info(f"🤖 Auto-detected mode: {self._mode.upper()}")

        # Initialize local model if needed
        if self._mode == "local":
            await self._initialize_local_model()
        else:
            # Verify OpenAI client is available
            if not self.openai_client:
                logger.warning("⚠️  OpenAI client not provided, will need to be set later")
            else:
                logger.info(f"☁️  Cloud mode ready (OpenAI {self.openai_model})")

        self._initialized = True
        logger.info(f"✅ AdaptiveEmbedder initialized in {self._mode.upper()} mode")

    async def _initialize_local_model(self):
        """Initialize local SentenceTransformer model"""
        try:
            logger.info(f"📦 Loading local model: {self.model_name}...")

            # Import in a thread to avoid blocking
            def load_model():
                from sentence_transformers import SentenceTransformer
                return SentenceTransformer(self.model_name)

            # Load model in thread pool
            loop = asyncio.get_event_loop()
            self._local_model = await loop.run_in_executor(None, load_model)

            logger.info(f"✅ Local model loaded: {self.model_name}")

        except ImportError:
            logger.error(
                "❌ sentence-transformers not installed! "
                "Install with: pip install sentence-transformers"
            )
            logger.info("☁️  Falling back to cloud mode (OpenAI API)")
            self._mode = "cloud"

        except Exception as e:
            logger.error(f"❌ Failed to load local model: {e}")
            logger.info("☁️  Falling back to cloud mode (OpenAI API)")
            self._mode = "cloud"

    async def embed(
        self,
        text: Union[str, List[str]],
        normalize: bool = True
    ) -> Union[np.ndarray, List[np.ndarray]]:
        """
        Generate embeddings using best available method

        Args:
            text: Single text or list of texts to embed
            normalize: Normalize embeddings to unit length

        Returns:
            Embedding vector(s) as numpy array(s)
        """
        # Ensure initialized
        if not self._initialized:
            await self.initialize()

        # Convert single text to list for uniform processing
        is_single = isinstance(text, str)
        texts = [text] if is_single else text

        # Generate embeddings based on mode
        if self._mode == "local" and self._local_model:
            embeddings = await self._embed_local(texts, normalize)
        else:
            embeddings = await self._embed_cloud(texts)

        # Return single embedding if input was single text
        return embeddings[0] if is_single else embeddings

    async def _embed_local(
        self,
        texts: List[str],
        normalize: bool = True
    ) -> List[np.ndarray]:
        """Generate embeddings using local model"""
        try:
            logger.debug(f"🖥️  Local embedding: {len(texts)} text(s)")

            # Encode in thread pool to avoid blocking
            def encode():
                return self._local_model.encode(
                    texts,
                    normalize_embeddings=normalize,
                    show_progress_bar=False
                )

            loop = asyncio.get_event_loop()
            embeddings = await loop.run_in_executor(None, encode)

            # Convert to list of numpy arrays
            if len(texts) == 1:
                return [np.array(embeddings)]
            else:
                return [np.array(emb) for emb in embeddings]

        except Exception as e:
            logger.error(f"❌ Local embedding failed: {e}")
            logger.info("☁️  Falling back to cloud embedding")
            return await self._embed_cloud(texts)

    async def _embed_cloud(self, texts: List[str]) -> List[np.ndarray]:
        """Generate embeddings using OpenAI API"""
        if not self.openai_client:
            raise RuntimeError(
                "OpenAI client not configured! "
                "Set openai_client or use local mode."
            )

        try:
            logger.debug(f"☁️  Cloud embedding: {len(texts)} text(s)")

            # Call OpenAI API
            response = await self.openai_client.embeddings.create(
                model=self.openai_model,
                input=texts
            )

            # Extract embeddings
            embeddings = [
                np.array(data.embedding)
                for data in response.data
            ]

            return embeddings

        except Exception as e:
            logger.error(f"❌ Cloud embedding failed: {e}")
            raise

    def get_mode(self) -> str:
        """Get current operating mode"""
        return self._mode if self._initialized else "not_initialized"

    def get_dimensions(self) -> int:
        """
        Get embedding dimensions

        Returns:
            Number of dimensions in embedding vectors
        """
        if self._mode == "local":
            # SentenceTransformer models
            dimensions_map = {
                "all-MiniLM-L6-v2": 384,
                "all-mpnet-base-v2": 768,
                "paraphrase-multilingual-MiniLM-L12-v2": 384,
            }
            return dimensions_map.get(self.model_name, 384)
        else:
            # OpenAI models
            if self.openai_model == "text-embedding-3-small":
                return 1536
            elif self.openai_model == "text-embedding-3-large":
                return 3072
            else:
                return 1536  # Default

    async def embed_batch(
        self,
        texts: List[str],
        batch_size: int = 32,
        show_progress: bool = False
    ) -> List[np.ndarray]:
        """
        Batch embed large number of texts

        Args:
            texts: List of texts to embed
            batch_size: Batch size for processing
            show_progress: Show progress bar (local mode only)

        Returns:
            List of embedding vectors
        """
        if not texts:
            return []

        # Ensure initialized
        if not self._initialized:
            await self.initialize()

        # For local mode, use native batch encoding
        if self._mode == "local" and self._local_model:
            logger.info(f"📦 Batch embedding {len(texts)} texts (local mode)")

            def encode_batch():
                return self._local_model.encode(
                    texts,
                    batch_size=batch_size,
                    show_progress_bar=show_progress,
                    normalize_embeddings=True
                )

            loop = asyncio.get_event_loop()
            embeddings = await loop.run_in_executor(None, encode_batch)

            return [np.array(emb) for emb in embeddings]

        # For cloud mode, batch by batch_size
        else:
            logger.info(f"☁️  Batch embedding {len(texts)} texts (cloud mode)")

            all_embeddings = []
            for i in range(0, len(texts), batch_size):
                batch = texts[i:i + batch_size]
                batch_embeddings = await self._embed_cloud(batch)
                all_embeddings.extend(batch_embeddings)

                if show_progress:
                    progress = min(100, int((i + len(batch)) / len(texts) * 100))
                    logger.info(f"  Progress: {progress}%")

            return all_embeddings
