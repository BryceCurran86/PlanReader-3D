"""Portable raster OCR and native-text reconciliation authority (Item 24 / F25).

Provides consistent, leak-free visual and OCR drawing text extraction across
canonical CI and runtime environments without depending on local machine state
or undeclared binary installations.

Key rules:
- Clean provider/backend interface (Tesseract, WinOCR, Null production; Mock tests-only).
- Deterministic capability detection without crashing or hardcoded paths.
- Explicit provenance on every record: backend name/version, DPI, page, viewport.
- Page & viewport spatial binding.
- Output clearly identified as OCR-derived (is_ocr_derived=True, extraction_method="raster_ocr").
- OCR publish status is CANDIDATE only — never silent CORROBORATED/FIRM authority.
- Native-text and OCR reconciliation labels are diagnostic; they do not raise firm authority.
- Fail closed when OCR backend is unavailable (never fakes text).
- Caller page_images / native_texts maps are tagged non-authority.
- 100% portable on Python 3.13 and 3.14: zero local absolute paths or machine-specific configs.
- Generic only: ZERO benchmark IDs, ground truth BOQs, or project-name heuristics.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
import asyncio
import hashlib
import math
import os
import shutil
import threading
from types import MappingProxyType
from typing import Any, Optional

from PIL import Image

from pb_migration_contracts import (
    EvidenceResolutionStatus,
    stable_contract_id,
)
from pb_source_observation_authority import PublishedSourceSnapshot

PORTABLE_RASTER_OCR_SCHEMA_VERSION = "1.0.0"

OCR_EXTRACTION_RESOLVED = "ocr_extraction_resolved"
OCR_BACKEND_UNAVAILABLE = "ocr_backend_unavailable"
OCR_LINEAGE_MISMATCH = "ocr_lineage_mismatch"
OCR_NATIVE_CONFLICT = "ocr_native_conflict"
OCR_NO_TEXT_DETECTED = "ocr_no_text_detected"
OCR_SCOPE_UNAVAILABLE = "ocr_scope_unavailable"
OCR_SOURCE_IMAGE_MISSING = "ocr_source_image_missing"
OCR_CALLER_PAGE_IMAGES_NOT_AUTHORITY = "ocr_caller_page_images_not_authority"
OCR_CALLER_NATIVE_TEXT_NOT_AUTHORITY = "ocr_caller_native_text_not_authority"
OCR_PROVISIONAL_CANDIDATE_ONLY = "ocr_provisional_candidate_only"
OCR_CONFIDENCE_UNAVAILABLE_FROM_BACKEND = "ocr_confidence_unavailable_from_backend"
OCR_BACKEND_SELECTED_RAPIDOCR_AVAILABLE = "ocr_backend_selected:rapidocr_available"
OCR_BACKEND_SELECTED_TESSERACT_AVAILABLE = "ocr_backend_selected:tesseract_available"
OCR_BACKEND_SELECTED_WINOCR_AVAILABLE = "ocr_backend_selected:tesseract_unavailable_winocr_available"
OCR_BACKEND_SELECTED_NONE_AVAILABLE = "ocr_backend_selected:no_production_ocr_backend_available"

_PRODUCER_SEAL = object()
_AUTHORITY_SEAL = object()
# Populated after Null/Tesseract/WinOCR class definitions below.
_PRODUCTION_BACKEND_TYPES: tuple[type, ...] = ()

_Key = tuple[str, str, str, str, str, Optional[str], Optional[tuple[float, float, float, float]]]


def _require_nonempty(value: object, name: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{name} must be a non-empty string")
    return text


# ---------------------------------------------------------------------------
# Backend Models and Protocols
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OCRLine:
    """One recognized line of text with bounding box and confidence.

    ``confidence`` is ``None`` when the backend engine does not expose a
    numerical confidence score at all (e.g. Windows.Media.Ocr, whose
    ``OcrWord``/``OcrLine`` types carry only ``text`` and
    ``bounding_rect`` -- no score). ``None`` must never be silently
    coerced to an invented value such as 0.5; callers that need a number
    must treat ``None`` as "not measured", not "average confidence".
    """

    text: str
    confidence: Optional[float]
    bbox_px: tuple[float, float, float, float]  # (x0, y0, x1, y1) in image pixels
    bbox_pt: Optional[tuple[float, float, float, float]] = None  # in PDF points

    def __post_init__(self) -> None:
        if self.confidence is not None and not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be between 0.0 and 1.0")


class RasterOCRBackend(ABC):
    """Abstract interface for portable raster OCR providers."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Name of the OCR backend engine."""
        ...

    @property
    @abstractmethod
    def version(self) -> str:
        """Version string of the OCR backend."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this backend is installed and executable in this environment."""
        ...

    @abstractmethod
    def extract_lines(self, image: Image.Image, dpi: int = 150) -> tuple[OCRLine, ...]:
        """Perform text recognition on the given image."""
        ...


