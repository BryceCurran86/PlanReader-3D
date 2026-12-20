"""Page reading done ahead of one source run, in other processes.

Reading a sheet (its lines and words, whether each can be seen, its views, its raster wall lines) needs only the PDF and
the page number, and took about a minute and a half of a Maryborough run, one page after another. A run may therefore
start a few worker processes that read the pages while it is busy with something else.

The workers call the same functions on the same bytes: each checks the SHA-256 of the PDF it opened, and every value
comes back as a private copy. No source, receipt table or authority object crosses the process boundary, and a run that
has no workers, or loses one, computes the value itself.
"""
from __future__ import annotations

from concurrent.futures import Future, ProcessPoolExecutor
from contextlib import contextmanager
import gc
import hashlib
import multiprocessing
import multiprocessing.context
import multiprocessing.spawn
import os
from pathlib import Path
import pickle
import threading
from typing import Any, Callable, Iterator, Optional

MISSING = object()
RENDER_DPI = 144
# Speculation must not retain every packed page while the canonical tracer runs.
_MAX_BUFFER_BYTES = 64 * 1024 * 1024

_ACTIVE: Optional["SourceRunWorkers"] = None
_DOCUMENT: Any = None
_SOURCE: Optional[tuple[str, str, bytes]] = None


# --- in the worker -----------------------------------------------------------------------------------------------

def _end_with_the_run() -> None:
    """A run that was stopped from outside cannot stop its workers, so each worker watches for that itself."""
    run = multiprocessing.parent_process()
    if run is not None:
        run.join()
        os._exit(1)


def _open_source(pdf_path: str, source_sha256: str) -> None:
    global _DOCUMENT, _SOURCE
    import fitz

    threading.Thread(target=_end_with_the_run, daemon=True).start()
    payload = Path(pdf_path).read_bytes()
    if hashlib.sha256(payload).hexdigest() != source_sha256:
        raise ValueError("source PDF changed before a worker opened it")
    _SOURCE = (pdf_path, source_sha256, payload)
    _DOCUMENT = fitz.open(stream=payload, filetype="pdf")


def _packed(value: Any) -> bytes:
    return pickle.dumps(value, pickle.HIGHEST_PROTOCOL)


def _read_views(page_number: int) -> dict[tuple, bytes]:
    from pb_page_source_digest import page_source_digest
    from pb_viewport_segmentation import segment_page_viewports

    page = _DOCUMENT[page_number - 1]
    digest = page_source_digest(page)
    if digest is None:
        return {}
    views = segment_page_viewports(page, page_number=page_number)
    for view in views:
        view._producer_token, view._producer_fingerprint = None, ""  # stamped again by the run's own reader
    return {("views", digest, page_number): _packed(views)}


def _read_page(page_number: int, finish_text: bool) -> dict[tuple, bytes]:
    import fitz

    from pb_raster_visible_segment_detector import detect_axis_aligned_raster_segments
    from pb_source_observation_authority import _decode_native_page_for_cache
    from pb_source_visibility_authority import _derive_visibility_page

    _path, sha, payload = _SOURCE
    decoded = _decode_native_page_for_cache(_DOCUMENT, page_number, checkpoint_source_sha256=sha)
    out = {("decoded", sha, page_number): _packed(decoded)}
    page = _DOCUMENT[page_number - 1]
    seen = None
    if not decoded.failed and decoded.native_page is not None:
        seen = _derive_visibility_page(
            page, native_page=decoded.native_page,
            **({"source_native_finish_text_shadow": True} if finish_text else {}),
        )
        out[("visible", sha, page_number, finish_text, False)] = _packed(seen)
    if page.get_images() or seen is None or not seen.visible_segments:
        # Reading a rotated page leaves its document edited in name only; render from a fresh one, as the run does.
        with fitz.open(stream=payload, filetype="pdf") as clean:
            scale = RENDER_DPI / 72.0
            png = clean[page_number - 1].get_pixmap(
                matrix=fitz.Matrix(scale, scale), alpha=False, annots=False,
            ).tobytes("png")
        out[("render", sha, page_number, float(RENDER_DPI))] = _packed(png)
        out[("raster_lines", hashlib.sha256(png).hexdigest(), RENDER_DPI)] = _packed(
            detect_axis_aligned_raster_segments(png, dpi=RENDER_DPI))
    return out


def _run_apart(target: str, kwargs: dict[str, Any]) -> bytes:
    """One whole step of the run, read from the PDF by this process alone."""
    from importlib import import_module

    module, name = target.split(":")
    with survivors_set_aside():
        return _packed(getattr(import_module(module), name)(_SOURCE[0], **kwargs))


# --- in the run --------------------------------------------------------------------------------------------------

_READER_NAME = "plan-reader-worker"
_preparation_data = multiprocessing.spawn.get_preparation_data


