"""Segmentation: MediaPipe multiclass selfie + hair segmentation and mesh-defined facial region masks.

Entry point (docs/ARCHITECTURE.md §8): ``aesthetica.segment.segment(img, face) -> MaskSet`` (a read-only Mapping
name -> HxW float32 mask in [0,1]; see core.py for keys and the multi-pass strategy).
"""
from .core import segment, MaskSet, SEG_CLASSES  # noqa: F401
from . import regions  # noqa: F401
