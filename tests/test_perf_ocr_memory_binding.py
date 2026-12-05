"""Source-free regressions for verified OCR cache identity and failed inference."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import threading

import pytest
from PIL import Image

from pb_portable_raster_ocr_authority import RapidOCRBackend, OCRLine
from pb_ocr_model_fingerprint import MANIFEST_ENV, MANIFEST_SHA_ENV


@pytest.fixture
def runtime(monkeypatch):
    engine = SimpleNamespace(use_det=True, use_cls=True, use_rec=True)
    state = SimpleNamespace(fingerprint="a" * 64, calls=0, text="A", fail=None)
    binding = SimpleNamespace(fingerprint=lambda loaded: state.fingerprint if loaded is engine else None)
    monkeypatch.setattr(RapidOCRBackend, "_engine_cache", engine)
    monkeypatch.setattr(RapidOCRBackend, "_persistent_model_binding", binding)
    monkeypatch.setattr(RapidOCRBackend, "_lines_cache", OrderedDict())
    monkeypatch.setattr(RapidOCRBackend, "_load_rapidocr", staticmethod(lambda: SimpleNamespace(__version__="test")))
    for name in (MANIFEST_ENV, MANIFEST_SHA_ENV, "PB_OWNER_OCR_CACHE", "PB_OWNER_OCR_CACHE_APP"):
        monkeypatch.delenv(name, raising=False)

    def infer(loaded, array, dpi, detect):
        assert loaded is engine
        state.calls += 1
        if state.fail is not None:
            error, state.fail = state.fail, None
            raise error
        return (OCRLine(state.text, 1., (0., 0., 1., 1.)),)

    monkeypatch.setattr(RapidOCRBackend, "_infer_lines", staticmethod(infer))
    return RapidOCRBackend(), state, Image.new("RGB", (8, 8))


def test_verified_memory_hit_reproves_fingerprint_and_isolates_changed_config(runtime):
    backend, state, image = runtime
    first = backend.extract_lines(image)
    assert backend.extract_lines(image) is first
    assert state.calls == 1
    state.fingerprint = "b" * 64
    state.text = "B"
    second = backend.extract_lines(image)
    assert second[0].text == "B" and state.calls == 2
    assert backend.extract_lines(image) is second
    state.fingerprint = None
    state.text = "C"
    assert backend.extract_lines(image)[0].text == "C"
    state.text = "D"
    assert backend.extract_lines(image)[0].text == "D"
    assert state.calls == 4
    assert len(backend._lines_cache) == 2


def test_requested_verification_without_binding_never_uses_legacy_memory_cache(runtime, monkeypatch):
    backend, state, image = runtime
    monkeypatch.setattr(RapidOCRBackend, "_persistent_model_binding", None)
    first = backend.extract_lines(image)
    assert backend.extract_lines(image) is first
    monkeypatch.setenv(MANIFEST_ENV, "unverified-model.json")
    state.text = "NEW"
    assert backend.extract_lines(image)[0].text == "NEW"
    assert backend.extract_lines(image)[0].text == "NEW"
    assert state.calls == 3
    assert len(backend._lines_cache) == 1


@pytest.mark.parametrize("error", [RuntimeError("failed inference"), KeyboardInterrupt()])
def test_failed_or_cancelled_inference_never_publishes_partial_result(runtime, error):
    backend, state, image = runtime
    state.fail = error
    with pytest.raises(type(error)):
        backend.extract_lines(image)
    assert not backend._lines_cache
    result = backend.extract_lines(image)
    assert result[0].text == "A"
    assert backend.extract_lines(image) is result
    assert state.calls == 2


def test_concurrent_failure_releases_inference_lock_and_allows_retry(runtime):
    backend, state, image = runtime
    state.fail = RuntimeError("first producer failed")
    rendezvous = threading.Barrier(2, timeout=5)

    def run():
        rendezvous.wait()
        return backend.extract_lines(image)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run) for _ in range(2)]
        results = []
        errors = []
        for future in futures:
            try:
                results.append(future.result(timeout=10))
            except RuntimeError as exc:
                errors.append(str(exc))
    assert errors == ["first producer failed"]
    assert len(results) == 1 and results[0][0].text == "A"
    assert backend.extract_lines(image) is results[0]
    assert state.calls == 2


def test_eviction_preserves_active_immutable_reader(runtime, monkeypatch):
    backend, state, image = runtime
    monkeypatch.setattr(RapidOCRBackend, "_LINES_CACHE_MAX_ENTRIES", 1)
    held = backend.extract_lines(image)
    state.text = "B"
    other = backend.extract_lines(Image.new("RGB", (8, 8), "white"))
    assert len(backend._lines_cache) == 1
    assert held[0].text == "A" and other[0].text == "B"
    state.text = "A"
    assert backend.extract_lines(image) == held
    assert state.calls == 3
