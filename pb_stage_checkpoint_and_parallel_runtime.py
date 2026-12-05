"""Process-isolated parallel runtime, OS process-tree memory monitor, and secure typed stage checkpoints.

Addresses Tasks 3–9:
- Task 3: Process-isolated execution via ``multiprocessing.get_context("spawn")`` (PyMuPDF-safe; never threads).
- Task 4: Real OS process-tree memory sampling (psutil / Win32 GetProcessMemoryInfo / /proc VmRSS) polled
  continuously during execution.
- Task 5: Hard 6 GiB memory ceiling enforcement (fail-closed ``MemoryCeilingExceededError``; never silent
  serial fallback claiming parallel execution).
- Task 6: Secure checkpoint storage (private directory permissions, symlink rejection, bounded fd reads
  before allocation, atomic O_CREAT|O_EXCL key creation).
- Task 7: Exact Python type & source-identity preservation across checkpoint round-trips reusing
  ``pb_owner_native_page_checkpoint._stage_pack`` and ``_stage_object_hook``.
- Task 9: Simultaneous two-project execution with verified temporal overlap telemetry.

Zero job-specific production logic. Never weakens source authentication or modifies quantities.
"""

from __future__ import annotations

import ctypes
import hashlib
import hmac
import json
import multiprocessing
import math
import os
import secrets
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from pb_owner_native_page_checkpoint import _stage_object_hook, _stage_pack

T = TypeVar("T")
R = TypeVar("R")

_CANONICAL_ENCODER = json.JSONEncoder(sort_keys=True, separators=(",", ":"), allow_nan=False)
_DEFAULT_MAX_CHECKPOINT_BYTES = 32 * 1024 * 1024
DEFAULT_MEMORY_CEILING_BYTES = 6 * 1024 * 1024 * 1024  # 6 GiB


class MemoryCeilingExceededError(MemoryError):
    """Raised fail-closed when live OS process-tree memory exceeds the configured ceiling."""


# ---------------------------------------------------------------------------
# Task 4: Real OS process-tree memory sampling (Windows + POSIX)
# ---------------------------------------------------------------------------


if sys.platform == "win32":
    class _PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _KERNEL32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    _PSAPI = ctypes.windll.psapi  # type: ignore[attr-defined]

    def _win32_pid_memory_bytes(pid: int) -> int:
        handle = _KERNEL32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return 0
        try:
            counters = _PROCESS_MEMORY_COUNTERS_EX()
            counters.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS_EX)
            ok = _PSAPI.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
            if not ok:
                return 0
            # Prefer PrivateUsage (private commit); fall back to WorkingSetSize.
            return int(counters.PrivateUsage or counters.WorkingSetSize or 0)
        finally:
            _KERNEL32.CloseHandle(handle)
else:
    def _win32_pid_memory_bytes(pid: int) -> int:
        del pid
        return 0


def _posix_pid_rss_bytes(pid: int) -> int:
    status_path = Path(f"/proc/{int(pid)}/status")
    try:
        for line in status_path.read_text("utf-8", errors="ignore").splitlines():
            if line.startswith("VmRSS:"):
                parts = line.split()
                if len(parts) >= 2:
                    return int(parts[1]) * 1024
    except (OSError, ValueError):
        pass
    return 0


def sample_process_tree_memory_bytes(extra_pids: Sequence[int] = ()) -> int:
    """Return total OS memory (bytes) for the current process plus all child/worker processes."""
    try:
        import psutil  # type: ignore[import-untyped]

        seen: set[int] = set()
        total = 0
        root_pids = [os.getpid(), *[int(p) for p in extra_pids if p]]
        for rpid in root_pids:
            if rpid in seen:
                continue
            try:
                proc = psutil.Process(rpid)
                procs = [proc, *proc.children(recursive=True)]
            except (psutil.Error, OSError):
                continue
            for p in procs:
                if p.pid in seen:
                    continue
                seen.add(p.pid)
                try:
                    mi = p.memory_info()
                    total += int(getattr(mi, "private", 0) or mi.rss)
                except (psutil.Error, OSError):
                    continue
        if total > 0:
            return total
    except ImportError:
        pass

    pids = {os.getpid(), *(int(p) for p in extra_pids if p)}
    if sys.platform == "win32":
        return sum(_win32_pid_memory_bytes(pid) for pid in pids)
    total = sum(_posix_pid_rss_bytes(pid) for pid in pids)
    if total > 0:
        return total
    try:
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS reports bytes; Linux reports KiB.
        return int(usage if sys.platform == "darwin" else usage * 1024)
    except (ImportError, OSError):
        return 0