def _reader_preparation_data(name: str) -> dict:
    """What a new process is told. A reader needs only this module, and never the script that started the run.

    Under Streamlit that script is the whole app, or a page that is gone: each reader would run it first, or die on it."""
    told = _preparation_data(name)
    if name.startswith(_READER_NAME):
        told.pop("init_main_from_path", None)
        told.pop("init_main_from_name", None)
    return told


multiprocessing.spawn.get_preparation_data = _reader_preparation_data


class _ReaderContext(multiprocessing.context.SpawnContext):
    """Spawned processes that carry the readers' name."""

    @staticmethod
    def Process(*args: Any, **kwargs: Any) -> Any:  # noqa: N802 - the name multiprocessing calls
        process = multiprocessing.context.SpawnProcess(*args, **kwargs)
        process.name = f"{_READER_NAME}-{process.name}"
        return process


class SourceRunWorkers:
    """The reading jobs of one run; ``take`` hands each value over once and never raises for a lost worker."""

    def __init__(self, pdf_path: Path, source_sha256: str, workers: int) -> None:
        self._source = (str(Path(pdf_path).resolve()), source_sha256)
        self._workers = max(1, int(workers))
        self._pool: Optional[ProcessPoolExecutor] = None
        self._jobs: dict[tuple, Future] = {}
        self._values: dict[tuple, bytes] = {}
        self._apart: dict[str, tuple[bytes, ProcessPoolExecutor, Future]] = {}
        self._reading_processes: list = []
        # Called once with the room areas as soon as they are measured, while the surfaces are still being read.
        self.when_rooms_measured: Optional[Callable[[tuple], None]] = None
        # Whether the machine can hold a step that needs this much memory.
        self.has_memory: Callable[[int], bool] = lambda _needs_kb: True
        self._waiting: dict[str, tuple[int, dict[str, Any]]] = {}
        self._ending: list = []

    @property
    def source_sha256(self) -> str:
        return self._source[1]

    def rooms_measured(self, room_area_quantities: tuple) -> None:
        tell, self.when_rooms_measured = self.when_rooms_measured, None
        if tell is not None:
            tell(room_area_quantities)

    def _open_pool(self, workers: int) -> ProcessPoolExecutor:
        return ProcessPoolExecutor(
            workers, mp_context=_ReaderContext(),
            initializer=_open_source, initargs=self._source,
        )

    def _submit(self, job: tuple, function: Callable, *args: Any) -> None:
        if job in self._jobs:
            return
        if job[0] in ("page", "views"):
            # The caller can always read a page itself. Bound pending/result
            # futures even when a long canonical trace precedes ingestion.
            pending = sum(key[0] in ("page", "views") and future is not _DELIVERED
                          for key, future in self._jobs.items())
            if pending >= 2 * self._workers:
                return
        if self._pool is None:
            self._pool = self._open_pool(self._workers)
        try:
            self._jobs[job] = self._pool.submit(function, *args)
        except RuntimeError:  # a broken pool: the run reads the page itself
            pass

    def read_views(self, page_numbers) -> None:
        for number in page_numbers:
            self._submit(("views", number), _read_views, number)

    def read_pages(self, page_numbers, *, finish_text: bool) -> None:
        for number in page_numbers:
            self._submit(("page", number), _read_page, number, finish_text)

    def take(self, job: tuple, key: tuple) -> Any:
        future = self._jobs.get(job)
        if future is not None and key not in self._values:
            # A job nobody has begun is quicker done here than waited for.
            if future.cancel():
                del self._jobs[job]
            else:
                try:
                    values = future.result()
                    # Consume the requested value directly. Keep optional
                    # sibling artifacts only inside a fixed byte budget.
                    requested = values.get(key)
                    remaining = _MAX_BUFFER_BYTES - sum(map(len, self._values.values()))
                    for sibling, value in values.items():
                        if sibling != key and sibling not in self._values and len(value) <= remaining:
                            self._values[sibling] = value
                            remaining -= len(value)
                    if requested is not None:
                        return pickle.loads(requested)
                except Exception:  # noqa: BLE001 - the run computes whatever a worker could not deliver
                    pass
                finally:
                    self._jobs[job] = _DELIVERED
        packed = self._values.pop(key, None)
        return MISSING if packed is None else pickle.loads(packed)

    def finish_reading(self) -> None:
        """Stop the readers once they end what they are on, and drop what nobody asked for."""
        if self._pool is not None:
            self._reading_processes.extend((getattr(self._pool, "_processes", None) or {}).values())
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        self._jobs.clear()
        self._values.clear()

    def start_apart(self, target: str, *, by_a_reader: bool = False, needs_kb: int = 0, **kwargs: Any) -> None:
        """Run ``module:function(pdf_path, **kwargs)`` in a process of its own while this one carries on.

        ``by_a_reader`` leaves it to a page reader that has no page left to read. A step there is no memory for waits
        for ``start_waiting``. The process ends with its step, so its memory is free again before the result is read."""
        if target in self._apart:
            return
        if by_a_reader:
            if not self.has_memory(needs_kb):
                return
            job = ("apart", target)
            self._submit(job, _run_apart, target, kwargs)
            future = self._jobs.pop(job, None)
            if future is not None:
                self._apart[target] = (_packed(kwargs), None, future)
        elif self.has_memory(needs_kb):
            self._waiting.pop(target, None)
            pool = self._open_pool(1)
            self._apart[target] = (_packed(kwargs), pool, pool.submit(_run_apart, target, kwargs))
            self._ending.extend((getattr(pool, "_processes", None) or {}).values())
            pool.shutdown(wait=False)
        else:
            self._waiting[target] = (needs_kb, kwargs)

    def start_waiting(self) -> None:
        """Start what had to wait, as far as there is memory for it now."""
        for target, (needs_kb, kwargs) in tuple(self._waiting.items()):
            self.start_apart(target, needs_kb=needs_kb, **kwargs)

    def take_apart(self, target: str, **kwargs: Any) -> Any:
        """Its result, or MISSING unless it ran to its end with exactly these arguments."""
        self._waiting.pop(target, None)
        started = self._apart.pop(target, None)
        if started is None:
            return MISSING
        asked, pool, future = started
        try:
            # One nobody has begun is quicker done here than waited for.
            if pickle.loads(asked) != kwargs or (pool is None and future.cancel()):
                return MISSING
            return pickle.loads(future.result())
        except Exception:  # noqa: BLE001 - the run then takes the step itself, and meets the same error there
            return MISSING

    def close(self) -> None:
        self.finish_reading()
        for process in (*self._reading_processes, *self._ending):
            process.terminate()
        self._reading_processes.clear()
        self._ending.clear()
        self._waiting.clear()
        self._apart.clear()


