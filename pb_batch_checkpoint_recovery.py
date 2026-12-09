"""Resumable drawing-register batch & interrupted-benchmark checkpoint recovery (H17 / H21).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Provides atomic JSON checkpointing keyed by ``(batch_id, item_id, source_sha256)`` so:
- Interrupted drawing-register batches or multi-project benchmark runs resume cleanly
  without reprocessing already-completed items whose ``source_sha256`` is unchanged,
- Any item whose source SHA-256 changed since the prior checkpoint is automatically
  invalidated and re-executed (fail-closed against stale cache reuse),
- Optional ``SharedPdfGeometryCache`` releases each finished document's retained runtime
  memory immediately after completion (H23 / H24).
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import time
from typing import Any, Callable, Mapping, Sequence

from pb_shared_pdf_geometry_cache import SharedPdfGeometryCache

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
class BatchWorkItem:
    item_id: str
    source_sha256: str
    metadata: Mapping[str, Any] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if not _valid_token(self.item_id):
            raise ValueError("item_id must be a non-empty token")
        if not _valid_sha256(self.source_sha256):
            raise ValueError("source_sha256 must be a 64-hex digest")
        object.__setattr__(self, "source_sha256", self.source_sha256.lower())
        if self.metadata is None:
            object.__setattr__(self, "metadata", {})


@dataclass(frozen=True)
class BatchExecutionSummary:
    batch_id: str
    total_items: int
    resumed_from_checkpoint: int
    newly_completed: int
    failed_items: int
    results_by_item_id: Mapping[str, Any]
    errors_by_item_id: Mapping[str, str]


class ResumableBatchCheckpointStore:
    """Atomic JSON checkpoint store for drawing-register batches and benchmark runs."""

    def __init__(self, checkpoint_path: str | Path, *, batch_id: str) -> None:
        if not _valid_token(batch_id):
            raise ValueError("batch_id must be a non-empty token")
        self.checkpoint_path = Path(checkpoint_path)
        self.batch_id = batch_id
        self._records: dict[str, dict[str, Any]] = {}
        self._load_existing()

    def _load_existing(self) -> None:
        if not self.checkpoint_path.is_file():
            return
        try:
            raw = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if (
            not isinstance(raw, Mapping)
            or raw.get("schema_version") != SCHEMA_VERSION
            or raw.get("batch_id") != self.batch_id
            or not isinstance(raw.get("records"), Mapping)
        ):
            return
        self._records = {str(k): dict(v) for k, v in raw["records"].items() if isinstance(v, Mapping)}

    def _flush(self) -> None:
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": SCHEMA_VERSION,
            "batch_id": self.batch_id,
            "records": self._records,
        }
        tmp = self.checkpoint_path.with_suffix(self.checkpoint_path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        tmp.replace(self.checkpoint_path)

    def get_completed(self, item: BatchWorkItem) -> Any | None:
        rec = self._records.get(item.item_id)
        if rec is None:
            return None
        if rec.get("status") != "completed" or rec.get("source_sha256") != item.source_sha256:
            return None
        return rec.get("result")

    def record_completed(self, item: BatchWorkItem, result: Any, *, elapsed_s: float) -> None:
        self._records[item.item_id] = {
            "status": "completed",
            "source_sha256": item.source_sha256,
            "elapsed_s": round(float(elapsed_s), 4),
            "result": result,
        }
        self._flush()

    def record_failed(self, item: BatchWorkItem, error: str, *, elapsed_s: float) -> None:
        self._records[item.item_id] = {
            "status": "failed",
            "source_sha256": item.source_sha256,
            "elapsed_s": round(float(elapsed_s), 4),
            "error": str(error),
        }
        self._flush()


def run_resumable_batch(
    *,
    batch_id: str,
    checkpoint_path: str | Path,
    items: Sequence[BatchWorkItem],
    processor: Callable[[BatchWorkItem], Any],
    geometry_cache: SharedPdfGeometryCache | None = None,
    release_memory_after_each_item: bool = True,
) -> BatchExecutionSummary:
    """Execute a drawing-register or benchmark batch with atomic checkpoint resume."""
    store = ResumableBatchCheckpointStore(checkpoint_path, batch_id=batch_id)
    resumed = 0
    newly_completed = 0
    failed = 0
    results: dict[str, Any] = {}
    errors: dict[str, str] = {}

    for item in items:
        prior = store.get_completed(item)
        if prior is not None:
            resumed += 1
            results[item.item_id] = prior
            continue
        t0 = time.monotonic()
        try:
            res = processor(item)
            store.record_completed(item, res, elapsed_s=time.monotonic() - t0)
            results[item.item_id] = res
            newly_completed += 1
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            store.record_failed(item, err_msg, elapsed_s=time.monotonic() - t0)
            errors[item.item_id] = err_msg
            failed += 1
        finally:
            if geometry_cache is not None and release_memory_after_each_item:
                geometry_cache.release_source_runtime_memory(source_sha256=item.source_sha256)

    return BatchExecutionSummary(
        batch_id=batch_id,
        total_items=len(items),
        resumed_from_checkpoint=resumed,
        newly_completed=newly_completed,
        failed_items=failed,
        results_by_item_id=results,
        errors_by_item_id=errors,
    )
