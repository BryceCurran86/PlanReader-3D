"""Content-addressed SHA-256 disk-backed LRU cache for PDF geometry & overlays (PV11)."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Callable


class ContentAddressedDiskCache:
    """Atomic, gzip-compressed, size-capped disk LRU cache keyed by SHA-256."""

    def __init__(self, cache_dir: Path | str, *, max_bytes: int = 256 * 1024 * 1024) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max(64 * 1024, int(max_bytes))
        self.hits = 0
        self.misses = 0

    @staticmethod
    def make_key(*parts: Any) -> str:
        raw = json.dumps(parts, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def _entry_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json.gz"

    def get(self, key: str) -> Any | None:
        path = self._entry_path(key)
        if not path.is_file():
            self.misses += 1
            return None
        try:
            data = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
            now = time.time()
            os.utime(path, (now, now))
            self.hits += 1
            return data
        except Exception:
            path.unlink(missing_ok=True)
            self.misses += 1
            return None

    def put(self, key: str, value: Any) -> Path:
        raw = gzip.compress(json.dumps(value, separators=(",", ":")).encode("utf-8"), compresslevel=5)
        target = self._entry_path(key)
        tmp = self.cache_dir / f".{key}.{os.getpid()}.tmp"
        tmp.write_bytes(raw)
        tmp.replace(target)
        self._evict_if_needed()
        return target

    def get_or_compute(self, key: str, compute_fn: Callable[[], Any]) -> Any:
        cached = self.get(key)
        if cached is not None:
            return cached
        val = compute_fn()
        self.put(key, val)
        return val

    def _evict_if_needed(self) -> int:
        files = [p for p in self.cache_dir.glob("*.json.gz") if p.is_file()]
        total = sum(p.stat().st_size for p in files)
        if total <= self.max_bytes:
            return 0
        # Evict oldest-accessed files first
        files.sort(key=lambda p: p.stat().st_mtime)
        evicted = 0
        for p in files:
            if total <= self.max_bytes:
                break
            sz = p.stat().st_size
            p.unlink(missing_ok=True)
            total -= sz
            evicted += 1
        return evicted

    def stats(self) -> dict[str, Any]:
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(self.hits / total, 4) if total else 0.0,
            "entries": len(list(self.cache_dir.glob("*.json.gz"))),
        }
