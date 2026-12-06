"""Concurrent model initialisation without changing recognition settings."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import sleep
from types import SimpleNamespace

import pytest

from pb_portable_raster_ocr_authority import RapidOCRBackend


def test_concurrent_engine_initialisation_is_single_construction(monkeypatch):
    calls = []
    engine = object()
    barrier = Barrier(8)

    def construct(**kwargs):
        calls.append(kwargs)
        sleep(0.02)
        return engine

    monkeypatch.setattr(RapidOCRBackend, "_engine_cache", None)
    monkeypatch.setattr(RapidOCRBackend, "_load_rapidocr",
                        staticmethod(lambda: SimpleNamespace(RapidOCR=construct)))

    def load():
        barrier.wait(timeout=5)
        return RapidOCRBackend._get_engine()

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(load) for _ in range(8)]
        assert all(f.result(timeout=10) is engine for f in futures)
    assert calls == [{"params": RapidOCRBackend._DEFAULT_ORT_PARAMS}]


def test_failed_construction_can_retry(monkeypatch):
    calls = []
    engine = object()

    def construct(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise RuntimeError("temporary initialisation failure")
        return engine

    monkeypatch.setattr(RapidOCRBackend, "_engine_cache", None)
    monkeypatch.setattr(RapidOCRBackend, "_load_rapidocr",
                        staticmethod(lambda: SimpleNamespace(RapidOCR=construct)))
    with pytest.raises(RuntimeError):
        RapidOCRBackend._get_engine()
    assert RapidOCRBackend._engine_cache is None
    assert RapidOCRBackend._get_engine() is engine
    assert len(calls) == 2


def test_zero_argument_constructor_compatibility(monkeypatch):
    engine = object()
    monkeypatch.setattr(RapidOCRBackend, "_engine_cache", None)
    monkeypatch.setattr(RapidOCRBackend, "_load_rapidocr",
                        staticmethod(lambda: SimpleNamespace(RapidOCR=lambda: engine)))
    assert RapidOCRBackend._get_engine() is engine
    assert RapidOCRBackend._get_engine() is engine