def _run_sync(coro: Any) -> Any:
    """Run an async coroutine from synchronous code, safely, whether or not
    the calling thread already has a running asyncio event loop.

    No monkey-patching (no ``nest_asyncio``) and no nested ``asyncio.run()``
    call, which raises if a loop is already running in this thread. When no
    loop is running here, ``asyncio.run`` is used directly (the ordinary
    case). When one IS already running (e.g. this is invoked from inside an
    async web/app request handler), the coroutine instead runs to
    completion on a dedicated worker thread with its own fresh event loop.

    This function -- and therefore ``WinOCRBackend.extract_lines()``, which
    is intentionally a synchronous method -- BLOCKS THE CALLING THREAD
    until the worker thread finishes, in both branches above. That is a
    deliberate consequence of exposing a synchronous OCR API, not a defect:
    it never re-enters or touches the CALLING thread's own already-running
    loop object (avoiding the nested-``asyncio.run()`` crash that would
    otherwise occur), but it does not let that calling thread make progress
    on anything else -- including its own loop's other pending tasks --
    while it waits. A caller that needs the calling thread's event loop to
    keep servicing other work while OCR runs must invoke this synchronous
    path from a separate thread or an executor (e.g.
    ``loop.run_in_executor(None, backend.extract_lines, image)``) rather
    than calling it directly from within that loop's own coroutines.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    result_box: dict[str, Any] = {}

    def _worker() -> None:
        try:
            result_box["result"] = asyncio.run(coro)
        except BaseException as exc:  # re-raised on the caller's thread below
            result_box["error"] = exc

    thread = threading.Thread(target=_worker, name="winocr-sync-bridge", daemon=True)
    thread.start()
    thread.join()

    if "error" in result_box:
        raise result_box["error"]
    return result_box["result"]


class NullOCRBackend(RasterOCRBackend):
    """Null object backend for environments without an installed OCR engine."""

    @property
    def name(self) -> str:
        return "null_backend"

    @property
    def version(self) -> str:
        return "0.0.0"

    def is_available(self) -> bool:
        return False

    def extract_lines(self, image: Image.Image, dpi: int = 150) -> tuple[OCRLine, ...]:
        return ()


class WinOCRBackend(RasterOCRBackend):
    """Windows.Media.Ocr backend (optional native Windows runtime).

    Bridges a PIL image to a WinRT ``SoftwareBitmap`` via an in-memory PNG
    round-trip (``BitmapDecoder`` decodes real image bytes -- no bounding
    box or pixel data is invented), runs ``OcrEngine.recognize_async``, and
    converts each recognized line's own word bounding rectangles into an
    ``OCRLine``. ``Windows.Media.Ocr``'s ``OcrWord``/``OcrLine`` types
    expose only ``text`` and ``bounding_rect`` -- no confidence score of
    any kind -- so every line from this backend carries
    ``confidence=None``, never a fabricated number.
    """

    @property
    def name(self) -> str:
        return "win_ocr"

    @property
    def version(self) -> str:
        return "windows_media_ocr_1.0"

    def is_available(self) -> bool:
        if os.name != "nt":
            return False
        try:
            import winrt.windows.media.ocr  # type: ignore
            return True
        except Exception:
            return False

    def extract_lines(self, image: Image.Image, dpi: int = 150) -> tuple[OCRLine, ...]:
        if not self.is_available():
            raise RuntimeError("WinOCR backend is not available")
        return _run_sync(self._extract_lines_async(image, dpi))

    async def _extract_lines_async(self, image: Image.Image, dpi: int) -> tuple[OCRLine, ...]:
        import io

        from winrt.windows.graphics.imaging import BitmapDecoder, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG")
        png_bytes = buf.getvalue()

        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream)
        try:
            writer.write_bytes(png_bytes)
            await writer.store_async()
            await writer.flush_async()
        finally:
            writer.detach_stream()
        stream.seek(0)

        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        bitmap = SoftwareBitmap.convert(bitmap, BitmapPixelFormat.GRAY8)

        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise RuntimeError(
                "no Windows OCR language is installed for the current user profile"
            )

        result = await engine.recognize_async(bitmap)

        scale_to_pt = 72.0 / float(dpi) if dpi > 0 else 1.0
        lines: list[OCRLine] = []
        for line in result.lines:
            words = list(line.words)
            if not words:
                continue
            x0 = min(w.bounding_rect.x for w in words)
            y0 = min(w.bounding_rect.y for w in words)
            x1 = max(w.bounding_rect.x + w.bounding_rect.width for w in words)
            y1 = max(w.bounding_rect.y + w.bounding_rect.height for w in words)
            bbox_px = (float(x0), float(y0), float(x1), float(y1))
            bbox_pt = (
                round(x0 * scale_to_pt, 4),
                round(y0 * scale_to_pt, 4),
                round(x1 * scale_to_pt, 4),
                round(y1 * scale_to_pt, 4),
            )
            lines.append(
                OCRLine(
                    text=str(line.text),
                    confidence=None,
                    bbox_px=bbox_px,
                    bbox_pt=bbox_pt,
                )
            )
        return tuple(lines)


OCRBackend = RasterOCRBackend


class MockOCRBackend(RasterOCRBackend):
    """Deterministic in-memory backend for unit tests only.

    Not a production authority input. ``PortableRasterOCRProducer.from_backend``
    rejects this type; tests must use ``from_backend_for_tests``.
    """

    def __init__(
        self,
        canned_lines: Sequence[OCRLine] = (),
        *,
        is_ready: bool = True,
        version: str = "mock-1.0.0",
        fail_with: Optional[BaseException] = None,
        responder: Optional[Any] = None,
    ) -> None:
        self._lines = tuple(canned_lines)
        self._is_ready = is_ready
        self._version = version
        self._fail_with = fail_with
        # Optional test-only callable ``(image, dpi) -> lines`` for scripting
        # readings that depend on the rendered view. Ignored when None, so the
        # canned-lines behaviour is unchanged.
        self._responder = responder

    @property
    def name(self) -> str:
        return "mock_ocr"

    @property
    def version(self) -> str:
        return self._version

    def is_available(self) -> bool:
        return self._is_ready

    def extract_lines(self, image: Image.Image, dpi: int = 150) -> tuple[OCRLine, ...]:
        if not self._is_ready:
            raise RuntimeError("Mock OCR backend unavailable")
        if self._fail_with is not None:
            raise self._fail_with
        if self._responder is not None:
            return tuple(self._responder(image, dpi))
        return self._lines


class TesseractOCRBackend(RasterOCRBackend):
    """Portable Tesseract backend using standard PATH resolution or TESSERACT_CMD."""

    def __init__(self, tesseract_cmd: Optional[str] = None) -> None:
        self._custom_cmd = tesseract_cmd or os.environ.get("TESSERACT_CMD")
        # Successful probe cache is keyed to the actual executable identity.
        # This does NOT cache source OCR readings or bypass text integrity.
        self._healthy_executable_signature = None

    @property
    def name(self) -> str:
        return "tesseract"

    @property
    def version(self) -> str:
        try:
            import pytesseract
            return str(getattr(pytesseract, "__version__", "unknown"))
        except Exception:
            return "unknown"

    def _resolved_cmd(self) -> Optional[str]:
        if self._custom_cmd:
            return self._custom_cmd if os.path.exists(self._custom_cmd) else None
        return shutil.which("tesseract")

    def is_available(self) -> bool:
        try:
            import pytesseract
        except ImportError:
            return False
        cmd = self._resolved_cmd()
        if not cmd:
            return False
        try:
            info = os.stat(cmd)
        except OSError:
            return False
        signature = (
            cmd, info.st_dev, info.st_ino, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns, info.st_mode,
        )
        if self._healthy_executable_signature == signature:
            # pytesseract keeps a process-global executable path. A separate
            # OCR backend may have changed it since this instance's probe.
            pytesseract.pytesseract.tesseract_cmd = cmd
            return True
        try:
            pytesseract.pytesseract.tesseract_cmd = cmd
            test_img = Image.new("RGB", (10, 10), "white")
            pytesseract.image_to_data(test_img, output_type=pytesseract.Output.DICT)
            self._healthy_executable_signature = signature
            return True
        except Exception:
            # Failed probes must recheck and recover after engine repairs.
            self._healthy_executable_signature = None
            return False

    def extract_lines(self, image: Image.Image, dpi: int = 150) -> tuple[OCRLine, ...]:
        if not self.is_available():
            raise RuntimeError("Tesseract backend is not available")
        import pytesseract

        cmd = self._resolved_cmd()
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd

        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        n_boxes = len(data.get("text", []))
        lines: list[OCRLine] = []

        scale_to_pt = 72.0 / float(dpi) if dpi > 0 else 1.0

        for i in range(n_boxes):
            text = str(data["text"][i] or "").strip()
            if not text:
                continue
            conf_raw = float(data.get("conf", [0])[i])
            # Tesseract reports -1 for entries with no real confidence
            # (typically block/paragraph-level groupings, not text) --
            # that must read as "not measured", never a fabricated 0.5.
            conf = max(0.0, min(1.0, conf_raw / 100.0)) if conf_raw >= 0 else None
            x = float(data.get("left", [0])[i])
            y = float(data.get("top", [0])[i])
            w = float(data.get("width", [0])[i])
            h = float(data.get("height", [0])[i])
            bbox_px = (x, y, x + w, y + h)
            bbox_pt = (
                round(x * scale_to_pt, 4),
                round(y * scale_to_pt, 4),
                round((x + w) * scale_to_pt, 4),
                round((y + h) * scale_to_pt, 4),
            )
            lines.append(
                OCRLine(
                    text=text,
                    confidence=conf,
                    bbox_px=bbox_px,
                    bbox_pt=bbox_pt,
                )
            )
        return tuple(lines)


class RapidOCRBackend(RasterOCRBackend):
    """RapidOCR (ONNX Runtime, PP-OCR models) backend.

    Cross-platform, pip-installable, no external binary and no
    Windows-only runtime dependency (unlike Tesseract and WinOCR
    respectively) -- ``is_available()`` and ``extract_lines()`` behave
    identically on Windows, Linux, and macOS. Apache-2.0 licensed
    (github.com/RapidAI/RapidOCR).

    Engine construction (~30MB of bundled ONNX detection/classification/
    recognition models) is genuinely expensive -- observed ~7s on first
    use -- so it is done at most once per process via a lazily-created,
    class-level cached instance, never per ``extract_lines()`` call.
    ``is_available()`` deliberately does NOT construct the engine (that
    would pay the full cost just to answer "is this installed" -- it only
    checks that the package itself imports). A genuine construction or
    inference failure (e.g. corrupt/missing model files) surfaces as a
    real exception from ``extract_lines()``, which the producer already
    catches and reports as a CONFLICT -- the same fail-closed path every
    other backend's real extraction errors already go through.
    """

    _engine_cache: Any = None
    _engine_init_lock = threading.Lock()
    _lines_cache: OrderedDict[tuple[int, str, tuple[int, ...], float, bool], tuple[OCRLine, ...]] = OrderedDict()
    _lines_cache_lock = threading.Lock()
    _inference_lock = threading.RLock()
    _persistent_model_binding: Any = None
    _LINES_CACHE_MAX_ENTRIES = 512
    _DEFAULT_ORT_PARAMS = {
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    }

    @staticmethod
    @cache
    def _load_rapidocr() -> Any:
        import onnxruntime

        # Apply the runtime opt-out before importing the optional OCR package.
        onnxruntime.disable_telemetry_events()
        import rapidocr

        return rapidocr

    @property
    def name(self) -> str:
        return "rapid_ocr"

    @property
    def version(self) -> str:
        try:
            rapidocr = self._load_rapidocr()
            return str(getattr(rapidocr, "__version__", "unknown"))
        except Exception:
            return "unknown"

    def is_available(self) -> bool:
        try:
            self._load_rapidocr()
            return True
        except Exception:
            return False

    @classmethod
    def _get_engine(cls) -> Any:
        with cls._engine_init_lock:
            if cls._engine_cache is None:
                package = cls._load_rapidocr()
                ctor = package.RapidOCR
                from pb_ocr_model_fingerprint import prepare_from_environment, bind_loaded_engine
                prepared = prepare_from_environment(package)
                # Bound ONNX Runtime thread pools to avoid multi-core spin-wait
                # contention on small word crops (measured 1.8x-2.55x faster with
                # exact text & box parity) while preserving 0-arg test mock ctors.
                try:
                    cls._engine_cache = ctor(params=dict(cls._DEFAULT_ORT_PARAMS))
                    cls._persistent_model_binding = bind_loaded_engine(cls._engine_cache, prepared)
                except TypeError:
                    cls._engine_cache = ctor()
                    cls._persistent_model_binding = None
            return cls._engine_cache

    @classmethod
    def _reset_engine_cache_for_tests(cls) -> None:
        """Test-only: clear cached package, engine, and immutable pixel-OCR state between mocks."""
        cls._engine_cache = None
        cls._persistent_model_binding = None
        with cls._lines_cache_lock:
            cls._lines_cache.clear()
        clear = getattr(cls._load_rapidocr, "cache_clear", None)
        if callable(clear):
            clear()

    def extract_lines(
        self,
        image: Image.Image,
        dpi: int = 150,
        *,
        detect: bool = True,
    ) -> tuple[OCRLine, ...]:
        # The shared engine mutates detector configuration during a crop.
        # Serialize cache lookup, inference, restoration and cache publication
        # so identical concurrent requests see the first successful result.
        # Distinct processes still use their own model and worker pools.
        with self._inference_lock:
            return self._extract_lines_locked(image, dpi, detect=detect)

    def _extract_lines_locked(
        self, image: Image.Image, dpi: int, *, detect: bool
    ) -> tuple[OCRLine, ...]:
        if not self.is_available():
            raise RuntimeError("RapidOCR backend is not available")
        if image.width <= 0 or image.height <= 0:
            return ()
        import numpy as np

        engine = self._get_engine()
        rgb_image = image if image.mode == "RGB" else image.convert("RGB")
        array = np.asarray(rgb_image)
        cache_key: Optional[tuple[Any, ...]] = None
        pixel_context: Optional[tuple[Any, ...]] = None
        fingerprint = None
        binding = self._persistent_model_binding
        if type(self) is RapidOCRBackend and engine is RapidOCRBackend._engine_cache:
            # A bound engine must reprove its live model/configuration before
            # *either* cache is consulted. A failed proof never reuses or
            # publishes an in-memory result, even for identical RGB pixels.
            from pb_ocr_model_fingerprint import MANIFEST_ENV, MANIFEST_SHA_ENV
            fingerprint = binding.fingerprint(engine) if binding is not None else None
            verification_required = (binding is not None or bool(os.environ.get(MANIFEST_ENV))
                                     or bool(os.environ.get(MANIFEST_SHA_ENV))
                                     or bool(os.environ.get("PB_OWNER_OCR_CACHE")))
            if verification_required and fingerprint is None:
                return self._infer_lines(engine, array, dpi, detect)
            # Cache immutable OCRLine tuples strictly by exact engine identity,
            # active model/config signature, RGB pixel SHA-256, image shape,
            # DPI, and detect mode (never reusing across incompatible configs
            # or caching authorization receipts).
            pixel_context = self._pixel_context(engine, array, dpi, detect)
            cache_key = (id(engine), fingerprint, *pixel_context)
            with self._lines_cache_lock:
                cached_lines = self._lines_cache.get(cache_key)
                if cached_lines is not None:
                    self._lines_cache.move_to_end(cache_key)
                    return cached_lines
        if cache_key is not None:
            from pb_private_ocr_checkpoint import cached_rapidocr_lines
            out = cached_rapidocr_lines(
                pixel_context, backend_version=self.version, model_fingerprint=fingerprint,
                compute=lambda: self._infer_lines(engine, array, dpi, detect),
            )
        else:
            out = self._infer_lines(engine, array, dpi, detect)
        if cache_key is not None:
            with self._lines_cache_lock:
                self._lines_cache[cache_key] = out
                if len(self._lines_cache) > self._LINES_CACHE_MAX_ENTRIES:
                    self._lines_cache.popitem(last=False)
        return out

    def preread_lines(self, images, dpi=150) -> int:
        """Read several images side by side into the in-memory line cache; returns how many were added.

        ``dpi`` is one number for all of them, or one for each.

        ``extract_lines`` still owns every answer: it finds these readings under
        its own engine, configuration, pixel and DPI key. Nothing is pre-read
        when an engine is model-bound, replaced, or the host is small.
        """
        from pb_ocr_model_fingerprint import MANIFEST_ENV, MANIFEST_SHA_ENV
        from pb_parallel_ocr_reads import ORT_PARAMS, parallel_reader

        import numpy as np

        if (type(self) is not RapidOCRBackend or len(images) < 2 or self._DEFAULT_ORT_PARAMS != ORT_PARAMS
                or any(os.environ.get(name) for name in (MANIFEST_ENV, MANIFEST_SHA_ENV, "PB_OWNER_OCR_CACHE"))):
            return 0
        engine = self._get_engine()
        if self._persistent_model_binding is not None or type(engine) is not self._load_rapidocr().RapidOCR:
            return 0
        pool = parallel_reader()
        if pool is None:
            return 0
        wanted: dict[tuple[Any, ...], Any] = {}
        for image, dots in zip(images, dpi if isinstance(dpi, (list, tuple)) else [dpi] * len(images)):
            array = np.asarray(image if image.mode == "RGB" else image.convert("RGB"))
            key = (id(engine), None, *self._pixel_context(engine, array, dots, True))
            with self._lines_cache_lock:
                if key not in self._lines_cache:
                    wanted[key] = (array, dots)
        added = 0
        for (key, (array, dots)), result in zip(wanted.items(), pool.read_all([array for array, _dots in wanted.values()])):
            if result is None:
                continue  # extract_lines will read it and report its own error
            with self._lines_cache_lock:
                self._lines_cache[key] = self._infer_lines(lambda _array, _r=result: _r, array, dots, True)
                while len(self._lines_cache) > self._LINES_CACHE_MAX_ENTRIES:
                    self._lines_cache.popitem(last=False)
            added += 1
        return added

    @staticmethod
    def _pixel_context(engine, array, dpi, detect) -> tuple[Any, ...]:
        import numpy as np

        config_sig = (
            type(engine).__qualname__,
            getattr(engine, "use_det", None),
            getattr(engine, "use_cls", None),
            getattr(engine, "use_rec", None),
            getattr(engine, "text_score", None),
            getattr(engine, "box_thresh", None),
            getattr(engine, "lang_type", None),
        )
        contig = array if array.flags.c_contiguous else np.ascontiguousarray(array)
        return (config_sig, hashlib.sha256(memoryview(contig)).hexdigest(), tuple(array.shape), float(dpi), bool(detect))

    @staticmethod
    def _infer_lines(engine, array, dpi, detect) -> tuple[OCRLine, ...]:
        if detect:
            from pb_ocr_readings_kept import read

            # a finished reading handed over by preread_lines is a plain function and is not kept twice
            result = read(engine, array, "page_title") if hasattr(engine, "text_det") else engine(array)
        else:
            # RapidOCR keeps use_det on the shared engine. A word crop must
            # not leave the next page search without its detector.
            previous_det = getattr(engine, "use_det", True)
            try:
                result = engine(array, use_det=False)
            finally:
                restore = getattr(engine, "update_params", None)
                if callable(restore):
                    restore(use_det=previous_det)

        scale_to_pt = 72.0 / float(dpi) if dpi > 0 else 1.0
        lines: list[OCRLine] = []
        texts = getattr(result, "txts", None) if result is not None else None
        if not texts:
            out: tuple[OCRLine, ...] = ()
        else:
            boxes = getattr(result, "boxes", None)
            scores = getattr(result, "scores", None)
            if boxes is None:
                if detect:
                    out = ()
                else:
                    out = _ocr_lines_covering_image(texts, scores, array, scale_to_pt)
            elif scores is None:
                out = ()
            else:
                for text, box, score in zip(texts, boxes, scores):
                    text = str(text).strip()
                    if not text:
                        continue
                    xs = [float(pt[0]) for pt in box]
                    ys = [float(pt[1]) for pt in box]
                    bbox_px = (min(xs), min(ys), max(xs), max(ys))
                    bbox_pt = tuple(round(v * scale_to_pt, 4) for v in bbox_px)
                    confidence = float(score) if score is not None else None
                    lines.append(
                        OCRLine(
                            text=text,
                            confidence=confidence,
                            bbox_px=bbox_px,
                            bbox_pt=bbox_pt,
                        )
                    )
                out = tuple(lines)
        return out


def _ocr_lines_covering_image(texts, scores, array, scale_to_pt: float) -> tuple[OCRLine, ...]:
    """One recognition of an already-isolated crop, with no detector boxes.

    Each non-empty reading is kept. The caller decides whether one reading
    is required; this does not drop a second reading.
    """

    height, width = array.shape[:2]
    bbox_px = (0.0, 0.0, float(width), float(height))
    bbox_pt = tuple(round(value * scale_to_pt, 4) for value in bbox_px)
    score_list = () if scores is None else tuple(scores)
    lines: list[OCRLine] = []
    for index, text in enumerate(texts):
        text = str(text).strip()
        if not text:
            continue
        confidence = None
        if index < len(score_list) and score_list[index] is not None:
            confidence = float(score_list[index])
        lines.append(
            OCRLine(
                text=text,
                confidence=confidence,
                bbox_px=bbox_px,
                bbox_pt=bbox_pt,
            )
        )
    return tuple(lines)


# Exact production backends only — Mock and arbitrary subclasses are not authority.
_PRODUCTION_BACKEND_TYPES = (NullOCRBackend, TesseractOCRBackend, WinOCRBackend, RapidOCRBackend)


@dataclass(frozen=True)
class OCRCapabilityReport:
    """Environment capability probe report.

    ``available_backends`` and ``default_backend`` reflect the SAME
    preference order ``PortableRasterOCRProducer.from_environment()`` uses
    to select a production backend, so a caller inspecting this report and
    a caller using the factory never disagree about what is "the" backend
    for this environment.
    """

    available_backends: tuple[str, ...]
    default_backend: Optional[str]
    tesseract_available: bool
    winocr_available: bool
    rapidocr_available: bool
    pillow_available: bool

    @property
    def has_active_ocr(self) -> bool:
        return bool(self.available_backends)


def detect_ocr_capabilities() -> OCRCapabilityReport:
    """Probe runtime environment for OCR engines without raising exceptions."""
    pillow_ok = True
    try:
        from PIL import Image
    except ImportError:
        pillow_ok = False

    tess_ok = TesseractOCRBackend().is_available()
    winocr_ok = WinOCRBackend().is_available()
    rapidocr_ok = RapidOCRBackend().is_available()

    # Deterministic order matches from_environment()'s own preference --
    # see that method's docstring for why RapidOCR now ranks first.
    backends: list[str] = []
    if rapidocr_ok:
        backends.append("rapid_ocr")
    if tess_ok:
        backends.append("tesseract")
    if winocr_ok:
        backends.append("win_ocr")

    default = backends[0] if backends else None
    return OCRCapabilityReport(
        available_backends=tuple(backends),
        default_backend=default,
        tesseract_available=tess_ok,
        winocr_available=winocr_ok,
        rapidocr_available=rapidocr_ok,
        pillow_available=pillow_ok,
    )


def select_production_ocr_backend() -> tuple[RasterOCRBackend, str]:
    """Choose one installed production OCR backend deterministically.

    Selection depends only on runtime capability, never on a page, claim,
    OCR result, confidence, or benchmark identity. Callers must use the
    returned backend exactly; they must not retry a failed/no-text claim on a
    lower-priority engine.
    """

    rapid = RapidOCRBackend()
    if rapid.is_available():
        return rapid, OCR_BACKEND_SELECTED_RAPIDOCR_AVAILABLE

    tess = TesseractOCRBackend()
    if tess.is_available():
        return tess, OCR_BACKEND_SELECTED_TESSERACT_AVAILABLE

    win = WinOCRBackend()
    if win.is_available():
        return win, OCR_BACKEND_SELECTED_WINOCR_AVAILABLE

    return NullOCRBackend(), OCR_BACKEND_SELECTED_NONE_AVAILABLE


# ---------------------------------------------------------------------------
# Selectors & Records
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DocumentSnapshotLineage:
    """Document snapshot lineage reference for producer binding."""

    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str

    def __post_init__(self) -> None:
        _require_nonempty(self.document_id, "document_id")
        _require_nonempty(self.revision_id, "revision_id")
        _require_nonempty(self.source_sha256, "source_sha256")
        _require_nonempty(self.snapshot_id, "snapshot_id")


@dataclass(frozen=True)
class PortableRasterOCRSelector:
    """Consumer addressing selector for raster OCR extraction."""

    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    viewport_id: Optional[str] = None
    target_region_pt: Optional[tuple[float, float, float, float]] = None

    def __post_init__(self) -> None:
        _require_nonempty(self.document_id, "document_id")
        _require_nonempty(self.revision_id, "revision_id")
        _require_nonempty(self.source_sha256, "source_sha256")
        _require_nonempty(self.snapshot_id, "snapshot_id")
        _require_nonempty(self.page_id, "page_id")
        if self.target_region_pt is not None:
            if len(self.target_region_pt) != 4:
                raise ValueError("target_region_pt must be a 4-tuple (x0, y0, x1, y1)")
            x0, y0, x1, y1 = (float(v) for v in self.target_region_pt)
            if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
                raise ValueError("target_region_pt coordinates must be finite")
            if x1 <= x0 or y1 <= y0:
                raise ValueError("target_region_pt must have positive span")
            object.__setattr__(self, "target_region_pt", (x0, y0, x1, y1))

    @property
    def key(self) -> _Key:
        return (
            self.document_id,
            self.revision_id,
            self.source_sha256,
            self.snapshot_id,
            self.page_id,
            self.viewport_id,
            self.target_region_pt,
        )


@dataclass(frozen=True)
class RasterOCREvidenceRecord:
    """Immutable, provenance-tracked OCR evidence publication record."""

    record_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    viewport_id: Optional[str]
    target_region_pt: Optional[tuple[float, float, float, float]]
    lines: tuple[OCRLine, ...]
    full_text: str
    backend_name: str
    backend_version: str
    dpi: int
    is_ocr_derived: bool = True
    extraction_method: str = "raster_ocr"
    # None when the backend supplied no numerical confidence for ANY line
    # (e.g. WinOCR) -- never fabricated as an invented average.
    confidence: Optional[float] = None
    reconciliation_status: str = "provisional"
    schema_version: str = PORTABLE_RASTER_OCR_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _require_nonempty(self.record_id, "record_id")
        _require_nonempty(self.document_id, "document_id")
        _require_nonempty(self.revision_id, "revision_id")
        _require_nonempty(self.source_sha256, "source_sha256")
        _require_nonempty(self.snapshot_id, "snapshot_id")
        _require_nonempty(self.page_id, "page_id")
        _require_nonempty(self.backend_name, "backend_name")


@dataclass(frozen=True)
class PortableRasterOCRResult:
    """Result envelope for portable raster OCR resolution."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    record: Optional[RasterOCREvidenceRecord] = None
    schema_version: str = PORTABLE_RASTER_OCR_SCHEMA_VERSION


