"""Side-by-side OCR reading changes speed only: order, readings and failures are those of one-at-a-time reading."""
import threading
import time
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

import pb_parallel_ocr_reads as reads


class FakeEngine:
    def __init__(self, params=None):
        self.busy = threading.Lock()

    def __call__(self, image):
        assert self.busy.acquire(blocking=False), "one engine must never read two images at once"
        try:
            if image == "bad":
                raise ValueError("unreadable")
            time.sleep(0.002 * (5 - image % 5))
            return image * 10
        finally:
            self.busy.release()


def fake_pool(monkeypatch, count):
    monkeypatch.setitem(__import__("sys").modules, "rapidocr", SimpleNamespace(RapidOCR=FakeEngine))
    return reads.ParallelReader(count)


def test_results_keep_their_order_and_one_failure_loses_nothing_else(monkeypatch):
    pool = fake_pool(monkeypatch, 3)
    assert pool.read_all([1, 2, "bad", 4, 5, 6, 7]) == [10, 20, None, 40, 50, 60, 70]
    assert reads.read_all(FakeEngine(), [1, "bad", 3]) == [10, None, 30]


@pytest.mark.parametrize("free_gb,limit_gb,cpus,expected", [
    (16, None, 6, 3), (16, None, 4, 2), (16, None, 2, 1), (2, None, 8, 2), (1, None, 8, 1), (16, 0.5, 8, 1), (0, None, 8, 1)])
def test_small_hosts_keep_reading_one_at_a_time(monkeypatch, free_gb, limit_gb, cpus, expected):
    monkeypatch.setattr(reads, "_free_bytes", lambda: free_gb * 1024**3)
    monkeypatch.setattr(reads, "_container_limit", lambda: None if limit_gb is None else int(limit_gb * 1024**3))
    monkeypatch.setattr(reads.os, "sched_getaffinity", lambda _pid: set(range(cpus)), raising=False)
    monkeypatch.setattr(reads.os, "cpu_count", lambda: cpus)
    assert reads.reader_count() == expected


def test_this_host_reports_its_free_memory():
    assert reads._free_bytes() > 0


def test_preread_lines_equal_the_ordinary_reading(monkeypatch):
    pytest.importorskip("rapidocr")
    from pb_portable_raster_ocr_authority import RapidOCRBackend

    images = []
    for text in ("GROUND FLOOR PLAN 1:100", "ELEVATION A 2745", "BED 2 3.6 x 3.2"):
        image = Image.new("L", (420, 60), 255)
        ImageDraw.Draw(image).text((12, 18), text, fill=0, font_size=26)
        images.append(image)
    backend = RapidOCRBackend()
    monkeypatch.setattr(RapidOCRBackend, "_lines_cache", type(RapidOCRBackend._lines_cache)())
    ordinary = [backend.extract_lines(image) for image in images]
    assert all(ordinary)
    monkeypatch.setattr(RapidOCRBackend, "_lines_cache", type(RapidOCRBackend._lines_cache)())
    monkeypatch.setattr(reads, "_POOL", reads.ParallelReader(2))
    if not backend.preread_lines(images):
        pytest.skip("this host binds its OCR engine to a model manifest")

    def no_reading(*_args, **_kwargs):
        raise AssertionError("the pre-read lines were not used")
    monkeypatch.setattr(RapidOCRBackend, "_infer_lines", staticmethod(no_reading))
    assert [backend.extract_lines(image) for image in images] == ordinary
