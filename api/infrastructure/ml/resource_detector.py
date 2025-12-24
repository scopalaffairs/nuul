"""
Resource Detector - Intelligent Compute Resource Detection

Detects available resources (GPU, CPU, Memory) and determines
whether local ML models can run or if we should use cloud APIs.

Strategy:
- GPU/CUDA available → Use local SentenceTransformer
- Strong CPU + 8GB+ RAM → Use local SentenceTransformer
- Weak system → Use OpenAI API (cloud)
"""
import logging
import platform
from typing import Dict, Optional

logger = logging.getLogger(__name__)


class ResourceDetector:
    """
    Detect available compute resources for adaptive ML processing
    """

    _cached_result: Optional[Dict] = None

    @staticmethod
    def has_gpu() -> bool:
        """
        Check if GPU/CUDA is available

        Returns:
            True if CUDA-capable GPU is detected
        """
        try:
            import torch
            has_cuda = torch.cuda.is_available()
            if has_cuda:
                gpu_name = torch.cuda.get_device_name(0)
                logger.info(f"🎮 GPU detected: {gpu_name}")
            return has_cuda
        except ImportError:
            logger.debug("PyTorch not installed, GPU unavailable")
            return False
        except Exception as e:
            logger.debug(f"GPU detection failed: {e}")
            return False

    @staticmethod
    def get_available_memory_gb() -> float:
        """
        Get available system memory in GB

        Returns:
            Available memory in gigabytes
        """
        try:
            import psutil
            memory = psutil.virtual_memory()
            available_gb = memory.available / (1024 ** 3)
            total_gb = memory.total / (1024 ** 3)
            logger.debug(f"💾 Memory: {available_gb:.1f}GB available / {total_gb:.1f}GB total")
            return available_gb
        except ImportError:
            logger.warning("psutil not installed, assuming 4GB RAM")
            return 4.0
        except Exception as e:
            logger.warning(f"Memory detection failed: {e}, assuming 4GB")
            return 4.0

    @staticmethod
    def get_cpu_count() -> int:
        """
        Get number of CPU cores

        Returns:
            Number of logical CPU cores
        """
        try:
            import os
            cpu_count = os.cpu_count() or 2
            logger.debug(f"🖥️  CPU cores: {cpu_count}")
            return cpu_count
        except Exception as e:
            logger.warning(f"CPU detection failed: {e}, assuming 2 cores")
            return 2

    @staticmethod
    def can_run_local_ml(min_memory_gb: float = 8.0, min_cpu_cores: int = 4) -> bool:
        """
        Determine if system can run local ML models

        Strong system requirements:
        - GPU/CUDA available, OR
        - 8GB+ available RAM AND 4+ CPU cores

        Args:
            min_memory_gb: Minimum memory required for local ML
            min_cpu_cores: Minimum CPU cores for acceptable performance

        Returns:
            True if local ML is feasible
        """
        has_gpu = ResourceDetector.has_gpu()
        available_memory = ResourceDetector.get_available_memory_gb()
        cpu_count = ResourceDetector.get_cpu_count()

        # GPU always wins
        if has_gpu:
            logger.info("✅ Local ML: ENABLED (GPU detected)")
            return True

        # Strong CPU + enough RAM
        if available_memory >= min_memory_gb and cpu_count >= min_cpu_cores:
            logger.info(
                f"✅ Local ML: ENABLED (Strong CPU: {cpu_count} cores, "
                f"{available_memory:.1f}GB RAM)"
            )
            return True

        # Weak system
        logger.info(
            f"☁️  Local ML: DISABLED (Weak system: {cpu_count} cores, "
            f"{available_memory:.1f}GB RAM) → Using OpenAI API"
        )
        return False

    @classmethod
    def detect_resources(cls, force_refresh: bool = False) -> Dict:
        """
        Comprehensive resource detection with caching

        Args:
            force_refresh: Force re-detection instead of using cache

        Returns:
            Dictionary with resource detection results
        """
        # Return cached result if available
        if cls._cached_result and not force_refresh:
            logger.debug("Using cached resource detection result")
            return cls._cached_result

        logger.info("🔍 Detecting system resources...")

        result = {
            "has_gpu": cls.has_gpu(),
            "available_memory_gb": cls.get_available_memory_gb(),
            "cpu_count": cls.get_cpu_count(),
            "platform": platform.system(),
            "platform_version": platform.version(),
            "python_version": platform.python_version(),
            "can_run_local_ml": cls.can_run_local_ml(),
            "recommended_mode": "local" if cls.can_run_local_ml() else "cloud",
        }

        # Add GPU details if available
        if result["has_gpu"]:
            try:
                import torch
                result["gpu_name"] = torch.cuda.get_device_name(0)
                result["gpu_memory_gb"] = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
            except Exception as e:
                logger.debug(f"GPU details unavailable: {e}")

        # Cache result
        cls._cached_result = result

        # Log summary
        logger.info("📊 Resource Detection Summary:")
        logger.info(f"   Platform: {result['platform']} ({result['platform_version']})")
        logger.info(f"   CPU Cores: {result['cpu_count']}")
        logger.info(f"   Available Memory: {result['available_memory_gb']:.1f}GB")
        logger.info(f"   GPU: {'✅ ' + result.get('gpu_name', 'Unknown') if result['has_gpu'] else '❌ Not available'}")
        logger.info(f"   Recommended Mode: {result['recommended_mode'].upper()}")

        return result

    @classmethod
    def get_embedding_strategy(cls) -> str:
        """
        Get recommended embedding strategy

        Returns:
            "local" or "cloud"
        """
        resources = cls.detect_resources()
        return resources["recommended_mode"]

    @classmethod
    def estimate_local_model_memory(cls, model_name: str = "all-MiniLM-L6-v2") -> float:
        """
        Estimate memory requirements for local model

        Args:
            model_name: SentenceTransformer model name

        Returns:
            Estimated memory in GB
        """
        # Rough estimates for common models
        memory_estimates = {
            "all-MiniLM-L6-v2": 0.5,  # ~500MB
            "all-mpnet-base-v2": 1.5,  # ~1.5GB
            "paraphrase-multilingual-MiniLM-L12-v2": 1.0,  # ~1GB
        }
        return memory_estimates.get(model_name, 1.0)