def _blocked(
    status: EvidenceResolutionStatus,
    reason: str,
    *extra_reasons: str,
) -> PortableRasterOCRResult:
    if status is EvidenceResolutionStatus.CORROBORATED:
        status = EvidenceResolutionStatus.ABSTAINED
    reasons = tuple(dict.fromkeys([reason, *(r for r in extra_reasons if r)]))
    return PortableRasterOCRResult(
        status=status,
        reason_codes=reasons,
        record=None,
    )


# ---------------------------------------------------------------------------
# Native / OCR Reconciliation
# ---------------------------------------------------------------------------

def normalize_text_for_reconciliation(text: Optional[str]) -> str:
    """Normalize text by stripping whitespace and non-alphanumeric punctuation."""
    if not text:
        return ""
    import re
    return re.sub(r"[\s\-_]+", "", text.strip()).upper()


def reconcile_native_and_ocr_text(
    native_text: Optional[str],
    ocr_text: Optional[str],
) -> tuple[Optional[str], str, tuple[str, ...]]:
    """Reconcile native PDF text against OCR text.

    Returns:
        (resolved_text, reconciliation_status, reason_codes)
        where reconciliation_status in {"confirmed", "provisional", "conflict_manual_review"}
    """
    clean_native = (native_text or "").strip()
    clean_ocr = (ocr_text or "").strip()

    if clean_native and clean_ocr:
        norm_native = normalize_text_for_reconciliation(clean_native)
        norm_ocr = normalize_text_for_reconciliation(clean_ocr)
        if norm_native == norm_ocr:
            return clean_native, "confirmed", ("native_ocr_reconciled_match",)
        else:
            # Native text and OCR contradict: flag for manual review, fail closed
            return None, "conflict_manual_review", (OCR_NATIVE_CONFLICT,)

    if clean_native and not clean_ocr:
        return clean_native, "confirmed", ("native_text_authoritative",)

    if clean_ocr and not clean_native:
        # OCR only: strictly provisional, never silent FIRM authority
        return clean_ocr, "provisional", ("provisional_ocr_only",)

    return None, "unresolved", (OCR_NO_TEXT_DETECTED,)