# ---------------------------------------------------------------------------
# Tasks 6 & 7: Secure typed authenticated stage checkpoint store
# ---------------------------------------------------------------------------


def _reject_symlink_path(path: Path) -> None:
    if path.is_symlink():
        raise ValueError(f"symlink rejected for checkpoint path: {path}")


def _read_bounded_no_follow(path: Path, max_bytes: int) -> bytes:
    """Open with O_NOFOLLOW (where supported) and reject oversized files BEFORE reading."""
    _reject_symlink_path(path)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags)
    try:
        st = os.fstat(fd)
        if st.st_size > max_bytes:
            raise ValueError(f"checkpoint exceeds max size ({st.st_size} > {max_bytes})")
        chunks: list[bytes] = []
        remaining = max_bytes + 1
        while remaining > 0:
            chunk = os.read(fd, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > max_bytes:
            raise ValueError(f"checkpoint exceeded max size during read ({len(data)} > {max_bytes})")
        return data
    finally:
        os.close(fd)


@dataclass(frozen=True)
class StageCheckpointStats:
    """Telemetry for a resumable stage pipeline execution."""

    stages_total: int
    stages_resumed_from_checkpoint: int
    stages_computed: int
    tampered_or_stale_rejected: int


class AuthenticatedStageCheckpointStore:
    """Secure HMAC-SHA256 authenticated, type-preserving persistent checkpoint store."""

    def __init__(
        self,
        root_dir: Path | str,
        *,
        app_fingerprint: str,
        max_entry_bytes: int = _DEFAULT_MAX_CHECKPOINT_BYTES,
    ) -> None:
        if not isinstance(app_fingerprint, str) or not app_fingerprint.strip():
            raise ValueError("app_fingerprint must be a non-empty string")
        root = Path(root_dir)
        _reject_symlink_path(root)
        root.mkdir(parents=True, exist_ok=True)
        if sys.platform != "win32":
            os.chmod(root, 0o700)
        self._root = root
        self._app = app_fingerprint.strip()
        self._max_bytes = int(max_entry_bytes)
        self._key = self._load_or_create_key()

    def _load_or_create_key(self) -> bytes:
        key_path = self._root / ".stage-checkpoint.key"
        _reject_symlink_path(key_path)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(str(key_path), flags, 0o600)
            try:
                key = secrets.token_bytes(32)
                os.write(fd, key)
                os.fsync(fd)
                return key
            finally:
                os.close(fd)
        except FileExistsError:
            raw = _read_bounded_no_follow(key_path, 64)
            if len(raw) != 32:
                raise ValueError("invalid checkpoint HMAC key length") from None
            return raw

    @staticmethod
    def _write_atomic(target: Path, data: bytes) -> None:
        _reject_symlink_path(target)
        fd, tmp_name = tempfile.mkstemp(prefix=".ckpt_", dir=str(target.parent))
        try:
            if sys.platform != "win32":
                os.fchmod(fd, 0o600)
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
        packed = _stage_pack(
            {
                "v": 2,
                "app": self._app,
                "stage": stage_name,
                "source_sha256": source_sha256,
                "input": input_payload,
            }
        )
        return _CANONICAL_ENCODER.encode(packed).encode("utf-8")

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
        """Return ``(value, status)`` preserving exact Python types (tuple, set, frozenset, int keys)."""
        context = self._context(stage_name, source_sha256, input_payload)
        path = self._entry_path(context)
        rejected = False

        if path.exists():
            try:
                raw = _read_bounded_no_follow(path, self._max_bytes)
                if len(raw) > 32:
                    sig, body = raw[:32], raw[32:]
                    expected_sig = hmac.digest(self._key, context + body, "sha256")
                    if hmac.compare_digest(sig, expected_sig):
                        return json.loads(body.decode("utf-8"), object_hook=_stage_object_hook), "resumed"
                rejected = True
            except (OSError, ValueError, TypeError, UnicodeDecodeError):
                rejected = True

        result = compute()
        body = _CANONICAL_ENCODER.encode(_stage_pack(result)).encode("utf-8")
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
    """Execute ordered pure stages with secure typed persistent checkpoints and crash resumption."""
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


# ---------------------------------------------------------------------------
# Tasks 3, 4, 5, 9: Spawn process-isolated parallel scheduler + OS RSS guard
# ---------------------------------------------------------------------------


def _spawn_worker_envelope(args: tuple[Callable[[Any], Any], Any]) -> tuple[Any, int, float, float]:
    """Top-level picklable worker wrapper returning ``(result, pid, start_mono, end_mono)``."""
    fn, item = args
    start_t = time.monotonic()
    res = fn(item)
    end_t = time.monotonic()
    return (res, os.getpid(), start_t, end_t)


@dataclass(frozen=True)
class ProcessParallelReport:
    """Explicit telemetry for process-isolated parallel execution (never silent serial fallback)."""

    results: tuple[Any, ...]
    execution_mode: str  # "spawn_process_pool"
    requested_workers: int
    worker_pids: tuple[int, ...]
    peak_tree_memory_bytes: int
    memory_ceiling_bytes: int
    memory_sample_count: int
    overlapped_execution_verified: bool


def _intervals_overlap(intervals: Sequence[tuple[int, float, float]]) -> bool:
    """Detect cross-worker overlap without comparing every pair of valid intervals."""
    # Keep the exact historical predicate for malformed telemetry. In
    # particular a zero-length interval inside another interval can count.
    if any(not (start < end) or not math.isfinite(start) or not math.isfinite(end)
           for _, start, end in intervals):
        for i, (pid_a, start_a, end_a) in enumerate(intervals):
            for pid_b, start_b, end_b in intervals[i + 1:]:
                if pid_a != pid_b and start_a < end_b and start_b < end_a:
                    return True
        return False

    # Until an overlap is found, the interval with the largest end is
    # sufficient: all earlier active intervals must have that same PID.
    latest_pid = None
    latest_end = -math.inf
    for pid, start, end in sorted(intervals, key=lambda row: row[1]):
        if start < latest_end and pid != latest_pid:
            return True
        if end > latest_end:
            latest_pid, latest_end = pid, end
    return False


def run_process_isolated_parallel(
    items: Sequence[T],
    worker_fn: Callable[[T], R],
    *,
    max_workers: int = 2,
    memory_ceiling_bytes: int = DEFAULT_MEMORY_CEILING_BYTES,
    memory_probe: Callable[[Sequence[int]], int] | None = None,
    poll_interval_s: float = 0.05,
) -> ProcessParallelReport:
    """Execute independent tasks in ``spawn`` isolated processes with live OS memory ceiling enforcement.

    - Uses ``multiprocessing.get_context("spawn")`` (safe for PyMuPDF / native C extensions).
    - Polls OS process-tree memory continuously while workers run.
    - Fails closed with ``MemoryCeilingExceededError`` if ceiling is exceeded (never silently falls back to serial).
    - Preserves exact deterministic input order and reports whether distinct workers genuinely overlapped.
    """
    if not items:
        return ProcessParallelReport(
            results=(),
            execution_mode="spawn_process_pool",
            requested_workers=max(1, int(max_workers)),
            worker_pids=(),
            peak_tree_memory_bytes=0,
            memory_ceiling_bytes=int(memory_ceiling_bytes),
            memory_sample_count=0,
            overlapped_execution_verified=False,
        )

    workers = max(1, min(int(max_workers), len(items)))
    ceiling = int(memory_ceiling_bytes)
    probe = memory_probe or sample_process_tree_memory_bytes

    peak_bytes = probe(())
    sample_count = 1
    if peak_bytes > ceiling:
        raise MemoryCeilingExceededError(
            f"process-tree memory {peak_bytes} bytes exceeded ceiling {ceiling} bytes before launch"
        )

    stop_event = threading.Event()
    breach_bytes: list[int] = []
    lock = threading.Lock()
    active_pids: list[int] = []

    mp_ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=workers, mp_context=mp_ctx) as pool:
        futures = [pool.submit(_spawn_worker_envelope, (worker_fn, item)) for item in items]

        def _monitor() -> None:
            nonlocal peak_bytes, sample_count
            while not stop_event.is_set():
                # Read live worker PIDs from ProcessPoolExecutor internals if available.
                proc_map = getattr(pool, "_processes", None) or {}
                live_pids = [p.pid for p in proc_map.values() if getattr(p, "pid", None)]
                mem = probe(live_pids)
                with lock:
                    sample_count += 1
                    peak_bytes = max(peak_bytes, mem)
                    if live_pids:
                        active_pids[:] = live_pids
                    if mem > ceiling:
                        breach_bytes.append(mem)
                        stop_event.set()
                        # Terminate worker processes immediately on ceiling breach.
                        for proc in list(proc_map.values()):
                            try:
                                proc.terminate()
                            except OSError:
                                pass
                        return
                stop_event.wait(poll_interval_s)

        monitor_thread = threading.Thread(target=_monitor, daemon=True)
        monitor_thread.start()
        try:
            envelopes: list[tuple[Any, int, float, float]] = []
            for fut in futures:
                if breach_bytes:
                    raise MemoryCeilingExceededError(
                        f"process-tree memory {breach_bytes[0]} bytes exceeded ceiling {ceiling} bytes"
                    )
                envelopes.append(fut.result())
        except Exception:
            if breach_bytes:
                raise MemoryCeilingExceededError(
                    f"process-tree memory {breach_bytes[0]} bytes exceeded ceiling {ceiling} bytes"
                ) from None
            raise
        finally:
            stop_event.set()
            monitor_thread.join(timeout=2.0)

    if breach_bytes:
        raise MemoryCeilingExceededError(
            f"process-tree memory {breach_bytes[0]} bytes exceeded ceiling {ceiling} bytes"
        )

    results = tuple(env[0] for env in envelopes)
    worker_pids = tuple(sorted({env[1] for env in envelopes}))
    intervals = [(env[1], env[2], env[3]) for env in envelopes]

    return ProcessParallelReport(
        results=results,
        execution_mode="spawn_process_pool",
        requested_workers=workers,
        worker_pids=worker_pids,
        peak_tree_memory_bytes=peak_bytes,
        memory_ceiling_bytes=ceiling,
        memory_sample_count=sample_count,
        overlapped_execution_verified=_intervals_overlap(intervals),
    )


