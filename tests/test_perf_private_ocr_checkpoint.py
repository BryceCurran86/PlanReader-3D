import os
import sys
from types import SimpleNamespace

import pytest

from pb_owner_native_page_checkpoint import native_page_checkpoint_scope
from pb_private_ocr_checkpoint import cached_rapidocr_lines, verified_ocr_checkpoint_scope
from pb_portable_raster_ocr_authority import OCRLine


@pytest.mark.skipif(os.name != "posix", reason="existing owner-private checkpoint scope requires POSIX")
def test_private_ocr_checkpoint_reuse_and_tamper(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(__version__="test"))
    calls = []
    reading = (OCRLine("WALL", .9, (1.,2.,3.,4.), (1.,2.,3.,4.)),)
    def compute():
        calls.append(1)
        return reading
    def read():
        return cached_rapidocr_lines(("config","pixels",(10,10,3),144.,True),
                                     backend_version="test", compute=compute)
    assert read() == reading
    root = tmp_path / "private"
    with native_page_checkpoint_scope(root, "a"*40):
        with verified_ocr_checkpoint_scope("b"*64):
            assert read() == reading
        with verified_ocr_checkpoint_scope("b"*64):
            assert read() == reading
            assert len(calls) == 2
            file = next(root.glob("*.ocr"))
            file.write_bytes(b"tampered")
            assert read() == reading
            assert len(calls) == 3
        with verified_ocr_checkpoint_scope("c"*64):
            assert read() == reading
            assert len(calls) == 4
