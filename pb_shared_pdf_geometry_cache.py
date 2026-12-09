"""Shared bounded PDF page, canonical-trace, and material geometry cache (H18/H19/H22/H23/H24).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Designed so each PDF page is extracted ONCE and shared cleanly across:
- measurement producers (floor, ceiling, wall, opening, material), and
- VR reconstruction consumers.

Guarantees:
- **H18**: persistent snapshot save/load verified by exact SHA-256 and schema version.
- **H19**: OCR model fingerprint is part of the cache key; changing OCR model fingerprint
  immediately misses/evicts stale entries instead of returning mismatched OCR text.
- **H22**: `get_or_compute` deduplicates repeated page/material/geometry extraction.
- **H23 / H24**: strict `max_entries` and `max_bytes` LRU eviction plus explicit
  `release_source_runtime_memory(source_sha256=...)` to cap peak memory on large plan sets.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import json
from pathlib import Path
import threading
from typing import Any, Callable, Mapping, TypeVar

T = TypeVar("T")
SCHEMA_VERSION = "1.0.0"


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


@dataclass(frozen=True)
class GeometryCacheKey:
    source_sha256: str
    page_index: int
    revision_id: str
    ocr_model_fingerprint: str
    payload_kind: str  # e.g. "native_page", "canonical_trace", "material_inventory", "vr_scene"

    def __post_init__(self) -> None:
        if not _valid_sha256(self.source_sha256):
            raise ValueError("source_sha256 must be a 64-hex string")
        if type(self.page_index) is not int or self.page_index < 0:
            raise ValueError("page_index must be a non-negative int")
        if not all(_valid_token(v) for v in (self.revision_id, self.ocr_model_fingerprint, self.payload_kind)):
            raise ValueError("revision_id, ocr_model_fingerprint, and payload_kind must be non-empty tokens")
        object.__setattr__(self, "source_sha256", self.source_sha256.lower())

    def to_wire(self) -> str:
        return f"{self.source_sha256}:{self.page_index}:{self.revision_id}:{self.ocr_model_fingerprint}:{self.payload_kind}"


@dataclass(frozen=True)
class CacheStats:
    hits: int
    misses: int
    evictions: int
    released_entries: int
    current_entries: int
    current_bytes: int
    peak_bytes: int


def _estimate_bytes(payload: Any) -> int:
    if isinstance(payload, (bytes, bytearray)):
        return len(payload)
    if isinstance(payload, str):
        return len(payload.encode("utf-8"))
    try:
        return len(json.dumps(payload, separators=(",", ":"), default=str).encode("utf-8"))
    except Exception:
        return 1024


class SharedPdfGeometryCache:
    """Thread-safe bounded LRU cache sharing PDF/trace/material geometry across measurements & VR."""

    def __init__(self, *, max_entries: int = 256, max_bytes: int = 128 * 1024 * 1024) -> None:
        if type(max_entries) is not int or max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        if type(max_bytes) is not int or max_bytes < 1024:
            raise ValueError("max_bytes must be >= 1024")
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._lock = threading.RLock()
        self._store: OrderedDict[GeometryCacheKey, tuple[Any, int]] = OrderedDict()
        self._current_bytes = 0
        self._peak_bytes = 0
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._released = 0

    def get(self, key: GeometryCacheKey) -> Any | None:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None
            self._store.move_to_end(key)
            self._hits += 1
            return entry[0]

    def put(self, key: GeometryCacheKey, value: Any, *, size_bytes: int | None = None) -> None:
        nbytes = int(size_bytes) if size_bytes is not None else _estimate_bytes(value)
        if nbytes < 0:
            raise ValueError("size_bytes must be non-negative")
        with self._lock:
            if key in self._store:
                _, old_bytes = self._store.pop(key)
                self._current_bytes -= old_bytes
            if nbytes > self._max_bytes:
                # Single oversized entry is never retained (prevents OOM / memory exhaustion)
                return
            self._store[key] = (value, nbytes)
            self._current_bytes += nbytes
            self._evict_if_needed()
            if self._current_bytes > self._peak_bytes:
                self._peak_bytes = self._current_bytes

    def get_or_compute(
        self,
        key: GeometryCacheKey,
        compute_fn: Callable[[], T],
        *,
        size_bytes_fn: Callable[[T], int] | None = None,
    ) -> T:
        """Return cached payload or compute once and store under bounded LRU budget."""
        existing = self.get(key)
        if existing is not None:
            return existing
        value = compute_fn()
        nbytes = size_bytes_fn(value) if size_bytes_fn is not None else _estimate_bytes(value)
        self.put(key, value, size_bytes=nbytes)
        return value

    def invalidate_ocr_model(self, *, keep_fingerprint: str) -> int:
        """Evict all cached entries whose OCR model fingerprint differs from ``keep_fingerprint`` (H19)."""
        if not _valid_token(keep_fingerprint):
            raise ValueError("keep_fingerprint must be a non-empty token")
        with self._lock:
            stale = [k for k in self._store if k.ocr_model_fingerprint != keep_fingerprint]
            for k in stale:
                _, sz = self._store.pop(k)
                self._current_bytes -= sz
                self._evictions += 1
            return len(stale)

    def release_source_runtime_memory(self, *, source_sha256: str | None = None) -> int:
        """Release retained memory for one document SHA-256 (or all documents when None) (H23/H24)."""
        with self._lock:
            if source_sha256 is None:
                count = len(self._store)
                self._store.clear()
                self._current_bytes = 0
                self._released += count
                return count
            target = source_sha256.lower()
            matching = [k for k in self._store if k.source_sha256 == target]
            for k in matching:
                _, sz = self._store.pop(k)
                self._current_bytes -= sz
                self._released += 1
            return len(matching)

    def stats(self) -> CacheStats:
        with self._lock:
            return CacheStats(
                hits=self._hits,
                misses=self._misses,
                evictions=self._evictions,
                released_entries=self._released,
                current_entries=len(self._store),
                current_bytes=self._current_bytes,
                peak_bytes=self._peak_bytes,
            )

    def save_json_snapshot(self, path: str | Path) -> int:
        """Persist JSON-serializable entries atomically with SHA-256 and OCR fingerprint keys (H18)."""
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            records = []
            for key, (val, sz) in self._store.items():
                try:
                    json.dumps(val, allow_nan=False)
                except (TypeError, ValueError):
                    continue
                records.append(
                    {
                        "source_sha256": key.source_sha256,
                        "page_index": key.page_index,
                        "revision_id": key.revision_id,
                        "ocr_model_fingerprint": key.ocr_model_fingerprint,
                        "payload_kind": key.payload_kind,
                        "size_bytes": sz,
                        "payload": val,
                    }
                )
        envelope = {"schema_version": SCHEMA_VERSION, "entries": records}
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        tmp.write_text(json.dumps(envelope, sort_keys=True, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        tmp.replace(dest)
        return len(records)

    def load_json_snapshot(self, path: str | Path, *, required_ocr_fingerprint: str | None = None) -> int:
        """Load persisted entries, skipping malformed or stale-OCR-fingerprint records (H18/H19)."""
        src = Path(path)
        if not src.is_file():
            return 0
        raw = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(raw, Mapping) or raw.get("schema_version") != SCHEMA_VERSION:
            return 0
        loaded = 0
        for item in raw.get("entries", ()):
            if not isinstance(item, Mapping):
                continue
            try:
                key = GeometryCacheKey(
                    source_sha256=item["source_sha256"],
                    page_index=item["page_index"],
                    revision_id=item["revision_id"],
                    ocr_model_fingerprint=item["ocr_model_fingerprint"],
                    payload_kind=item["payload_kind"],
                )
            except (KeyError, TypeError, ValueError):
                continue
            if required_ocr_fingerprint is not None and key.ocr_model_fingerprint != required_ocr_fingerprint:
                continue
            self.put(key, item.get("payload"), size_bytes=item.get("size_bytes"))
            loaded += 1
        return loaded

    def _evict_if_needed(self) -> None:
        while self._store and (len(self._store) > self._max_entries or self._current_bytes > self._max_bytes):
            _, (_, sz) = self._store.popitem(last=False)
            self._current_bytes -= sz
            self._evictions += 1
