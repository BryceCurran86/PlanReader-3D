"""Concurrent inference cache parity for the real backend wrapper."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import sleep
from types import SimpleNamespace

from PIL import Image
from pb_portable_raster_ocr_authority import RapidOCRBackend


def test_identical_concurrent_pixels_infer_once(monkeypatch):
    class Engine:
        use_det = True
        def __init__(self):
            self.calls = 0
        def __call__(self, array, **kwargs):
            self.calls += 1
            sleep(.02)
            return SimpleNamespace(txts=("W1",), boxes=(((0,0),(8,0),(8,8),(0,8)),), scores=(.9,))
        def update_params(self, **kwargs):
            self.use_det = kwargs["use_det"]
    engine = Engine()
    monkeypatch.setattr(RapidOCRBackend, "_engine_cache", engine)
    monkeypatch.setattr(RapidOCRBackend, "is_available", lambda self: True)
    from collections import OrderedDict
    monkeypatch.setattr(RapidOCRBackend, "_lines_cache", OrderedDict())
    barrier = Barrier(8)
    def read(_):
        barrier.wait(timeout=5)
        return RapidOCRBackend().extract_lines(Image.new("RGB", (12,12), "white"))
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(read, range(8)))
    assert all(row == rows[0] for row in rows)
    assert len(rows[0]) == 1
    assert engine.calls == 1
    backend = RapidOCRBackend()
    backend.extract_lines(Image.new("RGB", (12,12), "white"), dpi=216)
    backend.extract_lines(Image.new("RGB", (12,12), "white"), detect=False)
    assert engine.calls == 3
    assert engine.use_det is True
