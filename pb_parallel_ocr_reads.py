"""Read several images with OCR side by side, with the same words, boxes and scores as one at a time.

Every reader has the portable backend's own settings (two inference threads, same models); nothing is shrunk, skipped
or re-tuned. On a host without enough processors or free memory, ``shared_reader`` gives the ordinary single reader.
"""
from __future__ import annotations

import hashlib
import os
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Sequence

from pb_ocr_readings_kept import ReaderThatRemembers, read

MAX_READERS = 3
THREADS_PER_READER = 2
# Three readers peaked 1.6 GB above start-up on A3 title strips and a whole sheet; keep half a gigabyte spare.
BYTES_PER_READER = 700 * 1024**2
SPARE_BYTES = 512 * 1024**2
MAX_AHEAD_BYTES = 160 * 1024**2      # page images waiting to be read ahead of need
ORT_PARAMS = {
    "EngineConfig.onnxruntime.intra_op_num_threads": THREADS_PER_READER,
    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
}
_LOCK = threading.Lock()
_POOL: "ParallelReader | None" = None


def _container_limit() -> int | None:
    """Memory limit of the container this runs in, when there is one."""
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            return int(Path(path).read_text().strip())
        except (OSError, ValueError):
            continue
    return None


def _free_bytes() -> int:
    """Physical memory available now; 0 when the system does not say."""
    try:
        if os.name == "nt":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
                    (name, ctypes.c_uint64) for name in ("total", "free", "a", "b", "c", "d", "e")]

            status = Status(length=ctypes.sizeof(Status))
            return int(status.free) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else 0
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except Exception:  # noqa: BLE001 - unknown memory means no parallel reading
        pass
    return 0


def usable_memory_bytes() -> int:
    """Memory this process may still use: what is free, or the container's limit when that is smaller."""
    free, limit = _free_bytes(), _container_limit()
    return min(free, limit if limit is not None else free)


def reader_count() -> int:
    """How many readers this host can run side by side; 1 whenever that is not clearly affordable."""
    usable = usable_memory_bytes() - SPARE_BYTES
    try:
        cpus = len(os.sched_getaffinity(0))
    except AttributeError:
        cpus = os.cpu_count() or 1
    return max(1, min(MAX_READERS, cpus // THREADS_PER_READER, usable // BYTES_PER_READER))


class ParallelReader:
    """A few identical RapidOCR engines. Calling it reads one image; ``read_all`` reads many, results in order."""

    def __init__(self, count: int) -> None:
        from rapidocr import RapidOCR

        self._engines = [RapidOCR(params=dict(ORT_PARAMS)) for _ in range(count)]
        self._idle: "queue.Queue[Any]" = queue.Queue()
        for engine in self._engines:
            self._idle.put(engine)
        self._ahead: dict[bytes, Any] = {}
        self._ahead_bytes = 0
        self._ahead_workers: ThreadPoolExecutor | None = None

    @staticmethod
    def _key(image: Any) -> bytes:
        return hashlib.sha256(repr((image.shape, str(image.dtype))).encode() + image.tobytes()).digest()

    def begin(self, images: Sequence[Any]) -> None:
        """Start reading images that will be asked for later; the later call with the same pixels gets this reading."""
        for image in images:
            key = self._key(image)
            if key in self._ahead or self._ahead_bytes + image.nbytes > MAX_AHEAD_BYTES:
                continue
            if self._ahead_workers is None:
                self._ahead_workers = ThreadPoolExecutor(max_workers=len(self._engines))
            self._ahead_bytes += image.nbytes
            self._ahead[key] = (self._ahead_workers.submit(self._read_now, image), image.nbytes)

    def forget_ahead(self) -> None:
        """Drop readings nobody asked for."""
        for future, _size in self._ahead.values():
            future.cancel()
        self._ahead.clear()
        self._ahead_bytes = 0

    def __call__(self, image: Any) -> Any:
        begun = self._ahead.pop(self._key(image), None) if self._ahead else None
        if begun is not None:
            self._ahead_bytes -= begun[1]
            return begun[0].result()
        return self._read_now(image)

    def _read_now(self, image: Any) -> Any:
        engine = self._idle.get()
        try:
            return read(engine, image, "side_by_side")
        finally:
            self._idle.put(engine)

    def read_all(self, images: Sequence[Any]) -> list[Any]:
        def read(image: Any) -> Any:
            try:
                return self(image)
            except Exception:  # noqa: BLE001 - one unreadable image must not lose the others
                return None

        if len(images) < 2:
            return [read(image) for image in images]
        with ThreadPoolExecutor(max_workers=len(self._engines)) as workers:
            return list(workers.map(read, images))


def parallel_reader() -> ParallelReader | None:
    """The process-wide parallel reader, or ``None`` when this host should read one image at a time."""
    global _POOL
    with _LOCK:
        if _POOL is None:
            count = reader_count()
            if count < 2:
                return None
            _POOL = ParallelReader(count)
        return _POOL


def shared_reader() -> Any:
    """The parallel reader where it is affordable, otherwise an ordinary RapidOCR engine."""
    pool = parallel_reader()
    if pool is not None:
        return pool
    from rapidocr import RapidOCR

    return ReaderThatRemembers(RapidOCR())


_READER_STEPS = ("use_det", "use_cls", "use_rec")


def read_without_looking_for_text(engine: Any, image: Any) -> Any:
    """Read an image that is nothing but one piece of text. The reader keeps such a setting for good, so its own are put back."""
    if isinstance(engine, ParallelReader):
        one = engine._idle.get()
        try:
            return read_without_looking_for_text(one, image)
        finally:
            engine._idle.put(one)
    one = vars(engine).get("_engine", engine) if hasattr(engine, "__dict__") else engine
    own = {step: getattr(one, step) for step in _READER_STEPS if hasattr(one, step)}
    try:
        return one(image, use_det=False, use_cls=False, use_rec=True)
    finally:
        for step, value in own.items():
            setattr(one, step, value)


def read_all(engine: Any, images: Sequence[Any]) -> list[Any]:
    """Read every image with ``engine``, side by side when it can; an unreadable image gives ``None``."""
    if isinstance(engine, ParallelReader):
        return engine.read_all(images)
    out = []
    for image in images:
        try:
            out.append(engine(image))
        except Exception:  # noqa: BLE001
            out.append(None)
    return out
