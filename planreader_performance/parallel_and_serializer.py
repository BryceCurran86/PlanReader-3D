"""Parallel multi-page mapper, quantized VR serializer, profiler, memory guard & startup audit (PV13–PV18)."""
from __future__ import annotations

import json
import os
import sys
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any, Callable, Iterator, Sequence, TypeVar

T = TypeVar("T")
R = TypeVar("R")


def map_pages_bounded(
    pages: Sequence[T],
    fn: Callable[[T], R],
    *,
    max_workers: int | None = None,
) -> list[R]:
    """Process independent PDF pages in deterministic order, respecting PLANREADER_RENDER_WORKERS=1 (PV13)."""
    env_workers = int(os.environ.get("PLANREADER_RENDER_WORKERS", "2") or "1")
    workers = max(1, min(8, max_workers if max_workers is not None else env_workers))
    if workers <= 1 or len(pages) <= 1:
        return [fn(p) for p in pages]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, pages))


def _quantize_value(val: Any, decimals: int, *, strip_nulls: bool = True) -> Any:
    if isinstance(val, float):
        q = round(val, decimals)
        return 0.0 if q == 0.0 else q
    if isinstance(val, list):
        return [_quantize_value(v, decimals, strip_nulls=strip_nulls) for v in val]
    if isinstance(val, dict):
        if strip_nulls:
            return {k: _quantize_value(v, decimals, strip_nulls=True) for k, v in val.items() if v is not None}
        return {k: _quantize_value(v, decimals, strip_nulls=False) for k, v in val.items()}
    return val


def quantize_vr_payload(payload: dict[str, Any], *, decimals: int = 3, strip_nulls: bool = True) -> str:
    """Quantize VR geometry floats to 1mm (3 decimal places) & optionally strip nulls to shrink JSON 30-50% (PV14)."""
    cleaned = _quantize_value(payload, decimals, strip_nulls=strip_nulls)
    return json.dumps(cleaned, separators=(",", ":"), ensure_ascii=False)


class StageProfiler:
    """Per-stage wall-clock timer with budget enforcement (PV15)."""

    def __init__(self, *, single_plan_budget_s: float = 45.0) -> None:
        self.single_plan_budget_s = float(single_plan_budget_s)
        self.timings_ms: dict[str, float] = {}

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.timings_ms[name] = round((time.perf_counter() - t0) * 1000.0, 2)

    def report(self) -> dict[str, Any]:
        total_ms = round(sum(self.timings_ms.values()), 2)
        total_s = round(total_ms / 1000.0, 3)
        return {
            "stages_ms": dict(self.timings_ms),
            "total_ms": total_ms,
            "total_s": total_s,
            "within_budget": total_s <= self.single_plan_budget_s,
            "budget_s": self.single_plan_budget_s,
        }


class BoundedMemoryCache:
    """In-memory LRU cache with strict entry & estimated byte caps for long-running sessions (PV16)."""

    def __init__(self, *, max_entries: int = 128, max_estimated_bytes: int = 64 * 1024 * 1024) -> None:
        self.max_entries = max(1, int(max_entries))
        self.max_estimated_bytes = max(1024, int(max_estimated_bytes))
        self._store: OrderedDict[str, tuple[Any, int]] = OrderedDict()
        self._bytes = 0
        self.evictions = 0

    def get(self, key: str) -> Any | None:
        item = self._store.get(key)
        if item is None:
            return None
        self._store.move_to_end(key)
        return item[0]

    def set(self, key: str, value: Any, *, estimated_bytes: int | None = None) -> None:
        size = int(estimated_bytes) if estimated_bytes is not None else len(json.dumps(value, default=str).encode("utf-8"))
        if key in self._store:
            _, old_sz = self._store.pop(key)
            self._bytes -= old_sz
        self._store[key] = (value, size)
        self._bytes += size
        while len(self._store) > self.max_entries or self._bytes > self.max_estimated_bytes:
            if not self._store:
                break
            _, (_, ev_sz) = self._store.popitem(last=False)
            self._bytes -= ev_sz
            self.evictions += 1

    def stats(self) -> dict[str, Any]:
        return {"entries": len(self._store), "estimated_bytes": self._bytes, "evictions": self.evictions}


def audit_cold_start_imports(heavy_modules: Sequence[str] = ("torch", "onnxruntime", "tensorflow", "pymupdf4llm")) -> dict[str, Any]:
    """Verify heavy optional ML/OCR stacks are not eagerly loaded at cold startup (PV18)."""
    loaded = [m for m in heavy_modules if m in sys.modules]
    return {"cold_start_clean": len(loaded) == 0, "eagerly_loaded": loaded}
