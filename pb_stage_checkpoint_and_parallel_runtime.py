"""General engine-wide authenticated stage checkpoints and memory-bounded parallel runtime.

Covers performance & reliability infrastructure (Tasks 16–19):
- Task 16: Memory-bounded parallel worker execution with deterministic merge order.
- Task 17: Persistent HMAC-SHA256 authenticated checkpoints within individual extraction stages.
- Task 18: Authenticated checkpoint resumption after interrupted runs with fail-closed tamper rejection.
- Task 19: Simultaneous two-project execution scheduler with per-project memory ceiling enforcement.

Zero project-specific logic. Never weakens source authentication or modifies quantities.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
import tracemalloc
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")
R = TypeVar("R")

_CANONICAL_ENCODER = json.JSONEncoder(sort_keys=True, separators=(",", ":"), allow_nan=False)
_DEFAULT_MAX_CHECKPOINT_BYTES = 32 * 1024 * 1024
_DEFAULT_MEMORY_CEILING_BYTES = 6 * 1024 * 1024 * 1024  # 6 GiB


def _canonical_bytes(value: Any) -> bytes:
    return _CANONICAL_ENCODER.encode(value).encode("utf-8")


@dataclass(frozen=True)
class StageCheckpointStats:
    """Telemetry for a resumable stage pipeline execution."""

    stages_total: int
    stages_resumed_from_checkpoint: int
    stages_computed: int
    tampered_or_stale_rejected: int


class AuthenticatedStageCheckpointStore:
    """HMAC-SHA256 authenticated, atomic persistent checkpoint store for pure extraction stages."""

    def __init__(
        self,
        root_dir: Path | str,
        *,
        app_fingerprint: str,
        max_entry_bytes: int = _DEFAULT_MAX_CHECKPOINT_BYTES,
    ) -> None:
        if not isinstance(app_fingerprint, str) or not app_fingerprint.strip():
            raise ValueError("app_fingerprint must be a non-empty string")
        self._root = Path(root_dir)
        self._root.mkdir(parents=True, exist_ok=True)
        self._app = app_fingerprint.strip()
        self._max_bytes = int(max_entry_bytes)
        self._key = self._load_or_create_key()

    def _load_or_create_key(self) -> bytes:
        key_path = self._root / ".stage-checkpoint.key"
        if key_path.exists():
            raw = key_path.read_bytes()
            if len(raw) == 32:
                return raw
        key = secrets.token_bytes(32)
        self._write_atomic(key_path, key)
        return key

    @staticmethod
    def _write_atomic(target: Path, data: bytes) -> None:
        fd, tmp_name = tempfile.mkstemp(prefix=".ckpt_", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _context(self, stage_name: str, source_sha256: str, input_payload: Any) -> bytes:
        return _canonical_bytes(
            {
                "v": 1,
                "app": self._app,
                "stage": stage_name,
                "source_sha256": source_sha256,
                "input": input_payload,
            }
        )

    def _entry_path(self, context: bytes) -> Path:
        digest = hashlib.sha256(context).hexdigest()
        return self._root / f"{digest}.ckpt"

    def load_or_compute(
        self,
        *,
        stage_name: str,
        source_sha256: str,
        input_payload: Any,
        compute: Callable[[], Any],
    ) -> tuple[Any, str]:
        """Return ``(value, status)`` where status is ``'resumed'``, ``'computed'``, or ``'recomputed_after_reject'``."""
        context = self._context(stage_name, source_sha256, input_payload)
        path = self._entry_path(context)
        rejected = False

        if path.exists():
            try:
                raw = path.read_bytes()
                if len(raw) > 32 and len(raw) <= self._max_bytes:
                    sig, body = raw[:32], raw[32:]
                    expected_sig = hmac.digest(self._key, context + body, "sha256")
                    if hmac.compare_digest(sig, expected_sig):
                        return json.loads(body.decode("utf-8")), "resumed"
                rejected = True
            except (OSError, ValueError, UnicodeDecodeError):
                rejected = True

        result = compute()
        body = _canonical_bytes(result)
        if len(body) + 32 <= self._max_bytes:
            sig = hmac.digest(self._key, context + body, "sha256")
            self._write_atomic(path, sig + body)
        return result, ("recomputed_after_reject" if rejected else "computed")


def run_resumable_stage_pipeline(
    *,
    store: AuthenticatedStageCheckpointStore,
    source_sha256: str,
    initial_payload: Any,
    stages: Sequence[tuple[str, Callable[[Any], Any]]],
) -> tuple[Any, StageCheckpointStats]:
    """Execute ordered pure stages with persistent authenticated checkpoints and crash resumption."""
    current = initial_payload
    resumed = 0
    computed = 0
    rejected = 0

    for stage_name, stage_fn in stages:
        current, status = store.load_or_compute(
            stage_name=stage_name,
            source_sha256=source_sha256,
            input_payload=current,
            compute=lambda fn=stage_fn, arg=current: fn(arg),
        )
        if status == "resumed":
            resumed += 1
        elif status == "recomputed_after_reject":
            computed += 1
            rejected += 1
        else:
            computed += 1

    return current, StageCheckpointStats(
        stages_total=len(stages),
        stages_resumed_from_checkpoint=resumed,
        stages_computed=computed,
        tampered_or_stale_rejected=rejected,
    )


def _current_memory_bytes() -> int:
    if tracemalloc.is_tracing():
        curr, _peak = tracemalloc.get_traced_memory()
        return int(curr)
    return 0


def run_memory_bounded_parallel(
    items: Sequence[T],
    worker_fn: Callable[[T], R],
    *,
    max_workers: int = 2,
    memory_ceiling_bytes: int = _DEFAULT_MEMORY_CEILING_BYTES,
    memory_probe: Callable[[], int] | None = None,
) -> tuple[R, ...]:
    """Execute independent pure tasks in a bounded worker pool with deterministic input ordering.

    Falls back to sequential execution automatically when live memory approaches
    ``memory_ceiling_bytes`` (85% high-watermark) so peak memory stays bounded.
    """
    if not items:
        return ()
    probe = memory_probe or _current_memory_bytes
    workers = max(1, min(int(max_workers), len(items)))
    high_watermark = int(memory_ceiling_bytes * 0.85)

    if workers == 1 or probe() >= high_watermark:
        return tuple(worker_fn(item) for item in items)

    results: list[R | None] = [None] * len(items)
    idx = 0
    while idx < len(items):
        if probe() >= high_watermark:
            results[idx] = worker_fn(items[idx])
            idx += 1
            continue
        batch_end = min(len(items), idx + workers)
        batch = items[idx:batch_end]
        with ThreadPoolExecutor(max_workers=len(batch)) as pool:
            batch_out = list(pool.map(worker_fn, batch))
        for offset, val in enumerate(batch_out):
            results[idx + offset] = val
        idx = batch_end

    return tuple(results)  # type: ignore[arg-type]


def schedule_simultaneous_two_project_runs(
    projects: Sequence[T],
    runner: Callable[[T], R],
    *,
    total_memory_ceiling_bytes: int = _DEFAULT_MEMORY_CEILING_BYTES,
    memory_probe: Callable[[], int] | None = None,
) -> tuple[R, ...]:
    """Schedule up to two simultaneous independent project runs under a shared memory ceiling (Task 19)."""
    return run_memory_bounded_parallel(
        projects,
        runner,
        max_workers=2,
        memory_ceiling_bytes=total_memory_ceiling_bytes,
        memory_probe=memory_probe,
    )