def schedule_simultaneous_two_project_runs(
    projects: Sequence[T],
    runner: Callable[[T], R],
    *,
    total_memory_ceiling_bytes: int = DEFAULT_MEMORY_CEILING_BYTES,
    memory_probe: Callable[[Sequence[int]], int] | None = None,
) -> ProcessParallelReport:
    """Schedule up to two simultaneous process-isolated project runs under a hard 6 GiB OS ceiling (Task 9)."""
    return run_process_isolated_parallel(
        projects,
        runner,
        max_workers=2,
        memory_ceiling_bytes=total_memory_ceiling_bytes,
        memory_probe=memory_probe,
    )


def run_checkpointed_topology_pipeline(
    segments: Sequence[dict[str, Any]],
    *,
    store: AuthenticatedStageCheckpointStore,
    source_sha256: str,
    document_id: str,
    page_id: str,
    viewport_id: str,
    on_stage_hook: Callable[[str], None] | None = None,
) -> tuple[dict[str, Any], StageCheckpointStats]:
    """Run production W2/W3/W4 topology stages with authenticated mid-project checkpoints (Task 8).

    Checkpoints the pure Stage-A wall graph (using ``_stage_pack``/``_stage_object_hook``
    for exact tuple/int-key preservation) and deterministically executes W3 junction
    classification and W4 wall assembly on resumption without altering any authority gate.
    """
    from pb_wall_room_topology_junction_classifier import classify_junctions
    from pb_wall_room_topology_stage_a import build_wall_graph_for_viewport
    from pb_wall_room_topology_wall_assembly import assemble_wall_topology

    resumed = 0
    computed = 0
    rejected = 0

    def _compute_stage_a() -> dict[str, Any]:
        if on_stage_hook is not None:
            on_stage_hook("stage_a_wall_graph")
        return build_wall_graph_for_viewport(segments)

    graph, status_a = store.load_or_compute(
        stage_name="prod_stage_a_wall_graph",
        source_sha256=source_sha256,
        input_payload=list(segments),
        compute=_compute_stage_a,
    )
    if status_a == "resumed":
        resumed += 1
    elif status_a == "recomputed_after_reject":
        computed += 1
        rejected += 1
    else:
        computed += 1

    if on_stage_hook is not None:
        on_stage_hook("w3_junction_classification")
    junctions, relationships = classify_junctions(
        graph,
        document_id=document_id,
        page_id=page_id,
        viewport_id=viewport_id,
    )
    computed += 1

    if on_stage_hook is not None:
        on_stage_hook("w4_wall_assembly")
    walls, rekeyed_junctions = assemble_wall_topology(
        graph,
        junctions,
        relationships,
        viewport_id=viewport_id,
    )
    computed += 1

    stats = StageCheckpointStats(
        stages_total=3,
        stages_resumed_from_checkpoint=resumed,
        stages_computed=computed,
        tampered_or_stale_rejected=rejected,
    )
    return {
        "graph": graph,
        "junctions": rekeyed_junctions,
        "relationships": relationships,
        "walls": walls,
    }, stats
