"""
ML Infrastructure - Resource-Adaptive Processing

Detects available compute resources (GPU/CPU/RAM) and adapts
ML processing accordingly for optimal cost/performance.
"""
from .resource_detector import ResourceDetector
from .adaptive_embedder import AdaptiveEmbedder

__all__ = ["ResourceDetector", "AdaptiveEmbedder"]