# ---------------------------------------------------------------------------
# Producer & Authority
# ---------------------------------------------------------------------------

class PortableRasterOCRAuthority:
    """Read-only exact-scope selector lookup for raster OCR evidence."""

    def __init__(
        self,
        results: Mapping[_Key, PortableRasterOCRResult],
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _AUTHORITY_SEAL:
            raise TypeError("PortableRasterOCRAuthority is producer-owned")
        self._results = MappingProxyType(dict(results))

    def resolve(self, selector: PortableRasterOCRSelector) -> PortableRasterOCRResult:
        if type(selector) is not PortableRasterOCRSelector:
            raise TypeError("selector must be PortableRasterOCRSelector")
        return self._results.get(
            selector.key,
            _blocked(
                EvidenceResolutionStatus.ABSTAINED,
                OCR_SCOPE_UNAVAILABLE,
            ),
        )


class PortableRasterOCRProducer:
    """Trusted boundary extracting and publishing portable raster OCR evidence.

    OCR records are shadow/diagnostic evidence only. Successful publish uses
    ``EvidenceResolutionStatus.CANDIDATE`` — never CORROBORATED/FIRM. Caller
    ``page_images`` / ``native_texts`` maps are not measurement authority.
    """

    def __init__(
        self,
        backend: RasterOCRBackend,
        page_images: Mapping[str, Image.Image],
        native_texts: Optional[Mapping[tuple[str, Optional[str]], str]] = None,
        default_dpi: int = 150,
        snapshot: Optional[PublishedSourceSnapshot] = None,
        *,
        _allow_test_backend: bool = False,
        _seal: object = None,
    ) -> None:
        if _seal is not _PRODUCER_SEAL:
            raise TypeError(
                "PortableRasterOCRProducer must be obtained from from_backend()"
            )
        if _allow_test_backend:
            if type(backend) is not MockOCRBackend:
                raise TypeError(
                    "from_backend_for_tests requires exact MockOCRBackend"
                )
        elif type(backend) not in _PRODUCTION_BACKEND_TYPES:
            raise TypeError(
                "backend must be exact NullOCRBackend, TesseractOCRBackend, "
                "or WinOCRBackend; MockOCRBackend requires from_backend_for_tests"
            )
        self._backend = backend
        self._page_images = MappingProxyType(dict(page_images))
        self._native_texts = MappingProxyType(dict(native_texts or {}))
        self._caller_page_images = True  # current seam: images are caller-supplied
        self._caller_native_texts = bool(native_texts)
        self._dpi = default_dpi
        self._snapshot = snapshot
        self._results: dict[_Key, PortableRasterOCRResult] = {}
        self._selection_provenance: Optional[str] = None

    @property
    def backend_selection_provenance(self) -> Optional[str]:
        """Why this producer's backend was chosen.

        ``None`` for an explicitly-supplied backend (``from_backend`` /
        ``from_backend_for_tests``) -- explicit selection needs no
        justification. Set only by ``from_environment()``.
        """
        return self._selection_provenance

    @classmethod
    def from_backend(
        cls,
        backend: Optional[RasterOCRBackend] = None,
        page_images: Optional[Mapping[str, Image.Image]] = None,
        native_texts: Optional[Mapping[tuple[str, Optional[str]], str]] = None,
        default_dpi: int = 150,
        snapshot: Optional[PublishedSourceSnapshot] = None,
    ) -> "PortableRasterOCRProducer":
        """Explicit backend selection. A caller-chosen backend is used
        exactly as given -- this method never substitutes a different one
        and never auto-detects the environment. Passing ``None`` here means
        "no OCR", not "pick one for me" -- use ``from_environment()`` for
        automatic production selection."""
        active_backend = backend if backend is not None else NullOCRBackend()
        return cls(
            backend=active_backend,
            page_images=page_images or {},
            native_texts=native_texts,
            default_dpi=default_dpi,
            snapshot=snapshot,
            _allow_test_backend=False,
            _seal=_PRODUCER_SEAL,
        )

    @classmethod
    def from_environment(
        cls,
        page_images: Optional[Mapping[str, Image.Image]] = None,
        native_texts: Optional[Mapping[tuple[str, Optional[str]], str]] = None,
        default_dpi: int = 150,
        snapshot: Optional[PublishedSourceSnapshot] = None,
    ) -> "PortableRasterOCRProducer":
        """Detect installed production backends and choose one deterministically.

        Preference order (matches ``detect_ocr_capabilities()``'s own
        ``available_backends`` ordering, so the two never disagree):

        1. ``RapidOCRBackend`` (ONNX Runtime + PP-OCR models), wherever it
           is genuinely installed. Cross-platform (works identically on
           Windows/Linux/macOS -- no external binary, no OS-specific
           runtime), Apache-2.0 licensed, and empirically the only one of
           the three that correctly recognizes short hyphenated
           architectural marks ("W-1", "D-2", etc.) against real drawing
           pages -- Tesseract was not installed in that evaluation and
           WinOCR recognized zero of them. Ranked first on that evidence,
           not merely because it happened to help one benchmark project.
        2. Tesseract, wherever it is genuinely installed and passes its own
           ``is_available()`` self-test (cross-platform, has real per-word
           confidence) -- kept as the second choice for environments where
           a user has already deliberately installed/tuned it.
        3. ``WinOCRBackend``, only when its own ``is_available()`` is True
           (which already requires ``os.name == "nt"`` and a real ``winrt``
           install -- never assumed from "we are probably on Windows").
        4. ``NullOCRBackend`` -- fail closed, never guesses a backend into
           existence.

        This is the ONLY place backend auto-selection happens. Explicit
        ``from_backend(backend=...)`` calls are never affected by this
        method or by what is installed in the environment.
        """
        chosen, reason = select_production_ocr_backend()

        producer = cls(
            backend=chosen,
            page_images=page_images or {},
            native_texts=native_texts,
            default_dpi=default_dpi,
            snapshot=snapshot,
            _allow_test_backend=False,
            _seal=_PRODUCER_SEAL,
        )
        producer._selection_provenance = reason
        return producer

    @classmethod
    def from_backend_for_tests(
        cls,
        backend: MockOCRBackend,
        page_images: Optional[Mapping[str, Image.Image]] = None,
        native_texts: Optional[Mapping[tuple[str, Optional[str]], str]] = None,
        default_dpi: int = 150,
        snapshot: Optional[PublishedSourceSnapshot] = None,
    ) -> "PortableRasterOCRProducer":
        """Test-only entry: allows MockOCRBackend. Never a production path."""

        return cls(
            backend=backend,
            page_images=page_images or {},
            native_texts=native_texts,
            default_dpi=default_dpi,
            snapshot=snapshot,
            _allow_test_backend=True,
            _seal=_PRODUCER_SEAL,
        )

    def authority(self) -> PortableRasterOCRAuthority:
        return PortableRasterOCRAuthority(self._results, _seal=_AUTHORITY_SEAL)

    def _store(
        self,
        selector: PortableRasterOCRSelector,
        result: PortableRasterOCRResult,
    ) -> PortableRasterOCRResult:
        self._results[selector.key] = result
        return result

    def publish(
        self, selector: PortableRasterOCRSelector
    ) -> PortableRasterOCRResult:
        if type(selector) is not PortableRasterOCRSelector:
            raise TypeError("selector must be PortableRasterOCRSelector")

        # 1. Validate Lineage against snapshot if bound
        if self._snapshot is not None:
            snap = getattr(self._snapshot, "snapshot", self._snapshot)
            rev = getattr(self._snapshot, "revision", None)
            snap_doc = getattr(snap, "document_id", None) or getattr(rev, "document_id", None)
            snap_rev = getattr(snap, "revision_id", None) or getattr(rev, "revision_id", None)
            snap_sha = getattr(snap, "source_sha256", None) or getattr(rev, "source_sha256", None)
            snap_id = getattr(snap, "snapshot_id", None)

            if (
                selector.document_id != snap_doc
                or selector.revision_id != snap_rev
                or selector.source_sha256 != snap_sha
                or selector.snapshot_id != snap_id
            ):
                return self._store(
                    selector,
                    _blocked(
                        EvidenceResolutionStatus.CONFLICT,
                        OCR_LINEAGE_MISMATCH,
                        "lineage_mismatch_with_snapshot",
                    ),
                )

        # 2. Check Backend Availability: Fail Closed
        if not self._backend.is_available():
            extra = [f"backend_{self._backend.name}_not_installed"]
            if self._selection_provenance is not None:
                extra.append(self._selection_provenance)
            return self._store(
                selector,
                _blocked(
                    EvidenceResolutionStatus.ABSTAINED,
                    OCR_BACKEND_UNAVAILABLE,
                    *extra,
                ),
            )

        # 3. Retrieve Source Page Image
        img = self._page_images.get(selector.page_id)
        if img is None:
            return self._store(
                selector,
                _blocked(
                    EvidenceResolutionStatus.ABSTAINED,
                    OCR_SOURCE_IMAGE_MISSING,
                    f"no_image_for_page_{selector.page_id}",
                ),
            )

        # 4. Crop target region if specified
        target_img = img
        crop_offset_pt = (0.0, 0.0)
        if selector.target_region_pt is not None:
            pt_to_px = float(self._dpi) / 72.0
            x0, y0, x1, y1 = selector.target_region_pt
            crop_box = (
                int(max(0, math.floor(x0 * pt_to_px))),
                int(max(0, math.floor(y0 * pt_to_px))),
                int(min(img.width, math.ceil(x1 * pt_to_px))),
                int(min(img.height, math.ceil(y1 * pt_to_px))),
            )
            if crop_box[2] > crop_box[0] and crop_box[3] > crop_box[1]:
                target_img = img.crop(crop_box)
                crop_offset_pt = (
                    float(crop_box[0]) * (72.0 / float(self._dpi)),
                    float(crop_box[1]) * (72.0 / float(self._dpi)),
                )

            else:
                # An empty intersection must never silently become a
                # whole-page OCR request with the wrong region lineage.
                return self._store(
                    selector,
                    _blocked(EvidenceResolutionStatus.ABSTAINED,
                             OCR_SCOPE_UNAVAILABLE, "target_region_outside_image"),
                )

        # 5. Perform OCR Extraction
        try:
            raw_lines = self._backend.extract_lines(target_img, dpi=self._dpi)
        except Exception as exc:
            return self._store(
                selector,
                _blocked(
                    EvidenceResolutionStatus.CONFLICT,
                    OCR_BACKEND_UNAVAILABLE,
                    f"extraction_error: {str(exc)}",
                ),
            )

        if crop_offset_pt != (0.0, 0.0):
            dx, dy = crop_offset_pt
            adjusted_lines = []
            for line in raw_lines:
                adj_pt = (
                    round(line.bbox_pt[0] + dx, 4),
                    round(line.bbox_pt[1] + dy, 4),
                    round(line.bbox_pt[2] + dx, 4),
                    round(line.bbox_pt[3] + dy, 4),
                ) if line.bbox_pt else None
                adjusted_lines.append(
                    OCRLine(
                        text=line.text,
                        confidence=line.confidence,
                        bbox_px=line.bbox_px,
                        bbox_pt=adj_pt,
                    )
                )
            raw_lines = tuple(adjusted_lines)

        full_text = " ".join(line.text for line in raw_lines if line.text).strip()
        if not full_text:
            return self._store(
                selector,
                _blocked(
                    EvidenceResolutionStatus.ABSTAINED,
                    OCR_NO_TEXT_DETECTED,
                ),
            )

        # 5. Native Text Reconciliation
        native_key = (selector.page_id, selector.viewport_id)
        native_text = self._native_texts.get(native_key)
        resolved_text, recon_status, recon_reasons = reconcile_native_and_ocr_text(
            native_text, full_text
        )

        if recon_status == "conflict_manual_review":
            return self._store(
                selector,
                _blocked(
                    EvidenceResolutionStatus.CONFLICT,
                    OCR_NATIVE_CONFLICT,
                    *recon_reasons,
                ),
            )

        # Average confidence only across lines that actually carry one --
        # a backend that supplies no confidence at all (e.g. WinOCR) must
        # never have one invented via an average that includes fabricated
        # zeros or defaults.
        scored_confidences = [line.confidence for line in raw_lines if line.confidence is not None]
        avg_conf: Optional[float] = (
            round(sum(scored_confidences) / len(scored_confidences), 4)
            if scored_confidences
            else None
        )

        # 6. Publish RasterOCREvidenceRecord
        payload = {
            "document_id": selector.document_id,
            "revision_id": selector.revision_id,
            "source_sha256": selector.source_sha256,
            "snapshot_id": selector.snapshot_id,
            "page_id": selector.page_id,
            "viewport_id": selector.viewport_id,
            "target_region_pt": selector.target_region_pt,
            "full_text": resolved_text or full_text,
            "backend_name": self._backend.name,
            "backend_version": self._backend.version,
            "dpi": self._dpi,
            "confidence": avg_conf,
            "reconciliation_status": recon_status,
        }
        record_id = stable_contract_id(
            "raster_ocr_evidence", payload, digest_chars=32
        )
        record = RasterOCREvidenceRecord(
            record_id=record_id,
            lines=raw_lines,
            **payload,
        )
        # OCR evidence never mints CORROBORATED/FIRM. Caller page images and
        # caller native-text maps are diagnostic inputs only.
        reasons: list[str] = [OCR_EXTRACTION_RESOLVED, OCR_PROVISIONAL_CANDIDATE_ONLY]
        reasons.extend(recon_reasons)
        if avg_conf is None:
            reasons.append(OCR_CONFIDENCE_UNAVAILABLE_FROM_BACKEND)
        if self._caller_page_images:
            reasons.append(OCR_CALLER_PAGE_IMAGES_NOT_AUTHORITY)
        if self._caller_native_texts:
            reasons.append(OCR_CALLER_NATIVE_TEXT_NOT_AUTHORITY)
        if self._selection_provenance is not None:
            reasons.append(self._selection_provenance)
        result = PortableRasterOCRResult(
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_codes=tuple(dict.fromkeys(reasons)),
            record=record,
        )
        return self._store(selector, result)


__all__ = [
    "DocumentSnapshotLineage",
    "MockOCRBackend",
    "NullOCRBackend",
    "OCRBackend",
    "OCRCapabilityReport",
    "OCRLine",
    "OCR_BACKEND_UNAVAILABLE",
    "OCR_CALLER_NATIVE_TEXT_NOT_AUTHORITY",
    "OCR_CALLER_PAGE_IMAGES_NOT_AUTHORITY",
    "OCR_EXTRACTION_RESOLVED",
    "OCR_LINEAGE_MISMATCH",
    "OCR_NATIVE_CONFLICT",
    "OCR_NO_TEXT_DETECTED",
    "OCR_PROVISIONAL_CANDIDATE_ONLY",
    "OCR_CONFIDENCE_UNAVAILABLE_FROM_BACKEND",
    "OCR_BACKEND_SELECTED_RAPIDOCR_AVAILABLE",
    "OCR_BACKEND_SELECTED_TESSERACT_AVAILABLE",
    "OCR_BACKEND_SELECTED_WINOCR_AVAILABLE",
    "OCR_BACKEND_SELECTED_NONE_AVAILABLE",
    "OCR_SCOPE_UNAVAILABLE",
    "OCR_SOURCE_IMAGE_MISSING",
    "PORTABLE_RASTER_OCR_SCHEMA_VERSION",
    "PortableRasterOCRAuthority",
    "PortableRasterOCRProducer",
    "PortableRasterOCRResult",
    "PortableRasterOCRSelector",
    "RapidOCRBackend",
    "RasterOCRBackend",
    "RasterOCREvidenceRecord",
    "TesseractOCRBackend",
    "WinOCRBackend",
    "detect_ocr_capabilities",
    "normalize_text_for_reconciliation",
    "select_production_ocr_backend",
    "reconcile_native_and_ocr_text",
]
