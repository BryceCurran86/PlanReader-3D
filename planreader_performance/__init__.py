"""PlanReader Performance Engine (PV11–PV18).

Content-addressed disk LRU cache, Shapely STRtree spatial indexing, bounded
multi-page worker pool, quantized VR JSON serializer, stage profiler, memory
pressure guard, and cold-start lazy-import auditor.
"""
from .disk_cache import ContentAddressedDiskCache
from .spatial_index import WallSpatialIndex
from .parallel_and_serializer import (
    BoundedMemoryCache,
    StageProfiler,
    audit_cold_start_imports,
    map_pages_bounded,
    quantize_vr_payload,
)

__all__ = [
    "ContentAddressedDiskCache",
    "WallSpatialIndex",
    "BoundedMemoryCache",
    "StageProfiler",
    "audit_cold_start_imports",
    "map_pages_bounded",
    "quantize_vr_payload",
]