class _Delivered:
    @staticmethod
    def cancel() -> bool:
        return False

    @staticmethod
    def result() -> dict:
        return {}


_DELIVERED: Any = _Delivered()


def _set_survivors_aside(phase: str, info: dict) -> None:
    if phase == "stop" and info.get("generation") == 2:
        gc.freeze()


@contextmanager
def survivors_set_aside() -> Iterator[None]:
    """What a full garbage collection finds alive is not walked again until ``gc.unfreeze()``.

    The source records of a run live to its end. Without this every automatic full collection walks all of them
    again: 210 s of a 1,261 s Maryborough run. Objects set aside are still freed as soon as nothing refers to them;
    only cycles among them wait.
    """
    gc.callbacks.append(_set_survivors_aside)
    try:
        yield
    finally:
        gc.callbacks.remove(_set_survivors_aside)
        gc.unfreeze()


@contextmanager
def source_run_workers(pdf_path: Path, *, workers: Optional[int] = None) -> Iterator[Optional[SourceRunWorkers]]:
    """Let workers read the pages of this PDF while the block runs. ``workers=0`` reads everything in the run."""
    global _ACTIVE
    if workers is None:
        try:
            workers = int(os.environ.get("PB_SOURCE_RUN_WORKERS", ""))
        except ValueError:
            workers = min(3, (os.cpu_count() or 1) - 1)
        from pb_source_memory_budget import available_physical_bytes, automatic_source_workers
        workers = automatic_source_workers(workers, available_physical_bytes(), os.cpu_count())
    if workers < 1 or _ACTIVE is not None:
        yield _ACTIVE
        return
    # Hash incrementally: the coordinator does not need its own complete
    # transient PDF copy before each reader opens the authenticated bytes.
    with Path(pdf_path).open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    _ACTIVE = SourceRunWorkers(pdf_path, digest, workers)
    try:
        yield _ACTIVE
    finally:
        active, _ACTIVE = _ACTIVE, None
        active.close()


def active_workers() -> Optional[SourceRunWorkers]:
    return _ACTIVE


def read_apart(target: str, source_sha256: str, **kwargs: Any) -> Any:
    """The result another process of this run has for ``target`` on exactly these bytes, or MISSING."""
    if _ACTIVE is None or _ACTIVE.source_sha256 != source_sha256:
        return MISSING
    return _ACTIVE.take_apart(target, **kwargs)


def ready_value(job: tuple, key: tuple) -> Any:
    """What a worker of this run already read, or MISSING."""
    return MISSING if _ACTIVE is None else _ACTIVE.take(job, key)


__all__ = [
    "MISSING", "SourceRunWorkers", "active_workers", "read_apart", "ready_value", "source_run_workers", "survivors_set_aside",
]
